"use client";
import { useState } from "react";
import { ColourTag, colourOf, Notice, Panel, ReasonDialog, Sources, Status } from "@/components/bits";
import { useCan, useMe } from "@/components/shell";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { api, money, useApi, when, words, type AuditRow, type Breakdown, type Clarification } from "@/lib/api";
import { cn } from "@/lib/utils";
import type { PaneProps } from "./review";

const PARTS = [["building_value", "Building"], ["contents_value", "Contents"], ["business_income_value", "Business income"]] as const;

function Verify({ d, reload }: PaneProps) {
  type Line = { label: string; amount: string; included: boolean; note: string };
  const [lines, setLines] = useState<Line[]>(() => (d.tiv.breakdown ?? []).map((b: Breakdown) => ({ label: `Location ${b.location_no}, ${b.address} (${b.doc})`, amount: String(Number(b.calculated)), included: true, note: "" })));
  const [open, setOpen] = useState(false);
  const set = (i: number, p: Partial<Line>) => setLines(lines.map((l, k) => (k === i ? { ...l, ...p } : l)));
  const bad = lines.some((l) => !/^\d+(\.\d{1,2})?$/.test(l.amount) || (!l.included && !l.note.trim()) || !l.label.trim());
  const total = lines.reduce((n, l) => n + (l.included ? Number(l.amount) || 0 : 0), 0);
  return (
    <Panel title="Confirm the insured value">
      <p className="mb-3 text-sm text-muted-foreground">Correct any amount, untick a location that should not count, or add a line. The server adds up the total.</p>
      <div className="space-y-2">{lines.map((l, i) => (
        <div key={i} className="grid items-center gap-2 text-sm sm:grid-cols-[auto_1fr_9rem_11rem]">
          <input type="checkbox" aria-label={`Include ${l.label}`} checked={l.included} onChange={(e) => set(i, { included: e.target.checked })} />
          {i < (d.tiv.breakdown?.length ?? 0) ? <span className={cn(!l.included && "line-through")}>{l.label}</span> : <Input aria-label="Line name" value={l.label} placeholder="What this line covers" onChange={(e) => set(i, { label: e.target.value })} />}
          <Input aria-label={`Amount for ${l.label}`} inputMode="decimal" className="text-right" value={l.amount} onChange={(e) => set(i, { amount: e.target.value.replace(/[$,\s]/g, "") })} />
          <Input aria-label={`Note for ${l.label}`} value={l.note} placeholder={l.included ? "Note (optional)" : "Why is it left out?"} onChange={(e) => set(i, { note: e.target.value })} />
        </div>))}</div>
      <div className="mt-3 flex flex-wrap items-center justify-between gap-3 border-t pt-3"><Button variant="outline" size="sm" onClick={() => setLines([...lines, { label: "", amount: "0", included: true, note: "" }])}>Add line</Button>
        <span className="text-sm">Total <b className="ml-2 text-lg">{money(total)}</b></span><Button disabled={bad || total <= 0} onClick={() => setOpen(true)}>Confirm insured value</Button></div>
      <ReasonDialog open={open} onClose={() => setOpen(false)} title={`Confirm the insured value at ${money(total)}`} action="Confirm insured value" onSave={async (reason) => { await api(`/submissions/${d.id}/tiv-verification`, { lines, reason }); await reload(); }}>
        <p className="text-sm text-muted-foreground">Explain what you checked and how each difference was settled.</p></ReasonDialog>
    </Panel>
  );
}

