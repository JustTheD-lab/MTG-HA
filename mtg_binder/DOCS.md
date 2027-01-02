# MTG Binder

Bücherregal, Lesetisch, Kisten und Prüfansicht deiner Magic-Binder, direkt im Seitenmenü von Home Assistant
(auch unterwegs über Nabu Casa). Sichtbar nur für Admins; ein eigenes Passwort gibt es im Add-on nicht.

Die Erkennung der Karten läuft weiter auf dem PC mit Grafikkarte. Hochgeladene Fotos warten im Add-on, bis der
PC sie über Port 8099 abholt (nur im Heimnetz, nur mit Schlüssel).

## Erkennung am PC einrichten und verbinden

1. In der App im Regal auf **„PC verbinden“** tippen und **„Schlüssel erzeugen“**. Der Schlüssel erscheint nur
   einmal; geht er verloren, erzeugst du einfach einen neuen (der alte gilt dann nicht mehr).
2. Im selben Fenster **„Installer herunterladen“** (`MTG-Binder-Setup.exe` aus dem GitHub-Release dieses
   Repositorys, passend zur Version des Add-ons). Am PC starten (Windows 10 oder 11 mit NVIDIA-Grafikkarte; Windows
   warnt eventuell, weil der Installer nicht signiert ist: „Weitere Informationen“ → „Trotzdem ausführen“).
   Der Installer fragt nach dem **Zielordner** (gut 30 GB frei, gern eine andere Platte), der **Adresse**
   (`http://<IP von Home Assistant>:8099`) und dem **Schlüssel**, dazu Autostart und Desktop-Verknüpfung. Dann lädt
   er Python, die Erkennung, die Python-Pakete, die Scryfall-Daten und Kartenbilder und baut Katalog,
   Namensverzeichnis und Bildindex. Beim ersten Mal dauert das einige Stunden; ein Abbruch setzt beim nächsten Start
   des Installers fort. Entfernen: Windows-Einstellungen → Apps → „MTG Binder Erkennung“.
3. **Updates der PC-Erkennung laufen automatisch:** Bringt ein Add-on-Update auch für die Erkennung am PC etwas
   Neues, lädt sie es innerhalb einer Stunde nach, sobald sie gerade nichts erkennt, prüft die Dateien gegen die Prüfsummen aus dem Add-on und
   startet neu. Ändern sich die Python-Pakete, installiert sie sie mit. Ändert
   sich für sie nichts, bleibt sie, wie sie ist; ihre Version ist dann älter als die des Add-ons, und das ist richtig so.
4. Das Symbol neben der Uhr zeigt den Stand: grau = aus, grün = wartet, messing = erkennt, rot = Fehler.
   Rechtsklick: Jetzt abholen, Pause, Betriebsart (im Hintergrund nachsehen oder abarbeiten und beenden),
   Katalog senden, Verbindung testen, Einstellungen, Protokoll, Mit Windows starten, Beenden.
5. Beim Start schickt die Erkennung den Kartenkatalog (etwa 126 MB), wenn das Add-on keinen oder einen älteren
   hat. Damit funktionieren „Karte hinzufügen“ und „Druck ändern“ auch, wenn der PC aus ist.

## Neue Karten von Scryfall (täglich)

Das Add-on gleicht seinen Kartenkatalog einmal täglich selbst mit Scryfall ab, auch wenn der PC aus ist. Es holt
**nur Neues**: Scryfall listet alle Karten in einer Änderungsliste (das dauert wegen der Grenzen von Scryfall
einige Minuten im Hintergrund); vollständig geladen werden nur Karten, die der Katalog noch nicht kennt, in allen
Sprachen. Junge Drucke ohne Cardmarket-Produkt fragt das Add-on bis zu 120 Tage lang täglich nach, denn Scryfall
trägt das Produkt bei neuen Sets oft erst später nach; danach bekommen die Karten ihren Preis.
Ohne Katalog im Add-on gibt es keinen Abgleich (den ersten schickt die Erkennung am PC). Fehler, etwa ohne
Internet, stehen im Protokoll; der nächste Versuch folgt nach einer Stunde.

