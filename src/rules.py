"""Declarative streaming security rule engine, alert persistence, and event log formatting."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, time as dt_time
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, Field

from src.tracker import EntityTrack, make_entity_signature
from src.video import Frame
from src.vlm import FrameAnalysis

Severity = Literal["LOW", "MEDIUM", "HIGH"]


class Alert(BaseModel):
    """Structured security or telemetry safety alert emitted during streaming ingestion."""

    severity: Severity
    rule_id: str
    timestamp: str
    zone: str
    message: str
    evidence_frame_ids: list[int] = Field(default_factory=list)


class RuleConfig(BaseModel):
    """Declarative rule parameters loaded from config.yaml."""

    night_start: str = "22:00"
    night_end: str = "05:00"
    loiter_min_frames: int = Field(default=5, ge=2)
    repeat_vehicle_entries: int = Field(default=2, ge=2)
    low_battery_pct: float = Field(default=25.0, ge=0.0, le=100.0)
    cooldown_seconds: float = Field(default=300.0, ge=0.0)
    restricted_zones: list[str] = Field(default_factory=lambda: ["Main Gate", "Perimeter", "Backyard"])
    known_vehicles: list[str] = Field(default_factory=lambda: ["white sedan"])


def _parse_hhmm(hhmm: str) -> dt_time:
    hour, minute = hhmm.strip().split(":")
    return dt_time(int(hour), int(minute))


def is_night_time(ts_iso: str, night_start: str = "22:00", night_end: str = "05:00") -> bool:
    """Return True if the timestamp's local time falls within [night_start, night_end)."""
    t = datetime.fromisoformat(ts_iso).time()
    start = _parse_hhmm(night_start)
    end = _parse_hhmm(night_end)
    if start <= end:
        return start <= t < end
    # Wraps across midnight (e.g., 22:00 -> 05:00).
    return t >= start or t < end


def _hhmm_str(ts_iso: str) -> str:
    return datetime.fromisoformat(ts_iso).strftime("%H:%M")


def format_event_logs(frame: Frame, analysis: FrameAnalysis) -> list[str]:
    """Format concise human-readable sighting logs like 'Blue Ford F150 spotted at garage, 12:00.'"""
    hhmm = _hhmm_str(frame.timestamp)
    zone_lower = frame.telemetry.zone.lower()
    logs: list[str] = []
    for obj in analysis.objects:
        _, label = make_entity_signature(obj)
        pretty = label[0].upper() + label[1:] if label else "Object"
        logs.append(f"{pretty} spotted at {zone_lower}, {hhmm}.")
    return logs


def load_rule_config(config_path: str | Path = "config.yaml") -> RuleConfig:
    """Load the 'rules' section from config.yaml."""
    path = Path(config_path)
    if not path.exists():
        return RuleConfig()
    raw: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return RuleConfig.model_validate(raw.get("rules", {}))


