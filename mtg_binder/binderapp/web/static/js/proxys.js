// Nur Proxys (13.12.2026, Wunsch des Nutzers): Karten mit Proxy-Haken in Decks, von denen kein echtes Exemplar in
// der Sammlung liegt. Nur lesend; der Dialog wird aus der Gesamtsammlung geöffnet (kiste.js).
//
//   oeffnen()  → Promise (erfüllt beim Schließen)
//
// Zählweise (decks/proxys.py): eine Zeile je Karte über alle Decks; „besessen“ ist jede sicher erkannte oder geprüfte
// Karte desselben Namens an irgendeinem Ort, egal welcher Druck. Text zum Kopieren („2 Name“) und CSV. Stile aus
// css/ueberzaehlig.css (gleicher Aufbau wie „Überzählige“).

import { adresse, esc, euro, holen, vorliebe } from './gemeinsam.js';
import { dialog } from './dialog.js';

const zahl = (n) => Number(n ?? 0).toLocaleString('de-DE');
const mal = (n, eins, viele) => `${zahl(n)} ${Number(n) === 1 ? eins : viele}`;
const SORTIERUNGEN = { wert: 'Wert', preis: 'Einzelpreis', name: 'Name' };

function el(tag, klasse = '', html = '') {
  const e = document.createElement(tag);
  if (klasse) e.className = klasse;
  if (html) e.innerHTML = html;
  return e;
}

export function oeffnen() {
  const gemerkt = vorliebe('proxys.sortierung');
  const z = { sortierung: SORTIERUNGEN[gemerkt] ? gemerkt : 'wert', d: null, nr: 0 };
  const wurzel = el('div', 'ueber', `
    <div class="ueber-wahl">
      <label class="ueber-limit"><span>Sortieren nach</span>
        <select class="feld ueber-sortierung">${Object.entries(SORTIERUNGEN)
          .map(([w, t]) => `<option value="${w}">${esc(t)}</option>`).join('')}</select></label>
    </div>
    <p class="ueber-erkl">Karten, die in einem Deck als Proxy markiert sind und von denen du kein echtes Exemplar hast,
      egal in welchem Druck. Gezählt werden alle Binder, Kisten und Decks.</p>
    <p class="meldung ueber-meldung" role="alert"></p>
    <div class="ueber-summe" aria-live="polite"></div>
    <div class="ueber-knoepfe">
      <button type="button" class="knopf ueber-kopieren">Liste kopieren</button>
      <a class="knopf ueber-csv" download="nur-proxys.csv">Als CSV</a>
      <span class="ueber-status" aria-live="polite"></span>
    </div>
    <ul class="ueber-liste"></ul>`);
  const d = dialog({ titel: 'Nur Proxys', klasse: 'ueber-dialog proxys-dialog', voll: true, inhalt: wurzel });
  const sortierung = wurzel.querySelector('.ueber-sortierung');
  const meldung = wurzel.querySelector('.ueber-meldung');
  const summe = wurzel.querySelector('.ueber-summe');
  const liste = wurzel.querySelector('.ueber-liste');
  const status = wurzel.querySelector('.ueber-status');
  const csv = wurzel.querySelector('.ueber-csv');
  const kopieren = wurzel.querySelector('.ueber-kopieren');
  sortierung.value = z.sortierung;
  const zu = el('button', 'knopf', 'Schließen');
  zu.type = 'button';
  zu.addEventListener('click', () => d.schliessen(undefined));
  d.fuss.append(zu);
  // Ein Deck-Link führt aus dem Dialog heraus: erst schließen, dann folgt der Browser dem Link.
  liste.addEventListener('click', (ev) => {
    if (ev.target.closest('a.proxys-deck')) d.schliessen(undefined);
  });

  async function laden() {
    const nr = ++z.nr;
    meldung.textContent = '';
    status.textContent = '';
    csv.href = adresse(`/api/sammlung/proxys?sortierung=${z.sortierung}&format=csv`);
    summe.textContent = 'Lädt …';
    let daten;
    try {
      daten = await holen(`/api/sammlung/proxys?sortierung=${z.sortierung}`);
    } catch (f) {
      if (nr === z.nr) { summe.textContent = ''; meldung.textContent = 'Die Liste ließ sich nicht laden.'; }
      return;
    }
    if (nr !== z.nr) return;
    z.d = daten;
    const ohne = daten.ohne_preis ? ` · ${zahl(daten.ohne_preis)} ohne Preis` : '';
    const uns = daten.unsicher ? ` · ${zahl(daten.unsicher)} davon mit unsicherer Karte in der Sammlung` : '';
    summe.innerHTML = daten.kartenzahl
      ? `<strong>${mal(daten.kartenzahl, 'Karte', 'Karten')}</strong> (${mal(daten.anzahl, 'Exemplar', 'Exemplare')} in Decks) · `
        + `<strong>${esc(euro(daten.wert))}</strong> <span class="ueber-art">(${esc(daten.preisart_name)}`
        + `${daten.tag ? `, Stand ${esc(daten.tag)}` : ''})</span>${esc(ohne)}${esc(uns)}`
      : 'Keine: Von jeder Karte mit Proxy-Haken hast du ein echtes Exemplar.';
    kopieren.disabled = !daten.kartenzahl;
    csv.toggleAttribute('aria-disabled', !daten.kartenzahl);
    liste.replaceChildren(...daten.karten.map((e) => {
      const li = el('li', 'ueber-zeile');
      const decks = e.decks.map((x) => `<a class="proxys-deck" href="#/deck/${Number(x.id)}">${esc(x.name)}</a>`
        + ` (${zahl(x.anzahl)}${x.druck ? ` · ${esc(x.druck)}` : ''}${x.foil ? ' · Foil' : ''})`).join(', ');
      const hinweis = e.unsicher
        ? ' <span class="proxys-hinweis" title="In der Sammlung liegt eine ungeprüfte unsichere Karte dieses Namens">'
          + 'unsicher in der Sammlung</span>'
        : '';
      li.innerHTML = `<span class="ueber-anzahl">${zahl(e.anzahl)}×</span>`
        + `<span class="ueber-karte"><span class="ueber-name">${esc(e.name)}${hinweis}</span>`
        + `<span class="ueber-druck">${decks}</span></span>`
        + `<span class="ueber-wert">${esc(euro(e.wert))}<small>${e.preis == null ? 'ohne Preis' : `je ${esc(euro(e.preis))}`}</small></span>`;
      return li;
    }));
  }

  sortierung.addEventListener('change', () => {
    z.sortierung = SORTIERUNGEN[sortierung.value] ? sortierung.value : 'wert';
    vorliebe('proxys.sortierung', z.sortierung);
    laden();
  });
  kopieren.addEventListener('click', async () => {
    if (!z.d?.text) return;
    try {
      await navigator.clipboard.writeText(z.d.text);
      status.textContent = 'Kopiert.';
    } catch {
      status.textContent = 'Kopieren ging nicht; bitte die CSV nehmen.';
    }
  });
  laden();
  return d.fertig;
}
