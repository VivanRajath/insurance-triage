"use client";
import { useState } from "react";
import { AlertOctagon, AlertTriangle, CheckCircle2, HelpCircle, MapPin } from "lucide-react";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogTitle } from "@/components/ui/dialog";
import { Textarea } from "@/components/ui/textarea";
import { words, type Colour, type Finding, type Source } from "@/lib/api";

export const COLOURS: Record<Colour, { label: string; meaning: string; fill: string; tag: string; icon: typeof HelpCircle }> = {
  RED: { label: "Red", meaning: "Must be referred or settled", fill: "bg-[#c5352c]", tag: "bg-[#fbe9e7] text-[#8f1d16]", icon: AlertOctagon },
  YELLOW: { label: "Yellow", meaning: "Missing or does not match", fill: "bg-[#e0a81c]", tag: "bg-[#fdf3d7] text-[#6f4e00]", icon: AlertTriangle },
  GREY: { label: "Grey", meaning: "Needs judgement", fill: "bg-[#8a96a8]", tag: "bg-[#e9edf2] text-[#414e61]", icon: HelpCircle },
  GREEN: { label: "Green", meaning: "Checked and within the guide", fill: "bg-[#2f8a57]", tag: "bg-[#e3f3ea] text-[#17573a]", icon: CheckCircle2 },
};
export const ORDER: Colour[] = ["RED", "YELLOW", "GREY", "GREEN"];
export const colourOf = (f: Finding) => f.override?.colour ?? f.colour;

export function ColourTag({ colour }: { colour: Colour }) {
  const c = COLOURS[colour];
  return <span className={cn("inline-flex shrink-0 items-center gap-1 rounded px-1.5 py-0.5 text-xs font-semibold", c.tag)}><c.icon className="size-3.5" aria-hidden />{c.label}</span>;
}

/** One cell per criterion. Colours are shown side by side and never averaged. */
export function Strip({ counts, className }: { counts: Partial<Record<Colour, number>>; className?: string }) {
  const text = ORDER.filter((c) => counts[c]).map((c) => `${counts[c]} ${COLOURS[c].label.toLowerCase()}`).join(", ");
  if (!text) return <span className="text-muted-foreground">Not assessed</span>;
  return (
    <span className={cn("flex h-4 w-36 gap-px", className)} role="img" aria-label={text} title={text}>
      {ORDER.flatMap((c) => Array.from({ length: counts[c] ?? 0 }, (_, i) => <span key={c + i} className={cn("min-w-px flex-1 first:rounded-l-sm last:rounded-r-sm", COLOURS[c].fill)} />))}
    </span>
  );
}

const TONES: Record<string, string> = {
  urgent: "bg-[#8f1d16] text-white", high: "bg-[#fbe9e7] text-[#8f1d16]", exception: "bg-[#fbe9e7] text-[#8f1d16]", processing_failed: "bg-[#fbe9e7] text-[#8f1d16]", wrong_documents: "bg-[#fdf3d7] text-[#6f4e00]", failed: "bg-[#fbe9e7] text-[#8f1d16]",
  verification_required: "bg-[#fdf3d7] text-[#6f4e00]", tiv_verification: "bg-[#fdf3d7] text-[#6f4e00]", awaiting_information: "bg-[#fdf3d7] text-[#6f4e00]", pending_approval: "bg-[#fdf3d7] text-[#6f4e00]",
  unmatched: "bg-[#fdf3d7] text-[#6f4e00]", source_not_found: "bg-[#fdf3d7] text-[#6f4e00]", partial: "bg-[#fdf3d7] text-[#6f4e00]", not_configured: "bg-[#fdf3d7] text-[#6f4e00]",
  within_appetite: "bg-[#e3f3ea] text-[#17573a]", reconciled: "bg-[#e3f3ea] text-[#17573a]", human_verified: "bg-[#e3f3ea] text-[#17573a]", matched: "bg-[#e3f3ea] text-[#17573a]", approved: "bg-[#e3f3ea] text-[#17573a]",
  succeeded: "bg-[#e3f3ea] text-[#17573a]", complete: "bg-[#e3f3ea] text-[#17573a]", human_corrected: "bg-secondary text-secondary-foreground", ready_for_review: "bg-secondary text-secondary-foreground",
  processing: "bg-secondary text-secondary-foreground", referred: "bg-secondary text-secondary-foreground", published: "bg-[#e3f3ea] text-[#17573a]",
};
export const Status = ({ value }: { value: string }) =>
  <span className={cn("inline-block rounded px-1.5 py-0.5 text-xs font-semibold whitespace-nowrap", TONES[value] ?? "bg-[#e9edf2] text-[#414e61]")}>{words(value)}</span>;

