"""Generate the original Switchyard benchmarks_v2 scenario corpus.

The networks in this module are hand-designed schematic cities, not copies of
any external benchmark or map.  The layout coordinates are schematic kilometres
chosen for readability: curved rows, interrupted grids, diagonal lanes and a
small number of faster arterials create irregular but legible urban blocks.
Generation is deterministic, so the checked-in JSON files can be regenerated
and compared byte-for-byte.

Usage::

    python3 -m benchmarks.generate --check
    python3 -m benchmarks.generate --out benchmarks/scenarios
"""

from __future__ import annotations

import argparse
import copy
import json
import math
import random
import sys
from pathlib import Path
from typing import Iterable, Mapping, Sequence

PERIODS = ("morning", "daytime", "evening", "night")
WINDOW_MINUTES = {"morning": 180, "daytime": 420, "evening": 300, "night": 540}
GENERATOR_VERSION = 1

# Free-flow speeds are km/min.  Period values are multipliers on travel time,
# not speed, so values above one represent congestion.
KIND_SPEED_KM_MIN = {
    "arterial": 0.58,
    "bridge": 0.52,
    "collector": 0.45,
    "local": 0.34,
    "lane": 0.27,
}

PERIOD_KIND_FACTOR = {
    "morning": {"arterial": 1.48, "bridge": 1.55, "collector": 1.28, "local": 1.14, "lane": 1.08},
    "daytime": {"arterial": 1.0, "bridge": 1.0, "collector": 1.0, "local": 1.0, "lane": 1.0},
    "evening": {"arterial": 1.58, "bridge": 1.62, "collector": 1.35, "local": 1.16, "lane": 1.1},
    "night": {"arterial": 0.76, "bridge": 0.78, "collector": 0.82, "local": 0.88, "lane": 0.92},
}


def edge_id(source: str, target: str) -> str:
    return f"{source}_{target}"


def directed_pair(source: str, target: str) -> list[str]:
    return [edge_id(source, target), edge_id(target, source)]


def rounded(value: float) -> float:
    result = round(float(value), 3)
    return 0.0 if result == -0.0 else result


def node(node_id: str, x_km: float, y_km: float, district: str | None = None) -> dict:
    value = {"id": node_id, "x_km": rounded(x_km), "y_km": rounded(y_km)}
    if district:
        value["district"] = district
    return value


def station(station_id: str, name: str, kind: str, node_id: str, available: int, target: int) -> dict:
    return {
        "id": station_id,
        "name": name,
        "kind": kind,
        "node_id": node_id,
        "available": int(available),
        "target": int(target),
    }


def truck(truck_id: str, start_node_id: str) -> dict:
    return {"id": truck_id, "start_node_id": start_node_id, "capacity": 10, "initial_load": 0}


def link(
    source: str,
    target: str,
    kind: str,
    name: str,
    *,
    major: bool = False,
    directed: Sequence[tuple[str, str]] | None = None,
    period_extra: Mapping[str, float] | None = None,
    curvature: float | None = None,
) -> dict:
    return {
        "a": source,
        "b": target,
        "kind": kind,
        "name": name,
        "major": major,
        "directed": list(directed) if directed is not None else None,
        "period_extra": dict(period_extra or {}),
        "curvature": curvature,
    }


def chain(ids: Sequence[str], kind: str, name: str, **kwargs) -> list[dict]:
    return [link(a, b, kind, name, **kwargs) for a, b in zip(ids, ids[1:])]


def _travel_minutes(distance_km: float, kind: str, seed: int, directed_edge_id: str, period_extra: Mapping[str, float]) -> dict:
    if kind not in KIND_SPEED_KM_MIN:
        raise ValueError(f"unknown street kind {kind!r}")
    profile = {}
    jitter_source = random.Random(f"travel:{seed}:{directed_edge_id}")
    for period in PERIODS:
        free_flow = distance_km / KIND_SPEED_KM_MIN[kind]
        jitter = 0.94 + jitter_source.random() * 0.12
        extra = float(period_extra.get(period, 1.0))
        profile[period] = rounded(max(0.05, free_flow * PERIOD_KIND_FACTOR[period][kind] * jitter * extra))
    return profile


