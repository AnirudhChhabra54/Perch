"""Command-line interface for running patrols, asking questions, viewing alerts, and searching."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from src.agent import SecurityAnalystAgent, _filter_rows_by_hhmm
from src.index import EventIndex
from src.pipeline import PatrolPipeline, load_config
from src.rules import RuleEngine
from src.summarizer import summarize_video


def _open_store(config_path: str, mode: str) -> tuple[EventIndex, RuleEngine]:
    cfg = load_config(config_path)
    storage = cfg.get("storage", {})
    sqlite_path = storage.get("sqlite_path", "data/index/events.db")
    chroma_dir = storage.get("chroma_dir", "data/index/chroma")
    alerts_log = storage.get("alerts_log_path", "data/index/alerts.log")
    index = EventIndex(sqlite_path=sqlite_path, chroma_dir=chroma_dir, mode=mode)
    rules = RuleEngine(config_path=config_path, sqlite_path=sqlite_path, alerts_log_path=alerts_log)
    return index, rules


def cmd_run(args: argparse.Namespace) -> int:
    pipeline = PatrolPipeline(mode=args.mode, config_path=args.config)
    try:
        result = pipeline.run(
            video_path=args.video,
            scenario_path=args.scenario,
            sample_fps=args.fps,
            reset=True,
            verbose=True,
        )
        print(f"\nProcessed {result.frames_processed} frames ({result.mode} mode).")
        print(f"Alerts raised: {len(result.alerts)} | Event logs written: {len(result.event_logs)}")
        if result.rolling_summary:
            print(f"Rolling summary: {result.rolling_summary}")
        return 0
    finally:
        pipeline.close()


def cmd_ask(args: argparse.Namespace) -> int:
    index, rules = _open_store(args.config, args.mode)
    try:
        agent = SecurityAnalystAgent(index=index, rule_engine=rules, mode=args.mode)
        print(agent.ask(args.question))
        return 0
    finally:
        index.close()
        rules.close()


def cmd_alerts(args: argparse.Namespace) -> int:
    index, rules = _open_store(args.config, args.mode)
    try:
        alerts = rules.list_alerts()
        if not alerts:
            print("No alerts recorded.")
            return 0
        for al in alerts:
            print(
                f"[{al.severity}] {al.rule_id} | {al.timestamp} | {al.zone} | "
                f"{al.message} (frames={al.evidence_frame_ids})"
            )
        return 0
    finally:
        index.close()
        rules.close()


def cmd_summary(args: argparse.Namespace) -> int:
    index, rules = _open_store(args.config, args.mode)
    try:
        summary = summarize_video(
            frames=index.list_all_frames(),
            alerts=rules.list_alerts(),
            mode=args.mode,
        )
        print("One-sentence summary:")
        print(f"  {summary.one_sentence}\n")
        print("Timeline:")
        for item in summary.timeline:
            print(f"  - {item}")
        return 0
    finally:
        index.close()
        rules.close()


def cmd_search(args: argparse.Namespace) -> int:
    index, rules = _open_store(args.config, args.mode)
    try:
        if args.semantic:
            rows = index.semantic_search(args.semantic, k=args.limit)
        elif args.object:
            rows = index.query_by_object(args.object)
        elif args.zone:
            rows = index.query_by_zone(args.zone)
        else:
            rows = index.list_all_frames()

        if args.zone and args.object:
            rows = [r for r in rows if r["zone"].lower() == args.zone.lower()]

        if args.time:
            if "-" not in args.time:
                print("Error: --time must be formatted as HH:MM-HH:MM (e.g. 00:00-01:00).", file=sys.stderr)
                return 2
            start_hhmm, end_hhmm = [part.strip().zfill(5) for part in args.time.split("-", 1)]
            rows = _filter_rows_by_hhmm(rows, start_hhmm, end_hhmm)

        if not rows:
            print("No matching events found.")
            return 0

        for r in rows[: args.limit]:
            print(f"[{r['ts']} | {r['zone']} | frame {r['frame_id']}] {r['description']}")
        return 0
    finally:
        index.close()
        rules.close()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="drone-analyst",
        description="Drone Security Analyst Agent CLI",
    )
    parser.add_argument("--config", default="config.yaml", help="Path to config.yaml")
    parser.add_argument("--mode", choices=["sim", "live"], default="sim", help="Execution mode")

    sub = parser.add_subparsers(dest="command", required=True)

    p_run = sub.add_parser("run", help="Run patrol ingestion pipeline (live or sim)")
    p_run.add_argument("run_mode", nargs="?", choices=["sim", "live"], help="Optional positional mode (sim|live)")
    p_run.add_argument("--video", type=Path, default=None, help="Path to video file (live mode)")
    p_run.add_argument("--scenario", type=Path, default=None, help="Path to scenario.json (sim mode)")
    p_run.add_argument("--fps", type=float, default=None, help="Frame sampling rate for live video")
    p_run.set_defaults(func=cmd_run)

    p_ask = sub.add_parser("ask", help="Ask a natural-language security question")
    p_ask.add_argument("question", help="Question to ask the analyst agent")
    p_ask.set_defaults(func=cmd_ask)

    p_alerts = sub.add_parser("alerts", help="List all recorded security alerts")
    p_alerts.set_defaults(func=cmd_alerts)

    p_summary = sub.add_parser("summary", help="Print one-sentence and timeline patrol summary")
    p_summary.set_defaults(func=cmd_summary)

    p_search = sub.add_parser("search", help="Search indexed events by object, zone, time, or semantics")
    p_search.add_argument("--object", default=None, help="Object keyword (e.g. truck, 'Ford F150', person)")
    p_search.add_argument("--zone", default=None, help="Property zone name (e.g. 'Main Gate', Driveway)")
    p_search.add_argument("--time", default=None, help="Time-of-day window HH:MM-HH:MM (e.g. 00:00-01:00)")
    p_search.add_argument("--semantic", default=None, help="Free-text semantic search query")
    p_search.add_argument("--limit", "-k", type=int, default=20, help="Max results to display")
    p_search.set_defaults(func=cmd_search)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if getattr(args, "run_mode", None):
        args.mode = args.run_mode
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
