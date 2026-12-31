import importlib.util
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import sys

import cv2 as cv
import numpy as np

from prepare import load, main, save
from review import assign, audit, mask, main as review
from metrics import counts, scores
from augment import augment


class Pipeline(unittest.TestCase):
    def test_counts(self):
        v = counts(np.array([0,1,1,0,255]), np.array([1,0,1,0,1]))
        self.assertEqual(scores(v)["iou"],1/3)
        self.assertIsNone(scores([0,0,0,12])["dice"])

    def test_groups(self):
        rows = [dict(recording_id=i//2,sha256=str(i),group=str(i//4)) for i in range(8)]
        assign(rows,["group"],[1,1,0],7)
        self.assertEqual(len(set(r["split"] for r in rows[:4])),1)
        self.assertNotEqual(rows[0]["split"],rows[-1]["split"])
        with self.assertRaises(ValueError):
            assign(rows,["group"],[1,1,1],7)

    def test_masks(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)/"a.png"
            cv.imwrite(str(p),np.uint8([[0,255]]))
            self.assertEqual(mask(p,(1,2),True)[0,1],1)
            self.assertEqual(mask(p,(1,2))[0,1],255)
            with self.assertRaises(ValueError):
                mask(p,(2,1))
            cv.imwrite(str(p),np.uint8([[0,2]]))
            with self.assertRaises(ValueError):
                mask(p,(1,2))

    def test_warp(self):
        c = load(Path(__file__).with_name("config.json"),{})
        c.update(light_p=0,noise_p=0,shadow_p=0,blur_p=0,jpeg_p=0,geometry_p=1)
        x = np.zeros((64,64,3),np.uint8)
        x[:,10:20]=255
        z,y = augment(x,x[:,:,0]//255,c,np.random.default_rng(3))
        self.assertLess(np.mean(((z[:,:,0]>127)!=y)&(y!=255)),.01)

    def test_resume(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)/"db"
            clip=Path(d)/"a.mp4"
            out=cv.VideoWriter(str(clip),cv.VideoWriter_fourcc(*"mp4v"),10,(64,48))
            for value in [10,10,11,140]:
                out.write(np.full((48,64,3),value,np.uint8))
            out.release()
            with patch.object(sys,"argv",["prepare",d,str(root),"--interval",".1","--extract"]),                     patch("prepare.shutil.disk_usage") as disk:
                disk.return_value.free=2**31
                main()
                rows=load(root/"manifest.json",{})
                self.assertEqual(len(rows),2)
                uid=next(iter(rows))
                rows[uid]["group"]="keep"
                save(root/"manifest.json",rows)
                main()
                self.assertEqual(rows,load(root/"manifest.json",{}))
                self.assertTrue(audit(root,rows,[]))
                for key in rows:
                    y=np.zeros((48,64),np.uint8)
                    y[:,12:14]=255
                    path=Path(d)/(key+".png")
                    cv.imwrite(str(path),y)
                    for action in ("propose", "preview", "approve"):
                        with patch.object(sys, "argv", ["review",str(root),action,"--uid",key,
                                                       "--file",str(path),"--white"]):
                            review()
                            if action == "approve":
                                with self.assertRaises(FileExistsError):
                                    review()
                    self.assertTrue((root/"review"/path.name).exists())
                with patch.object(sys,"argv",["review",str(root),"split","--ratios","1","0","0"]):
                    review()
                with patch.object(sys,"argv",["review",str(root),"calibrate"]):
                    review()
                self.assertEqual(len((root/"calibration.txt").read_text().splitlines()),2)
                rows=load(root/"manifest.json",{})
                self.assertFalse(audit(root,rows,[]))
                rows[uid]["split"]="test"
                self.assertTrue(any("Leakage" in e for e in audit(root,rows,[])))

    @unittest.skipUnless(importlib.util.find_spec("torch"),"Mac only")
    def test_gradient(self):
        import torch
        from train import loss
        from model import create
        m=create(dict(seed=7,width=64,height=48,channels=4))
        z=m(torch.rand(1,3,48,64))
        y=torch.zeros_like(z)
        y[:,:,0]=255
        value=loss(z,y,3)
        value.backward()
        self.assertTrue(torch.isfinite(value))


if __name__=="__main__":
    unittest.main()
