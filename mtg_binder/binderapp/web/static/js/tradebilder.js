// Verkaufsbilder aus dem Trade-Binder (28.12.2026): JPEG-Bilder mit je bis zu neun Karten und Preisen für WhatsApp und
// Co. Gezeichnet wird im Browser (Canvas), der Server liefert nur Karten und Preise (web/trade.py, /api/trade/bilder).
//
//   bilderOeffnen(wahl)   Dialog mit Preisen je Karte, danach die fertigen Bilder zum Teilen und Speichern
//
// Preise: eigene Angebotspreise aus dem CSV-Export von TCG PowerTools, sonst die gewählte Cardmarket-Preisart. Jeder
// Preis lässt sich vor dem Erstellen ändern. Ein eingegebener Preis bleibt an der Karte gespeichert (`verkaufspreis`)
// und gilt beim nächsten Mal vor allen anderen; ein geleertes Feld oder „Vorschlag nehmen“ entfernt ihn.

import { PREISARTEN, bildUrl, esc, euro, kaufpreisLesen, scryfallBild, senden, vorliebe } from './gemeinsam.js';
import { dialog } from './dialog.js';
import { flaggeBild, flaggeHtml } from './flaggen.js';

const BREITE = 1080;
const RAND = 36;
const LUECKE = 24;
const JE_BILD = 9;
const SCHRIFT = 'Inter, sans-serif';
const FARBE = { grund: '#111113', flaeche: '#1f1f23', text: '#f4f1ec', text2: '#a8a39b', messing: '#e2c48f' };
const EIGENE = 'eigene';

const zahl = (n) => Number(n).toLocaleString('de-DE');
const tagText = (iso) => new Date(iso.length === 10 ? `${iso}T12:00:00` : iso)
  .toLocaleDateString('de-DE', { day: '2-digit', month: '2-digit', year: 'numeric' });

function knopf(text, klasse, wenn) {
  const b = document.createElement('button');
  b.type = 'button';
  b.className = `knopf${klasse ? ` ${klasse}` : ''}`;
  b.textContent = text;
  b.addEventListener('click', wenn);
  return b;
}

/** Vorgeschlagener Preis und woher er kommt. `eigene`: zuerst das eigene Angebot, sonst die Preisart `art`. */
function vorschlagVon(p, eigene, art) {
  const markt = p.preise[art] ?? null;
  const marktText = markt == null ? 'kein Cardmarket-Preis' : `Cardmarket ${PREISARTEN[art].name}`;
  if (!eigene) return { preis: markt, text: marktText };
  if (p.angebot?.preis != null) return { preis: p.angebot.preis, text: 'dein Preis', zustand: p.angebot.zustand };
  if (p.angebot) {
    return { preis: markt, warnung: true,
      text: `mehrere eigene Preise (${euro(p.angebot.von)} bis ${euro(p.angebot.bis)}), hier ${marktText}` };
  }
  return { preis: markt, warnung: true, text: `kein eigenes Angebot gefunden, hier ${marktText}` };
}

