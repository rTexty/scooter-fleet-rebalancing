import json
from pathlib import Path
import unittest

from backend.graph import Graph

JUNCTION = Path(__file__).resolve().parents[1] / 'benchmarks/scenarios/junction.json'


class InformedSearchTests(unittest.TestCase):
    def test_signed_projected_coordinates(self):
        graph = Graph(json.loads(JUNCTION.read_text()))
        self.assertEqual(graph.path('H','A','morning')['edge_ids'], ['HA'])

    def test_admissible_bound_avoids_a_dead_end(self):
        case = json.loads(JUNCTION.read_text())
        for node in case['nodes']:
            node['x_km'] += 3
        # A westbound spur is cheap to enter but takes us farther from campus.
        case['edges'].append(dict(id='spur', **{'from':'A','to':'H'}, distance_km=1.5,
                                  travel_minutes=dict.fromkeys(('morning','daytime','evening','night'), 3)))
        graph = Graph(case)
        result = graph.path('A','D','morning','distance')
        self.assertEqual(result['edge_ids'], ['AB','BD'])
        self.assertNotIn('H',result['expanded'])

