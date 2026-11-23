"""Reviewer packet builder for ClaimFlow.

Pure functions (no Firestore or FastAPI) so they are easy to test.
The packet is advisory: it never approves or rejects a claim.
"""

from datetime import datetime, timezone
from html import escape
from pathlib import Path

from openpyxl import load_workbook

PROGRAM = "BrightPath Workforce Reimbursement Program (fictional)"
PERIOD = ("2026-09-01", "2026-10-31")
AI_NOTICE = (
    "AI output is advisory. Only a human reviewer can approve or reject a claim."
)
OWNERS = {
    "missing_receipt": "Participant",
    "amount_mismatch": "Participant, then Coordinator",
    "date_outside_period": "Program Coordinator",
}
UNRESOLVED_STATES = ("open", "correction_submitted")


def _norm(value):
    if value is None:
        return None
    if hasattr(value, "date"):
        return value.date().isoformat()
    return str(value)


def _rows(ws):
    rows = ws.iter_rows(values_only=True)
    header = [str(h) for h in next(rows)]
    for row in rows:
        if any(v is not None for v in row):
            yield dict(zip(header, row))


def _money_in(value):
    """Coerce a workbook cell to float, tolerating blanks, commas, and $."""
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return float(value)
    return float(str(value).replace(",", "").replace("$", "").strip())


def load_claims(path: Path) -> dict:
    """Read claim lines and receipts from the synthetic claims workbook."""
    wb = load_workbook(path, read_only=True, data_only=True)
    receipts = {r["line_id"]: r for r in _rows(wb["Receipts"])}
    claims: dict = {}
    for r in _rows(wb["Claim_Lines"]):
        rec = receipts.get(r["line_id"])
        claim = claims.setdefault(
            r["claim_id"],
            {"participant_id": r["participant_id"], "lines": []},
        )
        claim["lines"].append(
            {
                "line_id": r["line_id"],
                "category": r["category"],
                "claimed": _money_in(r["claimed_amount_usd"]),
                "expense_date": _norm(r["expense_date"]),
                "document_file": r["document_file"] or None,
                "receipt_total": (
                    _money_in(rec["receipt_total_usd"]) if rec else None
                ),
                "receipt_date": _norm(rec["receipt_date"]) if rec else None,
            }
        )
    return claims


def _explain(finding: dict, line: dict | None) -> str:
    if not line:
        return "Line not found in the claim data"
    kind = finding.get("error_type")
    if kind == "missing_receipt":
        return (
            f"No receipt for {line['category'].lower()} line of "
            f"{line['claimed']:.2f}"
        )
    if kind == "amount_mismatch":
        total = line["receipt_total"]
        shown = f"{total:.2f}" if total is not None else "unknown"
        return f"Claimed {line['claimed']:.2f}, receipt total {shown}"
    if kind == "date_outside_period":
        return (
            f"Receipt dated {line['receipt_date']}, outside the program "
            f"period {PERIOD[0]} to {PERIOD[1]}"
        )
    return "See rule"


def build_packet(
    claim_id,
    claims,
    findings,
    security,
    audit,
    corrections=(),
    decisions=(),
) -> dict:
    claim = claims[claim_id]
    lines = {ln["line_id"]: ln for ln in claim["lines"]}

    enriched = []
    for f in sorted(
        findings, key=lambda x: (x.get("line_id", ""), x.get("rule_id", ""))
    ):
        line = lines.get(f["line_id"])
        state = f.get("state", "open")
        enriched.append(
            {
                **f,
                "state": state,
                "explanation": f.get("explanation") or _explain(f, line),
                "owner": f.get("owner") or OWNERS.get(f.get("error_type"), ""),
                "confidence": f.get("confidence"),
                "needs_human_review": f.get("needs_human_review", False),
            }
        )

    by_line: dict = {}
    for f in enriched:
        by_line.setdefault(f["line_id"], []).append(f["error_type"])

    table = []
    for ln in claim["lines"]:
        issues = by_line.get(ln["line_id"])
        table.append(
            {**ln, "result": ", ".join(issues) if issues else "No findings"}
        )

    unresolved = [f for f in enriched if f["state"] in UNRESOLVED_STATES]
    if unresolved and decisions:
        status = "reviewed_with_open_findings"
    elif unresolved:
        status = "needs_correction"
    elif decisions:
        status = "reviewed"
    else:
        status = "ready_for_review"

    return {
        "claim_id": claim_id,
        "participant_id": claim["participant_id"],
        "program": PROGRAM,
        "total_claimed_usd": round(sum(ln["claimed"] for ln in claim["lines"]), 2),
        "status": status,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "lines": table,
        "findings": enriched,
        "unresolved_findings": unresolved,
        "corrections": list(corrections),
        "decisions": list(decisions),
        "security_flags": list(security),
        "audit_events": list(audit),
        "notice": AI_NOTICE,
    }


