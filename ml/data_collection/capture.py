# capture.py
# This program will collect track image/video data for use in training

import cv2

pipeline = (
    "v4l2src device=/dev/video0 ! "
    "video/x-raw,format=NV12,width=640,height=480 ! "
    "videoconvert ! "
    "video/x-raw,format=BGR ! "
    "appsink"
)

# Open an instance of the camera stream
cap = cv2.VideoCapture(pipeline, cv2.CAP_GSTREAMER)
print(cap.isOpened())

ret, frame = cap.read()

if ret:
    cv2.imwrite("frame.jpg", frame)
else:
    print("failed to capture frame")

cap.release()