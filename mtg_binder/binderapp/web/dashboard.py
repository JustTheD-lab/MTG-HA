"""Dashboard (Wunsch des Nutzers, 06.11.2026): alle Kennzahlen der Sammlung auf einer Seite, nur lesend.

    GET /api/dashboard   Kopf (Wert, Veränderung, Zahlen), Verlauf, teuerste Karten, Gewinner und Verlierer je Abstand
                         (je 10, in Euro und Prozent, ab 0,50 €; Paket 9),
                         Verteilungen (Karten und Euro je Farbe, Seltenheit, Typ, Sprache, Manawert, Preisbereich,
                         Erkennung, Set), Binder, Kisten und Decks, Zuwachs je Monat, Scans je Tag, kommende Drops,
                         eigene Secret Lairs (Kaufpreis, Wert, Gewinn/Verlust; ab Version 18)

Dieselben Abfragen wie Regal, Sammlung und Home Assistant (`ha.daten`, `preise.werte`); neu sind nur die Verteilungen.
Der Verlauf zeigt die **Preisentwicklung des heutigen Bestands**: `preis` kennt nur Produkte, die am jeweiligen Tag zur
Sammlung gehörten, eine einfache Summe je Tag würde also mit jeder neuen Karte springen. Darum läuft er vom heutigen Wert
rückwärts über die Änderungen je Produkt, wie `veraenderung_gesamt` nur aus Preisen, die es wirklich gab.

Tempo (09.12.2026, „Das Laden des Dashboards dauert immer extrem lange“): Die ganze Antwort bleibt bis zur nächsten
Änderung gemerkt (`stand`). Nach einer Änderung rechnet nur noch der Bestand neu: Die Änderungen je Preistag merkt sich
`_aenderung_je_tag` über Änderungen an der Sammlung hinweg und führt sie nur für geänderte Produkte nach; der
Preisabruf im Add-on rechnet sie nach jedem Abruf vor (`vorwaermen`). Verteilungen zählen in einer temporären Tabelle,
Gewinner und Verlierer brauchen eine Abfrage je Abstand, der Kopf nicht mehr den Deckabgleich für Home Assistant.
"""
from __future__ import annotations

import json
import threading
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path

from starlette.concurrency import run_in_threadpool
from starlette.responses import JSONResponse
from starlette.routing import Route

from binderapp.db.datenbank import verbinden, version
from binderapp.ha import daten as ha_daten
from binderapp.preise import gewinn, werte
from binderapp.secretlair import drops as secret_drops
from binderapp.web import kisten as k_
from binderapp.web.helfer import Fehler

__all__ = ["routen", "verlauf", "verteilungen"]

TOP_KARTEN = 12
BEWEGUNG_ABSTAENDE = ("vortag", "tage3", "tage7", "tage30")   # Gewinner und Verlierer (Paket 9: Woche und Monat dazu)
TOP_SETS = 10
VERLAUF_TAGE = 400     # Preistage im Verlauf
ZUWACHS_MONATE = 24
SCAN_TAGE = 30
DROPS = 4

# Bestand, den der Verlauf bewertet: Anzahl je Produkt und Foil
BESTAND_SAMMLUNG = """
    SELECT kd.cardmarket_id AS id, k.foil AS foil, SUM(k.anzahl) AS anzahl
    FROM karte k JOIN kartendaten kd ON kd.scryfall_id = k.scryfall_id
    WHERE k.nutzer_id = ? AND kd.cardmarket_id IS NOT NULL GROUP BY 1, 2"""
# Nur ein Teil davon als JSON [[Produkt, Foil, Anzahl], …]; die Anzahl ist der Unterschied zum gemerkten Bestand,
# also auch negativ (weggefallene Karten)
BESTAND_LISTE = """
    SELECT json_extract(value, '$[0]') AS id, json_extract(value, '$[1]') AS foil,
           json_extract(value, '$[2]') AS anzahl FROM json_each(?)"""