Nur das Add-on fragt Scryfall. Neue und geänderte Karten merkt es sich in einer Liste. Die Erkennung am PC holt
sie stündlich über das Heimnetz ab (Port 8099, mit Schlüssel), wenn keine Fotos warten, und trägt sie in ihren
eigenen Katalog ein. Danach lädt sie die Bilder neuer Karten direkt vom Bildserver von Scryfall und hängt sie an
den Bildindex an. Neue Karten werden so auch auf Fotos erkannt. Bilder aus der Vorschauzeit eines Sets nimmt sie
nicht, sondern erst den fertigen Scan; dafür fragt das Add-on junge Drucke ohne fertigen Scan täglich nach.
Beim ersten Abgleich nach dem Update kommen alle Drucke der letzten 120 Tage einmal in die Liste. Ist das Add-on
nicht erreichbar, versucht es die Erkennung eine Stunde später wieder.

## Einbau (über das Add-on-Repository)

1. In Home Assistant: Einstellungen → Add-ons (in neueren Versionen „Apps“) → Store → Menü oben rechts →
   „Repositories“ → `https://github.com/JustTheD-lab/MTG-HA` eintragen. „MTG Binder“ erscheint im Store →
   Installieren (baut das Abbild, dauert ein paar Minuten).
2. Reiter „Konfiguration“: **Speicherort** auf einen Ordner des Netzlaufwerks setzen, z. B.
   `/share/netzlaufwerk/mtg-binder`. Das Netzlaufwerk bindest du vorher unter Einstellungen → System →
   Speicher → „Netzwerkspeicher hinzufügen“ ein (Verwendung „Freigabe“ oder „Medien“). Leer lassen geht zum
   Ausprobieren; dann liegen Fotos und Bilder auf dem Rechner von Home Assistant.
3. Starten und „In der Seitenleiste anzeigen“ einschalten.
4. Die Erkennung am PC einrichten (Abschnitt oben) und im Regal mit „Neuer Binder“ die ersten Fotos hochladen.

## Preise

Das Add-on lädt einmal täglich den Price Guide von Cardmarket (etwa 25 MB) und speichert für die Karten deiner
Sammlung **Low** und **Durchschnitt 7 Tage** (bei Foil-Karten die Foil-Preise). Jede Karte zeigt beides im unteren
Rand („ab … · Ø …“), Binder und Kisten ihren Gesamtwert (Durchschnitt 7 Tage). Die große Kartenansicht zeigt die
Veränderung gegen Vortag, 3 und 30 Tage – erst, wenn genug Tage gesammelt sind, vorher „–“. Der Knopf
**„Cardmarket“** in der Kartenansicht öffnet die Seite genau dieses Drucks bei Cardmarket (bei Foil-Karten nur
Foil-Angebote); Verkäuferland, Kartensprache und Mindestzustand stellst du in der Kaufliste unter
„Cardmarket-Filter“ ein, sie gelten für alle Knöpfe „Cardmarket“.
Neue Karten bekommen ihren Preis etwa eine halbe Minute nach der Erkennung aus der Datei des Tages.
Der Verlauf bleibt Tag für Tag in der Datenbank. Erreicht er etwa 200 MB, fallen die ältesten Tage weg; die letzten
40 Tage bleiben immer.
Damit die Karten ihrem Cardmarket-Produkt zugeordnet werden, braucht das Add-on den Katalog ab Version 2: Den
schickt die Erkennung am PC beim nächsten Start automatisch.

## Bulk-Scan mit dem Card Slinger

1. Handy über dem Card Slinger befestigen, im Regal auf **„Scannen“** tippen, dann **„Scan starten“**.
   Die Kamera geht im Browser nur über HTTPS: Home Assistant am Handy über die **Nabu-Casa-Adresse** öffnen
   (über `http://<IP>:8123` bleibt die Kamera gesperrt).
2. Den Rahmen mit dem Regler so einstellen, dass er die Karte in der Scanzone umschließt. Zu Beginn muss die
   Scanzone leer sein: Das erste ruhige Bild merkt sich das Add-on als „leer“.
3. Karten einwerfen. Das Handy schickt laufend ein kleines Graustufenbild der Scanzone; das Add-on erkennt
   Bewegung, wartet, bis die Karte still liegt, und löst dann genau ein Foto aus (Klick-Ton, Zähler). Eine Karte
   sollte etwa eine Sekunde liegen, bevor die nächste kommt.
4. „Letztes verwerfen“ nimmt ein falsches Foto zurück, „Jetzt auslösen“ erzwingt eines. „Fertig“ beendet den
   Durchgang. Die Fotos liegen unverändert unter `fotos/scan/<Durchgang>/` und erscheinen im **Scan-Eingang**.
   Gelöscht wird dort nichts, verworfene Fotos lassen sich zurückholen.
