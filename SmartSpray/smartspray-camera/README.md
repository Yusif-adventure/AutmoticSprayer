# SmartSpray camera (Milestone 7)

Watches the room through the PC webcam and tells the agent how many people are there, whether the room is occupied, and whether the camera is working.

## Set up

```
python -m venv .venv
.venv\Scripts\activate          (Mac/Linux: source .venv/bin/activate)
pip install -r requirements.txt
python run_camera.py
```

The first run downloads the detection model (about 6 MB). Press `q` to quit.

- Wrong camera? `python run_camera.py --source 1`
- No webcam? `python run_camera.py --source room.mp4`
- Tests: `python -m pytest`

## Use it from the agent

```python
from smartspray_camera import CHECK_ROOM_TOOL, check_room, start_camera, stop_camera

start_camera(on_change=handle_change)  # once, when the agent starts
result = check_room()                  # when the agent calls the tool
stop_camera()                          # when the agent shuts down
```

`CHECK_ROOM_TOOL` is the tool definition to give the LLM. `check_room()` returns at once, so it is safe in async code.

```json
{
  "camera_working": true,
  "camera_status": "ok",
  "person_count": 2,
  "room_occupied": true,
  "room_confirmed_empty": false,
  "seconds_since_person_seen": 0.2,
  "message": "2 people in the room."
}
```

| Field | Meaning |
|---|---|
| `camera_working` | `false` whenever the camera cannot see properly |
| `camera_status` | `ok`, `starting`, `disconnected`, `stale`, `frozen`, `too_dark`, `blocked`, `model_error`, `error`, `stopped` |
| `person_count` | People visible now; `null` if the camera is not working |
| `room_occupied` | `true`, `false`, or `null` for unknown |
| `room_confirmed_empty` | `true` only after 10 seconds with nobody seen |

## Rules for the other milestones

1. Start spraying only if `room_confirmed_empty` is `true`. Do not use `if not room_occupied`: `null` (unknown) would pass that check.
2. Check in the start-spraying code as well, not only in the LLM's reasoning.
3. Stop spraying from `on_change`. An LLM is too slow to react when someone walks in:

```python
def handle_change(status):
    if not status["room_confirmed_empty"]:
        stop_spraying()
```

`on_change` runs in a background thread. From asyncio, use `loop.call_soon_threadsafe(...)` inside it.

## Limits

- It only sees what the webcam sees. It can miss people under blankets, behind furniture or outside the picture, and it does not detect pets. Keep the alarm before every spray.
- In a dark room it reports `too_dark`, so spraying at dusk needs a light on.
- Images stay on the PC and are never saved.
- The Ultralytics YOLO library is AGPL-3.0. That is fine for a course project; check the licence before selling a product.

Settings such as the 10 seconds are in `CameraConfig` in `smartspray_camera/monitor.py`.
