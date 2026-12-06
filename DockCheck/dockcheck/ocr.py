import base64
import binascii
import csv
import io
import json
import re
import subprocess
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

from .models import Box, Photo

THRESHOLD = 85.0
MODEL = "Tesseract.js 6 / English 4.0.0 best_int"
LABEL_ID = re.compile(r"[A-Z0-9]+(?:-[A-Z0-9]+)*")
HELPER = Path(__file__).with_name("ocr.cjs")


@dataclass(frozen=True)
class Label:
    sku: str | None
    package_id: str | None
    confidence: float
    box: Box | None
    detail: str
    error: str | None = None


def orient_image(raw: bytes) -> Image.Image:
    with Image.open(io.BytesIO(raw)) as image:
        if image.format not in {"JPEG", "PNG"} or image.width * image.height > 24000000:
            raise ValueError("Use a JPEG or PNG under 24 megapixels.")
        oriented = ImageOps.exif_transpose(image).convert("RGB")
    oriented.thumbnail((1440, 1440))
    return oriented


def parse_label(tsv: str) -> Label:
    lines = defaultdict(list)
    fields = ("level", "page_num", "block_num", "par_num", "line_num", "word_num",
              "left", "top", "width", "height", "conf", "text")
    for token in csv.DictReader(io.StringIO(tsv), fieldnames=fields, delimiter="\t", quoting=csv.QUOTE_NONE):
        if token["level"] == "5" and token["text"].strip():
            key = tuple(token[key] for key in ("block_num", "par_num", "line_num"))
            lines[key].append(token)
    fields = defaultdict(list)
    mentions = defaultdict(int)
    for tokens in lines.values():
        text = " ".join(token["text"].strip() for token in tokens)
        prefix = re.match(r"^(SKU|PKG)\b", text.upper())
        if prefix:
            mentions[prefix[1]] += 1
        match = re.fullmatch(r"(SKU|PKG)\s*:?\s+([A-Z0-9-]+)", text.upper())
        if match and LABEL_ID.fullmatch(match[2]) and 2 <= len(match[2]) <= 40:
            fields[match[1]].append((match[2], tokens[-1]))
    selected = [entry[0] for name in ("SKU", "PKG") if mentions[name] == 1 and len(entry := fields[name]) == 1]
    tokens = [token for _, token in selected]
    box = None
    if tokens:
        left = min(int(token["left"]) for token in tokens)
        top = min(int(token["top"]) for token in tokens)
        right = max(int(token["left"]) + int(token["width"]) for token in tokens)
        bottom = max(int(token["top"]) + int(token["height"]) for token in tokens)
        box = (left, top, right, bottom)
    detail = "\n".join(" ".join(token["text"] for token in line) for line in lines.values())
    if len(selected) != 2:
        return Label(None, None, 0, box, detail[:500], "missing_or_ambiguous_label")
    confidence = max(0, min(float(token["conf"]) for token in tokens))
    return Label(selected[0][0], selected[1][0], round(confidence, 2), box, detail[:500])


def read_labels(photos: list[Photo]) -> dict[str, Label]:
    labels = {}
    processed = {}
    for photo in photos:
        try:
            raw = base64.b64decode(photo.image_base64, validate=True)
            image = ImageOps.autocontrast(ImageOps.grayscale(orient_image(raw)))
            processed[photo.photo_id] = image
        except (binascii.Error, UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
            labels[photo.photo_id] = Label(None, None, 0, None, "Invalid JPEG or PNG.", "invalid_photo")
    first = run_ocr(processed)
    labels.update(first)
    retries = {
        photo_id: processed[photo_id].point(lambda level: 255 if level >= 170 else 0)
        for photo_id, label in first.items()
        if label.sku and label.package_id and label.confidence < THRESHOLD
    }
    for photo_id, retry in run_ocr(retries).items():
        original = first[photo_id]
        if (retry.sku, retry.package_id) == (original.sku, original.package_id) and retry.confidence > original.confidence:
            labels[photo_id] = retry
    return labels


def run_ocr(images: dict[str, Image.Image]) -> dict[str, Label]:
    if not images:
        return {}
    payload = []
    for photo_id, image in images.items():
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        payload.append({"id": photo_id, "image": base64.b64encode(buffer.getvalue()).decode()})
    try:
        response = subprocess.run(
            ["node", str(HELPER)], input=json.dumps(payload), capture_output=True,
            text=True, check=True, timeout=35,
        )
        results = json.loads(response.stdout)
        return {
            photo_id: parse_label(results[photo_id]["tsv"]) if results[photo_id].get("tsv") else
            Label(None, None, 0, None, "OCR could not read this image.", "ocr_failed")
            for photo_id in images
        }
    except (OSError, subprocess.SubprocessError, ValueError, KeyError):
        return {
            photo_id: Label(None, None, 0, None, "Local OCR unavailable.", "ocr_unavailable")
            for photo_id in images
        }
