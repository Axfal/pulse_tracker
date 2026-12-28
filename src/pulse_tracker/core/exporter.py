"""Tabular data export engine for Daily, Weekly, Monthly, and Yearly tracking reports."""

from __future__ import annotations

import csv
import html
import json
from datetime import datetime
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from pulse_tracker.core.analytics import format_duration
from pulse_tracker.core.models import DashboardSnapshot, User


def export_csv(snapshot: DashboardSnapshot, user: User, output_path: Path) -> Path:
    """Export timeframe analytics, app rankings, browser activity, and sessions to CSV."""
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    with output_path.open("w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.writer(fh)
        writer.writerow(["Pulse Tracker — Activity Report"])
        writer.writerow(["User", f"{user.full_name} (@{user.username})"])
        writer.writerow(["Timeframe", snapshot.timeframe.label])
        writer.writerow(
            [
                "Period",
                f"{snapshot.range_start.strftime('%Y-%m-%d %H:%M')} to {snapshot.range_end.strftime('%Y-%m-%d %H:%M')}",
            ]
        )
        writer.writerow(["Generated At", datetime.now().strftime("%Y-%m-%d %H:%M:%S")])
        writer.writerow([])

        writer.writerow(["SUMMARY METRICS"])
        writer.writerow(["Metric", "Duration / Value", "Seconds"])
        writer.writerow(["Total Active Time", format_duration(snapshot.total_active_seconds), round(snapshot.total_active_seconds, 1)])
        writer.writerow(["Total Idle Time", format_duration(snapshot.total_idle_seconds), round(snapshot.total_idle_seconds, 1)])
        writer.writerow(["Total Break Time", format_duration(snapshot.total_break_seconds), round(snapshot.total_break_seconds, 1)])
        writer.writerow(["Focus Score", f"{snapshot.focus_score:.1f}%", ""])
        writer.writerow(["Work Sessions", snapshot.total_sessions, ""])
        writer.writerow(["Screenshots Captured", snapshot.screenshot_count, ""])
        writer.writerow([])

        writer.writerow(["PERIOD BREAKDOWN"])
        writer.writerow(["Period", "Active Time", "Idle Time", "Break Time", "Total Time"])
        for b in snapshot.buckets:
            writer.writerow([
                b.label,
                format_duration(b.active_seconds),
                format_duration(b.idle_seconds),
                format_duration(b.break_seconds),
                format_duration(b.total_seconds),
            ])
        writer.writerow([])

        writer.writerow(["MOST USED APPS (RANKED)"])
        writer.writerow(["Rank #", "Application", "Category", "Browser?", "Active Time", "Idle Time", "Total Time", "Share %"])
        for app in snapshot.top_apps:
            writer.writerow([
                app.rank,
                app.app_name,
                app.category,
                "Yes" if app.is_browser else "No",
                format_duration(app.active_seconds),
                format_duration(app.idle_seconds),
                format_duration(app.total_seconds),
                f"{app.percentage:.1f}%",
            ])
        writer.writerow([])

        writer.writerow(["WEB APPS & SITES"])
        writer.writerow(["Rank #", "Web App / Site", "Browser", "Category", "Active Time", "Idle Time", "Total Time"])
        for w in snapshot.web_apps:
            writer.writerow([
                w.rank,
                w.web_app,
                w.browser_name,
                w.category,
                format_duration(w.active_seconds),
                format_duration(w.idle_seconds),
                format_duration(w.total_seconds),
            ])
        writer.writerow([])

        writer.writerow(["BROWSER APPS & ACTIVITY"])
        writer.writerow(["Rank #", "Browser", "Active Time", "Idle Time", "Total Time", "Share %", "Top Pages / Tabs"])
        for br in snapshot.browser_apps:
            top_str = "; ".join(f"{title} ({format_duration(sec)})" for title, sec in br.top_pages)
            writer.writerow([
                br.rank,
                br.browser_name,
                format_duration(br.active_seconds),
                format_duration(br.idle_seconds),
                format_duration(br.total_seconds),
                f"{br.percentage:.1f}%",
                top_str,
            ])
        writer.writerow([])

        writer.writerow(["CHECK-IN / CHECK-OUT SESSIONS"])
        writer.writerow(["Session ID", "Status", "Check In", "Check Out", "Active Time", "Idle Time", "Break Time"])
        for s in snapshot.sessions:
            writer.writerow([
                s.id,
                s.status.value.replace("_", " ").title(),
                s.checkin_at.strftime("%Y-%m-%d %H:%M:%S"),
                s.checkout_at.strftime("%Y-%m-%d %H:%M:%S") if s.checkout_at else "Active",
                format_duration(s.active_seconds),
                format_duration(s.idle_seconds),
                format_duration(s.break_seconds),
            ])

    return output_path


def export_excel(snapshot: DashboardSnapshot, user: User, output_path: Path) -> Path:
    """Export a styled multi-sheet Excel (.xlsx) workbook for the selected timeframe."""
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    wb = Workbook()
    teal_fill = PatternFill(start_color="008069", end_color="008069", fill_type="solid")
    zebra_fill = PatternFill(start_color="F7F8FA", end_color="F7F8FA", fill_type="solid")
    mint_fill = PatternFill(start_color="E7F8F2", end_color="E7F8F2", fill_type="solid")
    header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    title_font = Font(name="Calibri", size=15, bold=True, color="008069")
    body_font = Font(name="Calibri", size=10.5, color="111B21")
    thin_side = Side(border_style="thin", color="E2E8EE")
    cell_border = Border(left=thin_side, right=thin_side, top=thin_side, bottom=thin_side)

    def style_table(ws, start_row: int, headers: list[str], rows: list[list[object]]) -> None:
        for col_idx, h in enumerate(headers, start=1):
            c = ws.cell(row=start_row, column=col_idx, value=h)
            c.fill = teal_fill
            c.font = header_font
            c.alignment = Alignment(horizontal="left", vertical="center")
            c.border = cell_border
        ws.row_dimensions[start_row].height = 24

        for r_offset, row_vals in enumerate(rows, start=1):
            r_idx = start_row + r_offset
            for col_idx, val in enumerate(row_vals, start=1):
                c = ws.cell(row=r_idx, column=col_idx, value=val)
                c.font = body_font
                c.border = cell_border
                c.alignment = Alignment(horizontal="left", vertical="center")
                if r_offset % 2 == 0:
                    c.fill = zebra_fill
            ws.row_dimensions[r_idx].height = 20

        for col_idx in range(1, len(headers) + 1):
            max_len = len(str(headers[col_idx - 1]))
            for row_vals in rows:
                if col_idx - 1 < len(row_vals):
                    max_len = max(max_len, len(str(row_vals[col_idx - 1])))
            ws.column_dimensions[get_column_letter(col_idx)].width = min(max(max_len + 4, 14), 56)

    # Sheet 1: Overview
    ws_over = wb.active
    ws_over.title = "Overview"
    ws_over["A1"] = f"Pulse Tracker — {snapshot.timeframe.label} Activity Report"
    ws_over["A1"].font = title_font
    ws_over["A2"] = f"User: {user.full_name} (@{user.username})  |  Role: {user.role}"
    ws_over["A3"] = (
        f"Range: {snapshot.range_start.strftime('%Y-%m-%d %H:%M')} — "
        f"{snapshot.range_end.strftime('%Y-%m-%d %H:%M')}"
    )
    overview_rows = [
        ["Active Time", format_duration(snapshot.total_active_seconds), round(snapshot.total_active_seconds, 1)],
        ["Idle Time", format_duration(snapshot.total_idle_seconds), round(snapshot.total_idle_seconds, 1)],
        ["Break Time", format_duration(snapshot.total_break_seconds), round(snapshot.total_break_seconds, 1)],
        ["Focus Score", f"{snapshot.focus_score:.1f}%", round(snapshot.focus_score, 2)],
        ["Work Sessions", snapshot.total_sessions, snapshot.total_sessions],
        ["Random Screenshots", snapshot.screenshot_count, snapshot.screenshot_count],
    ]
    style_table(ws_over, 5, ["Metric", "Formatted Value", "Numeric / Seconds"], overview_rows)
    ws_over["A5"].fill = teal_fill
    for r in range(6, 12):
        ws_over.cell(row=r, column=1).fill = mint_fill

    # Sheet 2: Period Breakdown
    ws_period = wb.create_sheet("Period Breakdown")
    ws_period["A1"] = f"{snapshot.timeframe.label} Timeline Breakdown"
    ws_period["A1"].font = title_font
    period_rows = [
        [
            b.label,
            format_duration(b.active_seconds),
            format_duration(b.idle_seconds),
            format_duration(b.break_seconds),
            format_duration(b.total_seconds),
            round(b.active_seconds / 60.0, 2),
            round(b.idle_seconds / 60.0, 2),
        ]
        for b in snapshot.buckets
    ]
    style_table(
        ws_period,
        3,
        ["Period", "Active Time", "Idle Time", "Break Time", "Total Time", "Active (min)", "Idle (min)"],
        period_rows,
    )

    # Sheet 3: Most Used Apps
    ws_apps = wb.create_sheet("Most Used Apps")
    ws_apps["A1"] = f"Most Used Applications ({snapshot.timeframe.label})"
    ws_apps["A1"].font = title_font
    app_rows = [
        [
            a.rank,
            a.app_name,
            a.category,
            "Yes" if a.is_browser else "No",
            format_duration(a.active_seconds),
            format_duration(a.idle_seconds),
            format_duration(a.total_seconds),
            f"{a.percentage:.1f}%",
        ]
        for a in snapshot.top_apps
    ]
    style_table(
        ws_apps,
        3,
        ["Rank #", "Application", "Category", "Browser", "Active Time", "Idle Time", "Total Time", "Share %"],
        app_rows,
    )

    # Sheet 4: Web Apps & Sites
    ws_wa = wb.create_sheet("Web Apps & Sites")
    ws_wa["A1"] = f"Web Apps & Sites ({snapshot.timeframe.label})"
    ws_wa["A1"].font = title_font
    wa_rows = [
        [
            w.rank,
            w.web_app,
            w.browser_name,
            w.category,
            format_duration(w.active_seconds),
            format_duration(w.idle_seconds),
            format_duration(w.total_seconds),
            f"{w.percentage:.1f}%",
        ]
        for w in snapshot.web_apps
    ]
    style_table(
        ws_wa,
        3,
        ["Rank #", "Web App / Site", "Browser", "Category", "Active Time", "Idle Time", "Total Time", "Share %"],
        wa_rows,
    )

    # Sheet 5: Browser Activity
    ws_br = wb.create_sheet("Browser Activity")
    ws_br["A1"] = f"Browser Apps & Web Activity ({snapshot.timeframe.label})"
    ws_br["A1"].font = title_font
    br_rows = [
        [
            p["rank"],
            p["browser_name"],
            p["page_title"],
            format_duration(p["active_seconds"]),
            format_duration(p["idle_seconds"]),
            format_duration(p["total_seconds"]),
        ]
        for p in snapshot.browser_pages
    ]
    style_table(
        ws_br,
        3,
        ["Rank #", "Browser", "Tab / Page Title", "Active Time", "Idle Time", "Total Time"],
        br_rows,
    )

    # Sheet 5: Sessions
    ws_sess = wb.create_sheet("Check-In Sessions")
    ws_sess["A1"] = f"Check-In / Break / Check-Out Log ({snapshot.timeframe.label})"
    ws_sess["A1"].font = title_font
    sess_rows = [
        [
            s.id,
            s.status.value.replace("_", " ").title(),
            s.checkin_at.strftime("%Y-%m-%d %H:%M:%S"),
            s.checkout_at.strftime("%Y-%m-%d %H:%M:%S") if s.checkout_at else "Active",
            format_duration(s.active_seconds),
            format_duration(s.idle_seconds),
            format_duration(s.break_seconds),
            s.notes,
        ]
        for s in snapshot.sessions
    ]
    style_table(
        ws_sess,
        3,
        ["Session ID", "Status", "Check In", "Check Out", "Active Time", "Idle Time", "Break Time", "Notes"],
        sess_rows,
    )

    wb.save(str(output_path))
    return output_path


def export_json(snapshot: DashboardSnapshot, user: User, output_path: Path) -> Path:
    """Export structured timeframe snapshot as local JSON."""
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "app": "Pulse Tracker",
        "exported_at": datetime.now().isoformat(),
        "user": {"full_name": user.full_name, "username": user.username, "role": user.role},
        "timeframe": snapshot.timeframe.value,
        "range_start": snapshot.range_start.isoformat(),
        "range_end": snapshot.range_end.isoformat(),
        "totals": {
            "active_seconds": round(snapshot.total_active_seconds, 2),
            "idle_seconds": round(snapshot.total_idle_seconds, 2),
            "break_seconds": round(snapshot.total_break_seconds, 2),
            "focus_score_percent": round(snapshot.focus_score, 2),
            "sessions": snapshot.total_sessions,
            "screenshots": snapshot.screenshot_count,
        },
        "buckets": [
            {
                "label": b.label,
                "active_seconds": round(b.active_seconds, 2),
                "idle_seconds": round(b.idle_seconds, 2),
                "break_seconds": round(b.break_seconds, 2),
            }
            for b in snapshot.buckets
        ],
        "top_apps": [
            {
                "rank": a.rank,
                "app_name": a.app_name,
                "category": a.category,
                "is_browser": a.is_browser,
                "active_seconds": round(a.active_seconds, 2),
                "idle_seconds": round(a.idle_seconds, 2),
                "total_seconds": round(a.total_seconds, 2),
                "percentage": round(a.percentage, 2),
            }
            for a in snapshot.top_apps
        ],
        "browser_apps": [
            {
                "rank": b.rank,
                "browser_name": b.browser_name,
                "active_seconds": round(b.active_seconds, 2),
                "idle_seconds": round(b.idle_seconds, 2),
                "total_seconds": round(b.total_seconds, 2),
                "percentage": round(b.percentage, 2),
                "top_pages": [{"title": t, "seconds": round(s, 2)} for t, s in b.top_pages],
            }
            for b in snapshot.browser_apps
        ],
    }
    output_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return output_path


