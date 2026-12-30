"use client";
import { useState } from "react";
import { COLOURS, Notice, ORDER, Status } from "@/components/bits";
import { PageHead, useCan } from "@/components/shell";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { api, useApi, words, type Colour, type Rule } from "@/lib/api";

type Settings = { min_confidence: number; tiv_tolerance: number; colours: Record<string, Colour> };
type Guide = { id: number; version: number; status: string; notes: string; settings: Settings; rules: Rule[] };
type Index = { versions: Omit<Guide, "rules">[]; authority: { role: string; limit: string }[] };
const OUTCOME: Record<string, string> = { eligible: "Eligible", refer: "Refer", outside: "Outside appetite, refer", info: "Ask for information" };
const OP: Record<string, string> = { in: "is one of", not_in: "is not one of", gt: "is above", gte: "is at least", lt: "is below", lte: "is at most", eq: "is" };
const NAMES: Record<string, string> = { outside: "Outside appetite", refer: "Must be referred", tiv_conflict_crossing_authority: "TIV conflict that changes authority", tiv_conflict: "TIV conflict", missing: "Missing information", inconsistent: "Inconsistent information", eligible: "Verified and eligible", judgement: "Needs judgement", unverified: "Evidence not confirmed" };
const text = (v: unknown) => (Array.isArray(v) ? v.join(", ") : typeof v === "number" ? v.toLocaleString("en-US", { useGrouping: v > 9999 }) : String(v));
const box = "h-8 rounded border border-input bg-card px-2 text-sm";

