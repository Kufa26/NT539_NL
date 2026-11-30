import unittest

from evaluation.exact_match import compare_results


def vector(*rows):
    return {"resultType": "vector", "result": list(rows)}


def sample(labels, value, metric="metric_a"):
    return {"metric": {"__name__": metric, **labels}, "value": [1000, str(value)]}


class CompareResultsTests(unittest.TestCase):
    def test_vector_order_and_metric_name_do_not_affect_match(self):
        expected = vector(sample({"device": "R1"}, 100), sample({"device": "R2"}, 50))
        actual = vector(sample({"device": "R2"}, 50, "other_metric"), sample({"device": "R1"}, 100, "generated"))
        self.assertTrue(compare_results(expected, actual).matched)

    def test_empty_vector_is_a_valid_exact_match(self):
        self.assertTrue(compare_results(vector(), vector()).matched)

    def test_label_difference_is_not_ignored(self):
        result = compare_results(vector(sample({"device": "R1"}, 1)), vector(sample({"device": "R2"}, 1)))
        self.assertFalse(result.matched)
        self.assertEqual(result.reason, "vector_contents_mismatch")
        self.assertEqual(result.missing_series, ({"device": "R1"},))
        self.assertEqual(result.extra_series, ({"device": "R2"},))

    def test_numeric_tolerance_uses_relative_or_absolute_threshold(self):
        self.assertTrue(compare_results(vector(sample({}, 100)), vector(sample({}, 100.9))).matched)
        self.assertFalse(compare_results(vector(sample({}, 100)), vector(sample({}, 101.1))).matched)
        self.assertTrue(compare_results(vector(sample({}, 0)), vector(sample({}, 0.05)), epsilon_abs=0.1).matched)

    def test_signed_infinity_and_nan_are_handled(self):
        for left, right, expected in (("NaN", "NaN", True), ("+Inf", "+Inf", True),
                                      ("+Inf", "-Inf", False), ("NaN", "0", False)):
            with self.subTest(left=left, right=right):
                self.assertEqual(compare_results(vector(sample({}, left)), vector(sample({}, right))).matched, expected)

    def test_duplicate_series_after_metric_name_removal_is_invalid(self):
        rows = vector(sample({"device": "R1"}, 1), sample({"device": "R1"}, 2, "other"))
        with self.assertRaisesRegex(ValueError, "duplicate series"):
            compare_results(rows, vector())

    def test_type_and_scalar_mismatches(self):
        scalar = {"resultType": "scalar", "result": [1000, "2"]}
        close = {"resultType": "scalar", "result": [2000, "2.01"]}
        self.assertTrue(compare_results(scalar, close).matched)
        self.assertFalse(compare_results(scalar, {"resultType": "scalar", "result": [1, "3"]}).matched)
        self.assertEqual(compare_results(scalar, vector()).reason, "result_type_mismatch")

    def test_invalid_tolerance_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "epsilon_abs"):
            compare_results(vector(), vector(), epsilon_abs=-1)


if __name__ == "__main__":
    unittest.main()
