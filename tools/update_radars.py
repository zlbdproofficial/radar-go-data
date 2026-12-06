"""Regenerate app/src/main/assets/radars.json from OpenStreetMap.

Usage (from the repository root):
    python -I tools/update_radars.py [fichier de sortie]

Only real OpenStreetMap objects are kept, inside the national boundaries of Tunisia (TN),
Algeria (DZ) and Libya (LY). No position is ever invented or edited by hand.

- nodes highway=speed_camera                      -> kind "speed" (id osm-<node id>)
  (kind "red_light" when the node, or an enforcement relation using it as device, is a
  red light camera: enforcement=traffic_signals / red_light_camera)
- relations type=enforcement + enforcement=average_speed with "from" and "to" member nodes
                                                   -> kind "average" (id osm-rel-<relation id>),
  start = "from" node, end = "to" node (end_lat / end_lon), maxspeed of the relation
- enforcement relations with a "from" node also give the controlled direction of a camera
  whose node has no direction tag (bearing from "from" to the camera).

Each entry can be checked at https://www.openstreetmap.org/node/<id> or /relation/<id>.

Data (c) OpenStreetMap contributors, available under the ODbL 1.0.
"""
import datetime
import json
import math
import pathlib
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

# Serveur principal puis miroirs publics (même base OpenStreetMap), essayés à tour de rôle.
OVERPASS_SERVERS = (
    "https://overpass-api.de/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
)
COUNTRIES = ("TN", "DZ", "LY")
OUT = pathlib.Path(__file__).resolve().parent.parent / "app" / "src" / "main" / "assets" / "radars.json"


def query(country: str) -> list:
    q = (
        "[out:json][timeout:120];"
        f'area["ISO3166-1"="{country}"][admin_level=2]->.a;'
        '(node["highway"="speed_camera"](area.a);'
        'node["enforcement"~"^(red_light_camera|traffic_signals)$"](area.a);'
        'relation["type"="enforcement"](area.a););'
        "out body;>;out skel qt;"
    )
    data = urllib.parse.urlencode({"data": q}).encode()
    for attempt in range(6):
        server = OVERPASS_SERVERS[attempt % len(OVERPASS_SERVERS)]
        req = urllib.request.Request(server, data=data, headers={"User-Agent": "RADAR-GO-data-update/1.0"})
        try:
            with urllib.request.urlopen(req, timeout=180) as r:
                return json.load(r)["elements"]
        except urllib.error.HTTPError as e:
            if e.code not in (429, 502, 503, 504) or attempt == 5:
                raise
            wait = 10 * (attempt + 1)
            print(f"{country}: {server} HTTP {e.code}, retry in {wait}s", file=sys.stderr)
            time.sleep(wait)
        except (urllib.error.URLError, TimeoutError, ValueError, KeyError) as e:
            # Miroir hors service ou réponse qui n'est pas du JSON Overpass : serveur suivant.
            if attempt == 5:
                raise
            print(f"{country}: {server} unusable ({type(e).__name__}), next server", file=sys.stderr)
            time.sleep(5)


def parse_speed(value):
    if not value:
        return None
    digits = "".join(ch for ch in value.split(";")[0] if ch.isdigit())
    if not digits:
        return None
    speed = int(digits)
    return speed if 10 <= speed <= 140 else None


def parse_direction(value):
    if not value:
        return None
    try:
        d = float(value.split(";")[0])
    except ValueError:
        return None
    return d % 360


RED_LIGHT = ("red_light_camera", "traffic_signals")


def bearing(a, b):
    """Cap (degrés) du point a vers le point b."""
    la1, la2 = math.radians(a["lat"]), math.radians(b["lat"])
    dlon = math.radians(b["lon"] - a["lon"])
    y = math.sin(dlon) * math.cos(la2)
    x = math.cos(la1) * math.sin(la2) - math.sin(la1) * math.cos(la2) * math.cos(dlon)
    return round(math.degrees(math.atan2(y, x)) % 360, 1)


