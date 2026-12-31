"use client";
import { useState } from "react";
import { Pencil } from "lucide-react";
import { COLOURS, colourOf, ColourTag, Notice, ORDER, Panel, ReasonDialog, SourceLink, Sources, Status } from "@/components/bits";
import { useCan } from "@/components/shell";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api, money, useApi, when, words, type Colour, type Detail, type Execution, type FieldRow, type Finding } from "@/lib/api";
import { cn } from "@/lib/utils";

export type PaneProps = { d: Detail; open: (refs: string | string[]) => void; reload: () => Promise<void>; go: (tab: string, finding?: number) => void; editable: boolean };

export function Summary({ d, open, go }: PaneProps) {
  const r = d.recommendation;
  if (d.assessment?.status === "wrong_documents") return <Panel title="This does not look like an insurance submission"><p className="max-w-[75ch] text-sm">{d.assessment.error} Open <b>Manage</b> above and choose <b>Add documents</b>. The rest of the checks have not run, and nobody has been asked for anything.</p></Panel>;
  if (!r) return <Panel><Notice tone="bad">There is no summary, because the assessment did not complete.</Notice></Panel>;
  const SHOWN = 5;
  const next = { mandatory_referral: "decision", verify_tiv: "tiv", request_broker_clarification: "clarification", underwriter_review: "decision", run_again: "agents" }[r.system_action] ?? "assessment";
  const critical = d.findings.filter((f) => colourOf(f) === "RED");
  const missing = d.findings.filter((f) => colourOf(f) === "YELLOW");
  return (
    <>
      <Panel className="border-[#bcd0ee] bg-[#eef4fd]">
        <p className="text-sm text-muted-foreground">Recommended next step</p>
        <div className="flex flex-wrap items-center justify-between gap-3"><p className="text-xl font-bold">{words(r.system_action)}</p><Button onClick={() => go(next)}>{{ tiv: "Check the figures", clarification: "Read the question", decision: "Go to decision", agents: "See what failed" }[next] ?? "See the checks"}</Button></div>
        <p className="mt-1 text-sm">{r.system_reason}{d.tiv.review && ` Since then, ${d.tiv.review.by} confirmed the insured value at ${money(d.tiv.verified_amount)}.`}</p>
        {r.agent_action && r.agent_action !== r.system_action && <p className="mt-2 text-sm text-muted-foreground">The summary agent suggested “{words(r.agent_action)}”. The workflow rules take precedence.</p>}
      </Panel>
      <Panel title="In short">
        {r.executive_summary ? <p className="max-w-[70ch] text-[17px] leading-relaxed">{r.headline}</p> : <Notice tone="warn">The summary agent did not complete. The findings below are still valid.</Notice>}
        {(!!r.key_points.length || r.executive_summary) && <details className="mt-3 text-sm"><summary className="cursor-pointer font-medium text-primary">Read the full summary</summary>
        {r.executive_summary && <p className="mt-3 max-w-[70ch]">{r.executive_summary}</p>}
        {!!r.key_points.length && <ul className="mt-4 max-w-[70ch] space-y-3">{r.key_points.map((p, i) => <li key={i} className="flex gap-2"><span aria-hidden className="mt-2 size-1.5 shrink-0 rounded-full bg-primary" /><span>{p.text}{" "}
          <button type="button" className="text-xs font-medium text-primary hover:underline" onClick={() => go("assessment", p.finding_ids[0])}>See evidence</button></span></li>)}</ul>}</details>}
      </Panel>
      {[["Must be referred or settled", critical], ["Missing or does not match", missing]].map(([title, list]) => (list as Finding[]).length > 0 && (
        <Panel key={title as string} title={`${title} (${(list as Finding[]).length})`}><ul className="divide-y text-sm">{(list as Finding[]).slice(0, SHOWN).map((f) => (
          <li key={f.id} className="flex items-start gap-3 py-3.5 first:pt-0 last:pb-0"><ColourTag colour={colourOf(f)} /><div className="min-w-0 flex-1"><button type="button" className="text-left font-medium hover:underline" onClick={() => go("assessment", f.id)}>{f.criterion}</button><p className="text-muted-foreground">{f.explanation}</p></div>
            {f.evidence[0] && <button type="button" className="shrink-0 text-xs font-medium text-primary hover:underline" onClick={() => open(f.evidence)}>Show source</button>}</li>))}</ul>
          {(list as Finding[]).length > SHOWN && <button type="button" className="mt-3 text-sm font-medium text-primary hover:underline" onClick={() => go("assessment")}>See all {(list as Finding[]).length}</button>}</Panel>))}
      <Panel><p className="text-sm">{ORDER.map((c) => [c, d.findings.filter((f) => colourOf(f) === c).length] as const).filter(([, n]) => n).map(([c, n]) => <span key={c} className="mr-5 inline-flex items-center gap-1.5"><span aria-hidden className={cn("size-2.5 rounded-sm", COLOURS[c].fill)} />{n} {COLOURS[c].label.toLowerCase()}</span>)}<button type="button" className="font-medium text-primary hover:underline" onClick={() => go("assessment")}>See all checks</button></p>
        <details className="mt-2 text-sm"><summary className="cursor-pointer font-medium text-primary">Why the priority is {words(d.priority).toLowerCase()}</summary><ul className="mt-1 list-disc pl-5">{d.assessment?.priority_reasons.map((x) => <li key={x}>{x}</li>)}</ul></details></Panel>
    </>
  );
}

