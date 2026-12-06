import asyncio
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from dockcheck.client import DATA, InputError, case_files, delivery_from_files, inspect_mcp, parse_csv
from dockcheck.models import Delivery, OrderRow, Photo, ReceiptRow
from dockcheck.ocr import Label, parse_label
from dockcheck.reconcile import reconcile
from dockcheck.report import receiving_report_html

ORDER = OrderRow(po_id="PO-1", line_id="1", sku="MT-10", ordered_packages=3, row=2)
PRIOR = ReceiptRow(po_id="PO-1", sku="MT-10", package_id="AA-01", row=2)


def exercise(monkeypatch, labels, complete=True, receipts=None):
    monkeypatch.setattr("dockcheck.reconcile.read_labels", lambda _: labels)
    return reconcile(Delivery(
        order=[ORDER], receipts=[PRIOR] if receipts is None else receipts,
        photos=[Photo(photo_id=photo_id, image_base64="") for photo_id in labels],
        all_photographed=complete,
    ))


def label(serial, sku="MT-10", confidence=96):
    return Label(sku, serial, confidence, (3, 8, 90, 60), f"SKU {sku}\nPKG {serial}")


def test_retakes_count_once_and_sources_remain(monkeypatch):
    result = exercise(monkeypatch, {"first": label("AA-02"), "retake": label("AA-02"), "second": label("AA-03")})
    balance = result.balances[0]
    assert result.status == "verified"
    assert (balance.verified_today, balance.outstanding) == (2, 0)
    assert {source.ref for source in result.findings[0].evidence} == {"first", "retake", "purchase_order.csv"}


@pytest.mark.parametrize(("labels", "code"), [
    ({"first": label("AA-01")}, "previously_received"),
    ({"first": label("AA-02", "PL-90")}, "unexpected_sku"),
    ({"first": label("AA-02"), "other": label("AA-02", "PL-90")}, "conflicting_package"),
    ({"first": label("AA-02", confidence=84)}, "low_confidence"),
])
def test_unverified_labels_need_review(monkeypatch, labels, code):
    result = exercise(monkeypatch, labels)
    assert result.status == "review"
    assert result.balances[0].verified_today == 0
    assert result.balances[0].provisional
    assert result.findings[0].code == code


def test_incomplete_coverage_preserves_verified_minimum(monkeypatch):
    result = exercise(monkeypatch, {"first": label("AA-02")}, complete=False)
    assert result.status == "review"
    assert result.balances[0].verified_today == 1
    assert result.balances[0].provisional


def test_prior_package_with_different_sku_explains_both_sources(monkeypatch):
    result = exercise(monkeypatch, {"arrival.jpg": label("AA-01", "PL-90")})
    finding = result.findings[0]
    assert finding.review and finding.code == "previously_received"
    assert "photo shows SKU PL-90" in finding.message and "receipt lists MT-10" in finding.message
    assert [(source.ref, source.row) for source in finding.evidence] == [
        ("arrival.jpg", None), ("prior_receipts.csv", 2),
    ]


def test_printable_report_keeps_review_actions_and_escapes_file_names(monkeypatch):
    blurred = Label(None, None, 0, None, "", "missing_or_ambiguous_label")
    result = exercise(monkeypatch, {"<blurred>.jpg": blurred, "clear.jpg": label("AA-02")})
    report = receiving_report_html(result)
    assert "Manual review required" in report and "Provisional balances" in report
    assert "Retake a close-up" in report and "&lt;blurred&gt;.jpg" in report
    assert "<blurred>.jpg" not in report
    assert "MT-10 / AA-02" in report and "purchase_order.csv, row 2" in report
    assert "Demo data" not in report
    assert "Demo data" in receiving_report_html(result, demo=True)


def test_upload_requires_receipts_or_explicit_empty_history():
    order, receipts, photos = case_files(DATA / "demo" / "split")
    app_path = Path(__file__).resolve().parents[1] / "app.py"
    app = AppTest.from_file(str(app_path), default_timeout=20).run()
    app.radio[0].set_value("Upload a delivery").run()
    assert [item.proto.label for item in app.get("download_button")] == [
        "Purchase order template", "Prior receipts template",
    ]
    app.file_uploader[0].set_value(("purchase_order.csv", order, "text/csv"))
    app.file_uploader[2].set_value([(name, raw, "image/jpeg") for name, raw in photos])
    app.run()
    assert app.button(key="run").proto.disabled
    app.checkbox[0].check().run()
    assert app.file_uploader[1].proto.disabled
    app.checkbox[1].check().run()
    app.button(key="run").click().run()
    assert not app.exception and app.success
    assert [metric.value for metric in app.metric] == ["12", "0", "6", "6"]
    app.checkbox[0].uncheck().run()
    assert app.button(key="run").proto.disabled and not app.metric
    app.file_uploader[1].set_value(("prior_receipts.csv", receipts, "text/csv")).run()
    app.button(key="run").click().run()
    assert not app.exception and app.success
    assert [metric.value for metric in app.metric] == ["12", "5", "6", "1"]


def test_excess_is_separate_from_outstanding(monkeypatch):
    result = exercise(monkeypatch, {str(i): label(f"AA-{i:02}") for i in range(2, 5)})
    balance = result.balances[0]
    assert result.status == "review"
    assert (balance.outstanding, balance.excess, balance.provisional) == (0, 1, False)


def test_receipt_with_wrong_po_returns_exact_row(monkeypatch):
    result = exercise(monkeypatch, {}, receipts=[PRIOR.model_copy(update={"po_id": "PO-2"})])
    assert result.status == "input_error"
    assert result.findings[0].evidence[0].row == 2


def test_csv_rejects_noninteger_package_count():
    with pytest.raises(InputError) as raised:
        parse_csv(b"po_id,line_id,sku,ordered_packages\nA,1,MT-10,2.5\n", OrderRow, "order.csv")
    assert raised.value.to_result().findings[0].evidence[0].row == 2


def test_headerless_tsv_keeps_first_word():
    raw = ("5\t1\t1\t1\t1\t1\t0\t0\t50\t10\t97\tSKU\n"
           "5\t1\t1\t1\t1\t2\t51\t0\t50\t10\t89\tMT-10\n"
           "5\t1\t1\t1\t2\t1\t0\t11\t50\t10\t92\tPKG\n"
           "5\t1\t1\t1\t2\t2\t51\t11\t50\t10\t95\tAA-02\n")
    observed = parse_label(raw)
    assert (observed.sku, observed.package_id, observed.confidence) == ("MT-10", "AA-02", 89)


@pytest.mark.parametrize(("name", "status", "new"), [("split", "verified", 6), ("manual", "review", 5)])
def test_full_mcp_client_roundtrip(name, status, new):
    case = DATA / "demo" / name
    result = asyncio.run(inspect_mcp(delivery_from_files(*case_files(case), True)))
    assert result.status == status
    assert result.balances[0].verified_today == new
