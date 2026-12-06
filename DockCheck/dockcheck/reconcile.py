from collections import Counter, defaultdict

from .models import Balance, Delivery, Evidence, Finding, Result
from .ocr import Label, MODEL, THRESHOLD, read_labels


REVIEW_GUIDANCE = {
    "missing_or_ambiguous_label": "Retake a close-up of one label or read its SKU and package ID manually.",
    "low_confidence": "Retake this label photo or verify both identifiers manually.",
    "invalid_photo": "Replace this file with a readable JPEG or PNG.",
    "ocr_failed": "Retake this photo or verify the printed identifiers manually.",
    "ocr_unavailable": "Check the local OCR installation or verify this label manually.",
}


def order_evidence(row):
    return Evidence(kind="order", ref="purchase_order.csv", row=row.row,
                    detail=f"{row.line_id} / {row.sku} ordered {row.ordered_packages}")


def receipt_evidence(row):
    return Evidence(kind="receipts", ref="prior_receipts.csv", row=row.row,
                    detail=f"{row.sku} / {row.package_id} previously accepted")


def check_inputs(delivery: Delivery) -> Finding | None:
    po_id = delivery.order[0].po_id
    seen_lines = set()
    seen_skus = set()
    seen_packages = set()
    checks = (
        (delivery.order, order_evidence, lambda row:
         row.po_id != po_id or row.line_id in seen_lines or row.sku in seen_skus),
        (delivery.receipts, receipt_evidence, lambda row:
         row.po_id != po_id or row.sku not in seen_skus or row.package_id in seen_packages),
    )
    for rows, source, invalid in checks:
        for row in rows:
            if invalid(row):
                return Finding(
                    code="inconsistent_records",
                    message="Check the PO, SKU, and identifiers on this row for a mismatch or duplicate.",
                    confidence=100, evidence=[source(row)], review=True,
                )
            if source is order_evidence:
                seen_lines.add(row.line_id)
                seen_skus.add(row.sku)
            else:
                seen_packages.add(row.package_id)
    note_skus = set()
    for row in delivery.delivery_note:
        if row.po_id != po_id or row.sku not in seen_skus or row.sku in note_skus:
            return Finding(code="invalid_delivery_note", message="Use the same PO and one note row per ordered SKU.",
                           confidence=100, review=True, evidence=[Evidence(kind="delivery_note", ref="delivery_note.csv",
                           row=row.row, detail=f"{row.po_id} / {row.sku}")])
        note_skus.add(row.sku)
    photo_ids = [photo.photo_id for photo in delivery.photos]
    if len(set(photo_ids)) != len(photo_ids):
        return Finding(
            code="duplicate_photo_id", message="Give each uploaded image a unique photo ID.",
            confidence=100, evidence=[Evidence(kind="input", ref="photos", detail="Repeated photo ID")],
            review=True,
        )
    if sum(len(photo.image_base64) for photo in delivery.photos) > 48000000:
        return Finding(
            code="batch_too_large", message="Resize the image files and retry.",
            confidence=100, evidence=[Evidence(kind="input", ref="photos", detail="Batch exceeds 36 MB")],
            review=True,
        )
    return None


