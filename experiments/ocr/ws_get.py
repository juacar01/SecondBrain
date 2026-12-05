import json, sys, time, re, html, urllib.request, urllib.parse, urllib.error
from pathlib import Path
sys.stdout.reconfigure(encoding="utf-8")
out = Path(sys.argv[1])
H = {"User-Agent": "ocr-test-script/0.1 (local OCR evaluation, low volume)"}
def fetch(url):
    for i in range(4):
        try: return urllib.request.urlopen(urllib.request.Request(url, headers=H), timeout=90).read()
        except urllib.error.HTTPError as e:
            if e.code != 429 or i == 3: raise
            time.sleep(min(int(e.headers.get("Retry-After") or 30), 90))
def api(**p):
    p.update(format="json", formatversion="2"); time.sleep(6)
    return json.loads(fetch("https://es.wikisource.org/w/api.php?" + urllib.parse.urlencode(p)))
PAGES = {
 "onu1969": ("ONU - Resoluciones y decisiones del Consejo de Seguridad - 1969.pdf", 21),
 "ferrocarril1910": ("Jeneralidades de Chile i sus ferrocarriles en 1910 (López C., J. Olayo).pdf", 26),
 "diccionario": ("Fernández Saldaña - Diccionario Uruguayo de Biografías (1810-1940).djvu", 753),
 "vallejo_carta": ("Carta de César Vallejo a José Carlos Mariátegui.pdf", 1),
}
for key, (f, n) in PAGES.items():
    try:
        info = api(action="query", titles="File:" + f, prop="imageinfo", iiprop="url", iiurlwidth=1280, iiurlparam=f"page{n}-1280px")
        url = info["query"]["pages"][0]["imageinfo"][0]["thumburl"]
        time.sleep(6); (out / f"{key}.jpg").write_bytes(fetch(url))
        s = api(action="parse", page=f"Página:{f}/{n}", prop="text")["parse"]["text"]
        s = re.sub(r"<(style|script)[^>]*>.*?</\1>|<!--.*?-->", " ", s, flags=re.S)
        s = re.sub(r"</?(p|div|br|tr|td|th|li|table)[^>]*>", " ", s)
        s = " ".join(html.unescape(re.sub(r"<[^>]+>", "", s)).split())
        (out / f"{key}.txt").write_text(s, encoding="utf-8")
        print(key, "ok", (out / f"{key}.jpg").stat().st_size, "bytes;", len(s), "caracteres")
    except Exception as e:
        print(key, "FALLO", type(e).__name__, e)
