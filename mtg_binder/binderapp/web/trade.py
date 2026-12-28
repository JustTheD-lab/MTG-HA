"""Trade-Binder (Wunsch des Nutzers, 27.12.2026): ein fester Ort für Karten, die zum Verkauf oder Tausch stehen.

Der Trade-Binder ist eine Kiste mit fester Aufgabe (`erkennung.TRADE_MARKE`, wie der Scan-Eingang); Ansicht, Suche,
Sortierung und Preise kommen aus kisten.py. Antworten des Nutzers (27.12.2026): Die Karten ziehen wirklich um und
lassen sich an den alten Platz zurücklegen; „Verkauft“ löscht sofort aus der Sammlung, mit freiwilligem Preis und
einer Verkaufsliste; bis dahin zählen die Karten zum Wert, aber nicht für Decks (decks/abgleich.py).

    GET  /api/trade              {verfuegbar, kiste_id, name, posten, karten, wert, verkauft: {karten, erloes}}
    POST /api/trade              legt den Trade-Binder an, falls er fehlt → {kiste_id}
    POST /api/trade/karten       {"karten": [IDs] | "auswahl": {"kiste", "abfrage"}, "anzahl"?}: hineinlegen; `anzahl`
                                 (nur bei genau einer Karte) teilt einen Stapel
    POST /api/trade/zurueck      {"karten" | "auswahl", "ersatz_kiste"?}: an den alten Platz zurück. Haben Karten keinen,
                                 geschieht ohne `ersatz_kiste` nichts: {schritt: null, ohne_ziel: Posten}
    POST /api/trade/vorschlag    {"karten" | "auswahl"}: Karten für den Verkaufsdialog mit heutigem Preis (nur lesend)
    POST /api/trade/verkauft     {"posten": [{"karte_id", "anzahl", "preis"}]}: aus der Sammlung nehmen, Preis in Euro
                                 je Karte oder null (getauscht, verschenkt)
    GET  /api/trade/verkaeufe    Verkaufsliste, neueste zuerst, mit Summen
    POST /api/trade/bilder       {"karten" | "auswahl"}: Karten für die Verkaufsbilder (js/tradebilder.js) mit Preisen
                                 und eigenem Angebot aus TCG PowerTools (nur lesend)
    PUT  /api/trade/preis        {"karte_id", "preis"}: eigenen Verkaufspreis merken (Euro je Karte, null entfernt ihn);
                                 er gilt für die nächsten Verkaufsbilder und als Vorschlag bei „Verkauft“
    POST /api/trade/angebote     Rumpf = CSV-Export aus TCG PowerTools, ersetzt die gemerkten Angebotspreise (ohne
                                 Historie, preise/angebote.py) → {angebote, uebersprungen}

Jede Änderung ist ein Bedienschritt mit Rückgängig (POST /api/schritt/{kennung}/rueckgaengig).
"""
from __future__ import annotations

from contextlib import closing
from datetime import date

from starlette.concurrency import run_in_threadpool
from starlette.responses import JSONResponse
from starlette.routing import Route

from binderapp.db import datenbank, erkennung, schritte
from binderapp.db.seiten import Fehler
from binderapp.decks.bau import NICHT_KOPIEREN, _ziel
from binderapp.preise import angebote, gewinn, werte
from binderapp.sortieren import einsortieren
from binderapp.web.helfer import fehler
from binderapp.web.kisten import GROSSE_ID
from binderapp.web.kistenschreiben import _ganzzahl, auswahl_ids, auswahl_lesen, datei_lesen, verschieben

__all__ = ["routen"]

