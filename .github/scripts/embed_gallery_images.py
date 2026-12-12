#!/usr/bin/env python3
"""Download gallery images into assets/gallery and rewrite index.html to local paths."""
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlparse, unquote
from urllib.request import Request, urlopen
import hashlib, mimetypes, re, sys

ROOT = Path(".")
HTML = ROOT / "index.html"
OUT = ROOT / "assets" / "gallery"
OUT.mkdir(parents=True, exist_ok=True)
text = HTML.read_text(encoding="utf-8")

class ImgParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.images = []
    def handle_starttag(self, tag, attrs):
        if tag.lower() == "img":
            a = dict(attrs)
            src = a.get("src", "")
            if src.startswith(("http://", "https://")):
                self.images.append(src)

p = ImgParser()
p.feed(text)
urls = list(dict.fromkeys(p.images))
mapping = {}
failed = []
for url in urls:
    digest = hashlib.sha256(url.encode()).hexdigest()[:16]
    path = urlparse(url).path
    ext = Path(unquote(path)).suffix.lower()
    if ext not in (".jpg", ".jpeg", ".png", ".webp", ".gif", ".avif"):
        ext = ".jpg"
    target = OUT / (digest + ext)
    try:
        req = Request(url, headers={"User-Agent":"Mozilla/5.0 (compatible; ChekhovGallery/1.0)", "Accept":"image/avif,image/webp,image/apng,image/*,*/*;q=0.8"})
        with urlopen(req, timeout=30) as resp:
            data = resp.read(15 * 1024 * 1024 + 1)
            ctype = resp.headers.get("Content-Type", "").lower()
        if len(data) > 15 * 1024 * 1024:
            raise ValueError("file exceeds 15 MB")
        if not (ctype.startswith("image/") or data[:3] == b"\xff\xd8\xff" or data[:8] == b"\x89PNG\r\n\x1a\n" or data[:4] == b"RIFF"):
            raise ValueError("response is not an image (" + ctype + ")")
        if ctype.startswith("image/png"): target = target.with_suffix(".png")
        elif ctype.startswith("image/webp"): target = target.with_suffix(".webp")
        elif ctype.startswith("image/gif"): target = target.with_suffix(".gif")
        elif ctype.startswith("image/jpeg"): target = target.with_suffix(".jpg")
        target.write_bytes(data)
        mapping[url] = target.as_posix()
        print("OK", url, "->", target, len(data))
    except Exception as e:
        failed.append((url, str(e)))
        print("FAIL", url, str(e))

# Rewrite only img tags. Failed remote images are removed, leaving their captions/text intact.
img_re = re.compile(r"<img\b[^>]*>", re.I | re.S)
def rewrite(match):
    tag = match.group(0)
    m = re.search(r'\bsrc\s*=\s*(["\'])(.*?)\1', tag, re.I | re.S)
    if not m: return tag
    old = m.group(2)
    if old not in mapping:
        return ""
    local = mapping[old]
    tag = tag[:m.start(2)] + local + tag[m.end(2):]
    tag = re.sub(r'(\bdata-full\s*=\s*)(["\']).*?\2', lambda x: x.group(1)+x.group(2)+local+x.group(2), tag, flags=re.I|re.S)
    return tag

text = img_re.sub(rewrite, text)
HTML.write_text(text, encoding="utf-8")
print(f"Downloaded {len(mapping)}/{len(urls)} unique images; failed {len(failed)}.")
Path("gallery-image-download-report.txt").write_text(
    f"Downloaded {len(mapping)}/{len(urls)} unique images\n" +
    "".join(f"FAILED: {u}\n  {e}\n" for u,e in failed), encoding="utf-8")
if not mapping:
    sys.exit("No images were downloaded; refusing to publish an empty gallery.")
