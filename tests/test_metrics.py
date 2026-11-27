import unittest

from oppintel.evaluation.metrics import (
    align_pairs,
    binary_metrics,
    cost_metrics,
    evaluate_all,
    percentile,
    per_category_metrics,
    reliability,
    set_metrics,
    span_metrics,
    token_f1,
)
from oppintel.schema import Category, Extraction, Signal, SignalType


def make_signal(category: Category, span: str, signal_type=SignalType.PAIN_POINT) -> Signal:
    return Signal(
        type=signal_type,
        category=category,
        summary="",
        evidence_span=span,
    )


class BinaryTests(unittest.TestCase):
    def test_confusion_counts(self):
        gold = {"a": True, "b": True, "c": False, "d": False}
        pred = {"a": True, "b": False, "c": True, "d": False}
        result = binary_metrics(gold, pred)
        self.assertEqual((result["tp"], result["fn"], result["fp"], result["tn"]), (1, 1, 1, 1))
        self.assertAlmostEqual(result["precision"], 0.5)
        self.assertAlmostEqual(result["recall"], 0.5)
        self.assertAlmostEqual(result["f1"], 0.5)

    def test_empty_prediction_scores_zero_recall(self):
        result = binary_metrics({"a": True}, {"a": False})
        self.assertEqual(result["recall"], 0.0)
        self.assertEqual(result["f1"], 0.0)


class SetTests(unittest.TestCase):
    def test_micro_counts_tuples(self):
        gold = {
            "r1": Extraction("r1", True, [make_signal(Category.QUALITY, "x")]),
            "r2": Extraction("r2", True, [make_signal(Category.BATTERY, "y")]),
        }
        pred = {
            "r1": Extraction("r1", True, [make_signal(Category.QUALITY, "x")]),
            "r2": Extraction("r2", True, [make_signal(Category.SHIPPING, "y")]),
        }
        result = set_metrics(gold, pred)
        self.assertEqual((result["tp"], result["fp"], result["fn"]), (1, 1, 1))
        self.assertAlmostEqual(result["f1"], 0.5)

    def test_duplicate_signals_do_not_inflate(self):
        gold = {"r1": Extraction("r1", True, [make_signal(Category.QUALITY, "x")])}
        pred = {
            "r1": Extraction(
                "r1",
                True,
                [make_signal(Category.QUALITY, "x"), make_signal(Category.QUALITY, "x again")],
            )
        }
        result = set_metrics(gold, pred)
        self.assertEqual(result["tp"], 1)
        self.assertEqual(result["fp"], 0)


class SpanTests(unittest.TestCase):
    def test_token_f1_identical(self):
        self.assertAlmostEqual(token_f1("the lid leaks", "the lid leaks"), 1.0)

    def test_token_f1_partial(self):
        score = token_f1("the lid leaks badly", "the lid leaks")
        self.assertGreater(score, 0.5)
        self.assertLess(score, 1.0)

    def test_token_f1_disjoint(self):
        self.assertEqual(token_f1("battery died", "the lid leaks"), 0.0)

    def test_span_metrics_counts_exact_matches(self):
        gold = {"r1": Extraction("r1", True, [make_signal(Category.QUALITY, "the lid leaks")])}
        pred = {"r1": Extraction("r1", True, [make_signal(Category.QUALITY, "the lid leaks")])}
        result = span_metrics(gold, pred)
        self.assertEqual(result["pairs"], 1)
        self.assertAlmostEqual(result["exact_match"], 1.0)
        self.assertAlmostEqual(result["token_f1"], 1.0)


class AlignmentTests(unittest.TestCase):
    def test_pairs_within_type_then_order(self):
        gold = Extraction(
            "r1",
            True,
            [
                make_signal(Category.QUALITY, "first", SignalType.PAIN_POINT),
                make_signal(Category.BATTERY, "second", SignalType.PAIN_POINT),
            ],
        )
        gold.signals[0].char_start, gold.signals[0].char_end = 0, 5
        gold.signals[1].char_start, gold.signals[1].char_end = 10, 16
        pred = Extraction(
            "r1",
            True,
            [
                make_signal(Category.BATTERY, "second", SignalType.PAIN_POINT),
                make_signal(Category.QUALITY, "first", SignalType.PAIN_POINT),
            ],
        )
        pred.signals[0].char_start, pred.signals[0].char_end = 10, 16
        pred.signals[1].char_start, pred.signals[1].char_end = 0, 5
        pairs = align_pairs(gold, pred)
        self.assertEqual(len(pairs), 2)
        # Ordering is by character offset, so the first pair is the earlier span.
        self.assertEqual(pairs[0][0].category, Category.QUALITY)
        self.assertEqual(pairs[0][1].category, Category.QUALITY)


class ReliabilityTests(unittest.TestCase):
    def test_unsupported_signals_are_counted(self):
        good = make_signal(Category.QUALITY, "the lid leaks")
        good.char_start, good.char_end = 0, 13
        bad = make_signal(Category.BATTERY, "invented quote")
        pred = {
            "r1": Extraction("r1", True, [good]),
            "r2": Extraction("r2", True, [bad]),
        }
        result = reliability(pred)
        self.assertAlmostEqual(result["span_verified_rate"], 0.5)
        self.assertAlmostEqual(result["unsupported_signal_rate"], 0.5)

    def test_parse_error_lowers_json_validity(self):
        pred = {
            "r1": Extraction("r1", True, error="stage2_parse_error: bad json"),
            "r2": Extraction("r2", True),
        }
        self.assertAlmostEqual(reliability(pred)["json_valid_rate"], 0.5)


class CostTests(unittest.TestCase):
    def test_percentile(self):
        values = [10, 20, 30, 40, 50]
        self.assertEqual(percentile(values, 0.5), 30)
        self.assertEqual(percentile([], 0.5), 0.0)

    def test_cost_per_1k(self):
        extraction = Extraction("r1", prompt_tokens=1000, completion_tokens=500, cost_usd=0.002)
        result = cost_metrics({"r1": extraction})
        self.assertAlmostEqual(result["cost_per_1k_reviews"], 2.0)
        self.assertEqual(result["tokens_per_review"], 1500)


class FullEvaluationTests(unittest.TestCase):
    def test_evaluate_all_has_every_section(self):
        gold = {
            "r1": Extraction("r1", True, [make_signal(Category.QUALITY, "the lid leaks")]),
            "r2": Extraction("r2", False, []),
        }
        pred = {
            "r1": Extraction("r1", True, [make_signal(Category.QUALITY, "the lid leaks")]),
            "r2": Extraction("r2", False, []),
        }
        result = evaluate_all(gold, pred)
        for section in ("gate", "detection", "categories", "span", "reliability", "cost"):
            self.assertIn(section, result)
        self.assertAlmostEqual(result["gate"]["f1"], 1.0)
        self.assertAlmostEqual(result["detection"]["f1"], 1.0)
        self.assertAlmostEqual(result["coverage"], 1.0)


if __name__ == "__main__":
    unittest.main()
