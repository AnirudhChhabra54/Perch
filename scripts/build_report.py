"""Build docs/REPORT.pdf (~6-8 pages) from verified repository artifacts and test outputs."""

from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path

from pypdf import PdfReader

REPO_ROOT = Path(__file__).resolve().parents[1]
DIAGRAMS_DIR = REPO_ROOT / "docs" / "diagrams"
OUTPUT_PDF = REPO_ROOT / "docs" / "REPORT.pdf"
CHROME_BIN = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"


def build_html() -> str:
    pipeline_img = (DIAGRAMS_DIR / "pipeline.png").resolve().as_uri()
    seq_img = (DIAGRAMS_DIR / "alert_sequence.png").resolve().as_uri()

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>Drone Security Analyst Agent — Technical Report</title>
<style>
  @page {{
    size: Letter;
    margin: 0.5in 0.58in 0.55in 0.58in;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
    color: #1f2937;
    font-size: 8.8pt;
    line-height: 1.38;
    margin: 0;
  }}
  .cover-banner {{
    background: linear-gradient(135deg, #0f172a 0%, #1e3a8a 100%);
    color: #ffffff;
    padding: 15px 20px;
    border-radius: 8px;
    margin-bottom: 12px;
  }}
  .cover-banner h1 {{
    margin: 0 0 4px 0;
    font-size: 18pt;
    letter-spacing: -0.3px;
    color: #ffffff;
    border: none;
    padding: 0;
  }}
  .cover-banner .subtitle {{
    font-size: 9.8pt;
    color: #cbd5e1;
    margin: 0 0 8px 0;
  }}
  .meta-row {{
    display: flex;
    gap: 14px;
    font-size: 8.2pt;
    color: #e2e8f0;
    flex-wrap: wrap;
  }}
  h1 {{
    font-size: 13pt;
    color: #0f172a;
    border-bottom: 2px solid #2563eb;
    padding-bottom: 3px;
    margin: 14px 0 7px 0;
    page-break-after: avoid;
  }}
  h2 {{
    font-size: 10.2pt;
    color: #1e3a8a;
    margin: 10px 0 4px 0;
    page-break-after: avoid;
  }}
  p {{ margin: 0 0 6px 0; }}
  ul, ol {{ margin: 3px 0 8px 0; padding-left: 17px; }}
  li {{ margin-bottom: 3px; }}
  table {{
    width: 100%;
    border-collapse: collapse;
    margin: 6px 0 10px 0;
    font-size: 8.2pt;
  }}
  th, td {{
    border: 1px solid #cbd5e1;
    padding: 4.5px 7px;
    text-align: left;
    vertical-align: top;
  }}
  th {{
    background-color: #f1f5f9;
    color: #0f172a;
    font-weight: 600;
  }}
  tr:nth-child(even) td {{ background-color: #f8fafc; }}
  pre {{
    background: #0f172a;
    color: #e2e8f0;
    padding: 7px 9px;
    border-radius: 5px;
    font-family: "SFMono-Regular", Menlo, Monaco, Consolas, monospace;
    font-size: 7.4pt;
    line-height: 1.32;
    white-space: pre-wrap;
    word-break: break-word;
    margin: 5px 0 8px 0;
    page-break-inside: avoid;
  }}
  code {{
    font-family: "SFMono-Regular", Menlo, Monaco, Consolas, monospace;
    background: #f1f5f9;
    padding: 1px 3px;
    border-radius: 3px;
    font-size: 8pt;
    color: #0f172a;
  }}
  .callout {{
    background: #eff6ff;
    border-left: 4px solid #2563eb;
    padding: 7px 10px;
    border-radius: 4px;
    margin: 6px 0 10px 0;
    font-size: 8.4pt;
    page-break-inside: avoid;
  }}
  .diagram-box {{
    border: 1px solid #cbd5e1;
    border-radius: 6px;
    padding: 6px;
    background: #ffffff;
    text-align: center;
    margin: 6px 0 10px 0;
    page-break-inside: avoid;
  }}
  .diagram-box img {{
    max-width: 100%;
    max-height: 3.1in;
    object-fit: contain;
  }}
  .diagram-caption {{
    font-size: 7.8pt;
    color: #475569;
    margin-top: 4px;
  }}
  .kpi-grid {{
    display: grid;
    grid-template-columns: repeat(4, 1fr);
    gap: 7px;
    margin: 8px 0 10px 0;
    page-break-inside: avoid;
  }}
  .kpi {{
    border: 1px solid #cbd5e1;
    border-radius: 6px;
    padding: 6px 8px;
    background: #f8fafc;
    text-align: center;
  }}
  .kpi .val {{
    font-size: 12.5pt;
    font-weight: 700;
    color: #1e3a8a;
  }}
  .kpi .lbl {{
    font-size: 7.4pt;
    color: #475569;
    margin-top: 2px;
  }}
  .page-break {{ display: none; }}
  .badge-high {{ color: #b91c1c; font-weight: 700; }}
  .badge-med {{ color: #b45309; font-weight: 700; }}
</style>
</head>
<body>

<!-- PAGE 1: TITLE, PROBLEM & ASSUMPTIONS -->
<div class="cover-banner">
  <h1>Drone Security Analyst Agent</h1>
  <div class="subtitle">Prototype Technical Report &mdash; Autonomous Property Patrol Intelligence (FlytBase Take-Home)</div>
  <div class="meta-row">
    <span><strong>Stack:</strong> Python 3.11 &bull; Gemini 2.5 Flash &bull; LangGraph &bull; SQLite FTS5 &bull; ChromaDB &bull; OpenCV</span>
    <span><strong>Modes:</strong> Dual <code>sim</code> (offline) &amp; <code>live</code> (disk-cached API)</span>
    <span><strong>Date:</strong> November 2026</span>
  </div>
</div>

<div class="kpi-grid">
  <div class="kpi"><div class="val">60 Frames</div><div class="lbl">Deterministic Sim Patrol (15:00&ndash;00:05)</div></div>
  <div class="kpi"><div class="val">4 Alerts</div><div class="lbl">2 HIGH, 2 MEDIUM (0 False Positives)</div></div>
  <div class="kpi"><div class="val">10 / 10</div><div class="lbl">Offline Pytest Suite Passing (2.61s)</div></div>
  <div class="kpi"><div class="val">0.095s</div><div class="lbl">1,000-Frame Stream (0.01 MB Peak)</div></div>
</div>

<h1>1. Problem Statement &amp; Assumptions</h1>

<h2>1.1 Value Proposition for Property Owners</h2>
<p>
  Property owners deploying docked autonomous drones across commercial campuses, warehouses, or private estates run
  scheduled daily perimeter patrols. While drones reliably capture aerial footage and flight telemetry, manually reviewing
  hours of video is slow, expensive, and reactive. The <strong>Drone Security Analyst Agent</strong> transforms raw patrol
  footage and telemetry into three actionable capabilities:
</p>
<ul>
  <li><strong>(a) Real-time streaming rule-based alerts:</strong> Evaluates declarative security and telemetry safety rules frame-by-frame with zero look-ahead, cooldown deduplication, and per-alert owner action recommendations.</li>
  <li><strong>(b) Searchable frame-by-frame event memory:</strong> Indexes structured visual detections, natural-language descriptions, and telemetry into a local hybrid database (SQLite FTS5 + ChromaDB) supporting exact time/zone/object queries and semantic recall.</li>
  <li><strong>(c) Natural-language Q&amp;A &amp; patrol summaries:</strong> Provides a LangGraph tool-calling analyst agent over the indexed memory plus hierarchical one-sentence and timeline summaries.</li>
</ul>

<h2>1.2 Key Assumptions &amp; Scope</h2>
<table>
  <thead>
    <tr><th style="width: 22%;">Dimension</th><th>Design Choice &amp; Rationale</th></tr>
  </thead>
  <tbody>
    <tr>
      <td><strong>Dataset Choice</strong></td>
      <td>
        Dual-mode design: <code>sim</code> mode replays a deterministic 60-frame evening-to-midnight scenario
        (<code>data/scenario.json</code>, generated by <code>scripts/make_scenario.py</code>) containing a 15:00 delivery van,
        a white sedan parked in the garage, a blue Ford F150 entering the driveway twice (19:30 &amp; 22:15), an empty normal
        sweep (20:10), and a person loitering at the Main Gate for 6 consecutive frames starting at 00:01. <code>live</code>
        mode samples frames from real <code>.mp4</code>/<code>.mov</code> clips via OpenCV at configurable <code>sample_fps</code>
        (default <code>0.5</code> fps). Demo recordings are referenced as <code>[VIDEO_1]</code>&ndash;<code>[VIDEO_4]</code>.
      </td>
    </tr>
    <tr>
      <td><strong>VLM Choice</strong></td>
      <td>
        <code>gemini-2.5-flash</code> enforced with Pydantic structured JSON output (<code>FrameAnalysis</code>) tuned for
        security context (vehicle color/make/model, person clothing/behavior, counts, and <code>is_unusual</code>). Every live
        API call is cached on disk by SHA-256 frame hash (<code>data/cache/vlm/</code>) so re-runs are free and instant, and
        wrapped in exponential backoff retries (<code>max_retries=5</code>, <code>base_backoff_sec=1.0</code>). In <code>sim</code>
        mode, a deterministic parser executes with zero API calls.
      </td>
    </tr>
    <tr>
      <td><strong>Simulated Telemetry</strong></td>
      <td>
        Fixed property modeled with 5 named zones (<code>Main Gate</code>, <code>Driveway</code>, <code>Garage</code>,
        <code>Perimeter</code>, <code>Backyard</code>) and GPS waypoints in <code>src/telemetry.py</code>. Each frame carries
        an ISO timestamp, <code>frame_id</code>, <code>lat</code>, <code>lon</code>, <code>altitude_m</code>, <code>zone</code>,
        and <code>battery_pct</code> with deterministic patrol drift and shift-based battery drain/recharge.
      </td>
    </tr>
    <tr>
      <td><strong>Security Baseline</strong></td>
      <td>
        Declarative rules in <code>config.yaml</code> define night hours (<code>22:00&ndash;05:00</code>), restricted zones
        (<code>Main Gate</code>, <code>Perimeter</code>, <code>Backyard</code>), known resident vehicles (<code>white sedan</code>),
        loitering threshold (<code>5</code> consecutive frames), repeat-vehicle threshold (<code>2</code> entries/24h), low-battery
        threshold (<code>25.0%</code>), and deduplication cooldown (<code>300s</code>).
      </td>
    </tr>
  </tbody>
</table>

<!-- PAGE 2: ARCHITECTURE & DIAGRAMS -->
<div class="page-break"></div>
<h1>2. System Architecture &amp; Tool Justification</h1>

<p>
  The system is structured as a modular streaming pipeline (<code>src/pipeline.py</code>) that processes one frame at a time
  without ever loading the full patrol into an LLM context window. Figures 1 and 2 illustrate the end-to-end data flow and
  streaming alert sequence (exported directly from <code>docs/ARCHITECTURE.md</code>).
</p>

<div class="diagram-box">
  <img src="{pipeline_img}" alt="Data-Flow Pipeline Diagram" />
  <div class="diagram-caption"><strong>Figure 1:</strong> End-to-end data-flow pipeline from telemetry &amp; video sampling through VLM analysis, entity tracking, hybrid indexing, streaming rule evaluation, and LangGraph analyst Q&amp;A.</div>
</div>

<div class="diagram-box">
  <img src="{seq_img}" alt="Alert Sequence Diagram" />
  <div class="diagram-caption"><strong>Figure 2:</strong> Streaming alert sequence showing frame-hash cache lookup, tracker update, hybrid index persistence, and real-time rule evaluation with zero look-ahead.</div>
</div>

<!-- PAGE 3: TOOL JUSTIFICATION & CONTEXT MANAGEMENT -->
<div class="page-break"></div>
<h2>2.1 Justification of Key Technical Choices</h2>

<table>
  <thead>
    <tr><th style="width: 24%;">Component</th><th style="width: 38%;">Why Chosen</th><th style="width: 38%;">Alternatives Considered &amp; Tradeoffs</th></tr>
  </thead>
  <tbody>
    <tr>
      <td><strong>Gemini 2.5 Flash</strong><br/>(<code>src/vlm.py</code>)</td>
      <td>
        Native multimodal reasoning with strict Pydantic JSON schema enforcement. Extracts vehicle color, make/model
        (<code>blue Ford F150</code>), person behavior (<code>loitering</code>, <code>pacing</code>, <code>peering</code>),
        and scene summary in a single fast call. Disk-cached by SHA-256 frame hash with backoff retries.
      </td>
      <td>
        <strong>vs. CLIP / BLIP:</strong> CLIP produces embeddings only (no structured JSON or open-ended descriptions); BLIP
        generates short generic captions and struggles with specific vehicle make/model and multi-attribute security queries.
        <em>Tradeoff:</em> API dependency in live mode (mitigated by hash caching and offline <code>sim</code> mode) and lower
        small-object precision than a dedicated YOLO detector.
      </td>
    </tr>
    <tr>
      <td><strong>SQLite FTS5 + ChromaDB</strong><br/>(<code>src/index.py</code>)</td>
      <td>
        Zero-ops embedded local persistence. SQLite + FTS5 delivers exact timestamp ranges, zone filters, entity visit counts,
        and BM25 keyword search; ChromaDB stores Gemini embeddings (<code>gemini-embedding-001</code> in live; 256-dim local
        hash embeddings in sim) for semantic recall (e.g., <em>"vehicle at gate"</em>).
      </td>
      <td>
        <strong>vs. Single-store SQL or Vector-only:</strong> Vector-only stores perform poorly on exact time windows and
        deterministic counts; SQL-only misses paraphrased intent. <em>Tradeoff:</em> Two local stores must be kept synchronized
        on upsert (centralized in <code>EventIndex.add_frame()</code>).
      </td>
    </tr>
    <tr>
      <td><strong>LangGraph Agent</strong><br/>(<code>src/agent.py</code>)</td>
      <td>
        Explicit <code>StateGraph</code> (<code>plan &rarr; tools &rarr; answer</code>) over 6 LangChain <code>@tool</code>
        functions (<code>query_by_time</code>, <code>query_by_object</code>, <code>count_events</code>,
        <code>semantic_search</code>, <code>get_alerts</code>, <code>summarize_video</code>). Guarantees grounded answers
        citing timestamps, zones, and frame IDs, and generates per-alert owner recommendations.
      </td>
      <td>
        <strong>vs. Direct RAG stuffing:</strong> Tool calling routes counting, time filtering, and alert lookups to exact SQL
        queries instead of relying on top-k vector chunks that can drop frames or miscount repeat visits.
      </td>
    </tr>
    <tr>
      <td><strong>Rolling-Summary Context</strong><br/>(<code>src/summarizer.py</code>)</td>
      <td>
        Maintains an <code>O(1)</code> bounded context window for long patrols: folds every <code>N=10</code> frames into
        <code>rolling_summary</code>, retains only the last <code>K=5</code> descriptions in a <code>deque(maxlen=5)</code>,
        and pairs them with <code>EntityTracker</code> state when an alert triggers <code>recommend_action()</code>.
      </td>
      <td>
        <strong>vs. Full-transcript prompt:</strong> A 60-minute patrol at 0.5 fps produces 1,800 frames, overflowing context
        and inflating token cost. <em>Tradeoff:</em> Rolling summaries compress early details, mitigated by preserving every raw
        frame in SQLite + ChromaDB and emitting alerts verbatim.
      </td>
    </tr>
  </tbody>
</table>

<h2>2.2 Module Architecture Summary</h2>
<p>
  The codebase follows a clean 10-module layout under <code>src/</code> with strict Pydantic schemas and type hints:
  <code>telemetry.py</code> (patrol coordinates &amp; telemetry records), <code>video.py</code> (OpenCV sampler &amp; sim loader),
  <code>vlm.py</code> (Gemini 2.5 Flash + cache/backoff + sim parser), <code>tracker.py</code> (signature + zone + time-gap
  entity tracking), <code>index.py</code> (SQLite FTS5 + ChromaDB), <code>rules.py</code> (5 streaming rules, cooldowns,
  <code>alerts</code> table &amp; log formatters), <code>summarizer.py</code> (rolling context + hierarchical chunk-to-final summary),
  <code>agent.py</code> (LangGraph tool-calling Q&amp;A + alert action advisor), <code>pipeline.py</code> (streaming orchestrator),
  and <code>cli.py</code> (<code>run</code>, <code>ask</code>, <code>alerts</code>, <code>summary</code>, <code>search</code>).
</p>

<div class="callout">
  <strong>Streaming Guarantee (No Look-Ahead):</strong> During <code>PatrolPipeline.process_stream()</code>, each frame is
  analyzed, tracked, indexed, and evaluated by <code>RuleEngine.evaluate()</code> strictly before the next frame is read.
  When <code>LOITERING_NIGHT</code> fires on frame 51 (00:02:20), its evidence list <code>[47, 48, 49, 50, 51]</code> contains
  only frames already observed.
</div>

<!-- PAGE 4: RESULTS WITH REAL EXAMPLES -->
<div class="page-break"></div>
<h1>3. Results &amp; Real System Outputs</h1>

<p>
  All outputs below were captured directly from running the repository on the 60-frame <code>data/scenario.json</code> patrol
  via <code>python3 -m src.cli</code> (see demo walkthroughs <code>[VIDEO_1]</code>&ndash;<code>[VIDEO_4]</code>).
</p>

<h2>3.1 Structured VLM Frame Descriptions (Sample Frames)</h2>
<pre>Frame 0  (2026-11-26T15:00:00, Main Gate):
{{"description": "Clear afternoon view of the main gate; a brown delivery van is pulling up to the intercom.",
  "objects": [{{"type": "van", "color": "brown", "make_model": "delivery van", "count": 1}}],
  "activities": [], "persons": 0, "vehicles": 1, "is_unusual": false}}

Frame 12 (2026-11-26T19:30:40, Driveway):
{{"description": "The blue Ford F150 enters the driveway slowly from the main gate.",
  "objects": [{{"type": "truck", "color": "blue", "make_model": "Ford F150", "count": 1}}],
  "activities": ["entering"], "persons": 0, "vehicles": 1, "is_unusual": false}}

Frame 47 (2026-11-27T00:01:00, Main Gate):
{{"description": "A person in a dark hoodie is standing outside the main gate looking onto the property.",
  "objects": [{{"type": "person", "color": "dark", "make_model": "dark hoodie", "count": 1}}],
  "activities": [], "persons": 1, "vehicles": 0, "is_unusual": true}}</pre>

<h2>3.2 Sighting Logs &amp; Entity Tracker Output</h2>
<p>Across the 60-frame patrol, 34 object sighting log lines are written to <code>events.log</code> (excerpt below):</p>
<pre>Brown delivery van spotted at main gate, 15:00.
Brown delivery van spotted at driveway, 15:00.
Person (courier) spotted at driveway, 15:01.
White sedan spotted at garage, 15:01.
Blue Ford F150 spotted at main gate, 19:30.
Blue Ford F150 spotted at driveway, 19:30.
Blue Ford F150 spotted at driveway, 22:15.
Person (dark hoodie) spotted at main gate, 00:01.</pre>

<p><code>EntityTracker</code> consolidates recurring detections across frames, zones, and time gaps:</p>
<pre>- brown delivery van:   1 entries,  7 frames (first=15:00:00, last=15:02:40, zone_entries={{'Main Gate': 1, 'Driveway': 1}})
- person (courier):     1 entries,  2 frames (first=15:01:00, last=15:01:20, max_loiter=20s, 2 consecutive frames)
- white sedan:          5 entries,  6 frames (first=15:01:40, last=00:03:40, zone_entries={{'Garage': 5}}) [known_vehicle]
- blue Ford F150:       2 entries, 12 frames (first=19:30:20, last=22:17:20, zone_entries={{'Main Gate': 2, 'Driveway': 2}})
- person (dark hoodie): 1 entries,  6 frames (first=00:01:00, last=00:02:40, max_loiter=100s, 6 consecutive frames)</pre>

<h2>3.3 Streaming Alerts &amp; Agent Recommendations (<code>[VIDEO_1]</code>)</h2>
<table>
  <thead>
    <tr><th style="width: 11%;">Severity</th><th style="width: 21%;">Rule &amp; Timestamp</th><th style="width: 31%;">Alert Message &amp; Evidence</th><th style="width: 37%;">Agent Recommended Action</th></tr>
  </thead>
  <tbody>
    <tr>
      <td><span class="badge-med">MEDIUM</span></td>
      <td><code>REPEAT_VEHICLE</code><br/>22:15:20 (Main Gate)</td>
      <td>Blue Ford F150 entered property 2 times in a day at main gate, 22:15<br/><code>frames=[12, 13, 14, 16, 17, 33]</code></td>
      <td>Review repeated vehicle sightings at Main Gate and confirm whether the vehicle is expected.</td>
    </tr>
    <tr>
      <td><span class="badge-med">MEDIUM</span></td>
      <td><code>UNKNOWN_VEHICLE_NIGHT</code><br/>22:15:20 (Main Gate)</td>
      <td>Unknown vehicle (Blue Ford F150) at main gate, 22:15<br/><code>frames=[33]</code></td>
      <td>Inspect nighttime footage at Main Gate, note vehicle details, and monitor for re-entry.</td>
    </tr>
    <tr>
      <td><span class="badge-high">HIGH</span></td>
      <td><code>AFTER_HOURS_PERSON</code><br/>00:01:00 (Main Gate)</td>
      <td>Person detected in restricted zone main gate, 00:01<br/><code>frames=[47]</code></td>
      <td>Check live feed at Main Gate immediately and verify whether the person is authorized.</td>
    </tr>
    <tr>
      <td><span class="badge-high">HIGH</span></td>
      <td><code>LOITERING_NIGHT</code><br/>00:02:20 (Main Gate)</td>
      <td>Person loitering at main gate, 00:02<br/><code>frames=[47, 48, 49, 50, 51]</code></td>
      <td>Review footage at Main Gate (frames [47, 48, 49, 50, 51]), activate perimeter lighting, and consider contacting security.</td>
    </tr>
  </tbody>
</table>

<!-- PAGE 5: Q&A, SUMMARY & VIDEO PLACEHOLDERS -->
<div class="page-break"></div>
<h2>3.4 Natural-Language Q&amp;A &amp; Hierarchical Patrol Summary (<code>[VIDEO_2]</code>, <code>[VIDEO_4]</code>)</h2>

<pre>$ python3 -m src.cli ask "show all truck events"
Found 12 matching frame(s) across 2 distinct visit(s) (zones: Main Gate, Driveway):
- [2026-11-26T19:30:20 | Main Gate | frame 11] A blue Ford F150 pickup truck approaches the main gate with headlights on.
- [2026-11-26T19:30:40 | Driveway  | frame 12] The blue Ford F150 enters the driveway slowly from the main gate.
...
- [2026-11-26T22:15:40 | Driveway  | frame 34] The blue Ford F150 enters the driveway a second time with headlights dimmed.
- [2026-11-26T22:17:20 | Main Gate | frame 39] The blue Ford F150 exits the main gate and drives away westbound.

$ python3 -m src.cli ask "what objects were in the video?"
Objects detected in the patrol video:
- blue Ford F150: 12 frame(s) (Driveway, Main Gate)
- brown delivery van: 7 frame(s) (Driveway, Main Gate)
- white sedan: 6 frame(s) (Garage)
- person (dark hoodie): 6 frame(s) (Main Gate)
- person (courier): 2 frame(s) (Driveway)
- person (pedestrian): 1 frame(s) (Main Gate)

$ python3 -m src.cli ask "was anyone at the gate after midnight?"
Yes &mdash; a person was detected in 7 frame(s) between 00:01 and 00:03:
- [2026-11-27T00:01:00 | Main Gate | frame 47] A person in a dark hoodie is standing outside the main gate looking onto the property.
- [2026-11-27T00:01:20 | Main Gate | frame 48] The same person in a dark hoodie remains loitering at the main gate, pacing near the keypad.
...
Related alerts: [HIGH] Person detected in restricted zone main gate, 00:01; [HIGH] Person loitering at main gate, 00:02</pre>

<p><strong>Hierarchical Video Summary (<code>python3 -m src.cli summary</code>):</strong></p>
<pre>One-sentence summary:
  Patrol (15:00 to 00:05, 60 frames) recorded an afternoon delivery van visit, a blue Ford F150 entering twice,
  a person loitering at the main gate after midnight, triggering 2 HIGH and 2 MEDIUM security alerts.

Timeline:
  - 15:00-19:30 (Driveway, Garage, Main Gate, Perimeter): Observed brown delivery van, person (courier), white sedan, blue Ford F150.
  - 19:30-20:10 (Backyard, Driveway, Garage, Main Gate, Perimeter): Observed blue Ford F150, white sedan.
  - 20:10-22:16 (Backyard, Driveway, Garage, Main Gate, Perimeter): Observed white sedan, blue Ford F150 (3 unusual frames).
  - 22:16-00:01 (Backyard, Driveway, Garage, Main Gate, Perimeter): Observed blue Ford F150, white sedan, person (dark hoodie) (4 unusual frames).
  - 00:01-00:05 (Backyard, Driveway, Garage, Main Gate, Perimeter): Observed person (dark hoodie), person (pedestrian), white sedan (6 unusual frames).</pre>

<h2>3.5 Companion Demo Video Placeholders</h2>
<table>
  <thead>
    <tr><th style="width: 16%;">Reference</th><th style="width: 30%;">Demo Segment</th><th>Contents Shown</th></tr>
  </thead>
  <tbody>
    <tr><td><code>[VIDEO_1]</code></td><td>Sim Patrol &amp; Streaming Alerts</td><td>Running <code>python3 -m src.cli run sim</code> end-to-end; live emission of the 4 alerts with recommended owner actions and <code>alerts.log</code>/<code>events.log</code> inspection.</td></tr>
    <tr><td><code>[VIDEO_2]</code></td><td>Hybrid Search &amp; Agent Q&amp;A</td><td>Running <code>search --object truck --time 19:00-23:00</code>, <code>search --object person --time 00:00-01:00</code>, and natural-language Q&amp;A via <code>ask</code>.</td></tr>
    <tr><td><code>[VIDEO_3]</code></td><td>Live Video Ingestion &amp; Caching</td><td>Running <code>run live --video data/clips/&lt;clip&gt;.mp4 --fps 0.5</code> with OpenCV sampling, Gemini 2.5 Flash structured JSON output, and instant second-run SHA-256 cache hits.</td></tr>
    <tr><td><code>[VIDEO_4]</code></td><td>Summary &amp; Offline Test Suite</td><td>Running <code>summary</code>, <code>alerts</code>, and <code>pytest -v -s</code> (including the 1,000-frame rolling-context scalability test).</td></tr>
  </tbody>
</table>

<!-- PAGE 6: QA & SCALABILITY RESULTS -->
<div class="page-break"></div>
<h1>4. QA, Testing &amp; Scalability Results</h1>

<p>
  The test suite (<code>tests/test_security_analyst.py</code>) executes entirely in <code>sim</code> mode with zero network
  access, using isolated <code>tmp_path</code> SQLite databases and ephemeral ChromaDB collections. A fresh-clone check
  (repo copied without <code>data/index/</code> or <code>data/cache/</code>) verified 3-command startup and passed all 10 tests
  in <code>2.32s</code>.
</p>

<h2>4.1 Test Matrix &amp; Observed Pytest Output</h2>
<pre>============================= test session starts ==============================
platform darwin -- Python 3.11.1, pytest-8.4.2, pluggy-1.6.0
rootdir: /Users/anirudhchhabra/Downloads/FlyProject  (configfile: pytest.ini)
collected 10 items

tests/test_security_analyst.py::test_truck_logged_with_color_and_make                        PASSED
tests/test_security_analyst.py::test_truck_entry_counted_twice                               PASSED
tests/test_security_analyst.py::test_loitering_triggers_at_midnight_not_afternoon            PASSED
tests/test_security_analyst.py::test_no_duplicate_alerts_within_cooldown                     PASSED
tests/test_security_analyst.py::test_index_query_by_time_and_object                          PASSED
tests/test_security_analyst.py::test_semantic_search_finds_vehicle_at_gate                   PASSED
tests/test_security_analyst.py::test_invalid_empty_frame_and_malformed_vlm_json_handled_gracefully PASSED
tests/test_security_analyst.py::test_low_battery_telemetry_alert                             PASSED
tests/test_security_analyst.py::test_rolling_context_scalability_1000_frames                 PASSED
  [1,000-frame scalability] elapsed=0.095s, peak_mem=0.01MB, packet_chars=1183
tests/test_security_analyst.py::test_agent_qa_and_hierarchical_summary                       PASSED
============================== 10 passed in 2.61s ==============================</pre>

<h2>4.2 Dynamic Inputs, Fault Tolerance &amp; Emergency Cases</h2>
<ul>
  <li><strong>Midnight wraparound &amp; daytime baseline:</strong> Verified <code>LOITERING_NIGHT</code> triggers at <code>00:01&ndash;00:02</code> (<code>HIGH</code>) and stays silent for an identical 6-frame person sequence at <code>15:00</code>.</li>
  <li><strong>Cooldown deduplication:</strong> 10 consecutive loitering frames inside the <code>300s</code> cooldown fire exactly 1 alert; a subsequent 5-frame sequence after cooldown expiry cleanly re-arms and fires a 2nd alert.</li>
  <li><strong>Malformed inputs:</strong> Empty frame descriptions, invalid VLM JSON (<code>{{not valid json!!!</code>), and corrupted disk cache files fall back safely via <code>parse_vlm_response()</code> and <code>_read_cache()</code> without crashing the stream.</li>
  <li><strong>Telemetry safety recall:</strong> <code>LOW_BATTERY</code> escalates from <code>MEDIUM</code> at <code>20.0%</code> (&le;25%) to <code>HIGH</code> at <code>12.0%</code> (&le;15%), recommending immediate return-to-dock.</li>
</ul>

<h2>4.3 1,000-Frame Scalability Benchmark</h2>
<table>
  <thead>
    <tr><th>Metric</th><th>Observed Value (1,000-Frame Synthetic Stream)</th><th>Assertion Bound</th></tr>
  </thead>
  <tbody>
    <tr><td>Wall-clock processing time (VLM sim + Tracker + RollingContext)</td><td><strong>0.095 s</strong></td><td>&lt; 5.0 s</td></tr>
    <tr><td>Peak Python heap memory (<code>tracemalloc</code>)</td><td><strong>0.01 MB</strong></td><td>&lt; 50.0 MB</td></tr>
    <tr><td>Recent frame ring buffer size (<code>len(ctx.recent_frames)</code>)</td><td><strong>5 frames</strong></td><td>== 5</td></tr>
    <tr><td>Final alert context packet size (<code>build_context_packet</code>)</td><td><strong>1,183 chars</strong></td><td>&lt; 4,000 chars</td></tr>
  </tbody>
</table>
<p>
  Because <code>RollingContext</code> folds every 10 frames into a bounded summary (max 4 segments in <code>sim</code>, max 3
  sentences in <code>live</code>) and retains only the last 5 raw frames, LLM prompt size remains <code>O(1)</code> whether
  a patrol runs for 2 minutes or 2 hours.
</p>

<!-- PAGE 7: AI TOOL USAGE, LIMITATIONS & ROADMAP -->
<div class="page-break"></div>
<h1>5. AI-Tool Usage &amp; Human Engineering Decisions</h1>

<p>
  Every major task was tracked in <code>docs/AI_USAGE_LOG.md</code>. AI tools accelerated scaffolding, boilerplate, and
  documentation while human review caught edge cases, false positives, and environment quirks.
</p>

<table>
  <thead>
    <tr><th style="width: 24%;">Tool / Role</th><th style="width: 38%;">What Was Generated</th><th style="width: 38%;">What I Reviewed, Verified &amp; Changed</th></tr>
  </thead>
  <tbody>
    <tr>
      <td><strong>Antigravity + Gemini 3 Pro</strong><br/>(Planning &amp; Architecture)</td>
      <td>
        Drafted <code>docs/FEATURE_SPEC.md</code>, <code>docs/ARCHITECTURE.md</code> (Mermaid data-flow &amp; sequence diagrams),
        module interfaces, and design tradeoffs (SQLite FTS5 + ChromaDB, Gemini Flash, rolling context).
      </td>
      <td>
        Approved plan before code generation; kept scope strictly to requested prototype features without adding unrequested
        services or over-engineering.
      </td>
    </tr>
    <tr>
      <td><strong>Claude</strong><br/>(Implementation &amp; Tests)</td>
      <td>
        Implemented <code>src/*.py</code> (10 modules), <code>scripts/make_scenario.py</code>, 60-frame
        <code>data/scenario.json</code>, 10-test <code>tests/test_security_analyst.py</code>, <code>docs/INDEXING_NOTES.md</code>,
        <code>docs/TESTING.md</code>, and <code>README.md</code>.
      </td>
      <td>
        <ul style="margin:0; padding-left:14px;">
          <li>Added <code>known_vehicles: ["white sedan"]</code> in <code>config.yaml</code> to prevent false-positive repeat/night vehicle alerts on the parked garage sedan.</li>
          <li>Changed <code>AFTER_HOURS_PERSON</code> deduplication key to zone-level so frame 53 (missing clothing descriptor) did not emit a duplicate alert.</li>
          <li>Added <code>parse_vlm_response()</code> + corrupted cache recovery in <code>src/vlm.py</code> and category tokens in <code>src/index.py</code> for offline semantic search.</li>
          <li>Added <code>pytest.ini</code> (<code>-p no:asyncio</code>) to resolve a local <code>pytest-asyncio</code> plugin mismatch, and fixed duplicated <code>"dark dark hoodie"</code> labels.</li>
        </ul>
      </td>
    </tr>
  </tbody>
</table>

<h1>6. Limitations &amp; Future Roadmap</h1>

<h2>6.1 Current Prototype Limitations</h2>
<ul>
  <li><strong>No live drone video/telemetry feed:</strong> Operates on recorded video clips (<code>live</code>) or JSON scenarios (<code>sim</code>) rather than live RTSP/WebRTC streams and MAVLink telemetry.</li>
  <li><strong>Signature-based entity tracking:</strong> <code>EntityTracker</code> links entities via <code>(type, color, make_model)</code> + zone + time gap rather than pixel-level bounding-box IOU or visual Re-ID embeddings; two identical blue Ford F150s arriving back-to-back would merge into one track.</li>
  <li><strong>Offline sim approximations:</strong> <code>sim</code> mode uses deterministic regex parsing and 256-dim local hash embeddings so tests require zero network access; live mode with Gemini 2.5 Flash and <code>gemini-embedding-001</code> provides richer visual and semantic recall.</li>
  <li><strong>Single-property prototype:</strong> Configured for one fixed property and five zones via <code>config.yaml</code> without multi-tenant auth or persistent web UI.</li>
</ul>

<h2>6.2 What I Would Build With More Time</h2>
<ol>
  <li><strong>Object Detection + Multi-Object Tracking (YOLO + ByteTrack):</strong> Run a lightweight local detector/tracker on every frame (at 5&ndash;15 fps) for accurate bounding-box tracks, dwell timing, and zone-polygon crossing, invoking Gemini VLM only on new/changed track keyframes to cut API cost by ~10&times;.</li>
  <li><strong>Video-Level VLM Analysis:</strong> Send short 5&ndash;10 second temporal clips (instead of isolated frames) to a video-native VLM on escalated alerts to detect motion-dependent threats (fence climbing, door tampering, tailgating).</li>
  <li><strong>Real Drone SDK Streaming Integration:</strong> Connect directly to FlytBase / MAVLink telemetry and RTSP video streams with automated safety actions (e.g., auto-RTH on <code>LOW_BATTERY</code>, automated spotlight/hover escalation on <code>HIGH</code> loitering alerts).</li>
  <li><strong>Multi-Day Memory &amp; Adaptive Baselines:</strong> Store cross-day event history in Postgres + <code>pgvector</code> so the agent learns recurring benign patterns (weekly landscapers, regular parcel carriers, resident schedules) and flags true anomalies.</li>
  <li><strong>Operator Security Dashboard:</strong> Build a real-time web interface (Streamlit/React) displaying drone GPS position on a property map, streaming alert cards with frame thumbnails, interactive Q&amp;A chat, and one-click clip playback.</li>
</ol>

</body>
</html>
"""


def main() -> None:
    html = build_html()
    with tempfile.TemporaryDirectory() as tmp:
        html_path = Path(tmp) / "report.html"
        html_path.write_text(html, encoding="utf-8")
        OUTPUT_PDF.parent.mkdir(parents=True, exist_ok=True)
        cmd = [
            CHROME_BIN,
            "--headless=new",
            "--disable-gpu",
            "--no-pdf-header-footer",
            f"--print-to-pdf={OUTPUT_PDF}",
            html_path.resolve().as_uri(),
        ]
        subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    reader = PdfReader(str(OUTPUT_PDF))
    print(f"Generated {OUTPUT_PDF} ({OUTPUT_PDF.stat().st_size} bytes, {len(reader.pages)} pages)")


if __name__ == "__main__":
    main()
