"""Generic agent runtime: loads ANY agent definition, retrieves, calls tools, returns contract JSON."""
from __future__ import annotations

import json
import re
from pathlib import Path

from . import generator, ingest, llm, prompts
from .tools import describe_tools, run_tool

MAX_TOOL_STEPS = 3
ANSWER_TOKENS = 1000  # a full policy answer wrapped in JSON easily passes 500 tokens


def salvage(raw: str) -> dict:
    """The model's reply was not valid JSON (often cut off mid-way): recover the answer text instead of showing raw JSON."""
    m = re.search(r'"answer"\s*:\s*"((?:[^"\\]|\\.)*)', raw, re.S)
    text = raw.strip()
    if m:
        try:
            text = json.loads('"' + m.group(1) + '"')
        except ValueError:
            text = m.group(1).replace("\\n", "\n").replace('\\"', '"')
    srcs = re.findall(r'"([^"]+\.(?:pdf|txt|md|csv))"', raw[m.end():] if m else "")
    return {"action": "final", "answer": text.strip()[:1500], "sources": srcs, "refused": False}


BROAD_RE = re.compile(r"\b(summari[sz]e|summary|overview|everything|whole|entire|full (?:policy|document)|"
                      r"all (?:the )?(?:polic|rule|detail|section|topic|leave|benefit)\w*)", re.I)
MAX_BROAD_CHUNKS = 14  # a "summarize everything" question needs the whole document, not the 4 best matches

REFUSAL_FALLBACK = "I can't answer that from the documents I have."


class Agent:
    def __init__(self, defn: dict, docs_dir: str | Path, index: ingest.Index | None = None):
        self.defn = defn
        self.docs_dir = str(docs_dir)
        r = defn["retrieval"]
        self.top_k = int(r["top_k"])
        self.index = index or ingest.Index(
            ingest.build_chunks(ingest.load_documents(docs_dir), r["chunk_size"], r["overlap"]))
        self.tool_names = [t["name"] if isinstance(t, dict) else t for t in defn.get("tools", [])]

    @classmethod
    def from_file(cls, path: str | Path, docs_dir: str | Path) -> "Agent":
        return cls(generator.load(path), docs_dir)

    def _system(self) -> str:
        tool_block = ""
        if self.tool_names:
            tool_block = ('Tool call: {"action": "tool", "tool": "<name>", "args": {...}}\n'
                          "Available tools:\n" + describe_tools(self.tool_names) + "\n")
        return self.defn["system_prompt"] + "\n\n" + prompts.load("agent_runtime", tool_block=tool_block)

    @staticmethod
    def _retrieval_query(question: str, history: list[dict] | None) -> str:
        """A vague follow-up ("why?", "and sick leave?") is searched together with the previous question."""
        prev = [m["content"] for m in (history or []) if m["role"] == "user"]
        return f"{prev[-1]} {question}" if prev and len(ingest.terms(question)) < 2 else question

    @staticmethod
    def _clean_history(history: list[dict] | None) -> list[dict]:
        """Last turns for the model, minus refused turns (a past refusal makes the model keep refusing)."""
        keep, i = [], 0
        h = history or []
        while i + 1 < len(h):
            if not h[i + 1].get("refused"):
                keep += [{"role": m["role"], "content": m["content"]} for m in h[i:i + 2]]
            i += 2
        return keep[-4:]

    def answer(self, question: str, history: list[dict] | None = None, on_event=None) -> dict:
        """on_event(kind, text) is called live as the agent works ("reasoning" or "tool")."""
        emit = on_event or (lambda kind, text: None)
        if BROAD_RE.search(question):
            hits = [(c, 1.0) for c in self.index.chunks[:MAX_BROAD_CHUNKS]]
        else:
            hits = self.index.search(self._retrieval_query(question, history), self.top_k)
        srcs_hit = sorted({c.source for c, _ in hits})
        emit("reasoning", f"Searched the documents: {len(hits)} excerpts from {', '.join(srcs_hit) or 'no source'}.")
        context = "\n\n".join(f"[{c.source}]\n{c.text}" for c, _ in hits)
        msgs = [{"role": "system", "content": self._system()}]
        msgs += self._clean_history(history)
        msgs.append({"role": "user", "content": f"CONTEXT EXCERPTS:\n{context}\n\nQUESTION: {question}"})
        tool_calls, tool_outputs = [], []
        final = None
        for _ in range(MAX_TOOL_STEPS + 1):
            emit("reasoning", "Asking the model to decide the next step...")
            raw = llm.chat(msgs, model=self.defn.get("model", llm.DEFAULT_MODEL), json_mode=True, num_predict=ANSWER_TOKENS)
            try:
                obj = llm.extract_json(raw)
                if not isinstance(obj, dict):
                    raise ValueError
            except ValueError:
                obj = salvage(raw)
            if obj.get("action") == "tool" and obj.get("tool") in self.tool_names and len(tool_calls) < MAX_TOOL_STEPS:
                emit("tool", f"Calling {obj['tool']} {json.dumps(obj.get('args') or {}, ensure_ascii=False)}")
                out = run_tool(obj["tool"], obj.get("args") or {}, self.docs_dir)
                emit("reasoning", f"{obj['tool']} returned: {str(out)[:200]}")
                tool_calls.append({"tool": obj["tool"], "args": obj.get("args"), "output": out})
                tool_outputs.append(out)
                msgs += [{"role": "assistant", "content": raw},
                         {"role": "user", "content": f"TOOL RESULT: {out}\nNow give the final answer JSON."}]
                continue
            final = obj
            emit("reasoning", "Writing the final answer.")
            break
        final = final or {"answer": REFUSAL_FALLBACK, "sources": [], "refused": True}
        answer = str(final.get("answer", "")).strip() or REFUSAL_FALLBACK
        srcs = final.get("sources") or []
        srcs = [str(s) for s in srcs] if isinstance(srcs, list) else [str(srcs)]
        return {"answer": answer, "sources": srcs, "refused": bool(final.get("refused", False)),
                "tool_calls": tool_calls, "tool_outputs": tool_outputs,
                "retrieved": [{"id": c.id, "source": c.source, "score": round(s, 3)} for c, s in hits],
                "context": context}
