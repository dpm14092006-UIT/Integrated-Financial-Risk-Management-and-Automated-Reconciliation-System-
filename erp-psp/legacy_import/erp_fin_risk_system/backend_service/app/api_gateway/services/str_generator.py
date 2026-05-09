from __future__ import annotations

import json
import uuid
from datetime import date, datetime, timezone
from io import BytesIO
from typing import Any

import duckdb

from .risk_service import generate_explanation_text, get_xai_by_risk_score, _get_transaction
from ..schemas.risk import STRReportOut


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------------------
# STR report creation
# ---------------------------------------------------------------------------

def generate_str_report(
    conn: duckdb.DuckDBPyConnection,
    transaction_id: str,
    submitted_by: str,
) -> STRReportOut:
    txn = _get_transaction(conn, str(transaction_id))
    if txn is None:
        raise ValueError(f"Transaction {transaction_id} not found")

    risk_row = conn.execute(
        """
        SELECT id, score, risk_level, model_version, aml_score_0_100
        FROM risk_scores
        WHERE tx_id = ?
        ORDER BY scored_at DESC
        LIMIT 1
        """,
        [str(transaction_id)],
    ).fetchone()
    if risk_row is None:
        raise ValueError(
            f"Transaction {transaction_id} has not been scored yet. "
            "Run POST /score before generating an STR."
        )

    score_id, score, risk_level, model_version, aml_score = risk_row

    xai_row = conn.execute(
        """
        SELECT explanation_text, feature_weights
        FROM xai_explanations
        WHERE risk_score_id = ?
        ORDER BY created_at DESC
        LIMIT 1
        """,
        [score_id],
    ).fetchone()
    explanation_text = xai_row[0] if xai_row else ""
    feature_weights_raw = json.loads(xai_row[1]) if xai_row else []

    raw_payload: dict[str, Any] = {}
    if txn.get("raw_payload_json"):
        try:
            raw_payload = json.loads(txn["raw_payload_json"])
        except (json.JSONDecodeError, TypeError):
            pass

    today = date.today()
    payload: dict[str, Any] = {
        "section_a": {
            "org_name": "Công ty TNHH Thanh toán PSP Việt Nam",
            "org_license": "GP-TGTT-XXX/2020",
            "report_date": today.isoformat(),
            "contact": "compliance@psp.vn",
        },
        "section_b": {
            "transaction_ref": raw_payload.get("reference", txn.get("reference", "")),
            "transaction_date": (
                txn["event_ts"].isoformat()
                if isinstance(txn.get("event_ts"), datetime)
                else str(txn.get("event_ts", ""))
            ),
            "amount": str(txn.get("amount", 0)),
            "currency": txn.get("currency", "VND"),
            "channel": raw_payload.get("channel", ""),
            "counterparty_bank": raw_payload.get("counterparty_bank", ""),
            "counterparty_account": txn.get("receiver_account", ""),
            "direction": raw_payload.get("direction", "INBOUND"),
            "risk_score": score,
            "risk_level": risk_level,
        },
        "section_c": {
            "suspicion_reason": explanation_text,
            "feature_weights": feature_weights_raw,
            "model_version": model_version or "",
        },
        "section_d": {
            "submitted_by": submitted_by,
            "submission_date": today.isoformat(),
            "digital_signature": "PENDING",
        },
    }

    report_id = str(uuid.uuid4())
    created_at = _utcnow()

    conn.execute(
        """
        INSERT INTO str_reports
            (id, transaction_id, risk_score_id, report_date, submitted_by,
             status, payload, created_at)
        VALUES (?, ?, ?, ?, ?, 'DRAFT', ?, ?)
        """,
        [
            report_id,
            str(transaction_id),
            score_id,
            today,
            submitted_by,
            json.dumps(payload, ensure_ascii=False),
            created_at,
        ],
    )

    return STRReportOut(
        id=report_id,
        transaction_id=str(transaction_id),
        risk_score_id=score_id,
        report_date=today,
        submitted_by=submitted_by,
        status="DRAFT",
        payload=payload,
        created_at=created_at,
    )


def get_str_report(conn: duckdb.DuckDBPyConnection, report_id: str) -> STRReportOut:
    row = conn.execute(
        """
        SELECT id, transaction_id, risk_score_id, report_date, submitted_by,
               status, payload, created_at
        FROM str_reports
        WHERE id = ?
        """,
        [report_id],
    ).fetchone()
    if row is None:
        raise ValueError(f"STR report {report_id} not found")
    return STRReportOut(
        id=row[0],
        transaction_id=row[1],
        risk_score_id=row[2],
        report_date=row[3],
        submitted_by=row[4],
        status=row[5],
        payload=json.loads(row[6]),
        created_at=row[7],
    )


# ---------------------------------------------------------------------------
# Export helpers
# ---------------------------------------------------------------------------

def export_str_json(conn: duckdb.DuckDBPyConnection, report_id: str) -> dict[str, Any]:
    report = get_str_report(conn, report_id)
    return report.payload


