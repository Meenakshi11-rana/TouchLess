
import cv2

from modules.hand_tracking import HandTracker
from modules.pinch_scrolling import PinchScrollController

from modules.face_tracking import FaceTracker
from modules.eye_blink import EyeBlinkDetector
from modules.blink_scrolling import BlinkScrollController


# Initialize webcam
cap = cv2.VideoCapture(0)

if not cap.isOpened():
    print("Error: Webcam not detected!")
    exit()

# Initialize hand tracking
hand_tracker = HandTracker(max_hands=1)
hand_controller = PinchScrollController(
    sensitivity=1.0,
    dead_zone=3
)

# Initialize eye tracking
face_tracker = FaceTracker()
eye_detector = EyeBlinkDetector()
blink_controller = BlinkScrollController()

# Default mode
mode = "HAND"

print("\n========== TOUCHLESS ==========")
print("1 - Hand Gesture Mode")
print("2 - Eye Blink Mode")
print("Q - Exit")
print("===============================\n")


try:

    while cap.isOpened():

        success, frame = cap.read()

        if not success:
            print("Camera frame not received.")
            break

        frame = cv2.flip(frame, 1)

        status_text = ""

        # ---------------- HAND MODE ----------------
        if mode == "HAND":

            frame = hand_tracker.detect_hands(frame)

            landmarks = hand_tracker.get_landmarks(frame)

            is_pinching, distance, scroll = (
                hand_controller.process(landmarks)
            )

            if is_pinching:
                status_text = "PINCH DETECTED - SCROLLING"
            else:
                status_text = "SHOW PINCH GESTURE"

            if distance is not None:
                cv2.putText(
                    frame,
                    f"Pinch Distance: {distance:.3f}",
                    (20, 120),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.6,
                    (255, 255, 0),
                    2
                )

        # ---------------- EYE MODE ----------------
        elif mode == "EYE":

            frame = face_tracker.detect_face(frame)

            landmarks = face_tracker.get_landmarks(frame)

            left, right, average = eye_detector.detect_eyes(
                landmarks
            )

            if average is not None:

                eye_status = eye_detector.get_eye_status(average)

                eyes_closed = eye_status == "EYES CLOSED"

                event = blink_controller.process(eyes_closed)

                status_text = eye_status

                cv2.putText(
                    frame,
                    f"EAR: {average:.3f}",
                    (20, 120),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.6,
                    (255, 255, 0),
                    2
                )

                if event:
                    status_text = event
                    print(event)

            else:
                status_text = "FACE NOT DETECTED"

        # ---------------- DISPLAY UI ----------------

        cv2.putText(
            frame,
            "TOUCHLESS",
            (20, 35),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.9,
            (0, 255, 255),
            2
        )

        cv2.putText(
            frame,
            f"MODE: {mode}",
            (20, 75),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.7,
            (0, 255, 0),
            2
        )

        cv2.putText(
            frame,
            status_text,
            (20, 165),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.6,
            (0, 255, 0),
            2
        )

        cv2.putText(
            frame,
            "Press 1: Hand Mode | 2: Eye Mode | Q: Exit",
            (20, frame.shape[0] - 20),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.5,
            (255, 255, 255),
            1
        )

        cv2.imshow("TouchLess - Unified Control", frame)

        # ---------------- KEYBOARD CONTROLS ----------------

        key = cv2.waitKey(1) & 0xFF

        if key == ord('1'):

            mode = "HAND"

            # Reset hand controller when switching modes
            hand_controller = PinchScrollController(
                sensitivity=1.0,
                dead_zone=3
            )

            print("Switched to HAND GESTURE MODE")

        elif key == ord('2'):

            mode = "EYE"

            # Reset blink controller when switching modes
            blink_controller = BlinkScrollController()

            print("Switched to EYE BLINK MODE")

        elif key == ord('q') or key == 27:
            break


finally:

    hand_tracker.close()
    face_tracker.close()

    cap.release()
    cv2.destroyAllWindows()

    print("\nTouchLess application closed.")
