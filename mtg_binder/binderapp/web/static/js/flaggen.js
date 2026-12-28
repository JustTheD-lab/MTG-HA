// Flaggen für die Sprache einer Karte (Wunsch des Nutzers, 28.12.2026). Selbst gezeichnet und vereinfacht, weil Windows
// keine Flaggen-Emojis zeigt und die App nichts von außen lädt. Sprachen ohne Land (Phyrexianisch, Latein …) bekommen
// ihr Kürzel.
//
//   flaggeHtml(code)         <img> bzw. Kürzel für die Oberfläche, leer ohne Sprache
//   flaggeBild(code)         geladenes Bild für die Leinwand der Verkaufsbilder, sonst null

import { esc } from './gemeinsam.js';

export const SPRACHEN = {
  de: 'Deutsch', en: 'Englisch', fr: 'Französisch', it: 'Italienisch', es: 'Spanisch', pt: 'Portugiesisch',
  ja: 'Japanisch', ko: 'Koreanisch', ru: 'Russisch', zhs: 'Chinesisch (vereinfacht)', zht: 'Chinesisch (traditionell)',
  la: 'Latein', he: 'Hebräisch', ar: 'Arabisch', grc: 'Altgriechisch', ph: 'Phyrexianisch',
};
export const sprachName = (code) => SPRACHEN[code] ?? (code ? String(code).toUpperCase() : '–');

const r = (x, y, b, h, f) => `<rect x="${x}" y="${y}" width="${b}" height="${h}" fill="${f}"/>`;
const quer = (a, b, c) => r(0, 0, 30, 7, a) + r(0, 6.67, 30, 7, b) + r(0, 13.33, 30, 6.67, c);
const hoch = (a, b, c) => r(0, 0, 10.5, 20, a) + r(10, 0, 10.5, 20, b) + r(20, 0, 10, 20, c);
const kreis = (x, y, radius, f) => `<circle cx="${x}" cy="${y}" r="${radius}" fill="${f}"/>`;
const linie = (d, breite, f) => `<path d="${d}" stroke="${f}" stroke-width="${breite}" fill="none"/>`;

/** Zacken abwechselnd außen und innen: Stern (5) oder Sonne (12). */
function stern(x, y, aussen, innen, zacken, f) {
  const punkte = Array.from({ length: zacken * 2 }, (_, i) => {
    const w = (i * Math.PI) / zacken - Math.PI / 2;
    const l = i % 2 ? innen : aussen;
    return `${(x + l * Math.cos(w)).toFixed(2)},${(y + l * Math.sin(w)).toFixed(2)}`;
  });
  return `<polygon points="${punkte.join(' ')}" fill="${f}"/>`;
}

const ZEICHNUNG = {
  de: quer('#1a1a1a', '#d00', '#ffce00'),
  en: r(0, 0, 30, 20, '#012169') + linie('M0 0L30 20M30 0L0 20', 4, '#fff') + linie('M0 0L30 20M30 0L0 20', 1.6, '#c8102e')
    + linie('M15 0V20M0 10H30', 6.6, '#fff') + linie('M15 0V20M0 10H30', 4, '#c8102e'),
  fr: hoch('#0055a4', '#fff', '#ef4135'),
  it: hoch('#009246', '#fff', '#ce2b37'),
  es: r(0, 0, 30, 20, '#aa151b') + r(0, 5, 30, 10, '#f1bf00') + r(6.5, 7.5, 4, 5, '#aa151b'),
  pt: r(0, 0, 30, 20, '#da291c') + r(0, 0, 12, 20, '#046a38') + kreis(12, 10, 4.2, '#ffe900') + r(10, 7.7, 4, 4.6, '#da291c')
    + r(11, 8.7, 2, 2.6, '#fff'),
  ja: r(0, 0, 30, 20, '#fff') + kreis(15, 10, 6, '#bc002d'),
  ko: r(0, 0, 30, 20, '#fff') + '<g transform="rotate(33.7 15 10)">' + kreis(15, 10, 5, '#0047a0')
    + '<path d="M10 10a5 5 0 0 1 10 0a2.5 2.5 0 0 1-5 0a2.5 2.5 0 0 0-5 0z" fill="#cd2e3a"/></g>'
    + linie('M4.6 6.2L7.4 2M22.6 18L25.4 13.8M22.6 2L25.4 6.2M4.6 13.8L7.4 18', 2.6, '#1a1a1a'),
  ru: quer('#fff', '#0039a6', '#d52b1e'),
  zhs: r(0, 0, 30, 20, '#ee1c25') + stern(6, 6, 3.8, 1.5, 5, '#ff0')
    + [[12, 2.4], [14.2, 4.8], [14.2, 8], [12, 10.4]].map(([x, y]) => stern(x, y, 1.4, 0.6, 5, '#ff0')).join(''),
  zht: r(0, 0, 30, 20, '#fe0000') + r(0, 0, 15, 10, '#000095') + stern(7.5, 5, 4, 2.4, 12, '#fff'),
};

const adressen = Object.fromEntries(Object.entries(ZEICHNUNG).map(([code, inhalt]) => [code, 'data:image/svg+xml,'
  + encodeURIComponent(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 30 20" width="120" height="80">${inhalt}</svg>`)]));

export function flaggeHtml(code) {
  if (!code) return '';
  const text = esc(sprachName(code));
  return Object.hasOwn(adressen, code)
    ? `<img class="flagge" src="${adressen[code]}" width="18" height="12" alt="${text}" title="${text}">`
    : `<span class="flagge flagge-text" role="img" aria-label="${text}" title="${text}">${esc(String(code).toUpperCase())}</span>`;
}

const geladen = new Map();

export function flaggeBild(code) {
  if (!Object.hasOwn(adressen, code ?? '')) return Promise.resolve(null);
  if (!geladen.has(code)) {
    geladen.set(code, new Promise((fertig) => {
      const b = new Image();
      b.onload = () => fertig(b);
      b.onerror = () => fertig(null);
      b.src = adressen[code];
    }));
  }
  return geladen.get(code);
}
