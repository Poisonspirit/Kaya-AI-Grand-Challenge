# Kaya-AI-Grand-Challenge
# DockCheck

DockCheck helps a construction-site receiver check a split delivery before sign-off. It matches distinct package IDs from label images to a purchase order, excludes units that already appear in the receipt history, and shows the evidence behind each decision.

**Kaya AI Grand Challenge, Round 1**  
**Track 02 · Contextual Intelligence · Students division**  
**Challenge:** Delivery reconciliation before sign-off  
**Team:** Gharshith, Mokshith, and Karthik (IIT Hyderabad), and Bhargavi

## Run locally

Requirements are Python 3.12 and Node.js 20 or newer. The dependency installation needs internet. Reconciliation runs locally afterward and needs no API key.

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
npm ci --ignore-scripts
python -m dockcheck.client
python -m streamlit run app.py
```

On Windows use `py -3.12 -m venv .venv` and `.venv\Scripts\activate`, or use the virtual environment's Python directly. The submitted build was verified on macOS. Open the Streamlit local URL, select **Split delivery**, and click **Check delivery**. Try **Unreadable label** to see manual review.

The independent CLI discovers the MCP tool, verifies that it declares structured output, and prints the structured response. To use the unreadable example, run `python -m dockcheck.client --case data/demo/manual`.

After a check, use **Download printable report** for shift handoff or supervisor review. Open the HTML file in a browser to print it or save it as a PDF. It includes the order balance, items to resolve before sign-off, verified package IDs, and references to the original files and rows. The JSON export is available for integrations.

## Input format

Submit one PO per check. Use the following CSV headers.

| File | Required columns |
|---|---|
| Purchase order | `po_id,line_id,sku,ordered_packages` |
| Accepted receipts | `po_id,sku,package_id` |

Use **Upload a delivery** to download the CSV templates and see photo instructions. If no packages have previously been accepted on the PO, confirm that in the form to proceed without a prior receipts file. The CLI uses a header-only receipts CSV for an empty history. Every receipt row represents one previously accepted package.

Use unique line IDs and SKUs within the order, and unique package IDs across the PO's receipt ledger. Package labels use two printed lines, for example `SKU MT-300` and `PKG CT210-06`. Use uppercase letters, digits, and optional hyphens in the IDs. Take one close-up per clearly visible label. Retakes are fine. Upload up to 30 JPEG/PNG files, with an 8 MB per-file limit and a 36 MB batch limit. Photograph labels and packages only. Printable reports from the bundled examples are marked as demo data.

The app asks if all arriving packages were photographed. If coverage is incomplete or a label needs review, the verified quantity is a minimum and the outstanding order balance is provisional. Outstanding means the quantity still open on the purchase order. The tool measures visible labeled packages. The receiver confirms package contents and makes the sign-off decision.

## Receiving across multiple shipments

An optional delivery-note CSV adds the supplier’s expected count for this shipment. Use the header `po_id,sku,expected_today` and one row per listed SKU. Each difference cites the source row and goes to review. A SKU absent from the note has no expected quantity for this shipment. The order balance still covers the entire PO. For the CLI, put `delivery_note.csv` beside the order and receipts. MCP clients can send the optional `delivery_note` array with source row numbers.

For an unreadable uploaded label, select its filename, upload a new close-up of the same package, and choose **Recheck with replacement**. The app reruns the entire reconciliation and cites the replacement filename. Other photos, receipts, the note, and the coverage declaration carry over for that check.

After a verified check, the receiver can explicitly accept the packages and download an updated receipts CSV. Use it as prior history on the next delivery against the same PO. Repeated package IDs count once. A report with unresolved findings must be reviewed before the ledger can be exported.

## MCP contract

Start the server with `python -m dockcheck.server`. It runs over local standard input/output and exposes one read-only tool, `reconcile_delivery`. Example host configuration, with absolute paths to the checkout and virtual environment:

```json
{
  "mcpServers": {
    "dockcheck": {
      "command": "/absolute/path/to/dockcheck/.venv/bin/python",
      "args": ["-m", "dockcheck.server"],
      "env": {
        "PYTHONPATH": "/absolute/path/to/dockcheck",
        "PATH": "/absolute/path/to/node/bin:/usr/bin:/bin"
      }
    }
  }
}
```

The tool accepts a `delivery` object containing `order`, `receipts`, `photos`, and the Boolean `all_photographed`. Each order or receipt row includes its source `row` number. Each photo object has a unique `photo_id` and raw `image_base64`. Discover the full input/output schemas with MCP `tools/list`.

The response directly includes `status`, `po_id`, `balances`, `findings`, `ocr_model`, and `confidence_threshold`. A finding includes its review flag, a score from 0 to 100, and an evidence list tied to CSV row numbers, photo IDs, image regions, or the receiver's coverage declaration. Photo regions use four coordinates in the app's 1,440-pixel-bounded, EXIF-corrected image space. A score describes OCR confidence or the certainty of a deterministic check. A provisional balance uses score 0. The scores are not probabilities.

## How it works

1. Validate the PO and receipt rows and decode the submitted label images.
2. Run Tesseract.js 6.0.1 with the English 4.0.0 best-int LSTM model. A borderline read gets a second thresholded image pass. The retry can raise confidence only when both identifiers agree.
3. Match exact SKUs and count each distinct package ID once. Exclude packages already accepted, flag conflicts, and compute outstanding and excess relative to the PO.
4. Return a structured receiving report and display CSV rows and label highlights through the same MCP interface.

The OCR runs locally in WebAssembly and all count arithmetic is deterministic. Per-run API charges are **$0**. On an Apple M4 with 24 GB memory, five MCP calls for the six-package split delivery, including one duplicate image, took **0.556–0.573 seconds** each, with a **0.565 second median**. Timing includes OCR worker startup and the MCP tool call.

## Evaluation

```sh
python -m pytest -q
python -m scripts.evaluate confirmation --benchmark
```

The packaged version passed **20 automated tests**, including two complete MCP round trips and the upload workflow. On a synthetic confirmation set it passed **20/20 cases**, read **20/20 designated clear labels** exactly, and routed **14/14 expected review cases** to manual review. See [the evaluation record](evaluation/final.json) and [data provenance](data/README.md). Field accuracy has yet to be measured with real phone images.

## Sources

- [Kaya AI Grand Challenge brief and criteria](https://kaya-ai-grand-challenge.devpost.com/)
- [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk/tree/v1.x)
- [Tesseract.js](https://github.com/naptha/tesseract.js) and [Tesseract label evidence format](https://github.com/tesseract-ocr/tessdoc/blob/main/Command-Line-Usage.md#tsv-output)