AB_VERSION = 28
AB_VERSION_PREIS = 29      # eigener Verkaufspreis je Karte
VERKAUF_MAX = 500          # so viele Posten höchstens in einem Verkauf (Dialog mit einer Zeile je Posten)
BILDER_MAX = 90            # so viele Posten höchstens für Verkaufsbilder (10 Bilder mit je 9 Karten)
LISTE_MAX = 1000           # so viele Verkäufe zeigt die Liste (die Summen zählen alle)
# Felder der Karte, die der Verkauf festhält (die Karte selbst gibt es danach nicht mehr)
VERKAUF_FELDER = ("scryfall_id", "oracle_id", "name", "set_code", "nummer", "sprache", "foil", "zustand", "kaufpreis",
                  "kaufpreis_waehrung")
# Zwei Posten sind dasselbe, wenn all das gleich ist (Zurücklegen führt einen geteilten Stapel wieder zusammen)
GLEICH = ("scryfall_id", "name", "set_code", "nummer", "sprache", "foil", "zustand", "quelle", "status", "geprueft",
          "kaufpreis", "kaufpreis_waehrung")


def _pruefen(con) -> None:
    if datenbank.version(con) < AB_VERSION:
        raise Fehler(f"Den Trade-Binder gibt es ab Datenbankversion {AB_VERSION}. Bitte zuerst sichern und migrieren: "
                     "python -m binderapp.db.migrieren", 409)


def _karten(con, nutzer: int, ids: list[int]) -> list:
    """Karten aus dem Trade-Binder zu `ids`; liegt eine nicht (mehr) dort, gibt es einen Fehler."""
    kiste = erkennung.trade_kiste_id(con, nutzer)
    aus = []
    for kid in ids:
        k = con.execute("SELECT * FROM karte WHERE id = ? AND nutzer_id = ?", (kid, nutzer)).fetchone()
        if k is None:
            raise Fehler("Eine der gewählten Karten gibt es nicht (mehr). Bitte die Ansicht neu laden.", 404)
        if kiste is None or k["kiste_id"] != kiste:
            raise Fehler(f"„{k['name']}“ liegt nicht im Trade-Binder.", 409)
        aus.append(k)
    return aus


def kopf(con, nutzer: int) -> dict:
    if datenbank.version(con) < AB_VERSION:
        return {"verfuegbar": False}
    kid = erkennung.trade_kiste_id(con, nutzer)
    z = con.execute("SELECT name FROM kiste WHERE id = ?", (kid,)).fetchone() if kid else None
    n = con.execute("SELECT COUNT(*), COALESCE(SUM(anzahl), 0) FROM karte WHERE nutzer_id = ? AND kiste_id = ?",
                    (nutzer, kid)).fetchone() if kid else (0, 0)
    wert = werte.werte(con, nutzer, "kiste").get(kid, {}).get("wert") if kid else None
    return {"verfuegbar": True, "kiste_id": kid, "name": z["name"] if z else erkennung.TRADE_KISTE,
            "posten": n[0], "karten": n[1], "wert": wert, "verkauft": summen(con, nutzer)}


# ---------------------------------------------------------------- Hineinlegen und zurücklegen


def hineinlegen(con, nutzer: int, ids: list[int], anzahl: int | None = None) -> dict:
    """Karten in den Trade-Binder legen; mit `anzahl` nur so viele Exemplare des einen Postens."""
    ziel = erkennung.trade_kiste(con, nutzer)
    if anzahl is not None:
        if len(ids) != 1:
            raise Fehler("„anzahl“ geht nur bei genau einer Karte.")
        k = con.execute("SELECT * FROM karte WHERE id = ? AND nutzer_id = ?", (ids[0], nutzer)).fetchone()
        if k is None:
            raise Fehler("Karte nicht gefunden.", 404)
        if anzahl > k["anzahl"]:
            raise Fehler(f"Von dieser Karte gibt es dort nur {k['anzahl']}.")
        if anzahl < k["anzahl"] and k["kiste_id"] != ziel:
            return {**_teilen(con, nutzer, k, anzahl, ziel), "kiste_id": ziel}
    return {**verschieben(con, nutzer, ids, ziel), "kiste_id": ziel}


