/* Pulsator: rysowanie panelu z /api/stan (kafle, doba, grupy, dzwonek zdarzeń), filtr, szukanie, przeciąganie. */
'use strict';

const ODSWIEZANIE_MS = 30000;
const DOBA_MS = 864e5;
const SERIA = 30;
let filtr = null, szukane = '', wleczony = null;
let trwaOdswiezanie = false, ponowStan = false, wcisniety = false, czekaRysowanie = false;
const ostatniHtml = {};
const zwiniete = new Set(), rozwinieteDoba = new Set();
const automaty = () => D.automaty;
const $ = id => document.getElementById(id);
function ustawHtml(id, html) {
  if (ostatniHtml[id] === html) return false;
  ostatniHtml[id] = html;
  $(id).innerHTML = html;
  return true;
}

function pierscien(a) {
  const R = 11, O = 2 * Math.PI * R;
  const terazMs = teraz();
  const nast = a.nastepny ? new Date(a.nastepny).getTime() : null;
  const ost = a.ostatni ? new Date(a.ostatni.t).getTime() : null;
  const daleko = !nast || nast - terazMs > DOBA_MS;
  const frakcja = !daleko && ost && nast > ost ? Math.min(1, Math.max(0, (terazMs - ost) / (nast - ost))) : 0;
  const kolor = a.stan === 'spozniony' ? 'var(--spoz)' : 'var(--plan)';
  const zakonczenie = frakcja > 0 ? ' stroke-linecap="round"' : '';
  return `<svg width="28" height="28" viewBox="0 0 28 28" aria-hidden="true"><circle cx="14" cy="14" r="${R}" fill="none" stroke="var(--plan-jasny)" stroke-width="4"/>` +
    `<circle cx="14" cy="14" r="${R}" fill="none" stroke="${kolor}" stroke-width="4" stroke-dasharray="${O * frakcja} ${O}" transform="rotate(-90 14 14)"${zakonczenie}/></svg>`;
}
function seria(a) {
  const lista = (a.seria || []).slice(-SERIA);
  const maks = Math.max(1, ...lista.map(p => p.s || 0));
  let h = '<i></i>'.repeat(SERIA - lista.length);
  for (const p of lista) {
    const wys = p.s == null ? 100 : Math.max(25, 100 * p.s / maks);
    const tip = dzienGodz(p.t) + '\n' + N('wynik_' + p.w) + (p.s != null && p.w !== 'pominiety' ? ', ' + czasTrwania(p.s) : '');
    h += `<i class="${KOLOR_WYNIKU[p.w] || ''}" style="height:${wys}%" data-tip="${esc(tip)}"></i>`;
  }
  return `<div class="seria" aria-label="${esc(N('ostatnie_przebiegi'))}">${h}</div>`;
}
function tarcza(a) {
  if (!sesjaAgenta(a)) return '';
  const nazwa = String(a.poziom_zgody || 'auto'), poziom = nazwa.toLowerCase();
  const tip = N('zgoda_tip', { poziom: N('zgoda_' + nazwa) });
  return `<span class="tarcza" data-tip="${esc(tip)}" aria-label="${esc(tip)}"><svg width="14" height="16" viewBox="0 0 14 16" aria-hidden="true">` +
    `<path d="M7 1 1 3.5V8c0 3.5 2.6 6.2 6 7 3.4-.8 6-3.5 6-7V3.5Z" fill="${KOLOR_ZGODY[poziom] || 'var(--szary)'}"/></svg></span>`;
}

function widoczne() {
  return automaty().filter(a => (!filtr || kafelAutomatu(a) === filtr) && (!szukane || a.nazwa.toLowerCase().includes(szukane)));
}
/* Grupy z problemem na górze: najpierw z padłym, potem ze spóźnionym; dalej po nazwie, „Inne” na końcu. */
function grupy() {
  const mapa = new Map();
  for (const a of automaty()) { if (!mapa.has(a.grupa)) mapa.set(a.grupa, []); mapa.get(a.grupa).push(a); }
  const waga = g => { const l = mapa.get(g); return l.some(a => kafelAutomatu(a) === 'padlo') ? 0 : l.some(a => a.stan === 'spozniony') ? 1 : 2; };
  const inne = g => (g === N('grupa_inne') ? 1 : 0);
  return [...mapa.keys()].sort((x, y) => waga(x) - waga(y) || inne(x) - inne(y) || x.localeCompare(y, JEZYK)).map(g => [g, mapa.get(g)]);
}

