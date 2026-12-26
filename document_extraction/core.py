"""Document extraction validation: fictional, offline simulation.

By Aventure Cloud.

Simulates the validation layer that sits *after* a document-extraction model
(OCR / vision LLM) and before anything is posted to a finance system. No real
document, model, or company is involved. Money is integer cents so arithmetic
is exact; the central invariant is ``subtotal_cents + tax_cents == total_cents``.
"""
from __future__ import annotations

from dataclasses import dataclass, field

REQUIRED_FIELDS = ("vendor", "invoice_id", "currency",
                   "subtotal_cents", "tax_cents", "total_cents")
ALLOWED_CURRENCIES = frozenset({"USD", "EUR", "GBP", "INR"})
MONEY_FIELDS = ("subtotal_cents", "tax_cents", "total_cents")


@dataclass(frozen=True)
class ExtractedField:
    """One extracted value with the model's confidence and its evidence."""

    value: object
    confidence: float
    evidence: str = ""  # quoted snippet from the (fictional) source page


@dataclass
class ValidationResult:
    status: str  # "accepted" | "needs_review" | "rejected"
    issues: list = field(default_factory=list)          # hard failures
    review_reasons: list = field(default_factory=list)  # human must look

    @property
    def accepted(self) -> bool:
        return self.status == "accepted"


def _evidence_mentions(fld: ExtractedField) -> bool:
    """Evidence should actually contain the value it claims to support."""
    if isinstance(fld.value, int):
        dollars = f"{fld.value / 100:.2f}"
        return dollars in fld.evidence or str(fld.value) in fld.evidence
    return str(fld.value).lower() in fld.evidence.lower()


def validate_extraction(fields: dict, *, confidence_threshold: float = 0.85,
                        tolerance_cents: int = 1) -> ValidationResult:
    """Validate one extraction against the schema. Fail-closed.

    Hard failures (missing/invalid mandatory data) reject. Anything doubtful
    but possibly correct (low confidence, missing/weak evidence, arithmetic
    mismatch) goes to a human instead of being silently accepted.
    """
    issues, review = [], []
    if not isinstance(fields, dict) or not fields:
        return ValidationResult("rejected", ["extraction is empty or absent"])

    for name in REQUIRED_FIELDS:
        if name not in fields or fields[name] is None:
            issues.append(f"missing mandatory field: {name}")

    for name, fld in fields.items():
        if not isinstance(fld, ExtractedField):
            issues.append(f"field {name} is not an ExtractedField")
            continue
        if not (0.0 <= fld.confidence <= 1.0):
            issues.append(f"field {name} confidence out of range: {fld.confidence}")
        elif fld.confidence < confidence_threshold:
            review.append(f"field {name} confidence {fld.confidence:.2f} "
                          f"below {confidence_threshold:.2f}")
        if not fld.evidence.strip():
            review.append(f"field {name} has no evidence snippet")
        elif not _evidence_mentions(fld):
            review.append(f"field {name} evidence does not mention its value")

    currency = fields.get("currency")
    if isinstance(currency, ExtractedField):
        code = str(currency.value).strip().upper()
        if code not in ALLOWED_CURRENCIES:
            issues.append(f"currency is mandatory and must be one of "
                          f"{sorted(ALLOWED_CURRENCIES)}; got {currency.value!r}")

    amounts = {}
    for name in MONEY_FIELDS:
        fld = fields.get(name)
        if isinstance(fld, ExtractedField):
            if isinstance(fld.value, bool) or not isinstance(fld.value, int):
                issues.append(f"field {name} must be integer cents")
            elif fld.value < 0:
                issues.append(f"field {name} is negative")
            else:
                amounts[name] = fld.value
    if len(amounts) == 3:
        diff = amounts["subtotal_cents"] + amounts["tax_cents"] - amounts["total_cents"]
        if abs(diff) > tolerance_cents:
            review.append(f"subtotal + tax != total (off by {diff} cents)")

    if issues:
        return ValidationResult("rejected", issues, review)
    if review:
        return ValidationResult("needs_review", [], review)
    return ValidationResult("accepted")