def make_edges(nodes: Sequence[dict], links: Sequence[dict], seed: int) -> list[dict]:
    positions = {item["id"]: (float(item["x_km"]), float(item["y_km"])) for item in nodes}
    edges: list[dict] = []
    seen_pairs: set[tuple[str, str]] = set()
    for item in links:
        a, b = item["a"], item["b"]
        if (a, b) in seen_pairs or (b, a) in seen_pairs:
            raise ValueError(f"duplicate physical link {a}-{b}")
        seen_pairs.add((a, b))
        if a not in positions or b not in positions:
            raise ValueError(f"street {item['name']!r} references an unknown node")
        ax, ay = positions[a]
        bx, by = positions[b]
        geometric = math.hypot(ax - bx, ay - by)
        if geometric <= 0:
            raise ValueError(f"zero-length link {a}-{b}")
        if item.get("curvature") is not None:
            curve = float(item["curvature"])
        else:
            curve = 1.02 + random.Random(f"curve:{seed}:{a}:{b}").random() * 0.09
        distance = rounded(max(0.05, geometric * curve))
        directions = item["directed"] or [(a, b), (b, a)]
        for source, target in directions:
            if {source, target} != {a, b}:
                raise ValueError(f"directed link end {source}->{target} does not belong to {a}-{b}")
            directed_id = edge_id(source, target)
            edge = {
                "id": directed_id,
                "from": source,
                "to": target,
                "distance_km": distance,
                "travel_minutes": _travel_minutes(distance, item["kind"], seed, directed_id, item["period_extra"]),
                "name": item["name"],
                "kind": item["kind"],
            }
            if item.get("major"):
                edge["major"] = True
            edges.append(edge)
    return edges


def make_case(
    case_id: str,
    *,
    title: str,
    difficulty: str,
    period: str,
    seed: int,
    nodes: Sequence[dict],
    links: Sequence[dict],
    stations: Sequence[dict],
    trucks: Sequence[dict],
    events: Sequence[dict] = (),
    deadline_minutes: float | None = None,
    geography: Mapping | None = None,
    stress: Mapping | None = None,
) -> dict:
    if period not in PERIODS:
        raise ValueError(f"unknown period {period!r}")
    case = {
        "version": 2,
        "id": case_id,
        "title": title,
        "difficulty": difficulty,
        "period": period,
        "day_type": "weekday",
        "synthetic": True,
        "distance_model": "weighted_graph",
        "seed": int(seed),
        "deadline_minutes": rounded(deadline_minutes if deadline_minutes is not None else WINDOW_MINUTES[period]),
        "nodes": copy.deepcopy(list(nodes)),
        "edges": make_edges(nodes, links, seed),
        "stations": copy.deepcopy(list(stations)),
        "trucks": copy.deepcopy(list(trucks)),
        "events": copy.deepcopy(list(events)),
        "origin": {
            "type": "original",
            "generator": "benchmarks/generate.py",
            "generator_version": GENERATOR_VERSION,
            "note": "Original schematic urban network authored for Switchyard; not derived from external benchmark files or map data.",
        },
    }
    if geography:
        case["geography"] = copy.deepcopy(dict(geography))
    if stress:
        case["stress"] = copy.deepcopy(dict(stress))
    return case


