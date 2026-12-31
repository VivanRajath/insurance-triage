"use client";
import { useState } from "react";
import { Notice } from "@/components/bits";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { api } from "@/lib/api";

export type Client = { id: number; reference: string; name: string; fein: string; email: string; created_at: string };

/** Adds a client, or changes one when `client` is given. */
export function ClientForm({ client, onClose, onSaved }: { client?: Client; onClose: () => void; onSaved: (c: Client) => void }) {
  const [v, setV] = useState({ name: client?.name ?? "", fein: client?.fein ?? "", email: client?.email ?? "" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const field = (k: keyof typeof v, label: string, hint: string, required = false) => (
    <label className="block text-sm font-medium">{label}<Input className="mt-1" required={required} value={v[k]} onChange={(e) => setV({ ...v, [k]: e.target.value })} placeholder={hint} /></label>);
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="sm:max-w-lg">
        <DialogTitle className="text-base font-semibold">{client ? `Edit ${client.reference}` : "Add client"}</DialogTitle>
        <form className="space-y-3" onSubmit={async (e) => {
          e.preventDefault(); setBusy(true); setError("");
          try { onSaved(await api<Client>(client ? `/clients/${client.id}` : "/clients", v, client ? "PUT" : "POST")); } catch (x) { setError((x as Error).message); setBusy(false); }
        }}>
          {field("name", "Business name", "Kestrel Distribution Inc", true)}
          {field("fein", "Tax number, FEIN (optional)", "12-3456789")}
          {field("email", "Contact email (optional)", "office@business.example")}
          {!client && <p className="text-sm text-muted-foreground">New submissions with this name or tax number are filed here automatically. This is a record, not a login.</p>}
          {error && <Notice tone="bad">{error}</Notice>}
          <div className="flex justify-end gap-2"><Button type="button" variant="outline" onClick={onClose}>Cancel</Button><Button type="submit" disabled={busy || v.name.trim().length < 2}>{busy ? "Saving…" : client ? "Save changes" : "Add client"}</Button></div>
        </form>
      </DialogContent>
    </Dialog>
  );
}