export async function bilderOeffnen(wahl) {
  let daten = await senden('/api/trade/bilder', { daten: wahl });
  const adressen = [];
  const inhalt = document.createElement('div');
  inhalt.className = 'trade';
  const d = dialog({ titel: 'Bilder teilen', klasse: 'trade-dialog', voll: true, inhalt });
  let offen = true;
  d.fertig.then(() => { offen = false; adressen.forEach((a) => URL.revokeObjectURL(a)); });

  let quelle = daten.angebote_vom ? EIGENE : daten.preisart;
  let meldung = '';
  let werte = [];   // Text der Preisfelder, je Posten
  let mitPreis = true;

  let kette = Promise.resolve();   // Speichern der Preise, eins nach dem anderen
  const beruehrt = new Set();      // Posten mit Eingaben, die noch nicht gespeichert sind

  /** Gespeicherter Preis der Karte, sonst der Vorschlag der gewählten Quelle. */
  const herkunft = (p) => {
    const v = vorschlagVon(p, quelle === EIGENE, quelle === EIGENE ? daten.preisart : quelle);
    if (p.verkaufspreis == null) return v;
    return { preis: p.verkaufspreis, zustand: v.zustand, gespeichert: true,
      text: `gespeicherter Preis, Vorschlag ${v.preis == null ? 'keiner' : euro(v.preis)}` };
  };
  const alsText = (v) => (v == null ? '' : v.toFixed(2).replace('.', ','));
  const vorbelegen = () => {
    werte = daten.posten.map((p) => herkunft(p).preis).map(alsText);
  };

  /** Eingegebenen Preis an der Karte speichern; leer entfernt ihn, Unlesbares bleibt nur im Feld. */
  function sichern(i) {
    if (!beruehrt.delete(i)) return;
    const p = daten.posten[i];
    const preis = kaufpreisLesen(werte[i]);
    if (Number.isNaN(preis)) return;
    kette = kette.then(async () => {
      if ((p.verkaufspreis ?? null) === preis) return;
      try {
        p.verkaufspreis = (await senden('/api/trade/preis', { methode: 'PUT', daten: { karte_id: p.karte_id, preis } })).verkaufspreis;
        if (offen) herkunftZeigen(i);
      } catch (f) {
        beruehrt.add(i);
        if (offen) fehlerZeigen(`Preis von „${p.name}“ nicht gespeichert: ${f.message}`);
      }
    });
  }
  d.fertig.then(() => [...beruehrt].forEach(sichern));   // Dialog geschlossen, während ein Feld noch offen war

  function herkunftHtml(p, i) {
    const h = herkunft(p);
    return `<span class="${h.warnung ? 'tb-warnung' : ''}">${esc(h.text)}</span>${h.gespeichert
      ? ` <button type="button" class="tb-vorschlag" data-i="${i}" aria-label="Vorschlag nehmen für ${esc(p.name)}">Vorschlag nehmen</button>` : ''}`;
  }

  function herkunftZeigen(i) {
    const e = inhalt.querySelector(`.tb-herkunft[data-i="${i}"]`);
    if (e) e.innerHTML = herkunftHtml(daten.posten[i], i);
  }

  function auswahlZeigen() {
    const arten = Object.entries(PREISARTEN).filter(([a]) => daten.posten.some((p) => a in p.preise) || a === daten.preisart);
    inhalt.innerHTML = `<div class="trade-kopf">
        <label class="trade-feld"><span>Überschrift</span>
          <input class="feld tb-titel" type="text" maxlength="40" value="${esc(vorliebe('tradebilder.titel') ?? 'Zu verkaufen')}"></label>
        <label class="trade-feld"><span>Dein Cardmarket-Name (freiwillig)</span>
          <input class="feld tb-name" type="text" maxlength="40" autocomplete="off" autocapitalize="none" spellcheck="false" value="${esc(vorliebe('tradebilder.name') ?? '')}"></label>
        <label class="trade-feld"><span>Preise</span><select class="feld tb-quelle">
          ${daten.angebote_vom ? `<option value="${EIGENE}">Meine Preise (TCG PowerTools)</option>` : ''}
          ${arten.map(([a, t]) => `<option value="${a}">Cardmarket ${esc(t.name)}</option>`).join('')}</select></label>
      </div>
      <label class="tb-haken"><input type="checkbox" class="tb-preise"${mitPreis ? ' checked' : ''}> Preise in die Bilder schreiben</label>
      <div class="tb-angebote"><p class="dialog-text">${daten.angebote_vom
    ? `Deine Preise aus TCG PowerTools sind vom ${esc(tagText(daten.angebote_vom))}. Nach Preisänderungen lädst du den Export neu.`
    : 'Für deine eigenen Cardmarket-Preise exportierst du in TCG PowerTools deinen Bestand (Stock) über „Export“ als CSV und lädst die Datei hier.'}</p></div>
      <p class="dialog-text tb-meldung" role="status">${esc(meldung)}</p>
      <ul class="trade-liste" role="list">${daten.posten.map((p, i) => {
    const h = herkunft(p);
    return `<li class="trade-zeile tb-zeile"><span class="trade-karte"><span class="trade-name">${p.anzahl > 1 ? `${zahl(p.anzahl)}× ` : ''}${esc(p.name)}${p.foil ? '<span class="trade-foil">Foil</span>' : ''}</span>
        <span class="trade-druck">${flaggeHtml(p.sprache)}${esc(druckText(p, h.zustand))}</span>
        <span class="trade-druck tb-herkunft" data-i="${i}">${herkunftHtml(p, i)}</span></span>
      <label class="trade-feld"><span>€ je Karte</span><input class="feld tb-preis" data-i="${i}" type="text" inputmode="decimal"
        autocomplete="off" maxlength="12" placeholder="auf Anfrage" value="${esc(werte[i])}"></label></li>`;
  }).join('')}</ul>
      <p class="dialog-text trade-fehler" role="alert" hidden></p>`;
    const eins = (k) => inhalt.querySelector(k);
    eins('.tb-quelle').value = quelle;
    eins('.tb-quelle').addEventListener('change', (e) => { quelle = e.target.value; beruehrt.clear(); vorbelegen(); auswahlZeigen(); });
    eins('.tb-preise').addEventListener('change', (e) => { mitPreis = e.target.checked; });
    eins('.tb-titel').addEventListener('change', (e) => vorliebe('tradebilder.titel', e.target.value.trim()));
    eins('.tb-name').addEventListener('change', (e) => vorliebe('tradebilder.name', e.target.value.trim()));
    eins('.trade-liste').addEventListener('input', (e) => {
      if (!e.target.matches('.tb-preis')) return;
      werte[Number(e.target.dataset.i)] = e.target.value;
      beruehrt.add(Number(e.target.dataset.i));
      e.target.removeAttribute('aria-invalid');
      eins('.trade-fehler').hidden = true;
    });
    eins('.trade-liste').addEventListener('change', (e) => {
      if (e.target.matches('.tb-preis')) sichern(Number(e.target.dataset.i));
    });
    eins('.trade-liste').addEventListener('click', async (e) => {
      const b = e.target.closest('.tb-vorschlag');
      if (!b) return;
      const i = Number(b.dataset.i);
      werte[i] = '';
      beruehrt.add(i);
      sichern(i);
      await kette;
      const p = daten.posten[i];
      if (!offen || p.verkaufspreis != null) return;
      werte[i] = alsText(herkunft(p).preis);
      const feld = inhalt.querySelector(`.tb-preis[data-i="${i}"]`);
      if (!feld) return;
      feld.value = werte[i];
      feld.removeAttribute('aria-invalid');
      feld.focus();
    });
    eins('.tb-angebote').append(knopf(daten.angebote_vom ? 'Neue Liste laden …' : 'Liste laden …', '', dateiWaehlen));
    d.fuss.replaceChildren(knopf('Abbrechen', '', () => d.schliessen(undefined)), knopf('Bilder erstellen', 'knopf-haupt', erstellen));
  }

  function fehlerZeigen(text) {
    const f = inhalt.querySelector('.trade-fehler');
    f.textContent = text;
    f.hidden = false;
    f.scrollIntoView({ block: 'nearest' });
  }

  function dateiWaehlen() {
    const eingabe = Object.assign(document.createElement('input'), { type: 'file', accept: '.csv,text/csv', hidden: true });
    eingabe.addEventListener('change', async () => {
      const datei = eingabe.files?.[0];
      eingabe.remove();
      if (!datei) return;
      try {
        const a = await senden('/api/trade/angebote', { datei });
        await kette;
        daten = await senden('/api/trade/bilder', { daten: wahl });
        if (!offen) return;
        const treffer = daten.posten.filter((p) => p.angebot?.preis != null).length;
        meldung = `${zahl(a.angebote)} Angebote gelesen, eigener Preis für ${zahl(treffer)} von ${zahl(daten.posten.length)} Posten gefunden.`
          + (a.uebersprungen ? ` ${zahl(a.uebersprungen)} Zeilen ohne lesbaren Preis oder mit unbekannten Angaben übersprungen.` : '');
        quelle = EIGENE;
        beruehrt.clear();
        vorbelegen();
        auswahlZeigen();
      } catch (f) {
        if (offen) fehlerZeigen(f.message);
      }
    });
    inhalt.append(eingabe);
    eingabe.click();
  }

  async function erstellen(ereignis) {
    const preise = werte.map(kaufpreisLesen);
    const falsch = mitPreis ? preise.findIndex(Number.isNaN) : -1;
    if (falsch >= 0) {
      const feld = inhalt.querySelector(`.tb-preis[data-i="${falsch}"]`);
      feld.setAttribute('aria-invalid', 'true');
      fehlerZeigen('Bitte einen Betrag wie 2,50 eingeben oder das Feld leeren.');
      feld.focus();
      return;
    }
    const kopf = { titel: inhalt.querySelector('.tb-titel').value.trim(), name: inhalt.querySelector('.tb-name').value.trim() };
    const start = ereignis.currentTarget;
    start.disabled = true;
    start.textContent = 'Wird erstellt …';
    const posten = daten.posten.map((p, i) => ({ ...p, preis: preise[i], zustand: herkunft(p).zustand }));
    // Stand der Preise, nicht der Tag des Bilds: Der Export aus TCG PowerTools kann älter sein
    const stand = tagText((mitPreis && (quelle === EIGENE ? daten.angebote_vom : daten.preise_vom)) || new Date().toISOString());
    if (mitPreis) posten.sort((a, b) => (b.preis ?? -1) - (a.preis ?? -1));
    try {
      const ergebnis = await zeichnen(posten, { ...kopf, mitPreis, stand }, () => offen);
      if (offen) bilderZeigen(ergebnis);
    } catch (f) {
      if (!offen) return;
      start.disabled = false;
      start.textContent = 'Bilder erstellen';
      fehlerZeigen(f.message);
    }
  }

  function bilderZeigen({ dateien, ohneBild }) {
    inhalt.innerHTML = `<p class="dialog-text">${dateien.length === 1 ? 'Dein Bild ist' : `Deine ${zahl(dateien.length)} Bilder sind`} fertig.
        Klappt Teilen oder Speichern nicht, halte ein Bild lange gedrückt.${ohneBild
    ? ` ${ohneBild === 1 ? 'Bei einer Karte' : `Bei ${zahl(ohneBild)} Karten`} ließ sich kein Kartenbild laden, dort steht nur der Name.` : ''}</p>
      <p class="dialog-text trade-fehler" role="alert" hidden></p><ul class="tb-bilder" role="list"></ul>`;
    const liste = inhalt.querySelector('.tb-bilder');
    dateien.forEach((datei, i) => {
      const adresse = URL.createObjectURL(datei);
      adressen.push(adresse);
      const li = document.createElement('li');
      const bild = Object.assign(new Image(), { src: adresse, alt: `Verkaufsbild ${i + 1} von ${dateien.length}` });
      const a = Object.assign(document.createElement('a'), { className: 'knopf', href: adresse, download: datei.name, textContent: 'Speichern' });
      li.append(bild, a);
      liste.append(li);
    });
    const knoepfe = [knopf('Zurück', '', auswahlZeigen)];
    if (navigator.canShare?.({ files: dateien })) {
      knoepfe.push(knopf('Teilen …', 'knopf-haupt', async () => {
        try {
          await navigator.share({ files: dateien });
        } catch (f) {
          if (f.name !== 'AbortError') {
            fehlerZeigen('Teilen ist hier nicht möglich. Speichere die Bilder oder halte ein Bild lange gedrückt.');
          }
        }
      }));
    } else knoepfe.push(knopf('Fertig', 'knopf-haupt', () => d.schliessen(undefined)));
    d.fuss.replaceChildren(...knoepfe);
    inhalt.scrollTop = 0;
  }

  vorbelegen();
  auswahlZeigen();
  return d.fertig;
}

