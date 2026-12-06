# DockCheck Devpost entry

**Challenge:** The Dawn of Superintelligence, Kaya AI Grand Challenge  
**Track:** 02, Contextual Intelligence  
**Division:** Students  
**Team:** Gharshith, Mokshith, and Karthik (IIT Hyderabad), and Bhargavi  
**Project name:** DockCheck  
**Problem:** Delivery reconciliation before sign-off

## Short description

Verify split construction deliveries against purchase orders and prior receipts, with photo evidence and a manual review queue.

## Project description

A receiver checking a partial delivery needs to know what was ordered, what was accepted previously, and which newly arrived packages can be verified today. DockCheck connects those three sources. The demo starts with an order for 12 packages and five previously accepted. The images verify six new packages, leaving one outstanding. A second photo of the same package leaves the count unchanged. An unreadable label triggers review and makes the order balance provisional.

Receivers can also compare the verified count with a delivery note for this specific shipment, replace a failed label photo, and print a report for handoff. After the receiver accepts a verified delivery, DockCheck can export a receipt history for the next shipment against the same order.

The MCP tool `reconcile_delivery` returns structured JSON with order balances, source rows, photo regions, OCR confidence, and clear reasons for human review. On a fresh synthetic set, the final version passed 20 of 20 cases and referred all 14 expected review cases. In the recorded benchmark, median local response time for the seven-image demo was 0.565 seconds on an Apple M4. There are no per-run API fees. The dataset uses fictional records and generated label images. Field performance remains to be measured.

## Built with

Python, Streamlit, the Model Context Protocol (MCP), and Tesseract.js 6.0.1 with the English 4.0.0 best-int LSTM OCR model. Reconciliation runs locally with $0 in per-run API fees.

## Submission materials

- Code repository URL pending. The source ZIP includes the README and setup instructions.
- Demo video runs 1 minute 38 seconds. The local file is `DockCheck-Demo.mp4`. A hosted video URL is needed if requested by the form.
- Pitch deck has nine slides. Use `DockCheck-Pitch-3D.pptx`.
- Gallery thumbnail is `DockCheck-Devpost-Thumbnail.jpg`.

The demo narration uses Kokoro. The illustrative stock photograph on the demo opening slide and the thumbnail is credited to [RDNE Stock project on Pexels](https://www.pexels.com/photo/deliveryman-scanning-the-barcode-7363196/).

The [official challenge page](https://kaya-ai-grand-challenge.devpost.com/) lists the Round 1 cutoff as **6 December 2026 at 11:45 p.m. IST**. It limits participation to people above the legal age of majority in their country of residence.
