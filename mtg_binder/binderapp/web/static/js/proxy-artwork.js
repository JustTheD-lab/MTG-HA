// Proxys: Artwork je Zeile der Vorschau wählen (Wunsch des Nutzers, 02.01.2027). Ein Klick auf den Kartennamen öffnet
// die Auswahl: jedes Artwork einmal, auf Wunsch alle Drucke, dazu eigene Bilder mit diesem Kartennamen. Mehrere
// Exemplare lassen sich auf mehrere Bilder verteilen; was übrig bleibt, wird wie ohne Wahl gedruckt. Die Wahl gilt nur
// für die offene Liste (z.artworks), nichts wird gespeichert.
//
// Heißen mehrere Token gleich (zeile.token > 1, z. B. „Snake“), zeigt derselbe Dialog zuerst die Token mit Farbe, Werten
// und Text und nach dem Antippen deren Artworks; Exemplare lassen sich auch auf mehrere Token verteilen.
//
// Daten: GET /api/proxy/token?name=, GET /api/proxy/artworks?oracle_id=. Der Auftrag bekommt `artworks` ({Zeile: {name, bilder}}).

import { holen, esc } from './gemeinsam.js';
import { dialog } from './dialog.js';
import { druckKachel, druckBild } from './pruefen.js';
import { eigenesBild, passende, wahlFuer } from './proxy-eigene.js';

const STUECK = 48;   // so viele Kacheln auf einmal
const zahl = (n) => Number(n ?? 0).toLocaleString('de-DE');

// ---------------------------------------------------------------- Zustand je Zeile

/** Zeilen einer frischen Vorschau kennzeichnen: `pos` (für den Auftrag) und `merkmal` (übersteht erneutes Prüfen). */
export function zeilenKennzeichnen(zeilen) {
  const gesehen = {};
  zeilen.forEach((r, pos) => {
    const k = `${r.schluessel}|${r.set ?? ''}|${r.nummer ?? ''}`;
    gesehen[k] = (gesehen[k] ?? 0) + 1;
    r.pos = pos;
    r.merkmal = `${k}|${gesehen[k]}`;
  });
}

/** Gewählte Bilder einer Zeile [{id, eigen, anzahl, text, druck}], angepasst an Anzahl und Bibliothek. */
export function artworksFuer(z, zeile) {
  const w = z.artworks[zeile.merkmal];
  if (!w || !zeile.oracle_id) return [];
  let bilder = w.bilder.filter((b) => !b.eigen || passende(z, zeile).some((e) => e.id === b.id));
  if (bilder.length === 1 && bilder[0].anzahl === w.anzahl) {
    bilder = [{ ...bilder[0], anzahl: zeile.anzahl }];   // galt für alle Exemplare und gilt es weiter
  }
  let rest = zeile.anzahl;
  return bilder.map((b) => {
    const anzahl = Math.min(rest, b.anzahl);
    rest -= anzahl;
    return { ...b, anzahl };
  }).filter((b) => b.anzahl > 0);
}

// ---------------------------------------------------------------- Token mit gleichem Namen

const FARBNAME = { W: 'Weiß', U: 'Blau', B: 'Schwarz', R: 'Rot', G: 'Grün' };
const farben = (t) => [...t.farben].map((f) => FARBNAME[f] ?? f).join('-') || 'Farblos';
const werte = (s) => (s?.staerke != null && s?.widerstand != null ? `${s.staerke}/${s.widerstand}` : '');

/** „1/1 Schwarz“, bei doppelseitigen Token mit Namen davor. */
function tokenKopf(t, zeile) {
  const kopf = [werte(t.seiten[0]), farben(t)].filter(Boolean).join(' ');
  return t.name.toLowerCase() === zeile.name.toLowerCase() ? kopf : `${t.name}, ${kopf}`;
}

/** Kurzform für die Liste: Kopf und Fähigkeiten ohne Erinnerungstext. */
function tokenKurz(t, zeile) {
  const text = (t.seiten[0]?.text ?? '').replace(/\s*\([^()]*\)/g, '').replace(/\s+/g, ' ').trim();
  return tokenKopf(t, zeile) + (text ? `, ${text.length > 40 ? `${text.slice(0, 38).trim()} …` : text}` : '');
}