def _teilen(con, nutzer: int, k, anzahl: int, ziel: int) -> dict:
    vorher = schritte.summe(con, nutzer)
    schritt = schritte.neuer_schritt()
    schritte.aendern_genau(con, nutzer, "karte", k["id"], {"anzahl": k["anzahl"] - anzahl}, schritt=schritt)
    felder = {s: k[s] for s in k.keys() if s not in NICHT_KOPIEREN}
    felder.update({"anzahl": anzahl, "tasche_id": None, "kiste_id": ziel, "deck_id": None, "extern_id": None,
                   "sortieren": None, **erkennung.trade_herkunft(k)})
    schritte.einfuegen(con, nutzer, "karte", felder, schritt=schritt)
    nachher = schritte.summe(con, nutzer)
    if k["kiste_id"] is None and k["tasche_id"] is None and k["deck_id"] is None:
        vorher = (vorher[0], vorher[1] + anzahl)   # Karte ohne Ort zählt erst jetzt mit
    if nachher[1] != vorher[1]:   # darf nie vorkommen; die Ausnahme rollt alles zurück
        raise Fehler("Summenprüfung fehlgeschlagen, nichts verschoben.", 500)
    return {"schritt": schritt, "verschoben": 1, "karten": anzahl, "schon_dort": 0, "taschen_leer": 0,
            "summe": {"posten": nachher[0], "karten": nachher[1]}}


def _zwilling(con, k, spalte: str, ort: int):
    """Posten am alten Platz, von dem `k` abgeteilt wurde. Nur ohne eigene Herkunft (Scan-Foto, ManaBox-Zeile), sonst
    ginge beim Zusammenführen etwas verloren."""
    if k["extern_id"] is not None or datenbank.scan_fotos_von(con, k["id"]):
        return None
    bedingung = " AND ".join(f"{f} IS ?" for f in GLEICH)
    return con.execute(f"SELECT id, anzahl FROM karte WHERE nutzer_id = ? AND {spalte} = ? AND id <> ? AND {bedingung}"
                       " AND anzahl + ? <= ? ORDER BY id LIMIT 1",
                       (k["nutzer_id"], ort, k["id"], *(k[f] for f in GLEICH), k["anzahl"],
                        datenbank.ANZAHL_MAX)).fetchone()