# Änderung je Preistag und Produkt gegen den vorigen Tag, an dem dieses Produkt einen Preis hatte
SQL_VERLAUF = """
WITH bestand AS ({bestand}
), schritt AS (
    SELECT p.tag, p.cardmarket_id AS id, p.{normal} AS normal, p.{foil} AS foil_preis,
           LAG(p.{normal}) OVER fenster AS normal_vorher, LAG(p.{foil}) OVER fenster AS foil_vorher
    FROM preis p
    WHERE p.tag >= ? AND p.cardmarket_id IN (SELECT id FROM bestand)
    WINDOW fenster AS (PARTITION BY p.cardmarket_id ORDER BY p.tag)
)
SELECT s.tag, SUM(b.anzahl * (CASE WHEN b.foil THEN s.foil_preis - s.foil_vorher ELSE s.normal - s.normal_vorher END))
FROM schritt s JOIN bestand b ON b.id = s.id GROUP BY s.tag
"""
# Dasselbe nur für den neuesten Preistag: Den kann das Nachtragen der Preise neuer Karten noch ändern. Die vorige
# Zeile ist wie bei LAG oben die letzte frühere des Produkts im Zeitraum.
SQL_VERLAUF_NEUESTER = """
WITH bestand AS ({bestand}
), vorher AS MATERIALIZED (
    SELECT b.id, b.foil, b.anzahl,
           (SELECT MAX(r.tag) FROM preis r WHERE r.cardmarket_id = b.id AND r.tag >= ? AND r.tag < ?) AS tag
    FROM bestand b
)
SELECT SUM(v.anzahl * (CASE WHEN v.foil THEN p.{foil} - q.{foil} ELSE p.{normal} - q.{normal} END))
FROM vorher v   -- CROSS JOIN legt die Reihenfolge fest, sonst liest SQLite alle Tage je Produkt
CROSS JOIN preis p ON p.cardmarket_id = v.id AND p.tag = ?
CROSS JOIN preis q ON q.cardmarket_id = v.id AND q.tag = v.tag
"""
VERLAUF_NEU_AB = 1000   # mehr geänderte Produkte: Verlauf ganz neu rechnen statt nachführen

# Verteilungen: Karten mit Ort einmal mit allen Merkmalen und dem heutigen Preis in eine temporäre Tabelle, die
# Gruppen zählen dann nur noch darin (vorher zehn Abfragen über Karten, Kartendaten und Preise; Messung 09.12.2026)
BASIS = "temp.dashboard_basis"
SQL_BASIS = f"""
CREATE TEMP TABLE dashboard_basis AS
SELECT k.anzahl AS anzahl, {{preis}} AS preis, kd.farbgruppe AS farbe, kd.seltenheit AS seltenheit, kd.haupttyp AS typ,
       k.sprache AS sprache, {k_.MANA_STUFE} AS mana, CASE WHEN k.geprueft THEN 'geprueft' ELSE k.status END AS erkennung,
       k.foil AS foil, {k_.SATZ} AS satz, kd.set_name AS set_name
{k_.VON} LEFT JOIN preis p ON p.cardmarket_id = kd.cardmarket_id AND p.tag = ?
WHERE k.nutzer_id = ? AND {k_.ORT_DA}
"""
# Spalten nur aus dieser Liste kommen ins SQL (Spalten der temporären Tabelle)
GRUPPEN = {
    "farbe": ("farbe", ""),
    "seltenheit": ("seltenheit", ""),
    "typ": ("typ", ""),
    "sprache": ("sprache", ""),
    "mana": ("mana", "WHERE typ IS NOT NULL AND typ != 'land'"),
    "erkennung": ("erkennung", ""),
    "foil": ("foil", ""),
}
# Reihenfolge der Bereiche: von teuer nach günstig, zuletzt ohne Preis
PREISBEREICHE = (("ab50", "ab 50 €", 50), ("ab20", "20 bis 50 €", 20), ("ab5", "5 bis 20 €", 5),
                 ("ab1", "1 bis 5 €", 1), ("unter1", "unter 1 €", 0))

