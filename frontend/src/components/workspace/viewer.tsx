"use client";
/* eslint-disable @next/next/no-img-element -- page images are private and rendered per request */
import { useEffect, useRef } from "react";
import { ChevronLeft, ChevronRight, ExternalLink, FileSpreadsheet, FileText } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useApi, type Doc, type Source } from "@/lib/api";
import { cn } from "@/lib/utils";

export type View = { doc: number; page: number; sheet?: string; refs: string[]; nonce: number };
type Sheet = { sheet: string; hidden: boolean; rows: { c: string; v: string; f: string | null }[][] };

function SheetView({ doc, view, sources, onSheet }: { doc: Doc; view: View; sources: Record<string, Source>; onSheet: (s: string) => void }) {
  const { data, error } = useApi<Sheet[]>(`/documents/${doc.id}/sheets`);
  const box = useRef<HTMLDivElement>(null);
  const marked = new Set(view.refs.map((r) => sources[r]).filter((s) => s?.document_id === doc.id).map((s) => `${s.sheet}!${s.cell}`));
  const current = data?.find((s) => s.sheet === view.sheet) ?? data?.[0];
  useEffect(() => { box.current?.querySelector("[data-hit]")?.scrollIntoView({ block: "center", inline: "center" }); }, [view.nonce, current]);
  if (!data) return <p className="p-4 text-sm text-muted-foreground">{error ?? "Loading workbook…"}</p>;
  if (!current) return <p className="p-4 text-sm">This workbook could not be read.</p>;
  return (
    <>
      <div ref={box} className="flex-1 overflow-auto bg-white">
        <table className="border-collapse text-xs"><thead><tr><th className="sticky top-0 left-0 z-20 border bg-muted px-2" />{current.rows[0]?.map((c) => <th key={c.c} className="sticky top-0 z-10 border bg-muted px-2 py-1 font-medium text-muted-foreground">{c.c.replace(/\d+/, "")}</th>)}</tr></thead>
          <tbody>{current.rows.map((r, i) => <tr key={i}><th className="sticky left-0 border bg-muted px-2 font-medium text-muted-foreground">{r[0]?.c.replace(/\D+/, "")}</th>
            {r.map((c) => { const hit = marked.has(`${current.sheet}!${c.c}`); return (
              <td key={c.c} data-hit={hit || undefined} title={c.f ?? undefined} className={cn("max-w-60 truncate border px-2 py-1 whitespace-nowrap", /^-?\d+(\.\d+)?$/.test(c.v) && "text-right", hit && "bg-[#ffe9a3] font-semibold outline-2 -outline-offset-1 outline-[#c98a00]")}>
                {/^-?\d{5,}(\.\d+)?$/.test(c.v) ? Number(c.v).toLocaleString("en-US") : c.v}</td>); })}</tr>)}</tbody></table>
      </div>
      <div className="flex gap-1 border-t bg-card px-2 py-1">{data.map((s) => <button key={s.sheet} type="button" onClick={() => onSheet(s.sheet)} className={cn("rounded px-2 py-1 text-xs", s === current ? "bg-secondary font-semibold" : "hover:bg-muted")}>{s.sheet}{s.hidden && " (hidden)"}</button>)}</div>
    </>
  );
}

export function Viewer({ docs, sources, view, setView }: { docs: Doc[]; sources: Record<string, Source>; view: View; setView: (v: View) => void }) {
  const doc = docs.find((d) => d.id === view.doc) ?? docs[0];
  const box = useRef<HTMLDivElement>(null);
  const go = (v: Partial<View>) => setView({ ...view, refs: [], ...v, nonce: view.nonce + 1 });
  const scroll = () => { box.current?.querySelector("[data-hit]")?.scrollIntoView({ block: "center" }); };
  useEffect(scroll, [view.nonce]);
  if (!doc) return <p className="p-4 text-sm text-muted-foreground">No documents.</p>;
  const boxes = view.refs.map((r) => sources[r]).filter((s) => s?.document_id === doc.id && s.page === view.page && s.bbox);
  return (
    <div className="flex h-full flex-col">
      <div className="flex gap-1 overflow-x-auto border-b bg-card px-2 py-1.5" role="group" aria-label="Documents">
        {docs.map((d) => { const Icon = d.kind === "pdf" ? FileText : FileSpreadsheet; return (
          <button key={d.id} type="button" aria-pressed={d.id === doc.id} onClick={() => go({ doc: d.id, page: 1, sheet: undefined })}
            className={cn("flex shrink-0 items-center gap-1.5 rounded px-2 py-1 text-xs", d.id === doc.id ? "bg-secondary font-semibold text-secondary-foreground" : "hover:bg-muted")}><Icon className="size-3.5" aria-hidden />{d.filename}</button>); })}
      </div>
      {!!doc.parse_notes.length && <p className="border-b bg-[#fdf8e8] px-3 py-1.5 text-xs">{doc.parse_notes.join(". ")}</p>}
      {doc.kind === "xlsx" ? <SheetView doc={doc} view={view} sources={sources} onSheet={(sheet) => go({ sheet })} /> : (
        <>
          <div ref={box} className="flex-1 overflow-auto bg-[#dfe5ee] p-4">
            {doc.page_count > 0 && <div className="relative mx-auto max-w-3xl bg-white shadow-sm">
              <img key={`${doc.id}-${view.page}`} src={`/api/documents/${doc.id}/pages/${view.page}.png`} alt={`${doc.filename}, page ${view.page}`} className="block min-h-40 w-full" onLoad={scroll} />
              {boxes.map((s, i) => <span key={i} data-hit className="absolute rounded-sm bg-[#ffd54a]/45 outline-2 outline-[#c98a00]"
                style={{ left: `${s.bbox![0] * 100 - 0.4}%`, top: `${s.bbox![1] * 100 - 0.3}%`, width: `${(s.bbox![2] - s.bbox![0]) * 100 + 0.8}%`, height: `${(s.bbox![3] - s.bbox![1]) * 100 + 0.6}%` }} />)}
            </div>}
          </div>
          <div className="flex items-center justify-between border-t bg-card px-2 py-1 text-xs">
            <span className="flex items-center gap-1"><Button variant="ghost" size="icon-sm" aria-label="Previous page" disabled={view.page <= 1} onClick={() => go({ page: view.page - 1 })}><ChevronLeft /></Button>Page {view.page} of {doc.page_count}
              <Button variant="ghost" size="icon-sm" aria-label="Next page" disabled={view.page >= doc.page_count} onClick={() => go({ page: view.page + 1 })}><ChevronRight /></Button></span>
            <a href={`/api/documents/${doc.id}/file`} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 px-2 font-medium text-primary hover:underline">Open original<ExternalLink className="size-3" aria-hidden /></a>
          </div>
        </>)}
    </div>
  );
}
