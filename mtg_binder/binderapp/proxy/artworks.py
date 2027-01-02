"""Artwork je Zeile beim Proxy-Druck selbst wählen (Wunsch des Nutzers, 02.01.2027).

Antworten des Nutzers: Exemplare einer Zeile lassen sich auf mehrere Artworks verteilen; die Auswahl zeigt jedes Artwork
einmal, auf Wunsch alle Drucke; die Wahl gilt nur für die offene Liste.

Die Drucke einer Karte kommen aus dem Katalog. Welche dasselbe Bild zeigen (`illustration_id`) und ob ihr Scan gut ist
(`image_status`), weiß der Katalog nicht, deshalb fragt der Server beim Öffnen der Auswahl einmal bei Scryfall nach (nur
die Oracle-ID der Karte geht hinaus) und merkt es sich im Speicher. Ohne Antwort zeigt die Auswahl alle Drucke einzeln.

Token (Wunsch des Nutzers, 02.01.2027): Unter einem Namen wie „Snake“ gibt es mehrere Token mit anderen Spielwerten, also
mehrere Oracle-IDs. Scryfall nähme zum Namen irgendeinen davon. `token_zum_namen` findet sie, `token_auswahl` beschreibt sie
mit Farbe, Werten und Text; danach wählt man wie sonst das Artwork.

Im Auftrag schreibt `verteilen` die Liste um: je gewähltem Bild eine eigene Zeile mit Set und Nummer (Deckstats-Format,
proxy/liste.py), die Silhouette Card Maker genau so lädt, der Rest wie ohne Wahl.
"""
from __future__ import annotations

import threading
import time
from collections import OrderedDict
from urllib.parse import urlencode

from binderapp.katalog import kartentext, suche
from binderapp.katalog.abgleich import API, OEFFNER, UUID, AbgleichFehler, Scryfall
from binderapp.katalog.regeln import _karten_nach_orakel
from binderapp.proxy import druckwahl, liste
from binderapp.proxy.laeufer import schluessel

SEITEN_MAX = 10              # je Seite 175 Drucke (Island: 6 Seiten)
GEMERKT_MAX = 100            # Karten im Speicher
GEMERKT_ZEIT = 24 * 3600
ZEITLIMIT = 15               # der Nutzer wartet vor dem offenen Dialog
ZEILEN_MAX = 1000
BILDER_JE_ZEILE = 200
OHNE_BILD = ("missing", "placeholder")
TOKEN_LAYOUTS = ("token", "double_faced_token", "emblem")
BEIKARTEN = ("art_series", "front_card")   # tragen den Namen einer Karte oder eines Themas, sind aber keins von beidem


class Artworkfehler(ValueError):
    def __init__(self, text: str, status: int = 400):
        super().__init__(text)
        self.status = status


def _schlafen(sekunden: float) -> None:
    if sekunden > 5:   # Pause nach „zu viele Anfragen“: nicht den Dialog warten lassen
        raise AbgleichFehler("Scryfall: zu viele Anfragen")
    time.sleep(sekunden)


def _oeffnen(anfrage, timeout):
    return OEFFNER.open(anfrage, timeout=min(timeout, ZEITLIMIT))


def bildkennung(karte: dict) -> str:
    """Gleiche Kennung = gleiches Bild; bei doppelseitigen Karten zählen beide Seiten. "" ohne Kennung."""
    if karte.get("illustration_id"):
        return str(karte["illustration_id"])
    seiten = [s.get("illustration_id") for s in karte.get("card_faces") or [] if isinstance(s, dict)]
    return "|".join(str(s or "") for s in seiten) if any(seiten) else ""


