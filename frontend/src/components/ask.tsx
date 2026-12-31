"use client";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { FileSearch, SendHorizontal, X } from "lucide-react";
import { Notice } from "@/components/bits";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { api } from "@/lib/api";

type Answer = { id: number; live: boolean; found: boolean; paragraphs: { text: string; sources: { label: string; href: string }[] }[]; unknown_figures: string[] };
type Turn = { question: string; answer?: Answer; error?: string };
const EXAMPLES = {
  submission: ["Why does this need attention?", "Who can decide this, and why?", "What has the broker not told us?", "Summarise the claims history"],
  client: ["What has this client sent us?", "Is anything still open for this client?", "What are the main concerns?"],
  other: ["What needs my attention first?", "Which submissions are outside the guide?", "Which insured values still need checking?", "Does anyone store solvents or chemicals?"],
};

/** Questions about the saved records. It stays open while people move between pages. */
export function Ask({ open, onClose }: { open: boolean; onClose: () => void }) {
  const router = useRouter();
  const [, area, id] = usePathname().match(/^\/(submissions|clients)\/(\d+)/) ?? [];
  const [turns, setTurns] = useState<Turn[]>([]);
  const [conversation, setConversation] = useState("");
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const latest = useRef<HTMLDivElement>(null), box = useRef<HTMLTextAreaElement>(null);
  useEffect(() => { latest.current?.scrollIntoView({ block: "start" }); }, [turns]);
  useEffect(() => { if (open) box.current?.focus(); }, [open]);
  const send = async (question: string) => {
    if (busy || question.trim().length < 3) return;
    const talk = conversation || crypto.randomUUID();
    setConversation(talk); setText(""); setBusy(true); setTurns((t) => [...t, { question }]);
    const done = (r: Partial<Turn>) => setTurns((t) => [...t.slice(0, -1), { ...t[t.length - 1], ...r }]);
    try { done({ answer: await api<Answer>("/ask", { question, conversation: talk, submission_id: area === "submissions" ? Number(id) : null, client_id: area === "clients" ? Number(id) : null }) }); }
    catch (e) { done({ error: (e as Error).message }); }
    setBusy(false);
  };
  if (!open) return null;
  return (
    <aside aria-label="Ask a question" onKeyDown={(e) => e.key === "Escape" && onClose()} className="fixed inset-y-0 right-0 z-40 flex w-full flex-col border-l bg-card shadow-xl sm:w-[27rem]">
      <header className="flex items-center justify-between gap-2 border-b px-5 py-3.5"><h2 className="font-semibold">Ask a question</h2>
        <span className="flex items-center gap-1">{!!turns.length && <Button variant="ghost" size="sm" disabled={busy} onClick={() => { setTurns([]); setConversation(""); }}>Start again</Button>}<Button variant="ghost" size="icon-sm" aria-label="Close" onClick={onClose}><X /></Button></span></header>
      <div className="min-h-0 flex-1 space-y-6 overflow-y-auto px-5 py-5 text-[15px] leading-relaxed" aria-live="polite">
        {!turns.length && <div><p>Ask about any submission, client or broker in your own words. Each answer links to where it came from.</p>
          <ul className="mt-4 space-y-2">{EXAMPLES[area === "submissions" ? "submission" : area === "clients" ? "client" : "other"].map((x) => <li key={x}><button type="button" onClick={() => send(x)} className="w-full rounded-lg border px-3.5 py-2.5 text-left font-medium text-primary hover:bg-muted">{x}</button></li>)}</ul></div>}
        {turns.map((t, i) => (
          <div key={i} ref={i === turns.length - 1 ? latest : undefined} className="scroll-mt-5 space-y-3">
            <p className="ml-8 w-fit justify-self-end rounded-lg bg-secondary px-3.5 py-2 font-medium text-secondary-foreground">{t.question}</p>
            {t.error && <Notice tone="bad">{t.error}</Notice>}
            {!t.error && !t.answer && <p className="text-muted-foreground">Looking through the records…</p>}
            {t.answer?.paragraphs.map((p, k) => <div key={k}><p className="whitespace-pre-line">{p.text}</p>
              {!!p.sources.length && <ul className="mt-1.5 flex flex-wrap gap-x-4 gap-y-1">{p.sources.map((s) => <li key={s.href} className="min-w-0"><button type="button" onClick={() => router.push(`${s.href}${s.href.includes("?") ? "&" : "?"}from=${t.answer!.id}-${Date.now()}`)}
                className="inline-flex items-start gap-1 text-left text-[13px] font-medium text-primary hover:underline"><FileSearch className="mt-0.5 size-3.5 shrink-0" aria-hidden />{s.label}</button></li>)}</ul>}
              {!p.sources.length && t.answer!.found && <p className="mt-1 text-[13px] text-[#6f4e00]">No source was given for this.</p>}</div>)}
            {!!t.answer?.unknown_figures.length && <Notice tone="warn">Check before you use this: {t.answer.unknown_figures.join(", ")} {t.answer.unknown_figures.length === 1 ? "is" : "are"} not in the records.</Notice>}
          </div>))}
      </div>
      <form className="border-t px-5 py-4" onSubmit={(e) => { e.preventDefault(); send(text); }}>
        <div className="flex items-end gap-2">
          <Textarea ref={box} aria-label="Your question" className="max-h-40 min-h-11 text-[15px]" maxLength={500} value={text} onChange={(e) => setText(e.target.value)} placeholder={area === "submissions" ? "Ask about this submission" : area === "clients" ? "Ask about this client" : "Ask about your submissions"}
            onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); send(text); } }} />
          <Button type="submit" size="icon" aria-label="Send" className="size-11" disabled={busy || text.trim().length < 3}><SendHorizontal /></Button></div>
        <p className="mt-2 text-xs text-muted-foreground">It reads the saved records and cannot change them. People make every decision.</p>
      </form>
    </aside>
  );
}
