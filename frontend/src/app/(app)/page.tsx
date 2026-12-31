"use client";
import Link from "next/link";
import { ChevronRight, Plus } from "lucide-react";
import { Notice, Status } from "@/components/bits";
import { PageHead, useCan } from "@/components/shell";
import { buttonVariants } from "@/components/ui/button";
import { day, useApi } from "@/lib/api";

type Item = { id: number; reference: string; business_name: string; broker: string; priority: string; received_at: string; action: string; why: string; section: string };

const name = (r: Item) => (r.business_name === "Name pending extraction" ? "Name not known yet" : r.business_name);

/** The first screen: what this person can do now, most urgent first, and what is waiting on somebody else. */
export default function MyWork() {
  const can = useCan();
  const { data: d, error } = useApi<{ yours: Item[]; waiting: Item[]; more: boolean }>("/my-work", 8000);
  if (!d) return <p className="p-6 text-sm text-muted-foreground">{error ?? "Loading…"}</p>;
  return (
    <>
      <PageHead title="Needs your action">{can("submission.create") && <Link href="/submissions/new" className={buttonVariants()}><Plus aria-hidden />Add submission</Link>}</PageHead>
      <div className="max-w-5xl space-y-8 px-6 pb-8">
        {d.yours.length ? (
          <ul className="divide-y overflow-hidden rounded-lg border bg-card">{d.yours.map((r) => (
            <li key={r.id}><Link href={`/submissions/${r.id}?tab=${r.section}`} className="flex flex-wrap items-center gap-x-5 gap-y-2 px-5 py-4 hover:bg-[#f6f9fe] focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring">
              <span className="min-w-0 flex-1 basis-80"><span className="flex flex-wrap items-center gap-2"><b className="text-base font-semibold">{name(r)}</b><Status value={r.priority} /></span>
                <span className="mt-0.5 block text-sm">{r.why}</span><span className="mt-0.5 block text-xs text-muted-foreground">{r.reference} from {r.broker}, received {day(r.received_at)}</span></span>
              <span className="inline-flex items-center gap-1 text-sm font-semibold text-primary">{r.action}<ChevronRight className="size-4" aria-hidden /></span></Link></li>))}</ul>
        ) : <Notice>Nothing needs you right now.{d.waiting.length > 0 && " The submissions below are waiting on somebody else."}</Notice>}
        {d.waiting.length > 0 && <section><h2 className="mb-2 font-semibold">Waiting on somebody else</h2>
          <ul className="divide-y rounded-lg border bg-card text-sm">{d.waiting.map((r) => (
            <li key={r.id}><Link href={`/submissions/${r.id}?tab=${r.section}`} className="flex flex-wrap justify-between gap-x-5 px-5 py-2.5 hover:bg-[#f6f9fe]"><span className="font-medium">{name(r)}</span><span className="text-muted-foreground">{r.action}</span></Link></li>))}</ul></section>}
        {d.more && <p className="text-sm text-muted-foreground">This list covers the 100 most urgent open submissions. <Link href="/submissions" className="font-medium text-primary hover:underline">See all submissions</Link></p>}
      </div>
    </>
  );
}
