from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import duckdb


PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
BACKEND_DIR = PROJECT_ROOT / "backend"

DEFAULT_ACCOUNTS_CSV = DATA_DIR / "HI-Small_accounts.csv"
DEFAULT_TRANS_CSV = DATA_DIR / "HI-Small_Trans.csv"
DEFAULT_ACCOUNTS_PARQUET = DATA_DIR / "HI-Small_accounts.parquet"
DEFAULT_TRANS_PARQUET = DATA_DIR / "HI-Small_Trans.parquet"
DEFAULT_DB = DATA_DIR / "erp.duckdb"


def sql_path(path: Path) -> str:
    return str(path.resolve()).replace("'", "''")


def ensure_backend_schema(conn: duckdb.DuckDBPyConnection) -> None:
    sys.path.insert(0, str(BACKEND_DIR))
    from app.db.migrations import run_migrations
    from app.db.seed import seed_psp_data

    run_migrations(conn)
    seed_psp_data(conn)


def ensure_parquet(conn: duckdb.DuckDBPyConnection, csv_path: Path, parquet_path: Path) -> None:
    if parquet_path.exists() and parquet_path.stat().st_mtime >= csv_path.stat().st_mtime:
        print(f"  Parquet exists: {parquet_path}")
        return

    print(f"  Convert CSV -> Parquet: {csv_path.name}")
    conn.execute(
        f"""
        COPY (
            SELECT * FROM read_csv_auto('{sql_path(csv_path)}', HEADER=TRUE, SAMPLE_SIZE=100000)
        )
        TO '{sql_path(parquet_path)}'
        (FORMAT PARQUET, COMPRESSION ZSTD, ROW_GROUP_SIZE 100000)
        """
    )
    print(f"  Wrote: {parquet_path}")


