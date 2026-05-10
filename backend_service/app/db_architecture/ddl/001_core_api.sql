CREATE TABLE IF NOT EXISTS transactions (
    id TEXT PRIMARY KEY,
    created_at TIMESTAMP,
    event_ts TIMESTAMP,
    sender_account TEXT,
    receiver_account TEXT,
    amount DOUBLE,
    currency TEXT,
    reference TEXT,
    raw_payload_json TEXT,
    status TEXT,
    is_deleted BOOLEAN DEFAULT FALSE,
    is_laundering_oracle BOOLEAN,
    deleted_at TIMESTAMP
);

ALTER TABLE transactions ADD COLUMN IF NOT EXISTS is_laundering_oracle BOOLEAN;

CREATE TABLE IF NOT EXISTS risk_scores (
    tx_id TEXT,
    scored_at TIMESTAMP,
    aml_score_0_100 INTEGER,
    anomaly_score_0_100 INTEGER,
    risk_level TEXT,
    is_laundering_oracle BOOLEAN,
    reasons_json TEXT
);

-- Enforce one score per transaction; also used as upsert target
CREATE UNIQUE INDEX IF NOT EXISTS uq_risk_scores_tx_id ON risk_scores (tx_id);

CREATE TABLE IF NOT EXISTS reviews (
    id TEXT PRIMARY KEY,
    tx_id TEXT,
    actor_role TEXT,
    action TEXT,
    note TEXT,
    created_at TIMESTAMP
);
