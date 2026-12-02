"""Summarize paired shared-suite CSV rows for the defense; no optimizer imports."""
import csv
import json
from pathlib import Path
import statistics
import sys


def describe(values):
    return {'mean': statistics.mean(values), 'median': statistics.median(values),
            'stdev': statistics.pstdev(values), 'min': min(values), 'max': max(values)}


def summarize(path):
    with path.open(newline='') as stream:
        rows = list(csv.DictReader(stream))
    groups = {}
    for alg in sorted({r['strategy'] for r in rows}):
        matched = [r for r in rows if r['strategy'] == alg]
        valid = [r for r in matched if r['status'] == 'ok' and r['internal_valid'].lower() == 'true'
                 and r['internal_complete'].lower() == 'true' and r['internal_deadline_ok'].lower() == 'true']
        groups[alg] = {'runs': len(matched), 'passed': len(valid), 'failure_rate': 1 - len(valid)/len(matched)}
        for field in ('internal_distance_km', 'internal_makespan_minutes', 'runtime_ms', 'replan_ms'):
            groups[alg][field] = describe([float(r[field]) for r in valid]) if valid else None
    return {'scenarios': len({r['case_id'] for r in rows}), 'tested': len(rows),
            'passed': sum(g['passed'] for g in groups.values()),
            'mismatches': sum(r['mismatch'].lower() == 'true' for r in rows), 'groups': groups,
            'description': 'Each strategy used seed 0. Hill climbing and annealing each received 60 candidate evaluations per planning call.',
            'source': 'Supplied benchmarks_v2 scenarios and external evaluator. Original Switchyard algorithms and executed route exports.'}


if __name__ == '__main__':
    source, target = map(Path, sys.argv[1:])
    target.write_text(json.dumps(summarize(source), indent=2) + '\n')
