"""Nur Proxys (13.12.2026, Wunsch des Nutzers): Karten, die in Decks als Proxy markiert sind und von denen kein echtes
Exemplar in der Sammlung liegt. Nur lesend.

Zählweise (Antworten des Nutzers, 13.12.2026): „geproxied“ heißt Proxy-Haken an einer Deckzeile (`deck_karte.proxy`),
über alle Decks. „Nicht besessen“ heißt: keine Karte desselben Namens (Oracle-ID, ohne Katalog-Treffer der Name),
egal welcher Druck, Sprache oder Foil, an irgendeinem Ort (Binder, Kiste, Deck). Wie im Deckabgleich
(`decks.abgleich`) zählen nur sicher erkannte oder geprüfte Karten; eine ungeprüfte unsichere Karte macht die Karte
nicht „besessen“, sie steht dann als Hinweis `unsicher` an der Zeile.

Eine Zeile je Karte (Oracle-ID oder Name), die Anzahl ist die Summe über alle Decks. Preis je Deckzeile wie in der
Deckansicht: günstigstes Cardmarket-Produkt der Zeile (deck_produkt) in der gewählten Preisart, neuester Preistag.
Einzelpreis der Karte = günstigster ihrer Zeilen, Wert = Summe Anzahl × Preis je Zeile.
"""
from __future__ import annotations

import csv
import io

from binderapp.db.erkennung import TRADE_MARKE
from binderapp.preise import werte
from binderapp.sortieren.ueberzaehlig import SORTIERUNG, _komma

# Der Trade-Binder zählt nicht für Decks (Antwort des Nutzers, 27.12.2026)
ORT_DA = ("(k.kiste_id IS NOT NULL OR k.tasche_id IS NOT NULL OR k.deck_id IS NOT NULL)"
          " AND NOT EXISTS (SELECT 1 FROM kiste tb WHERE tb.id = k.kiste_id AND tb.extern_name = '" + TRADE_MARKE + "')")

# Schlüssel einer Karte: Oracle-ID, ohne sie „#name“ in Kleinbuchstaben (wie decks.abgleich._pool)
SCHLUESSEL_ZEILE = "COALESCE(z.oracle_id, '#' || lower(z.name))"

SQL_ZEILEN = f"""
SELECT z.id, z.deck_id, d.name AS deck, z.name, z.oracle_id, z.scryfall_id, z.set_code, z.nummer, z.druck_angegeben,
       z.anzahl, z.foil, {SCHLUESSEL_ZEILE} AS schluessel
FROM deck_karte z
JOIN deck d ON d.id = z.deck_id
WHERE d.nutzer_id = ? AND z.proxy = 1
ORDER BY d.regalplatz, d.name, z.id
"""

# Echte Exemplare je Schlüssel: sicher = sicher erkannt oder geprüft, unsicher = nur ungeprüfte unsichere
SQL_BESITZ = f"""
SELECT COALESCE(kd.oracle_id, k.oracle_id) AS oracle_id, lower(k.name) AS name,
       SUM(CASE WHEN k.status != 'unsicher' OR k.geprueft = 1 THEN k.anzahl ELSE 0 END) AS sicher,
       SUM(CASE WHEN k.status = 'unsicher' AND k.geprueft = 0 THEN k.anzahl ELSE 0 END) AS unsicher
FROM karte k
LEFT JOIN kartendaten kd ON kd.scryfall_id = k.scryfall_id
WHERE k.nutzer_id = ? AND {ORT_DA}
  AND (COALESCE(kd.oracle_id, k.oracle_id) IN ({{oracle}}) OR lower(k.name) IN ({{namen}}))
GROUP BY 1, 2
"""

SQL_PREISE = """
SELECT z.id, MIN({ausdruck}) AS preis
FROM deck_karte z
JOIN deck d ON d.id = z.deck_id
JOIN deck_produkt dp ON dp.deck_karte_id = z.id
JOIN preis p ON p.cardmarket_id = dp.cardmarket_id AND p.tag = ?
WHERE d.nutzer_id = ? AND z.proxy = 1
GROUP BY z.id
"""

CSV_SPALTEN = ("Anzahl", "Name", "Preis", "Wert", "Decks", "Hinweis")