SQL_GRUPPE = f"""
SELECT {{ausdruck}} AS wert, SUM(anzahl) AS karten, COUNT(*) AS posten, COALESCE(SUM(anzahl * preis), 0) AS euro
FROM {BASIS} {{bedingung}}
GROUP BY 1
"""
SQL_SETS = f"""
SELECT satz AS wert, MIN(set_name) AS name, SUM(anzahl) AS karten, COALESCE(SUM(anzahl * preis), 0) AS euro
FROM {BASIS} WHERE satz IS NOT NULL
GROUP BY 1 ORDER BY {{sortierung}} DESC, wert LIMIT ?
"""
SQL_ZUWACHS = f"""
SELECT substr(k.angelegt, 1, 7) AS monat, SUM(k.anzahl) AS karten FROM karte k
WHERE k.nutzer_id = ? AND {k_.ORT_DA} GROUP BY 1 ORDER BY 1 DESC LIMIT ?
"""
SQL_SCANS = """
SELECT substr(f.aufgenommen, 1, 10) AS tag, COUNT(*) AS fotos
FROM scan_foto f JOIN scan_durchgang d ON d.id = f.durchgang_id
WHERE d.nutzer_id = ? AND f.aufgenommen >= ? AND f.status != 'verworfen' GROUP BY 1
"""
SQL_DROPS = """
SELECT d.id, d.name, d.verkauf, COUNT(k.id) AS karten, SUM(k.anzahl * k.teuer) AS teuer,
       (SELECT k2.scryfall_id FROM secret_karte k2 WHERE k2.drop_id = d.id AND k2.scryfall_id IS NOT NULL
        ORDER BY k2.teuer IS NULL, k2.teuer DESC, k2.id LIMIT 1) AS bild
FROM secret_drop d LEFT JOIN secret_karte k ON k.drop_id = d.id
WHERE d.verkauf > ? GROUP BY d.id ORDER BY d.verkauf, d.id LIMIT ?
"""


def neuer_merk() -> dict:
    """Gedächtnis des Verlaufs (siehe `_aenderung_je_tag`)."""
    return {"sperre": threading.Lock()}


_MERKE: dict[str, dict] = {}   # je Datenbankdatei: Route und Vorwärmen teilen sich das Gedächtnis
_MERKE_SPERRE = threading.Lock()


def merk_fuer(datenbank) -> dict:
    with _MERKE_SPERRE:
        return _MERKE.setdefault(str(Path(datenbank).resolve()), neuer_merk())


def vorwaermen(datenbank, nutzer: int = ha_daten.NUTZER) -> None:
    """Rechnet den Verlauf im Hintergrund vor (Preisabruf im Add-on: beim Start und nach jedem Abruf oder Nachtragen).
    So liest nicht der erste Blick aufs Dashboard nach einem neuen Preistag alle Preiszeilen."""
    with closing(verbinden(datenbank, nur_lesen=True)) as con:
        con.execute("BEGIN")
        if version(con) < 8:
            return
        verlauf(con, nutzer, werte.gewaehlt(con, nutzer), merk_fuer(datenbank))


