"""End-to-end streaming patrol ingestion pipeline: Frame -> VLM -> Tracker -> Index -> Rules -> Agent."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Iterable

import yaml
from pydantic import BaseModel, Field

from src.agent import SecurityAnalystAgent
from src.index import EventIndex
from src.rules import Alert, RuleEngine, format_event_logs
from src.summarizer import RollingContext
from src.tracker import EntityTracker
from src.video import Frame, load_frames
from src.vlm import VLMAnalyzer


class PipelineResult(BaseModel):
    """Summary of a completed streaming patrol ingestion run."""

    mode: str
    frames_processed: int
    alerts: list[Alert] = Field(default_factory=list)
    recommendations: list[str] = Field(default_factory=list)
    event_logs: list[str] = Field(default_factory=list)
    rolling_summary: str = ""
    tracker_summary: list[str] = Field(default_factory=list)


def load_config(config_path: str | Path = "config.yaml") -> dict[str, Any]:
    """Load YAML configuration with sensible defaults."""
    path = Path(config_path)
    if not path.exists():
        return {}
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


class PatrolPipeline:
    """Streams frames through VLM, entity tracking, hybrid indexing, rules, and rolling context."""

    def __init__(
        self,
        mode: str = "sim",
        config_path: str | Path = "config.yaml",
        sqlite_path: str | Path | None = None,
        chroma_dir: str | Path | None = None,
        alerts_log_path: str | Path | None = None,
        events_log_path: str | Path | None = None,
        rolling_update_every: int = 10,
        recent_k: int = 5,
    ) -> None:
        self.cfg = load_config(config_path)
        self.mode = mode
        self.config_path = Path(config_path)

        storage_cfg = self.cfg.get("storage", {})
        vlm_cfg = self.cfg.get("vlm", {})

        self.sqlite_path = Path(sqlite_path or storage_cfg.get("sqlite_path", "data/index/events.db"))
        self.chroma_dir = (
            Path(chroma_dir)
            if chroma_dir is not None
            else Path(storage_cfg.get("chroma_dir", "data/index/chroma"))
        )
        self.alerts_log_path = Path(alerts_log_path or storage_cfg.get("alerts_log_path", "data/index/alerts.log"))
        self.events_log_path = Path(events_log_path or storage_cfg.get("events_log_path", "data/index/events.log"))

        self.vlm = VLMAnalyzer(
            mode=mode,
            model=vlm_cfg.get("model", "gemini-2.5-flash"),
            cache_dir=vlm_cfg.get("cache_dir", "data/cache/vlm"),
            max_retries=int(vlm_cfg.get("max_retries", 5)),
            base_backoff_sec=float(vlm_cfg.get("base_backoff_sec", 1.0)),
        )
        self.tracker = EntityTracker()
        self.index = EventIndex(
            sqlite_path=self.sqlite_path,
            chroma_dir=self.chroma_dir,
            mode=mode,
        )
        self.rule_engine = RuleEngine(
            config_path=self.config_path,
            sqlite_path=self.sqlite_path,
            alerts_log_path=self.alerts_log_path,
        )
        self.context = RollingContext(
            mode=mode,
            update_every=rolling_update_every,
            recent_k=recent_k,
            model=vlm_cfg.get("model", "gemini-2.5-flash"),
        )
        self.agent = SecurityAnalystAgent(
            index=self.index,
            rule_engine=self.rule_engine,
            mode=mode,
            model=vlm_cfg.get("model", "gemini-2.5-flash"),
        )

    def reset_outputs(self) -> None:
        """Clear prior alerts and log files before a fresh patrol run."""
        self.index.conn.execute("DELETE FROM frames")
        self.index.conn.execute("DELETE FROM frames_fts")
        self.index.conn.commit()
        if self.rule_engine._conn is not None:
            self.rule_engine._conn.execute("DELETE FROM alerts")
            self.rule_engine._conn.commit()
        for p in (self.alerts_log_path, self.events_log_path):
            if p.exists():
                p.unlink()

    def process_stream(
        self,
        frames: Iterable[Frame],
        reset: bool = True,
        verbose: bool = False,
    ) -> PipelineResult:
        """Process frames strictly one-by-one without holding all frames in LLM context."""
        if reset:
            self.reset_outputs()

        all_alerts: list[Alert] = []
        recommendations: list[str] = []
        all_logs: list[str] = []
        count = 0

        self.events_log_path.parent.mkdir(parents=True, exist_ok=True)
        with self.events_log_path.open("a", encoding="utf-8") as log_fh:
            for frame in frames:
                count += 1
                analysis = self.vlm.analyze(frame)
                touched_tracks = self.tracker.update(frame, analysis)
                self.index.add_frame(frame, analysis)
                self.context.add_frame(frame, analysis)

                frame_logs = format_event_logs(frame, analysis)
                for line in frame_logs:
                    all_logs.append(line)
                    log_fh.write(line + "\n")

                new_alerts = self.rule_engine.evaluate(frame, analysis, touched_tracks)
                for alert in new_alerts:
                    all_alerts.append(alert)
                    ctx_packet = self.context.build_context_packet(self.tracker)
                    rec = self.agent.recommend_action(alert, ctx_packet)
                    recommendations.append(rec)
                    if verbose:
                        print(f"[{alert.severity}] {alert.rule_id}: {alert.message}")
                        print(f"  -> Recommended action: {rec}")

        final_rolling = self.context.flush()
        return PipelineResult(
            mode=self.mode,
            frames_processed=count,
            alerts=all_alerts,
            recommendations=recommendations,
            event_logs=all_logs,
            rolling_summary=final_rolling,
            tracker_summary=self.tracker.summary_lines(),
        )

    def run(
        self,
        video_path: str | Path | None = None,
        scenario_path: str | Path | None = None,
        sample_fps: float | None = None,
        reset: bool = True,
        verbose: bool = False,
    ) -> PipelineResult:
        """Load frames for the configured mode and stream them through the pipeline."""
        video_cfg = self.cfg.get("video", {})
        frames = load_frames(
            mode=self.mode,
            video_path=video_path,
            scenario_path=scenario_path or video_cfg.get("scenario_path", "data/scenario.json"),
            sample_fps=sample_fps or float(video_cfg.get("sample_fps", 0.5)),
        )
        return self.process_stream(frames, reset=reset, verbose=verbose)

    def close(self) -> None:
        """Close underlying SQLite connections."""
        self.index.close()
        self.rule_engine.close()