def _e(value) -> str:
    return escape("" if value is None else str(value))


def _money(value) -> str:
    return "" if value is None else f"{value:.2f}"


def _table(headers, rows) -> str:
    head = "".join(f"<th>{_e(h)}</th>" for h in headers)
    body = "".join(
        "<tr>" + "".join(f"<td>{_e(c)}</td>" for c in row) + "</tr>"
        for row in rows
    )
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def render_html(p: dict) -> str:
    """Render the packet as a printable page. Every value is HTML-escaped,
    because documents can contain text written to manipulate readers."""
    findings = _table(
        ["Line", "Error type", "Rule", "Document", "Explanation", "Owner",
         "State", "Confidence"],
        [
            [f["line_id"], f["error_type"], f["rule_id"],
             f.get("document_file") or "none", f["explanation"], f["owner"],
             f["state"],
             "not provided" if f["confidence"] is None else f["confidence"]]
            for f in p["findings"]
        ],
    ) if p["findings"] else "<p>No findings.</p>"

    unresolved = _table(
        ["Line", "Error type", "Rule", "Explanation", "Owner", "Human review"],
        [
            [f["line_id"], f["error_type"], f["rule_id"], f["explanation"],
             f["owner"], "Yes" if f.get("needs_human_review") else "No"]
            for f in p["unresolved_findings"]
        ],
    ) if p["unresolved_findings"] else "<p>No unresolved findings.</p>"

    lines = _table(
        ["Line", "Category", "Claimed (USD)", "Receipt total (USD)",
         "Receipt date", "Document", "Result"],
        [
            [ln["line_id"], ln["category"], _money(ln["claimed"]),
             _money(ln["receipt_total"]), ln["receipt_date"] or "",
             ln["document_file"] or "none", ln["result"]]
            for ln in p["lines"]
        ],
    )

    def history(items, empty):
        if not items:
            return f"<p>{empty}</p>"
        keys = sorted({k for i in items for k in i})
        return _table(keys, [[i.get(k, "") for k in keys] for i in items])

    security = _table(
        ["Line", "Document", "Observation", "Rule", "Matched phrases",
         "Message"],
        [
            [s.get("line_id"), s.get("document_file"),
             s.get("observation_type"), s.get("rule_id"),
             ", ".join(s.get("matched_phrases", [])), s.get("message")]
            for s in p["security_flags"]
        ],
    ) if p["security_flags"] else "<p>No security flags.</p>"

    audit = _table(
        ["Time", "Actor", "Event", "Details"],
        [
            [a.get("timestamp"), a.get("actor_id"), a.get("event_type"),
             a.get("details")]
            for a in p["audit_events"]
        ],
    ) if p["audit_events"] else "<p>No audit events for this claim.</p>"

    css = (
        "body{font-family:system-ui,sans-serif;max-width:980px;margin:2rem auto;"
        "padding:0 1rem;color:#111}h1{margin-bottom:0}h2{margin-top:2rem;"
        "border-bottom:1px solid #ccc;padding-bottom:.2rem}table{border-collapse:"
        "collapse;width:100%;font-size:.9rem}th,td{border:1px solid #bbb;"
        "padding:.35rem .5rem;text-align:left;vertical-align:top}th{background:"
        "#f0f0f0}.notice{background:#fff7d6;border:1px solid #e0c200;"
        "padding:.6rem .8rem}.status{font-weight:700}"
        "@media print{h2{page-break-after:avoid}"
        "tr{page-break-inside:avoid}}"
    )
    total = f"{p['total_claimed_usd']:.2f}"
    return (
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>"
        f"<title>Reviewer packet {_e(p['claim_id'])}</title>"
        f"<style>{css}</style></head><body>"
        f"<h1>Reviewer packet: claim {_e(p['claim_id'])}</h1>"
        f"<p class='notice'>{_e(p['notice'])}</p>"
        "<h2>Claim summary</h2>"
        f"<p>Claim ID: {_e(p['claim_id'])}<br>"
        f"Participant ID: {_e(p['participant_id'])}<br>"
        f"Program: {_e(p['program'])}<br>"
        f"Total claimed: USD {_e(total)}<br>"
        f"Status: <span class='status'>{_e(p['status'])}</span><br>"
        f"Generated: {_e(p['generated_at'])}</p>"
        f"<h2>Line by line</h2>{lines}"
        f"<h2>Unresolved findings</h2>{unresolved}"
        f"<h2>All findings</h2>{findings}"
        "<h2>Correction history</h2>"
        f"{history(p['corrections'], 'No corrections recorded yet.')}"
        "<h2>Decision history</h2>"
        f"{history(p['decisions'], 'No reviewer decision recorded yet.')}"
        f"<h2>Security flags</h2>{security}"
        f"<h2>Audit trail</h2>{audit}"
        "</body></html>"
    )