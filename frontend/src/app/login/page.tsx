"use client";
import { useState } from "react";
import { api, useApi } from "@/lib/api";
import { Notice } from "@/components/bits";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

export default function Login() {
  const { data } = useApi<{ one_click: boolean; accounts: { email: string; name: string; role: string }[] }>("/auth/demo-accounts");
  const accounts = data?.accounts;
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const signIn = async (path: string, body: object) => {
    setBusy(true); setError("");
    try { await api(path, body); location.assign("/"); } catch (x) { setError((x as Error).message); setBusy(false); }
  };
  return (
    <main className="grid min-h-screen lg:grid-cols-[1fr_1.1fr]">
      <div className="flex flex-col justify-between gap-10 bg-navy p-8 text-white lg:p-14">
        <p className="text-lg font-bold">Tarnfield Commercial Insurance</p>
        <div className="max-w-md">
          <h1 className="text-3xl leading-tight font-bold lg:text-4xl">Every submission read, checked and traced to its source.</h1>
          <p className="mt-4 leading-relaxed text-white/80">Agents prepare the file. You make the decision.</p>
        </div>
        <p className="text-sm text-white/70">Tarnfield is a fictional company. All data here is sample data.</p>
      </div>
      <div className="flex items-center justify-center bg-card p-8">
        {data?.one_click ? <div className="w-full max-w-sm space-y-4">
          <h2 className="text-xl font-bold">Choose who to sign in as</h2>
          <p className="text-sm text-muted-foreground">This is a public demo, so no password is needed. Every visitor shares it. Use fictional files only.</p>
          {error && <Notice tone="bad">{error}</Notice>}
          {data.accounts.map((a) => <Button key={a.email} variant="outline" className="h-auto w-full justify-between py-2.5" disabled={busy} onClick={() => signIn("/auth/demo-login", { email: a.email })}><span className="font-semibold">{a.role}</span><span className="text-muted-foreground">{a.name}</span></Button>)}
        </div> :
        <form className="w-full max-w-sm space-y-4" onSubmit={(e) => { e.preventDefault(); signIn("/auth/login", { email, password }); }}>
          <h2 className="text-xl font-bold">Sign in</h2>
          <label className="block text-sm font-medium">Email<Input className="mt-1" type="email" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} /></label>
          <label className="block text-sm font-medium">Password<Input className="mt-1" type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} /></label>
          {error && <Notice tone="bad">{error}</Notice>}
          <Button type="submit" className="w-full" disabled={busy}>{busy ? "Signing in…" : "Sign in"}</Button>
          {!!accounts?.length && (
            <fieldset className="border-t pt-4"><legend className="sr-only">Demo accounts</legend>
              <p className="mb-2 text-sm text-muted-foreground">Demo accounts. Choose one to fill in the email.</p>
              {accounts.map((a) => (
                <button key={a.email} type="button" onClick={() => setEmail(a.email)} aria-pressed={email === a.email}
                  className="flex w-full justify-between rounded px-2 py-1.5 text-left text-sm hover:bg-muted aria-pressed:bg-secondary"><span className="font-medium">{a.name}</span><span className="text-muted-foreground">{a.role}</span></button>
              ))}
            </fieldset>
          )}
        </form>}
      </div>
    </main>
  );
}
