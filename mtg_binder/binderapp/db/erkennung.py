"""Warteschlange der Erkennung in der Datenbank: Fotos holen, Ergebnis schreiben, Fehler, Lebenszeichen.

Gemeinsam für den Verarbeiter am PC (`verarbeiten.warteschlange.LokaleWarteschlange`, direkt auf der Datei)
und die PC-Schnittstelle des Add-ons (`web.pc`, der PC schickt sein Ergebnis über das Heimnetz). Nur
Standardbibliothek und der Importcode, damit es im Add-on läuft. Alle Schreibzugriffe mit Historie (Quelle
„erkennung“) in der Transaktion des Aufrufers.
"""
from __future__ import annotations

import json
import os
import re
from collections import defaultdict
from pathlib import Path

from binderapp.db.datenbank import ANZAHL_MAX, aendern, einfuegen, schreiben, version
from binderapp.db.importieren import Tasche, karte_felder, schreibe_taschen
from binderapp.db.seiten import raster_masse
from binderapp.scan import schaerfe

# Stand der Erkennung, mit dem hochgeladene Fotos jetzt erkannt werden (abgenommen am 29.10.2026, Sprachkorrektur).
# Der erste Import (importieren.ERKENNUNG = c804be1) behält seinen eigenen Stand.
ERKENNUNG = "527d563"
QUELLE = "erkennung"
RE_SCAN_VORSCHAU = re.compile(r"(?P<satz>scan-(?P<id>\d+)_z\d+s\d+)_400\.webp")
DIENST = "verarbeiter"
FRISCH = 30  # Sekunden: so jung muss ein Lebenszeichen sein, damit ein anderer Verarbeiter als aktiv gilt

SQL_NEUE = (
    "SELECT f.id AS foto_id, f.datei, f.format, s.id AS seite_id, s.nummer, b.id AS binder_id, b.raster"
    " FROM foto f JOIN seite s ON s.foto_id = f.id JOIN binder b ON b.id = s.binder_id"
    " WHERE f.status = 'neu' AND f.nutzer_id = ? ORDER BY b.id, s.nummer LIMIT ?")


def lebenszeichen(con, info: dict) -> None:
    con.execute("INSERT INTO dienst (name, zeitpunkt, info) VALUES (?, strftime('%Y-%m-%dT%H:%M:%S', 'now'), ?)"
                " ON CONFLICT(name) DO UPDATE SET zeitpunkt = excluded.zeitpunkt, info = excluded.info",
                (DIENST, json.dumps(info, ensure_ascii=False)))


def letztes_lebenszeichen(con) -> tuple[dict, float] | None:
    """(Info, Alter in Sekunden) des letzten Lebenszeichens oder None."""
    z = con.execute("SELECT info, (julianday('now') - julianday(zeitpunkt)) * 86400 AS alter_s"
                    " FROM dienst WHERE name = ?", (DIENST,)).fetchone()
    return None if z is None else (json.loads(z["info"] or "{}"), z["alter_s"])


def zuruecksetzen(con, nutzer: int) -> int:
    """Fotos (auch Scan-Fotos), die noch „in_verarbeitung“ stehen, zurück auf „neu“ (Absturz, Abbruch, Beenden)."""
    haengend = con.execute("SELECT id FROM foto WHERE status = 'in_verarbeitung' AND nutzer_id = ?",
                           (nutzer,)).fetchall()
    for f in haengend:
        aendern(con, nutzer, QUELLE, "foto", f["id"], {"status": "neu"})
    scan = []
    if version(con) >= 5:
        scan = con.execute("SELECT f.id FROM scan_foto f JOIN scan_durchgang d ON d.id = f.durchgang_id"
                           " WHERE f.status = 'in_verarbeitung' AND d.nutzer_id = ?", (nutzer,)).fetchall()
        for f in scan:
            aendern(con, nutzer, QUELLE, "scan_foto", f["id"], {"status": "neu"})
    return len(haengend) + len(scan)


def holen(con, nutzer: int, hoechstens: int) -> list[dict]:
    """Bis zu `hoechstens` neue Fotos in Seitenreihenfolge; sie stehen danach auf „in_verarbeitung“."""
    zeilen = con.execute(SQL_NEUE, (nutzer, hoechstens)).fetchall()
    for z in zeilen:
        aendern(con, nutzer, QUELLE, "foto", z["foto_id"], {"status": "in_verarbeitung", "fehler": None})
    return [dict(z) for z in zeilen]