export function TivPane(p: PaneProps) {
  const { d, open, editable } = p;
  const t = d.tiv, can = useCan()("tiv.verify") && editable;
  if (!t.breakdown) return <Panel><Notice tone="warn">There is no insured value calculation for this assessment.</Notice></Panel>;
  const figure = (label: string, v: string | null, off?: boolean) => <div className="px-4 py-3"><p className="text-sm text-muted-foreground">{label}</p><p className={cn("text-xl font-bold", off && "text-[#8f1d16]")}>{money(v)}</p></div>;
  const differs = (v: string | null) => v !== null && t.schedule_calculated_tiv !== null && Math.abs(Number(v) - Number(t.schedule_calculated_tiv)) > 1;
  return (
    <>
      <Panel title="Total insured value (TIV)" aside={<Status value={t.state} />}>
        <p className="mb-3 text-sm text-muted-foreground">Everything the policy would cover: buildings, contents and lost business income. It decides who may approve the submission.</p>
        <div className="grid divide-y rounded border sm:grid-cols-3 sm:divide-x sm:divide-y-0">{figure("Application form says", t.application_tiv, differs(t.application_tiv))}{figure("Property schedule says", t.schedule_stated_tiv, differs(t.schedule_stated_tiv))}{figure("Schedule rows add up to", t.schedule_calculated_tiv)}</div>
        <p className="mt-3 text-sm">{t.verified ? <>Confirmed at <b>{money(t.verified_amount)}</b>. Who may decide: <b>{t.required_role}</b>.</> : "Nobody can quote or decline until a person confirms this value."}</p>
        {t.authority_reason && <div className="mt-2"><Notice tone="warn">{t.authority_reason}</Notice></div>}
        {t.review && <div className="mt-2 rounded bg-muted px-3 py-2 text-sm">Verified by {t.review.by} on {when(t.review.at)}: {t.review.reason}
          {t.review.lines.filter((l) => !l.included || l.note).map((l, i) => <p key={i} className="text-xs text-muted-foreground">{l.label}: {l.included ? money(l.amount) : "left out"}{l.note && `. ${l.note}`}</p>)}</div>}
      </Panel>
      {!!t.discrepancies?.length && <Panel title={`Points to settle (${t.discrepancies.length})`}><ul className="divide-y text-sm">{t.discrepancies.map((x, i) => (
        <li key={i} className="space-y-1 py-4 first:pt-0 last:pb-0"><p className="font-semibold">{x.title}</p><p>{x.detail}</p><Sources refs={x.refs} sources={d.sources} docs={d.documents} onOpen={open} /></li>))}</ul></Panel>}
      <Panel title="Calculation by location"><div className="overflow-x-auto"><table className="w-full text-sm"><thead><tr className="border-b text-left text-muted-foreground"><th className="py-1.5 pr-3 font-medium">Location</th>{PARTS.map((x) => <th key={x[0]} className="pr-3 text-right font-medium">{x[1]}</th>)}<th className="text-right font-medium">Total</th></tr></thead>
        <tbody>{t.breakdown.map((b) => <tr key={b.doc + b.location_no} className="border-b"><td className="py-2 pr-3"><b className="font-semibold">{b.location_no}</b> {b.address}</td>
          {PARTS.map(([k]) => <td key={k} className="pr-3 text-right">{b[k] === null && b.unread?.[k] ? <button type="button" className="font-medium text-[#6f4e00] hover:underline" onClick={() => open(b.refs[k])}>Could not read “{b.unread[k]}”</button> : b[k] === null ? <span className="font-medium text-[#6f4e00]">Missing</span> : <button type="button" className="hover:text-primary hover:underline" onClick={() => open(b.refs[k])}>{money(b[k])}</button>}</td>)}<td className="text-right font-semibold">{money(b.calculated)}</td></tr>)}
          <tr><td className="py-2 font-semibold" colSpan={4}>Sum of schedule rows</td><td className="text-right font-bold">{money(t.schedule_calculated_tiv)}</td></tr></tbody></table></div>
        <details className="mt-2 text-sm"><summary className="cursor-pointer font-medium text-primary">How this is calculated</summary><p className="mt-1 max-w-[75ch] text-muted-foreground">{t.methodology}</p></details></Panel>
      {can && <Verify key={t.id} {...p} />}
      {!can && !t.verified && <Panel><Notice>{editable ? "Your role cannot verify insured values." : "This view is read-only."}</Notice></Panel>}
    </>
  );
}

