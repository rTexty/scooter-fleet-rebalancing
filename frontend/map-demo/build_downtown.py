"""Rebuild the Downtown preset from four OSM map tiles and the missing footprint relation."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import xml.etree.ElementTree as ET

from build_footprints import extract_buildings
from build_scenarios import geographic_case, road_extract, road_graph

BASE = Path(__file__).resolve().parent
BOUNDS = (-74.016, 40.703, -73.997, 40.722)
SOURCES = [
    "https://api.openstreetmap.org/api/0.6/map?bbox=" + box for box in (
        "-74.016,40.703,-74.0065,40.7125", "-74.0065,40.703,-73.997,40.7125",
        "-74.016,40.7125,-74.0065,40.722", "-74.0065,40.7125,-73.997,40.722",
    )
] + ["https://api.openstreetmap.org/api/0.6/relation/3361084/full"]


def build(files):
    merged = ET.Element("osm")
    seen = set()
    provenance = []
    for path, url in zip(files, SOURCES):
        raw = path.read_bytes()
        provenance.append({"source": url, "sha256": hashlib.sha256(raw).hexdigest()})
        for item in ET.fromstring(raw):
            key = item.tag, item.get("id")
            if item.tag in {"node", "way", "relation"} and key not in seen:
                merged.append(item)
                seen.add(key)
    xml = ET.tostring(merged)
    roads = road_extract(xml)
    roads["bounds"] = list(BOUNDS)
    nodes, edges = road_graph(roads)
    original = BASE.parents[1] / "benchmarks/scenarios/medium_canal_bend_daytime.json"
    case = geographic_case(json.loads(original.read_text()), nodes, edges, BOUNDS)
    case.update(id="manhattan_downtown", title="Downtown Manhattan")
    case["geography"].update(sources=provenance, license=roads["license"], retrieved=datetime.now(timezone.utc).date().isoformat())
    buildings = extract_buildings(xml)
    for path, data in [(BASE / "scenarios/manhattan_downtown.json", case),
                       (BASE / "downtown-buildings.json", {"geography": case["geography"], "buildings": buildings})]:
        path.write_text(json.dumps(data, separators=(",", ":")) + "\n")
    print(f"{len(nodes)} junctions, {len(edges)} directed segments, {len(buildings)} footprints")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs=len(SOURCES), type=Path, help="Local XML files in SOURCES order")
    build(parser.parse_args().files)
