"use client";
import { useCallback, useEffect, useState } from "react";

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

export async function api<T = unknown>(path: string, body?: unknown, method?: string): Promise<T> {
  const form = body instanceof FormData;
  const res = await fetch(`/api${path}`, {
    method: method ?? (body === undefined ? "GET" : "POST"),
    headers: body === undefined || form ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : form ? body : JSON.stringify(body),
    cache: "no-store",
  });
  const data = await res.json().catch(() => null);
  if (!res.ok) {
    if (res.status === 401 && !location.pathname.startsWith("/login")) location.assign("/login");
    const d = data?.detail;
    const text = Array.isArray(d) ? d.map((e: { loc: string[]; msg: string }) => `${e.loc.at(-1)}: ${e.msg}`).join(". ") : d;
    throw new ApiError(res.status, text ?? "The server did not respond. Try again.");
  }
  return data as T;
}

/** Loads a path and reloads it on demand, or every `every` ms while that is set. */
export function useApi<T>(path: string | null, every?: number) {
  const [state, setState] = useState<{ path: string | null; data?: T; error?: string }>({ path: null });
  const load = useCallback(async () => {
    if (!path) return;
    try {
      const data = await api<T>(path);
      setState({ path, data });
    } catch (e) {
      setState((s) => ({ path, data: s.path === path ? s.data : undefined, error: (e as Error).message }));
    }
  }, [path]);
  useEffect(() => {
    const first = setTimeout(load, 0);
    const t = every ? setInterval(load, every) : undefined;
    return () => { clearTimeout(first); clearInterval(t); };
  }, [load, every]);
  const fresh = state.path === path;
  return { data: fresh ? state.data : undefined, error: fresh ? state.error : undefined, reload: load };
}

export type Colour = "RED" | "YELLOW" | "GREEN" | "GREY";
export type Me = { id: number; name: string; role: string; role_name: string; rank: number; permissions: string[] };
export type Row = {
  id: number; reference: string; business_name: string; broker: string; client_id: number | null; client_reference: string | null; client_name: string | null; received_at: string; stage: string; priority: string;
  appetite_status: string; tiv_status: string; mandatory_referral: boolean; assigned_to: string | null; assigned_to_id: number | null;
  colours: Partial<Record<Colour, number>>;
};
export type Source = { document_id: number; page: number | null; sheet: string | null; cell: string | null; bbox: number[] | null; text: string };
export type Doc = { id: number; label: string; filename: string; kind: "pdf" | "xlsx"; page_count: number; parse_status: string; parse_notes: string[]; sha256: string };
export type FieldRow = {
  id: number; entity: "business" | "location" | "claim"; entity_no: string; name: string; value: string; confidence: string;
  verification: string; note: string; ref: string | null; document: string; document_id: number;
};
export type Finding = {
  id: number; origin: string; category: string; criterion: string; colour: Colour; is_exception: boolean; unread: boolean; explanation: string; rule_code: string;
  rule_page: number | null; rule_text: string; evidence: string[]; recommended_action: string;
  override: { colour: Colour; reason: string; by: string; at: string } | null;
};
export type Breakdown = {
  doc: string; location_no: string; address: string; building_value: string | null; contents_value: string | null; business_income_value: string | null;
  calculated: string; stated_total: string | null; refs: Record<string, string>; missing: string[]; unread?: Record<string, string>;
};
export type Tiv = {
  id?: number; state: string; verified: boolean; verified_amount: string | null; required_role: string | null; authority_reason: string; application_tiv: string | null;
  schedule_stated_tiv: string | null; schedule_calculated_tiv: string | null; breakdown?: Breakdown[]; methodology?: string;
  discrepancies?: { kind: string; title: string; detail: string; refs: string[]; impact: string | null }[];
  review: { by: string; reason: string; at: string; lines: { label: string; amount: string; included: boolean; note: string }[] } | null;
};
export type Execution = {
  id: number; agent_key: string; target: string; status: string; live: boolean; platform: string; recorded_at: string | null; lyzr_agent_id: string; session_id: string; model: string;
  attempts: { attempt: number; model?: string; ok: boolean; error: string; ms: number }[]; output: Record<string, unknown> | null; error: string; started_at: string; duration_ms: number;
  input_text?: string; raw_output?: string;
};
export type Clarification = {
  id: number; status: string; approved_revision: number | null; created_at: string;
  revisions: { revision: number; subject: string; body: string; author: string; created_at: string }[];
};
export type Detail = Row & {
  broker_email: string; is_current: boolean; needs_reassessment: boolean;
  assessment: { id: number; version: number; status: string; error: string; guide_version: number; priority_reasons: string[]; finished_at: string | null } | null;
  runs: { id: number; version: number; status: string; step: string; error: string; trigger: string; started_at: string; guide_version: number }[];
  documents: Doc[]; fields: FieldRow[]; findings: Finding[]; sources: Record<string, Source>; tiv: Tiv;
  claims: { id: number; claim_no: string; date_of_loss: string; line: string; description: string; status: string; incurred: string | null; refs: Record<string, string> }[];
  recommendation: {
    system_action: string; system_reason: string; agent_action: string; headline: string; executive_summary: string; rationale: string; claims_summary: string;
    key_points: { text: string; finding_ids: number[] }[]; missing_information: { item: string; why_it_matters: string }[]; finding_ids: number[];
  } | null;
  executions: Execution[]; clarifications: Clarification[];
  reviews: { id: number; kind: string; target_id: number; by: string; reason: string; created_at: string; data: Record<string, unknown> }[];
  decisions: { id: number; outcome: string; reason: string; by: string; user_role: string; created_at: string; verified_tiv: string | null; referred_to: string | null; mandatory_referral: boolean }[];
  decision_options: { required_rank: number | null; referral_target: number; options: Record<string, { allowed: boolean; reason: string }> };
};
export type AuditRow = { id: number; submission_id: number | null; actor: string; event: string; summary: string; data: Record<string, unknown>; at: string; hash: string };
export type Rule = {
  id: number; code: string; page: number; category: string; criterion: string; scope: string; fact: string; op: string; value: unknown; outcome: string;
  title: string; text: string; active: boolean;
};