def ergebnis_schreiben(con, nutzer: int, foto_id: int, seite_id: int, raster: str, nummer, taschen: list[Tasche]) -> dict:
    """Schreibt Taschen und Karten der Seite (Importcode) und setzt das Foto auf „erkannt“.

    Positionen des Rasters, für die die Erkennung keinen Ausschnitt liefert (Tasche außerhalb des Fotos),
    werden „unsicher“ ohne Karte: lieber prüfen als eine Karte stillschweigend verlieren.
    """
    zeilen_n, spalten_n = raster_masse(raster)
    f = con.execute("SELECT f.status, s.id AS seite_id FROM foto f JOIN seite s ON s.foto_id = f.id"
                    " WHERE f.id = ? AND f.nutzer_id = ?", (foto_id, nutzer)).fetchone()
    if f is None or f["status"] != "in_verarbeitung" or f["seite_id"] != seite_id:
        raise RuntimeError(f"Foto {foto_id} gehört nicht mehr zu dieser Seite oder wurde zurückgesetzt.")
    if con.execute("SELECT COUNT(*) FROM tasche WHERE seite_id = ?", (seite_id,)).fetchone()[0]:
        raise RuntimeError(f"Seite {nummer} hat schon Taschen.")
    if any(t.zeile > zeilen_n or t.spalte > spalten_n or t.zeile < 1 or t.spalte < 1 for t in taschen):
        raise RuntimeError(f"Taschen außerhalb des Rasters {raster}.")
    schreibe_taschen(con, nutzer, seite_id, taschen, {})
    belegt = {(t.zeile, t.spalte) for t in taschen}
    fehlend = [(z, s) for z in range(1, zeilen_n + 1) for s in range(1, spalten_n + 1) if (z, s) not in belegt]
    for z, s in fehlend:
        einfuegen(con, nutzer, QUELLE, "tasche", {"seite_id": seite_id, "zeile": z, "spalte": s, "inhalt": "unsicher"})
    aendern(con, nutzer, QUELLE, "foto", foto_id, {"status": "erkannt", "fehler": None, "erkennung": ERKENNUNG})
    karten = con.execute("SELECT COUNT(*) FROM karte k JOIN tasche t ON t.id = k.tasche_id WHERE t.seite_id = ?",
                         (seite_id,)).fetchone()[0]
    return {"taschen": len(taschen) + len(fehlend), "ohne_ausschnitt": len(fehlend), "karten": karten}


def fehlgeschlagen(con, nutzer: int, foto_id: int, grund: str) -> None:
    aendern(con, nutzer, QUELLE, "foto", foto_id, {"status": "fehler", "fehler": str(grund)[:500]})


# ---------------------------------------------------------------- Bulk-Scan (ab Version 5, Teilrunde B)
#
# Ein Scan-Foto zeigt genau eine Karte (Card Slinger). Erkannt wird mit derselben Erkennung wie bei Binderseiten;
# das Ergebnis landet in der festen Kiste „Scan-Eingang“ (Entscheidung des Nutzers, 31.10.2026). Gleicher Druck,
# gleiche Sprache, nicht Foil und „sicher“ wird zu einem ungeprüften Posten mit Anzahl zusammengefasst; alles andere
# bleibt ein eigener Posten, damit die Prüfansicht jede unsichere Karte einzeln zeigt.

SCAN_KISTE = "Scan-Eingang"
SCAN_MARKE = "@scan-eingang"   # kiste.extern_name: findet die Kiste auch nach dem Umbenennen
ZURUECK_KISTE = "Zurückgestellt"
ZURUECK_MARKE = "@zurueckgestellt"
TRADE_KISTE = "Trade-Binder"
TRADE_MARKE = "@trade-binder"   # Karten zum Verkauf oder Tausch (web/trade.py)

SQL_SCAN_NEUE = (
    "SELECT f.id AS scan_id, f.datei, f.durchgang_id, f.nummer, f.sha256, f.groesse{sets}{zeit}"
    " FROM scan_foto f JOIN scan_durchgang d ON d.id = f.durchgang_id{zeit_tabelle}"
    " WHERE f.status = 'neu' AND d.nutzer_id = ? ORDER BY f.id LIMIT ?")
