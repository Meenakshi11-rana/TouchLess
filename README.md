# TouchLess – Vision-Based Touchless Human-Computer Interaction System

TouchLess is a Python-based computer vision project that enables hands-free computer interaction using hand gestures and eye-blink recognition through a webcam.

## Features

- **Hand Gesture Recognition:** Detects hand landmarks using MediaPipe.
- **Pinch-Based Scrolling:** Scroll through web pages and documents using thumb and index finger gestures.
- **Eye Blink Detection:** Detects eye states using facial landmarks and Eye Aspect Ratio (EAR).
- **Blink-Based Navigation:** Uses single and double blinks to control scrolling.
- **Live Dashboard:** CustomTkinter interface with camera preview, gesture controls, and sensitivity settings.
- **Dark/Light Mode:** Switch between dashboard themes.

## Tech Stack

- Python
- OpenCV
- MediaPipe
- PyAutoGUI
- CustomTkinter
- NumPy

## Project Structure

```text
TouchLess/
├── dashboard.py
├── main.py
├── requirements.txt
├── modules/
│   ├── hand_tracking.py
│   ├── pinch_scrolling.py
│   ├── face_tracking.py
│   ├── eye_blink.py
│   └── blink_scrolling.py
```

## Installation and Setup

1. Clone this repository:

   ```bash
   git clone YOUR_REPOSITORY_URL
   ```

2. Navigate to the project directory.

3. Create a virtual environment:

   ```bash
   python -m venv venv
   ```

4. Activate the environment on Windows:

   ```powershell
   .\venv\Scripts\Activate.ps1
   ```

5. Install dependencies:

   ```bash
   pip install -r requirements.txt
   ```

6. Run the application:

   ```bash
   python dashboard.py
   ```

## Requirements

- Python 3.11
- Webcam
- Windows desktop environment

## Future Enhancements

- Index-finger-based scrolling and navigation.
- Virtual mouse control.
- Presentation navigation using hand gestures.
- Improved gesture calibration and accuracy.

## Author

Meenakshi Rana
