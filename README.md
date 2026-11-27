# Drone Security Analyst Agent

A prototype autonomous security analyst for docked property-patrol drones (built for FlytBase). It converts raw patrol video and drone telemetry into:

1. **Real-time streaming alerts** (after-hours intrusion, nighttime loitering, repeat vehicle visits, unknown night vehicles, and low-battery safety recalls).
2. **Searchable frame-by-frame event memory** (hybrid SQLite + FTS5 for exact time/zone/object queries + ChromaDB for semantic vector search).
3. **Natural-language Q&A & patrol summaries** (LangGraph tool-calling analyst agent + hierarchical video summaries + `O(1)` rolling context).

Runs in two modes:
- **`sim` mode (default, zero API calls):** Replays a deterministic 60-frame evening-to-midnight patrol (`data/scenario.json`). Used for all automated tests and offline demos.
- **`live` mode (real video + Gemini 2.5 Flash):** Samples frames via OpenCV, analyzes them with Gemini 2.5 Flash (strict Pydantic JSON), embeds descriptions with Gemini embeddings, caches every external API call on disk by SHA-256 hash, and retries with exponential backoff on rate limits.

---

## Architecture

```mermaid
flowchart LR
    T["Telemetry Stream / JSON"] --> FS["Frame Sampler (video.py + telemetry.py)"]
    V["Patrol Video / scenario.json"] --> FS
    FS --> VLM["VLM Structured Describer (vlm.py - Gemini 2.5 Flash + Disk Hash Cache + Backoff)"]
    VLM --> TR["Entity Tracker (tracker.py)"]
    TR --> IDX["Hybrid Event Index (index.py)"]

    subgraph IDX_STORE ["Local Persistence"]
        SQL["SQLite + FTS5 (Structured Events, Alerts, Keyword Search)"]
        CHR["ChromaDB (Vector Embeddings, Semantic Search)"]
    end

    IDX --> SQL
    IDX --> CHR

    IDX --> RE["Rule Engine (rules.py)"]
    RE --> AL["Security Alerts (SQLite + alerts.log)"]

    SQL --> AG["LangGraph Analyst Agent (agent.py)"]
    CHR --> AG
    SQL --> SUM["Rolling & Hierarchical Summarizer (summarizer.py)"]

    AG --> CLI["CLI (cli.py)"]
    SUM --> CLI
    AL --> CLI
```

Exported diagram images are available in `docs/diagrams/` (`pipeline.svg`, `pipeline.png`, `alert_sequence.svg`, `alert_sequence.png`). See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the alert sequence diagram and rolling-context details.

---

## Quickstart (Fresh Clone → `sim` Mode in 3 Commands)

```bash
python3.11 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python3 -m src.cli run sim
```

To run the full offline test suite (no API key or network required):

```bash
python3 -m pytest -v -s
```

---

## Setup for `live` Mode (Real Video + Gemini)

1. **Create your `.env` file** from the template and add your Gemini API key:
   ```bash
   cp .env.example .env
   # Edit .env and set GEMINI_API_KEY=your_actual_key
   ```
2. **Place patrol video clips** (`.mp4` / `.mov`) in `data/clips/` (for example `data/clips/patrol_night.mp4`).
3. **Run in `live` mode:**
   ```bash
   python3 -m src.cli run live --video data/clips/patrol_night.mp4 --fps 0.5
   ```
   Every Gemini VLM and embedding response is cached on disk under `data/cache/` keyed by SHA-256 frame/prompt hash, so re-runs are free and instant.

---

## CLI Examples & Real Output (`sim` Mode)

### 1. Run patrol ingestion (`run sim`)
```bash
$ python3 -m src.cli run sim
[MEDIUM] REPEAT_VEHICLE: Blue Ford F150 entered property 2 times in a day at main gate, 22:15
  -> Recommended action: Review repeated vehicle sightings at Main Gate and confirm whether the vehicle is expected.
[MEDIUM] UNKNOWN_VEHICLE_NIGHT: Unknown vehicle (Blue Ford F150) at main gate, 22:15
  -> Recommended action: Inspect nighttime footage at Main Gate, note vehicle details, and monitor for re-entry.
[HIGH] AFTER_HOURS_PERSON: Person detected in restricted zone main gate, 00:01
  -> Recommended action: Check live feed at Main Gate immediately and verify whether the person is authorized.
[HIGH] LOITERING_NIGHT: Person loitering at main gate, 00:02
  -> Recommended action: Review footage at Main Gate (frames [47, 48, 49, 50, 51]), activate perimeter lighting, and consider contacting security.

Processed 60 frames (sim mode).
Alerts raised: 4 | Event logs written: 34
```