class Bildkennungen:
    """{scryfall_id: (Bildkennung, image_status)} je Karte von Scryfall, im Speicher gemerkt."""

    def __init__(self, scryfall=None, uhr=time.monotonic):
        self._scryfall = scryfall or Scryfall(oeffnen=_oeffnen, schlafen=_schlafen)
        self._uhr = uhr
        self._sperre = threading.Lock()   # eine Anfrage zur Zeit, sonst gälten die Abstände nicht
        self._gemerkt: OrderedDict[str, tuple[float, dict]] = OrderedDict()
        self._texte: dict[str, list[dict]] = {}   # höchstens die gut 1.000 Token des Katalogs

    def holen(self, oracle_id: str) -> dict[str, tuple[str, str]]:
        """Wirft `AbgleichFehler`, wenn Scryfall nicht antwortet."""
        with self._sperre:
            alt = self._gemerkt.get(oracle_id)
            if alt and self._uhr() - alt[0] < GEMERKT_ZEIT:
                return alt[1]
            url = f"{API}/cards/search?" + urlencode({"q": f"oracleid:{oracle_id}", "unique": "prints",
                                                      "include_extras": "true", "include_variations": "true"})
            werte: dict[str, tuple[str, str]] = {}
            for _ in range(SEITEN_MAX):
                antwort = self._scryfall.anfrage(url)
                for k in antwort.get("data") or []:
                    if isinstance(k, dict) and isinstance(k.get("id"), str):
                        werte[k["id"]] = (bildkennung(k), str(k.get("image_status") or ""))
                url = antwort.get("next_page") if antwort.get("has_more") else None
                if not url:
                    break
            self._gemerkt[oracle_id] = (self._uhr(), werte)
            self._gemerkt.move_to_end(oracle_id)
            while len(self._gemerkt) > GEMERKT_MAX:
                self._gemerkt.popitem(last=False)
            return werte

    def texte(self, oracle_ids: list[str]) -> dict[str, list[dict]]:
        """{oracle_id: Seiten wie `kartentext.lesen`} von Scryfall, für Token ohne Text im Katalog."""
        with self._sperre:
            offen = [o for o in oracle_ids if o not in self._texte]
            for karte in _karten_nach_orakel(self._scryfall, offen) if offen else []:
                zeile = kartentext.aus_karte(karte)
                if zeile:
                    self._texte[zeile["oracle_id"]] = zeile["seiten"]
            return {o: self._texte[o] for o in oracle_ids if o in self._texte}


def token_zum_namen(kat, name: str) -> list[str]:
    """Oracle-IDs der Token und Embleme mit diesem Namen (auch als eine Seite eines doppelseitigen Tokens), die mit den
    meisten Drucken zuerst. Leer, wenn eine echte Karte so heißt: Dann ist die gemeint, wie bisher."""
    formen = [name.strip()] + ([name.split(" // ")[0].strip()] if " // " in name else [])
    for form in formen:   # „Snake // Zombie“ ist genau dieser Token, erst danach zählt die Vorderseite
        zeilen = kat.execute(
            "SELECT d.oracle_id, COALESCE(d.layout, ''), COUNT(*) FROM druck d WHERE d.oracle_id IN"
            " (SELECT oracle_id FROM namen WHERE norm = ?) GROUP BY d.oracle_id, d.layout", (suche.normalisiere(form),)).fetchall()
        if any(layout not in TOKEN_LAYOUTS + BEIKARTEN for _, layout, _ in zeilen):
            return []
        zahl: dict[str, int] = {}
        for oracle_id, layout, n in zeilen:
            if layout in TOKEN_LAYOUTS:
                zahl[oracle_id] = zahl.get(oracle_id, 0) + n
        if zahl:
            return sorted(zahl, key=lambda o: (-zahl[o], o))
    return []


