"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Plus } from "lucide-react";
import { Status } from "@/components/bits";
import { ClientForm, type Client } from "@/components/client-form";
import { PageHead, useCan } from "@/components/shell";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { day, useApi, type Row } from "@/lib/api";

type Listed = Client & { submissions: number; open: number; last_received: string | null; brokers: string[] };

export default function Clients() {
  const router = useRouter();
  const can = useCan();
  const { data: d, error } = useApi<{ clients: Listed[]; unfiled: Row[] }>("/clients", 10000);
  const [q, setQ] = useState("");
  const [adding, setAdding] = useState(false);
  const rows = (d?.clients ?? []).filter((c) => `${c.reference} ${c.name} ${c.fein} ${c.brokers.join(" ")}`.toLowerCase().includes(q.toLowerCase()));
  return (
    <>
      <PageHead title="Clients">{can("submission.create") && <Button onClick={() => setAdding(true)}><Plus aria-hidden />Add client</Button>}</PageHead>
      <div className="space-y-6 px-6 pb-8">
        <div>
          <Input className="mb-3 h-8 w-72 bg-card" placeholder="Search name, ID, FEIN, broker" aria-label="Search clients" value={q} onChange={(e) => setQ(e.target.value)} />
          <div className="overflow-x-auto rounded-lg border bg-card">
            <table className="w-full text-sm">
              <thead className="border-b bg-muted text-left"><tr>{["ID", "Client", "FEIN", "Brokers", "Submissions", "Open", "Last received"].map((h) => <th key={h} className="px-3 py-2 font-semibold whitespace-nowrap">{h}</th>)}</tr></thead>
              <tbody>{rows.map((c) => (
                <tr key={c.id} className="cursor-pointer border-b last:border-0 hover:bg-[#f6f9fe]" onClick={() => router.push(`/clients/${c.id}`)}>
                  <td className="px-3 py-2.5 whitespace-nowrap"><Link href={`/clients/${c.id}`} className="font-medium text-primary hover:underline" onClick={(e) => e.stopPropagation()}>{c.reference}</Link></td>
                  <td className="px-3 font-semibold">{c.name}</td><td className="px-3 whitespace-nowrap">{c.fein || <span className="text-muted-foreground">Not known</span>}</td>
                  <td className="px-3 text-muted-foreground">{c.brokers.join(", ")}</td><td className="px-3">{c.submissions}</td><td className="px-3">{c.open}</td>
                  <td className="px-3 whitespace-nowrap">{c.last_received ? day(c.last_received) : <span className="text-muted-foreground">None yet</span>}</td>
                </tr>))}</tbody>
            </table>
            {!rows.length && <p className="p-8 text-center text-sm text-muted-foreground">{error ?? (!d ? "Loading…" : d.clients.length ? "No clients match this search." : "No clients yet. One is created for each new business.")}</p>}
          </div>
        </div>
        {!!d?.unfiled.length && <section><h2 className="font-semibold">Submissions without a client</h2><p className="mb-2 text-sm text-muted-foreground">The business name was missing or unclear. Open one and choose its client.</p>
          <ul className="divide-y rounded-lg border bg-card text-sm">{d.unfiled.map((s) => <li key={s.id}><Link href={`/submissions/${s.id}`} className="flex flex-wrap items-center justify-between gap-3 px-4 py-2.5 hover:bg-[#f6f9fe]"><span><b className="font-medium text-primary">{s.reference}</b> {s.business_name === "Name pending extraction" ? "Name not known yet" : s.business_name}, from {s.broker}</span><Status value={s.stage} /></Link></li>)}</ul></section>}
      </div>
      {adding && <ClientForm onClose={() => setAdding(false)} onSaved={(c) => router.push(`/clients/${c.id}`)} />}
    </>
  );
}
