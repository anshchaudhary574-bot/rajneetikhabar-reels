"""Offline tests for the RajneetiKhabar features: page rules, neutrality check,
photo licence filter, short-bar music fix, posting messages.
Run: python tests/test_politics.py"""
import io
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np  # noqa: E402

from newsreel import audio, gemini, photos, pipeline, writer  # noqa: E402
from newsreel.util import load_account, today_ist, write_json  # noqa: E402

CFG = load_account("politics")
STORY = {"rank": 1, "headline": "States to ratify women's quota amendment", "outlets": ["A", "B", "C"],
         "sources": [{"url": "https://x/1", "source": "A"}],
         "source_text": "Bihar and Manipur called special sessions on December 7. At least 14 of 28 states must ratify.",
         "headlines_text": "[A] States to ratify\n[B] Bihar session\n[C] Manipur session"}


def scene(t, cap, photo=None):
    return {"type": t, "voice": "यह टेस्ट है।", "caption": cap, "highlight": [], "icon": "law",
            "stat": None, "photo": photo}


def test_rules_in_prompts_and_neutrality_flags():
    prompts = []

    def fake(prompt, temperature=0.5, max_wait=120):
        prompts.append(prompt)
        if "fact-checking editor" in prompt:
            if "Story 1 hook" in prompt:
                return {"ok": False, "issues": [{"kind": "unattributed", "scene": 2,
                                                 "problem": "Allegation stated as fact"}]}
            return {"ok": True, "issues": []}
        if "TOP 5" in prompt:
            return {"title": "Top 5", "scenes": [scene("hook", "Aaj ki 5 badi khabrein")] +
                    [dict(scene("story", f"Roundup story {i}"), headline=f"H{i}") for i in range(1, 6)] +
                    [scene("outro", "Follow karo")], "ig_caption": "c", "hashtags": ["#x"]}
        return {"title": "S", "scenes": [scene("hook", "Story 1 hook", "Rahul Gandhi"), scene("point", "14 states"),
                                         scene("why", "Why"), scene("question", "Q?")],
                "ig_caption": "c", "hashtags": ["#y"]}

    gemini.generate_json = writer.gemini.generate_json = fake
    writer.time.sleep = lambda s: None
    vids = writer.write_all([STORY], CFG)
    script_prompts = [p for p in prompts if "fact-checking editor" not in p]
    assert all("POLITICS RULES" in p for p in script_prompts), "page rules must be in every script prompt"
    assert any("aaj ki 5 badi rajneeti ki khabrein" in p for p in script_prompts), "roundup opener from config"
    assert sum("fact-checking editor" in p for p in prompts) == 2, "neutrality check on roundup + story"
    single = vids[1]
    assert any("Neutrality (unattributed" in f for f in single["flags"]), single["flags"]
    assert not vids[0]["flags"], vids[0]["flags"]
    assert single["scenes"][0]["photo_subject"] == "Rahul Gandhi"

    # if the check itself fails -> flagged, never silently passed
    def broken(prompt, temperature=0.5, max_wait=120):
        raise RuntimeError("quota")
    writer.gemini.generate_json = broken
    f = writer.neutrality_check(single, "src", CFG)
    assert f and "could not run" in f[0]
    print("rules + neutrality: ok")


# ------------------------------------------------------------------ photos
class Resp:
    def __init__(self, j=None, content=b"", status=200):
        self._j, self.content, self.status_code = j, content, status

    def json(self):
        return self._j

    def raise_for_status(self):
        pass


def _png_bytes(w=800, h=600):
    from PIL import Image
    b = io.BytesIO()
    Image.new("RGB", (w, h), (120, 90, 200)).save(b, "JPEG")
    return b.getvalue()


WIKI = {  # title -> (pageimage, disambiguation?)
    "Rahul Gandhi": ("Rahul_Gandhi_2024.jpg", False),
    "Leh": ("Leh_palace_view.jpg", False),
    "Amit Shah": ("Amit_Shah_nc.jpg", False),
    "Local Only": ("Local_nonfree.jpg", False),
    "Mercury": (None, True),
    "Some Place": ("Some_place_map.svg", False),
    "Election Commission of India": ("Election_Commission_of_India_logo.png", False),
    "Rajya Sabha": ("Rajya_Sabha_seats.svg", False),           # diagram as main image
    "Lok Sabha": ("Lok_Sabha_chamber.jpg", False),             # thumbnail refused, original ok
}
ARTICLE_IMAGES = {"Rajya Sabha": ["File:Rajya_Sabha_logo.png", "File:Some_minister_2019.jpg",
                                  "File:Rajya_Sabha_chamber.jpg"]}
REFUSED_THUMB = set()
COMMONS = {
    "Rahul_Gandhi_2024.jpg": ("CC BY-SA 4.0", "image/jpeg", "Jane Doe"),
    "Leh_palace_view.jpg": ("Public domain", "image/jpeg", "Unknown author"),
    "Amit_Shah_nc.jpg": ("CC BY-NC-SA 2.0", "image/jpeg", "X"),
    "Rajya_Sabha_seats.svg": ("CC BY-SA 4.0", "image/svg+xml", "Y"),
    "Rajya_Sabha_chamber.jpg": ("GODL-India", "image/jpeg", "Govt"),
    "Lok_Sabha_chamber.jpg": ("CC BY 3.0", "image/jpeg", "Z"),
}