def zuruecklegen(con, nutzer: int, ids: list[int], ersatz_kiste: int | None = None) -> dict:
    """Karten an ihren alten Platz (Tasche, wenn sie frei ist, sonst Kiste, sonst nach den Sortierregeln, sonst
    `ersatz_kiste`), als ein Schritt."""
    karten = _karten(con, nutzer, ids)
    trade = erkennung.trade_kiste_id(con, nutzer)
    if ersatz_kiste is not None:
        if ersatz_kiste == trade:
            raise Fehler("Bitte eine andere Kiste als den Trade-Binder wählen.")
        if con.execute("SELECT 1 FROM kiste WHERE id = ? AND nutzer_id = ?", (ersatz_kiste, nutzer)).fetchone() is None:
            raise Fehler("Diese Kiste gibt es nicht.", 404)
    regeln = einsortieren.auswerten(con, nutzer, ids)
    # Karten einer Tasche dürfen zusammen zurück; belegt ist sie nur durch andere Karten
    gefuellt: set[int] = set()
    wege, ohne = [], 0
    for k in karten:
        t = k["herkunft_tasche_id"]
        zwilling = _zwilling(con, k, "tasche_id", t) if t is not None else None
        if t is not None and (zwilling is not None or t in gefuellt):
            wege.append((k, "tasche_id", t))
            continue
        regel = (regeln.get(k["id"]) or {}).get("regel")
        z = _ziel(con, nutzer, k, None if regel and regel["kiste_id"] == trade else regel)
        if z is not None and z["art"] == "tasche":
            gefuellt.add(z["tasche_id"])
            wege.append((k, "tasche_id", z["tasche_id"]))
        elif z is not None and z["kiste_id"] != trade:
            wege.append((k, "kiste_id", z["kiste_id"]))
        elif ersatz_kiste is not None:
            wege.append((k, "kiste_id", ersatz_kiste))
        else:
            ohne += 1
    if ohne:
        return {"schritt": None, "ohne_ziel": ohne, "posten": 0, "karten": 0, "orte": []}
    vorher = schritte.summe(con, nutzer)
    schritt = schritte.neuer_schritt()
    orte: dict[str, int] = {}
    for k, spalte, ort in wege:
        zwilling = _zwilling(con, k, spalte, ort)
        if zwilling is not None:
            felder = {"anzahl": zwilling["anzahl"] + k["anzahl"]}
            if _verkaufspreis(k) is not None:   # der zuletzt eingegebene Preis geht nicht verloren
                felder["verkaufspreis"] = k["verkaufspreis"]
            schritte.aendern_genau(con, nutzer, "karte", zwilling["id"], felder, schritt=schritt)
            schritte.loeschen(con, nutzer, "karte", k["id"], schritt=schritt)
        else:
            schritte.aendern_genau(con, nutzer, "karte", k["id"], {
                "tasche_id": None, "kiste_id": None, spalte: ort, "herkunft_tasche_id": None,
                "herkunft_kiste_id": None}, schritt=schritt)
        if spalte == "tasche_id":
            schritte.aendern_genau(con, nutzer, "tasche", ort, {"inhalt": "karte"}, schritt=schritt)
            name = con.execute("SELECT 'Binder ' || b.name FROM tasche t JOIN seite s ON s.id = t.seite_id"
                               " JOIN binder b ON b.id = s.binder_id WHERE t.id = ?", (ort,)).fetchone()[0]
        else:
            name = con.execute("SELECT 'Kiste ' || name FROM kiste WHERE id = ?", (ort,)).fetchone()[0]
        orte[name] = orte.get(name, 0) + k["anzahl"]
    if schritte.summe(con, nutzer)[1] != vorher[1]:
        raise Fehler("Summenprüfung fehlgeschlagen, nichts zurückgelegt.", 500)
    return {"schritt": schritt, "ohne_ziel": 0, "posten": len(karten), "karten": sum(k["anzahl"] for k in karten),
            "orte": [{"ort": o, "karten": n} for o, n in orte.items()]}


# ---------------------------------------------------------------- Verkaufen


def _verkaufspreis(k) -> float | None:
    """Zuletzt eingegebener Verkaufspreis der Karte (vor Version 29 fehlt die Spalte)."""
    return k["verkaufspreis"] if "verkaufspreis" in k.keys() else None


def _preis_lesen(preis) -> float | None:
    if preis is None:
        return None
    if isinstance(preis, bool) or not isinstance(preis, (int, float)) or not 0 <= preis <= gewinn.PREIS_MAX:
        raise Fehler("Der Verkaufspreis muss eine Zahl von 0 bis 100.000 sein (Euro je Karte).")
    return round(float(preis), 2)


def preis_merken(con, nutzer: int, karte_id: int, preis: float | None) -> dict:
    """Eigenen Verkaufspreis an der Karte merken oder mit None entfernen, als ein Schritt."""
    if datenbank.version(con) < AB_VERSION_PREIS:
        raise Fehler(f"Verkaufspreise merkt sich die App ab Datenbankversion {AB_VERSION_PREIS}.", 409)
    _karten(con, nutzer, [karte_id])
    schritt = schritte.neuer_schritt()
    neu = schritte.aendern_genau(con, nutzer, "karte", karte_id, {"verkaufspreis": preis}, schritt=schritt)
    return {"schritt": schritt if neu else None, "verkaufspreis": preis}


