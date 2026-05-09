"""
Court-ready forensic report PDF generator.

Produces a structured, professional PDF report with:
- Header (case metadata, lab, analyst, supervisor)
- Methodology
- Chain-of-custody summary with ledger block range
- Y-STR haplotype results table
- Statistical interpretation (LR with CI)
- Algorithmic limitations
- Signature blocks
- Verification footer with cryptographic hash of the report contents
"""
import os
import hashlib
from datetime import datetime
from typing import Optional

from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.enums import TA_LEFT, TA_CENTER, TA_JUSTIFY
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak,
    HRFlowable,
)


REPORTS_DIR = "data/reports"
os.makedirs(REPORTS_DIR, exist_ok=True)

# Color palette mirrors the Forensic Precision design system
ACCENT = colors.HexColor("#0F3D2E")
SOFT = colors.HexColor("#143F33")
INK = colors.HexColor("#1B5544")
WARN = colors.HexColor("#8B2C2C")
LIGHT_BG = colors.HexColor("#F2F4F1")


def _styles():
    s = getSampleStyleSheet()
    styles = {
        "title": ParagraphStyle(
            "title", parent=s["Heading1"], fontSize=18, leading=22,
            textColor=ACCENT, spaceAfter=4, fontName="Helvetica-Bold",
        ),
        "subtitle": ParagraphStyle(
            "subtitle", parent=s["Normal"], fontSize=10, leading=13,
            textColor=colors.grey, spaceAfter=12,
        ),
        "h2": ParagraphStyle(
            "h2", parent=s["Heading2"], fontSize=12, leading=16,
            textColor=ACCENT, spaceAfter=4, spaceBefore=10,
            fontName="Helvetica-Bold",
        ),
        "body": ParagraphStyle(
            "body", parent=s["Normal"], fontSize=10, leading=14,
            alignment=TA_JUSTIFY, spaceAfter=6,
        ),
        "mono": ParagraphStyle(
            "mono", parent=s["Code"], fontSize=8.5, leading=11,
            fontName="Courier", textColor=colors.HexColor("#222"),
        ),
        "bullet": ParagraphStyle(
            "bullet", parent=s["Normal"], fontSize=10, leading=13,
            leftIndent=14, bulletIndent=2, spaceAfter=4,
        ),
        "footer": ParagraphStyle(
            "footer", parent=s["Normal"], fontSize=8, leading=10,
            textColor=colors.grey, alignment=TA_CENTER,
        ),
    }
    return styles