function rysujKafle() {
  const ile = k => automaty().filter(a => kafelAutomatu(a) === k).length;
  const klasy = { dziala: 'k-ok', padlo: 'k-blad', spozniony: 'k-spoz', bez_wyniku: 'k-bez' };
  const ikony = { dziala: 'ptaszek', padlo: 'krzyzyk', spozniony: 'wykrzyknik', bez_wyniku: 'pytajnik' };
  ustawHtml('kafle', KAFLE.map(k =>
    `<button class="kafel ${klasy[k]}" data-filtr="${k}" aria-pressed="${filtr === k}" data-tip="${esc(N('kafel_tip_' + k))}"><span class="ik">${svgIkony(ikony[k])}</span>` +
    `<span><span class="licz">${ile(k)}</span><br><span class="slowo">${esc(N('kafel_' + k))}</span></span></button>`).join(''));
}

function komorkiPasa(os, przyszle, godziny) {
  const n = D.wstecz + D.naprzod;
  let h = '';
  for (let i = 0; i < D.wstecz; i++) {
    const [ok = 0, bl = 0, ru = 0, pm = 0] = os[i] || [];
    const kl = bl ? 'blad' : ok ? 'ok' : pm ? 'pominiety' : ru ? 'ruszyl' : '';
    const opis = ok + bl + ru + pm ? [ok && N('doba_udanych', { n: ok }), bl && N('doba_bledow', { n: bl }), ru && N('doba_bez_wyniku', { n: ru }), pm && N('doba_pominietych', { n: pm })].filter(Boolean).join(', ') : N('doba_bez_przebiegow');
    h += `<i class="${kl}" data-tip="${esc(godziny[i] + '–' + godziny[i + 1] + '\n' + opis)}"></i>`;
  }
  for (let i = 0; i < D.naprzod; i++) {
    const c = przyszle[i] || 0, idx = D.wstecz + i;
    const opis = c ? N('doba_zaplanowanych', { n: c }) : N('doba_nic_zaplanowanego');
    h += `<i class="${c ? 'plan' : ''}" data-tip="${esc(godziny[idx] + '–' + godziny[idx + 1] + '\n' + opis)}"></i>`;
  }
  return `<div class="komorki" style="grid-template-columns:repeat(${n},1fr)">${h}<span class="teraz" style="left:${100 * D.wstecz / n}%"></span></div>`;
}
/* Co ile kratek napis godziny: co 2 godziny, a gdy brakuje miejsca co 3, 4 albo 6. */
const MIN_ODSTEP_PX = 44;
function krokEtykiet(n) {
  const os = document.querySelector('#doba .os');
  const szer = os ? os.clientWidth : 0;
  const kroki = [8, 12, 16, 24].filter(k => n % k === 0);
  return kroki.find(k => !szer || szer * k / n >= MIN_ODSTEP_PX) || kroki[kroki.length - 1] || 8;
}
/* Plakietki przy grupie na osi: ikona i kolor stanu jak w kaflach (krzyżyk »1 padło«, wykrzyknik »3 spóźnione«). */
function plakietkiGrupy(lista) {
  const padlo = lista.filter(a => kafelAutomatu(a) === 'padlo').length;
  const spoz = lista.filter(a => kafelAutomatu(a) === 'spozniony').length;
  return (padlo ? `<span class="plakietka-grupy p-blad">${svgIkony('krzyzyk')}${esc(N('grupa_padlo', { n: padlo }))}</span>` : '')
    + (spoz ? `<span class="plakietka-grupy p-spoz">${svgIkony('wykrzyknik')}${esc(odmiana(spoz, 'grupa_spozniony'))}</span>` : '');
}
function rysujDobe() {
  const n = D.wstecz + D.naprzod, K = kubel(), krok = krokEtykiet(n), startMs = TERAZ0 - D.wstecz * K;
  const godziny = Array.from({ length: n + 1 }, (_, i) => godz(startMs + i * K));
  let os = '';
  for (let i = 0; i <= n; i += krok) os += `<span${i === 0 ? ' class="poczatek"' : i === n ? ' class="koniec"' : ''} style="left:${100 * i / n}%">${godziny[i]}</span>`;
  os += `<span class="teraz-napis" style="left:${100 * D.wstecz / n}%">${esc(N('teraz'))}</span>`;
  let h = `<div class="godziny"><span></span><div class="os">${os}</div></div>`;
  for (const [g, lista] of grupy()) {
    const suma = Array.from({ length: D.wstecz }, (_, i) => [0, 1, 2, 3].map(j => lista.reduce((s, a) => s + (((a.os || [])[i] || [])[j] || 0), 0)));
    const przysz = Array.from({ length: D.naprzod }, (_, i) => lista.reduce((s, a) => s + ((a.przyszle || [])[i] || 0), 0));
    const otwarta = rozwinieteDoba.has(g);
    h += `<div class="pas grupowy"><button class="etykieta" data-doba="${esc(g)}" aria-expanded="${otwarta}">${otwarta ? '▾' : '▸'} <span class="nazwa-grupy">${esc(g)}</span>${plakietkiGrupy(lista)}</button>${komorkiPasa(suma, przysz, godziny)}</div>`;
    if (otwarta) for (const a of lista) h += `<div class="pas szczegol"><span class="etykieta">${esc(a.nazwa)}</span>${komorkiPasa(a.os || [], a.przyszle || [], godziny)}</div>`;
  }
  ustawHtml('doba', h);
  if (krokEtykiet(n) !== krok) { rysujDobe(); return; }
  const pojemnik = document.querySelector('.doba'), etykieta = document.querySelector('.pas .etykieta');
  if (etykieta && pojemnik.scrollWidth > pojemnik.clientWidth && !pojemnik.dataset.przewiniety) {
    const e = etykieta.offsetWidth;
    pojemnik.scrollLeft = e + (pojemnik.scrollWidth - e) * D.wstecz / n - pojemnik.clientWidth * 0.75;
    pojemnik.dataset.przewiniety = '1';
  }
}