def vorschlag(con, nutzer: int, ids: list[int]) -> dict:
    if len(ids) > VERKAUF_MAX:
        raise Fehler(f"Höchstens {VERKAUF_MAX} Posten in einem Verkauf. Bitte weniger auswählen.")
    karten = _karten(con, nutzer, ids)
    preise = werte.preise_fuer_karten(con, ids, werte.gewaehlt(con))
    return {"posten": [{"karte_id": k["id"], "name": k["name"], "set_code": k["set_code"], "nummer": k["nummer"],
                        "sprache": k["sprache"], "foil": bool(k["foil"]), "anzahl": k["anzahl"],
                        "preis": _verkaufspreis(k) if _verkaufspreis(k) is not None
                        else (preise.get(k["id"]) or {}).get("wert")} for k in karten]}


def bilder(con, nutzer: int, ids: list[int]) -> dict:
    """Karten für die Verkaufsbilder: Bild, Preise aller Arten und das eigene Angebot aus TCG PowerTools."""
    if len(ids) > BILDER_MAX:
        raise Fehler(f"Höchstens {BILDER_MAX} Posten auf einmal, gewählt sind {len(ids)}. Bitte über „Auswählen“ oder "
                     "die Filter weniger Karten nehmen.")
    karten = [dict(k) for k in _karten(con, nutzer, ids)]
    for k in karten:
        z = con.execute("SELECT cardmarket_id FROM kartendaten WHERE scryfall_id = ?", (k["scryfall_id"],)).fetchone()
        k["cardmarket_id"] = z[0] if z else None
    stand, liste = angebote.laden(con)
    eigene = angebote.zuordnen(liste, karten)
    preise = werte.preise_fuer_karten(con, ids)
    return {"preisart": werte.gewaehlt(con, nutzer), "preise_vom": werte.neuester_tag(con), "angebote_vom": stand,
            "posten": [{**{f: k[f] for f in ("name", "set_code", "nummer", "sprache", "anzahl", "scryfall_id", "bild")},
                        "karte_id": k["id"], "foil": bool(k["foil"]), "angebot": a, "verkaufspreis": _verkaufspreis(k),
                        "preise": {n: v for n, v in preise.get(k["id"], {}).items() if n in werte.PREISARTEN}}
                       for k, a in zip(karten, eigene)]}


def posten_lesen(d: dict) -> list[tuple[int, int, float | None]]:
    """[(karte_id, anzahl, Preis je Karte oder None)] aus der Anfrage."""
    liste = d.get("posten")
    if set(d) != {"posten"} or not isinstance(liste, list) or not 1 <= len(liste) <= VERKAUF_MAX:
        raise Fehler(f"„posten“ muss eine Liste mit 1 bis {VERKAUF_MAX} Einträgen sein.")
    aus = []
    for p in liste:
        if not isinstance(p, dict) or set(p) - {"karte_id", "anzahl", "preis"}:
            raise Fehler("Jeder Posten braucht „karte_id“ und „anzahl“, dazu wahlweise „preis“.")
        aus.append((_ganzzahl(p.get("karte_id"), "karte_id", 1, GROSSE_ID - 1),
                    _ganzzahl(p.get("anzahl"), "anzahl", 1, datenbank.ANZAHL_MAX),
                    _preis_lesen(p.get("preis"))))
    if len({p[0] for p in aus}) != len(aus):
        raise Fehler("Jede Karte darf nur einmal vorkommen.")
    return aus


