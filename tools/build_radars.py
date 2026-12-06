"""Assemble la base radars publiée pour RADAR GO, puis vérifie qu'elle est saine.

Usage : python -I tools/build_radars.py osm.json precedent.json URL_SERVEUR sortie.json

- osm.json       : radars OpenStreetMap (tools/update_radars.py)
- precedent.json : base publiée la fois précédente (peut ne pas exister)
- URL_SERVEUR    : serveur RADAR GO (radars validés par les utilisateurs) ; "" pour l'ignorer
- sortie.json    : base à signer et publier

Aucune position n'est inventée : seuls les nœuds OSM et les signalements validés sont gardés.
Code de sortie 0 = base prête ; 3 = aucun changement (rien à publier) ; 1 = base refusée.
"""
import datetime
import json
import math
import pathlib
import sys
import urllib.request

BOXES = {"TN": (30.2, 37.6, 7.5, 11.8), "DZ": (18.9, 37.2, -8.7, 12.0), "LY": (19.5, 33.3, 9.3, 25.2)}
MIN_KEEP_RATIO = 0.7        # moins de 70 % des radars OSM d'avant : réponse Overpass incomplète, refusée
MAX_RADARS = 20000


def inside(r):
    box = BOXES.get(r.get("country"))
    return box is not None and box[0] <= r["lat"] <= box[1] and box[2] <= r["lon"] <= box[3]


def valid(r):
    try:
        return (isinstance(r["id"], str) and 0 < len(r["id"]) <= 80
                and isinstance(r["lat"], (int, float)) and isinstance(r["lon"], (int, float))
                and math.isfinite(r["lat"]) and math.isfinite(r["lon"]) and inside(r)
                and (r.get("maxspeed") is None or (isinstance(r["maxspeed"], int) and 10 <= r["maxspeed"] <= 140))
                and (r.get("direction") is None or (isinstance(r["direction"], (int, float)) and 0 <= r["direction"] < 360))
                and r.get("source") in ("osm", "report")
                and valid_kind(r))
    except (KeyError, TypeError):
        return False


KINDS = ("speed", "red_light", "average")


def valid_kind(r):
    """Type de radar ; une zone de vitesse moyenne a une fin dans le même pays, à 100 m – 60 km."""
    kind = r.get("kind", "speed")
    if kind not in KINDS:
        return False
    has_end = "end_lat" in r or "end_lon" in r
    if kind != "average":
        return not has_end
    end = {"lat": r.get("end_lat"), "lon": r.get("end_lon"), "country": r.get("country")}
    if not all(isinstance(end[k], (int, float)) and math.isfinite(end[k]) for k in ("lat", "lon")):
        return False
    return inside(end) and 100 <= dist(r, end) <= 60000


def dist(a, b):
    rad = math.pi / 180
    dlat = (b["lat"] - a["lat"]) * rad
    dlon = (b["lon"] - a["lon"]) * rad
    h = math.sin(dlat / 2) ** 2 + math.cos(a["lat"] * rad) * math.cos(b["lat"] * rad) * math.sin(dlon / 2) ** 2
    return 2 * 6371000 * math.asin(math.sqrt(h))


def fetch_validated(server):
    if not server:
        return []
    if not server.startswith("https://"):
        raise SystemExit("le serveur doit être en https")
    req = urllib.request.Request(server.rstrip("/") + "/v1/radars/validated", headers={"User-Agent": "radar-go-data/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            body = r.read(2_000_001)
    except Exception as e:  # serveur injoignable : on publie quand même les radars OSM
        print("serveur injoignable :", type(e).__name__, file=sys.stderr)
        return []
    if len(body) > 2_000_000:
        raise SystemExit("réponse du serveur trop grande")
    return json.loads(body).get("radars", [])


def main():
    osm_file, previous_file, server, out_file = sys.argv[1:5]
    osm = [r for r in json.loads(pathlib.Path(osm_file).read_text(encoding="utf-8"))["radars"] if valid(r) and r["source"] == "osm"]
    previous = None
    if pathlib.Path(previous_file).is_file():
        previous = json.loads(pathlib.Path(previous_file).read_text(encoding="utf-8"))
        before = sum(1 for r in previous["radars"] if r.get("source") == "osm")
        if before and len(osm) < MIN_KEEP_RATIO * before:
            print(f"REFUSÉ : {len(osm)} radars OSM contre {before} avant (réponse incomplète ?)", file=sys.stderr)
            return 1

    reports = []
    for r in fetch_validated(server):
        if not valid(r) or r["source"] != "report" or not r["id"].startswith("rep-"):
            continue
        if any(dist(r, o) < 100 for o in osm) or any(dist(r, k) < 100 for k in reports):
            continue  # déjà connu
        reports.append(r)

    radars = sorted(osm + reports, key=lambda r: r["id"])
    if not radars or len(radars) > MAX_RADARS:
        print("REFUSÉ : nombre de radars anormal", len(radars), file=sys.stderr)
        return 1
    if previous is not None and previous.get("radars") == radars:
        print("aucun changement")
        return 3

    payload = {
        "format": 1,
        "generated": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "license": "Data (c) OpenStreetMap contributors, ODbL 1.0; validated RADAR GO user reports",
        "radars": radars,
    }
    pathlib.Path(out_file).write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8", newline="\n")
    for c in BOXES:
        print(c, sum(1 for r in radars if r["country"] == c), "dont signalements :", sum(1 for r in reports if r["country"] == c))
    return 0


if __name__ == "__main__":
    sys.exit(main())
