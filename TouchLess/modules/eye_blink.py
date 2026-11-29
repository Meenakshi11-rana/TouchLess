import math


class EyeBlinkDetector:
    """Turns eye landmarks into an OPEN / CLOSED decision.

    Improvements over the fixed-threshold version:

    * Per-user calibration: for the first ~2 seconds it learns how wide YOUR
      eyes are when open (the "baseline" EAR). Glasses, small eyes, camera
      distance and lighting no longer need hand-tuned numbers.
    * Thresholds are a fraction of that baseline, so even a very fast,
      shallow blink (the 2nd blink of a double blink) still crosses them.
    * The baseline slowly adapts while your eyes are open, so it keeps working
      when you lean closer to / further from the screen.
    """

    def __init__(self, close_ratio=0.78, open_ratio=0.88,
                 calibration_samples=45):

        self.LEFT_EYE = [33, 160, 158, 133, 153, 144]
        self.RIGHT_EYE = [362, 385, 387, 263, 373, 380]

        # Fallback values used until calibration finishes
        self.closed_threshold = 0.19
        self.open_threshold = 0.22

        self.close_ratio = close_ratio
        self.open_ratio = open_ratio

        self.calibration_samples = calibration_samples
        self.baseline = None
        self.samples = []
        self.calibrating = True

        self.eyes_closed = False
        self.last_ear = None

    # ------------------------------------------------------------------
    # CALIBRATION
    # ------------------------------------------------------------------

    def calibrate(self):
        """Restart calibration (keep eyes open and look at the screen)."""
        self.baseline = None
        self.samples = []
        self.calibrating = True
        self.eyes_closed = False

    @property
    def calibration_progress(self):
        if not self.calibrating:
            return 1.0
        return min(1.0, len(self.samples) / self.calibration_samples)

    def _collect_sample(self, ear):

        self.samples.append(ear)

        if len(self.samples) >= self.calibration_samples:

            # 80th percentile ignores any blinks made during calibration
            ordered = sorted(self.samples)
            baseline = ordered[int(0.8 * (len(ordered) - 1))]

            self._set_baseline(baseline)
            self.calibrating = False

    def _set_baseline(self, baseline):

        self.baseline = max(0.12, min(0.45, baseline))
        self.closed_threshold = self.baseline * self.close_ratio
        self.open_threshold = self.baseline * self.open_ratio

    # ------------------------------------------------------------------
    # STATUS
    # ------------------------------------------------------------------

    def get_eye_status(self, average_ear):

        if average_ear is None:
            return "FACE NOT DETECTED"

        self.last_ear = average_ear

        if self.calibrating:
            self._collect_sample(average_ear)
            return "EYES OPEN"

        if not self.eyes_closed:

            if average_ear < self.closed_threshold:
                self.eyes_closed = True

            elif average_ear > self.open_threshold:
                # Slowly follow changes in distance / posture (open eyes only)
                if average_ear < self.baseline * 1.3:
                    self._set_baseline(
                        0.99 * self.baseline + 0.01 * average_ear
                    )

        else:
            if average_ear > self.open_threshold:
                self.eyes_closed = False

        return "EYES CLOSED" if self.eyes_closed else "EYES OPEN"

    # ------------------------------------------------------------------
    # EAR CALCULATION
    # ------------------------------------------------------------------

    def calculate_ear(self, eye_points):

        p1, p2, p3, p4, p5, p6 = eye_points

        vertical_1 = math.dist(p2, p6)
        vertical_2 = math.dist(p3, p5)

        horizontal = math.dist(p1, p4)

        if horizontal == 0:
            return 0

        ear = (
            vertical_1 + vertical_2
        ) / (2.0 * horizontal)

        return ear

    def detect_eyes(self, landmarks):

        if not landmarks:
            return None, None, None

        points = {
            index: (x, y)
            for index, x, y in landmarks
        }

        required = self.LEFT_EYE + self.RIGHT_EYE

        if not all(index in points for index in required):
            return None, None, None

        left_points = [
            points[index] for index in self.LEFT_EYE
        ]

        right_points = [
            points[index] for index in self.RIGHT_EYE
        ]

        left_ear = self.calculate_ear(left_points)
        right_ear = self.calculate_ear(right_points)

        average_ear = (left_ear + right_ear) / 2

        return left_ear, right_ear, average_ear
