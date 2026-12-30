"""The camera tool for the SmartSpray agent (used by Milestones 8 to 10)."""
import threading

from .monitor import CameraConfig, RoomMonitor

# JSON Schema tool definition. Some LLM APIs name "input_schema" "parameters".
CHECK_ROOM_TOOL = {
    "name": "check_room",
    "description": (
        "Check the room with the camera. Returns the number of people seen, whether the "
        "room is occupied, and whether the camera is working. Spraying may only start "
        "when room_confirmed_empty is true. room_occupied is null when the status is "
        "unknown: treat null as occupied. Call this again right before spraying, because "
        "older results go out of date."
    ),
    "input_schema": {"type": "object", "properties": {}, "required": []},
}

_monitor: RoomMonitor | None = None
_lock = threading.Lock()


def start_camera(config: CameraConfig | None = None, on_change=None) -> RoomMonitor:
    """Call once when the agent starts. Later calls return the same monitor."""
    global _monitor
    with _lock:
        if _monitor is None:
            _monitor = RoomMonitor(config, on_change=on_change)
            _monitor.start()
        elif config is not None or on_change is not None:
            raise RuntimeError("The camera is already running. Call stop_camera() first.")
        return _monitor


def check_room() -> dict:
    """The function behind CHECK_ROOM_TOOL. Returns at once, so it is safe in asyncio."""
    return start_camera().status()


def stop_camera() -> None:
    global _monitor
    with _lock:
        if _monitor is not None:
            _monitor.stop()
            _monitor = None
