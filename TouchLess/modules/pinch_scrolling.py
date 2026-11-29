
import math
import pyautogui


class PinchDetector:

    def __init__(self, pinch_threshold=0.30, release_threshold=0.45):
        self.pinch_threshold = pinch_threshold
        self.release_threshold = release_threshold
        self.is_pinching = False
        self.smoothed_distance = None
        self.smoothing_factor = 0.35

    def calculate_distance(self, p1, p2):
        return math.hypot(p2[0] - p1[0], p2[1] - p1[1])

    def detect_pinch(self, landmarks):

        if not landmarks:
            self.is_pinching = False
            self.smoothed_distance = None
            return False, None

        points = {
            index: (x, y)
            for index, x, y in landmarks
        }

        if not all(i in points for i in [0, 4, 8, 9]):
            return False, None

        pinch_distance = self.calculate_distance(points[4], points[8])
        hand_size = self.calculate_distance(points[0], points[9])

        if hand_size < 1:
            return self.is_pinching, None

        normalized_distance = pinch_distance / hand_size

        if self.smoothed_distance is None:
            self.smoothed_distance = normalized_distance
        else:
            self.smoothed_distance = (
                self.smoothing_factor * normalized_distance
                + (1 - self.smoothing_factor) * self.smoothed_distance
            )

        if not self.is_pinching:
            if self.smoothed_distance < self.pinch_threshold:
                self.is_pinching = True
        else:
            if self.smoothed_distance > self.release_threshold:
                self.is_pinching = False

        return self.is_pinching, self.smoothed_distance


class PinchScrollController:

    def __init__(self, sensitivity=1.0, dead_zone=3, scroller=None):

        self.detector = PinchDetector()

        # Optional SmoothScroller; without it scrolls are sent directly
        self.scroller = scroller

        self.sensitivity = sensitivity
        self.dead_zone = dead_zone

        self.previous_y = None
        self.smoothed_movement = 0
        self.scroll_accumulator = 0

        self.movement_smoothing = 0.65
        self.scroll_scale = 0.80
        self.max_scroll_per_frame = 20

        pyautogui.PAUSE = 0

    def process(self, landmarks):

        is_pinching, distance = self.detector.detect_pinch(landmarks)

        if not is_pinching or not landmarks:
            self.previous_y = None
            self.smoothed_movement = 0
            self.scroll_accumulator = 0
            return is_pinching, distance, 0

        points = {
            index: (x, y)
            for index, x, y in landmarks
        }

        if 8 not in points:
            return is_pinching, distance, 0

        current_y = points[8][1]

        if self.previous_y is None:
            self.previous_y = current_y
            return is_pinching, distance, 0

        movement = self.previous_y - current_y
        self.previous_y = current_y

        self.smoothed_movement = (
            self.movement_smoothing * movement
            + (1 - self.movement_smoothing) * self.smoothed_movement
        )

        if abs(self.smoothed_movement) < self.dead_zone:
            return is_pinching, distance, 0

        self.scroll_accumulator += (
            self.smoothed_movement
            * self.scroll_scale
            * self.sensitivity
        )

        scroll_amount = int(self.scroll_accumulator)

        scroll_amount = max(
            -self.max_scroll_per_frame,
            min(self.max_scroll_per_frame, scroll_amount)
        )

        if scroll_amount != 0:
            try:
                if self.scroller is not None:
                    self.scroller.add(-scroll_amount)
                else:
                    pyautogui.scroll(-scroll_amount)
                self.scroll_accumulator -= scroll_amount
            except Exception as error:
                print("Scrolling error:", error)

        return is_pinching, distance, scroll_amount
