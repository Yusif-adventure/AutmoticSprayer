"""Watches the room in the background and answers "is anyone in there?".

Safety rule: any doubt counts as "not confirmed empty". A broken, covered,
frozen or dark camera never produces an "empty room" answer.
"""
import logging
import os
import sys
import threading
import time
from dataclasses import dataclass
from typing import Callable

import cv2

log = logging.getLogger(__name__)


@dataclass
class CameraConfig:
    source: int | str = 0          # webcam number, or a video file for testing
    model_name: str = "yolo11n.pt"
    min_confidence: float = 0.35   # low on purpose: a false alarm beats a missed person
    detect_every_s: float = 0.4    # time between detections
    clear_after_s: float = 10.0    # nobody seen for this long = confirmed empty
    max_result_age_s: float = 3.0  # older results are not trusted
    frozen_after_s: float = 5.0    # identical frames for this long = frozen
    min_brightness: float = 15.0   # 0-255 average; below this is too dark
    min_contrast: float = 4.0      # below this the lens is probably covered
    retry_every_s: float = 2.0     # wait before reopening a failed camera


def open_camera(source):
    """Open a webcam or video file with OpenCV."""
    if isinstance(source, int) and sys.platform == "win32":
        cap = cv2.VideoCapture(source, cv2.CAP_DSHOW)  # opens much faster on Windows
    else:
        cap = cv2.VideoCapture(source)
    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    return cap