/** Exemplare einer Zeile, für die noch kein Token feststeht (0: Name eindeutig, Druck in der Liste oder gewählt). */
export function tokenOffen(z, zeile) {
  if (!(zeile.token > 1) || zeile.scryfall_id || wahlFuer(z, zeile)) return 0;
  return zeile.anzahl - summe(artworksFuer(z, zeile));
}

const summe = (bilder) => bilder.reduce((s, b) => s + b.anzahl, 0);

/** Haben alle Exemplare der Zeile ein gewähltes Bild? Dann zählen Katalog und eigenes Bild nicht mehr. */
export const ganzGewaehlt = (z, zeile) => summe(artworksFuer(z, zeile)) === zeile.anzahl;

/** Anfrage-Teil für POST /api/proxy/auftrag. */
export function artworkDaten(z) {
  const artworks = {};
  for (const r of z.vorschau?.zeilen ?? []) {
    const bilder = artworksFuer(z, r);
    if (bilder.length) {
      artworks[r.pos] = { name: r.name,
        bilder: bilder.map((b) => ({ [b.eigen ? 'eigen' : 'scryfall_id']: b.id, anzahl: b.anzahl })) };
    }
  }
  return { artworks };
}

// ---------------------------------------------------------------- Vorschau

/** Kartenname einer Zeile: als Knopf, wenn es Artworks zu wählen gibt. */
export function nameHtml(zeile) {
  if (!zeile.oracle_id) return esc(zeile.name);
  return `<button type="button" class="proxy-artwork-name" data-artwork="${zeile.pos}" aria-haspopup="dialog"`
    + ` title="${zeile.token > 1 ? 'Token' : 'Artwork'} wählen">${esc(zeile.name)}`
    + `<span class="nur-vorleser">, ${zeile.token > 1 ? 'Token' : 'Artwork'} wählen</span></button>`;
}

const bildHtml = (b) => {
  const quelle = b.eigen ? eigenesBild(b.eigen) : druckBild(b.druck);
  return `<img src="${esc(quelle ?? '')}" alt="" loading="lazy" decoding="async"${b.eigen ? '' : ` data-scryfall="${esc(b.id)}"`}>`;
};

/** Gewählte Bilder einer Zeile mit „Zurücksetzen“, '' ohne Wahl. */
export function artworksHtml(z, zeile) {
  const bilder = artworksFuer(z, zeile);
  if (!bilder.length) return '';
  const rest = zeile.anzahl - summe(bilder);
  return '<div class="proxy-artworks">'
    + bilder.map((b) => `<span class="proxy-artwork">${bildHtml(b)}<span>${zeile.anzahl > 1 ? `${zahl(b.anzahl)}× ` : ''}`
      + `${esc(b.text)}</span></span>`).join('')
    + (rest ? `<span class="proxy-artwork-rest">${zahl(rest)}× ${wahlFuer(z, zeile) ? 'eigenes Bild' : tokenOffen(z, zeile) ? 'noch kein Token gewählt' : 'Standardbild'}</span>` : '')
    + `<button type="button" class="knopf proxy-weg" data-artwork-weg="${zeile.pos}"`
    + ` aria-label="Artwork für ${esc(zeile.name)} zurücksetzen">Zurücksetzen</button></div>`;
}

// ---------------------------------------------------------------- Auswahl

const druckText = (d) => `${String(d.set_code).toUpperCase()} ${d.nummer}`;

