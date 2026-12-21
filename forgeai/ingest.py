"""Document loading, chunking and retrieval (embeddings with BM25 fallback)."""
from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from . import llm

SUPPORTED = {".pdf", ".txt", ".md", ".csv"}


@dataclass
class Chunk:
    id: str
    source: str
    text: str


def load_documents(folder: str | Path) -> dict[str, str]:
    """Return {filename: text}. CSV rows are rendered as 'col: val' lines."""
    folder = Path(folder)
    docs: dict[str, str] = {}
    for p in sorted(folder.rglob("*")):
        if not p.is_file() or p.suffix.lower() not in SUPPORTED:
            continue
        name = str(p.relative_to(folder)).replace("\\", "/")
        ext = p.suffix.lower()
        if ext == ".pdf":
            from pypdf import PdfReader
            text = "\n".join((pg.extract_text() or "") for pg in PdfReader(str(p)).pages)
        elif ext == ".csv":
            with open(p, newline="", encoding="utf-8-sig") as f:
                rows = list(csv.DictReader(f))
            text = "\n".join("; ".join(f"{k}: {v}" for k, v in r.items()) for r in rows)
        else:
            text = p.read_text(encoding="utf-8", errors="ignore")
        if text.strip():
            docs[name] = text
    if not docs:
        raise FileNotFoundError(f"no readable documents in {folder}")
    return docs


HEAD_RE = re.compile(r"^(?:#{1,6}\s+\S|\d{1,2}[.)]\s+[A-Z]|(?:Section|Chapter|Article)\s+\d+)")
MIN_CHUNK = 220
SENT_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9])")


def _sections(text: str) -> list[list[str]]:
    """Split a document into sections at headings ('1. Leave', '## Leave'); one section if it has none."""
    # PDF extraction often glues the next numbered heading onto the previous line ("...plan 8. Salary")
    if len(re.findall(r"(?m)^\d{1,2}[.)]\s+[A-Z]", text)) >= 3:
        text = re.sub(r"(?<=[A-Za-z.)])[ \t]+(?=(?:[1-9]|[12]\d)\.[ \t]+[A-Z])", "\n", text)
    secs: list[list[str]] = [[]]
    for line in (ln.strip() for ln in text.splitlines()):
        if not line:
            continue
        if HEAD_RE.match(line) and secs[-1]:
            secs.append([])
        secs[-1].append(line)
    return [s_ for s_ in secs if s_]


def chunk_text(text: str, size: int, overlap: int) -> list[str]:
    """Heading-aware chunking: a section stays whole when it fits; long ones split on line/sentence
    boundaries (never mid-word), repeating the heading and carrying whole-unit overlap."""
    out: list[str] = []
    for lines in _sections(text):
        head = lines[0][:60] if HEAD_RE.match(lines[0]) else ""
        units = []
        for ln in lines:
            units += SENT_RE.split(ln) if len(ln) > size else [ln]
        cur: list[str] = []
        for u in units:
            if cur and len("\n".join(cur)) + len(u) + 1 > size:
                out.append("\n".join(cur))
                tail: list[str] = []
                while overlap and cur and len("\n".join([cur[-1], *tail])) <= overlap:
                    tail.insert(0, cur.pop())
                cur = ([head] if head and not (tail and tail[0].startswith(head)) else []) + tail
            cur.append(u)
        if cur:
            piece = "\n".join(cur)
            # tiny sections ride along with their neighbour so chunks stay big enough to be useful
            if out and len(out[-1]) < MIN_CHUNK and len(out[-1]) + len(piece) + 1 <= size:
                out[-1] += "\n" + piece
            else:
                out.append(piece)
    return out


def build_chunks(docs: dict[str, str], size: int = 800, overlap: int = 120) -> list[Chunk]:
    out = []
    for name, text in docs.items():
        for i, c in enumerate(chunk_text(text, size, overlap)):
            out.append(Chunk(f"{name}#{i}", name, c))
    return out


def _tok(s: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", s.lower())


STOP = set("""a an the of and or for to in on at by as is are was were be been am do does did can could would should will
what which who whom how why when where i me my we our you your it its this that these those there with from about
please tell hi hey hii hello bro thanks also any some get got have has had if so than then them they""".split())


def _stem(w: str) -> str:
    if len(w) > 4 and w.endswith("ies"):
        return w[:-3] + "y"
    if len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
        return w[:-1]
    return w


def terms(s: str) -> list[str]:
    """Content words, lightly stemmed ('leaves' -> 'leave'): what BM25 should match on."""
    return [_stem(w) for w in _tok(s) if w not in STOP]


class Index:
    """Dense retrieval via Ollama embeddings; BM25 if embeddings are unavailable."""

    def __init__(self, chunks: list[Chunk], use_embeddings: bool | None = None):
        self.chunks = chunks
        self.dense = llm.embeddings_available() if use_embeddings is None else use_embeddings
        if self.dense:
            self.matrix = np.array(llm.embed([c.text[:1500] for c in chunks]), dtype=np.float32)
            self.matrix /= np.linalg.norm(self.matrix, axis=1, keepdims=True) + 1e-9
        from rank_bm25 import BM25Okapi
        self.bm25 = BM25Okapi([terms(c.text) or ["_"] for c in chunks])

    def search(self, query: str, top_k: int = 4) -> list[tuple[Chunk, float]]:
        bm = np.array(self.bm25.get_scores(terms(query)), dtype=np.float32)
        if bm.max() > 0:
            bm = bm / bm.max()
        if self.dense:
            q = np.array(llm.embed([query])[0], dtype=np.float32)
            q /= np.linalg.norm(q) + 1e-9
            dense = self.matrix @ q
            score = 0.7 * dense + 0.3 * bm  # hybrid: dense + lexical
        else:
            if bm.max() <= 0:  # nothing matches: better no context than random context
                return []
            score = bm
        idx = [i for i in np.argsort(-score)[:top_k] if self.dense or score[i] > 0]
        return [(self.chunks[i], float(score[i])) for i in idx]


def keyword_overlap(topic: str, texts: list[str]) -> float:
    """Fraction of a topic's content words present in the given texts (cheap grounding signal)."""
    stop = {"the", "a", "an", "of", "and", "or", "for", "to", "in", "on", "about", "with", "is",
            "are", "what", "how", "policy", "questions", "information", "details"}
    words = {w for w in _tok(topic) if w not in stop and len(w) > 2}
    if not words:
        return 1.0
    hay = set(_tok(" ".join(texts)))
    return sum(1 for w in words if w in hay) / len(words)