5. Läuft die Erkennung am PC, holt sie die Scan-Fotos ab (nach den Binderseiten) und legt die erkannten Karten in
   die Kiste **„Scan-Eingang“**. Gleiche sichere Drucke werden zu einem Posten mit Anzahl zusammengefasst,
   unsichere bleiben einzeln und stehen in der Prüfansicht. Ist der PC aus, warten die Fotos im Scan-Eingang.
   Der Name erscheint meist schon nach ein bis zwei Sekunden.

**Foil und Sets je Durchgang:** Am Scan-Bildschirm stellst du vor dem Start oder während des Scans ein:
- **„Alle Karten Foil“:** Jede danach erkannte Karte ist Foil.
- **„Sets wählen“:** Nach Name oder Code suchen, ein Set antippen. Die App hakt die zugehörigen Codes vor (Hauptset,
  Commander, Bonus-Reihen, Special Guests vom selben Tag), du kannst weitere dazunehmen oder abwählen. Die Karte
  wird wie immer erkannt; nur der Druck wird unter diesen Sets gesucht. Gibt es die Karte in keinem davon, kommt
  sie als „unsicher“ zur Prüfung.

Ein neuer Durchgang beginnt wieder ohne Foil und ohne Set-Auswahl.

**The List oder Original:** Viele Karten aus The List sehen aus wie ihr Original, nur mit einem kleinen
Planeswalker-Symbol unten links. Die Erkennung sucht dieses Symbol im Originalfoto. Fehlt es beim Bulk-Scan
eindeutig, gilt die Karte als sicheres Original. Ist sie sich nicht sicher, fragt die Prüfansicht mit den Knöpfen
„Original“ und „The List“. Hast du in demselben Binder, in derselben Kiste oder beim Bulk-Scan schon mindestens
fünfmal entschieden, steht deine häufigere Wahl als Hauptknopf vorne, und darüber steht, wie oft du dich wofür
entschieden hast. Die Entscheidung triffst immer du; die Grenze für das sichere Original ändert sich nie von selbst.

**Unscharfe Fotos:** Die Erkennung misst bei jedem Scan-Foto, wie scharf die Karte ist. Sind zwei der letzten drei
Fotos unscharf, zeigt die Scan-Seite oben über dem Kamerabild einen Hinweis. Tippe dann zum Scharfstellen auf das
Kamerabild und prüfe Abstand und Licht; der Scan läuft dabei weiter. Karten aus einem unscharfen Foto tragen in der
Prüfansicht die Marke „Foto unscharf“, und das Statistikfenster der PC-Erkennung zählt unscharfe Fotos je Durchgang.
Die Warnung kommt mit dem Namen der Karte, also nur, solange die Erkennung am PC läuft.

## Sortierregeln

Unter **„Sortierregeln“** (Regal, Kisten-Boden oder Scan-Eingang) legst du fest, in welche Kiste eine Karte
gehört, zum Beispiel „Preis (Ø 7 Tage) ab 5 € → Spezial“ oder „Farbe genau Rot → Rot“.

- Die Regeln werden **von oben nach unten** geprüft, die erste passende bestimmt die Kiste. Alle Bedingungen einer
  Regel müssen zutreffen. Passt keine, bleibt die Karte im Scan-Eingang.
- Bedingungen: Farbe, Farbidentität, Manawert, Typ, Typzeile, Seltenheit, Set, Art des Sets (z. B. Secret Lair),
  Special Print (Borderless, Showcase, Extended Art, Retro-Rahmen, Full Art, Foil-Sonderarten), Promo, Foil,
  Sprache, Name und Preis. Jede Bedingung lässt sich verneinen.
- **Fächer** einer Kiste (Knopf „Fächer“ in der Kiste), zum Beispiel „Länder“, „6+“ und „1–5“: Die Kistenansicht
  gruppiert danach („Gruppieren: Fach“), der Scan-Eingang zeigt das Fach zu jeder Karte.
- Beim Bulk-Scan räumt das Add-on jede **sicher** erkannte Karte sofort in ihre Kiste („Automatisch einsortieren“
  am Scan-Bildschirm, je Durchgang abschaltbar). Unsichere Karten warten, bis du sie in der Prüfansicht bestätigst.
  Fehlt ein Wert, den eine Regel braucht (meist der Preis einer neuen Karte), wartet die Karte, bis er da ist; sie
  landet also nie geraten in einer Kiste. Gibt es endgültig keinen Preis (kein Produkt bei Cardmarket oder kein
  Eintrag in der Preisdatei des Tages), zählt die Karte als 0 €. Jedes Einräumen lässt sich zurücknehmen.
