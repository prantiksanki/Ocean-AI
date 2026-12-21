"""Build one PDF with everything about a run: scores, iterations and every report file."""
from __future__ import annotations

import json
import re
from pathlib import Path

from fpdf import FPDF

FONT_DIRS = [Path("C:/Windows/Fonts"), Path("/usr/share/fonts/truetype/dejavu"), Path("/Library/Fonts"), Path("/System/Library/Fonts/Supplemental")]
FONTS = {"body": ("arial.ttf", "DejaVuSans.ttf", "Arial.ttf"), "bold": ("arialbd.ttf", "DejaVuSans-Bold.ttf", "Arial Bold.ttf"),
         "mono": ("consola.ttf", "DejaVuSansMono.ttf", "Courier New.ttf")}


def _find(names: tuple[str, ...]) -> str | None:
    for d in FONT_DIRS:
        for n in names:
            if (d / n).exists():
                return str(d / n)
    return None


class _Pdf(FPDF):
    def __init__(self, title: str):
        super().__init__(format="A4")
        self.doc_title = title
        self.set_auto_page_break(True, 18)
        self.set_margins(18, 18, 18)
        paths = {k: _find(v) for k, v in FONTS.items()}
        self.unicode = all(paths.values())
        if self.unicode:
            self.add_font("body", "", paths["body"])
            self.add_font("body", "B", paths["bold"])
            self.add_font("mono", "", paths["mono"])
        self.body, self.mono = ("body", "mono") if self.unicode else ("Helvetica", "Courier")

    def t(self, s: str) -> str:
        s = str(s).replace("\t", "    ")
        return s if self.unicode else s.encode("latin-1", "replace").decode("latin-1")

    def footer(self):
        self.set_y(-12)
        self.set_font(self.body, "", 8)
        self.set_text_color(140, 140, 146)
        self.cell(0, 6, self.t(f"{self.doc_title}  -  page {self.page_no()}"), align="C")


def _h(pdf: _Pdf, text: str, size: int, gap: int = 3):
    pdf.ln(gap)
    pdf.set_font(pdf.body, "B", size)
    pdf.set_text_color(22, 22, 26)
    pdf.multi_cell(0, size * 0.55, pdf.t(text), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(1)


def _text(pdf: _Pdf, text: str, mono: bool = False, size: float = 10):
    pdf.set_font(pdf.mono if mono else pdf.body, "", size - (1 if mono else 0))
    pdf.set_text_color(50, 50, 56)
    pdf.multi_cell(0, 5, pdf.t(text) or " ", new_x="LMARGIN", new_y="NEXT", wrapmode="CHAR" if mono else "WORD")


def _markdown(pdf: _Pdf, md: str):
    in_code = False
    for raw in md.splitlines():
        line = raw.rstrip()
        if line.strip().startswith("```"):
            in_code = not in_code
            continue
        if in_code or line.lstrip().startswith("|"):
            _text(pdf, line, mono=True)
            continue
        m = re.match(r"^(#{1,6})\s+(.*)", line)
        if m:
            _h(pdf, re.sub(r"[*_`]", "", m.group(2)), {1: 15, 2: 13, 3: 11.5}.get(len(m.group(1)), 10.5), gap=2)
            continue
        line = re.sub(r"\*\*(.*?)\*\*|__(.*?)__", lambda x: x.group(1) or x.group(2), line)
        line = re.sub(r"`([^`]*)`", r"\1", line)
        line = re.sub(r"^\s*[-*]\s+", "  \u2022 " if pdf.unicode else "  - ", line)
        _text(pdf, line)


def build(run: Path, name: str) -> bytes:
    def read(f: str) -> str:
        p = run / f
        return p.read_text(encoding="utf-8", errors="replace") if p.exists() else ""

    pdf = _Pdf(f"ForgeAI report - {name}")
    pdf.add_page()
    pdf.set_font(pdf.body, "B", 24)
    pdf.set_text_color(22, 22, 26)
    pdf.cell(0, 12, pdf.t(name), new_x="LMARGIN", new_y="NEXT")
    pdf.set_font(pdf.body, "", 11)
    pdf.set_text_color(120, 120, 126)
    pdf.cell(0, 7, "ForgeAI - full run report", new_x="LMARGIN", new_y="NEXT")

    try:
        card = json.loads(read("scorecard.json") or "[]")
    except ValueError:
        card = []
    if card:
        best = max(card, key=lambda s: (s["passed"], -s["iteration"]))
        _h(pdf, "Summary", 15)
        _text(pdf, f"Final score: {best['passed']}/{best['total']} ({best['pass_rate']:.0%})   |   "
                   f"Baseline: {card[0]['passed']}/{card[0]['total']}   |   Iterations: {len(card) - 1}", size=11)
        _h(pdf, "Iterations", 13)
        for s in card:
            _text(pdf, f"Iteration {s['iteration']}: {s['passed']}/{s['total']} ({s['pass_rate']:.0%})  {s.get('note', '')}")
        if best.get("by_type"):
            _h(pdf, "By question type", 13)
            for k, v in best["by_type"].items():
                _text(pdf, f"{k.replace('_', ' ').title()}: {v}")
        if best.get("failures_by_category"):
            _h(pdf, "Failures", 13)
            for k, v in best["failures_by_category"].items():
                _text(pdf, f"{k.replace('_', ' ')}: {v}")

    for title, fname, kind in [("Quality report", "report.md", "md"), ("Requirements", "requirements.md", "md"),
                               ("Regression report", "regression.md", "md"), ("Agent definition", "agent_definition.yaml", "code"),
                               ("Change log", "iterations.json", "code")]:
        text = read(fname)
        if text:
            pdf.add_page()
            _h(pdf, title, 18, gap=0)
            _markdown(pdf, text) if kind == "md" else _text(pdf, text, mono=True)
    return bytes(pdf.output())
