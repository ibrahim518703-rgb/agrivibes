"""Language Layer (extension case 7): Tamil questions and answers around the English agents.

detect the language → translate the question to English → run the agents unchanged → translate the answer back →
check that every number and field ID survived. The agents, prompts, documents and evals stay in English.
"""

import json
import re
from pathlib import Path
from typing import Literal

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.runnables import RunnableConfig

Language = Literal["en", "ta"]
NAMES = {"en": "English", "ta": "Tamil"}
DEFAULT_GLOSSARY = Path(__file__).parent.parent / "glossary" / "ta.json"

TAMIL_LETTER = re.compile(r"[஀-௿]")
LATIN_LETTER = re.compile(r"[A-Za-z]")
# Below this share of Tamil letters, or with fewer letters than this, the message is treated as English.
TAMIL_SHARE = 0.3
MIN_LETTERS = 3
# What a translation must keep exactly: field IDs and numbers (amounts, dates, percentages, citation ids).
KEPT = re.compile(r"SL-PADDY(?:-[A-Z]+)+|\d+(?:[.,]\d+)*")

FALLBACK_NOTE = (
    "\n\n(The Tamil translation could not be checked, so this answer is in English. "
    "தமிழ் மொழிபெயர்ப்பைச் சரிபார்க்க முடியவில்லை; அதனால் பதில் ஆங்கிலத்தில் உள்ளது.)"
)

PROMPT = """You translate messages between a paddy farmer in Sri Lanka and an agricultural assistant.
Translate the user's message from {source} to {target}. Reply with the translation only.

Rules:
- Keep every number exactly as written, in digits 0-9 (amounts, dates, mm, kg/ha, %). Never convert units.
- Keep field IDs such as SL-PADDY-MINNERIYA, variety names such as Bg 300, and anything in [square brackets] \
exactly as written.
- Use these farm terms (English = Tamil):
{glossary}"""


def detect_language(text: str) -> Language:
    """Tamil when at least 30% of the letters are Tamil script, English otherwise (and whenever unsure)."""
    tamil, latin = len(TAMIL_LETTER.findall(text)), len(LATIN_LETTER.findall(text))
    if tamil + latin < MIN_LETTERS:
        return "en"
    return "ta" if tamil / (tamil + latin) >= TAMIL_SHARE else "en"


def load_glossary(path: Path | str | None = None) -> dict[str, str]:
    """Reads the English → Tamil glossary. Keys starting with "_" are comments.

    Raises:
        ValueError: The file is not a JSON object of non-empty strings, so the app fails at startup, not mid-chat.
    """
    path = Path(path) if path else DEFAULT_GLOSSARY
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError(f"GLOSSARY_PATH {path} could not be read as JSON: {error}") from error
    terms = {k: v for k, v in raw.items() if not k.startswith("_")} if isinstance(raw, dict) else {}
    if not terms or not all(isinstance(v, str) and k.strip() and v.strip() for k, v in terms.items()):
        raise ValueError(f"GLOSSARY_PATH {path} must be a JSON object mapping English terms to non-empty Tamil terms.")
    return terms


def missing_tokens(english: str, translated: str) -> list[str]:
    """The numbers and field IDs of the English text that the translation lost or changed."""
    kept = set(KEPT.findall(translated))
    return [token for token in dict.fromkeys(KEPT.findall(english)) if token not in kept]


class Translator:
    """Translates with a chat model, the glossary and rules that protect numbers and field IDs."""

    def __init__(self, model: BaseChatModel, glossary: dict[str, str]):
        self.model = model
        self.glossary = "\n".join(f"- {en} = {ta}" for en, ta in glossary.items())

    async def translate(self, text: str, source: Language, target: Language, config: RunnableConfig | None = None) -> str:
        system = PROMPT.format(source=NAMES[source], target=NAMES[target], glossary=self.glossary)
        reply = await self.model.ainvoke([SystemMessage(content=system), HumanMessage(content=text)], config=config)
        return reply.text.strip()
