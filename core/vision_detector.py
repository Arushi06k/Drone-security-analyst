"""CPU YOLOX inference using official raw-head ONNX exports."""
from pathlib import Path
import numpy as np
from PIL import Image

CLASSES = {0:"person", 1:"bicycle", 2:"car", 3:"motorcycle", 5:"bus", 7:"truck"}
DEFAULT_MODEL = Path(__file__).resolve().parents[1] / "models/yolox_tiny.onnx"


def iou(a, b):
    x = max(0, min(a[2], b[2]) - max(a[0], b[0]))
    y = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    overlap = x*y
    area = (a[2]-a[0])*(a[3]-a[1]) + (b[2]-b[0])*(b[3]-b[1])
    return overlap / max(area-overlap, 1e-9)


class Detector:
    def __init__(self, model=DEFAULT_MODEL):
        import onnxruntime as ort
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        self.session = ort.InferenceSession(str(model), options, providers=["CPUExecutionProvider"])
        inp = self.session.get_inputs()[0]
        self.name = inp.name
        self.size = inp.shape[2]
        grids, strides = [], []
        for stride in (8,16,32):
            n = self.size // stride
            yy, xx = np.mgrid[:n,:n]
            grids.append(np.stack((xx,yy), axis=-1).reshape(-1,2))
            strides.append(np.full((n*n,1),stride))
        self.grid, self.stride = np.concatenate(grids), np.concatenate(strides)

    def detect(self, image, confidence=0.30):
        w,h = image.size
        ratio = self.size/max(w,h)
        nw,nh = max(1,int(w*ratio)),max(1,int(h*ratio))
        inp = np.full((self.size,self.size,3),114,dtype=np.float32)
        inp[:nh,:nw] = np.asarray(image.resize((nw,nh),Image.Resampling.BILINEAR))[:,:,::-1]
        pred = self.session.run(None,{self.name:inp.transpose(2,0,1)[None]})[0][0]
        labels = pred[:,5:].argmax(axis=1)
        scores = pred[:,4]*pred[np.arange(len(pred)),5+labels]
        chosen = np.flatnonzero((scores>=confidence) & np.isin(labels,list(CLASSES)))
        centers = (pred[chosen,:2]+self.grid[chosen])*self.stride[chosen]
        dims = np.exp(pred[chosen,2:4])*self.stride[chosen]
        boxes = np.column_stack((centers-dims/2,centers+dims/2))/ratio
        boxes = np.clip(boxes,[0,0,0,0],[w,h,w,h])
        kept = []
        for j in np.argsort(-scores[chosen]):
            k = chosen[j]
            box = [round(float(v),2) for v in boxes[j]]
            if box[2]<=box[0] or box[3]<=box[1]:
                continue
            label = int(labels[k])
            if any((d["class_id"]==label and iou(box,d["box"])>0.45) or (label in (2,5,7) and d["class_id"] in (2,5,7) and iou(box,d["box"])>0.75) for d in kept):
                continue
            kept.append(dict(class_id=label,label=CLASSES[label],confidence=round(float(scores[k]),4),box=box))
        return kept