def create_ibm_tables(
    conn: duckdb.DuckDBPyConnection,
    accounts_parquet: Path,
    trans_parquet: Path,
) -> None:
    print("\n[1/4] Loading IBM Small accounts/trans into DuckDB raw tables...")
    conn.execute(
        f"""
        CREATE OR REPLACE TABLE ibm_small_accounts AS
        SELECT
            CAST("Bank Name" AS VARCHAR) AS bank_name,
            CAST("Bank ID" AS BIGINT) AS bank_id,
            CAST("Account Number" AS VARCHAR) AS account_number,
            CAST("Entity ID" AS VARCHAR) AS entity_id,
            CAST("Entity Name" AS VARCHAR) AS entity_name
        FROM read_parquet('{sql_path(accounts_parquet)}')
        """
    )
    conn.execute(
        f"""
        CREATE OR REPLACE TABLE ibm_small_transactions AS
        SELECT
            ROW_NUMBER() OVER () AS txn_seq,
            STRPTIME(CAST("Timestamp" AS VARCHAR), '%Y/%m/%d %H:%M') AS txn_timestamp,
            CAST("From Bank" AS BIGINT) AS from_bank,
            CAST("Account" AS VARCHAR) AS from_account,
            CAST("To Bank" AS BIGINT) AS to_bank,
            CAST("Account_1" AS VARCHAR) AS to_account,
            CAST("Amount Received" AS DOUBLE) AS amount_received,
            CAST("Receiving Currency" AS VARCHAR) AS receiving_currency,
            CAST("Amount Paid" AS DOUBLE) AS amount_paid,
            CAST("Payment Currency" AS VARCHAR) AS payment_currency,
            CAST("Payment Format" AS VARCHAR) AS payment_format,
            CAST("Is Laundering" AS INTEGER) AS is_laundering
        FROM read_parquet('{sql_path(trans_parquet)}')
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_ibm_small_txn_time ON ibm_small_transactions (txn_timestamp)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_ibm_small_txn_from ON ibm_small_transactions (from_bank, from_account)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_ibm_small_txn_to ON ibm_small_transactions (to_bank, to_account)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_ibm_small_accounts_key ON ibm_small_accounts (bank_id, account_number)")

    print("\n[2/4] Creating combined sender/receiver detail table...")
    conn.execute(
        """
        CREATE OR REPLACE TABLE ibm_small_combined AS
        SELECT
            t.txn_seq,
            'IBM-SM-' || LPAD(CAST(t.txn_seq AS VARCHAR), 10, '0') AS txn_ref,
            t.txn_timestamp,
            t.from_bank,
            from_acc.bank_name AS from_bank_name,
            t.from_account,
            from_acc.entity_id AS from_entity_id,
            from_acc.entity_name AS from_entity_name,
            t.to_bank,
            to_acc.bank_name AS to_bank_name,
            t.to_account,
            to_acc.entity_id AS to_entity_id,
            to_acc.entity_name AS to_entity_name,
            t.amount_paid,
            t.payment_currency,
            t.amount_received,
            t.receiving_currency,
            t.payment_format,
            t.is_laundering,
            CASE
                WHEN LOWER(t.payment_format) LIKE '%bitcoin%'
                  OR LOWER(t.payment_currency) IN ('bitcoin', 'ethereum', 'usdt', 'xmr')
                THEN 'CRYPTO'
                ELSE 'FIAT'
            END AS channel,
            CASE
                WHEN LOWER(t.payment_currency) IN ('us dollar', 'usd') THEN 'USD'
                WHEN LOWER(t.payment_currency) IN ('euro', 'eur') THEN 'EUR'
                WHEN LOWER(t.payment_currency) IN ('yuan', 'cny') THEN 'CNY'
                WHEN LOWER(t.payment_currency) IN ('yen', 'jpy') THEN 'JPY'
                WHEN LOWER(t.payment_currency) IN ('uk pound', 'pound sterling', 'gbp') THEN 'GBP'
                WHEN LOWER(t.payment_currency) IN ('bitcoin') THEN 'BTC'
                ELSE UPPER(REPLACE(t.payment_currency, ' ', '_'))
            END AS currency_code
        FROM ibm_small_transactions t
        LEFT JOIN ibm_small_accounts from_acc
          ON t.from_bank = from_acc.bank_id
         AND t.from_account = from_acc.account_number
        LEFT JOIN ibm_small_accounts to_acc
          ON t.to_bank = to_acc.bank_id
         AND t.to_account = to_acc.account_number
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_ibm_small_combined_time ON ibm_small_combined (txn_timestamp)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_ibm_small_combined_ref ON ibm_small_combined (txn_ref)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_ibm_small_combined_laundering ON ibm_small_combined (is_laundering)")

    accounts = conn.execute("SELECT COUNT(*) FROM ibm_small_accounts").fetchone()[0]
    txns = conn.execute("SELECT COUNT(*) FROM ibm_small_transactions").fetchone()[0]
    fraud = conn.execute("SELECT SUM(is_laundering) FROM ibm_small_transactions").fetchone()[0]
    combined = conn.execute("SELECT COUNT(*) FROM ibm_small_combined").fetchone()[0]
    print(f"  Accounts: {accounts:,}")
    print(f"  Transactions: {txns:,}")
    print(f"  Laundering labels: {fraud:,}")
    print(f"  Combined rows: {combined:,}")


def clear_previous_ibm_projection(conn: duckdb.DuckDBPyConnection) -> None:
    print("\n[3/4] Clearing previous IBM operational projection...")
    conn.execute(
        """
        CREATE OR REPLACE TEMP TABLE _old_ibm_txn AS
        SELECT id FROM transactions WHERE txn_ref LIKE 'IBM-SM-%'
        """
    )
    conn.execute(
        """
        CREATE OR REPLACE TEMP TABLE _old_ibm_stmt AS
        SELECT id FROM bank_statements WHERE statement_ref LIKE 'IBM-STMT-%'
        """
    )
    conn.execute(
        """
        DELETE FROM xai_explanations
        WHERE risk_score_id IN (
            SELECT id FROM risk_scores WHERE transaction_id IN (SELECT id FROM _old_ibm_txn)
        )
        """
    )
    conn.execute("DELETE FROM risk_scores WHERE transaction_id IN (SELECT id FROM _old_ibm_txn)")
    conn.execute(
        "DELETE FROM reconciliation_manual_queue WHERE result_id IN (SELECT id FROM reconciliation_results WHERE statement_id IN (SELECT id FROM _old_ibm_stmt))"
    )
    conn.execute("DELETE FROM reconciliation_results WHERE statement_id IN (SELECT id FROM _old_ibm_stmt)")
    conn.execute("DELETE FROM bank_statements WHERE id IN (SELECT id FROM _old_ibm_stmt)")
    conn.execute("DELETE FROM transactions WHERE id IN (SELECT id FROM _old_ibm_txn)")


def project_to_operational_tables(
    conn: duckdb.DuckDBPyConnection,
    operational_limit: int,
    recon_limit: int,
) -> None:
    print("\n[4/4] Projecting IBM Small rows into operational system tables...")
    conn.execute(
        """
        CREATE OR REPLACE TEMP TABLE _ibm_app_txn AS
        WITH src AS (
            SELECT *
            FROM ibm_small_combined
            ORDER BY is_laundering DESC, txn_timestamp ASC, txn_seq ASC
            LIMIT ?
        ),
        scored AS (
            SELECT
                uuid() AS id,
                txn_ref,
                txn_timestamp,
                CAST(txn_timestamp AS DATE) AS value_date,
                GREATEST(COALESCE(amount_paid, amount_received, 0), 0) AS amount,
                currency_code AS currency,
                channel,
                'OUTBOUND' AS direction,
                'NORMAL' AS txn_type,
                'BANK-' || CAST(to_bank AS VARCHAR) AS counterparty_bank,
                to_account AS counterparty_account,
                COALESCE(to_entity_id, from_entity_id, 'IBM') AS merchant_code,
                CASE
                    WHEN is_laundering = 1 THEN 0.95
                    WHEN channel = 'CRYPTO' THEN 0.72
                    WHEN GREATEST(COALESCE(amount_paid, amount_received, 0), 0) >= 1000000 THEN 0.62
                    WHEN payment_format IN ('Wire', 'Cheque') THEN 0.38
                    ELSE 0.18
                END AS risk_score,
                CASE
                    WHEN is_laundering = 1 THEN 'CRITICAL'
                    WHEN channel = 'CRYPTO' THEN 'HIGH'
                    WHEN GREATEST(COALESCE(amount_paid, amount_received, 0), 0) >= 1000000 THEN 'HIGH'
                    WHEN payment_format IN ('Wire', 'Cheque') THEN 'MEDIUM'
                    ELSE 'LOW'
                END AS risk_level,
                CASE
                    WHEN is_laundering = 1 THEN 'CRITICAL'
                    WHEN channel = 'CRYPTO' THEN 'DANGEROUS'
                    WHEN GREATEST(COALESCE(amount_paid, amount_received, 0), 0) >= 1000000 THEN 'DANGEROUS'
                    WHEN payment_format IN ('Wire', 'Cheque') THEN 'PROBLEM'
                    ELSE 'NORMAL'
                END AS classification,
                CASE
                    WHEN is_laundering = 1 THEN '["IBM_LAUNDERING_LABEL","AML_DATASET_POSITIVE"]'
                    WHEN channel = 'CRYPTO' THEN '["HIGH_RISK_CHANNEL"]'
                    WHEN GREATEST(COALESCE(amount_paid, amount_received, 0), 0) >= 1000000 THEN '["HIGH_VALUE_ALERT"]'
                    WHEN payment_format IN ('Wire', 'Cheque') THEN '["WIRE_OR_CHEQUE_REVIEW"]'
                    ELSE '[]'
                END AS reason_codes,
                CAST(json_object(
                    'source', 'IBM AML HI-Small',
                    'txn_seq', txn_seq,
                    'from_bank', from_bank,
                    'from_bank_name', from_bank_name,
                    'from_account', from_account,
                    'from_entity_id', from_entity_id,
                    'from_entity_name', from_entity_name,
                    'to_bank', to_bank,
                    'to_bank_name', to_bank_name,
                    'to_account', to_account,
                    'to_entity_id', to_entity_id,
                    'to_entity_name', to_entity_name,
                    'payment_format', payment_format,
                    'payment_currency', payment_currency,
                    'receiving_currency', receiving_currency,
                    'is_laundering', is_laundering
                ) AS VARCHAR) AS raw_payload
            FROM src
        )
        SELECT * FROM scored
        """,
        [operational_limit],
    )

    conn.execute(
        """
        INSERT INTO transactions (
            id, txn_ref, txn_date, value_date, amount, currency, channel, direction,
            txn_type, counterparty_bank, counterparty_account, merchant_code,
            transaction_status, ledger_status, risk_status, workflow_status,
            compliance_status, classification, pre_screen_result, risk_score,
            risk_reason_codes, raw_payload, created_at
        )
        SELECT
            id, txn_ref, txn_timestamp, value_date, amount, currency, channel, direction,
            txn_type, counterparty_bank, counterparty_account, merchant_code,
            CASE WHEN risk_level = 'CRITICAL' THEN 'ON_HOLD' ELSE 'COMPLETED' END,
            'NONE',
            CASE WHEN risk_level = 'CRITICAL' THEN 'UNDER_REVIEW' ELSE 'SCORED' END,
            CASE WHEN risk_level IN ('HIGH', 'CRITICAL') THEN 'IN_WORKLIST' ELSE 'AUTO_PROCESSED' END,
            CASE WHEN risk_level = 'CRITICAL' THEN 'FLAGGED' ELSE 'NOT_APPLICABLE' END,
            classification,
            CASE WHEN risk_level = 'CRITICAL' THEN 'REVIEW' ELSE 'PROCEED' END,
            risk_score,
            reason_codes,
            raw_payload,
            CURRENT_TIMESTAMP
        FROM _ibm_app_txn
        """
    )
    conn.execute(
        """
        INSERT INTO risk_scores (
            id, transaction_id, score, pre_screen_score, ml_score, rule_score,
            risk_level, reason_codes, is_fallback, model_version, scored_at
        )
        SELECT
            uuid(), id, risk_score, risk_score * 0.85, risk_score, risk_score * 0.95,
            risk_level, reason_codes, FALSE, 'ibm-small-import-v1', CURRENT_TIMESTAMP
        FROM _ibm_app_txn
        """
    )

    conn.execute(
        """
        CREATE OR REPLACE TEMP TABLE _ibm_recon_src AS
        WITH ranked AS (
            SELECT
                *,
                ROW_NUMBER() OVER (
                    PARTITION BY risk_level
                    ORDER BY txn_timestamp ASC, txn_ref ASC
                ) AS risk_rank
            FROM _ibm_app_txn
        ),
        mixed AS (
            SELECT * FROM ranked
            WHERE
                (risk_level = 'CRITICAL' AND risk_rank <= GREATEST(CAST(? * 0.20 AS INTEGER), 1))
                OR (risk_level = 'HIGH' AND risk_rank <= GREATEST(CAST(? * 0.35 AS INTEGER), 1))
                OR (risk_level = 'MEDIUM' AND risk_rank <= GREATEST(CAST(? * 0.15 AS INTEGER), 1))
                OR (risk_level = 'LOW' AND risk_rank <= GREATEST(CAST(? * 0.30 AS INTEGER), 1))
        )
        SELECT
            *,
            ROW_NUMBER() OVER (ORDER BY risk_score DESC, txn_timestamp ASC, txn_ref ASC) AS recon_seq
        FROM mixed
        LIMIT ?
        """,
        [recon_limit, recon_limit, recon_limit, recon_limit, recon_limit],
    )
    conn.execute(
        """
        CREATE OR REPLACE TEMP TABLE _ibm_stmt AS
        SELECT
            uuid() AS statement_id,
            id AS transaction_id,
            txn_ref,
            'IBM-STMT-' || LPAD(CAST(recon_seq AS VARCHAR), 8, '0') AS statement_ref,
            CASE
                WHEN counterparty_bank IN ('BANK-10', 'BANK-12') THEN 'VCB'
                WHEN channel = 'CRYPTO' THEN 'BINANCE'
                ELSE 'CTB'
            END AS bank_code,
            CAST(txn_timestamp AS DATE) AS txn_date,
            value_date,
            CASE WHEN recon_seq % 13 = 0 THEN amount * 0.995 ELSE amount END AS statement_amount,
            currency,
            'IBM Small ' || txn_ref || ' · ' || counterparty_bank || ' · ' || counterparty_account AS description,
            CASE
                WHEN risk_level = 'CRITICAL' AND recon_seq % 2 = 0 THEN 'UNMATCHED'
                WHEN risk_level = 'HIGH' AND recon_seq % 5 = 0 THEN 'UNMATCHED'
                WHEN recon_seq % 13 = 0 THEN 'PARTIAL'
                ELSE 'MATCHED'
            END AS match_type,
            CASE WHEN recon_seq % 13 = 0 THEN amount - (amount * 0.995) ELSE 0 END AS difference_amount,
            CASE WHEN recon_seq % 13 = 0 THEN 'BANK_FEE' ELSE NULL END AS difference_reason,
            md5(txn_ref || '-' || CAST(recon_seq AS VARCHAR)) AS content_hash,
            'ibm-small-import' AS file_hash
        FROM _ibm_recon_src
        """
    )
    conn.execute(
        """
        INSERT INTO bank_statements (
            id, statement_ref, bank_code, txn_date, value_date, posting_date,
            amount, currency, description, txn_type, original_ref,
            matched_status, content_hash, file_hash, imported_at, imported_by
        )
        SELECT
            statement_id, statement_ref, bank_code, txn_date, value_date, NULL,
            statement_amount, currency, description, 'NORMAL', NULL,
            CASE WHEN match_type = 'UNMATCHED' THEN 'UNMATCHED' ELSE match_type END,
            content_hash, file_hash, CURRENT_TIMESTAMP, 'ibm-import'
        FROM _ibm_stmt
        """
    )
    conn.execute(
        """
        INSERT INTO reconciliation_results (
            id, statement_id, transaction_id, match_type, match_cardinality,
            difference_amount, difference_reason, tolerance_applied,
            assigned_to, created_at
        )
        SELECT
            uuid(),
            statement_id,
            CASE WHEN match_type = 'UNMATCHED' THEN NULL ELSE transaction_id END,
            match_type,
            'ONE_TO_ONE',
            difference_amount,
            difference_reason,
            CASE WHEN match_type = 'PARTIAL' THEN 0.005 ELSE NULL END,
            CASE WHEN match_type IN ('UNMATCHED', 'PARTIAL') THEN 'finance@psp.vn' ELSE NULL END,
            CURRENT_TIMESTAMP
        FROM _ibm_stmt
        """
    )

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS ibm_import_metadata (
            dataset VARCHAR PRIMARY KEY,
            accounts_count BIGINT,
            transactions_count BIGINT,
            laundering_count BIGINT,
            operational_transactions BIGINT,
            reconciliation_rows BIGINT,
            imported_at TIMESTAMPTZ
        )
        """
    )
    conn.execute("DELETE FROM ibm_import_metadata WHERE dataset = 'HI-Small'")
    conn.execute(
        """
        INSERT INTO ibm_import_metadata
        SELECT
            'HI-Small',
            (SELECT COUNT(*) FROM ibm_small_accounts),
            (SELECT COUNT(*) FROM ibm_small_transactions),
            (SELECT SUM(is_laundering) FROM ibm_small_transactions),
            (SELECT COUNT(*) FROM _ibm_app_txn),
            (SELECT COUNT(*) FROM _ibm_stmt),
            CURRENT_TIMESTAMP
        """
    )

    app_txns = conn.execute("SELECT COUNT(*) FROM _ibm_app_txn").fetchone()[0]
    recon_rows = conn.execute("SELECT COUNT(*) FROM _ibm_stmt").fetchone()[0]
    print(f"  Operational transactions inserted: {app_txns:,}")
    print(f"  Reconciliation rows inserted: {recon_rows:,}")


def print_summary(conn: duckdb.DuckDBPyConnection) -> None:
    print("\nSummary")
    rows = conn.execute(
        """
        SELECT dataset, accounts_count, transactions_count, laundering_count,
               operational_transactions, reconciliation_rows, imported_at
        FROM ibm_import_metadata
        WHERE dataset = 'HI-Small'
        """
    ).fetchone()
    print(f"  Dataset: {rows[0]}")
    print(f"  Raw accounts: {rows[1]:,}")
    print(f"  Raw transactions: {rows[2]:,}")
    print(f"  Raw laundering labels: {rows[3]:,}")
    print(f"  Operational transactions: {rows[4]:,}")
    print(f"  Reconciliation rows: {rows[5]:,}")
    print(f"  Imported at: {rows[6]}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Load IBM HI-Small accounts/trans into ERP PSP DuckDB.")
    parser.add_argument("--db", default=str(DEFAULT_DB))
    parser.add_argument("--accounts-csv", default=str(DEFAULT_ACCOUNTS_CSV))
    parser.add_argument("--transactions-csv", default=str(DEFAULT_TRANS_CSV))
    parser.add_argument("--accounts-parquet", default=str(DEFAULT_ACCOUNTS_PARQUET))
    parser.add_argument("--transactions-parquet", default=str(DEFAULT_TRANS_PARQUET))
    parser.add_argument("--operational-limit", type=int, default=100_000)
    parser.add_argument("--recon-limit", type=int, default=5_000)
    args = parser.parse_args()

    t0 = time.time()
    db_path = Path(args.db)
    db_path.parent.mkdir(parents=True, exist_ok=True)

    accounts_csv = Path(args.accounts_csv)
    trans_csv = Path(args.transactions_csv)
    accounts_parquet = Path(args.accounts_parquet)
    trans_parquet = Path(args.transactions_parquet)
    for source in [accounts_csv, trans_csv]:
        if not source.exists():
            raise FileNotFoundError(source)

    print(f"Using DuckDB: {db_path}")
    conn = duckdb.connect(str(db_path))
    try:
        ensure_backend_schema(conn)
        ensure_parquet(conn, accounts_csv, accounts_parquet)
        ensure_parquet(conn, trans_csv, trans_parquet)
        create_ibm_tables(conn, accounts_parquet, trans_parquet)
        clear_previous_ibm_projection(conn)
        project_to_operational_tables(conn, args.operational_limit, args.recon_limit)
        print_summary(conn)
    finally:
        conn.close()

    print(f"\nDone in {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()
