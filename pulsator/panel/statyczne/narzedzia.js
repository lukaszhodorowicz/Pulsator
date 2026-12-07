/* Pulsator: napisy z /api/napisy, czas panelu, formaty i przekład stanów z /api/stan na wygląd. */
'use strict';

let NAPISY = {};
let D = null;
let START = Date.now();
let TERAZ0 = Date.now();

/* Każde żądanie zmieniające dane niesie token CSRF z ciasteczka; wygasła sesja wraca do logowania. */
(() => {
  const zwyklyFetch = window.fetch.bind(window);
  const tokenCsrf = () => (document.cookie.match(/(?:^|;\s*)pulsator_csrf=([^;]*)/) || [])[1] || '';
  window.fetch = async (adres, opcje = {}) => {
    const metoda = (opcje.method || 'GET').toUpperCase();
    if (!['GET', 'HEAD', 'OPTIONS'].includes(metoda)) {
      const naglowki = new Headers(opcje.headers || {});
      naglowki.set('X-CSRF-Token', decodeURIComponent(tokenCsrf()));
      opcje = { ...opcje, headers: naglowki };
    }
    const odp = await zwyklyFetch(adres, opcje);
    if (odp.status === 401) window.location.assign('/logowanie');
    return odp;
  };
})();

/* Napis z pulsator/napisy/pl.json z podstawionymi {nazwami}. */
function N(klucz, wartosci) {
  const wzor = NAPISY[klucz] ?? klucz;
  return wzor.replace(/\{(\w+)\}/g, (_, k) => (wartosci && k in wartosci ? wartosci[k] : '{' + k + '}'));
}

function ustawStan(stan) {
  D = stan;
  START = Date.now();
  TERAZ0 = new Date(D.teraz).getTime();
  ustawStrefe(D.strefa);
}
const teraz = () => TERAZ0 + (Date.now() - START);
const kubel = () => D.kubel_min * 60000;

/* Formater dat w strefie komputera (pory crona liczą się w niej), nigdy w strefie przeglądarki;
   nieznana przeglądarce nazwa strefy zostawia jej własną. */
function formatWStrefie(jezyk, opcje, strefa) {
  try { return new Intl.DateTimeFormat(jezyk, { ...opcje, timeZone: strefa || undefined }); } catch { return new Intl.DateTimeFormat(jezyk, opcje); }
}
const OPCJE_GODZ = { hour: '2-digit', minute: '2-digit' };
let fGodz, fDzienD, fDataKlucz, aktualnaStrefa = undefined;
const cacheDzienGodz = new Map();
function ustawStrefe(strefa) {
  const cel = strefa || null;
  if (cel === aktualnaStrefa && fGodz) return;
  aktualnaStrefa = cel;
  cacheDzienGodz.clear();
  fGodz = formatWStrefie('pl-PL', OPCJE_GODZ, cel);
  fDzienD = formatWStrefie('pl-PL', { day: 'numeric', month: 'numeric' }, cel);
  fDataKlucz = formatWStrefie('sv-SE', { year: 'numeric', month: '2-digit', day: '2-digit' }, cel);
}
ustawStrefe(null);
const godz = ms => fGodz.format(new Date(ms));
/* Dzień tygodnia (0 = niedziela) liczony z daty w strefie komputera. */
const dzienTygodnia = ms => new Date(dzienKlucz(ms) + 'T00:00:00Z').getUTCDay();
const dzien = ms => N('dzien_krotki_' + dzienTygodnia(ms)) + ' ' + fDzienD.format(new Date(ms));
const dzienKlucz = ms => fDataKlucz.format(new Date(ms));
function dzienGodz(ms) {
  const klucz = String(ms);
  let w = cacheDzienGodz.get(klucz);
  if (w === undefined) {
    w = dzien(ms) + ' ' + godz(ms);
    if (cacheDzienGodz.size > 4000) cacheDzienGodz.clear();
    cacheDzienGodz.set(klucz, w);
  }
  return w;
}
/* „6.12 19:32” w strefie komputera (data commita w pasku wersji). */
const dataGodz = t => fDzienD.format(new Date(t)) + ' ' + godz(new Date(t).getTime());

