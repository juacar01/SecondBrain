import os, sys, re, time, html, tempfile, difflib, unicodedata
from collections import Counter
from pathlib import Path
model_dir, work = sys.argv[1], Path(sys.argv[2])
os.environ["HF_HOME"] = str(work / "hf"); os.environ["HF_HUB_OFFLINE"] = "1"
sys.stdout.reconfigure(encoding="utf-8")
import torch
from PIL import Image
from transformers import AutoModel, AutoTokenizer, BitsAndBytesConfig
tok = AutoTokenizer.from_pretrained(model_dir, trust_remote_code=True)
model = AutoModel.from_pretrained(model_dir, trust_remote_code=True, use_safetensors=True, _attn_implementation="eager",
    torch_dtype=torch.bfloat16, device_map={"": 0}, quantization_config=BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4",
    bnb_4bit_compute_dtype=torch.bfloat16, llm_int8_skip_modules=["lm_head", "sam_model", "qwen2_model", "projector"])).eval()
def words(s):
    s = re.sub(r"<\|ref\|>.*?<\|/ref\|><\|det\|>.*?<\|/det\|>", " ", s, flags=re.S)
    s = html.unescape(re.sub(r"<[^>]+>", " ", s))
    s = re.sub(r"-\n", "", s)   # une palabras cortadas al final de linea
    return re.findall(r"\w+", unicodedata.normalize("NFC", s).lower())
(work / "out_real").mkdir(exist_ok=True)
for img in sorted((work / "real").glob("*.jpg")):
    size = Image.open(img).size
    torch.cuda.reset_peak_memory_stats(); t = time.time()
    raw = model.infer(tok, prompt="<image>\n<|grounding|>Convert the document to markdown. ", image_file=str(img),
                      output_path=tempfile.mkdtemp(dir=work), base_size=1024, image_size=768, crop_mode=True,
                      save_results=False, eval_mode=True)
    dt = time.time() - t
    (work / "out_real" / f"{img.stem}.md").write_text(raw, encoding="utf-8")
    a, b = words((img.with_suffix(".txt")).read_text(encoding="utf-8")), words(raw)
    hit = sum((Counter(a) & Counter(b)).values())
    print(f"[R] {img.stem}: {size[0]}x{size[1]} | {dt:.1f}s | pico {torch.cuda.max_memory_reserved()/2**30:.2f} GiB | "
          f"palabras de referencia halladas {hit}/{len(a)} ({100*hit/len(a):.1f}%) | palabras en salida {len(b)}")
    sm = difflib.SequenceMatcher(a=a, b=b, autojunk=False)
    d = [f"{' '.join(a[i:j])!r}->{' '.join(b[k:l])!r}" for op, i, j, k, l in sm.get_opcodes() if op != "equal"]
    print(f"[D] {img.stem}: {len(d)} diferencias: " + "; ".join(d[:25])[:1500])
