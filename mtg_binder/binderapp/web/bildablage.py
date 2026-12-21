"""Vorschaubilder auf dem Netzlaufwerk: ausliefern und Bestand kennen, ohne dass ein hängendes Laufwerk stört.

    Bildablage(ordner, speicher)       ASGI-App für `/bilder/`: ganze Datei in einem Zug mit Frist, sonst 503. Die
                                       Oberfläche nimmt dann das Bild von Scryfall (Fehlerereignis des Bilds).
    Vorschaubestand(ordner).fehlend()  Drucke ohne Vorschaubild. Einmal gefundene Bilder merkt er sich, statt bei
                                       jeder Nachfrage der PC-Erkennung (alle 2 Minuten) jede Datei neu zu prüfen.
"""
from __future__ import annotations

import errno
import os
import stat
import threading
import time
from pathlib import Path

from starlette.exceptions import HTTPException
from starlette.datastructures import Headers
from starlette.responses import FileResponse, PlainTextResponse, Response
from starlette.staticfiles import NotModifiedResponse, StaticFiles

from binderapp.web.speicher import PAUSE, LaufwerkHaengt

EINZELN = 200               # bis zu so viele unbekannte Drucke einzeln prüfen, sonst den Ordner einmal auflisten
NEU_PRUEFEN = 24 * 3600.0   # Sekunden, nach denen der gemerkte Bestand verfällt (von Hand gelöschte Dateien)


class Bildablage(StaticFiles):
    """Wie `StaticFiles`, aber Suchen und Lesen laufen zusammen in den Threads von `Speicher`. Weil die Antwort erst
    mit dem ganzen Bild beginnt, bricht sie nie mitten im Bild ab."""

    def __init__(self, ordner: Path, speicher):
        super().__init__(directory=ordner, check_dir=False)
        self.config_checked = True   # die Prüfung des Ordners würde selbst auf das Laufwerk warten
        self.speicher = speicher

    async def get_response(self, path: str, scope) -> Response:
        if scope["method"] not in ("GET", "HEAD"):
            raise HTTPException(status_code=405, headers={"Allow": "GET, HEAD"})

        def lesen():
            pfad, angaben = self.lookup_path(path)
            if angaben is None or not stat.S_ISREG(angaben.st_mode):
                return None
            with open(pfad, "rb") as f:
                return pfad, os.fstat(f.fileno()), f.read()
        try:
            gefunden = await self.speicher.lesen(lesen)
        except LaufwerkHaengt:
            return PlainTextResponse("Das Netzlaufwerk antwortet nicht.", 503, {"Retry-After": f"{PAUSE:.0f}"})
        except PermissionError:
            raise HTTPException(status_code=401)
        except OSError as f:
            if f.errno in (errno.ENOENT, errno.ENAMETOOLONG, errno.EINVAL, errno.ENOTDIR):
                raise HTTPException(status_code=404)
            raise
        except ValueError:   # z. B. Nullzeichen im Pfad
            raise HTTPException(status_code=404)
        if gefunden is None:
            raise HTTPException(status_code=404)
        pfad, angaben, inhalt = gefunden
        kopf = FileResponse(pfad, stat_result=angaben)   # nur für Typ, ETag und Datum wie bisher
        if self.is_not_modified(kopf.headers, Headers(scope=scope)):
            return NotModifiedResponse(kopf.headers)
        return Response(inhalt, media_type=kopf.media_type,
                        headers={n: kopf.headers[n] for n in ("etag", "last-modified")})


class Vorschaubestand:
    def __init__(self, ordner: Path, breiten: tuple[int, ...]):
        self.ordner = Path(ordner)
        self.breiten = tuple(breiten)
        self._sperre = threading.Lock()
        self._da: set[str] = set()
        self._stand: object = None
        self._seit = 0.0

    def fehlend(self, ids: list[str], stand: object = None) -> list[str]:
        """Drucke, denen eine der Breiten fehlt, in der Reihenfolge von `ids`. `stand`: ändert er sich („Datenbank
        löschen“ entfernt auch die Bilder), beginnt der Bestand neu. Läuft schon eine Suche (langsames Laufwerk),
        kommt `BlockingIOError`; ihr Ergebnis steht beim nächsten Mal bereit."""
        if not self._sperre.acquire(blocking=False):
            raise BlockingIOError(errno.EAGAIN, "Die Vorschaubilder werden gerade noch gesucht.")
        try:
            if stand != self._stand or time.monotonic() - self._seit > NEU_PRUEFEN:
                self._da, self._stand, self._seit = set(), stand, time.monotonic()
            offen = [i for i in ids if i not in self._da]
            if len(offen) > EINZELN:
                try:
                    with os.scandir(self.ordner) as eintraege:
                        namen = {e.name for e in eintraege}
                except FileNotFoundError:
                    namen = set()
                self._da.update(i for i in offen if all(f"{i}_{b}.webp" in namen for b in self.breiten))
            else:
                self._da.update(i for i in offen if all((self.ordner / f"{i}_{b}.webp").is_file()
                                                        for b in self.breiten))
            return [i for i in offen if i not in self._da]
        finally:
            self._sperre.release()
