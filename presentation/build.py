"""Build the English defense as local HTML and PDF from measured artifacts."""
from html import escape
import argparse
import json
from pathlib import Path
import shutil
import statistics
import subprocess

HERE = Path(__file__).resolve().parent


def text(s):
    return escape(str(s), quote=True)


def paragraphs(*sections):
    return '<div class="columns">' + ''.join(
        '<article><h3>'+text(title)+'</h3><p>'+text(body)+'</p></article>' for title, body in sections)+'</div>'


def table(head, rows):
    return '<table><thead><tr>'+''.join('<th>'+text(c)+'</th>' for c in head)+'</tr></thead><tbody>'+''.join(
        '<tr>'+''.join('<td>'+text(c)+'</td>' for c in row)+'</tr>' for row in rows)+'</tbody></table>'


def deck(team, evidence, replay):
    slides=[]
    def slide(title, subtitle, body, foot=''):
        slides.append('<section><header><span>Switchyard</span><span>Innopolis University / Introduction to AI</span></header>'
                      +'<h1>'+text(title)+'</h1><h2>'+text(subtitle)+'</h2>'+body
                      +'<footer>'+text(foot)+'<b>'+str(len(slides)+1).zfill(2)+'</b></footer></section>')
    actual = replay['observed']
    base = replay['baseline']
    incident = replay['frames'][2]['incidents'][-1]
    cover_art = '<div class="covermap"></div>' if (HERE/'backup/operations.png').exists() else ''
    slides.append('<section class="cover">'+cover_art+'<div class="covertext"><p>Innopolis University<br>Introduction to AI</p><h1>Switchyard</h1><h2>Rebalancing a city’s shared scooters</h2><p>Hackathon defense<br>3 December 2026</p></div></section>')
    slide('A morning shortage at East Campus','Six scooters must cross Canal junction before the next demand period.',
          table(['Zone','Available','Target','Action'],[['Canal homes','50','44','Pick up 6'],['East campus','30','36','Drop off 6'],['West yard','70','70','Already balanced']])
          +'<p class="note">Two vans start empty. A single van can carry the six scooters in one trip.</p>',
          'Hand-checkable case from the original Switchyard benchmark.')
    slide('What counts as a successful plan','Each run starts with a weekday inventory and a deadline for the next period.',
          paragraphs(('Physical constraints','Across stations and vans the total stays constant. Loads remain between zero and ten. Pickups require stock at the current station.'),
                     ('Objective','Clear shortages and finish before the deadline. Among equally feasible plans, prefer fewer fleet kilometres, then an earlier final arrival.'))
          +'<p class="formula">Fleet distance = sum of executed edge lengths<br>Makespan = latest completion time across vans</p>',
          'Course brief, slides 21–25. Each directed road has one physical length and a time for each demand period.')
    slide('How the fleet chooses its stops','Capacitated pickup and delivery with split quantities',
          paragraphs(('Construct a plan','Allocate surplus to deficits in loads up to capacity. Reserve quantities as stops are assigned so two vans cannot promise the same scooters.'),
                     ('Search nearby plans','Evaluate bounded changes to transfer assignments and visit order. Hill climbing retains improvements. Seeded annealing can accept a worse candidate and still preserve its best plan.'))
          +'<p class="note">A* returns the actual roads for each leg. Its straight-line estimate is scaled by the lowest cost per coordinate kilometre. We evaluate kilometres and minutes separately.</p>',
          'Course evidence: Assignment 1 and Intro to AI Midterm Recap. Search details and limits are in the algorithm design.')
    slide('One clock governs the moving fleet','A browser action advances the same Python simulator that executes benchmark runs.',
          table(['Component','Input','Observable result'],[
            ['Path and allocation search','Inventory, vehicle anchors, open roads','Stops, quantities, explicit road IDs'],
            ['Event simulator','Clock advance or incident','Road entries, exits and stock transfers'],
            ['Independent replay','Original scenario and executed actions','Recomputed distance, time, violations'],
            ['Interactive map','Live simulation snapshot','Vehicle progress and remaining route']]),
          'The map runs offline. Fleet travel times are fixed at entry to each road.')
    if (HERE/'backup/operations.png').exists():
        slide('The dispatcher can close a road mid-trip','Vehicles follow the directed roads returned by the solver.',
              '<img class="screen" src="backup/network.png" alt="Actual computed routes and van positions on the offline road network">','Capture from the local integrated release.')
    slide('A closure changes the route from the junction','At minute one, v0 has already collected six scooters and entered road AB.',
          table(['Observed result','Open road','BD closed during travel'],[
              ['Remaining path from B','B to D','B to C to D'],
              ['Total fleet distance',f'{base["distance_km"]:.1f} km',f'{actual["distance_km"]:.1f} km'],
              ['Last van finishes',f'{base["makespan_minutes"]:g} min',f'{actual["makespan_minutes"]:g} min'],
              ['Scooters still needed',base['remaining'],actual['remaining']]])
          +f'<p class="note">The van finished AB, then took the detour. The simulator measured {incident["latency_ms"]:.2f} ms for this update.</p>',
          'Recorded Switchyard execution, independently replayed. Replanning latency is one local observation.')
    summary=evidence['summary']
    datasets=evidence['scenarios']
    seeds=evidence['seeds']
    slide('Comparing the three search strategies',
          f'{len(datasets)} feasible maps, {len(seeds)} seeds per map and {evidence["budget"]} candidate evaluations per local-search call.',
          table(['Strategy','On-time / trials','Mean km¹','Mean last arrival¹','Median runtime'],[
              [a, f'{d["passed"]} / {d["total"]}',f'{d["distance"]["mean"]:.2f}' if d.get('distance') else '—',
               f'{d["makespan"]["mean"]:.2f} min' if d.get('makespan') else '—',f'{d["latency"]["median"]:.1f} ms']
              for a,d in summary.items()])
          +'<p class="note">Each strategy faces the same road events. Greedy builds the starting plan. The two search methods receive the same move budget.</p>',
          '¹ Mean on valid, complete, on-time executions. Elapsed runtime includes planning and simulation. Original local cases.')
    rows=[]
    for case in datasets:
        row=[case.replace('_', ' ').title()]
        for alg in ('greedy','hill','anneal'):
            group=[r for r in evidence['rows'] if r['scenario']==case and r['strategy']==alg and r['valid'] and r['complete'] and r['deadline_ok']]
            row.append(f'{statistics.mean(r["distance"] for r in group):.2f} / {statistics.mean(r["makespan"] for r in group):.2f}' if group else 'Incomplete')
        rows.append(row)
    slide('Distance and completion time by scenario','Mean fleet km / mean makespan in minutes across the matched seeds.',
          table(['Scenario','Greedy','Hill climbing','Annealing'],rows),
          'Projected totals and incomplete runs are excluded. Machine-readable trials accompany the release.')
    official=HERE/'common-evidence.json'
    if official.exists():
        d=json.loads(official.read_text())
        slide('Hill climbing leads on the shared suite',
              f"{d['scenarios']:,} cases per strategy. All {d['passed']:,} runs finished on time with matching external costs.",
              table(['Strategy','Mean fleet km','Mean makespan','Valid and on time'],[
                  [alg.title(), f"{d['groups'][alg]['internal_distance_km']['mean']:.2f}",
                   f"{d['groups'][alg]['internal_makespan_minutes']['mean']:.2f} min",
                   f"{d['groups'][alg]['passed']:,} / {d['groups'][alg]['runs']:,}"]
                  for alg in ('greedy','hill','anneal')])
              +'<p class="note">'+text(d['description'])+'</p>', d['source'])
    slide('Strengths and limitations','What the demonstration establishes',
          paragraphs(('Strengths','A road closure preserves the completed trip prefix and the van’s load. The same execution can be replayed and compared in kilometres and minutes.'),
                     ('Limitations','A bounded search can miss a shorter or feasible plan. Targets are supplied, service takes zero time and traffic changes through explicit events.')))
    slide('Next experiments','Measure the assumptions that matter to an operator.',
          paragraphs(('Service time','Record actual loading and unloading minutes. Replay identical routes with measured dwell times to identify newly late stops.'),
                     ('Uncertain demand','Test demand shifts within a period. Compare the cost of frequent reassignment with shortages avoided under the same arrival sequence.')))
    slide('Extra functionality and external work','The offline replay preserves the evidence from the live incident.',
          paragraphs(('Switchyard','Independent trace validation, route inspection, reproducible stress scenarios and the before-and-after closure comparison are part of this implementation.'),
                     ('External work','We used the supplied benchmarks_v2 scenarios and evaluator for interoperability. Separate shared visualizer files and public routing projects served as references.')),
          'Common-benchmark adoption and bonus eligibility are determined by the instructors.')
    people=team.get('members',[])
    repo=team.get('gitlab_url','')
    title=team.get('team_name') or 'Team responsibilities'
    contents=table(['Participant','Verified individual contribution'],[[m['name'],m['contribution']] for m in people]) if people else '<p class="pending">Student names and individual responsibilities await team confirmation.</p>'
    if repo.startswith(('https://','http://')):
        contents+='<p>GitLab source: <a href="'+text(repo)+'">'+text(repo)+'</a></p>'
    else:
        contents+='<p class="pending">Private GitLab source URL awaits team confirmation.</p>'
    slide(title,'Individual contributions and source code',contents,'AI tools assisted research, implementation and testing. Students must confirm their own work before submission.')
    return slides


