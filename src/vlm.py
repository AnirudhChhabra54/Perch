"""VLM frame analysis with Gemini 2.5 Flash, disk hash caching, backoff retries, and sim mode."""

from __future__ import annotations

import os
import random
import re
import time
from pathlib import Path

from dotenv import load_dotenv
from pydantic import BaseModel, Field

from src.video import Frame

load_dotenv()

SECURITY_SYSTEM_PROMPT = """You are a drone security analyst inspecting a single frame from an automated property patrol.
Return ONLY valid JSON matching the requested schema.
Focus on security-relevant details:
- Vehicles: exact color, make/model if recognizable (e.g., "Ford F150", "delivery van", "sedan"), and count.
- Persons: clothing/color if visible and behavior (walking, loitering, pacing, running, delivering, standing).
- Activities: concise action verbs/phrases observed in the frame.
- persons: total number of people visible (integer).
- vehicles: total number of vehicles visible (integer).
- is_unusual: true if there is loitering, prowling, suspicious nighttime movement, or unexpected entry; false for normal/empty scenes."""


class DetectedObject(BaseModel):
    """Single detected entity class/instance group in a frame."""

    type: str = Field(..., description="Object category, e.g. person, truck, sedan, van.")
    color: str = Field(default="", description="Primary color if visible.")
    make_model: str = Field(default="", description="Vehicle make/model or person descriptor.")
    count: int = Field(default=1, ge=1, description="Number of matching objects in the frame.")


class FrameAnalysis(BaseModel):
    """Validated structured observation produced by the VLM or sim analyzer."""

    description: str = Field(..., description="Concise security-focused scene description.")
    objects: list[DetectedObject] = Field(default_factory=list)
    activities: list[str] = Field(default_factory=list)
    persons: int = Field(default=0, ge=0)
    vehicles: int = Field(default=0, ge=0)
    is_unusual: bool = Field(default=False)


def parse_vlm_response(raw_text: str, fallback_description: str = "") -> FrameAnalysis:
    """Validate raw VLM JSON into FrameAnalysis, falling back gracefully if malformed."""
    try:
        cleaned = raw_text.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
        return FrameAnalysis.model_validate_json(cleaned)
    except Exception:  # noqa: BLE001
        return FrameAnalysis(
            description=fallback_description or "Unparseable VLM response; fallback empty analysis.",
            objects=[],
            activities=[],
            persons=0,
            vehicles=0,
            is_unusual=False,
        )


def _is_retryable_error(exc: Exception) -> bool:
    """Return True if an API exception looks like a rate limit or transient server error."""
    msg = str(exc).lower()
    retry_tokens = ("429", "rate", "quota", "resource_exhausted", "503", "500", "timeout", "unavailable")
    return any(token in msg for token in retry_tokens)


def analyze_frame_sim(frame: Frame) -> FrameAnalysis:
    """Deterministically parse a text-described sim frame into a FrameAnalysis without API calls."""
    text = (frame.description or "").strip()
    low = text.lower()

    objects: list[DetectedObject] = []
    activities: list[str] = []

    # Vehicle extraction patterns tailored to security descriptions.
    vehicle_patterns: list[tuple[str, str, str, str]] = [
        (r"\bblue\s+ford\s+f-?150\b", "truck", "blue", "Ford F150"),
        (r"\bbrown\s+delivery\s+van\b", "van", "brown", "delivery van"),
        (r"\bwhite\s+sedan\b", "sedan", "white", "sedan"),
    ]
    matched_vehicle_spans = False
    for pattern, vtype, color, make_model in vehicle_patterns:
        if re.search(pattern, low):
            objects.append(DetectedObject(type=vtype, color=color, make_model=make_model, count=1))
            matched_vehicle_spans = True

    if not matched_vehicle_spans:
        generic_vehicle = re.search(
            r"\b(black|white|red|blue|silver|gray|grey|green|brown)?\s*(truck|pickup|sedan|suv|van|car|motorcycle)\b",
            low,
        )
        if generic_vehicle and "no vehicles" not in low:
            color = (generic_vehicle.group(1) or "").strip()
            vtype = generic_vehicle.group(2).strip()
            objects.append(DetectedObject(type=vtype, color=color, make_model=vtype, count=1))

    # Person extraction (guard against negations like "no people" or "no pedestrians").
    has_no_person = bool(re.search(r"\bno\s+(people|persons|pedestrians|movement)\b", low))
    has_person = (
        not has_no_person
        and bool(re.search(r"\b(person|courier|pedestrian|man|woman|individual)\b", low))
        and "without anyone" not in low
    )
    if has_person:
        clothing_match = re.search(r"\b(dark|black|red|blue|gray|grey|white)\s+(hoodie|jacket|coat|shirt)\b", low)
        color = clothing_match.group(1) if clothing_match else ""
        descriptor = f"{clothing_match.group(1)} {clothing_match.group(2)}" if clothing_match else (
            "courier" if "courier" in low else "pedestrian"
        )
        objects.append(DetectedObject(type="person", color=color, make_model=descriptor, count=1))

    # Activity keywords.
    activity_map: list[tuple[str, str]] = [
        (r"\bloiter\w*|\blinger\w*", "loitering"),
        (r"\bpacing\b", "pacing"),
        (r"\bpeering\b", "peering"),
        (r"\brunning\b", "running"),
        (r"\bwalking\b|\bwalks\b", "walking"),
        (r"\bentering\b|\benters\b|\bpasses through\b", "entering"),
        (r"\bexiting\b|\bexits\b|\bdeparts\b", "exiting"),
        (r"\brevers\w*|\bbacks down\b", "reversing"),
        (r"\bidl\w*", "idling"),
        (r"\bparked\b", "parked"),
        (r"\bparcel\b|\bpackage\b|\bcourier\b", "delivering"),
        (r"\bcreeps\b|\bdriving\b|\bdrives\b", "driving"),
    ]
    for pattern, label in activity_map:
        if re.search(pattern, low) and label not in activities:
            activities.append(label)

    persons = sum(o.count for o in objects if o.type == "person")
    vehicles = sum(o.count for o in objects if o.type != "person")

    # Determine unusual flag from behavior or late-night active movement.
    hour = int(frame.timestamp.split("T")[1][:2]) if "T" in frame.timestamp else 12
    after_hours = hour >= 22 or hour < 6
    suspicious_behavior = any(a in activities for a in ("loitering", "pacing", "peering", "running"))
    dimmed_lights = "headlights dimmed" in low or "creeps" in low
    active_after_hours = after_hours and (persons > 0 or (vehicles > 0 and "parked" not in activities))
    is_unusual = suspicious_behavior or dimmed_lights or active_after_hours

    return FrameAnalysis(
        description=text,
        objects=objects,
        activities=activities,
        persons=persons,
        vehicles=vehicles,
        is_unusual=is_unusual,
    )


