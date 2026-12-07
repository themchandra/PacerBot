# capture.py
# This program will collect track image/video data for use in training

from datetime import datetime
from pathlib import Path

import cv2

# GStreamer pipeline for the IMX219 camera on the Radxa Zero 3W.
# Captures 640x480 NV12 frames and converts them to BGR for OpenCV.
PIPELINE = (
    "v4l2src device=/dev/video0 ! "
    "video/x-raw,format=NV12,width=640,height=480 ! "
    "videoconvert ! "
    "video/x-raw,format=BGR ! "
    "appsink"
)

# Number of frames to discard during camera warm-up.
WARMUP_FRAMES = 30

# Directory for captured images and videos.
CAPTURE_DIR = Path(__file__).resolve().parent / "captures"

def open_camera():
    """Initialize the camera and return a handle to the camera stream."""

    # Open the camera stream
    cap = cv2.VideoCapture(PIPELINE, cv2.CAP_GSTREAMER)

    # Verify successful initialization
    if not cap.isOpened():
        cap.release()
        raise RuntimeError("Failed to Open the camera stream")
    
    # Allow the camera exposure to stabilize
    for _ in range(WARMUP_FRAMES):
        success = cap.grab()
        if not success:
            cap.release()
            raise RuntimeError("Failed to capture warm-up frame")

    return cap

def capture_image(cap, filename=None):
    """Capture and save an image from an open camera stream.

    Args:
        cap: An initialized cv2.VideoCapture instance.
        filename: Output path. If None, save a timestamped image
            in CAPTURE_DIR.
    """

    success, frame = cap.read()

    if not success:
        raise RuntimeError("Failed to capture frame")

    if filename is None:
        CAPTURE_DIR.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = CAPTURE_DIR / f"frame_{timestamp}.jpg"

    if not cv2.imwrite(str(filename), frame):
        raise RuntimeError("Failed to save image")

    print(f"Image saved to {filename}")


def main():
    cap = open_camera()

    try:
        capture_image(cap)
    finally:
        cap.release()


if __name__ == "__main__":
    main()