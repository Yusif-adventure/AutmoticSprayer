"""Tool definitions and registry for the SmartSpray intelligent agent.

Milestone 6:
- Defines the full set of tool contracts planned in the roadmap.
- Wires simulator-control tools (`start_spray`, `stop_spray`, `get_simulator_status`)
  directly to the WebSocket `SimulatorBridge`.

Milestone 7:
- Wires `check_room_occupancy` to the webcam module in `SmartSpray/smartspray-camera`.

Milestone 8:
- Adds the weather, spray calculation and alarm tools.
- `start_spray` checks the room, the alarm and the duration itself, so spraying
  stays safe even if the agent's reasoning is wrong. While spraying, a watchdog
  stops the sprayer when time is up or the room is no longer confirmed empty.
"""

from __future__ import annotations

import asyncio
import inspect
import logging
import math
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Awaitable, Callable

import config
from alarm import sound_alarm
from communication import SimulatorBridge
from weather import fetch_weather

# The webcam module lives next to the agent folder.
sys.path.append(str(Path(__file__).resolve().parent.parent / "smartspray-camera"))

logger = logging.getLogger("smartspray.tools")

ToolHandler = Callable[..., Awaitable[dict[str, Any]]]


@dataclass(frozen=True)
class ToolDefinition:
    """Metadata describing a tool available to the intelligent agent."""

    name: str
    description: str
    parameters: dict[str, str]
    status: str  # "implemented" | "placeholder"
    handler: ToolHandler


def _positive_number(value: Any) -> float | None:
    """Return value as a float if it is a usable number above zero, else None."""
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) and number > 0 else None


