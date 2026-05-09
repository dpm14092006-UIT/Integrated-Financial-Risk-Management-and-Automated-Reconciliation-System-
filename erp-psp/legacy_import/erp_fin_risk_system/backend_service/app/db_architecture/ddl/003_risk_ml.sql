-- Phase 3-B: ML-based risk scoring extensions
-- Extends risk_scores with ML columns; adds xai_explanations and str_reports tables.

-- Add ML-compatible columns to existing risk_scores table
ALTER TABLE risk_scores ADD COLUMN IF NOT EXISTS id       TEXT DEFAULT (uuid());
ALTER TABLE risk_scores ADD COLUMN IF NOT EXISTS score    DOUBLE;
ALTER TABLE risk_scores ADD COLUMN IF NOT EXISTS model_version TEXT;

-- Backfill id for rows that existed before this migration
UPDATE risk_scores SET id = uuid() WHERE id IS NULL;

CREATE UNIQUE INDEX IF NOT EXISTS uq_risk_scores_id ON risk_scores (id);

-- XAI feature importance per ML scoring run
CREATE TABLE IF NOT EXISTS xai_explanations (
    id               TEXT PRIMARY KEY DEFAULT (uuid()),
    risk_score_id    TEXT NOT NULL,
    feature_weights  TEXT NOT NULL,
    attention_masks  TEXT NOT NULL DEFAULT '[]',
    explanation_text TEXT NOT NULL,
    created_at       TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_xai_risk_score_id ON xai_explanations (risk_score_id);

-- Suspicious Transaction Reports (Thông tư 09/2023/TT-NHNN)
CREATE TABLE IF NOT EXISTS str_reports (
    id             TEXT PRIMARY KEY DEFAULT (uuid()),
    transaction_id TEXT NOT NULL,
    risk_score_id  TEXT NOT NULL,
    report_date    DATE NOT NULL,
    submitted_by   TEXT NOT NULL,
    status         TEXT NOT NULL DEFAULT 'DRAFT'
                       CHECK (status IN ('DRAFT', 'SUBMITTED', 'ACKNOWLEDGED')),
    payload        TEXT NOT NULL,
    created_at     TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_str_transaction_id ON str_reports (transaction_id);
CREATE INDEX IF NOT EXISTS idx_str_status        ON str_reports (status);
