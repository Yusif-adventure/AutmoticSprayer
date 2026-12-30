"""SmartSpray Python Intelligent Agent entry point (Milestones 6 to 8).

Hosts the WebSocket server (ws://localhost:8765) for the Three.js browser
simulator and exposes the agent tool layer. Includes a simple interactive CLI
to try every tool by hand before adding autonomous reasoning (Milestone 9).
"""

from __future__ import annotations

import asyncio
import json
import logging

from communication import SimulatorBridge
from tools import SmartSprayTools

logging.basicConfig(
    level=logging.INFO,
    format="[%(asctime)s] %(levelname)s %(name)s: %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("smartspray.agent")


class SmartSprayAgent:
    """Core backend coordinator for the SmartSpray intelligent agent."""

    def __init__(self, host: str = "localhost", port: int = 8765) -> None:
        self.bridge = SimulatorBridge(host=host, port=port)
        self.tools = SmartSprayTools(self.bridge)

    async def start(self) -> None:
        await self.bridge.start()
        self.tools.start_camera()

    async def shutdown(self) -> None:
        await self.tools.shutdown()
        self.tools.stop_camera()
        await self.bridge.stop()

    async def run_cli(self) -> None:
        """Interactive console for testing the tools by hand."""
        print("\nSmartSpray Agent Backend ready.")
        print(f"WebSocket server: {self.bridge.url}")
        print("Open the browser simulator to connect, then type a command:")
        print("  room             - check the room with the webcam")
        print("  weather [city]   - get the current weather")
        print("  calc <m2>        - work out the spray time for a room")
        print("  alarm [message]  - sound the warning (needed before spraying)")
        print("  start <seconds>  - start spraying, if it is safe")
        print("  stop             - stop spraying")
        print("  status           - request live simulator status")
        print("  tools            - list registered agent tools")
        print("  quit             - shut down the agent backend\n")

        # command -> (tool name, name of its argument or None)
        commands = {
            "room": ("check_room_occupancy", None),
            "weather": ("get_weather", "location"),
            "calc": ("calculate_spray_duration", "room_size_m2"),
            "alarm": ("trigger_alarm", "message"),
            "start": ("start_spray", "duration_seconds"),
            "stop": ("stop_spray", None),
            "status": ("get_simulator_status", None),
        }

        while True:
            try:
                raw = await asyncio.to_thread(input, "smartspray> ")
            except (EOFError, KeyboardInterrupt):
                print()
                break

            cmd, _, value = raw.strip().partition(" ")
            cmd, value = cmd.lower(), value.strip()
            if not cmd:
                continue

            if cmd in {"quit", "exit"}:
                break

            if cmd == "tools":
                print(json.dumps(self.tools.list_tools(), indent=2))
            elif cmd in commands:
                tool, argument = commands[cmd]
                kwargs = {argument: value} if argument and value else {}
                result = await self.tools.invoke(tool, **kwargs)
                print(json.dumps(result, indent=2))
            else:
                print(f"Unknown command: {cmd!r}. Try: {', '.join(commands)}, tools, quit.")


async def main() -> None:
    agent = SmartSprayAgent()
    await agent.start()
    try:
        await agent.run_cli()
    finally:
        await agent.shutdown()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