CSS="""
@page{size:13.333333in 7.5in;margin:0}*{box-sizing:border-box}body{margin:0;color:#153a34;font:22px/1.39 Helvetica,Arial,sans-serif}
section{width:1280px;height:720px;overflow:hidden;padding:38px 65px;background:#f8f8f1;break-after:page;position:relative}
section:last-of-type{break-after:auto}header,footer{display:flex;justify-content:space-between;font-size:16px;color:#516c60}
header{margin-bottom:40px}h1{font-size:52px;line-height:1.04;letter-spacing:-1.6px;margin:0 0 12px;font-weight:650}h2{font-size:27px;font-weight:400;line-height:1.22;margin:0 0 37px;color:#47675d}
h3{font-size:28px;margin:0 0 13px}p{margin:10px 0}.columns{display:grid;grid-template-columns:1fr 1fr;gap:65px;margin-top:55px}
article{border-top:3px solid #63917c;padding-top:16px}article p{font-size:27px;line-height:1.38}
table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}th,td{font-size:24px;padding:13px 10px;text-align:left;border-bottom:1px solid #becdc3}
th{background:#e3ebe2;font-size:19px;color:#3b584e}td:first-child{font-weight:bold}.note,.formula{margin-top:30px;font-size:26px;max-width:1070px}.formula{font-size:26px;color:#217160}
footer{position:absolute;bottom:25px;left:65px;right:65px;font-size:15px;align-items:end}footer b{padding-left:16px}.cover{background:#143f37;color:#fff;display:flex;align-items:center}
.covertext{position:relative;width:49%}.covertext h1{font-size:88px;margin:54px 0 5px}.covertext h2{color:#d7e7d5;font-size:37px}.covertext p{color:#c6ddd1}
.covermap{position:absolute;inset:0 0 0 51%;background:#c9d6c6 url(backup/network.png) center center / auto 100% no-repeat}.screen{height:430px;max-width:100%;object-fit:contain;display:block;margin:auto}
.pending{color:#973c26;padding:18px 0}a{color:#126652}
"""


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--browser',default=shutil.which('chromium') or shutil.which('google-chrome'))
    parser.add_argument('--team',type=Path,default=HERE/'team.json')
    args=parser.parse_args()
    evidence=json.loads((HERE/'evidence.json').read_text())
    replay=json.loads((HERE/'backup/junction.json').read_text())
    team=json.loads(args.team.read_text()) if args.team.exists() else {}
    slides=deck(team,evidence,replay)
    source=HERE/'defense.html'
    source.write_text('<!doctype html><meta charset="utf-8"><html lang="en"><title>Switchyard defense</title><style>'+CSS+'</style><body>'+''.join(slides)+'</body></html>')
    outfile=HERE/'Switchyard.PDF'
    subprocess.run(['node',str(HERE/'print.cjs'),str(source),str(outfile),args.browser or ''],
                   check=True,timeout=60)
    print(f'{len(slides)} slides: {outfile}')

if __name__=='__main__':
    main()

