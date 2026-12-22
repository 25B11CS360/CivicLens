"""Build the web-ready Adoni dashboard dataset from the raw OSM snapshot.

Inputs
------
data/raw/adoni_datasets/*.geojson   supplied archive (roads, health, schools)
data/raw/water_overpass.json        supplementary OSM water snapshot

Outputs
-------
src/data/adoni.json                 bundled dataset used by the React app
public/data/adoni.json              downloadable copy served as a static file

Run with:  python scripts/build_dataset.py
"""

from __future__ import annotations

import json
import math
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
OUT_SRC = ROOT / "src" / "data" / "adoni.json"
OUT_PUBLIC = ROOT / "public" / "data" / "adoni.json"

# Study area: 3.5 km around the town centre. Keeps the rural fringe (which is
# outside Adoni's built-up area) from skewing neighbourhood comparisons.
CORE_CENTER = (77.280, 15.625)  # lon, lat
CORE_RADIUS_KM = 3.5

# Six real OpenStreetMap neighbourhoods used as the comparison areas. Each
# centre is an OSM place node; every mapped feature is assigned to its nearest
# neighbourhood centre (straight-line distance).
ZONES = [
    {
        "id": "oldtown",
        "name": "Old Town",
        "shortName": "Old Town",
        "aliases": ["Havanapet", "YMK Nagar"],
        "center": [15.6267, 77.2676],
        "color": "#1F6F54",
        "blurb": "The historic west-central core, with the largest road network and the highest main-road share.",
    },
    {
        "id": "bharpet",
        "name": "Bharpet",
        "shortName": "Bharpet",
        "aliases": ["Shakthi Gudi", "Ambedkar Nagar"],
        "center": [15.6293, 77.2798],
        "color": "#D9822B",
        "blurb": "A dense central market neighbourhood with a compact road grid and a cluster of clinics.",
    },
    {
        "id": "housing",
        "name": "Housing Board Colony",
        "shortName": "Housing Board",
        "aliases": ["Aranjyothi Nagar"],
        "center": [15.6342, 77.2874],
        "color": "#6C5CCB",
        "blurb": "A planned colony in the north-east with the largest share of mapped water infrastructure.",
    },
    {
        "id": "skd",
        "name": "SKD Colony",
        "shortName": "SKD Colony",
        "aliases": ["RTC Colony"],
        "center": [15.6189, 77.2832],
        "color": "#2B7FA3",
        "blurb": "The south-east service hub, home to most mapped health sites and half of all schools and colleges.",
    },
    {
        "id": "kranthi",
        "name": "Kranthi Nagar",
        "shortName": "Kranthi Nagar",
        "aliases": ["MM Colony"],
        "center": [15.6152, 77.2708],
        "color": "#CF5369",
        "blurb": "A large south-western residential area with many local streets and two mapped schools.",
    },
    {
        "id": "thirumala",
        "name": "Thirumala Nagar",
        "shortName": "Thirumala Nagar",
        "aliases": ["Ramanjaneya Nagar", "Shair Khan Colony"],
        "center": [15.6279, 77.2972],
        "color": "#8B6B2E",
        "blurb": "The eastern edge of town, with longer connecting roads and the fewest mapped services.",
    },
]

MAIN_CLASSES = {"trunk", "primary", "secondary", "tertiary", "tertiary_link"}
ROAD_GROUPS = {
    "main": "Main roads",
    "residential": "Residential streets",
    "service": "Service & living streets",
    "track": "Tracks & paths",
    "other": "Other links",
}
WATER_LABELS = {
    "water_tower": "Water tower",
    "storage_tank": "Storage tank",
    "pond": "Pond",
    "water": "Water body",
}
HEALTH_LABELS = {"hospital": "Hospital", "clinic": "Clinic", "doctors": "Doctor"}


def haversine_km(a, b):
    """Great-circle distance between (lon, lat) pairs."""
    lon1, lat1 = a
    lon2, lat2 = b
    r = 6371.0088
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


def line_length_km(coords):
    return sum(haversine_km(coords[i], coords[i + 1]) for i in range(len(coords) - 1))


def inside_core(lon, lat):
    return haversine_km(CORE_CENTER, (lon, lat)) <= CORE_RADIUS_KM


def nearest_zone(lon, lat):
    return min(ZONES, key=lambda z: haversine_km((z["center"][1], z["center"][0]), (lon, lat)))["id"]


def round_coords(coords, digits=5):
    return [[round(x, digits), round(y, digits)] for x, y in coords]