ZEIT_FELDER = ("ausgeloest", "angekommen", "aufnahme_ms", "warte_ms", "hochladen_ms", "name_ms")
SET_CODE = re.compile(r"[a-z0-9]{2,8}")
SETS_HOECHSTENS = 30


def sets_lesen(wert) -> tuple[str, ...]:
    """Erlaubte Sets eines Durchgangs (JSON-Liste oder Liste) als geprüftes Tupel; alles Ungültige fällt weg."""
    if isinstance(wert, str):
        try:
            wert = json.loads(wert)
        except ValueError:
            return ()
    if not isinstance(wert, list):
        return ()
    return tuple(dict.fromkeys(s for s in wert if isinstance(s, str) and SET_CODE.fullmatch(s)))[:SETS_HOECHSTENS]


def scan_holen(con, nutzer: int, hoechstens: int) -> list[dict]:
    """Bis zu `hoechstens` neue Scan-Fotos in Aufnahmereihenfolge; sie stehen danach auf „in_verarbeitung“.
    Ab Version 9 mit den erlaubten Sets des Durchgangs (`sets`, Liste; leer = alle)."""
    if version(con) < 5:
        return []
    v9, v10 = version(con) >= 9, version(con) >= 10
    zeilen = con.execute(SQL_SCAN_NEUE.format(
        sets=", d.sets" if v9 else "", zeit=", z.ausgeloest, z.angekommen" if v10 else "",
        zeit_tabelle=" LEFT JOIN scan_zeit z ON z.scan_foto_id = f.id" if v10 else ""), (nutzer, hoechstens)).fetchall()
    for z in zeilen:
        aendern(con, nutzer, QUELLE, "scan_foto", z["scan_id"], {"status": "in_verarbeitung", "fehler": None})
    return [{**dict(z), "sets": list(sets_lesen(z["sets"] if v9 else None))} for z in zeilen]


def scan_zeit_setzen(con, scan_id: int, werte: dict) -> None:
    """Messwerte eines Scan-Fotos ergänzen (ab Version 10). Nur bekannte Felder, ohne Historie: Das sind keine
    Sammlungsdaten. Vorhandene Werte bleiben, wenn der neue Wert fehlt."""
    felder = {k: v for k, v in werte.items() if k in ZEIT_FELDER and v is not None}
    if not felder or version(con) < 10:
        return
    spalten = ", ".join(felder)
    platz = ", ".join("?" for _ in felder)
    neu = ", ".join(f"{k} = excluded.{k}" for k in felder)
    con.execute(f"INSERT INTO scan_zeit (scan_foto_id, {spalten}) VALUES (?, {platz})"   # Namen aus ZEIT_FELDER
                f" ON CONFLICT (scan_foto_id) DO UPDATE SET {neu}", (scan_id, *felder.values()))


def scan_zeiten(con, nutzer: int, grenze: int = 200) -> list[dict]:
    """Die neuesten Messwerte des Handys (für die Statistik am PC, der sich merkt, was er schon hat)."""
    if version(con) < 10:
        return []
    return [dict(z) for z in con.execute(
        "SELECT z.scan_foto_id AS scan_id, z.aufnahme_ms, z.warte_ms, z.hochladen_ms, z.name_ms FROM scan_zeit z"
        " JOIN scan_foto f ON f.id = z.scan_foto_id JOIN scan_durchgang d ON d.id = f.durchgang_id"
        " WHERE d.nutzer_id = ? AND z.name_ms IS NOT NULL ORDER BY z.scan_foto_id DESC LIMIT ?", (nutzer, grenze))]


def wartend(con, nutzer: int) -> dict:
    """Wie viele Binderseiten und Scan-Fotos auf die Erkennung warten (Status „neu“)."""
    neu = con.execute("SELECT COUNT(*) FROM foto WHERE nutzer_id = ? AND status = 'neu'", (nutzer,)).fetchone()[0]
    scan = 0
    if version(con) >= 5:
        scan = con.execute("SELECT COUNT(*) FROM scan_foto f JOIN scan_durchgang d ON d.id = f.durchgang_id"
                           " WHERE d.nutzer_id = ? AND f.status = 'neu'", (nutzer,)).fetchone()[0]
    return {"neu": neu, "scan": scan}


