"use client";
import Link from "next/link";
import { useParams, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useRef, useState } from "react";
import { FilePlus2, PanelLeftClose, PanelLeftOpen, RefreshCw } from "lucide-react";
import { COLOURS, colourOf, Notice, ORDER, ReasonDialog, Status } from "@/components/bits";
import { useCan } from "@/components/shell";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { ClarificationPane, DecisionPane, History, TivPane } from "@/components/workspace/actions";
import { Agents, Assessment, Facts, Summary } from "@/components/workspace/review";
import { Viewer, type View } from "@/components/workspace/viewer";
import { api, day, useApi, when, type Detail } from "@/lib/api";
import { cn } from "@/lib/utils";

/** Four tabs. A tab with several sections opens on its first one; the section keys are what links and `go` use. */
const TABS: [string, [string, string][]][] = [
  ["Summary", [["summary", "Summary"]]],
  ["Checks", [["assessment", "Results"], ["tiv", "Insured value"], ["facts", "Details from the documents"]]],
  ["Decision", [["decision", "Your decision"], ["clarification", "Questions to the broker"]]],
  ["History", [["history", "Timeline"], ["agents", "What the agents did"]]],
];

/** Files a submission under another client. The reason goes into the audit history. */
function ChooseClient({ d, onClose, reload }: { d: Detail; onClose: () => void; reload: () => Promise<void> }) {
  const { data } = useApi<{ clients: { id: number; reference: string; name: string }[] }>("/intake-options");
  const [text, setText] = useState("");
  const title = (c: { reference: string; name: string }) => `${c.name} (${c.reference})`;
  const chosen = data?.clients.find((c) => title(c) === text && c.id !== d.client_id);
  return (
    <ReasonDialog open onClose={onClose} title={d.client_id ? "Change the client" : "Choose the client"} action="Save" disabled={!chosen}
      onSave={async (reason) => { await api(`/submissions/${d.id}/client`, { client_id: chosen!.id, reason }); await reload(); }}>
      <label className="block text-sm font-medium">Client<Input className="mt-1" list="all-clients" autoComplete="off" value={text} onChange={(e) => setText(e.target.value)} placeholder="Type a name, then pick from the list" /></label>
      <datalist id="all-clients">{data?.clients.filter((c) => c.id !== d.client_id).map((c) => <option key={c.id} value={title(c)} />)}</datalist>
      <p className="text-sm text-muted-foreground">Not in the list? Add it on the Clients page first.</p>
    </ReasonDialog>
  );
}

