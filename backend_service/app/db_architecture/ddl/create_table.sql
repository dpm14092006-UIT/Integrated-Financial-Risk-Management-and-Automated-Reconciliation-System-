CREATE TABLE IF NOT EXISTS dim_accounts (
    account_number VARCHAR PRIMARY KEY,
    bank_name VARCHAR,
    bank_id VARCHAR,
    entity_id VARCHAR,
    entity_name VARCHAR,
    bank_name_norm VARCHAR,
    bank_group VARCHAR,
    entity_name_norm VARCHAR,
    account_number_len INTEGER,
    account_hash BIGINT,
    entity_id_len INTEGER,
    ingested_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS fact_transactions (
    tx_id VARCHAR,
    event_ts VARCHAR,
    event_ts_parsed TIMESTAMP,
    sender_account VARCHAR,
    receiver_account VARCHAR,
    sender_bank VARCHAR,
    receiver_bank VARCHAR,
    amount DOUBLE,
    currency VARCHAR,
    reference VARCHAR,
    is_laundering BOOLEAN,
    amount_log DOUBLE,
    amount_bucket VARCHAR,
    has_reference BOOLEAN,
    event_hour INTEGER,
    sender_receiver_pair VARCHAR,
    ingested_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS account_chart (
    account_code VARCHAR PRIMARY KEY,
    account_name VARCHAR,
    parent_code VARCHAR,
    is_active BOOLEAN DEFAULT TRUE
);

CREATE TABLE IF NOT EXISTS general_ledger (
    entry_id VARCHAR PRIMARY KEY,
    account_code VARCHAR,
    amount DOUBLE,
    currency VARCHAR,
    entry_ts TIMESTAMP,
    reference VARCHAR
);

CREATE TABLE IF NOT EXISTS party_profile (
    party_id VARCHAR PRIMARY KEY,
    name VARCHAR,
    role VARCHAR,
    risk_tier VARCHAR
);

CREATE TABLE IF NOT EXISTS transaction_log (
    tx_id VARCHAR PRIMARY KEY,
    event_ts TIMESTAMP,
    sender_account VARCHAR,
    receiver_account VARCHAR,
    sender_bank VARCHAR,
    receiver_bank VARCHAR,
    amount DOUBLE,
    currency VARCHAR,
    reference VARCHAR,
    hash VARCHAR,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
