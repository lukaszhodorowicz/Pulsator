/* Pulsator: przycisk »Śledź wszystkie (N)« w nagłówku (jedno kliknięcie) i małe okno pominiętych/błędów. */
'use strict';
(() => {
  const nowy = document.getElementById('nowy');
  const tlo = document.getElementById('tlo-sledzenie');
  let oknoOtwarte = false;
  let wysylaneDla = null;

  /* Automaty z crona bez śledzenia na wybranym komputerze; schowanych nie ma w D.automaty. */
  const niesledzone = () => (D?.automaty || []).filter(a => a.zrodlo === 'cron' && a.sledzony === false);

  function rysujPrzycisk() {
    if (wysylaneDla && wysylaneDla.komputer === wybranyKomputer()) return;
    const n = niesledzone().length;
    let guzik = document.getElementById('sledz-wszystkie');
    if (!n) {
      if (guzik) guzik.remove();
      return;
    }
    if (!guzik) {
      guzik = document.createElement('button');
      guzik.type = 'button';
      guzik.id = 'sledz-wszystkie';
      guzik.className = 'drugorzedny';
      nowy.before(guzik);
    }
    guzik.disabled = false;
    guzik.textContent = N('sledz_wszystkie_przycisk', { n });
    guzik.dataset.tip = N('sledz_wszystkie_tip', { n });
  }

  const pozycje = lista => lista.map(p => `<li>${esc(p.nazwa)}${p.powod ? `<span class="powod">${esc(p.powod)}</span>` : ''}</li>`).join('');
  const sekcja = (klucz, lista, id) => (lista.length ? `<p>${esc(N(klucz))}</p><ul class="lista-usun" id="${id}">${pozycje(lista)}</ul>` : '');

  function pokazWynik(pominiete, bledy) {
    tlo.innerHTML = `<div class="okno okno-usun okno-sledzenie" role="dialog" aria-modal="true" aria-labelledby="tytul-sledz-wszystkie">
      <h3 id="tytul-sledz-wszystkie">${esc(N('sledz_wszystkie_tytul'))}</h3>
      ${sekcja('sledz_wszystkie_pominiete', pominiete, 'sledz-wszystkie-pominiete')}
      ${sekcja('sledz_wszystkie_bledy', bledy, 'sledz-wszystkie-bledy')}
      <div class="stopka-okna"><button type="button" id="sledz-wszystkie-zamknij">${esc(N('sledz_wszystkie_zamknij'))}</button></div></div>`;
    oknoOtwarte = true;
    tlo.classList.add('otwarte');
    tlo.querySelector('#sledz-wszystkie-zamknij')?.focus();
  }

  function zamknij() {
    oknoOtwarte = false;
    tlo.classList.remove('otwarte');
    tlo.innerHTML = '';
  }

  /* JSON odpowiedzi albo wyjątek z tekstem błędu z serwera. */
  async function zapytaj(sciezka, komputer, opcje) {
    const odp = await fetch(adresZKomputerem(sciezka, komputer), opcje);
    const dane = await odp.json().catch(() => ({}));
    if (!odp.ok) throw new Error(dane.blad ?? String(odp.status));
    return dane;
  }

  async function wykonaj(guzik) {
    if (wysylaneDla) return;
    const id = niesledzone().map(a => a.id);
    if (!id.length) { rysujPrzycisk(); return; }
    const cel = wybranyKomputer();
    wysylaneDla = { komputer: cel };
    guzik.disabled = true;
    guzik.textContent = N('sledz_wszystkie_trwa');
    let wynik;
    try {
      wynik = await zapytaj('/api/sledzenie/wszystkie', cel, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ id }),
      });
    } catch (err) {
      wysylaneDla = null;
      rysujPrzycisk();
      komunikat(N('sledz_wszystkie_blad', { blad: err?.message ?? err }));
      return;
    }
    const zdanie = odmiana(wynik.sledzone.length, 'sledz_wszystkie_wynik');
    komunikat(zdanie);
    if (wynik.pominiete.length || wynik.bledy.length) {
      pokazWynik(wynik.pominiete, wynik.bledy);
    }
    try {
      if (typeof window.odswiez === 'function') await window.odswiez();
    } finally {
      wysylaneDla = null;
      rysujPrzycisk();
    }
  }

  document.addEventListener('click', e => {
    const t = e.target;
    const guzik = t.closest('#sledz-wszystkie');
    if (guzik) { wykonaj(guzik); return; }
    if (t === tlo || t.closest('#sledz-wszystkie-zamknij')) zamknij();
  });
  document.addEventListener('keydown', e => { if (e.key === 'Escape' && oknoOtwarte) zamknij(); });
  window.addEventListener('pulsator:narysowano', rysujPrzycisk);
})();
