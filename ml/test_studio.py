"""Local smoke tests. All test masks live in a temporary directory."""
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import cv2 as cv
import numpy as np

from pilot import train
from prepare import save
from studio import FIELDS, Studio, revision


class StudioTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root/"images").mkdir()
        x = np.full((24,32,3),50,np.uint8)
        cv.imwrite(str(self.root/"images/a.png"),x)
        self.fields = {key:"unknown" for key in FIELDS}
        r = dict(image_id="a",image_path="images/a.png",annotation_path="masks/a.png",
                 height=24,width=32,annotation_status="unreviewed",split="train",
                 sha256=hashlib.sha256(x).hexdigest(),**self.fields)
        save(self.root/"manifest.json",{"a":r})
        self.db = Studio(self.root)
        self.y = self.db.read("a")
        self.initial = revision(self.y)

    def write(self,action,version):
        return self.db.write("a",action,self.y.tobytes(),version,self.fields)

    def test_review(self):
        self.y[1]=1
        self.y[2]=255
        self.write("draft",self.initial)
        np.testing.assert_array_equal(Studio(self.root).read("a"),self.y)
        self.assertFalse((self.root/"masks/a.png").exists())
        with self.assertRaises(SystemExit):
            train(self.root)
        with self.assertRaises(ValueError):
            self.write("draft",self.initial)
        self.write("approve",revision(self.y))
        db = Studio(self.root)
        np.testing.assert_array_equal(db.read("a"),self.y)
        self.assertEqual(db.rows["a"]["annotation_status"],"approved")
        with self.assertRaises(ValueError):
            self.write("negative",revision(self.y))

    def test_negative(self):
        for value in [255,2,1]:
            self.y.fill(value)
            with self.assertRaises(ValueError):
                self.write("negative",self.initial)
        self.y.fill(0)
        with self.assertRaises(ValueError):
            self.write("approve",self.initial)
        self.write("negative",self.initial)
        self.assertEqual(Studio(self.root).read("a").max(),0)


if __name__ == "__main__":
    unittest.main()
