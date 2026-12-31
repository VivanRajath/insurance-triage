"use client";
import Link from "next/link";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { COLOURS, ORDER } from "@/components/bits";
import { PageHead } from "@/components/shell";
import { duration, useApi, words, type Colour } from "@/lib/api";
import { cn } from "@/lib/utils";

type Dash = {
  total: number; new: number; pending_review: number; mandatory_referrals: number; missing_information: number; tiv_pending: number; decided: number;
  avg_preparation_seconds: number | null; avg_decision_seconds: number | null; by_stage: Record<string, number>; colours: Partial<Record<Colour, number>>;
  top_exceptions: { rule: string; count: number }[]; volume: { day: string; count: number }[];
};
const axis = { fontSize: 12, fill: "#56657c" };

export default function Dashboard() {
  const { data: d, error } = useApi<Dash>("/dashboard", 15000);
  if (!d) return <p className="p-6 text-sm text-muted-foreground">{error ?? "Loading…"}</p>;
  const attention = [
    { label: "Mandatory referrals", value: d.mandatory_referrals, href: "/submissions?view=referral" },
    { label: "Insured values to confirm", value: d.tiv_pending, href: "/submissions?view=tiv" },
    { label: "Missing information", value: d.missing_information, href: "/submissions?view=missing" },
    { label: "Pending review", value: d.pending_review, href: "/submissions?view=review" },
  ];
  const stages = Object.entries(d.by_stage).map(([k, v]) => ({ name: words(k), count: v })).sort((a, b) => b.count - a.count);
  const sum = ORDER.reduce((n, c) => n + (d.colours[c] ?? 0), 0);
  return (
    <>
      <PageHead title="Dashboard" />
      <div className="space-y-5 px-6 pb-8">
        <section aria-label="Needs attention" className="grid grid-cols-2 divide-x divide-y overflow-hidden rounded-lg border bg-card lg:grid-cols-4 lg:divide-y-0">
          {attention.map((a) => (
            <Link key={a.label} href={a.href} className="px-5 py-4 hover:bg-muted"><span className="block text-3xl font-bold">{a.value}</span><span className="text-sm text-muted-foreground">{a.label}</span></Link>
          ))}
        </section>
        <dl className="grid grid-cols-2 gap-x-8 gap-y-3 text-sm md:grid-cols-5">
          {[["Total submissions", d.total], ["New in the last 7 days", d.new], ["Completed decisions", d.decided], ["Average time to prepare", duration(d.avg_preparation_seconds)], ["Average time to final decision", duration(d.avg_decision_seconds)]].map(([k, v]) => (
            <div key={k}><dt className="text-muted-foreground">{k}</dt><dd className="text-lg font-semibold">{v}</dd></div>
          ))}
        </dl>
        <div className="grid gap-5 xl:grid-cols-2">
          <section className="rounded-lg border bg-card p-5"><h2 className="mb-3 font-semibold">Submissions received, last 14 days</h2>
            <div className="h-56"><ResponsiveContainer><BarChart data={d.volume} margin={{ left: -24, right: 8 }}>
              <CartesianGrid vertical={false} stroke="#e5eaf1" />
              <XAxis dataKey="day" tickFormatter={(v: string) => `${Number(v.slice(5, 7))}/${Number(v.slice(8))}`} tick={axis} axisLine={false} tickLine={false} />
              <YAxis allowDecimals={false} tick={axis} axisLine={false} tickLine={false} />
              <Tooltip cursor={{ fill: "#edf1f7" }} formatter={(v) => [v, "Received"]} />
              <Bar dataKey="count" fill="#2a62b8" radius={[4, 4, 0, 0]} maxBarSize={22} isAnimationActive={false} />
            </BarChart></ResponsiveContainer></div></section>
          <section className="rounded-lg border bg-card p-5"><h2 className="mb-3 font-semibold">Submissions by stage</h2>
            <div className="h-56"><ResponsiveContainer><BarChart data={stages} layout="vertical" margin={{ left: 40, right: 28 }}>
              <XAxis type="number" hide allowDecimals={false} /><YAxis type="category" dataKey="name" width={110} tick={axis} axisLine={false} tickLine={false} />
              <Tooltip cursor={{ fill: "#edf1f7" }} formatter={(v) => [v, "Submissions"]} />
              <Bar dataKey="count" fill="#2a62b8" radius={[0, 4, 4, 0]} maxBarSize={18} isAnimationActive={false} label={{ position: "right", fontSize: 12, fill: "#14233b" }} />
            </BarChart></ResponsiveContainer></div></section>
          <section className="rounded-lg border bg-card p-5"><h2 className="mb-1 font-semibold">Checks across current assessments</h2>
            <p className="mb-4 text-sm text-muted-foreground">{sum} individual checks. Colours are never averaged.</p>
            <ul className="space-y-3">{ORDER.map((c) => (
              <li key={c} className="grid grid-cols-[13rem_1fr_2.5rem] items-center gap-3 text-sm max-sm:grid-cols-[1fr_2.5rem]">
                <span><b className="font-semibold">{COLOURS[c].label}</b> <span className="text-muted-foreground">{COLOURS[c].meaning}</span></span>
                <span className="h-3 max-sm:hidden"><span className={cn("block h-full rounded-r", COLOURS[c].fill)} style={{ width: `${sum ? (100 * (d.colours[c] ?? 0)) / sum : 0}%` }} /></span>
                <span className="text-right font-semibold">{d.colours[c] ?? 0}</span></li>))}</ul></section>
          <section className="rounded-lg border bg-card p-5"><h2 className="mb-3 font-semibold">Most frequent exceptions to the guide</h2>
            {d.top_exceptions.length ? <table className="w-full text-sm"><thead><tr className="border-b text-left text-muted-foreground"><th className="py-1.5 font-medium">Guide rule</th><th className="text-right font-medium">Submissions</th></tr></thead>
              <tbody>{d.top_exceptions.map((x) => <tr key={x.rule} className="border-b last:border-0"><td className="py-1.5">{x.rule}</td><td className="text-right">{x.count}</td></tr>)}</tbody></table>
              : <p className="text-sm text-muted-foreground">No exceptions in current assessments.</p>}</section>
        </div>
      </div>
    </>
  );
}
