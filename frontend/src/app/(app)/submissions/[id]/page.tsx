"use client";
import Link from "next/link";
import { useParams, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useRef, useState } from "react";
import { FilePlus2, PanelLeftClose, PanelLeftOpen, RefreshCw, Settings2 } from "lucide-react";
import { Notice, ReasonDialog, Status } from "@/components/bits";
import { useCan } from "@/components/shell";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { ClarificationPane, DecisionPane, History, TivPane } from "@/components/workspace/actions";
import { Agents, Assessment, Facts, Summary } from "@/components/workspace/review";
import { Viewer, type View } from "@/components/workspace/viewer";
import { api, day, useApi, when, words, type Detail } from "@/lib/api";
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
  const params = useSearchParams();
  const asked = params.get("tab"), source = params.get("source"); // the assistant links to an exact source
  const [sourceShown, setSourceShown] = useState(!source);
  const [tab, setTab] = useState(TABS.some(([, s]) => s.some(([k]) => k === asked)) ? asked! : "summary");
  const [focus, setFocus] = useState<number | undefined>(Number(params.get("finding")) || undefined);
  const [view, setView] = useState<View>({ doc: 0, page: 1, refs: [], nonce: 0 });
  const [docsOpen, setDocsOpen] = useState(false); // the results get the full width until somebody asks for a source
  const [managing, setManaging] = useState(false);
  const [message, setMessage] = useState("");
  const [choosing, setChoosing] = useState(false);
  const pane = useRef<HTMLDivElement>(null);
  const isRunning = !!d && d.runs.at(-1)?.status === "running";
  if (d && running !== isRunning) setRunning(isRunning);
  const loaded = !!d;
  useEffect(() => { if (tab === "assessment" && focus) document.getElementById(`finding-${focus}`)?.scrollIntoView({ block: "center" }); else pane.current?.scrollTo(0, 0); }, [tab, focus, loaded]);
  if (!d) return <p className="p-6 text-sm text-muted-foreground">{error ?? "Loading…"}</p>;

  const open = (refs: string | string[]) => {
    const list = [refs].flat(), s = d.sources[list[0]];
    if (!s) return;
    setDocsOpen(true);
    setView({ doc: s.document_id, page: s.page ?? 1, sheet: s.sheet ?? undefined, refs: list, nonce: view.nonce + 1 });
  };
  if (!sourceShown) { setSourceShown(true); open(source!); }
  const go = (t: string, finding?: number) => { setTab(t); setFocus(finding); };
  const run = async (f: () => Promise<unknown>) => { setMessage(""); try { await f(); setVersion(null); setRunning(true); await reload(); } catch (e) { setMessage((e as Error).message); } };
  const editable = d.is_current && !isRunning && d.stage !== "decided";
  const props = { d, open, reload, go, editable };
  const last = d.runs.at(-1);
  const [group, sections] = TABS.find(([, s]) => s.some(([k]) => k === tab))!;
  const questions = d.clarifications.filter((c) => ["pending_approval", "approved"].includes(c.status)).length;
  return (
    <div className="flex min-h-0 min-w-0 flex-1 flex-col">
      <header className="flex flex-wrap items-center justify-between gap-x-6 gap-y-3 border-b bg-card px-6 py-4">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1"><h1 className="text-xl font-bold">{d.business_name === "Name pending extraction" ? "Name not known yet" : d.business_name}</h1><Status value={d.stage} />{["high", "urgent"].includes(d.priority) && <span className="text-sm font-semibold text-[#8f1d16]">{words(d.priority)} priority</span>}</div>
          <p className="mt-1 text-sm text-muted-foreground">{d.reference} from {d.broker}, received {day(d.received_at)}. {d.client_id ? <Link href={`/clients/${d.client_id}`} className="font-medium text-primary hover:underline">See client {d.client_reference}</Link> : "No client yet."}</p>
        </div>
        <div className="flex items-center gap-2">
          <Button variant="outline" aria-pressed={docsOpen} onClick={() => setDocsOpen(!docsOpen)}>{docsOpen ? <PanelLeftClose aria-hidden /> : <PanelLeftOpen aria-hidden />}{docsOpen ? "Hide documents" : `Show documents (${d.documents.length})`}</Button>
          <Dialog open={managing} onOpenChange={setManaging}>
            <Button variant="outline" onClick={() => setManaging(true)}><Settings2 aria-hidden />Manage</Button>
            <DialogContent className="sm:max-w-md">
              <DialogTitle className="text-base font-semibold">Manage {d.reference}</DialogTitle>
              <label className="block text-sm font-medium">Assigned underwriter
                <select disabled={!can("submission.assign")} className="mt-1 h-9 w-full rounded border border-input bg-card px-2 font-normal" value={d.assigned_to_id ?? ""} onChange={(e) => run(() => api(`/submissions/${d.id}/assign`, { user_id: Number(e.target.value) || null }))}>
                  <option value="">Unassigned</option>{people?.map((p) => <option key={p.id} value={p.id}>{p.name}, {p.role_name}</option>)}</select></label>
              {d.runs.length > 1 && <label className="block text-sm font-medium">Assessment shown
                <select className="mt-1 h-9 w-full rounded border border-input bg-card px-2 font-normal" value={d.assessment?.id} onChange={(e) => { setVersion(Number(e.target.value)); setManaging(false); }}>{d.runs.filter((r) => r.status !== "running").map((r) => <option key={r.id} value={r.id}>Assessment {r.version}, guide v{r.guide_version}</option>)}</select></label>}
              {can("submission.create") && !isRunning && <div className="text-sm"><p className="font-medium">Client</p><p className="mt-1 flex flex-wrap items-center justify-between gap-2"><span>{d.client_id ? `${d.client_name}, ${d.client_reference}` : "None yet"}</span><Button variant="outline" size="sm" onClick={() => { setManaging(false); setChoosing(true); }}>{d.client_id ? "Change client" : "Choose client"}</Button></p></div>}
              {editable && <div className="flex flex-wrap gap-2 border-t pt-4">
                {can("submission.create") && <label className="inline-flex h-8 cursor-pointer items-center gap-1.5 rounded-lg border px-3 text-sm font-medium focus-within:border-ring hover:bg-muted"><FilePlus2 className="size-4" aria-hidden />Add documents
                  <input type="file" multiple accept=".pdf,.xlsx" className="sr-only" onChange={(e) => { const f = new FormData(); Array.from(e.target.files ?? []).forEach((x) => f.append("files", x)); e.target.value = ""; setManaging(false); run(async () => { const r = await api<{ duplicates: string[] }>(`/submissions/${d.id}/documents`, f); if (r.duplicates.length) setMessage(`Already on this submission, not added: ${r.duplicates.join(", ")}`); }); }} /></label>}
                {can("submission.process") && <Button variant="outline" onClick={() => { setManaging(false); run(() => api(`/submissions/${d.id}/assess`, {})); }}><RefreshCw aria-hidden />New assessment</Button>}
              </div>}
            </DialogContent>
          </Dialog>
        </div>
      </header>
      {choosing && <ChooseClient d={d} onClose={() => setChoosing(false)} reload={reload} />}
      <div className={cn("grid min-h-0 flex-1 grid-cols-[minmax(0,1fr)]", docsOpen && "lg:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)]")}>
        {docsOpen && <div className="h-[70vh] min-h-0 border-r lg:h-auto"><Viewer docs={d.documents} sources={d.sources} view={view} setView={setView} /></div>}
        <div className="flex min-h-0 min-w-0 flex-col">
          <div className="border-b bg-card px-2">
            <div className={cn("mx-auto flex overflow-x-auto", !docsOpen && "max-w-4xl")} role="tablist" aria-label="Submission sections">{TABS.map(([label, s]) => <button key={label} type="button" role="tab" id={`tab-${label}`} aria-selected={group === label} aria-controls="pane" onClick={() => go(s[0][0])} className={cn("border-b-2 border-transparent px-5 py-3 text-[15px] font-medium whitespace-nowrap text-muted-foreground hover:text-foreground", group === label && "border-primary text-foreground")}>{label}</button>)}</div>
          </div>
          {/* Slightly larger text than the rest of the product, because this is the page people read. */}
          <div ref={pane} id="pane" role="tabpanel" aria-labelledby={`tab-${group}`} className="min-h-0 flex-1 overflow-y-auto [--text-sm--line-height:1.6] [--text-sm:0.9375rem] [--text-xs:0.8125rem]">
           <div className={cn("mx-auto space-y-5 px-6 py-6", !docsOpen && "max-w-4xl")}>
            {sections.length > 1 && <nav aria-label={`${group} sections`} className="flex flex-wrap gap-2">{sections.map(([k, label]) => (
              <button key={k} type="button" aria-current={tab === k ? "true" : undefined} onClick={() => go(k)} className={cn("rounded-full border bg-card px-4 py-1.5 text-sm hover:bg-muted", tab === k && "border-primary bg-primary font-semibold text-primary-foreground hover:bg-primary")}>{label}{k === "clarification" && questions > 0 && ` (${questions})`}</button>))}</nav>}
            <div className="space-y-2 empty:hidden">
              {isRunning && <Notice>Assessment {last!.version} is running: {last!.step}…</Notice>}
              {message && <Notice tone="warn">{message}</Notice>}
              {last?.status === "failed" && <Notice tone="bad">Assessment {last.version} did not complete. {last.error}</Notice>}
              {last?.status === "wrong_documents" && tab !== "summary" && <Notice tone="warn">{last.error}</Notice>}
              {d.assessment?.status === "partial" && <Notice tone="warn">{d.findings.some((f) => f.colour === "GREEN") ? "The written summary did not complete. The checks before it did, so their colours stand." : "Part of this assessment did not complete, so nothing is shown as green."} {d.assessment.error}</Notice>}
              {d.needs_reassessment && !isRunning && <Notice tone="warn">Documents or values changed after this assessment. Run a new assessment before deciding. It is under Manage.</Notice>}
              {!d.is_current && d.assessment && <Notice>You are viewing assessment {d.assessment.version}. It is read-only. <button type="button" className="font-semibold text-primary underline" onClick={() => setVersion(null)}>Open the current one</button></Notice>}
              {d.executions[0]?.recorded_at && <Notice>Sample submission. The agent replies were saved from a live run on {when(d.executions[0].recorded_at)}. The checks, totals and rules ran on this server.</Notice>}
              {d.executions.some((e) => !e.live && e.status !== "not_configured") && <Notice tone="bad">These results came from a test stub, not from real agents.</Notice>}
            </div>
            {tab === "summary" && <Summary {...props} />}{tab === "facts" && <Facts {...props} />}{tab === "assessment" && <Assessment {...props} focus={focus} />}{tab === "tiv" && <TivPane {...props} />}
            {tab === "clarification" && <ClarificationPane {...props} />}{tab === "decision" && <DecisionPane {...props} />}{tab === "agents" && <Agents {...props} />}{tab === "history" && <History {...props} />}
           </div>
          </div>
        </div>
      </div>
    </div>
  );
}

/** A new link to the same submission starts again at the place it names. */
function Fresh() {
  return <Workspace key={useSearchParams().toString()} />;
}

export default function Page() {
  return <Suspense><Fresh /></Suspense>;
}
