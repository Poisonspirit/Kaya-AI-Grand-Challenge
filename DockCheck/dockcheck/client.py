import argparse
import asyncio
import base64
import csv
import io
import sys
from pathlib import Path
from typing import TypeVar

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from pydantic import ValidationError

from .models import Delivery, Evidence, Finding, NoteRow, OrderRow, Photo, ReceiptRow, Record, Result
from .ocr import MODEL, THRESHOLD

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
T = TypeVar("T", bound=Record)
ORDER_TEMPLATE = b"po_id,line_id,sku,ordered_packages\r\nPO-EXAMPLE,L01,MT-300,12\r\n"
EMPTY_RECEIPTS_CSV = b"po_id,sku,package_id\r\n"


class InputError(ValueError):
    def __init__(self, source: str, row: int | None, message: str):
        super().__init__(message)
        self.source = source
        self.row = row

    def to_result(self) -> Result:
        return Result(
            status="input_error", po_id="", balances=[], ocr_model=MODEL,
            confidence_threshold=THRESHOLD, findings=[Finding(
                code="invalid_csv", message=str(self), confidence=100, review=True,
                evidence=[Evidence(kind="input", ref=self.source, row=self.row, detail=str(self))],
            )],
        )


def parse_csv(raw: bytes, model: type[T], source: str) -> list[T]:
    row_number = 1
    try:
        if len(raw) > 1000000:
            raise ValueError("CSV exceeds 1 MB.")
        reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
        expected = set(model.model_fields) - {"row"}
        if not reader.fieldnames or set(reader.fieldnames) != expected or len(reader.fieldnames) != len(expected):
            raise ValueError(f"CSV needs these column names: {', '.join(sorted(expected))}.")
        records = []
        for row in reader:
            row_number = reader.line_num
            if row_number > 2001:
                raise ValueError("Use at most 2,000 CSV data rows.")
            if None in row or any(value is None for value in row.values()):
                raise ValueError("This row has an incorrect number of cells.")
            record = {key: value.strip() for key, value in row.items()}
            if model in (OrderRow, NoteRow):
                quantity = "ordered_packages" if model is OrderRow else "expected_today"
                if not record[quantity].isascii() or not record[quantity].isdigit():
                    raise ValueError("Package quantities must be whole numbers.")
                record[quantity] = int(record[quantity])
            records.append(model.model_validate(dict(record, row=row_number)))
        if model is OrderRow and (not records or len(records) > 250):
            raise ValueError("The purchase order must have 1–250 lines.")
        return records
    except ValidationError as error:
        entry = error.errors()[0]
        raise InputError(source, row_number, f'{entry["loc"][0]}: {entry["msg"]}') from error
    except (ValueError, csv.Error) as error:
        raise InputError(source, row_number, str(error)) from error


def delivery_from_files(order, receipts, photos, complete, *, delivery_note=None):
    if len(photos) > 30 or any(len(raw) > 8000000 for _, raw in photos):
        raise InputError("photos", None, "Use up to 30 files with at most 8 MB per photo.")
    if sum(len(raw) for _, raw in photos) > 36000000:
        raise InputError("photos", None, "Use at most 36 MB of photos per check.")
    note = [] if delivery_note is None else parse_csv(delivery_note, NoteRow, "delivery_note.csv")
    if delivery_note is not None and not 1 <= len(note) <= 250:
        raise InputError("delivery_note.csv", 1, "Include 1–250 delivery note rows.")
    return Delivery(
        delivery_note=note,
        order=parse_csv(order, OrderRow, "purchase_order.csv"),
        receipts=parse_csv(receipts, ReceiptRow, "prior_receipts.csv"),
        photos=[
            Photo(photo_id=f"{index:02d} · {name[:57]}", image_base64=base64.b64encode(raw).decode())
            for index, (name, raw) in enumerate(photos, start=1)
        ],
        all_photographed=complete,
    )


def case_files(case: Path):
    photos = sorted((case / "photos").iterdir())
    return (
        (case / "purchase_order.csv").read_bytes(), (case / "prior_receipts.csv").read_bytes(),
        [(photo.name, photo.read_bytes()) for photo in photos],
    )


def server_parameters() -> StdioServerParameters:
    return StdioServerParameters(
        command=sys.executable, args=["-m", "dockcheck.server"], cwd=ROOT,
    )


async def call_tool(session: ClientSession, delivery: Delivery) -> Result:
    response = await session.call_tool(
        "reconcile_delivery", {"delivery": delivery.model_dump(mode="json")},
    )
    if response.isError or response.structuredContent is None:
        raise RuntimeError("MCP did not return a structured result.")
    return Result.model_validate(response.structuredContent)


async def call_mcp(delivery: Delivery) -> Result:
    async with stdio_client(server_parameters()) as (reader, writer):
        async with ClientSession(reader, writer) as session:
            await session.initialize()
            return await call_tool(session, delivery)


async def inspect_mcp(delivery: Delivery) -> Result:
    async with stdio_client(server_parameters()) as (reader, writer):
        async with ClientSession(reader, writer) as session:
            await session.initialize()
            tools = (await session.list_tools()).tools
            if not any(tool.name == "reconcile_delivery" and tool.outputSchema for tool in tools):
                raise RuntimeError("MCP tool or its structured output schema was not found.")
            return await call_tool(session, delivery)


def main():
    parser = argparse.ArgumentParser(description="Check a DockCheck case through local MCP.")
    parser.add_argument("--case", type=Path, default=DATA / "demo" / "split")
    parser.add_argument("--incomplete", action="store_true", help="Declare that some labels were not photographed.")
    args = parser.parse_args()
    try:
        note_file = args.case / "delivery_note.csv"
        delivery = delivery_from_files(*case_files(args.case), not args.incomplete,
                                       delivery_note=note_file.read_bytes() if note_file.is_file() else None)
        result = asyncio.run(inspect_mcp(delivery))
    except InputError as error:
        result = error.to_result()
    print(result.model_dump_json(indent=2))
    if result.status == "input_error":
        sys.exit(2)


if __name__ == "__main__":
    main()