function koncowkaPorowa(a) {
  const p = procent(a);
  const kolor = p == null ? 'var(--cichy)' : p >= 99 ? 'var(--ok)' : p >= 90 ? 'var(--spoz)' : 'var(--blad)';
  const procTip = p == null ? N(a.zrodlo === 'cron' ? 'proc_cron' : 'proc_bez_przebiegow') : N('proc_tip', { ok: a.ok7, bledy: a.bledy7 });
  const tipNast = a.nastepny ? N('nastepny_o', { kiedy: dzienGodz(a.nastepny) }) : N('nastepny');
  return `<span class="seria-k">${seria(a)}</span>
    <span class="ostatni" data-tip="${esc(N('ostatni_przebieg'))}">${esc(a.ostatni ? kiedyTemu(a.ostatni.t) : N('jeszcze_nie'))}</span>
    <span class="pierscien" data-tip="${esc(tipNast)}">${pierscien(a)}<span>${esc(kiedyZa(a.nastepny))}</span></span>
    <span class="proc" data-tip="${esc(procTip)}"><span style="color:${kolor}">${p == null ? esc(N('brak_terminu')) : procentTekst(p)}</span></span>`;
}
/* Usługa bez pory (S13): „chodzi od …” albo „stoi od …” zamiast słupków i pierścienia. */
function koncowkaCiagla(a) {
  const od = a.usluga?.od ?? a.ostatni?.t ?? null;
  const stoi = kafelAutomatu(a) === 'padlo';
  let tekst = od ? N(stoi ? 'stoi_od' : 'chodzi_od', { kiedy: odKiedy(od) }) : N(stoi ? 'stan_stoi' : 'stan_chodzi');
  if (a.usluga?.restarty) tekst += ' · ' + N('restarty', { n: a.usluga.restarty });
  return `<span class="usluga ${stoi ? 'stoi' : 'chodzi'}" data-tip="${esc(N('usluga_tip'))}">${esc(tekst)}</span>`;
}
// Nazwa w jednej linii; nadmiar ucina wielokropek z CSS, pełna nazwa jest w podpowiedzi.
function nazwaJednejLinii(nazwa) {
  return `<span class="nazwa-tekst" data-tip="${esc(nazwa)}">${esc(nazwa)}</span>`;
}
function wierszAutomatu(a) {
  const t = TRWA.get(a.id);
  const slowo = t ? N('stan_trwa') : N('stan_' + a.stan);
  const znak = (a.skill ? `<span class="znak skill" data-tip="${esc(N('skill_tip'))}">✦ ${esc(N('skill'))}</span>` : '')
    + (a.wstrzymany ? `<span class="znak wstrzymany" data-tip="${esc(N('wiersz_wstrzymany_tip'))}">${svgIkony('pauza')} ${esc(N('wiersz_wstrzymany'))}</span>` : '')
    + (a.zrodlo === 'cron' && a.sledzony ? `<span class="znak sledzony" data-tip="${esc(N('sledzony_tip'))}">${esc(N('sledzony_znak'))}</span>` : '');
  return `<div class="wiersz${ciagly(a) ? ' ciagly' : ''}${t ? ' trwa' : ''}${t && t.agent ? ' agent' : ''}" draggable="true" data-id="${esc(a.id)}" tabindex="0" aria-label="${esc(a.nazwa + ': ' + slowo)}">
    <span class="uchwyt" data-tip="${esc(N('przeciagnij'))}">⋮⋮</span>
    ${ikonaStanu(t ? 'trwa' : a.stan, slowo)}
    <span class="nazwa-a"><span class="n">${nazwaJednejLinii(a.nazwa)} ${znak}${tarcza(a)}</span><span class="k">${esc(a.kiedy)}</span></span>
    ${ciagly(a) ? koncowkaCiagla(a) : koncowkaPorowa(a)}
  </div>`;
}
function rysujGrupy() {
  const pokaz = new Set(widoczne().map(a => a.id));
  let h = '';
  for (const [g, lista] of grupy()) {
    const w = lista.filter(a => pokaz.has(a.id));
    if (!w.length && (filtr || szukane)) continue;
    const c = k => lista.filter(a => kafelAutomatu(a) === k).length;
    const kolory = { dziala: 'var(--ok)', padlo: 'var(--blad)', spozniony: 'var(--spoz)', bez_wyniku: 'var(--szary)' };
    const tip = N('zdrowie_tip', { dziala: c('dziala'), padlo: c('padlo'), spozniony: c('spozniony'), bez_wyniku: c('bez_wyniku') });
    const segm = KAFLE.map(k => (c(k) ? `<i style="width:${100 * c(k) / lista.length}%;background:${kolory[k]}"></i>` : '')).join('');
    h += `<div class="grupa ${zwiniete.has(g) && !szukane && !filtr ? 'zwinieta' : ''}" data-grupa="${esc(g)}">
      <button class="g-glowa" data-zwin="${esc(g)}"><span class="strzalka">▾</span><span class="nazwa">${esc(g)}</span><span class="ile">${lista.length}</span>
      <span class="zdrowie" data-tip="${esc(tip)}">${segm}</span></button>
      <div class="wiersze">${w.map(wierszAutomatu).join('')}</div></div>`;
  }
  /* Zdalny komputer, którego zbieracz nie pracuje: zamiast »nie znaleziono automatów« powód na czerwono. */
  const pusto = D.nie_zbiera && !automaty().length ? `<div class="karta bez-danych" role="alert">${esc(D.blad)}</div>`
    : `<div class="karta">${esc(N(automaty().length ? 'nic_nie_pasuje' : 'brak_automatow'))}</div>`;
  ustawHtml('grupy', h || pusto);
}
/* Zdarzenia w dzwonku: błędy z ostatnich 24 godzin i automaty, które dziś są spóźnione. */
function zdarzenia() {
  const zd = [], od = teraz() - DOBA_MS;
  for (const a of automaty()) {
    for (const b of a.bledy_lista || []) if (new Date(czasBledu(b)).getTime() >= od) zd.push({ t: czasBledu(b), a, rodzaj: 'blad' });
    if (a.stan === 'spozniony' && a.ostatni) zd.push({ t: a.ostatni.t, a, rodzaj: 'spozniony' });
  }
  return zd.sort((x, y) => new Date(y.t) - new Date(x.t));
}
function rysujZdarzenia() {
  const zd = zdarzenia(), licznik = $('dzwonek-licznik');
  licznik.hidden = !zd.length;
  licznik.textContent = String(zd.length);
  licznik.className = 'plakietka ' + (zd.some(z => z.rodzaj === 'blad') ? 'blad' : 'spoz');
  ustawHtml('zdarzenia', zd.map(z => `<li data-otworz="${esc(z.a.id)}">${ikonaStanu(z.rodzaj, N(z.rodzaj === 'blad' ? 'wynik_blad' : 'stan_spozniony'))}` +
    `<span class="z-tresc">${nazwaJednejLinii(z.a.nazwa)}<span class="kiedy-z">${esc(N(z.rodzaj === 'blad' ? 'zdarzenie_blad' : 'zdarzenie_spozniony'))}</span></span><span class="kiedy-z">${esc(kiedyTemu(z.t))}</span></li>`).join('') ||
    `<li><span></span><span>${esc(N('bez_zdarzen'))}</span><span></span></li>`);
}
function pokazZdarzenia(widac) {
  $('lista-zdarzen').hidden = !widac;
  $('dzwonek').setAttribute('aria-expanded', String(widac));
}
function rysujNaglowek() {
  $('nazwa-maszyny').textContent = wybranyKomputer() || D.maszyna;
  $('system-maszyny').textContent = '· ' + D.system + ' · ' + liczbaAutomatow(automaty().length);
  $('strefa-maszyny').textContent = '· ' + napisStrefy(D.strefa);
}
/* Pasek wersji na dole: numer, commit (odnośnik do repozytorium), data commita, start panelu. */
function rysujPasekWersji() {
  const w = D.wersja; if (!w) return;
  const commit = !w.commit ? esc(N('wersja_commit_nieznany'))
    : w.adres ? `<a href="${esc(w.adres)}" target="_blank" rel="noopener">${esc(w.commit)}</a>` : esc(w.commit);
  const czesci = [esc(N('wersja_pulsator', { numer: w.numer })), commit];
  if (w.data) czesci.push(esc(N('wersja_z', { kiedy: dataGodz(w.data) })));
  if (w.start_panelu) czesci.push(esc(N('wersja_panel_od', { kiedy: odKiedy(w.start_panelu) })));
  $('wersja-tresc').innerHTML = czesci.join(' · ');
}
function rysuj() {
  czekaRysowanie = false; rysujNaglowek(); rysujPasekWersji(); rysujKafle(); rysujDobe(); rysujGrupy(); rysujZdarzenia();
  window.dispatchEvent(new Event('pulsator:narysowano'));
}
function dokonczRysowanie() { if (czekaRysowanie && !wleczony && !wcisniety) rysuj(); }

