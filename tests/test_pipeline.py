import unittest

from oppintel.config import Settings
from oppintel.extract import ParseError, RunConfig, extract_review, parse_json_object
from oppintel.llm import HeuristicClient
from oppintel.schema import Review


class ParseTests(unittest.TestCase):
    def test_strips_code_fences(self):
        self.assertEqual(parse_json_object('```json\n{"a": 1}\n```'), {"a": 1})

    def test_tolerates_leading_prose(self):
        self.assertEqual(parse_json_object('Here you go: {"a": [1, 2]}'), {"a": [1, 2]})

    def test_rejects_prose_without_json(self):
        with self.assertRaises(ParseError):
            parse_json_object("I could not find any signals.")

    def test_rejects_top_level_array(self):
        with self.assertRaises(ParseError):
            parse_json_object("[1, 2]")

    def test_rejects_empty(self):
        with self.assertRaises(ParseError):
            parse_json_object("   ")


class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.settings = Settings()
        self.client = HeuristicClient()
        self.config = RunConfig(gate=True)

    def test_offsets_slice_back_to_the_quote(self):
        review = Review("r1", "tumbler", "The lid leaks. I am going back to my Yeti.")
        extraction = extract_review(review, self.client, self.settings, self.config)
        self.assertTrue(extraction.has_opportunity)
        self.assertGreaterEqual(len(extraction.signals), 1)
        for signal in extraction.signals:
            self.assertTrue(signal.span_verified)
            self.assertEqual(
                review.text[signal.char_start : signal.char_end], signal.evidence_span
            )

    def test_negative_review_is_gated_out(self):
        review = Review("r2", "kettle", "Perfect, arrived on time and works exactly as described.")
        extraction = extract_review(review, self.client, self.settings, self.config)
        self.assertFalse(extraction.has_opportunity)
        self.assertEqual(extraction.signals, [])

    def test_no_gate_runs_extraction_directly(self):
        review = Review("r3", "tumbler", "The lid leaks.")
        extraction = extract_review(
            review, self.client, self.settings, RunConfig(gate=False)
        )
        self.assertEqual(len(extraction.signals), 1)
        self.assertTrue(extraction.has_opportunity)

    def test_local_client_is_not_billed(self):
        review = Review("r4", "tumbler", "The lid leaks.")
        extraction = extract_review(review, self.client, self.settings, self.config)
        self.assertEqual(extraction.cost_usd, 0.0)
        self.assertGreater(extraction.prompt_tokens, 0)


if __name__ == "__main__":
    unittest.main()