- Für die Special-Print-Merkmale braucht das Add-on den Katalog Version 3. Die Erkennung am PC schickt ihn beim
  nächsten Start selbst (oder „Katalog senden“ im Symbol neben der Uhr).

## Decks

- Im Regal unter „Decks“ → „Neues Deck“. Archidekt: den Link des Decks einfügen (das Deck muss öffentlich oder
  ungelistet sein; das Add-on fragt Archidekt einmal ab). Moxfield und andere: „Export → Text“ kopieren und einfügen.
- Die Deckansicht zeigt je Karte, ob sie da ist und wo sie liegt; fehlende Karten lassen sich als Text für die
  Cardmarket-Wunschliste kopieren. Basic Lands auslassen und Proxys markieren geht jederzeit.
- Braucht den Kartenkatalog im Add-on (schickt die Erkennung am PC).
- Deck bauen: „Deck bauen“ zeigt, welche Karte wo liegt; abhaken und am Ende „Fertig“. Die Karten liegen danach im
  Deck (eigener Ort). „Zerlegen“ legt sie an den alten Platz zurück. Für ein gekauftes fertiges Deck gibt es
  „Deck zur Sammlung hinzufügen“.
- Preise je Deck: Wert der Liste, Kosten der Fehlt-Liste und Wert im Deck (Cardmarket Ø 7 Tage, bei Karten ohne
  angegebenen Druck der günstigste Druck).

## Secret Lair

Der Knopf **„Secret Lair“** oben rechts unter **„Sets“** zeigt kommende Drops und alle seit 2019, nach Jahr gegliedert.
Filter oben: Suche nach Namen, Jahr, kommend oder bereits im Verkauf, Wunsch, Schnäppchen, „Besitze ich“. Der
Umschalter **Nicht-Foil/Foil** wählt die Ausführung aller Zahlen (das Gerät merkt sich die Wahl). Die Werte sind Summen
aus Cardmarket (Ø 7 Tage, sonst Low) und keine Kaufempfehlung.

- **Günstigste SL-Reprints:** je Karte das günstigste andere Secret Lair in der gewählten Ausführung, zusammengezählt.
  War eine Karte noch in keinem anderen Secret Lair, zählt stattdessen ihr günstigster normaler Druck; die Seite des
  Drops zeigt bei jeder Karte, welcher von beiden es ist. Daraus rechnet die App auch den Faktor gegen deine Kosten.
  **Günstigste Drucke** nimmt je Karte den billigsten Druck aus irgendeinem Set.
- **Drucke einzeln bei Cardmarket:** die Secret-Lair-Drucke des Drops zusammen (Ø 7 Tage, sonst Low, ohne
  Bonuskarten), sobald sie bei Cardmarket einen Preis haben; „5 von 6 Karten“, wenn noch nicht alle einen haben.
- **Fertige Decks** (Commander-Decks, Dandân-Deck): Es zählt die ganze Deckliste laut MTGJSON, jede Karte in ihrer
  Ausführung im Deck; der Umschalter wirkt dort nur auf die Reprints und die Kosten. Die übrigen Karten (meist
  The List) stehen als Tabelle auf der Seite des Decks.
- **Sonderausgaben und ★:** Gibt es einen Drop zusätzlich mit besonderem Foil als eigene Drucke (Raised Foil,
  Confetti Foil …), steht diese Ausgabe auf der Seite des Drops mit eigener Summe und zählt nicht zu den Werten oben.
  Drucke mit ★ hinter der Nummer sind die Foil-Fassung eines nur Nicht-Foil gedruckten Drops; der Umschalter Foil
  zeigt sie. Seriennummerierte Drucke zählen nie als Reprint.
- **Schnäppchen −NN %:** Der ganze Drop kostet bei Cardmarket ab höchstens 80 % seiner Drucke einzeln (gleiche
  Ausführung). Die Schwelle stellst du oben ein. Hat nicht jede Karte einen Preis, gibt es nie ein Schnäppchen.
