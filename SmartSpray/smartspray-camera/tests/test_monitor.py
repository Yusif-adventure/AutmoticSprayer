"""Fast tests with a fake camera, detector and clock. No webcam or model needed."""
import json
import threading
import time

import numpy as np
import pytest

from smartspray_camera.detector import Person
from smartspray_camera.monitor import CameraConfig, RoomMonitor

rng = np.random.default_rng(0)


def picture():
    return rng.integers(60, 200, (120, 160, 3), dtype=np.uint8)


class FakeDetector:
    count = 0

    def detect(self, frame):
        return [Person((0, 0, 10, 10), 0.9)] * self.count


class Room:
    """Drives a monitor by hand, one frame every 0.5 seconds."""

    def __init__(self):
        self.now = 100.0
        self.detector = FakeDetector()
        self.monitor = RoomMonitor(CameraConfig(), self.detector, clock=lambda: self.now)

    def run(self, seconds, people=0, frame=None):
        self.detector.count = people
        for _ in range(int(seconds * 2)):
            self.now += 0.5
            self.monitor.process_frame(picture() if frame is None else frame)
        return self.monitor.status()


@pytest.fixture
def room():
    return Room()


def test_unknown_before_first_frame(room):
    s = room.monitor.status()
    assert (s["camera_working"], s["room_occupied"], s["room_confirmed_empty"]) == (False, None, False)


def test_counts_people(room):
    s = room.run(1, people=2)
    assert s["person_count"] == 2 and s["room_occupied"] is True and s["camera_working"]
    json.dumps(s)


def test_empty_only_after_clear_period(room):
    s = room.run(9)
    assert s["room_occupied"] is None and not s["room_confirmed_empty"]
    s = room.run(3)
    assert s["room_occupied"] is False and s["room_confirmed_empty"]


def test_one_missed_detection_does_not_clear_room(room):
    room.run(5, people=1)
    s = room.run(1, people=0)
    assert s["person_count"] == 0 and s["room_occupied"] is True


def test_stays_occupied_until_confirmed_empty(room):
    room.run(2, people=1)
    seen = [room.run(0.5)["room_occupied"] for _ in range(24)]
    assert None not in seen and seen[0] is True and seen[-1] is False


def test_person_entering_cancels_empty_at_once(room):
    assert room.run(12)["room_confirmed_empty"]
    assert not room.run(0.5, people=1)["room_confirmed_empty"]


@pytest.mark.parametrize("value,expected", [(0, "too_dark"), (120, "blocked")])
def test_dark_or_covered_camera(room, value, expected):
    room.run(12)
    s = room.run(1, frame=np.full((120, 160, 3), value, np.uint8))
    assert s["camera_status"] == expected
    assert (s["camera_working"], s["person_count"], s["room_occupied"]) == (False, None, None)
    assert not s["room_confirmed_empty"]


def test_frozen_camera(room):
    assert room.run(7, frame=picture())["camera_status"] == "frozen"


def test_old_result_is_not_trusted(room):
    room.run(12)
    room.now += 4
    s = room.monitor.status()
    assert s["camera_status"] == "stale" and not s["room_confirmed_empty"]


def test_countdown_restarts_after_gap(room):
    room.run(12)
    room.now += 60
    assert not room.run(1)["room_confirmed_empty"]


class FakeCapture:
    def __init__(self, frames, hang=None):
        self.frames, self.hang = frames, hang

    def isOpened(self):
        return True

    def get(self, _):
        return 0

    def read(self):
        time.sleep(0.005)
        if self.frames <= 0:
            if self.hang:
                self.hang.wait(5)
            return False, None
        self.frames -= 1
        return True, picture()

    def release(self):
        pass


def wait_for(condition, timeout=4):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if condition():
            return True
        time.sleep(0.01)
    return False


FAST = dict(detect_every_s=0.01, clear_after_s=0.2, max_result_age_s=0.3, retry_every_s=0.05)


def test_reconnects_after_unplug():
    opened = []

    def open_capture(_):
        opened.append(1)
        return FakeCapture(5 if len(opened) == 1 else 10_000)

    m = RoomMonitor(CameraConfig(**FAST), FakeDetector(), open_capture=open_capture)
    m.start()
    try:
        assert wait_for(lambda: len(opened) >= 2 and m.status()["room_confirmed_empty"])
    finally:
        m.stop()
    assert not m.status()["camera_working"]


def test_on_change_fires_even_if_camera_hangs():
    release, events = threading.Event(), []
    m = RoomMonitor(CameraConfig(**FAST), FakeDetector(), on_change=events.append,
                    open_capture=lambda _: FakeCapture(100, hang=release))
    m.start()
    try:
        assert wait_for(lambda: len(events) >= 2)
        assert [e["room_confirmed_empty"] for e in events[:2]] == [True, False]
        assert events[1]["camera_status"] == "stale"
    finally:
        release.set()
        m.stop()
