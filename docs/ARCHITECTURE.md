# Architecture: Drone Security Analyst Agent

## 1. Data-Flow Pipeline

```mermaid
flowchart LR
    T["Telemetry Stream / JSON"] --> FS["Frame Sampler (video.py + telemetry.py)"]
    V["Patrol Video / scenario.json"] --> FS
    FS --> VLM["VLM Structured Describer (vlm.py - Gemini Flash + Disk Hash Cache + Backoff)"]
    VLM --> TR["Entity Tracker (tracker.py)"]
    TR --> IDX["Hybrid Event Index (index.py)"]

    subgraph IDX_STORE ["Local Persistence"]
        SQL["SQLite + FTS5 (Structured Events, Alerts, Keyword Search)"]
        CHR["ChromaDB (Vector Embeddings, Semantic Search)"]
    end

    IDX --> SQL
    IDX --> CHR

    IDX --> RE["Rule Engine (rules.py)"]
    RE --> AL["Security Alerts (Stored in SQLite + Emitted)"]

    SQL --> AG["LangGraph / LangChain Analyst Agent (agent.py)"]
    CHR --> AG
    SQL --> SUM["Rolling-Summary Generator (summarizer.py)"]

    AG --> CLI["CLI / Optional Streamlit UI (cli.py)"]
    SUM --> CLI
    AL --> CLI
```

## 2. Alert Sequence Diagram

```mermaid
sequenceDiagram
    participant P as Pipeline
    participant FS as Frame Sampler
    participant VLM as VLM (Gemini / Sim)
    participant TR as Entity Tracker
    participant IDX as Hybrid Index (SQLite+Chroma)
    participant RE as Rule Engine

    P->>FS: Read next frame + nearest telemetry
    FS-->>P: FrameData (timestamp, zone, image/text, frame_hash)
    P->>VLM: Describe frame (check disk cache by frame_hash)
    alt Cache Hit or Sim Mode
        VLM-->>P: Structured FrameObservation (JSON)
    else Cache Miss (Live Mode)
        VLM->>VLM: Call Gemini Flash (retry with backoff on 429/5xx)
        VLM->>VLM: Save response to disk cache
        VLM-->>P: Structured FrameObservation (JSON)
    end
    P->>TR: Update tracks with FrameObservation
    TR-->>P: Observation with persistent entity_ids & dwell times
    P->>IDX: Insert event (SQLite + FTS5 + ChromaDB)
    IDX-->>P: event_id
    P->>RE: Evaluate rules against event + recent history
    alt Rule Triggered
        RE-->>P: Alert (severity, rule_id, reason, entity_id, frame_ref)
        P->>IDX: Persist alert in SQLite
        P-->>P: Emit alert to output / log
    else No Rule Triggered
        RE-->>P: []
    end
```

## 3. Design Choices & Tradeoffs

### Why SQLite + FTS5 alongside ChromaDB?
- **Exactness + Semantics:** Security queries mix hard filters ("between 02:00 and 03:00 at `loading_dock`", "red pickup", "entity `veh_01`") with fuzzy intent ("suspicious behavior near the fence"). SQLite with FTS5 handles exact time/zone/entity filtering, aggregations, and BM25 keyword matching deterministically; ChromaDB handles semantic vector recall when wording varies.
- **Zero-ops local footprint:** Both run embedded on local disk with no external database server, keeping the prototype easy to run and test.
- **Tradeoff:** Maintaining two stores requires keeping inserts in sync (handled centrally in `index.py`). For a multi-site production system, this would consolidate into Postgres + `pgvector` + full-text search.

### Why Gemini Flash as the VLM?
- **Latency & cost per frame:** Patrol videos require analyzing many frames per minute. Gemini Flash provides fast multimodal inference and strong structured JSON output (via Pydantic schemas) at a fraction of the cost of larger reasoning models.
- **Mitigating API friction:** Every live VLM call is cached on disk keyed by frame content hash (`frame_hash`), making re-runs free and instantaneous, and wrapped in exponential backoff for rate limits.
- **Tradeoff:** Smaller VLMs can occasionally miss fine details (e.g., distant license plates or occluded objects) compared to heavier models or dedicated object detectors (YOLO). The modular `vlm.py` interface allows plugging in a local detector or heavier escalation model later.

### Why Rolling-Summary Context?
- **Bounded context window:** A 30–60 minute patrol at 0.5–1 FPS yields thousands of frames—too noisy and expensive to stuff into a single prompt.
- **Temporal continuity:** Updating a compact rolling state (`previous_summary + new_window_events -> updated_summary`) preserves narrative continuity across the patrol (e.g., noting that a delivery van seen at 09:05 left at 09:18) while keeping token usage predictable.
- **Implementation (`RollingContext` in `src/summarizer.py`):** During streaming ingestion (`PatrolPipeline.process_stream`), frames are processed one-by-one. Every `N` frames (default `10`), the pending batch is folded into `rolling_summary` while a bounded ring buffer (`deque(maxlen=K)`, default `K=5`) keeps only the latest `K` raw frame descriptions. Whenever an alert fires, `build_context_packet()` passes **only** `(rolling_summary + last K frames + EntityTracker state)` to `SecurityAnalystAgent.recommend_action()`, keeping prompt size `O(1)` regardless of video length.
- **Tradeoff:** Rolling summaries can lose fine-grained details from early windows if not carefully structured. Mitigated by keeping every raw frame event queryable in the hybrid index and always preserving high-severity alerts verbatim.

## 4. Module Responsibilities

| Module | Responsibility |
| --- | --- |
| `src/telemetry.py` | Load/parse telemetry records and align timestamps to property zones. |
| `src/video.py` | Sample frames from video (`live`) or load scenario frames (`sim`) and compute frame hashes. |
| `src/vlm.py` | Produce structured frame observations (Gemini Flash in `live`, deterministic parser in `sim`) with disk cache and backoff. |
| `src/tracker.py` | Link detected entities across frames to assign persistent IDs, dwell times, and appearance counts. |
| `src/index.py` | Hybrid storage and retrieval over SQLite (+ FTS5) and ChromaDB. |
| `src/rules.py` | Deterministic security rule evaluation and alert generation. |
| `src/agent.py` | LangGraph/LangChain Q&A analyst agent with tools over the hybrid index. |
| `src/summarizer.py` | Rolling-summary patrol report generator. |
| `src/pipeline.py` | Orchestrates end-to-end ingestion from video/scenario through alerts and summary. |
| `src/cli.py` | Command-line interface for ingesting patrols, querying the agent, viewing alerts, and summarizing. |