class ReviewQueue:
    """Human review for doubtful extractions. Reviewer != extractor."""

    def __init__(self) -> None:
        self._pending: dict = {}
        self._decided: dict = {}

    def enqueue(self, doc_id: str, fields: dict, result: ValidationResult,
                extractor: str) -> None:
        if result.status != "needs_review":
            raise ValueError(f"only needs_review documents enter review, got {result.status}")
        if doc_id in self._pending or doc_id in self._decided:
            raise ValueError(f"duplicate document id: {doc_id}")
        self._pending[doc_id] = {"fields": fields, "extractor": extractor,
                                 "reasons": list(result.review_reasons)}

    def decide(self, doc_id: str, reviewer: str, approve: bool) -> str:
        if doc_id not in self._pending:
            raise KeyError(f"document not pending review: {doc_id}")
        if not reviewer or reviewer == self._pending[doc_id]["extractor"]:
            raise PermissionError("reviewer must be named and differ from extractor")
        decision = "approved" if approve else "rejected_by_reviewer"
        self._decided[doc_id] = decision
        del self._pending[doc_id]
        return decision

    @property
    def pending_count(self) -> int:
        return len(self._pending)


def field_accuracy(predicted: dict, gold: dict) -> dict:
    """Per-field exact-match accuracy against a labelled gold extraction.

    Missing predicted fields count as wrong; extra predicted fields are
    reported separately so they cannot inflate the score.
    """
    if not gold:
        raise ValueError("gold extraction must not be empty")
    per_field = {}
    for name, gold_value in gold.items():
        pred = predicted.get(name)
        pred_value = pred.value if isinstance(pred, ExtractedField) else pred
        if isinstance(gold_value, str) and isinstance(pred_value, str):
            per_field[name] = pred_value.strip().lower() == gold_value.strip().lower()
        else:
            per_field[name] = pred_value == gold_value
    correct = sum(per_field.values())
    return {"per_field": per_field, "correct": correct, "total": len(gold),
            "accuracy": correct / len(gold),
            "extra_fields": sorted(set(predicted) - set(gold))}


def evaluate_batch(extractions: list, golds: list, **kwargs) -> dict:
    """Batch metrics: routing rates plus mean field accuracy."""
    if len(extractions) != len(golds) or not extractions:
        raise ValueError("extractions and golds must be non-empty and aligned")
    statuses = [validate_extraction(e, **kwargs).status for e in extractions]
    accuracies = [field_accuracy(e, g)["accuracy"] for e, g in zip(extractions, golds)]
    n = len(extractions)
    return {"documents": n,
            "accepted_rate": statuses.count("accepted") / n,
            "review_rate": statuses.count("needs_review") / n,
            "rejected_rate": statuses.count("rejected") / n,
            "mean_field_accuracy": sum(accuracies) / n}


def _good_invoice() -> dict:
    return {
        "vendor": ExtractedField("Northwind Traders", 0.97, "From: Northwind Traders"),
        "invoice_id": ExtractedField("INV-1001", 0.99, "Invoice INV-1001"),
        "currency": ExtractedField("USD", 0.98, "Currency: USD"),
        "subtotal_cents": ExtractedField(10000, 0.96, "Subtotal 100.00"),
        "tax_cents": ExtractedField(825, 0.95, "Tax 8.25"),
        "total_cents": ExtractedField(10825, 0.97, "Total due 108.25"),
    }


def run_demo() -> dict:
    good = _good_invoice()
    bad_total = dict(good, total_cents=ExtractedField(11000, 0.97, "Total due 110.00"))
    no_currency = {k: v for k, v in good.items() if k != "currency"}
    low_conf = dict(good, tax_cents=ExtractedField(825, 0.60, "Tax 8.25"))
    gold = {k: v.value for k, v in good.items()}
    batch = evaluate_batch([good, bad_total, no_currency, low_conf], [gold] * 4)
    return {
        "scenario": "fictional invoice extraction validation",
        "good_invoice": validate_extraction(good).status,
        "arithmetic_mismatch": validate_extraction(bad_total).status,
        "missing_currency": validate_extraction(no_currency).status,
        "low_confidence_tax": validate_extraction(low_conf).status,
        "field_accuracy_good": field_accuracy(good, gold)["accuracy"],
        "batch": batch,
    }


def run_evaluation() -> list:
    good = _good_invoice()
    checks = [
        ("valid invoice accepted", validate_extraction(good).accepted),
        ("missing currency rejected",
         validate_extraction({k: v for k, v in good.items() if k != "currency"}).status == "rejected"),
        ("subtotal+tax!=total routed to human review",
         validate_extraction(dict(good, total_cents=ExtractedField(1, 0.99, "Total 0.01"))).status == "needs_review"),
        ("low confidence routed to human review",
         validate_extraction(dict(good, vendor=ExtractedField("Northwind Traders", 0.5, "Northwind Traders"))).status == "needs_review"),
        ("empty extraction rejected (absent path)",
         validate_extraction({}).status == "rejected"),
    ]
    return checks
