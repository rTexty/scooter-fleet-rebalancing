"""Build geographic variants from a pinned OSM extract and existing fleet scenarios.

No network access at runtime. OSM is geographic evidence; fleet demand, station
placement and period speeds are simulation inputs, not measured NYC telemetry.
"""
import argparse
import hashlib
import json
import math
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
import xml.etree.ElementTree as ET

BOUNDS = (-74.012, 40.707, -74.000, 40.716)
PERIODS = ("morning", "daytime", "evening", "night")
HIGHWAYS = {"primary", "secondary", "tertiary", "residential", "unclassified", "living_street"}


def distance(a, b):
    lat1, lat2 = math.radians(a[1]), math.radians(b[1])
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(math.radians(b[0] - a[0]) / 2) ** 2
    return 6371.0088 * 2 * math.asin(min(1, math.sqrt(h)))


def road_extract(xml):
    root = ET.fromstring(xml)
    coordinates = {n.attrib["id"]: [float(n.attrib["lon"]), float(n.attrib["lat"])] for n in root.findall("node")}
    ways = []
    for way in root.findall("way"):
        tags = {tag.attrib["k"]: tag.attrib["v"] for tag in way.findall("tag")}
        if tags.get("highway") not in HIGHWAYS:
            continue
        if any(tags.get(key) in {"no", "private"} for key in ("access", "vehicle", "motor_vehicle")):
            continue
        refs = [node.attrib["ref"] for node in way.findall("nd")]
        if all(ref in coordinates for ref in refs):
            ways.append({"id": way.attrib["id"], "nodes": refs, "geometry": [coordinates[ref] for ref in refs],
                         "tags": {k: v for k, v in tags.items() if k in {"name", "highway", "oneway", "junction", "access", "vehicle", "motor_vehicle"}}})
    return {"bounds": list(BOUNDS), "ways": ways,
            "source": "https://api.openstreetmap.org/api/0.6/map?bbox=-74.012,40.707,-74.000,40.716",
            "copyright": "OpenStreetMap contributors", "license": "https://opendatacommons.org/licenses/odbl/1-0/",
            "retrieved": datetime.now(timezone.utc).date().isoformat(), "raw_sha256": hashlib.sha256(xml).hexdigest()}


def strongly_connected(edges):
    forward, reverse = defaultdict(list), defaultdict(list)
    for edge in edges:
        forward[edge["from"]].append(edge["to"])
        reverse[edge["to"]].append(edge["from"])
    def reachable(start, graph):
        seen, pending = set(), [start]
        while pending:
            node = pending.pop()
            if node not in seen:
                seen.add(node)
                pending.extend(graph[node])
        return seen
    unseen, largest = set(forward) | set(reverse), set()
    while unseen:
        start = min(unseen)
        component = reachable(start, forward) & reachable(start, reverse)
        unseen -= component
        if len(component) > len(largest):
            largest = component
    return largest


def road_graph(extract):
    ways = extract["ways"]
    counts = Counter(node for way in ways for node in set(way["nodes"]))
    coordinates = {node: point for way in ways for node, point in zip(way["nodes"], way["geometry"])}
    west, south, east, north = extract["bounds"]
    inside = lambda p: west <= p[0] <= east and south <= p[1] <= north
    edges = []
    for way in ways:
        segment = []
        for index, node in enumerate(way["nodes"]):
            if not inside(coordinates[node]):
                segment = []
                continue
            segment.append(node)
            if len(segment) < 2 or (counts[node] < 2 and index != len(way["nodes"]) - 1):
                continue
            path = [coordinates[ref] for ref in segment]
            km = sum(distance(a, b) for a, b in zip(path, path[1:]))
            one_way = way["tags"].get("oneway", "yes" if way["tags"].get("junction") == "roundabout" else "no")
            directions = [False] if one_way in {"yes", "1", "true"} else [True] if one_way == "-1" else [False, True]
            if km > 0 and segment[0] != node:
                for reverse in directions:
                    ordered = list(reversed(segment)) if reverse else segment
                    edges.append({"id": f"w{way['id']}_{index}_{int(reverse)}", "from": ordered[0], "to": ordered[-1],
                                  "distance_km": km, "geometry": [coordinates[ref] for ref in ordered],
                                  "name": way["tags"].get("name", "Unnamed street"), "osm_way_id": way["id"]})
            segment = [node]
    retained = strongly_connected(edges)
    nodes = [{"id": node, "longitude": coordinates[node][0], "latitude": coordinates[node][1],
              "x_km": distance([west, south], [coordinates[node][0], south]),
              "y_km": distance([west, south], [west, coordinates[node][1]])} for node in sorted(retained)]
    return nodes, [edge for edge in edges if edge["from"] in retained and edge["to"] in retained]


