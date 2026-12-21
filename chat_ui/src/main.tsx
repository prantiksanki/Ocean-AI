import { StrictMode, useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import type { UIDataTypes, UIMessagePart, UITools } from "ai";
import { Bot, Check, Loader2 } from "lucide-react";
import { PromptInput } from "@/components/ui/ai-chat-input";
import { ShaderBackground } from "@/components/ui/poba-shade";
import ChatReasoning from "@/components/ui/chat-reasoning";
import "./index.css";

type Part = UIMessagePart<UIDataTypes, UITools>;
type Args = {
  mode: "input" | "log" | "bg";
  models?: string[];
  current?: string;
  icons?: Record<string, string>;
  agents?: string[];
  currentAgent?: string;
  placeholder?: string;
  steps?: { kind: "reasoning" | "tool"; text: string }[];
  running?: boolean;
};

// Minimal Streamlit component protocol (no extra package needed).
const send = (type: string, data: object = {}) =>
  window.parent.postMessage({ isStreamlitMessage: true, type, ...data }, "*");

function renderMessagePart(part: Part, key: string | number) {
  const text = (part as unknown as { text: string }).text;
  if (part.type === "reasoning")
    return <p key={key} className="py-1 text-sm leading-relaxed text-muted-foreground">{text}</p>;
  return (
    <div key={key} className="flex items-center gap-1.5 py-1 text-sm text-muted-foreground">
      <Check className="size-4 text-green-600" />
      <span>{text}</span>
    </div>
  );
}




// Turns this component's own iframe into a fixed, full-window layer behind the Streamlit app.
function Background() {
  useEffect(() => {
    const f = window.frameElement as HTMLElement | null;
    if (!f) return;
    const set = (k: string, v: string) => f.style.setProperty(k, v, "important");
    set("position", "fixed"); set("inset", "0"); set("width", "100vw"); set("height", "100vh");
    set("z-index", "-1"); set("pointer-events", "none"); set("border", "0");
    // the iframe can't receive the mouse, so forward the parent's pointer to the shader
    const fwd = (e: PointerEvent) =>
      window.dispatchEvent(new PointerEvent("pointermove", { clientX: e.clientX, clientY: e.clientY }));
    window.parent.addEventListener("pointermove", fwd, { passive: true });
    return () => window.parent.removeEventListener("pointermove", fwd);
  }, []);
  return <ShaderBackground className="fixed inset-0 h-full w-full" />;
}

// Second dropdown in the prompt bar: which agent to talk to.
function AgentPicker({ agents, current, onPick }: { agents: string[]; current: string; onPick: (a: string) => void }) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const h = (e: MouseEvent) => { if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false); };
    document.addEventListener("mousedown", h);
    return () => document.removeEventListener("mousedown", h);
  }, [open]);
  return (
    <div ref={ref} className="relative">
      <button type="button" onMouseDown={(e) => e.preventDefault()} onClick={(e) => { e.stopPropagation(); setOpen((o) => !o); }}
        className={"flex items-center gap-1 rounded-full px-2 py-1 text-xs font-semibold text-foreground/50 outline-none transition-all hover:bg-accent/60 hover:text-foreground " + (open ? "bg-accent/60 text-foreground" : "")}
        aria-label={`Select agent. Current: ${current}`}>
        <Bot className="size-3.5" />
        <span className="max-w-24 truncate">{current}</span>
      </button>
      <div className={"absolute bottom-full left-0 z-50 mb-2.5 flex w-44 flex-col gap-0.5 rounded-2xl border border-border bg-card/95 p-1 shadow-xl backdrop-blur-md transition-all duration-300 " + (open ? "pointer-events-auto translate-y-0 scale-100 opacity-100" : "pointer-events-none translate-y-3 scale-95 opacity-0")} style={{ transformOrigin: "bottom left" }}>
        {agents.map((a) => (
          <button key={a} type="button" onMouseDown={(e) => e.preventDefault()}
            onClick={(e) => { e.stopPropagation(); setOpen(false); onPick(a); }}
            className={"flex h-8 w-full items-center gap-2 rounded-xl px-2.5 text-left text-xs font-medium outline-none hover:bg-accent " + (a === current ? "text-foreground" : "text-foreground/70")}>
            <Bot className="size-3.5" /><span className="truncate">{a}</span>{a === current && <Check className="ml-auto size-3.5" />}
          </button>
        ))}
      </div>
    </div>
  );
}

function App() {
  const [args, setArgs] = useState<Args | null>(null);
  const root = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const onMsg = (e: MessageEvent) => {
      if (e.data?.type !== "streamlit:render") return;
      setArgs(e.data.args);
      document.documentElement.classList.toggle("dark", e.data.theme?.base === "dark");
    };
    window.addEventListener("message", onMsg);
    send("streamlit:componentReady", { apiVersion: 1 });
    return () => window.removeEventListener("message", onMsg);
  }, []);

  // Keep the iframe exactly as tall as its content (+ room above for the model menu).
  useEffect(() => {
    if (!root.current) return;
    const ro = new ResizeObserver(() => send("streamlit:setFrameHeight", { height: root.current!.offsetHeight }));
    ro.observe(root.current);
    return () => ro.disconnect();
  }, []);

  if (!args) return <div ref={root} />;

  if (args.mode === "bg") return <Background />;

  if (args.mode === "log") {
    const parts = (args.steps ?? []).map((s) => ({ type: s.kind === "tool" ? "tool-call" : "reasoning", text: s.text }) as unknown as Part);
    return (
      <div ref={root} className="px-1 text-foreground">
        <ChatReasoning
          partsInAccordion={parts}
          defaultValue={args.running ? "reasoning" : undefined}
          renderMessagePart={renderMessagePart}
        />
        {args.running && <Loader2 className="ml-2 size-4 animate-spin text-muted-foreground" />}
      </div>
    );
  }

  return (
    <div ref={root} className="flex justify-center px-1 pb-2 pt-16">
      <PromptInput
        placeholder={args.placeholder}
        models={args.models}
        defaultModel={args.current}
        modelIcons={args.icons}
        extra={args.agents && args.agents.length > 1 ? (
          <AgentPicker agents={args.agents} current={args.currentAgent ?? args.agents[0]}
            onPick={(agent) => send("streamlit:setComponentValue", { dataType: "json", value: { type: "agent", agent, id: Date.now() } })} />
        ) : null}
        showEffort={false}
        maxAttachments={0}
        onModelChange={(model) => send("streamlit:setComponentValue", { dataType: "json", value: { type: "select", model, id: Date.now() } })}
        onSubmit={(text, meta) => send("streamlit:setComponentValue", { dataType: "json", value: { type: "send", text, model: meta.model, id: Date.now() } })}
      />
    </div>
  );
}

createRoot(document.getElementById("root")!).render(<StrictMode><App /></StrictMode>);
