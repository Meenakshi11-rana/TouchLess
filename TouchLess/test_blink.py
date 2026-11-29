
import cv2

from modules.face_tracking import FaceTracker
from modules.eye_blink import EyeBlinkDetector
from modules.blink_scrolling import BlinkScrollController


cap = cv2.VideoCapture(0)

face_tracker = FaceTracker()
eye_detector = EyeBlinkDetector()
blink_controller = BlinkScrollController()

print("TouchLess Blink Scrolling Started!")
print("Single blink: Scroll Down")
print("Double blink: Scroll Up")
print("Press Q to exit.")

try:

    while cap.isOpened():

        success, frame = cap.read()

        if not success:
            break

        frame = cv2.flip(frame, 1)

        frame = face_tracker.detect_face(frame)

        landmarks = face_tracker.get_landmarks(frame)

        left, right, average = eye_detector.detect_eyes(landmarks)

        if average is not None:

            status = eye_detector.get_eye_status(average)

            eyes_closed = status == "EYES CLOSED"

            event = blink_controller.process(eyes_closed)

            cv2.putText(
                frame,
                f"EAR: {average:.3f}",
                (20, 40),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.7,
                (255, 255, 0),
                2
            )

            cv2.putText(
                frame,
                status,
                (20, 80),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.7,
                (0, 255, 0) if not eyes_closed else (0, 0, 255),
                2
            )

            if event:

                print(event)

                cv2.putText(
                    frame,
                    event,
                    (20, 130),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.6,
                    (0, 255, 0),
                    2
                )

        cv2.imshow("TouchLess - Blink Scrolling", frame)

        if cv2.waitKey(1) & 0xFF == ord('q'):
            break

finally:

    face_tracker.close()
    cap.release()
    cv2.destroyAllWindows()

    print("Blink Scrolling Closed!")