def export_str_pdf(conn: duckdb.DuckDBPyConnection, report_id: str) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.units import cm
    from reportlab.platypus import (
        HRFlowable,
        Paragraph,
        SimpleDocTemplate,
        Spacer,
        Table,
        TableStyle,
    )

    report = get_str_report(conn, report_id)
    payload = report.payload
    buffer = BytesIO()

    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        topMargin=2 * cm,
        bottomMargin=2 * cm,
        leftMargin=2.5 * cm,
        rightMargin=2.5 * cm,
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "Title",
        parent=styles["Heading1"],
        fontSize=14,
        spaceAfter=6,
        alignment=1,
    )
    section_style = ParagraphStyle(
        "Section",
        parent=styles["Heading2"],
        fontSize=11,
        spaceBefore=12,
        spaceAfter=4,
        textColor=colors.HexColor("#1a1a6e"),
    )
    body_style = styles["Normal"]
    body_style.fontSize = 9

    story = []

    # Header
    story.append(Paragraph("BÁO CÁO GIAO DỊCH ĐÁNG NGỜ", title_style))
    story.append(Paragraph("(Suspicious Transaction Report — STR)", styles["Normal"]))
    story.append(Paragraph("Theo Thông tư 09/2023/TT-NHNN", styles["Normal"]))
    story.append(Spacer(1, 0.4 * cm))
    story.append(HRFlowable(width="100%", thickness=1.5, color=colors.HexColor("#1a1a6e")))
    story.append(Spacer(1, 0.3 * cm))

    def _section(title: str, rows: list[tuple[str, Any]]) -> None:
        story.append(Paragraph(title, section_style))
        data = [[Paragraph(f"<b>{k}</b>", body_style), Paragraph(str(v), body_style)] for k, v in rows]
        tbl = Table(data, colWidths=[6 * cm, 11.5 * cm])
        tbl.setStyle(
            TableStyle([
                ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#f0f4ff")),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cccccc")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ])
        )
        story.append(tbl)

    # Phần A — Tổ chức báo cáo
    a = payload.get("section_a", {})
    _section("PHẦN A — TỔ CHỨC BÁO CÁO", [
        ("Tên tổ chức", a.get("org_name", "")),
        ("Số giấy phép", a.get("org_license", "")),
        ("Ngày báo cáo", a.get("report_date", "")),
        ("Liên hệ", a.get("contact", "")),
    ])

    # Phần B — Thông tin giao dịch
    b = payload.get("section_b", {})
    risk_score_val = b.get("risk_score")
    risk_display = f"{risk_score_val:.4f}" if risk_score_val is not None else "N/A"
    _section("PHẦN B — THÔNG TIN GIAO DỊCH", [
        ("Mã giao dịch", b.get("transaction_ref", "")),
        ("Ngày giao dịch", b.get("transaction_date", "")),
        ("Số tiền", b.get("amount", "")),
        ("Loại tiền", b.get("currency", "")),
        ("Kênh giao dịch", b.get("channel", "")),
        ("Ngân hàng đối tác", b.get("counterparty_bank", "")),
        ("Tài khoản đối tác", b.get("counterparty_account", "")),
        ("Chiều giao dịch", b.get("direction", "")),
        ("Điểm rủi ro", risk_display),
        ("Mức rủi ro", b.get("risk_level", "")),
    ])

    # Phần C — Lý do nghi ngờ
    c = payload.get("section_c", {})
    story.append(Paragraph("PHẦN C — LÝ DO NGHI NGỜ", section_style))
    story.append(Paragraph(c.get("suspicion_reason", "").replace("\n", "<br/>"), body_style))
    story.append(Spacer(1, 0.2 * cm))
    fw_list = c.get("feature_weights", [])
    if fw_list:
        fw_rows = [["Đặc trưng", "Giá trị", "Trọng số"]]
        for fw in fw_list:
            if isinstance(fw, dict):
                fw_rows.append([
                    fw.get("feature", ""),
                    f"{fw.get('value', 0):.4f}",
                    f"{fw.get('weight', 0):.1%}",
                ])
        fw_tbl = Table(fw_rows, colWidths=[8 * cm, 4.5 * cm, 5 * cm])
        fw_tbl.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1a1a6e")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTSIZE", (0, 0), (-1, -1), 8),
            ("GRID", (0, 0), (-1, -1), 0.3, colors.grey),
            ("LEFTPADDING", (0, 0), (-1, -1), 4),
            ("TOPPADDING", (0, 0), (-1, -1), 3),
        ]))
        story.append(fw_tbl)
    story.append(Spacer(1, 0.2 * cm))
    story.append(Paragraph(f"Phiên bản mô hình: {c.get('model_version', 'N/A')}", body_style))

    # Phần D — Người báo cáo
    d = payload.get("section_d", {})
    _section("PHẦN D — NGƯỜI BÁO CÁO", [
        ("Người nộp báo cáo", d.get("submitted_by", "")),
        ("Ngày nộp", d.get("submission_date", "")),
        ("Chữ ký số", d.get("digital_signature", "PENDING")),
    ])

    story.append(Spacer(1, 0.5 * cm))
    story.append(HRFlowable(width="100%", thickness=0.5, color=colors.grey))
    story.append(Spacer(1, 0.2 * cm))
    story.append(Paragraph(
        f"Mã báo cáo: {report.id}  |  Tạo lúc: {report.created_at.strftime('%Y-%m-%d %H:%M:%S UTC')}",
        ParagraphStyle("Footer", parent=body_style, textColor=colors.grey, fontSize=7),
    ))

    doc.build(story)
    return buffer.getvalue()