function Confidence({ f }: { f: FieldRow }) {
  if (f.verification === "human_corrected") return <Status value="human_corrected" />;
  return <span className="flex items-center justify-end gap-2 whitespace-nowrap">{f.verification === "matched" ? <span className="text-xs text-[#17573a]">{words(f.verification)}</span> : <Status value={f.verification} />}{f.verification !== "missing" && <span className="text-xs text-muted-foreground" title="How clearly the agent says the source states this">{Math.round(Number(f.confidence) * 100)}%</span>}</span>;
}

export function Facts({ d, open, reload, editable }: PaneProps) {
  const can = useCan()("field.correct") && editable;
  const [edit, setEdit] = useState<FieldRow | null>(null);
  const [value, setValue] = useState("");
  const start = (f: FieldRow) => { setEdit(f); setValue(f.value); };
  const isMoney = (n: string) => /value|limit|total|revenue|paid|reserved|incurred/.test(n) && n !== "valuation_basis";
  const show = (f: FieldRow) => (isMoney(f.name) && /^[\d.]+$/.test(f.value) ? money(f.value) : f.value) || "Not stated";
  const Table = ({ rows }: { rows: FieldRow[] }) => (
    <div className="overflow-x-auto"><table className="w-full text-sm"><tbody>{rows.map((f) => (
      <tr key={f.id} className="border-b align-top last:border-0">
        <th className="w-52 py-3 pr-4 text-left font-normal text-muted-foreground">{words(f.name)}</th>
        <td className="py-3 pr-4"><button type="button" disabled={!f.ref} onClick={() => f.ref && open(f.ref)} className="text-left font-medium enabled:hover:text-primary enabled:hover:underline">{show(f)}</button>
          {f.note && <p className="text-xs text-muted-foreground">{f.note}</p>}<div>{f.ref && <SourceLink refId={f.ref} sources={d.sources} docs={d.documents} onOpen={open} />}</div></td>
        <td className="py-3"><Confidence f={f} /></td>
        <td className="w-8 py-1.5">{can && <Button variant="ghost" size="icon-sm" aria-label={`Correct ${words(f.name)}`} onClick={() => start(f)}><Pencil /></Button>}</td>
      </tr>))}</tbody></table></div>);
  const groups = (entity: string) => { const m = new Map<string, FieldRow[]>(); d.fields.filter((f) => f.entity === entity).forEach((f) => { const k = `${f.document_id}|${f.entity_no}`; m.set(k, [...(m.get(k) ?? []), f]); }); return [...m.values()]; };
  const business = d.documents.map((doc) => ({ doc, rows: d.fields.filter((f) => f.entity === "business" && f.document_id === doc.id) })).filter((g) => g.rows.length);
  return (
    <>
      <Panel><p className="text-sm text-muted-foreground">Select a value to see it in the original document. “Found at source” means the software checked that the cited line or cell contains the value.</p></Panel>
      {business.map((g, i) => <Panel key={g.doc.id}><details open={i === 0}><summary className="cursor-pointer text-base font-semibold">Business details from {g.doc.filename}</summary><div className="pt-3"><Table rows={g.rows} /></div></details></Panel>)}
      <Panel title="Property">{groups("location").map((rows) => { const t = (n: string) => rows.find((r) => r.name === n)?.value; return (
        <details key={rows[0].id} className="border-b py-3 last:border-0"><summary className="cursor-pointer text-sm"><b>Location {rows[0].entity_no}</b> {[t("address"), t("city"), t("state")].filter(Boolean).join(", ")} <span className="text-muted-foreground">({rows[0].document})</span></summary><div className="pt-1 pl-4"><Table rows={rows} /></div></details>); })}
        {!groups("location").length && <p className="text-sm text-muted-foreground">No locations were found.</p>}</Panel>
      <Panel title="Claims history">
        {d.recommendation?.claims_summary && <p className="mb-3 max-w-[75ch] text-sm">{d.recommendation.claims_summary}</p>}
        {d.claims.length ? <div className="overflow-x-auto"><table className="w-full text-sm"><thead><tr className="border-b text-left text-muted-foreground">{["Claim", "Date", "Line", "Description", "Status", "Incurred", "Source"].map((h) => <th key={h} className="py-1.5 pr-3 font-medium">{h}</th>)}</tr></thead><tbody>{d.claims.map((c) => { const ref = Object.values(c.refs).find(Boolean); return (
          <tr key={c.id} className="border-b last:border-0"><td className="py-1.5 pr-3 font-medium whitespace-nowrap">{c.claim_no}</td><td className="pr-3 whitespace-nowrap">{c.date_of_loss}</td><td className="pr-3">{c.line}</td><td className="pr-3">{c.description}</td><td className="pr-3">{c.status}</td><td className="pr-3">{money(c.incurred)}</td><td>{ref && <SourceLink refId={ref} sources={d.sources} onOpen={open} />}</td></tr>); })}</tbody></table></div>
          : <p className="text-sm text-muted-foreground">No claims were extracted. Check the assessment to see whether a claims history was supplied.</p>}
        {groups("claim").length > 0 && can && <details className="mt-2"><summary className="cursor-pointer text-sm font-medium text-primary">Check or correct claim values</summary>{groups("claim").map((rows) => <div key={rows[0].id} className="pt-2"><p className="text-sm font-semibold">{rows[0].entity_no}</p><Table rows={rows} /></div>)}</details>}
      </Panel>
      <ReasonDialog open={!!edit} onClose={() => setEdit(null)} title={`Correct ${edit ? words(edit.name).toLowerCase() : ""}`} action="Save correction" disabled={!value.trim() || value === edit?.value}
        onSave={async (reason) => { await api(`/fields/${edit!.id}/correct`, { value, reason }); await reload(); }}>
        <p className="text-sm text-muted-foreground">The agent’s value is kept in history. Run a new assessment afterwards to apply the correction.</p>
        <label className="block text-sm font-medium">Correct value<Input className="mt-1" value={value} onChange={(e) => setValue(e.target.value)} /></label>
      </ReasonDialog>
    </>
  );
}

