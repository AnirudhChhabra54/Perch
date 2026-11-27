"""Pytest suite for Drone Security Analyst Agent (sim mode only, zero network calls)."""

from __future__ import annotations

import time
import tracemalloc
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from src.agent import SecurityAnalystAgent
from src.index import EventIndex
from src.pipeline import PatrolPipeline
from src.rules import RuleConfig, RuleEngine, format_event_logs
from src.summarizer import RollingContext, summarize_video
from src.telemetry import ZoneName, make_telemetry_point
from src.tracker import EntityTracker
from src.video import Frame, compute_frame_hash, load_sim_frames
from src.vlm import VLMAnalyzer, parse_vlm_response

SCENARIO_PATH = Path(__file__).resolve().parents[1] / "data" / "scenario.json"
CONFIG_PATH = Path(__file__).resolve().parents[1] / "config.yaml"


def _make_sim_frame(
    frame_id: int,
    ts_iso: str,
    zone: ZoneName,
    description: str,
    battery_pct: float = 90.0,
) -> Frame:
    telem = make_telemetry_point(
        frame_id=frame_id,
        timestamp=ts_iso,
        zone=zone,
        battery_pct=battery_pct,
        jitter_index=frame_id,
    )
    return Frame(
        frame_id=frame_id,
        timestamp=ts_iso,
        telemetry=telem,
        image=None,
        description=description,
        frame_hash=compute_frame_hash(description=description, frame_id=frame_id),
    )


@pytest.fixture()
def sim_run(tmp_path: Path):
    """Run the full sim pipeline in an isolated temporary directory."""
    db_path = tmp_path / "events.db"
    alerts_log = tmp_path / "alerts.log"
    events_log = tmp_path / "events.log"
    pipeline = PatrolPipeline(
        mode="sim",
        config_path=CONFIG_PATH,
        sqlite_path=db_path,
        chroma_dir=None,  # Ephemeral in-memory ChromaDB per test run.
        alerts_log_path=alerts_log,
        events_log_path=events_log,
    )
    result = pipeline.run(scenario_path=SCENARIO_PATH, reset=True)
    yield pipeline, result, tmp_path
    pipeline.close()


def test_truck_logged_with_color_and_make(sim_run) -> None:
    """Blue Ford F150 is parsed with color+make and logged in the required format."""
    _, result, tmp_path = sim_run
    assert any("Blue Ford F150 spotted at driveway, 19:30." == line for line in result.event_logs)
    events_log_text = (tmp_path / "events.log").read_text(encoding="utf-8")
    assert "Blue Ford F150 spotted at driveway, 19:30." in events_log_text

    vlm = VLMAnalyzer(mode="sim")
    frame = _make_sim_frame(
        0, "2026-11-26T12:00:00", "Garage", "A blue Ford F150 pulls up near the garage."
    )
    analysis = vlm.analyze(frame)
    assert analysis.vehicles == 1
    assert analysis.objects[0].color == "blue"
    assert analysis.objects[0].make_model == "Ford F150"
    assert format_event_logs(frame, analysis) == ["Blue Ford F150 spotted at garage, 12:00."]


def test_truck_entry_counted_twice(sim_run) -> None:
    """Blue Ford F150 entering at 19:30 and 22:15 is counted as 2 distinct entries."""
    pipeline, result, _ = sim_run
    tracks = pipeline.tracker.find_tracks("blue ford f150")
    assert len(tracks) == 1
    assert tracks[0].entries == 2
    assert tracks[0].zone_entries["Driveway"] == 2

    count_info = pipeline.index.count_entity("blue Ford F150")
    assert count_info["visit_count"] == 2
    assert count_info["frame_count"] == 12
    assert any(a.rule_id == "REPEAT_VEHICLE" and a.severity == "MEDIUM" for a in result.alerts)


