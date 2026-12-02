"""Hand-calculated acceptance case at the planner / simulator / replay boundary."""
import json
from pathlib import Path
import unittest

from backend.simulation import Simulation
from benchmarks.validator import validate


class JunctionTest(unittest.TestCase):
    def setUp(self):
        path = Path(__file__).resolve().parents[1] / 'benchmarks/scenarios/junction.json'
        self.case = json.loads(path.read_text())

    def test_baseline_and_limits(self):
        for strategy in ('greedy', 'hill', 'anneal'):
            with self.subTest(strategy=strategy):
                sim = Simulation(self.case, strategy)
                final = sim.run()
                replay = validate(self.case, final['trace'])
                self.assertTrue(replay['valid'], replay['errors'])
                self.assertTrue(replay['complete'])
                self.assertAlmostEqual(replay['distance_km'], 2.0)
                self.assertAlmostEqual(replay['makespan_minutes'], 4.0)

    def test_unannounced_closure_after_loading(self):
        sim = Simulation(self.case, 'hill')
        before = sim.step(1)
        van = next(v for v in before['vehicles'] if v['id'] == 'v0')
        self.assertEqual((van['edge_id'], van['load']), ('AB', 6))
        self.assertAlmostEqual(van['progress'], .5)
        self.assertAlmostEqual(before['metrics']['traveled_km'], .5)
        self.assertEqual((van['eta'], van['destination_eta']), (2, 4))
        after = sim.event('close', ['BD', 'DB'])
        self.assertEqual(before['inventory'], after['inventory'])
        self.assertAlmostEqual(after['metrics']['traveled_km'], .5)
        self.assertEqual(before['trace'], after['trace'][:len(before['trace'])])
        final = sim.run()
        replay = validate(self.case, final['trace'])
        self.assertTrue(replay['valid'], replay['errors'])
        self.assertTrue(replay['complete'])
        self.assertAlmostEqual(replay['distance_km'], 3.6)
        self.assertAlmostEqual(replay['makespan_minutes'], 6.0)
        self.assertEqual([x['edge_id'] for x in final['trace'] if x['type'] == 'enter'], ['AB', 'BC', 'CD'])
        self.assertEqual(final['inventory'], {'home': 44, 'campus': 36, 'yard': 70})

