"""Export the receiver's updated history in the same format as the next check."""

import csv
import io
import unicodedata

from .client import parse_csv
from .models import ReceiptRow, Result


def accepted_receipts_csv(result: Result, prior_csv: bytes) -> bytes:
    if result.status != "verified" or any(finding.review for finding in result.findings):
        raise ValueError("Resolve all review items and rerun the check before accepting this delivery.")

    # CSV quoting protects separators, but spreadsheets may still evaluate a PO ID as a formula.
    spreadsheet_id = unicodedata.normalize("NFKC", result.po_id)
    if (spreadsheet_id.lstrip().startswith(("=", "+", "-", "@"))
            or any(unicodedata.category(char) in {"Cc", "Cf"} for char in spreadsheet_id)):
        raise ValueError("To export a spreadsheet-safe history, use a PO ID without a formula prefix or control characters.")

    rows = parse_csv(prior_csv, ReceiptRow, "prior_receipts.csv")
    packages = {}
    for row in rows:
        if row.po_id != result.po_id:
            raise ValueError("The receipt history belongs to a different purchase order.")
        packages[row.package_id] = row.sku

    for finding in result.findings:
        if finding.code != "verified_package":
            continue
        if not finding.sku or not finding.package_id:
            raise ValueError("A verified package is missing its SKU or package ID.")
        if finding.package_id in packages and packages[finding.package_id] != finding.sku:
            raise ValueError("A package ID is linked to two SKUs. Check the receipt history.")
        packages[finding.package_id] = finding.sku
    if len(packages) > 2000:
        raise ValueError("This history would exceed DockCheck's 2,000-package limit. Keep the receiving report for this delivery.")

    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(("po_id", "sku", "package_id"))
    for package_id, sku in packages.items():
        writer.writerow((result.po_id, sku, package_id))
    return output.getvalue().encode("utf-8")
