// Trade-Binder (27.12.2026): Karten, die zum Verkauf oder Tausch stehen. Er ist eine Kiste mit fester Aufgabe; Ansicht
// und Auswahl kommen aus kiste.js, hier liegen die Aufrufe und Dialoge (Schnittstelle: web/trade.py).
//
//   hineinlegen(wahl, anzahl)   legt Karten hinein (`anzahl` teilt einen Stapel) → Antwort mit `schritt`
//   mengeFragen(name, max)      fragt bei einem Stapel, wie viele Karten gemeint sind → Zahl oder undefined
//   verkaufen(wahl)             Dialog „Verkauft“ mit Anzahl und Preis je Posten → Antwort oder undefined
//   zuruecklegen(wahl)          an den alten Platz; fragt nach einer Kiste, wenn es keinen gibt → Antwort oder undefined
//   verkaeufeOeffnen()          Verkaufsliste mit Rückgängig → true, wenn etwas zurückgenommen wurde
//
// `wahl` ist { karten: [IDs] } oder { auswahl: { kiste, abfrage } } wie bei /api/karten/verschieben.
// Nach einer Änderung aus der Kartenansicht meldet `melden()` den Ansichten darunter das Ereignis 'trade:geaendert'.

import { esc, euro, kaufpreisLesen, senden } from './gemeinsam.js';
import { flaggeHtml } from './flaggen.js';
import { bestaetigen, dialog } from './dialog.js';

const zahl = (n) => Number(n ?? 0).toLocaleString('de-DE');
export const kartenText = (n) => `${zahl(n)} ${n === 1 ? 'Karte' : 'Karten'}`;

export const melden = () => window.dispatchEvent(new CustomEvent('trade:geaendert'));

function knopf(text, klasse, wenn) {
  const b = document.createElement('button');
  b.type = 'button';
  b.className = `knopf${klasse ? ` ${klasse}` : ''}`;
  b.textContent = text;
  b.addEventListener('click', wenn);
  return b;
}

function druckText(p) {
  return [p.set_code?.toUpperCase(), p.nummer].filter(Boolean).join(' · ');
}

const foilMarke = (p) => (p.foil ? '<span class="trade-foil">Foil</span>' : '');

export function hineinlegen(wahl, anzahl = null) {
  return senden('/api/trade/karten', { daten: { ...wahl, ...(anzahl == null ? {} : { anzahl }) } });
}

export function mengeFragen(name, max) {
  const inhalt = document.createElement('div');
  inhalt.innerHTML = `<p class="dialog-text">Wie viele der ${zahl(max)} Exemplare von „${esc(name)}“ sollen in den Trade-Binder?</p>
    <label class="feld-etikett etikett" for="trade-menge">Anzahl</label>
    <input id="trade-menge" class="feld" type="number" min="1" max="${max}" step="1" inputmode="numeric" value="1">
    <p class="dialog-text trade-fehler" role="alert" hidden></p>`;
  const d = dialog({ titel: 'In den Trade-Binder', klasse: 'dialog-klein', inhalt });
  const feld = inhalt.querySelector('input');
  const fehler = inhalt.querySelector('.trade-fehler');
  const los = () => {
    const n = Number(feld.value);
    if (Number.isInteger(n) && n >= 1 && n <= max) { d.schliessen(n); return; }
    fehler.textContent = `Bitte eine Zahl von 1 bis ${zahl(max)} eingeben.`;
    fehler.hidden = false;
    feld.focus();
  };
  feld.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); los(); } });
  d.fuss.append(knopf('Abbrechen', '', () => d.schliessen(undefined)), knopf('Alle', '', () => d.schliessen(max)),
    knopf('Hineinlegen', 'knopf-haupt', los));
  feld.focus();
  feld.select();
  return d.fertig;
}

