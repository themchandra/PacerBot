#pragma once
#include <opencv2/videoio.hpp>
#include <cmath>
#include <stdexcept>
#include <string>

namespace recording {
// Check only at decoder EOF. A user stopping playback or specifying --limit
// may intentionally consume fewer frames than the container reports.
inline bool read(cv::VideoCapture& video, cv::Mat& image, int decoded) {
    if (video.read(image)) return true;
    const double expected = video.get(cv::CAP_PROP_FRAME_COUNT);
    if (std::isfinite(expected) && std::round(expected) > decoded) {
        throw std::runtime_error("Incomplete recording: decoded " + std::to_string(decoded)
            + " frames, expected " + std::to_string(std::llround(expected)));
    }
    return false;
}
}