def test_loitering_triggers_at_midnight_not_afternoon(sim_run) -> None:
    """LOITERING_NIGHT triggers at 00:01-00:02 and does NOT trigger for daytime loitering at 15:00."""
    _, result, tmp_path = sim_run
    loiter_alerts = [a for a in result.alerts if a.rule_id == "LOITERING_NIGHT"]
    assert len(loiter_alerts) == 1
    assert loiter_alerts[0].severity == "HIGH"
    assert loiter_alerts[0].zone == "Main Gate"
    assert loiter_alerts[0].evidence_frame_ids[0] == 47  # 00:01:00 frame

    # Synthetic 6-frame person loitering at 15:00 -> must NOT trigger LOITERING_NIGHT.
    vlm = VLMAnalyzer(mode="sim")
    tracker = EntityTracker()
    engine = RuleEngine(
        config=RuleConfig(loiter_min_frames=5),
        sqlite_path=tmp_path / "daytime.db",
        alerts_log_path=tmp_path / "daytime.log",
    )
    base = datetime.fromisoformat("2026-11-26T15:00:00")
    daytime_alerts = []
    for i in range(6):
        ts = (base + timedelta(seconds=i * 20)).isoformat()
        f = _make_sim_frame(i, ts, "Main Gate", "A person in a dark hoodie is loitering at the main gate.")
        a = vlm.analyze(f)
        touched = tracker.update(f, a)
        daytime_alerts.extend(engine.evaluate(f, a, touched))
    engine.close()

    assert not any(a.rule_id == "LOITERING_NIGHT" for a in daytime_alerts)
    assert not any(a.rule_id == "AFTER_HOURS_PERSON" for a in daytime_alerts)


def test_no_duplicate_alerts_within_cooldown(tmp_path: Path) -> None:
    """Cooldown suppresses duplicate LOITERING_NIGHT alerts within 300s and re-arms afterward."""
    vlm = VLMAnalyzer(mode="sim")
    tracker = EntityTracker()
    engine = RuleEngine(
        config=RuleConfig(loiter_min_frames=5, cooldown_seconds=300.0),
        sqlite_path=tmp_path / "cooldown.db",
        alerts_log_path=tmp_path / "cooldown.log",
    )
    base = datetime.fromisoformat("2026-11-27T00:01:00")
    emitted = []
    # 10 consecutive frames at 20s intervals (180s total < 300s cooldown) -> should fire once.
    for i in range(10):
        ts = (base + timedelta(seconds=i * 20)).isoformat()
        f = _make_sim_frame(i, ts, "Main Gate", "A person in a dark hoodie continues loitering at the main gate.")
        a = vlm.analyze(f)
        touched = tracker.update(f, a)
        emitted.extend(engine.evaluate(f, a, touched))

    loiter_first_window = [al for al in emitted if al.rule_id == "LOITERING_NIGHT"]
    assert len(loiter_first_window) == 1

    # Advance past cooldown (at +400s from first alert) with 5 more frames -> fires once more.
    late_base = base + timedelta(seconds=420)
    for j in range(5):
        ts = (late_base + timedelta(seconds=j * 20)).isoformat()
        f = _make_sim_frame(100 + j, ts, "Main Gate", "A person in a dark hoodie continues loitering at the main gate.")
        a = vlm.analyze(f)
        touched = tracker.update(f, a)
        emitted.extend(engine.evaluate(f, a, touched))
    engine.close()

    loiter_all = [al for al in emitted if al.rule_id == "LOITERING_NIGHT"]
    assert len(loiter_all) == 2


def test_index_query_by_time_and_object(sim_run) -> None:
    """query_by_time and query_by_object return exact expected frames."""
    pipeline, _, _ = sim_run
    midnight_frames = pipeline.index.query_by_time("2026-11-27T00:01:00", "2026-11-27T00:02:40")
    assert [r["frame_id"] for r in midnight_frames] == [47, 48, 49, 50, 51, 52]

    truck_frames = pipeline.index.query_by_object("blue Ford F150")
    assert len(truck_frames) == 12
    assert all("ford f150" in r["description"].lower() for r in truck_frames)

    sedan_frames = pipeline.index.query_by_object("white sedan")
    assert len(sedan_frames) == 6
    assert all(r["zone"] == "Garage" for r in sedan_frames)


def test_semantic_search_finds_vehicle_at_gate(sim_run) -> None:
    """semantic_search('vehicle at gate') returns a vehicle event located at Main Gate."""
    pipeline, _, _ = sim_run
    hits = pipeline.index.semantic_search("vehicle at gate", k=5)
    assert len(hits) > 0
    assert any(h["zone"] == "Main Gate" and h["vehicles"] > 0 for h in hits)


def test_invalid_empty_frame_and_malformed_vlm_json_handled_gracefully(tmp_path: Path) -> None:
    """Empty frame descriptions and malformed VLM JSON do not crash the pipeline."""
    vlm = VLMAnalyzer(mode="sim", cache_dir=tmp_path / "cache")

    empty_frame = _make_sim_frame(0, "2026-11-26T18:00:00", "Perimeter", "")
    analysis = vlm.analyze(empty_frame)
    assert analysis.description == ""
    assert analysis.objects == []
    assert analysis.persons == 0
    assert analysis.vehicles == 0
    assert analysis.is_unusual is False

    # Malformed VLM JSON string falls back safely.
    bad = parse_vlm_response("{not valid json!!!", fallback_description="fallback scene")
    assert bad.description == "fallback scene"
    assert bad.objects == []

    # Corrupted cache file is safely ignored by _read_cache.
    cache_file = tmp_path / "cache" / f"{empty_frame.frame_hash}.json"
    cache_file.parent.mkdir(parents=True, exist_ok=True)
    cache_file.write_text("{corrupt", encoding="utf-8")
    assert vlm._read_cache(empty_frame.frame_hash) is None


