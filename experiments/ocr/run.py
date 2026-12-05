import os, sys, json, re, time, html, tempfile
from pathlib import Path
model_dir, work, mode = sys.argv[1], Path(sys.argv[2]), sys.argv[3]
os.environ["HF_HOME"] = str(work / "hf"); os.environ["HF_HUB_OFFLINE"] = "1"
sys.stdout.reconfigure(encoding="utf-8")
import torch
from transformers import AutoModel, AutoTokenizer, BitsAndBytesConfig
free0 = torch.cuda.mem_get_info()[0] / 2**30
skip = ["lm_head", "sam_model", "qwen2_model", "projector"]
kw = dict(trust_remote_code=True, use_safetensors=True, _attn_implementation="eager", torch_dtype=torch.bfloat16, device_map={"": 0})
if mode == "8bit": kw["quantization_config"] = BitsAndBytesConfig(load_in_8bit=True, llm_int8_skip_modules=skip)
if mode == "4bit": kw["quantization_config"] = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_compute_dtype=torch.bfloat16, llm_int8_skip_modules=skip)
t = time.time()
tok = AutoTokenizer.from_pretrained(model_dir, trust_remote_code=True)
model = AutoModel.from_pretrained(model_dir, **kw).eval()
load = time.time() - t
print(f"[{mode}] libre antes {free0:.2f} GiB | carga {load:.1f}s | ocupado por pesos {torch.cuda.memory_allocated()/2**30:.2f} GiB")
def lev(a, b):
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1): cur.append(min(prev[j] + 1, cur[-1] + 1, prev[j-1] + (ca != cb)))
        prev = cur
    return prev[-1]
def clean(s):
    # solo texto plano: nunca se evalua nada de la salida del modelo
    s = re.sub(r"<\|ref\|>.*?<\|/ref\|><\|det\|>.*?<\|/det\|>", " ", s, flags=re.S)
    s = html.unescape(re.sub(r"<[^>]+>", " ", s))
    s = re.sub(r"[|#*]|-{3,}", " ", s).replace("\%", "%").replace("\(", "").replace("\)", "")
    return " ".join(s.split())
truth = clean((work / "input/truth.txt").read_text(encoding="utf-8"))
cells = json.loads((work / "input/cells.json").read_text(encoding="utf-8"))
(work / "out").mkdir(exist_ok=True)
for name in ("limpia.png", "escaneada.jpg", "escaneada.jpg"):
    torch.cuda.reset_peak_memory_stats(); t = time.time()
    raw = model.infer(tok, prompt="<image>\n<|grounding|>Convert the document to markdown. ", image_file=str(work / "input" / name),
                      output_path=tempfile.mkdtemp(dir=work), base_size=1024, image_size=768, crop_mode=True,
                      save_results=False, eval_mode=True)   # eval_mode: devuelve texto antes del codigo que usa eval()
    dt = time.time() - t
    got = clean(raw)
    (work / "out" / f"{mode}_{name}.md").write_text(raw, encoding="utf-8")
    print(f"[{mode}] {name}: {dt:.1f}s | pico asignado {torch.cuda.max_memory_allocated()/2**30:.2f} reservado {torch.cuda.max_memory_reserved()/2**30:.2f} GiB"
          f" | error de caracteres {100*lev(got, truth)/len(truth):.2f}% | celdas de tabla {sum(c in got for c in cells)}/{len(cells)}")