def _aenderung_je_tag(con, nutzer: int, preisart: str, tage: list[str], merk: dict | None) -> dict[str, float | None]:
    """{Preistag: Änderung des heutigen Bestands gegen den vorigen Preistag des jeweiligen Produkts}.

    Der Verlauf liest alle Preiszeilen des Zeitraums (am PC 1,3 s bei 78 Tagen, wächst mit jedem Tag). Mit `merk`
    rechnet er das nur einmal je Preisstand: Die Änderungen der früheren Tage bleiben gemerkt, ein neuer oder
    geänderter Bestand wird nur für die geänderten Produkte nachgeführt (die Rechnung ist eine Summe je Produkt).
    Den neuesten Tag rechnet jede Anfrage frisch, weil das Nachtragen der Preise neuer Karten ihn noch ändert."""
    normal, foil = werte.PREISARTEN[preisart]
    ab, neuester = tage[-1], tage[0]

    def je_tag(bestand_sql: str, parameter) -> dict:
        sql = SQL_VERLAUF.format(bestand=bestand_sql, normal=normal, foil=foil)
        return dict(con.execute(sql, (*parameter, ab)).fetchall())

    if merk is None:
        return je_tag(BESTAND_SAMMLUNG, (nutzer,))
    bestand = {(z[0], z[1]): z[2] for z in con.execute(BESTAND_SAMMLUNG, (nutzer,))}
    # Frühere Preistage ändern sich nur mit einem neuen Abruf oder beim Aufräumen alter Tage: beides steht in preisabruf
    frueher = tuple(tuple(z) for z in con.execute(
        "SELECT tag, erstellt, abgerufen, gespeichert FROM preisabruf WHERE tag >= ? AND tag < ? ORDER BY tag",
        (ab, neuester)))
    schluessel = (nutzer, preisart, neuester, frueher)
    with merk["sperre"]:
        m = merk.get("verlauf")
        anders = None
        if m is not None and m["schluessel"] == schluessel:
            alt = m["bestand"]
            anders = [[i, f, n - alt.get((i, f), 0)] for (i, f), n in bestand.items() if n != alt.get((i, f), 0)]
            anders += [[i, f, -n] for (i, f), n in alt.items() if (i, f) not in bestand]
        if anders is None or len(anders) > VERLAUF_NEU_AB:
            m = {"schluessel": schluessel, "aenderung": je_tag(BESTAND_SAMMLUNG, (nutzer,))}
        elif anders:
            for tag, summe in je_tag(BESTAND_LISTE, (json.dumps(anders),)).items():
                if summe is not None:
                    m["aenderung"][tag] = (m["aenderung"].get(tag) or 0) + summe
        m["bestand"] = bestand
        merk["verlauf"] = m
        aenderung = dict(m["aenderung"])
    sql = SQL_VERLAUF_NEUESTER.format(bestand=BESTAND_SAMMLUNG, normal=normal, foil=foil)
    aenderung[neuester] = con.execute(sql, (nutzer, ab, neuester, neuester)).fetchone()[0]
    return aenderung


def verlauf(con, nutzer: int, preisart: str, merk: dict | None = None) -> list[dict]:
    """[{"tag", "wert"}] der letzten Preistage, aufsteigend. Der letzte Wert ist der heutige Gesamtwert."""
    gesamt = werte.gesamtwert(con, nutzer, preisart)
    if gesamt is None:
        return []
    tage = [z[0] for z in con.execute("SELECT tag FROM preisabruf ORDER BY tag DESC LIMIT ?", (VERLAUF_TAGE,))]
    aenderung = _aenderung_je_tag(con, nutzer, preisart, tage, merk)
    punkte, wert = [], gesamt["wert"]
    for tag in tage:   # neuester zuerst: der Wert des Vortags ist der heutige minus die Änderung von heute
        punkte.append({"tag": tag, "wert": round(wert, 2)})
        wert -= aenderung.get(tag) or 0
    return punkte[::-1]


def _gruppe(con, name: str) -> list[dict]:
    ausdruck, bedingung = GRUPPEN[name]
    sql = SQL_GRUPPE.format(ausdruck=ausdruck, bedingung=bedingung)
    return [{"wert": z["wert"], "karten": z["karten"], "posten": z["posten"], "euro": round(z["euro"], 2)}
            for z in con.execute(sql)]


