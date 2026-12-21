"""Speicherorte des Servers und ihre Erreichbarkeit (Add-on: Fotos und Vorschaubilder auf dem Netzlaufwerk).

Die Datenbank liegt immer lokal (SQLite nie auf einem Netzlaufwerk). Fotos und Vorschaubilder können auf
einem Netzlaufwerk liegen, das Home Assistant unter /share oder /media einbindet. Fällt es aus, bleibt der
Einhängepunkt oft als leerer Ordner auf der lokalen Platte stehen; Schreiben dorthin würde den knappen
Speicher des Mini-PCs füllen. Mit `geraet_pruefen` gilt ein Ordner deshalb nur als erreichbar, wenn er
existiert und auf einem anderen Gerät liegt als die Datenbank (anderes `st_dev`, also wirklich eingehängt).

    s = Speicher(bilder=…, fotos=…, lokal=…, geraet_pruefen=True)
    s.stand()        {"bilder": bool, "fotos": bool, "netzlaufwerk": bool, "meldung": str | None}
    s.fotos_ok()     darf hochgeladen werden?

Hängendes Netzlaufwerk (Befund 21.12.2026): Eine CIFS-Einbindung meldet einen Ausfall oft erst nach 30 Sekunden und
mehr, so lange steht jeder Dateizugriff. Zugriffe für Bilder laufen darum in eigenen Threads mit Frist, damit sie nie
die Threads des Servers aufbrauchen:

    await s.lesen(arbeit)    Ergebnis von `arbeit()` oder `LaufwerkHaengt` nach spätestens `FRIST` Sekunden
    s.zugriff(arbeit)        dasselbe für Routen, die selbst schon in einem Thread laufen

Nach einer Störung lehnt `PAUSE` Sekunden lang alles sofort ab, danach probiert es ein einzelner Zugriff.
"""
from __future__ import annotations

import asyncio
import errno
import logging
import os
import queue
import threading
import time
from concurrent.futures import Future
from pathlib import Path

log = logging.getLogger(__name__)

GUELTIG = 5.0  # Sekunden: so lange gilt ein Ergebnis (stat auf einem Netzlaufwerk kann dauern)
MELDUNG = ("Das Netzlaufwerk ist nicht erreichbar. Blättern, Suchen und Prüfen gehen weiter, aber ohne eigene Fotos; "
           "Hochladen und Erkennung sind gesperrt, bis es wieder da ist.")

FRIST = 5.0     # Sekunden: so lange darf ein Dateizugriff dauern, dann gilt das Netzlaufwerk als gestört
PAUSE = 15.0    # Sekunden nach einer Störung ohne neuen Versuch
FAEDEN = 16     # höchstens so viele Zugriffe zugleich
LEERLAUF = 30.0  # Sekunden, nach denen ein unbeschäftigter Thread endet
# Diese Fehler betreffen nur die eine Datei, nicht das Laufwerk
NUR_DATEI = {errno.ENOENT, errno.ENOTDIR, errno.EISDIR, errno.EACCES, errno.EPERM, errno.ENAMETOOLONG, errno.EINVAL,
             errno.ELOOP}


class LaufwerkHaengt(OSError):
    """Das Netzlaufwerk antwortet gerade nicht (Frist abgelaufen, gestört oder noch in der Pause danach)."""


class _Faeden:
    """Kleiner Vorrat an Daemon-Threads. Anders als `ThreadPoolExecutor` hält ein hängender Zugriff das Beenden des
    Servers nicht auf."""

    def __init__(self, hoechstens: int):
        self.hoechstens = hoechstens
        self._auftraege: queue.Queue = queue.Queue()
        self._sperre = threading.Lock()
        self._anzahl = 0

    def starten(self, arbeit) -> Future:
        zusage: Future = Future()
        self._auftraege.put((zusage, arbeit))
        with self._sperre:
            if self._anzahl < self.hoechstens:
                self._anzahl += 1
                threading.Thread(target=self._laufen, name="Laufwerk", daemon=True).start()
        return zusage

    def _laufen(self) -> None:
        while True:
            try:
                zusage, arbeit = self._auftraege.get(timeout=LEERLAUF)
            except queue.Empty:
                with self._sperre:
                    if self._auftraege.empty():
                        self._anzahl -= 1
                        return
                continue
            if not zusage.set_running_or_notify_cancel():   # niemand wartet mehr darauf
                continue
            try:
                zusage.set_result(arbeit())
            except BaseException as f:
                zusage.set_exception(f)
            del zusage, arbeit


