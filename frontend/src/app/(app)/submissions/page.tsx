"use client";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { ArrowDown, ArrowUp, Plus } from "lucide-react";
import { Status, Strip } from "@/components/bits";
import { PageHead, useCan } from "@/components/shell";
import { buttonVariants } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { day, useApi, words, type Row } from "@/lib/api";

const RANK: Record<string, number> = { urgent: 4, high: 3, normal: 2, low: 1, unrated: 0 };
const VIEWS: Record<string, [string, (r: Row) => boolean]> = {
  all: ["All submissions", () => true],
  review: ["Pending review", (r) => ["ready_for_review", "awaiting_information", "tiv_verification", "referred"].includes(r.stage)],
  referral: ["Mandatory referrals", (r) => r.mandatory_referral && r.stage !== "decided"],
  tiv: ["Insured value to confirm", (r) => r.tiv_status === "verification_required" && r.stage !== "decided"],
  missing: ["Missing information", (r) => !!r.colours.YELLOW && r.stage !== "decided"],
  decided: ["Decided", (r) => r.stage === "decided"],
};
const COLUMNS: [string, string, (r: Row) => string | number][] = [
  ["reference", "ID", (r) => r.id], ["business", "Business", (r) => r.business_name.toLowerCase()], ["broker", "Broker", (r) => r.broker.toLowerCase()],
  ["received", "Received", (r) => r.received_at], ["priority", "Priority", (r) => RANK[r.priority] ?? 0], ["criteria", "Checks", (r) => (r.colours.RED ?? 0) * 1000 + (r.colours.YELLOW ?? 0)],
  ["appetite", "Guide", (r) => r.appetite_status], ["tiv", "Insured value", (r) => r.tiv_status], ["stage", "Stage", (r) => r.stage], ["assigned", "Underwriter", (r) => r.assigned_to ?? "~"],
];
const select = "h-8 rounded border border-input bg-card px-2 text-sm";

function Inbox() {
  const router = useRouter();
  const can = useCan();
  const view = useSearchParams().get("view") ?? "all";
  const { data, error } = useApi<Row[]>("/submissions", 6000);
  const [q, setQ] = useState("");
  const [stage, setStage] = useState("");
  const [priority, setPriority] = useState("");
  const [sort, setSort] = useState<[string, 1 | -1]>(["priority", -1]);
  const key = COLUMNS.find((c) => c[0] === sort[0])![2];
  const rows = (data ?? []).filter((VIEWS[view] ?? VIEWS.all)[1])
    .filter((r) => !q || `${r.reference} ${r.business_name} ${r.broker} ${r.assigned_to ?? ""}`.toLowerCase().includes(q.toLowerCase()))
    .filter((r) => (!stage || r.stage === stage) && (!priority || r.priority === priority))
    .sort((a, b) => { const x = key(a), y = key(b); return (x < y ? -1 : x > y ? 1 : b.id - a.id) * (x === y ? 1 : sort[1]); });
  return (
    <>
      <PageHead title="Submissions">{can("submission.create") && <Link href="/submissions/new" className={buttonVariants()}><Plus aria-hidden />Add submission</Link>}</PageHead>
      <div className="px-6 pb-8">
        <div className="mb-3 flex flex-wrap gap-2">
          <Input className="h-8 w-64 bg-card" placeholder="Search ID, business, broker" aria-label="Search" value={q} onChange={(e) => setQ(e.target.value)} />
          <select aria-label="View" className={select} value={view} onChange={(e) => router.replace(`/submissions?view=${e.target.value}`)}>{Object.entries(VIEWS).map(([k, v]) => <option key={k} value={k}>{v[0]}</option>)}</select>
          <select aria-label="Stage" className={select} value={stage} onChange={(e) => setStage(e.target.value)}><option value="">Any stage</option>{[...new Set((data ?? []).map((r) => r.stage))].map((s) => <option key={s} value={s}>{words(s)}</option>)}</select>
          <select aria-label="Priority" className={select} value={priority} onChange={(e) => setPriority(e.target.value)}><option value="">Any priority</option>{["urgent", "high", "normal", "low"].map((s) => <option key={s} value={s}>{words(s)}</option>)}</select>
        </div>
        <div className="overflow-x-auto rounded-lg border bg-card">
          <table className="w-full text-[13px]">
            <thead className="border-b bg-muted text-left"><tr>{COLUMNS.map(([k, label]) => (
              <th key={k} className="px-2 py-2 font-semibold whitespace-nowrap" aria-sort={sort[0] === k ? (sort[1] === 1 ? "ascending" : "descending") : "none"}>
                <button type="button" className="inline-flex items-center gap-1" onClick={() => setSort(([c, d]) => [k, c === k ? (-d as 1 | -1) : 1])}>{label}{sort[0] === k && (sort[1] === 1 ? <ArrowUp className="size-3" /> : <ArrowDown className="size-3" />)}</button></th>))}</tr></thead>
            <tbody>{rows.map((r) => (
              <tr key={r.id} className="cursor-pointer border-b last:border-0 hover:bg-[#f6f9fe]" onClick={() => router.push(`/submissions/${r.id}`)}>
                <td className="px-2 py-2.5 whitespace-nowrap"><Link href={`/submissions/${r.id}`} className="font-medium text-primary hover:underline" onClick={(e) => e.stopPropagation()}>{r.reference}</Link></td>
                <td className="min-w-40 px-2 font-semibold">{r.business_name}</td><td className="min-w-36 px-2 text-muted-foreground">{r.broker}</td><td className="px-2 whitespace-nowrap">{day(r.received_at)}</td>
                <td className="px-2"><Status value={r.priority} /></td><td className="px-2"><Strip counts={r.colours} className="w-20" /></td><td className="px-2"><Status value={r.appetite_status} /></td>
                <td className="px-2"><Status value={r.tiv_status} /></td><td className="px-2"><Status value={r.stage} /></td><td className="px-2 whitespace-nowrap">{r.assigned_to ?? <span className="text-muted-foreground">Unassigned</span>}</td>
              </tr>))}</tbody>
          </table>
          {!rows.length && <p className="p-8 text-center text-sm text-muted-foreground">{error ?? (!data ? "Loading…" : data.length ? "No submissions match these filters." : "No submissions yet. Add one to start.")}</p>}
        </div>
      </div>
    </>
  );
}

export default function Page() {
  return <Suspense><Inbox /></Suspense>;
}
