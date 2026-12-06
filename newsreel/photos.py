"""Full-screen slide photos from Wikipedia / Wikimedia Commons only.

For each scene the writer names ONE subject (an exact English Wikipedia article title).
1. Look up that exact article (redirects followed). Disambiguation pages are refused,
   so a vague name never picks the wrong person.
2. Take the article's main image, but only if the file lives on Wikimedia Commons
   (files stored only on Wikipedia are often non-free and are refused).
3. Keep only free licences: public domain, CC0, CC BY, CC BY-SA, GODL-India.
   Refused: NC / ND licences, non-free files, SVG files, logos, symbols, flags, emblems.
4. Download a ~1600 px copy, crop to 1080x1920 and save as PNG with a credit line.
No photo found -> the slide keeps its normal icon design.
"""
import html
import io
import re
import time
from pathlib import Path

import requests

from .util import log

WIKI_API = "https://en.wikipedia.org/w/api.php"
COMMONS_API = "https://commons.wikimedia.org/w/api.php"
# Wikimedia asks every tool to identify itself
UA = {"User-Agent": "RajneetiKhabarReels/1.0 (news reel bot; contact via GitHub repo owner)"}
W, H = 1080, 1920
THUMB_W = 1280        # one of Wikimedia's standard thumbnail sizes (others are often refused)
MAX_ORIGINAL = 12_000_000

FREE = re.compile(r"^(public domain|pd\b|pd-|cc0|cc[ -]by(-sa)?([ -]\d(\.\d)?)?\b|godl)", re.I)
NOT_FREE = re.compile(r"\b(nc|nd)\b|non-?free|fair use|all rights reserved|copyright", re.I)
BAD_FILE = re.compile(r"logo|symbol|emblem|flag|seal|coat[_ ]of[_ ]arms|election[_ ]symbol|map|locator|"
                      r"signature|icon|banner|wordmark", re.I)
BAD_SUBJECT = re.compile(r"\b(party|congress$|bjp|janata|samajwadi|front|alliance|morcha|dal\b|sena\b|"
                         r"aam aadmi|trinamool|communist)", re.I)


def _get(url, params):
    r = requests.get(url, params={**params, "format": "json", "formatversion": "2"}, headers=UA, timeout=25)
    r.raise_for_status()
    return r.json()


def page_photos(title, limit=25):
    """Other images used in the same article (backup when the main image is a diagram/logo)."""
    j = _get(WIKI_API, {"action": "query", "titles": title, "redirects": "1", "prop": "images",
                        "imlimit": str(limit)})
    pages = (j.get("query") or {}).get("pages") or []
    out = []
    for im in (pages[0].get("images") or []) if pages else []:
        name = im.get("title", "").split(":", 1)[-1]
        if re.search(r"\.(jpe?g)$", name, re.I) and not BAD_FILE.search(name):
            out.append(name)
    return out


def page_image(title):
    """(file_name, page_title) for the article's main image, or (None, reason)."""
    j = _get(WIKI_API, {"action": "query", "titles": title, "redirects": "1",
                        "prop": "pageimages|pageprops", "piprop": "name", "ppprop": "disambiguation"})
    pages = (j.get("query") or {}).get("pages") or []
    if not pages or pages[0].get("missing"):
        return None, "no such article"
    p = pages[0]
    if "disambiguation" in (p.get("pageprops") or {}):
        return None, "disambiguation page"
    name = p.get("pageimage")
    if not name:
        return None, "article has no main image"
    return name, p.get("title")


def commons_info(file_name):
    """Licence + URL from Commons. None if the file is not on Commons."""
    j = _get(COMMONS_API, {"action": "query", "titles": "File:" + file_name, "prop": "imageinfo",
                           "iiprop": "url|extmetadata|mime|size", "iiurlwidth": str(THUMB_W)})
    pages = (j.get("query") or {}).get("pages") or []
    if not pages or pages[0].get("missing") or not pages[0].get("imageinfo"):
        return None
    ii = pages[0]["imageinfo"][0]
    md = ii.get("extmetadata") or {}
    val = lambda k: html.unescape(re.sub(r"<[^>]+>", "", str((md.get(k) or {}).get("value", "")))).strip()  # noqa: E731
    return {"url": ii.get("thumburl") or ii.get("url"), "original": ii.get("url"), "bytes": ii.get("size", 0),
            "mime": ii.get("mime", ""),
            "license": val("LicenseShortName"), "usage_terms": val("UsageTerms"),
            "nonfree": val("NonFree"), "artist": val("Artist"), "file": file_name}


def licence_ok(info):
    """(ok, reason)."""
    if not info:
        return False, "file is not on Wikimedia Commons"
    if "svg" in info["mime"] or not info["mime"].startswith("image/"):
        return False, "not a photo (svg/other)"
    if info["nonfree"].lower() in ("true", "1", "yes"):
        return False, "non-free file"
    lic = info["license"] or info["usage_terms"]
    if NOT_FREE.search(lic):
        return False, f"licence not allowed ({lic})"
    if not FREE.search(lic):
        return False, f"licence not on the allowed list ({lic or 'unknown'})"
    return True, lic


