"""Recupera retos diarios pasados (de un solo uso). Prueba varias fuentes de la API no oficial.

  GEOGUESSR_NCFA=... GEOGUESSR_NICKS="R=nick1,Z=nick2" python tracker/backfill.py [--since 2026-07-29] [--debug]

Los logs solo muestran fechas, recuentos y nombres de campos (nunca nicks ni valores).
"""
import datetime as dt
import json
import sys
import time

from common import CONFIG, get, highscores, load_data, nick_map, players_from_highscores, save_data, session

PAUSE = 0.6


def since_date():
    if "--since" in sys.argv:
        return sys.argv[sys.argv.index("--since") + 1]
    cfg = json.loads(CONFIG.read_text())
    return cfg.get("streak_start", "2026-07-29")


def keys_summary(obj, depth=0):
    """Estructura (solo nombres de campos) para depurar sin exponer datos."""
    if depth > 3:
        return "…"
    if isinstance(obj, dict):
        return {k: keys_summary(v, depth + 1) for k, v in list(obj.items())[:15]}
    if isinstance(obj, list):
        return [keys_summary(obj[0], depth + 1)] if obj else []
    return type(obj).__name__


def walk(obj, parent_time=None):
    """Recorre JSON (parseando payloads que vienen como texto) y produce (dict, time)."""
    if isinstance(obj, str) and obj[:1] in "[{":
        try:
            obj = json.loads(obj)
        except ValueError:
            return
    if isinstance(obj, dict):
        t = obj.get("time") or obj.get("created") or obj.get("date") or parent_time
        yield obj, t
        for v in obj.values():
            yield from walk(v, t)
    elif isinstance(obj, list):
        for v in obj:
            yield from walk(v, parent_time)


def day_of(t):
    if not t:
        return None
    try:
        return dt.datetime.fromisoformat(str(t).replace("Z", "+00:00")).astimezone(dt.timezone.utc).date().isoformat()
    except ValueError:
        return str(t)[:10] if len(str(t)) >= 10 and str(t)[4] == "-" else None


# ---------- fuente 1: lista de retos diarios anteriores ----------
def from_daily_list(s, since):
    found = {}
    for path in ("/v3/challenges/daily-challenges/previous",):
        offset = 0
        while offset < 400:
            j = get(s, path, allow_fail=True, offset=offset, limit=26)
            if j is None:
                print(f"[lista] {path}: no disponible")
                break
            if offset == 0:
                print(f"[lista] estructura: {json.dumps(keys_summary(j))[:600]}")
            new = 0
            for d, t in walk(j):
                tok = d.get("token") or d.get("challengeToken")
                day = day_of(d.get("date") or t)
                if tok and day and day >= since and day not in found:
                    found[day] = [(tok, True)]
                    new += 1
            items = j if isinstance(j, list) else next((v for v in j.values() if isinstance(v, list)), []) if isinstance(j, dict) else []
            oldest = min((day_of(d.get("date") or t) or "9" for d, t in walk(j) if d.get("token") or d.get("challengeToken")), default="0")
            if not items or new == 0 or oldest < since:
                break
            offset += len(items)
            time.sleep(PAUSE)
    print(f"[lista] {len(found)} días encontrados")
    return found


# ---------- fuente 2: feed de actividad ----------
def from_feed(s, since):
    found = {}
    pag, pages = None, 0
    while pages < 150:
        params = {"count": 26}
        if pag:
            params["paginationToken"] = pag
        j = get(s, "/v4/feed/private", allow_fail=True, **params)
        if j is None:
            print("[feed] no disponible")
            break
        if pages == 0:
            print(f"[feed] estructura: {json.dumps(keys_summary(j))[:600]}")
        pages += 1
        oldest = "9999"
        for d, t in walk(j):
            tok = d.get("challengeToken")
            day = day_of(t)
            if day:
                oldest = min(oldest, day)
            if tok and day and day >= since:
                daily = "daily" in json.dumps(d).lower()
                lst = found.setdefault(day, [])
                if tok not in [x[0] for x in lst]:
                    lst.append((tok, daily))
        pag = j.get("paginationToken") if isinstance(j, dict) else None
        if not pag or oldest < since:
            break
        time.sleep(PAUSE)
    print(f"[feed] {pages} páginas, {len(found)} días con retos")
    return found


def main():
    since = since_date()
    nicks = nick_map()
    s = session()
    expected = set(nicks.values())

    cands = from_daily_list(s, since)
    for day, lst in from_feed(s, since).items():
        cands.setdefault(day, [])
        for x in lst:
            if x[0] not in [c[0] for c in cands[day]]:
                cands[day].append(x)

    data = load_data()
    days = {d["date"]: d for d in data["days"]}
    ok, partial, miss = 0, 0, []
    for day in sorted(cands):
        best = None
        for tok, daily in sorted(cands[day], key=lambda x: not x[1]):  # primero los marcados como diarios
            players, _ = players_from_highscores(highscores(s, tok, allow_fail=True), nicks)
            time.sleep(PAUSE)
            if set(players) == expected and (daily or best is None):
                best = (tok, players, daily)
                break
            if players and best is None:
                best = (tok, players, daily)
        if not best:
            miss.append(day)
            continue
        tok, players, daily = best
        days[day] = {"date": day, "token": tok, "players": players, **({} if daily else {"unconfirmed": True})}
        if set(players) == expected:
            ok += 1
        else:
            partial += 1

    save_data(data, days)
    start = dt.date.fromisoformat(since)
    total = (dt.datetime.now(dt.timezone.utc).date() - start).days + 1
    print(f"Resultado: {ok} días completos, {partial} con un solo jugador, {len(miss)} sin datos "
          f"(de {total} días desde {since}).")
    if miss:
        print("Sin datos: " + ", ".join(miss[:40]) + (" …" if len(miss) > 40 else ""))


if __name__ == "__main__":
    main()
