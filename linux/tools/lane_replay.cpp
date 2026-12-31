#include "geometry.h"
#include "lane.h"
#include "recording.h"
#include <opencv2/highgui.hpp>
#include <opencv2/imgproc.hpp>
#include <opencv2/videoio.hpp>
#include <algorithm>
#include <charconv>
#include <cmath>
#include <ctime>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <stdexcept>

namespace {
using lane::Clock;
constexpr auto usage =
    "lane_replay --video INPUT.mp4 (--model MODEL.onnx | --classical)\n"
    "  [--output NEW.mp4] [--metrics NEW.csv] [--overlay] [--step]\n"
    "  [--threads N] [--limit N] [--geometry] [--target X] [--threshold P] [--probabilities]\n"
    "Display keys: space pauses/resumes, n advances one frame, q/Esc exits.\n";

struct Options {
    std::string video, model, output, metrics;
    int threads = 2, limit = 0;
    double threshold = .5;
    lane::Region region;
    bool geometry{}, classical{}, overlay{}, step{}, probabilities{};
};

Options parse(int argc, char** argv) {
    Options o;
    for (int i = 1; i < argc; ++i) {
        std::string key = argv[i];
        auto value = [&]() -> std::string {
            if (++i == argc || !*argv[i]) throw std::runtime_error("Missing value for " + key);
            return argv[i];
        };
        auto positive = [&]() {
            auto s = value();
            int n{};
            auto [end, err] = std::from_chars(s.data(), s.data()+s.size(), n);
            if (err != std::errc{} || end != s.data()+s.size() || n <= 0)
                throw std::runtime_error("Expected positive integer for " + key);
            return n;
        };
        if (key == "--video") o.video = value();
        else if (key == "--model") o.model = value();
        else if (key == "--metrics") o.metrics = value();
        else if (key == "--output") o.output = value();
        else if (key == "--threads") o.threads = positive();
        else if (key == "--limit") o.limit = positive();
        else if (key == "--threshold") {
            auto s = value();
            size_t end{};
            o.threshold = std::stod(s, &end);
            if (end != s.size() || !(o.threshold > 0 && o.threshold < 1))
                throw std::runtime_error("Expected probability threshold in (0,1)");
        }
        else if (key == "--geometry") o.geometry = true;
        else if (key == "--target") {
            o.geometry = true;
            auto s = value();
            size_t end{};
            o.region.target = std::stod(s, &end);
            if (end != s.size() || !(o.region.target >= 0 && o.region.target <= 1))
                throw std::runtime_error("Expected target in [0,1]");
        }
        else if (key == "--overlay") o.overlay = true;
        else if (key == "--classical") o.classical = true;
        else if (key == "--probabilities") o.probabilities = true;
        else if (key == "--step") o.step = o.overlay = true;
        else throw std::runtime_error("Unknown option " + key);
    }
    if (o.video.empty() || o.model.empty() != o.classical || (o.classical && (o.probabilities || o.threshold != .5)))
        throw std::runtime_error(usage);
    namespace fs = std::filesystem;
    if (!fs::is_regular_file(o.video)) throw std::runtime_error("Expected a video file");
    for (const auto& path : {o.output, o.metrics})
        if (!path.empty() && (fs::exists(path) || fs::is_symlink(path)))
            throw std::runtime_error("Refusing to overwrite " + path);
    if ((!o.output.empty() && fs::path(o.output).extension() != ".mp4") ||
        (!o.metrics.empty() && fs::path(o.metrics).extension() != ".csv"))
        throw std::runtime_error("Use .mp4 for output and .csv for metrics");
    return o;
}

struct VideoSource {
    cv::VideoCapture stream;
    double fps;
    explicit VideoSource(const std::string& file) : stream(file), fps(stream.get(cv::CAP_PROP_FPS)) {
        if (!stream.isOpened() || !std::isfinite(fps) || fps <= 0)
            throw std::runtime_error("Cannot open video or determine frame rate: " + file);
    }
};

void draw(cv::Mat& frame, const lane::Result& r, int index, double ms, int y) {
    if (!r.mask.empty()) {
        auto tint = frame.clone();
        tint.setTo(cv::Scalar(30,210,255), r.mask);
        cv::addWeighted(frame, .5, tint, .5, 0, frame);
    }
    for (const auto& line : r.lines)
        for (auto p : line) cv::circle(frame, p, 3, {30,220,255}, -1, cv::LINE_AA);
    int mid = frame.cols / 2;
    cv::line(frame, {mid,y-22}, {mid,y+22}, {255,255,255}, 2);
    if (r.error) {
        cv::line(frame, {*r.left,y}, {*r.right,y}, {120,235,50}, 2);
        cv::circle(frame, {(*r.left + *r.right)/2,y}, 7, {120,235,50}, -1);
    }
    auto status = r.error ? cv::format("offset %+.3f", *r.error) : "no lane pair";
    auto label = cv::format("#%d   %s   infer %.1f ms   %.1f fps", index, status.c_str(),
                            r.inference_ms, 1000 / std::max(.001, ms));
    double scale = std::min(.65, frame.cols / 1150.);
    cv::rectangle(frame, {0,0}, {frame.cols, int(50*scale)}, {27,24,20}, -1);
    cv::putText(frame, label, {8,int(35*scale)}, cv::FONT_HERSHEY_SIMPLEX,
                scale, {240,245,245}, 1, cv::LINE_AA);
}

double percentile(const std::vector<double>& sorted, double fraction) {
    return sorted.at(size_t(std::ceil(sorted.size()*fraction)) - 1);
}

int run(Options o) {
    VideoSource video(o.video);
    auto detector = lane::createDetector(o.model, o.threads, o.probabilities, o.threshold);
    cv::VideoWriter writer;
    std::ofstream csv;
    std::vector<double> inference;
    int count = 0, paired = 0;
    double processing = 0;
    cv::Mat frame;
    auto start = Clock::now();
    while (!o.limit || count < o.limit) {
        auto cpuStart = o.metrics.empty() ? 0 : std::clock();
        auto tick = Clock::now();
        if (!recording::read(video.stream, frame, count)) break;
        double decode = lane::elapsed(tick);
        auto result = detector->detect(frame);
        lane::Observation g;
        double geometryMs = 0;
        if (o.geometry) {
            if (result.mask.empty()) throw std::runtime_error("Geometry requires a mask");
            auto before = Clock::now();
            g = lane::estimate(result.mask, o.region);
            geometryMs = lane::elapsed(before);
            result.left = g.left;
            result.right = g.right;
            result.error = g.offset;
        }
        double ms = lane::elapsed(tick);
        processing += ms;
        inference.push_back(result.inference_ms);
        paired += result.error.has_value();
        double drawMs = 0, writeMs = 0;
        if (o.overlay || !o.output.empty()) {
            auto before = Clock::now();
            draw(frame, result, count, ms, g.offset ? g.y : 3 * frame.rows / 4);
            drawMs = lane::elapsed(before);
        }
        if (!o.output.empty()) {
            auto before = Clock::now();
            // MPEG-4 writers can silently crop odd dimensions. Pad only the
            // annotated output, leaving source coordinates and metrics intact.
            cv::Mat encoded = frame;
            if (frame.rows % 2 || frame.cols % 2)
                cv::copyMakeBorder(frame, encoded, 0, frame.rows % 2, 0, frame.cols % 2,
                                   cv::BORDER_REPLICATE);
            if (!count && !writer.open(o.output, cv::VideoWriter::fourcc('m','p','4','v'),
                                       video.fps, encoded.size()))
                throw std::runtime_error("Cannot open MP4 writer");
            writer.write(encoded);
            writeMs = lane::elapsed(before);
        }
        if (!o.metrics.empty()) {
            double cpuMs = 1000. * (std::clock() - cpuStart) / CLOCKS_PER_SEC;
            if (!count) {
                csv.exceptions(std::ios::failbit | std::ios::badbit);
                csv.open(o.metrics);
                csv << "frame,video_ms,decode_ms,preprocess_ms,inference_ms,postprocess_ms,"
                       "processing_ms,valid,offset,draw_ms,write_ms,cpu_ms,geometry_ms,heading_rad,curvature,confidence,sample_y\n";
            }
            csv << count << ',' << count*1000./video.fps << ',' << decode << ','
                << result.preprocess_ms << ',' << result.inference_ms << ','
                << result.postprocess_ms << ',' << ms << ',' << result.error.has_value() << ',';
            if (result.error) csv << *result.error;
            csv << ',' << drawMs << ',' << writeMs << ',' << cpuMs << ',' << geometryMs << ',';
            if (g.heading) csv << *g.heading;
            csv << ',';
            if (g.curvature) csv << *g.curvature;
            csv << ',';
            if (o.geometry) csv << g.confidence;
            csv << ',';
            if (g.offset) csv << g.y;
            csv << '\n';
        }
        ++count;
        if (o.overlay) {
            cv::imshow("Lane replay", frame);
            int key = cv::waitKey(o.step ? 0 : 1);
            if (!o.step && key == ' ') {
                o.step = true;
                key = cv::waitKey(0);
            }
            if (key == 27 || key == 'q') break;
            if (key == ' ') o.step = !o.step;
            if (key == 'n') o.step = true;
        }
    }
    if (!count) throw std::runtime_error("No decodable video frames");
    writer.release();
    if (csv.is_open()) csv.close();
    double wall = lane::elapsed(start);
    std::sort(inference.begin(), inference.end());
    std::cout << "frames=" << count << " paired=" << paired
              << " processing_fps=" << 1000.*count/processing << " wall_fps=" << 1000.*count/wall
              << " inference_ms p50=" << percentile(inference,.50)
              << " p95=" << percentile(inference,.95)
              << " p99=" << percentile(inference,.99) << '\n';
    return 0;
}
}

int main(int argc, char** argv) {
    try {
        if (argc == 2 && std::string(argv[1]) == "--help") {
            std::cout << usage;
            return 0;
        }
        return run(parse(argc, argv));
    } catch (const std::exception& e) {
        std::cerr << "lane_replay: " << e.what() << '\n';
        return 1;
    }
}
