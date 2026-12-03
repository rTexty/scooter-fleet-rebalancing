"""Reproduce the Downtown defense from the checked-in graph, without map tiles."""
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from backend.catalog import resize_geographic_fleet
from backend.simulation import Simulation
from benchmarks.validator import validate


def checked(case, snapshot):
    report = validate(case, snapshot['trace'])
    assert report['valid'] and report['complete'] and report['deadline_ok'], report
    services = [r for r in snapshot['trace'] if r['type'] == 'service']
    return {**{k: report[k] for k in ('distance_km', 'makespan_minutes', 'remaining')},
            'delivered': sum(r['drop'] for r in services),
            'serving_vans': len({r['truck_id'] for r in services})}


def experiment():
    case = json.loads((ROOT / 'frontend/map-demo/scenarios/manhattan_downtown.json').read_text())
    def start(plan):
        return Simulation(plan, algorithm='hill', seed=case['seed'], budget=60)
    stock = {p['id']: p['available'] for p in case['stations']}
    target = {p['id']: p['target'] for p in case['stations']}
    required = sum(max(0, target[k] - stock[k]) for k in stock)
    normal = start(case).run()
    fleet = {}
    for size in (2, 3, 5, 12):
        plan = resize_geographic_fleet(case, size)
        fleet[size] = checked(plan, normal if size == 3 else start(plan).run())
        assert fleet[size]['delivered'] == required
    road = 'Liberty Street'
    closed = [e['id'] for e in case['edges'] if e['name'] == road]
    sim = start(case)
    before = sim.step(0.25)
    after = sim.event('close', closed)
    assert before['inventory'] == after['inventory']
    assert before['trace'] == after['trace'][:len(before['trace'])]
    for a, b in zip(before['vehicles'], after['vehicles']):
        assert all(a[k] == b[k] for k in ('id', 'load', 'node', 'edge_id', 'progress', 'eta'))
    def next_leg(s):
        return next(r for r in s['routes'] if r['truck_id'] == 'van_01')['stops'][0]
    old, new = next_leg(before), next_leg(after)
    assert old['station_id'] == new['station_id'] and set(old['edge_ids']).intersection(closed)
    assert not set(new['edge_ids']).intersection(closed)
    end = sim.run()
    assert not any(e['type'] == 'enter' and e['edge_id'] in closed and e['minute'] >= 0.25 for e in end['trace'])
    incident = checked(case, end)
    assert incident['delivered'] == required
    return {'scenario': case['id'], 'algorithm': 'hill', 'seed': case['seed'], 'budget': 60,
            'scooters': sum(stock.values()), 'required': required, 'fleet': fleet,
            'road': road, 'at_minute': before['minute'], 'closed': closed,
            'current_edge': before['vehicles'][0]['edge_id'], 'onboard': before['vehicles'][0]['load'],
            'previous_leg': old['edge_ids'], 'replacement_leg': new['edge_ids'],
            'mode': after['incidents'][-1]['mode'], 'incident': incident,
            'services': [r for r in normal['trace'] if r['type'] == 'service']}


if __name__ == '__main__':
    result = experiment()
    if '--json' in sys.argv:
        print(json.dumps(result, indent=2))
    else:
        print(f"Downtown: {result['scooters']} scooters; {result['required']} deliveries required.")
        print(f"Minute {result['at_minute']}: {result['road']} closed ({len(result['closed'])} sections), Van 01 kept {result['onboard']} scooters.")
        for label, metrics in [('Open roads', result['fleet'][3]), ('Closure', result['incident'])]:
            print(f"{label}: {metrics['distance_km']:.2f} km, {metrics['makespan_minutes']:.2f} min, {metrics['remaining']} unserved.")
