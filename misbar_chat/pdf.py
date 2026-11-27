"""Downloadable Arabic PDFs: analytics report, warning-notice draft, monthly report, incident report.

Numbers are re-read from the MISBAR endpoints with the user's permissions at download time (never taken
from the chat text). The optional `summary` is the assistant's short paragraph, printed in its own
labelled box.

Arabic rendering: reportlab has no text shaping, so each line is shaped with arabic_reshaper and
re-ordered with python-bidi AFTER wrapping (wrapping first keeps multi-line paragraphs in order).
Font: Tajawal (OFL, same as the web interface), bundled in misbar_chat/fonts/.
"""
from __future__ import annotations

import io
import os
import re
import unicodedata
from datetime import datetime

import arabic_reshaper
from bidi import get_display          # Rust implementation: supports isolates (LRI/PDI)
from reportlab.lib.colors import HexColor, white
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

from . import config
from .tools import Ctx, ToolError

KINDS = ("report", "notice", "monthly", "incident")

NAVY, TEAL, ORG, RED = HexColor("#0E2A3B"), HexColor("#2A7369"), HexColor("#D9822B"), HexColor("#B23A2F")
GREEN, YELLOW, PURPLE, GREY = HexColor("#2E7D4F"), HexColor("#9a6c00"), HexColor("#6B2F7A"), HexColor("#6b7780")
LINE, MUTE, CREAM, PAPER, TEAL2 = HexColor("#E2DACB"), HexColor("#5d6b74"), HexColor("#F3EFE6"), HexColor("#FFFDF9"), HexColor("#6FC1B3")
STATUS_COL = {"green": GREEN, "yellow": YELLOW, "red": RED, "purple": PURPLE, "inconclusive": GREY, "maintenance": GREY}
LV = {"green": "أخضر", "yellow": "أصفر · إنذار مبكر", "red": "أحمر · بلاغ", "purple": "طوارئ", "inconclusive": "غير حاسم",
      "maintenance": "صيانة", "none": "لا توجد قراءات", None: "—"}
CST = {"open": "مفتوح", "acknowledged": "تم التأكيد", "action": "تم الإجراء", "verifying": "قيد التحقق", "closed": "مغلق"}
YN = {"need_data": "يحتاج بيانات أكثر", "healthy": "سليم: ما فيه اختراق", "early_breakthrough": "بدأ الاختراق",
      "breakthrough": "وصل حد التبديل (10%)", "fitted": "منحنى الاختراق واضح"}
SRC_AR = {"device_simulated": "قراءات الجهاز التجريبي MSB-001 (محاكاة، بقواعد حقيقية)", "epa_real": "بيانات EPA الحقيقية",
          "model_epa_2024": "نموذج مدرّب على بيانات EPA 2024", "knowledge": "مكتبة المراجع"}

W, H = A4
M = 40                       # margin
_FONTS = False
_CMAP = set()
_REPL = {"≥": "لا يقل عن", "≤": "لا يزيد عن", "×": "x", "≈": "~", "→": "->", "←": "<-", "✓": "", "✔": "", "•": "·", "‏": "", "‎": "",
         "‫": "", "‬": "", "…": "...", "−": "-"}
_ARABIC = re.compile(r"[؀-ۿﭐ-﷿ﹰ-﻿]")


def _fonts():
    global _FONTS, _CMAP
    if _FONTS:
        return
    reg = TTFont("Tajawal", os.path.join(config.FONTS_DIR, "Tajawal-Regular.ttf"))
    pdfmetrics.registerFont(reg)
    pdfmetrics.registerFont(TTFont("Tajawal-Bold", os.path.join(config.FONTS_DIR, "Tajawal-Bold.ttf")))
    _CMAP = set(reg.face.charToGlyph.keys())
    _FONTS = True


def _fix_glyphs(s: str) -> str:
    out = []
    for ch in s:
        if ord(ch) < 128 or ord(ch) in _CMAP:
            out.append(ch)
            continue
        if ch in _REPL:
            out.append(_REPL[ch])
            continue
        dec = unicodedata.decomposition(ch)        # isolated/final presentation forms -> base letter
        if dec.startswith("<"):
            base = "".join(chr(int(x, 16)) for x in dec.split()[1:])
            if all(ord(b) in _CMAP for b in base):
                out.append(base)
                continue
        nf = unicodedata.normalize("NFKC", ch)
        out.append(nf if nf and all(ord(b) in _CMAP or ord(b) < 128 for b in nf) else "?")
    return "".join(out)


def is_rtl(s: str) -> bool:
    return bool(_ARABIC.search(s or ""))


# Latin/number runs ("2026-01-23 15:00", "R² = 0.91", "63.8 mg/m³") are isolated so they keep LTR order inside RTL lines
_LTR_RUN = re.compile(r"(?:[-−](?=\d))?[A-Za-z0-9](?:[A-Za-z0-9.,:/%²³+\-–_=·]|\s(?=[A-Za-z0-9=]))*")
_ISO = re.compile("[⁦-⁩]")


