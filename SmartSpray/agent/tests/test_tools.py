"""Tests with a fake camera, simulator, alarm and weather service."""
import asyncio
import json

import pytest
import requests
import websockets

import config
import tools as tools_module
import weather
from communication import SimulatorBridge
from tools import SmartSprayTools


class FakeCamera:
    empty = True
    working = True

    def status(self):
        return {
            "camera_working": self.working,
            "camera_status": "ok" if self.working else "disconnected",
            "person_count": (0 if self.empty else 1) if self.working else None,
            "room_occupied": (not self.empty) if self.working else None,
            "room_confirmed_empty": self.empty and self.working,
            "message": "fake camera",
        }


class FakeSimulator:
    """Speaks the same protocol as simulator/src/main.js."""

    def __init__(self):
        self.spraying = False
        self.commands = []
        self.ignore = set()  # commands that get no reply
        self.model_loaded = True

    async def run(self, url):
        async with websockets.connect(url) as ws:
            async for raw in ws:
                command = json.loads(raw)["command"]
                self.commands.append(command)
                if self.model_loaded and command != "get_status":
                    self.spraying = command == "start_spray"
                if command in self.ignore:
                    continue
                reply = {"type": "ack", "command": command, "ok": self.model_loaded}
                if command == "get_status":
                    reply = {"type": "status"}
                await ws.send(json.dumps({**reply, "spraying": self.spraying}))


@pytest.fixture(autouse=True)
def fast(monkeypatch):
    monkeypatch.setattr(config, "ALARM_LEAD_SECONDS", 0.0)
    monkeypatch.setattr(config, "WATCH_INTERVAL_SECONDS", 0.02)
    monkeypatch.setattr(tools_module, "sound_alarm", lambda message: None)


def scenario(test, connect=True):
    """Run test(tools, camera, simulator) against a real WebSocket connection."""

    async def main():
        bridge = SimulatorBridge(port=0)
        await bridge.start()
        port = bridge._server.sockets[0].getsockname()[1]
        host = bridge._server.sockets[0].getsockname()[0]
        host = f"[{host}]" if ":" in host else host
        tools, camera, simulator = SmartSprayTools(bridge), FakeCamera(), FakeSimulator()
        tools._camera = camera
        client = None
        if connect:
            client = asyncio.create_task(simulator.run(f"ws://{host}:{port}"))
            while not bridge.is_connected:
                await asyncio.sleep(0.01)
        try:
            await test(tools, camera, simulator)
        finally:
            await tools.shutdown()
            await bridge.stop()
            if client:
                await client

    asyncio.run(asyncio.wait_for(main(), 20))


def test_sprays_then_stops_on_time():
    async def run(tools, camera, sim):
        await tools.invoke("trigger_alarm")
        assert (await tools.invoke("start_spray", duration_seconds=0.3))["ok"]
        assert sim.spraying
        await asyncio.sleep(0.6)
        assert not sim.spraying
        assert (await tools.invoke("get_simulator_status"))["last_stop_reason"] == "finished"
        # Every spray needs its own alarm.
        assert (await tools.invoke("start_spray", duration_seconds=1))["error"] == "alarm_required"

    scenario(run)


@pytest.mark.parametrize("fault", ["person", "camera"])
def test_stops_when_room_is_in_doubt(fault):
    async def run(tools, camera, sim):
        await tools.invoke("trigger_alarm")
        await tools.invoke("start_spray", duration_seconds=30)
        assert sim.spraying
        if fault == "person":
            camera.empty = False
        else:
            camera.working = False
        await asyncio.sleep(0.2)
        assert not sim.spraying
        assert tools._last_stop_reason == "room_not_confirmed_empty"

    scenario(run)


@pytest.mark.parametrize("fault", ["person", "camera", "no_camera"])
def test_refuses_unless_room_is_confirmed_empty(fault):
    async def run(tools, camera, sim):
        await tools.invoke("trigger_alarm")
        camera.empty = fault != "person"
        camera.working = fault != "camera"
        if fault == "no_camera":
            tools._camera = None
        result = await tools.invoke("start_spray", duration_seconds=5)
        assert result["error"] == "room_not_confirmed_empty"
        assert sim.commands == []

    scenario(run)


@pytest.mark.parametrize("value", [0, -1, 61, float("nan"), float("inf"), "abc", None, True])
def test_refuses_unsafe_duration(value):
    async def run(tools, camera, sim):
        await tools.invoke("trigger_alarm")
        result = await tools.invoke("start_spray", duration_seconds=value)
        assert result["error"] == "unsafe_duration" and sim.commands == []

    scenario(run)


def test_alarm_rules(monkeypatch):
    async def run(tools, camera, sim):
        start = lambda: tools.invoke("start_spray", duration_seconds=5)
        assert (await start())["error"] == "alarm_required"
        monkeypatch.setattr(config, "ALARM_LEAD_SECONDS", 10.0)
        await tools.invoke("trigger_alarm")
        assert (await start())["error"] == "alarm_too_recent"
        tools._alarm_at -= 400
        assert (await start())["error"] == "alarm_required"
        assert sim.commands == []

    scenario(run)