const CATEGORY: Record<string, string> = { industry: "Industry", construction: "Construction", state: "Geography", property: "Property", general_liability: "General liability", claims: "Claims", documentation: "Documents", tiv: "Insured value", consistency: "Consistency between documents", risk: "Risk factors", evidence: "Evidence", processing: "Processing", referral: "Referral" };
const originName = (o: string) => (o.startsWith("agent:") ? `${words(o.slice(6))} agent` : { rules: "Guide rules", tiv: "TIV calculation", checks: "Automatic checks" }[o] ?? o);

export function Assessment({ d, open, reload, editable, focus }: PaneProps & { focus?: number }) {
  const can = useCan()("finding.override") && editable;
  const [edit, setEdit] = useState<Finding | null>(null);
  const [colour, setColour] = useState<Colour>("GREY");
  const row = (f: Finding) => (
    <li key={f.id} id={`finding-${f.id}`} className={cn("scroll-mt-4 py-4 text-sm first:pt-0 last:pb-0", focus === f.id && "-mx-3 rounded bg-[#eef4fd] px-3 first:pt-4 last:pb-4")}>
      <div className="flex flex-wrap items-baseline justify-between gap-x-4"><p className="font-semibold">{f.criterion}</p>{f.is_exception && <span className="text-xs font-semibold text-[#8f1d16]">Referral required</span>}{f.unread && <span className="text-xs font-semibold text-[#6f4e00]">Could not be read. Correct it before deciding</span>}</div>
      <p className="mt-0.5 max-w-[75ch]">{f.explanation}</p>
      {f.override && <p className="mt-2 rounded bg-muted px-3 py-2">{f.override.by} changed this from {COLOURS[f.colour].label.toLowerCase()} on {when(f.override.at)}: {f.override.reason}</p>}
      <div className="mt-1.5 flex flex-wrap items-start gap-x-5 gap-y-1">
        {f.evidence[0] && <button type="button" className="font-medium text-primary hover:underline" onClick={() => open(f.evidence)}>Show source</button>}
        <details open={focus === f.id || undefined} className="min-w-0 flex-1"><summary className="cursor-pointer font-medium text-primary">Details</summary>
          <div className="mt-2 max-w-[75ch] space-y-2">
            {f.recommended_action && <p><b className="font-semibold">What to do:</b> {f.recommended_action}</p>}
            {f.rule_code && <p><b className="font-semibold">Rule {f.rule_code}{f.rule_page ? `, guide v${d.assessment?.guide_version} page ${f.rule_page}` : ""}:</b> {f.rule_text}</p>}
            <p className="text-muted-foreground">{CATEGORY[f.category] ?? words(f.category)}, from {originName(f.origin)}</p>
            <Sources refs={f.evidence} sources={d.sources} docs={d.documents} onOpen={open} />
            {can && !f.is_exception && !f.unread && <Button variant="outline" size="sm" onClick={() => { setEdit(f); setColour(colourOf(f)); }}>Override</Button>}
          </div></details>
      </div>
    </li>);
  return (
    <>
      {ORDER.map((c) => { const list = d.findings.filter((f) => colourOf(f) === c); if (!list.length) return null; const heading = <><span aria-hidden className={cn("mr-2 inline-block size-3 rounded-sm", COLOURS[c].fill)} />{COLOURS[c].label}: {COLOURS[c].meaning.toLowerCase()} ({list.length})</>; return c === "GREEN" && list.length < d.findings.length
        ? <Panel key={c}><details open={list.some((f) => f.id === focus) || undefined}><summary className="cursor-pointer text-base font-semibold">{heading}</summary><ul className="mt-4 divide-y">{list.map(row)}</ul></details></Panel>
        : <Panel key={c} title={<span>{heading}</span>}><ul className="divide-y">{list.map(row)}</ul></Panel>; })}
      {!d.findings.length && <Panel><p className="text-sm text-muted-foreground">No checks to show.</p></Panel>}
      <ReasonDialog open={!!edit} onClose={() => setEdit(null)} title={`Override: ${edit?.criterion ?? ""}`} action="Save override" disabled={!!edit && colour === colourOf(edit)}
        onSave={async (reason) => { await api(`/findings/${edit!.id}/override`, { colour, reason }); await reload(); }}>
        <fieldset className="grid grid-cols-2 gap-2"><legend className="mb-1 text-sm font-medium">New colour</legend>{ORDER.map((c) => <label key={c} className="flex items-center gap-2 rounded border px-2 py-1.5 text-sm has-checked:border-primary has-checked:bg-secondary"><input type="radio" name="colour" checked={colour === c} onChange={() => setColour(c)} /><ColourTag colour={c} /></label>)}</fieldset>
      </ReasonDialog>
    </>
  );
}