def credit_line(info):
    artist = re.sub(r"\s+", " ", info["artist"] or "")[:40].strip(" ,.;")
    lic = info["license"] or "free licence"
    who = f"{artist} / " if artist and artist.lower() not in ("unknown", "unknown author") else ""
    return f"Photo: {who}Wikimedia Commons, {lic}"


def download(info):
    """Thumbnail first (retried once after a pause), then the original file if it is not huge."""
    urls = [info["url"], info["url"]]
    if info.get("original") and info["original"] != info["url"] and (info.get("bytes") or 0) <= MAX_ORIGINAL:
        urls.append(info["original"])
    last = None
    for i, u in enumerate(urls):
        try:
            r = requests.get(u, headers=UA, timeout=40)
            if r.status_code == 200 and r.content:
                return r.content
            last = f"HTTP {r.status_code}"
        except requests.RequestException as e:
            last = type(e).__name__
        time.sleep(3 if i == 0 else 1)
    raise RuntimeError(f"download failed ({last})")


def crop_cover(raw: bytes, out_png):
    """Fill 1080x1920 (centre crop, faces usually sit in the upper middle)."""
    from PIL import Image
    im = Image.open(io.BytesIO(raw)).convert("RGB")
    scale = max(W / im.width, H / im.height)
    nw, nh = int(im.width * scale + 0.5), int(im.height * scale + 0.5)
    im = im.resize((nw, nh), Image.LANCZOS)
    left = (nw - W) // 2
    top = max(0, min(nh - H, int((nh - H) * 0.35)))
    im.crop((left, top, left + W, top + H)).save(out_png, "PNG", optimize=False)
    return out_png


class PhotoFinder:
    def __init__(self, out_dir):
        self.dir = Path(out_dir) / "photos"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.cache = {}
        self.log = []          # (subject, result) for the daily report

    def find(self, subject):
        """{'path': png, 'credit': str, 'subject': str} or None."""
        if not subject:
            return None
        key = subject.strip().lower()
        if key in self.cache:
            return self.cache[key]
        res = None
        try:
            res = self._find(subject.strip())
        except Exception as e:  # noqa: BLE001
            code = getattr(getattr(e, "response", None), "status_code", None)
            self.log.append((subject, f"error: {type(e).__name__}" + (f" {code}" if code else "")))
            log.info("Photo lookup failed for %s: %s", subject, e)
        self.cache[key] = res
        return res

    def _find(self, subject):
        if BAD_SUBJECT.search(subject):
            self.log.append((subject, "skipped: party/organisation name"))
            return None
        name, page = page_image(subject)
        if name is None and page in ("no such article", "disambiguation page"):
            self.log.append((subject, f"skipped: {page}"))
            return None
        title = page if name else subject
        first_reason = None
        candidates = []
        if name:
            if BAD_FILE.search(name):
                first_reason = f"logo/flag/map file ({name[:40]})"
            else:
                candidates.append(name)
        else:
            first_reason = page
        # backup: other photos in the SAME article (e.g. when the main image is a seat diagram)
        # only files whose name shares a word with the subject (stops a different person's photo)
        words = {w for w in re.findall(r"[a-z]{3,}", (title or subject).lower())} - {"the", "and", "india", "of"}
        try:
            candidates += [n for n in page_photos(title) if n not in candidates
                           and words & set(re.findall(r"[a-z]{3,}", n.lower()))][:6]
        except Exception as e:  # noqa: BLE001
            log.info("Could not list article images for %s: %s", subject, e)
        last_err = None
        for n in candidates:
            info = commons_info(n)
            ok, why = licence_ok(info)
            if not ok:
                first_reason = first_reason or why
                continue
            try:
                raw = download(info)
            except Exception as e:  # noqa: BLE001
                last_err = str(e)
                continue
            out = self.dir / (re.sub(r"[^\w]+", "_", title or subject)[:60] + ".png")
            crop_cover(raw, out)
            self.log.append((subject, f"ok ({why})" + ("" if n == name else " — other photo from the article")))
            return {"path": str(out), "credit": credit_line(info), "subject": title or subject}
        self.log.append((subject, f"skipped: {last_err or first_reason or 'no usable photo'}"))
        return None


def add_photos(videos, out_dir):
    """Attach photos to scenes in place. Returns (slides_with_photo, total_slides, finder)."""
    finder = PhotoFinder(out_dir)
    got = total = 0
    for v in videos:
        if v.get("error"):
            continue
        for sc in v["scenes"]:
            if sc["type"] in ("question", "outro"):
                continue       # these keep their own design
            total += 1
            p = finder.find(sc.get("photo_subject"))
            if p:
                sc["photo"] = p
                got += 1
    log.info("Slide photos: %d of %d slides", got, total)
    return got, total, finder
