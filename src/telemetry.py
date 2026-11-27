"""Telemetry models, patrol route definitions, and synthetic telemetry generation."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Literal

from pydantic import BaseModel, Field

ZoneName = Literal["Main Gate", "Garage", "Driveway", "Perimeter", "Backyard"]

ZONE_ORDER: tuple[ZoneName, ...] = (
    "Main Gate",
    "Driveway",
    "Garage",
    "Perimeter",
    "Backyard",
)

# Representative fixed-property GPS coordinates (lat, lon, default_altitude_m) per zone.
ZONE_WAYPOINTS: dict[ZoneName, tuple[float, float, float]] = {
    "Main Gate": (37.42200, -122.08400, 18.0),
    "Driveway": (37.42225, -122.08375, 20.0),
    "Garage": (37.42245, -122.08355, 16.0),
    "Perimeter": (37.42280, -122.08310, 25.0),
    "Backyard": (37.42260, -122.08420, 22.0),
}


class Telemetry(BaseModel):
    """Single drone telemetry sample aligned to a video frame."""

    timestamp: str = Field(..., description="ISO-8601 timestamp for the sample.")
    frame_id: int = Field(..., ge=0, description="Zero-based sequential frame index.")
    lat: float = Field(..., description="Drone latitude in decimal degrees.")
    lon: float = Field(..., description="Drone longitude in decimal degrees.")
    altitude_m: float = Field(..., ge=0.0, description="Altitude above ground in meters.")
    zone: ZoneName = Field(..., description="Named property zone under observation.")
    battery_pct: float = Field(..., ge=0.0, le=100.0, description="Remaining battery percentage.")


def make_telemetry_point(
    frame_id: int,
    timestamp: datetime | str,
    zone: ZoneName,
    battery_pct: float,
    jitter_index: int = 0,
) -> Telemetry:
    """Build a Telemetry record at a zone waypoint with slight deterministic patrol drift."""
    lat, lon, alt = ZONE_WAYPOINTS[zone]
    # Small deterministic offset (~1-3 meters) to simulate realistic hover/patrol movement.
    offset = ((jitter_index % 5) - 2) * 0.00001
    ts_str = timestamp.isoformat() if isinstance(timestamp, datetime) else timestamp
    return Telemetry(
        timestamp=ts_str,
        frame_id=frame_id,
        lat=round(lat + offset, 6),
        lon=round(lon - offset, 6),
        altitude_m=round(alt + ((jitter_index % 3) - 1) * 0.5, 1),
        zone=zone,
        battery_pct=round(max(5.0, min(100.0, battery_pct)), 1),
    )


def generate_patrol_telemetry(
    num_frames: int,
    start_time: datetime,
    step_seconds: float = 2.0,
    zones: tuple[ZoneName, ...] = ZONE_ORDER,
    start_battery_pct: float = 98.0,
    battery_drain_per_frame: float = 0.25,
) -> list[Telemetry]:
    """Generate synthetic telemetry following a fixed patrol route across property zones."""
    if num_frames <= 0:
        return []

    records: list[Telemetry] = []
    frames_per_zone = max(1, num_frames // len(zones))

    for i in range(num_frames):
        zone_idx = min(len(zones) - 1, i // frames_per_zone)
        zone = zones[zone_idx]
        ts = start_time + timedelta(seconds=i * step_seconds)
        battery = start_battery_pct - i * battery_drain_per_frame
        records.append(
            make_telemetry_point(
                frame_id=i,
                timestamp=ts,
                zone=zone,
                battery_pct=battery,
                jitter_index=i,
            )
        )
    return records
