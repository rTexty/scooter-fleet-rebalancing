"""Make slide data from integrated runs. Standard library only."""
import json
from pathlib import Path
import statistics
import sys
import time
from itertools import product

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.simulation import Simulation
from benchmarks.validator import validate


def summarize(rows, key):
    values = [r[key] for r in rows]
    return dict(mean=statistics.mean(values), median=statistics.median(values),
                stdev=statistics.pstdev(values), min=min(values), max=max(values))


def measure(files, seeds=(11, 23, 47), budget=60):
    rows = []
    for path in files:
        case = json.loads(path.read_text())
        for alg, seed in product(('greedy', 'hill', 'anneal'), seeds):
            start = time.perf_counter()
            result = Simulation(case, alg, seed, budget).run()
            elapsed = (time.perf_counter() - start) * 1000
            v = validate(case, result['trace'])
            rows.append({'scenario': case['id'], 'strategy': alg, 'seed': seed,
                         'distance': v['distance_km'], 'makespan': v['makespan_minutes'],
                         'complete': v['complete'], 'valid': v['valid'],
                         'deadline_ok': v['deadline_ok'], 'errors': v['errors'],
                         'remaining': v['remaining'], 'runtime_ms': elapsed,
                         'replan_ms': sum(i['latency_ms'] for i in result['incidents'])})
    summary = {}
    for alg in ('greedy','hill','anneal'):
        matches = [r for r in rows if r['strategy']==alg]
        passed = [r for r in matches if r['valid'] and r['complete'] and r['deadline_ok']]
        summary[alg]={'passed':len(passed),'total':len(matches),'fail_rate':1-len(passed)/len(matches),
                      'latency':summarize(matches, 'runtime_ms')}
        if passed:
            summary[alg].update(distance=summarize(passed, 'distance'), makespan=summarize(passed, 'makespan'))
    return {'scenarios':[p.stem for p in files], 'seeds':list(seeds), 'budget':budget,'summary':summary,'rows':rows}


if __name__ == '__main__':
    files = [Path(arg) for arg in sys.argv[1:]]
    if not files:
        raise SystemExit('Pass identical feasible easy, medium and hard scenario JSON paths.')
    evidence = measure(files)
    (ROOT / 'presentation/evidence.json').write_text(json.dumps(evidence, indent=2)+'\n')
    print(json.dumps(evidence['summary'], indent=2))