def _marken_kiste(con, nutzer: int, marke: str, grundname: str, quelle: str) -> int:
    """Kiste mit fester Aufgabe: über die Marke, sonst eine gleichnamige ohne Herkunft übernehmen, sonst neu anlegen.
    Eine gleichnamige Kiste aus einem ManaBox-Import (extern_name gesetzt) bleibt unberührt, damit ihr Import
    wiederholbar bleibt; dann heißt die neue Kiste „Scan-Eingang 2“ usw."""
    z = con.execute("SELECT id FROM kiste WHERE nutzer_id = ? AND extern_name = ?", (nutzer, marke)).fetchone()
    if z is not None:
        return z["id"]
    z = con.execute("SELECT id FROM kiste WHERE nutzer_id = ? AND name = ? AND extern_name IS NULL",
                    (nutzer, grundname)).fetchone()
    if z is not None:
        aendern(con, nutzer, quelle, "kiste", z["id"], {"extern_name": marke})
        return z["id"]
    vergeben = {r["name"] for r in con.execute("SELECT name FROM kiste WHERE nutzer_id = ?", (nutzer,))}
    name, n = grundname, 1
    while name in vergeben:
        n += 1
        name = f"{grundname} {n}"
    platz = con.execute("SELECT COALESCE(MAX(regalplatz), 0) + 1 FROM kiste WHERE nutzer_id = ?", (nutzer,)).fetchone()[0]
    return einfuegen(con, nutzer, quelle, "kiste", {"nutzer_id": nutzer, "name": name, "regalplatz": platz,
                                                    "extern_name": marke})


def scan_kiste(con, nutzer: int) -> int:
    """Die Kiste „Scan-Eingang“."""
    return _marken_kiste(con, nutzer, SCAN_MARKE, SCAN_KISTE, QUELLE)


def zurueck_kiste(con, nutzer: int) -> int:
    """Die Kiste „Zurückgestellt“: Karten, die der Nutzer im Binder in eine Tasche legen will (05.11.2026)."""
    return _marken_kiste(con, nutzer, ZURUECK_MARKE, ZURUECK_KISTE, "nutzer")


def zurueck_kiste_id(con, nutzer: int) -> int | None:
    """Wie `zurueck_kiste`, legt aber nichts an (zum Lesen)."""
    z = con.execute("SELECT id FROM kiste WHERE nutzer_id = ? AND extern_name = ?", (nutzer, ZURUECK_MARKE)).fetchone()
    return z["id"] if z else None


def trade_kiste(con, nutzer: int) -> int:
    """Der Trade-Binder: Karten, die zum Verkauf oder Tausch stehen (web/trade.py, 27.12.2026)."""
    return _marken_kiste(con, nutzer, TRADE_MARKE, TRADE_KISTE, "nutzer")


def trade_kiste_id(con, nutzer: int) -> int | None:
    """Wie `trade_kiste`, legt aber nichts an (zum Lesen)."""
    z = con.execute("SELECT id FROM kiste WHERE nutzer_id = ? AND extern_name = ?", (nutzer, TRADE_MARKE)).fetchone()
    return z["id"] if z else None


def trade_herkunft(k) -> dict:
    """Herkunft einer Karte, die in den Trade-Binder zieht. Aus einem Deck behält sie den Platz, von dem sie ins Deck
    kam: Dorthin legt „Zurücklegen“ sie später."""
    if k["deck_id"] is not None:
        return {"herkunft_tasche_id": k["herkunft_tasche_id"], "herkunft_kiste_id": k["herkunft_kiste_id"]}
    return {"herkunft_tasche_id": k["tasche_id"], "herkunft_kiste_id": k["kiste_id"]}