export function place(s: Source | undefined) {
  if (!s) return "Source";
  return s.page ? `Page ${s.page}` : `${s.sheet}, cell ${s.cell}`;
}

export function SourceLink({ refId, sources, onOpen, docs }: { refId: string; sources: Record<string, Source>; onOpen: (ref: string) => void; docs?: { id: number; filename: string }[] }) {
  const s = sources[refId];
  if (!s) return <span className="text-xs text-muted-foreground">No source</span>;
  const file = docs?.find((d) => d.id === s.document_id)?.filename;
  return (
    <button type="button" onClick={() => onOpen(refId)} title={s.text}
      className="inline-flex items-center gap-1 rounded text-left text-xs font-medium text-primary underline-offset-2 hover:underline focus-visible:outline-2 focus-visible:outline-ring">
      <MapPin className="size-3 shrink-0" aria-hidden />{file ? `${file}, ` : ""}{place(s)}
    </button>
  );
}

/** One link when there is one source, otherwise a short list that opens on request. */
export function Sources({ refs, sources, docs, onOpen }: { refs: string[]; sources: Record<string, Source>; docs: { id: number; filename: string }[]; onOpen: (refs: string | string[]) => void }) {
  if (!refs.length) return null;
  if (refs.length === 1) return <SourceLink refId={refs[0]} sources={sources} docs={docs} onOpen={onOpen} />;
  return <details className="text-xs"><summary className="cursor-pointer font-medium text-primary">See {refs.length} sources</summary><ul className="mt-1.5 space-y-1 pl-4">{refs.map((r) => <li key={r}><SourceLink refId={r} sources={sources} docs={docs} onOpen={() => onOpen([r, ...refs])} /></li>)}</ul></details>;
}

export const Panel = ({ title, aside, children, className }: { title?: React.ReactNode; aside?: React.ReactNode; children: React.ReactNode; className?: string }) => (
  <section className={cn("rounded-lg border bg-card px-6 py-5", className)}>
    {title && <div className="mb-3 flex flex-wrap items-center justify-between gap-2"><h2 className="text-base font-semibold">{title}</h2>{aside}</div>}
    {children}
  </section>
);

export const Notice = ({ tone = "info", children }: { tone?: "info" | "warn" | "bad"; children: React.ReactNode }) => (
  <div role={tone === "info" ? undefined : "alert"} className={cn("rounded border px-3 py-2 text-sm", { info: "border-[#bcd0ee] bg-[#eef4fd]", warn: "border-[#ecd48b] bg-[#fdf8e8]", bad: "border-[#efb9b4] bg-[#fdf1f0]" }[tone])}>{children}</div>
);

/** Every human change goes through here: a reason is required before anything is saved. */
export function ReasonDialog({ open, onClose, title, action, children, onSave, disabled }: {
  open: boolean; onClose: () => void; title: string; action: string; children?: React.ReactNode; onSave: (reason: string) => Promise<unknown>; disabled?: boolean;
}) {
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const close = () => { setReason(""); setError(""); onClose(); };
  return (
    <Dialog open={open} onOpenChange={(o) => !o && close()}>
      <DialogContent className="sm:max-w-lg">
        <DialogTitle className="text-base font-semibold">{title}</DialogTitle>
        {children}
        <label className="block text-sm font-medium">Reason
          <Textarea className="mt-1 min-h-24" value={reason} onChange={(e) => setReason(e.target.value)} placeholder="At least 10 characters. This is kept in the audit history." />
        </label>
        {error && <Notice tone="bad">{error}</Notice>}
        <div className="flex justify-end gap-2">
          <Button variant="outline" onClick={close}>Cancel</Button>
          <Button disabled={busy || disabled || reason.trim().length < 10} onClick={async () => {
            setBusy(true); setError("");
            try { await onSave(reason.trim()); close(); } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
          }}>{busy ? "Saving…" : action}</Button>
        </div>
      </DialogContent>
    </Dialog>
  );
}
