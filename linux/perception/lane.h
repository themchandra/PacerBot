#pragma once
#include <chrono>
#include <opencv2/core.hpp>
#include <memory>
#include <optional>
#include <string>
#include <vector>

namespace lane {
struct Result {
    cv::Mat mask;
    std::vector<std::vector<cv::Point>> lines;
    std::optional<int> left, right;
    std::optional<double> error;
    double preprocess_ms{}, inference_ms{}, postprocess_ms{};
};

struct Detector {
    virtual ~Detector() = default;
    virtual Result detect(const cv::Mat& bgr) = 0;
};
std::unique_ptr<Detector> createDetector(const std::string& model, int threads, bool probabilities,
                                         double threshold = .5);
using Clock = std::chrono::steady_clock;
inline double elapsed(Clock::time_point start) {
    return std::chrono::duration<double, std::milli>(Clock::now() - start).count();
}
}