const WORDS: Record<string, string> = {
  lyzr: "Lyzr", openai: "OpenAI Agents SDK", google: "Google ADK", claude: "Claude",
  tiv_verification: "Confirm insured value", wrong_documents: "Not insurance documents", processing: "Being read", processing_failed: "Processing failed", ready_for_review: "Ready for review", awaiting_information: "Awaiting information",
  within_appetite: "Within guide", not_assessed: "Not assessed", needs_review: "Needs review", exception: "Outside guide: refer", verification_required: "Needs checking",
  reconciled: "Figures agree", human_verified: "Confirmed by a person", not_calculated: "Not calculated", mandatory_referral: "Refer this submission",
  verify_tiv: "Confirm the insured value", request_broker_clarification: "Ask the broker", underwriter_review: "Make a decision", run_again: "Run the assessment again",
  fein: "FEIN", naics_code: "NAICS code", gl_occurrence_limit: "GL occurrence limit", gl_aggregate_limit: "GL aggregate limit", total_insured_value: "Total insured value (TIV)",
  finding_override: "Finding overridden", field_correction: "Value corrected", tiv_check: "Insured value confirmed",
  tiv: "Insured value", matched: "Found at source", unmatched: "Does not match source", source_not_found: "Source not found", missing: "Not stated", human_corrected: "Corrected by a person",
};
export const words = (k: string) => WORDS[k] ?? (k.charAt(0).toUpperCase() + k.slice(1)).replaceAll("_", " ");
export const money = (v: string | number | null | undefined) =>
  v === null || v === undefined || v === "" ? "Not stated" : Number(v).toLocaleString("en-US", { style: "currency", currency: "USD", minimumFractionDigits: Number(v) % 1 ? 2 : 0, maximumFractionDigits: 2 });
export const when = (iso: string) => new Date(iso).toLocaleString("en-US", { month: "short", day: "numeric", year: "numeric", hour: "numeric", minute: "2-digit" });
export const day = (iso: string) => new Date(iso).toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" });
export function duration(s: number | null) {
  if (s === null) return "No data yet";
  if (s < 90) return `${Math.round(s)} sec`;
  if (s < 5400) return `${Math.round(s / 60)} min`;
  return s < 172800 ? `${(s / 3600).toFixed(1)} hours` : `${(s / 86400).toFixed(1)} days`;
}
