"use client";
import { useState } from "react";
import { Notice } from "@/components/bits";
import { PageHead } from "@/components/shell";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api, useApi } from "@/lib/api";

type Own = { platform: string; label: string; model: string; ends_with: string };
type AgentKey = { own: Own | null; server: { configured: boolean; label: string; model: string }; platforms: { key: string; label: string; default_model: string }[] };

const COMPANY: Record<string, { name: string; site: string }> = {
  lyzr: { name: "Lyzr", site: "studio.lyzr.ai" }, openai: { name: "OpenAI", site: "platform.openai.com" },
  google: { name: "Google (Gemini)", site: "aistudio.google.com" }, claude: { name: "Anthropic (Claude)", site: "platform.claude.com" },
};
/** Most keys show whose they are by how they start. */
const guess = (k: string) => k.startsWith("sk-ant-") ? "claude" : k.startsWith("sk-default-") ? "lyzr" : /^(AIza|AQ\.)/.test(k) ? "google" : k.startsWith("sk-") ? "openai" : null;

export default function Page() {
  const { data, error: failed, reload } = useApi<AgentKey>("/settings/agent-key");
  const [platform, setPlatform] = useState("lyzr");
  const [key, setKey] = useState("");
  const [model, setModel] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const company = COMPANY[platform];
  const run = async (work: () => Promise<unknown>) => {
    setBusy(true); setError("");
    try { await work(); setKey(""); setModel(""); await reload(); window.dispatchEvent(new Event("agent-key-changed")); } catch (x) { setError((x as Error).message); }
    setBusy(false);
  };
  if (!data) return <><PageHead title="Settings" /><p className="px-6 text-sm text-muted-foreground">{failed ?? "Loading…"}</p></>;
  return (
    <>
      <PageHead title="Settings" />
      <div className="mx-6 mb-8 max-w-2xl space-y-6 rounded-lg border bg-card p-6">
        <div>
          <h2 className="text-lg font-semibold">Agent key</h2>
          <p className="mt-1 text-[15px] text-muted-foreground">The agents read documents and answer questions through an AI company. You can use your own account there instead of this server&apos;s.</p>
        </div>
        {data.own ? (
          <div className="flex flex-wrap items-center justify-between gap-3 rounded border border-[#b5dcc3] bg-[#eef8f1] px-4 py-3">
            <p className="text-[15px]"><span className="font-semibold">Using your {COMPANY[data.own.platform].name} key ending {data.own.ends_with}</span><span className="block text-sm text-muted-foreground">Model: {data.own.model}</span></p>
            <Button type="button" variant="outline" disabled={busy} onClick={() => run(() => api("/settings/agent-key", undefined, "DELETE"))}>Remove key</Button>
          </div>
        ) : <Notice>{data.server.configured ? `Using this server's ${data.server.label} key (${data.server.model}).` : "This server has no agent key, so add your own to run the agents."}</Notice>}
        <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); run(() => api("/settings/agent-key", { platform, model, key })); }}>
          <label className="block text-sm font-medium">{data.own ? "Replace it with another key" : "Your key"}
            <Input className="mt-1" type="password" autoComplete="off" spellCheck={false} required value={key} placeholder="Paste the key here"
              onChange={(e) => { const k = e.target.value.trim(); setKey(k); const g = guess(k); if (g) setPlatform(g); }} /></label>
          <label className="block text-sm font-medium">Company
            <select className="mt-1 block h-9 w-full rounded-md border border-input bg-card px-3 text-sm" value={platform} onChange={(e) => { setPlatform(e.target.value); setModel(""); }}>
              {data.platforms.map((p) => <option key={p.key} value={p.key}>{COMPANY[p.key].name}</option>)}
            </select>
            <span className="mt-1 block font-normal text-muted-foreground">Get a key at {company.site}.</span></label>
          <details>
            <summary className="cursor-pointer text-sm font-medium text-primary">Choose a different model</summary>
            <label className="mt-2 block text-sm font-medium">Model name<Input className="mt-1" autoComplete="off" value={model} onChange={(e) => setModel(e.target.value)} placeholder={data.platforms.find((p) => p.key === platform)?.default_model} /></label>
          </details>
          {error && <Notice tone="bad">{error}</Notice>}
          <Button type="submit" disabled={busy || key.length < 10}>{busy ? "Checking the key…" : "Check and use this key"}</Button>
        </form>
        <ul className="list-disc space-y-1.5 border-t pt-4 pl-5 text-sm text-muted-foreground">
          <li>The key stays in this browser, encrypted, until you sign out. It is not saved in the database, and other people cannot use it.</li>
          <li>Your account pays for the submissions you add and the questions you ask. A submission takes about nine agent calls.</li>
          <li>The documents you submit are sent to {company.name}. Check that you are allowed to share them.</li>
          {platform === "lyzr" && <li>Seven agents named &ldquo;Tarnfield&rdquo; will appear in your Lyzr account.</li>}
        </ul>
      </div>
    </>
  );
}
