import unittest

from oppintel.schema import (
    Category,
    SchemaError,
    Signal,
    SignalType,
    coerce_category,
    coerce_type,
    signal_from_dict,
)


class CoercionTests(unittest.TestCase):
    def test_category_aliases(self):
        self.assertIs(coerce_category("Battery Life"), Category.BATTERY)
        self.assertIs(coerce_category("delivery"), Category.SHIPPING)
        self.assertIs(coerce_category("customer-service"), Category.CUSTOMER_SERVICE)
        self.assertIs(coerce_category("quality"), Category.QUALITY)

    def test_unknown_category_becomes_other(self):
        # Dropping unknown labels would hide model drift and inflate precision.
        self.assertIs(coerce_category("cosmic rays"), Category.OTHER)

    def test_type_aliases(self):
        self.assertIs(coerce_type("Pain Point"), SignalType.PAIN_POINT)
        self.assertIs(coerce_type("feature"), SignalType.FEATURE_REQUEST)


class SignalTests(unittest.TestCase):
    def test_severity_is_clamped(self):
        high = signal_from_dict(
            {"type": "pain_point", "category": "quality", "evidence_span": "x", "severity": 9}
        )
        low = signal_from_dict(
            {"type": "pain_point", "category": "quality", "evidence_span": "x", "severity": 0}
        )
        self.assertEqual(high.severity, 3)
        self.assertEqual(low.severity, 1)

    def test_missing_evidence_raises(self):
        with self.assertRaises(SchemaError):
            signal_from_dict({"type": "pain_point", "category": "quality"})

    def test_null_competitor_is_normalised(self):
        signal = signal_from_dict(
            {
                "type": "pain_point",
                "category": "quality",
                "evidence_span": "x",
                "competitor": "null",
            }
        )
        self.assertIsNone(signal.competitor)

    def test_offsets_survive_a_round_trip(self):
        signal = Signal(
            type=SignalType.PAIN_POINT,
            category=Category.QUALITY,
            summary="leaks",
            evidence_span="The lid leaks",
            char_start=0,
            char_end=13,
            span_match="exact",
        )
        restored = signal_from_dict(signal.to_dict())
        self.assertTrue(restored.span_verified)
        self.assertEqual(restored.char_start, 0)
        self.assertEqual(restored.char_end, 13)


if __name__ == "__main__":
    unittest.main()