def easy_mill_district() -> dict:
    nodes = [
        node("e01", 0.0, 0.2, "west mills"),
        node("e02", 0.75, 0.1, "west mills"),
        node("e03", 1.55, 0.25, "mill core"),
        node("e04", 2.45, 0.05, "mill core"),
        node("e05", 3.25, 0.3, "east gate"),
        node("e06", 0.15, 0.95, "west canal"),
        node("e07", 0.85, 0.85, "west canal"),
        node("e08", 1.65, 1.0, "canal core"),
        node("e09", 2.55, 0.85, "canal core"),
        node("e10", 3.4, 1.05, "east canal"),
        node("e11", 0.0, 1.75, "north terrace"),
        node("e12", 0.95, 1.65, "north terrace"),
        node("e13", 1.8, 1.85, "campus terrace"),
        node("e14", 2.75, 1.65, "north terrace"),
        node("e15", 3.55, 1.9, "east terrace"),
        node("e16", 1.0, 2.45, "campus hill"),
    ]
    links = []
    links += chain(("e01", "e02", "e03", "e04", "e05"), "collector", "Mill Lane")
    links += chain(("e06", "e07", "e08", "e09", "e10"), "collector", "Canal Walk")
    links += chain(("e11", "e12", "e13", "e14", "e15"), "local", "Garden Row")
    for a, b, name in (
        ("e01", "e06", "Orchard Stair"),
        ("e06", "e11", "Orchard Stair"),
        ("e02", "e07", "Baker Rise"),
        ("e07", "e12", "Baker Rise"),
        ("e03", "e08", "Tramline Avenue"),
        ("e08", "e13", "Tramline Avenue"),
        ("e04", "e09", "Foundry Cross"),
        ("e09", "e14", "Foundry Cross"),
        ("e05", "e10", "Eastgate Rise"),
        ("e10", "e15", "Eastgate Rise"),
    ):
        kind = "collector" if name in {"Tramline Avenue", "Foundry Cross"} else "local"
        links.append(link(a, b, kind, name))
    for a, b in (("e02", "e06"), ("e03", "e07"), ("e07", "e11"), ("e09", "e13"), ("e10", "e14")):
        links.append(link(a, b, "lane", "Weavers Cut"))
    links.append(link("e12", "e16", "local", "Campus Steps"))
    links.append(link("e13", "e16", "local", "Campus Steps"))

    stations = [
        station("flour_homes", "Flour Mill Homes", "residential", "e01", 42, 24),
        station("tram_stop", "Old Tram Stop", "transit", "e06", 26, 16),
        station("market_hall", "Mill Market Hall", "retail", "e08", 18, 24),
        station("technopark", "Technopark Gate", "office", "e13", 12, 26),
        station("mill_square", "Mill Square", "mixed", "e09", 20, 20),
        station("north_campus", "North Campus Court", "university", "e16", 12, 20),
        station("river_flats", "Riverbend Flats", "residential", "e15", 20, 20),
    ]
    return make_case(
        "easy_mill_district_morning",
        title="Mill District morning commute",
        difficulty="easy",
        period="morning",
        seed=101,
        nodes=nodes,
        links=links,
        stations=stations,
        trucks=[truck("van_01", "e01"), truck("van_02", "e06")],
        geography={
            "inspiration": "a compact mill town arranged around a canal terrace",
            "waterway": {"name": "Mill Canal", "points": [[-0.1, 0.72], [1.5, 0.78], [3.55, 0.9]]},
        },
    )


