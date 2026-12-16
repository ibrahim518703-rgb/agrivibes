from uuid import uuid4

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.messages import AIMessage, BaseMessage

from agrivibe.agents.orchestrator.memory import FarmerContext
from agrivibe.core.guardrails import record, redact_pii, start_recording
from agrivibe.core.language import FALLBACK_NOTE, Translator, detect_language, missing_tokens
from agrivibe.core.tracing import Observability, run_config
from agrivibe.models.chat import ChatResponse
from agrivibe.service.answering import current_turn


def tools_called(messages: list[BaseMessage]) -> list[str]:
    """Lists the tools the orchestrator called, in order.

    Args:
        messages: The orchestrator's messages for one turn.

    Returns:
        The tool names. A specialist's own tool calls are not here: they stay inside
        the specialist's run.
    """
    return [call["name"] for message in messages if isinstance(message, AIMessage) for call in message.tool_calls]


class ChatService:
    """Runs the farmer's messages through the orchestrator."""

    def __init__(
        self,
        orchestrator,
        tracer: BaseCallbackHandler | None = None,
        observability: Observability | None = None,
        tags: list[str] | None = None,
        translator: Translator | None = None,
    ):
        """Initializes the service.

        Args:
            orchestrator: The agent built by `build_orchestrator`.
            tracer: A callback handler to trace with, or None. Tests pass a recording one.
            observability: Langfuse, one trace per turn with a known id (Lesson 3). Takes precedence over `tracer`.
            tags: Tags for every trace, for example ["guardrails:on"].
            translator: The Language Layer (extension case 7). None answers every message as written.
        """
        self.orchestrator = orchestrator
        self.tracer = tracer
        self.observability = observability
        self.tags = tags or []
        self.translator = translator

    async def chat(self, message: str, user_id: str, thread_id: str | None = None) -> ChatResponse:
        """Sends one message to the orchestrator and returns its reply.

        Args:
            message: What the farmer wrote.
            user_id: Who wrote it. Keys the farmer's long-term memory.
            thread_id: The conversation to continue. A new one is started when empty.

        Returns:
            The reply, the tools the orchestrator called for it, and the saved requirements
            and findings.
        """
        thread_id = thread_id or str(uuid4())
        trace_id, tracer = None, self.tracer
        if self.observability is not None:
            trace_id, tracer = self.observability.new_trace()
        events = start_recording()  # guardrails and tool errors append here during the run
        config = run_config("chat", thread_id, tracer, user_id, self.tags)
        language = detect_language(message) if self.translator is not None else "en"
        question = message
        if language != "en":
            question = await self.to_english(message, language, config)
        result = await self.orchestrator.ainvoke(
            # The empty findings clear the last question's evidence (see merge_findings).
            {"messages": [{"role": "user", "content": question}], "findings": {}},
            config,
            context=FarmerContext(user_id=user_id),
        )
        answer, translation = result["messages"][-1].text, "not_needed"
        if language != "en":
            answer, translation = await self.from_english(answer, language, config)
        if self.observability is not None and trace_id is not None:
            self.observability.record_events(trace_id, events)
        return ChatResponse(
            message=redact_pii(message),  # the echo must not carry a phone or NIC number either
            user_id=user_id,
            thread_id=thread_id,
            answer=answer,
            tools_called=tools_called(current_turn(result["messages"])),
            requirements=result.get("requirements"),
            findings=result.get("findings") or {},
            trace_id=trace_id,
            guardrails=sorted({name for name, _ in events}),
            language=language,
            translation=translation,
        )

    async def to_english(self, message: str, language, config) -> str:
        """The farmer's message in English for the agents. PII is hidden before the translation model sees it.
        If translation fails, the agents get the message as written: they can still read it, if less well."""
        try:
            return await self.translator.translate(redact_pii(message), language, "en", {**config, "run_name": "translate_in"})
        except Exception as error:  # noqa: BLE001 - a translator outage must not end the chat
            record("translation_fallback", f"question not translated: {error}")
            return message

    async def from_english(self, answer: str, language, config) -> tuple[str, str]:
        """The answer in the farmer's language, or the English answer with a note when the translation failed or
        lost a number or field ID: a wrong dose in Tamil is worse than a right one in English."""
        try:
            translated = await self.translator.translate(answer, "en", language, {**config, "run_name": "translate_out"})
        except Exception as error:  # noqa: BLE001
            record("translation_fallback", f"answer not translated: {error}")
            return answer + FALLBACK_NOTE, "english_fallback"
        if lost := missing_tokens(answer, translated):
            record("translation_fallback", f"number check failed, translation lost {lost}")
            return answer + FALLBACK_NOTE, "english_fallback"
        return translated, "translated"