/* Stan wybranego komputera (?komputer=X). Odpowiedź dla komputera wybranego przed przełączeniem
   idzie do kosza i stan pobiera się od nowa; komputera, którego nie ma już na liście, panel zapomina. */
async function pobierzStan() {
  if (trwaOdswiezanie) { ponowStan = true; return; }
  trwaOdswiezanie = true;
  ponowStan = false;
  try {
    const komputer = wybranyKomputer();
    const odp = await fetch(adresZKomputerem('/api/stan', komputer), { cache: 'no-store' });
    if (odp.status === 404 && komputer && komputer === wybranyKomputer()) {
      wybierzKomputer(null);
      komunikat(N('komputer_niedostepny_wybor', { nazwa: komputer }));
      ponowStan = true;
      return;
    }
    if (!odp.ok) throw new Error(String(odp.status));
    const dane = await odp.json();
    if (komputer !== wybranyKomputer()) { ponowStan = true; return; }
    ustawStan(dane);
    if (wleczony || wcisniety) czekaRysowanie = true;
    else rysuj();
  } finally {
    trwaOdswiezanie = false;
    if (ponowStan) { ponowStan = false; setTimeout(odswiez, 0); }
  }
}
async function odswiez() {
  try { await pobierzStan(); } catch { komunikat(N('blad_odswiezania')); }
}