def medium_canal_bend() -> dict:
    rows = [
        ("m01", 0.25, 3.45), ("m02", 1.05, 3.70), ("m03", 2.05, 3.48), ("m04", 3.15, 3.66), ("m05", 4.35, 3.40),
        ("m06", 0.00, 2.75), ("m07", 0.90, 2.62), ("m08", 1.82, 2.78), ("m09", 2.90, 2.60), ("m10", 3.95, 2.75), ("m11", 5.00, 2.82),
        ("m12", 0.18, 1.90), ("m13", 1.02, 2.02), ("m14", 1.83, 1.86), ("m15", 2.78, 1.98), ("m16", 3.78, 1.82), ("m17", 4.82, 1.94),
        ("m18", 0.00, 1.06), ("m19", 0.92, 0.98), ("m20", 1.82, 1.15), ("m21", 2.72, 1.00), ("m22", 3.78, 1.12), ("m23", 4.92, 1.00),
        ("m24", 0.18, 0.10), ("m25", 1.10, 0.24), ("m26", 2.02, 0.02), ("m27", 2.95, 0.20), ("m28", 3.95, 0.05), ("m29", 4.95, 0.28),
    ]
    district_by_row = ["university ridge", "north slope", "canal centre", "south bank", "garden suburbs"]
    nodes = []
    for index, (node_id, x, y) in enumerate(rows):
        row = 0 if index < 5 else 1 if index < 11 else 2 if index < 17 else 3 if index < 23 else 4
        nodes.append(node(node_id, x, y, district_by_row[row]))
    nodes.append(node("m30", 2.38, 4.30, "university ridge"))

    links = []
    links += chain(("m01", "m02", "m03", "m04", "m05"), "collector", "Ridge Crescent")
    links += chain(("m06", "m07", "m08", "m09", "m10", "m11"), "collector", "North Terrace")
    central = chain(("m12", "m13", "m14", "m15", "m16", "m17"), "arterial", "Canal Bend Boulevard")
    for item in central:
        if {item["a"], item["b"]} == {"m14", "m15"}:
            item["major"] = True
    links += central
    links += chain(("m18", "m19", "m20", "m21", "m22", "m23"), "collector", "South Bank Road")
    links += chain(("m24", "m25", "m26", "m27", "m28", "m29"), "local", "Garden Row")

    verticals = (
        ("m01", "m06", "West Ridge Steps"), ("m02", "m07", "Campus Hill"), ("m03", "m08", "Science Hill"),
        ("m04", "m09", "Park Hill"), ("m05", "m10", "Northgate Hill"),
        ("m06", "m12", "River Stair"), ("m07", "m13", "Old Ferry Hill"), ("m08", "m14", "Archive Hill"),
        ("m09", "m15", "Exchange Hill"), ("m10", "m16", "Market Hill"), ("m11", "m17", "Eastgate Hill"),
        ("m12", "m18", "River Stair"), ("m13", "m19", "Boatyard Lane"), ("m14", "m20", "Archive Hill"),
        ("m15", "m21", "Exchange Hill"), ("m16", "m22", "Stadium Hill"), ("m17", "m23", "Eastgate Hill"),
        ("m18", "m24", "Orchard Steps"), ("m19", "m25", "Boatyard Lane"), ("m20", "m26", "Millers Lane"),
        ("m21", "m27", "Clinic Lane"), ("m22", "m28", "Stadium Hill"), ("m23", "m29", "East Orchard"),
    )
    for a, b, name in verticals:
        kind = "collector" if "Hill" in name else "local"
        links.append(link(a, b, kind, name))

    diagonals = (
        ("m01", "m07", "Chestnut Cut"), ("m02", "m08", "Campus Cut"), ("m04", "m10", "Park Diagonal"),
        ("m07", "m12", "Ferry Cut"), ("m13", "m20", "Boatwright Diagonal"), ("m15", "m22", "Exchange Diagonal"),
        ("m16", "m23", "East Market Cut"), ("m19", "m26", "Orchard Cut"), ("m21", "m28", "Clinic Diagonal"),
    )
    for a, b, name in diagonals:
        links.append(link(a, b, "lane", name))
    links.append(link("m03", "m30", "local", "University Loop"))
    links.append(link("m30", "m04", "local", "University Loop"))

    stations = [
        station("campus_gate", "Campus Gate Steps", "university", "m02", 10, 24),
        station("science_park", "Science Park Terrace", "office", "m30", 8, 16),
        station("north_market", "North Market Hall", "retail", "m10", 8, 13),
        station("old_town", "Old Town Exchange", "mixed", "m14", 32, 18),
        station("river_terminal", "River Ferry Terminal", "transit", "m12", 28, 14),
        station("west_homes", "West Bank Homes", "residential", "m18", 34, 20),
        station("south_homes", "South Garden Homes", "residential", "m25", 30, 18),
        station("east_business", "East Business Quay", "business", "m16", 9, 21),
        station("stadium_gate", "Stadium Gate Plaza", "leisure", "m22", 12, 20),
        station("hospital_hill", "Hospital Hill Entrance", "civic", "m28", 9, 16),
    ]
    events = [{"at_minute": 4.0, "edge_ids": directed_pair("m14", "m15"), "reason": "scheduled emergency closure of the central boulevard span"}]
    return make_case(
        "medium_canal_bend_daytime",
        title="Canal Bend daytime redistribution",
        difficulty="medium",
        period="daytime",
        seed=202,
        nodes=nodes,
        links=links,
        stations=stations,
        trucks=[truck("van_01", "m12"), truck("van_02", "m24"), truck("van_03", "m17")],
        events=events,
        geography={
            "inspiration": "a university city bending around a canal, with dense central blocks and quieter garden suburbs",
            "waterway": {
                "name": "Bend Canal",
                "points": [[-0.2, 1.55], [0.8, 1.62], [1.8, 1.5], [2.8, 1.62], [3.9, 1.48], [5.2, 1.58]],
            },
            "major_road": {"name": "Canal Bend Boulevard", "closed_span": directed_pair("m14", "m15")},
        },
    )


