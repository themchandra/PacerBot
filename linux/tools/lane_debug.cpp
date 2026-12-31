// Offline export only. No controller, live sources or control messages.
#include "geometry.h"
#include "lane.h"
#include "recording.h"
#include <filesystem>
#include <fstream>
#include <iostream>
#include <opencv2/imgcodecs.hpp>
#include <opencv2/imgproc.hpp>
#include <opencv2/videoio.hpp>
#include <stdexcept>

namespace fs = std::filesystem;

// Experimental local brightness ridge detector. Suppress wide glare and
// short, isolated responses. These are paint candidates, not annotations.
cv::Mat ridges(const cv::Mat &frame) {
  cv::Mat gray, mask;
  cv::cvtColor(frame, gray, cv::COLOR_BGR2GRAY);
  cv::GaussianBlur(gray, gray, {5, 5}, 1.2);
  int r = std::max(3, frame.rows / 48);
  mask = cv::Mat::zeros(gray.size(), CV_8U);
  if (gray.rows <= 2 * r)
    return mask;
  cv::Mat background;
  cv::max(gray.rowRange(0, gray.rows - 2 * r), gray.rowRange(2 * r, gray.rows),
          background);
  cv::subtract(gray.rowRange(r, gray.rows - r), background,
               mask.rowRange(r, gray.rows - r));
  cv::threshold(mask, mask, 5, 255, cv::THRESH_BINARY);
  cv::morphologyEx(mask, mask, cv::MORPH_CLOSE,
                   cv::getStructuringElement(cv::MORPH_RECT, {5, 3}));
  cv::Mat labels, stats, centers;
  int count = cv::connectedComponentsWithStats(mask, labels, stats, centers);
  for (int i = 1; i < count; ++i) {
    auto row = stats.ptr<int>(i);
    int w = row[cv::CC_STAT_WIDTH], h = row[cv::CC_STAT_HEIGHT];
    if (w < frame.cols / 14 || w > 8 * h || h < frame.rows / 60 ||
        row[cv::CC_STAT_AREA] > w * h * .55) {
      cv::Rect box(row[0], row[1], w, h);
      mask(box).setTo(0, labels(box) == i);
    }
  }
  return mask;
}

void save(const fs::path &path, const cv::Mat &image) {
  if (!cv::imwrite(path.string(), image))
    throw std::runtime_error("Failed writing " + path.string());
}

int main(int argc, char **argv) try {
  if (argc < 3 || argc > 4 || !fs::is_regular_file(argv[1]))
    throw std::runtime_error(
        "Usage: lane_debug recording.mp4 NEW_FOLDER [binary-logits.onnx]");
  cv::setNumThreads(1);
  cv::VideoCapture video(argv[1], cv::CAP_FFMPEG);
  if (!video.isOpened())
    throw std::runtime_error("FFmpeg could not open recording");
  auto hsv = lane::createDetector("", 1, false);
  auto model = argc == 4 ? lane::createDetector(argv[3], 2, false) : nullptr;
  fs::path dir(argv[2]);
  if (!fs::create_directory(dir))
    throw std::runtime_error("Output already exists");
  std::ofstream csv(dir / "frames.csv");
  csv.exceptions(std::ios::badbit | std::ios::failbit);
  csv << "frame,method,decode_ms,detector_ms,inference_ms,geometry_ms,coverage,"
         "confidence,offset,heading_rad,left,right,y\n";
  cv::Mat image;
  int index = 0;
  while (true) {
    auto tick = lane::Clock::now();
    if (!recording::read(video, image, index))
      break;
    double decode = lane::elapsed(tick);
    auto id = std::to_string(index);
    save(dir / (id + ".jpg"), image);
    for (std::string method : {"contrast", "hsv", "onnx"}) {
      if (method == "onnx" && !model)
        continue;
      tick = lane::Clock::now();
      lane::Result result;
      if (method == "contrast")
        result.mask = ridges(image);
      else
        result = (method == "hsv" ? hsv : model)->detect(image);
      double detector = lane::elapsed(tick);
      if (result.mask.empty())
        throw std::runtime_error("Expected binary segmentation mask");
      tick = lane::Clock::now();
      lane::Region region;
      if (method == "contrast")
        region.rows = 96;
      auto g = lane::estimate(result.mask, region);
      double geometry = lane::elapsed(tick);
      save(dir / (method + "-" + id + ".png"), result.mask);
      csv << index << ',' << method << ',' << decode << ',' << detector << ',';
      if (method == "onnx")
        csv << result.inference_ms;
      csv << ',' << geometry << ','
          << double(cv::countNonZero(result.mask)) / result.mask.total() << ','
          << g.confidence << ',';
      if (g.offset)
        csv << *g.offset << ',' << *g.heading << ',' << *g.left << ','
            << *g.right << ',' << g.y;
      else
        csv << ",,,,";
      csv << '\n';
    }
    ++index;
  }
  if (!index)
    throw std::runtime_error("No frames");
  csv.close();
  std::cout << index << " frames exported\n";
  return 0;
} catch (const std::exception &e) {
  std::cerr << e.what() << '\n';
  return 1;
}
