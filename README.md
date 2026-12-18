# GeoGuessr · R vs Z

Cada noche GitHub Actions descarga el desafío diario (clasificación de amigos), lo guarda en `docs/data.json`, y `docs/index.html` muestra la temporada, el historial y las estadísticas.

## Puesta en marcha

1. **Sed amigos en GeoGuessr** (el script lee la clasificación de amigos con tu cuenta).
2. **Crea un repo en GitHub** y sube esta carpeta tal cual (incluida `.github/`). Para usar GitHub Pages gratis el repo tiene que ser público: los nicks y las puntuaciones serán visibles.
3. **Nicks**: crea el secret `GEOGUESSR_NICKS` con el valor `R=nick1,Z=nick2` (nicks exactos de GeoGuessr). No los pongas en ningún archivo del repo.
4. **Cookie**: en el navegador del PC, con la sesión iniciada en geoguessr.com → F12 → Application (Almacenamiento) → Cookies → `www.geoguessr.com` → copia el valor de `_ncfa`.
   En el repo: Settings → Secrets and variables → Actions → New repository secret → nombre `GEOGUESSR_NCFA`, valor la cookie.
   Esa cookie da acceso a tu cuenta: no la pegues en el código ni se la pases a nadie.
5. **Web**: Settings → Pages → Deploy from a branch → `main` / `/docs`.
6. **Prueba**: pestaña Actions → «GeoGuessr diario» → Run workflow (después de que hayáis jugado los dos).

## Mantenimiento

- Si un día falla con «La cookie _ncfa ha caducado», GitHub te avisa por email: repite el paso 4 con una cookie nueva.
- Se ejecuta a las 22:30 y 23:40 (hora de Madrid en invierno). Si jugáis más tarde, cambia los `cron` del workflow (están en UTC).
- La temporada actual parte del marcador manual de `seed` en `config.json` (R 10 – Z 9, hasta el 18/12 incluido; los días hasta `until` no se vuelven a sumar). Las estadísticas por país solo cuentan desde que empieza el seguimiento automático.

## Si algo no cuadra

La API de GeoGuessr no es oficial y puede cambiar. Ejecútalo en local con:

```
pip install requests reverse_geocoder
GEOGUESSR_NCFA=tu_cookie python tracker/fetch.py --debug
```

Guarda las respuestas crudas en `debug/` para poder ajustar el parser.