def test_low_battery_telemetry_alert(tmp_path: Path) -> None:
    """LOW_BATTERY fires MEDIUM at <=25% and HIGH at <=15%."""
    vlm = VLMAnalyzer(mode="sim")
    engine_med = RuleEngine(
        config=RuleConfig(low_battery_pct=25.0),
        sqlite_path=tmp_path / "bat1.db",
        alerts_log_path=tmp_path / "bat1.log",
    )
    f_med = _make_sim_frame(1, "2026-11-26T20:00:00", "Perimeter", "Clear perimeter.", battery_pct=20.0)
    alerts_med = engine_med.evaluate(f_med, vlm.analyze(f_med), [])
    engine_med.close()
    assert len(alerts_med) == 1
    assert alerts_med[0].rule_id == "LOW_BATTERY"
    assert alerts_med[0].severity == "MEDIUM"

    engine_high = RuleEngine(
        config=RuleConfig(low_battery_pct=25.0),
        sqlite_path=tmp_path / "bat2.db",
        alerts_log_path=tmp_path / "bat2.log",
    )
    f_high = _make_sim_frame(2, "2026-11-26T20:05:00", "Perimeter", "Clear perimeter.", battery_pct=12.0)
    alerts_high = engine_high.evaluate(f_high, vlm.analyze(f_high), [])
    engine_high.close()
    assert len(alerts_high) == 1
    assert alerts_high[0].rule_id == "LOW_BATTERY"
    assert alerts_high[0].severity == "HIGH"


def test_rolling_context_scalability_1000_frames() -> None:
    """Rolling context stays O(1) bounded across a 1,000-frame synthetic stream (time & memory)."""
    vlm = VLMAnalyzer(mode="sim")
    tracker = EntityTracker()
    ctx = RollingContext(mode="sim", update_every=10, recent_k=5)
    zones: tuple[ZoneName, ...] = ("Main Gate", "Driveway", "Garage", "Perimeter", "Backyard")
    base = datetime.fromisoformat("2026-11-26T18:00:00")

    tracemalloc.start()
    t0 = time.perf_counter()

    for i in range(1000):
        ts = (base + timedelta(seconds=i * 2)).isoformat()
        zone = zones[(i // 20) % len(zones)]
        if i % 50 == 0:
            desc = "A blue Ford F150 passes along the driveway."
        elif i % 75 == 0:
            desc = "A person in a dark hoodie walks near the main gate."
        else:
            desc = "Routine clear sweep; no people or vehicles observed."
        frame = _make_sim_frame(i, ts, zone, desc)
        analysis = vlm.analyze(frame)
        tracker.update(frame, analysis)
        ctx.add_frame(frame, analysis)

    ctx.flush()
    packet = ctx.build_context_packet(tracker)
    elapsed_sec = time.perf_counter() - t0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    peak_mb = peak_bytes / (1024 * 1024)
    print(f"\n[1,000-frame scalability] elapsed={elapsed_sec:.3f}s, peak_mem={peak_mb:.2f}MB, packet_chars={len(packet)}")

    assert len(ctx.recent_frames) == 5
    assert len(ctx.rolling_summary) < 1500
    assert len(packet) < 4000
    assert elapsed_sec < 5.0
    assert peak_mb < 50.0


def test_agent_qa_and_hierarchical_summary(sim_run) -> None:
    """Agent Q&A and hierarchical video summarizer return grounded answers in sim mode."""
    pipeline, _, _ = sim_run
    truck_ans = pipeline.agent.ask("show all truck events")
    assert "2 distinct visit" in truck_ans
    assert "Ford F150" in truck_ans

    gate_ans = pipeline.agent.ask("was anyone at the gate after midnight?")
    assert "Yes" in gate_ans
    assert "00:01" in gate_ans

    summary = summarize_video(
        frames=pipeline.index.list_all_frames(),
        alerts=pipeline.rule_engine.list_alerts(),
        mode="sim",
    )
    assert "Ford F150" in summary.one_sentence
    assert len(summary.chunk_summaries) >= 4
