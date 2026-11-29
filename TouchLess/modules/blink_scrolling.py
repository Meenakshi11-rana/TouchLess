import time

import pyautogui


class BlinkScrollController:
    """Single blink -> scroll DOWN, double blink -> scroll UP.

    What makes the double blink more reliable than before:

    * The 2nd blink is judged by the GAP between blink 1 reopening and blink 2
      closing (not by end-to-end time), so slow, relaxed double blinks count.
    * A double blink fires the moment the 2nd blink finishes - no waiting.
    * A single blink waits only `double_blink_window` seconds to be sure no
      2nd blink is coming. While a 2nd blink is in progress the decision is
      held, so it can never be mistaken for a single blink.
    * Very short blinks (about one camera frame) are accepted.
    * Long eye closures (resting your eyes) cancel everything.
    * Scrolls are applied in small chunks, so the page glides instead of jumping.
    """

    IDLE = "IDLE"
    WAIT_SECOND = "WAIT_SECOND"

    def __init__(self, sensitivity=1.0, double_blink_window=0.55,
                 scroller=None):

        pyautogui.PAUSE = 0

        # Optional SmoothScroller; without it scrolls are sent directly
        self.scroller = scroller

        self.sensitivity = sensitivity
        self.double_blink_window = double_blink_window

        # Blink timing (seconds)
        self.min_blink_duration = 0.04
        self.max_blink_duration = 0.60
        self.refractory_period = 0.25

        # Scrolling
        self.base_scroll_amount = 60
        self.max_scroll_amount = 200
        self.scroll_chunk = 20

        # Statistics for the dashboard
        self.single_count = 0
        self.double_count = 0
        self.last_event = None

        self.cancel()

    # ------------------------------------------------------------------
    # SETTINGS
    # ------------------------------------------------------------------

    def set_sensitivity(self, value):
        self.sensitivity = max(0.5, min(5.0, float(value)))

    def set_double_blink_window(self, seconds):
        self.double_blink_window = max(0.25, min(1.2, float(seconds)))

    # ------------------------------------------------------------------
    # STATE
    # ------------------------------------------------------------------

    def cancel(self):
        """Forget any half-finished gesture (call when the face is lost)."""
        self.previous_closed = False
        self.closed_at = None
        self.state = self.IDLE
        self.first_end = None
        self.blocked_until = 0.0
        self.scroll_queue = 0

    @property
    def blink_count(self):
        """Blinks seen so far in the gesture that is still being decided."""
        return 1 if self.state == self.WAIT_SECOND else 0

    def pending_fraction(self, now=None):
        """1.0 right after blink 1, falling to 0.0 when the window closes."""
        if self.state != self.WAIT_SECOND:
            return 0.0

        now = time.monotonic() if now is None else now

        return max(
            0.0,
            1.0 - (now - self.first_end) / self.double_blink_window
        )

    # ------------------------------------------------------------------
    # MAIN ENTRY POINT
    # ------------------------------------------------------------------

    def process(self, eyes_closed, now=None):

        now = time.monotonic() if now is None else now
        event = None

        # Eye just closed
        if eyes_closed and not self.previous_closed:
            self.closed_at = now

        # Eye just reopened -> a blink has finished
        elif not eyes_closed and self.previous_closed:
            event = self._blink_finished(now)

        self.previous_closed = eyes_closed

        # Eyes held shut too long = resting, not blinking
        if (
            eyes_closed
            and self.closed_at is not None
            and now - self.closed_at > self.max_blink_duration
        ):
            self.state = self.IDLE
            self.first_end = None

        # Decide a lonely single blink once the window has run out
        if event is None and self.state == self.WAIT_SECOND:

            second_in_progress = (
                eyes_closed
                and self.closed_at is not None
                and self.closed_at - self.first_end
                <= self.double_blink_window
            )

            if (
                not second_in_progress
                and now - self.first_end > self.double_blink_window
            ):
                event = self._fire(1, now)

        self._drain_scroll()

        return event

    # ------------------------------------------------------------------
    # INTERNALS
    # ------------------------------------------------------------------

    def _blink_finished(self, now):

        if self.closed_at is None or now < self.blocked_until:
            return None

        duration = now - self.closed_at

        # Too short = camera noise, too long = resting the eyes
        if duration < self.min_blink_duration:
            return None

        if duration > self.max_blink_duration:
            self.state = self.IDLE
            self.first_end = None
            return None

        # Second blink started inside the window -> double blink, fire now
        if (
            self.state == self.WAIT_SECOND
            and self.closed_at - self.first_end
            <= self.double_blink_window
        ):
            return self._fire(2, now)

        # Otherwise this is the first blink of a new gesture
        self.state = self.WAIT_SECOND
        self.first_end = now

        return None

    def _fire(self, blink_count, now):

        amount = min(
            int(self.base_scroll_amount * self.sensitivity),
            self.max_scroll_amount
        )

        if blink_count == 1:
            signed = -amount
            self.single_count += 1
            event = f"SINGLE BLINK - DOWN {amount}"
        else:
            signed = amount
            self.double_count += 1
            event = f"DOUBLE BLINK - UP {amount}"

        if self.scroller is not None:
            self.scroller.add(signed)
        else:
            self.scroll_queue = signed

        self.state = self.IDLE
        self.first_end = None
        self.blocked_until = now + self.refractory_period
        self.last_event = event

        return event

    def _drain_scroll(self):

        if not self.scroll_queue:
            return

        step = max(
            -self.scroll_chunk,
            min(self.scroll_chunk, self.scroll_queue)
        )

        try:
            pyautogui.scroll(step)
        except Exception as error:
            print("Scrolling error:", error)
            self.scroll_queue = 0
            return

        self.scroll_queue -= step
