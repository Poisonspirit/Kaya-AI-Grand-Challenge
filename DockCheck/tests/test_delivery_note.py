from dockcheck.client import DATA, case_files, delivery_from_files
from dockcheck.reconcile import reconcile


def test_delivery_note_compares_this_shipment_to_verified_count():
    files = case_files(DATA / "demo" / "split")
    for expected, status in [(6, "verified"), (7, "review")]:
        note = f"po_id,sku,expected_today\nPO-520,MT-300,{expected}\n".encode()
        result = reconcile(delivery_from_files(*files, True, delivery_note=note))
        assert result.status == status
        line = result.balances[0]
        assert (line.expected_today, line.verified_today, line.outstanding) == (expected, 6, 1)
        if status == "review":
            issue = next(f for f in result.findings if f.code == "delivery_note_difference")
            assert any(s.kind == "delivery_note" and s.row == 2 for s in issue.evidence)


def test_note_rejects_rows_for_other_orders_and_duplicates():
    files = case_files(DATA / "demo" / "split")
    for rows in ["PO-X,MT-300,3", "PO-520,MT-300,6\nPO-520,MT-300,5"]:
        note = f"po_id,sku,expected_today\n{rows}\n".encode()
        result = reconcile(delivery_from_files(*files, True, delivery_note=note))
        assert result.status == "input_error"
        assert result.findings[0].evidence[0].ref == "delivery_note.csv"
