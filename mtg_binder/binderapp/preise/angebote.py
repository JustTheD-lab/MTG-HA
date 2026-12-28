"""Eigene Angebotspreise aus dem CSV-Export von TCG PowerTools (28.12.2026), für die Bilder des Trade-Binders.

Cardmarket gibt Privatkonten keinen Zugang zur Schnittstelle und sperrt Abrufe der Website (nicht umgehen); eine
öffentliche Schnittstelle von TCG PowerTools ist nicht bekannt. Der Nutzer lädt deshalb den Export „Stock“ hoch.

Gespeichert wird nur der letzte Stand, in der Tabelle `dienst` (Zeile `powertools`): kein Sammlungsinhalt, sondern ein
Abbild von außen, das jeder Import ganz ersetzt, deshalb ohne Historie. „Datenbank löschen“ entfernt es mit.

Zugeordnet wird über Cardmarket-Produkt (oder Scryfall-ID), Foil, Sprache und Zustand. Passen mehrere Angebote mit
verschiedenen Preisen, wählt die App keines aus, sondern nennt die Spanne.
"""
from __future__ import annotations

import csv
import io
import json
import re

from binderapp.db.seiten import Fehler

DIENST = "powertools"
MAX_BYTES = 10 * 1024 * 1024
PREIS_MAX = 100_000

# Spaltennamen ohne Groß- und Kleinschreibung, Leer- und Sonderzeichen. Die erste passende Spalte gilt.
SPALTEN = {
    "cm": ("cardmarketid", "idproduct", "productid"),
    "scryfall": ("scryfallid",),
    "foil": ("isfoil", "foil"),
    "sprache": ("language", "sprache"),
    "zustand": ("condition", "zustand"),
    "preis": ("price", "preis"),
}
SPRACHEN = {
    "english": "en", "englisch": "en", "german": "de", "deutsch": "de", "french": "fr", "italian": "it",
    "spanish": "es", "portuguese": "pt", "japanese": "ja", "jp": "ja", "korean": "ko", "kr": "ko", "russian": "ru",
    "schinese": "zhs", "simplifiedchinese": "zhs", "chinesesimplified": "zhs", "tchinese": "zht",
    "traditionalchinese": "zht", "chinesetraditional": "zht",
}
SPRACH_CODES = frozenset(SPRACHEN.values())
ZUSTAENDE = {
    "mt": "MT", "mint": "MT", "nm": "NM", "nearmint": "NM", "ex": "EX", "excellent": "EX", "gd": "GD", "good": "GD",
    "lp": "LP", "lightplayed": "LP", "lightlyplayed": "LP", "pl": "PL", "played": "PL", "po": "PO", "poor": "PO",
}
JA = frozenset({"true", "1", "x", "yes", "y", "ja", "foil"})
NEIN = frozenset({"", "false", "0", "no", "n", "nein", "normal", "nonfoil"})


def _schlicht(text) -> str:
    return re.sub(r"[^a-z0-9]", "", str(text or "").lower())


def zustand(text) -> str | None:
    """Kürzel von Cardmarket (NM, EX …) oder None, wenn unbekannt."""
    return ZUSTAENDE.get(_schlicht(text))


def _sprache(text) -> str | None:
    s = _schlicht(text)
    return s if s in SPRACH_CODES else SPRACHEN.get(s)


def _preis(text) -> float | None:
    t = re.sub(r"[€\s\u00a0]", "", text)
    if "," in t:   # 1.234,50 oder 2,50
        t = t.replace(".", "").replace(",", ".") if t.rfind(",") > t.rfind(".") else t.replace(",", "")
    if not re.fullmatch(r"\d{1,6}(\.\d+)?", t):
        return None
    wert = round(float(t), 2)
    return wert if 0 < wert <= PREIS_MAX else None


