# capture.py
# This program will collect track image/video data for use in training

from datetime import datetime
from pathlib import Path

import argparse
import subprocess
import signal

# Camera configuration for the IMX219 on the Radxa Zero 3W.
CAMERA_DEVICE = "/dev/video0"
WIDTH = 640
HEIGHT = 480
PIXEL_FORMAT = "NV12"

# GStreamer pipeline for the IMX219 camera on the Radxa Zero 3W.
IMAGE_PIPELINE = (
    f"v4l2src device={CAMERA_DEVICE} ! "
    f"video/x-raw,format={PIXEL_FORMAT},width={WIDTH},height={HEIGHT} ! "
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

    # Lazy import to avoid OpenCV startup overhead in video mode.
    import cv2

    # Open the camera stream
    cap = cv2.VideoCapture(IMAGE_PIPELINE, cv2.CAP_GSTREAMER)

    # Verify successful initialization
    if not cap.isOpened():
        cap.release()
        raise RuntimeError("Failed to open the camera stream")
    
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

    # Lazy import to avoid OpenCV startup overhead in video mode.
    import cv2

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

def record_video(filename=None, num_frames=100):
    """Record video using the Rockchip hardware H.264 encoder.

    Args:
        filename: Output path. If None, save a timestamped
            video in CAPTURE_DIR.
        num_frames: Number of frames to record.
            Use -1 for continuous recording until interrupted.
    """

    if num_frames != -1 and num_frames <= 0:
        raise ValueError("num_frames must be positive or -1")

    if filename is None:
        CAPTURE_DIR.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = CAPTURE_DIR / f"video_{timestamp}.mp4"

    # GStreamer pipeline for hardware-accelerated video recording.
    # Captures NV12 frames from the IMX219, encodes them using the
    # Rockchip H.264 hardware encoder, and saves them as an MP4 file.
    command = [
        "gst-launch-1.0", "-e", # Send EOS on interruption to finalize the MP4.
        "v4l2src",
        f"device={CAMERA_DEVICE}",
        f"num-buffers={num_frames}",
        "!",
        f"video/x-raw,format={PIXEL_FORMAT},width={WIDTH},height={HEIGHT}",
        "!",
        "mpph264enc",
        "!",
        "h264parse",
        "!",
        "mp4mux",
        "!",
        "filesink",
        f"location={filename}"
    ]

    # Launch GStreamer in a separate session so Python can
    # control how Ctrl+C is forwarded to the recording process.
    process = subprocess.Popen(command, start_new_session=True)

    try:
        if num_frames == -1:
            print("Recording continuously. Press Ctrl+C to stop.")

        returncode = process.wait()
    
    # Handle Ctrl+C without abruptly terminating the recording.
    except KeyboardInterrupt:
        print("\nStopping recording...")

        # Forward SIGINT to GStreamer to trigger graceful shutdown.
        process.send_signal(signal.SIGINT)

        # Wait for GStreamer to finalize the MP4 and release the camera.
        returncode = process.wait()

    # Propagate subprocess failures to the caller.
    if returncode != 0:
        raise subprocess.CalledProcessError(returncode, command)

    print(f"Video saved to {filename}")


def main():
    parser = argparse.ArgumentParser(
        description="PacerBot camera data collection utility"
    )

    subparsers = parser.add_subparsers(
        dest="mode", required=True
    )

    # Image capture arguments
    image_parser = subparsers.add_parser(
        "image", help="Capture a single image"
    )
    image_parser.add_argument(
        "--output", type=str, default=None,
        help="Output image path"
    )

    # Video recording arguments
    video_parser = subparsers.add_parser(
        "video", help="Record a video"
    )
    recording_group = video_parser.add_mutually_exclusive_group()

    recording_group.add_argument(
        "--frames", type=int, default=100,
        help="Number of frames to record"
    )

    recording_group.add_argument(
        "--continuous", action="store_true",
        help="Record continuously until Ctrl+C"
    )
    video_parser.add_argument(
        "--output", type=str, default=None,
        help="Output video path"
    )

    args = parser.parse_args()

    if args.mode == "image":
        cap = open_camera()
        try:
            capture_image(cap, filename=args.output)
        finally:
            cap.release()

    elif args.mode == "video":
        record_video(
            filename=args.output,
            num_frames=-1 if args.continuous else args.frames
        )


if __name__ == "__main__":
    main()