function druckText(p, zustand) {
  return [p.set_code?.toUpperCase(), p.nummer && `#${p.nummer}`, zustand].filter(Boolean).join(' · ');
}

// ---------- Zeichnen ----------

function bildLaden(adresse, fremd) {
  return new Promise((fertig) => {
    const b = new Image();
    if (fremd) b.crossOrigin = 'anonymous';   // sonst sperrt der Browser den Export der Leinwand
    b.onload = () => fertig(b);
    b.onerror = () => fertig(null);
    b.src = adresse;
  });
}

/** Vorschaubild des Servers, sonst Scryfall (eigene Adresse, damit kein Bild ohne CORS aus dem Zwischenspeicher kommt). */
async function kartenbild(p) {
  const schluessel = p.bild ?? p.scryfall_id;
  if (!schluessel) return null;
  const eigenes = await bildLaden(bildUrl('scryfall', schluessel, 400), false);
  if (eigenes) return eigenes;
  const fern = scryfallBild(schluessel);
  return fern ? bildLaden(`${fern}?teilen`, true) : null;
}

/** Text auf eine Breite kürzen. */
function kuerzen(c, text, breite) {
  if (c.measureText(text).width <= breite) return text;
  let t = text;
  while (t && c.measureText(`${t}…`).width > breite) t = t.slice(0, -1);
  return `${t.trimEnd()}…`;
}

