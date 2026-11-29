
import cv2
import mediapipe as mp


class HandTracker:

    def __init__(self, max_hands=2, detection_confidence=0.7,
                 tracking_confidence=0.7):

        self.mp_hands = mp.solutions.hands
        self.mp_draw = mp.solutions.drawing_utils

        self.hands = self.mp_hands.Hands(
            static_image_mode=False,
            max_num_hands=max_hands,
            min_detection_confidence=detection_confidence,
            min_tracking_confidence=tracking_confidence
        )

    def detect_hands(self, frame):

        # Convert BGR to RGB
        rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)

        # Detect hands
        self.results = self.hands.process(rgb_frame)

        # Draw hand landmarks
        if self.results.multi_hand_landmarks:

            for hand_landmarks in self.results.multi_hand_landmarks:

                self.mp_draw.draw_landmarks(
                    frame,
                    hand_landmarks,
                    self.mp_hands.HAND_CONNECTIONS
                )

        return frame

    def get_landmarks(self, frame, hand_index=0):

        landmarks_list = []

        if self.results.multi_hand_landmarks:

            if hand_index < len(self.results.multi_hand_landmarks):

                hand = self.results.multi_hand_landmarks[hand_index]

                height, width, _ = frame.shape

                for index, landmark in enumerate(hand.landmark):

                    x = int(landmark.x * width)
                    y = int(landmark.y * height)

                    landmarks_list.append((index, x, y))

        return landmarks_list

    def close(self):

        self.hands.close()
