"""Author stations at geographic points and attach service to actual road edges."""
import copy
import hashlib
import json
import math
import re

SCALE = (111_195 * math.cos(math.radians(40.7115)), 111_195)
PERIODS = ("morning", "daytime", "evening", "night")


def meters(a, b):
    return math.hypot((a[0] - b[0]) * SCALE[0], (a[1] - b[1]) * SCALE[1])


def project(point, a, b):
    dx, dy = (b[0] - a[0]) * SCALE[0], (b[1] - a[1]) * SCALE[1]
    length = dx * dx + dy * dy
    t = max(0, min(1, (((point[0] - a[0]) * SCALE[0] * dx + (point[1] - a[1]) * SCALE[1] * dy) / length))) if length else 0
    return [a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])], t


def in_ring(point, ring):
    x, y = point
    result = False
    for a, b in zip(ring, ring[1:]):
        if meters(point, project(point, a, b)[0]) < .001:
            return False
        if (a[1] > y) != (b[1] > y) and x < (b[0] - a[0]) * (y - a[1]) / (b[1] - a[1]) + a[0]:
            result = not result
    return result


def inside(point, rings):
    return in_ring(point, rings[0]) and not any(in_ring(point, hole) for hole in rings[1:])


def blocked(a, b, buildings):
    """Whether the access segment crosses any footprint interior (courtyards excluded)."""
    x, y = b[0] - a[0], b[1] - a[1]
    for building in buildings:
        outer = building["rings"][0]
        if (max(p[0] for p in outer) < min(a[0], b[0]) or min(p[0] for p in outer) > max(a[0], b[0])
                or max(p[1] for p in outer) < min(a[1], b[1]) or min(p[1] for p in outer) > max(a[1], b[1])):
            continue
        cuts = [0, 1]
        for ring in building["rings"]:
            for c, d in zip(ring, ring[1:]):
                u, v = d[0] - c[0], d[1] - c[1]
                det = x * v - y * u
                if abs(det) < 1e-18:
                    continue
                t = ((c[0] - a[0]) * v - (c[1] - a[1]) * u) / det
                s = ((c[0] - a[0]) * y - (c[1] - a[1]) * x) / det
                if 0 < t < 1 and 0 <= s <= 1:
                    cuts.append(t)
        cuts.sort()
        if any(inside([a[0] + x * (lo + hi) / 2, a[1] + y * (lo + hi) / 2], building["rings"]) for lo, hi in zip(cuts, cuts[1:])):
            return True
    return False


def validate_coordinate(case, point):
    if not isinstance(point, list) or len(point) != 2 or any(isinstance(v, bool) or not isinstance(v, (int, float)) or isinstance(v, float) and not math.isfinite(v) for v in point):
        raise ValueError("Coordinates must be two finite numbers")
    west, south, east, north = case["geography"]["bounds"]
    if not west <= point[0] <= east or not south <= point[1] <= north:
        raise ValueError("Place points inside the supported Lower Manhattan area")


def approach(case, point, buildings):
    validate_coordinate(case, point)
    containing = [b for b in buildings if inside(point, b["rings"])]
    faces = [(point, None)]
    if containing:
        faces = [(project(point, a, b)[0], building["id"]) for building in containing for a, b in zip(building["rings"][0], building["rings"][0][1:])]
        faces.sort(key=lambda item: meters(point, item[0]))
    for facade, building_id in faces:
        candidates = []
        for edge in case["edges"]:
            path = edge["geometry"]
            for index, (a, b) in enumerate(zip(path, path[1:])):
                coordinate, t = project(facade, a, b)
                distance = meters(facade, coordinate)
                if distance <= 250:
                    candidates.append((distance, edge["id"], index, t, coordinate, edge.get("name", "Road")))
        for distance, edge_id, index, t, coordinate, name in sorted(candidates):
            if not blocked(facade, coordinate, buildings):
                return dict(coordinate=coordinate, edge_id=edge_id, segment=index, fraction=t,
                            street=name, building_id=building_id, facade=facade if building_id else None,
                            access_m=round(distance + meters(point, facade), 1))
    raise ValueError("No unobstructed road-side approach within 250 m; choose a point closer to an accessible street")