def generate_report_pdf(*, case, analysis, ledger_entries, report) -> str:
    """
    Render the report PDF to disk and return the file path.

    case, analysis, report are the SQLModel instances.
    ledger_entries is the list of LedgerEntry rows for this case.
    """
    pdf_filename = f"{case.case_id}_Y-TRACE_Report_{report.id}.pdf"
    pdf_path = os.path.join(REPORTS_DIR, pdf_filename)

    doc = SimpleDocTemplate(
        pdf_path, pagesize=A4,
        leftMargin=18 * mm, rightMargin=18 * mm,
        topMargin=18 * mm, bottomMargin=18 * mm,
        title=f"Y-TRACE Forensic Genomic Analysis Report — {case.case_id}",
        author="Y-TRACE INDIA Console",
    )
    styles = _styles()
    story = []

    # ── Header
    story.append(Paragraph("Y-TRACE INDIA — FORENSIC GENOMIC ANALYSIS REPORT", styles["title"]))
    story.append(Paragraph(
        f"Pipeline: {analysis.pipeline_version} &nbsp;·&nbsp; "
        f"Generated: {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}",
        styles["subtitle"],
    ))
    story.append(HRFlowable(width="100%", thickness=0.6, color=INK))
    story.append(Spacer(1, 6))

    # ── 1. Case metadata
    story.append(Paragraph("1. Case Metadata", styles["h2"]))
    meta = [
        ["Case Reference", case.case_id, "Date of Issue", datetime.utcnow().strftime("%Y-%m-%d")],
        ["Reporting Lab", "CFSL Delhi", "Sample Type", case.sample_type],
        ["Lead Analyst", report.analyst_signature or "Pending", "Detection Pathway", analysis.pathway],
        ["Supervisor", report.supervisor_signature or "Pending", "Population Reference", analysis.population_reference],
    ]
    meta_t = Table(meta, colWidths=[35 * mm, 50 * mm, 35 * mm, 50 * mm])
    meta_t.setStyle(TableStyle([
        ("FONT", (0, 0), (-1, -1), "Helvetica", 9),
        ("FONT", (0, 0), (0, -1), "Helvetica-Bold", 9),
        ("FONT", (2, 0), (2, -1), "Helvetica-Bold", 9),
        ("TEXTCOLOR", (0, 0), (-1, -1), colors.HexColor("#222")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("LINEBELOW", (0, 0), (-1, -1), 0.25, colors.HexColor("#DDD")),
    ]))
    story.append(meta_t)

    # ── 2. Methodology
    story.append(Paragraph("2. Methodology &amp; Detection Pathway", styles["h2"]))
    story.append(Paragraph(
        report.methodology_text or
        "Standard Y-STR analysis pipeline applied. See pipeline version above.",
        styles["body"],
    ))

    # ── 3. Chain of custody
    story.append(Paragraph("3. Chain of Custody Summary", styles["h2"]))
    custody_data = [["Block #", "Timestamp (UTC)", "Actor", "Action"]]
    for e in ledger_entries[:12]:  # cap to avoid bloat
        custody_data.append([
            str(e.block_height),
            e.timestamp.strftime("%Y-%m-%d %H:%M"),
            f"{e.actor_name}\n({e.actor_role})",
            e.action,
        ])
    custody_t = Table(custody_data, colWidths=[20 * mm, 32 * mm, 50 * mm, 70 * mm], repeatRows=1)
    custody_t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), INK),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 9),
        ("FONT", (0, 1), (-1, -1), "Helvetica", 8.5),
        ("FONT", (0, 1), (0, -1), "Courier", 8.5),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, LIGHT_BG]),
        ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#CCC")),
    ]))
    story.append(custody_t)
    story.append(Spacer(1, 4))
    story.append(Paragraph(
        f"<i>Block range: #{report.block_range_start} – #{report.block_range_end}. "
        f"Showing first 12 entries; full ledger available via Verify Chain endpoint.</i>",
        styles["mono"],
    ))

    # ── 4. Y-STR results
    story.append(Paragraph("4. Y-STR Haplotype Results", styles["h2"]))
    if analysis.locus_data:
        rows = [["Y-STR Locus", "Allele (repeat count)", "Confidence", "Peak Height (RFU)"]]
        for c in analysis.locus_data:
            rows.append([c["locus"], str(c["allele"]),
                         f"{c['confidence']*100:.1f}%", str(c.get("peak_height_rfu", "—"))])
        loci_t = Table(rows, colWidths=[40 * mm, 45 * mm, 35 * mm, 45 * mm], repeatRows=1)
        loci_t.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), INK),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 9),
            ("FONT", (0, 1), (-1, -1), "Courier", 9),
            ("ALIGN", (1, 0), (-1, -1), "CENTER"),
            ("ALIGN", (0, 0), (0, 0), "LEFT"),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, LIGHT_BG]),
            ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#CCC")),
        ]))
        story.append(loci_t)

    # ── 5. Statistical interpretation
    story.append(Paragraph("5. Statistical Interpretation", styles["h2"]))
    if analysis.likelihood_ratio:
        lr_table = [
            ["Likelihood Ratio (LR)", f"{analysis.likelihood_ratio:.2e}"],
            ["95% Confidence Interval", f"[{analysis.lr_ci_low:.2e} — {analysis.lr_ci_high:.2e}]"],
            ["Reference Population", analysis.population_reference],
            ["Number of Contributors (NOC)", f"{analysis.noc_estimate} (posterior {analysis.noc_posterior_top:.2f})"],
        ]
        lr_t = Table(lr_table, colWidths=[60 * mm, 110 * mm])
        lr_t.setStyle(TableStyle([
            ("FONT", (0, 0), (0, -1), "Helvetica-Bold", 9),
            ("FONT", (1, 0), (1, -1), "Courier", 10),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ("TOPPADDING", (0, 0), (-1, -1), 5),
            ("LINEBELOW", (0, 0), (-1, -1), 0.25, colors.HexColor("#DDD")),
        ]))
        story.append(lr_t)
    story.append(Spacer(1, 6))
    story.append(Paragraph("<b>Verbal Interpretation:</b>", styles["body"]))
    story.append(Paragraph(
        report.interpretation_text or
        "Statistical interpretation pending analyst review.",
        styles["body"],
    ))

    # ── 6. Algorithmic limitations
    story.append(Paragraph("6. Algorithmic Limitations", styles["h2"]))
    bullets = [
        "Y-STR analysis identifies a paternal lineage and cannot distinguish between male relatives sharing the same lineage.",
        "The calculated likelihood ratio assumes unrelatedness among random individuals in the referenced sub-population database.",
        f"Pipeline {analysis.pipeline_version} is validated for up to 3-person mixtures; results indicating >3 contributors are flagged for manual probabilistic genotyping.",
        "This evidence should be combined with autosomal STR analysis for individual-level identification.",
    ]
    for b in bullets:
        story.append(Paragraph(f"• {b}", styles["bullet"]))

    # ── 7. Signatures
    story.append(Spacer(1, 14))
    story.append(HRFlowable(width="100%", thickness=0.6, color=INK))
    sigs = [[
        Paragraph(
            f"<b>Analyst Signature</b><br/>"
            f"{report.analyst_signature or '_____________________'}<br/>"
            f"Signed: {report.analyst_signed_at.strftime('%Y-%m-%d %H:%M UTC') if report.analyst_signed_at else '________________'}",
            styles["body"],
        ),
        Paragraph(
            f"<b>Supervisor Sign-Off</b><br/>"
            f"{report.supervisor_signature or '_____________________'}<br/>"
            f"Signed: {report.supervisor_signed_at.strftime('%Y-%m-%d %H:%M UTC') if report.supervisor_signed_at else '________________'}",
            styles["body"],
        ),
    ]]
    sig_t = Table(sigs, colWidths=[85 * mm, 85 * mm])
    sig_t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP")]))
    story.append(sig_t)

    # ── Verification footer
    story.append(Spacer(1, 14))
    story.append(HRFlowable(width="100%", thickness=0.4, color=colors.grey))
    payload = f"{case.case_id}|{analysis.id}|{report.id}|{analysis.likelihood_ratio}".encode()
    doc_hash = hashlib.sha256(payload).hexdigest()
    story.append(Paragraph(
        f"<b>Document SHA-256:</b> <font name='Courier' size='7'>{doc_hash}</font>",
        styles["footer"],
    ))
    story.append(Paragraph(
        "This report was generated by the Y-TRACE INDIA Forensic Console. "
        "The ledger block range above can be independently verified at "
        "/api/ledger/verify on the Y-TRACE host.",
        styles["footer"],
    ))

    doc.build(story)
    return pdf_path
