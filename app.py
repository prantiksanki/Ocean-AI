"""ForgeAI web UI:  streamlit run app.py"""
import html
import json
import os
import re
import subprocess
import sys
from contextlib import nullcontext
from pathlib import Path

import requests
import streamlit as st
import streamlit.components.v1 as components

from forgeai import generator, ingest, intake, llm
from forgeai import pdf_report
from forgeai.agent import Agent

ROOT = Path(__file__).resolve().parent
RUNS = ROOT / "runs"

st.set_page_config(page_title="ForgeAI", layout="wide")
prompt_ui = components.declare_component("forge_prompt", path=str(Path(__file__).resolve().parent / "chat_ui" / "dist"))
prompt_ui(mode="bg", key="bg")  # animated shader behind the whole app
st.markdown((ROOT / "chat_ui" / "ios.css").read_text(encoding="utf-8").join(["<style>", "</style>"]), unsafe_allow_html=True)
PAGES = ["Dashboard", "Build", "Results", "Chat", "Settings"]
with st.sidebar:
    st.markdown('<div class="brand"><span class="logo"></span><div><b>ForgeAI</b><small>Agent factory</small></div></div>',
                unsafe_allow_html=True)
    page = st.radio("Navigate", PAGES, key="nav", label_visibility="collapsed")


@st.cache_data(ttl=30)
def installed_models() -> list[str]:
    try:
        tags = requests.get(f"{llm.OLLAMA_URL}/api/tags", timeout=3).json()["models"]
        return [m["name"].removesuffix(":latest") for m in tags if "embed" not in m["name"]]
    except Exception:  # noqa: BLE001
        return []


def find_runs() -> list[Path]:
    found = [p.parent for base in (RUNS, ROOT / "demos") if base.exists()
             for p in base.rglob("run_meta.json")]
    found += [p.parent for p in (ROOT / "demos").rglob("scorecard.json") if p.parent not in found]
    return sorted(set(found), key=lambda p: p.stat().st_mtime, reverse=True)


def label(p: Path) -> str:
    return p.relative_to(ROOT).as_posix()


def read(p: Path) -> str:
    return p.read_text(encoding="utf-8") if p.exists() else ""