def hard_volga_heights() -> dict:
    seed = 303
    rng = random.Random(f"layout:{seed}")
    nodes = []
    for row in range(5):
        for col in range(8):
            x = 0.2 + col * 0.78 + (0.12 if row % 2 else 0.0) + 0.12 * math.sin(row * 1.3 + col * 0.7) + rng.uniform(-0.07, 0.07)
            y = 0.2 + row * 0.82 + 0.1 * math.sin(col * 0.9 + row) + rng.uniform(-0.05, 0.05)
            district = "west terraces" if col < 3 else "central heights" if col < 6 else "east quays"
            if row == 0:
                district = "lower gardens" if col < 4 else "south quays"
            if row == 4:
                district = "ridge estates"
            nodes.append(node(f"h{row}{col}", x, y, district))
    ridge = [
        node("hr0", 0.05, 4.18, "north ridge"),
        node("hr1", 1.45, 4.35, "north ridge"),
        node("hr2", 2.85, 4.18, "north ridge"),
        node("hr3", 4.25, 4.32, "north ridge"),
        node("hr4", 5.55, 4.08, "north ridge"),
    ]
    nodes.extend(ridge)

    row_names = ["Lower Promenade", "Garden Arcade", "Central Spine", "High Terrace", "Ridge Approach"]
    links = []
    for row in range(5):
        kind = "arterial" if row == 2 else "collector" if row in (1, 3) else "local"
        links += chain(tuple(f"h{row}{col}" for col in range(8)), kind, row_names[row])
    for item in links:
        if item["name"] == "Central Spine" and {item["a"], item["b"]} == {"h23", "h24"}:
            item["major"] = True

    avenue_names = ["Avalon Avenue", "Millwright Avenue", "Ferry Avenue", "Market Avenue", "Civic Avenue", "Hospital Avenue", "Quay Avenue", "Eastwatch Avenue"]
    for col in range(8):
        for row in range(4):
            # Keep one continuous spine and remove a deterministic minority of the
            # other cross-links so blocks differ in size without disconnecting rows.
            if col != 3 and rng.random() < 0.22:
                continue
            kind = "collector" if col in (2, 3, 5) else "local"
            links.append(link(f"h{row}{col}", f"h{row + 1}{col}", kind, avenue_names[col]))

    for row in range(4):
        for col in range(7):
            if (row * 3 + col) % 4 == 0:
                a, b = f"h{row}{col}", f"h{row + 1}{col + 1}"
            elif (row + col) % 5 == 2:
                a, b = f"h{row}{col + 1}", f"h{row + 1}{col}"
            else:
                continue
            links.append(link(a, b, "lane", "Switchback Cut"))

    links += chain(("hr0", "hr1", "hr2", "hr3", "hr4"), "collector", "North Ridge Road")
    for a, b in (("hr0", "h40"), ("hr1", "h42"), ("hr2", "h43"), ("hr3", "h45"), ("hr4", "h47")):
        links.append(link(a, b, "local", "Ridge Connector"))

    stations = [
        station("avalon_homes", "Avalon Homes", "residential", "h00", 28, 16),
        station("millwright_depot", "Millwright Depot", "industrial", "h07", 24, 12),
        station("ferry_terminal", "Volga Ferry Terminal", "transit", "h20", 22, 10),
        station("old_market", "Old Market Arches", "retail", "h22", 20, 10),
        station("civic_center", "Civic Center Steps", "civic", "h33", 18, 10),
        station("university_hill", "University Hill Court", "university", "hr2", 6, 20),
        station("innovation_quay", "Innovation Quay", "office", "h27", 6, 18),
        station("general_hospital", "General Hospital Gate", "hospital", "h35", 6, 16),
        station("stadium_gate", "Heights Stadium Gate", "leisure", "h17", 8, 18),
        station("theater_square", "Theater Square", "culture", "h13", 6, 14),
        station("riverside_flats", "Riverside Flats", "residential", "h30", 16, 16),
        station("botanic_garden", "Botanic Garden Gate", "park", "hr4", 14, 14),
        station("north_market", "North Ridge Market", "retail", "hr0", 16, 16),
        station("south_campus", "South Campus Green", "university", "h03", 10, 10),
    ]
    events = [{"at_minute": 18.0, "edge_ids": directed_pair("h23", "h24"), "reason": "planned reconstruction of the Central Spine bridge span"}]
    return make_case(
        "hard_volga_heights_evening",
        title="Volga Heights evening peak",
        difficulty="hard",
        period="evening",
        seed=seed,
        nodes=nodes,
        links=links,
        stations=stations,
        trucks=[truck("van_01", "h00"), truck("van_02", "h07"), truck("van_03", "h20"), truck("van_04", "h22"), truck("van_05", "h33")],
        events=events,
        geography={
            "inspiration": "a terraced river city with ridge estates, diagonal switchbacks and a congested central spine",
            "waterway": {"name": "Volga Backwater", "points": [[-0.2, -0.25], [1.7, 0.05], [3.6, -0.1], [5.9, 0.18]]},
            "major_road": {"name": "Central Spine", "closed_span": directed_pair("h23", "h24")},
        },
    )


