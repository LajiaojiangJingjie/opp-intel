import unittest

from oppintel.schema import Category, Extraction, Review, Signal, SignalType
from oppintel.validate import attach_offsets, locate_span, validate_extraction


class LocateSpanTests(unittest.TestCase):
    def setUp(self):
        self.text = "The lid leaks. I am going back to my Yeti."

    def test_exact(self):
        self.assertEqual(locate_span(self.text, "I am going back"), (15, 30, "exact"))

    def test_case_insensitive(self):
        found = locate_span(self.text, "THE LID LEAKS")
        self.assertIsNotNone(found)
        self.assertEqual(found[2], "case_insensitive")
        self.assertEqual(self.text[found[0] : found[1]], "The lid leaks")

    def test_whitespace_normalised(self):
        text = "The lid\nleaks badly."
        found = locate_span(text, "The lid leaks")
        self.assertIsNotNone(found)
        self.assertEqual(found[2], "whitespace_normalized")
        self.assertEqual(text[found[0] : found[1]], "The lid\nleaks")

    def test_paraphrase_is_not_found(self):
        # This is the whole point: a paraphrase is a hallucination, not a match.
        self.assertIsNone(locate_span(self.text, "the lid does not seal properly"))

    def test_empty_span(self):
        self.assertIsNone(locate_span(self.text, ""))


class AttachTests(unittest.TestCase):
    def test_offsets_slice_back_to_the_span(self):
        text = "Battery died after four hours."
        signal = Signal(
            type=SignalType.PAIN_POINT,
            category=Category.BATTERY,
            summary="",
            evidence_span="died after four hours",
        )
        attach_offsets(signal, text)
        self.assertTrue(signal.span_verified)
        self.assertEqual(text[signal.char_start : signal.char_end], signal.evidence_span)

    def test_unverified_when_absent(self):
        text = "Works fine."
        signal = Signal(
            type=SignalType.PAIN_POINT,
            category=Category.QUALITY,
            summary="",
            evidence_span="broken on arrival",
        )
        attach_offsets(signal, text)
        self.assertFalse(signal.span_verified)


class ValidateExtractionTests(unittest.TestCase):
    def test_signals_repair_a_false_gate(self):
        review = Review(review_id="r1", product="p", text="The lid leaks.")
        extraction = Extraction(review_id="r1", has_opportunity=False)
        extraction.signals.append(
            Signal(
                type=SignalType.PAIN_POINT,
                category=Category.QUALITY,
                summary="",
                evidence_span="The lid leaks",
            )
        )
        validate_extraction(extraction, review)
        self.assertTrue(extraction.has_opportunity)
        self.assertIn("repaired", extraction.stage1_reason)


if __name__ == "__main__":
    unittest.main()
