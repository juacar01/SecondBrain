"""Mide RapidOCR (CPU) con las paginas sinteticas de input/. Uso: python -I rapidocr_cpu.py"""
import time
from pathlib import Path
from rapidocr_onnxruntime import RapidOCR
t=time.time(); ocr = RapidOCR(intra_op_num_threads=4, inter_op_num_threads=1); print("carga", round(time.time()-t,1),"s")
truth = (Path(__file__).parent / "input" / "truth.txt").read_text(encoding="utf-8")
def cer(a,b):
    a=" ".join(a.split()); b=" ".join(b.split())
    prev=list(range(len(b)+1))
    for i,ca in enumerate(a,1):
        cur=[i]
        for j,cb in enumerate(b,1):
            cur.append(min(prev[j]+1,cur[j-1]+1,prev[j-1]+(ca!=cb)))
        prev=cur
    return prev[-1]/max(1,len(a))
for name in ("limpia.png","escaneada.jpg"):
    t=time.time(); res,_ = ocr(str(Path(__file__).parent / "input" / name)); dt=time.time()-t
    text="\n".join(r[1] for r in res); conf=sum(float(r[2]) for r in res)/len(res)
    print(name, round(dt,1),"s", len(res),"lineas conf",round(conf,3),"CER", round(cer(truth,text),4))
    print(text[:300].replace("\n"," | "))
