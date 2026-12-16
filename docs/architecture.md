# Architecture of the extended AgriVibe

Two extension cases are added to the baseline: **Safety Net** (case 3) and the **Tamil Language Layer** (case 7).
Both sit around the agents; the routing between the orchestrator and its four specialists is unchanged.

```mermaid
flowchart TB
    F([Farmer]) -->|question, English or Tamil| UI[Gradio frontend<br/>public :7860]
    UI -->|HTTP /chat| SVC

    subgraph BE[Backend container, private]
        SVC[ChatService] --> LANG{Language Layer<br/>detect_language}
        LANG -->|ta: translate to English<br/>PII hidden first| TR[Translator<br/>chat model + glossary/ta.json]
        TR --> GUARD
        LANG -->|en| GUARD
        subgraph GUARD[Orchestrator guardrails, in order]
            PI[PromptInjectionCheck<br/>Safety Net] --> MOD[InputModeration] --> PII[PII redaction<br/>phone + NIC] --> LIM[Model/tool call limits]
        end
        GUARD --> ORC[Orchestrator agent]
        ORC <--> MEM[(Central memory<br/>requirements, findings, saved field)]
        ORC -->|ask_weather_agent| WX[Weather Agent]
        ORC -->|ask_farm_context_agent| FC[Farm Context Agent]
        ORC -->|ask_knowledge_agent| KN[FieldOracle]
        ORC -->|ask_advisory_agent| ADV[Advisory Agent<br/>DoseRangeCheck]
        WX & FC --- TOF[ToolOutputFence]
        KN --- DF[DocumentFence<br/>Safety Net]
        ORC -->|English answer| BACK{ta?}
        BACK -->|translate back + number check| TR2[Translator]
        TR2 -->|numbers and field IDs kept| OUT[Tamil answer]
        TR2 -->|lost a number or failed| FB[English answer + note]
        BACK -->|en| OUT2[English answer]
    end

    TOF -->|MCP| FS[FieldSat container, private]
    DF -->|search + rerank| PC[(Pinecone)]
    FS --> OM[Open-Meteo]
    FS --> COP[Copernicus Sentinel-2]
    SVC -. one trace per turn, PII masked .-> LF[(Langfuse)]
    SVC -. logs through PIILogFilter .-> LOG[(container logs)]
```

`/chat` now also returns `language` (`en`/`ta`) and `translation` (`not_needed`, `translated` or
`english_fallback`). The Safety Net guardrails add three events to `guardrails`: `prompt_injection`,
`document_injection` and `translation_fallback`. Each event is also a Langfuse score.

Only the frontend port is published by `compose.yaml`. The backend and FieldSat are reachable inside the
Compose network only.