- **Eigene Secret Lairs:** Auf der Seite eines Drops trägst du unter „Meine Käufe“ jeden Kauf ein (Nicht-Foil oder
  Foil, Anzahl, Preis je Stück, Kaufdatum, wenn bekannt), mit Ändern, Löschen und Rückgängig. Der heutige Wert ist der
  ganze Drop bei Cardmarket in der gekauften Ausführung (Trend, sonst ab), sonst die Summe der Drucke einzeln; die
  Grundlage steht dabei. Oben in der Ansicht steht die Summe aller eigenen Drops mit Gewinn oder Verlust, dazu eine
  Kachel im Dashboard. Ein Kauf ohne Preis hat keinen Wert und zählt beim Gewinn nicht mit.
- **Drop bei Cardmarket:** der ganze Drop als Produkt bei Cardmarket (ab und Trend, auch Foil), auf der Seite des
  Drops beide Fassungen (mit und ohne „Set“) mit Link.
- **Basic Lands** zählen zuerst gegen andere Secret Lairs, damit kein normales Basic für ein paar Cent im Vergleich
  steht. Nur ein Basic, das in keinem anderen Secret Lair war, fällt auf seinen günstigsten normalen Druck zurück.
- **Bilder:** Ein Drop zeigt je Karte die Secret-Lair-Fassung und beide Vergleichsdrucke. Sie kommen direkt von Scryfall, ein
  Tipp vergrößert sie.
- **Kosten:** Oben stellst du ein, was ein Drop dich mit Versand kostet, für Nicht-Foil und Foil getrennt; je Drop lässt
  sich das ändern. Wizards nennt nur Dollarpreise.

Das Add-on gleicht einmal täglich ab und braucht dafür den Kartenkatalog. **Kurz vor dem Verkauf ist die Liste oft
unvollständig:** Scryfall kennt dann nur einen Teil der Karten und keinen Namen des Drops. Die App gruppiert die Karten
dann nach Tag und Nummer, nebeneinanderliegende Drops können dabei verschmelzen. Mit **„Drop einfügen“** gibst du Name,
Verkaufstag und die Karten aus der Ankündigung von Wizards ein, je Zeile eine, gern mit „2x“ oder einem Zusatz wie
`Eerie Interlude as "Beam Us Up"`. Sobald Scryfall die Drucke kennt, verbindet die App sie.

Die Preise der Drops der letzten 12 Monate und deiner eigenen Drops speichert das Add-on täglich, auch wenn du die
Karten nicht besitzt. Nach einigen Tagen zeigt ein Drop darum seinen Verlauf seit dem Verkauf.

## Proxys drucken

