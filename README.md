# Document Extraction Validation Lab

By Aventure Cloud.

> **Fictional, offline simulation.** Every vendor, invoice, and amount here is
> invented. No OCR or vision model runs; the lab simulates the validation
> layer *after* extraction. It is **not production software** and nothing is
> deployed.

## Recruiter summary

An extraction model can read an invoice and still be wrong. This lab is the
gate between "the model said so" and "finance posts it": schema checks,
mandatory currency, exact money arithmetic (`subtotal + tax = total`, integer
cents), per-field confidence, and evidence snippets that must actually
mention the value. Doubtful documents go to a human reviewer who cannot be
the extractor; broken documents are rejected, never silently accepted.

Proof from a real local run: **20 tests pass**, the demo exits 0, and the
evaluation gate prints `EVALUATION GATE: PASS`. Demo batch of 4 fictional
invoices routes 25% accepted / 50% human review / 25% rejected with mean
field accuracy 0.917 against gold labels. These are regression checks on
synthetic scenarios, not accuracy claims about any real model.

## Architecture

```
extracted fields {value, confidence, evidence}
        |
        v
validate_extraction() ── hard failure ──> rejected
  - mandatory schema (vendor, invoice_id, currency, amounts)
  - currency mandatory + allow-listed (USD/EUR/GBP/INR)
  - amounts are non-negative integer cents
  - confidence inside [0, 1]
        |
        ├── doubtful ──> needs_review ──> ReviewQueue (reviewer != extractor)
        |     - confidence < 0.85
        |     - evidence missing, or evidence does not mention the value
        |     - subtotal + tax != total (beyond 1-cent rounding tolerance)
        |
        └── clean ──> accepted

field_accuracy() / evaluate_batch()  <- gold-labelled evaluation, offline
```

## Evaluation

- **Field accuracy** is exact-match per field against gold labels; a missing
  predicted field counts as wrong and extra fields are reported separately
  so they cannot inflate the score.
- **Routing rates** (accepted / review / rejected) are reported alongside
  accuracy, because a system that sends everything to humans is "accurate"
  and useless, and one that accepts everything is the opposite failure.
- `scripts/evaluation_gate.py` re-checks the five core gates and fails
  closed (non-zero exit) if any regress.

## Failure modes handled

- Arithmetic mismatch (model misreads a digit) → human review, with the
  cent difference named.
- Missing or non-allow-listed currency → rejected; currency is mandatory
  because an amount without a currency is not a payable fact.
- Low confidence, missing evidence, or evidence that does not contain the
  claimed value (hallucinated justification) → human review.
- Confidence outside [0, 1], negative amounts, float cents → rejected.
- Self-approval in review, double decisions, and queueing an
  accepted/rejected document → denied.

## How to run

Offline, Python standard library only, no network, no deployment:

```bash
python3 -m pytest -q                 # 20 tests
python3 scripts/demo.py              # fictional invoice routing scenario
python3 scripts/evaluation_gate.py   # prints EVALUATION GATE: PASS
```

Requires Python 3.11+ and pytest for the tests. The lab code itself has
zero third-party dependencies.

## Honest limits

- Simulation only: no document parsing, OCR, or model inference; confidence
  and evidence are supplied by the caller, not produced.
- Evidence checking is a substring test, not semantic verification; a real
  system needs page-region grounding and source-document retention.
- In-memory review queue: no persistence, identity provider, or audit log.
- A green suite proves the simulated rules behave as written; it says
  nothing about extraction quality on real invoices.

## Built vs planned

| Item | Status |
| --- | --- |
| Schema + arithmetic + currency + confidence + evidence gates | Built |
| Human review queue with separation of duties | Built |
| Field-accuracy and batch routing evaluation | Built |
| 20 tests (allowed / reject / absent / bypass) | Built |
| Real OCR/vision model, persistence, finance-system posting | Planned, not built |