def geographic_case(source, nodes, edges, bounds=BOUNDS):
    originals = {node["id"]: node for node in source["nodes"]}
    xs, ys = [n["x_km"] for n in originals.values()], [n["y_km"] for n in originals.values()]
    west, south, east, north = bounds
    needed = sorted({s["node_id"] for s in source["stations"]} | {t["start_node_id"] for t in source["trucks"]})
    mapping, used = {}, set()
    for node in needed:
        old = originals[node]
        point = [west + (east - west) * (.08 + .84 * (old["x_km"] - min(xs)) / (max(xs) - min(xs) or 1)),
                 south + (north - south) * (.08 + .84 * (old["y_km"] - min(ys)) / (max(ys) - min(ys) or 1))]
        best = min((n for n in nodes if n["id"] not in used), key=lambda n: distance(point, [n["longitude"], n["latitude"]]))
        mapping[node] = best["id"]
        used.add(best["id"])
    rates = {period: sum(e["travel_minutes"][period] for e in source["edges"]) / sum(e["distance_km"] for e in source["edges"]) for period in PERIODS}
    names = defaultdict(set)
    for edge in edges:
        names[edge["from"]].add(edge["name"])
        names[edge["to"]].add(edge["name"])
    stations = [{**s, "node_id": mapping[s["node_id"]], "source_name": s.get("name", s["id"]),
                 "name": " / ".join(sorted(names[mapping[s["node_id"]]]))} for s in source["stations"]]
    return {**source, "id": f"manhattan_{source['difficulty']}", "title": f"Lower Manhattan · {len(source['trucks'])} vans",
            "nodes": nodes, "edges": [{**e, "travel_minutes": {p: e["distance_km"] * rates[p] for p in PERIODS}} for e in edges],
            "stations": stations, "trucks": [{**t, "start_node_id": mapping[t["start_node_id"]]} for t in source["trucks"]], "events": [],
            "geography": {"crs": "EPSG:4326", "source": "OpenStreetMap", "bounds": list(bounds)},
            "origin": {"type": "geographic_simulation", "source_scenario": source["id"], "source_sha256": hashlib.sha256(json.dumps(source, sort_keys=True).encode()).hexdigest(),
                       "note": "Actual OSM roads; authored fleet demand preserved from Switchyard. Stations are placed at road junctions; travel rates are modeled, not measured NYC traffic.",
                       "period_minutes_per_km": rates}, "distance_model": "OSM_geometry", "synthetic": True}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--xml", type=Path, help="Original OSM API XML; omit to reuse pinned road extract")
    parser.add_argument("--backend", type=Path, required=True)
    args = parser.parse_args()
    base = Path(__file__).resolve().parent
    extract_file = base / "osm-roads.json"
    if args.xml:
        extract_file.write_text(json.dumps(road_extract(args.xml.read_bytes()), separators=(",", ":")) + "\n")
    extract = json.loads(extract_file.read_text())
    nodes, edges = road_graph(extract)
    (base / "scenarios").mkdir(exist_ok=True)
    for name in ("easy_mill_district_morning", "medium_canal_bend_daytime", "hard_volga_heights_evening"):
        source = json.loads((args.backend / "benchmarks" / "scenarios" / f"{name}.json").read_text())
        case = geographic_case(source, nodes, edges)
        (base / "scenarios" / f"{case['id']}.json").write_text(json.dumps(case, separators=(",", ":")) + "\n")
        print(case["id"], len(nodes), "junctions", len(edges), "directed roads", len(case["stations"]), "stations")