def distance(a, b):
    rad = math.pi / 180
    h = (math.sin((b["lat"] - a["lat"]) * rad / 2) ** 2
         + math.cos(a["lat"] * rad) * math.cos(b["lat"] * rad) * math.sin((b["lon"] - a["lon"]) * rad / 2) ** 2)
    return 2 * 6371000 * math.asin(math.sqrt(h))


def extract(country, elements):
    """Radars d'un pays à partir de la réponse Overpass (nœuds, relations enforcement, membres)."""
    # Un nœud peut apparaître deux fois (avec ses étiquettes, puis comme membre sans étiquettes).
    nodes = {}
    for e in elements:
        if e["type"] == "node" and "lat" in e and (e["id"] not in nodes or e.get("tags")):
            nodes[e["id"]] = e
    relations = [e for e in elements if e["type"] == "relation"]

    def members(rel, role):
        return [nodes[m["ref"]] for m in rel.get("members", []) if m["type"] == "node" and m.get("role") == role and m["ref"] in nodes]

    red_light_devices = set()
    from_of_device = {}
    zones = []
    for rel in relations:
        kind = rel.get("tags", {}).get("enforcement", "")
        devices = members(rel, "device")
        starts = members(rel, "from")
        if kind in RED_LIGHT:
            red_light_devices.update(d["id"] for d in devices)
        if kind == "average_speed":
            ends = members(rel, "to")
            if starts and ends and 100 <= distance(starts[0], ends[0]) <= 60000:
                zones.append((rel, starts[0], ends[0]))
            continue
        for d in devices:
            if starts:
                from_of_device.setdefault(d["id"], starts[0])

    radars = []
    for n in nodes.values():
        tags = n.get("tags", {})
        is_camera = tags.get("highway") == "speed_camera"
        is_red = tags.get("enforcement") in RED_LIGHT or n["id"] in red_light_devices
        if not is_camera and not is_red:
            continue  # simple membre de relation (point de départ, etc.)
        direction = parse_direction(tags.get("direction") or tags.get("camera:direction"))
        if direction is None and n["id"] in from_of_device:
            direction = bearing(from_of_device[n["id"]], n)
        radars.append({
            "id": f"osm-{n['id']}",
            "lat": round(n["lat"], 7),
            "lon": round(n["lon"], 7),
            "country": country,
            "maxspeed": parse_speed(tags.get("maxspeed")),
            "direction": direction,
            "source": "osm",
            "kind": "red_light" if is_red else "speed",
        })
    for rel, start, end in zones:
        radars.append({
            "id": f"osm-rel-{rel['id']}",
            "lat": round(start["lat"], 7),
            "lon": round(start["lon"], 7),
            "country": country,
            "maxspeed": parse_speed(rel.get("tags", {}).get("maxspeed")),
            "direction": None,
            "source": "osm",
            "kind": "average",
            "end_lat": round(end["lat"], 7),
            "end_lon": round(end["lon"], 7),
        })
    return radars


def main() -> int:
    radars = []
    seen = set()
    for i, country in enumerate(COUNTRIES):
        if i:
            time.sleep(5)  # be polite with the public Overpass server
        for r in extract(country, query(country)):
            # Un objet proche d'une frontière peut sortir dans deux pays : gardé une seule fois.
            if r["id"] not in seen:
                seen.add(r["id"])
                radars.append(r)
    radars.sort(key=lambda r: r["id"])
    out = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else OUT
    out.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "generated": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "license": "Data (c) OpenStreetMap contributors, ODbL 1.0",
        "radars": radars,
    }
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    for c in COUNTRIES:
        mine = [r for r in radars if r["country"] == c]
        print(c, len(mine), {k: sum(1 for r in mine if r["kind"] == k) for k in ("speed", "red_light", "average")})
    print("written", out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