class SmartSprayTools:
    """Encapsulates all tools the SmartSpray agent can invoke."""

    def __init__(self, bridge: SimulatorBridge) -> None:
        self.bridge = bridge
        self._camera: Any = None  # RoomMonitor, set by start_camera()
        self._spray_deadline: float | None = None  # set while spraying
        self._watchdog: asyncio.Task[None] | None = None
        self._last_stop_reason: str | None = None
        self._alarm_at: float | None = None  # when the last alarm finished
        self.registry: dict[str, ToolDefinition] = self._build_registry()

    def _build_registry(self) -> dict[str, ToolDefinition]:
        tools = [
            ToolDefinition(
                name="start_spray",
                description=(
                    "Start spraying for duration_seconds, then stop automatically. "
                    "Refused unless the room is confirmed empty and trigger_alarm was "
                    f"called at least {config.ALARM_LEAD_SECONDS:.0f} seconds ago. "
                    "Spraying also stops if someone enters or the camera fails."
                ),
                parameters={
                    "duration_seconds": "Seconds to spray, from calculate_spray_duration"
                },
                status="implemented",
                handler=self.start_spray,
            ),
            ToolDefinition(
                name="stop_spray",
                description="Stop spraying immediately.",
                parameters={},
                status="implemented",
                handler=self.stop_spray,
            ),
            ToolDefinition(
                name="get_simulator_status",
                description=(
                    "Request live spraying status and head angle from the simulator, "
                    "and why the last spray stopped."
                ),
                parameters={},
                status="implemented",
                handler=self.get_simulator_status,
            ),
            ToolDefinition(
                name="check_room_occupancy",
                description=(
                    "Inspect the room via webcam to detect people. Spraying may only start "
                    "when room_confirmed_empty is true. occupied is null when the room "
                    "status is unknown: treat null as occupied. Call this again right "
                    "before spraying."
                ),
                parameters={},
                status="implemented",
                handler=self.check_room_occupancy,
            ),
            ToolDefinition(
                name="get_weather",
                description="Fetch the current temperature, humidity, rain and wind for a place.",
                parameters={
                    "location": "City, or 'latitude, longitude'. Optional if a default is set"
                },
                status="implemented",
                handler=self.get_weather,
            ),
            ToolDefinition(
                name="calculate_spray_duration",
                description=(
                    "Calculate how much product a room needs and how many seconds to spray."
                ),
                parameters={"room_size_m2": "Room floor area in square meters"},
                status="implemented",
                handler=self.calculate_spray_duration,
            ),
            ToolDefinition(
                name="trigger_alarm",
                description=(
                    "Sound a warning on the PC. Required before every spray, so people "
                    "have time to leave the room."
                ),
                parameters={"message": "Warning message to announce"},
                status="implemented",
                handler=self.trigger_alarm,
            ),
        ]
        return {tool.name: tool for tool in tools}

    def list_tools(self) -> list[dict[str, Any]]:
        """Return summary metadata for every registered tool."""
        return [
            {
                "name": tool.name,
                "description": tool.description,
                "parameters": tool.parameters,
                "status": tool.status,
            }
            for tool in self.registry.values()
        ]

    async def invoke(self, name: str, **kwargs: Any) -> dict[str, Any]:
        """Invoke a registered tool by name."""
        tool = self.registry.get(name)
        if tool is None:
            return {"ok": False, "error": "unknown_tool", "tool": name}
        try:
            inspect.signature(tool.handler).bind(**kwargs)
        except TypeError as exc:
            return {"ok": False, "error": "bad_arguments", "tool": name, "message": str(exc)}
        return await tool.handler(**kwargs)

    # --- Spraying tools (Milestone 6, safety checks added in Milestone 8) ---

    async def start_spray(self, duration_seconds: float) -> dict[str, Any]:
        def refuse(error: str, message: str) -> dict[str, Any]:
            return {"ok": False, "error": error, "message": message}

        if self._spray_deadline is not None:
            return refuse("already_spraying", "Spraying is already in progress.")

        seconds = _positive_number(duration_seconds)
        if seconds is None or seconds > config.MAX_SPRAY_SECONDS:
            return refuse(
                "unsafe_duration",
                f"The duration must be above 0 and at most {config.MAX_SPRAY_SECONDS:g} seconds.",
            )

        room = await self.check_room_occupancy()
        if room["room_confirmed_empty"] is not True:
            return refuse("room_not_confirmed_empty", room["message"])

        now = asyncio.get_running_loop().time()
        since_alarm = None if self._alarm_at is None else now - self._alarm_at
        if since_alarm is None or since_alarm > config.ALARM_VALID_SECONDS:
            return refuse("alarm_required", "Call trigger_alarm before spraying.")
        if since_alarm < config.ALARM_LEAD_SECONDS:
            wait = config.ALARM_LEAD_SECONDS - since_alarm
            return refuse("alarm_too_recent", f"Wait {wait:.0f} more seconds for people to leave.")

        # The watchdog starts first, so the room is watched from the first moment.
        self._spray_deadline = now + seconds
        self._last_stop_reason = None
        self._watchdog = asyncio.create_task(self._watch_spray())

        result = await self.bridge.start_spray()
        if result.get("error") == "simulator_not_connected":
            self._spray_deadline = None  # nothing was sent
            return result
        if not (result["ok"] and result["response"].get("spraying")):
            # Unclear whether it is spraying (e.g. the reply was lost), so stop it.
            await self._stop("start_failed")
            return refuse(result.get("error", "simulator_refused"),
                          "The simulator did not confirm that spraying started.")
        if self._last_stop_reason is not None:
            return refuse("stopped_during_start", f"Stopped: {self._last_stop_reason}.")

        self._alarm_at = None  # the next spray needs a new alarm
        return {"ok": True, "spraying": True, "duration_seconds": seconds}

    async def stop_spray(self) -> dict[str, Any]:
        return await self._stop("stop_requested")

    async def get_simulator_status(self) -> dict[str, Any]:
        result = await self.bridge.get_status()
        return {**result, "last_stop_reason": self._last_stop_reason}

    async def _stop(self, reason: str) -> dict[str, Any]:
        """Send stop. If it is not confirmed, the watchdog keeps retrying."""
        if self._spray_deadline is not None:
            self._last_stop_reason = self._last_stop_reason or reason
            self._spray_deadline = -math.inf  # overdue: the watchdog stops it
        result = await self.bridge.stop_spray()
        if result["ok"] and result["response"].get("spraying") is False:
            self._spray_deadline = None
            return {"ok": True, "spraying": False, "reason": reason}
        logger.error("Stop was not confirmed by the simulator: %s", result)
        return {"ok": False, "error": result.get("error", "stop_not_confirmed"),
                "message": "The simulator did not confirm that spraying stopped."}

    async def _watch_spray(self) -> None:
        """Runs while spraying. Stops on time, or as soon as the room is in doubt."""
        loop = asyncio.get_running_loop()
        while self._spray_deadline is not None:
            room = await self.check_room_occupancy()
            if room["room_confirmed_empty"] is not True:
                logger.warning("Stopping the spray: %s", room["message"])
                await self._stop("room_not_confirmed_empty")
            elif loop.time() >= self._spray_deadline:
                await self._stop("finished")
            await asyncio.sleep(config.WATCH_INTERVAL_SECONDS)

    async def shutdown(self) -> None:
        """Stop any spray in progress. Call before closing the connection."""
        if self._spray_deadline is not None:
            await self._stop("agent_shutdown")
        if self._watchdog is not None:
            self._watchdog.cancel()

    # --- Webcam tool (Milestone 7) ---

    def start_camera(self) -> None:
        """Start watching the room in the background. Call once at agent startup.

        Set the SMARTSPRAY_CAMERA environment variable to use another webcam
        number (e.g. 1) or a video file.
        """
        try:
            from smartspray_camera import CameraConfig, start_camera
        except ImportError as exc:
            logger.warning("Camera not available (%s). Run: pip install -r requirements.txt", exc)
            return
        source = os.environ.get("SMARTSPRAY_CAMERA", "0")
        self._camera = start_camera(
            CameraConfig(source=int(source) if source.isdigit() else source)
        )

    def stop_camera(self) -> None:
        if self._camera is not None:
            from smartspray_camera import stop_camera

            stop_camera()
            self._camera = None

    async def check_room_occupancy(self) -> dict[str, Any]:
        if self._camera is None:
            return {
                "ok": False,
                "error": "camera_not_started",
                "camera_working": False,
                "occupied": None,
                "people_count": None,
                "room_confirmed_empty": False,
                "message": "The camera is not running. Room status is unknown.",
            }
        status = self._camera.status()
        result = {
            "ok": status["camera_working"],
            "camera_working": status["camera_working"],
            "occupied": status["room_occupied"],
            "people_count": status["person_count"],
            "room_confirmed_empty": status["room_confirmed_empty"],
            "message": status["message"],
        }
        if not status["camera_working"]:
            result["error"] = f"camera_{status['camera_status']}"
        return result

    # --- Weather, calculation and alarm tools (Milestone 8) ---

    async def get_weather(self, location: str = "") -> dict[str, Any]:
        # In a thread, so a slow network cannot delay the spray watchdog.
        return await asyncio.to_thread(fetch_weather, location or config.DEFAULT_LOCATION)

    async def calculate_spray_duration(self, room_size_m2: float) -> dict[str, Any]:
        area = _positive_number(room_size_m2)
        if area is None:
            return {"ok": False, "error": "invalid_room_size",
                    "message": "The room size must be a number above 0."}
        volume = area * config.CEILING_HEIGHT_M
        amount = volume * config.DOSE_ML_PER_M3
        seconds = amount / config.FLOW_RATE_ML_PER_S
        result = {
            "ok": True,
            "room_volume_m3": round(volume, 1),
            "amount_ml": round(amount, 1),
            "duration_seconds": round(seconds, 1),
            "using_example_values": config.USING_EXAMPLE_VALUES,
        }
        if seconds > config.MAX_SPRAY_SECONDS:
            result.update(
                ok=False,
                error="over_time_limit",
                message=f"This room needs more than the {config.MAX_SPRAY_SECONDS:g} second limit.",
            )
        return result

    async def trigger_alarm(self, message: str = "Spraying starts soon. Leave the room.") -> dict[str, Any]:
        try:
            await asyncio.to_thread(sound_alarm, message)
        except Exception as exc:  # no alarm means no spraying
            logger.exception("The alarm did not sound")
            return {"ok": False, "error": "alarm_failed", "message": str(exc)}
        self._alarm_at = asyncio.get_running_loop().time()
        return {"ok": True, "message": message,
                "wait_before_spraying_seconds": config.ALARM_LEAD_SECONDS}
