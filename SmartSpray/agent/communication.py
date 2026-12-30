"""WebSocket communication layer between the SmartSpray Python agent and the
Three.js browser simulator.

Protocol matches `SmartSpray/simulator/src/communication.js`:
- Server listens on ws://localhost:8765 by default.
- Agent -> Simulator commands:
    {"command": "start_spray"}
    {"command": "stop_spray"}
    {"command": "get_status"}
- Simulator -> Agent messages:
    {"type": "status", "spraying": bool, "durationSeconds": float, ...}
    {"type": "ack", "command": str, "ok": bool, "spraying": bool}
"""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

import websockets
from websockets.asyncio.server import ServerConnection

logger = logging.getLogger("smartspray.communication")


class SimulatorBridge:
    """Hosts a WebSocket server that the browser simulator connects to."""

    def __init__(self, host: str = "localhost", port: int = 8765) -> None:
        self.host = host
        self.port = port
        self._server: websockets.Server | None = None
        self._clients: set[ServerConnection] = set()
        self.last_status: dict[str, Any] = {}
        self.last_ack: dict[str, Any] = {}
        # Waiting acks by command, so a stop sent during a start gets its own reply.
        self._pending_acks: dict[str, list[asyncio.Future[dict[str, Any]]]] = {}
        self._pending_status: asyncio.Future[dict[str, Any]] | None = None

    @property
    def is_connected(self) -> bool:
        return len(self._clients) > 0

    @property
    def url(self) -> str:
        return f"ws://{self.host}:{self.port}"

    async def start(self) -> None:
        """Start listening for incoming simulator connections."""
        self._server = await websockets.serve(
            self._handle_client,
            self.host,
            self.port,
        )
        logger.info("WebSocket server listening on %s", self.url)

    async def stop(self) -> None:
        """Close all connected clients and shut down the WebSocket server."""
        for client in list(self._clients):
            await client.close()
        self._clients.clear()

        if self._server is not None:
            self._server.close()
            await self._server.wait_closed()
            self._server = None
            logger.info("WebSocket server stopped")

    async def _handle_client(self, websocket: ServerConnection) -> None:
        self._clients.add(websocket)
        logger.info(
            "Simulator connected (%s). Active clients: %d",
            websocket.remote_address,
            len(self._clients),
        )
        try:
            async for raw_message in websocket:
                self._process_message(raw_message)
        except websockets.ConnectionClosed:
            pass
        finally:
            self._clients.discard(websocket)
            logger.info(
                "Simulator disconnected. Active clients: %d",
                len(self._clients),
            )

    def _process_message(self, raw_message: str | bytes) -> None:
        try:
            payload = json.loads(raw_message)
        except json.JSONDecodeError:
            logger.warning("Ignored non-JSON message from simulator: %r", raw_message)
            return

        msg_type = payload.get("type")
        if msg_type == "status":
            self.last_status = payload
            logger.info(
                "Simulator status | spraying=%s | duration=%.2fs | angle=%.2f° | modelLoaded=%s",
                payload.get("spraying"),
                float(payload.get("durationSeconds", 0.0)),
                float(payload.get("angleDegrees", 0.0)),
                payload.get("modelLoaded"),
            )
            if self._pending_status and not self._pending_status.done():
                self._pending_status.set_result(payload)
        elif msg_type == "ack":
            self.last_ack = payload
            logger.info(
                "Simulator ack | command=%s | ok=%s | spraying=%s",
                payload.get("command"),
                payload.get("ok"),
                payload.get("spraying"),
            )
            for future in self._pending_acks.get(payload.get("command"), []):
                if not future.done():
                    future.set_result(payload)
        else:
            logger.debug("Received simulator message: %s", payload)

    async def _broadcast(self, payload: dict[str, Any]) -> int:
        if not self._clients:
            return 0
        encoded = json.dumps(payload)
        dead: list[ServerConnection] = []
        sent = 0
        for client in list(self._clients):
            try:
                await client.send(encoded)
                sent += 1
            except websockets.ConnectionClosed:
                dead.append(client)
        for client in dead:
            self._clients.discard(client)
        return sent

    async def send_command(
        self,
        command: str,
        *,
        expect: str = "ack",
        timeout: float = 3.0,
    ) -> dict[str, Any]:
        """Send a command to the simulator and wait for its ack or status reply."""
        if not self.is_connected:
            return {
                "ok": False,
                "error": "simulator_not_connected",
                "command": command,
            }

        loop = asyncio.get_running_loop()
        future: asyncio.Future[dict[str, Any]] = loop.create_future()
        if expect == "status":
            self._pending_status = future
        else:
            self._pending_acks.setdefault(command, []).append(future)

        try:
            sent = await self._broadcast({"command": command})
            if sent == 0:
                return {
                    "ok": False,
                    "error": "send_failed",
                    "command": command,
                }
            response = await asyncio.wait_for(future, timeout=timeout)
            return {"ok": True, "response": response}
        except asyncio.TimeoutError:
            return {
                "ok": False,
                "error": "timeout_waiting_for_simulator",
                "command": command,
            }
        finally:
            if expect == "status" and self._pending_status is future:
                self._pending_status = None
            if expect == "ack":
                self._pending_acks[command].remove(future)

    async def start_spray(self) -> dict[str, Any]:
        """Command the simulator to start spraying."""
        return await self.send_command("start_spray", expect="ack")

    async def stop_spray(self) -> dict[str, Any]:
        """Command the simulator to stop spraying."""
        return await self.send_command("stop_spray", expect="ack")

    async def get_status(self) -> dict[str, Any]:
        """Request current live telemetry from the simulator."""
        return await self.send_command("get_status", expect="status")
