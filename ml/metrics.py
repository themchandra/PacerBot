import cv2 as cv
import numpy as np


def counts(y, pred):
    return np.array([np.sum((y == label) & (pred == value))
                     for label,value in [(1,1),(0,1),(1,0),(0,0)]], dtype=np.int64)


def scores(values):
    tp, fp, fn, tn = map(int, values)
    def ratio(a,b):
        return a/b if b else None
    f1 = ratio(2*tp,2*tp+fp+fn)
    return dict(tp=tp,fp=fp,fn=fn,tn=tn,iou=ratio(tp,tp+fp+fn),dice=f1,f1=f1,
                precision=ratio(tp,tp+fp),recall=ratio(tp,tp+fn),fpr=ratio(fp,fp+tn))


def preview(x,y,p,threshold):
    pred = p > threshold
    errors = np.zeros_like(x)
    errors[(y==1)&pred] = (0,255,0)
    errors[(y==0)&pred] = (0,0,255)
    errors[(y==1)&~pred] = (255,0,0)
    errors[y==255] = (128,128,128)
    truth = np.where(y==255,127,y*255).astype(np.uint8)
    overlay = x.copy()
    overlay[pred] = (0,255,255)
    return cv.vconcat([cv.hconcat([x,cv.cvtColor(truth,cv.COLOR_GRAY2BGR),
                                   cv.cvtColor(pred.astype(np.uint8)*255,cv.COLOR_GRAY2BGR)]),
                       cv.hconcat([cv.applyColorMap((p*255).astype(np.uint8),cv.COLORMAP_JET),
                                   cv.addWeighted(x,.5,overlay,.5,0),errors])])