/** Auswahl als Dialog. Ergebnis: gewählte Bilder ([] = Standardbild) oder null bei Abbruch. */
function waehlen(zeile, bisher, eigene) {
  const { anzahl } = zeile;
  const mehrdeutig = zeile.token > 1;
  const ohneWahl = mehrdeutig && !zeile.scryfall_id ? 'noch kein Token' : 'Standardbild';
  const inhalt = document.createElement('div');
  inhalt.className = 'proxy-artwork-dialog';
  inhalt.innerHTML = (anzahl > 1 ? `<p class="proxy-hinweis" data-verteilen>Ein Klick auf ein Bild gilt für alle ${zahl(anzahl)} Exemplare.`
      + ' Mit Plus und Minus verteilst du sie auf mehrere Bilder.</p>' : '')
    + '<div class="proxy-token-kopf" hidden><button type="button" class="knopf" data-zurueck>‹ Alle Token</button><p></p></div>'
    + '<div class="kiste-segmente" role="group" aria-label="Was die Auswahl zeigt" hidden>'
    + '<button type="button" class="knopf kiste-segment" data-ansicht="artworks"></button>'
    + '<button type="button" class="knopf kiste-segment" data-ansicht="drucke"></button></div>'
    + '<p class="proxy-hinweis" role="status" data-status>Artworks werden geladen …</p>'
    + '<div class="pruef-drucke" role="group" aria-label="Artworks"></div>'
    + '<button type="button" class="knopf pruef-mehr-drucke" hidden></button>';
  const d = dialog({ titel: `${mehrdeutig ? 'Token' : 'Artwork'} für „${zeile.name}“`, klasse: 'pruef-dialog', voll: true, inhalt });
  const segmente = inhalt.querySelector('.kiste-segmente');
  const tokenKopfzeile = inhalt.querySelector('.proxy-token-kopf');
  const status = inhalt.querySelector('[data-status]');
  const raster = inhalt.querySelector('.pruef-drucke');
  const mehr = inhalt.querySelector('.pruef-mehr-drucke');
  const knopf = (text, klasse = '') => {
    const k = document.createElement('button');
    k.type = 'button';
    k.className = `knopf ${klasse}`;
    k.textContent = text;
    return k;
  };
  const text = document.createElement('p');
  text.className = 'pruef-wahl-text';
  text.setAttribute('aria-live', 'polite');
  const abbrechen = knopf('Abbrechen');
  const standard = knopf(ohneWahl === 'Standardbild' ? ohneWahl : 'Keine Wahl');
  const fertig = knopf('Übernehmen', 'knopf-haupt');
  d.fuss.append(text, abbrechen, standard, fertig);

  const gewaehlt = new Map(bisher.map((b) => [b.id, b]));   // Reihenfolge der Wahl bleibt
  const eigeneBilder = eigene.map((e) => ({ id: e.id, eigen: e, text: `Eigenes Bild: ${e.name}` }));
  let drucke = [];
  let token = [];        // alle Token mit diesem Namen
  let offen = null;      // Token, dessen Artworks zu sehen sind; null bei mehrdeutigem Namen: die Token selbst
  let ladung = 0;
  let ansicht = 'artworks';
  let sichtbar = STUECK;

  const verteilt = () => summe([...gewaehlt.values()]);

  function aktualisieren() {
    for (const k of raster.children) {
      if (k.dataset.token) {
        const n = summe([...gewaehlt.values()].filter((b) => b.token === k.dataset.token));
        k.querySelector('.pruef-kachel').setAttribute('aria-pressed', String(n > 0));
        k.querySelector('.proxy-token-gewaehlt').textContent = n ? (anzahl > 1 ? `${n}× gewählt` : 'gewählt') : '';
        continue;
      }
      const n = gewaehlt.get(k.dataset.id)?.anzahl ?? 0;
      k.querySelector('.pruef-kachel').setAttribute('aria-pressed', String(n > 0));
      const feld = k.querySelector('.proxy-artwork-zahl');
      if (feld) {
        feld.textContent = `${n}×`;
        k.querySelector('[data-schritt="-1"]').disabled = n === 0;
        k.querySelector('[data-schritt="1"]').disabled = n === anzahl;
      }
    }
    const rest = anzahl - verteilt();
    const teile = [...gewaehlt.values()].map((b) => (anzahl > 1 ? `${b.anzahl}× ${b.text}` : b.text));
    if (rest && teile.length) teile.push(`${rest}× ${ohneWahl}`);
    text.textContent = teile.length ? `Ausgewählt: ${teile.join(', ')}`
      : ohneWahl === 'Standardbild' ? 'Ausgewählt: Standardbild, wie ohne Auswahl' : 'Noch kein Token gewählt';
    standard.disabled = gewaehlt.size === 0;
  }

  function liste() {
    if (mehrdeutig && !offen) return [...eigeneBilder, ...token.map((t) => ({ id: t.oracle_id, auswahl: t }))];
    const bilder = drucke.filter((p) => ansicht === 'drucke' || p.erstes).map((p) => ({ id: p.scryfall_id, druck: p,
      ...(offen ? { token: offen.oracle_id, text: `${tokenKurz(offen, zeile)} · ${druckText(p)}` } : { text: druckText(p) }) }));
    return offen ? bilder : [...eigeneBilder, ...bilder];   // bei Token stehen eigene Bilder neben den Token
  }

  function tokenKachel(t) {
    const huelle = document.createElement('div');
    huelle.className = 'proxy-artwork-kachel proxy-token-kachel';
    huelle.dataset.token = t.oracle_id;
    const k = druckKachel(t.druck);
    const seiten = t.seiten.length ? t.seiten : [{ typzeile: t.typ }];
    k.querySelector('.pruef-kachel-text').innerHTML = `<strong>${esc(tokenKopf(t, zeile))}</strong>`
      + seiten.map((s, i) => `<span>${seiten.length > 1 ? `${i ? 'Rückseite' : 'Vorderseite'}: ${esc([s.name, werte(s)].filter(Boolean).join(' '))}, ` : ''}`
        + `${esc(s.typzeile ?? '')}</span>${s.text ? `<span class="proxy-token-text">${esc(s.text)}</span>` : ''}`).join('')
      + (t.seiten.length && !t.seiten.some((s) => s.text) ? '<span>Ohne Fähigkeiten</span>' : '')
      + `<span>${t.drucke === 1 ? '1 Druck' : `${zahl(t.drucke)} Drucke`}</span>`
      + (zeile.scryfall_id && t.oracle_id === zeile.oracle_id ? '<span class="pruef-kachel-aktuell">in der Liste</span>' : '')
      + '<span class="pruef-kachel-aktuell proxy-token-gewaehlt"></span>';
    huelle.append(k);
    return huelle;
  }

  function kachel(b) {
    if (b.auswahl) return tokenKachel(b.auswahl);
    const huelle = document.createElement('div');
    huelle.className = 'proxy-artwork-kachel';
    huelle.dataset.id = b.id;
    let k;
    if (b.eigen) {
      k = document.createElement('button');
      k.type = 'button';
      k.className = 'pruef-kachel';
      k.innerHTML = `<span class="pruef-kachel-bild"><img class="pruef-bild" src="${esc(eigenesBild(b.eigen))}" alt="" decoding="async"></span>`
        + `<span class="pruef-kachel-text"><strong>${esc(b.eigen.name)}</strong><span>Eigenes Bild</span></span>`;
    } else {
      const gleiche = ansicht === 'artworks' ? drucke.filter((p) => p.artwork === b.druck.artwork) : [];
      const hinweise = [gleiche.length > 1 ? `in ${gleiche.length} Drucken` : '',
        b.druck.scan === 'klein' ? 'niedrige Auflösung' : ''].filter(Boolean);
      const inListe = b.id === zeile.scryfall_id || gleiche.some((p) => p.scryfall_id === zeile.scryfall_id);
      k = druckKachel(b.druck, { marke: inListe ? 'in der Liste' : '', hinweise });
    }
    huelle.append(k);
    if (anzahl > 1) {
      huelle.insertAdjacentHTML('beforeend', `<div class="proxy-artwork-schritte" role="group" aria-label="Anzahl ${esc(b.text)}">`
        + '<button type="button" class="knopf knopf-sym" data-schritt="-1" aria-label="Eins weniger">−</button>'
        + '<span class="proxy-artwork-zahl" aria-live="polite">0×</span>'
        + '<button type="button" class="knopf knopf-sym" data-schritt="1" aria-label="Eins mehr">+</button></div>');
    }
    return huelle;
  }

  function zeichnen() {
    const alle = liste();
    const da = raster.children.length;
    raster.append(...alle.slice(da, sichtbar).map(kachel));
    mehr.hidden = alle.length <= sichtbar;
    mehr.textContent = `Weitere anzeigen (${zahl(alle.length - sichtbar)})`;
    for (const k of segmente.children) k.setAttribute('aria-pressed', String(k.dataset.ansicht === ansicht));
    aktualisieren();
  }

  function zeigen(neu, stueck = STUECK) {
    ansicht = neu;
    sichtbar = stueck;
    raster.replaceChildren();
    zeichnen();
  }

  function alleAuf(b) {
    gewaehlt.clear();
    gewaehlt.set(b.id, { ...b, anzahl });
  }

  function schritt(b, um) {
    const n = gewaehlt.get(b.id)?.anzahl ?? 0;
    if (um < 0) {
      if (n > 1) gewaehlt.set(b.id, { ...b, anzahl: n - 1 }); else gewaehlt.delete(b.id);
      return;
    }
    if (verteilt() === anzahl) {   // kein Exemplar mehr frei: vom häufigsten anderen Bild nehmen
      const geber = [...gewaehlt.values()].filter((x) => x.id !== b.id).sort((x, y) => y.anzahl - x.anzahl)[0];
      if (!geber) return;
      schritt(geber, -1);
    }
    gewaehlt.set(b.id, { ...b, anzahl: n + 1 });
  }

  raster.addEventListener('click', (e) => {
    const k = e.target.closest('button');
    const gewuenscht = k?.closest('.proxy-token-kachel')?.dataset.token;
    if (gewuenscht) {
      offen = token.find((t) => t.oracle_id === gewuenscht);
      artworksLaden(offen.oracle_id);
      tokenKopfzeile.querySelector('button').focus();
      return;
    }
    const id = k?.closest('.proxy-artwork-kachel')?.dataset.id;
    const b = id && liste().find((x) => x.id === id);
    if (!b) return;
    if (k.dataset.schritt) schritt(b, Number(k.dataset.schritt));
    else alleAuf(b);
    aktualisieren();
  });
  segmente.addEventListener('click', (e) => {
    const k = e.target.closest('[data-ansicht]');
    if (k && k.dataset.ansicht !== ansicht) zeigen(k.dataset.ansicht);
  });
  mehr.addEventListener('click', () => {
    const erste = sichtbar;
    sichtbar += STUECK;
    zeichnen();
    raster.children[erste]?.querySelector('button').focus({ preventScroll: true });
  });
  abbrechen.addEventListener('click', () => d.schliessen(undefined));
  standard.addEventListener('click', () => { gewaehlt.clear(); aktualisieren(); });
  fertig.addEventListener('click', () => d.schliessen([...gewaehlt.values()]));

  tokenKopfzeile.querySelector('button').addEventListener('click', () => {
    const vorher = offen.oracle_id;
    tokenZeigen();
    raster.querySelector(`[data-token="${vorher}"] button`)?.focus();
  });

  const gescheitert = (text) => (f) => { status.hidden = false; status.textContent = f?.fehler || text; };

  const verteilen = (an) => { if (anzahl > 1) inhalt.querySelector('[data-verteilen]').hidden = !an; };

  function tokenZeigen() {
    ladung += 1;
    offen = null;
    drucke = [];
    tokenKopfzeile.hidden = true;
    verteilen(false);
    segmente.hidden = true;
    status.hidden = false;
    status.textContent = `${zahl(token.length)} verschiedene Token heißen so. Tippe auf einen, um sein Artwork zu wählen.`
      + (anzahl > 1 ? ` Die ${zahl(anzahl)} Exemplare lassen sich auch auf mehrere Token verteilen.` : '');
    zeigen('artworks', Infinity);
  }

  const artworksLaden = (oracle) => {
    ladung += 1;
    const meine = ladung;   // eine späte Antwort gehört vielleicht zu einem anderen Token
    drucke = [];
    status.hidden = false;
    status.textContent = 'Artworks werden geladen …';
    segmente.hidden = true;
    tokenKopfzeile.hidden = !offen;
    verteilen(true);
    if (offen) tokenKopfzeile.querySelector('p').textContent = tokenKurz(offen, zeile);
    zeigen('artworks');
    holen(`/api/proxy/artworks?oracle_id=${encodeURIComponent(oracle)}`).then((a) => {
      if (meine !== ladung) return;
      drucke = a.drucke;
      const artworks = drucke.filter((p) => p.erstes).length;
      status.textContent = a.gruppiert ? (drucke.length ? '' : 'Zu dieser Karte gibt es keine Bilder.')
        : 'Scryfall antwortet gerade nicht: Gleiche Artworks sind nicht zusammengefasst.';
      status.hidden = !status.textContent;
      segmente.hidden = artworks === drucke.length;
      segmente.children[0].textContent = `Artworks (${zahl(artworks)})`;
      segmente.children[1].textContent = `Alle Drucke (${zahl(drucke.length)})`;
      // eine frühere Wahl soll sichtbar sein, auch wenn sie nur unter „Alle Drucke“ steht
      const versteckt = [...gewaehlt.values()].some((b) => !b.eigen && b.token === offen?.oracle_id && !drucke.some((p) => p.scryfall_id === b.id && p.erstes));
      ansicht = versteckt ? 'drucke' : 'artworks';
      const letzte = Math.max(-1, ...liste().map((b, i) => (gewaehlt.has(b.id) ? i : -1)));
      zeigen(ansicht, Math.max(STUECK, letzte + 1));
      if (letzte >= 0) raster.children[letzte].scrollIntoView({ block: 'nearest' });
    }).catch((f) => {
      if (meine === ladung) gescheitert('Die Artworks ließen sich nicht laden. Bitte noch einmal versuchen.')(f);
    });
  };

  zeichnen();
  if (mehrdeutig) {
    status.textContent = 'Token werden geladen …';
    holen(`/api/proxy/token?name=${encodeURIComponent(zeile.name)}`).then((a) => {
      token = a.token;
      tokenZeigen();
    }).catch(gescheitert('Die Token ließen sich nicht laden. Bitte noch einmal versuchen.'));
  } else {
    artworksLaden(zeile.oracle_id);
  }
  return d.fertig.then((w) => w ?? null);
}

