import asyncio
import hashlib
import json

import streamlit as st
from PIL import Image, ImageDraw

from dockcheck.client import (
    DATA, EMPTY_RECEIPTS_CSV, ORDER_TEMPLATE, InputError, call_mcp, case_files, delivery_from_files,
)
from dockcheck.ocr import orient_image
from dockcheck.ledger import accepted_receipts_csv
from dockcheck.report import receiving_report_html

st.set_page_config(page_title="DockCheck | Delivery verification", page_icon="📦", layout="wide")
st.markdown("""
<style>
[data-testid="stHeader"] {background:transparent}
[data-testid="stAppViewContainer"] {background:#f5f5ef;color:#0d2631}
.block-container {max-width:1120px;padding:2.1rem 2rem 4rem}
.dc-hero {background:#102a33;color:#f9f8f0;border-radius:22px;padding:36px 42px;margin-bottom:20px;
  border-bottom:5px solid #b7e75c}
.dc-hero small {color:#c8ee84;font-weight:700;letter-spacing:.14em;text-transform:uppercase}
.dc-hero strong {display:block;font-size:clamp(42px,7vw,79px);letter-spacing:-.06em;line-height:1.13}
.dc-hero p {margin:10px 0 0;color:#e0e9e6;font-size:19px}
[data-testid="stMetric"] {background:white;border:1px solid #e2e9e3;border-radius:14px;padding:13px 16px}
[data-testid="stMetricValue"] {color:#102a33}
.st-key-run button {min-height:44px}
h2,h3 {letter-spacing:-.025em}
@media(max-width:640px){.block-container{padding:1rem}.dc-hero{padding:25px}}
</style>
<div class="dc-hero">
 <small>Construction receiving</small>
 <strong>DockCheck</strong>
 <p>Verify what arrived against the purchase order before signing.</p>
</div>
""", unsafe_allow_html=True)

mode = st.radio(
    "Delivery source", ("Split delivery", "Unreadable label", "Upload a delivery"),
    horizontal=True,
)
coverage_default = mode != "Upload a delivery"
st.session_state.setdefault("result", None)
st.session_state.setdefault("inputs_at_run", None)

note_bytes = None
with st.container(border=True):
    st.subheader("Delivery files")
    if mode == "Upload a delivery":
        with st.expander("CSV templates and photo instructions"):
            order_template, receipt_template = st.columns(2)
            order_template.download_button(
                "Purchase order template", ORDER_TEMPLATE, "purchase_order.csv",
                mime="text/csv", on_click="ignore",
            )
            receipt_template.download_button(
                "Prior receipts template", EMPTY_RECEIPTS_CSV, "prior_receipts.csv",
                mime="text/csv", on_click="ignore",
            )
            st.write("Replace the sample order row with your PO. Use the same PO ID and exact SKUs in both files.")
            st.write("Take one sharp, straight-on photo per package. Include the printed SKU and package ID on separate lines.")
        first_delivery = st.checkbox(
            "No packages have previously been accepted on this PO",
            help="Select this only after checking the receipt history for the purchase order.",
        )
        left, right = st.columns(2)
        order = left.file_uploader("Purchase order CSV", type="csv")
        receipts = right.file_uploader("Prior receipts CSV", type="csv", disabled=first_delivery)
        photos = st.file_uploader("Package label photos", type=["png", "jpg", "jpeg"], accept_multiple_files=True)
        with st.expander("Compare with a delivery note (optional)"):
            st.caption("Enter only the SKUs and quantities listed for this shipment. Omitted SKUs have no stated quantity.")
            st.code("po_id,sku,expected_today\nPO-EXAMPLE,MT-300,6", language="text")
            note_upload = st.file_uploader("Delivery note CSV", type="csv")
            if note_upload is not None:
                note_bytes = note_upload.getvalue()
        ready = bool(order and (first_delivery or receipts) and photos)
        files = None
        if ready:
            history = EMPTY_RECEIPTS_CSV if first_delivery else receipts.getvalue()
            files = (order.getvalue(), history, [(p.name, p.getvalue()) for p in photos])
    else:
        name = "split" if mode == "Split delivery" else "manual"
        files = case_files(DATA / "demo" / name)
        ready = True
        st.write(f"1 purchase order · 1 receipt history · {len(files[2])} label images")
        st.caption("Bundled example uses fictional records and generated package-label images.")
        with st.expander("Preview delivery inputs"):
            records, history, photo_files = files
            st.code(records.decode(), language="text")
            st.code(history.decode(), language="text")
            st.image(orient_image(photo_files[0][1]), width=420, caption=photo_files[0][0])
    complete = st.checkbox("I photographed every arriving package", value=coverage_default, key=f"{mode}-coverage")
    run = st.button("Check delivery", type="primary", key="run", disabled=not ready)

