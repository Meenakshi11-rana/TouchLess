import math
import threading
import time

import pyautogui


class SmoothScroller:
    """Turns jumpy scroll requests into a steady glide.

    Gesture code (pinch / blink) only calls `add(amount)`. A separate
    background thread then releases that amount a little at a time, about
    100 times per second, using an exponential ease-out. This makes the
    scrolling independent of the camera frame rate, so a slow or hiccuping
    camera no longer makes the page jerk or hang.
    """

    def __init__(self, tau=0.07, rate_hz=100, max_pending=1500,
                 autostart=True):

        self.tau = tau                    # smaller = snappier, larger = floatier
        self.interval = 1.0 / rate_hz
        self.max_pending = max_pending

        self._pending = 0.0
        self._carry = 0.0
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread = None
        self._error_shown = False

        if autostart:
            self.start()

    # ------------------------------------------------------------------

    def start(self):
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, daemon=True)
            self._thread.start()

    def stop(self):
        self._stop_event.set()

    def add(self, amount):
        """Queue `amount` wheel units (positive = up, negative = down)."""
        with self._lock:
            self._pending = max(
                -self.max_pending,
                min(self.max_pending, self._pending + amount)
            )

    def clear(self):
        with self._lock:
            self._pending = 0.0
            self._carry = 0.0

    # ------------------------------------------------------------------

    def tick(self, dt):
        """Release one slice of the queued scroll. Returns the units sent."""

        with self._lock:

            if abs(self._pending) < 1e-9:
                self._pending = 0.0
                self._carry = 0.0
                return 0

            if abs(self._pending) < 1.0:
                step = self._pending
            else:
                step = self._pending * (1.0 - math.exp(-dt / self.tau))

            self._pending -= step
            self._carry += step

            whole = int(self._carry)
            self._carry -= whole

        if whole:
            try:
                pyautogui.scroll(whole)
            except Exception as error:
                if not self._error_shown:
                    print("Scrolling error:", error)
                    self._error_shown = True

        return whole

    def _run(self):

        last = time.perf_counter()

        while not self._stop_event.wait(self.interval):

            now = time.perf_counter()
            self.tick(now - last)
            last = now