def _preisbereiche(con) -> list[dict]:
    stufen = " ".join(f"WHEN preis >= {grenze} THEN '{schluessel}'" for schluessel, _, grenze in PREISBEREICHE)
    sql = SQL_GRUPPE.format(ausdruck=f"CASE {stufen} ELSE 'ohne' END", bedingung="")
    gefunden = {z["wert"]: z for z in con.execute(sql)}
    ergebnis = []
    for schluessel, text in [(s, t) for s, t, _ in PREISBEREICHE] + [("ohne", "ohne Preis")]:
        z = gefunden.get(schluessel)
        ergebnis.append({"wert": schluessel, "text": text, "karten": z["karten"] if z else 0,
                         "euro": round(z["euro"], 2) if z else 0})
    return ergebnis


def _sets(con, sortierung: str) -> list[dict]:
    sql = SQL_SETS.format(sortierung=sortierung)
    return [{"wert": z["wert"], "name": z["name"], "karten": z["karten"], "euro": round(z["euro"], 2)}
            for z in con.execute(sql, (TOP_SETS,))]


def verteilungen(con, nutzer: int, preisart: str) -> dict:
    con.execute(f"DROP TABLE IF EXISTS {BASIS}")
    con.execute(SQL_BASIS.format(preis=werte.preis_ausdruck(preisart)), (werte.neuester_tag(con), nutzer))
    try:
        ergebnis = {name: _gruppe(con, name) for name in GRUPPEN}
        ergebnis["preisbereiche"] = _preisbereiche(con)
        # je Sicht die eigenen zehn größten Sets: nach Karten und nach Euro sind es oft andere
        ergebnis["sets"] = {"karten": _sets(con, "karten"), "euro": _sets(con, "euro")}
    finally:
        con.execute(f"DROP TABLE IF EXISTS {BASIS}")
    return ergebnis


def _kaufpreis(con, nutzer: int, preisart: str) -> dict | None:
    """Gewinn und Verlust gegen den Kaufpreis (Paket 8, preise/gewinn.py): nur Karten mit Kaufpreis in Euro und
    heutigem Preis zählen, die anderen stehen gezählt daneben. None, solange keine Karte einen Kaufpreis hat."""
    if werte.neuester_tag(con) is None:
        return None
    b = gewinn.gesamt(con, nutzer, preisart)
    if not b or not b["mit_kaufpreis"]:
        return None
    return {**b, "kauf": b["kauf"] or 0, "wert": b["wert"] or 0}

def _scans(con, nutzer: int, heute: date) -> list[dict]:
    anfang = heute - timedelta(days=SCAN_TAGE - 1)
    fotos = dict(con.execute(SQL_SCANS, (nutzer, anfang.isoformat())).fetchall())
    tage = [(anfang + timedelta(days=i)).isoformat() for i in range(SCAN_TAGE)]
    return [{"tag": t, "fotos": fotos.get(t, 0)} for t in tage]


def _drops(con, heute: date) -> list[dict]:
    if version(con) < 12:
        return []
    return [{**dict(z), "teuer": None if z["teuer"] is None else round(z["teuer"], 2)}
            for z in con.execute(SQL_DROPS, (heute.isoformat(), DROPS))]


def _secret_besitz(con) -> dict | None:
    """Summe der eigenen Secret Lairs wie oben in der Secret-Lair-Ansicht (Wunsch des Nutzers, 09.11.2026)."""
    if version(con) < 18:
        return None
    return secret_drops.besitz_gesamt(secret_drops.liste(con, nur_eigene=True))


def stand(con) -> tuple:
    """Ändert sich, sobald sich Karten, Kartendaten oder Preise ändern (jede Änderung der Sammlung steht in `historie`)."""
    return tuple(con.execute(
        "SELECT (SELECT MAX(id) FROM historie), (SELECT COUNT(*) FROM historie), (SELECT COUNT(*) FROM preis),"
        " (SELECT MAX(tag) FROM preisabruf), (SELECT COUNT(*) FROM kartendaten),"
        " (SELECT MAX(geaendert) FROM kartendaten)").fetchone())


