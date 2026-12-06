"""Evaluate the bundled cases through a real MCP client and record measured timings."""
import argparse
import asyncio
import json
import platform
import statistics
import time
from pathlib import Path

from mcp import ClientSession
from mcp.client.stdio import stdio_client

from dockcheck.client import DATA, call_tool, case_files, delivery_from_files, server_parameters


async def evaluate(group: str):
    report = {"group": group, "cases": [], "clear_labels_correct": 0, "clear_labels_total": 0}
    async with stdio_client(server_parameters()) as (reader, writer):
        async with ClientSession(reader, writer) as session:
            await session.initialize()
            for path in sorted((DATA / group).iterdir()):
                expected = json.loads((path / "expected.json").read_text())
                delivery = delivery_from_files(*case_files(path), expected["all_photographed"])
                result = await call_tool(session, delivery)
                line = next((row for row in result.balances if row.sku == expected["sku"]), None)
                codes = {finding.code for finding in result.findings}
                count_ok = (
                    line is None if expected["status"] == "input_error" else
                    bool(line and (line.verified_today, line.outstanding, line.excess) ==
                         (expected["verify"], expected["outstanding"], expected["excess"]))
                )
                source_ok = all(finding.evidence for finding in result.findings)
                exact = 0
                sources = [source for finding in result.findings for source in finding.evidence
                           if source.kind == "photo" and source.box and finding.confidence >= 85]
                for filename, sku, serial in expected["clear_labels"]:
                    exact += any(source.ref.endswith(filename) and
                                 source.detail.upper().splitlines() == [f"SKU {sku}", f"PKG {serial}"]
                                 for source in sources)
                report["clear_labels_total"] += len(expected["clear_labels"])
                report["clear_labels_correct"] += exact
                report["cases"].append({
                    "case": path.name, "status": result.status, "expected_status": expected["status"],
                    "pass": count_ok and result.status == expected["status"] and source_ok and
                            set(expected["codes"]).issubset(codes),
                    "evidence": source_ok, "findings": sorted(codes),
                    "verified": line.verified_today if line else None,
                    "clear_labels_correct": exact, "clear_labels_total": len(expected["clear_labels"]),
                })
        report["passes"] = sum(row["pass"] for row in report["cases"])
        report["total"] = len(report["cases"])
        report["unresolved_referred"] = sum(row["status"] == "review" for row in report["cases"]
                                            if row["expected_status"] == "review")
        report["unresolved_total"] = sum(row["expected_status"] == "review" for row in report["cases"])
    return report


async def benchmark():
    async with stdio_client(server_parameters()) as (reader, writer):
        async with ClientSession(reader, writer) as session:
            await session.initialize()
            delivery = delivery_from_files(*case_files(DATA / "demo" / "split"), True)
            runs = []
            for _ in range(5):
                start = time.perf_counter()
                result = await call_tool(session, delivery)
                assert result.status == "verified" and result.balances[0].outstanding == 1
                runs.append(round(time.perf_counter() - start, 3))
    return {
        "platform": platform.platform(), "python": platform.python_version(),
        "ocr_model": result.ocr_model, "threshold": result.confidence_threshold,
        "runs_seconds": runs, "median_seconds": statistics.median(runs),
        "range_seconds": [min(runs), max(runs)], "api_cost_usd": 0,
    }


async def main(args):
    report = await evaluate(args.group)
    if args.benchmark:
        report["benchmark"] = await benchmark()
    output = json.dumps(report, indent=2) + "\n"
    if args.output:
        args.output.write_text(output)
    print(output, end="")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("group", choices=("dev", "holdout", "confirmation"))
    parser.add_argument("--benchmark", action="store_true")
    parser.add_argument("--output", type=Path)
    asyncio.run(main(parser.parse_args()))
