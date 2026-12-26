"""Tests: allowed / reject / absent / bypass for every gate. By Aventure Cloud."""
import pytest

from document_extraction.core import (
    ExtractedField, ReviewQueue, evaluate_batch, field_accuracy,
    run_demo, run_evaluation, validate_extraction, _good_invoice,
)


def test_valid_invoice_accepted():
    assert validate_extraction(_good_invoice()).accepted


def test_subtotal_plus_tax_equals_total_invariant():
    bad = dict(_good_invoice(), total_cents=ExtractedField(10826 + 500, 0.99, "Total 113.26"))
    result = validate_extraction(bad)
    assert result.status == "needs_review"
    assert any("subtotal + tax" in r for r in result.review_reasons)


def test_one_cent_rounding_within_tolerance_accepted():
    ok = dict(_good_invoice(), total_cents=ExtractedField(10826, 0.99, "Total 108.26"))
    assert validate_extraction(ok).accepted


def test_missing_currency_rejected_currency_is_mandatory():
    fields = {k: v for k, v in _good_invoice().items() if k != "currency"}
    assert validate_extraction(fields).status == "rejected"


def test_unknown_currency_rejected():
    bad = dict(_good_invoice(), currency=ExtractedField("BTC", 0.99, "Currency BTC"))
    assert validate_extraction(bad).status == "rejected"


def test_lowercase_currency_normalised():
    ok = dict(_good_invoice(), currency=ExtractedField("usd", 0.99, "Currency usd"))
    assert validate_extraction(ok).accepted


def test_missing_mandatory_field_rejected():
    fields = {k: v for k, v in _good_invoice().items() if k != "vendor"}
    assert validate_extraction(fields).status == "rejected"


def test_empty_extraction_rejected_absent_path():
    assert validate_extraction({}).status == "rejected"
    assert validate_extraction(None).status == "rejected"


def test_low_confidence_goes_to_human_review_not_accepted():
    low = dict(_good_invoice(), tax_cents=ExtractedField(825, 0.60, "Tax 8.25"))
    assert validate_extraction(low).status == "needs_review"


def test_confidence_at_threshold_accepted():
    edge = dict(_good_invoice(), tax_cents=ExtractedField(825, 0.85, "Tax 8.25"))
    assert validate_extraction(edge).accepted


def test_confidence_out_of_range_rejected_bypass():
    bad = dict(_good_invoice(), tax_cents=ExtractedField(825, 1.50, "Tax 8.25"))
    assert validate_extraction(bad).status == "rejected"


def test_missing_evidence_goes_to_review():
    no_ev = dict(_good_invoice(), vendor=ExtractedField("Northwind Traders", 0.99, ""))
    assert validate_extraction(no_ev).status == "needs_review"


def test_evidence_not_mentioning_value_goes_to_review():
    fake = dict(_good_invoice(), total_cents=ExtractedField(10825, 0.99, "see page two"))
    assert validate_extraction(fake).status == "needs_review"


def test_negative_amount_rejected():
    bad = dict(_good_invoice(), tax_cents=ExtractedField(-825, 0.99, "Tax -8.25"))
    assert validate_extraction(bad).status == "rejected"


def test_float_cents_rejected_amounts_are_integer_cents():
    bad = dict(_good_invoice(), tax_cents=ExtractedField(8.25, 0.99, "Tax 8.25"))
    assert validate_extraction(bad).status == "rejected"


def test_review_queue_approve_by_other_person():
    fields = dict(_good_invoice(), tax_cents=ExtractedField(825, 0.60, "Tax 8.25"))
    queue = ReviewQueue()
    queue.enqueue("doc-1", fields, validate_extraction(fields), extractor="model-v1")
    assert queue.decide("doc-1", reviewer="priya", approve=True) == "approved"
    assert queue.pending_count == 0


def test_review_self_approval_denied_and_double_decision_denied():
    fields = dict(_good_invoice(), tax_cents=ExtractedField(825, 0.60, "Tax 8.25"))
    queue = ReviewQueue()
    queue.enqueue("doc-1", fields, validate_extraction(fields), extractor="sam")
    with pytest.raises(PermissionError):
        queue.decide("doc-1", reviewer="sam", approve=True)
    queue.decide("doc-1", reviewer="priya", approve=False)
    with pytest.raises(KeyError):
        queue.decide("doc-1", reviewer="priya", approve=True)


def test_accepted_or_rejected_cannot_enter_review_queue():
    queue = ReviewQueue()
    with pytest.raises(ValueError):
        queue.enqueue("doc-1", _good_invoice(), validate_extraction(_good_invoice()), "model-v1")


def test_field_accuracy_counts_missing_as_wrong_and_reports_extras():
    gold = {k: v.value for k, v in _good_invoice().items()}
    predicted = dict(_good_invoice())
    del predicted["tax_cents"]
    predicted["notes"] = ExtractedField("hi", 0.9, "hi")
    report = field_accuracy(predicted, gold)
    assert report["per_field"]["tax_cents"] is False
    assert report["accuracy"] == pytest.approx(5 / 6)
    assert report["extra_fields"] == ["notes"]


def test_batch_metrics_demo_and_gate():
    good = _good_invoice()
    gold = {k: v.value for k, v in good.items()}
    batch = evaluate_batch([good, {}], [gold, gold])
    assert batch["accepted_rate"] == 0.5 and batch["rejected_rate"] == 0.5
    assert run_demo()["good_invoice"] == "accepted"
    assert all(ok for _, ok in run_evaluation())
