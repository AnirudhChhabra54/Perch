# Testing Strategy & Verification Report

All automated tests run strictly in **`sim` mode** with **zero external network or API calls** (`pytest` uses isolated `tmp_path` SQLite databases and ephemeral in-memory ChromaDB collections).

## 1. Core Test Scenarios

| Test Case | What It Verifies |
| --- | --- |
| `test_truck_logged_with_color_and_make` | Extracts `color="blue"` and `make_model="Ford F150"` and formats sighting logs as `"Blue Ford F150 spotted at garage, 12:00."` / `"Blue Ford F150 spotted at driveway, 19:30."` written to `events.log`. |
| `test_truck_entry_counted_twice` | Verifies both `EntityTracker` (`entries == 2`, `zone_entries["Driveway"] == 2`) and `EventIndex.count_entity("blue Ford F150")` (`visit_count == 2`, `frame_count == 12`) plus `REPEAT_VEHICLE` (`MEDIUM`) alert. |
| `test_loitering_triggers_at_midnight_not_afternoon` | Confirms `LOITERING_NIGHT` (`HIGH`) fires for the 00:01–00:02 Main Gate loiterer and does **not** fire for an identical 6-frame person sequence at `15:00`. |
| `test_no_duplicate_alerts_within_cooldown` | Verifies 10 consecutive loitering frames within the 300s cooldown produce exactly 1 alert, and a subsequent incident after cooldown expiry re-arms and fires a 2nd alert. |
| `test_index_query_by_time_and_object` | Verifies exact SQLite `query_by_time` (`00:01:00`–`00:02:40` → frames `47..52`) and FTS5 `query_by_object` (`blue Ford F150` → 12 frames, `white sedan` → 6 Garage frames). |
| `test_semantic_search_finds_vehicle_at_gate` | Verifies ChromaDB `semantic_search("vehicle at gate", k=5)` retrieves vehicle events at `Main Gate`. |
| `test_invalid_empty_frame_and_malformed_vlm_json_handled_gracefully` | Verifies empty frame descriptions, malformed VLM JSON responses (`parse_vlm_response`), and corrupted disk cache files fail safely without crashing. |
| `test_low_battery_telemetry_alert` | Verifies telemetry safety alerts fire `MEDIUM` at `20.0%` (≤25%) and `HIGH` at `12.0%` (≤15%). |
| `test_rolling_context_scalability_1000_frames` | Streams 1,000 synthetic frames through `RollingContext` + `EntityTracker` and verifies bounded context size (`recent_frames == 5`, `packet_chars < 4000`), fast runtime, and low memory. |
| `test_agent_qa_and_hierarchical_summary` | Verifies LangGraph tool-calling Q&A (`"show all truck events"`, `"was anyone at the gate after midnight?"`) and hierarchical `summarize_video()`. |

## 2. Dynamic Inputs Covered

- **Time-of-day wraparound:** Night window (`22:00`–`05:00`) crossing midnight vs. daytime (`15:00`) baseline.
- **Temporal gaps & visit segmentation:** Distinguishing continuous frame sightings (20s apart) from separate property entries (>300s apart).
- **Cooldown boundaries:** Suppressing repeated triggers inside the 300s cooldown window and re-triggering once elapsed.
- **Degraded / malformed inputs:** Empty frame text, unparseable JSON strings from VLM responses, and corrupted disk cache entries.
- **Long-patrol stream scalability:** 1,000-frame synthetic patrol confirming `O(1)` prompt context (`1,183 chars`, `0.095s`, `0.01 MB` peak memory).

## 3. Emergency-Response & Safety Cases

- **After-hours restricted-zone intrusion (`AFTER_HOURS_PERSON` — `HIGH`):** Fires immediately on the first frame a person enters a restricted zone (`Main Gate`) at `00:01`, recommending live-feed verification.
- **Sustained nighttime loitering (`LOITERING_NIGHT` — `HIGH`):** Fires after 5 consecutive frames at `00:02` with full frame-ID evidence (`[47, 48, 49, 50, 51]`), recommending perimeter lighting and security contact.
- **Drone low-battery safety recall (`LOW_BATTERY` — `MEDIUM`/`HIGH`):** Monitors telemetry `battery_pct` independently of visual detections, escalating from `MEDIUM` (≤25%) to `HIGH` (≤15%) and recommending immediate return-to-dock.

## 4. Pytest Output

Command: `python3 -m pytest -v -s`

```text
============================= test session starts ==============================
platform darwin -- Python 3.11.1, pytest-8.4.2, pluggy-1.6.0 -- /Library/Frameworks/Python.framework/Versions/3.11/bin/python3
cachedir: .pytest_cache
rootdir: /Users/anirudhchhabra/Downloads/FlyProject
configfile: pytest.ini
testpaths: tests
plugins: anyio-4.14.1, langsmith-0.9.6, cov-4.1.0
collecting ... collected 10 items

tests/test_security_analyst.py::test_truck_logged_with_color_and_make PASSED
tests/test_security_analyst.py::test_truck_entry_counted_twice PASSED
tests/test_security_analyst.py::test_loitering_triggers_at_midnight_not_afternoon PASSED
tests/test_security_analyst.py::test_no_duplicate_alerts_within_cooldown PASSED
tests/test_security_analyst.py::test_index_query_by_time_and_object PASSED
tests/test_security_analyst.py::test_semantic_search_finds_vehicle_at_gate PASSED
tests/test_security_analyst.py::test_invalid_empty_frame_and_malformed_vlm_json_handled_gracefully PASSED
tests/test_security_analyst.py::test_low_battery_telemetry_alert PASSED
tests/test_security_analyst.py::test_rolling_context_scalability_1000_frames
[1,000-frame scalability] elapsed=0.095s, peak_mem=0.01MB, packet_chars=1183
PASSED
tests/test_security_analyst.py::test_agent_qa_and_hierarchical_summary PASSED

============================== 10 passed in 2.61s ==============================
```