def stress_nodes() -> list[dict]:
    return [
        node("w0", 0.0, 0.8, "west bank"),
        node("w1", 1.1, 0.85, "west bank"),
        node("c0", 1.9, 0.8, "central"),
        node("c1", 2.8, 0.8, "central"),
        node("e0", 3.6, 0.85, "east bank"),
        node("e1", 4.5, 0.8, "east bank"),
        node("n0", 1.9, 1.65, "north detour"),
        node("n1", 2.8, 1.75, "north detour"),
        node("s0", 1.9, 0.0, "south detour"),
        node("s1", 2.8, 0.02, "south detour"),
        node("x0", 1.9, 2.4, "high detour"),
        node("x1", 2.8, 2.45, "high detour"),
        node("iso", 4.8, 1.55, "island"),
        node("far", 4.95, 0.1, "far shore"),
    ]


def stress_links(include_island: bool = True) -> list[dict]:
    links = []
    links += chain(("w0", "w1", "c0", "c1", "e0", "e1"), "arterial", "Control Boulevard")
    for item in links:
        if {item["a"], item["b"]} == {"c0", "c1"}:
            item["major"] = True
    links += chain(("c0", "n0", "n1", "c1"), "collector", "North Detour")
    links += chain(("c0", "s0", "s1", "c1"), "collector", "South Detour")
    links += chain(("c0", "x0", "x1", "c1"), "lane", "High Water Detour")
    links.append(link("w1", "n0", "local", "West Rise"))
    links.append(link("e0", "s1", "local", "East Fall"))
    if include_island:
        links.append(link("e1", "iso", "local", "Island Ferry Road"))
        links.append(link("e1", "far", "lane", "Far Shore Lane"))
    else:
        links.append(link("iso", "far", "lane", "Isolated Shore Lane"))
    return links


def stress_station_set(kind: str = "balanced") -> list[dict]:
    if kind in {"island_deficit"}:
        values = [
            ("west_homes", "West Control Homes", "residential", "w0", 50, 30),
            ("west_depot", "West Depot Yard", "industrial", "w1", 30, 20),
            ("east_business", "East Control Business", "business", "e0", 15, 15),
            ("east_campus", "East Campus Gate", "university", "e1", 10, 10),
            ("central_market", "Central Control Market", "retail", "c0", 15, 15),
            ("north_shops", "North Detour Shops", "retail", "n0", 12, 12),
            ("south_flats", "South Detour Flats", "residential", "s0", 10, 10),
            ("island_landing", "Island Landing", "transit", "iso", 8, 38),
        ]
    elif kind == "large":
        values = [
            ("west_homes", "West Control Homes", "residential", "w0", 62, 22),
            ("west_depot", "West Depot Yard", "industrial", "w1", 28, 13),
            ("east_business", "East Control Business", "business", "e0", 8, 38),
            ("east_campus", "East Campus Gate", "university", "e1", 5, 30),
            ("central_market", "Central Control Market", "retail", "c0", 17, 17),
            ("north_shops", "North Detour Shops", "retail", "n0", 12, 12),
            ("south_flats", "South Detour Flats", "residential", "s0", 10, 10),
            ("island_landing", "Island Landing", "transit", "iso", 8, 8),
        ]
    elif kind == "zero":
        values = [
            ("west_homes", "West Control Homes", "residential", "w0", 42, 42),
            ("west_depot", "West Depot Yard", "industrial", "w1", 24, 24),
            ("east_business", "East Control Business", "business", "e0", 18, 18),
            ("east_campus", "East Campus Gate", "university", "e1", 14, 14),
            ("central_market", "Central Control Market", "retail", "c0", 16, 16),
            ("north_shops", "North Detour Shops", "retail", "n0", 12, 12),
            ("south_flats", "South Detour Flats", "residential", "s0", 12, 12),
            ("island_landing", "Island Landing", "transit", "iso", 12, 12),
        ]
    else:
        # Every nonzero imbalance in this template is a multiple of the van
        # capacity, making it suitable for the full-capacity control as well.
        values = [
            ("west_homes", "West Control Homes", "residential", "w0", 50, 30),
            ("west_depot", "West Depot Yard", "industrial", "w1", 30, 20),
            ("east_business", "East Control Business", "business", "e0", 15, 35),
            ("east_campus", "East Campus Gate", "university", "e1", 10, 20),
            ("central_market", "Central Control Market", "retail", "c0", 15, 15),
            ("north_shops", "North Detour Shops", "retail", "n0", 12, 12),
            ("south_flats", "South Detour Flats", "residential", "s0", 10, 10),
            ("island_landing", "Island Landing", "transit", "iso", 8, 8),
        ]
    return [station(*value) for value in values]