signature = None
if files:
    order_bytes, history_bytes, photo_files = files
    signature = (
        mode, complete, hashlib.sha256(note_bytes).digest() if note_bytes is not None else None,
        hashlib.sha256(order_bytes).digest(), hashlib.sha256(history_bytes).digest(),
        tuple((name, hashlib.sha256(raw).digest()) for name, raw in photo_files),
    )

if st.session_state.inputs_at_run != signature:
    st.session_state.result = None
    st.session_state.photo_map = {}
    st.session_state.pop("active_photos", None)
    st.session_state.inputs_at_run = signature

photos_to_check = st.session_state.get("active_photos", files[2] if files else [])
if st.session_state.pop("pending_retake", False):
    run = True

if run and files:
    st.session_state.run_number = st.session_state.get("run_number", 0) + 1
    st.session_state.result = None
    try:
        delivery = delivery_from_files(order_bytes, history_bytes, photos_to_check, complete, delivery_note=note_bytes)
        with st.spinner("Reading labels and matching order rows…"):
            st.session_state.result = asyncio.run(call_mcp(delivery))
    except InputError as error:
        delivery = None
        st.session_state.result = error.to_result()
    except Exception:
        delivery = None
        st.error("The local MCP server could not finish. Check setup in the README, then retry.")
    st.session_state.inputs_at_run = signature
    st.session_state.active_photos = photos_to_check
    st.session_state.photo_map = {
        photo.photo_id: raw for photo, (_, raw) in zip(delivery.photos, photos_to_check)
    } if delivery else {}

result = st.session_state.result
if result is None or st.session_state.inputs_at_run != signature:
    st.stop()

st.subheader(f"Receiving report {result.po_id}")
if result.status == "verified":
    st.success("Labels reconciled. Confirm the delivery before signing.")
elif result.status == "input_error":
    st.error("Correct the input and rerun the check.")
else:
    st.warning("Manual review required before sign-off.")

if mode == "Upload a delivery" and result.status == "review":
    retry_refs = {
        source.ref for finding in result.findings
        if finding.code in {"missing_or_ambiguous_label", "low_confidence", "invalid_photo", "ocr_failed"}
        for source in finding.evidence if source.kind == "photo"
    }
    active = st.session_state.get("active_photos", photos_to_check)
    candidates = {ref: i for i, ref in enumerate(st.session_state.photo_map) if ref in retry_refs}
    if candidates:
        with st.expander("Replace an unreadable photo and recheck"):
            target = st.selectbox("Original photo to replace", list(candidates))
            retry_key = hashlib.sha256(repr((signature, target, st.session_state.get("run_number", 0))).encode()).hexdigest()
            replacement = st.file_uploader("New close-up of the same package", type=["jpg", "jpeg", "png"], key=retry_key)
            if st.button("Recheck with replacement", disabled=replacement is None):
                photos_to_check = list(active)
                idx = candidates[target]
                photos_to_check[idx] = (replacement.name, replacement.getvalue())
                st.session_state.active_photos = photos_to_check
                st.session_state.pending_retake = True
                st.rerun()

