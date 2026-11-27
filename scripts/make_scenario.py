"""Generate a deterministic ~60-frame simulated security patrol scenario (data/scenario.json)."""

from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

# Allow running directly as `python3 scripts/make_scenario.py`.
REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.telemetry import ZoneName, make_telemetry_point
from src.video import compute_frame_hash


def build_scenario_frames() -> list[dict[str, Any]]:
    """Build a 60-frame simulated patrol spanning afternoon/evening to after midnight.

    Key embedded events:
    - 15:00: Delivery van at Main Gate / Driveway.
    - Throughout: White sedan parked in the Garage.
    - 19:31 & 22:16: Blue Ford F150 entering the Driveway twice at different times.
    - 20:10-20:13: Empty/normal perimeter and backyard stretch.
    - 00:01:00-00:02:40: Person loitering at Main Gate for 6 consecutive frames.
    """
    # Each tuple: (timestamp_iso, zone, description)
    events: list[tuple[str, ZoneName, str]] = []

    def add_segment(
        start_iso: str,
        step_sec: int,
        items: list[tuple[ZoneName, str]],
    ) -> None:
        base = datetime.fromisoformat(start_iso)
        for offset, (zone, desc) in enumerate(items):
            ts = (base + timedelta(seconds=offset * step_sec)).isoformat()
            events.append((ts, zone, desc))

    # 1. Afternoon check around 15:00 (10 frames: 0-9) - Delivery van + white sedan in garage
    add_segment(
        "2026-11-26T15:00:00",
        20,
        [
            ("Main Gate", "Clear afternoon view of the main gate; a brown delivery van is pulling up to the intercom."),
            ("Main Gate", "The brown delivery van passes through the open main gate onto the property."),
            ("Driveway", "The brown delivery van drives up the driveway and slows near the front porch."),
            ("Driveway", "The brown delivery van is parked on the driveway; a courier walks toward the porch with a parcel."),
            ("Driveway", "The courier returns to the brown delivery van after leaving a package by the door."),
            ("Garage", "Open garage bay shows a white sedan parked neatly inside; no people nearby."),
            ("Garage", "White sedan remains parked stationary inside the garage; tools and shelves undisturbed."),
            ("Driveway", "The brown delivery van reverses and heads back down the driveway toward the exit."),
            ("Main Gate", "The brown delivery van exits through the main gate and merges onto the street."),
            ("Perimeter", "Afternoon sweep of the east perimeter fence; clear and unobstructed."),
        ],
    )

    # 2. Evening patrol around 19:30 (12 frames: 10-21) - Blue Ford F150 #1 + white sedan
    add_segment(
        "2026-11-26T19:30:00",
        20,
        [
            ("Main Gate", "Dusk lighting at the main gate; exterior lamps on, gate closed, street quiet."),
            ("Main Gate", "A blue Ford F150 pickup truck approaches the main gate with headlights on."),
            ("Driveway", "The blue Ford F150 enters the driveway slowly from the main gate."),
            ("Driveway", "The blue Ford F150 drives midway up the driveway and pauses briefly."),
            ("Driveway", "The blue Ford F150 stops near the turnaround area in the driveway; engine idling."),
            ("Garage", "Garage exterior and interior view: the white sedan is parked inside; garage door half-lit."),
            ("Driveway", "The blue Ford F150 reverses out of the turnaround and exits down the driveway."),
            ("Main Gate", "The blue Ford F150 departs through the main gate onto the road."),
            ("Backyard", "Evening scan of the backyard lawn and patio; patio furniture orderly, no movement."),
            ("Backyard", "Backyard pool deck and garden path are empty and well-lit."),
            ("Perimeter", "North perimeter fence line is intact with no people or vehicles outside."),
            ("Perimeter", "West perimeter hedge and side gate are closed and clear."),
        ],
    )

    # 3. Empty / normal evening stretch around 20:10 (10 frames: 22-31)
    add_segment(
        "2026-11-26T20:10:00",
        20,
        [
            ("Perimeter", "Routine evening sweep along the north perimeter; empty and normal."),
            ("Perimeter", "South perimeter fence is clear; no activity detected."),
            ("Backyard", "Backyard grass and deck are completely empty under porch lights."),
            ("Backyard", "Backyard shed door is closed and locked; no movement."),
            ("Driveway", "Driveway is empty; security floodlights illuminate clean pavement."),
            ("Main Gate", "Main gate is closed and secure; no vehicles or pedestrians in sight."),
            ("Main Gate", "Main gate roadway is quiet and empty."),
            ("Garage", "Garage area is quiet; the white sedan remains parked inside the garage."),
            ("Perimeter", "East perimeter tree line is still; normal baseline conditions."),
            ("Backyard", "Final evening backyard pass; all clear and normal."),
        ],
    )

    # 4. Late-night patrol around 22:15 (12 frames: 32-43) - Blue Ford F150 #2 (after hours)
    add_segment(
        "2026-11-26T22:15:00",
        20,
        [
            ("Main Gate", "Nighttime view of the main gate; roadway quiet under streetlight."),
            ("Main Gate", "A blue Ford F150 pickup truck returns and pulls up to the main gate."),
            ("Driveway", "The blue Ford F150 enters the driveway a second time with headlights dimmed."),
            ("Driveway", "The blue Ford F150 creeps slowly up the driveway toward the garage apron."),
            ("Driveway", "The blue Ford F150 idles in the driveway for a moment without anyone exiting."),
            ("Garage", "Night view of the garage; the white sedan is still parked inside, lights off."),
            ("Driveway", "The blue Ford F150 backs down the driveway toward the main gate."),
            ("Main Gate", "The blue Ford F150 exits the main gate and drives away westbound."),
            ("Perimeter", "Late-night check of the north perimeter fence; dark and quiet."),
            ("Perimeter", "West perimeter walkway is clear; no motion observed."),
            ("Backyard", "Backyard patio and lawn are dark and empty."),
            ("Backyard", "Rear fence gate is closed; no signs of disturbance."),
        ],
    )

    # 5. After-midnight patrol around 00:00-00:05 (16 frames: 44-59) - Loitering person at 00:01 (6 frames)
    add_segment(
        "2026-11-27T00:00:00",
        20,
        [
            ("Perimeter", "Midnight patrol begins along the east perimeter; all quiet."),
            ("Driveway", "Driveway is empty at midnight under motion-sensor lights."),
            ("Main Gate", "Main gate is closed; shadows along the sidewalk."),
            # 00:01:00 -> 00:02:40 (6 consecutive frames at Main Gate)
            ("Main Gate", "A person in a dark hoodie is standing outside the main gate looking onto the property."),
            ("Main Gate", "The same person in a dark hoodie remains loitering at the main gate, pacing near the keypad."),
            ("Main Gate", "The person in a dark hoodie continues loitering by the main gate, peering through the bars."),
            ("Main Gate", "The person in a dark hoodie is still lingering at the main gate and checking their phone."),
            ("Main Gate", "The person in a dark hoodie remains loitering near the main gate post, scanning the driveway."),
            ("Main Gate", "The person in a dark hoodie lingers at the main gate for a sixth frame before stepping back."),
            # Post-loitering sweep
            ("Main Gate", "The person walks away down the sidewalk; main gate entrance is now empty."),
            ("Driveway", "Post-incident check of the driveway; clear and no intrusion observed."),
            ("Garage", "Garage check after midnight; white sedan parked undisturbed inside."),
            ("Backyard", "Backyard scan shows no people or movement; doors closed."),
            ("Perimeter", "North perimeter fence check; intact and clear."),
            ("Perimeter", "South perimeter final check; all clear."),
            ("Main Gate", "Final hover over the main gate before returning to dock; area clear."),
        ],
    )

    assert len(events) == 60, f"Expected 60 frames, got {len(events)}"

    frames_out: list[dict[str, Any]] = []
    battery = 98.0
    for idx, (ts_iso, zone, desc) in enumerate(events):
        # Simulate recharge between patrol shifts when a large time gap occurs.
        if idx > 0:
            prev_ts = datetime.fromisoformat(events[idx - 1][0])
            curr_ts = datetime.fromisoformat(ts_iso)
            if (curr_ts - prev_ts) > timedelta(minutes=15):
                battery = 98.0
            else:
                battery = max(20.0, battery - 0.8)

        telem = make_telemetry_point(
            frame_id=idx,
            timestamp=ts_iso,
            zone=zone,
            battery_pct=battery,
            jitter_index=idx,
        )
        frame_hash = compute_frame_hash(description=desc, frame_id=idx)
        frames_out.append(
            {
                "frame_id": idx,
                "timestamp": ts_iso,
                "telemetry": telem.model_dump(),
                "description": desc,
                "frame_hash": frame_hash,
            }
        )

    return frames_out


def main() -> None:
    """Write the generated 60-frame scenario to data/scenario.json."""
    output_path = REPO_ROOT / "data" / "scenario.json"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    frames = build_scenario_frames()
    payload = {
        "scenario_name": "fixed_property_evening_to_midnight_patrol",
        "frame_count": len(frames),
        "frames": frames,
    }
    output_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {len(frames)} frames to {output_path}")


if __name__ == "__main__":
    main()
