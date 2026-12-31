"""Loopback-only editor for pilot manifests. No arbitrary file routes."""
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from threading import Lock

import cv2 as cv
import numpy as np

from prepare import save, load
from review import image, mask

HERE = Path(__file__).resolve().parent
FIELDS = {
    "visibility": ("unknown", "both", "one", "none", "uncertain"),
    "lighting": ("unknown", "daylight", "shadow", "dusk", "floodlights", "mixed"),
    "geometry": ("unknown", "usable", "partial", "out-of-view", "obscured")
}


def revision(data):
    return sha256(data).hexdigest()


class Studio:
    def __init__(self, root):
        self.root = root
        self.manifest = root/"manifest.json"
        self.rows = load(self.manifest,{})
        if not self.rows:
            raise SystemExit("Run pilot.py extract first")
        for folder in ("masks","drafts"):
            (root/folder).mkdir(exist_ok=True)
        for uid,r in self.rows.items():
            if (uid != r["image_id"] or Path(uid).name != uid or
                r["image_path"] != f"images/{uid}.png" or r["annotation_path"] != f"masks/{uid}.png"):
                raise ValueError("Invalid pairing")
            image(root,r)
        self.lock = Lock()

    def index(self):
        frames = []
        for uid,r in self.rows.items():
            status = "approved" if r["annotation_status"]=="approved" else (
                "draft" if (self.root/"drafts"/(uid+".png")).exists() else "new")
            frames.append(dict(id=uid,status=status,**{k:r[k] for k in
                ("source_video","frame_number","timestamp","split","width","height",*FIELDS)}))
        return json.dumps(dict(frames=frames,fields=FIELDS)).encode()

    def read(self,uid):
        r = self.rows[uid]
        shape = (r["height"],r["width"])
        if r["annotation_status"]=="approved":
            return mask(self.root/r["annotation_path"],shape)
        draft = self.root/"drafts"/(uid+".png")
        if not draft.exists():
            return np.zeros(shape,np.uint8)
        # A draft may be entirely ignored. Approval is stricter.
        data = cv.imread(str(draft),cv.IMREAD_UNCHANGED)
        if data is None or data.shape!=shape or data.dtype!=np.uint8 or not np.isin(data,[0,1,255]).all():
            raise ValueError("Corrupt draft")
        return data

    def write(self,uid,action,raw,version,fields):
        r = self.rows[uid]
        if r["annotation_status"]=="approved" or version != revision(self.read(uid)):
            raise ValueError("Saved elsewhere. Reload before editing.")
        y = np.frombuffer(raw,np.uint8).reshape(r["height"],r["width"])
        if not np.isin(y,[0,1,255]).all():
            raise ValueError("Invalid classes")
        if action!="draft":
            if np.all(y==255) or (action=="negative") != (not np.any(y==1)):
                raise ValueError("Check paint and ignored pixels")
            if not isinstance(fields,dict) or any(fields.get(k) not in v for k,v in FIELDS.items()):
                raise ValueError("Check frame details")
            if fields["visibility"] in ("one","both") and action=="negative" or (
                    fields["visibility"]=="none" and action=="approve"):
                raise ValueError("Visibility disagrees with paint")
        ok,png = cv.imencode(".png",y)
        if not ok:
            raise OSError("PNG encode failed")
        draft = self.root/"drafts"/(uid+".png")
        tmp = draft.with_suffix(".tmp")
        tmp.write_bytes(png.tobytes())
        tmp.replace(draft)
        if action!="draft":
            dest = self.root/r["annotation_path"]
            # Never replace an approved mask. Recover an interrupted manifest write.
            if dest.exists():
                if dest.read_bytes()!=png.tobytes():
                    raise ValueError("Conflicting mask on disk")
            else:
                with dest.open("xb") as f:
                    f.write(png.tobytes())
            updated = dict(r,annotation_status="approved",**{k:fields[k] for k in FIELDS})
            save(self.manifest,{**self.rows,uid:updated})
            self.rows[uid] = updated
        return revision(y).encode()


def serve(root,port):
    db = Studio(root)
    host = f"127.0.0.1:{port}"

    class Handler(BaseHTTPRequestHandler):
        def send(self,data,mime="text/plain",version=None):
            self.send_response(200)
            self.send_header("Content-Type",mime)
            self.send_header("Content-Length",str(len(data)))
            self.send_header("Cache-Control","no-store")
            self.send_header("X-Frame-Options","DENY")
            self.send_header("Cross-Origin-Resource-Policy","same-origin")
            if version:
                self.send_header("X-Version",version)
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if self.headers.get("Host")!=host:
                return self.send_error(403)
            if self.path in ("/","/studio.js","/studio.css"):
                name,mime = {"/":("studio.html","text/html; charset=utf-8"),
                             "/studio.js":("studio.js","text/javascript"),
                             "/studio.css":("studio.css","text/css")}[self.path]
                return self.send((HERE/name).read_bytes(),mime)
            if self.path=="/index":
                with db.lock:
                    data = db.index()
                return self.send(data,"application/json")
            route,_,uid = self.path[1:].partition("/")
            if uid in db.rows:
                if route=="image":
                    return self.send((root/db.rows[uid]["image_path"]).read_bytes(),"image/png")
                if route=="mask":
                    with db.lock:
                        y = db.read(uid)
                    return self.send(y.tobytes(),"application/octet-stream",revision(y))
            self.send_error(404)

        def do_POST(self):
            if self.headers.get("Host")!=host or self.headers.get("Origin")!="http://"+host:
                return self.send_error(403)
            action,_,uid = self.path[1:].partition("/")
            r = db.rows.get(uid)
            if not r or action not in ("approve","draft","negative"):
                return self.send_error(404)
            size = r["width"]*r["height"]
            if self.headers.get("Content-Length")!=str(size):
                return self.send_error(400)
            try:
                raw = self.rfile.read(size)
                with db.lock:
                    value = db.write(uid,action,raw,self.headers.get("X-Version"),
                                     json.loads(self.headers.get("X-Details","{}")))
                self.send(value)
            except (ValueError,OSError) as e:
                self.send_error(409,str(e))

    with ThreadingHTTPServer(("127.0.0.1",port),Handler) as http:
        print("Label track paint at http://"+host,flush=True)
        http.serve_forever()
