// Shapes of the real data: the discovery API (server.py) and the review workspace in localStorage.

export type LeadStatus = 'qualified' | 'needs_contact' | 'fit_review' | 'dropped';
export type Stage = 'A' | 'B' | 'C' | 'seed' | 'later' | 'public' | 'unknown' | string;
/** 'firecrawl' only appears in runs from before our own scraper replaced it. */
export type FetchMethod = 'plain' | 'firecrawl' | 'empty' | 'api' | 'missing' | 'blocked' | 'robots' | 'error';

export interface ResearchEntry {
  url: string;
  method: FetchMethod | string;
  cached?: boolean;
  words: number;
  needs_js?: boolean;
}

export interface SignalEvidence {
  signal: string;
  quote?: string;
  url?: string;
  points?: number;
  reason?: string;
  computed?: boolean;
  /** Rules-table scoring: the fact behind the points, the rule applied and who read the fact. */
  max?: number;
  fact?: string;
  rule?: string;
  by?: 'code' | 'model';
}

export interface Source {
  label: string;
  url: string;
}

export interface Lead {
  id: number;
  name: string;
  domain?: string;
  stage: Stage;
  segment?: string;
  size?: number;
  points: number[];
  score: number;
  status: LeadStatus;
  b2b?: boolean;
  saas?: boolean;
  evidence: string;
  source?: string;
  sources?: Source[];
  signal_evidence?: SignalEvidence[];
  research_log?: ResearchEntry[];
  open_roles?: number | null;
  site_unread?: string;
  certified_quote?: string;
  stage_quote?: string;
  stage_url?: string;
  contact?: string;
  role?: string;
  email?: string;
  contact_source?: string;
  approved_by?: string;   // the Growth Lead approved a fit-review company
  approved_at?: string;
  contact_confidence?: number | null;
  run_id?: number;
  run_started?: string;
  run_mode?: string;
}

export interface Run {
  id: number;
  started: string;
  finished?: string | null;
  mode: 'live' | 'list' | string;
  trigger: string;
  status: 'running' | 'completed' | 'failed' | string;
  warnings: string[];
  lead_count: number;
}

export interface DiscoverySnapshot {
  runs: Run[];
  selected_run: number | null;
  leads: Lead[];
  config: { gemini: boolean; hunter: boolean; schedule: string };
}

export interface Settings {
  recipient?: string;   // every email and invite goes here (Demo Day rule)
  signals: { name: string; max: number; computed: boolean; tiers: { points: number; rule: string; fact?: string; by?: string }[] }[];
  facts?: { name: string; by: string; meaning: string }[];
  thresholds: { qualified: number; review: number };
  size_band?: { band: [number, number]; limits: [number, number] };
  stages: { allowed: string[]; dropped: string[]; unknown: string };
  ladder: string[];
  ladder_small: string[];
  small_company: number;
  scraper: { max_pages: number; thin_words: number; page_chars: number; cache_days: number; user_agent: string };
  list_limit: number;
  model: string;
  /** mail: the connected mailbox's name ("Zoho Mail", "Gmail"), or "" while approvals go to the test outbox. */
  providers: { gemini: boolean; hunter: boolean; gmail: boolean; calendar: boolean; mail: string; mail_address: string; crm: 'hubspot' | 'local' };
  schedule: string;
}

export interface CachedPage {
  url: string;
  method: string;
  text: string;
  words: number;
}

// Review workspace (browser storage, key sprinto-growth-workspace-v3).
export type CompanyStatus = 'pending' | 'flagged' | 'dropped' | 'sent' | 'rejected';

export interface Company extends Omit<Lead, 'status' | 'id'> {
  id: number;
  leadId?: number | null;   // the research record it was imported from: opens "why it was chosen"
  status: CompanyStatus;
  contact: string;
  role: string;
  email: string;
  draft: string;
  draftId?: number | null;
  guidedBy?: number[];   // review ids whose corrections shaped this draft
  sentText: string;
}

export type Decision = 'approved' | 'edited' | 'rejected';

export interface ReviewLog {
  id: number;
  company: string;
  segment?: string;
  stage: Stage;
  role: string;
  evidence: string;
  decision: Decision;
  original: string;
  final: string;
  reason: string;
  date: string;
  score?: number;
}

export interface Workspace {
  companies: Company[];
  logs: ReviewLog[];
}

// ---------------------------------------------------------------- reply & booking agent

export type ReplyIntent = 'none' | 'interested' | 'counter_proposed' | 'accepted' | 'not_interested' | 'out_of_office' | 'wrong_person' | 'unclear';
export type ThreadStatus = 'waiting' | 'escalated' | 'booked' | 'closed';

export interface ThreadMessage {
  id: number;
  direction: 'out' | 'in';
  subject: string;
  body: string;
  intent: ReplyIntent | null;
  reason?: string;   // inbound: why the agent chose the label
  quote?: string;    // inbound: the reply's exact words that decided it
  sent_key?: string | null;
  created: string;
}

export interface Proposal {
  id: number;
  round: number;
  start: string;
  end: string;
  status: 'offered' | 'accepted' | 'superseded';
}

export interface Meeting {
  id: number;
  start: string;
  end: string;
  event_id: string | null;
  status: 'booked' | 'cancelled';
}

export interface CrmEntry {
  id: number;
  event: string;
  detail: string;
  status: 'logged' | 'failed';
  created: string;
}

export interface ToolAttempt {
  id: number;
  tool: string;
  attempt: number;
  outcome: 'ok' | 'transient' | 'permanent';
  error: string;
  created: string;
}

export interface Thread {
  id: number;
  draft_id: number;
  company: string;
  domain: string;
  contact: string | null;
  role: string | null;
  email: string | null;
  provider: MailProvider;
  reply_status: ReplyIntent;
  calendar_checked: number;
  times_proposed: string[];
  reply_round: number;
  meeting_status: 'none' | 'proposed' | 'booked';
  crm_logged: number;
  escalation: string;
  status: ThreadStatus;
  updated: string;
  messages: ThreadMessage[];
  proposals: Proposal[];
  meetings: Meeting[];
  crm_log: CrmEntry[];
  tool_attempts: ToolAttempt[];
}

export type MailProvider = 'gmail' | 'zoho' | 'email' | 'local';

export interface Providers {
  gmail: boolean;
  calendar: boolean;
  mail: string;
  mail_address: string;
  client_file: boolean;
  crm: string;
}

export interface ThreadsResponse {
  threads: Thread[];
  providers: Providers;
  recipient: string;
  rules: { meeting_minutes: number; hours: string; days: string; gap_minutes: number; max_rounds: number; retries: Record<string, number> };
}

// ---------------------------------------------------------------- Live page (GET /api/live, polled every 2 s)

export interface LiveLogEntry {
  at: string;
  text: string;
  kind: 'sent' | 'read' | 'booked' | 'silent' | 'escalated';
}

export interface LiveMeeting {
  company: string;
  contact: string;
  start: string;
  link?: string;   // the video call
  invite: 'sent' | 'calendar';
}

export interface LiveData {
  workspace: Workspace;
  threads: Thread[];
  counters: { emails_sent: number; replies: number; meetings: number; reply_seconds: number | null };
  log: LiveLogEntry[];
  meetings: LiveMeeting[];
  recipient: string;
  operator: string;
  providers: { mail: string; mail_address: string; calendar: boolean; crm: 'hubspot' | 'local' };
}