def stress_case(
    case_id: str,
    title: str,
    period: str,
    seed: int,
    *,
    station_kind: str = "balanced",
    events: Sequence[dict] = (),
    deadline_minutes: float | None = None,
    links: Sequence[dict] | None = None,
    stress_kind: str,
) -> dict:
    return make_case(
        case_id,
        title=title,
        difficulty="stress",
        period=period,
        seed=seed,
        nodes=stress_nodes(),
        links=list(links) if links is not None else stress_links(),
        stations=stress_station_set(station_kind),
        trucks=[truck("van_01", "w0"), truck("van_02", "w1")],
        events=events,
        deadline_minutes=deadline_minutes,
        geography={"inspiration": "a compact control network with three parallel detours and an eastern island"},
        stress={"kind": stress_kind, "capacity": 10, "units": {"distance": "km", "time": "minutes"}},
    )


def stress_cases() -> dict[str, dict]:
    cases: dict[str, dict] = {}

    cases["stress_disconnected_morning"] = stress_case(
        "stress_disconnected_morning",
        title="Disconnected island control",
        period="morning",
        seed=401,
        station_kind="island_deficit",
        links=stress_links(include_island=False),
        stress_kind="disconnected",
    )

    inaccessible_links = stress_links(include_island=False)
    for item in inaccessible_links:
        if {item["a"], item["b"]} == {"iso", "far"}:
            item["directed"] = [("iso", "far")]
    inaccessible_links.append(link("iso", "e1", "local", "One-way Island Exit", directed=(("iso", "e1"),)))
    inaccessible_links.append(link("e1", "far", "lane", "Far Shore Lane"))
    cases["stress_inaccessible_deficit_daytime"] = stress_case(
        "stress_inaccessible_deficit_daytime",
        title="Inaccessible island deficit control",
        period="daytime",
        seed=402,
        station_kind="island_deficit",
        links=inaccessible_links,
        stress_kind="inaccessible_deficit",
    )

    simultaneous_events = [
        {"at_minute": 5.0, "edge_ids": directed_pair("c0", "c1"), "reason": "first simultaneous bridge closure"},
        {"at_minute": 5.0, "edge_ids": directed_pair("n0", "n1"), "reason": "second simultaneous bridge closure"},
    ]
    cases["stress_simultaneous_closures_evening"] = stress_case(
        "stress_simultaneous_closures_evening",
        title="Simultaneous closures control",
        period="evening",
        seed=403,
        events=simultaneous_events,
        stress_kind="simultaneous_closures",
    )

    mid_edge_events = [{"at_minute": 1.5, "edge_ids": directed_pair("c0", "c1"), "reason": "closure reported while the first loaded van is in flight"}]
    cases["stress_mid_edge_closure_morning"] = stress_case(
        "stress_mid_edge_closure_morning",
        title="Mid-edge closure control",
        period="morning",
        seed=404,
        events=mid_edge_events,
        stress_kind="mid_edge_closure",
    )

    cases["stress_full_capacity_daytime"] = stress_case(
        "stress_full_capacity_daytime",
        title="Full-capacity transfers control",
        period="daytime",
        seed=405,
        stress_kind="full_capacity",
    )

    cases["stress_large_imbalance_evening"] = stress_case(
        "stress_large_imbalance_evening",
        title="Large imbalance control",
        period="evening",
        seed=406,
        station_kind="large",
        stress_kind="large_imbalance",
    )

    congested_links = stress_links()
    for item in congested_links:
        if item["name"] == "Control Boulevard":
            item["period_extra"] = {"morning": 2.9}
    cases["stress_severe_congestion_morning"] = stress_case(
        "stress_severe_congestion_morning",
        title="Severe congestion control",
        period="morning",
        seed=407,
        links=congested_links,
        stress_kind="severe_congestion",
    )

    cases["stress_impossible_deadline_daytime"] = stress_case(
        "stress_impossible_deadline_daytime",
        title="Impossible deadline control",
        period="daytime",
        seed=408,
        deadline_minutes=2,
        stress_kind="impossible_deadline",
    )

    repeated_events = [
        {"at_minute": 4.0, "edge_ids": directed_pair("c0", "c1"), "reason": "central span closure"},
        {"at_minute": 10.0, "edge_ids": directed_pair("n0", "n1"), "reason": "north detour closure"},
        {"at_minute": 16.0, "edge_ids": directed_pair("s0", "s1"), "reason": "south detour closure"},
    ]
    cases["stress_repeated_replans_night"] = stress_case(
        "stress_repeated_replans_night",
        title="Repeated replanning control",
        period="night",
        seed=409,
        events=repeated_events,
        stress_kind="repeated_replans",
    )

    cases["stress_zero_night"] = stress_case(
        "stress_zero_night",
        title="Zero redistribution control",
        period="night",
        seed=410,
        station_kind="zero",
        stress_kind="zero",
    )
    return cases