class Speicher:
    def __init__(self, bilder: Path, fotos: Path, lokal: Path, geraet_pruefen: bool = False):
        self.bilder = Path(bilder)
        self.fotos = Path(fotos)
        self.lokal = Path(lokal)          # Ordner der Datenbank (Vergleich des Geräts)
        self.geraet_pruefen = geraet_pruefen
        self._sperre = threading.Lock()
        self._zeit = 0.0
        self._stand: dict | None = None
        self._pruefung: threading.Event | None = None   # läuft gerade eine Prüfung?
        self._faeden = _Faeden(FAEDEN)
        self._stoer_sperre = threading.Lock()
        self._pause_bis = 0.0             # 0: keine Störung

    def _erreichbar(self, ordner: Path) -> bool:
        if not self.geraet_pruefen:  # PC und lokale Kopien: Ordner entstehen bei Bedarf, nichts sperren
            return True
        try:
            lokal = os.stat(self.lokal).st_dev
            if not ordner.is_dir():
                # Unterordner (fotos/, bilder/) auf einem frisch eingehängten Laufwerk anlegen, nie lokal
                if not ordner.parent.is_dir() or os.stat(ordner.parent).st_dev == lokal:
                    return False
                ordner.mkdir(exist_ok=True)
            return os.stat(ordner).st_dev != lokal
        except OSError:
            return False

    def _pruefen(self, fertig: threading.Event | None = None) -> None:
        bilder = fotos = False
        try:
            bilder, fotos = self._erreichbar(self.bilder), self._erreichbar(self.fotos)
        finally:
            with self._sperre:
                self._stand = {"bilder": bilder, "fotos": fotos, "netzlaufwerk": self.geraet_pruefen,
                               "meldung": None if bilder and fotos else MELDUNG}
                self._zeit = time.monotonic()
                self._pruefung = None
            if fertig is not None:
                fertig.set()

    def stand(self) -> dict:
        """Zwischengespeicherter Stand. Es läuft höchstens eine Prüfung zugleich, in einem eigenen Thread. Währenddessen
        bekommen alle anderen den letzten Stand; dauert sie länger als `FRIST`, gilt das Laufwerk als nicht erreichbar."""
        if not self.geraet_pruefen:
            return {"bilder": True, "fotos": True, "netzlaufwerk": False, "meldung": None}
        neu = None
        with self._sperre:
            if self._stand is not None and time.monotonic() - self._zeit <= GUELTIG:
                return dict(self._stand)
            if self._pruefung is None:
                neu = self._pruefung = threading.Event()
        if neu is not None:
            threading.Thread(target=self._pruefen, args=(neu,), name="Laufwerkspruefung", daemon=True).start()
            if not neu.wait(FRIST):
                with self._sperre:
                    if self._pruefung is neu:   # hängt noch: gilt für alle, bis die Prüfung doch fertig wird
                        self._stand = self._weg()
        with self._sperre:
            return dict(self._stand) if self._stand is not None else self._weg()

    @staticmethod
    def _weg() -> dict:
        return {"bilder": False, "fotos": False, "netzlaufwerk": True, "meldung": MELDUNG}

    # ------------------------------------------------------------ Zugriffe mit Frist

    def _versuchen(self) -> bool:
        """Darf jetzt zugegriffen werden? Nach der Pause einer Störung genau einer auf Probe."""
        with self._stoer_sperre:
            if not self._pause_bis:
                return True
            jetzt = time.monotonic()
            if jetzt < self._pause_bis:
                return False
            self._pause_bis = jetzt + FRIST + 1   # so lange warten die anderen auf das Ergebnis der Probe
            return True

    def _gestoert(self, grund: str) -> None:
        with self._stoer_sperre:
            neu, self._pause_bis = not self._pause_bis, time.monotonic() + PAUSE
        if neu:
            log.warning("Das Netzlaufwerk antwortet nicht (%s). Bilder kommen so lange von Scryfall.", grund)

    def _geklappt(self) -> None:
        if self._pause_bis:
            with self._stoer_sperre:
                self._pause_bis = 0.0
            log.info("Das Netzlaufwerk antwortet wieder.")

    def _auswerten(self, fehler: OSError) -> bool:
        """Betrifft der Fehler das ganze Laufwerk? Dann beginnt die Pause."""
        if fehler.errno in NUR_DATEI:
            self._geklappt()
            return False
        self._gestoert(str(fehler))
        return True

    async def lesen(self, arbeit, frist: float | None = None):
        """`arbeit()` in einem eigenen Thread. `LaufwerkHaengt`, wenn das Laufwerk gestört ist oder die Frist (Standard
        `FRIST`) abläuft; Fehler nur dieser Datei (z. B. FileNotFoundError) kommen unverändert an."""
        if not self._versuchen():
            raise LaufwerkHaengt("Das Netzlaufwerk antwortet gerade nicht.")
        dauer = FRIST if frist is None else frist
        zusage = asyncio.wrap_future(self._faeden.starten(arbeit))
        try:
            await asyncio.wait({zusage}, timeout=dauer)
        finally:   # Frist um oder Anfrage abgebrochen: auf das Ergebnis wartet niemand mehr
            rechtzeitig = zusage.done()
            zusage.cancel()
        if not rechtzeitig:
            self._gestoert(f"keine Antwort in {dauer:g} s")
            raise LaufwerkHaengt("Das Netzlaufwerk antwortet nicht.")
        return self._ergebnis(zusage)

    def zugriff(self, arbeit, frist: float | None = None):
        """Wie `lesen`, für Code, der schon in einem Thread läuft."""
        if not self._versuchen():
            raise LaufwerkHaengt("Das Netzlaufwerk antwortet gerade nicht.")
        dauer = FRIST if frist is None else frist
        zusage = self._faeden.starten(arbeit)
        fertig = threading.Event()
        zusage.add_done_callback(lambda _: fertig.set())
        if not fertig.wait(dauer):
            zusage.cancel()
            self._gestoert(f"keine Antwort in {dauer:g} s")
            raise LaufwerkHaengt("Das Netzlaufwerk antwortet nicht.")
        return self._ergebnis(zusage)

    def _ergebnis(self, zusage):
        try:
            wert = zusage.result()
        except OSError as f:
            if self._auswerten(f):
                raise LaufwerkHaengt(f"Das Netzlaufwerk ist gestört: {f}") from f
            raise
        self._geklappt()
        return wert

    def fotos_ok(self) -> bool:
        return self.stand()["fotos"]

    def bilder_ok(self) -> bool:
        return self.stand()["bilder"]