### 2. List persisted alerts (`alerts`)
```bash
$ python3 -m src.cli alerts
[MEDIUM] REPEAT_VEHICLE | 2026-11-26T22:15:20 | Main Gate | Blue Ford F150 entered property 2 times in a day at main gate, 22:15 (frames=[12, 13, 14, 16, 17, 33])
[MEDIUM] UNKNOWN_VEHICLE_NIGHT | 2026-11-26T22:15:20 | Main Gate | Unknown vehicle (Blue Ford F150) at main gate, 22:15 (frames=[33])
[HIGH] AFTER_HOURS_PERSON | 2026-11-27T00:01:00 | Main Gate | Person detected in restricted zone main gate, 00:01 (frames=[47])
[HIGH] LOITERING_NIGHT | 2026-11-27T00:02:20 | Main Gate | Person loitering at main gate, 00:02 (frames=[47, 48, 49, 50, 51])
```

### 3. Hierarchical patrol summary (`summary`)
```bash
$ python3 -m src.cli summary
One-sentence summary:
  Patrol (15:00 to 00:05, 60 frames) recorded an afternoon delivery van visit, a blue Ford F150 entering twice, a person loitering at the main gate after midnight, triggering 2 HIGH and 2 MEDIUM security alerts.

Timeline:
  - 15:00-19:30 (Driveway, Garage, Main Gate, Perimeter): Observed brown delivery van, person (courier), white sedan, blue Ford F150 [entering, driving, walking, parked].
  - 19:30-20:10 (Backyard, Driveway, Garage, Main Gate, Perimeter): Observed blue Ford F150, white sedan [entering, driving, idling, parked].
  - 20:10-22:16 (Backyard, Driveway, Garage, Main Gate, Perimeter): Observed white sedan, blue Ford F150 [parked, entering, driving] (3 unusual frame(s)).
  - 22:16-00:01 (Backyard, Driveway, Garage, Main Gate, Perimeter): Observed blue Ford F150, white sedan, person (dark hoodie) [exiting, idling, parked, reversing] (4 unusual frame(s)).
  - 00:01-00:05 (Backyard, Driveway, Garage, Main Gate, Perimeter): Observed person (dark hoodie), person (pedestrian), white sedan [loitering, pacing, peering, walking] (6 unusual frame(s)).
```

### 4. Structured & time-windowed search (`search`)
```bash
$ python3 -m src.cli search --object truck --time 19:00-23:00
[2026-11-26T19:30:20 | Main Gate | frame 11] A blue Ford F150 pickup truck approaches the main gate with headlights on.
[2026-11-26T19:30:40 | Driveway | frame 12] The blue Ford F150 enters the driveway slowly from the main gate.
...
[2026-11-26T22:15:40 | Driveway | frame 34] The blue Ford F150 enters the driveway a second time with headlights dimmed.
[2026-11-26T22:17:20 | Main Gate | frame 39] The blue Ford F150 exits the main gate and drives away westbound.
```

### 5. Natural-language Q&A (`ask`)
```bash
$ python3 -m src.cli ask "show all truck events"
Found 12 matching frame(s) across 2 distinct visit(s) (zones: Main Gate, Driveway):
- [2026-11-26T19:30:20 | Main Gate | frame 11] A blue Ford F150 pickup truck approaches the main gate with headlights on.
...
- [2026-11-26T22:17:20 | Main Gate | frame 39] The blue Ford F150 exits the main gate and drives away westbound.

$ python3 -m src.cli ask "what objects were in the video?"
Objects detected in the patrol video:
- blue Ford F150: 12 frame(s) (Driveway, Main Gate)
- brown delivery van: 7 frame(s) (Driveway, Main Gate)
- white sedan: 6 frame(s) (Garage)
- person (dark hoodie): 6 frame(s) (Main Gate)
- person (courier): 2 frame(s) (Driveway)
- person (pedestrian): 1 frame(s) (Main Gate)

$ python3 -m src.cli ask "was anyone at the gate after midnight?"
Yes — a person was detected in 7 frame(s) between 00:01 and 00:03:
- [2026-11-27T00:01:00 | Main Gate | frame 47] A person in a dark hoodie is standing outside the main gate looking onto the property.
...
Related alerts: [HIGH] Person detected in restricted zone main gate, 00:01; [HIGH] Person loitering at main gate, 00:02
```

---

## Project Structure

