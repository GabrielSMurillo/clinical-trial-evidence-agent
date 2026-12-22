export type UserRole = 'clinician' | 'research_coordinator' | 'auditor' | 'guest';

export interface SyntheaPatient {
  patient_id: string;
  display_name: string;
  synthetic: boolean;
  source: string;
  age: number;
  sex: string;
  conditions: string[];
  medications: string[];
  biomarkers: string[];
  labs: Record<string, number | string>;
  ecog_status: number | null;
  exclusions_notes: string[];
}

export interface CriterionAssessment {
  criterion: string;
  type: 'inclusion' | 'exclusion';
  status: 'met' | 'not_met' | 'unknown';
  rationale: string;
}

export interface TrialMatch {
  nct_id: string;
  title: string;
  phase: string;
  status: string;
  conditions: string[];
  locations: string[];
  eligibility_score: number;
  eligibility_verdict: 'eligible' | 'potential_match' | 'ineligible';
  criteria_checks: CriterionAssessment[];
  url: string;
  source: 'live_api' | 'curated_public_snapshot';
}

export interface PubMedCitation {
  pmid: string;
  title: string;
  journal: string;
  pub_date: string;
  authors: string[];
  url: string;
  relevance_note: string;
  source: 'live_api' | 'curated_public_snapshot';
}

export interface GuardrailDecision {
  allowed: boolean;
  role: UserRole;
  checked_permissions: string[];
  phi_detected: string[];
  injection_detected: string[];
  blocked_reason: string | null;
  disclaimer: string;
}

export interface FinOpsReceipt {
  selected_model: string;
  tier: 'flash-lite' | 'flash' | 'pro';
  routing_reason: string;
  estimated_input_tokens: number;
  estimated_output_tokens: number;
  estimated_cost_usd: number;
  max_cost_usd: number;
  downgraded_for_budget: boolean;
  baseline_pro_cost_usd: number;
  savings_pct: number;
  cumulative_spend_usd: number;
}

export interface TraceStep {
  agent: string;
  tool: string;
  status: 'ok' | 'fallback' | 'blocked' | 'skipped';
  latency_ms: number;
  summary: string;
}

export interface TriageReport {
  request_id: string;
  execution_mode: 'adk_live' | 'deterministic';
  patient: SyntheaPatient;
  trial_matches: TrialMatch[];
  pubmed_evidence: PubMedCitation[];
  clinical_summary: string;
  guardrail: GuardrailDecision;
  finops: FinOpsReceipt;
  trace: TraceStep[];
  disclaimer: string;
}

export interface FinOpsSummary {
  total_requests: number;
  total_cost_usd: number;
  baseline_pro_cost_usd: number;
  total_savings_usd: number;
  overall_savings_pct: number;
  daily_budget_usd: number;
  remaining_budget_usd: number;
  by_tier: Record<string, number>;
}