class RoomMonitor:
    def __init__(
        self,
        config: CameraConfig | None = None,
        detector=None,
        on_change: Callable[[dict], None] | None = None,
        open_capture=open_camera,
        clock=time.monotonic,
    ):
        """on_change(status) runs whenever room_confirmed_empty flips. It is
        called from a background thread, so keep it short."""
        self.config = config or CameraConfig()
        self._detector = detector
        self._on_change = on_change
        self._open_capture = open_capture
        self._clock = clock

        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._threads: list[threading.Thread] = []

        self._state = "starting"
        self._problem = "The camera is starting."
        self._people = []
        self._frame = None
        self._last_result_at = None  # last successful detection
        self._last_person_at = None
        self._clear_since = None     # start of the current unbroken empty period
        self._prev_small = None
        self._last_motion_at = None

    # ---------- public API ----------

    def start(self) -> None:
        if self._threads:
            return
        self._stop.clear()
        self._threads = [
            threading.Thread(target=self._watch, name="camera", daemon=True),
            # Separate thread, so a camera that hangs still triggers on_change.
            threading.Thread(target=self._notify, name="camera-notify", daemon=True),
        ]
        for thread in self._threads:
            thread.start()

    def stop(self) -> None:
        self._stop.set()
        for thread in self._threads:
            if thread is not threading.current_thread():
                thread.join(timeout=5)
        self._threads = []
        self._fail("stopped", "The camera monitor is stopped.")

    def status(self) -> dict:
        """Current room status as plain JSON-ready values. Never blocks."""
        cfg = self.config
        with self._lock:
            now = self._clock()
            state, problem = self._state, self._problem
            if state == "ok" and now - self._last_result_at > cfg.max_result_age_s:
                state, problem = "stale", "The camera has stopped sending new images."

            since_person = (
                None if self._last_person_at is None else now - self._last_person_at
            )
            working = state == "ok"
            count = len(self._people) if working else None
            clear_for = (
                now - self._clear_since if working and self._clear_since is not None else 0.0
            )

        empty = working and clear_for >= cfg.clear_after_s
        if not working:
            occupied, message = None, f"{problem} Room status is unknown."
        elif empty:
            occupied, message = False, f"No one seen for {clear_for:.0f} seconds. Room is empty."
        elif count:
            noun = "person" if count == 1 else "people"
            occupied, message = True, f"{count} {noun} in the room."
        elif (  # the margin covers the time between two detections
            since_person is not None
            and since_person < cfg.clear_after_s + cfg.max_result_age_s
        ):
            occupied = True
            message = f"No one visible now, but someone was seen {since_person:.0f} seconds ago."
        else:
            occupied = None
            message = "No one seen so far. Still confirming that the room is empty."

        return {
            "camera_working": working,
            "camera_status": state,
            "person_count": count,
            "room_occupied": occupied,
            "room_confirmed_empty": empty,
            "seconds_since_person_seen": None if since_person is None else round(since_person, 1),
            "message": message,
        }

    def snapshot(self):
        """Latest (frame, people) for the preview window. Frames are never saved."""
        with self._lock:
            return (None if self._frame is None else self._frame.copy()), list(self._people)

    # ---------- background work ----------

    def _watch(self) -> None:
        cfg = self.config
        while self._detector is None:
            try:
                from .detector import YoloPersonDetector

                self._detector = YoloPersonDetector(cfg.model_name, cfg.min_confidence)
            except Exception as exc:
                log.exception("Could not load the person detection model")
                self._fail("model_error", f"The person detection model did not load ({exc}).")
                if self._stop.wait(10):
                    return

        while not self._stop.is_set():
            cap = None
            try:
                cap = self._open_capture(cfg.source)
                if not cap.isOpened():
                    self._fail("disconnected", "The camera could not be opened.")
                else:
                    self._read_frames(cap)
            except Exception as exc:
                log.exception("Camera error")
                self._fail("error", f"Camera error ({exc}).")
            finally:
                if cap is not None:
                    cap.release()
            self._stop.wait(cfg.retry_every_s)

    def _read_frames(self, cap) -> None:
        """Read until the camera fails. Every frame is read, so detection always
        gets the newest one rather than an old one from the buffer."""
        is_file = isinstance(self.config.source, str) and os.path.isfile(self.config.source)
        frame_gap = 1 / (cap.get(cv2.CAP_PROP_FPS) or 25) if is_file else 0
        self._prev_small = None
        next_detection = 0.0
        while not self._stop.is_set():
            ok, frame = cap.read()
            if not ok and is_file:  # loop test videos
                cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                ok, frame = cap.read()
            if not ok or frame is None:
                self._fail("disconnected", "The camera stopped sending images.")
                return
            if self._clock() >= next_detection:
                next_detection = self._clock() + self.config.detect_every_s
                self.process_frame(frame, check_frozen=not is_file)
            if frame_gap:
                self._stop.wait(frame_gap)

    def process_frame(self, frame, check_frozen: bool = True) -> None:
        """Check one frame's quality, then look for people in it."""
        captured_at = self._clock()
        bad = self._image_problem(frame, captured_at, check_frozen)
        if bad:
            self._fail(*bad, frame=frame)
            return

        people = self._detector.detect(frame)

        with self._lock:
            gap = (
                None if self._last_result_at is None else captured_at - self._last_result_at
            )
            if people:
                self._last_person_at = captured_at
                self._clear_since = None
            elif (
                self._clear_since is None
                or gap is None
                or gap > self.config.max_result_age_s  # we were blind for a while
            ):
                self._clear_since = captured_at
            self._people = people
            self._frame = frame
            self._last_result_at = captured_at
            self._state, self._problem = "ok", ""

    def _image_problem(self, frame, now, check_frozen):
        small = cv2.cvtColor(cv2.resize(frame, (160, 120)), cv2.COLOR_BGR2GRAY)
        if self._prev_small is None or cv2.absdiff(small, self._prev_small).any():
            self._last_motion_at = now  # real webcams always have some pixel noise
        self._prev_small = small

        if small.mean() < self.config.min_brightness:
            return "too_dark", "The image is too dark to see people."
        if small.std() < self.config.min_contrast:
            return "blocked", "The camera lens seems to be covered."
        if check_frozen and now - self._last_motion_at > self.config.frozen_after_s:
            return "frozen", "The camera image is frozen."
        return None

    def _fail(self, state: str, problem: str, frame=None) -> None:
        with self._lock:
            if self._state != state:
                log.warning("Camera status: %s. %s", state, problem)
            self._state, self._problem = state, problem
            self._people = []
            self._frame = frame
            self._clear_since = None  # the empty countdown restarts after any fault

    def _notify(self) -> None:
        previous = False
        while not self._stop.wait(0.1):
            status = self.status()
            if status["room_confirmed_empty"] != previous:
                previous = status["room_confirmed_empty"]
                if self._on_change:
                    try:
                        self._on_change(status)
                    except Exception:
                        log.exception("on_change callback failed")