def token_auswahl(kat, name, kennungen: Bildkennungen) -> list[dict]:
    """Je Token `oracle_id`, `name`, `farben` („BG“, leer = farblos), `typ`, `seiten` (Werte und Text je Seite, leer, wenn
    weder Katalog noch Scryfall sie kennen), `drucke` (Anzahl) und `druck` (Beispiel für das Bild)."""
    if not isinstance(name, str) or not name.strip() or len(name) > 300:
        raise Artworkfehler("Ungültiger Name.")
    ids = token_zum_namen(kat, name)
    if not ids:
        raise Artworkfehler("Zu diesem Namen gibt es keine Token im Katalog.", 404)
    seiten = {o: kartentext.lesen(kat, o) for o in ids}
    ohne = [o for o in ids if not seiten[o]]
    if ohne:
        try:
            seiten.update(kennungen.texte(ohne))
        except AbgleichFehler:
            pass   # Farbe und Typ aus dem Katalog bleiben
    token = []
    for o in ids:
        drucke = suche.drucke(kat, o)
        kopf = kat.execute("SELECT name, farben, typzeile FROM druck WHERE oracle_id = ? LIMIT 1", (o,)).fetchone()
        token.append({"oracle_id": o, "name": kopf[0], "farben": kopf[1] or "", "typ": kopf[2] or "",
                      "seiten": seiten[o] or [], "drucke": len(drucke),
                      "druck": next((d for d in drucke if d["sprache"] == "en"), drucke[0])})
    return token


def auswahl(kat, oracle_id, kennungen: Bildkennungen) -> dict:
    """Drucke einer Karte, neueste zuerst, je Druck `artwork` (Kennung des Bilds), `erstes` (steht in der Ansicht
    „Artworks“ für dieses Bild) und `scan` (`gut`, `klein` oder None). `gruppiert` ist False ohne Scryfall."""
    if not isinstance(oracle_id, str) or not UUID.match(oracle_id):
        raise Artworkfehler("Ungültige Oracle-ID.")
    drucke = suche.drucke(kat, oracle_id)
    if not drucke:
        raise Artworkfehler("Zu dieser Karte gibt es keine Drucke im Katalog.", 404)
    try:
        info, gruppiert = kennungen.holen(oracle_id), True
    except AbgleichFehler:
        info, gruppiert = {}, False
    neben = {z[0]: (z[1] in druckwahl.OHNE_SET_ART, z[2]) for z in kat.execute(
        "SELECT scryfall_id, COALESCE(set_art, ''), promo FROM druck WHERE oracle_id = ?", (oracle_id,))}
    mit_bild = []
    for d in drucke:
        kennung, status = info.get(d["scryfall_id"], ("", ""))
        if status in OHNE_BILD:
            continue
        mit_bild.append({**d, "artwork": kennung or d["scryfall_id"], "erstes": False,
                         "scan": {"highres_scan": "gut", "lowres": "klein"}.get(status)})
    # Vertreter eines Bilds: guter Scan, englisch, kein Sammlerdeck, keine Promo, sonst der neueste Druck
    gesehen = set()
    for d in sorted(mit_bild, key=lambda d: (d["scan"] != "gut", d["sprache"] != "en", *neben[d["scryfall_id"]])):
        if d["artwork"] not in gesehen:
            gesehen.add(d["artwork"])
            d["erstes"] = True
    return {"drucke": mit_bild, "gruppiert": gruppiert}


def zeilen_ergaenzen(kat, karten: list[dict], sets_ignorieren: bool) -> None:
    """Für die Vorschau: `oracle_id` je Zeile (None: keine Auswahl möglich), `scryfall_id` des Drucks der Liste und
    `token`: wie viele verschiedene Token so heißen (0, wenn der Name eindeutig ist)."""
    for k in karten:
        k["oracle_id"] = k["scryfall_id"] = None
        k["token"], druck = 0, None
        if kat is None or k.get("status") == "unbekannt":
            continue
        k["oracle_id"] = druckwahl.oracle(kat, k["name"])
        if k["set"] and k["nummer"] and not sets_ignorieren:
            druck = kat.execute("SELECT scryfall_id, oracle_id FROM druck WHERE set_code = ? AND nummer = ? LIMIT 1",
                                (k["set"].lower(), k["nummer"])).fetchone()
            k["scryfall_id"] = druck[0] if druck else None
        token = token_zum_namen(kat, k["name"])
        if token:
            k["oracle_id"] = druck[1] if druck and druck[1] in token else token[0]
            k["token"] = len(token) if len(token) > 1 else 0


