"""Each authored city offers conserved demand for every dispatcher time slot."""
import unittest

from backend.server import prepare_case
from benchmarks.generate import build_cases


class PeriodTargetsTest(unittest.TestCase):
    def test_selected_period_changes_city_targets_without_changing_stock(self):
        for case in build_cases().values():
            if case['difficulty'] not in ('easy', 'medium', 'hard'):
                continue
            stock = sum(s['available'] for s in case['stations'])
            profiles = set()
            for period in ('morning', 'daytime', 'evening', 'night'):
                selected = prepare_case(case, period)
                targets = tuple(s['target'] for s in selected['stations'])
                self.assertEqual(sum(targets), stock)
                self.assertTrue(all(isinstance(x, int) and x >= 0 for x in targets))
                profiles.add(targets)
                if period == case['period']:
                    self.assertEqual(targets, tuple(s['target'] for s in case['stations']))
            self.assertEqual(len(profiles), 4, case['id'])