def point_lonlat(geometry):
    """Return a representative (lon, lat) for Point or polygon/line geometry."""
    if geometry["type"] == "Point":
        return geometry["coordinates"][0], geometry["coordinates"][1]
    coords = geometry["coordinates"]
    if geometry["type"] == "LineString":
        pts = coords
    elif geometry["type"] == "Polygon":
        pts = coords[0]
    elif geometry["type"] == "MultiPolygon":
        pts = coords[0][0]
    else:
        raise ValueError(f"Unsupported geometry: {geometry['type']}")
    return (
        sum(p[0] for p in pts) / len(pts),
        sum(p[1] for p in pts) / len(pts),
    )


def road_group(highway):
    if highway in MAIN_CLASSES:
        return "main"
    if highway == "residential":
        return "residential"
    if highway in {"service", "living_street", "services"}:
        return "service"
    if highway in {"track", "path", "steps"}:
        return "track"
    return "other"


def load_geojson(name):
    with open(RAW / "adoni_datasets" / name, encoding="utf-8") as fh:
        return json.load(fh)["features"]


def main():
    metadata = json.loads((RAW / "adoni_datasets" / "metadata.json").read_text(encoding="utf-8"))
    raw_roads = load_geojson("adoni_roads.geojson")
    raw_health = load_geojson("adoni_hospitals.geojson")
    raw_schools = load_geojson("adoni_schools.geojson")
    water_doc = json.loads((RAW / "water_overpass.json").read_text(encoding="utf-8"))

    zone_stats = {
        z["id"]: {
            "roadKm": 0.0,
            "roadSegments": 0,
            "roadNamed": 0,
            "mainKm": 0.0,
            "roadGroups": defaultdict(float),
            "roadClasses": Counter(),
            "health": 0,
            "schools": 0,
            "water": 0,
            "waterByType": Counter(),
        }
        for z in ZONES
    }

    # ---- Roads -----------------------------------------------------------
    road_features = []
    road_class_km = defaultdict(float)
    road_group_km = defaultdict(float)
    for feature in raw_roads:
        geom = feature["geometry"]
        coords = geom["coordinates"]
        if geom["type"] != "LineString" or not coords:
            continue
        if not any(inside_core(c[0], c[1]) for c in coords):
            continue

        mid = coords[len(coords) // 2]
        zone_id = nearest_zone(mid[0], mid[1])
        props = feature.get("properties") or {}
        highway = props.get("highway") or "unclassified"
        length = line_length_km(coords)
        group = road_group(highway)
        zone = zone_stats[zone_id]
        zone["roadKm"] += length
        zone["roadSegments"] += 1
        zone["roadGroups"][group] += length
        zone["roadClasses"][highway] += 1
        if props.get("name"):
            zone["roadNamed"] += 1
        if group == "main":
            zone["mainKm"] += length
        road_class_km[highway] += length
        road_group_km[group] += length

        road_features.append(
            {
                "type": "Feature",
                "properties": {
                    "id": f"road-{props.get('osm_id')}",
                    "osmId": props.get("osm_id"),
                    "class": highway,
                    "group": group,
                    "name": props.get("name") or "",
                    "ref": props.get("ref") or "",
                    "zoneId": zone_id,
                    "lengthKm": round(length, 3),
                },
                "geometry": {"type": "LineString", "coordinates": round_coords(coords)},
            }
        )

    # ---- Health ----------------------------------------------------------
    health_points = []
    for feature in raw_health:
        geom = feature["geometry"]
        if geom["type"] != "Point":
            continue
        lon, lat = geom["coordinates"]
        if not inside_core(lon, lat):
            continue
        props = feature.get("properties") or {}
        zone_id = nearest_zone(lon, lat)
        raw_type = (props.get("amenity") or "hospital").lower()
        ftype = raw_type if raw_type in HEALTH_LABELS else "hospital"
        zone = zone_stats[zone_id]
        zone["health"] += 1
        health_points.append(
            {
                "id": f"health-{props.get('osm_id')}",
                "osmId": props.get("osm_id"),
                "category": "health",
                "name": (props.get("name") or "").strip() or f"Unnamed {HEALTH_LABELS[ftype].lower()}",
                "type": ftype,
                "zoneId": zone_id,
                "lat": round(lat, 6),
                "lng": round(lon, 6),
                "openingHours": (props.get("opening_hours") or "").strip(),
                "phone": (props.get("phone") or "").strip(),
                "website": (props.get("website") or "").strip(),
                "emergency": (props.get("emergency") or "").strip(),
                "beds": (props.get("beds") or "").strip(),
            }
        )

    # ---- Schools & colleges ---------------------------------------------
    school_points = []
    for feature in raw_schools:
        geom = feature["geometry"]
        lon, lat = point_lonlat(geom)
        if not inside_core(lon, lat):
            continue
        props = feature.get("properties") or {}
        zone_id = nearest_zone(lon, lat)
        raw_type = (props.get("amenity") or "school").lower()
        ftype = "college" if raw_type == "college" else "school"
        name = (props.get("name") or "").strip()
        if name:
            # Normalise a couple of OSM casing/typo quirks for display.
            name = name.replace("St,Joseph", "St. Joseph").replace(" ,", ",")
        zone = zone_stats[zone_id]
        zone["schools"] += 1
        school_points.append(
            {
                "id": f"school-{props.get('osm_id')}",
                "osmId": props.get("osm_id"),
                "category": "schools",
                "name": name or f"Unnamed {ftype}",
                "type": ftype,
                "zoneId": zone_id,
                "lat": round(lat, 6),
                "lng": round(lon, 6),
                "unnamed": not bool(name),
            }
        )

    # ---- Water (supplementary Overpass snapshot) ------------------------
    water_points = []
    for element in water_doc["elements"]:
        tags = element.get("tags") or {}
        if not ({"man_made", "natural", "amenity", "water"} & set(tags)):
            continue
        if "center" in element:
            lon, lat = element["center"]["lon"], element["center"]["lat"]
        else:
            lon, lat = element["lon"], element["lat"]
        if not inside_core(lon, lat):
            continue
        man_made = tags.get("man_made") or ""
        water_tag = tags.get("water") or ""
        if man_made in {"water_tower", "storage_tank"}:
            wtype = man_made
        elif water_tag == "pond":
            wtype = "pond"
        else:
            wtype = "water"
        zone_id = nearest_zone(lon, lat)
        zone = zone_stats[zone_id]
        zone["water"] += 1
        zone["waterByType"][wtype] += 1
        water_points.append(
            {
                "id": f"water-{element['id']}",
                "osmId": element["id"],
                "osmType": element["type"],
                "category": "water",
                "name": WATER_LABELS[wtype],
                "type": wtype,
                "zoneId": zone_id,
                "lat": round(lat, 6),
                "lng": round(lon, 6),
                "unnamed": True,
            }
        )

    # ---- Assemble zones --------------------------------------------------
    zones = []
    for z in ZONES:
        s = zone_stats[z["id"]]
        total_km = s["roadKm"]
        zones.append(
            {
                **z,
                "stats": {
                    "roads": {
                        "totalKm": round(total_km, 2),
                        "mainKm": round(s["mainKm"], 2),
                        "mainShare": round(s["mainKm"] / total_km * 100, 1) if total_km else 0,
                        "segments": s["roadSegments"],
                        "named": s["roadNamed"],
                        "groups": {k: round(s["roadGroups"].get(k, 0.0), 2) for k in ROAD_GROUPS},
                    },
                    "water": {
                        "points": s["water"],
                        "byType": {k: int(s["waterByType"].get(k, 0)) for k in WATER_LABELS},
                    },
                    "schools": {
                        "total": s["schools"],
                        "schools": sum(
                            1 for p in school_points if p["zoneId"] == z["id"] and p["type"] == "school"
                        ),
                        "colleges": sum(
                            1 for p in school_points if p["zoneId"] == z["id"] and p["type"] == "college"
                        ),
                    },
                    "health": {
                        "total": s["health"],
                        "hospitals": sum(
                            1 for p in health_points if p["zoneId"] == z["id"] and p["type"] == "hospital"
                        ),
                        "clinics": sum(
                            1 for p in health_points if p["zoneId"] == z["id"] and p["type"] == "clinic"
                        ),
                        "doctors": sum(
                            1 for p in health_points if p["zoneId"] == z["id"] and p["type"] == "doctors"
                        ),
                    },
                },
            }
        )

    # ---- Town aggregates -------------------------------------------------
    total_road_km = sum(s["roadKm"] for s in zone_stats.values())
    total_main_km = sum(s["mainKm"] for s in zone_stats.values())
    health_type_counts = Counter(p["type"] for p in health_points)
    school_type_counts = Counter(p["type"] for p in school_points)
    water_type_counts = Counter(p["type"] for p in water_points)

    dataset = {
        "meta": {
            "town": "Adoni",
            "state": "Andhra Pradesh",
            "district": "Kurnool",
            "region": "Adoni mandal, Kurnool district",
            "pincodes": ["518301", "518302"],
            "center": [15.625, 77.28],
            "zoom": 14,
            "coreCenter": [CORE_CENTER[1], CORE_CENTER[0]],
            "coreRadiusKm": CORE_RADIUS_KM,
            "generatedOn": date.today().isoformat(),
            "osmSnapshot": "22 Dec 2026",
            "archiveRegion": metadata.get("region"),
            "archiveCounts": metadata.get("counts"),
            "license": "OpenStreetMap data © OpenStreetMap contributors, ODbL 1.0",
            "sources": [
                {
                    "id": "roads",
                    "name": "Road network",
                    "file": "adoni_roads.geojson",
                    "rawCount": len(raw_roads),
                    "usedCount": len(road_features),
                    "unit": "road segments touching the 3.5 km study area",
                    "origin": "Supplied archive (OSM via Overpass)",
                },
                {
                    "id": "health",
                    "name": "Health facilities",
                    "file": "adoni_hospitals.geojson",
                    "rawCount": len(raw_health),
                    "usedCount": len(health_points),
                    "unit": "hospitals, clinics and doctors",
                    "origin": "Supplied archive (OSM via Overpass)",
                },
                {
                    "id": "schools",
                    "name": "Schools & colleges",
                    "file": "adoni_schools.geojson",
                    "rawCount": len(raw_schools),
                    "usedCount": len(school_points),
                    "unit": "schools and colleges",
                    "origin": "Supplied archive (OSM via Overpass)",
                },
                {
                    "id": "water",
                    "name": "Water points",
                    "file": "water_overpass.json",
                    "rawCount": len(water_doc["elements"]),
                    "usedCount": len(water_points),
                    "unit": "towers, tanks, ponds and water bodies",
                    "origin": "Supplementary OSM Overpass query (archive has no water layer)",
                },
            ],
            "roadGroupLabels": ROAD_GROUPS,
            "waterTypeLabels": WATER_LABELS,
            "healthTypeLabels": HEALTH_LABELS,
        },
        "town": {
            "roadKm": round(total_road_km, 1),
            "mainKm": round(total_main_km, 1),
            "mainShare": round(total_main_km / total_road_km * 100, 1),
            "roadSegments": len(road_features),
            "roadGroups": {k: round(road_group_km.get(k, 0.0), 1) for k in ROAD_GROUPS},
            "roadClasses": {k: round(v, 1) for k, v in sorted(road_class_km.items(), key=lambda kv: -kv[1])},
            "waterPoints": len(water_points),
            "waterByType": {k: int(water_type_counts.get(k, 0)) for k in WATER_LABELS},
            "waterZones": sum(1 for z in zones if z["stats"]["water"]["points"] > 0),
            "schools": len(school_points),
            "schoolsOnly": int(school_type_counts.get("school", 0)),
            "colleges": int(school_type_counts.get("college", 0)),
            "schoolZones": sum(1 for z in zones if z["stats"]["schools"]["total"] > 0),
            "health": len(health_points),
            "hospitals": int(health_type_counts.get("hospital", 0)),
            "clinics": int(health_type_counts.get("clinic", 0)),
            "doctors": int(health_type_counts.get("doctors", 0)),
            "open24x7": sum(1 for p in health_points if p["openingHours"] == "24/7"),
            "healthZones": sum(1 for z in zones if z["stats"]["health"]["total"] > 0),
        },
        "zones": zones,
        "assets": {
            "health": health_points,
            "schools": school_points,
            "water": water_points,
        },
        "roads": {"type": "FeatureCollection", "features": road_features},
    }

    payload = json.dumps(dataset, ensure_ascii=False, separators=(",", ":"))
    OUT_SRC.parent.mkdir(parents=True, exist_ok=True)
    OUT_PUBLIC.parent.mkdir(parents=True, exist_ok=True)
    OUT_SRC.write_text(payload, encoding="utf-8")
    OUT_PUBLIC.write_text(payload, encoding="utf-8")

    print(f"Wrote {OUT_SRC.relative_to(ROOT)} ({len(payload) / 1024:.0f} KB)")
    print(f"Wrote {OUT_PUBLIC.relative_to(ROOT)}")
    print(
        "Roads:",
        len(road_features),
        f"segments, {total_road_km:.1f} km ({total_main_km / total_road_km * 100:.1f}% main)",
    )
    print("Health:", len(health_points), dict(health_type_counts))
    print("Schools:", len(school_points), dict(school_type_counts))
    print("Water:", len(water_points), dict(water_type_counts))
    for z in zones:
        st = z["stats"]
        print(
            f"  {z['name']:<22} {st['roads']['totalKm']:>6.1f} km  main {st['roads']['mainShare']:>4.1f}%"
            f"  health {st['health']['total']:>2}  schools {st['schools']['total']:>2}  water {st['water']['points']:>2}"
        )


if __name__ == "__main__":
    main()
