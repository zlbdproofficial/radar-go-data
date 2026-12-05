"""Regenerate app/src/main/assets/radars.json from OpenStreetMap.

Usage (from the repository root):
    python -I tools/update_radars.py [fichier de sortie]

Only real OpenStreetMap objects are kept: nodes tagged highway=speed_camera
inside the national boundaries of Tunisia (TN), Algeria (DZ) and Libya (LY). No position is
ever invented or edited by hand. Each entry keeps its OSM node id so that it can
be checked at https://www.openstreetmap.org/node/<id>.

Data (c) OpenStreetMap contributors, available under the ODbL 1.0.
"""
import datetime
import json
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
        'node["highway"="speed_camera"](area.a);'
        "out body;"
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


def main() -> int:
    radars = []
    for i, country in enumerate(COUNTRIES):
        if i:
            time.sleep(5)  # be polite with the public Overpass server
        for e in query(country):
            tags = e.get("tags", {})
            radars.append({
                "id": f"osm-{e['id']}",
                "lat": round(e["lat"], 7),
                "lon": round(e["lon"], 7),
                "country": country,
                "maxspeed": parse_speed(tags.get("maxspeed")),
                "direction": parse_direction(tags.get("direction")),
                "source": "osm",
            })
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
        print(c, sum(1 for r in radars if r["country"] == c))
    print("written", out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
