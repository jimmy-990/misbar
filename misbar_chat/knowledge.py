"""Keyword search over the knowledge/ folder (md, txt, pdf). No external services, no embeddings.

Files are split into short passages (by heading / paragraph). A small BM25 ranks them against the
question, with Arabic normalisation (alef/ya/ta-marbuta forms, diacritics, common prefixes) so
"البنزين" matches "بنزين" and "Benzene" matches "benzene".
"""
from __future__ import annotations

import math
import os
import re
import threading

from . import config

_DIAC = re.compile(r"[ؐ-ًؚ-ٰٟۖ-ۭـ]")
_TOKEN = re.compile(r"[A-Za-z0-9ء-ي٠-٩.]+")
_STOP = set("""في من على الى إلى عن مع هذا هذه ذلك التي الذي اللي او أو و ثم كل كم وش ايش ليش هل ما لا لم لن قد كان
يكون هو هي هم انا أنا نحن انت عند بعد قبل بين حتى اذا إذا لو بس يعني مين وكم ايش شنو عطني قول اشرح the a an of to in on for and or is are was be by with
as at it this that from what how why which""".split())
_EXT = (".md", ".txt", ".pdf")


def normalize(text: str) -> str:
    t = _DIAC.sub("", text.lower())
    t = re.sub("[إأآٱ]", "ا", t)
    t = t.replace("ى", "ي").replace("ة", "ه").replace("ؤ", "و").replace("ئ", "ي")
    return t


def _stem(w: str) -> str:
    if re.match(r"[a-z]", w):
        for suf in ("ing", "es", "s"):
            if len(w) > len(suf) + 3 and w.endswith(suf):
                return w[: -len(suf)]
        return w
    for pre in ("وال", "بال", "كال", "فال", "لل", "ال", "و"):
        if w.startswith(pre) and len(w) - len(pre) >= 3:
            w = w[len(pre):]
            break
    for suf in ("ات", "ين", "ون", "يه", "ه"):
        if w.endswith(suf) and len(w) - len(suf) >= 3:
            w = w[: -len(suf)]
            break
    return w


def tokens(text: str) -> list[str]:
    out = []
    for w in _TOKEN.findall(normalize(text)):
        w = w.strip(".")
        if len(w) < 2 or w in _STOP:
            continue
        out.append(_stem(w))
    return out


def _read(path: str) -> str:
    if path.lower().endswith(".pdf"):
        try:
            from pypdf import PdfReader
            return "\n\n".join((p.extract_text() or "") for p in PdfReader(path).pages)
        except Exception as e:  # unreadable pdf: skip, but say so in the console
            print(f"[knowledge] تعذر قراءة {path}: {e}")
            return ""
    with open(path, encoding="utf-8", errors="replace") as f:
        return f.read()


def _chunks(text: str, max_len: int = 900) -> list[tuple[str, str]]:
    """-> [(heading, passage)]"""
    out, head, buf = [], "", []

    def flush():
        body = "\n".join(buf).strip()
        if body:
            while len(body) > max_len:
                cut = body.rfind("\n", 0, max_len)
                cut = cut if cut > max_len // 3 else body.rfind(" ", 0, max_len)
                cut = cut if cut > 0 else max_len
                out.append((head, body[:cut].strip()))
                body = body[cut:].strip()
            if body:
                out.append((head, body))
        buf.clear()

    for para in re.split(r"\n\s*\n", text):
        p = para.strip()
        if not p:
            continue
        if p.startswith("#"):
            first, _, rest = p.partition("\n")
            flush()
            head = first.lstrip("#").strip()
            p = rest.strip()
            if not p:
                continue
        if sum(len(b) for b in buf) + len(p) > max_len:
            flush()
        buf.append(p)
    flush()
    return out


class Index:
    def __init__(self, root: str):
        self.root = root
        self.docs = []     # {file, heading, text, tf, len}
        self.df = {}
        self.avg = 1.0
        self.files = []
        self.built_from = None

    def _signature(self):
        sig = []
        for d, _, fs in os.walk(self.root):
            for f in fs:
                if f.lower().endswith(_EXT) and not f.lower().startswith("readme"):
                    p = os.path.join(d, f)
                    sig.append((p, os.path.getmtime(p), os.path.getsize(p)))
        return sorted(sig)

    def build(self):
        sig = self._signature() if os.path.isdir(self.root) else []
        if sig == self.built_from:
            return
        docs, df = [], {}
        for p, _, _ in sig:
            rel = os.path.relpath(p, os.path.dirname(self.root)).replace("\\", "/")
            for head, body in _chunks(_read(p)):
                tk = tokens(head + " " + body)
                if not tk:
                    continue
                tf = {}
                for t in tk:
                    tf[t] = tf.get(t, 0) + 1
                for t in tf:
                    df[t] = df.get(t, 0) + 1
                docs.append({"file": rel, "heading": head, "text": body, "tf": tf, "len": len(tk), "head": set(tokens(head))})
        self.docs, self.df = docs, df
        self.avg = (sum(d["len"] for d in docs) / len(docs)) if docs else 1.0
        self.files = sorted({d["file"] for d in docs})
        self.built_from = sig

    def search(self, query: str, k: int = 5, max_chars: int = 3600) -> list[dict]:
        self.build()
        q = list(dict.fromkeys(tokens(query)))
        if not q or not self.docs:
            return []
        N = len(self.docs)
        scored = []
        for d in self.docs:
            s = 0.0
            for t in q:
                f = d["tf"].get(t)
                if not f:
                    continue
                idf = math.log(1 + (N - self.df[t] + 0.5) / (self.df[t] + 0.5))
                s += idf * f * 2.2 / (f + 1.2 * (0.25 + 0.75 * d["len"] / self.avg))
                if t in d["head"]:          # the passage's heading names the topic: strong signal
                    s += idf * 1.5
            if s > 0:
                scored.append((s, d))
        scored.sort(key=lambda x: -x[0])
        out, used = [], 0
        for s, d in scored[:k]:
            txt = d["text"]
            if used + len(txt) > max_chars:
                txt = txt[: max(0, max_chars - used)]
            if not txt:
                break
            used += len(txt)
            out.append({"file": d["file"], "heading": d["heading"], "text": txt, "score": round(s, 2)})
        return out


_INDEX = None
_LOCK = threading.Lock()


def index() -> Index:
    global _INDEX
    with _LOCK:
        if _INDEX is None:
            _INDEX = Index(config.KNOWLEDGE_DIR)
        _INDEX.build()
        return _INDEX


def search(query: str, k: int = 5) -> dict:
    idx = index()
    hits = idx.search(query, k=k)
    return {"query": query, "results": hits, "files_in_library": len(idx.files),
            "note_ar": None if hits else "ما لقيت شي في مكتبة المراجع يطابق السؤال."}
