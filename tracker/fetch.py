"""Descarga el desafío diario de hoy (clasificación de amigos) y lo guarda en docs/data.json.

  GEOGUESSR_NCFA=... GEOGUESSR_NICKS="R=nick1,Z=nick2" python tracker/fetch.py [--debug]
"""
import datetime as dt

from common import get, highscores, load_data, nick_map, players_from_highscores, save_data, session


def main():
    nicks = nick_map()
    s = session()
    today = get(s, "/v3/challenges/daily-challenges/today")
    token = today["token"]
    date = (today.get("date") or dt.datetime.now(dt.timezone.utc).isoformat())[:10]

    players, n = players_from_highscores(highscores(s, token), nicks)
    data = load_data()
    days = {d["date"]: d for d in data["days"]}
    if not players:
        # sin imprimir nicks: los logs de Actions de un repo público son públicos
        print(f"{date}: ningún jugador configurado ha terminado aún el reto ({n} resultados de amigos).")
    else:
        prev = days.get(date, {}).get("players", {})
        days[date] = {"date": date, "token": token, "players": {**prev, **players}}
        print(f"{date}: " + ", ".join(f"{a} {v['total']}" for a, v in players.items()))
    save_data(data, days)


if __name__ == "__main__":
    main()
