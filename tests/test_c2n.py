"""Run with python3 -m unittest discover -s tests from the repository root."""
from pathlib import Path
import unittest

import numpy as np
import pandas as pd

from src.atb import benchmarks
from src.c2n import inventory
from src.economics import apply_reuse, reuse_case
from src.eia860 import FOLDER, KEY, retired_units


class RetirementTests(unittest.TestCase):
    def test_latest_status_and_fuel(self):
        history = pd.DataFrame([
            (1, "01", 2025, "OP", "BIT"),
            (1, "01", 2023, "RE", "BIT"),
            (1, "02", 2023, "RE", "SUB"),
            (1, "02", 2024, "RE", "SUB"),
            (2, "02", 2021, "RE", "BIT"),
            (2, "02", 2022, "RE", "NG"),
            (3, "A", 2026, "OP", "BIT"),
        ], columns=[*KEY, "report_year", "status", "fuel"])
        result = retired_units(history)
        self.assertEqual(result[KEY + ["report_year"]].values.tolist(), [[1, "02", 2024]])

    def test_inputs(self):
        history = pd.read_parquet(FOLDER / "coal_history.parquet")
        self.assertEqual(set(history.report_year), set(range(2001, 2027)))
        self.assertFalse(history.duplicated(["report_year", *KEY]).any())
        units = pd.read_parquet(FOLDER / "retired_coal.parquet")
        self.assertTrue(units.status.eq("RE").all())
        self.assertFalse(units.duplicated(KEY).any())
        sites = inventory(Path("input_data/land_exclusion_data/tx_data/texas.tif"))
        self.assertEqual(sites.generators.sum(), 18)
        self.assertAlmostEqual(sites.retired_mw.sum(), 8170.4)
        self.assertFalse(sites.plant_id.isin([6194, 7097]).any())
        self.assertEqual(sites.screen.eq("candidate").sum(), 7)

    def test_reprice_only_fitting_projects(self):
        frame = pd.DataFrame(dict(technology=["SMR", "SMR", "MMR", "LWR", "SMR"],
                                  unit_mwe=[50, 50, 20, 1000, 50],
                                  capacity_mwe=[100, 100, 20, 1000, 50],
                                  retired_mw=[100, 99, 200, 1100, 0], usd_per_kw=75.),
                             index=[1, 3, 6, 9, 15])
        eligible = pd.Series([True, True, False, False, True], index=frame.index)
        tech = benchmarks()
        apply_reuse(frame, reuse_case(tech, "Moderate"), eligible, "stage2")
        np.testing.assert_allclose(frame.occ_savings_usd_kw, [2015, 0, 0, 1150, 0])
        np.testing.assert_allclose(frame.grid_usd_kw, 75.)
        self.assertEqual(frame.savings_usd_mwh.gt(0).tolist(), [True, False, False, True, False])
        np.testing.assert_allclose(frame.optimal_lcoe,
                                   frame[["base_lcoe", "itc_lcoe", "ptc_lcoe"]].min(axis=1))
