# Frame Indexing Notes

## What Is Frame Indexing?

Raw security video is opaque to software: you cannot run a SQL query on an `.mp4` file to ask *"When did a blue Ford F150 enter the driveway?"*.

**Frame indexing** turns a video into a searchable database in three simple steps:
1. **Sample:** Extract frames at a steady rate (e.g., 1 frame every 2 seconds) and attach drone telemetry (`timestamp`, `zone`, `lat`, `lon`, `altitude`).
2. **Describe:** Ask a Vision-Language Model (Gemini 2.5 Flash) to convert each frame into a structured JSON record containing a plain-English `description`, detected `objects` (type, color, make/model), and `activities`.
3. **Store:** Write that structured record into our local index so later queries and alerts run in milliseconds without re-watching the video.

## How Our Hybrid Index Works

We store every frame in **two local stores kept in sync** inside `src/index.py`:

1. **SQLite + FTS5 (`frames` + `frames_fts`)** — *Structured & Exact Keyword Search*
   - The `frames` table stores exact metadata (`ts`, `zone`, `lat`, `lon`, `altitude`) and JSON fields (`objects_json`, `activities_json`).
   - The `frames_fts` virtual table builds an inverted index over `description` and `objects_text`, enabling fast exact-word and multi-word queries (`"blue" AND "Ford" AND "F150"`).
   - Best for: time ranges (`query_by_time`), zone filters (`query_by_zone`), exact vehicle makes/colors (`query_by_object`), and visit counting (`count_entity`).

2. **ChromaDB (`drone_frames` collection)** — *Semantic Vector Search*
   - Each frame's description is converted into a numeric embedding vector (via Gemini embeddings in `live` mode, or a deterministic local hash embedding in `sim` mode) and stored in ChromaDB.
   - When an operator searches by meaning rather than exact words, ChromaDB finds the closest vectors by cosine similarity (`semantic_search`).
   - Best for: open-ended queries like *"someone acting suspiciously near the entrance"* even if the frame description used words like *"lingering by the keypad"* instead of *"suspicious"*.

## Why Hybrid (Keyword + Vector) Beats Either Alone

| Query Example | Keyword / SQL Only | Vector Only | Hybrid (Ours) |
| --- | --- | --- | --- |
| *"Between 00:00 and 00:05 at Main Gate"* | Exact & fast | Poor at exact timestamps | Exact via SQLite |
| *"Blue Ford F150"* | Exact match | May return other trucks/cars | Exact via FTS5 |
| *"Someone lurking near the front entrance"* | Misses if word "lurking" isn't used | Finds *"person loitering at main gate"* | Semantic via ChromaDB |

Combining SQLite FTS5 with ChromaDB gives us deterministic accuracy for rules, counts, and timestamps while preserving natural-language recall for analyst Q&A—all locally on disk with zero external infrastructure.