function schreiben(c, text, x, y, { groesse, staerke = 500, farbe = FARBE.text, breite = Infinity, rechts = false }) {
  c.font = `${staerke} ${groesse}px ${SCHRIFT}`;
  c.fillStyle = farbe;
  c.textAlign = rechts ? 'right' : 'left';
  c.fillText(kuerzen(c, text, breite), x, y);
}

/** Flagge der Kartensprache, `unten` ist ihre Unterkante; heller Rand, damit sich auch dunkle Flaggen abheben. */
function flaggeZeichnen(c, bild, x, unten, breite) {
  const hoehe = breite * 2 / 3;
  const rand = Math.max(2, breite * 0.05);
  c.fillStyle = FARBE.text;
  c.fillRect(x - rand, unten - hoehe - rand, breite + 2 * rand, hoehe + 2 * rand);
  c.drawImage(bild, x, unten - hoehe, breite, hoehe);
}

async function zeichnen(posten, { titel, name, mitPreis, stand }, weiter) {
  await Promise.all([500, 600, 700].map((s) => document.fonts.load(`${s} 30px Inter`))).catch(() => null);
  const seiten = Math.ceil(posten.length / JE_BILD);
  const dateien = [];
  let ohneBild = 0;
  for (let s = 0; s < seiten && weiter(); s += 1) {
    const teil = posten.slice(s * JE_BILD, (s + 1) * JE_BILD);
    const [bilder, flaggen] = await Promise.all([Promise.all(teil.map(kartenbild)), Promise.all(teil.map((p) => flaggeBild(p.sprache)))]);
    ohneBild += bilder.filter((b) => !b).length;
    // Alle Bilder einer Reihe gleich aufgeteilt; nur ein einzelnes kleines Bild bekommt größere Karten
    const spalten = seiten > 1 || teil.length > 4 ? 3 : Math.min(teil.length, 2);
    const kb = Math.min((BREITE - 2 * RAND - (spalten - 1) * LUECKE) / spalten, 640);
    const kh = kb * 88 / 63;
    const links = (BREITE - spalten * kb - (spalten - 1) * LUECKE) / 2;
    const textHoehe = mitPreis ? 128 : 78;
    const oben = titel || seiten > 1 ? 118 : RAND;
    const reihen = Math.ceil(teil.length / spalten);
    const leinwand = document.createElement('canvas');
    leinwand.width = BREITE;
    leinwand.height = Math.round(oben + reihen * (kh + textHoehe + LUECKE) + 60);
    const c = leinwand.getContext('2d');
    c.fillStyle = FARBE.grund;
    c.fillRect(0, 0, leinwand.width, leinwand.height);
    if (titel) schreiben(c, titel, RAND, 80, { groesse: 52, staerke: 700, breite: BREITE - 2 * RAND - 120 });
    if (seiten > 1) schreiben(c, `${s + 1}/${seiten}`, BREITE - RAND, 78, { groesse: 32, farbe: FARBE.text2, rechts: true });
    teil.forEach((p, i) => {
      const x = links + (i % spalten) * (kb + LUECKE);
      const y = oben + Math.floor(i / spalten) * (kh + textHoehe + LUECKE);
      c.save();
      c.beginPath();
      c.roundRect(x, y, kb, kh, kb * 0.045);
      c.clip();
      c.fillStyle = FARBE.flaeche;
      c.fillRect(x, y, kb, kh);
      if (bilder[i]) c.drawImage(bilder[i], x, y, kb, kh);
      else schreiben(c, p.name, x + 20, y + kh / 2, { groesse: 26, staerke: 600, breite: kb - 40 });
      c.restore();
      schreiben(c, `${p.anzahl > 1 ? `${p.anzahl}× ` : ''}${p.name}`, x, y + kh + 34, { groesse: 25, staerke: 600, breite: kb });
      if (flaggen[i]) flaggeZeichnen(c, flaggen[i], x + kb * 0.045, y + kh - kb * 0.035, kb * 0.13);
      const angaben = [p.foil && 'Foil', !flaggen[i] && p.sprache?.toUpperCase(), druckText(p, p.zustand)].filter(Boolean).join(' · ');
      schreiben(c, angaben, x, y + kh + 62, { groesse: 20, farbe: FARBE.text2, breite: kb });
      if (mitPreis) {
        const preis = p.preis == null ? 'auf Anfrage' : `${euro(p.preis)}${p.anzahl > 1 ? ' je Karte' : ''}`;
        schreiben(c, preis, x, y + kh + 108, { groesse: p.anzahl > 1 || p.preis == null ? 34 : 40, staerke: 700, farbe: FARBE.messing, breite: kb });
      }
    });
    const unten = leinwand.height - 30;
    if (name) schreiben(c, `Cardmarket: ${name}`, RAND, unten, { groesse: 26, staerke: 600, breite: BREITE - 2 * RAND - 260 });
    schreiben(c, `Stand ${stand}`, BREITE - RAND, unten, { groesse: 22, farbe: FARBE.text2, rechts: true });
    const blob = await new Promise((fertig) => { leinwand.toBlob(fertig, 'image/jpeg', 0.9); });
    if (!blob) throw new Error('Das Bild ließ sich nicht erstellen. Bitte noch einmal mit weniger Karten versuchen.');
    dateien.push(new File([blob], `trade-binder-${s + 1}.jpg`, { type: 'image/jpeg' }));
  }
  return { dateien, ohneBild };
}