if result.balances:
    totals = st.columns(4)
    totals[0].metric("Ordered", sum(row.ordered for row in result.balances))
    totals[1].metric("Previously accepted", sum(row.previously_accepted for row in result.balances))
    totals[2].metric("Verified today", sum(row.verified_today for row in result.balances))
    outstanding = sum(row.outstanding for row in result.balances)
    totals[3].metric("Order balance, provisional" if any(row.provisional for row in result.balances) else "Outstanding on order", outstanding)
    st.table([{
        "Order line": line.line_id, "SKU": line.sku, "Ordered": line.ordered,
        **({"Expected today": line.expected_today} if any(b.expected_today is not None for b in result.balances) else {}),
        "Prior": line.previously_accepted, "Verified": line.verified_today,
        "Outstanding": line.outstanding, "Excess": line.excess,
        "Balance": "Provisional" if line.provisional else "Reconciled",
    } for line in result.balances])

st.subheader("Evidence and review")
if result.balances:
    with st.expander("Order and prior receipt evidence"):
        for line in result.balances:
            st.text(f"{line.line_id} / {line.sku}")
            for source in line.evidence:
                if source.kind in {"order", "receipts", "coverage", "delivery_note"}:
                    reference = f"{source.ref} · row {source.row}" if source.row else source.ref
                    st.text(f"{reference} — {source.detail}")

for index, finding in sorted(enumerate(result.findings), key=lambda pair: not pair[1].review):
    heading = "Review" if finding.review else "Verified"
    summary = finding.package_id or finding.sku or finding.code.replace("_", " ").capitalize()
    with st.expander(f"{heading} · {summary} · {finding.confidence:g}/100"):
        st.write(finding.message)
        for source in finding.evidence:
            reference = f"{source.ref} · row {source.row}" if source.row else source.ref
            st.text(reference)
            st.text(source.detail)
            raw = st.session_state.photo_map.get(source.ref) if source.kind == "photo" else None
            if raw:
                try:
                    picture = orient_image(raw)
                except (OSError, ValueError, Image.DecompressionBombError):
                    continue
                if source.box:
                    ImageDraw.Draw(picture).rectangle(source.box, outline="#407600", width=5)
                st.image(picture, width=420, caption=source.ref)

with st.expander("Structured MCP output"):
    st.json(json.loads(result.model_dump_json()))
printable, structured = st.columns(2)
printable.download_button(
    "Download printable report", receiving_report_html(result, demo=mode != "Upload a delivery"),
    "dockcheck-report.html", mime="text/html",
    help="Open the file in a browser to print it or save it as a PDF.", on_click="ignore",
)
structured.download_button(
    "Download JSON report", result.model_dump_json(indent=2), "dockcheck-report.json",
    mime="application/json", on_click="ignore",
)

if result.status == "verified":
    with st.expander("Prepare receipt history for the next delivery"):
        count = sum(balance.verified_today for balance in result.balances)
        demo = mode != "Upload a delivery"
        if demo:
            st.caption("This example exports fictional package IDs.")
        st.write("This CSV combines the earlier receipts with the packages you accept today. Upload it as prior receipts for the next delivery on this PO.")
        try:
            next_history = accepted_receipts_csv(result, history_bytes)
        except ValueError as error:
            st.warning(str(error))
        else:
            acceptance_id = hashlib.sha256(result.model_dump_json().encode() + next_history).hexdigest()
            accepted = st.checkbox(
                f"I accept all {count} verified packages on this report.",
                key=f"accept-{mode}-{st.session_state.run_number}-{acceptance_id}",
            )
            if accepted:
                st.download_button(
                    "Download updated receipt history", next_history,
                    "demo-prior_receipts.csv" if demo else "prior_receipts.csv",
                    mime="text/csv", on_click="ignore",
                )