def split_at(case, access, index):
    point = access["coordinate"]
    selected = next(e for e in case["edges"] if e["id"] == access["edge_id"])
    existing = next((n for n in case["nodes"] if n["id"] in (selected["from"], selected["to"]) and meters(point, [n["longitude"], n["latitude"]]) < .02), None)
    if existing:
        return existing["id"]
    node_id = f"access_{index}"
    first = case["nodes"][0]
    case["nodes"].append(dict(id=node_id, longitude=point[0], latitude=point[1],
                              x_km=first["x_km"] + (point[0] - first["longitude"]) * SCALE[0] / 1000,
                              y_km=first["y_km"] + (point[1] - first["latitude"]) * SCALE[1] / 1000))
    edges = []
    for edge in case["edges"]:
        path = edge["geometry"]
        # Only the selected physical street and its exact reverse are split, never a crossing overpass.
        if path != selected["geometry"] and path != selected["geometry"][::-1]:
            edges.append(edge)
            continue
        choices = [(meters(point, project(point, a, b)[0]), i) for i, (a, b) in enumerate(zip(path, path[1:]))]
        _, part = min(choices)
        left, right = path[:part + 1] + [point], [point] + path[part + 1:]
        left = [p for i, p in enumerate(left) if not i or meters(p, left[i - 1]) > .001]
        right = [p for i, p in enumerate(right) if not i or meters(p, right[i - 1]) > .001]
        lengths = [sum(meters(a, b) for a, b in zip(p, p[1:])) for p in (left, right)]
        ratio = lengths[0] / sum(lengths)
        for suffix, start, end, geometry, fraction in [("a", edge["from"], node_id, left, ratio), ("b", node_id, edge["to"], right, 1 - ratio)]:
            edges.append({**edge, "id": f"{edge['id']}_{index}{suffix}", "source_edge_id": edge.get("source_edge_id", edge["id"]),
                          "from": start, "to": end, "geometry": geometry, "distance_km": edge["distance_km"] * fraction,
                          "travel_minutes": {p: v * fraction for p, v in edge["travel_minutes"].items()}})
    case["edges"] = edges
    return node_id


def build_layout(base, points, buildings, period):
    if period not in PERIODS:
        raise ValueError("Unknown time period")
    if not isinstance(points, list) or not 1 <= len(points) <= 50:
        raise ValueError("A layout needs between 1 and 50 points")
    seen = set()
    for p in points:
        if not isinstance(p, dict) or set(p) != {"id", "longitude", "latitude", "available", "target"}:
            raise ValueError("Each point needs id, longitude, latitude, available and target")
        if not isinstance(p["id"], str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,60}", p["id"]) or p["id"] in seen:
            raise ValueError("Point IDs must be unique simple names")
        seen.add(p["id"])
        for key in ("available", "target"):
            if type(p[key]) is not int or not 0 <= p[key] <= 1000:
                raise ValueError("Scooter quantities must be whole numbers from 0 to 1000")
        validate_coordinate(base, [p["longitude"], p["latitude"]])
    if sum(p["available"] - p["target"] for p in points) + sum(t["initial_load"] for t in base["trucks"]) != 0:
        raise ValueError("Inventory must balance: total scooters now, including vans, must equal total wanted")
    case = copy.deepcopy(base)
    case.pop("target_profiles", None)
    case.update(id="custom_layout", title="Your points · Lower Manhattan", period=period, events=[], stations=[], layout_base=base["id"])
    case["layout_revision"] = hashlib.sha256(json.dumps([base["id"], points], sort_keys=True).encode()).hexdigest()
    for i, p in enumerate(points):
        access = approach(case, [p["longitude"], p["latitude"]], buildings)
        node_id = split_at(case, access, i)
        public_access = {k: v for k, v in access.items() if k not in {"edge_id", "segment", "fraction"}}
        case["stations"].append({**p, "node_id": node_id, "kind": "custom", "name": f"Point {i + 1} · {access['street']}", "access": public_access})
    return case
