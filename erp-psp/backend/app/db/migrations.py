from __future__ import annotations

import duckdb


def create_all_tables(conn: duckdb.DuckDBPyConnection) -> None:
    # DuckDB: no FK enforcement. All relationship columns are enforced by application services.
    statements = [
        # FI ORGANIZATION
        """
        CREATE TABLE IF NOT EXISTS company_codes (
            code VARCHAR(20) PRIMARY KEY,
            name VARCHAR NOT NULL,
            country VARCHAR NOT NULL DEFAULT 'VN',
            currency VARCHAR NOT NULL DEFAULT 'VND',
            is_active BOOLEAN NOT NULL DEFAULT TRUE,
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS business_areas (
            code VARCHAR(20) PRIMARY KEY,
            name VARCHAR NOT NULL,
            company_code VARCHAR(20) NOT NULL,
            is_active BOOLEAN NOT NULL DEFAULT TRUE,
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS credit_control_areas (
            code VARCHAR(20) PRIMARY KEY,
            name VARCHAR NOT NULL,
            currency VARCHAR NOT NULL DEFAULT 'VND',
            credit_limit DECIMAL(38, 6) NOT NULL DEFAULT 0,
            exposure DECIMAL(38, 6) NOT NULL DEFAULT 0,
            is_active BOOLEAN NOT NULL DEFAULT TRUE,
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS cost_centers (
            code VARCHAR(40) PRIMARY KEY,
            name VARCHAR NOT NULL,
            company_code VARCHAR(20) NOT NULL DEFAULT 'PSP_VN',
            responsible_person VARCHAR,
            is_active BOOLEAN NOT NULL DEFAULT TRUE,
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS profit_centers (
            code VARCHAR(40) PRIMARY KEY,
            name VARCHAR NOT NULL,
            company_code VARCHAR(20) NOT NULL DEFAULT 'PSP_VN',
            segment VARCHAR,
            is_active BOOLEAN NOT NULL DEFAULT TRUE,
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS internal_orders (
            code VARCHAR(40) PRIMARY KEY,
            name VARCHAR NOT NULL,
            company_code VARCHAR(20) NOT NULL DEFAULT 'PSP_VN',
            cost_center_code VARCHAR(40),
            status VARCHAR NOT NULL DEFAULT 'OPEN' CHECK (status IN ('OPEN', 'RELEASED', 'CLOSED')),
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS customer_master (
            customer_id VARCHAR(40) PRIMARY KEY,
            name VARCHAR NOT NULL,
            company_code VARCHAR(20) NOT NULL DEFAULT 'PSP_VN',
            credit_control_area VARCHAR(20),
            credit_limit DECIMAL(38, 6) NOT NULL DEFAULT 0,
            payment_terms_days INTEGER NOT NULL DEFAULT 30,
            is_active BOOLEAN NOT NULL DEFAULT TRUE,
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS vendor_master (
            vendor_id VARCHAR(40) PRIMARY KEY,
            name VARCHAR NOT NULL,
            company_code VARCHAR(20) NOT NULL DEFAULT 'PSP_VN',
            payment_terms_days INTEGER NOT NULL DEFAULT 30,
            is_active BOOLEAN NOT NULL DEFAULT TRUE,
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """,
        "ALTER TABLE customer_master ADD COLUMN IF NOT EXISTS risk_category VARCHAR(20) DEFAULT 'LOW'",
        "ALTER TABLE customer_master ADD COLUMN IF NOT EXISTS payment_terms VARCHAR(20) DEFAULT 'NET30'",
        "ALTER TABLE customer_master ADD COLUMN IF NOT EXISTS credit_blocked BOOLEAN DEFAULT FALSE",
        "ALTER TABLE vendor_master ADD COLUMN IF NOT EXISTS payment_terms VARCHAR(20) DEFAULT 'NET30'",
        """
        CREATE TABLE IF NOT EXISTS fi_document_types (
            code VARCHAR(10) PRIMARY KEY,
            name VARCHAR NOT NULL,
            source_module VARCHAR(20),
            is_active BOOLEAN NOT NULL DEFAULT TRUE,
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS fi_number_ranges (
            company_code VARCHAR(20) NOT NULL,
            fiscal_year INTEGER NOT NULL,
            document_type VARCHAR(10) NOT NULL,
            prefix VARCHAR(30) NOT NULL,
            current_number BIGINT NOT NULL DEFAULT 0,
            from_number BIGINT NOT NULL DEFAULT 1,
            to_number BIGINT NOT NULL DEFAULT 999999999,
            PRIMARY KEY (company_code, fiscal_year, document_type)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS posting_keys (
            code VARCHAR(10) PRIMARY KEY,
            debit_credit VARCHAR(6) NOT NULL CHECK (debit_credit IN ('DEBIT', 'CREDIT')),
            account_category VARCHAR(20) NOT NULL,
            allowed_account_type VARCHAR(20) NOT NULL,
            name VARCHAR NOT NULL,
            is_active BOOLEAN NOT NULL DEFAULT TRUE
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS reversal_reasons (
            code VARCHAR(10) PRIMARY KEY,
            name VARCHAR NOT NULL,
            requires_reversal_date BOOLEAN NOT NULL DEFAULT TRUE,
            requires_document_date BOOLEAN NOT NULL DEFAULT TRUE,
            is_active BOOLEAN NOT NULL DEFAULT TRUE
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS ledgers (
            code VARCHAR(10) PRIMARY KEY,
            name VARCHAR NOT NULL,
            accounting_standard VARCHAR NOT NULL,
            is_leading BOOLEAN NOT NULL DEFAULT FALSE,
            is_active BOOLEAN NOT NULL DEFAULT TRUE
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS ledger_posting_rules (
            id UUID PRIMARY KEY DEFAULT uuid(),
            document_type VARCHAR(10) NOT NULL,
            account_code VARCHAR(20),
            source_module VARCHAR(30),
            target_ledger_code VARCHAR(10) NOT NULL DEFAULT 'IFRS',
            copy_to_parallel BOOLEAN NOT NULL DEFAULT FALSE,
            adjustment_only BOOLEAN NOT NULL DEFAULT FALSE,
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS payment_terms (
            code VARCHAR(20) PRIMARY KEY,
            name VARCHAR NOT NULL,
            baseline_rule VARCHAR NOT NULL DEFAULT 'DOCUMENT_DATE',
            due_days INTEGER NOT NULL DEFAULT 0,
            discount_days INTEGER NOT NULL DEFAULT 0,
            discount_rate DECIMAL(18, 6) NOT NULL DEFAULT 0,
            is_active BOOLEAN NOT NULL DEFAULT TRUE
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS subledger_open_items (
            id UUID PRIMARY KEY DEFAULT uuid(),
            party_type VARCHAR(20) NOT NULL CHECK (party_type IN ('CUSTOMER', 'MERCHANT', 'VENDOR')),
            party_id VARCHAR(40) NOT NULL,
            source_document_type VARCHAR(30) NOT NULL,
            source_document_id UUID NOT NULL,
            document_number VARCHAR,
            original_amount DECIMAL(38, 6) NOT NULL,
            open_amount DECIMAL(38, 6) NOT NULL,
            currency VARCHAR NOT NULL DEFAULT 'VND',
            baseline_date DATE NOT NULL,
            due_date DATE NOT NULL,
            payment_term VARCHAR(20) DEFAULT 'NET30',
            normal_balance VARCHAR(6) NOT NULL CHECK (normal_balance IN ('DEBIT', 'CREDIT')),
            status VARCHAR(20) NOT NULL DEFAULT 'OPEN' CHECK (status IN ('OPEN', 'PARTIAL', 'RESIDUAL', 'CLEARED')),
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
            cleared_at TIMESTAMPTZ
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS clearing_documents (
            id UUID PRIMARY KEY DEFAULT uuid(),
            clearing_number VARCHAR UNIQUE NOT NULL,
            clearing_date DATE NOT NULL,
            clearing_type VARCHAR(20) NOT NULL CHECK (clearing_type IN ('FULL', 'PARTIAL', 'RESIDUAL')),
            currency VARCHAR NOT NULL DEFAULT 'VND',
            total_amount DECIMAL(38, 6) NOT NULL,
            created_by VARCHAR NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS clearing_lines (
            id UUID PRIMARY KEY DEFAULT uuid(),
            clearing_document_id UUID NOT NULL,
            open_item_id UUID NOT NULL,
            payment_document_number VARCHAR,
            amount DECIMAL(38, 6) NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """,
        # ── ACCOUNTS ─────────────────────────────────────────────────────────
        """
        CREATE TABLE IF NOT EXISTS accounts (
            id UUID PRIMARY KEY DEFAULT uuid(),
            code VARCHAR(20) UNIQUE NOT NULL,
            name VARCHAR NOT NULL,
            account_type VARCHAR NOT NULL CHECK (account_type IN ('ASSET', 'LIABILITY', 'EQUITY', 'REVENUE', 'EXPENSE')),
            currency VARCHAR NOT NULL DEFAULT 'VND',
            parent_id UUID,
            normal_balance VARCHAR NOT NULL DEFAULT 'DEBIT' CHECK (normal_balance IN ('DEBIT', 'CREDIT')),
            fsr_mapping VARCHAR,
            is_active BOOLEAN NOT NULL DEFAULT TRUE,
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """,
        "COMMENT ON TABLE accounts IS 'Chart of accounts. normal_balance: ASSET/EXPENSE = DEBIT, LIABILITY/EQUITY/REVENUE = CREDIT.'",
        "ALTER TABLE accounts ADD COLUMN IF NOT EXISTS cash_flow_section VARCHAR(20)",
        "COMMENT ON COLUMN accounts.cash_flow_section IS 'VAS B03-DN classification: OPERATING / INVESTING / FINANCING / NONE. NULL → suy luận từ account_type và code prefix.'",

        # ── FISCAL PERIODS ────────────────────────────────────────────────────
        """
        CREATE TABLE IF NOT EXISTS fiscal_periods (
            id UUID PRIMARY KEY DEFAULT uuid(),
            period_name VARCHAR NOT NULL,
            start_date DATE NOT NULL,
            end_date DATE NOT NULL,
            status VARCHAR NOT NULL DEFAULT 'OPEN' CHECK (status IN ('OPEN', 'CLOSING', 'LOCKED')),
            locked_by VARCHAR,
            locked_at TIMESTAMPTZ,
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """,
        "COMMENT ON TABLE fiscal_periods IS 'Accounting period control. LOCKED periods reject new journal entries. Reopening requires Chief Accountant approval and is recorded in audit_trail.'",
        """
        CREATE TABLE IF NOT EXISTS fiscal_period_closing_runs (
            id UUID PRIMARY KEY DEFAULT uuid(),
            period_name VARCHAR NOT NULL,
            closed_by VARCHAR NOT NULL,
            closed_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
            status VARCHAR NOT NULL CHECK (status IN ('PASSED', 'FORCED', 'FAILED')),
            checks_json VARCHAR NOT NULL,
            reason VARCHAR
        )
        """,
        "COMMENT ON TABLE fiscal_period_closing_runs IS 'Period close evidence: checklist snapshot, closer, timestamp, and reason. Fiscal period status is set to LOCKED after close.'",
        "DROP VIEW IF EXISTS journal_entry_balance_check",

        # ── JOURNAL ENTRIES (with DRAFT, maker-checker, reversing) ───────────
        """
        CREATE TABLE IF NOT EXISTS journal_entries (
            id UUID PRIMARY KEY DEFAULT uuid(),
            entry_date DATE NOT NULL,
            posting_date DATE,
            reference VARCHAR NOT NULL,
            description VARCHAR NOT NULL,
            created_by VARCHAR NOT NULL,
            status VARCHAR NOT NULL DEFAULT 'DRAFT'
                CHECK (status IN ('DRAFT', 'PENDING_APPROVAL', 'POSTED', 'REVERSED', 'REJECTED')),
            approved_by VARCHAR,
            approved_at TIMESTAMPTZ,
            rejected_by VARCHAR,
            rejection_reason VARCHAR,
            is_reversing BOOLEAN NOT NULL DEFAULT FALSE,
            original_entry_id UUID,
            fiscal_period_id UUID,
            approval_level_required VARCHAR CHECK (approval_level_required IN ('AUTO', 'ACCOUNTANT', 'CHIEF_ACCOUNTANT', 'CFO')),
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """,
        "COMMENT ON TABLE journal_entries IS 'Append-only ledger. POSTED entries are immutable — only REVERSING entries can offset them. original_entry_id links reversals to originals. approved_by != created_by enforces maker-checker.'",
        "ALTER TABLE journal_entries ADD COLUMN IF NOT EXISTS company_code VARCHAR(20) DEFAULT 'PSP_VN'",
        "ALTER TABLE journal_entries ADD COLUMN IF NOT EXISTS business_area VARCHAR(20) DEFAULT 'PAYMENTS'",
        "ALTER TABLE journal_entries ADD COLUMN IF NOT EXISTS document_date DATE",
        "ALTER TABLE journal_entries ADD COLUMN IF NOT EXISTS document_number VARCHAR",
        "ALTER TABLE journal_entries ADD COLUMN IF NOT EXISTS document_type VARCHAR(10) DEFAULT 'SA'",
        "ALTER TABLE journal_entries ADD COLUMN IF NOT EXISTS fiscal_year INTEGER",
        "ALTER TABLE journal_entries ADD COLUMN IF NOT EXISTS ledger_code VARCHAR(10) DEFAULT 'VAS'",
        "ALTER TABLE journal_entries ADD COLUMN IF NOT EXISTS reversal_reason_code VARCHAR(10)",
        "ALTER TABLE journal_entries ADD COLUMN IF NOT EXISTS reversal_date DATE",
        "ALTER TABLE journal_entries ADD COLUMN IF NOT EXISTS original_document_number VARCHAR",
        "UPDATE journal_entries SET document_date = entry_date WHERE document_date IS NULL",
        "UPDATE journal_entries SET posting_date = entry_date WHERE posting_date IS NULL",
        "UPDATE journal_entries SET fiscal_year = year(entry_date) WHERE fiscal_year IS NULL",
        "UPDATE journal_entries SET document_type = 'SA' WHERE document_type IS NULL",
        "UPDATE journal_entries SET ledger_code = 'VAS' WHERE ledger_code IS NULL",
        "DROP INDEX IF EXISTS idx_journal_entries_status",
        "DROP INDEX IF EXISTS idx_journal_entries_entry_date",
        "DROP INDEX IF EXISTS idx_journal_entries_company_code",

        # ── JOURNAL LINES ─────────────────────────────────────────────────────
        """
        CREATE TABLE IF NOT EXISTS journal_lines (
            id UUID PRIMARY KEY DEFAULT uuid(),
            entry_id UUID NOT NULL,
            account_id UUID NOT NULL,
            debit DECIMAL(38, 6) NOT NULL DEFAULT 0,
            credit DECIMAL(38, 6) NOT NULL DEFAULT 0,
            currency VARCHAR NOT NULL DEFAULT 'VND',
            exchange_rate DECIMAL(38, 12) NOT NULL DEFAULT 1,
            memo VARCHAR,
            source_document_type VARCHAR,
            source_document_id UUID,
            CHECK (debit >= 0),
            CHECK (credit >= 0),
            CHECK (NOT (debit > 0 AND credit > 0)),
            CHECK (debit > 0 OR credit > 0)
        )
        """,
        "COMMENT ON TABLE journal_lines IS 'DuckDB: no FK enforcement. Double-entry balance is validated before insert.'",
        "ALTER TABLE journal_lines ADD COLUMN IF NOT EXISTS cost_center_code VARCHAR(40)",
        "ALTER TABLE journal_lines ADD COLUMN IF NOT EXISTS profit_center_code VARCHAR(40)",
        "ALTER TABLE journal_lines ADD COLUMN IF NOT EXISTS internal_order_code VARCHAR(40)",
        "ALTER TABLE journal_lines ADD COLUMN IF NOT EXISTS tax_code VARCHAR(20)",
        "ALTER TABLE journal_lines ADD COLUMN IF NOT EXISTS source_document_type VARCHAR",
        "ALTER TABLE journal_lines ADD COLUMN IF NOT EXISTS source_document_id UUID",
        "ALTER TABLE journal_lines ADD COLUMN IF NOT EXISTS posting_key VARCHAR(10)",
        "ALTER TABLE journal_lines ADD COLUMN IF NOT EXISTS line_item_no INTEGER",
        "ALTER TABLE journal_lines ADD COLUMN IF NOT EXISTS account_type VARCHAR(20)",
        "ALTER TABLE journal_lines ADD COLUMN IF NOT EXISTS open_item_managed BOOLEAN DEFAULT FALSE",
        "ALTER TABLE journal_lines ADD COLUMN IF NOT EXISTS ledger_code VARCHAR(10) DEFAULT 'VAS'",

        # ── JOURNAL ENTRY BALANCE VIEW ────────────────────────────────────────
        """
        CREATE VIEW IF NOT EXISTS journal_entry_balance_check AS
        SELECT
            entry_id,
            SUM(debit) AS total_debit,
            SUM(credit) AS total_credit,
            SUM(debit) - SUM(credit) AS imbalance
        FROM journal_lines
        GROUP BY entry_id
        """,

        # ── APPROVAL THRESHOLDS ───────────────────────────────────────────────
        """
        CREATE TABLE IF NOT EXISTS approval_thresholds (
            id UUID PRIMARY KEY DEFAULT uuid(),
            entity_type VARCHAR NOT NULL CHECK (entity_type IN ('JOURNAL_ENTRY', 'BILL_PAYMENT', 'RECON_ADJUSTMENT')),
            currency VARCHAR NOT NULL DEFAULT 'VND',
            auto_approve_limit DECIMAL(38, 6) NOT NULL DEFAULT 0,
            accountant_limit DECIMAL(38, 6) NOT NULL DEFAULT 500000000,
            chief_accountant_limit DECIMAL(38, 6) NOT NULL DEFAULT 5000000000,
            cfo_required_above DECIMAL(38, 6) NOT NULL DEFAULT 10000000000,
            updated_by VARCHAR NOT NULL DEFAULT 'system',
            updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """,
        "COMMENT ON TABLE approval_thresholds IS 'Configurable approval matrix per entity type and currency. Values in base currency units.'",

        # ── AUDIT TRAIL (field-level) ─────────────────────────────────────────
        """
        CREATE TABLE IF NOT EXISTS audit_trail (
            id UUID PRIMARY KEY DEFAULT uuid(),
            entity_type VARCHAR NOT NULL,
            entity_id UUID NOT NULL,
            action VARCHAR NOT NULL CHECK (action IN ('CREATE', 'UPDATE', 'DELETE', 'APPROVE', 'REJECT', 'REVERSE', 'LOCK', 'UNLOCK', 'REOPEN', 'SKIP', 'REVIEW_APPROVE', 'REVIEW_REJECT')),
            performed_by VARCHAR NOT NULL,
            performed_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
            field_name VARCHAR,
            old_value VARCHAR,
            new_value VARCHAR,
            reason VARCHAR,
            ip_address VARCHAR,
            session_id VARCHAR
        )
        """,
        "COMMENT ON TABLE audit_trail IS 'Immutable field-level audit log. Never update or delete rows. Entity types: journal_entry, journal_line, reconciliation_result, bill, invoice, str_report, fiscal_period, blacklist_entry.'",
        """
        CREATE TABLE IF NOT EXISTS credit_decisions (
            id UUID PRIMARY KEY DEFAULT uuid(),
            party_type VARCHAR(20) NOT NULL CHECK (party_type IN ('CUSTOMER', 'MERCHANT')),
            party_id VARCHAR(40) NOT NULL,
            decision VARCHAR(20) NOT NULL CHECK (decision IN ('BLOCK', 'RELEASE')),
            reviewer VARCHAR NOT NULL,
            reason VARCHAR NOT NULL,
            exposure_amount DECIMAL(38, 6) NOT NULL DEFAULT 0,
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS legal_report_runs (
            id UUID PRIMARY KEY DEFAULT uuid(),
            report_type VARCHAR(40) NOT NULL,
            period_from DATE NOT NULL,
            period_to DATE NOT NULL,
            ledger_code VARCHAR(10) NOT NULL DEFAULT 'VAS',
            generated_by VARCHAR NOT NULL,
            generated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
            checksum VARCHAR NOT NULL,
            signoff_status VARCHAR(20) NOT NULL DEFAULT 'GENERATED' CHECK (signoff_status IN ('GENERATED', 'SIGNED_OFF', 'REJECTED'))
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS co_documents (
            id UUID PRIMARY KEY DEFAULT uuid(),
            co_document_number VARCHAR UNIQUE NOT NULL,
            source_fi_document_number VARCHAR,
            document_date DATE NOT NULL,
            posting_date DATE NOT NULL,
            created_by VARCHAR NOT NULL,
            status VARCHAR(20) NOT NULL DEFAULT 'POSTED',
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS co_document_lines (
            id UUID PRIMARY KEY DEFAULT uuid(),
            co_document_id UUID NOT NULL,
            fi_journal_line_id UUID,
            sender_cost_center VARCHAR(40),
            receiver_cost_center VARCHAR(40),
            cost_element VARCHAR(20),
            internal_order_code VARCHAR(40),
            activity_type VARCHAR(40),
            quantity DECIMAL(38, 6) NOT NULL DEFAULT 0,
            amount DECIMAL(38, 6) NOT NULL DEFAULT 0,
            currency VARCHAR NOT NULL DEFAULT 'VND'
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS activity_types (
            code VARCHAR(40) PRIMARY KEY,
            name VARCHAR NOT NULL,
            unit VARCHAR(20) NOT NULL DEFAULT 'H',
            is_active BOOLEAN NOT NULL DEFAULT TRUE
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS activity_prices (
            id UUID PRIMARY KEY DEFAULT uuid(),
            activity_type VARCHAR(40) NOT NULL,
            cost_center_code VARCHAR(40) NOT NULL,
            fiscal_year INTEGER NOT NULL,
            price DECIMAL(38, 6) NOT NULL,
            currency VARCHAR NOT NULL DEFAULT 'VND'
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS activity_allocations (
            id UUID PRIMARY KEY DEFAULT uuid(),
            activity_type VARCHAR(40) NOT NULL,
            sender_cost_center VARCHAR(40) NOT NULL,
            receiver_cost_center VARCHAR(40) NOT NULL,
            quantity DECIMAL(38, 6) NOT NULL,
            price DECIMAL(38, 6) NOT NULL,
            amount DECIMAL(38, 6) NOT NULL,
            co_document_id UUID,
            created_by VARCHAR NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """,

        # ── BLACKLIST / SANCTION ENTRIES ──────────────────────────────────────
        """
        CREATE TABLE IF NOT EXISTS blacklist_entries (
            id UUID PRIMARY KEY DEFAULT uuid(),
            entry_type VARCHAR NOT NULL CHECK (entry_type IN ('COUNTERPARTY_ACCOUNT', 'MERCHANT_CODE', 'BANK_CODE', 'IBAN', 'COUNTRY', 'NAME_FUZZY')),
            value VARCHAR NOT NULL,
            list_name VARCHAR NOT NULL CHECK (list_name IN ('INTERNAL_BLACKLIST', 'OFAC', 'UN_SANCTIONS', 'EU_SANCTIONS', 'SBV_WATCHLIST')),
            reason VARCHAR,
            severity VARCHAR NOT NULL DEFAULT 'HIGH' CHECK (severity IN ('MEDIUM', 'HIGH', 'CRITICAL')),
            is_active BOOLEAN NOT NULL DEFAULT TRUE,
            added_by VARCHAR NOT NULL,
            added_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
            expires_at TIMESTAMPTZ
        )
        """,
        "COMMENT ON TABLE blacklist_entries IS 'Pre-screening blacklist and sanction list entries. CRITICAL severity triggers immediate ON_HOLD without ML scoring.'",

        # ── TRANSACTIONS ──────────────────────────────────────────────────────
        """
        CREATE TABLE IF NOT EXISTS transactions (
            id UUID PRIMARY KEY DEFAULT uuid(),
            txn_ref VARCHAR UNIQUE NOT NULL,
            txn_date TIMESTAMPTZ NOT NULL,
            value_date DATE,
            amount DECIMAL(38, 6) NOT NULL,
            currency VARCHAR NOT NULL,
            channel VARCHAR NOT NULL CHECK (channel IN ('FIAT', 'EWALLET', 'CRYPTO')),
            direction VARCHAR NOT NULL CHECK (direction IN ('INBOUND', 'OUTBOUND')),
            txn_type VARCHAR NOT NULL DEFAULT 'NORMAL'
                CHECK (txn_type IN ('NORMAL', 'CHARGEBACK', 'REFUND', 'REVERSAL', 'SETTLEMENT', 'FEE')),
            original_txn_ref VARCHAR,
            counterparty_bank VARCHAR,
            counterparty_account VARCHAR,
            merchant_code VARCHAR,
            transaction_status VARCHAR NOT NULL DEFAULT 'RECEIVED'
                CHECK (transaction_status IN ('RECEIVED', 'VALIDATED', 'ON_HOLD', 'COMPLETED', 'CANCELLED', 'REVERSED', 'VOIDED')),
            ledger_status VARCHAR NOT NULL DEFAULT 'NONE'
                CHECK (ledger_status IN ('NONE', 'DRAFT', 'PENDING_APPROVAL', 'POSTED', 'REVERSED', 'REJECTED')),
            risk_status VARCHAR NOT NULL DEFAULT 'UNSCORED'
                CHECK (risk_status IN ('UNSCORED', 'PRE_SCREENING', 'BLOCKED', 'CLEARED', 'ML_SCORING', 'SCORED', 'FALLBACK_SCORED', 'UNDER_REVIEW', 'REVIEWED')),
              workflow_status VARCHAR NOT NULL DEFAULT 'NONE'
                  CHECK (workflow_status IN ('NONE', 'AUTO_PROCESSED', 'IN_WORKLIST', 'ASSIGNED', 'IN_PROGRESS', 'ESCALATED', 'CFO_REVIEW', 'COMPLIANCE_REVIEW', 'RESOLVED')),
            compliance_status VARCHAR NOT NULL DEFAULT 'NOT_APPLICABLE'
                CHECK (compliance_status IN ('NOT_APPLICABLE', 'FLAGGED', 'UNDER_INVESTIGATION', 'CLEARED', 'STR_DRAFTED', 'STR_PENDING_REVIEW', 'STR_APPROVED', 'STR_SUBMITTED', 'STR_ACKNOWLEDGED')),
            classification VARCHAR,
            pre_screen_result VARCHAR,
            risk_score DOUBLE,
            risk_reason_codes VARCHAR,
            sla_deadline TIMESTAMPTZ,
            assigned_to VARCHAR,
            raw_payload VARCHAR,
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
            CHECK (amount >= 0)
        )
        """,
        "COMMENT ON TABLE transactions IS 'Append-only payment transactions with separate status fields for each lifecycle domain. txn_type CHARGEBACK/REFUND/REVERSAL references original_txn_ref.'",
        "ALTER TABLE transactions ADD COLUMN IF NOT EXISTS status VARCHAR DEFAULT 'RECEIVED'",
        "UPDATE transactions SET status = transaction_status WHERE status IS NULL",
        """
        CREATE TABLE IF NOT EXISTS transaction_events (
            id UUID PRIMARY KEY DEFAULT uuid(),
            transaction_id UUID NOT NULL,
            event_type VARCHAR NOT NULL
                CHECK (event_type IN ('CREATE', 'UPDATE', 'REVIEW_APPROVE', 'REVIEW_REJECT', 'VOID', 'REVERSE')),
            old_status VARCHAR,
            new_status VARCHAR,
            performed_by VARCHAR NOT NULL,
            reason VARCHAR,
            metadata VARCHAR NOT NULL DEFAULT '{}',
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_transaction_events_txn_created ON transaction_events (transaction_id, created_at)",

        """
        CREATE TABLE IF NOT EXISTS transaction_import_jobs (
            id UUID PRIMARY KEY DEFAULT uuid(),
            file_name VARCHAR NOT NULL,
            import_batch_id VARCHAR NOT NULL,
            parquet_path VARCHAR NOT NULL,
            parquet_rows INTEGER NOT NULL DEFAULT 0,
            status VARCHAR NOT NULL DEFAULT 'QUEUED'
                CHECK (status IN ('QUEUED', 'RUNNING', 'COMPLETED', 'FAILED')),
            phase VARCHAR NOT NULL DEFAULT 'queued',
            imported INTEGER NOT NULL DEFAULT 0,
            skipped INTEGER NOT NULL DEFAULT 0,
            low_auto_approved INTEGER NOT NULL DEFAULT 0,
            medium_finance_review INTEGER NOT NULL DEFAULT 0,
            high_cfo_review INTEGER NOT NULL DEFAULT 0,
            critical_cfo_review INTEGER NOT NULL DEFAULT 0,
            errors VARCHAR NOT NULL DEFAULT '[]',
            sample_refs VARCHAR NOT NULL DEFAULT '[]',
            message VARCHAR,
            created_by VARCHAR NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
            started_at TIMESTAMPTZ,
            completed_at TIMESTAMPTZ,
            updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_transaction_import_jobs_status ON transaction_import_jobs (status, created_at)",

        # ── BANK STATEMENTS ───────────────────────────────────────────────────
        """
        CREATE TABLE IF NOT EXISTS bank_statements (
            id UUID PRIMARY KEY DEFAULT uuid(),
            statement_ref VARCHAR NOT NULL,
            bank_code VARCHAR NOT NULL,
            txn_date DATE NOT NULL,
            value_date DATE,
            posting_date DATE,
            amount DECIMAL(38, 6) NOT NULL,
            currency VARCHAR NOT NULL,
            description VARCHAR NOT NULL,
            txn_type VARCHAR NOT NULL DEFAULT 'NORMAL'
                CHECK (txn_type IN ('NORMAL', 'CHARGEBACK', 'REFUND', 'REVERSAL', 'FEE', 'SETTLEMENT')),
            original_ref VARCHAR,
            matched_status VARCHAR NOT NULL DEFAULT 'PENDING'
                CHECK (matched_status IN ('MATCHED', 'PARTIAL', 'UNMATCHED', 'PENDING', 'DUPLICATE')),
            content_hash VARCHAR,
            file_hash VARCHAR,
            imported_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
            imported_by VARCHAR
        )
        """,
        "COMMENT ON TABLE bank_statements IS 'Bank statement lines. content_hash deduplicates rows within a file. file_hash deduplicates entire import files. value_date used for T+N settlement matching.'",

        # ── IMPORT FILE LOG (duplicate detection) ─────────────────────────────
        """
        CREATE TABLE IF NOT EXISTS statement_imports (
            id UUID PRIMARY KEY DEFAULT uuid(),
            file_name VARCHAR NOT NULL,
            file_hash VARCHAR UNIQUE NOT NULL,
            bank_code VARCHAR NOT NULL,
            rows_imported INTEGER NOT NULL DEFAULT 0,
            rows_skipped INTEGER NOT NULL DEFAULT 0,
            imported_by VARCHAR NOT NULL,
            imported_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """,
        "COMMENT ON TABLE statement_imports IS 'Import ledger. file_hash (SHA-256) prevents duplicate CSV imports. Unique constraint on file_hash.'",

        # ── RECONCILIATION RESULTS ────────────────────────────────────────────
        """
        CREATE TABLE IF NOT EXISTS reconciliation_results (
            id UUID PRIMARY KEY DEFAULT uuid(),
            statement_id UUID NOT NULL,
            transaction_id UUID,
            recon_group_id UUID,
            match_type VARCHAR NOT NULL
                CHECK (match_type IN ('MATCHED', 'PARTIAL', 'UNMATCHED', 'PENDING', 'PENDING_MANUAL', 'EXCEPTION', 'DUPLICATE')),
            match_cardinality VARCHAR NOT NULL DEFAULT 'ONE_TO_ONE'
                CHECK (match_cardinality IN ('ONE_TO_ONE', 'ONE_TO_MANY', 'MANY_TO_ONE', 'MANY_TO_MANY')),
            difference_amount DECIMAL(38, 6) NOT NULL DEFAULT 0,
            difference_reason VARCHAR
                CHECK (difference_reason IS NULL OR difference_reason IN (
                    'BANK_FEE', 'MDR', 'FX_DIFFERENCE', 'ROUNDING', 'TAX', 'CHARGEBACK', 'REFUND', 'UNKNOWN'
                )),
            tolerance_applied DECIMAL(38, 6),
            resolved_by VARCHAR,
            assigned_to VARCHAR,
            resolved_at TIMESTAMPTZ,
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """,
        "COMMENT ON TABLE reconciliation_results IS 'Stores result per statement-line. recon_group_id links many-to-one or one-to-many batches.'",
        "ALTER TABLE reconciliation_results ADD COLUMN IF NOT EXISTS match_reason VARCHAR",
        "ALTER TABLE reconciliation_results ADD COLUMN IF NOT EXISTS confidence DOUBLE DEFAULT 0",
        "ALTER TABLE reconciliation_results ADD COLUMN IF NOT EXISTS adjustment_journal_entry_id UUID",

        # ── RECONCILIATION GROUP (many-to-one / one-to-many) ─────────────────
        """
        CREATE TABLE IF NOT EXISTS reconciliation_groups (
            id UUID PRIMARY KEY DEFAULT uuid(),
            group_type VARCHAR NOT NULL CHECK (group_type IN ('ONE_TO_MANY', 'MANY_TO_ONE', 'SPLIT_SETTLEMENT')),
            statement_ids VARCHAR NOT NULL DEFAULT '[]',
            transaction_ids VARCHAR NOT NULL DEFAULT '[]',
            total_statement_amount DECIMAL(38, 6) NOT NULL DEFAULT 0,
            total_transaction_amount DECIMAL(38, 6) NOT NULL DEFAULT 0,
            net_difference DECIMAL(38, 6) NOT NULL DEFAULT 0,
            status VARCHAR NOT NULL DEFAULT 'PENDING'
                CHECK (status IN ('PENDING', 'MATCHED', 'PARTIAL', 'ESCALATED', 'RESOLVED')),
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """,
        "COMMENT ON TABLE reconciliation_groups IS 'Links multiple statements to multiple transactions for batch settlement matching. statement_ids and transaction_ids stored as JSON arrays.'",

        # ── MANUAL QUEUE ──────────────────────────────────────────────────────
        """
        CREATE TABLE IF NOT EXISTS reconciliation_manual_queue (
            id UUID PRIMARY KEY DEFAULT uuid(),
            result_id UUID NOT NULL,
            assigned_to VARCHAR,
            reason VARCHAR NOT NULL,
            priority VARCHAR NOT NULL DEFAULT 'NORMAL' CHECK (priority IN ('LOW', 'NORMAL', 'HIGH', 'URGENT')),
            sla_deadline TIMESTAMPTZ,
            escalated_at TIMESTAMPTZ,
            escalated_to VARCHAR,
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """,

        # ── RECONCILIATION TOLERANCE CONFIG ───────────────────────────────────
        """
        CREATE TABLE IF NOT EXISTS recon_tolerance_config (
            id UUID PRIMARY KEY DEFAULT uuid(),
            bank_code VARCHAR,
            channel VARCHAR,
            currency VARCHAR,
            tolerance_pct DECIMAL(10, 6) NOT NULL DEFAULT 0.005,
            date_tolerance_days INTEGER NOT NULL DEFAULT 3,
            updated_by VARCHAR NOT NULL DEFAULT 'system',
            updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """,
        "COMMENT ON TABLE recon_tolerance_config IS 'Per-bank/channel/currency tolerance override. NULL means wildcard (applies to all). Most specific match wins.'",

        # ── RISK SCORES (enhanced with reason codes) ──────────────────────────
        """
        CREATE TABLE IF NOT EXISTS risk_scores (
            id UUID PRIMARY KEY DEFAULT uuid(),
            transaction_id UUID NOT NULL,
            score DOUBLE NOT NULL CHECK (score >= 0.0 AND score <= 1.0),
            pre_screen_score DOUBLE,
            ml_score DOUBLE,
            rule_score DOUBLE,
            risk_level VARCHAR NOT NULL CHECK (risk_level IN ('LOW', 'MEDIUM', 'HIGH', 'CRITICAL')),
            reason_codes VARCHAR NOT NULL DEFAULT '[]',
            is_fallback BOOLEAN NOT NULL DEFAULT FALSE,
            model_version VARCHAR NOT NULL,
            scored_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """,
        "COMMENT ON TABLE risk_scores IS 'reason_codes: JSON array of rule IDs triggered (e.g. VELOCITY_ALERT, BLACKLIST_HIT). is_fallback = TRUE when ML unavailable and rule-based fallback was used.'",
        "ALTER TABLE risk_scores ADD COLUMN IF NOT EXISTS policy_version INTEGER DEFAULT 1",

        # ── XAI EXPLANATIONS ──────────────────────────────────────────────────
        """
        CREATE TABLE IF NOT EXISTS xai_explanations (
            id UUID PRIMARY KEY DEFAULT uuid(),
            risk_score_id UUID NOT NULL,
            feature_weights VARCHAR NOT NULL,
            attention_masks VARCHAR NOT NULL,
            explanation_text VARCHAR NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """,

        # ── DRIFT MONITORING (online PSI tracking) ────────────────────────────
        """
        CREATE TABLE IF NOT EXISTS drift_monitoring_runs (
            id UUID PRIMARY KEY DEFAULT uuid(),
            window_start TIMESTAMPTZ NOT NULL,
            window_end TIMESTAMPTZ NOT NULL,
            psi DECIMAL(10, 6) NOT NULL,
            severity VARCHAR(20) NOT NULL CHECK (severity IN ('OK', 'WATCH', 'ALERT')),
            sample_size INTEGER NOT NULL,
            fallback_rate DECIMAL(10, 6) NOT NULL,
            distribution_json VARCHAR NOT NULL,
            findings_json VARCHAR NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """,
        "COMMENT ON TABLE drift_monitoring_runs IS 'Online drift monitoring: PSI on risk_score distribution per window. ALERT severity → retraining needed.'",
        "CREATE INDEX IF NOT EXISTS idx_drift_window ON drift_monitoring_runs (window_end)",

        # ── ML MODEL REGISTRY (Phase 3 C1) ───────────────────────────────────
        """
        CREATE TABLE IF NOT EXISTS ml_model_registry (
            version VARCHAR PRIMARY KEY,
            model_dir VARCHAR NOT NULL,
            status VARCHAR NOT NULL CHECK (status IN
                ('CANDIDATE', 'SHADOW', 'CANARY', 'PRODUCTION', 'RETIRED')),
            canary_traffic_pct INTEGER NOT NULL DEFAULT 0
                CHECK (canary_traffic_pct BETWEEN 0 AND 100),
            auc DECIMAL(10, 6),
            f1 DECIMAL(10, 6),
            promoted_by VARCHAR,
            promoted_at TIMESTAMPTZ,
            retired_at TIMESTAMPTZ,
            notes VARCHAR,
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """,
        "COMMENT ON TABLE ml_model_registry IS 'Model lifecycle: CANDIDATE→SHADOW→CANARY→PRODUCTION→RETIRED. Multiple PRODUCTION allowed during A/B; canary_traffic_pct routes traffic by txn_id hash.'",

        # ── REVIEW FEEDBACK (Phase 3 C3) ──────────────────────────────────────
        """
        CREATE TABLE IF NOT EXISTS review_feedback (
            id UUID PRIMARY KEY DEFAULT uuid(),
            transaction_id UUID NOT NULL,
            risk_score_id UUID,
            original_score DECIMAL(10, 6),
            original_risk_level VARCHAR(20),
            analyst_decision VARCHAR(30) NOT NULL CHECK (analyst_decision IN
                ('TRUE_POSITIVE', 'FALSE_POSITIVE', 'TRUE_NEGATIVE', 'FALSE_NEGATIVE')),
            reviewer VARCHAR NOT NULL,
            reviewed_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
            notes VARCHAR
        )
        """,
        "COMMENT ON TABLE review_feedback IS 'Analyst REVIEW outcomes for retraining feedback loop. TRUE/FALSE × POSITIVE/NEGATIVE → confusion-matrix-friendly labels.'",
        "CREATE INDEX IF NOT EXISTS idx_review_txn ON review_feedback (transaction_id)",

        # ── RISK THRESHOLDS (Phase 3 C4 — SSOT) ──────────────────────────────
        """
        CREATE TABLE IF NOT EXISTS risk_thresholds (
            name VARCHAR(20) PRIMARY KEY,
            threshold DECIMAL(10, 6) NOT NULL,
            description VARCHAR,
            updated_by VARCHAR NOT NULL DEFAULT 'system',
            updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """,
        "COMMENT ON TABLE risk_thresholds IS 'Single source of truth for risk thresholds. Backend & ai-engine both read from here.'",

        # ── STR REPORTS (full compliance workflow) ────────────────────────────
        """
        CREATE TABLE IF NOT EXISTS str_reports (
            id UUID PRIMARY KEY DEFAULT uuid(),
            transaction_id UUID NOT NULL,
            risk_score_id UUID NOT NULL,
            report_date DATE NOT NULL,
            submitted_by VARCHAR NOT NULL,
            reviewed_by VARCHAR,
            approved_by VARCHAR,
            status VARCHAR NOT NULL DEFAULT 'DRAFT'
                CHECK (status IN ('DRAFT', 'PENDING_REVIEW', 'APPROVED', 'SUBMITTED', 'ACKNOWLEDGED', 'REJECTED')),
            rejection_reason VARCHAR,
            payload VARCHAR NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """,

        # ── USERS ─────────────────────────────────────────────────────────────
        """
        CREATE TABLE IF NOT EXISTS users (
            id UUID PRIMARY KEY DEFAULT uuid(),
            email VARCHAR UNIQUE NOT NULL,
            hashed_password VARCHAR NOT NULL,
            role VARCHAR NOT NULL DEFAULT 'FINANCE'
                CHECK (role IN ('ADMIN', 'CFO', 'CHIEF_ACCOUNTANT', 'FINANCE', 'COMPLIANCE', 'VIEWER')),
            full_name VARCHAR,
            is_active BOOLEAN NOT NULL DEFAULT TRUE,
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """,

        # ── MERCHANT COUNTERPARTIES ───────────────────────────────────────────
        """
        CREATE TABLE IF NOT EXISTS merchant_counterparties (
            id UUID PRIMARY KEY DEFAULT uuid(),
            merchant_code VARCHAR UNIQUE NOT NULL,
            name VARCHAR NOT NULL,
            settlement_bank VARCHAR NOT NULL,
            settlement_account VARCHAR NOT NULL,
            currency VARCHAR NOT NULL DEFAULT 'VND',
            risk_tier VARCHAR NOT NULL DEFAULT 'STANDARD'
                CHECK (risk_tier IN ('STANDARD', 'ELEVATED', 'HIGH')),
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """,

        # ── FX RATES ─────────────────────────────────────────────────────────
        """
        CREATE TABLE IF NOT EXISTS fx_rates (
            id UUID PRIMARY KEY DEFAULT uuid(),
            rate_date DATE NOT NULL,
            from_currency VARCHAR NOT NULL,
            to_currency VARCHAR NOT NULL,
            rate DECIMAL(38, 12) NOT NULL,
            source VARCHAR NOT NULL DEFAULT 'SBV' CHECK (source IN ('SBV', 'ECB', 'MANUAL')),
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """,
        "COMMENT ON TABLE fx_rates IS 'Daily FX rates for multi-currency revaluation. source SBV = State Bank of Vietnam official rate.'",
        """
        CREATE TABLE IF NOT EXISTS risk_policy_configs (
            id UUID PRIMARY KEY DEFAULT uuid(),
            version INTEGER NOT NULL,
            low_max DOUBLE NOT NULL DEFAULT 0.85,
            medium_max DOUBLE NOT NULL DEFAULT 0.95,
            high_max DOUBLE NOT NULL DEFAULT 0.99,
            medium_sla_hours INTEGER NOT NULL DEFAULT 24,
            high_sla_hours INTEGER NOT NULL DEFAULT 8,
            critical_sla_hours INTEGER NOT NULL DEFAULT 2,
            unmatched_recon_sla_hours INTEGER NOT NULL DEFAULT 24,
            is_active BOOLEAN NOT NULL DEFAULT TRUE,
            updated_by VARCHAR NOT NULL DEFAULT 'system',
            updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS decision_overrides (
            id UUID PRIMARY KEY DEFAULT uuid(),
            entity_type VARCHAR NOT NULL,
            entity_id UUID NOT NULL,
            override_scope VARCHAR NOT NULL CHECK (override_scope IN ('RISK_DECISION', 'COMPLIANCE_DECISION')),
            action VARCHAR NOT NULL CHECK (action IN ('APPROVE', 'BLOCK', 'HOLD', 'CLEAR')),
            requested_by VARCHAR NOT NULL,
            request_reason VARCHAR NOT NULL,
            related_reason_codes VARCHAR NOT NULL DEFAULT '[]',
            requires_second_approval BOOLEAN NOT NULL DEFAULT FALSE,
            status VARCHAR NOT NULL DEFAULT 'APPROVED'
                CHECK (status IN ('APPROVED', 'PENDING_SECOND_APPROVAL', 'REJECTED')),
            approved_by VARCHAR,
            approval_reason VARCHAR,
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
            approved_at TIMESTAMPTZ
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS report_signoffs (
            id UUID PRIMARY KEY DEFAULT uuid(),
            report_type VARCHAR NOT NULL CHECK (report_type IN ('RECONCILIATION_SUMMARY', 'STR_REPORT', 'PERIOD_CLOSE_REPORT')),
            report_ref VARCHAR NOT NULL,
            signed_off_by VARCHAR NOT NULL,
            reason VARCHAR,
            payload VARCHAR NOT NULL DEFAULT '{}',
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS master_data_approval_requests (
            id UUID PRIMARY KEY DEFAULT uuid(),
            entity_type VARCHAR NOT NULL CHECK (entity_type IN ('BLACKLIST_ENTRY', 'APPROVAL_THRESHOLD', 'FX_RATE')),
            action VARCHAR NOT NULL CHECK (action IN ('CREATE', 'UPDATE', 'DEACTIVATE')),
            payload VARCHAR NOT NULL,
            status VARCHAR NOT NULL DEFAULT 'PENDING_APPROVAL'
                CHECK (status IN ('PENDING_APPROVAL', 'APPROVED', 'REJECTED')),
            requested_by VARCHAR NOT NULL,
            approved_by VARCHAR,
            rejected_by VARCHAR,
            reason VARCHAR NOT NULL,
            requested_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
            decided_at TIMESTAMPTZ
        )
        """,

        # ── FX REVALUATION LOG ────────────────────────────────────────────────
        """
        CREATE TABLE IF NOT EXISTS fx_revaluation_runs (
            id UUID PRIMARY KEY DEFAULT uuid(),
            period_name VARCHAR NOT NULL,
            run_date DATE NOT NULL,
            total_gain_vnd DECIMAL(38, 6) NOT NULL DEFAULT 0,
            total_loss_vnd DECIMAL(38, 6) NOT NULL DEFAULT 0,
            net_pnl_vnd DECIMAL(38, 6) NOT NULL DEFAULT 0,
            journal_entry_id UUID,
            run_by VARCHAR NOT NULL DEFAULT 'system',
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS tax_codes (
            code VARCHAR(20) PRIMARY KEY,
            name VARCHAR NOT NULL,
            tax_type VARCHAR NOT NULL CHECK (tax_type IN ('VAT_OUTPUT', 'VAT_INPUT', 'CIT', 'WHT')),
            rate DECIMAL(18, 6) NOT NULL,
            payable_account_code VARCHAR(20),
            receivable_account_code VARCHAR(20),
            is_active BOOLEAN NOT NULL DEFAULT TRUE,
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS tax_documents (
            id UUID PRIMARY KEY DEFAULT uuid(),
            document_ref VARCHAR UNIQUE NOT NULL,
            source_document_type VARCHAR NOT NULL,
            source_document_id UUID,
            tax_code VARCHAR(20) NOT NULL,
            taxable_amount DECIMAL(38, 6) NOT NULL,
            tax_amount DECIMAL(38, 6) NOT NULL,
            currency VARCHAR NOT NULL DEFAULT 'VND',
            status VARCHAR NOT NULL DEFAULT 'DRAFT' CHECK (status IN ('DRAFT', 'POSTED', 'REVERSED')),
            journal_entry_id UUID,
            created_by VARCHAR NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS fixed_assets (
            id UUID PRIMARY KEY DEFAULT uuid(),
            asset_code VARCHAR UNIQUE NOT NULL,
            name VARCHAR NOT NULL,
            company_code VARCHAR(20) NOT NULL DEFAULT 'PSP_VN',
            business_area VARCHAR(20) NOT NULL DEFAULT 'PAYMENTS',
            cost_center_code VARCHAR(40),
            acquisition_date DATE NOT NULL,
            capitalization_date DATE,
            original_cost DECIMAL(38, 6) NOT NULL,
            currency VARCHAR NOT NULL DEFAULT 'VND',
            useful_life_months INTEGER NOT NULL,
            accumulated_depreciation DECIMAL(38, 6) NOT NULL DEFAULT 0,
            status VARCHAR NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('DRAFT', 'ACTIVE', 'RETIRED', 'DISPOSED')),
            asset_account_code VARCHAR(20) NOT NULL DEFAULT '2111',
            accumulated_depr_account_code VARCHAR(20) NOT NULL DEFAULT '2141',
            depreciation_expense_account_code VARCHAR(20) NOT NULL DEFAULT '642',
            created_by VARCHAR NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
            CHECK (original_cost >= 0),
            CHECK (useful_life_months > 0)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS fixed_asset_depreciation_runs (
            id UUID PRIMARY KEY DEFAULT uuid(),
            asset_id UUID NOT NULL,
            period_name VARCHAR NOT NULL,
            depreciation_amount DECIMAL(38, 6) NOT NULL,
            currency VARCHAR NOT NULL DEFAULT 'VND',
            journal_entry_id UUID,
            run_by VARCHAR NOT NULL,
            run_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(asset_id, period_name)
        )
        """,
        # ── CLIENT (SAP multi-tenancy top of org hierarchy) ──────────────────
        """
        CREATE TABLE IF NOT EXISTS clients (
            code VARCHAR(20) PRIMARY KEY,
            name VARCHAR NOT NULL,
            country VARCHAR(2) NOT NULL DEFAULT 'VN',
            is_production BOOLEAN NOT NULL DEFAULT TRUE,
            is_active BOOLEAN NOT NULL DEFAULT TRUE,
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """,
        "COMMENT ON TABLE clients IS 'SAP Client = top of organizational hierarchy. 1 Client → many Company Codes. Mỗi client là 1 independent environment trong system.'",
        # Company codes belong to a client
        "ALTER TABLE company_codes ADD COLUMN IF NOT EXISTS client_code VARCHAR(20) DEFAULT 'CLIENT_PSP'",

        # ── FISCAL YEAR VARIANTS ─────────────────────────────────────────────
        """
        CREATE TABLE IF NOT EXISTS fiscal_year_variants (
            code VARCHAR(10) PRIMARY KEY,
            name VARCHAR NOT NULL,
            start_month INTEGER NOT NULL CHECK (start_month BETWEEN 1 AND 12),
            number_of_periods INTEGER NOT NULL DEFAULT 12,
            has_special_periods BOOLEAN NOT NULL DEFAULT FALSE,
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """,
        "COMMENT ON TABLE fiscal_year_variants IS 'SAP fiscal year variant. K4=calendar (Jan-Dec), V3=Apr-Mar, V6=Jul-Jun, V9=Oct-Sep.'",

        # Tag fiscal_periods với variant để biết kỳ thuộc fiscal year variant nào
        "ALTER TABLE fiscal_periods ADD COLUMN IF NOT EXISTS variant_code VARCHAR(10) DEFAULT 'K4'",
        "ALTER TABLE fiscal_periods ADD COLUMN IF NOT EXISTS period_number INTEGER",
        "ALTER TABLE fiscal_periods ADD COLUMN IF NOT EXISTS fiscal_year INTEGER",
        # Company code chọn variant nào
        "ALTER TABLE company_codes ADD COLUMN IF NOT EXISTS fiscal_year_variant VARCHAR(10) DEFAULT 'K4'",

        # ── CONTROLLING AREA / OPERATING CONCERN (CO module) ─────────────────
        """
        CREATE TABLE IF NOT EXISTS operating_concerns (
            code VARCHAR(20) PRIMARY KEY,
            name VARCHAR NOT NULL,
            currency VARCHAR NOT NULL DEFAULT 'VND',
            is_active BOOLEAN NOT NULL DEFAULT TRUE,
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """,
        "COMMENT ON TABLE operating_concerns IS 'SAP CO-PA Operating Concern. Đại diện cho 1 thị trường có cấu trúc đồng nhất.'",
        """
        CREATE TABLE IF NOT EXISTS controlling_areas (
            code VARCHAR(20) PRIMARY KEY,
            name VARCHAR NOT NULL,
            currency VARCHAR NOT NULL DEFAULT 'VND',
            fiscal_year_variant VARCHAR(10) NOT NULL DEFAULT 'K4',
            chart_of_accounts VARCHAR(20) NOT NULL DEFAULT 'PSP_COA',
            operating_concern VARCHAR(20),
            is_active BOOLEAN NOT NULL DEFAULT TRUE,
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """,
        "COMMENT ON TABLE controlling_areas IS 'SAP CO Controlling Area. Đơn vị self-contained quản lý revenue/expense. 1 CA có thể chứa nhiều Company Code.'",
        # Gán Controlling Area cho Company Code
        "ALTER TABLE company_codes ADD COLUMN IF NOT EXISTS controlling_area VARCHAR(20) DEFAULT 'CA_PSP'",
        # CO objects (đã có cost_centers/profit_centers/internal_orders) cần biết thuộc CA nào
        "ALTER TABLE cost_centers ADD COLUMN IF NOT EXISTS controlling_area VARCHAR(20) DEFAULT 'CA_PSP'",
        "ALTER TABLE profit_centers ADD COLUMN IF NOT EXISTS controlling_area VARCHAR(20) DEFAULT 'CA_PSP'",
        "ALTER TABLE internal_orders ADD COLUMN IF NOT EXISTS controlling_area VARCHAR(20) DEFAULT 'CA_PSP'",

        # ── COST ELEMENTS (CO module) ────────────────────────────────────────
        """
        CREATE TABLE IF NOT EXISTS cost_elements (
            code VARCHAR(20) PRIMARY KEY,
            name VARCHAR NOT NULL,
            cost_element_type VARCHAR(20) NOT NULL CHECK (cost_element_type IN ('PRIMARY', 'SECONDARY')),
            category VARCHAR(40) NOT NULL,
            gl_account_code VARCHAR(20),
            controlling_area VARCHAR(20) NOT NULL DEFAULT 'CA_PSP',
            is_active BOOLEAN NOT NULL DEFAULT TRUE,
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """,
        "COMMENT ON TABLE cost_elements IS 'CO cost element master. PRIMARY = mapped to GL expense/revenue accounts. SECONDARY = used only in CO for allocation/assessment. Category 01=Primary cost, 11=Revenue, 42=Assessment, 43=Distribution.'",
        "CREATE INDEX IF NOT EXISTS idx_cost_elements_type ON cost_elements (cost_element_type)",

        # ── STATISTICAL KEY FIGURES (CO) ─────────────────────────────────────
        """
        CREATE TABLE IF NOT EXISTS statistical_key_figures (
            code VARCHAR(20) PRIMARY KEY,
            name VARCHAR NOT NULL,
            unit_of_measure VARCHAR(20) NOT NULL,
            category VARCHAR(20) NOT NULL CHECK (category IN ('FIXED', 'TOTAL')),
            controlling_area VARCHAR(20) NOT NULL DEFAULT 'CA_PSP',
            is_active BOOLEAN NOT NULL DEFAULT TRUE,
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """,
        "COMMENT ON TABLE statistical_key_figures IS 'SAP CO SKF master. FIXED = giá trị giữ qua các kỳ (headcount, area). TOTAL = giá trị reset mỗi kỳ (transaction volume).'",
        """
        CREATE TABLE IF NOT EXISTS skf_values (
            id UUID PRIMARY KEY DEFAULT uuid(),
            skf_code VARCHAR(20) NOT NULL,
            cost_center_code VARCHAR(40) NOT NULL,
            period_name VARCHAR NOT NULL,
            value DECIMAL(38, 6) NOT NULL,
            posted_by VARCHAR NOT NULL,
            posted_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(skf_code, cost_center_code, period_name)
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_skf_values_period ON skf_values (period_name)",
        "CREATE INDEX IF NOT EXISTS idx_skf_values_cc ON skf_values (cost_center_code)",
        """
        CREATE TABLE IF NOT EXISTS cost_allocation_rules (
            id UUID PRIMARY KEY DEFAULT uuid(),
            rule_code VARCHAR UNIQUE NOT NULL,
            name VARCHAR NOT NULL,
            sender_cost_center VARCHAR(40) NOT NULL,
            receiver_cost_center VARCHAR(40) NOT NULL,
            allocation_basis VARCHAR NOT NULL CHECK (allocation_basis IN ('PERCENTAGE', 'HEADCOUNT', 'AREA', 'USAGE_MINUTES', 'MANUAL_AMOUNT')),
            allocation_value DECIMAL(38, 6) NOT NULL,
            cost_element_account_code VARCHAR(20) NOT NULL DEFAULT '642',
            secondary_cost_element_code VARCHAR(20) NOT NULL DEFAULT '943',
            cycle_type VARCHAR(20) NOT NULL DEFAULT 'DISTRIBUTION' CHECK (cycle_type IN ('DISTRIBUTION', 'ASSESSMENT')),
            is_active BOOLEAN NOT NULL DEFAULT TRUE,
            created_by VARCHAR NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS cost_allocation_runs (
            id UUID PRIMARY KEY DEFAULT uuid(),
            rule_id UUID NOT NULL,
            period_name VARCHAR NOT NULL,
            allocated_amount DECIMAL(38, 6) NOT NULL,
            currency VARCHAR NOT NULL DEFAULT 'VND',
            journal_entry_id UUID,
            status VARCHAR NOT NULL DEFAULT 'DRAFT' CHECK (status IN ('DRAFT', 'POSTED', 'REVERSED')),
            run_by VARCHAR NOT NULL,
            run_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(rule_id, period_name)
        )
        """,

        # ── INVOICES ──────────────────────────────────────────────────────────
        """
        CREATE TABLE IF NOT EXISTS invoices (
            id UUID PRIMARY KEY DEFAULT uuid(),
            invoice_ref VARCHAR,
            merchant_id VARCHAR NOT NULL,
            merchant VARCHAR,
            amount DECIMAL(38, 6) NOT NULL,
            currency VARCHAR NOT NULL DEFAULT 'VND',
            due_date DATE NOT NULL,
            description VARCHAR NOT NULL,
            line_items VARCHAR NOT NULL DEFAULT '[]',
            status VARCHAR NOT NULL DEFAULT 'DRAFT'
                CHECK (status IN ('DRAFT', 'POSTED', 'PARTIAL', 'PAID', 'OVERDUE', 'CANCELLED')),
            payment_ref VARCHAR,
            paid_at TIMESTAMPTZ,
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
            CHECK (amount >= 0)
        )
        """,

        # ── BILLS ─────────────────────────────────────────────────────────────
        """
        CREATE TABLE IF NOT EXISTS bills (
            id UUID PRIMARY KEY DEFAULT uuid(),
            vendor_id VARCHAR NOT NULL,
            vendor_name VARCHAR NOT NULL,
            amount DECIMAL(38, 6) NOT NULL,
            currency VARCHAR NOT NULL DEFAULT 'VND',
            due_date DATE NOT NULL,
            bill_ref VARCHAR UNIQUE NOT NULL,
            category VARCHAR NOT NULL,
            status VARCHAR NOT NULL DEFAULT 'DRAFT'
                CHECK (status IN ('DRAFT', 'APPROVED', 'POSTED', 'PARTIAL', 'PAID', 'CANCELLED')),
            approved_by VARCHAR,
            approved_at TIMESTAMPTZ,
            paid_at TIMESTAMPTZ,
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
            CHECK (amount >= 0)
        )
        """,

        # ── DOCUMENT ATTACHMENTS ──────────────────────────────────────────────
        """
        CREATE TABLE IF NOT EXISTS attachments (
            id UUID PRIMARY KEY DEFAULT uuid(),
            entity_type VARCHAR NOT NULL,
            entity_id UUID NOT NULL,
            file_name VARCHAR NOT NULL,
            file_path VARCHAR NOT NULL,
            file_size INTEGER NOT NULL DEFAULT 0,
            mime_type VARCHAR NOT NULL,
            uploaded_by VARCHAR NOT NULL,
            uploaded_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """,
        "COMMENT ON TABLE attachments IS 'Document evidence attachments for journal entries, reconciliation results, STR reports, and investigations.'",
        "DROP INDEX IF EXISTS idx_transactions_txn_date",
        "DROP INDEX IF EXISTS idx_transactions_status",
        "DROP INDEX IF EXISTS idx_transactions_risk_status",
        "DROP INDEX IF EXISTS idx_transactions_classification",
        "DROP INDEX IF EXISTS idx_transactions_created_at",
        "DROP INDEX IF EXISTS idx_transactions_risk_score",
        "DROP INDEX IF EXISTS idx_transactions_workflow_status",
        "DROP INDEX IF EXISTS idx_transactions_channel",
        "DROP INDEX IF EXISTS idx_transactions_currency",
        "DROP INDEX IF EXISTS idx_transactions_classification_created_at",
        "DROP INDEX IF EXISTS idx_transactions_classification_risk_score",
        "DROP INDEX IF EXISTS idx_invoices_due_date",
        "DROP INDEX IF EXISTS idx_invoices_status",
        "DROP INDEX IF EXISTS idx_invoices_customer_id",
        "DROP INDEX IF EXISTS idx_bills_due_date",
        "DROP INDEX IF EXISTS idx_bills_status",
        "DROP INDEX IF EXISTS idx_bills_vendor_account_id",
        "ALTER TABLE invoices ADD COLUMN IF NOT EXISTS company_code VARCHAR(20) DEFAULT 'PSP_VN'",
        "ALTER TABLE invoices ADD COLUMN IF NOT EXISTS business_area VARCHAR(20) DEFAULT 'PAYMENTS'",
        "ALTER TABLE invoices ADD COLUMN IF NOT EXISTS customer_id VARCHAR(40)",
        "ALTER TABLE bills ADD COLUMN IF NOT EXISTS company_code VARCHAR(20) DEFAULT 'PSP_VN'",
        "ALTER TABLE bills ADD COLUMN IF NOT EXISTS business_area VARCHAR(20) DEFAULT 'PAYMENTS'",
        "ALTER TABLE bills ADD COLUMN IF NOT EXISTS vendor_account_id VARCHAR(40)",
        "ALTER TABLE bills ADD COLUMN IF NOT EXISTS created_by VARCHAR DEFAULT 'system'",
        "ALTER TABLE bills ADD COLUMN IF NOT EXISTS paid_by VARCHAR",
        "ALTER TABLE transactions ADD COLUMN IF NOT EXISTS company_code VARCHAR(20) DEFAULT 'PSP_VN'",
        "ALTER TABLE transactions ADD COLUMN IF NOT EXISTS business_area VARCHAR(20) DEFAULT 'PAYMENTS'",

        # ── VELOCITY CONFIG ───────────────────────────────────────────────────
        """
        CREATE TABLE IF NOT EXISTS velocity_config (
            id UUID PRIMARY KEY DEFAULT uuid(),
            rule_name VARCHAR UNIQUE NOT NULL,
            window_seconds INTEGER NOT NULL,
            max_count INTEGER NOT NULL,
            scope VARCHAR NOT NULL DEFAULT 'GLOBAL' CHECK (scope IN ('GLOBAL', 'ACCOUNT', 'MERCHANT')),
            is_active BOOLEAN NOT NULL DEFAULT TRUE,
            updated_by VARCHAR NOT NULL DEFAULT 'system',
            updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """,

        # ── SLA BREACH LOG ───────────────────────────────────────────────────
        """
        CREATE TABLE IF NOT EXISTS sla_breach_log (
            id UUID PRIMARY KEY DEFAULT uuid(),
            entity_type VARCHAR NOT NULL,
            entity_id UUID NOT NULL,
            sla_deadline TIMESTAMPTZ NOT NULL,
            breached_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
            severity VARCHAR NOT NULL DEFAULT 'NORMAL' CHECK (severity IN ('LOW', 'NORMAL', 'HIGH', 'CRITICAL')),
            resolved_at TIMESTAMPTZ,
            resolved_by VARCHAR
        )
        """,

        # ── INDEXES ───────────────────────────────────────────────────────────
        "ALTER TABLE transactions ADD COLUMN IF NOT EXISTS retention_class VARCHAR DEFAULT 'FINANCIAL_OPERATIONAL'",
        "ALTER TABLE transactions ADD COLUMN IF NOT EXISTS immutable_after_signoff BOOLEAN DEFAULT FALSE",
        "ALTER TABLE reconciliation_results ADD COLUMN IF NOT EXISTS retention_class VARCHAR DEFAULT 'RECONCILIATION_CONTROL'",
        "ALTER TABLE journal_entries ADD COLUMN IF NOT EXISTS retention_class VARCHAR DEFAULT 'ACCOUNTING_RECORD'",
        "ALTER TABLE str_reports ADD COLUMN IF NOT EXISTS retention_class VARCHAR DEFAULT 'COMPLIANCE_RECORD'",
        "ALTER TABLE str_reports ADD COLUMN IF NOT EXISTS immutable_after_submission BOOLEAN DEFAULT FALSE",
        "CREATE INDEX IF NOT EXISTS idx_risk_scores_transaction_id ON risk_scores (transaction_id)",
        "CREATE INDEX IF NOT EXISTS idx_bank_statements_matched_status ON bank_statements (matched_status)",
        "CREATE INDEX IF NOT EXISTS idx_bank_statements_file_hash ON bank_statements (file_hash)",
        "CREATE INDEX IF NOT EXISTS idx_decision_overrides_entity ON decision_overrides (entity_type, entity_id)",
        "CREATE INDEX IF NOT EXISTS idx_report_signoffs_report ON report_signoffs (report_type, report_ref)",
        "CREATE INDEX IF NOT EXISTS idx_master_data_approval_status ON master_data_approval_requests (entity_type, status)",
        "CREATE INDEX IF NOT EXISTS idx_bank_statements_txn_date ON bank_statements (txn_date)",
        "CREATE INDEX IF NOT EXISTS idx_bank_statements_bank_date ON bank_statements (bank_code, txn_date)",
        "CREATE INDEX IF NOT EXISTS idx_bank_statements_bank_date_status ON bank_statements (bank_code, txn_date, matched_status)",
        "CREATE INDEX IF NOT EXISTS idx_reconciliation_results_match_created ON reconciliation_results (match_type, created_at)",
        "CREATE INDEX IF NOT EXISTS idx_reconciliation_results_statement ON reconciliation_results (statement_id)",
        "CREATE INDEX IF NOT EXISTS idx_reconciliation_results_transaction ON reconciliation_results (transaction_id)",
        "CREATE INDEX IF NOT EXISTS idx_audit_trail_entity ON audit_trail (entity_type, entity_id)",
        "CREATE INDEX IF NOT EXISTS idx_audit_trail_performed_at ON audit_trail (performed_at)",
        "CREATE INDEX IF NOT EXISTS idx_blacklist_value ON blacklist_entries (value)",
        "CREATE INDEX IF NOT EXISTS idx_blacklist_type_value ON blacklist_entries (entry_type, value)",
        "CREATE INDEX IF NOT EXISTS idx_fiscal_periods_dates ON fiscal_periods (start_date, end_date)",
        "CREATE INDEX IF NOT EXISTS idx_journal_lines_cost_center ON journal_lines (cost_center_code)",
        "CREATE INDEX IF NOT EXISTS idx_journal_lines_profit_center ON journal_lines (profit_center_code)",
        "CREATE INDEX IF NOT EXISTS idx_journal_lines_entry_account ON journal_lines (entry_id, account_id)",
        "CREATE INDEX IF NOT EXISTS idx_journal_entries_status_period ON journal_entries (status, fiscal_period_id)",
        "CREATE INDEX IF NOT EXISTS idx_fixed_assets_status ON fixed_assets (status)",
        "CREATE INDEX IF NOT EXISTS idx_tax_documents_status ON tax_documents (status)",
        "CREATE INDEX IF NOT EXISTS idx_cost_allocation_runs_period ON cost_allocation_runs (period_name)",
        "DROP INDEX IF EXISTS idx_transactions_created_status",
        "DROP INDEX IF EXISTS idx_transactions_risk_score",
        "DROP INDEX IF EXISTS idx_transactions_merchant_date",
        "DROP INDEX IF EXISTS idx_transactions_workflow",
        "DROP INDEX IF EXISTS idx_transactions_channel",
        "DROP INDEX IF EXISTS idx_transactions_currency",
    ]

    for stmt in statements:
        try:
            conn.execute(stmt)
        except duckdb.Error as exc:
            normalized = " ".join(stmt.strip().split()).upper()
            if normalized.startswith("COMMENT ON TABLE") and "Cannot alter entry" in str(exc):
                continue
            raise

    _ensure_audit_trail_action_constraint(conn)
    _ensure_transaction_lifecycle_tables(conn)
    _ensure_invoice_lifecycle_constraint(conn)
    _ensure_bill_lifecycle_constraint(conn)
    _ensure_sap_fi_co_defaults(conn)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_audit_trail_entity ON audit_trail (entity_type, entity_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_audit_trail_performed_at ON audit_trail (performed_at)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_transaction_events_txn_created ON transaction_events (transaction_id, created_at)")


def _ensure_sap_fi_co_defaults(conn: duckdb.DuckDBPyConnection) -> None:
    for stmt in (
        "ALTER TABLE merchant_counterparties ADD COLUMN IF NOT EXISTS credit_control_area VARCHAR(20)",
        "ALTER TABLE merchant_counterparties ADD COLUMN IF NOT EXISTS credit_limit DECIMAL(38, 6) DEFAULT 0",
        "ALTER TABLE merchant_counterparties ADD COLUMN IF NOT EXISTS risk_category VARCHAR(20) DEFAULT 'LOW'",
        "ALTER TABLE merchant_counterparties ADD COLUMN IF NOT EXISTS payment_terms VARCHAR(20) DEFAULT 'NET30'",
        "ALTER TABLE merchant_counterparties ADD COLUMN IF NOT EXISTS credit_blocked BOOLEAN DEFAULT FALSE",
        "UPDATE customer_master SET payment_terms = 'NET30' WHERE payment_terms IS NULL",
        "UPDATE customer_master SET risk_category = 'LOW' WHERE risk_category IS NULL",
        "UPDATE vendor_master SET payment_terms = 'NET30' WHERE payment_terms IS NULL",
        "UPDATE journal_lines SET ledger_code = 'VAS' WHERE ledger_code IS NULL",
    ):
        conn.execute(stmt)

    document_types = [
        ("SA", "General journal", "GL"),
        ("KR", "Vendor invoice", "AP"),
        ("DR", "Customer invoice", "AR"),
        ("KZ", "Vendor payment", "AP"),
        ("DZ", "Customer receipt", "AR"),
        ("AB", "Accounting document", "GL"),
        ("RE", "Invoice receipt", "MM"),
        ("RV", "Billing document", "SD"),
    ]
    for code, name, module in document_types:
        conn.execute(
            """
            INSERT INTO fi_document_types (code, name, source_module)
            SELECT ?, ?, ?
            WHERE NOT EXISTS (SELECT 1 FROM fi_document_types WHERE code = ?)
            """,
            [code, name, module, code],
        )

    posting_keys = [
        ("40", "DEBIT", "GL", "GL", "G/L debit"),
        ("50", "CREDIT", "GL", "GL", "G/L credit"),
        ("01", "DEBIT", "CUSTOMER", "ASSET", "Customer debit"),
        ("11", "CREDIT", "CUSTOMER", "ASSET", "Customer credit"),
        ("21", "DEBIT", "VENDOR", "LIABILITY", "Vendor debit"),
        ("31", "CREDIT", "VENDOR", "LIABILITY", "Vendor credit"),
    ]
    for row in posting_keys:
        conn.execute(
            """
            INSERT INTO posting_keys (code, debit_credit, account_category, allowed_account_type, name)
            SELECT ?, ?, ?, ?, ?
            WHERE NOT EXISTS (SELECT 1 FROM posting_keys WHERE code = ?)
            """,
            [*row, row[0]],
        )

    for code, name in (("01", "Current period reversal"), ("02", "Prior period reversal")):
        conn.execute(
            """
            INSERT INTO reversal_reasons (code, name)
            SELECT ?, ?
            WHERE NOT EXISTS (SELECT 1 FROM reversal_reasons WHERE code = ?)
            """,
            [code, name, code],
        )

    for code, name, standard, leading in (
        ("VAS", "Vietnam Accounting Standards", "VAS", True),
        ("IFRS", "International Financial Reporting Standards", "IFRS", False),
    ):
        conn.execute(
            """
            INSERT INTO ledgers (code, name, accounting_standard, is_leading)
            SELECT ?, ?, ?, ?
            WHERE NOT EXISTS (SELECT 1 FROM ledgers WHERE code = ?)
            """,
            [code, name, standard, leading, code],
        )

    for code, name, due_days in (("DUE_IMMEDIATE", "Due immediately", 0), ("NET30", "Net 30", 30)):
        conn.execute(
            """
            INSERT INTO payment_terms (code, name, due_days)
            SELECT ?, ?, ?
            WHERE NOT EXISTS (SELECT 1 FROM payment_terms WHERE code = ?)
            """,
            [code, name, due_days, code],
        )

    rows = conn.execute(
        """
        SELECT id, company_code, fiscal_year, document_type
        FROM journal_entries
        WHERE document_number IS NULL
        ORDER BY entry_date, created_at, id
        """
    ).fetchall()
    for row in rows:
        je_id, company_code, fiscal_year, document_type = row
        year = int(fiscal_year or 2026)
        dtype = document_type or "SA"
        current = conn.execute(
            """
            SELECT current_number
            FROM fi_number_ranges
            WHERE company_code = ? AND fiscal_year = ? AND document_type = ?
            """,
            [company_code or "PSP_VN", year, dtype],
        ).fetchone()
        next_number = int(current[0]) + 1 if current else 1
        prefix = f"{company_code or 'PSP_VN'}-{year}-{dtype}-"
        conn.execute(
            """
            DELETE FROM fi_number_ranges
            WHERE company_code = ? AND fiscal_year = ? AND document_type = ?
            """,
            [company_code or "PSP_VN", year, dtype],
        )
        conn.execute(
            """
            INSERT INTO fi_number_ranges (company_code, fiscal_year, document_type, prefix, current_number)
            VALUES (?, ?, ?, ?, ?)
            """,
            [company_code or "PSP_VN", year, dtype, prefix, next_number],
        )
        conn.execute(
            "UPDATE journal_entries SET document_number = ? WHERE id = ?",
            [f"{prefix}{next_number:06d}", je_id],
        )


def _ensure_audit_trail_action_constraint(conn: duckdb.DuckDBPyConnection) -> None:
    rows = conn.execute(
        """
        SELECT constraint_text
        FROM duckdb_constraints()
        WHERE table_name = 'audit_trail'
          AND constraint_type = 'CHECK'
          AND constraint_text LIKE '%action%'
        """
    ).fetchall()
    if rows and all("REVIEW_APPROVE" in (row[0] or "") and "REVIEW_REJECT" in (row[0] or "") for row in rows):
        return

    conn.execute(
        """
        CREATE TABLE audit_trail__new (
            id UUID PRIMARY KEY DEFAULT uuid(),
            entity_type VARCHAR NOT NULL,
            entity_id UUID NOT NULL,
            action VARCHAR NOT NULL CHECK (action IN ('CREATE', 'UPDATE', 'DELETE', 'APPROVE', 'REJECT', 'REVERSE', 'LOCK', 'UNLOCK', 'REOPEN', 'SKIP', 'REVIEW_APPROVE', 'REVIEW_REJECT')),
            performed_by VARCHAR NOT NULL,
            performed_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
            field_name VARCHAR,
            old_value VARCHAR,
            new_value VARCHAR,
            reason VARCHAR,
            ip_address VARCHAR,
            session_id VARCHAR
        )
        """
    )
    conn.execute(
        """
        INSERT INTO audit_trail__new (
            id, entity_type, entity_id, action, performed_by, performed_at,
            field_name, old_value, new_value, reason, ip_address, session_id
        )
        SELECT
            id, entity_type, entity_id, action, performed_by, performed_at,
            field_name, old_value, new_value, reason, ip_address, session_id
        FROM audit_trail
        """
    )
    conn.execute("DROP TABLE audit_trail")
    conn.execute("ALTER TABLE audit_trail__new RENAME TO audit_trail")


def _ensure_transaction_lifecycle_tables(conn: duckdb.DuckDBPyConnection) -> None:
    rows = conn.execute(
        """
        SELECT constraint_text
        FROM duckdb_constraints()
        WHERE table_name = 'transactions'
          AND constraint_type = 'CHECK'
          AND constraint_text LIKE '%transaction_status%'
        """
    ).fetchall()
    if rows and all("VOIDED" in (row[0] or "") and "REVERSED" in (row[0] or "") for row in rows):
        return

    conn.execute(
        """
        CREATE TABLE transactions__new (
            id UUID PRIMARY KEY DEFAULT uuid(),
            txn_ref VARCHAR UNIQUE NOT NULL,
            txn_date TIMESTAMPTZ NOT NULL,
            value_date DATE,
            amount DECIMAL(38, 6) NOT NULL,
            currency VARCHAR NOT NULL,
            channel VARCHAR NOT NULL CHECK (channel IN ('FIAT', 'EWALLET', 'CRYPTO')),
            direction VARCHAR NOT NULL CHECK (direction IN ('INBOUND', 'OUTBOUND')),
            txn_type VARCHAR NOT NULL DEFAULT 'NORMAL'
                CHECK (txn_type IN ('NORMAL', 'CHARGEBACK', 'REFUND', 'REVERSAL', 'SETTLEMENT', 'FEE')),
            original_txn_ref VARCHAR,
            counterparty_bank VARCHAR,
            counterparty_account VARCHAR,
            merchant_code VARCHAR,
            transaction_status VARCHAR NOT NULL DEFAULT 'RECEIVED'
                CHECK (transaction_status IN ('RECEIVED', 'VALIDATED', 'ON_HOLD', 'COMPLETED', 'CANCELLED', 'REVERSED', 'VOIDED')),
            ledger_status VARCHAR NOT NULL DEFAULT 'NONE'
                CHECK (ledger_status IN ('NONE', 'DRAFT', 'PENDING_APPROVAL', 'POSTED', 'REVERSED', 'REJECTED')),
            risk_status VARCHAR NOT NULL DEFAULT 'UNSCORED'
                CHECK (risk_status IN ('UNSCORED', 'PRE_SCREENING', 'BLOCKED', 'CLEARED', 'ML_SCORING', 'SCORED', 'FALLBACK_SCORED', 'UNDER_REVIEW', 'REVIEWED')),
            workflow_status VARCHAR NOT NULL DEFAULT 'NONE'
                CHECK (workflow_status IN ('NONE', 'AUTO_PROCESSED', 'IN_WORKLIST', 'ASSIGNED', 'IN_PROGRESS', 'ESCALATED', 'CFO_REVIEW', 'RESOLVED')),
            compliance_status VARCHAR NOT NULL DEFAULT 'NOT_APPLICABLE'
                CHECK (compliance_status IN ('NOT_APPLICABLE', 'FLAGGED', 'UNDER_INVESTIGATION', 'CLEARED', 'STR_DRAFTED', 'STR_PENDING_REVIEW', 'STR_APPROVED', 'STR_SUBMITTED', 'STR_ACKNOWLEDGED')),
            classification VARCHAR,
            pre_screen_result VARCHAR,
            risk_score DOUBLE,
            risk_reason_codes VARCHAR,
            sla_deadline TIMESTAMPTZ,
            assigned_to VARCHAR,
            raw_payload VARCHAR,
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
            company_code VARCHAR(20) DEFAULT 'PSP_VN',
            business_area VARCHAR(20) DEFAULT 'PAYMENTS',
            CHECK (amount >= 0)
        )
        """
    )
    conn.execute(
        """
        INSERT INTO transactions__new (
            id, txn_ref, txn_date, value_date, amount, currency, channel, direction, txn_type,
            original_txn_ref, counterparty_bank, counterparty_account, merchant_code,
            transaction_status, ledger_status, risk_status, workflow_status, compliance_status,
            classification, pre_screen_result, risk_score, risk_reason_codes,
            sla_deadline, assigned_to, raw_payload, created_at, company_code, business_area
        )
        SELECT
            id, txn_ref, txn_date, value_date, amount, currency, channel, direction, txn_type,
            original_txn_ref, counterparty_bank, counterparty_account, merchant_code,
            CASE
                WHEN transaction_status IN ('COMPLETED', 'CLOSED') THEN 'COMPLETED'
                WHEN transaction_status = 'VALIDATED' THEN 'VALIDATED'
                WHEN transaction_status IN ('ON_HOLD', 'PRE_SCREENING', 'BLOCKED', 'PROCESSING') THEN 'ON_HOLD'
                WHEN transaction_status IN ('FAILED', 'VALIDATION_FAILED') THEN 'CANCELLED'
                WHEN transaction_status IN ('VOIDED', 'VOID') THEN 'VOIDED'
                WHEN transaction_status = 'REVERSED' THEN 'REVERSED'
                ELSE 'RECEIVED'
            END AS transaction_status,
            ledger_status, risk_status, workflow_status, compliance_status,
            classification, pre_screen_result, risk_score, risk_reason_codes,
            sla_deadline, assigned_to, raw_payload, created_at,
            COALESCE(company_code, 'PSP_VN'), COALESCE(business_area, 'PAYMENTS')
        FROM transactions
        """
    )
    conn.execute("DROP TABLE transactions")
    conn.execute("ALTER TABLE transactions__new RENAME TO transactions")


def _ensure_invoice_lifecycle_constraint(conn: duckdb.DuckDBPyConnection) -> None:
    rows = conn.execute(
        """
        SELECT constraint_text
        FROM duckdb_constraints()
        WHERE table_name = 'invoices'
          AND constraint_type = 'CHECK'
          AND constraint_text LIKE '%status%'
        """
    ).fetchall()
    if rows and all("SENT" not in (row[0] or "") and "VOID" not in (row[0] or "") for row in rows):
        return

    conn.execute(
        """
        CREATE TABLE invoices__new (
            id UUID PRIMARY KEY DEFAULT uuid(),
            invoice_ref VARCHAR,
            merchant_id VARCHAR NOT NULL,
            merchant VARCHAR,
            amount DECIMAL(38, 6) NOT NULL,
            currency VARCHAR NOT NULL DEFAULT 'VND',
            due_date DATE NOT NULL,
            description VARCHAR NOT NULL,
            line_items VARCHAR NOT NULL DEFAULT '[]',
            status VARCHAR NOT NULL DEFAULT 'DRAFT'
                CHECK (status IN ('DRAFT', 'POSTED', 'PARTIAL', 'PAID', 'OVERDUE', 'CANCELLED')),
            payment_ref VARCHAR,
            paid_at TIMESTAMPTZ,
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
            company_code VARCHAR(20) DEFAULT 'PSP_VN',
            business_area VARCHAR(20) DEFAULT 'PAYMENTS',
            customer_id VARCHAR(40),
            CHECK (amount >= 0)
        )
        """
    )
    conn.execute(
        """
        INSERT INTO invoices__new (
            id, invoice_ref, merchant_id, merchant, amount, currency, due_date, description, line_items,
            status, payment_ref, paid_at, created_at, company_code, business_area, customer_id
        )
        SELECT
            id, invoice_ref, merchant_id, merchant, amount, currency, due_date, description, line_items,
            CASE
                WHEN status = 'SENT' THEN 'POSTED'
                WHEN status = 'VOID' THEN 'CANCELLED'
                ELSE status
            END,
            payment_ref, paid_at, created_at, COALESCE(company_code, 'PSP_VN'),
            COALESCE(business_area, 'PAYMENTS'), customer_id
        FROM invoices
        """
    )
    conn.execute("DROP TABLE invoices")
    conn.execute("ALTER TABLE invoices__new RENAME TO invoices")


def _ensure_bill_lifecycle_constraint(conn: duckdb.DuckDBPyConnection) -> None:
    rows = conn.execute(
        """
        SELECT constraint_text
        FROM duckdb_constraints()
        WHERE table_name = 'bills'
          AND constraint_type = 'CHECK'
          AND constraint_text LIKE '%status%'
        """
    ).fetchall()
    if rows and all("PENDING" not in (row[0] or "") and "VOID" not in (row[0] or "") for row in rows):
        return

    conn.execute(
        """
        CREATE TABLE bills__new (
            id UUID PRIMARY KEY DEFAULT uuid(),
            vendor_id VARCHAR NOT NULL,
            vendor_name VARCHAR NOT NULL,
            amount DECIMAL(38, 6) NOT NULL,
            currency VARCHAR NOT NULL DEFAULT 'VND',
            due_date DATE NOT NULL,
            bill_ref VARCHAR UNIQUE NOT NULL,
            category VARCHAR NOT NULL,
            status VARCHAR NOT NULL DEFAULT 'DRAFT'
                CHECK (status IN ('DRAFT', 'APPROVED', 'POSTED', 'PARTIAL', 'PAID', 'CANCELLED')),
            approved_by VARCHAR,
            approved_at TIMESTAMPTZ,
            paid_at TIMESTAMPTZ,
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
            company_code VARCHAR(20) DEFAULT 'PSP_VN',
            business_area VARCHAR(20) DEFAULT 'PAYMENTS',
            vendor_account_id VARCHAR(40),
            created_by VARCHAR DEFAULT 'system',
            paid_by VARCHAR,
            CHECK (amount >= 0)
        )
        """
    )
    conn.execute(
        """
        INSERT INTO bills__new (
            id, vendor_id, vendor_name, amount, currency, due_date, bill_ref, category, status,
            approved_by, approved_at, paid_at, created_at, company_code, business_area,
            vendor_account_id, created_by, paid_by
        )
        SELECT
            id, vendor_id, vendor_name, amount, currency, due_date, bill_ref, category,
            CASE
                WHEN status = 'PENDING' AND approved_by IS NOT NULL THEN 'APPROVED'
                WHEN status = 'PENDING' THEN 'DRAFT'
                WHEN status = 'VOID' THEN 'CANCELLED'
                ELSE status
            END,
            approved_by, approved_at, paid_at, created_at, COALESCE(company_code, 'PSP_VN'),
            COALESCE(business_area, 'PAYMENTS'), vendor_account_id, COALESCE(created_by, 'system'), paid_by
        FROM bills
        """
    )
    conn.execute("DROP TABLE bills")
    conn.execute("ALTER TABLE bills__new RENAME TO bills")


def run_migrations(conn: duckdb.DuckDBPyConnection) -> None:
    create_all_tables(conn)
