"""Train, resume or evaluate a frozen run. Paths relative to the supplied dataset."""
import argparse
import hashlib
import json
from pathlib import Path

import cv2 as cv
import numpy as np
import torch
from torch.nn import functional as F
from torch.utils.data import DataLoader, Dataset

from augment import augment
from metrics import counts, preview, scores
from model import create
from prepare import save
from review import audit, image, mask


def resize_mask(y, config):
    return cv.resize(y, (config["width"], config["height"]), interpolation=cv.INTER_NEAREST)


def dataset_digest(root, rows, config):
    """Bind a run to the audited images, labels and split assignments."""
    entries = []
    classes = {}
    for uid, row in sorted(rows.items()):
        split = row["split"]
        y = mask(root / row["annotation_path"], (row["height"], row["width"]))
        entries.append((uid, row["sha256"], row["height"], row["width"],
                        hashlib.sha256(y).hexdigest(), split))
        classes.setdefault(split, set()).update(np.unique(resize_mask(y, config)))
    for split, labels in classes.items():
        if not {0, 1}.issubset(labels):
            raise ValueError(f"{split} needs both background and paint after resizing")
    return hashlib.sha256(json.dumps(entries).encode()).hexdigest()


class Frames(Dataset):
    def __init__(self, root, rows, config, split, training=False):
        self.root, self.c, self.training = root, config, training
        self.rows = [r for r in rows.values() if r["split"] == split]
        if not self.rows:
            raise ValueError("Empty split: "+split)
        self.rng = np.random.default_rng(config["seed"])

    def __len__(self):
        return len(self.rows)

    def __getitem__(self, i):
        r = self.rows[i]
        size = self.c["width"], self.c["height"]
        x = image(self.root,r)
        y = mask(self.root/r["annotation_path"],x.shape[:2])
        x = cv.resize(x,size)
        y = resize_mask(y, self.c)
        if self.training:
            x,y = augment(x,y,self.c,self.rng)
        rgb = cv.cvtColor(x,cv.COLOR_BGR2RGB).transpose(2,0,1).astype(np.float32)/255
        return torch.from_numpy(rgb), torch.from_numpy(y[None]), r["image_id"]


def loss(z,y,weight):
    valid = y != 255
    target = (y == 1).float()
    bce = F.binary_cross_entropy_with_logits(z,target,reduction="none",pos_weight=z.new_tensor([weight]))
    prob = z.sigmoid()*valid
    dice = (2*(prob*target).sum()+1)/(prob.sum()+target.sum()+1)
    return (bce*valid).sum()/valid.sum().clamp_min(1) + 1-dice


@torch.no_grad()
def evaluate(net, loader, device, c, folder=None):
    net.eval()
    total = np.zeros(4,np.int64)
    records = {}
    for x,y,ids in loader:
        probs = net(x.to(device)).sigmoid().cpu().numpy()
        for rgb,truth,p,uid in zip(x.numpy(),y.numpy(),probs,ids):
            v = counts(truth[0],p[0]>c["threshold"])
            total += v
            records[uid] = scores(v)
            if folder and len(records)<=24:
                bgr = (rgb.transpose(1,2,0)[:,:,::-1]*255).astype(np.uint8)
                if not cv.imwrite(str(folder/(uid+".png")),preview(bgr,truth[0],p[0],c["threshold"])):
                    raise IOError(uid)
    if folder:
        save(folder/"results.json",dict(aggregate=scores(total),images=records))
    return scores(total)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root",type=Path)
    p.add_argument("run",type=Path)
    p.add_argument("--config",type=Path,default=Path(__file__).with_name("config.json"))
    p.add_argument("--device",default="cuda" if torch.cuda.is_available() else
                   "mps" if torch.backends.mps.is_available() else "cpu")
    modes = p.add_mutually_exclusive_group()
    modes.add_argument("--resume",action="store_true")
    modes.add_argument("--evaluate",choices=["val","test"])
    a = p.parse_args()
    state = None
    if a.evaluate or a.resume:
        state = torch.load(a.run/("best.pt" if a.evaluate else "last.pt"),
                           map_location="cpu",weights_only=True)
    c = state["config"] if state else json.loads(a.config.read_text())
    rows = json.loads((a.root/"manifest.json").read_text())
    audit(a.root,rows,["recording_session","group"],strict=True)
    digest = dataset_digest(a.root, rows, c)
    if state is not None and state.get("dataset_digest") != digest:
        raise ValueError("Cannot verify the frozen dataset against this checkpoint. "
                         "Restore the original dataset or start a new run.")
    net = create(c)
    if state:
        net.load_state_dict(state["model"])
    net.to(a.device)
    val = DataLoader(Frames(a.root,rows,c,a.evaluate or "val"),batch_size=c["batch"])
    if a.evaluate:
        folder = a.run/a.evaluate
        folder.mkdir()
        print(evaluate(net,val,a.device,c,folder))
        return
    train = Frames(a.root,rows,c,"train",True)
    opt = torch.optim.AdamW(net.parameters(),lr=c["lr"],weight_decay=c["weight_decay"])
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(opt,c["epochs"])
    history, best, stale = [], -1, 0
    if state:
        opt.load_state_dict(state["optimizer"])
        scheduler.load_state_dict(state["scheduler"])
        history,best,stale = state["history"],state["best"],state["stale"]
    else:
        a.run.mkdir(parents=True)
    for epoch in range(len(history),c["epochs"]):
        train.rng = np.random.default_rng(c["seed"]+epoch)
        torch.manual_seed(c["seed"]+epoch)
        net.train()
        losses = []
        for x,y,_ in DataLoader(train,batch_size=c["batch"],shuffle=True):
            opt.zero_grad()
            value = loss(net(x.to(a.device)),y.to(a.device),c["positive_weight"])
            if not torch.isfinite(value):
                raise ValueError("Nonfinite loss")
            value.backward()
            opt.step()
            losses.append(value.item())
        metrics = evaluate(net,val,a.device,c)
        if metrics["tp"]+metrics["fn"] == 0:
            raise ValueError("No foreground in resized validation masks")
        history.append(dict(epoch=epoch,loss=float(np.mean(losses)),lr=opt.param_groups[0]["lr"],**metrics))
        print(history[-1],flush=True)
        scheduler.step()
        improved = metrics["iou"] > best
        best = max(best,metrics["iou"])
        stale = 0 if improved else stale+1
        checkpoint = dict(config=c,dataset_digest=digest,model=net.state_dict(),optimizer=opt.state_dict(),
                          scheduler=scheduler.state_dict(),history=history,best=best,stale=stale)
        for name in (["best","last"] if improved else ["last"]):
            tmp = a.run/(name+".tmp")
            torch.save(checkpoint,tmp)
            tmp.replace(a.run/(name+".pt"))
        save(a.run/"history.json",history)
        if stale >= c["patience"]:
            break


if __name__ == "__main__":
    main()
