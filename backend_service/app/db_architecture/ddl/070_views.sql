CREATE OR REPLACE VIEW v_transactions_unified AS
SELECT
    tx_id,
    event_ts_parsed AS event_ts,
    sender_account,
    receiver_account,
    sender_bank,
    receiver_bank,
    amount,
    currency,
    reference,
    'fact_transactions' AS source
FROM fact_transactions
UNION ALL
SELECT
    tx_id,
    event_ts,
    sender_account,
    receiver_account,
    sender_bank,
    receiver_bank,
    amount,
    currency,
    reference,
    'transaction_log' AS source
FROM transaction_log;

CREATE OR REPLACE VIEW v_transaction_hash AS
SELECT
    tx_id,
    event_ts,
    sender_account,
    receiver_account,
    sender_bank,
    receiver_bank,
    amount,
    currency,
    reference,
    source,
    md5(
        coalesce(sender_account, '') || '|'
        || coalesce(receiver_account, '') || '|'
        || coalesce(sender_bank, '') || '|'
        || coalesce(receiver_bank, '') || '|'
        || coalesce(CAST(amount AS VARCHAR), '') || '|'
        || coalesce(currency, '') || '|'
        || coalesce(CAST(event_ts AS VARCHAR), '') || '|'
        || coalesce(reference, '')
    ) AS hash
FROM v_transactions_unified;

CREATE OR REPLACE VIEW v_balance_aggregation AS
SELECT account_code, SUM(amount) AS balance
FROM general_ledger
GROUP BY account_code;
