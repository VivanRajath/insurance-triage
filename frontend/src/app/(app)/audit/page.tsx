"use client";
import { useState } from "react";
import { Notice } from "@/components/bits";
import { PageHead } from "@/components/shell";
import { Button } from "@/components/ui/button";
import { Timeline } from "@/components/workspace/actions";
import { api, useApi, type AuditRow } from "@/lib/api";

export default function Audit() {
  const { data, error } = useApi<AuditRow[]>("/audit?limit=300");
  const [check, setCheck] = useState<{ valid: boolean; checked: number; broken_at: number | null; files?: number; problem?: string } | null>(null);
  return (
    <>
      <PageHead title="Audit log"><Button variant="outline" onClick={async () => setCheck(await api("/audit/verify"))}>Check integrity</Button></PageHead>
      <div className="space-y-4 px-6 pb-8">
        {check && <Notice tone={check.valid ? "info" : "bad"}>{check.valid ? `All ${check.checked} events are intact. Each one is linked to the event before it. All ${check.files} original files match the fingerprint taken when they arrived.` : check.problem ?? `The chain is broken at event ${check.broken_at}.`}</Notice>}
        <p className="text-sm text-muted-foreground">The 300 most recent events. The database refuses any change to this log.</p>
        <div className="rounded-lg border bg-card p-5">{data ? <Timeline rows={data} /> : error ?? "Loading…"}</div>
      </div>
    </>
  );
}
