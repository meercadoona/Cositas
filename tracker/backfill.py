"""Recupera retos diarios pasados (de un solo uso). Prueba varias vías de la API no oficial.

  GEOGUESSR_NCFA=... GEOGUESSR_NICKS="R=nick1,Z=nick2" python tracker/backfill.py [--since 2026-07-29] [--all] [--debug]

Por defecto solo intenta los días que aún no están completos en data.json (--all para repetirlos todos).
Los logs solo muestran fechas, recuentos, códigos HTTP y nombres de campos (nunca nicks ni valores).
"""
import collections
import os
import datetime as dt
import json
import sys
import time

from common import (CONFIG, amount, get_raw, highscores, load_data, nick_map, parse_game,
                    players_from_highscores, save_data, session)

PAUSE = 0.5
STATS = collections.Counter()


def since_date():
    if "--since" in sys.argv:
        return sys.argv[sys.argv.index("--since") + 1]
    return json.loads(CONFIG.read_text()).get("streak_start", "2026-07-29")


def keys_summary(obj, depth=0):
    if depth > 3:
        return "…"
    if isinstance(obj, dict):
        return {k: keys_summary(v, depth + 1) for k, v in list(obj.items())[:20]}
    if isinstance(obj, list):
        return [keys_summary(obj[0], depth + 1)] if obj else []
    return type(obj).__name__


def walk(obj, t=None, nick=None):
    """Recorre JSON (parseando payloads en texto) y produce (dict, time, nick del autor)."""
    if isinstance(obj, str) and obj[:1] in "[{":
        try:
            obj = json.loads(obj)
        except ValueError:
            return
    if isinstance(obj, dict):
        t = obj.get("time") or obj.get("created") or t
        u = obj.get("user")
        if isinstance(u, dict) and u.get("nick"):
            nick = u["nick"]
        yield obj, t, nick
        for v in obj.values():
            yield from walk(v, t, nick)
    elif isinstance(obj, list):
        for v in obj:
            yield from walk(v, t, nick)


def day_of(t):
    if not t:
        return None
    try:
        return dt.datetime.fromisoformat(str(t).replace("Z", "+00:00")).astimezone(dt.timezone.utc).date().isoformat()
    except ValueError:
        return None


def is_daily(d):
    return "daily" in json.dumps(d).lower()


def read_feed(s, path, since, nicks, label):
    """Devuelve {día: {"challenges": {tok: daily}, "games": {alias: [(gameToken, daily, challengeToken)]}}}."""
    out = collections.defaultdict(lambda: {"challenges": {}, "games": collections.defaultdict(list), "plays": collections.defaultdict(list)})
    pag, pages, shown = None, 0, False
    while pages < 400:
        params = {"count": 26}
        if pag:
            params["paginationToken"] = pag
        st, j = get_raw(s, path, **params)
        if j is None:
            print(f"[{label}] HTTP {st}")
            break
        pages += 1
        oldest = "9999"
        for d, t, nick in walk(j):
            day = day_of(t)
            if day:
                oldest = min(oldest, day)
            if not day or day < since:
                continue
            ct, gt = d.get("challengeToken"), d.get("gameToken")
            if (ct or gt) and not shown:
                print(f"[{label}] campos de una partida: {sorted(d.keys())}")
                shown = True
            if ct:
                out[day]["challenges"][ct] = out[day]["challenges"].get(ct, False) or is_daily(d)
            alias = nicks.get((nick or "").lower())
            if gt and alias:
                out[day]["games"][alias].append((gt, is_daily(d), ct))
            if alias and ct and amount(d.get("points")) is not None:
                out[day]["plays"][alias].append((ct, bool(d.get("isDailyChallenge")), amount(d.get("points"))))
        pag = j.get("paginationToken") if isinstance(j, dict) else None
        if not pag or oldest < since:
            break
        time.sleep(PAUSE)
    print(f"[{label}] {pages} páginas, {len(out)} días")
    return out


def daily_list(s, since):
    st, j = get_raw(s, "/v3/challenges/daily-challenges/previous")
    found = {}
    for d, t, _ in walk(j or []):
        if d.get("token") and d.get("date"):
            day = day_of(d["date"])
            if day and day >= since:
                found[day] = d["token"]
    print(f"[lista] HTTP {st}, {len(found)} días")
    return found


def try_highscores(s, tok, nicks):
    for label, path, params in (
        ("highscores", f"/v3/results/highscores/{tok}", {"friends": "true", "limit": 26, "minRounds": 5}),
        ("highscores-sin-friends", f"/v3/results/highscores/{tok}", {"limit": 26}),
        ("scores", f"/v3/results/scores/{tok}/0/26", {"friends": "true"}),
    ):
        st, j = get_raw(s, path, **params)
        time.sleep(PAUSE)
        players, _ = players_from_highscores(j, nicks) if j is not None else ({}, 0)
        STATS[f"{label}: HTTP {st}{'' if j is None else (' con datos' if players else ' sin vosotros')}"] += 1
        if players:
            return players
    return {}