def fake_get(url, params=None, headers=None, timeout=None):
    assert headers and "User-Agent" in headers
    if url == photos.WIKI_API and params.get("prop") == "images":
        return Resp({"query": {"pages": [{"images": [{"title": n} for n in ARTICLE_IMAGES.get(params["titles"], [])]}]}})
    if url == photos.WIKI_API:
        t = params["titles"]
        if t not in WIKI:
            return Resp({"query": {"pages": [{"title": t, "missing": True}]}})
        img, dis = WIKI[t]
        page = {"title": t, "pageprops": {"disambiguation": ""} if dis else {}}
        if img:
            page["pageimage"] = img
        return Resp({"query": {"pages": [page]}})
    if url == photos.COMMONS_API:
        f = params["titles"][5:]
        if f not in COMMONS:
            return Resp({"query": {"pages": [{"title": "File:" + f, "missing": True}]}})
        lic, mime, artist = COMMONS[f]
        thumb = "https://upload/thumb/" + f
        if f.startswith("Lok_Sabha"):
            REFUSED_THUMB.add(thumb)
        return Resp({"query": {"pages": [{"imageinfo": [{"thumburl": thumb, "url": "https://upload/orig/" + f,
                     "size": 400000, "mime": mime,
                     "extmetadata": {"LicenseShortName": {"value": lic}, "Artist": {"value": f"<a>{artist}</a>"}}}]}]}})
    if url in REFUSED_THUMB:
        return Resp(status=429)
    return Resp(content=_png_bytes())


def test_photo_rules(tmp="/tmp/rk_photo_test"):
    photos.requests.get = fake_get
    pf = photos.PhotoFinder(tmp)
    ok = pf.find("Rahul Gandhi")
    assert ok and ok["credit"] == "Photo: Jane Doe / Wikimedia Commons, CC BY-SA 4.0", ok
    from PIL import Image
    assert Image.open(ok["path"]).size == (1080, 1920)
    pd = pf.find("Leh")
    assert pd and pd["credit"] == "Photo: Wikimedia Commons, Public domain", pd
    photos.time.sleep = lambda s: None
    rs = pf.find("Rajya Sabha")
    assert rs and "GODL-India" in rs["credit"], rs
    assert "other photo from the article" in dict(pf.log)["Rajya Sabha"]
    ls = pf.find("Lok Sabha")
    assert ls and "CC BY 3.0" in ls["credit"], dict(pf.log)
    for subject, why in [("Amit Shah", "not allowed"), ("Local Only", "not on Wikimedia Commons"),
                         ("Mercury", "disambiguation"), ("Some Place", "logo/flag/map"),
                         ("Election Commission of India", "logo/flag/map"), ("Bharatiya Janata Party", "party"),
                         ("Nobody Here", "no such article")]:
        assert pf.find(subject) is None, subject
        assert why in dict(pf.log)[subject], (subject, dict(pf.log)[subject])
    print("photo rules: ok")


def test_short_last_bar_music():
    for d in (1.5, 3.9, 37.5, 61.85, 31.2, 47.95):   # these leave a last bar under 0.4 s (old crash)
        m = audio.make_music(d)
        assert np.isfinite(m).all() and len(m) == int(d * audio.SR)
    assert len(audio._env(0)) == 0 and len(audio._env(100, a=0.4, r=0.5)) == 100
    print("music short-bar fix: ok")


# ------------------------------------------------------------------ slot messages
class FakeTG:
    sent = []

    def __init__(self):
        pass

    def text(self, t, html_mode=True):
        FakeTG.sent.append(t)

    def video_by_id(self, fid, cap=""):
        FakeTG.sent.append("VIDEO " + cap)


def test_slot_messages():
    pipeline.Telegram = FakeTG
    import newsreel.instagram as ig

    class FakeIG:
        def __init__(self, ai_label=False):
            assert ai_label is True
        def post_reel(self, path, cap):
            return {"media_id": "1", "permalink": "https://ig/p/1", "ai_label_refused": True}
    ig.Instagram = FakeIG
    cfg = dict(CFG, auto_post=True)
    pipeline.load_account = lambda a: cfg
    base = {"date": today_ist(), "test": False, "videos": [
        {"index": 0, "kind": "roundup", "file": "r.mp4", "caption_text": "cap0", "flags": [], "title": "T0"},
        {"index": 1, "kind": "single", "file": "s.mp4", "caption_text": "cap1", "title": "T1",
         "flags": ["Neutrality (bias, scene 2): judgement word"]}]}
    write_json(pipeline.STATE / "manifest.json", base)
    FakeTG.sent = []
    pipeline.slot("politics", slot_no=0)
    assert any("✅ Posted RajneetiKhabar · Roundup" in m for m in FakeTG.sent), FakeTG.sent
    assert any("refused the AI label" in m for m in FakeTG.sent)
    FakeTG.sent = []
    pipeline.slot("politics", slot_no=1)
    joined = "\n".join(FakeTG.sent)
    assert "RajneetiKhabar · Story #1 was NOT auto-posted" in joined and "judgement word" in joined, joined
    # a test run's manifest is never posted
    write_json(pipeline.STATE / "manifest.json", dict(base, test=True))
    FakeTG.sent = []
    pipeline.slot("politics", slot_no=0)
    assert any("were not found" in m for m in FakeTG.sent) and not any("Posted" in m for m in FakeTG.sent)
    (pipeline.STATE / "manifest.json").unlink()
    print("slot messages: ok")


if __name__ == "__main__":
    test_rules_in_prompts_and_neutrality_flags()
    test_photo_rules()
    test_short_last_bar_music()
    test_slot_messages()
    print("ALL POLITICS TESTS PASSED")
