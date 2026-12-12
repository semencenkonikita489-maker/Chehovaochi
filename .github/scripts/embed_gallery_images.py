#!/usr/bin/env python3
"""Download missing gallery images and inline every image into a portable offline index.html."""
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlparse, unquote
from urllib.request import Request, urlopen
import base64, hashlib, mimetypes, re, sys

ROOT = Path(".")
HTML = ROOT / "index.html"
OUT = ROOT / "assets" / "gallery"
OUT.mkdir(parents=True, exist_ok=True)
page = HTML.read_text(encoding="utf-8")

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
p.feed(page)
urls = list(dict.fromkeys(p.images))
mapping = {}
failed = []
for url in urls:
    digest = hashlib.sha256(url.encode()).hexdigest()[:16]
    ext = Path(unquote(urlparse(url).path)).suffix.lower()
    if ext not in (".jpg", ".jpeg", ".png", ".webp", ".gif", ".avif"): ext = ".jpg"
    target = OUT / (digest + ext)
    try:
        req = Request(url, headers={"User-Agent":"Mozilla/5.0 (compatible; ChekhovGallery/1.0)"})
        with urlopen(req, timeout=30) as resp:
            data = resp.read(15 * 1024 * 1024 + 1)
            ctype = resp.headers.get("Content-Type", "").split(";")[0].lower()
        if len(data) > 15 * 1024 * 1024 or not ctype.startswith("image/"):
            raise ValueError("response is not a supported image")
        extmap = {"image/jpeg":".jpg","image/png":".png","image/webp":".webp","image/gif":".gif","image/avif":".avif"}
        target = target.with_suffix(extmap.get(ctype, ext))
        target.write_bytes(data)
        mapping[url] = target.as_posix()
        print("DOWNLOADED", target, len(data))
    except Exception as e:
        failed.append((url, str(e)))
        print("FAILED", url, str(e))

# Rewrite remote sources to local files first; keep text/captions intact.
img_re = re.compile(r"<img\\b[^>]*>", re.I | re.S)
def localize(match):
    tag = match.group(0)
    m = re.search(r'\\bsrc\\s*=\\s*(["\\'])(.*?)\\1', tag, re.I | re.S)
    if not m: return tag
    old = m.group(2)
    if old.startswith(("http://","https://")):
        if old not in mapping: return ""
        local = mapping[old]
        tag = tag[:m.start(2)] + local + tag[m.end(2):]
        tag = re.sub(r'(\\bdata-full\\s*=\\s*)(["\\']).*?\\2', lambda x:x.group(1)+x.group(2)+local+x.group(2), tag, flags=re.I|re.S)
    return tag

page = img_re.sub(localize, page)

# Convert all gallery image paths into data URIs: index.html now works as a single offline file.
def inline_attr(match):
    path = match.group(2)
    if not path.startswith("assets/gallery/"): return match.group(0)
    file = ROOT / path
    if not file.is_file():
        print("MISSING LOCAL IMAGE", path)
        return match.group(0)
    mime = mimetypes.guess_type(file.name)[0] or "application/octet-stream"
    data = base64.b64encode(file.read_bytes()).decode("ascii")
    return match.group(1) + "data:" + mime + ";base64," + data + match.group(3)

page = re.sub(r'((?:src|data-full)\\s*=\\s*)(["\\'])(assets/gallery/[^"\\']+)\\2', inline_attr, page, flags=re.I)
HTML.write_text(page, encoding="utf-8")
remaining = re.findall(r'(?:src|data-full)\\s*=\\s*["\\']assets/gallery/[^"\\']+', page, re.I)
embedded = len(re.findall(r'data:image/[^;]+;base64,', page))
Path("gallery-image-download-report.txt").write_text(
    f"Embedded images in index.html: {embedded}\\nMissing local references: {len(remaining)}\\n" +
    "".join(f"FAILED DOWNLOAD: {u}\\n  {e}\\n" for u,e in failed), encoding="utf-8")
if remaining: sys.exit("Some gallery image paths were not embedded.")
if embedded == 0: sys.exit("No embedded images found.")
print(f"SUCCESS: {embedded} image references embedded directly into index.html.")