def shape(s: str) -> str:
    """logical Arabic/mixed text -> visual string for reportlab."""
    s = "".join(_REPL.get(c, c) for c in str(s))
    if not is_rtl(s):
        return _fix_glyphs(s)
    s = _LTR_RUN.sub(lambda m: "⁦" + m.group(0) + "⁩", s)
    v = get_display(arabic_reshaper.reshape(s), base_dir="R")
    # this bidi build does not mirror brackets; every bracket here sits in RTL context (LTR runs never contain one)
    return _fix_glyphs(_ISO.sub("", v)).translate(_MIRROR)


_MIRROR = str.maketrans("()[]{}<>«»‹›", ")(][}{><»«›‹")


def num(x, d=0):
    if x is None or (isinstance(x, float) and x != x):
        return "—"
    return f"{x:,.{d}f}"


def pct(x, d=0):
    return "—" if x is None else f"{num(x * 100, d)}%"


def dt(s):
    return str(s).replace("T", " ")[:16] if s else "—"


# ------------------------------------------------------------------ layout engine
class Doc:
    def __init__(self, title: str, subtitle: str = "", footer_note: str = "", watermark: str | None = None):
        _fonts()
        self.buf = io.BytesIO()
        self.c = canvas.Canvas(self.buf, pagesize=A4)
        self.c.setTitle(title)
        self.c.setAuthor("مِسبار MISBAR")
        self.c.setSubject(subtitle)
        self.title, self.subtitle, self.footer_note = title, subtitle, footer_note
        self.page = 0
        self.watermark = watermark
        self._new_page()

    # -------- primitives
    def text(self, s, x, y, size=10, bold=False, color=NAVY, align="right"):
        c = self.c
        c.setFont("Tajawal-Bold" if bold else "Tajawal", size)
        c.setFillColor(color)
        v = shape(s)
        if align == "right":
            c.drawRightString(x, y, v)
        elif align == "center":
            c.drawCentredString(x, y, v)
        else:
            c.drawString(x, y, v)

    def width(self, s, size=10, bold=False):
        return pdfmetrics.stringWidth(shape(s), "Tajawal-Bold" if bold else "Tajawal", size)

    def wrap(self, s, maxw, size=10, bold=False) -> list[str]:
        lines = []
        for para in str(s).split("\n"):
            words, cur = para.split(), ""
            for w in words:
                cand = (cur + " " + w).strip()
                if cur and self.width(cand, size, bold) > maxw:
                    lines.append(cur)
                    cur = w
                else:
                    cur = cand
            lines.append(cur)
        return lines

    # -------- page furniture
    def _logo(self, x, y, r=13):
        c = self.c
        import math
        pts = [(x + r * math.cos(math.radians(a)), y + r * math.sin(math.radians(a))) for a in range(90, 450, 60)]
        p = c.beginPath()
        p.moveTo(*pts[0])
        for q in pts[1:]:
            p.lineTo(*q)
        p.close()
        c.setFillColor(NAVY)
        c.drawPath(p, fill=1, stroke=0)
        c.setStrokeColor(TEAL2)
        c.setLineWidth(2.2)
        c.circle(x, y, r * 0.42, fill=0, stroke=1)
        c.setFillColor(ORG)
        c.circle(x, y, r * 0.15, fill=1, stroke=0)

    def _new_page(self):
        if self.page:
            self._footer()
            self.c.showPage()
        self.page += 1
        c = self.c
        c.setFillColor(PAPER)
        c.rect(0, 0, W, H, fill=1, stroke=0)
        if self.watermark:
            c.saveState()
            c.setFillColor(HexColor("#B23A2F"))
            c.setFillAlpha(0.07)
            c.translate(W / 2, H / 2)
            c.rotate(35)
            c.setFont("Tajawal-Bold", 110)
            c.drawCentredString(0, -30, shape(self.watermark))
            c.restoreState()
        # header band
        c.setFillColor(NAVY)
        c.rect(0, H - 62, W, 62, fill=1, stroke=0)
        self._logo(W - M - 14, H - 31)
        self.text("مِسبار", W - M - 36, H - 30, 16, True, white)
        self.text("نظام التحقق من أجهزة معالجة الهواء", W - M - 36, H - 46, 8.5, False, HexColor("#cfd8dc"))
        self.text(self.title, M, H - 30, 12, True, ORG, align="left" if not is_rtl(self.title) else "left")
        if self.subtitle:
            self.text(self.subtitle, M, H - 46, 8.5, False, HexColor("#cfd8dc"), align="left")
        self.y = H - 62 - 26

    def _footer(self):
        c = self.c
        c.setStrokeColor(LINE)
        c.setLineWidth(0.8)
        c.line(M, 36, W - M, 36)
        self.text(f"صفحة {self.page}", M, 22, 8, False, MUTE, align="left")
        note = self.footer_note or "مُعد آليًا من منصة مِسبار"
        self.text(note, W - M, 22, 8, False, MUTE)

    def ensure(self, h):
        if self.y - h < 52:
            self._new_page()

    def space(self, h=8):
        self.y -= h

    # -------- blocks
    def h1(self, s):
        self.ensure(34)
        self.text(s, W - M, self.y - 14, 17, True)
        self.y -= 26

    def h2(self, s, color=NAVY):
        self.ensure(90)           # never leave a heading alone at the bottom of a page
        self.y -= 6
        self.text(s, W - M, self.y - 12, 13, True, color)
        self.c.setStrokeColor(ORG)
        self.c.setLineWidth(1.6)
        self.c.line(W - M - min(self.width(s, 13, True), W - 2 * M), self.y - 17, W - M, self.y - 17)
        self.y -= 26

    def h3(self, s):
        self.ensure(75)
        self.text(s, W - M, self.y - 11, 11, True, TEAL)
        self.y -= 18

    def para(self, s, size=10, color=NAVY, bold=False, indent=0, lead=None):
        if s is None or str(s).strip() == "":
            return
        lead = lead or size * 1.55
        rtl = is_rtl(str(s))
        for ln in self.wrap(s, W - 2 * M - indent, size, bold):
            self.ensure(lead)
            if rtl:
                self.text(ln, W - M - indent, self.y - size, size, bold, color)
            else:
                self.text(ln, M, self.y - size, size, bold, color, align="left")
            self.y -= lead

    def bullets(self, items, size=10, color=NAVY, marker="•"):
        for it in items or []:
            if not it:
                continue
            lines = self.wrap(str(it), W - 2 * M - 14, size)
            for i, ln in enumerate(lines):
                self.ensure(size * 1.55)
                if i == 0:
                    self.c.setFillColor(ORG)
                    self.c.circle(W - M - 4, self.y - size + 3, 1.8, fill=1, stroke=0)
                self.text(ln, W - M - 14, self.y - size, size, False, color)
                self.y -= size * 1.55
        self.y -= 2

    def box(self, title, body, border=ORG, fill=HexColor("#fff7ee"), size=10):
        lines = self.wrap(body, W - 2 * M - 24, size)
        h = 24 + len(lines) * size * 1.55 + 8
        self.ensure(h + 6)
        c = self.c
        c.setFillColor(fill)
        c.setStrokeColor(border)
        c.setLineWidth(1.2)
        c.roundRect(M, self.y - h, W - 2 * M, h, 6, fill=1, stroke=1)
        self.text(title, W - M - 12, self.y - 16, 10.5, True, border)
        yy = self.y - 16 - size * 1.7
        for ln in lines:
            self.text(ln, W - M - 12, yy, size)
            yy -= size * 1.55
        self.y -= h + 10

    def banner(self, s, color=RED):
        lines = self.wrap(s, W - 2 * M - 24, 10.5, True)
        h = 12 + len(lines) * 16
        self.ensure(h + 8)
        self.c.setFillColor(color)
        self.c.roundRect(M, self.y - h, W - 2 * M, h, 6, fill=1, stroke=0)
        yy = self.y - 20
        for ln in lines:
            self.text(ln, W / 2, yy, 10.5, True, white, align="center")
            yy -= 16
        self.y -= h + 12

    def kpis(self, items):
        """items: [(value, label, color|None)] drawn right-to-left, up to 4 per row."""
        per = 4
        gap = 8
        bw = (W - 2 * M - gap * (per - 1)) / per
        for r in range(0, len(items), per):
            row = items[r:r + per]
            bh = 52
            self.ensure(bh + 8)
            for i, (v, label, col) in enumerate(row):
                x = W - M - (i + 1) * bw - i * gap
                self.c.setFillColor(white)
                self.c.setStrokeColor(LINE)
                self.c.roundRect(x, self.y - bh, bw, bh, 6, fill=1, stroke=1)
                self.text(v, x + bw - 10, self.y - 22, 15, True, col or NAVY)
                lab = self.wrap(label, bw - 16, 8)[:2]
                for j, ln in enumerate(lab):
                    self.text(ln, x + bw - 10, self.y - 35 - j * 10, 8, False, MUTE)
            self.y -= bh + 8

    def table(self, headers, rows, widths=None, size=9, status_col=None):
        """RTL table: headers[0] is the RIGHT-most column. widths: fractions."""
        n = len(headers)
        widths = widths or [1 / n] * n
        tw = W - 2 * M
        cw = [f * tw for f in widths]
        xs, x = [], W - M
        for w_ in cw:
            xs.append(x)
            x -= w_

        def row_h(cells, bold=False):
            return max(len(self.wrap(str(cv), cw[i] - 10, size, bold)) for i, cv in enumerate(cells)) * size * 1.45 + 8

        def draw(cells, bold=False, fill=None):
            rh = row_h(cells, bold)
            self.ensure(rh)
            if fill:
                self.c.setFillColor(fill)
                self.c.rect(M, self.y - rh, tw, rh, fill=1, stroke=0)
            for i, cv in enumerate(cells):
                lines = self.wrap(str(cv), cw[i] - 10, size, bold)
                col = NAVY
                if status_col is not None and i == status_col and not bold:
                    col = STATUS_COL.get(_status_key(cv), NAVY)
                for j, ln in enumerate(lines):
                    yy = self.y - 6 - size - j * size * 1.45
                    if is_rtl(ln):
                        self.text(ln, xs[i] - 5, yy, size, bold, col)
                    else:
                        self.text(ln, xs[i] - 5, yy, size, bold, col)
            self.c.setStrokeColor(LINE)
            self.c.setLineWidth(0.6)
            self.c.line(M, self.y - rh, W - M, self.y - rh)
            self.y -= rh

        draw(headers, True, CREAM)
        for k, r in enumerate(rows):
            if self.y - row_h(r) < 52:
                self._new_page()
                draw(headers, True, CREAM)
            draw(r, fill=HexColor("#fbf8f2") if k % 2 else None)
        self.y -= 8

    def chart(self, hourly, height=150, keys=(("b0", TEAL, "بنزين قبل الجهاز (P0)"), ("b1", ORG, "بنزين بعد الجهاز (P1)")),
              threshold=None, unit="ppb"):
        pts = [h for h in hourly or [] if any(h.get(k) is not None for k, _, _ in keys)]
        if len(pts) < 2:
            return
        self.ensure(height + 40)
        c = self.c
        x0, x1 = M + 34, W - M
        y0, y1 = self.y - height, self.y - 14
        vals = [h.get(k) for h in pts for k, _, _ in keys if h.get(k) is not None]
        ymax = max(vals + ([threshold * 1.3] if threshold else [])) * 1.1 or 1
        n = len(pts)
        X = lambda i: x0 + i / (n - 1) * (x1 - x0)
        Y = lambda v: y0 + v / ymax * (y1 - y0)
        c.setFillColor(white)
        c.setStrokeColor(LINE)
        c.rect(x0, y0, x1 - x0, y1 - y0, fill=1, stroke=1)
        band = (x1 - x0) / (n - 1)
        for i, h in enumerate(pts):
            col = {"yellow": "#d9a400", "red": "#B23A2F", "purple": "#6B2F7A"}.get(h.get("status"))
            if col:
                bx0, bx1 = max(x0, X(i) - band / 2), min(x1, X(i) + band / 2 + 0.5)
                c.setFillColor(HexColor(col))
                c.setFillAlpha(0.14)
                c.rect(bx0, y0, bx1 - bx0, y1 - y0, fill=1, stroke=0)
                c.setFillAlpha(1)
        c.setFont("Tajawal", 7.5)
        for f in (0, 0.25, 0.5, 0.75, 1):
            v = ymax * f
            c.setStrokeColor(LINE)
            c.line(x0, Y(v), x1, Y(v))
            c.setFillColor(MUTE)
            c.drawRightString(x0 - 4, Y(v) - 2.5, f"{v:.1f}" if ymax < 10 else f"{v:.0f}")
        step = max(1, n // 6)
        for i in range(0, n, step):
            t = str(pts[i].get("t", ""))[5:16].replace("T", " ")
            c.drawCentredString(X(i), y0 - 10, t)
        if threshold:
            c.setStrokeColor(RED)
            c.setDash(4, 3)
            c.line(x0, Y(threshold), x1, Y(threshold))
            c.setDash()
        for k, col, _ in keys:
            c.setStrokeColor(col)
            c.setLineWidth(1.6)
            p, pen = c.beginPath(), False
            for i, h in enumerate(pts):
                v = h.get(k)
                if v is None:
                    pen = False
                    continue
                (p.lineTo if pen else p.moveTo)(X(i), Y(v))
                pen = True
            c.drawPath(p, fill=0, stroke=1)
        c.setLineWidth(1)
        # legend (right to left)
        lx = W - M
        ly = self.y - 6
        for _, col, label in keys:
            c.setFillColor(col)
            c.rect(lx - 10, ly - 2, 10, 4, fill=1, stroke=0)
            self.text(label, lx - 14, ly - 3, 8, False, MUTE)
            lx -= self.width(label, 8) + 30
        if any(h.get("status") in ("yellow", "red", "purple") for h in pts):
            c.setFillColor(HexColor("#d9a400"))
            c.rect(lx - 10, ly - 3, 10, 6, fill=1, stroke=0)
            self.text("ساعات الأصفر / الأحمر", lx - 14, ly - 3, 8, False, MUTE)
        self.y = y0 - 22
        self.text(f"المحور العمودي: {unit} عند الحساس (متوسط كل ساعة).", W - M, self.y + 4, 7.5, False, MUTE)
        self.y -= 8

    def signature(self, labels):
        self.ensure(70)
        self.y -= 10
        bw = (W - 2 * M - 20) / len(labels)
        for i, lab in enumerate(labels):
            xr = W - M - i * (bw + 20)
            self.text(lab, xr, self.y - 10, 9.5, True)
            self.c.setStrokeColor(MUTE)
            self.c.setDash(2, 2)
            for j, f in enumerate(("الاسم:", "التوقيع:", "التاريخ:")):
                yy = self.y - 30 - j * 18
                self.text(f, xr, yy, 9, False, MUTE)
                self.c.line(xr - bw + 10, yy - 2, xr - 50, yy - 2)
            self.c.setDash()
        self.y -= 92

    def sources(self, srcs, extra=None):
        items = [SRC_AR.get(s, s) for s in (srcs or [])]
        if extra:
            items.append(extra)
        if items:
            self.ensure(30)
            self.y -= 4
            self.text("مصدر الأرقام: " + " · ".join(items), W - M, self.y - 9, 8.5, False, MUTE)
            self.y -= 16

    def summary(self, s):
        if s and s.strip():
            clean = re.sub(r"[*_`#>]+", "", s).strip()
            # drop chat-only lines ("download from the button below", "see the card") that make no sense on paper
            keep = [ln for ln in clean.splitlines()
                    if not re.search(r"(PDF|الزر|زر |البطاقة|بطاقة|تحت ردي|أدناه|تحميل)", ln)]
            clean = "\n".join(keep).strip()
            if not clean:
                return
            self.box("ملخص المساعد الذكي (صياغة آلية من أرقام هذا التقرير)", clean, border=TEAL, fill=HexColor("#eef7f5"))

    def done(self) -> bytes:
        self._footer()
        self.c.save()
        return self.buf.getvalue()


def _status_key(label: str):
    for k, v in LV.items():
        if v == label:
            return k
    return None


def _stamp(ctx: Ctx) -> str:
    try:
        from misbar_ai import api as ai
        demo = dt(ai._now())
    except Exception:
        demo = "—"
    return f"ساعة العرض {demo} · أُنشئ {datetime.now().strftime('%Y-%m-%d %H:%M')} · بواسطة {ctx.user.get('name')}"


def _slug(s):
    return re.sub(r"[^A-Za-z0-9-]+", "_", str(s or "")).strip("_") or "x"


# ------------------------------------------------------------------ builders
_RANK = ["green", "maintenance", "inconclusive", "yellow", "red", "purple"]


def _overview_row(f: dict) -> list:
    fac, ss = f["facility"], f["sensors"]
    if not ss:
        return [f"{fac['name']} ({fac.get('code') or '—'})", "بدون جهاز", "—", "—", num(len(f.get("open_cases") or []))]
    st = [s.get("status_now") for s in ss if s.get("status_now") in _RANK]
    worst = max(st, key=_RANK.index) if st else "none"
    rem = [s["removal_benzene_mean"] for s in ss if s.get("removal_benzene_mean") is not None]
    red = sum((s.get("hours_by_status") or {}).get(k, 0) for s in ss for k in ("red", "purple"))
    return [f"{fac['name']} ({fac.get('code') or '—'})", LV.get(worst, "لا توجد قراءات"),
            pct(min(rem), 1) if rem else "—", num(red), num(len(f.get("open_cases") or []))]


def build_report(ctx: Ctx, args: dict, summary: str):
    days = max(1, min(int(args.get("days") or 7), 30))
    fid = args.get("facility")
    rep = ctx.get("/api/ai/report", facility=fid, days=days)
    facs = rep["facilities"]
    if not facs:
        raise ToolError("ما فيه منشآت مفعلة في التقرير")
    name = facs[0]["facility"]["name"] if len(facs) == 1 else f"كل المنشآت المفعلة ({len(facs)})"
    d = Doc(f"تقرير تحليلي — آخر {days} أيام", name, _stamp(ctx))
    d.h1(f"التقرير التحليلي: {name}")
    d.para(f"الفترة: آخر {days} أيام حتى ساعة العرض. القيم بالأجزاء في المليار (ppb) عند الحساس بعد التخفيف، والنسب من قراءات كل ساعة.", 9.5, MUTE)
    d.summary(summary)
    if len(facs) > 1:
        d.h2("ملخص المنشآت")
        d.table(["المنشأة", "الحالة الحين", "متوسط إزالة البنزين", "ساعات أحمر / طوارئ", "البلاغات المفتوحة"],
                [_overview_row(f) for f in facs], [0.34, 0.2, 0.16, 0.15, 0.15], status_col=1)
        d.para("التفاصيل لكل منشأة في الصفحات التالية.", 9, MUTE)
    for i, f in enumerate(facs):
        fac = f["facility"]
        if len(facs) > 1 and i:
            d.ensure(10 ** 6)          # each facility starts on its own page
        d.h2(f"{fac['name']} ({fac.get('code') or '—'})")
        d.para(f"{fac.get('city') or ''} · {fac.get('ftype') or ''} · الجهة الرقابية: {fac.get('regulator') or '—'}", 9, MUTE)
        if not f["sensors"]:
            d.para("ما فيه جهاز مِسبار مركّب في هذي المنشأة بعد، فما فيه قراءات للفترة.", 9.5)
        permit = None
        try:
            snap = ctx.get("/api/ai/facility_snapshot", facility=fac["id"])
            permit = (snap["sensors"] or [{}])[0].get("permit_voc_mg_m3")
        except ToolError:
            pass
        for s in f["sensors"]:
            hb = s.get("hours_by_status") or {}
            tot = s.get("hours_total") or 0
            d.h3(f"الجهاز {s['sensor']}")
            d.kpis([
                (LV.get(s.get("status_now"), "—"), "الحالة الحين", STATUS_COL.get(s.get("status_now"))),
                (pct(s.get("removal_benzene_mean"), 1), "متوسط إزالة البنزين", None),
                (pct(s.get("removal_benzene_min"), 1), "أقل إزالة للبنزين في ساعة", None),
                (f"{num(s.get('stack_voc_max_mg_m3'), 1)}", f"أعلى VOC في المدخنة mg/m³ (حد التصريح {num(permit)})" if permit else "أعلى VOC في المدخنة mg/m³", None),
                (num(hb.get("green", 0)), f"ساعات أخضر من {num(tot)}", GREEN),
                (num(hb.get("yellow", 0)), "ساعات أصفر (إنذار مبكر)", YELLOW),
                (num(hb.get("red", 0) + hb.get("purple", 0)), "ساعات أحمر / طوارئ", RED),
                (num(hb.get("inconclusive", 0) + hb.get("maintenance", 0)), "ساعات غير حاسم / صيانة", GREY),
            ])
            if s.get("reason_ar") and s.get("status_now") != "green":
                d.para("السبب: " + s["reason_ar"], 9.5)
            d.chart(s.get("chart_hourly"))
            yn = s.get("yn") or {}
            if yn:
                line = f"اختراق الكربون: البنزين الخارج {pct(yn.get('ratio_now'), 1)} من الداخل · {YN.get(yn.get('status'), '—')}"
                if yn.get("hours_left") is not None:
                    r2 = (yn.get("fit") or {}).get("r2")
                    left = "أقل من ساعة" if yn["hours_left"] < 1 else f"{num(yn['hours_left'])} ساعة"
                    line += f" · Yoon–Nelson: باقي تقريبًا {left} لين 10%" + (f"، R² = {num(r2, 2)}" if r2 else "")
                d.para(line, 9.5)
            an = s.get("anomalies_now") or []
            if an:
                d.h3("الحالات غير الطبيعية (آخر 24 ساعة)")
                d.bullets([f"{a.get('type_ar')}: {a.get('explain_ar')}" for a in an[-4:]], 9)
        if f.get("open_cases"):
            d.h3("البلاغات المفتوحة")
            d.table(["البلاغ", "المستوى", "الحالة", "فُتح", "الوصف"],
                    [[c["code"], LV.get(c["level"], c["level"]), CST.get(c["status"], c["status"]), dt(c["opened_ts"]), c.get("summary") or ""]
                     for c in f["open_cases"]], [0.12, 0.16, 0.13, 0.17, 0.42], status_col=1)
        if f.get("cases_recent"):
            d.h3("آخر البلاغات")
            d.table(["البلاغ", "المستوى", "الحالة", "فُتح", "أُغلق"],
                    [[c["code"], LV.get(c["level"], c["level"]), CST.get(c["status"], c["status"]), dt(c["opened_ts"]), dt(c["closed_ts"])]
                     for c in f["cases_recent"]], [0.16, 0.2, 0.18, 0.23, 0.23], status_col=1)
        elif not f.get("open_cases"):
            d.para("ما فيه بلاغات خلال السجل الحالي.", 9.5, MUTE)
    d.sources(rep.get("sources"))
    d.para("ملاحظة: قراءات الجهاز في هذا النموذج الأولي محاكاة، وقواعد الحكم مبنية على ثوابت حساس KAUST وحدود RCER. التقرير يُرسل للمنشأة وETMA.", 8.5, MUTE)
    code = facs[0]["facility"].get("code") if len(facs) == 1 else "all"
    return d.done(), f"misbar_report_{_slug(code)}_{days}d.pdf"


def build_notice(ctx: Ctx, args: dict, summary: str):
    fid = args.get("facility")
    n = ctx.get("/api/ai/notice_draft", facility=fid)
    if not n.get("needed"):
        raise ToolError(n.get("note_ar") or "ما فيه مخالفة أو إنذار حاليًا يستدعي إشعار.")
    fac = n["facility"]
    d = Doc("مسودة إشعار تحذيري", fac["name"], _stamp(ctx), watermark="مسودة")
    d.banner("مسودة — تحتاج مراجعة واعتماد ETMA قبل الإرسال. مِسبار ليس جهة رقابية، والإشعار لا يُرسل من المنصة.")
    d.h1("إشعار تحذيري (مسودة)")
    d.table(["البند", "التفاصيل"], [
        ["إلى", f"{fac['name']} ({fac.get('code') or '—'})"],
        ["المدينة / النشاط", f"{fac.get('city') or '—'} · {fac.get('ftype') or '—'}"],
        ["الجهة الرقابية المختصة", fac.get("regulator") or "—"],
        ["الجهاز", n.get("sensor") or "—"],
        ["درجة الإشعار", n.get("severity_ar") or "—"],
        ["التاريخ (ساعة العرض)", _stamp(ctx).split(" · ")[0].replace("ساعة العرض ", "")],
    ], [0.3, 0.7])
    d.h2("الملاحظة / المخالفة")
    d.para(n.get("violation_ar") or "—")
    d.h2("الأدلة (من قراءات مِسبار)")
    d.bullets(n.get("evidence"))
    d.h2("الإجراءات المطلوبة")
    d.table(["#", "الإجراء", "السبب"],
            [[str(i + 1), a["text_ar"], a.get("because") or ""] for i, a in enumerate(n.get("required_actions") or [])],
            [0.06, 0.6, 0.34])
    d.h2("المهل")
    d.bullets(n.get("deadlines_ar"))
    if n.get("open_cases"):
        d.h2("البلاغات المفتوحة")
        d.table(["البلاغ", "المستوى", "الحالة", "فُتح"],
                [[c["code"], LV.get(c["level"], c["level"]), CST.get(c["status"], c["status"]), dt(c["opened_ts"])] for c in n["open_cases"]],
                [0.2, 0.3, 0.2, 0.3], status_col=1)
    d.box("ملاحظة التفتيش", n.get("inspection_note_ar") or "", border=NAVY, fill=CREAM)
    d.summary(summary)
    d.h2("الاعتماد")
    d.signature(["مراجعة واعتماد ETMA", "استلام المنشأة"])
    d.sources(n.get("sources"))
    return d.done(), f"misbar_notice_draft_{_slug(fac.get('code'))}.pdf"


def build_monthly(ctx: Ctx, args: dict, summary: str):
    fid = args.get("facility") or ctx.facility(args)
    r = ctx.get("/api/reports/monthly", facility=fid, month=args.get("month") or "")
    f = r.get("facility")
    if not f:
        raise ToolError("المنشأة غير موجودة")
    d = Doc(f"التقرير الشهري — {r['month']}", f["name"], _stamp(ctx))
    d.h1(f"التقرير الشهري — {r['month']}")
    d.para(f"{f['name']} ({f.get('code') or '—'}) · {f.get('regulator') or '—'}", 10, MUTE)
    d.summary(summary)
    for s in r["sensors"]:
        a = s.get("agg") or {}
        n = a.get("n") or 0
        share = lambda k: pct((a.get(k) or 0) / n, 1) if n else "—"
        d.h2(f"الجهاز {s['code']}")
        d.kpis([(num(n), "دورة قياس", None), (share("g"), "أخضر", GREEN), (share("r"), "أحمر/طوارئ", RED),
                (pct(1 - a["b1"] / a["b0"], 1) if a.get("b0") else "—", "متوسط إزالة البنزين", None)])
        d.table(["المؤشر", "القيمة"], [
            ["متوسط البنزين (ppb)", f"قبل {num(a.get('b0'), 1)} · بعد {num(a.get('b1'), 1)}"],
            ["متوسط التولوين (ppb)", f"قبل {num(a.get('t0'), 1)} · بعد {num(a.get('t1'), 1)}"],
            ["دورات الحالات الأخرى", f"أصفر {num(a.get('y'))} · غير حاسم {num(a.get('i'))} · صيانة {num(a.get('m'))}"],
            ["ساعات roll-up (أحمر)", num((a.get("r") or 0) / 12, 1)],
            ["نسبة التخفيف", f"1:{num(s.get('dilution'))}"],
        ], [0.4, 0.6])
        d.h3("البلاغات")
        if s.get("cases"):
            d.table(["البلاغ", "المستوى", "الحالة", "فُتح", "أُغلق"],
                    [[c["code"], LV.get(c["level"], c["level"]), CST.get(c["status"], c["status"]), dt(c["opened_ts"]), dt(c["closed_ts"])]
                     for c in s["cases"]], [0.16, 0.2, 0.18, 0.23, 0.23], status_col=1)
        else:
            d.para("ما فيه.", 9.5, MUTE)
        d.h3("تبديلات الكربون")
        if s.get("maintenance"):
            d.table(["البداية", "النهاية", "الكمية"],
                    [[dt(m["start_ts"]), dt(m["end_ts"]), f"{num(m.get('carbon_lb'))} رطل"] for m in s["maintenance"]], [0.38, 0.38, 0.24])
        else:
            d.para("ما فيه.", 9.5, MUTE)
    d.sources(["device_simulated"])
    d.para("بيانات محاكاة. التقرير يُرسل للمنشأة وETMA، وETMA تضمّنه في تقريرها الدوري للجهة الرقابية.", 8.5, MUTE)
    return d.done(), f"misbar_monthly_{_slug(f.get('code'))}_{r['month']}.pdf"


def build_incident(ctx: Ctx, args: dict, summary: str):
    cid = args.get("case")
    if not cid:
        raise ToolError("حدد البلاغ")
    c = ctx.get(f"/api/reports/incident/{int(cid)}")
    d = Doc("تقرير حادثة انبعاثات", c["code"], _stamp(ctx))
    d.h1(f"تقرير حادثة انبعاثات — {c['code']}")
    d.para("مُعد آليًا من مِسبار لتقديمه للجهة الرقابية. البيانات من حساس قياس مقارن قبل جهاز المعالجة وبعده.", 9.5, MUTE)
    peak = c.get("peak_dB") or 0
    d.table(["البند", "التفاصيل"], [
        ["المنشأة", f"{c['fname']} ({c.get('fcode') or '—'})"],
        ["السجل التجاري", c.get("cr_number") or "—"],
        ["الترخيص البيئي", c.get("env_license") or "—"],
        ["الموقع", f"{c.get('city') or ''} · {c.get('address') or ''}"],
        ["الجهة الرقابية", c.get("regulator") or "—"],
        ["الجهاز", f"{c['scode']} · نسبة التخفيف 1:{num(c.get('dilution'))}"],
        ["المستوى", LV.get(c["level"], c["level"])],
        ["بداية الحادثة", dt(c["opened_ts"])],
        ["الحالة", CST.get(c["status"], c["status"]) + (f" · أُغلق {dt(c['closed_ts'])}" if c.get("closed_ts") else "")],
        ["الوصف", c.get("summary") or "—"],
        ["أعلى فرق بنزين", f"{num(peak, 1)} ppb عند الحساس ≈ {num(peak * (c.get('dilution') or 0) / 1000, 1)} ppm في المدخنة"],
    ], [0.28, 0.72])
    d.summary(summary)
    win = c.get("window") or []
    if win:
        d.h2("القراءات (أول 6 ساعات)")
        hourly = []
        for i in range(0, len(win), 12):
            ch = win[i:i + 12]
            ok = [w for w in ch if w.get("b0") is not None] or ch
            hourly.append({"t": ch[0]["ts"], "b0": sum(w["b0"] or 0 for w in ok) / len(ok), "b1": sum(w["b1"] or 0 for w in ok) / len(ok),
                           "status": ch[-1].get("status")})
        d.chart(hourly, 130)
        d.table(["الوقت", "بنزين قبل", "بنزين بعد", "تولوين قبل", "تولوين بعد", "الحالة"],
                [[dt(w["ts"]), num(w.get("b0"), 1), num(w.get("b1"), 1), num(w.get("t0"), 1), num(w.get("t1"), 1), LV.get(w.get("status"), w.get("status"))]
                 for w in win], [0.22, 0.13, 0.13, 0.14, 0.14, 0.24], size=8, status_col=5)
    d.h2("الإجراءات")
    d.bullets([f"{dt(e['ts'])} — {e['event']} ({e.get('actor') or ''}) {e.get('note') or ''}" for e in c.get("events") or []], 9.5)
    d.sources(["device_simulated"])
    d.para("القيم بالأجزاء في المليار عند الحساس بعد التخفيف. الأرقام الحالية من بيانات محاكاة.", 8.5, MUTE)
    return d.done(), f"misbar_incident_{_slug(c['code'])}.pdf"


def build(ctx: Ctx, kind: str, args: dict, summary: str = ""):
    fn = {"report": build_report, "notice": build_notice, "monthly": build_monthly, "incident": build_incident}[kind]
    if kind == "notice" and ctx.user["role"] not in ("etma", "admin"):
        raise ToolError("مسودة الإشعار التحذيري خاصة بـ ETMA ومدير النظام.")
    return fn(ctx, args, summary)
