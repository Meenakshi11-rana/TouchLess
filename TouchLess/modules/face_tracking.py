
import cv2
import mediapipe as mp


class FaceTracker:

    def __init__(self):

        self.mp_face_mesh = mp.solutions.face_mesh
        self.mp_draw = mp.solutions.drawing_utils

        self.face_mesh = self.mp_face_mesh.FaceMesh(
            static_image_mode=False,
            max_num_faces=1,
            refine_landmarks=True,
            min_detection_confidence=0.6,
            min_tracking_confidence=0.6
        )

        self.results = None

        # White connecting lines
        self.line_style = self.mp_draw.DrawingSpec(
            color=(255, 255, 255),
            thickness=1,
            circle_radius=0
        )

        # Red landmark dots
        self.dot_style = None

    def detect_face(self, frame):

        rgb_frame = cv2.cvtColor(
            frame, cv2.COLOR_BGR2RGB
        )

        self.results = self.face_mesh.process(rgb_frame)

        if self.results.multi_face_landmarks:

            for face_landmarks in self.results.multi_face_landmarks:

                # Draw white triangular face mesh
                self.mp_draw.draw_landmarks(
                    image=frame,
                    landmark_list=face_landmarks,
                    connections=self.mp_face_mesh.FACEMESH_TESSELATION,
                    landmark_drawing_spec=self.dot_style,
                    connection_drawing_spec=self.line_style
                )

                # Calculate face bounding box
                height, width, _ = frame.shape

                x_coordinates = [
                    int(point.x * width)
                    for point in face_landmarks.landmark
                ]

                y_coordinates = [
                    int(point.y * height)
                    for point in face_landmarks.landmark
                ]

                x_min = max(0, min(x_coordinates))
                x_max = min(width - 1, max(x_coordinates))

                y_min = max(0, min(y_coordinates))
                y_max = min(height - 1, max(y_coordinates))

                # Draw green face boundary
                # cv2.rectangle(
                #     frame,
                #     (x_min, y_min),
                #     (x_max, y_max),
                #     (0, 255, 0),
                #     2
                # )

        return frame

    def get_landmarks(self, frame):

        landmarks_list = []

        if self.results and self.results.multi_face_landmarks:

            face = self.results.multi_face_landmarks[0]

            height, width, _ = frame.shape

            for index, landmark in enumerate(face.landmark):

                x = int(landmark.x * width)
                y = int(landmark.y * height)

                landmarks_list.append((index, x, y))

        return landmarks_list

    def close(self):
        self.face_mesh.close()
