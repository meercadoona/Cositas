"""Utilidades compartidas por fetch.py y backfill.py."""
import datetime as dt
import json
import os
import pathlib
import sys

import requests

ROOT = pathlib.Path(__file__).resolve().parent.parent
CONFIG = ROOT / "docs" / "config.json"
DATA = ROOT / "docs" / "data.json"
DEBUG_DIR = ROOT / "debug"
API = "https://www.geoguessr.com/api"
DEBUG = "--debug" in sys.argv


def session(cookie=None) -> requests.Session:
    cookie = cookie or os.environ.get("GEOGUESSR_NCFA")
    if not cookie:
        sys.exit("Falta la variable de entorno GEOGUESSR_NCFA (cookie _ncfa).")
    s = requests.Session()
    s.cookies.set("_ncfa", cookie, domain="www.geoguessr.com")
    s.headers["User-Agent"] = "Mozilla/5.0 (personal daily-challenge tracker)"
    return s


def get(s, path, allow_fail=False, **params):
    r = s.get(f"{API}{path}", params=params, timeout=30)
    if r.status_code in (401, 403) and not allow_fail:
        sys.exit(f"{path}: {r.status_code}. La cookie _ncfa ha caducado o no es válida: renuévala.")
    if not r.ok:
        if allow_fail:
            return None
        r.raise_for_status()
    j = r.json()
    if DEBUG:
        DEBUG_DIR.mkdir(exist_ok=True)
        name = path.strip("/").replace("/", "_")[:80]
        (DEBUG_DIR / f"{name}.json").write_text(json.dumps(j, indent=2, ensure_ascii=False))
    return j


def nick_map():
    """{nick_en_minúsculas: alias}. Del secret GEOGUESSR_NICKS ("R=nick1,Z=nick2") o, si no, de config.json."""
    env = os.environ.get("GEOGUESSR_NICKS", "")
    pairs = [x.split("=", 1) for x in env.split(",") if "=" in x]
    if pairs:
        return {nick.strip().lower(): alias.strip() for alias, nick in pairs}
    cfg = json.loads(CONFIG.read_text())
    m = {p["nick"].lower(): p["alias"] for p in cfg["players"] if p.get("nick")}
    if not m:
        sys.exit("Falta el secret GEOGUESSR_NICKS (formato: R=nick1,Z=nick2).")
    return m


# ---------- geocodificación offline ----------
_rg = None


def place_of(lat, lng):
    """(código país, ciudad/pueblo más cercano, región) sin llamadas de red."""
    global _rg
    if lat is None or lng is None:
        return None, None, None
    if _rg is None:
        import reverse_geocoder

        _rg = reverse_geocoder
    r = _rg.search([(lat, lng)], mode=1)[0]
    return r["cc"], r.get("name"), r.get("admin1")


def pick(d, *keys, default=None):
    for k in keys:
        if isinstance(d, dict) and d.get(k) is not None:
            return d[k]
    return default


def amount(v):
    if isinstance(v, dict):
        v = v.get("amount")
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return None


def r5(x):
    return round(float(x), 5) if x is not None else None


def parse_game(game):
    player = game.get("player", {})
    out = []
    for rnd, g in zip(game.get("rounds", []), player.get("guesses", [])):
        cc, place, region = place_of(rnd.get("lat"), rnd.get("lng"))
        code = rnd.get("streakLocationCode")
        gcc, gplace, _ = place_of(g.get("lat"), g.get("lng"))
        out.append({
            "score": amount(pick(g, "roundScoreInPoints", "roundScore")),
            "dist_m": round(float(pick(g, "distanceInMeters", default=0) or 0)),
            "time_s": pick(g, "time"),
            "country": code.upper() if code else cc,
            "place": place, "region": region,
            "lat": r5(rnd.get("lat")), "lng": r5(rnd.get("lng")),
            "guess_country": gcc, "guess_place": gplace,
            "glat": r5(g.get("lat")), "glng": r5(g.get("lng")),
        })
    total = amount(player.get("totalScore"))
    if total is None:
        total = sum(r["score"] or 0 for r in out)
    return {"nick": player.get("nick"), "total": total, "rounds": out}


def players_from_highscores(hs, nicks):
    """Devuelve {alias: {total, rounds}} para los jugadores configurados."""
    items = hs.get("items", hs if isinstance(hs, list) else []) if hs else []
    res = {}
    for it in items:
        game = it.get("game")
        if game:
            p = parse_game(game)
        else:
            p = {"nick": it.get("playerName"), "total": amount(it.get("totalScore")), "rounds": []}
        alias = nicks.get((p["nick"] or "").lower())
        if alias:
            res[alias] = {"total": p["total"], "rounds": p["rounds"]}
    return res, len(items)


def highscores(s, token, allow_fail=False):
    return get(s, f"/v3/results/highscores/{token}", allow_fail=allow_fail,
               friends="true", limit=26, minRounds=5)


def load_data():
    return json.loads(DATA.read_text()) if DATA.exists() else {"days": []}


def save_data(data, days: dict):
    data["days"] = sorted(days.values(), key=lambda d: d["date"])
    data["updated"] = dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    DATA.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")))


def get_raw(s, path, **params):
    """(status, json|None) sin cortar la ejecución: para probar endpoints."""
    try:
        r = s.get(f"{API}{path}", params=params, timeout=30)
    except requests.RequestException:
        return "err", None
    if not r.ok:
        return r.status_code, None
    try:
        return r.status_code, r.json()
    except ValueError:
        return "nojson", None