def _besitz(con, nutzer: int, zeilen) -> tuple[set, set]:
    """(Schlüssel mit sicherem Exemplar, Schlüssel nur mit unsicheren Exemplaren)."""
    oracle = sorted({z["oracle_id"] for z in zeilen if z["oracle_id"]})
    namen = sorted({z["name"].lower() for z in zeilen if not z["oracle_id"]})
    sicher, unsicher = set(), set()
    # in Teilen, damit die Zahl der SQL-Parameter klein bleibt
    teile = [(oracle[i:i + 400], []) for i in range(0, len(oracle), 400)]
    teile += [([], namen[i:i + 400]) for i in range(0, len(namen), 400)]
    for o_teil, n_teil in teile:
        sql = SQL_BESITZ.format(oracle=", ".join("?" for _ in o_teil) or "NULL",
                                namen=", ".join("?" for _ in n_teil) or "NULL")
        for b in con.execute(sql, (nutzer, *o_teil, *n_teil)):
            for s in ((b["oracle_id"],) if b["oracle_id"] else ()) + ("#" + b["name"],):
                if b["sicher"]:
                    sicher.add(s)
                elif b["unsicher"]:
                    unsicher.add(s)
    return sicher, unsicher - sicher


def _sortieren(karten: list[dict], sortierung: str) -> None:
    def name(e):
        return (e["name"].lower(),)
    if sortierung == "name":
        karten.sort(key=name)
    else:
        karten.sort(key=lambda e: (e[sortierung] is None, -(e[sortierung] or 0), *name(e)))


def liste(con, nutzer: int, *, preisart: str | None = None, sortierung: str = SORTIERUNG) -> dict:
    """{"preisart", "preisart_name", "tag", "sortierung", "karten": [...], "kartenzahl", "anzahl", "wert",
    "ohne_preis", "unsicher"}. Jede Zeile: schluessel, name, scryfall_id, anzahl, preis, wert, unsicher,
    decks [{id, name, anzahl, foil, druck}]."""
    preisart = werte.aufloesen(con, preisart, nutzer)
    tag = werte.neuester_tag(con)
    zeilen = con.execute(SQL_ZEILEN, (nutzer,)).fetchall()
    sicher, unsicher = _besitz(con, nutzer, zeilen)
    preise = {}
    if tag is not None:
        sql = SQL_PREISE.format(ausdruck=werte.preis_ausdruck(preisart, karte="z"))
        preise = {p["id"]: round(p["preis"], 2) for p in con.execute(sql, (tag, nutzer)) if p["preis"] is not None}
    karten: dict[str, dict] = {}
    for z in zeilen:
        s = z["schluessel"]
        if s in sicher or ("#" + z["name"].lower()) in sicher:
            continue
        e = karten.setdefault(s, {"schluessel": s, "name": z["name"], "scryfall_id": z["scryfall_id"], "anzahl": 0,
                                  "preis": None, "wert": None, "ohne_preis": 0,
                                  "unsicher": s in unsicher or ("#" + z["name"].lower()) in unsicher, "decks": []})
        e["anzahl"] += z["anzahl"]
        druck = f"{(z['set_code'] or '').upper()} {z['nummer'] or ''}".strip() if z["druck_angegeben"] else ""
        e["decks"].append({"id": z["deck_id"], "name": z["deck"], "anzahl": z["anzahl"], "foil": bool(z["foil"]),
                           "druck": druck})
        preis = preise.get(z["id"])
        if preis is None:
            e["ohne_preis"] += z["anzahl"]
        else:
            e["preis"] = preis if e["preis"] is None else min(e["preis"], preis)
            e["wert"] = round((e["wert"] or 0) + z["anzahl"] * preis, 2)
    ergebnis = list(karten.values())
    _sortieren(ergebnis, sortierung)
    return {"preisart": preisart, "preisart_name": werte.NAMEN[preisart], "tag": tag, "sortierung": sortierung,
            "karten": ergebnis, "kartenzahl": len(ergebnis), "anzahl": sum(e["anzahl"] for e in ergebnis),
            "wert": round(sum(e["wert"] or 0 for e in ergebnis), 2),
            "ohne_preis": sum(e["ohne_preis"] for e in ergebnis),
            "unsicher": sum(1 for e in ergebnis if e["unsicher"])}


def als_text(d: dict) -> str:
    """Eine Zeile je Karte: „2 Name“ (Anzahl über alle Decks), passend für Wunschlisten."""
    return "\n".join(f"{e['anzahl']} {e['name']}" for e in d["karten"])


def als_csv(d: dict) -> str:
    """CSV mit Semikolon und Dezimalkomma (UTF-8 mit BOM für Tabellenprogramme)."""
    f = io.StringIO()
    schreiber = csv.writer(f, delimiter=";")
    schreiber.writerow(CSV_SPALTEN)
    for e in d["karten"]:
        decks = ", ".join(f"{x['name']} ({x['anzahl']})" for x in e["decks"])
        schreiber.writerow((e["anzahl"], e["name"], _komma(e["preis"]), _komma(e["wert"]), decks,
                            "unsichere Karte in der Sammlung" if e["unsicher"] else ""))
    return "﻿" + f.getvalue()