Der Knopf **„Proxys“** im Regal macht aus einer Deckliste ein druckfertiges PDF (A4, Kartengröße standard,
3-Punkt-Passermarken), am iPhone und im Browser. Dahinter steckt
[Silhouette Card Maker](https://github.com/Alan-Cha/silhouette-card-maker) von Alan Cha (MIT-Lizenz). Proxys sind nur
für Casual und Playtesting gedacht und bleiben als Proxy erkennbar.

1. Deckliste einfügen (Export von Archidekt, Moxfield, MTG Arena, MTGO oder einfach Namen), **„Prüfen“**. Die App
   erkennt das Format und zeigt, welche Zeilen sie nicht lesen konnte und welche Karten oder Drucke der Katalog nicht
   kennt. Oder **„Aus Deck übernehmen“**: ein Deck der App wählen, vorgewählt sind die fehlenden und die als Proxy
   markierten Karten (per Haken auch vorhandene Karten und Basic Lands). Dasselbe startet der Knopf **„Proxys drucken“**
   in der Deckansicht. Gedruckt wird der Druck aus der Deckliste.
2. Rückseite wählen (ein neutrales Beispiel ist dabei, eigene lädst du als PNG oder JPEG bis 40 MB hoch; größer als
   745 × 1040 Pixel muss sie nicht sein). Bilder über 12 MB verkleinert der Browser vorher auf 1488 Pixel Breite,
   weil Home Assistant über Ingress nur Anfragen bis 16 MB weiterreicht.
   Doppelseitige Karten bekommen ihre zweite Seite auf die Rückseite.
3. **„PDF erzeugen“**. Die Bilder kommen von Scryfall. Karten, die sich nicht laden lassen, zeigt die App vorher; erst
   du entscheidest, ob das PDF ohne sie entsteht.
4. Drucken: **Tatsächliche Größe / 100 %**, beidseitig an der **langen Kante**. Schneiden in Silhouette Studio mit der
   Vorlage `a4-standard`, Maschine **„Cameo 5“**. Die Vorlage bekommst du über **„Schneidevorlage herunterladen“** unter
   „PDF erzeugen“. Sie passt immer zum aktiven Stand von Silhouette Card Maker; nach einem neuen Stand lädst du sie am
   besten neu herunter.

- **Archidekt-Link:** Link einfügen (`https://archidekt.com/decks/…`) und „Laden“. Übernommen werden Hauptdeck und
  Commander mit dem Druck aus Archidekt; Sideboard, Maybeboard und Kategorien „nicht im Deck“ fallen weg, Basic Lands
  nur mit dem Haken. Das Deck muss öffentlich oder ungelistet sein. Moxfield-Links gehen nicht (keine offene
  Schnittstelle); dort die Liste exportieren und einfügen.
- **Artwork selbst wählen:** Nach dem Prüfen auf einen Kartennamen tippen. Die Auswahl zeigt jedes Artwork einmal, mit
  „Alle Drucke“ jede Ausgabe einzeln, dazu deine eigenen Bilder für diese Karte. Hat eine Zeile mehrere Exemplare, gilt
  ein Klick für alle; mit Plus und Minus verteilst du sie auf mehrere Bilder. „Zurücksetzen“ nimmt die Wahl zurück. Sie
  gilt nur für die offene Liste und geht vor „Druck bevorzugen“ und „Sets ignorieren“. Beim Öffnen fragt das Add-on
  Scryfall nach den Bildern dieser Karte.
- **Token mit gleichem Namen:** Unter „Snake“ gibt es mehrere Token, die sich in Farbe, Stärke, Widerstand und
  Fähigkeiten unterscheiden. Solche Zeilen stehen nach dem Prüfen unter „Zu prüfen“. Nach dem Tippen auf den Namen
  wählst du zuerst den Token und dann sein Artwork; mehrere Exemplare lassen sich auf verschiedene Token verteilen. Ohne
  Wahl entscheidet Scryfall, welcher Token gedruckt wird. Steht in der Liste ein Druck, gilt dieser. Gibt es auch eine
  echte Karte mit dem Namen, ist die Karte gemeint; für den Token brauchst du dann Set und Nummer in der Liste.
- **Druck bevorzugen:** „Wie in der Liste“, „Günstigster Druck“ (Cardmarket Ø 7 Tage aus dem täglichen Price Guide,
  ohne diesen Wert Low; nur englische Papierdrucke, deren Scryfall-Bild ein guter Scan ist) oder „Erster Druck“
  (ältester normaler Druck ohne Promos). Gilt für Zeilen ohne Set und Nummer, mit „Sets ignorieren“ für alle. Der
  günstigste Druck braucht den Katalog und einen ersten Preisabruf; nach dem PDF steht je Zeile, was gewählt wurde.
- **Kalibrierung (Vorder- und Rückseite):** Liegen die Rückseiten im Druck verschoben, hilft die Tafel
  „Kalibrierung“. Den Kalibrierbogen von Silhouette Card Maker herunterladen und wie die Proxys drucken (100 %,
  beidseitig an der langen Kante, gleicher Karton). Gegen Licht halten und das Quadrat suchen, bei dem Vorder- und
  Rückseite übereinander liegen; die rote Beschriftung nennt das Feld, z. B. (2, -1). Feld eintragen, „Feld übernehmen“,
  neuen Bogen drucken: Jetzt muss (0, 0) passen. Der Bogen kommt immer mit dem gespeicherten Versatz, darum klappt das
  auch bei großen Abweichungen in mehreren Runden. Unter „Werte direkt eingeben“ lassen sich x, y (Pixel bei 300 ppi,
  1 Pixel ≈ 0,085 mm) und ein Winkel setzen. Der Versatz steckt in jedem neuen PDF; im Auftrag lässt er sich mit dem
  Haken „Druckversatz einrechnen“ abschalten. Die Kalibrierung des Plotters selbst bleibt in Silhouette Studio.
- **Neue Stände:** Beim Start und danach alle 24 Stunden schaut das Add-on nach einem neuen Release des Originals. Es lädt
  nur die nötigen Dateien (etwa 2 MB), richtet sie in einem eigenen Ordner ein (etwa 150 MB Pakete, das dauert einige
  Minuten), macht einen Testlauf ohne Internet und schaltet erst dann um. Der vorherige Stand bleibt; stürzt ein
  Auftrag mit dem neuen Stand ab, nimmt das Add-on einmal den vorherigen. Unten im Bereich stehen der aktive Stand und
  die Knöpfe „Jetzt nach neuem Stand suchen“ und „Vorherigen Stand verwenden“.
- **Erster Start:** Nach dem Update auf 0.26.0 richtet das Add-on den ersten Stand ein. Bis dahin meldet der Bereich
  „wird gerade eingerichtet“.
- **Speicher:** Bei 100 Karten braucht der Auftrag kurzzeitig rund 1 GB Arbeitsspeicher. Das PDF ist dann etwa 130 MB
  groß (300 ppi, wie beim Original). Ein PDF fasst höchstens 200 Karten; größere Listen bitte aufteilen.
- **Sicherheit:** Der Code des Originals läuft als eigener Prozess ohne die Zugangsdaten des Add-ons (kein Token von
  Home Assistant), aber im selben Container. Neue Stände kommen nur aus Releases des Original-Repositorys.
- **Ablage:** Bilder-Cache (höchstens 2 GB, Bilder nach 30 Tagen neu) und die letzten 50 PDFs liegen auf dem
  Netzlaufwerk unter `proxy/`. Ohne Netzlaufwerk ist das Erzeugen gesperrt.

## Werte in Home Assistant (MQTT)

- Mit laufendem **Mosquitto-Broker** und eingerichteter MQTT-Integration erscheinen die Sensoren von selbst unter
  dem Gerät **„MTG“**, z. B. `sensor.mtg_gesamtwert`, `sensor.mtg_karten_zur_prufung` oder
  `binary_sensor.mtg_pc_verbunden`. Je Binder und Kiste gibt es einen Wert- und einen Kartensensor.
- `sensor.mtg_secret_lair_kommend` zählt die kommenden Drops, `sensor.mtg_secret_lair_neuester_drop` nennt den zuletzt
  gefundenen. Sein Wert wechselt bei jedem neuen Drop und eignet sich als Auslöser einer Benachrichtigung.
- Den Zugang zum Broker holt das Add-on selbst beim Supervisor. Es liest die Datenbank nur und öffnet keinen Port.
- Status, Warteschlange und Prüfung kommen jede Minute. Werte und die Top-5-Listen kommen stündlich und sofort
  nach einem neuen Preistag.
- Ist das Add-on aus, zeigen die Sensoren „nicht verfügbar“.
- Abschalten: Konfiguration → „Werte an Home Assistant (MQTT)“.
- Liste der Sensoren und Beispiele für Dashboard-Karte und Benachrichtigungen: `HOME-ASSISTANT.md` im Ordner
  `mtg_binder` des Add-on-Repositorys.

## Wo liegt was?

| Was | Wo |
|---|---|
| Datenbank | im Add-on (`/data/binder.sqlite`), in den Backups von Home Assistant |
| Kartenkatalog, Schlüssel (nur als Hash) | im Add-on (`/data/katalog.sqlite`, `/data/pc_schluessel`) |
| Sicherungen | im Add-on (`/data/sicherung`), die jüngsten 10 bleiben; vor jedem Update automatisch |
| Tägliche Sicherungen | im Add-on (`/data/sicherung/taeglich`, die jüngsten 7) und auf dem Netzlaufwerk (`sicherung/`, die jüngsten 30) |
| Stand vor einem Zurückspielen | im Add-on (`/data/sicherung/vor-zurueckspielen`, die jüngsten 5) |
| Fotos und Vorschaubilder | auf dem Netzlaufwerk unter dem Speicherort (`fotos/`, `bilder/`), **nicht** in den Backups |
| Scan-Fotos | auf dem Netzlaufwerk unter `fotos/scan/`, Vorschauen unter `bilder/scan/` |
| Archiv aus „Datenbank löschen“ | auf dem Netzlaufwerk unter `archiv/<Zeit>/` |
| Proxy-Druck: Stände von Silhouette Card Maker | im Add-on (`/data/proxy/staende`), **nicht** in den Backups (lädt sich neu) |
| Proxy-Druck: eigene Rückseiten | im Add-on (`/data/proxy/rueckseiten`), in den Backups |
| Proxy-Druck: Bilder-Cache und PDFs | auf dem Netzlaufwerk unter `proxy/bilder/` (höchstens 2 GB) und `proxy/pdf/` (die letzten 50) |

Ist das Netzlaufwerk nicht erreichbar oder antwortet es länger als fünf Sekunden nicht, kannst du weiter blättern,
suchen und prüfen. Die Kartenbilder kommen dann von Scryfall, deine eigenen Fotos fehlen so lange. Hochladen und
Scannen sind gesperrt, oben steht ein Hinweis.

## Verwaltung

Der Knopf **„Verwaltung“** im Regal zeigt, wann zuletzt gesichert wurde, und meldet Fehler dabei.

**ManaBox-Import:** In ManaBox die Sammlung (oder eine Liste) als CSV exportieren, unter „Verwaltung“ → „Export wählen“
einlesen und je Eintrag das Ziel wählen:

- **Neue Kiste** oder **Vorhandene Kiste:** Die Karten kommen in diese Kiste.
- **Nach Sortierregeln:** Die Regeln verteilen die Karten. Was keine Regel trifft, bleibt im Scan-Eingang. Fehlt ein
  Wert, meist der Preis, wartet die Karte, bis er da ist.
- **Überspringen:** Für Listen und Decks vorgewählt, weil sie die Karten der Binder doppelt enthalten.

Der Probelauf zeigt das Ergebnis, ohne etwas zu schreiben. Ein späterer Export aktualisiert vorhandene Karten in ihrer
Kiste. Karten, die im Export fehlen, bleiben liegen und werden nur gemeldet; was du in der App geändert oder gelöscht
hast, bleibt so. „Rückgängig“ im Bericht nimmt den ganzen Import zurück, solange die Karten unverändert sind. Mit
gescannten Karten wird nichts zusammengezählt, mögliche Doppel stehen im Bericht. Für den Import braucht das Add-on den
Kartenkatalog.

**Sicherung zurückspielen:** Im Regal auf „Verwaltung“ → „Sicherung zurückspielen …“. Die Liste zeigt alle
Sicherungen mit Datum und Herkunft. Nach der Wahl zeigt die App, was in der Sicherung steckt und was heute da ist;
zum Bestätigen das Wort ZURÜCK eintippen. Der jetzige Stand wird vorher gesichert und steht danach in der Liste als
„vor einem Zurückspielen“ (die jüngsten 5 bleiben). Der Preisverlauf bleibt. Fotos und Vorschaubilder liegen nicht
in der Sicherung.

Von Hand geht es weiterhin: eine Datei aus `sicherung/` (oder `archiv/<Zeit>/binder.sqlite`) als
`einspielen/binder.sqlite` in den Speicherort kopieren und das Add-on neu starten, siehe „Testkopie einspielen“.

**Datenbank löschen** ist für den Neubeginn gedacht und nicht rückgängig zu machen:

- Gelöscht werden Binder, Kisten, Fächer, Sortierregeln, Decks, Karten, Preise, die Historie und alle Vorschaubilder.
- Die Original-Fotos kommen wahlweise nach `archiv/<Zeit>/fotos/` oder werden endgültig gelöscht.
- Die Datenbank wird vorher immer nach `archiv/<Zeit>/binder.sqlite` gesichert. Dieser Ordner wird nie automatisch
  gelöscht.
- Kartenkatalog, Schlüssel des PCs und die Einstellungen des Add-ons bleiben.
- Gesperrt, solange die Erkennung am PC gerade rechnet oder das Netzlaufwerk nicht erreichbar ist.

## Testkopie einspielen

Eine Datenbank vom PC legst du als `einspielen/binder.sqlite` in den Speicherort und startest das Add-on neu.
Die vorhandene Datenbank wird vorher gesichert, die eingespielte Datei danach umbenannt
(`binder-eingespielt-<Datum>.sqlite`). Die Bilder dazu kopierst du nach `bilder/`, die Fotos nach `fotos/`.

## Update

Home Assistant zeigt „Update verfügbar“, sobald im Repository eine neue Version liegt (sofort über „Nach Updates
suchen“ im Store-Menü), mit den Änderungen aus `CHANGELOG.md`. Beim ersten Start einer neuen Version wird die Datenbank gesichert. Eine schon geöffnete Seite läuft
mit dem alten Stand weiter; die App bietet dann oben „Neu laden“ an.

**Automatische Updates:** Auf der Seite des Add-ons den Schalter „Automatisch aktualisieren“ einschalten. Home
Assistant spielt neue Versionen dann selbst ein, die Datenbank wird beim ersten Start gesichert. Ein laufender
Proxy-Auftrag oder Bulk-Scan bricht beim Update ab und muss neu gestartet werden.

**Watchdog:** Den Schalter „Watchdog“ einschalten. Home Assistant fragt dann regelmäßig `/api/gesund` ab und startet
das Add-on neu, wenn der Server nicht mehr antwortet. Fehlt nur das Netzlaufwerk, gibt es keinen Neustart.