```text
FlyProject/
├── config.yaml                  # Mode, sampling, VLM, storage, and declarative rule thresholds
├── requirements.txt             # Python dependencies
├── pytest.ini                   # Pytest configuration
├── .env.example                 # Template for GEMINI_API_KEY
├── data/
│   ├── scenario.json            # 60-frame deterministic patrol scenario (sim mode)
│   └── clips/                   # Place real patrol .mp4/.mov clips here for live mode
├── docs/
│   ├── FEATURE_SPEC.md          # Product value proposition and core requirements
│   ├── ARCHITECTURE.md          # Data-flow, alert sequence, rolling context, tradeoffs
│   ├── INDEXING_NOTES.md        # Beginner-friendly guide to hybrid frame indexing
│   ├── TESTING.md               # Test scenarios, dynamic/safety cases, pytest output
│   ├── AI_USAGE_LOG.md          # Task-by-task log of AI-generated work
│   └── diagrams/                # Exported SVG & PNG Mermaid diagrams
├── scripts/
│   └── make_scenario.py         # Deterministic generator for data/scenario.json
├── src/
│   ├── telemetry.py             # Telemetry Pydantic model & synthetic patrol route
│   ├── video.py                 # OpenCV video sampler & sim scenario loader
│   ├── vlm.py                   # Gemini 2.5 Flash VLM + disk hash cache + backoff + sim parser
│   ├── tracker.py               # Cross-frame entity tracker (visits, dwell/loiter duration)
│   ├── index.py                 # Hybrid SQLite FTS5 + ChromaDB event memory
│   ├── rules.py                 # Declarative streaming rule engine + alerts table & logs
│   ├── summarizer.py            # O(1) rolling situation context + hierarchical video summary
│   ├── agent.py                 # LangGraph tool-calling analyst agent + alert recommendations
│   ├── pipeline.py              # Streaming end-to-end ingestion orchestrator
│   └── cli.py                   # CLI entrypoint (run, ask, alerts, summary, search)
└── tests/
    └── test_security_analyst.py # 10 offline sim-mode tests (including 1,000-frame scalability)
```

---

## Design Decisions & Tradeoffs

- **Hybrid SQLite FTS5 + ChromaDB (`src/index.py`):** Security queries mix exact structured filters (time windows, zones, vehicle make/model counts) with open-ended phrasing (*"vehicle at gate"*). SQLite + FTS5 handles exactness and aggregations deterministically; ChromaDB handles semantic recall. Both run locally with zero ops overhead. *Tradeoff:* Two local stores must be kept in sync (centralized in `EventIndex.add_frame()`); at multi-site production scale this would consolidate into Postgres + `pgvector`.
- **Gemini 2.5 Flash as VLM (`src/vlm.py`):** Low latency and cost per frame with strict Pydantic JSON schema enforcement. Disk caching by SHA-256 frame hash eliminates repeat spend, and exponential backoff handles 429/5xx rate limits. *Tradeoff:* A general VLM can miss small/distant license plates compared to specialized CV detectors (YOLO/ALPR); `VLMAnalyzer` isolates the interface so a detector can be layered in later.
- **Rolling-Summary `O(1)` Context (`src/summarizer.py`):** Long patrols cannot fit all frame descriptions into an LLM context window. `RollingContext` folds every `N=10` frames into a bounded rolling summary, retains only the last `K=5` raw frames in a `deque`, and pairs them with `EntityTracker` state when generating alert recommendations. Verified over a 1,000-frame stream (`0.095s`, `0.01 MB` peak memory, `1,183 chars` context packet).

---

## AI Tools Used

- **Planning & Architecture:** Antigravity with Gemini 3 Pro — used to draft `docs/FEATURE_SPEC.md`, `docs/ARCHITECTURE.md` (data-flow and alert sequence Mermaid diagrams), module boundaries, and rule/index design tradeoffs.
- **Implementation & Testing:** Claude / coding agent — used to scaffold the repository and implement `src/` modules, `scripts/make_scenario.py`, `tests/test_security_analyst.py`, and documentation (see [docs/AI_USAGE_LOG.md](docs/AI_USAGE_LOG.md) for the chronological log).
- **What I reviewed & adjusted:**
  - Verified rule edge cases: added `known_vehicles: ["white sedan"]` so a parked homeowner vehicle in the garage does not trigger `REPEAT_VEHICLE` or `UNKNOWN_VEHICLE_NIGHT` false alarms.
  - Tightened `AFTER_HOURS_PERSON` cooldown deduplication to key on zone rather than clothing descriptor so minor VLM wording changes do not emit duplicate alerts for the same person.
  - Added `parse_vlm_response()` fallback and corrupted-cache recovery in `src/vlm.py`, plus `vehicle`/`person` category tokens in ChromaDB documents so offline semantic search reliably matches `"vehicle at gate"`.
  - Fixed `pytest` plugin compatibility (`pytest.ini` with `-p no:asyncio`) and polished entity label formatting (`person (dark hoodie)` instead of duplicated color prefixes).

---

## Limitations

- **No live RTSP/flight-controller integration:** Processes recorded video files (`live`) or scenario JSON (`sim`) rather than a live drone video stream or MAVLink telemetry link.
- **Lightweight signature tracking:** `EntityTracker` matches entities by `(type, color, make_model)` + zone + time gap rather than visual Re-ID embeddings or bounding-box IOU tracking; two identical blue Ford F150s arriving consecutively would be merged into one track.
- **Sim-mode embeddings & parsing:** Offline `sim` mode uses deterministic regex parsing and local hashed n-gram embeddings so tests run fast with zero network access; semantic nuance is richer in `live` mode with Gemini embeddings.
- **Single-property scope:** Configured for one fixed property and five named zones via `config.yaml` without multi-tenant auth or web dashboard persistence.