def test_failed_alarm_does_not_count(monkeypatch):
    def broken(message):
        raise RuntimeError("no speaker")

    monkeypatch.setattr(tools_module, "sound_alarm", broken)

    async def run(tools, camera, sim):
        assert (await tools.invoke("trigger_alarm"))["error"] == "alarm_failed"
        assert (await tools.invoke("start_spray", duration_seconds=5))["error"] == "alarm_required"

    scenario(run)


def test_manual_stop_and_second_start():
    async def run(tools, camera, sim):
        await tools.invoke("trigger_alarm")
        await tools.invoke("start_spray", duration_seconds=30)
        again = await tools.invoke("start_spray", duration_seconds=30)
        assert again["error"] == "already_spraying"
        assert (await tools.invoke("stop_spray"))["ok"] and not sim.spraying

    scenario(run)


def test_person_enters_while_start_reply_is_lost():
    async def run(tools, camera, sim):
        sim.ignore = {"start_spray"}
        await tools.invoke("trigger_alarm")
        starting = asyncio.create_task(tools.invoke("start_spray", duration_seconds=30))
        await asyncio.sleep(0.1)
        camera.empty = False
        await asyncio.sleep(0.2)
        assert not sim.spraying  # stopped without waiting for the start reply
        assert not (await starting)["ok"]

    scenario(run)


def test_unconfirmed_stop_is_retried():
    async def run(tools, camera, sim):
        await tools.invoke("trigger_alarm")
        await tools.invoke("start_spray", duration_seconds=30)
        sim.ignore = {"stop_spray"}
        assert not (await tools.invoke("stop_spray"))["ok"]
        sim.ignore = set()
        await asyncio.sleep(3.5)
        assert sim.commands.count("stop_spray") >= 2 and tools._spray_deadline is None

    scenario(run)


def test_model_not_loaded():
    async def run(tools, camera, sim):
        sim.model_loaded = False
        await tools.invoke("trigger_alarm")
        assert (await tools.invoke("start_spray", duration_seconds=5))["error"] == "simulator_refused"
        assert tools._spray_deadline is None

    scenario(run)


def test_simulator_not_connected():
    async def run(tools, camera, sim):
        await tools.invoke("trigger_alarm")
        result = await tools.invoke("start_spray", duration_seconds=5)
        assert result["error"] == "simulator_not_connected" and tools._spray_deadline is None

    scenario(run, connect=False)


def test_calculation(monkeypatch):
    monkeypatch.setattr(config, "CEILING_HEIGHT_M", 2.5)
    monkeypatch.setattr(config, "DOSE_ML_PER_M3", 0.4)
    monkeypatch.setattr(config, "FLOW_RATE_ML_PER_S", 2.0)

    async def run(tools, camera, sim):
        result = await tools.invoke("calculate_spray_duration", room_size_m2="20")
        assert (result["room_volume_m3"], result["amount_ml"], result["duration_seconds"]) == (50, 20, 10)
        big = await tools.invoke("calculate_spray_duration", room_size_m2=1000)
        assert big["error"] == "over_time_limit"
        assert (await tools.invoke("calculate_spray_duration", room_size_m2=0))["error"] == "invalid_room_size"
        assert (await tools.invoke("calculate_spray_duration"))["error"] == "bad_arguments"

    scenario(run, connect=False)


class Reply:
    def __init__(self, data):
        self.data = data

    def raise_for_status(self):
        pass

    def json(self):
        return self.data


CURRENT = {"current": {"time": "2026-12-30T19:00", "temperature_2m": 28.1, "precipitation": 0.2,
                       "relative_humidity_2m": 80, "wind_speed_10m": 9.5}}


def test_weather(monkeypatch):
    calls = []

    def get(url, params, timeout):
        calls.append((url, params))
        if url == weather.GEOCODING_URL:
            found = [{"name": "Paris", "country": "France", "latitude": 48.85, "longitude": 2.35}]
            return Reply({"results": found} if params["name"] == "Paris" else {})
        return Reply(CURRENT)

    monkeypatch.setattr(requests, "get", get)
    result = weather.fetch_weather("Paris")
    assert result["ok"] and result["location"] == "Paris, France" and result["raining"]
    assert calls[-1][1]["latitude"] == 48.85
    assert weather.fetch_weather("nowhere")["error"] == "location_not_found"
    calls.clear()
    assert weather.fetch_weather("5.6, -0.19")["ok"] and len(calls) == 1
    assert weather.fetch_weather("")["error"] == "no_location"


def test_weather_offline(monkeypatch):
    def get(*args, **kwargs):
        raise requests.ConnectionError("offline")

    monkeypatch.setattr(requests, "get", get)
    assert weather.fetch_weather("Paris")["error"] == "weather_service_unavailable"
