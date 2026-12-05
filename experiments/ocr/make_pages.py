import json, random, sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont, ImageFilter
out = Path(sys.argv[1])
F = lambda n, s: ImageFont.truetype(f"C:/Windows/Fonts/{n}", s)
title, body, bold = F("timesbd.ttf", 54), F("times.ttf", 31), F("timesbd.ttf", 31)
paras = [
 "El niño pidió información sobre la canalización de señales antes de la reunión del miércoles. Según el informe técnico, la migración quedó aplazada hasta septiembre.",
 "¿Cuántos usuarios se registraron? Exactamente 1.284, un 37,5 % más que el año anterior. La facturación ascendió a 48.907,15 € con un margen del 12 %.",
 "Además, el equipo decidió documentar cada decisión de arquitectura: autenticación, caché, índices y copias de seguridad. Pingüinos y cigüeñas son solo nombres en clave.",
]
rows = [("Módulo","Responsable","Horas","Coste"),("Indexador","Begoña Ibáñez","42","1.890,00"),
        ("Conversor","Julián Peña","17","765,50"),("Servidor MCP","Iñaki Muñoz","63","2.835,75"),("Interfaz web","Sofía Núñez","28","1.260,00")]
def wrap(d, text, font, width):
    line, lines = "", []
    for w in text.split():
        t = (line + " " + w).strip()
        if d.textlength(t, font=font) <= width: line = t
        else: lines.append(line); line = w
    return lines + [line]
img = Image.new("RGB", (1240, 1754), "white"); d = ImageDraw.Draw(img)
head = "Informe de situación del proyecto"
d.text((110, 100), head, font=title, fill="black"); y = 210
truth = [head]
for p in paras:
    for l in wrap(d, p, body, 1020): d.text((110, y), l, font=body, fill="black"); y += 44
    y += 30; truth.append(p)
xs = [110, 420, 750, 900, 1130]
for i, r in enumerate(rows):
    for j, c in enumerate(r):
        d.rectangle([xs[j], y, xs[j+1], y + 58], outline="black", width=2)
        d.text((xs[j] + 12, y + 11), c, font=bold if i == 0 else body, fill="black")
    y += 58; truth.append(" ".join(r))
img.save(out / "limpia.png")
random.seed(3)
s = img.convert("L").rotate(1.3, resample=Image.BICUBIC, expand=False, fillcolor=255).filter(ImageFilter.GaussianBlur(0.8))
px = s.load()
for yy in range(s.height):
    for xx in range(s.width):
        px[xx, yy] = max(0, min(255, int(px[xx, yy] * 0.92 + random.gauss(0, 11))))
s.convert("RGB").save(out / "escaneada.jpg", quality=55)
(out / "truth.txt").write_text("\n".join(truth), encoding="utf-8")
(out / "cells.json").write_text(json.dumps([c for r in rows for c in r], ensure_ascii=False), encoding="utf-8")
print("ok")
