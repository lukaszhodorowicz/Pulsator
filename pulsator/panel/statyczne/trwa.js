/* Pulsator: co trwa teraz. Pasek pod nagłówkiem z licznikami i lista TRWA dla wierszy, z GET /api/trwa co 5 s. */
'use strict';

const TRWA_MS = 5000;
let trwaStart = Date.now(), trwaTeraz0 = Date.now();

/* Czas pracy jako m:ss (od godziny g:mm:ss), liczony zegarem komputera z odpowiedzi /api/trwa. */
function licznikTrwania(od) {
  if (!od) return '';
  const s = Math.max(0, Math.floor((trwaTeraz0 + (Date.now() - trwaStart) - new Date(od).getTime()) / 1000));
  const g = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60), sek = String(s % 60).padStart(2, '0');
  return g ? `${g}:${String(m).padStart(2, '0')}:${sek}` : `${m}:${sek}`;
}
function tykTrwania() {
  document.querySelectorAll('#pasek-trwa [data-od]').forEach(e => { e.textContent = licznikTrwania(e.dataset.od); });
}
function pozycjaTrwania(t) {
  const tip = t.od ? N('trwa_tip', { kiedy: odKiedy(t.od) }) : N('trwa_tip_bez_startu');
  return `<button class="trwa-poz${t.agent ? ' agent' : ''}" data-otworz="${esc(t.id)}" data-tip="${esc(tip)}"><span class="trwa-nazwa">${esc(t.nazwa)}</span>` +
    (t.agent ? `<span class="trwa-agent">${esc(N('trwa_agent'))}</span>` : '') +
    (t.od ? `<span class="trwa-czas" data-od="${esc(t.od)}"></span>` : '') + '</button>';
}
/* Pasek znika, gdy nic nie pracuje; pod przyklejonym nagłówkiem trzyma go jego wysokość. */
function rysujPasekTrwania() {
  const lista = [...TRWA.values()];
  $('pasek-trwa').hidden = !lista.length;
  $('pasek-trwa').style.top = document.querySelector('header').offsetHeight + 'px';
  ustawHtml('pasek-trwa-lista', lista.map(pozycjaTrwania).join(''));
  tykTrwania();
}
const kluczTrwania = lista => lista.map(t => t.id + (t.agent ? '+' : '')).join('|');
/* Zmiana listy rysuje wiersze od razu (poświata, ikona) i pobiera stan, żeby koniec pracy pokazał wynik. */
async function odswiezTrwanie() {
  if (wybranyKomputer()) {
    // /api/trwa mówi o tym komputerze; przy zdalnym pasek i poświata wierszy znikają.
    const bylo = TRWA.size;
    TRWA = new Map();
    rysujPasekTrwania();
    if (bylo && D) rysujGrupy();
    return;
  }
  let dane;
  try {
    const odp = await fetch('/api/trwa', { cache: 'no-store' });
    if (!odp.ok) return;
    dane = await odp.json();
  } catch { return; }
  const zmiana = kluczTrwania([...TRWA.values()]) !== kluczTrwania(dane.trwa);
  trwaStart = Date.now();
  trwaTeraz0 = new Date(dane.teraz).getTime();
  TRWA = new Map(dane.trwa.map(t => [t.id, t]));
  rysujPasekTrwania();
  if (!zmiana || !D) return;
  if (wleczony || wcisniety) czekaRysowanie = true; else rysujGrupy();
  odswiez();
}
addEventListener('resize', () => { if (TRWA.size) rysujPasekTrwania(); });