class RuleEngine:
    """Streaming rule evaluator with cooldown deduplication, SQLite storage, and log output."""

    def __init__(
        self,
        config: RuleConfig | None = None,
        config_path: str | Path = "config.yaml",
        sqlite_path: str | Path | None = "data/index/events.db",
        alerts_log_path: str | Path | None = "data/index/alerts.log",
    ) -> None:
        self.config = config or load_rule_config(config_path)
        self.alerts_log_path = Path(alerts_log_path) if alerts_log_path else None
        self._last_fired: dict[tuple[str, str], datetime] = {}
        self._emitted: list[Alert] = []
        self._conn: sqlite3.Connection | None = None

        if sqlite_path is not None:
            db_path = Path(sqlite_path)
            db_path.parent.mkdir(parents=True, exist_ok=True)
            self._conn = sqlite3.connect(str(db_path))
            self._conn.row_factory = sqlite3.Row
            self._init_db()

    def _init_db(self) -> None:
        assert self._conn is not None
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS alerts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                severity TEXT NOT NULL,
                rule_id TEXT NOT NULL,
                ts TEXT NOT NULL,
                zone TEXT NOT NULL,
                message TEXT NOT NULL,
                evidence_frame_ids TEXT NOT NULL
            )
            """
        )
        self._conn.commit()

    def _is_known_vehicle(self, label: str) -> bool:
        low = label.lower()
        return any(known.lower() in low for known in self.config.known_vehicles)

    def _is_restricted_zone(self, zone: str) -> bool:
        return any(zone.lower() == z.lower() for z in self.config.restricted_zones)

    def _can_fire(self, dedup_key: tuple[str, str], now: datetime) -> bool:
        last = self._last_fired.get(dedup_key)
        if last is not None and (now - last).total_seconds() < self.config.cooldown_seconds:
            return False
        self._last_fired[dedup_key] = now
        return True

    def _persist_alert(self, alert: Alert) -> None:
        self._emitted.append(alert)
        if self._conn is not None:
            self._conn.execute(
                """
                INSERT INTO alerts (severity, rule_id, ts, zone, message, evidence_frame_ids)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    alert.severity,
                    alert.rule_id,
                    alert.timestamp,
                    alert.zone,
                    alert.message,
                    json.dumps(alert.evidence_frame_ids),
                ),
            )
            self._conn.commit()

        if self.alerts_log_path is not None:
            self.alerts_log_path.parent.mkdir(parents=True, exist_ok=True)
            line = (
                f"[{alert.severity}] {alert.rule_id} | {alert.timestamp} | {alert.zone} | "
                f"{alert.message} (frames={alert.evidence_frame_ids})\n"
            )
            with self.alerts_log_path.open("a", encoding="utf-8") as fh:
                fh.write(line)

    def evaluate(
        self,
        frame: Frame,
        analysis: FrameAnalysis,
        tracks: list[EntityTrack],
    ) -> list[Alert]:
        """Evaluate all rules on the current frame + tracks (streaming, no look-ahead)."""
        now = datetime.fromisoformat(frame.timestamp)
        hhmm = _hhmm_str(frame.timestamp)
        zone = frame.telemetry.zone
        night = is_night_time(frame.timestamp, self.config.night_start, self.config.night_end)
        new_alerts: list[Alert] = []

        def emit(dedup_key: tuple[str, str], alert: Alert) -> None:
            if self._can_fire(dedup_key, now):
                self._persist_alert(alert)
                new_alerts.append(alert)

        for track in tracks:
            is_person = track.entity_type == "person"

            # Rule 1: LOITERING_NIGHT — person in same zone >= N consecutive frames at night -> HIGH
            if (
                is_person
                and night
                and track.consecutive_frames >= self.config.loiter_min_frames
            ):
                evidence = track.frame_ids[-track.consecutive_frames :]
                emit(
                    ("LOITERING_NIGHT", f"{track.entity_key}:{zone}"),
                    Alert(
                        severity="HIGH",
                        rule_id="LOITERING_NIGHT",
                        timestamp=frame.timestamp,
                        zone=zone,
                        message=f"Person loitering at {zone.lower()}, {hhmm}",
                        evidence_frame_ids=evidence,
                    ),
                )

            # Rule 2: REPEAT_VEHICLE — same unknown vehicle enters property >= N times in a day -> MEDIUM
            if (
                not is_person
                and not self._is_known_vehicle(track.label)
                and track.entries >= self.config.repeat_vehicle_entries
            ):
                same_day_frames = [
                    fid for fid in track.frame_ids
                ]
                # Confirm first and current sighting fall within a 24h day window.
                first_ts = datetime.fromisoformat(track.first_seen)
                if (now - first_ts).total_seconds() <= 86400:
                    pretty = track.label[0].upper() + track.label[1:]
                    emit(
                        ("REPEAT_VEHICLE", track.entity_key),
                        Alert(
                            severity="MEDIUM",
                            rule_id="REPEAT_VEHICLE",
                            timestamp=frame.timestamp,
                            zone=zone,
                            message=f"{pretty} entered property {track.entries} times in a day at {zone.lower()}, {hhmm}",
                            evidence_frame_ids=same_day_frames[-6:],
                        ),
                    )

            # Rule 3: AFTER_HOURS_PERSON — any person in a restricted zone during night -> HIGH
            if is_person and night and self._is_restricted_zone(zone):
                emit(
                    ("AFTER_HOURS_PERSON", zone),
                    Alert(
                        severity="HIGH",
                        rule_id="AFTER_HOURS_PERSON",
                        timestamp=frame.timestamp,
                        zone=zone,
                        message=f"Person detected in restricted zone {zone.lower()}, {hhmm}",
                        evidence_frame_ids=[frame.frame_id],
                    ),
                )

            # Rule 4: UNKNOWN_VEHICLE_NIGHT — unrecognized active vehicle at night -> MEDIUM
            if (
                not is_person
                and night
                and not self._is_known_vehicle(track.label)
                and "parked" not in analysis.activities
            ):
                pretty = track.label[0].upper() + track.label[1:]
                emit(
                    ("UNKNOWN_VEHICLE_NIGHT", track.entity_key),
                    Alert(
                        severity="MEDIUM",
                        rule_id="UNKNOWN_VEHICLE_NIGHT",
                        timestamp=frame.timestamp,
                        zone=zone,
                        message=f"Unknown vehicle ({pretty}) at {zone.lower()}, {hhmm}",
                        evidence_frame_ids=[frame.frame_id],
                    ),
                )

        # Rule 5: LOW_BATTERY — drone telemetry safety alert
        if frame.telemetry.battery_pct <= self.config.low_battery_pct:
            sev: Severity = "HIGH" if frame.telemetry.battery_pct <= 15.0 else "MEDIUM"
            emit(
                ("LOW_BATTERY", "drone"),
                Alert(
                    severity=sev,
                    rule_id="LOW_BATTERY",
                    timestamp=frame.timestamp,
                    zone=zone,
                    message=f"Low drone battery ({frame.telemetry.battery_pct:.1f}%) at {zone.lower()}, {hhmm}",
                    evidence_frame_ids=[frame.frame_id],
                ),
            )

        return new_alerts

    def list_alerts(self) -> list[Alert]:
        """Return all alerts persisted in SQLite (or in-memory if no DB configured)."""
        if self._conn is None:
            return list(self._emitted)
        cur = self._conn.execute("SELECT * FROM alerts ORDER BY id ASC")
        return [
            Alert(
                severity=row["severity"],
                rule_id=row["rule_id"],
                timestamp=row["ts"],
                zone=row["zone"],
                message=row["message"],
                evidence_frame_ids=json.loads(row["evidence_frame_ids"]),
            )
            for row in cur.fetchall()
        ]

    def close(self) -> None:
        """Close the SQLite connection if open."""
        if self._conn is not None:
            self._conn.close()
