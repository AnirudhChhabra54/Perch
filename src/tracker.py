"""Lightweight cross-frame entity tracker by (type, color, make_model), zone, and time gap."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

from src.video import Frame
from src.vlm import DetectedObject, FrameAnalysis


def make_entity_signature(obj: DetectedObject) -> tuple[str, str]:
    """Return a normalized (entity_key, display_label) pair for an observed object."""
    obj_type = obj.type.strip().lower()
    color = obj.color.strip().lower()
    make = obj.make_model.strip()
    make_low = make.lower()

    if obj_type == "person":
        # Group recurring person sightings by clothing descriptor when available.
        descriptor = make_low if make_low and make_low not in ("pedestrian", "person") else color
        key = f"person|{descriptor}".strip("|")
        label = f"person ({descriptor})" if descriptor else "person"
        return key, label

    key = f"{obj_type}|{color}|{make_low}"
    parts = [p for p in (color, make if make else obj_type) if p]
    label = " ".join(parts)
    # Avoid duplicated words like "white sedan sedan" or "brown delivery van".
    return key, label


class EntityTrack(BaseModel):
    """Tracked state for a recurring vehicle or person across patrol frames."""

    entity_key: str
    label: str
    entity_type: str
    first_seen: str
    last_seen: str
    frame_ids: list[int] = Field(default_factory=list)
    zones: list[str] = Field(default_factory=list)
    entries: int = Field(default=1, ge=1, description="Distinct visits separated by entry_gap_sec.")
    zone_entries: dict[str, int] = Field(default_factory=dict)
    consecutive_frames: int = Field(default=1, ge=1)
    max_consecutive_frames: int = Field(default=1, ge=1)
    current_dwell_sec: float = Field(default=0.0, ge=0.0)
    loiter_duration_sec: float = Field(default=0.0, ge=0.0)
    last_zone: str = ""
    _last_zone_seen_ts: dict[str, str] = {}


class EntityTracker:
    """Tracks recurring entities, visit counts, and loiter duration across frames."""

    def __init__(
        self,
        entry_gap_sec: float = 300.0,
        consecutive_gap_sec: float = 60.0,
    ) -> None:
        self.entry_gap_sec = entry_gap_sec
        self.consecutive_gap_sec = consecutive_gap_sec
        self._tracks: dict[str, EntityTrack] = {}
        self._last_zone_ts: dict[tuple[str, str], datetime] = {}

    def update(self, frame: Frame, analysis: FrameAnalysis) -> list[EntityTrack]:
        """Update entity tracks with all objects detected in a frame and return touched tracks."""
        now = datetime.fromisoformat(frame.timestamp)
        zone = frame.telemetry.zone
        touched: list[EntityTrack] = []
        seen_keys_in_frame: set[str] = set()

        for obj in analysis.objects:
            key, label = make_entity_signature(obj)
            if key in seen_keys_in_frame:
                continue
            seen_keys_in_frame.add(key)

            track = self._tracks.get(key)
            if track is None:
                track = EntityTrack(
                    entity_key=key,
                    label=label,
                    entity_type=obj.type.strip().lower(),
                    first_seen=frame.timestamp,
                    last_seen=frame.timestamp,
                    frame_ids=[frame.frame_id],
                    zones=[zone],
                    entries=1,
                    zone_entries={zone: 1},
                    consecutive_frames=1,
                    max_consecutive_frames=1,
                    current_dwell_sec=0.0,
                    loiter_duration_sec=0.0,
                    last_zone=zone,
                )
                self._tracks[key] = track
                self._last_zone_ts[(key, zone)] = now
                touched.append(track)
                continue

            prev_ts = datetime.fromisoformat(track.last_seen)
            delta_sec = max(0.0, (now - prev_ts).total_seconds())

            # Count a new overall visit if separated by more than entry_gap_sec.
            if delta_sec > self.entry_gap_sec:
                track.entries += 1

            # Count a new zone visit if first time in zone or separated by entry_gap_sec.
            prev_zone_ts = self._last_zone_ts.get((key, zone))
            if prev_zone_ts is None or (now - prev_zone_ts).total_seconds() > self.entry_gap_sec:
                track.zone_entries[zone] = track.zone_entries.get(zone, 0) + 1
            self._last_zone_ts[(key, zone)] = now

            # Track consecutive frames & dwell/loiter duration in the same zone.
            if zone == track.last_zone and delta_sec <= self.consecutive_gap_sec:
                track.consecutive_frames += 1
                track.current_dwell_sec += delta_sec
            else:
                track.consecutive_frames = 1
                track.current_dwell_sec = 0.0

            track.max_consecutive_frames = max(track.max_consecutive_frames, track.consecutive_frames)
            track.loiter_duration_sec = max(track.loiter_duration_sec, track.current_dwell_sec)
            track.last_seen = frame.timestamp
            track.last_zone = zone
            track.frame_ids.append(frame.frame_id)
            if zone not in track.zones:
                track.zones.append(zone)
            touched.append(track)

        return touched

    def all_tracks(self) -> list[EntityTrack]:
        """Return all tracked entities ordered by first_seen."""
        return sorted(self._tracks.values(), key=lambda t: t.first_seen)

    def find_tracks(self, query: str) -> list[EntityTrack]:
        """Find tracks whose label or key matches all whitespace-separated query tokens."""
        tokens = [tok for tok in query.lower().split() if tok]
        results: list[EntityTrack] = []
        for track in self._tracks.values():
            haystack = f"{track.label} {track.entity_key}".lower()
            if all(tok in haystack for tok in tokens):
                results.append(track)
        return results

    def summary_lines(self) -> list[str]:
        """Format human-readable entity tracking summaries."""
        lines: list[str] = []
        for t in self.all_tracks():
            extra = (
                f", max_loiter={int(t.loiter_duration_sec)}s ({t.max_consecutive_frames} consecutive frames)"
                if t.entity_type == "person"
                else f", zone_entries={t.zone_entries}"
            )
            lines.append(
                f"{t.label}: {t.entries} entries, {len(t.frame_ids)} frames "
                f"(first={t.first_seen}, last={t.last_seen}{extra})"
            )
        return lines