def build_report_html(snapshot: DashboardSnapshot, user: User) -> str:
    """Build clean WhatsApp-teal styled HTML suitable for PDF printing."""
    app_rows_html = "".join(
        f"<tr><td>#{a.rank}</td><td>{html.escape(a.app_name)}</td><td>{html.escape(a.category)}</td>"
        f"<td>{format_duration(a.active_seconds)}</td><td>{format_duration(a.idle_seconds)}</td>"
        f"<td>{a.percentage:.1f}%</td></tr>"
        for a in snapshot.top_apps[:25]
    ) or "<tr><td colspan='6'>No application activity recorded in this period.</td></tr>"

    browser_rows_html = "".join(
        f"<tr><td>#{b.rank}</td><td>{html.escape(b.browser_name)}</td>"
        f"<td>{format_duration(b.active_seconds)}</td><td>{format_duration(b.idle_seconds)}</td>"
        f"<td>{b.percentage:.1f}%</td></tr>"
        for b in snapshot.browser_apps
    ) or "<tr><td colspan='5'>No browser activity recorded in this period.</td></tr>"

    bucket_rows_html = "".join(
        f"<tr><td>{html.escape(b.label)}</td><td>{format_duration(b.active_seconds)}</td>"
        f"<td>{format_duration(b.idle_seconds)}</td><td>{format_duration(b.break_seconds)}</td>"
        f"<td>{format_duration(b.total_seconds)}</td></tr>"
        for b in snapshot.buckets
        if b.total_seconds > 0
    ) or "<tr><td colspan='5'>No timeline intervals recorded in this period.</td></tr>"

    return f"""
    <html>
    <head>
    <style>
      body {{ font-family: 'Plus Jakarta Sans', 'Segoe UI', Arial, sans-serif; color: #111B21; font-size: 10pt; }}
      .banner {{ background-color: #008069; color: #FFFFFF; padding: 14px 18px; border-radius: 6px; }}
      .banner h1 {{ margin: 0; font-size: 16pt; }}
      .banner p {{ margin: 4px 0 0 0; font-size: 9pt; color: #E7F8F2; }}
      h2 {{ color: #008069; font-size: 12pt; margin-top: 16px; border-bottom: 1px solid #E2E8EE; padding-bottom: 4px; }}
      table {{ width: 100%; border-collapse: collapse; margin-top: 6px; font-size: 9pt; }}
      th {{ background-color: #008069; color: #FFFFFF; text-align: left; padding: 6px 8px; }}
      td {{ border-bottom: 1px solid #E2E8EE; padding: 6px 8px; }}
      tr:nth-child(even) td {{ background-color: #F7F8FA; }}
      .kpi-table td {{ background-color: #E7F8F2; border: 1px solid #CBD5E1; font-weight: bold; }}
    </style>
    </head>
    <body>
      <div class="banner">
        <h1>Pulse Tracker — {snapshot.timeframe.label} Report</h1>
        <p>User: {html.escape(user.full_name)} (@{html.escape(user.username)}) |
           Period: {snapshot.range_start.strftime('%Y-%m-%d')} to {snapshot.range_end.strftime('%Y-%m-%d')}</p>
      </div>
      <h2>Summary</h2>
      <table class="kpi-table">
        <tr>
          <td>Active: {format_duration(snapshot.total_active_seconds)}</td>
          <td>Idle: {format_duration(snapshot.total_idle_seconds)}</td>
          <td>Break: {format_duration(snapshot.total_break_seconds)}</td>
          <td>Focus: {snapshot.focus_score:.1f}%</td>
          <td>Screenshots: {snapshot.screenshot_count}</td>
        </tr>
      </table>
      <h2>Most Used Applications</h2>
      <table>
        <tr><th>Rank</th><th>Application</th><th>Category</th><th>Active</th><th>Idle</th><th>Share</th></tr>
        {app_rows_html}
      </table>
      <h2>Browser Activity</h2>
      <table>
        <tr><th>Rank</th><th>Browser</th><th>Active</th><th>Idle</th><th>Share</th></tr>
        {browser_rows_html}
      </table>
      <h2>Period Breakdown</h2>
      <table>
        <tr><th>Period</th><th>Active</th><th>Idle</th><th>Break</th><th>Total</th></tr>
        {bucket_rows_html}
      </table>
    </body>
    </html>
    """


def export_pdf(snapshot: DashboardSnapshot, user: User, output_path: Path) -> Path:
    """Render a clean PDF report using Qt's native QTextDocument + QPdfWriter."""
    from PySide6.QtCore import QMarginsF
    from PySide6.QtGui import QPageLayout, QPageSize, QPdfWriter, QTextDocument

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    writer = QPdfWriter(str(output_path))
    writer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
    writer.setPageMargins(QMarginsF(14, 14, 14, 14), QPageLayout.Unit.Millimeter)
    writer.setTitle(f"Pulse Tracker {snapshot.timeframe.label} Report")
    writer.setCreator("Pulse Tracker")

    doc = QTextDocument()
    doc.setHtml(build_report_html(snapshot, user))
    doc.print_(writer)
    return output_path
