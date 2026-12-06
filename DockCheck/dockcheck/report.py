"""Build a standalone receiving handoff from the reconciliation result."""

from html import escape

from .models import Finding, Result


def finding_item(finding: Finding) -> str:
    identifiers = " / ".join(filter(None, (finding.sku, finding.package_id)))
    heading = identifiers or finding.code.replace("_", " ").capitalize()
    references = dict.fromkeys(
        f"{source.ref}, row {source.row}" if source.row is not None else source.ref
        for source in finding.evidence
    )
    sources = "".join(f"<li>{escape(reference)}</li>" for reference in references)
    return (
        f"<li><strong>{escape(heading)}</strong> "
        f"<span>{escape(finding.message)}</span>"
        f"<ul class='sources'>{sources}</ul></li>"
    )


def receiving_report_html(result: Result, *, demo: bool = False) -> str:
    status, guidance = {
        "verified": ("Labels reconciled", "Confirm the delivery before signing."),
        "review": ("Manual review required", "Resolve the items below before sign-off."),
        "input_error": ("Input error", "Correct the files and rerun the check."),
    }[result.status]
    order = f" · PO {escape(result.po_id)}" if result.po_id else ""
    demo_note = (
        "<p><strong>Demo data</strong> · Fictional orders and generated test labels.</p>"
        if demo else ""
    )
    show_expected = any(line.expected_today is not None for line in result.balances)
    expected_heading = "<th>Expected today</th>" if show_expected else ""
    rows = []
    for balance in result.balances:
        cells = (
            balance.line_id, balance.sku, balance.ordered, balance.previously_accepted,
            *([balance.expected_today if balance.expected_today is not None else "—"] if show_expected else []),
            balance.verified_today, balance.outstanding, balance.excess,
            "Provisional" if balance.provisional else "Reconciled",
        )
        rows.append("<tr>" + "".join(f"<td>{escape(str(cell))}</td>" for cell in cells) + "</tr>")
    balances = ""
    if rows:
        balances = (
            "<h2>Order balance</h2><table><thead><tr>"
            f"<th>Line</th><th>SKU</th><th>Ordered</th><th>Prior</th>{expected_heading}<th>Verified today</th>"
            "<th>Outstanding</th><th>Excess</th><th>Balance status</th></tr></thead>"
            f"<tbody>{''.join(rows)}</tbody></table>"
        )
        if any(balance.provisional for balance in result.balances):
            balances += "<p>Provisional balances reflect only the packages verified so far.</p>"
    review = "".join(finding_item(finding) for finding in result.findings if finding.review)
    verified = "".join(
        finding_item(finding) for finding in result.findings if finding.code == "verified_package"
    )
    review_section = f"<h2>Checks before sign-off</h2><ol>{review}</ol>" if review else ""
    verified_section = f"<h2>Verified packages</h2><ul>{verified}</ul>" if verified else ""
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>DockCheck receiving report{order}</title>
<style>
body {{font: 16px/1.5 system-ui, sans-serif; color: #102a33; margin: 2rem auto;
      padding: 0 1.25rem; max-width: 65rem; overflow-wrap: anywhere}}
h1 {{line-height: 1.15}}
table {{border-collapse: collapse; width: 100%; font-size: .9rem}}
th, td {{text-align: left; padding: .4rem; border-bottom: 1px solid #a7b9b7}}
li {{margin-bottom: .35rem}}
.sources {{color: #405959; font-size: .85rem}}
@media print {{
  body {{margin: 0; padding: 0}}
  h2 {{break-after: avoid}}
  tr, li {{break-inside: avoid}}
}}
</style>
</head>
<body>
<main>
<h1>DockCheck receiving report{order}</h1>
{demo_note}
<p><strong>{status}</strong> · {guidance}</p>
{balances}
{review_section}
{verified_section}
</main>
</body>
</html>
"""