def try_games(s, info, tokens, expected):
    """Por gameToken de cada jugador (de los feeds)."""
    res = {}
    for alias in expected:
        cand = info["games"].get(alias, [])
        cand = sorted(cand, key=lambda x: not (x[1] or (x[2] in tokens)))
        for gt, daily, ct in cand[:3]:
            st, j = get_raw(s, f"/v3/games/{gt}")
            time.sleep(PAUSE)
            STATS[f"games ({alias}): HTTP {st}"] += 1
            if j and j.get("player"):
                p = parse_game(j)
                res[alias] = {"total": p["total"], "rounds": p["rounds"]}
                break
    return res


def main():
    since = since_date()
    nicks = nick_map()
    expected = set(nicks.values())
    s = session()

    data = load_data()
    days = {d["date"]: d for d in data["days"]}
    complete = {k for k, d in days.items() if set(d.get("players", {})) == expected and not d.get("unconfirmed")}
    if "--all" in sys.argv:
        complete = set()

    listed = daily_list(s, since)
    feed = read_feed(s, "/v4/feed/private", since, nicks, "feed propio")
    sources = [read_feed(s, "/v4/feed/friends", since, nicks, "feed amigos")]
    extra = os.environ.get("GEOGUESSR_NCFA_2")
    if extra:  # cookie de la otra cuenta (temporal): su feed propio tiene todo su historial
        sources.append(read_feed(session(extra), "/v4/feed/private", since, nicks, "feed de la otra cuenta"))
    for day, inf in ((d, i) for src in sources for d, i in src.items()):
        feed[day]["challenges"].update({k: v or feed[day]["challenges"].get(k, False) for k, v in inf["challenges"].items()})
        for a, lst in inf["games"].items():
            feed[day]["games"][a].extend(lst)
        for a, lst in inf["plays"].items():
            feed[day]["plays"][a].extend(lst)

    # token del diario de cada día: el que alguien tenga marcado como diario
    for day, inf in feed.items():
        dtoks = {ct for lst in inf["plays"].values() for ct, dly, _ in lst if dly}
        dtoks |= {ct for ct, dly in inf["challenges"].items() if dly}
        if day in listed:
            dtoks.add(listed[day])
        inf["points"] = {}
        for a, lst in inf["plays"].items():
            hit = [p for ct, dly, p in lst if dly or ct in dtoks]
            if hit:
                inf["points"][a] = hit[0]
    for a in sorted(expected):
        ds = sorted(d for d, inf in feed.items() if a in inf["points"])
        anyp = sorted(d for d, inf in feed.items() if inf["plays"].get(a))
        print(f"[feeds] {a}: diario con puntos en {len(ds)} días"
              + (f" ({ds[0]} → {ds[-1]})" if ds else "")
              + f"; alguna partida con puntos en {len(anyp)} días" + (f" ({anyp[0]} → {anyp[-1]})" if anyp else ""))

    todo = sorted(d for d in set(feed) | set(listed) if d not in complete)
    print(f"Días por intentar: {len(todo)} (ya completos: {len(complete)})")
    got, partial, miss = 0, 0, []
    for day in todo:
        info = feed[day]
        chosen, conf = None, False
        toks = dict(info["challenges"])
        if day in listed:
            toks[listed[day]] = True
        players = {}
        for tok, daily in sorted(toks.items(), key=lambda x: not x[1]):
            p = try_highscores(s, tok, nicks)
            if set(p) == expected:
                players, chosen, conf = p, tok, daily
                break
            if p and not players:
                players, chosen, conf = p, tok, daily
        if set(players) != expected:
            g = try_games(s, info, set(toks), expected)
            if len(g) > len(players):
                players, chosen, conf = g, None, any(x[1] for v in info["games"].values() for x in v)
        if set(players) != expected and set(info["points"]) == expected:
            # último recurso: solo el total de cada uno, sacado del feed (sin rondas)
            players, chosen, conf = {a: {"total": v, "rounds": []} for a, v in info["points"].items()}, None, True
            STATS["solo puntuación total (feed)"] += 1
        if not players:
            miss.append(day)
            continue
        entry = {"date": day, "players": {**days.get(day, {}).get("players", {}), **players}}
        if chosen:
            entry["token"] = chosen
        if not conf:
            entry["unconfirmed"] = True
        days[day] = entry
        if set(entry["players"]) == expected:
            got += 1
        else:
            partial += 1

    save_data(data, days)
    print("Respuestas de la API:")
    for k, v in sorted(STATS.items()):
        print(f"  {k}: {v}")
    total = (dt.datetime.now(dt.timezone.utc).date() - dt.date.fromisoformat(since)).days + 1
    have = sum(1 for d in days.values() if d["date"] >= since and set(d.get("players", {})) == expected)
    print(f"Resultado: +{got} días completos, +{partial} con un solo jugador, {len(miss)} sin datos. "
          f"Total completos: {have} de {total} días desde {since}.")
    if miss:
        print(f"Sin datos: del {miss[0]} al {miss[-1]} ({len(miss)} días)")


if __name__ == "__main__":
    main()