function Workspace() {
  const { id } = useParams<{ id: string }>();
  const can = useCan();
  const [version, setVersion] = useState<number | null>(null);
  const [running, setRunning] = useState(true);
  const { data: d, error, reload } = useApi<Detail>(`/submissions/${id}${version ? `?assessment_id=${version}` : ""}`, running ? 2500 : undefined);
  const { data: people } = useApi<{ id: number; name: string; role_name: string }[]>("/underwriters");
  const asked = useSearchParams().get("tab");
  const [tab, setTab] = useState(TABS.some(([, s]) => s.some(([k]) => k === asked)) ? asked! : "summary");
  const [focus, setFocus] = useState<number>();
  const [view, setView] = useState<View>({ doc: 0, page: 1, refs: [], nonce: 0 });
  const [docsOpen, setDocsOpen] = useState(true);
  const [message, setMessage] = useState("");
  const [choosing, setChoosing] = useState(false);
  const pane = useRef<HTMLDivElement>(null);
  const isRunning = !!d && d.runs.at(-1)?.status === "running";
  if (d && running !== isRunning) setRunning(isRunning);
  useEffect(() => { if (tab === "assessment" && focus) document.getElementById(`finding-${focus}`)?.scrollIntoView({ block: "center" }); else pane.current?.scrollTo(0, 0); }, [tab, focus]);
  if (!d) return <p className="p-6 text-sm text-muted-foreground">{error ?? "Loading…"}</p>;

  const open = (refs: string | string[]) => {
    const list = [refs].flat(), s = d.sources[list[0]];
    if (!s) return;
    setDocsOpen(true);
    setView({ doc: s.document_id, page: s.page ?? 1, sheet: s.sheet ?? undefined, refs: list, nonce: view.nonce + 1 });
  };
  const go = (t: string, finding?: number) => { setTab(t); setFocus(finding); };
  const run = async (f: () => Promise<unknown>) => { setMessage(""); try { await f(); setVersion(null); setRunning(true); await reload(); } catch (e) { setMessage((e as Error).message); } };
  const editable = d.is_current && !isRunning && d.stage !== "decided";
  const props = { d, open, reload, go, editable };
  const last = d.runs.at(-1);
  const [group, sections] = TABS.find(([, s]) => s.some(([k]) => k === tab))!;
  const questions = d.clarifications.filter((c) => ["pending_approval", "approved"].includes(c.status)).length;
  const sorted = [...d.findings].sort((a, b) => ORDER.indexOf(colourOf(a)) - ORDER.indexOf(colourOf(b)));
  return (
    <div className="flex min-h-0 min-w-0 flex-1 flex-col">
      <header className="border-b bg-card px-5 pt-4 pb-3">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div><h1 className="text-xl font-bold">{d.business_name}</h1><p className="text-sm text-muted-foreground">{d.reference} from {d.broker}, received {day(d.received_at)}</p>
            <p className="text-sm">{d.client_id ? <>Client <Link href={`/clients/${d.client_id}`} className="font-medium text-primary hover:underline">{d.client_name}, {d.client_reference}</Link></> : "No client yet"}
              {can("submission.create") && !isRunning && <button type="button" className="ml-3 text-xs font-medium text-primary hover:underline" onClick={() => setChoosing(true)}>{d.client_id ? "Change" : "Choose client"}</button>}</p></div>
          <div className="flex flex-wrap items-center gap-2 text-sm">
            <Status value={d.stage} /><Status value={d.priority} />
            <select aria-label="Assigned underwriter" disabled={!can("submission.assign")} className="h-8 w-44 rounded border border-input bg-card px-2" value={d.assigned_to_id ?? ""} onChange={(e) => run(() => api(`/submissions/${d.id}/assign`, { user_id: Number(e.target.value) || null }))}>
              <option value="">Unassigned</option>{people?.map((p) => <option key={p.id} value={p.id}>{p.name}, {p.role_name}</option>)}</select>
            {d.runs.length > 1 && <select aria-label="Assessment version" className="h-8 rounded border border-input bg-card px-2" value={d.assessment?.id} onChange={(e) => setVersion(Number(e.target.value))}>{d.runs.filter((r) => r.status !== "running").map((r) => <option key={r.id} value={r.id}>Assessment {r.version}, guide v{r.guide_version}</option>)}</select>}
            {can("submission.create") && editable && <label className="inline-flex h-8 cursor-pointer items-center gap-1.5 rounded border px-3 font-medium focus-within:border-ring hover:bg-muted"><FilePlus2 className="size-4" aria-hidden />Add documents
              <input type="file" multiple accept=".pdf,.xlsx" className="sr-only" onChange={(e) => { const f = new FormData(); Array.from(e.target.files ?? []).forEach((x) => f.append("files", x)); e.target.value = ""; run(async () => { const r = await api<{ duplicates: string[] }>(`/submissions/${d.id}/documents`, f); if (r.duplicates.length) setMessage(`Already on this submission, not added: ${r.duplicates.join(", ")}`); }); }} /></label>}
            {can("submission.process") && !isRunning && d.stage !== "decided" && <Button variant="outline" onClick={() => run(() => api(`/submissions/${d.id}/assess`, {}))}><RefreshCw aria-hidden />New assessment</Button>}
          </div>
        </div>
        {!!sorted.length && <div className="mt-3 flex h-6 gap-0.5" role="group" aria-label="Checks, one cell each">{sorted.map((f) => (
          <button key={f.id} type="button" title={`${COLOURS[colourOf(f)].label}: ${f.criterion}`} aria-label={`${COLOURS[colourOf(f)].label}: ${f.criterion}`} onClick={() => go("assessment", f.id)}
            className={cn("min-w-0.5 flex-1 rounded-sm transition-transform hover:scale-y-125 focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-ring", COLOURS[colourOf(f)].fill)} />))}</div>}
        {!!sorted.length && <p className="mt-1.5 text-xs text-muted-foreground">{ORDER.map((c) => [c, sorted.filter((f) => colourOf(f) === c).length] as const).filter(([, n]) => n).map(([c, n]) => `${n} ${COLOURS[c].label.toLowerCase()}: ${COLOURS[c].meaning.toLowerCase()}`).join("; ")}</p>}
        <div className="mt-2 space-y-2 empty:hidden">
          {isRunning && <Notice>Assessment {last!.version} is running: {last!.step}…</Notice>}
          {message && <Notice tone="warn">{message}</Notice>}
          {last?.status === "failed" && <Notice tone="bad">Assessment {last.version} did not complete. {last.error}</Notice>}
          {last?.status === "wrong_documents" && <Notice tone="warn">{last.error}</Notice>}
          {d.assessment?.status === "partial" && <Notice tone="warn">{d.findings.some((f) => f.colour === "GREEN") ? "The written summary did not complete. The checks before it did, so their colours stand." : "Part of this assessment did not complete, so nothing is shown as green."} {d.assessment.error}</Notice>}
          {d.needs_reassessment && !isRunning && <Notice tone="warn">Documents or values changed after this assessment. Run a new assessment before deciding.</Notice>}
          {!d.is_current && d.assessment && <Notice>You are viewing assessment {d.assessment.version}. It is read-only. <button type="button" className="font-semibold text-primary underline" onClick={() => setVersion(null)}>Open the current one</button></Notice>}
          {d.executions[0]?.recorded_at && <Notice>Sample submission. The agent replies were saved from a live run on {when(d.executions[0].recorded_at)}. The checks, totals and rules ran on this server.</Notice>}
          {d.executions.some((e) => !e.live && e.status !== "not_configured") && <Notice tone="bad">These results came from a test stub, not from real agents.</Notice>}
        </div>
      </header>
      {choosing && <ChooseClient d={d} onClose={() => setChoosing(false)} reload={reload} />}
      <div className={cn("grid min-h-0 flex-1 grid-cols-[minmax(0,1fr)]", docsOpen && "lg:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)]")}>
        {docsOpen && <div className="h-[70vh] min-h-0 border-r lg:h-auto"><Viewer docs={d.documents} sources={d.sources} view={view} setView={setView} /></div>}
        <div className="flex min-h-0 min-w-0 flex-col">
          <div className="flex items-center border-b bg-card px-2">
            <Button variant="ghost" size="icon-sm" aria-label={docsOpen ? "Hide documents" : "Show documents"} onClick={() => setDocsOpen(!docsOpen)}>{docsOpen ? <PanelLeftClose /> : <PanelLeftOpen />}</Button>
            <div className="flex overflow-x-auto" role="tablist" aria-label="Submission sections">{TABS.map(([label, s]) => <button key={label} type="button" role="tab" id={`tab-${label}`} aria-selected={group === label} aria-controls="pane" onClick={() => go(s[0][0])} className={cn("border-b-2 border-transparent px-4 py-2.5 text-sm font-medium whitespace-nowrap text-muted-foreground hover:text-foreground", group === label && "border-primary text-foreground")}>{label}</button>)}</div>
          </div>
          {sections.length > 1 && <nav aria-label={`${group} sections`} className="flex flex-wrap gap-1.5 border-b bg-card px-5 py-2">{sections.map(([k, label]) => (
            <button key={k} type="button" aria-current={tab === k ? "true" : undefined} onClick={() => go(k)} className={cn("rounded-full px-3 py-1 text-sm text-muted-foreground hover:bg-muted", tab === k && "bg-secondary font-semibold text-secondary-foreground")}>{label}{k === "clarification" && questions > 0 && ` (${questions})`}</button>))}</nav>}
          <div ref={pane} id="pane" role="tabpanel" aria-labelledby={`tab-${group}`} className="min-h-0 flex-1 overflow-y-auto">
            {tab === "summary" && <Summary {...props} />}{tab === "facts" && <Facts {...props} />}{tab === "assessment" && <Assessment {...props} focus={focus} />}{tab === "tiv" && <TivPane {...props} />}
            {tab === "clarification" && <ClarificationPane {...props} />}{tab === "decision" && <DecisionPane {...props} />}{tab === "agents" && <Agents {...props} />}{tab === "history" && <History {...props} />}
          </div>
        </div>
      </div>
    </div>
  );
}

export default function Page() {
  return <Suspense><Workspace /></Suspense>;
}
