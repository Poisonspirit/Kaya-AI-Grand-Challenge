"""Generate labeled package illustrations and independent ground-truth assertions."""
import argparse
import csv
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[1] / "data"
ORDER_FIELDS = ("po_id", "line_id", "sku", "ordered_packages")
RECEIPT_FIELDS = ("po_id", "sku", "package_id")


def write_csv(path, fields, rows):
    with path.open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(fields)
        writer.writerows(rows)


def label_image(path, sku, serial, variant, font_path):
    image = Image.new("RGB", (840, 455), "#b99871")
    drawing = ImageDraw.Draw(image)
    for line in range(0, 455, 5):
        tone = 148 + (line * 19 % 20)
        drawing.line((0, line, 840, line), fill=(tone + 21, tone, tone - 32), width=2)
    drawing.rounded_rectangle((66, 61, 778, 390), radius=12, fill="#746049")
    drawing.rounded_rectangle((60, 53, 778, 382), radius=10, fill="#f8f6eb")
    font = ImageFont.truetype(font_path, 63)
    drawing.text((98, 104), f"SKU {sku}", font=font, fill="#181d20")
    drawing.text((98, 226), f"PKG {serial}", font=font, fill="#181d20")
    if variant == "blurred":
        image = image.filter(ImageFilter.GaussianBlur(30))
    if variant == "tilted":
        image = image.rotate(2.0, resample=Image.Resampling.BICUBIC, fillcolor="#ad906b")
    if variant == "dim":
        shade = Image.new("RGB", image.size, "#4e4440")
        image = Image.blend(image, shade, 0.27)
    image.save(path, quality=87, optimize=True)


def build_case(group, name, kind, index, font_path):
    case = ROOT / group / name
    photos = case / "photos"
    photos.mkdir(parents=True, exist_ok=True)
    sku = f"MT-{300 + index}"
    other = f"RX-{600 + index}"
    po = f"PO-{520 + index}"
    prefix = f"CT{210 + index}"
    prior = 5 if kind in {"split", "manual"} and group == "demo" else 1 if kind in {"split", "prior", "manual"} else 0
    ordered = 12 if group == "demo" else 3 if kind in {"split", "manual"} else 1
    receipt_rows = [(po, sku, f"{prefix}-{entry:02d}") for entry in range(1, prior + 1)]
    if kind == "invalid":
        receipt_rows = [("WRONG", sku, f"{prefix}-01")]
    order_rows = [(po, "L01", sku, ordered)]
    if kind == "conflict":
        order_rows.append((po, "L02", other, 1))
    write_csv(case / "purchase_order.csv", ORDER_FIELDS, order_rows)
    write_csv(case / "prior_receipts.csv", RECEIPT_FIELDS, receipt_rows)
    total = 6 if group == "demo" else 2 if kind == "excess" else 1
    pending = [(sku, f"{prefix}-{prior + slot:02d}", ("clear", "tilted", "dim")[slot % 3])
               for slot in range(1, total + 1)]
    expected_verified = total
    status = "verified"
    codes = {"verified_package"}
    if kind == "split":
        pending.append((*pending[0][:2], "dim"))
    elif kind == "manual":
        pending[-1] = (*pending[-1][:2], "blurred")
        expected_verified -= 1
        status = "review"
        codes = {"missing_or_ambiguous_label"} | ({"verified_package"} if total > 1 else set())
    elif kind == "excess":
        status, codes = "review", codes | {"excess_quantity"}
    elif kind == "unexpected":
        pending[0] = (other, pending[0][1], "clear")
        expected_verified, status, codes = 0, "review", {"unexpected_sku"}
    elif kind == "prior":
        pending[0] = (sku, receipt_rows[0][2], "clear")
        expected_verified, status, codes = 0, "review", {"previously_received"}
    elif kind == "conflict":
        pending.append((other, pending[0][1], "clear"))
        expected_verified, status, codes = 0, "review", {"conflicting_package"}
    elif kind == "partial":
        status, codes = "review", codes | {"confirm_coverage"}
    elif kind == "invalid":
        expected_verified, status, codes = 0, "input_error", {"inconsistent_records"}
    elif kind == "corrupt":
        expected_verified, status, codes = 0, "review", {"invalid_photo"}
    expected_labels = []
    for number, (label_sku, serial, variant) in enumerate(pending, 1):
        file = f"label-{number:02d}.jpg"
        if kind == "corrupt":
            (photos / file).write_bytes(b"intentionally invalid JPEG fixture")
        else:
            label_image(photos / file, label_sku, serial, variant, font_path)
        if variant != "blurred" and kind not in {"corrupt", "invalid"}:
            expected_labels.append([file, label_sku, serial])
    (case / "expected.json").write_text(json.dumps({
        "status": status, "codes": sorted(codes), "sku": sku, "verify": expected_verified,
        "outstanding": max(ordered - prior - expected_verified, 0),
        "excess": max(prior + expected_verified - ordered, 0),
        "all_photographed": kind != "partial", "clear_labels": expected_labels,
    }, indent=2) + "\n")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--font", default="DejaVuSansMono-Bold.ttf")
    options = parser.parse_args()
    types = ("complete", "split", "manual", "excess", "unexpected", "prior", "conflict", "partial", "invalid", "corrupt")
    for group, count, offset in (("dev", 10, 10), ("holdout", 20, 40), ("confirmation", 20, 80)):
        for index in range(count):
            kind = types[index % len(types)]
            build_case(group, f"{index + 1:02d}-{kind}", kind, offset + index, options.font)
    build_case("demo", "split", "split", 0, options.font)
    build_case("demo", "manual", "manual", 1, options.font)


if __name__ == "__main__":
    main()