function Request({ c, d, reload, editable }: PaneProps & { c: Clarification }) {
  const can = useCan();
  const last = c.revisions.at(-1)!;
  const [subject, setSubject] = useState(last.subject);
  const [body, setBody] = useState(last.body);
  const [error, setError] = useState("");
  const [rejecting, setRejecting] = useState(false);
  const dirty = subject !== last.subject || body !== last.body;
  const open = editable && ["pending_approval", "approved"].includes(c.status);
  const act = (path: string, payload: unknown = {}) => async () => { setError(""); try { await api(`/clarifications/${c.id}/${path}`, payload); await reload(); } catch (e) { setError((e as Error).message); } };
  return (
    <Panel title={`Request ${c.id}, revision ${last.revision}`} aside={<Status value={c.status} />}>
      <p className="mb-2 text-xs text-muted-foreground">Written by {last.author}, {when(last.created_at)}. To {d.broker}{d.broker_email && ` (${d.broker_email})`}.</p>
      <div className="space-y-2"><Input aria-label="Subject" readOnly={!open || !can("clarification.edit")} value={subject} onChange={(e) => setSubject(e.target.value)} />
        <Textarea aria-label="Message" className="min-h-64 leading-relaxed" readOnly={!open || !can("clarification.edit")} value={body} onChange={(e) => setBody(e.target.value)} />
        {error && <Notice tone="bad">{error}</Notice>}
        {open && <div className="flex flex-wrap gap-2">
          {dirty ? <><Button onClick={act("revise", { subject, body })}>Save changes</Button><Button variant="outline" onClick={() => { setSubject(last.subject); setBody(last.body); }}>Discard changes</Button></> : can("clarification.approve") && <>
            {c.status === "pending_approval" && <Button onClick={act("approve", { revision: last.revision })}>Approve</Button>}
            {c.status === "approved" && <><a className="inline-flex h-8 items-center rounded border px-3 text-sm font-medium hover:bg-muted" href={`mailto:${d.broker_email}?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(body)}`}>Open in email</a><Button onClick={act("sent")}>Record as sent</Button></>}
            <Button variant="outline" onClick={() => setRejecting(true)}>Reject</Button></>}
        </div>}
        {c.status === "approved" && <p className="text-xs text-muted-foreground">The platform does not send email. Send the approved text yourself, then record it here.</p>}
        {c.revisions.length > 1 && <details className="text-sm"><summary className="cursor-pointer font-medium text-primary">Earlier revisions</summary>{c.revisions.slice(0, -1).map((r) => <div key={r.revision} className="mt-2 rounded bg-muted p-2 text-xs whitespace-pre-wrap"><b>Revision {r.revision}, {r.author}</b>{"\n"}{r.subject}{"\n\n"}{r.body}</div>)}</details>}
      </div>
      <ReasonDialog open={rejecting} onClose={() => setRejecting(false)} title="Reject this request" action="Reject" onSave={async (reason) => { await api(`/clarifications/${c.id}/reject`, { reason }); await reload(); }} />
    </Panel>
  );
}

