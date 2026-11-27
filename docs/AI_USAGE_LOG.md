# AI Usage Log

- 2026-11-27: Scaffolded repository layout, feature spec (`docs/FEATURE_SPEC.md`), architecture doc with Mermaid diagrams (`docs/ARCHITECTURE.md`), config files, and empty `src/` module stubs.
- 2026-11-27: Implemented `src/telemetry.py`, `src/video.py`, `scripts/make_scenario.py`, and generated 60-frame `data/scenario.json`.
- 2026-11-27: Implemented `src/vlm.py` (Gemini 2.5 Flash + disk hash cache + backoff + sim parser), `src/tracker.py`, `src/index.py` (SQLite FTS5 + ChromaDB), and `docs/INDEXING_NOTES.md`.
- 2026-11-27: Implemented declarative streaming `src/rules.py` (5 rules, cooldown deduplication, SQLite `alerts` table, `alerts.log`, and `"Logs"` sighting formatter) and updated `config.yaml`.
- 2026-11-27: Implemented streaming `src/pipeline.py`, rolling/hierarchical `src/summarizer.py`, LangGraph tool-calling `src/agent.py`, CLI `src/cli.py`, and documented rolling context management in `docs/ARCHITECTURE.md`.
- 2026-11-27: Hardened malformed VLM JSON/cache handling, added 10-test sim-only pytest suite (`tests/test_security_analyst.py`, `pytest.ini`), and documented results in `docs/TESTING.md`.
- 2026-11-27: Authored `README.md` with setup, CLI outputs, tradeoffs, AI usage summary, and limitations; exported Mermaid diagrams to `docs/diagrams/`.
- 2026-11-27: Built `scripts/build_report.py` and generated `docs/REPORT.pdf` with embedded diagrams, verified CLI/test results, AI usage log, and roadmap.
