-- Additive schema for approved closure features. No existing table is altered.
-- 1) Append-only human review of finalized AI audit records.
CREATE TABLE IF NOT EXISTS ai_audit_review (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  audit_log_id BIGINT UNSIGNED NOT NULL,
  reviewer_id BIGINT NOT NULL,
  decision ENUM('approved','rejected') NOT NULL,
  reason VARCHAR(500) NOT NULL,
  idempotency_key VARCHAR(64) NOT NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY uq_review_log_key (audit_log_id, idempotency_key),
  KEY idx_review_log_id (audit_log_id, id),
  CONSTRAINT fk_review_audit FOREIGN KEY (audit_log_id) REFERENCES ai_audit_log(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 2) Immutable saved management observations, separate from the deterministic ledger.
CREATE TABLE IF NOT EXISTS daily_management_ai_observation (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  draft_uuid CHAR(36) NOT NULL,
  created_by BIGINT NOT NULL,
  target_type VARCHAR(16) NOT NULL,
  target_id BIGINT NULL,
  target_name VARCHAR(128) NOT NULL,
  report_date DATE NOT NULL,
  snapshot_at DATETIME NOT NULL,
  audit_log_id BIGINT UNSIGNED NOT NULL,
  audit_model VARCHAR(128) NOT NULL,
  approved_payload_sha256 CHAR(64) NOT NULL,
  summary_json JSON NOT NULL,
  authority_summary JSON NOT NULL,
  primary_model VARCHAR(128) NOT NULL,
  primary_provider VARCHAR(128) NOT NULL,
  generation_meta JSON NOT NULL,
  lifecycle_status ENUM('active','invalidated','superseded') NOT NULL DEFAULT 'active',
  invalidated_at DATETIME NULL,
  invalidated_by BIGINT NULL,
  invalidation_reason VARCHAR(500) NULL,
  supersedes_id BIGINT NULL,
  create_time DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY uq_observation_draft (draft_uuid),
  UNIQUE KEY uq_observation_audit (audit_log_id),
  KEY idx_observation_owner (created_by, create_time),
  CONSTRAINT fk_observation_audit FOREIGN KEY (audit_log_id) REFERENCES ai_audit_log(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 3) Internal onboarding handoffs. Delivery is tracked separately from persisted ticket.
CREATE TABLE IF NOT EXISTS onboarding_handoff (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  requester_user_id BIGINT NOT NULL,
  assignee_user_id BIGINT NOT NULL,
  idempotency_key VARCHAR(64) NOT NULL,
  summary VARCHAR(2000) NOT NULL,
  requester_department VARCHAR(128) NULL,
  assignee_position VARCHAR(128) NULL,
  status ENUM('pending','processing','resolved') NOT NULL DEFAULT 'pending',
  version INT UNSIGNED NOT NULL DEFAULT 1,
  notification_log_id BIGINT NULL,
  notification_status ENUM('pending','sent','failed') NOT NULL DEFAULT 'pending',
  notification_attempts INT UNSIGNED NOT NULL DEFAULT 0,
  notification_error VARCHAR(64) NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  claimed_at DATETIME NULL,
  resolved_at DATETIME NULL,
  UNIQUE KEY uq_handoff_requester_key (requester_user_id, idempotency_key),
  KEY idx_handoff_assignee (assignee_user_id, status),
  KEY idx_handoff_requester (requester_user_id, id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