def lesen(daten: bytes) -> tuple[list[dict], int]:
    """(Angebote, übersprungene Zeilen) aus der CSV. Übersprungen wird jede Zeile, die sich nicht sicher lesen lässt."""
    try:
        text = daten.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = daten.decode("cp1252", errors="replace")
    kopfzeile = text.split("\n", 1)[0]
    trenner = max(",;\t", key=kopfzeile.count)
    try:
        zeilen = list(csv.reader(io.StringIO(text, newline=""), delimiter=trenner))
    except csv.Error:
        raise Fehler("Die Datei lässt sich nicht als CSV lesen.")
    kopf = [_schlicht(s) for s in zeilen[0]] if zeilen else []
    wo = {feld: next((kopf.index(n) for n in namen if n in kopf), None) for feld, namen in SPALTEN.items()}
    fehlt = [n for n, da in (("cardmarketId", wo["cm"] is not None or wo["scryfall"] is not None),
                             ("isFoil", wo["foil"] is not None), ("price", wo["preis"] is not None)) if not da]
    if fehlt:
        raise Fehler(f"In der Datei fehlt die Spalte {', '.join(f'„{n}“' for n in fehlt)}. Bitte in TCG PowerTools den "
                     "Bestand (Stock) als CSV exportieren.")
    angebote, uebersprungen = [], 0
    for z in zeilen[1:]:
        if not any(s.strip() for s in z):
            continue

        def feld(name):
            i = wo[name]
            return z[i].strip() if i is not None and i < len(z) else ""
        cm = int(feld("cm")) if re.fullmatch(r"[0-9]{1,12}", feld("cm")) else None
        sid = feld("scryfall").lower() or None
        preis, foil = _preis(feld("preis")), _schlicht(feld("foil"))
        sprache, erhaltung = _sprache(feld("sprache")), zustand(feld("zustand"))
        if ((cm is None and sid is None) or preis is None or foil not in JA | NEIN
                or (feld("sprache") and sprache is None) or (feld("zustand") and erhaltung is None)):
            uebersprungen += 1
            continue
        angebote.append({"cm": cm, "sid": sid, "foil": foil in JA, "sprache": sprache, "zustand": erhaltung,
                         "preis": preis})
    if not angebote:
        raise Fehler("In der Datei steht kein Angebot mit lesbarem Preis.")
    return angebote, uebersprungen


def speichern(con, angebote: list[dict]) -> None:
    con.execute("INSERT INTO dienst (name, zeitpunkt, info) VALUES (?, strftime('%Y-%m-%dT%H:%M:%S', 'now'), ?)"
                " ON CONFLICT(name) DO UPDATE SET zeitpunkt = excluded.zeitpunkt, info = excluded.info",
                (DIENST, json.dumps(angebote, separators=(",", ":"))))


def laden(con) -> tuple[str | None, list[dict]]:
    """(Zeitpunkt des Imports in UTC, Angebote); ohne Import (None, [])."""
    z = con.execute("SELECT zeitpunkt, info FROM dienst WHERE name = ?", (DIENST,)).fetchone()
    return (z[0] + "Z", json.loads(z[1] or "[]")) if z else (None, [])


def zuordnen(angebote: list[dict], karten: list[dict]) -> list[dict | None]:
    """Je Karte (`cardmarket_id`, `scryfall_id`, `foil`, `sprache`, `zustand`) das eigene Angebot: {"preis", "zustand"},
    bei verschiedenen Preisen {"von", "bis"}, sonst None."""
    je: dict[tuple, list[dict]] = {}
    for a in angebote:
        # Mit Cardmarket-Produkt zählt nur dieses, die Scryfall-ID ist der Ersatz
        je.setdefault(("cm", a["cm"]) if a["cm"] is not None else ("sid", a["sid"]), []).append(a)
    aus = []
    for k in karten:
        alle = [*(je.get(("cm", k["cardmarket_id"]), []) if k["cardmarket_id"] is not None else []),
                *je.get(("sid", k["scryfall_id"]), [])]
        passend = [a for a in alle if a["foil"] == bool(k["foil"])
                   and (a["sprache"] is None or not k["sprache"] or a["sprache"] == k["sprache"])]
        erhaltung = zustand(k["zustand"])
        passend = [a for a in passend if erhaltung and a["zustand"] == erhaltung] or passend
        preise = {a["preis"] for a in passend}
        if not preise:
            aus.append(None)
        elif len(preise) > 1:
            aus.append({"von": min(preise), "bis": max(preise)})
        else:
            erhaltungen = {a["zustand"] for a in passend}
            aus.append({"preis": preise.pop(), "zustand": erhaltungen.pop() if len(erhaltungen) == 1 else None})
    return aus