export async function verkaufen(wahl) {
  const { posten } = await senden('/api/trade/vorschlag', { daten: wahl });
  const inhalt = document.createElement('div');
  inhalt.className = 'trade';
  inhalt.innerHTML = `<p class="dialog-text">Diese Karten werden aus deiner Sammlung gelöscht und stehen danach in der
      Verkaufsliste. Vorgeschlagen ist dein zuletzt eingegebener Preis,
      sonst der heutige Cardmarket-Preis. Ohne Preis gilt eine Karte als getauscht.</p>
    <ul class="trade-liste" role="list">${posten.map((p, i) => `<li class="trade-zeile" data-i="${i}">
      <span class="trade-karte"><span class="trade-name">${esc(p.name)}${foilMarke(p)}</span>
        <span class="trade-druck">${flaggeHtml(p.sprache)}${esc(druckText(p))}</span></span>
      <label class="trade-feld"><span>Anzahl${p.anzahl > 1 ? ` (von ${zahl(p.anzahl)})` : ''}</span>
        <input class="feld trade-anzahl" type="number" min="1" max="${p.anzahl}" step="1" inputmode="numeric" value="${p.anzahl}"${p.anzahl === 1 ? ' readonly' : ''}></label>
      <label class="trade-feld"><span>€ je Karte</span>
        <input class="feld trade-preis" type="text" inputmode="decimal" autocomplete="off" maxlength="12" placeholder="ohne"
          value="${p.preis == null ? '' : esc(Number(p.preis).toFixed(2).replace('.', ','))}"></label></li>`).join('')}</ul>
    <p class="trade-summe" role="status" aria-live="polite"></p>
    <p class="dialog-text trade-fehler" role="alert" hidden></p>`;
  const d = dialog({ titel: 'Verkauft', klasse: 'trade-dialog', voll: posten.length > 1, inhalt });
  const summe = inhalt.querySelector('.trade-summe');
  const fehler = inhalt.querySelector('.trade-fehler');
  const zeilen = [...inhalt.querySelectorAll('.trade-zeile')];

  /** Eingaben aller Zeilen; `falsch` ist das erste ungültige Feld. */
  function lesen() {
    let falsch = null;
    const daten = zeilen.map((z, i) => {
      const mengeFeld = z.querySelector('.trade-anzahl');
      const preisFeld = z.querySelector('.trade-preis');
      const anzahl = Number(mengeFeld.value);
      const preis = kaufpreisLesen(preisFeld.value);
      const mengeOk = Number.isInteger(anzahl) && anzahl >= 1 && anzahl <= posten[i].anzahl;
      mengeFeld.setAttribute('aria-invalid', String(!mengeOk));
      preisFeld.setAttribute('aria-invalid', String(Number.isNaN(preis)));
      if (!falsch && !mengeOk) falsch = mengeFeld;
      if (!falsch && Number.isNaN(preis)) falsch = preisFeld;
      return { karte_id: posten[i].karte_id, anzahl, preis };
    });
    return { daten, falsch };
  }

  function rechnen() {
    const { daten, falsch } = lesen();
    summe.textContent = falsch ? '' : `${kartenText(daten.reduce((s, p) => s + p.anzahl, 0))}, zusammen `
      + euro(daten.reduce((s, p) => s + p.anzahl * (p.preis ?? 0), 0));
  }

  const los = knopf('Verkauft, aus Sammlung löschen', 'knopf-gefahr', async () => {
    const { daten, falsch } = lesen();
    if (falsch) {
      fehler.textContent = falsch.classList.contains('trade-preis')
        ? 'Bitte einen Betrag wie 2,50 eingeben oder das Feld leeren.' : 'Bitte eine gültige Anzahl eingeben.';
      fehler.hidden = false;
      falsch.focus();
      return;
    }
    los.disabled = true;
    try {
      d.schliessen(await senden('/api/trade/verkauft', { daten: { posten: daten } }));
    } catch (f) {
      fehler.textContent = f.message;
      fehler.hidden = false;
      los.disabled = false;
    }
  });
  inhalt.addEventListener('input', () => { fehler.hidden = true; rechnen(); });
  const abbrechen = knopf('Abbrechen', '', () => d.schliessen(undefined));
  d.fuss.append(abbrechen, los);
  rechnen();
  abbrechen.focus();
  return d.fertig;
}

/** Kiste für Karten, deren alter Platz belegt ist oder fehlt. */
async function kisteWaehlen(posten) {
  const kisten = ((await senden('/api/kisten', { methode: 'GET' })).kisten ?? []).filter((k) => !k.trade);
  const inhalt = document.createElement('div');
  inhalt.innerHTML = `<p class="dialog-text">${posten === 1 ? 'Eine Karte kann' : `${zahl(posten)} Posten können`} nicht an den alten
      Platz zurück, und keine Sortierregel passt. ${kisten.length ? 'In welche Kiste sollen sie?' : 'Lege zuerst im Regal eine Kiste an.'}</p>
    <ul class="kiste-ziele" role="list">${kisten.map((k) => `<li><button type="button" class="knopf kiste-ziel" data-id="${k.id}">
      <span class="kz-name">${esc(k.name)}</span><span class="kz-zahl etikett">${esc(kartenText(k.karten))}</span></button></li>`).join('')}</ul>`;
  const d = dialog({ titel: 'Zurücklegen', klasse: 'dialog-klein kiste-dialog', inhalt });
  inhalt.addEventListener('click', (e) => {
    const b = e.target.closest('.kiste-ziel');
    if (b) d.schliessen(Number(b.dataset.id));
  });
  d.fuss.append(knopf('Abbrechen', '', () => d.schliessen(undefined)));
  return d.fertig;
}

