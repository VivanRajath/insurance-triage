"use client";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { FileSpreadsheet, FileText, Upload, X } from "lucide-react";
import { Notice } from "@/components/bits";
import { PageHead, useCan, type SystemStatus } from "@/components/shell";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api, useApi } from "@/lib/api";

function NewSubmission() {
  const router = useRouter();
  const can = useCan();
  const [files, setFiles] = useState<File[]>([]);
  const [broker, setBroker] = useState("");
  const [typed, setTyped] = useState<string | null>(null);
  const asked = Number(useSearchParams().get("client"));
  const { data: known } = useApi<{ brokers: string[]; clients: { id: number; reference: string; name: string }[] }>("/intake-options");
  const { data: sys } = useApi<SystemStatus>("/system/status");
  const title = (c: { reference: string; name: string }) => `${c.name} (${c.reference})`;
  const start = known?.clients.find((c) => c.id === asked);
  const name = typed ?? (start ? title(start) : "");
  const chosen = known?.clients.find((c) => title(c) === name);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const add = (list: FileList | null) => {
    const picked = Array.from(list ?? []); // copied now: the input is cleared before React runs the update
    setFiles((f) => [...f, ...picked.filter((n) => !f.some((o) => o.name === n.name && o.size === n.size))]);
  };
  if (!can("submission.create")) return <><PageHead title="Add submission" /><div className="px-6"><Notice>Your role cannot add submissions.</Notice></div></>;
  return (
    <>
      <PageHead title="Add submission" />
      <form className="mx-6 max-w-2xl space-y-5 rounded-lg border bg-card p-6" onSubmit={async (e) => {
        e.preventDefault(); setBusy(true); setError("");
        const f = new FormData(); f.set("broker", broker); if (chosen) f.set("client_id", String(chosen.id)); else f.set("business_name", name); files.forEach((x) => f.append("files", x));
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
          <label className="text-sm font-medium">Broker<Input className="mt-1" list="brokers" autoComplete="off" required minLength={2} value={broker} onChange={(e) => setBroker(e.target.value)} placeholder="Summit Lane Insurance Agency" /></label>
          <label className="text-sm font-medium">Client (optional)<Input className="mt-1" list="clients" autoComplete="off" value={name} onChange={(e) => setTyped(e.target.value)} placeholder="Read from the application" /></label>
          <datalist id="brokers">{known?.brokers.map((b) => <option key={b} value={b} />)}</datalist>
          <datalist id="clients">{known?.clients.map((c) => <option key={c.id} value={title(c)} />)}</datalist>
        </div>
        <p className="text-sm text-muted-foreground">{chosen ? `This will be filed under ${chosen.reference}.` : name.trim() ? "This will join the client with the same name, or create a new one." : "Leave the client empty and it is found from the application, by tax number and then by name."}</p>
        {sys?.own_key && <Notice>The agents will use your own {sys.platform} key, and the files are sent to that company.</Notice>}
        {sys && !sys.runs_open && <Notice tone="warn">New assessments are switched off in this demo. To run one, add your own agent key in <Link href="/settings" className="font-semibold underline">Settings</Link> first.</Notice>}
        {error && <Notice tone="bad">{error}</Notice>}
        <Button type="submit" disabled={busy || !files.length || sys?.runs_open === false}>{busy ? "Uploading…" : "Add submission"}</Button>
      </form>
    </>
  );
}

export default function Page() {
  return <Suspense><NewSubmission /></Suspense>;
}
