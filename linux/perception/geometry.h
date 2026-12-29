#pragma once
#include <opencv2/core.hpp>
#include <optional>

namespace lane {
struct Region {
    double top = .05, bottom = .98, target = .5, gate = .32;
    int rows = 32;
};
struct Observation {
    int y{};
    std::optional<int> left, right;
    std::optional<double> offset, heading, curvature;
    double confidence{};
};
// target is the expected lane center in frame-width units, not a steering command.
Observation estimate(const cv::Mat& mask, Region region = {});
}
