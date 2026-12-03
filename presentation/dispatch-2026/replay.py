"""Re-run the Church Street benchmark shown on slide 6 from any working directory."""
import json
import sys
from pathlib import Path

FOLDER = Path(__file__).resolve().parent
ROOT = FOLDER.parents[1]
sys.path.insert(0, str(ROOT))

from backend.simulation import Simulation
from benchmarks.validator import validate


def main():
    reference = json.loads((FOLDER / "evidence/church-street.json").read_text())
    case = json.loads((ROOT / "frontend/map-demo/scenarios/manhattan_easy.json").read_text())
    settings = {key: reference[key] for key in ("algorithm", "seed", "budget")}
    edge = reference["closed_edge"]
    normal = Simulation(case, **settings).run()
    incident = Simulation(case, **settings)
    before = incident.step(reference["at_minute"])
    after = incident.event("close", [edge])
    assert before["inventory"] == after["inventory"]
    assert before["trace"] == after["trace"][:len(before["trace"])]
    for left, right in zip(before["vehicles"], after["vehicles"]):
        for key in ("id", "load", "node", "edge_id", "progress", "eta"):
            assert left[key] == right[key], f"{left['id']} changed {key} at closure"
    assert edge in before["routes"][0]["stops"][0]["edge_ids"]
    assert edge not in after["routes"][0]["stops"][0]["edge_ids"]
    final = incident.run()
    assert not any(e["type"] == "enter" and e["edge_id"] == edge and
                   e["minute"] >= reference["at_minute"] for e in final["trace"])
    print(f"Church Street closed at minute {before['minute']:.2f}. "
          f"Van 01 kept {after['vehicles'][0]['load']} scooters on its entered road.")
    for key, snapshot in (("control", normal), ("incident", final)):
        replay = validate(case, snapshot["trace"])
        assert replay == reference[key], f"{key} replay differs from saved evidence"
        assert replay["valid"] and replay["complete"] and replay["deadline_ok"]
        print(f"{key:8} {replay['distance_km']:.2f} km   "
              f"{replay['makespan_minutes']:.2f} min   remaining {replay['remaining']}")
    change = after["incidents"][-1]
    print(f"Path repair: {change['mode']}. Measured replanning time: {change['latency_ms']:.2f} ms.")


if __name__ == "__main__":
    main()