function kiedyTemu(t) {
  const ms = new Date(t).getTime(), r = (teraz() - ms) / 60000;
  if (r < 1) return N('przed_chwila');
  if (r < 60) return N('min_temu', { n: Math.round(r) });
  if (r < 60 * 12) return N('godz_temu', { n: Math.round(r / 60) });
  if (dzienKlucz(ms) === dzienKlucz(teraz() - 864e5)) return N('wczoraj_o', { godzina: godz(ms) });
  return dzienGodz(ms);
}
function roznicaDni(odMs, doMs) {
  const a = new Date(dzienKlucz(odMs) + 'T00:00:00Z');
  const b = new Date(dzienKlucz(doMs) + 'T00:00:00Z');
  return Math.round((b - a) / 864e5);
}
function kiedyZa(t, terazMs = teraz(), strefa = null) {
  if (strefa) ustawStrefe(strefa);
  if (!t) return N('brak_terminu');
  const ms = new Date(t).getTime(), r = (ms - terazMs) / 60000;
  if (r < 0.5) return N('teraz');
  if (r < 60) return N('za_min', { n: Math.ceil(r) });
  if (r < 60 * 12) return N('za_godz', { n: Math.round(r / 60) });
  const dni = roznicaDni(terazMs, ms);
  if (dni === 0) return N('dzis_o', { godzina: godz(ms) });
  if (dni === 1) return N('jutro_o', { godzina: godz(ms) });
  if (dni > 1 && dni <= 7) return N('nastepny_dzien_' + dzienTygodnia(ms), { godzina: godz(ms) });
  const [, mies, dz] = dzienKlucz(ms).split('-').map(Number);
  return N('data_o', { dzien: dz, miesiac: N('miesiac_' + mies), godzina: godz(ms) });
}
/* Chwila „od kiedy” dla usług: sama godzina dziś, „wczoraj” albo dzień z datą. */
function odKiedy(t) {
  const ms = new Date(t).getTime();
  if (dzienKlucz(ms) === dzienKlucz(teraz())) return godz(ms);
  if (dzienKlucz(ms) === dzienKlucz(teraz() - 864e5)) return N('wczoraj_o', { godzina: godz(ms) });
  return dzienGodz(ms);
}
/* „czas komputera: <strefa>”, a gdy przeglądarka żyje w innej strefie, także „u Ciebie teraz HH:MM”. */
function napisStrefy(strefa) {
  const teraz = Date.now(), pelny = { ...OPCJE_GODZ, year: 'numeric', month: '2-digit', day: '2-digit' };
  let tekst = N('czas_komputera', { strefa: strefa || '?' });
  const tu = formatWStrefie('sv-SE', pelny, null).format(teraz);
  if (strefa && formatWStrefie('sv-SE', pelny, strefa).format(teraz) !== tu) {
    tekst += ' · ' + N('u_ciebie_teraz', { godzina: formatWStrefie('pl-PL', OPCJE_GODZ, null).format(teraz) });
  }
  return tekst;
}
function liczba(x) { return String(x).replace('.', ','); }
function czasTrwania(s) {
  if (s == null) return N('brak_terminu');
  if (s < 60) return N('sekund', { n: liczba(Math.round(s * 10) / 10) });
  return N('minut', { n: Math.round(s / 60) });
}
function procent(a) { return a.ok7 + a.bledy7 ? 100 * a.ok7 / (a.ok7 + a.bledy7) : null; }
function procentTekst(p) { return (p >= 99.95 ? '100' : liczba(p.toFixed(1))) + '%'; }
function esc(s) {
  return String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}
/* Liczba ze słowem w polskiej odmianie: klucz_1, klucz_2_4 albo klucz_5 z pl.json. */
function odmiana(n, klucz) {
  const j = n % 10, d = n % 100;
  if (n === 1) return N(klucz + '_1', { n });
  if (j >= 2 && j <= 4 && !(d >= 12 && d <= 14)) return N(klucz + '_2_4', { n });
  return N(klucz + '_5', { n });
}
const liczbaAutomatow = n => odmiana(n, 'automatow');

/* Kafel, do którego liczy się automat: czekający działa, stojąca usługa padła (S14). */
const KAFEL = { dziala: 'dziala', czeka: 'dziala', chodzi: 'dziala', padlo: 'padlo', stoi: 'padlo', spozniony: 'spozniony', bez_wyniku: 'bez_wyniku' };
const KAFLE = ['dziala', 'padlo', 'spozniony', 'bez_wyniku'];
/* Klasa koloru ikony stanu. */
const WYGLAD = { dziala: 'ok', chodzi: 'ok', padlo: 'blad', stoi: 'blad', spozniony: 'spozniony', bez_wyniku: 'bez_wyniku', czeka: 'czeka' };
const IKONY = { ok: '✓', blad: '✕', spozniony: '!', bez_wyniku: '?', czeka: '◷' };
/* Klasa koloru słupka z wyniku przebiegu. */
const KOLOR_WYNIKU = { udany: 'ok', blad: 'blad', zablokowany: 'blad', ruszyl: 'ruszyl', pominiety: 'pominiety' };
const KOLOR_ZGODY = { auto: 'var(--plan)', dontask: 'var(--ok)', acceptedits: 'var(--spoz)', bypasspermissions: 'var(--blad)' };

const kafelAutomatu = a => KAFEL[a.stan] ?? 'bez_wyniku';
const wygladStanu = s => WYGLAD[s] ?? 'bez_wyniku';
const ciagly = a => a.rodzaj === 'ciagly' || a.stan === 'chodzi' || a.stan === 'stoi';
const czasBledu = b => (typeof b === 'string' ? b : b.t);
const sesjaAgenta = a => Boolean(a.skill) || a.zrodlo === 'pulsator' || /\bclaude\b/.test(a.techniczne || '');
