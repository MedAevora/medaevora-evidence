"""Independent analytical reference checks for effect scales, intervals, and units.

All inputs are synthetic and self-contained. No clinical records or network access.
"""

import math
import unittest

import numpy as np

from medaevora_evidence.v10.statistics import analysis


class ReferenceCasesTests(unittest.TestCase):
    def test_common_inverse_variance_matches_closed_form_on_log_and_raw_scales(self):
        # Three synthetic hazard-ratio estimates expressed identically on raw and log scales.
        log_est = [math.log(0.8), math.log(1.2), math.log(1.5)]
        ses = [0.2, 0.25, 0.3]
        weights = np.array([1.0 / (s**2) for s in ses])
        expected_log = float(np.average(log_est, weights=weights))
        expected_se = math.sqrt(1.0 / float(weights.sum()))
        z = float(analysis.Z)

        log_rows = [
            {
                "study_id": f"S{i}",
                "estimate": round(y, 12),
                "se": s,
                "scale": "log",
                "adjusted": "age,sex",
                "source": "synthetic",
            }
            for i, (y, s) in enumerate(zip(log_est, ses), 1)
        ]
        raw_rows = [
            {
                "study_id": f"S{i}",
                "estimate": math.exp(y),
                "lo": math.exp(y - z * s),
                "hi": math.exp(y + z * s),
                "scale": "raw",
                "adjusted": "age,sex",
                "source": "synthetic",
            }
            for i, (y, s) in enumerate(zip(log_est, ses), 1)
        ]

        res_log = analysis.analyze(
            {"route": "G", "metric": "HR", "model": "common"}, log_rows
        )
        res_raw = analysis.analyze(
            {"route": "G", "metric": "HR", "model": "common"}, raw_rows
        )

        for res in (res_log, res_raw):
            self.assertEqual(res["k"], 3)
            self.assertAlmostEqual(res["estimate"], math.exp(expected_log), places=6)
            self.assertAlmostEqual(
                res["lo"], math.exp(expected_log - z * expected_se), places=6
            )
            self.assertAlmostEqual(
                res["hi"], math.exp(expected_log + z * expected_se), places=6
            )
            self.assertAlmostEqual(
                sum(point["weight"] for point in res["points"]), 100.0, places=6
            )

    def test_dl_random_effects_matches_dersimonian_laird_formula(self):
        # Synthetic equal-variance study estimates with known between-study variance.
        ys = np.array([-0.5, 0.0, 0.5, 1.0])
        variances = np.array([0.04, 0.04, 0.04, 0.04])
        w = 1.0 / variances
        y_bar = float(np.average(ys, weights=w))
        q = float(w @ (ys - y_bar) ** 2)
        c = float(w.sum() - (w @ w) / w.sum())
        expected_tau2 = max(0.0, (q - (len(ys) - 1)) / c)
        w_re = 1.0 / (variances + expected_tau2)
        expected_pooled = float(np.average(ys, weights=w_re))
        expected_se = math.sqrt(1.0 / float(w_re.sum()))

        effects = [
            {"study_id": f"D{i}", "estimate": float(y), "variance": float(v)}
            for i, (y, v) in enumerate(zip(ys, variances), 1)
        ]
        res = analysis.summary(effects, {"model": "DL"}, math.exp)
        self.assertEqual(res["method"], "DL · Wald")
        self.assertAlmostEqual(res["tau2"], expected_tau2, places=10)
        self.assertAlmostEqual(res["estimate"], math.exp(expected_pooled), places=9)
        self.assertAlmostEqual(
            res["lo"], math.exp(expected_pooled - analysis.Z * expected_se), places=9
        )
        self.assertAlmostEqual(
            res["hi"], math.exp(expected_pooled + analysis.Z * expected_se), places=9
        )

    def test_transform_rejects_inconsistent_scale_interval_and_bounds(self):
        # Raw ratio estimate cannot be non-positive.
        with self.assertRaises(ValueError):
            analysis.transform(
                {"estimate": 0.0, "se": 0.2, "scale": "raw"}, "HR", "Row 1"
            )
        # Disallowed scale for ratio metric.
        with self.assertRaises(ValueError):
            analysis.transform(
                {"estimate": 0.5, "se": 0.2, "scale": "logit"}, "OR", "Row 1"
            )
        # CI must bracket the point estimate.
        with self.assertRaises(ValueError):
            analysis.transform(
                {"estimate": 1.5, "lo": 1.6, "hi": 2.0, "scale": "raw"}, "RR", "Row 1"
            )
        # Provided SE must match the 95% CI width on the analysis scale.
        with self.assertRaises(ValueError):
            analysis.transform(
                {"estimate": 1.0, "lo": 0.5, "hi": 2.0, "se": 0.9, "scale": "raw"},
                "OR",
                "Row 1",
            )
        # Missing both SE and CI is rejected.
        with self.assertRaises(ValueError):
            analysis.transform({"estimate": 1.2, "scale": "raw"}, "RR", "Row 1")
        # Probability metric bounds for PROP_IV.
        with self.assertRaises(ValueError):
            analysis.transform(
                {"estimate": 1.2, "se": 0.05, "scale": "raw"}, "PROP_IV", "Row 1"
            )

    def test_normalize_enforces_analytical_units_and_confounding_guards(self):
        # Legacy unverified HR scale must be explicitly resolved.
        with self.assertRaises(ValueError):
            analysis.normalize(
                {"route": "G", "metric": "HR"},
                [{"study_id": "S1", "estimate": 1.1, "se": 0.2, "legacy_scale": True}],
            )
        # Events cannot exceed denominator.
        with self.assertRaises(ValueError):
            analysis.normalize(
                {"route": "A", "metric": "OR"},
                [
                    {
                        "study_id": "S1",
                        "events_t": 12,
                        "n_t": 10,
                        "events_c": 2,
                        "n_c": 10,
                    }
                ],
            )
        # Diagnostic accuracy requires non-zero disease and non-disease denominators.
        with self.assertRaises(ValueError):
            analysis.normalize(
                {"route": "C", "metric": "DTA"},
                [
                    {
                        "study_id": "S1",
                        "tp": 0,
                        "fn": 0,
                        "fp": 2,
                        "tn": 8,
                        "threshold": "0.5",
                    }
                ],
            )
        # Mixing adjusted and unadjusted ratio estimates in one model is rejected.
        with self.assertRaises(ValueError):
            analysis.normalize(
                {"route": "E", "metric": "OR"},
                [
                    {
                        "study_id": "S1",
                        "estimate": 1.2,
                        "se": 0.2,
                        "scale": "raw",
                        "adjusted": "age",
                    },
                    {
                        "study_id": "S2",
                        "estimate": 1.4,
                        "se": 0.2,
                        "scale": "raw",
                        "adjusted": "unadjusted",
                    },
                ],
            )
        # Mixing outcome definitions/thresholds across studies is rejected.
        with self.assertRaises(ValueError):
            analysis.normalize(
                {"route": "C", "metric": "DTA"},
                [
                    {
                        "study_id": "S1",
                        "tp": 8,
                        "fn": 2,
                        "fp": 1,
                        "tn": 9,
                        "threshold": "10",
                    },
                    {
                        "study_id": "S2",
                        "tp": 7,
                        "fn": 3,
                        "fp": 2,
                        "tn": 8,
                        "threshold": "20",
                    },
                ],
            )
        # Duplicate study rows are rejected to prevent double-counting.
        with self.assertRaises(ValueError):
            analysis.normalize(
                {"route": "A", "metric": "RR"},
                [
                    {
                        "study_id": "S1",
                        "events_t": 2,
                        "n_t": 10,
                        "events_c": 3,
                        "n_c": 10,
                    },
                    {
                        "study_id": "s1",
                        "events_t": 2,
                        "n_t": 10,
                        "events_c": 3,
                        "n_c": 10,
                    },
                ],
            )

    def test_network_rejects_disconnected_graph_and_less_than_three_arms(self):
        with self.assertRaises(ValueError):
            analysis.network(
                [
                    {"study_id": "S1", "arm": "A", "events": 2, "n": 10},
                    {"study_id": "S1", "arm": "B", "events": 3, "n": 10},
                    {"study_id": "S2", "arm": "C", "events": 4, "n": 10},
                    {"study_id": "S2", "arm": "D", "events": 5, "n": 10},
                ],
                {"zero": "0.5_all_cells", "reference": ""},
            )
        with self.assertRaises(ValueError):
            analysis.network(
                [
                    {"study_id": "S1", "arm": "A", "events": 2, "n": 10},
                    {"study_id": "S1", "arm": "B", "events": 3, "n": 10},
                ],
                {"zero": "0.5_all_cells", "reference": ""},
            )
