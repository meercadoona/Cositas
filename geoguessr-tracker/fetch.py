"""Descarga el desafío diario de GeoGuessr (clasificación de amigos) y lo guarda en docs/data.json.

Uso:
  GEOGUESSR_NCFA=xxxx python tracker/fetch.py           # normal
  GEOGUESSR_NCFA=xxxx python tracker/fetch.py --debug   # además guarda las respuestas crudas en debug/
"""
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


def session() -> requests.Session:
    cookie = os.environ.get("GEOGUESSR_NCFA")
    if not cookie:
        sys.exit("Falta la variable de entorno GEOGUESSR_NCFA (cookie _ncfa).")
    s = requests.Session()
    s.cookies.set("_ncfa", cookie, domain="www.geoguessr.com")
    s.headers["User-Agent"] = "Mozilla/5.0 (personal daily-challenge tracker)"
    return s


def get(s, path, **params):
    r = s.get(f"{API}{path}", params=params, timeout=30)
    if r.status_code in (401, 403):
        sys.exit(f"{path}: {r.status_code}. La cookie _ncfa ha caducado o no es válida: renuévala.")
    r.raise_for_status()
    j = r.json()
    if DEBUG:
        DEBUG_DIR.mkdir(exist_ok=True)
        name = path.strip("/").replace("/", "_")
        (DEBUG_DIR / f"{name}.json").write_text(json.dumps(j, indent=2, ensure_ascii=False))
    return j


# ---------- país de cada ubicación ----------
_rg = None


def country_of(lat, lng):
    global _rg
    if lat is None or lng is None:
        return None
    if _rg is None:
        import reverse_geocoder  # offline, sin llamadas de red

        _rg = reverse_geocoder
    return _rg.search([(lat, lng)], mode=1)[0]["cc"]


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


def parse_game(game):
    """game = objeto de partida de la API (rounds + player.guesses)."""
    player = game.get("player", {})
    rounds = game.get("rounds", [])
    guesses = player.get("guesses", [])
    out = []
    for rnd, g in zip(rounds, guesses):
        code = rnd.get("streakLocationCode")
        out.append({
            "score": amount(pick(g, "roundScoreInPoints", "roundScore")),
            "dist_m": round(float(pick(g, "distanceInMeters", default=0) or 0)),
            "time_s": pick(g, "time"),
            "country": (code.upper() if code else country_of(rnd.get("lat"), rnd.get("lng"))),
            "guess_country": country_of(g.get("lat"), g.get("lng")),
        })
    return {
        "nick": player.get("nick"),
        "id": player.get("id"),
        "total": amount(player.get("totalScore")),
        "rounds": out,
    }


def main():
    cfg = json.loads(CONFIG.read_text())
    # Nicks desde el secret GEOGUESSR_NICKS ("R=nick1,Z=nick2") para no publicarlos en el repo
    env = os.environ.get("GEOGUESSR_NICKS", "")
    pairs = [x.split("=", 1) for x in env.split(",") if "=" in x]
    if pairs:
        by_nick = {nick.strip().lower(): alias.strip() for alias, nick in pairs}
    else:
        by_nick = {p["nick"].lower(): p["alias"] for p in cfg["players"] if p.get("nick")}
    if not by_nick:
        sys.exit("Falta el secret GEOGUESSR_NICKS (formato: R=nick1,Z=nick2).")
    s = session()

    today = get(s, "/v3/challenges/daily-challenges/today")
    token = today["token"]
    date = (today.get("date") or dt.datetime.utcnow().isoformat())[:10]

    hs = get(s, f"/v3/results/highscores/{token}", friends="true", limit=26, minRounds=5)
    items = hs.get("items", hs if isinstance(hs, list) else [])

    players = {}
    for it in items:
        game = it.get("game")
        if game:
            p = parse_game(game)
        else:  # sin detalle: solo total
            p = {"nick": it.get("playerName"), "id": it.get("userId"),
                 "total": amount(it.get("totalScore")), "rounds": []}
        if p["total"] is None:
            p["total"] = sum(r["score"] or 0 for r in p["rounds"])
        alias = by_nick.get((p["nick"] or "").lower())
        if alias:
            players[alias] = {k: p[k] for k in ("total", "rounds")}

    data = json.loads(DATA.read_text()) if DATA.exists() else {"days": []}
    days = {d["date"]: d for d in data["days"]}
    if not players:
        # sin imprimir nicks: los logs de Actions de un repo público son públicos
        print(f"{date}: ningún jugador configurado ha terminado aún el reto ({len(items)} resultados de amigos).")
    else:
        prev = days.get(date, {}).get("players", {})
        days[date] = {"date": date, "token": token, "players": {**prev, **players}}
        print(f"{date}: " + ", ".join(f"{a} {v['total']}" for a, v in players.items()))

    data["days"] = sorted(days.values(), key=lambda d: d["date"])
    data["updated"] = dt.datetime.utcnow().replace(microsecond=0).isoformat() + "Z"
    DATA.write_text(json.dumps(data, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
