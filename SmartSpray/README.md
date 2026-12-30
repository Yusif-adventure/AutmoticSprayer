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
    tools.py                    # Registered agent tools (sim wired; vision/weather placeholders)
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

The agent hosts `ws://localhost:8765`. Once the browser simulator is open, the top-right **Agent** pill turns green (**Connected**), and you can test commands directly in the terminal (`start`, `stop`, `status`, `tools`, `quit`).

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