document.addEventListener('pointerdown', e => { if (!e.target.closest?.('#szuflada')) wcisniety = true; });
document.addEventListener('pointerup', () => { wcisniety = false; if (czekaRysowanie) setTimeout(dokonczRysowanie, 0); });
document.addEventListener('pointercancel', () => { wcisniety = false; dokonczRysowanie(); });

const dymek = $('dymek');
document.addEventListener('mouseover', e => {
  const t = e.target.closest?.('[data-tip]');
  if (t) { dymek.textContent = t.dataset.tip; dymek.style.display = 'block'; }
  else dymek.style.display = 'none';
});
document.addEventListener('mousemove', e => { dymek.style.left = Math.min(e.clientX + 12, innerWidth - 290) + 'px'; dymek.style.top = (e.clientY + 14) + 'px'; });
document.addEventListener('mouseout', e => { if (e.target.closest?.('[data-tip]')) dymek.style.display = 'none'; });
document.addEventListener('click', () => { dymek.style.display = 'none'; });
function komunikat(t) { const k = $('komunikat'); k.textContent = t; k.style.display = 'block'; clearTimeout(k.zegar); k.zegar = setTimeout(() => { k.style.display = 'none'; }, 2600); }

document.addEventListener('click', e => {
  const t = e.target;
  if (t.closest('#dzwonek')) { pokazZdarzenia($('lista-zdarzen').hidden); return; }
  if (!t.closest('#lista-zdarzen') || t.closest('[data-otworz]')) pokazZdarzenia(false);
  const f = t.closest('[data-filtr]'); if (f) { filtr = filtr === f.dataset.filtr ? null : f.dataset.filtr; rysujKafle(); rysujGrupy(); return; }
  const z = t.closest('[data-zwin]'); if (z) { const g = z.dataset.zwin; zwiniete.has(g) ? zwiniete.delete(g) : zwiniete.add(g); rysujGrupy(); return; }
  const d = t.closest('[data-doba]'); if (d) { const g = d.dataset.doba; rozwinieteDoba.has(g) ? rozwinieteDoba.delete(g) : rozwinieteDoba.add(g); rysujDobe(); }
});
document.addEventListener('keydown', e => { if (e.key === 'Escape' && !$('lista-zdarzen').hidden) pokazZdarzenia(false); });
let zmianaRozmiaru = null;
addEventListener('resize', () => { clearTimeout(zmianaRozmiaru); zmianaRozmiaru = setTimeout(() => { if (D) rysujDobe(); }, 50); });
document.addEventListener('input', e => { if (e.target.id === 'szukaj') { szukane = e.target.value.trim().toLowerCase(); rysujGrupy(); } });

