#include "geometry.h"
#include <opencv2/imgproc.hpp>
#include <iostream>
#include <stdexcept>

void check(cv::Mat m, std::optional<double> expected, lane::Region r={}) {
    auto g=lane::estimate(m,r);
    if (expected.has_value()!=g.offset.has_value() ||
        (expected && !(std::abs(*expected-*g.offset)<.035 && std::isfinite(g.heading.value()) &&
        std::isfinite(g.curvature.value()) && g.confidence>0 && g.confidence<=1 &&
        *g.left>=0 && *g.right<m.cols && *g.left<*g.right)))
        throw std::runtime_error("bad observation: "+std::to_string(g.offset.value_or(99)));
}
int main() {
    for (int w:{160,320,640}) {
        int h=w*3/4;
        auto make=[&](double shift,double width,double bend=0.,double slope=0.) {
            cv::Mat m(h,w,CV_8U,cv::Scalar(0));
            for (int y=0;y<h;++y) {
                double t=double(y)/h-.5;
                for (int side:{-1,1}) {
                    int x=cvRound(w*(.5+shift+bend*t*t+slope*t+side*width/2));
                    cv::line(m,{x-1,y},{x+1,y},255);
                }
            }
            return m;
        };
        for (double d:{-.12,0.,.12}) check(make(d,.3),2*d);
        check(make(.2,.2),.4);
        check(make(.30,.2),.60); // lone pair just inside the .32 gate
        check(make(.34,.2),{});
        auto tied=make(0,.4);
        cv::line(tied,{w/2,0},{w/2,h-1},255,2);
        check(tied,{}); // two equally plausible adjacent pairs
        check(make(0,.94),0);
        check(make(0,.02),{});
        check(make(0,.4,.18),.02);
        check(make(0,.4,0,.05),.02);
        check(make(.28,.25),{}, {.target=.25,.gate=.15});
        cv::Mat m=make(0,.4);
        for (int side:{0,1}) {
            auto a=m.clone();
            a.colRange(side*w/2,(side+1)*w/2)=0;
            check(a,{});
        }
        check(cv::Mat::zeros(h,w,CV_8U),{});
        check(cv::Mat::ones(h,w,CV_8U),{});
        auto upper=m.clone();
        upper.rowRange(h/3,h)=0;
        check(upper,0);
        for (int i=0;i<h;i+=12) m.rowRange(i,std::min(h,i+4))=0;
        check(m,0);
        cv::RNG rng(23);
        for(int i=0;i<w;++i) m.at<uchar>(rng.uniform(0,h),rng.uniform(0,w))=255;
        cv::line(m,{0,h/2},{w-1,h/2},255,4);
        cv::rectangle(m,{0,0,w/2,h/6},255,-1);
        check(m,0);
        m=make(0,.3);
        cv::line(m,{int(.95*w),0},{int(.95*w),h},255,2);
        check(m,0);
        check(m,.6,{.target=.8});
        m=cv::Mat::zeros(h,w,CV_8U);
        for (int side:{-1,1}) cv::line(m,{w/2+side*w/10,0},{w/2+side*w/3,h},255,2);
        check(m,0);
        cv::line(m,{0,h/3},{w-1,h/2},255,2);
        check(m,0);
    }
    std::cout<<"geometry passed\n";
}
