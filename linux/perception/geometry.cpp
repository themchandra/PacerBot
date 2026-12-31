#include "geometry.h"
#include <algorithm>
#include <cmath>
#include <stdexcept>
#include <vector>

namespace lane {
namespace {
struct Pair { double y, left, right; };
using Curve = cv::Vec3d;
Curve basis(double y) { return {1, y, y*y}; }

std::optional<std::pair<Curve, Curve>> fit(const std::vector<Pair>& pairs) {
    cv::Mat a(int(pairs.size()), 3, CV_64F), b(a.rows, 2, CV_64F), c;
    for (int i = 0; i < a.rows; ++i) {
        auto v = basis(pairs[i].y);
        for (int j = 0; j < 3; ++j) a.at<double>(i,j) = v[j];
        b.at<double>(i,0) = pairs[i].left;
        b.at<double>(i,1) = pairs[i].right;
    }
    if (!cv::solve(a,b,c,cv::DECOMP_SVD)) return {};
    auto column = [&](int k) { return Curve(c.at<double>(0,k),c.at<double>(1,k),c.at<double>(2,k)); };
    return std::pair{column(0),column(1)};
}
}

Observation estimate(const cv::Mat& mask, Region r) {
    if (mask.type()!=CV_8UC1 || !(0<=r.top && r.top<r.bottom && r.bottom<=1 &&
        r.target>=0 && r.target<=1 && r.gate>0 && r.gate<=1 && r.rows>=6 && r.rows<=512))
        throw std::invalid_argument("Invalid mask or lane region");
    if (mask.rows < r.rows || mask.cols < 12) return {};
    std::vector<Pair> pairs;
    int previous = -1;
    for (int i=0; i<r.rows; ++i) {
        int y = cvRound((r.top+(r.bottom-r.top)*i/(r.rows-1))*(mask.rows-1));
        if (previous==y) continue;
        previous=y;
        auto row = mask.ptr<uchar>(y);
        std::vector<double> centers;
        for (int x=0; x<mask.cols;) {
            if (!row[x]) { ++x; continue; }
            int first=x;
            while (x<mask.cols && row[x]) ++x;
            if (x-first<=.12*mask.cols && (x-first>1 || mask.cols<200))
                centers.push_back((first+x-1)*.5/mask.cols);
        }
        // Only actual candidates compete. The gate itself is not a runner-up.
        double best=2, second=2; // normalized distances are at most 1
        Pair selected{};
        for (size_t j=1; j<centers.size(); ++j) {
            double l=centers[j-1], h=centers[j];
            if (h-l<.06 || h-l>.96) continue;
            double d=std::abs((l+h)/2-r.target);
            if (d>=r.gate) continue;
            if (d<best) {
                second=best;
                best=d;
                selected={double(y)/(mask.rows-1),l,h};
            } else second=std::min(second,d);
        }
        if (best<r.gate && second-best>.025) pairs.push_back(selected);
    }
    // Trim inconsistent rows jointly, so neither side is extrapolated through a gap.
    for (int pass=0; pass<3; ++pass) {
        if (pairs.size()<6 || pairs.back().y-pairs.front().y<.13) return {};
        auto curves=fit(pairs);
        if (!curves) return {};
        auto [l,h]=*curves;
        auto residual=[&](const Pair& p) {
            return std::max(std::abs(l.dot(basis(p.y))-p.left),std::abs(h.dot(basis(p.y))-p.right));
        };
        if (pass<2) {
            std::erase_if(pairs,[&](const Pair& p){ return residual(p)>(pass ? .025 : .06); });
            continue;
        }
        double sum=0;
        for (auto p:pairs) {
            double width=(h-l).dot(basis(p.y));
            if (width<.05 || width>.98 || residual(p)>.04) return {};
            sum+=residual(p);
        }
        double y=pairs[3*pairs.size()/4].y;
        auto center=(l+h)*.5;
        double left=l.dot(basis(y)), right=h.dot(basis(y));
        if (left<0 || right>=1 || std::abs((left+right)/2-r.target)>r.gate) return {};
        double aspect=double(mask.cols)/(mask.rows-1);
        double slope=aspect*(center[1]+2*y*center[2]);
        Observation out;
        out.y=cvRound(y*(mask.rows-1));
        out.left=std::clamp(cvRound(left*mask.cols),0,mask.cols-1);
        out.right=std::clamp(cvRound(right*mask.cols),0,mask.cols-1);
        out.offset=left+right-1;
        out.heading=std::atan(-slope);
        out.curvature=2*aspect*center[2]/std::pow(1+slope*slope,1.5);
        out.confidence=double(pairs.size())/r.rows*std::exp(-sum/pairs.size()/.025);
        return out;
    }
    return {};
}
}
