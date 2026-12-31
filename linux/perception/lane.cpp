#include "lane.h"
#include <onnxruntime_cxx_api.h>
#include <opencv2/imgproc.hpp>
#include <algorithm>
#include <cmath>
#include <stdexcept>

namespace lane {
namespace {
// Select the nearest two markings straddling the optical center at 75% height.
void consider(Result& r, int x, int width) {
    if (x < width / 2 && (!r.left || x > *r.left)) r.left = x;
    if (x > width / 2 && (!r.right || x < *r.right)) r.right = x;
    if (r.left && r.right && *r.right - *r.left >= width * 0.08)
        r.error = (*r.left + *r.right - width) / double(width);
    else
        r.error.reset();
}

void scanMask(Result& r) {
    const auto& m = r.mask;
    const auto* row = m.ptr<unsigned char>(3 * m.rows / 4);
    for (int x = 0; x < m.cols;) {
        if (!row[x]) { ++x; continue; }
        int first = x;
        while (x < m.cols && row[x]) ++x;
        if (x - first < m.cols / 5) consider(r, (first + x - 1) / 2, m.cols);
    }
}

class WhitePaint final : public Detector {
    Result detect(const cv::Mat& frame) override {
        Result r;
        auto start = Clock::now();
        cv::Mat hsv;
        cv::cvtColor(frame, hsv, cv::COLOR_BGR2HSV);
        cv::inRange(hsv, cv::Scalar(0,0,180), cv::Scalar(180,65,255), r.mask);
        scanMask(r);
        r.postprocess_ms = elapsed(start);
        return r;
    }
};

// UFLD v1 TuSimple: 100 column logits and one absence logit per row/lane.
void decodeTusimple(const float* output, cv::Size size, Result& r) {
    for (int lane = 0; lane < 4; ++lane) {
        std::vector<cv::Point> points;
        std::optional<int> sample;
        for (int row = 0; row < 56; ++row) {
            auto score = [&](int col) { return output[(col * 56 + row) * 4 + lane]; };
            float best = score(0);
            for (int c = 1; c < 100; ++c) best = std::max(best, score(c));
            if (score(100) >= best) continue;
            double sum = 0, weighted = 0;
            for (int c = 0; c < 100; ++c) {
                double p = std::exp(score(c) - best);
                sum += p;
                weighted += p * (c + 1);
            }
            int x = std::clamp(int(weighted / sum * 799 / 99 * size.width / 800) - 1,
                               0, size.width - 1);
            int anchor = 64 + 4 * row;
            points.emplace_back(x, anchor * size.height / 288);
            if (anchor == 216) sample = x;
        }
        if (points.size() < 3) continue;
        if (sample) consider(r, *sample, size.width);
        r.lines.push_back(std::move(points));
    }
}

class Onnx final : public Detector {
    Ort::Env env{ORT_LOGGING_LEVEL_WARNING, "lane"};
    Ort::Session session{nullptr};
    Ort::MemoryInfo memory = Ort::MemoryInfo::CreateCpu(OrtArenaAllocator, OrtMemTypeDefault);
    std::vector<int64_t> shape;
    std::string input, output;
    std::vector<float> pixels;
    cv::Mat resized;
    bool tusimple{};
    float cutoff;
public:
    Onnx(const std::string& path, int threads, bool probs, double threshold) {
        if (!(threshold > 0 && threshold < 1))
            throw std::invalid_argument("Expected probability threshold in (0,1)");
        cutoff = float(probs ? threshold : std::log(threshold / (1 - threshold)));
        Ort::SessionOptions opts;
        opts.SetIntraOpNumThreads(threads);
        session = Ort::Session(env, path.c_str(), opts);
        if (session.GetInputCount() != 1 || session.GetOutputCount() != 1)
            throw std::runtime_error("Expected one image input and one lane output");
        Ort::AllocatorWithDefaultOptions allocator;
        input = session.GetInputNameAllocated(0, allocator).get();
        output = session.GetOutputNameAllocated(0, allocator).get();
        auto in = session.GetInputTypeInfo(0);
        auto out = session.GetOutputTypeInfo(0);
        shape = in.GetTensorTypeAndShapeInfo().GetShape();
        auto dims = out.GetTensorTypeAndShapeInfo().GetShape();
        if (in.GetTensorTypeAndShapeInfo().GetElementType() != ONNX_TENSOR_ELEMENT_DATA_TYPE_FLOAT ||
            out.GetTensorTypeAndShapeInfo().GetElementType() != ONNX_TENSOR_ELEMENT_DATA_TYPE_FLOAT ||
            shape.size() != 4 || shape[0] != 1 || shape[1] != 3 ||
            shape[2] <= 0 || shape[3] <= 0 || shape[2] > 8192 || shape[3] > 8192)
            throw std::runtime_error("Expected FP32 [1,3,H,W] fixed input and FP32 output");
        tusimple = dims == std::vector<int64_t>{1,101,56,4};
        if (tusimple && (shape[2] != 288 || shape[3] != 800 || probs || threshold != .5))
            throw std::runtime_error("TuSimple requires 288x800 input and logits");
        if (!tusimple && (dims.size() != 4 || dims[0] != 1 || dims[1] != 1))
            throw std::runtime_error("Expected [1,1,H,W] binary mask or [1,101,56,4] TuSimple");
        pixels.resize(3 * shape[2] * shape[3]);
    }

    Result detect(const cv::Mat& frame) override {
        Result r;
        auto start = Clock::now();
        cv::resize(frame, resized, cv::Size(int(shape[3]), int(shape[2])));
        constexpr float mean[]{.485f,.456f,.406f}, sd[]{.229f,.224f,.225f};
        for (int y = 0; y < resized.rows; ++y) {
            auto row = resized.ptr<cv::Vec3b>(y);
            for (int x = 0; x < resized.cols; ++x)
                for (int c = 0; c < 3; ++c) {
                    float v = row[x][2-c] / 255.f;
                    pixels[(c * resized.rows + y) * resized.cols + x] =
                        tusimple ? (v - mean[c]) / sd[c] : v;
                }
        }
        auto tensor = Ort::Value::CreateTensor<float>(memory, pixels.data(), pixels.size(),
                                                       shape.data(), shape.size());
        const char *in = input.c_str(), *out = output.c_str();
        r.preprocess_ms = elapsed(start);
        start = Clock::now();
        auto values = session.Run(Ort::RunOptions{nullptr}, &in, &tensor, 1, &out, 1);
        r.inference_ms = elapsed(start);
        start = Clock::now();
        auto data = values.front().GetTensorMutableData<float>();
        if (tusimple) decodeTusimple(data, frame.size(), r);
        else {
            auto dims = values.front().GetTensorTypeAndShapeInfo().GetShape();
            if (dims[2] <= 0 || dims[3] <= 0) throw std::runtime_error("Empty mask");
            cv::Mat logits(int(dims.at(2)), int(dims.at(3)), CV_32F, data);
            cv::Mat binary = logits > cutoff;
            cv::resize(binary, r.mask, frame.size(), 0, 0, cv::INTER_NEAREST);
            scanMask(r);
        }
        r.postprocess_ms = elapsed(start);
        return r;
    }
};
}
std::unique_ptr<Detector> createDetector(const std::string& model, int threads, bool probs, double threshold) {
    if (model.empty()) return std::make_unique<WhitePaint>();
    return std::make_unique<Onnx>(model, threads, probs, threshold);
}
}