def verkaufen(con, nutzer: int, posten: list[tuple[int, int, float | None]]) -> dict:
    """Karten aus der Sammlung nehmen und in die Verkaufsliste schreiben, als ein Schritt."""
    karten = _karten(con, nutzer, [p[0] for p in posten])
    vorher = schritte.summe(con, nutzer)
    schritt = schritte.neuer_schritt()
    heute = date.today().isoformat()
    weg, erloes = 0, 0.0
    for k, (kid, anzahl, preis) in zip(karten, posten):
        if anzahl > k["anzahl"]:
            raise Fehler(f"Von „{k['name']}“ liegen nur {k['anzahl']} im Trade-Binder.")
        schritte.einfuegen(con, nutzer, "verkauf", {
            "nutzer_id": nutzer, **{f: k[f] for f in VERKAUF_FELDER}, "anzahl": anzahl, "preis": preis,
            "datum": heute}, schritt=schritt)
        if anzahl < k["anzahl"]:
            schritte.aendern_genau(con, nutzer, "karte", kid, {"anzahl": k["anzahl"] - anzahl}, schritt=schritt)
        else:
            schritte.loeschen(con, nutzer, "karte", kid, schritt=schritt)
        weg += anzahl
        erloes += anzahl * (preis or 0)
    if schritte.summe(con, nutzer)[1] != vorher[1] - weg:   # darf nie vorkommen; die Ausnahme rollt alles zurück
        raise Fehler("Summenprüfung fehlgeschlagen, nichts verkauft.", 500)
    return {"schritt": schritt, "posten": len(posten), "karten": weg, "erloes": round(erloes, 2)}


def summen(con, nutzer: int) -> dict:
    """Alle Verkäufe: Karten, Erlös, Karten ohne Preis. `gewinn` zählt nur Karten mit Verkaufs- und Kaufpreis in Euro."""
    z = con.execute(
        "SELECT COALESCE(SUM(anzahl), 0) AS karten, ROUND(COALESCE(SUM(anzahl * preis), 0), 2) AS erloes,"
        " COALESCE(SUM(CASE WHEN preis IS NULL THEN anzahl END), 0) AS ohne_preis,"
        " ROUND(SUM(CASE WHEN COALESCE(kaufpreis_waehrung, 'EUR') = 'EUR' THEN anzahl * (preis - kaufpreis) END), 2)"
        " AS gewinn FROM verkauf WHERE nutzer_id = ?", (nutzer,)).fetchone()
    return dict(z)


def verkaeufe(con, nutzer: int) -> dict:
    """Verkaufsliste. `schritt` nimmt den ganzen Verkauf zurück (`schritt_posten` Einträge gehören dazu)."""
    zeilen = [dict(z) for z in con.execute(
        "SELECT v.id, v.scryfall_id, v.name, v.set_code, v.nummer, v.sprache, v.foil, v.anzahl, v.preis, v.datum,"
        " (SELECT h.schritt FROM historie h WHERE h.tabelle = 'verkauf' AND h.datensatz = v.id"
        "  AND h.aktion = 'angelegt' ORDER BY h.id DESC LIMIT 1) AS schritt"
        " FROM verkauf v WHERE v.nutzer_id = ? ORDER BY v.id DESC LIMIT ?", (nutzer, LISTE_MAX))]
    je: dict[str, int] = {}
    for z in zeilen:
        je[z["schritt"]] = je.get(z["schritt"], 0) + 1
    for z in zeilen:
        z["foil"] = bool(z["foil"])
        z["schritt_posten"] = je[z["schritt"]]
    gesamt = con.execute("SELECT COUNT(*) FROM verkauf WHERE nutzer_id = ?", (nutzer,)).fetchone()[0]
    return {"verkaeufe": zeilen, "summen": summen(con, nutzer), "gekuerzt": gesamt > len(zeilen)}


# ---------------------------------------------------------------- Routen


