"""Pin OSM building outlines for access calculations; they are never rendered."""
import json
from pathlib import Path
import xml.etree.ElementTree as ET


def extract_buildings(xml):
    root = ET.fromstring(xml)
    nodes = {n.get("id"): [float(n.get("lon")), float(n.get("lat"))] for n in root.findall("node")}
    ways = {w.get("id"): [n.get("ref") for n in w.findall("nd")] for w in root.findall("way")}
    tags = lambda e: {t.get("k"): t.get("v") for t in e.findall("tag")}
    buildings, members = [], set()

    def rings(parts):
        parts = [list(p) for p in parts]
        result = []
        while parts:
            chain = parts.pop(0)
            while chain[0] != chain[-1]:
                match = next((p for p in parts if chain[-1] in (p[0], p[-1])), None)
                if match is None:
                    raise ValueError("Incomplete OSM building ring")
                parts.remove(match)
                chain.extend((match if match[0] == chain[-1] else match[::-1])[1:])
            result.append([nodes[n] for n in chain])
        return result

    for relation in root.findall("relation"):
        t = tags(relation)
        if t.get("building", "no") == "no" or t.get("type") != "multipolygon":
            continue
        refs = [(m.get("role"), m.get("ref")) for m in relation.findall("member") if m.get("type") == "way"]
        outer = rings([ways[ref] for role, ref in refs if role == "outer"])
        inner = rings([ways[ref] for role, ref in refs if role == "inner"])
        # Multipolygons may contain disjoint outers; assign each courtyard to its containing outline.
        from point_layout import inside
        for i, ring in enumerate(outer):
            buildings.append(dict(id=f"r{relation.get('id')}_{i}", rings=[ring] + [hole for hole in inner if inside(hole[0], [ring])]))
        members.update(ref for _, ref in refs)
    for way in root.findall("way"):
        if way.get("id") in members or tags(way).get("building", "no") == "no":
            continue
        buildings.append(dict(id=f"w{way.get('id')}", rings=rings([ways[way.get("id")]])))
    return buildings


if __name__ == "__main__":
    import argparse
    import hashlib
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("xml", type=Path)
    args = parser.parse_args()
    base = Path(__file__).parent
    source = {k: v for k, v in json.loads((base / "osm-roads.json").read_text()).items() if k != "ways"}
    raw = args.xml.read_bytes()
    if hashlib.sha256(raw).hexdigest() != source["raw_sha256"]:
        raise ValueError("Use the same pinned XML as osm-roads.json")
    data = dict(**source, buildings=extract_buildings(raw))
    (base / "osm-buildings.json").write_text(json.dumps(data, separators=(",", ":")) + "\n")
    print(len(data["buildings"]), "OSM building footprints")