function RuleForm({ rule, gid, done }: { rule: Rule; gid: number; done: () => void }) {
  const [r, setR] = useState({ title: rule.title, text: rule.text, outcome: rule.outcome, active: rule.active, value: text(rule.value).replace(/(\d),(?=\d)/g, "$1") });
  const [error, setError] = useState("");
  const save = async () => {
    const value = typeof rule.value === "number" ? Number(r.value) : typeof rule.value === "boolean" ? r.value === "true" : r.value.split(",").map((x) => x.trim()).filter(Boolean);
    if (Number.isNaN(value)) return setError("Enter a number");
    try { await api(`/guides/${gid}/rules/${rule.id}`, { ...r, value }, "PUT"); done(); } catch (e) { setError((e as Error).message); }
  };
  return (
    <div className="space-y-3">
      <label className="block text-sm font-medium">Title<Input className="mt-1" value={r.title} onChange={(e) => setR({ ...r, title: e.target.value })} /></label>
      <label className="block text-sm font-medium">Applies when {words(rule.fact).toLowerCase()} {OP[rule.op] ?? rule.op}<Input className="mt-1" readOnly={typeof rule.value === "boolean"} value={r.value} onChange={(e) => setR({ ...r, value: e.target.value })} /></label>
      <label className="block text-sm font-medium">Result<select className={`${box} mt-1 block w-full`} value={r.outcome} onChange={(e) => setR({ ...r, outcome: e.target.value })}>{Object.entries(OUTCOME).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
      <label className="block text-sm font-medium">Wording<Textarea className="mt-1" value={r.text} onChange={(e) => setR({ ...r, text: e.target.value })} /></label>
      <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={r.active} onChange={(e) => setR({ ...r, active: e.target.checked })} />Rule is active</label>
      {error && <Notice tone="bad">{error}</Notice>}
      <Button onClick={save}>Save rule</Button>
    </div>
  );
}

function SettingsForm({ g, editable, reload }: { g: Guide; editable: boolean; reload: () => void }) {
  const [s, setS] = useState(g.settings);
  const [msg, setMsg] = useState<["info" | "bad", string] | null>(null);
  return (
    <section className="rounded-lg border bg-card p-5"><h2 className="mb-3 font-semibold">Classification settings</h2>
      <div className="grid gap-x-6 gap-y-2 text-sm md:grid-cols-2">{Object.entries(s.colours).map(([k, c]) => <label key={k} className="flex items-center justify-between gap-2">{NAMES[k] ?? k}
        <select disabled={!editable} className={box} value={c} onChange={(e) => setS({ ...s, colours: { ...s.colours, [k]: e.target.value as Colour } })}>{ORDER.map((x) => <option key={x} value={x}>{COLOURS[x].label}</option>)}</select></label>)}
        <label className="flex items-center justify-between gap-2">Minimum confidence for green<Input disabled={!editable} className="w-24" type="number" step="0.05" min="0.5" max="1" value={s.min_confidence} onChange={(e) => setS({ ...s, min_confidence: Number(e.target.value) })} /></label>
        <label className="flex items-center justify-between gap-2">TIV tolerance in dollars<Input disabled={!editable} className="w-24" type="number" min="0" max="1000" value={s.tiv_tolerance} onChange={(e) => setS({ ...s, tiv_tolerance: Number(e.target.value) })} /></label></div>
      {msg && <div className="mt-3"><Notice tone={msg[0]}>{msg[1]}</Notice></div>}
      {editable && <Button className="mt-3" onClick={async () => { try { await api(`/guides/${g.id}/settings`, { settings: s, notes: g.notes }, "PUT"); setMsg(["info", "Settings saved."]); reload(); } catch (e) { setMsg(["bad", (e as Error).message]); } }}>Save settings</Button>}
    </section>
  );
}

export default function GuidePage() {
  const can = useCan()("guide.edit");
  const { data: index, reload: reloadIndex } = useApi<Index>("/guides");
  const [picked, setPicked] = useState<number | null>(null);
  const current = index?.versions.find((v) => v.id === picked) ?? index?.versions.find((v) => v.status === "published");
  const { data: g, reload } = useApi<Guide>(current ? `/guides/${current.id}` : null);
  const [edit, setEdit] = useState<Rule | null>(null);
  const [error, setError] = useState("");
  const act = async (f: () => Promise<unknown>) => { setError(""); try { await f(); await reloadIndex(); await reload(); } catch (e) { setError((e as Error).message); } };
  if (!index || !g) return <p className="p-6 text-sm text-muted-foreground">Loading…</p>;
  const draft = g.status === "draft" && can;
  const criteria = [...new Set(g.rules.map((r) => r.criterion))];
  return (
    <>
      <PageHead title="Appetite guide"><div className="flex flex-wrap items-center gap-2">
        <select aria-label="Guide version" className={box} value={g.id} onChange={(e) => setPicked(Number(e.target.value))}>{index.versions.map((v) => <option key={v.id} value={v.id}>Version {v.version}, {v.status}</option>)}</select><Status value={g.status} />
        {can && !index.versions.some((v) => v.status === "draft") && <Button onClick={() => act(async () => { const r = await api<{ id: number }>("/guides/draft", {}); setPicked(r.id); })}>Create draft</Button>}
        {draft && <Button onClick={() => act(() => api(`/guides/${g.id}/publish`, {}))}>Publish version {g.version}</Button>}</div></PageHead>
      <div className="space-y-5 px-6 pb-8">
        <Notice>This guide is fictional and illustrative. {g.status === "draft" ? "The draft has no effect until it is published." : "Published versions never change. Each assessment keeps the version it was made with."}</Notice>
        {error && <Notice tone="bad">{error}</Notice>}
        <section className="rounded-lg border bg-card p-5"><h2 className="mb-2 font-semibold">Decision authority</h2><p className="mb-2 text-sm text-muted-foreground">Confirmed limits. They are fixed in the platform and are not part of the editable guide.</p>
          <dl className="grid gap-3 text-sm md:grid-cols-3">{index.authority.map((a) => <div key={a.role}><dt className="font-semibold">{a.role}</dt><dd>{a.limit}</dd></div>)}</dl></section>
        <div className="overflow-x-auto rounded-lg border bg-card"><table className="w-full text-sm"><thead className="border-b bg-muted text-left"><tr>{["Rule", "Page", "Requirement", "Applies when", "Result", ""].map((h) => <th key={h} className="px-3 py-2 font-semibold">{h}</th>)}</tr></thead>
          {criteria.map((c) => <tbody key={c}><tr><th colSpan={6} className="border-b bg-[#f6f9fe] px-3 py-1.5 text-left font-semibold">{c}</th></tr>{g.rules.filter((r) => r.criterion === c).map((r) => (
            <tr key={r.id} className="border-b align-top"><td className="px-3 py-2 font-medium whitespace-nowrap">{r.code}{!r.active && <span className="block text-xs text-muted-foreground">Inactive</span>}</td><td className="px-3 py-2">{r.page}</td><td className="max-w-md px-3 py-2">{r.text}</td><td className="max-w-xs px-3 py-2">{OP[r.op] ?? r.op} {typeof r.value === "boolean" ? (r.value ? "supplied" : "not supplied") : text(r.value).replaceAll("_", " ")}</td><td className="px-3 py-2 whitespace-nowrap">{OUTCOME[r.outcome]}</td>
              <td className="px-3 py-1.5">{draft && <Button variant="outline" size="sm" onClick={() => setEdit(r)}>Edit</Button>}</td></tr>))}</tbody>)}</table></div>
        <SettingsForm key={g.id} g={g} editable={draft} reload={reload} />
      </div>
      <Dialog open={!!edit} onOpenChange={(o) => !o && setEdit(null)}><DialogContent className="sm:max-w-lg"><DialogTitle className="text-base font-semibold">Edit rule {edit?.code}</DialogTitle>{edit && <RuleForm rule={edit} gid={g.id} done={() => { setEdit(null); reload(); }} />}</DialogContent></Dialog>
    </>
  );
}
