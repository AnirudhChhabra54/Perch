# Feature Specification: Drone Security Analyst Agent

## 1. Overview & Value Proposition

Property owners operating docked autonomous drones (e.g., commercial campuses, warehouses, solar farms, estates) run scheduled daily perimeter patrols that generate hours of raw video and telemetry. Reviewing that footage manually is slow, error-prone, and reactive.

The **Drone Security Analyst Agent** converts raw patrol video and drone telemetry into actionable security intelligence:
- **Immediate awareness:** Flags suspicious activity as patrol frames are processed rather than hours later.
- **Persistent memory:** Turns unstructured video into a searchable, timestamped event log tied to property zones and tracked entities.
- **On-demand investigation:** Lets an operator ask plain-English questions ("Did any white pickup truck appear near the north gate after 10 PM?") and receive concise patrol briefings without scrubbing video.

## 2. Operating Context

- **Deployment model:** Single docked drone patrolling a fixed property with known named zones (e.g., `main_gate`, `loading_dock`, `perimeter_north`, `parking_lot`).
- **Patrol cadence:** Scheduled daily (or multi-shift) patrols producing video clips plus synchronized telemetry (timestamp, GPS/zone, altitude, heading, battery).
- **Execution modes:**
  - `live`: Samples frames from real video files and analyzes them with Gemini VLM (disk-cached by frame hash, with exponential backoff on rate limits).
  - `sim`: Replays structured text-described frames from `data/scenario.json` with zero external API calls. Used for deterministic testing and offline demos.

## 3. Core Requirements

### (a) Real-Time Rule-Based Alerts
- Evaluate deterministic security rules as each frame's structured observations and tracked entities are ingested.
- Support configurable rules in `config.yaml`, including:
  - **After-hours activity:** Person or vehicle detected in a zone outside permitted hours.
  - **Loitering:** Same tracked entity remains in a zone longer than a configured threshold.
  - **Repeat appearance:** Same vehicle or person re-enters the property or sensitive zone across multiple windows.
  - **Restricted zone intrusion:** Unauthorized entity class detected in a restricted area.
- Each alert records severity (`low`, `medium`, `high`), rule name, timestamp, zone, entity ID, rationale, and source frame reference.

### (b) Searchable Frame-by-Frame Event Memory
- Store every sampled frame as a structured event containing timestamp, zone/telemetry, natural-language scene description, detected entities (class, attributes, tracked entity ID), and frame hash.
- Support **hybrid retrieval**:
  - Exact filtering and keyword/full-text search (time range, zone, entity type/ID, alert status, exact terms like license/color).
  - Semantic similarity search for open-ended queries (e.g., "someone carrying a ladder near a fence").
- Persist locally on disk so events survive restarts and can be queried across patrols.

### (c) Natural-Language Q&A and Video Summary
- **Analyst Q&A:** Provide a tool-using conversational agent over the event index that answers natural-language questions grounded in retrieved frame events and alerts, citing timestamps and zones.
- **Patrol Summary:** Generate a concise, chronological security briefing for a patrol (highlights, alert digest, notable entity movements, and all-clear zones) using a rolling-summary strategy that scales to long videos.

## 4. Prototype Scope & Non-Goals

- **In scope:** End-to-end CLI pipeline (`ingest`, `query`, `summarize`, `alerts`), deterministic `sim` mode with pytest suite, `live` mode with cached Gemini calls, optional lightweight UI.
- **Out of scope:** Live RTSP/WebRTC drone control, flight path planning, cloud multi-tenant auth, and real-time facial recognition.