export function ClarificationPane(p: PaneProps) {
  const { d, reload, editable } = p;
  const can = useCan()("clarification.edit") && editable;
  const [draft, setDraft] = useState<{ subject: string; body: string } | null>(null);
  const [error, setError] = useState("");
  return (
    <>
      <Panel title="Questions to the broker" aside={can && !draft && <Button size="sm" variant="outline" onClick={() => setDraft({ subject: `${d.reference}: information needed for ${d.business_name}`, body: "" })}>Write a question</Button>}>
        <p className="text-sm text-muted-foreground">Nothing is sent until a person approves it. Any edit withdraws an earlier approval.</p>
        {draft && <div className="mt-3 space-y-2"><Input aria-label="Subject" value={draft.subject} onChange={(e) => setDraft({ ...draft, subject: e.target.value })} /><Textarea aria-label="Message" className="min-h-40" value={draft.body} onChange={(e) => setDraft({ ...draft, body: e.target.value })} />
          {error && <Notice tone="bad">{error}</Notice>}
          <div className="flex gap-2"><Button disabled={draft.body.trim().length < 10} onClick={async () => { try { await api(`/submissions/${d.id}/clarifications`, draft); setDraft(null); setError(""); await reload(); } catch (e) { setError((e as Error).message); } }}>Save draft</Button><Button variant="outline" onClick={() => setDraft(null)}>Cancel</Button></div></div>}
      </Panel>
      {d.clarifications.map((c) => <Request key={`${c.id}-${c.revisions.length}`} {...p} c={c} />)}
      {!d.clarifications.length && !draft && <Panel><p className="text-sm">{d.recommendation?.system_action === "run_again" ? "No request was drafted, because part of this assessment did not complete. Run it again first, so the broker is not asked for something already sent." : "No question has been drafted."}</p></Panel>}
    </>
  );
}

const OUTCOMES = [["quote", "Quote", "Offer terms to the broker."], ["decline", "Decline", "Tell the broker Tarnfield will not offer terms."], ["refer", "Refer", ""]] as const;

export function DecisionPane({ d, open, reload, go, editable }: PaneProps) {
  const me = useMe();
  const [outcome, setOutcome] = useState("");
  const [reason, setReason] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const o = d.decision_options, r = d.recommendation;
  const exceptions = d.findings.filter((f) => f.is_exception);
  const target = { 2: "Senior Underwriter", 3: "Chief Underwriting Officer" }[o.referral_target];
  return (
    <>
      <Panel title="What the platform recommends">{r ? <><p className="font-semibold">{words(r.system_action)}</p><p className="text-sm">{r.system_reason}</p>{d.tiv.review && <p className="text-sm">Since then, {d.tiv.review.by} confirmed the insured value at {money(d.tiv.verified_amount)}.</p>}{r.rationale && <details className="mt-2 text-sm"><summary className="cursor-pointer font-medium text-primary">What the summary agent said</summary><p className="mt-1 max-w-[75ch] text-muted-foreground">{r.rationale}</p></details>}
        <p className="mt-2 text-xs text-muted-foreground">This is a workflow step. It is stored separately from your decision and never suggests a quote or decline.</p></> : <p className="text-sm">No recommendation is available.</p>}</Panel>
      <Panel title="Who may decide"><dl className="grid grid-cols-2 gap-3 text-sm sm:grid-cols-4">{[["Insured value (TIV)", d.tiv.verified ? money(d.tiv.verified_amount) : "Not confirmed"], ["Role needed", d.tiv.required_role ?? "Not known yet"], ["Your role", me.role_name], ["Referral", d.mandatory_referral ? "Mandatory" : "Not required"]].map(([k, v]) => <div key={k}><dt className="text-muted-foreground">{k}</dt><dd className="font-semibold">{v}</dd></div>)}</dl>{d.tiv.authority_reason && <div className="mt-3"><Notice tone="warn">{d.tiv.authority_reason}</Notice></div>}</Panel>
      {!!exceptions.length && <Panel title={`Exceptions to the appetite guide (${exceptions.length})`}><ul className="divide-y text-sm">{exceptions.map((f) => <li key={f.id} className="flex items-start gap-3 py-3.5 first:pt-0 last:pb-0"><ColourTag colour={colourOf(f)} /><div className="flex-1"><button type="button" className="text-left font-medium hover:underline" onClick={() => go("assessment", f.id)}>{f.criterion}</button><p className="text-muted-foreground">{f.explanation} Rule {f.rule_code}.</p></div>{f.evidence[0] && <button type="button" className="text-xs font-medium text-primary hover:underline" onClick={() => open(f.evidence)}>Show source</button>}</li>)}</ul></Panel>}
      {(!!d.decisions.length || !!d.reviews.length) && <Panel title="Previous reviews and decisions"><ol className="space-y-2 text-sm">
        {[...d.decisions.map((x) => ({ at: x.created_at, title: `${words(x.outcome)}${x.referred_to ? ` to ${x.referred_to}` : ""}`, by: `${x.by} (${x.user_role})`, reason: x.reason, key: `d${x.id}` })), ...d.reviews.map((x) => ({ at: x.created_at, title: words(x.kind === "tiv_verification" ? "tiv_check" : x.kind), by: x.by, reason: x.reason, key: `r${x.id}` }))].sort((a, b) => a.at.localeCompare(b.at)).map((x) =>
          <li key={x.key} className="border-l-2 border-primary pl-3"><b className="font-semibold">{x.title}</b> <span className="text-muted-foreground">by {x.by}, {when(x.at)}</span><p>{x.reason}</p></li>)}</ol></Panel>}
      {d.stage !== "decided" && <Panel title="Your decision">
        {!editable && <div className="mb-3"><Notice>You are viewing an earlier assessment. Open the current one to decide.</Notice></div>}
        <div className="grid gap-2 sm:grid-cols-3" role="radiogroup" aria-label="Decision">{OUTCOMES.map(([k, label, text]) => { const x = o.options[k]; return (
          <label key={k} className={cn("rounded border p-3 text-sm has-checked:border-primary has-checked:bg-secondary", x.allowed && editable ? "cursor-pointer" : "bg-muted text-muted-foreground")}>
            <span className="flex items-center gap-2 font-semibold"><input type="radio" name="outcome" disabled={!x.allowed || !editable} checked={outcome === k} onChange={() => setOutcome(k)} />{label}</span>
            <span className="mt-1 block text-xs">{x.allowed ? text || `Send to a ${target}.` : x.reason}</span></label>); })}</div>
        <label className="mt-3 block text-sm font-medium">Reason<Textarea className="mt-1 min-h-24" value={reason} onChange={(e) => setReason(e.target.value)} placeholder="Explain your decision. At least 10 characters." /></label>
        {error && <div className="mt-2"><Notice tone="bad">{error}</Notice></div>}
        <Button className="mt-3" disabled={busy || !editable || !outcome || !o.options[outcome].allowed || reason.trim().length < 10} onClick={async () => {
          setBusy(true); setError("");
          try { await api(`/submissions/${d.id}/decisions`, { outcome, reason: reason.trim(), assessment_id: d.assessment!.id }); setOutcome(""); setReason(""); await reload(); } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
        }}>{busy ? "Recording…" : "Record decision"}</Button></Panel>}
    </>
  );
}

