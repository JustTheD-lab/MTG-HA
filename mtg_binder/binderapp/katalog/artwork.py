"""Bildkennung (Scryfall `illustration_id`) je Druck der Sammlung, für den Filter „Mehrfach: gleiches Artwork“
(Wunsch des Nutzers, 02.01.2027: Karten zum Verkaufen oder Tauschen finden, die doppelt da sind).

Dieselbe Illustration hat bei Scryfall in jedem Set und jeder Sprache dieselbe Kennung. Der Katalog enthält sie nicht,
deshalb holt das Add-on sie nur für die Drucke, die in der Sammlung liegen (`/cards/collection`, 75 je Anfrage), und
merkt sie in der Tabelle `artwork` der App-Datenbank (ab Version 30, abgeleitete Daten ohne Historie). Eine leere
Kennung heißt „Scryfall kennt keine“; dann und solange eine Zeile fehlt, gilt der gleiche Druck (Set und Nummer) als
gleiches Artwork (`web/kisten.py`). Läuft nur im Add-on, nur Standardbibliothek.
"""
from __future__ import annotations

import logging
import threading
from contextlib import closing
from pathlib import Path

from binderapp.db import datenbank
from binderapp.katalog.abgleich import API, NACH_FEHLER, TAKT, UUID, Scryfall

log = logging.getLogger("binderapp.katalog")

AB_VERSION = 30
JE_ANFRAGE = 75
SQL_OFFEN = ("FROM karte k WHERE k.scryfall_id IS NOT NULL AND k.scryfall_id <> ''"
             " AND NOT EXISTS (SELECT 1 FROM artwork a WHERE a.scryfall_id = k.scryfall_id)")


def aus_karte(karte: dict) -> str:
    """Bildkennung der Karte, bei zweiseitigen Karten die der Vorderseite; "" ohne Kennung."""
    seiten = [s for s in karte.get("card_faces") or [] if isinstance(s, dict)]
    for quelle in (karte, *seiten[:1]):
        wert = quelle.get("illustration_id")
        if isinstance(wert, str) and UUID.match(wert):
            return wert
    return ""


def offen(con, nutzer: int) -> int:
    """Drucke der Sammlung, deren Bildkennung noch nicht abgefragt ist (0 vor Version 30)."""
    if datenbank.version(con) < AB_VERSION:
        return 0
    return con.execute(f"SELECT COUNT(DISTINCT k.scryfall_id) {SQL_OFFEN} AND k.nutzer_id = ?", (nutzer,)).fetchone()[0]


def nachholen(pfad: Path, scryfall=None, halt=lambda: False) -> int:
    """Holt alle fehlenden Kennungen; jeder Block ist eine kurze Transaktion, ein Abbruch macht beim nächsten Mal
    weiter. Wirft `AbgleichFehler`, wenn Scryfall nicht erreichbar ist."""
    with closing(datenbank.verbinden(pfad)) as con:
        if datenbank.version(con) < AB_VERSION:
            return 0
        ids = [z[0] for z in con.execute(f"SELECT DISTINCT k.scryfall_id {SQL_OFFEN} ORDER BY 1")]
        # Kennungen, die keine sind, würden die ganze Anfrage scheitern lassen
        gueltig = [i for i in ids if UUID.match(i)]
        bloecke = [[(i, "") for i in ids if not UUID.match(i)]]
        scryfall = scryfall or Scryfall()
        zahl = 0
        for anfang in range(0, len(gueltig) + JE_ANFRAGE, JE_ANFRAGE):
            for zeilen in bloecke:
                if zeilen:
                    with datenbank.schreiben(con):
                        con.executemany("INSERT OR REPLACE INTO artwork (scryfall_id, illustration_id) VALUES (?, ?)",
                                        zeilen)
                    zahl += len(zeilen)
            teil = gueltig[anfang:anfang + JE_ANFRAGE]
            if not teil or halt():
                break
            antwort = scryfall.anfrage(f"{API}/cards/collection", {"identifiers": [{"id": i} for i in teil]})
            gefunden = {k["id"]: aus_karte(k) for k in antwort.get("data") or []
                        if isinstance(k, dict) and isinstance(k.get("id"), str)}
            bloecke = [[(i, gefunden.get(i, "")) for i in teil]]
        return zahl


class Artworkabgleich(threading.Thread):
    """Add-on: schaut stündlich nach neuen Drucken in der Sammlung. Fehler landen im Protokoll."""

    def __init__(self, datenbank_pfad: Path):
        super().__init__(daemon=True, name="artworkabgleich")
        self.pfad = Path(datenbank_pfad)
        self.halt = threading.Event()

    def run(self) -> None:
        self.halt.wait(30)   # erst den Serverstart abwarten
        while not self.halt.is_set():
            pause = TAKT
            try:
                zahl = nachholen(self.pfad, halt=self.halt.is_set) if self.pfad.is_file() else 0
                if zahl:
                    log.info("Bildkennungen: %s Drucke nachgeholt", zahl)
            except Exception as fehler:   # nie den Server stören; nach einem Fehler länger warten
                log.warning("Bildkennungen nachholen fehlgeschlagen (nächster Versuch in %s Stunden): %s",
                            NACH_FEHLER // 3600, fehler)
                pause = NACH_FEHLER
            self.halt.wait(pause)
