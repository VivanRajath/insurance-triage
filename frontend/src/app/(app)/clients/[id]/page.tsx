"use client";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
import { FileText, Pencil, Plus } from "lucide-react";
import { Status } from "@/components/bits";
import { ClientForm, type Client } from "@/components/client-form";
import { useCan } from "@/components/shell";
import { Button, buttonVariants } from "@/components/ui/button";
import { Timeline } from "@/components/workspace/actions";
import { day, money, useApi, words, type AuditRow, type Row } from "@/lib/api";

type Page = Client & {
  submissions: (Row & { value: string | null; decision: { outcome: string; by: string; at: string } | null })[];
  documents: { id: number; filename: string; submission_id: number; reference: string; uploaded_at: string }[]; activity: AuditRow[];
};
const card = "rounded-lg border bg-card";

export default function ClientPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const can = useCan()("submission.create");
  const { data: c, error, reload } = useApi<Page>(`/clients/${id}`, 8000);
  const [editing, setEditing] = useState(false);
  if (!c) return <p className="p-6 text-sm text-muted-foreground">{error ?? "Loading…"}</p>;
  const open = c.submissions.filter((s) => s.stage !== "decided").length;
  return (
    <div className="px-6 pt-6 pb-8">
      <Link href="/clients" className="text-sm font-medium text-primary hover:underline">All clients</Link>
      <header className="mt-1 flex flex-wrap items-start justify-between gap-3">
        <h1 className="text-2xl font-bold tracking-tight">{c.name}</h1>
        {can && <div className="flex gap-2"><Button variant="outline" onClick={() => setEditing(true)}><Pencil aria-hidden />Edit details</Button><Link href={`/submissions/new?client=${c.id}`} className={buttonVariants()}><Plus aria-hidden />Add submission</Link></div>}
      </header>
      <dl className="my-5 flex flex-wrap gap-x-10 gap-y-3 text-sm">{[["Client ID", c.reference], ["FEIN", c.fein || "Not known"], ["Contact", c.email || "Not given"], ["Submissions", `${c.submissions.length}, ${open} open`], ["Client since", day(c.created_at)]].map(([k, v]) => <div key={k}><dt className="text-muted-foreground">{k}</dt><dd className="font-semibold">{v}</dd></div>)}</dl>
      <section className={card}><h2 className="px-4 pt-4 pb-2 font-semibold">Submissions</h2>
        {c.submissions.length ? <div className="overflow-x-auto"><table className="w-full text-sm"><thead className="border-y bg-muted text-left"><tr>{["ID", "Received", "Broker", "Insured value", "Guide", "Stage", "Decision"].map((h) => <th key={h} className="px-4 py-2 font-semibold whitespace-nowrap">{h}</th>)}</tr></thead>
          <tbody>{c.submissions.map((s) => <tr key={s.id} className="cursor-pointer border-b last:border-0 hover:bg-[#f6f9fe]" onClick={() => router.push(`/submissions/${s.id}`)}>
            <td className="px-4 py-2.5 whitespace-nowrap"><Link href={`/submissions/${s.id}`} className="font-medium text-primary hover:underline" onClick={(e) => e.stopPropagation()}>{s.reference}</Link></td>
            <td className="px-4 whitespace-nowrap">{day(s.received_at)}</td><td className="px-4">{s.broker}</td><td className="px-4 whitespace-nowrap">{s.value ? money(s.value) : "Not known"}{s.value && s.tiv_status === "verification_required" && <span className="block text-xs text-[#6f4e00]">Not confirmed</span>}</td>
            <td className="px-4"><Status value={s.appetite_status} /></td><td className="px-4"><Status value={s.stage} /></td><td className="px-4">{s.decision ? <>{words(s.decision.outcome)}<span className="block text-xs text-muted-foreground">{s.decision.by}, {day(s.decision.at)}</span></> : <span className="text-muted-foreground">None yet</span>}</td></tr>)}</tbody></table></div>
          : <p className="px-4 pb-4 text-sm text-muted-foreground">No submissions yet. New ones with this name or tax number appear here automatically.</p>}</section>
      <div className="mt-5 grid items-start gap-5 xl:grid-cols-2">
        <section className={`${card} p-4`}><h2 className="mb-2 font-semibold">Documents ({c.documents.length})</h2>
          <ul className="max-h-96 divide-y overflow-y-auto text-sm">{c.documents.map((x) => <li key={x.id} className="flex items-center gap-2 py-2"><FileText className="size-4 shrink-0 text-muted-foreground" aria-hidden /><a href={`/api/documents/${x.id}/file`} target="_blank" rel="noreferrer" className="min-w-0 flex-1 truncate font-medium text-primary hover:underline">{x.filename}</a><span className="text-xs whitespace-nowrap text-muted-foreground">{x.reference}</span></li>)}</ul>
          {!c.documents.length && <p className="text-sm text-muted-foreground">No documents yet.</p>}</section>
        <section className={`${card} p-4`}><h2 className="mb-3 font-semibold">Recent activity</h2><div className="max-h-96 overflow-y-auto pl-1.5"><Timeline rows={c.activity} /></div></section>
      </div>
      {editing && <ClientForm client={c} onClose={() => setEditing(false)} onSaved={async () => { setEditing(false); await reload(); }} />}
    </div>
  );
}
