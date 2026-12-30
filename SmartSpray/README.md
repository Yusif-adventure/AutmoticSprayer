# SmartSpray – Intelligent Mosquito Spraying System

Semester project for **Designing Intelligent Agents (DCIT 403)**.

SmartSpray uses an intelligent Python agent to decide when mosquito spraying should take place based on environmental observations (including webcam-based room occupancy detection), schedules, weather data, and safety conditions. The Three.js web simulator visually demonstrates the spraying process and receives commands from the agent via WebSockets.

## Project Structure

```text
SmartSpray/
  simulator/
    public/
      models/
        Automated_Sprayer.glb   # Place your exported Onshape GLB here
    src/
      main.js                   # Scene, camera, renderer, OrbitControls, UI loop
      sprayer.js                # GLB loading, model inspection, fitting, (later) Part 2 oscillation
      mist.js                   # Mist particle system (Milestone 3)
      communication.js          # WebSocket interface (Milestone 5)
      style.css                 # Dashboard styling
    index.html
    package.json
  agent/
    agent.py                    # Agent entry point & WebSocket CLI (Milestone 6)
    communication.py            # Async WebSocket server for simulator comms
    tools.py                    # Registered agent tools and spraying safety checks
    config.py                   # Location, dose, flow rate and safety limits (Milestone 8)
    weather.py                  # Open-Meteo weather lookup (Milestone 8)
    alarm.py                    # Warning sound (Milestone 8)
    tests/                      # Tool tests, no webcam or browser needed
    requirements.txt            # Python dependencies
  README.md
```

## Setup & Running the Simulator (Windows 11)

1. Place your exported 3D model at:
   ```text
   SmartSpray/simulator/public/models/Automated_Sprayer.glb
   ```
2. Install dependencies:
   ```powershell
   cd SmartSpray\simulator
   npm install
   ```
3. Start the local dev server:
   ```powershell
   npm run dev
   ```
4. Open the local URL shown in the terminal (usually `http://localhost:5173`).

## WebSocket Interface (Python Agent Integration)

The simulator connects automatically to `ws://localhost:8765` (override via query parameter, e.g. `http://localhost:5173/?ws=ws://localhost:9000`). Manual Start/Stop buttons continue to work when no agent is connected.

### Commands (Agent → Simulator)

```json
{ "command": "start_spray" }
{ "command": "stop_spray" }
{ "command": "get_status" }
```

### Status & Acknowledgment Messages (Simulator → Agent)

```json
{
  "type": "status",
  "spraying": false,
  "durationSeconds": 0.0,
  "angleDegrees": 0.0,
  "modelLoaded": true,
  "timestamp": "2026-12-30T01:02:27.000Z"
}
```

```json
{
  "type": "ack",
  "command": "start_spray",
  "ok": true,
  "spraying": true
}
```

## Setup & Running the Python Agent Backend (Milestone 6)

```powershell
cd SmartSpray\agent
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python agent.py
```

The agent hosts `ws://localhost:8765`. Once the browser simulator is open, the top-right **Agent** pill turns green (**Connected**), and you can test commands directly in the terminal (`room`, `weather`, `calc`, `alarm`, `start`, `stop`, `status`, `tools`, `quit`).

## Intelligent Tools (Milestone 8)

| Tool | Argument | Purpose |
|---|---|---|
| `check_room_occupancy` | none | Is the room confirmed empty? |
| `get_weather` | `location` | Temperature, humidity, rain and wind (Open-Meteo) |
| `calculate_spray_duration` | `room_size_m2` | Amount of product and seconds to spray |
| `trigger_alarm` | `message` | Sound the warning |
| `start_spray` | `duration_seconds` | Start, if every safety check passes |
| `stop_spray` | none | Stop now |
| `get_simulator_status` | none | Live status and why the last spray stopped |

`start_spray` is refused unless the room is confirmed empty, the alarm sounded at least 10 seconds ago (and under 5 minutes ago), and the duration is within the limit. While spraying, a watchdog stops the sprayer when time is up, someone enters, or the camera fails.

The dose and flow rate in `agent/config.py` are **example values**. Replace them with the figures for your product and nozzle.

The checks apply to the agent. The simulator's own Start button is a manual test control and bypasses them.

Try it in the agent terminal: `room`, `calc 12`, `alarm`, wait 10 seconds, `start 16`.

Run the tests from `SmartSpray\agent` with `python -m pytest`.

Weather data by [Open-Meteo.com](https://open-meteo.com/) (CC BY 4.0).

## Milestones

- **Milestone 1:** Vite + Three.js setup and loading `Atomated_Sprayer_Assembly.glb` with inspection logging.
- **Milestone 2:** Identify `Part 2` pivot/axis from actual geometry (`Part 3` center) and implement 60° horizontal oscillation.
- **Milestone 3:** Implement the mist particle effect emerging from the nozzle opening.
- **Milestone 4:** Activate Start/Stop controls, status pill, and spray duration tracking.
- **Milestone 5:** Prepare WebSocket interface for integration with the Python intelligent agent.
- **Milestone 6:** Build the Python agent backend (`.venv`, `communication.py`, `tools.py`, `agent.py`).
- **Milestone 7:** Integrate the PC webcam (OpenCV + person detection).
- **Milestone 8:** Implement intelligent tools (camera, weather API, spray calculation, alarm).
- **Milestone 9:** Implement agent reasoning and decision-making.
- **Milestone 10:** Integrate everything end-to-end and test the complete workflow.
