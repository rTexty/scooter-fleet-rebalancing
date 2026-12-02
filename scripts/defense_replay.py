"""Export a judge-readable record of the Canal junction incident using live engine calls."""
import argparse
import html
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.simulation import Simulation
from benchmarks.validator import validate


def capture():
    case = json.loads((ROOT / "benchmarks/scenarios/junction.json").read_text())
    baseline = Simulation(case, "hill").run()
    live = Simulation(case, "hill")
    start = live.snapshot()
    moving = live.step(1)
    incident = live.event("close", ["BD", "DB"])
    finish = live.run()
    baseline_metrics = validate(case, baseline["trace"])
    actual = validate(case, finish["trace"])
    if not all(row["valid"] and row["complete"] and row["deadline_ok"] for row in (baseline_metrics, actual)):
        raise ValueError(f"Junction did not validate: {actual}")
    if abs(actual["distance_km"] - 3.6) > 1e-8 or abs(actual["makespan_minutes"] - 6) > 1e-8:
        raise ValueError("Junction changed. Check the hand calculation before presenting.")
    return {"case": case["id"], "baseline": baseline_metrics, "observed": actual,
            "frames": [start, moving, incident, finish]}


def render(record):
    base, actual = record["baseline"], record["observed"]
    frames = record["frames"]
    event = frames[2]["incidents"][-1]
    timeline = []
    for row in frames[-1]["trace"]:
        actor = row.get("truck_id", "Dispatcher")
        if row["type"] == "service":
            action = f'{row["station_id"]} · pick up {row["pickup"]}, drop {row["drop"]}'
        elif row["type"] == "road":
            action = f'{row["kind"]} {", ".join(row["edge_ids"])}'
        else:
            action = f'{row["type"]} {row["edge_id"]}'
        timeline.append(f'<tr><td>{row["minute"]:g}</td><td>{html.escape(actor)}</td><td>{html.escape(action)}</td></tr>')
    return f"""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Switchyard · recorded incident</title><style>
*{{box-sizing:border-box}}body{{margin:0;background:#f4f3ea;color:#162e2d;font:18px/1.45 system-ui}}
main{{margin:auto;max-width:980px;padding:4vw}}h1{{font-size:clamp(36px,6vw,68px);line-height:1.04;margin:.25em 0}}
small{{text-transform:uppercase;letter-spacing:.1em}}table{{width:100%;border-collapse:collapse;background:white}}
td,th{{text-align:left;padding:.45em .7em;border-bottom:1px solid #d5dad4}}svg{{width:100%;height:auto;padding:12px;background:#e6ebe2;border-radius:4px}}
</style><main><small>Switchyard / Offline record</small><h1>A closure at Canal junction</h1>
<p>Recorded from the simulator. At minute 1, van v0 was halfway along AB with six scooters. The dispatcher closed BD in both directions.</p>
<svg viewBox="0 0 760 210" role="img" aria-label="Actual route from Canal homes via B and C to East campus. Road BD was closed.">
<g fill="none" stroke-width="8"><path d="M75 132H295L456 45L665 132" stroke="#177d69"/><path d="M295 132H665" stroke="#bd573a" stroke-dasharray="14 9"/></g>
<g fill="#183c38" font-family="system-ui" font-size="21"><text x="35" y="175">A / Homes</text><text x="277" y="175">B</text><text x="458" y="29">C</text><text x="614" y="175">D / Campus</text></g></svg>
<p>The detour increased fleet distance from <b>{base["distance_km"]:.1f} to {actual["distance_km"]:.1f} km</b>. The final van finished at <b>{actual["makespan_minutes"]:g} min</b>, compared with {base["makespan_minutes"]:g} min on the open network. The event handler recorded {event["latency_ms"]:.2f} ms on this run.</p>
<h2>Executed actions</h2><table><thead><tr><th>Minute</th><th>Actor</th><th>Action</th></tr></thead><tbody>{''.join(timeline)}</tbody></table>
<p>Independent replay confirmed all inventories reached target and all vans finished empty.</p></main></html>"""


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "presentation/backup")
    dest = parser.parse_args().out
    dest.mkdir(parents=True, exist_ok=True)
    data = capture()
    (dest / "junction.json").write_text(json.dumps(data, indent=2) + "\n")
    (dest / "junction.html").write_text(render(data))
    print(dest / "junction.html")