def reconcile(delivery: Delivery) -> Result:
    po_id = delivery.order[0].po_id
    metadata = dict(po_id=po_id, ocr_model=MODEL, confidence_threshold=THRESHOLD)
    if error := check_inputs(delivery):
        return Result(status="input_error", balances=[], findings=[error], **metadata)

    order = {row.sku: row for row in delivery.order}
    receipts = {row.package_id: row for row in delivery.receipts}
    prior_counts = Counter(row.sku for row in delivery.receipts)
    counts = Counter()
    groups: dict[str, list[tuple[Label, Evidence]]] = defaultdict(list)
    by_sku = defaultdict(list)
    findings = []
    coverage = Evidence(
        kind="coverage", ref="all_photographed",
        detail=f"Receiver declared {'complete' if delivery.all_photographed else 'incomplete'} coverage. "
               f"{len(delivery.photos)} images provided.",
    )
    if not delivery.all_photographed or not delivery.photos:
        findings.append(Finding(
            code="confirm_coverage", message="Photograph or manually count every arriving package.",
            confidence=100, evidence=[coverage], review=True,
        ))

    for photo_id, label in read_labels(delivery.photos).items():
        source = Evidence(kind="photo", ref=photo_id, detail=label.detail or "No readable text", box=label.box)
        reason = label.error or ("low_confidence" if label.confidence < THRESHOLD else None)
        if reason:
            findings.append(Finding(
                code=reason, message=REVIEW_GUIDANCE[reason], confidence=label.confidence,
                evidence=[source], review=True,
            ))
        else:
            groups[label.package_id].append((label, source))

    for package_id, observations in groups.items():
        label, _ = max(observations, key=lambda pair: pair[0].confidence)
        sources = [source for _, source in observations]
        skus = {observation.sku for observation, _ in observations}
        confidence = min(observation.confidence for observation, _ in observations)
        sku = label.sku
        if len(skus) > 1:
            code, message = "conflicting_package", "Verify the different SKU readings for this package ID."
            sku = None
        elif package_id in receipts:
            receipt = receipts[package_id]
            sources.append(receipt_evidence(receipt))
            code, message = "previously_received", "This package ID already appears in the receiving record."
            if receipt.sku != sku:
                message = f"Verify this package ID. The photo shows SKU {sku}, but the accepted receipt lists {receipt.sku}."
        elif sku not in order:
            sources.extend(order_evidence(row) for row in delivery.order)
            code, message = "unexpected_sku", "Check this SKU against the correct order before accepting."
        else:
            sources.append(order_evidence(order[sku]))
            counts[sku] += 1
            code, message = "verified_package", "Counted one distinct package."
            if len(observations) > 1:
                message += " The repeat photo did not add to the count."
        finding = Finding(
            code=code, message=message, confidence=confidence, evidence=sources,
            review=code != "verified_package", sku=sku, package_id=package_id,
        )
        findings.append(finding)
        if code == "verified_package":
            by_sku[sku].append(finding)

    unresolved = [finding for finding in findings if finding.review]
    notes = {row.sku: row for row in delivery.delivery_note}
    balances = []
    for row in delivery.order:
        balance = row.ordered_packages - prior_counts[row.sku] - counts[row.sku]
        sources = [order_evidence(row), coverage]
        sources.extend(receipt_evidence(receipt) for receipt in delivery.receipts if receipt.sku == row.sku)
        for finding in by_sku[row.sku] + unresolved:
            sources.extend(source for source in finding.evidence if source.kind == "photo")
        confidence = min((finding.confidence for finding in by_sku[row.sku]), default=100)
        note = notes.get(row.sku)
        if note:
            sources.append(Evidence(kind="delivery_note", ref="delivery_note.csv", row=note.row,
                                    detail=f"{note.sku}: {note.expected_today} expected on this delivery."))
            if counts[row.sku] != note.expected_today:
                findings.append(Finding(
                    code="delivery_note_difference", sku=row.sku, review=True, confidence=0 if unresolved else confidence,
                    message=f"The delivery note lists {note.expected_today} for today. Verified {counts[row.sku]}. Check before accepting.",
                    evidence=list(sources),
                ))
        balances.append(Balance(
            expected_today=note.expected_today if note else None,
            line_id=row.line_id, sku=row.sku, ordered=row.ordered_packages,
            previously_accepted=prior_counts[row.sku], verified_today=counts[row.sku],
            outstanding=max(0, balance), excess=max(0, -balance), provisional=bool(unresolved),
            confidence=0 if unresolved else confidence, evidence=sources,
        ))
        if balance < 0:
            findings.append(Finding(
                code="excess_quantity", message="Verify the excess before accepting it against this order.",
                confidence=confidence, evidence=sources, review=True, sku=row.sku,
            ))
    return Result(
        status="review" if any(finding.review for finding in findings) else "verified",
        balances=balances, findings=findings, **metadata,
    )
