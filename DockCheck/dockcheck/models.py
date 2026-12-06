from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Identifier = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]
LabelID = Annotated[str, Field(pattern=r"^[A-Z0-9]+(?:-[A-Z0-9]+)*$", min_length=2, max_length=40)]
Score = Annotated[float, Field(ge=0, le=100)]
Box = tuple[int, int, int, int]


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid")


class OrderRow(Record):
    po_id: Identifier
    line_id: Identifier
    sku: LabelID
    ordered_packages: int = Field(gt=0, le=100000, strict=True)
    row: int = Field(ge=2)


class NoteRow(Record):
    po_id: Identifier
    sku: LabelID
    expected_today: int = Field(ge=0, le=100000, strict=True)
    row: int = Field(ge=2)


class ReceiptRow(Record):
    po_id: Identifier
    sku: LabelID
    package_id: LabelID
    row: int = Field(ge=2)


class Photo(Record):
    photo_id: Identifier
    image_base64: str = Field(max_length=11000000)


class Delivery(Record):
    delivery_note: list[NoteRow] = Field(default_factory=list, max_length=250)
    order: list[OrderRow] = Field(min_length=1, max_length=250)
    receipts: list[ReceiptRow] = Field(max_length=2000)
    photos: list[Photo] = Field(max_length=30)
    all_photographed: bool = Field(strict=True)


class Evidence(Record):
    kind: Literal["order", "receipts", "photo", "coverage", "input", "delivery_note"]
    ref: str
    detail: str
    row: int | None = None
    box: Box | None = None


class Finding(Record):
    code: str
    message: str
    confidence: Score
    evidence: list[Evidence] = Field(min_length=1)
    review: bool = False
    sku: str | None = None
    package_id: str | None = None


class Balance(Record):
    line_id: str
    sku: str
    ordered: int
    expected_today: int | None = None
    previously_accepted: int
    verified_today: int
    outstanding: int
    excess: int
    provisional: bool
    confidence: Score
    evidence: list[Evidence] = Field(min_length=1)


class Result(Record):
    status: Literal["verified", "review", "input_error"]
    po_id: str
    balances: list[Balance]
    findings: list[Finding]
    ocr_model: str
    confidence_threshold: Score