def _sammlung(con, nutzer: int, merk: dict | None = None) -> dict:
    """Der teure Teil: alles, was nur von Karten und Preisen abhängt."""
    art = werte.gewaehlt(con, nutzer)
    kopf = ha_daten.kopf(con, nutzer, art, fehlt_kosten=False)
    return {
        "preisart": art, "preisarten": werte.auswahl(con, nutzer),
        "preise": werte.stand(con),
        "wert": kopf["gesamtwert"], "tag": kopf["preistag"], "ohne_preis": kopf["ohne_preis"],
        "karten": kopf["karten"], "posten": kopf["posten"], "veraenderung": kopf["veraenderung"],
        "binder": kopf["binder"], "kisten": kopf["kisten"], "decks": kopf["decks"],
        "kaufpreis": _kaufpreis(con, nutzer, art),
        "verlauf": verlauf(con, nutzer, art, merk),
        "teuerste": werte.teuerste(con, nutzer, TOP_KARTEN, art, mit_bild=True),
        "bewegung": werte.rangliste(con, nutzer, art, BEWEGUNG_ABSTAENDE, mit_bild=True),
        "verteilung": verteilungen(con, nutzer, art),
        "zuwachs": [dict(z) for z in con.execute(SQL_ZUWACHS, (nutzer, ZUWACHS_MONATE)).fetchall()][::-1],
    }


def _aktuell(con, nutzer: int, heute: date) -> dict:
    """Der günstige Teil, der sich auch ohne Änderung an den Karten bewegt."""
    return {"status": ha_daten.status(con, nutzer), "scans": _scans(con, nutzer, heute), "drops": _drops(con, heute),
            "secret_besitz": _secret_besitz(con)}


def lesen(con, nutzer: int, heute: date | None = None) -> dict:
    return {**_sammlung(con, nutzer), **_aktuell(con, nutzer, heute or date.today())}


def routen(h) -> list[Route]:
    merk: dict = {}   # letzte Antwort zu `stand`: Der Verlauf kostet auf dem Mini-PC Sekunden, ändert sich aber selten
    verlauf_merk = merk_fuer(h.datenbank)   # Änderungen je Preistag, auch über Änderungen an der Sammlung hinweg

    @k_._lesen
    def dashboard(request):
        with closing(h.db()) as con:
            con.execute("BEGIN")  # ein Stand für alle Abfragen dieser Antwort
            k_._ab_version_3(con, 404)
            k_._ab_version_8(con)
            jetzt = stand(con)
            if merk.get("stand") != jetzt:
                merk.update(daten=_sammlung(con, h.nutzer, verlauf_merk), stand=jetzt)
            return JSONResponse({**merk["daten"], **_aktuell(con, h.nutzer, date.today())})

    @k_._lesen
    def preisart(request):
        """Gewählte Preisart und alle wählbaren (für Dashboard, Karten und Kisten)."""
        with closing(h.db()) as con:
            return JSONResponse(werte.auswahl(con, h.nutzer))

    @h.schreibend
    async def preisart_waehlen(request):
        """Preisart für alle Werte wählen (Paket „Preisart wählbar“); Änderung mit Historie."""
        d = await h.json_daten(request)
        art = d.get("preisart")
        if set(d) - {"preisart"} or art not in werte.PREISARTEN:
            raise Fehler("Preisart wählen: " + ", ".join(werte.PREISARTEN) + ".")

        def arbeit(con):
            if art not in werte.arten(con):
                raise Fehler("Diese Preisart gibt es erst ab Datenbankversion 21.", 409)
            werte.waehlen(con, h.nutzer, art)
            return werte.auswahl(con, h.nutzer)
        return JSONResponse(await run_in_threadpool(h.schreibvorgang, arbeit))

    return [Route("/dashboard", dashboard), Route("/preisart", preisart),
            Route("/preisart", preisart_waehlen, methods=["PUT"])]
