"""Tool definitions and registry for the SmartSpray intelligent agent.

Milestone 6:
- Defines the full set of tool contracts planned in the roadmap.
- Wires simulator-control tools (`start_spray`, `stop_spray`, `get_simulator_status`)
  directly to the WebSocket `SimulatorBridge`.
- Leaves weather, spray calculation, and alarm tools as well-typed
  placeholders to be implemented in Milestone 8.

Milestone 7:
- Wires `check_room_occupancy` to the webcam module in `SmartSpray/smartspray-camera`.
"""

from __future__ import annotations

import logging
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Awaitable, Callable

from communication import SimulatorBridge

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


class SmartSprayTools:
    """Encapsulates all tools the SmartSpray agent can invoke."""

    def __init__(self, bridge: SimulatorBridge) -> None:
        self.bridge = bridge
        self._camera: Any = None  # RoomMonitor, set by start_camera()
        self.registry: dict[str, ToolDefinition] = self._build_registry()

    def _build_registry(self) -> dict[str, ToolDefinition]:
        tools = [
            ToolDefinition(
                name="start_spray",
                description="Send the start_spray command to the browser simulator.",
                parameters={},
                status="implemented",
                handler=self.start_spray,
            ),
            ToolDefinition(
                name="stop_spray",
                description="Send the stop_spray command to the browser simulator.",
                parameters={},
                status="implemented",
                handler=self.stop_spray,
            ),
            ToolDefinition(
                name="get_simulator_status",
                description="Request live spraying status and head angle from the simulator.",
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
                description="Fetch current local weather conditions from a weather API.",
                parameters={"location": "City or coordinates string"},
                status="placeholder (Milestone 8)",
                handler=self.get_weather,
            ),
            ToolDefinition(
                name="calculate_spray_duration",
                description="Calculate safe and effective spray duration from conditions.",
                parameters={"room_size_m2": "Room area in square meters"},
                status="placeholder (Milestone 8)",
                handler=self.calculate_spray_duration,
            ),
            ToolDefinition(
                name="trigger_alarm",
                description="Emit a warning alarm when spraying is approaching or blocked.",
                parameters={"message": "Warning message to announce"},
                status="placeholder (Milestone 8)",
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
        return await tool.handler(**kwargs)

    # --- Implemented simulator tools (Milestone 6) ---

    async def start_spray(self) -> dict[str, Any]:
        return await self.bridge.start_spray()

    async def stop_spray(self) -> dict[str, Any]:
        return await self.bridge.stop_spray()

    async def get_simulator_status(self) -> dict[str, Any]:
        return await self.bridge.get_status()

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

    # --- Placeholder tools (Milestone 8) ---

    async def get_weather(self, location: str = "") -> dict[str, Any]:
        return {
            "ok": False,
            "error": "not_implemented_yet",
            "milestone": 8,
            "location": location,
        }

    async def calculate_spray_duration(self, room_size_m2: float = 0.0) -> dict[str, Any]:
        return {
            "ok": False,
            "error": "not_implemented_yet",
            "milestone": 8,
            "room_size_m2": room_size_m2,
        }

    async def trigger_alarm(self, message: str = "") -> dict[str, Any]:
        return {
            "ok": False,
            "error": "not_implemented_yet",
            "milestone": 8,
            "message": message,
        }
