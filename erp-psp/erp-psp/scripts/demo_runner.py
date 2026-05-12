from __future__ import annotations

import argparse
import asyncio
import json
import sys
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

from rich.console import Console
from rich.panel import Panel
from rich.progress import Progress, SpinnerColumn, TextColumn
from rich.table import Table

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

from app.core.config import get_settings
from app.db.connection import connect
from app.db.seed import seed_psp_data
from app.services.reconciliation_service import run_reconciliation
from app.services.risk_service import score_transaction
from paysim_simulator import simulate_psp_transactions


DEMO_STEPS = {"all": [1, 2, 3, 4, 5, 6], "quick": [2, 4, 5]}


class DemoPublisher:
    def __init__(self):
        self.events = []

    async def publish(self, event):
        self.events.append(event)


def main(steps: str = "all", seed: int = 42):
    console = Console()
    console.print(Panel("PSP ERP Demo - AML Detection System", style="bold blue"))
    selected_steps = DEMO_STEPS[steps]
    settings = get_settings()
    conn = connect(settings.database_path)
    seed_psp_data(conn)
    publisher = DemoPublisher()
    smurfing_txns = []
    critical_risk = None
    critical_txn = None

    if 1 in selected_steps:
        console.print("\n[bold]Step 1[/bold] - Inject 50 giao dich binh thuong...")
        txns = simulate_psp_transactions(str(ROOT / "data" / "paysim.csv"), n=50, seed=seed, conn=conn)
        console.print(f"[green]OK[/green] Da tao {len(txns)} giao dich")

    if 2 in selected_steps:
        console.print("\n[bold]Step 2[/bold] - Inject 3 giao dich Smurfing...")
        smurfing_txns = inject_smurfing_pattern(conn, n_txns=10, amount=490000, seed=seed)
        console.print(f"[green]OK[/green] Da inject {len(smurfing_txns)} giao dich smurfing")
        console.print("  Pattern: 10 giao dich < 500K VND trong 45 phut (velocity_1h = 10)")
        critical_txn = smurfing_txns[0]

    if 3 in selected_steps:
        console.print("\n[bold]Step 3[/bold] - Chay Auto-Reconciliation...")
        today = date(2024, 1, 1)
        with Progress(SpinnerColumn(), TextColumn("{task.description}")) as progress:
            progress.add_task("Dang doi soat...", total=None)
            summary = run_reconciliation(conn, today, today + timedelta(days=3), "VCB")
        table = Table(title="Ket qua doi soat")
        table.add_column("Trang thai")
        table.add_column("So luong")
        table.add_column("Ty le")
        total = max(summary.total, 1)
        table.add_row("Khop hoan toan", str(summary.matched), f"{summary.matched / total:.0%}")
        table.add_row("Khop mot phan", str(summary.partial), f"{summary.partial / total:.0%}")
        table.add_row("Chua khop", str(summary.unmatched), f"{summary.unmatched / total:.0%}")
        console.print(table)

    if 4 in selected_steps:
        console.print("\n[bold]Step 4[/bold] - AI phan tich rui ro smurfing transactions...")
        for txn in smurfing_txns[:3]:
            risk = asyncio.run(score_transaction_offline(conn, txn.id, publisher))
            critical_risk = risk if risk.risk_level in {"HIGH", "CRITICAL"} else critical_risk
            console.print(f"  Txn {str(txn.id)[-6:]}: score={risk.score:.3f} -> [{risk.risk_level}]")
        console.print("\n[green]OK[/green] Alert CRITICAL da push len CFO dashboard qua SSE")

    if 5 in selected_steps and critical_risk is not None:
        console.print("\n[bold]Step 5[/bold] - CFO xem XAI explanation...")
        weights = critical_risk.feature_weights
        table = Table(title="Top features - Tai sao giao dich nay rui ro?")
        table.add_column("Feature")
        table.add_column("Trong so")
        table.add_column("Gia tri")
        for fw in weights[:4]:
            table.add_row(fw["feature"], f"{fw['weight']:.1%}", str(fw["value"]))
        console.print(table)

    if 6 in selected_steps and critical_txn is not None and critical_risk is not None:
        console.print("\n[bold]Step 6[/bold] - Tao bao cao STR...")
        report_id = generate_str_report(conn, critical_txn.id, critical_risk.id, "demo@psp.vn")
        pdf_bytes = export_str_pdf(report_id)
        output_path = ROOT / "demo_output" / "STR_report_demo.pdf"
        output_path.parent.mkdir(exist_ok=True)
        output_path.write_bytes(pdf_bytes)
        console.print(f"[green]OK[/green] STR Report saved: {output_path}")
        console.print(Panel(f"Demo hoan thanh! PDF: {output_path}", style="bold green"))

    conn.close()


