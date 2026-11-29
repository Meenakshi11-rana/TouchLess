
import cv2

from modules.face_tracking import FaceTracker


cap = cv2.VideoCapture(0)

tracker = FaceTracker()

print("TouchLess Face Tracking Started!")
print("Press Q to exit.")

try:

    while cap.isOpened():

        success, frame = cap.read()

        if not success:
            break

        frame = cv2.flip(frame, 1)

        frame = tracker.detect_face(frame)

        landmarks = tracker.get_landmarks(frame)

        cv2.putText(
            frame,
            f"Face Landmarks: {len(landmarks)}",
            (20, 40),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.8,
            (0, 255, 0),
            2
        )

        cv2.imshow("TouchLess - Face Tracking", frame)

        if cv2.waitKey(1) & 0xFF == ord('q'):
            break

finally:

    tracker.close()
    cap.release()
    cv2.destroyAllWindows()
