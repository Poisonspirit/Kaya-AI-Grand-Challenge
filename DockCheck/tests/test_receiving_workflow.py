import asyncio
from pathlib import Path

from streamlit.testing.v1 import AppTest

from dockcheck.client import DATA, case_files, delivery_from_files, inspect_mcp
from dockcheck.ledger import accepted_receipts_csv
from dockcheck.ocr import parse_label


def test_ambiguous_second_sku_blocks_verified_read():
    tokens = [("SKU", "MT-300"), ("PKG", "AA-11"), ("SKU", "??")]
    tsv = "\n".join(
        f"5\t1\t1\t1\t{line}\t{word}\t4\t8\t12\t20\t98\t{text}"
        for line, words in enumerate(tokens, 1) for word, text in enumerate(words, 1)
    )
    assert parse_label(tsv).error == "missing_or_ambiguous_label"


def test_accepted_history_round_trip():
    order, prior, photos = case_files(DATA / "demo" / "split")
    result = asyncio.run(inspect_mcp(delivery_from_files(order, prior, photos, True)))
    accepted = accepted_receipts_csv(result, prior)
    assert accepted_receipts_csv(result, accepted) == accepted
    next_check = asyncio.run(inspect_mcp(delivery_from_files(order, accepted, photos, True)))
    line = next_check.balances[0]
    assert (line.previously_accepted, line.verified_today, line.outstanding) == (11, 0, 1)
    assert all(f.code == "previously_received" for f in next_check.findings)


def test_replace_one_unreadable_photo_and_keep_delivery_note():
    order, prior, photos = case_files(DATA / "demo" / "split")
    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"), default_timeout=25).run()
    app.radio[0].set_value("Upload a delivery").run()
    app.file_uploader[0].set_value(("purchase_order.csv", order, "text/csv"))
    app.file_uploader[1].set_value(("prior_receipts.csv", prior, "text/csv"))
    app.file_uploader[2].set_value([(name, raw if i else b"broken", "image/jpeg") for i, (name, raw) in enumerate(photos)])
    app.file_uploader[3].set_value(("note.csv", b"po_id,sku,expected_today\nPO-520,MT-300,7\n", "text/csv"))
    app.checkbox[1].check().run()
    app.button(key="run").click().run()
    assert not app.exception and app.warning
    app.file_uploader[-1].set_value(("retake.jpg", photos[0][1], "image/jpeg")).run()
    next(b for b in app.button if b.label == "Recheck with replacement").click().run()
    result = app.session_state["result"]
    assert result.status == "review" and result.balances[0].expected_today == 7
    assert result.balances[0].verified_today == 6
    assert [f.code for f in result.findings if f.review] == ["delivery_note_difference"]
    assert any(s.ref.endswith("retake.jpg") for f in result.findings for s in f.evidence)
