"use client";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { FileSpreadsheet, FileText, Upload, X } from "lucide-react";
import { Notice } from "@/components/bits";
import { PageHead, useCan } from "@/components/shell";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api } from "@/lib/api";

export default function NewSubmission() {
  const router = useRouter();
  const can = useCan();
  const [files, setFiles] = useState<File[]>([]);
  const [broker, setBroker] = useState("");
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const add = (list: FileList | null) => list && setFiles((f) => [...f, ...Array.from(list).filter((n) => !f.some((o) => o.name === n.name && o.size === n.size))]);
  if (!can("submission.create")) return <><PageHead title="Add submission" /><div className="px-6"><Notice>Your role cannot add submissions.</Notice></div></>;
  return (
    <>
      <PageHead title="Add submission" />
      <form className="mx-6 max-w-2xl space-y-5 rounded-lg border bg-card p-6" onSubmit={async (e) => {
        e.preventDefault(); setBusy(true); setError("");
        const f = new FormData(); f.set("broker", broker); f.set("business_name", name); files.forEach((x) => f.append("files", x));
        try { const r = await api<{ id: number }>("/submissions", f); router.push(`/submissions/${r.id}`); } catch (x) { setError((x as Error).message); setBusy(false); }
      }}>
        <label className="flex cursor-pointer flex-col items-center gap-1 rounded-lg border-2 border-dashed border-input px-6 py-9 text-center focus-within:border-ring hover:bg-muted" onDragOver={(e) => e.preventDefault()} onDrop={(e) => { e.preventDefault(); add(e.dataTransfer.files); }}>
          <Upload className="size-6 text-primary" aria-hidden /><span className="font-semibold">Drop files here or choose them</span>
          <span className="text-sm text-muted-foreground">Application, property schedule, loss runs and broker note. PDF or .xlsx, up to 20 MB each. Scanned PDFs are read with OCR.</span>
          <input type="file" multiple accept=".pdf,.xlsx" className="sr-only" onChange={(e) => { add(e.target.files); e.target.value = ""; }} />
        </label>
        {!!files.length && <ul className="divide-y rounded border">{files.map((f) => (
          <li key={f.name + f.size} className="flex items-center gap-2 px-3 py-2 text-sm">{f.name.endsWith("xlsx") ? <FileSpreadsheet className="size-4 text-muted-foreground" /> : <FileText className="size-4 text-muted-foreground" />}
            <span className="flex-1 truncate">{f.name}</span><span className="text-muted-foreground">{Math.ceil(f.size / 1024)} KB</span>
            <button type="button" aria-label={`Remove ${f.name}`} onClick={() => setFiles(files.filter((x) => x !== f))}><X className="size-4" /></button></li>))}</ul>}
        <div className="grid gap-4 sm:grid-cols-2">
          <label className="text-sm font-medium">Broker<Input className="mt-1" required minLength={2} value={broker} onChange={(e) => setBroker(e.target.value)} placeholder="Summit Lane Insurance Agency" /></label>
          <label className="text-sm font-medium">Business name (optional)<Input className="mt-1" value={name} onChange={(e) => setName(e.target.value)} placeholder="Read from the application" /></label>
        </div>
        {error && <Notice tone="bad">{error}</Notice>}
        <Button type="submit" disabled={busy || !files.length}>{busy ? "Uploading…" : "Add submission"}</Button>
      </form>
    </>
  );
}