export async function zuruecklegen(wahl) {
  const a = await senden('/api/trade/zurueck', { daten: wahl });
  if (!a.ohne_ziel) return a;
  const kiste = await kisteWaehlen(a.ohne_ziel);
  return kiste === undefined ? undefined : senden('/api/trade/zurueck', { daten: { ...wahl, ersatz_kiste: kiste } });
}

/** „2 Karten zurückgelegt: Binder Gelb 1, Kiste Bulk 1.“ */
export const zurueckText = (a) => `${kartenText(a.karten)} zurückgelegt: ${a.orte.map((o) => `${o.ort} ${zahl(o.karten)}`).join(', ')}.`;

export const verkauftText = (a) => `${kartenText(a.karten)} verkauft${a.erloes ? ` für ${euro(a.erloes)}` : ''} und aus der Sammlung gelöscht.`;

const tagText = (t) => t.split('-').reverse().join('.');

export function verkaeufeOeffnen() {
  let geaendert = false;
  const inhalt = document.createElement('div');
  inhalt.className = 'trade';
  inhalt.innerHTML = `<p class="trade-summe" role="status">Lädt …</p><p class="dialog-text trade-fehler" role="alert" hidden></p>
    <ul class="trade-liste" role="list"></ul>`;
  const d = dialog({ titel: 'Verkäufe', klasse: 'trade-dialog', voll: true, inhalt });
  const summe = inhalt.querySelector('.trade-summe');
  const fehler = inhalt.querySelector('.trade-fehler');
  const liste = inhalt.querySelector('.trade-liste');
  let daten = null;

  const fehlerZeigen = (f) => { fehler.textContent = f.message; fehler.hidden = false; };

  async function laden() {
    daten = await senden('/api/trade/verkaeufe', { methode: 'GET' });
    const s = daten.summen;
    summe.textContent = s.karten
      ? [`${kartenText(s.karten)} verkauft`, `Erlös ${euro(s.erloes)}`, s.ohne_preis ? `${zahl(s.ohne_preis)} ohne Preis` : '',
        s.gewinn != null ? `gegen Kaufpreis ${s.gewinn > 0 ? '+' : ''}${euro(s.gewinn)}` : '',
        daten.gekuerzt ? 'die Liste zeigt nur die neuesten' : ''].filter(Boolean).join(' · ')
      : 'Noch nichts verkauft.';
    liste.innerHTML = daten.verkaeufe.map((v, i) => `<li class="trade-zeile trade-zeile--verkauf">
      <span class="trade-karte"><span class="trade-name">${v.anzahl > 1 ? `${zahl(v.anzahl)}× ` : ''}${esc(v.name)}${foilMarke(v)}</span>
        <span class="trade-druck">${flaggeHtml(v.sprache)}${esc([tagText(v.datum), druckText(v)].filter(Boolean).join(' · '))}</span></span>
      <span class="trade-betrag">${v.preis == null ? 'ohne Preis' : esc(euro(v.preis * v.anzahl))}${v.preis != null && v.anzahl > 1
        ? `<small>${esc(euro(v.preis))} je Karte</small>` : ''}</span>
      <button type="button" class="knopf trade-rueck" data-i="${i}" aria-label="Verkauf von ${esc(v.name)} zurücknehmen">Rückgängig</button></li>`).join('');
  }

  liste.addEventListener('click', async (e) => {
    const b = e.target.closest('.trade-rueck');
    if (!b) return;
    const v = daten.verkaeufe[Number(b.dataset.i)];
    fehler.hidden = true;
    const ja = await bestaetigen({
      titel: 'Verkauf zurücknehmen?',
      text: v.schritt_posten > 1
        ? `Dieser Verkauf umfasst ${zahl(v.schritt_posten)} Einträge. Alle kommen zurück in den Trade-Binder.`
        : `„${v.name}“ kommt zurück in den Trade-Binder.`,
      ja: 'Zurücknehmen',
    });
    if (!ja) return;
    b.disabled = true;
    try {
      await senden(`/api/schritt/${encodeURIComponent(v.schritt)}/rueckgaengig`);
      geaendert = true;
      await laden();
    } catch (f) {
      b.disabled = false;
      fehlerZeigen(f);
    }
  });
  d.fuss.append(knopf('Schließen', '', () => d.schliessen(undefined)));
  laden().catch((f) => { summe.textContent = ''; fehlerZeigen(f); });
  return d.fertig.then(() => geaendert);
}