def stream_cli(args: list[str]) -> bool:
    """Run the factory as a subprocess and show its log live."""
    box, lines = st.empty(), []
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1"}
    proc = subprocess.Popen([sys.executable, "-m", "forgeai", *args], cwd=ROOT, env=env, text=True,
                            encoding="utf-8", errors="replace", stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    try:
        for line in proc.stdout:
            lines.append(line.rstrip())
            box.code("\n".join(lines[-25:]))
        proc.wait()
    finally:
        if proc.poll() is None:  # the user stopped the page: do not leave an orphan using the CPU
            proc.kill()
    return proc.returncode == 0


models = installed_models()
# Settings live on their own page, so keep the values in one dict that survives page changes.
cfg = st.session_state.setdefault("cfg", {"provider": "api" if llm.PROVIDER == "api" else "ollama", "key": llm.API_KEY,
                                          "url": llm.API_URL, "api_model": llm.API_MODEL, "local_model": llm.DEFAULT_MODEL})


def apply_cfg():
    """Push the chosen provider/model into the llm module and the environment (the factory runs as a subprocess)."""
    global use_api, model, ready_to_go
    use_api = cfg["provider"] == "api"
    if use_api:
        llm.PROVIDER, llm.API_KEY, llm.API_URL, llm.API_MODEL = "api", cfg["key"].strip(), cfg["url"].strip(), cfg["api_model"].strip()
        os.environ.update(FORGE_PROVIDER="api", FORGE_API_KEY=llm.API_KEY, FORGE_API_URL=llm.API_URL, FORGE_API_MODEL=llm.API_MODEL)
        model, ready_to_go = llm.API_MODEL, bool(llm.API_KEY)
    else:
        llm.PROVIDER = "ollama"
        os.environ["FORGE_PROVIDER"] = "ollama"
        model = cfg["local_model"] if cfg["local_model"] in models else (models[0] if models else llm.DEFAULT_MODEL)
        llm.DEFAULT_MODEL, ready_to_go = model, bool(models)


apply_cfg()


def goto(p: str):
    st.session_state["nav"] = p


def load_json(p: Path):
    try:
        return json.loads(read(p) or "null") or []
    except ValueError:
        return []


def model_icon(name: str, api: bool = False) -> str:
    """Logo file (served from chat_ui/dist/logos) for a model: Sarvam for the API, the family logo for local models."""
    n = name.lower()
    if api or "sarvam" in n:
        return "logos/sarvam.svg"
    for key, logo in (("mistral", "mistralai"), ("mixtral", "mistralai"), ("llama", "meta"), ("gemma", "google"), ("qwen", "alibabacloud")):
        if key in n:
            return f"logos/{logo}.svg"
    return "logos/ollama.svg"


def run_name(r: Path) -> str:
    return r.parent.name if r.name == "run" else r.name


def tint(i: int) -> str:
    pairs = [("#ff9a62", "#f5576c"), ("#6a8dff", "#8a5cff"), ("#34c38f", "#1b8a6b"), ("#ffbe4d", "#ff8a3d"), ("#5ec8f2", "#3a7bd5")]
    return "--a:%s;--b:%s" % pairs[i % len(pairs)]


chat_ready = [r for r in find_runs() if (r / "agent_definition.yaml").exists()]
with st.container(key="topbar"):
    if page == "Chat":
        pass  # the agent picker lives inside the prompt bar
    else:
        c_title, c_spacer, c_create, c_avatar = st.columns([5, 2.2, 1.1, 0.6], vertical_alignment="center")
        c_title.markdown(f'<h1 class="topbar-title">{page}</h1>', unsafe_allow_html=True)
        c_create.button("Create", type="primary", on_click=goto, args=("Build",), use_container_width=True)
        c_avatar.markdown('<div class="avatar"><svg viewBox="0 0 24 24" fill="none" stroke="#16161a" stroke-width="2" stroke-linecap="round">'
                          '<circle cx="12" cy="8" r="4"/><path d="M4 21c1-4 4-6 8-6s7 2 8 6"/></svg></div>', unsafe_allow_html=True)

if page == "Dashboard":
    runs = [r for r in find_runs() if (r / "agent_definition.yaml").exists()]
    info = []
    for r in runs:
        sc = load_json(r / "scorecard.json")
        info.append({"path": r, "name": run_name(r), "sc": sc, "rate": sc[-1]["pass_rate"] if sc else None,
                     "gain": (sc[-1]["pass_rate"] - sc[0]["pass_rate"]) if len(sc) > 1 else 0.0})
    scored = [x for x in info if x["rate"] is not None]
    avg = sum(x["rate"] for x in scored) / len(scored) if scored else 0
    gain = sum(x["gain"] for x in scored) / len(scored) if scored else 0
    left, right = st.columns([2, 1], gap="medium")
    with left:
        with st.container(key="c_overview"):
            up = "up" if gain >= 0 else "down"
            people = "".join(f'<div class="person"><i style="{tint(i)}">{html.escape(x["name"][:1].upper())}</i>{html.escape(x["name"][:10])}</div>'
                             for i, x in enumerate(info[:6]))
            st.markdown(f"""<div class="c-title">Overview<span class="pill-sel">All runs</span></div>
<div class="tiles">
 <div class="tile on"><div class="lbl">Agents built</div><span class="num">{len(info)}</span></div>
 <div class="tile"><div class="lbl">Average pass rate</div><span class="num">{avg:.0%}</span>
   <span class="delta {up}">{'↑' if gain >= 0 else '↓'} {abs(gain):.1%}</span></div>
</div>
<div class="sub-h">{len(info)} agents ready to chat</div>
<div class="people">{people or '<span class="sub-p">Nothing built yet.</span>'}</div>""", unsafe_allow_html=True)
            st.button("Start chatting", on_click=goto, args=("Chat",), key="go_chat")
    with right:
        with st.container(key="c_recent"):
            rows = ""
            for i, x in enumerate(info[:5]):
                tested = x["rate"] is not None
                score = "{:.0%}".format(x["rate"]) if tested else "-"
                rows += ('<div class="row"><div class="th" style="%s">%s</div><div class="nm">%s</div>'
                         '<div class="rt">%s<br><span class="tag %s">%s</span></div></div>'
                         % (tint(i), html.escape(x["name"][:1].upper()), html.escape(x["name"]),
                            score, "ok" if tested else "off", "Tested" if tested else "Untested"))
            st.markdown(f'<div class="c-title">Recent runs</div>{rows or "<div class=sub-p>No runs yet.</div>"}', unsafe_allow_html=True)
            st.button("All runs", on_click=goto, args=("Results",), key="go_results", use_container_width=True)

with st.container(key="card_narrow" if page in ("Build", "Settings") else "card") if page not in ("Dashboard", "Results", "Chat") else nullcontext():
    if page == "Settings":
        pick = st.segmented_control("Provider", ["Local", "API"], default="API" if cfg["provider"] == "api" else "Local",
                                    label_visibility="collapsed", key="provider_pick") or ("API" if cfg["provider"] == "api" else "Local")
        cfg["provider"] = "api" if pick == "API" else "ollama"
        if cfg["provider"] == "api":
            cfg["api_model"] = st.text_input("Model", cfg["api_model"])
            cfg["key"] = st.text_input("API key", cfg["key"], type="password")
            cfg["url"] = st.text_input("API URL", cfg["url"])
            apply_cfg()
            if st.button("Test connection"):
                try:
                    with st.spinner("Testing..."):
                        reply = llm.chat([{"role": "user", "content": "Reply with the single word: ok"}], use_cache=False, num_predict=20)
                    st.success(f"Connected: {reply[:60] or 'ok'}")
                except Exception as e:  # noqa: BLE001
                    st.error(str(e)[:300])
        else:
            options = models or [llm.DEFAULT_MODEL]
            if not models:
                st.error("Ollama is not reachable.")
            cfg["local_model"] = st.selectbox("Model", options, index=options.index(model) if model in options else 0)
            apply_cfg()

    if page == "Build":
        brief = st.text_area("What should your assistant do?", height=120,
                             placeholder="e.g. Answer HR policy questions for employees and cite the source document.")
        uploads = st.file_uploader("Documents", type=["pdf", "csv", "txt", "md"], accept_multiple_files=True,
                                   help="PDF, CSV, TXT or MD")
        with st.expander("More options"):
            folder = st.text_input("Use a folder on this computer instead", placeholder="demos/hr/docs")
            name = re.sub(r"[^A-Za-z0-9_-]+", "_", st.text_input("Agent name", "my_agent")).strip("_") or "my_agent"
        out = RUNS / name

        def prepare_docs() -> Path | None:
            if uploads:
                d = out / "docs"
                d.mkdir(parents=True, exist_ok=True)
                for old in d.iterdir():
                    old.unlink()
                for f in uploads:
                    (d / Path(f.name).name).write_bytes(f.getbuffer())
                return d
            if folder and (ROOT / folder).is_dir():
                return (ROOT / folder).resolve()
            st.error("Upload documents or give an existing folder.")
            return None

        if st.button("Continue", type="primary", disabled=not ready_to_go):
            if not brief.strip():
                st.error("Write a brief first.")
            elif docs_dir := prepare_docs():
                with st.spinner("Reading the brief and documents..."):
                    st.session_state.questions = intake.propose_questions(brief.strip(), ingest.load_documents(docs_dir))
                st.session_state.docs_dir = str(docs_dir)

        questions = st.session_state.get("questions")
        if questions is not None:
            answers = [st.text_input(q, key=f"a{i}") for i, q in enumerate(questions)]
            if not questions:
                st.info("No clarifying questions needed.")
            if st.button("Write requirements", type="primary"):
                out.mkdir(parents=True, exist_ok=True)
                ans_file = out / "answers.json"
                ans_file.write_text(json.dumps([a or "(no preference)" for a in answers]), encoding="utf-8")
                if stream_cli(["run", "--brief", brief.strip(), "--docs", st.session_state.docs_dir, "--out", str(out),
                               "--answers", str(ans_file), "--requirements-only", "--model", model]):
                    st.session_state.req_text = read(out / "requirements.json")
                else:
                    st.error("Failed - see the log above.")

        if st.session_state.get("req_text"):
            req = json.loads(st.session_state.req_text)
            for u in req.get("unsupported", []):
                st.warning(f"The documents cannot support: **{u['topic']}** - {u['reason']}")
            edited = st.text_area("Review the requirements", st.session_state.req_text, height=260)
            with st.expander("Build options"):
                fast = st.checkbox("Fast mode (20 cases, 1 iteration)", value=True)
                n_prompts = st.number_input("Candidate prompts", 1, 3, 1)
                budget = st.number_input("Time limit in seconds (0 = none)", 0, step=600)
            if st.button("Build agent", type="primary"):
                try:
                    json.loads(edited)
                except json.JSONDecodeError as e:
                    st.error(f"Requirements are not valid JSON: {e}")
                else:
                    req_file = out / "requirements.json"
                    req_file.write_text(edited, encoding="utf-8")
                    args = ["run", "--brief", req["brief"], "--docs", st.session_state.docs_dir, "--out", str(out),
                            "--name", name, "--requirements", str(req_file), "--model", model,
                            "--tournament", str(int(n_prompts))]
                    args += ["--fast"] if fast else []
                    args += ["--budget-seconds", str(int(budget))] if budget else []
                    if stream_cli(args):
                        st.success("Done. Open Results or Chat from the sidebar.")
                    else:
                        st.error("Failed - see the log above.")

    if page == "Results":
        runs = find_runs()
        if not runs:
            st.info("No runs yet. Build an agent first.")
        else:
            c_run, c_pdf = st.columns([4, 1.4], vertical_alignment="center")
            run = c_run.selectbox("Run", runs, format_func=label, key="results_run", label_visibility="collapsed")
            try:
                c_pdf.download_button("Download report (PDF)", pdf_report.build(run, run_name(run)), f"{run_name(run)}_report.pdf",
                                      "application/pdf", type="primary", use_container_width=True, key="dl_pdf")
            except Exception as e:  # noqa: BLE001
                c_pdf.error(f"PDF failed: {e}")
            sc = load_json(run / "scorecard.json")
            if not sc:
                st.info("This run has no scorecard yet.")
            else:
                best = max(sc, key=lambda s_: (s_["passed"], -s_["iteration"]))
                diff = best["passed"] - sc[0]["passed"]
                up = "up" if diff >= 0 else "down"
                with st.container(key="c_res_sum"):
                    st.markdown(f"""<div class="c-title">Summary<span class="pill-sel">{html.escape(run_name(run))}</span></div>
<div class="tiles three">
 <div class="tile on"><div class="lbl">Final score</div><span class="num">{best['passed']}/{best['total']}</span>
   <span class="delta {up}">{'↑' if diff >= 0 else '↓'} {abs(diff)}</span></div>
 <div class="tile"><div class="lbl">Pass rate</div><span class="num">{best['pass_rate']:.0%}</span></div>
 <div class="tile"><div class="lbl">Iterations</div><span class="num">{len(sc) - 1}</span></div>
</div>""", unsafe_allow_html=True)
                left, right = st.columns([3, 2], gap="medium")
                with left:
                    with st.container(key="c_res_iter"):
                        rows = ""
                        for s_ in sc:
                            is_best = s_ is best
                            rows += ('<div class="it"><div class="itl"><b>Iteration %d</b>%s<small>%s</small></div>'
                                     '<div class="bar"><i style="width:%d%%" class="%s"></i></div><div class="itr">%d/%d</div></div>'
                                     % (s_["iteration"], ' <span class="tag ok">Best</span>' if is_best else "",
                                        html.escape(str(s_.get("note", ""))[:70]), round(s_["pass_rate"] * 100),
                                        "g" if is_best else "", s_["passed"], s_["total"]))
                        st.markdown(f'<div class="c-title">Iterations</div>{rows}', unsafe_allow_html=True)
                with right:
                    with st.container(key="c_res_types"):
                        types = ""
                        for k, v in (best.get("by_type") or {}).items():
                            n, d = (int(x) for x in str(v).split("/"))
                            types += ('<div class="it"><div class="itl"><b>%s</b></div><div class="bar"><i style="width:%d%%"></i></div>'
                                      '<div class="itr">%s</div></div>' % (k.replace("_", " ").title(), round(100 * n / max(d, 1)), v))
                        fails = "".join('<span class="chip">%s <b>%d</b></span>' % (k.replace("_", " "), v)
                                        for k, v in (best.get("failures_by_category") or {}).items())
                        st.markdown(f'<div class="c-title">By question type</div>{types}'
                                    + (f'<div class="sub-h">Failures</div><div class="chips">{fails}</div>' if fails else ""),
                                    unsafe_allow_html=True)
            with st.container(key="c_res_docs"):
                st.markdown('<div class="c-title">Reports</div>', unsafe_allow_html=True)
                for title, fname, kind in [("Quality report", "report.md", "md"), ("Requirements", "requirements.md", "md"),
                                           ("Regression report", "regression.md", "md"),
                                           ("Agent definition", "agent_definition.yaml", "yaml"),
                                           ("Change log", "iterations.json", "json"), ("Eval set", "evalset.jsonl", "json")]:
                    text = read(run / fname)
                    if text:
                        with st.expander(title, expanded=False):
                            st.markdown(text) if kind == "md" else st.code(text, language=kind)
                            st.download_button(f"Download {fname}", text, fname, key=f"dl_{fname}")

    if page == "Chat":
        if not chat_ready:
            st.info("Build an agent first.")
        else:
            names = {}
            for r in chat_ready:  # unique display name per agent
                n = run_name(r)
                names[n if n not in names else f"{n} ({r.parent.name})"] = r
            run = names.get(st.session_state.get("chat_agent")) or chat_ready[0]
            run_label = next(n for n, r in names.items() if r == run)
            pending = st.session_state.pop("pending", None)
            started = bool(st.session_state.get(f"chat_{label(run)}")) or pending is not None
            # centered prompt until the first message is sent, then it drops to the bottom
            with st.container(key="chatpage" if started else "chatpage_empty"):
                meta = json.loads(read(run / "run_meta.json") or "{}")
                # run_meta stores the docs path from the machine that built it (e.g. "E:/..." on Windows),
                # which is wrong on a server. Prefer the docs copied next to the run, then fall back.
                local_docs = run / "docs"
                saved_docs = meta.get("docs_dir")
                if local_docs.is_dir():
                    docs_dir = local_docs.relative_to(ROOT).as_posix() if local_docs.is_relative_to(ROOT) else str(local_docs)
                elif saved_docs and (ROOT / saved_docs).exists():
                    docs_dir = saved_docs
                else:
                    docs_dir = (run.parent / "docs").as_posix()
                history = st.session_state.setdefault(f"chat_{label(run)}", [])
                if not started:
                    st.markdown('<div class="hello">How can I help?</div>', unsafe_allow_html=True)
                feed = st.container()
                for i, m in enumerate(history):
                    with feed.chat_message(m["role"]):
                        st.write(m["content"])
                # model picker (with logos) + agent picker, both inside the prompt bar
                active = cfg["api_model"] if use_api else model
                options = [cfg["api_model"]] + [m for m in models if m != cfg["api_model"]]  # Sarvam first, then every installed local model
                if active not in options:
                    options.insert(0, active)
                icons = {m: model_icon(m, api=(m == cfg["api_model"])) for m in options}
                sent = prompt_ui(mode="input", models=options, current=active, icons=icons, agents=list(names), currentAgent=run_label,
                                 placeholder="Ask the agent", key=f"prompt_{label(run)}", default=None)
                if sent and sent["id"] != st.session_state.get("last_prompt_id"):
                    st.session_state["last_prompt_id"] = sent["id"]
                    if sent["type"] == "agent" and sent["agent"] in names:
                        st.session_state["chat_agent"] = sent["agent"]
                        st.rerun()
                    if sent.get("model") and sent["model"] != active:
                        if sent["model"] == cfg["api_model"]:
                            cfg["provider"] = "api"
                        else:
                            cfg["provider"], cfg["local_model"] = "ollama", sent["model"]
                        apply_cfg()
                    if sent["type"] == "send":
                        st.session_state["pending"] = sent["text"]
                    st.rerun()  # re-lay out (prompt moves to the bottom after the first message), then answer
                if pending and use_api and not cfg["key"].strip():
                    st.error("Add your Sarvam API key in Settings to use this model.")
                    pending = None
                if pending:
                    q = pending
                    feed.chat_message("user").write(q)
                    steps = []
                    with feed.chat_message("assistant"):
                        live = st.empty()

                        def on_event(kind, text):
                            steps.append({"kind": kind, "text": text})
                            with live:
                                prompt_ui(mode="log", steps=steps, running=True)

                        try:
                            defn = generator.load(run / "agent_definition.yaml")
                            defn["model"] = model  # the Settings choice overrides the one saved in the definition (api mode ignores it anyway)
                            res = Agent(defn, ROOT / docs_dir).answer(q, history, on_event=on_event)
                            live.empty()
                            st.write(res["answer"])
                            if res["refused"]:
                                st.caption("Refused")
                            elif res["sources"]:
                                st.caption("Sources: " + ", ".join(res["sources"]))
                            history += [{"role": "user", "content": q}, {"role": "assistant", "content": res["answer"], "refused": res["refused"]}]
                        except Exception as e:  # noqa: BLE001
                            live.empty()
                            st.error(f"Could not answer: {e}")