def period_targets(case: dict) -> dict:
    """Apportion available scooters to synthetic demand by zone use in each run."""
    emphasis = {
        "morning": {"transit": 4, "university": 4, "residential": 2},
        "daytime": {"office": 4, "business": 4, "retail": 3, "park": 3, "civic": 2},
        "evening": {"residential": 4, "leisure": 4, "culture": 3, "retail": 2},
        "night": {"residential": 5, "transit": 3, "university": 2},
    }
    stations = case["stations"]
    stock = sum(s["available"] for s in stations)
    profiles = {}
    for period, weights in emphasis.items():
        if period == case["period"]:
            profiles[period] = {s["id"]: s["target"] for s in stations}
            continue
        weights_by_id = {s["id"]: weights.get(s["kind"], 1) for s in stations}
        denominator = sum(weights_by_id.values())
        quotas = {sid: divmod(stock * w, denominator) for sid, w in weights_by_id.items()}
        targets = {sid: whole for sid, (whole, _) in quotas.items()}
        order = sorted(quotas, key=lambda sid: (-quotas[sid][1], sid))
        for sid in order[:stock - sum(targets.values())]:
            targets[sid] += 1
        profiles[period] = targets
    return profiles


def build_cases() -> dict[str, dict]:
    """Build all generated cases in deterministic key order."""
    cases = {
        "easy_mill_district_morning": easy_mill_district(),
        "medium_canal_bend_daytime": medium_canal_bend(),
        "hard_volga_heights_evening": hard_volga_heights(),
    }
    cases = {key: {**case, "target_profiles": period_targets(case)} for key, case in cases.items()}
    cases.update(stress_cases())
    return {key: cases[key] for key in sorted(cases)}


def write_cases(directory: Path | str) -> list[Path]:
    destination = Path(directory)
    destination.mkdir(parents=True, exist_ok=True)
    written = []
    for case_id, case in build_cases().items():
        path = destination / f"{case_id}.json"
        path.write_text(json.dumps(case, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        written.append(path)
    return written


def check_cases(directory: Path | str) -> list[str]:
    destination = Path(directory)
    problems = []
    for case_id, case in build_cases().items():
        path = destination / f"{case_id}.json"
        expected = json.dumps(case, ensure_ascii=False, indent=2) + "\n"
        if not path.exists():
            problems.append(f"missing {path}")
        elif path.read_text(encoding="utf-8") != expected:
            problems.append(f"stale generated content in {path}")
    return problems


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path(__file__).resolve().parent / "scenarios", help="scenario output directory")
    parser.add_argument("--check", action="store_true", help="compare generated cases with files in --out without writing")
    args = parser.parse_args(argv)

    if args.check:
        problems = check_cases(args.out)
        if problems:
            for problem in problems:
                print(problem, file=sys.stderr)
            return 1
        print(f"checked {len(build_cases())} generated scenarios in {args.out}")
        return 0

    written = write_cases(args.out)
    print(f"wrote {len(written)} generated scenarios to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