export function Timeline({ rows }: { rows: AuditRow[] }) {
  return <ol className="text-sm">{rows.map((e) => (
    <li key={e.id} className="relative border-l-2 border-border pb-3 pl-4"><span aria-hidden className={cn("absolute top-1.5 -left-[5px] size-2 rounded-full", e.actor === "system" ? "bg-[#8a96a8]" : e.actor.startsWith("agent:") ? "bg-[#4a7fd0]" : "bg-navy")} />
      <p className="font-medium">{e.summary}</p><p className="text-xs text-muted-foreground">{e.actor.startsWith("agent:") ? `${words(e.actor.slice(6))} agent` : words(e.actor)}, {when(e.at)}</p>
      {!!Object.keys(e.data).length && <details className="text-xs"><summary className="cursor-pointer text-primary">Details</summary><pre className="mt-1 max-h-60 overflow-auto rounded bg-[#f4f6fa] p-2 whitespace-pre-wrap break-words">{JSON.stringify(e.data, null, 2)}</pre></details>}</li>))}</ol>;
}

export function History({ d }: PaneProps) {
  const { data, error } = useApi<AuditRow[]>(`/submissions/${d.id}/audit`, 10000);
  return <Panel title="Audit history">{data ? <Timeline rows={data} /> : <p className="text-sm">{error ?? "Loading…"}</p>}</Panel>;
}