def scan_ergebnis_schreiben(con, nutzer: int, scan_id: int, tasche: Tasche | None) -> dict:
    """Legt die Karte des Scan-Fotos in der Kiste „Scan-Eingang“ an (oder zählt einen gleichen Posten hoch) und
    setzt das Foto auf „erkannt“. Ohne Karte (keine gefunden, Rückseite): Foto „fehler“ mit Grund."""
    v6, v9 = version(con) >= 6, version(con) >= 9
    f = con.execute("SELECT f.status" + (", d.einsortieren" if v6 else "") + (", d.foil" if v9 else "")
                    + " FROM scan_foto f JOIN scan_durchgang d ON d.id = f.durchgang_id"
                    " WHERE f.id = ? AND d.nutzer_id = ?", (scan_id, nutzer)).fetchone()
    if f is None or f["status"] != "in_verarbeitung":
        raise RuntimeError(f"Scan-Foto {scan_id} ist nicht in Arbeit.")
    # ab Version 6: die Karte wartet aufs Einsortieren nach den Sortierregeln (binderapp.sortieren)
    offen = {"sortieren": "offen"} if v6 and f["einsortieren"] else {}
    foil = 1 if v9 and f["foil"] else 0   # ab Version 9: „alle Karten Foil“ des Durchgangs
    e = tasche.erk if tasche is not None else {}
    if tasche is None or e.get("status") == "rueckseite" or not e.get("name"):
        grund = ("Auf dem Foto liegt eine Kartenrückseite." if e.get("status") == "rueckseite"
                 else "Auf dem Foto wurde keine Karte gefunden.")
        aendern(con, nutzer, QUELLE, "scan_foto", scan_id, {"status": "fehler", "fehler": grund, "erkennung": ERKENNUNG})
        return {"karte_id": None, "fehler": grund}
    kiste = scan_kiste(con, nutzer)
    # Foil am Stern (ab Version 25): Stern gelesen, Durchgang nicht Foil → „Foil?“; Punkt gelesen, Durchgang
    # „alle Karten Foil“ → „Kein Foil?“. Karten mit Hinweis werden nie zusammengefasst, der Nutzer klärt jede einzeln.
    v25 = version(con) >= 25
    trenner = e.get("fuss_trenner") or ""
    hinweis = (("kein_foil" if trenner == "punkt" else None) if foil else ("foil" if trenner == "stern" else None)) \
        if v25 else None
    # Warnung bei unscharfen Fotos (ab Version 27): Schärfe je Foto; sie entscheidet nichts an der Karte
    v27 = version(con) >= 27
    wert = schaerfe.wert(e.get("schaerfe"))
    unscharf = schaerfe.ist_unscharf(wert)
    kid, zusammen = None, False
    if e.get("status") == "sicher" and e.get("scryfall_id") and hinweis is None:
        z = con.execute(
            "SELECT id, anzahl FROM karte WHERE nutzer_id = ? AND kiste_id = ? AND quelle = 'scan' AND scryfall_id = ?"
            " AND COALESCE(sprache, '') = ? AND foil = ? AND zustand IS NULL AND status = 'sicher' AND geprueft = 0"
            " AND anzahl < ?" + (" AND foil_hinweis IS NULL" if v25 else "") + " ORDER BY id LIMIT 1",
            (nutzer, kiste, e["scryfall_id"], e.get("sprache") or "", foil, ANZAHL_MAX)).fetchone()
        if z is not None:
            aendern(con, nutzer, QUELLE, "karte", z["id"], {"anzahl": z["anzahl"] + 1, **offen})
            kid, zusammen = z["id"], True
    if kid is None:
        felder = karte_felder(tasche, nutzer, None)
        felder.pop("tasche_id")
        felder.pop("foil_hinweis", None)
        if version(con) < 26:
            felder.pop("plst_wert", None)
        if v27 and unscharf:   # Marke an der Karte: die Prüfansicht zeigt, warum gefragt wird
            felder["gruende"] = "; ".join(g for g in (felder.get("gruende"), schaerfe.grund(wert)) if g)
        if hinweis:
            felder["foil_hinweis"] = hinweis
        if foil:
            felder["foil"] = 1
        kid = einfuegen(con, nutzer, QUELLE, "karte", {**felder, "kiste_id": kiste, "quelle": "scan", **offen})
    # ab Version 14: der Ausschnitt, nach dem bestimmt wurde (die Prüfansicht zeigt ihn als „Mein Foto“)
    ausschnitt = {"ausschnitt": tasche.satz} if version(con) >= 14 else {}
    if v27 and wert is not None:
        ausschnitt["schaerfe"] = round(wert, 1)
    aendern(con, nutzer, QUELLE, "scan_foto", scan_id,
            {"status": "erkannt", "karte_id": kid, "fehler": None, "erkennung": ERKENNUNG, **ausschnitt})
    return {"karte_id": kid, "name": e["name"], "status": e["status"], "zusammengefasst": zusammen, "kiste_id": kiste}


