/** Shapes returned by the backend (see backend/app/api/serial.py). */
export type Role = "SA" | "STA" | "SM" | "DD";

export interface StudioRef { id: string; code: string; name: string }
export interface Studio extends StudioRef { city: string; timezone: string; active: boolean }

export interface User {
  id: string; name: string; email: string; role: Role; role_name: string; active: boolean;
  studios: StudioRef[]; must_change_password: boolean; last_login_at: string | null; locked: boolean;
}
export interface Me extends User { permissions: string[]; studio_ids: string[] }

export interface Customer {
  id: string; code: string; name: string; company: string; email: string; mobile: string; city: string;
  home_studio: { id: string; name: string } | null; active: boolean; version: number; created_at: string;
  dd_status: "Active" | "Blacklisted"; bl_category: "A" | "B" | "C" | null; bl_reason?: string | null; bl_by?: string | null; bl_at?: string | null;
  visits?: number; no_feedback?: number;
}

export interface SampleType { id: string; name: string; unit: string; step: string; max_qty: string; active: boolean }
export interface Sample {
  id: string; code: string; name: string; type: SampleType; collection: string; season: string; composition: string;
  gsm: number | null; colour: string; colour_name: string; weave: string; image_url: string | null; active: boolean;
}

export interface Feedback {
  status: "Pending" | "Received"; rating: number | null; interest: string | null; comment: string | null;
  at: string | null; source: "customer" | "staff" | null; channel: string | null; by: string | null;
}
export interface Line {
  id: string; sample_id: string; code: string; name: string; type: string; unit: string; qty: string;
  added_in_version: number | null; feedback: Feedback; step: string; max_qty: string; sample_active: boolean;
}

export interface VisitRow {
  id: string; no: string; ref: string; status: "Draft" | "Issued" | "Cancelled" | "Voided"; visit_date: string;
  studio: { id: string; name: string; code: string }; customer: { id: string; name: string; company: string };
  purpose: string; lines: number; received: number; feedback_status: string; issue_no: string | null;
  created_by: string; last_edited_by: string; last_edited_at: string | null; saved_at: string | null; version: number;
}
export interface IssueVersion { version: number; at: string; by: string; reason: string; email: string; customer: any; studio: any; lines: { code: string; name: string; type: string; unit: string; qty: string }[] }
export interface Visit extends VisitRow {
  contact: string; remarks: string; line_items: Line[]; override: any; customer_current: Customer;
  cancel: { reason: string; remarks: string; at: string; by: string } | null;
  void: { reason: string; at: string; by: string } | null;
  issue?: {
    no: string; version: number; issued_at: string; issued_by: string; email: string; corrected_at: string | null; corrected_by: string | null;
    link: { state: "open" | "expired" | "revoked" | "none"; expires_at: string | null; created_at: string | null };
    reminder_days: number[]; reminders_sent: number[]; next_reminder: { day: number; date: string; overdue: boolean } | null;
    customer_snap: any; versions: IssueVersion[];
  };
}

export interface PendingAlert {
  total: number; expired: number; any: boolean; hidden_count: number; hidden_studios: Record<string, number>;
  visible: { visit_id: string; issue_no: string; studio: string; state: string; issued_at: string; received: number; lines: number; pending: { line_id: string; code: string; name: string }[] }[];
}

export interface Email {
  id: string; no: string; kind: string; to: string; cc: string; subject: string; status: "Queued" | "Sent" | "Failed";
  attempts: { at: string; ok: boolean; error: string; auto: boolean; by: string }[]; issue_no: string; lines: any[];
  next_attempt_at: string | null; sent_at: string | null; created_at: string; last_error: string | null;
}

export interface AuditRow { id: number; at: string; actor: string; user_id: string | null; entity: string; entity_id: string; ref: string; action: string; detail: string; before: any; after: any }

export interface DDRow {
  id: string; no: string; status: "Open" | "Closed"; date: string; type: string;
  customer: { id: string; name: string; company: string; dd_status: string; bl_category: string | null };
  samples: number; feedback: number; courier: string | null; tracking_no: string | null; delivered: string | null;
  follow_up_due: string | null; next_action: { text: string; due: string; owner: string } | null; order_ref: string; created_by: string; version: number;
}
export interface DDEngagement extends DDRow {
  contact: string; purpose: string; notes: string; order_details: string; blacklist_override: string | null; customer_current: Customer;
  sample_items: Line[]; closed: { at: string; by: string; outcome: string } | null;
  next_action_full: { text: string; due: string; owner_id: string; owner: string; set_at: string; set_by: string; done_at: string | null; done_by: string | null; done_note: string | null } | null;
  contacts: { at: string; by: string; type: string; note: string }[];
  dispatch: null | { courier_id: string; courier: string; tracking_no: string; tracking_url: string; address: string; dispatch_date: string; delivered_date: string | null;
    follow_up: { due: string; days: number; done_at: string | null; by: string | null; outcome: string | null } | null; samples_locked: boolean };
}
export interface Courier { id: string; name: string; url: string; active: boolean }
export type Settings = { link_days: number; reminder_days: number[]; session_minutes: number; max_back_days: number; require_override_reason: boolean; auto_retry_max: number; log_views: boolean; dd_follow_up_days: number };
export type Page<T> = { items: T[]; total: number };
