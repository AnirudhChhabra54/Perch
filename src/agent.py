"""LangGraph/LangChain security analyst agent with tools over the hybrid event index."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any, TypedDict

from dotenv import load_dotenv
from langchain_core.tools import BaseTool, tool
from langgraph.graph import END, START, StateGraph

from src.index import EventIndex
from src.rules import Alert, RuleEngine
from src.summarizer import _cached_gemini_text, summarize_video as build_video_summary

load_dotenv()


class AgentState(TypedDict):
    """State passed through the LangGraph analyst Q&A workflow."""

    question: str
    tool_calls: list[dict[str, Any]]
    tool_results: dict[str, Any]
    answer: str


def _parse_hhmm_window(text: str) -> tuple[str, str] | None:
    """Extract an HH:MM-HH:MM window or natural time phrase like 'after midnight'."""
    m = re.search(r"\b(\d{1,2}:\d{2})\s*[-to]+\s*(\d{1,2}:\d{2})\b", text.lower())
    if m:
        return m.group(1).zfill(5), m.group(2).zfill(5)
    if "after midnight" in text.lower() or "midnight" in text.lower():
        return "00:00", "05:00"
    if "afternoon" in text.lower():
        return "12:00", "17:59"
    if "evening" in text.lower():
        return "18:00", "21:59"
    if "night" in text.lower():
        return "22:00", "23:59"
    return None


def _filter_rows_by_hhmm(rows: list[dict[str, Any]], start_hhmm: str, end_hhmm: str) -> list[dict[str, Any]]:
    """Filter frame rows by HH:MM time-of-day (supports midnight wraparound)."""
    matched: list[dict[str, Any]] = []
    for row in rows:
        ts = row["ts"]
        hhmm = ts.split("T")[-1][:5] if "T" in ts else ts[:5]
        if start_hhmm <= end_hhmm:
            in_range = start_hhmm <= hhmm <= end_hhmm
        else:
            in_range = hhmm >= start_hhmm or hhmm <= end_hhmm
        if in_range:
            matched.append(row)
    return matched


class SecurityAnalystAgent:
    """LangGraph tool-calling agent for security Q&A and alert action recommendations."""

    def __init__(
        self,
        index: EventIndex,
        rule_engine: RuleEngine | None = None,
        mode: str = "sim",
        model: str = "gemini-2.5-flash",
        cache_dir: str | Path = "data/cache/llm",
        api_key: str | None = None,
    ) -> None:
        self.index = index
        self.rule_engine = rule_engine
        self.mode = mode
        self.model = model
        self.cache_dir = Path(cache_dir)
        self._api_key = api_key or os.getenv("GEMINI_API_KEY")

        self.tools: list[BaseTool] = self._build_tools()
        self._tool_map: dict[str, BaseTool] = {t.name: t for t in self.tools}
        self._graph = self._build_graph()

    def _get_alerts_list(self) -> list[Alert]:
        if self.rule_engine is not None:
            return self.rule_engine.list_alerts()
        return []

    def _build_tools(self) -> list[BaseTool]:
        index = self.index
        get_alerts_fn = self._get_alerts_list
        mode = self.mode
        model = self.model
        cache_dir = self.cache_dir

        @tool
        def query_by_time(start: str, end: str) -> str:
            """Query indexed frames within an ISO timestamp range or HH:MM time-of-day window."""
            if "T" in start and "T" in end:
                rows = index.query_by_time(start, end)
            else:
                rows = _filter_rows_by_hhmm(index.list_all_frames(), start, end)
            return json.dumps(rows)

        @tool
        def query_by_object(name: str) -> str:
            """Find all frames matching an object name, color, or make/model (e.g. 'truck', 'Ford F150')."""
            rows = index.query_by_object(name)
            return json.dumps(rows)

        @tool
        def count_events(name: str) -> str:
            """Count total matching frames and distinct visits for an object or entity name."""
            return json.dumps(index.count_entity(name))

        @tool
        def semantic_search(text: str, k: int = 5) -> str:
            """Run vector semantic search over frame descriptions for open-ended security queries."""
            return json.dumps(index.semantic_search(text, k=k))

        @tool
        def get_alerts() -> str:
            """Return all security and telemetry alerts raised during the patrol."""
            return json.dumps([a.model_dump() for a in get_alerts_fn()])

        @tool
        def summarize_video() -> str:
            """Return a one-sentence executive summary and chronological timeline of the patrol."""
            summary = build_video_summary(
                frames=index.list_all_frames(),
                alerts=get_alerts_fn(),
                mode=mode,
                model=model,
                cache_dir=cache_dir,
            )
            return summary.model_dump_json()

        return [
            query_by_time,
            query_by_object,
            count_events,
            semantic_search,
            get_alerts,
            summarize_video,
        ]

    def _plan_sim_tools(self, question: str) -> list[dict[str, Any]]:
        """Route a natural-language question to the appropriate LangChain tools in sim mode."""
        q = question.lower()
        calls: list[dict[str, Any]] = []

        if "alert" in q or "suspicious" in q or "loiter" in q or "incident" in q:
            calls.append({"name": "get_alerts", "args": {}})

        if "summar" in q or "overview" in q or "timeline" in q:
            calls.append({"name": "summarize_video", "args": {}})

        if "what objects" in q or "list objects" in q or "everything" in q or "all objects" in q:
            calls.append({"name": "summarize_video", "args": {}})
            calls.append({"name": "query_by_time", "args": {"start": "00:00", "end": "23:59"}})
            return calls

        # Check for specific objects / vehicles / people.
        object_terms = ["ford f150", "f150", "truck", "delivery van", "van", "white sedan", "sedan", "person", "courier"]
        matched_obj = next((term for term in object_terms if term in q), None)
        if matched_obj:
            calls.append({"name": "query_by_object", "args": {"name": matched_obj}})
            calls.append({"name": "count_events", "args": {"name": matched_obj}})

        # Check for time windows ("after midnight", "00:00-01:00", etc.).
        window = _parse_hhmm_window(q)
        if window:
            calls.append({"name": "query_by_time", "args": {"start": window[0], "end": window[1]}})
            if not any(c["name"] == "get_alerts" for c in calls):
                calls.append({"name": "get_alerts", "args": {}})

        if not calls:
            calls.append({"name": "semantic_search", "args": {"text": question, "k": 5}})
            calls.append({"name": "get_alerts", "args": {}})

        return calls

    def _synthesize_sim_answer(self, question: str, results: dict[str, Any]) -> str:
        """Synthesize a grounded, timestamped natural-language answer from tool outputs in sim mode."""
        q = question.lower()

        # Case 1: "what objects were in the video?"
        if "what objects" in q or "all objects" in q or "list objects" in q:
            all_rows: list[dict[str, Any]] = results.get("query_by_time", [])
            counts: dict[str, int] = {}
            zones_by_obj: dict[str, set[str]] = {}
            for row in all_rows:
                for obj in row.get("objects", []):
                    color = obj.get("color", "").strip()
                    name = (obj.get("make_model", "") or obj.get("type", "")).strip()
                    if obj.get("type") == "person":
                        label = f"person ({name})" if name and name != "person" else "person"
                    elif color and name and not name.lower().startswith(color.lower()):
                        label = f"{color} {name}"
                    else:
                        label = name or color
                    if not label:
                        continue
                    counts[label] = counts.get(label, 0) + 1
                    zones_by_obj.setdefault(label, set()).add(row["zone"])
            if not counts:
                return "No objects were detected in the indexed video."
            lines = ["Objects detected in the patrol video:"]
            for label, n in sorted(counts.items(), key=lambda kv: -kv[1]):
                z = ", ".join(sorted(zones_by_obj[label]))
                lines.append(f"- {label}: {n} frame(s) ({z})")
            return "\n".join(lines)

        # Case 2: Time-filtered / zone-filtered question (e.g. "was anyone at the gate after midnight?")
        if "query_by_time" in results and "query_by_object" not in results:
            rows: list[dict[str, Any]] = results["query_by_time"]
            if "gate" in q:
                rows = [r for r in rows if "gate" in r["zone"].lower()]
            elif "driveway" in q:
                rows = [r for r in rows if "driveway" in r["zone"].lower()]
            elif "garage" in q:
                rows = [r for r in rows if "garage" in r["zone"].lower()]

            if any(w in q for w in ("anyone", "person", "someone", "people")):
                person_rows = [r for r in rows if r.get("persons", 0) > 0]
                if not person_rows:
                    return "No person was detected matching that time and location."
                first_t = person_rows[0]["ts"].split("T")[-1][:5]
                last_t = person_rows[-1]["ts"].split("T")[-1][:5]
                lines = [
                    f"Yes — a person was detected in {len(person_rows)} frame(s) between {first_t} and {last_t}:"
                ]
                for r in person_rows[:6]:
                    lines.append(f"- [{r['ts']} | {r['zone']} | frame {r['frame_id']}] {r['description']}")
                alerts = [a for a in results.get("get_alerts", []) if "PERSON" in a["rule_id"] or "LOITER" in a["rule_id"]]
                if alerts:
                    lines.append("Related alerts: " + "; ".join(f"[{a['severity']}] {a['message']}" for a in alerts))
                return "\n".join(lines)

            if not rows:
                return "No matching events were found in that time window."
            lines = [f"Found {len(rows)} frame(s) in the requested time window:"]
            for r in rows[:8]:
                lines.append(f"- [{r['ts']} | {r['zone']} | frame {r['frame_id']}] {r['description']}")
            return "\n".join(lines)

        # Case 3: Object query (e.g. "show all truck events")
        if "query_by_object" in results:
            rows = results["query_by_object"]
            count_info = results.get("count_events", {})
            if not rows:
                return "No matching object events were found in the index."
            visits = count_info.get("visit_count", 1)
            zones = ", ".join(count_info.get("zones", []))
            lines = [
                f"Found {len(rows)} matching frame(s) across {visits} distinct visit(s) (zones: {zones}):"
            ]
            for r in rows[:12]:
                lines.append(f"- [{r['ts']} | {r['zone']} | frame {r['frame_id']}] {r['description']}")
            return "\n".join(lines)

        # Case 4: Summary request
        if "summarize_video" in results:
            s = results["summarize_video"]
            timeline = "\n".join(f"- {item}" for item in s.get("timeline", []))
            return f"{s.get('one_sentence', '')}\n\nTimeline:\n{timeline}"

        # Case 5: Semantic search fallback
        hits = results.get("semantic_search", [])
        if hits:
            lines = ["Top matching patrol events:"]
            for r in hits:
                lines.append(
                    f"- [{r['ts']} | {r['zone']} | frame {r['frame_id']} | score={r.get('score')}] {r['description']}"
                )
            return "\n".join(lines)

        return "No relevant events found in the patrol index."

    def _build_graph(self):
        graph = StateGraph(AgentState)

        def plan_node(state: AgentState) -> dict[str, Any]:
            return {"tool_calls": self._plan_sim_tools(state["question"])}

        def tool_node(state: AgentState) -> dict[str, Any]:
            results: dict[str, Any] = {}
            for call in state["tool_calls"]:
                name = call["name"]
                args = call.get("args", {})
                raw = self._tool_map[name].invoke(args)
                try:
                    results[name] = json.loads(raw)
                except Exception:  # noqa: BLE001
                    results[name] = raw
            return {"tool_results": results}

        def answer_node(state: AgentState) -> dict[str, Any]:
            if self.mode == "live":
                prompt = (
                    "You are a drone security analyst answering a property owner's question "
                    "strictly from the retrieved tool outputs below. Cite timestamps, zones, and frame IDs.\n\n"
                    f"Question: {state['question']}\n\n"
                    f"Tool Results:\n{json.dumps(state['tool_results'], indent=2)[:8000]}"
                )
                ans = _cached_gemini_text(
                    prompt, model=self.model, cache_dir=self.cache_dir, api_key=self._api_key
                )
                return {"answer": ans}

            return {"answer": self._synthesize_sim_answer(state["question"], state["tool_results"])}

        graph.add_node("plan", plan_node)
        graph.add_node("tools", tool_node)
        graph.add_node("answer", answer_node)
        graph.add_edge(START, "plan")
        graph.add_edge("plan", "tools")
        graph.add_edge("tools", "answer")
        graph.add_edge("answer", END)
        return graph.compile()

    def ask(self, question: str) -> str:
        """Answer a natural-language security question via the LangGraph tool-calling workflow."""
        final_state = self._graph.invoke(
            {
                "question": question,
                "tool_calls": [],
                "tool_results": {},
                "answer": "",
            }
        )
        return final_state["answer"]

    def recommend_action(self, alert: Alert, context_packet: str) -> str:
        """Generate a short recommended action for the property owner when an alert fires."""
        if self.mode == "live":
            prompt = (
                "You are a drone security analyst. Given the alert and rolling patrol context below, "
                "write ONE concise, actionable sentence recommending what the property owner should do.\n\n"
                f"Alert: [{alert.severity}] {alert.rule_id} at {alert.zone} ({alert.timestamp}) — {alert.message}\n\n"
                f"{context_packet}"
            )
            return _cached_gemini_text(
                prompt, model=self.model, cache_dir=self.cache_dir, api_key=self._api_key
            )

        recommendations = {
            "LOITERING_NIGHT": (
                f"Review footage at {alert.zone} (frames {alert.evidence_frame_ids}), "
                "activate perimeter lighting, and consider contacting security."
            ),
            "AFTER_HOURS_PERSON": (
                f"Check live feed at {alert.zone} immediately and verify whether the person is authorized."
            ),
            "REPEAT_VEHICLE": (
                f"Review repeated vehicle sightings at {alert.zone} and confirm whether the vehicle is expected."
            ),
            "UNKNOWN_VEHICLE_NIGHT": (
                f"Inspect nighttime footage at {alert.zone}, note vehicle details, and monitor for re-entry."
            ),
            "LOW_BATTERY": (
                "Recall the drone to its charging dock immediately before resuming patrol."
            ),
        }
        return recommendations.get(
            alert.rule_id,
            f"Review footage at {alert.zone} around {alert.timestamp} and assess whether intervention is needed.",
        )
