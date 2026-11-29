
import cv2

from modules.face_tracking import FaceTracker
from modules.eye_blink import EyeBlinkDetector


cap = cv2.VideoCapture(0)

if not cap.isOpened():
    print("ERROR: Webcam could not be opened!")
    exit()

print("Webcam connected successfully!")

face_tracker = FaceTracker()
eye_detector = EyeBlinkDetector()

try:

    while True:

        success, frame = cap.read()

        if not success:
            print("ERROR: Could not read webcam frame!")
            break

        frame = cv2.flip(frame, 1)

        frame = face_tracker.detect_face(frame)

        landmarks = face_tracker.get_landmarks(frame)

        left, right, average = eye_detector.detect_eyes(landmarks)
        status = eye_detector.get_eye_status(average)

        cv2.putText(
            frame,
    status,
    (20, 160),
    cv2.FONT_HERSHEY_SIMPLEX,
    0.8,
    (0, 255, 0) if status == "EYES OPEN" else (0, 0, 255),
    2
)

        if average is not None:

            cv2.putText(
                frame,
                f"Left EAR: {left:.3f}",
                (20, 40),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.7,
                (0, 255, 0),
                2
            )

            cv2.putText(
                frame,
                f"Right EAR: {right:.3f}",
                (20, 80),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.7,
                (0, 255, 0),
                2
            )

            cv2.putText(
                frame,
                f"Average EAR: {average:.3f}",
                (20, 120),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.7,
                (255, 255, 0),
                2
            )

        else:
            cv2.putText(
                frame,
                "Face Not Detected",
                (20, 40),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.7,
                (0, 0, 255),
                2
            )

        cv2.imshow("TouchLess - Eye Tracking", frame)

        if cv2.waitKey(1) & 0xFF == ord('q'):
            break

finally:
    face_tracker.close()
    cap.release()
    cv2.destroyAllWindows()
    print("Eye Tracking Closed!")