def scan_ausschnitte_nachtragen(con, ordner: Path) -> int | None:
    """Trägt bei Scan-Fotos von vor Version 14 den Ausschnitt nach. Die Vorschaubilder liegen schon im Ordner `ordner`,
    nur der Schlüssel fehlte; er lässt sich nicht errechnen (`scan-256_z1s2`), darum wird der Ordner einmal gelesen.
    Gibt die Zahl der Nachträge zurück, None wenn der Ordner gerade fehlt (Netzlaufwerk)."""
    offen = con.execute("SELECT f.id, d.nutzer_id FROM scan_foto f JOIN scan_durchgang d ON d.id = f.durchgang_id"
                        " WHERE f.ausschnitt IS NULL AND f.karte_id IS NOT NULL").fetchall()
    if not offen:
        return 0
    if not ordner.is_dir():
        return None
    gefunden: dict[int, tuple[float, str]] = {}
    with os.scandir(ordner) as eintraege:
        for eintrag in eintraege:
            m = RE_SCAN_VORSCHAU.fullmatch(eintrag.name)
            if m is None:
                continue
            scan_id, zeit = int(m["id"]), eintrag.stat().st_mtime
            if scan_id not in gefunden or zeit > gefunden[scan_id][0]:   # neu gerechnet: der letzte Lauf zählt
                gefunden[scan_id] = (zeit, m["satz"])
    zahl = 0
    with schreiben(con):
        for z in offen:
            if z["id"] in gefunden:
                aendern(con, z["nutzer_id"], QUELLE, "scan_foto", z["id"], {"ausschnitt": gefunden[z["id"]][1]})
                zahl += 1
    return zahl


def scan_fehlgeschlagen(con, nutzer: int, scan_id: int, grund: str) -> None:
    f = con.execute("SELECT f.status FROM scan_foto f JOIN scan_durchgang d ON d.id = f.durchgang_id"
                    " WHERE f.id = ? AND d.nutzer_id = ?", (scan_id, nutzer)).fetchone()
    if f is None or f["status"] != "in_verarbeitung":
        raise RuntimeError(f"Scan-Foto {scan_id} ist nicht in Arbeit.")
    aendern(con, nutzer, QUELLE, "scan_foto", scan_id, {"status": "fehler", "fehler": str(grund)[:500]})


# ---------------------------------------------------------------- Übertragung (PC ↔ Add-on)

TASCHE_FELDER = ("satz", "foto", "menge", "zeile", "spalte", "erk", "aus_status")
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,119}")


def tasche_als_dict(t: Tasche) -> dict:
    return {k: getattr(t, k) for k in TASCHE_FELDER}


def tasche_aus_dict(d: dict) -> Tasche:
    """Prüft eine übertragene Tasche streng (Typen, Längen); wirft ValueError."""
    if not isinstance(d, dict) or set(d) != set(TASCHE_FELDER):
        raise ValueError("Tasche: falsche Felder.")
    if not all(isinstance(d[k], str) and len(d[k]) <= 120 for k in ("satz", "foto", "menge", "aus_status")):
        raise ValueError("Tasche: ungültige Angaben.")
    if not NAME.fullmatch(d["satz"]):   # wird Dateiname der Vorschaubilder
        raise ValueError("Tasche: ungültiger Name des Ausschnitts.")
    if not all(isinstance(d[k], int) and not isinstance(d[k], bool) and 1 <= d[k] <= 10 for k in ("zeile", "spalte")):
        raise ValueError("Tasche: ungültige Lage.")
    erk = d["erk"]
    if not isinstance(erk, dict) or len(erk) > 60 or not all(
            isinstance(k, str) and isinstance(v, str) and len(k) <= 60 and len(v) <= 2000 for k, v in erk.items()):
        raise ValueError("Tasche: ungültige Erkennung.")
    return Tasche(**{k: d[k] for k in TASCHE_FELDER})


def scryfall_ids(taschen: list[Tasche]) -> list[str]:
    """Drucke, die das Ergebnis vorschlägt (für Kartendaten und Vorschaubilder)."""
    ids = defaultdict(int)
    for t in taschen:
        sid = (t.erk.get("scryfall_id") or "").lower()
        if sid and t.erk.get("status") != "rueckseite":
            ids[sid] += 1
    return sorted(ids)