class VLMAnalyzer:
    """Analyze patrol frames via Gemini 2.5 Flash (live) or deterministic parser (sim)."""

    def __init__(
        self,
        mode: str = "sim",
        model: str = "gemini-2.5-flash",
        cache_dir: str | Path = "data/cache/vlm",
        max_retries: int = 5,
        base_backoff_sec: float = 1.0,
        api_key: str | None = None,
    ) -> None:
        self.mode = mode
        self.model = model
        self.cache_dir = Path(cache_dir)
        self.max_retries = max_retries
        self.base_backoff_sec = base_backoff_sec
        self._api_key = api_key or os.getenv("GEMINI_API_KEY")
        self._client = None

    def _cache_path(self, frame_hash: str) -> Path:
        return self.cache_dir / f"{frame_hash}.json"

    def _read_cache(self, frame_hash: str) -> FrameAnalysis | None:
        if not frame_hash:
            return None
        path = self._cache_path(frame_hash)
        if path.exists():
            try:
                return FrameAnalysis.model_validate_json(path.read_text(encoding="utf-8"))
            except Exception:  # noqa: BLE001
                return None
        return None

    def _write_cache(self, frame_hash: str, analysis: FrameAnalysis) -> None:
        if not frame_hash:
            return
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._cache_path(frame_hash).write_text(analysis.model_dump_json(indent=2), encoding="utf-8")

    def _get_client(self):
        if self._client is None:
            if not self._api_key:
                raise RuntimeError("GEMINI_API_KEY is not set. Add it to .env for live mode.")
            from google import genai

            self._client = genai.Client(api_key=self._api_key)
        return self._client

    def _call_gemini_live(self, frame: Frame) -> FrameAnalysis:
        if frame.image is None:
            raise ValueError(f"Frame {frame.frame_id} has no image bytes for live VLM analysis.")

        from google.genai import types

        client = self._get_client()
        user_prompt = (
            f"Timestamp: {frame.timestamp}\n"
            f"Property Zone: {frame.telemetry.zone}\n"
            f"Altitude: {frame.telemetry.altitude_m}m\n"
            "Analyze this drone patrol frame for security events and return strict JSON."
        )
        image_part = types.Part.from_bytes(data=frame.image, mime_type="image/jpeg")

        last_err: Exception | None = None
        for attempt in range(self.max_retries):
            try:
                response = client.models.generate_content(
                    model=self.model,
                    contents=[image_part, user_prompt],
                    config=types.GenerateContentConfig(
                        system_instruction=SECURITY_SYSTEM_PROMPT,
                        response_mime_type="application/json",
                        response_schema=FrameAnalysis,
                        temperature=0.1,
                    ),
                )
                return parse_vlm_response(response.text or "", fallback_description=frame.description or "")
            except Exception as exc:  # noqa: BLE001
                last_err = exc
                if attempt == self.max_retries - 1 or not _is_retryable_error(exc):
                    raise
                sleep_sec = self.base_backoff_sec * (2**attempt) + random.uniform(0.0, 0.5)
                time.sleep(sleep_sec)

        raise RuntimeError(f"Gemini VLM failed after {self.max_retries} attempts: {last_err}")

    def analyze(self, frame: Frame) -> FrameAnalysis:
        """Analyze a single frame, using disk cache in live mode and deterministic parsing in sim mode."""
        if self.mode == "sim":
            return analyze_frame_sim(frame)

        cached = self._read_cache(frame.frame_hash)
        if cached is not None:
            return cached

        analysis = self._call_gemini_live(frame)
        self._write_cache(frame.frame_hash, analysis)
        return analysis