def wahl_lesen(kat, wahl, eigenes_bild) -> dict[int, dict]:
    """Prüft die Wahl eines Auftrags: {Zeile (ab 0): {"name", "bilder": [{"scryfall_id" | "eigen", "anzahl"}]}}.

    Ergebnis je Zeile `name` und `bilder` mit `anzahl` und entweder `set` und `nummer` oder `eigen` (Läufer-Eintrag aus
    `eigenes_bild(id)`)."""
    if wahl in (None, {}):
        return {}
    falsch = Artworkfehler("Ungültige Wahl der Artworks.")
    if not isinstance(wahl, dict) or len(wahl) > ZEILEN_MAX:
        raise falsch
    ergebnis = {}
    for zeile, w in wahl.items():
        if not str(zeile).isascii() or not str(zeile).isdigit() or not isinstance(w, dict) \
                or not isinstance(w.get("name"), str) or not isinstance(w.get("bilder"), list) \
                or len(w["bilder"]) > BILDER_JE_ZEILE:
            raise falsch
        bilder = []
        for b in w["bilder"]:
            n = b.get("anzahl") if isinstance(b, dict) else None
            if isinstance(n, bool) or not isinstance(n, int) or n < 1:
                raise falsch
            if b.get("eigen"):
                bilder.append({"anzahl": n, "eigen": eigenes_bild(b["eigen"])})
                continue
            if not isinstance(b.get("scryfall_id"), str):
                raise falsch
            if kat is None:
                raise Artworkfehler("Für die Wahl der Artworks fehlt der Katalog.", 409)
            druck = kat.execute("SELECT set_code, nummer FROM druck WHERE scryfall_id = ?",
                                (b["scryfall_id"],)).fetchone()
            if druck is None:
                raise Artworkfehler(f"Das Artwork für „{w['name']}“ gibt es nicht mehr. Bitte neu wählen.", 409)
            if "#" not in liste.zeile(n, "", druck[0], druck[1]):
                raise Artworkfehler(f"Das Artwork für „{w['name']}“ lässt sich nicht drucken. Bitte ein anderes wählen.")
            bilder.append({"anzahl": n, "set": druck[0], "nummer": druck[1]})
        if bilder:
            ergebnis[int(zeile)] = {"name": w["name"], "bilder": bilder}
    return ergebnis


def verteilen(karten: list[dict], wahl: dict[int, dict], eigene: dict, sets_ignorieren: bool) -> list[dict]:
    """Zeilen der Liste nach der Wahl aufteilen. Je neuer Zeile `name`, `set`, `nummer`, `anzahl`, `artwork` (vom Nutzer
    gewählt) und `bild` (eigenes Bild als Läufer-Eintrag oder None: von Scryfall). Nicht verteilte Exemplare bleiben,
    wie sie ohne Wahl wären: eigenes Bild nach Kartenname (`eigene`), sonst der Druck der Liste."""
    neu, benutzt = [], set()
    for i, k in enumerate(karten):
        rest = int(k.get("anzahl") or 1)
        w = wahl.get(i)
        if w:
            if schluessel(w["name"]) != schluessel(k["name"]) or sum(b["anzahl"] for b in w["bilder"]) > rest:
                raise Artworkfehler("Die gewählten Artworks passen nicht mehr zur Liste. Bitte neu prüfen.", 409)
            benutzt.add(i)
            for b in w["bilder"]:
                neu.append({"name": k["name"], "set": b.get("set", ""), "nummer": b.get("nummer", ""),
                            "anzahl": b["anzahl"], "artwork": True, "bild": b.get("eigen")})
                rest -= b["anzahl"]
        if rest:
            neu.append({"name": k["name"], "set": "" if sets_ignorieren else k.get("set") or "",
                        "nummer": "" if sets_ignorieren else k.get("nummer") or "", "anzahl": rest, "artwork": False,
                        "bild": eigene.get(schluessel(k["name"]))})
    if benutzt != set(wahl):
        raise Artworkfehler("Die gewählten Artworks passen nicht mehr zur Liste. Bitte neu prüfen.", 409)
    return neu


def text(karten: list[dict]) -> str:
    return "\n".join(liste.zeile(k["anzahl"], k["name"], k["set"], k["nummer"]) for k in karten)