/* Przeciąganie między grupami: zapis przez POST /api/automat/{id}/grupa (S23). */
document.addEventListener('dragstart', e => {
  const w = e.target.closest?.('.wiersz'); if (!w) return;
  wleczony = w.dataset.id; w.classList.add('wleczony');
  e.dataTransfer.effectAllowed = 'move'; e.dataTransfer.setData('text/plain', wleczony);
});
document.addEventListener('dragend', () => { document.querySelectorAll('.wleczony,.cel-upuszczenia').forEach(x => x.classList.remove('wleczony', 'cel-upuszczenia')); wleczony = null; dokonczRysowanie(); });
document.addEventListener('dragover', e => {
  const g = e.target.closest?.('.grupa'); if (!g || !wleczony) return;
  e.preventDefault();
  document.querySelectorAll('.cel-upuszczenia').forEach(x => x !== g && x.classList.remove('cel-upuszczenia'));
  g.classList.add('cel-upuszczenia');
});
document.addEventListener('drop', async e => {
  const g = e.target.closest?.('.grupa'); if (!g || !wleczony) return;
  e.preventDefault();
  const a = automaty().find(x => x.id === wleczony), cel = g.dataset.grupa;
  wleczony = null;
  if (!a || a.grupa === cel) return;
  const odp = await fetch(adresZKomputerem(`/api/automat/${encodeURIComponent(a.id)}/grupa`), {
    method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ grupa: cel }),
  }).catch(() => null);
  if (!odp || !odp.ok) { komunikat(N('blad_przeniesienia', { nazwa: a.nazwa })); return; }
  a.grupa = cel; zwiniete.delete(cel); rysuj();
  komunikat(N('przeniesiono', { nazwa: a.nazwa, grupa: cel }));
  odswiez();
});

async function start() {
  NAPISY = await (await fetch('/api/napisy')).json();
  await odswiezTrwanie();
  await odswiez();
  setInterval(odswiez, ODSWIEZANIE_MS);
  setInterval(odswiezTrwanie, TRWA_MS);
  setInterval(tykTrwania, 1000);
}
start();
