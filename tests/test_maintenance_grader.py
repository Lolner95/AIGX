"""Calibrate the withheld repair checks against the shipped reference tools."""
import importlib.util
from pathlib import Path
import unittest

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('maintenance_grade',ROOT/'benchmarks/context_v0/maintenance_grade.py')
grader=importlib.util.module_from_spec(spec);spec.loader.exec_module(grader)


class MaintenanceGrader(unittest.TestCase):
    def test_reference_passes_all_acceptance_checks(self):
        result=grader.grade(ROOT)
        self.assertEqual(result['total'],22)
        self.assertTrue(result['all_passed'],result['checks'])


if __name__=='__main__':unittest.main()