function Run({ e }: { e: Execution }) {
  const [show, setShow] = useState(false);
  const { data } = useApi<Execution>(show ? `/executions/${e.id}` : null);
  const pre = "max-h-72 overflow-auto rounded bg-[#f4f6fa] p-2 text-xs whitespace-pre-wrap break-words";
  return (
    <details className="border-b py-2 last:border-0" onToggle={(x) => setShow(x.currentTarget.open)}>
      <summary className="cursor-pointer text-sm"><b className="font-semibold">{words(e.agent_key)}</b>{e.target && ` on ${e.target}`} <Status value={e.status} /> {!e.live && <span className="text-xs font-semibold text-[#8f1d16]">{e.status === "not_configured" ? "" : `Test stub, not ${words(e.platform)}`}</span>} <span className="text-xs text-muted-foreground">{(e.duration_ms / 1000).toFixed(1)} sec</span></summary>
      <div className="space-y-2 py-2 pl-4 text-xs">
        <p className="break-all text-muted-foreground">Platform {words(e.platform)}{e.lyzr_agent_id && `, agent ${e.lyzr_agent_id}`}, session {e.session_id || "none"}, model {e.model}. {when(e.started_at)}.{e.recorded_at && " This is the saved reply from that live run. The agent was not called again."}</p>
        {e.error && <Notice tone="bad">{e.error}</Notice>}
        {e.attempts.length > 1 && <ol className="list-decimal pl-5">{e.attempts.map((a) => <li key={a.attempt}>{a.model && `${a.model}: `}{a.ok ? "Succeeded" : a.error} ({a.ms} ms)</li>)}</ol>}
        {data && <><p className="font-semibold">Input</p><pre className={pre}>{data.input_text}</pre><p className="font-semibold">Reply from the agent</p><pre className={pre}>{data.raw_output || "None"}</pre></>}
      </div>
    </details>
  );
}

export const Agents = ({ d }: PaneProps) => (
  <Panel title="What the agents did"><p className="mb-2 text-sm text-muted-foreground">Each run keeps its exact input and reply. Agents read and explain. Totals, rules, colours and authority are calculated by the platform.</p>
    {d.executions.map((e) => <Run key={e.id} e={e} />)}{!d.executions.length && <p className="text-sm">No agent has run yet.</p>}</Panel>
);