def routen(h) -> list[Route]:

    def lesend(arbeit):
        def huelle(request):
            try:
                with closing(h.db()) as con:
                    con.execute("BEGIN")   # ein Stand für alle Abfragen dieser Antwort
                    return JSONResponse(arbeit(con))
            except Fehler as f:
                return fehler(str(f), f.status)
        return huelle

    def schreiben(arbeit):
        def innen(con):
            _pruefen(con)
            return arbeit(con)
        return run_in_threadpool(h.schreibvorgang, innen)

    async def auswahl(d: dict, erlaubt: set):
        if set(d) - {"karten", "auswahl"} - erlaubt or ("karten" in d) == ("auswahl" in d):
            raise Fehler("Bitte entweder „karten“ (Liste von IDs) oder „auswahl“ angeben.")
        ids, a = await run_in_threadpool(auswahl_lesen, d, h.nutzer, h.katalog_pfad)
        return lambda con: auswahl_ids(con, h.nutzer, ids, a)

    @lesend
    def stand(con):
        return kopf(con, h.nutzer)

    @lesend
    def liste(con):
        _pruefen(con)
        return verkaeufe(con, h.nutzer)

    @h.schreibend
    async def anlegen(request):
        return JSONResponse({"kiste_id": await schreiben(lambda con: erkennung.trade_kiste(con, h.nutzer))})

    @h.schreibend
    async def karten(request):
        d = await h.json_daten(request)
        ids = await auswahl(d, {"anzahl"})
        anzahl = None if d.get("anzahl") is None else _ganzzahl(d["anzahl"], "anzahl", 1, datenbank.ANZAHL_MAX)
        return JSONResponse(await schreiben(lambda con: hineinlegen(con, h.nutzer, ids(con), anzahl)))

    @h.schreibend
    async def zurueck(request):
        d = await h.json_daten(request)
        ids = await auswahl(d, {"ersatz_kiste"})
        ersatz = None if d.get("ersatz_kiste") is None else _ganzzahl(d["ersatz_kiste"], "ersatz_kiste", 1, GROSSE_ID - 1)
        return JSONResponse(await schreiben(lambda con: zuruecklegen(con, h.nutzer, ids(con), ersatz)))

    async def zur_auswahl(request, arbeit):
        """Nur lesende Auskunft zu den gewählten Karten."""
        ids = await auswahl(await h.json_daten(request), set())

        def lesen():
            with closing(h.db()) as con:
                con.execute("BEGIN")
                _pruefen(con)
                return arbeit(con, h.nutzer, ids(con))
        return JSONResponse(await run_in_threadpool(lesen))

    @h.schreibend
    async def verkauf_vorschlag(request):
        return await zur_auswahl(request, vorschlag)

    @h.schreibend
    async def verkaufsbilder(request):
        return await zur_auswahl(request, bilder)

    @h.schreibend
    async def preis_setzen(request):
        d = await h.json_daten(request)
        if set(d) != {"karte_id", "preis"}:
            raise Fehler("Bitte „karte_id“ und „preis“ (Euro oder null) angeben.")
        kid, preis = _ganzzahl(d["karte_id"], "karte_id", 1, GROSSE_ID - 1), _preis_lesen(d["preis"])
        return JSONResponse(await schreiben(lambda con: preis_merken(con, h.nutzer, kid, preis)))

    @h.schreibend
    async def angebote_laden(request):
        liste, uebersprungen = await run_in_threadpool(
            angebote.lesen, await datei_lesen(request, angebote.MAX_BYTES))
        await schreiben(lambda con: angebote.speichern(con, liste))
        return JSONResponse({"angebote": len(liste), "uebersprungen": uebersprungen})

    @h.schreibend
    async def verkauft(request):
        posten = posten_lesen(await h.json_daten(request))
        return JSONResponse(await schreiben(lambda con: verkaufen(con, h.nutzer, posten)))

    return [
        Route("/trade", stand),
        Route("/trade", anlegen, methods=["POST"]),
        Route("/trade/karten", karten, methods=["POST"]),
        Route("/trade/zurueck", zurueck, methods=["POST"]),
        Route("/trade/vorschlag", verkauf_vorschlag, methods=["POST"]),
        Route("/trade/verkauft", verkauft, methods=["POST"]),
        Route("/trade/verkaeufe", liste),
        Route("/trade/bilder", verkaufsbilder, methods=["POST"]),
        Route("/trade/preis", preis_setzen, methods=["PUT"]),
        Route("/trade/angebote", angebote_laden, methods=["POST"]),
    ]