// ---------------------------------------------------------------- Ereignisse

export function verdrahten(z, bereich, aktuell) {
  // Mit gewähltem Artwork wandert eine Zeile aus „Zu prüfen“ nach „Gefunden“: dort aufklappen, damit sie sichtbar bleibt
  const fokus = (pos) => {
    const k = z.teil.vorschau.querySelector(`[data-artwork="${pos}"]`);
    const klappe = k?.closest('details');
    if (klappe && !klappe.open) {
      klappe.open = true;
      k.scrollIntoView({ block: 'nearest' });
    }
    k?.focus({ preventScroll: true });
  };
  bereich.addEventListener('click', async (ev) => {
    const k = ev.target.closest('[data-artwork], [data-artwork-weg]');
    if (!k) return;
    const zeile = z.vorschau?.zeilen[Number(k.dataset.artwork ?? k.dataset.artworkWeg)];
    if (!zeile) return;
    let bilder = [];
    if (k.dataset.artwork !== undefined) {
      bilder = await waehlen(zeile, artworksFuer(z, zeile), passende(z, zeile));
      if (!bilder || !aktuell()) return;
    }
    if (bilder.length) z.artworks[zeile.merkmal] = { anzahl: zeile.anzahl, bilder };
    else delete z.artworks[zeile.merkmal];
    z.geaendert({ nurVorschau: true });
    fokus(zeile.pos);
  });
  // Vorschaubild fehlt: einmal direkt von Scryfall (wie in den anderen Ansichten); `error` steigt nicht auf
  bereich.addEventListener('error', (ev) => {
    const id = ev.target.dataset?.scryfall;
    if (!id) return;
    delete ev.target.dataset.scryfall;
    ev.target.src = druckBild({ scryfall_id: id });
  }, true);
}