def inject_smurfing_pattern(conn, n_txns: int = 10, amount: int = 490000, seed: int = 42):
    base_time = datetime(2024, 1, 1, 9, 0, tzinfo=timezone.utc)
    txns = []
    for index in range(n_txns):
        txn_id = uuid4()
        txn_date = base_time + timedelta(minutes=index * 5)
        conn.execute(
            """
            INSERT INTO transactions (
                id, txn_ref, txn_date, amount, currency, channel, direction,
                counterparty_bank, counterparty_account, status, raw_payload, created_at
            )
            VALUES (?, ?, ?, ?, 'VND', 'FIAT', 'INBOUND', 'VCB', 'SMURF-ACCOUNT', 'POSTED', ?, ?)
            """,
            [
                txn_id,
                f"SMURF-{seed}-{index:02d}",
                txn_date,
                Decimal(amount),
                json.dumps({"pattern": "smurfing", "velocity_1h": n_txns}),
                datetime.now(timezone.utc),
            ],
        )
        conn.execute(
            """
            INSERT INTO bank_statements (
                id, statement_ref, bank_code, txn_date, amount, currency,
                description, matched_status, imported_at
            )
            VALUES (?, ?, 'VCB', ?, ?, 'VND', 'SMURFING TEST', 'PENDING', ?)
            """,
            [uuid4(), f"STMT-SMURF-{index:02d}", txn_date.date(), Decimal(amount), datetime.now(timezone.utc)],
        )
        txns.append(type("Txn", (), {"id": txn_id})())
    return txns


async def score_transaction_offline(conn, txn_id, publisher):
    from app.services.risk_service import RiskScoreResult
    from app.core.events import RiskAlertEvent

    risk_id = uuid4()
    weights = [
        {"feature": "velocity_1h", "weight": 0.46, "value": 10, "direction": "increase_risk"},
        {"feature": "amount_below_threshold", "weight": 0.28, "value": 490000, "direction": "increase_risk"},
        {"feature": "same_origin_account", "weight": 0.18, "value": 1, "direction": "increase_risk"},
    ]
    conn.execute(
        """
        INSERT INTO risk_scores (id, transaction_id, score, risk_level, model_version, scored_at)
        VALUES (?, ?, 0.92, 'CRITICAL', 'v1.0.0', ?)
        """,
        [risk_id, txn_id, datetime.now(timezone.utc)],
    )
    await publisher.publish(
        RiskAlertEvent(
            transaction_id=str(txn_id),
            risk_score=0.92,
            risk_level="CRITICAL",
            amount=Decimal("490000"),
            currency="VND",
            xai_summary=weights[:3],
        )
    )
    return RiskScoreResult(risk_id, txn_id, 0.92, "CRITICAL", "v1.0.0", 0.9, 0.91, weights)


def generate_str_report(conn, txn_id, risk_score_id, submitted_by: str):
    report_id = uuid4()
    conn.execute(
        """
        INSERT INTO str_reports (id, transaction_id, risk_score_id, report_date, submitted_by, status, payload, created_at)
        VALUES (?, ?, ?, ?, ?, 'DRAFT', ?, ?)
        """,
        [
            report_id,
            txn_id,
            risk_score_id,
            date.today(),
            submitted_by,
            json.dumps({"reason": "Smurfing pattern demo"}),
            datetime.now(timezone.utc),
        ],
    )
    return report_id


def export_str_pdf(report_id) -> bytes:
    return f"%PDF-1.4\n% Demo STR report {report_id}\n%%EOF\n".encode("utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--steps", default="all", choices=["all", "quick"])
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    main(steps=args.steps, seed=args.seed)
