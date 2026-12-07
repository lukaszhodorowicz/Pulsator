/* Pulsator: przycisk »Śledź wszystkie nieśledzone (N)« nad listą automatów, okno potwierdzenia i wynik. */
'use strict';
(() => {
  const pasek = document.getElementById('pasek-sledzenia');
  const tlo = document.getElementById('tlo-sledzenie');
  // Otwarte okno: komputer, na którym je otwarto, podgląd z serwera i pominięte do pokazania w wyniku.
  let okno = null;

  /* Automaty z crona bez śledzenia na wybranym komputerze; schowanych nie ma w D.automaty. */
  const niesledzone = () => (D?.automaty || []).filter(a => a.zrodlo === 'cron' && a.sledzony === false);

  function rysujPrzycisk() {
    const n = niesledzone().length;
    pasek.hidden = !n;
    const html = n ? `<button type="button" id="sledz-wszystkie" data-tip="${esc(N('sledz_wszystkie_tip'))}">${esc(N('sledz_wszystkie_przycisk', { n }))}</button>` : '';
    if (pasek.dataset.html !== html) { pasek.dataset.html = html; pasek.innerHTML = html; }
  }

  const pozycje = lista => lista.map(p => `<li>${esc(p.nazwa)}${p.powod ? `<span class="powod">${esc(p.powod)}</span>` : ''}</li>`).join('');
  const sekcja = (klucz, lista, id) => (lista.length ? `<p>${esc(N(klucz))}</p><ul class="lista-usun" id="${id}">${pozycje(lista)}</ul>` : '');
  function rama(tresc, stopka) {
    tlo.innerHTML = `<div class="okno okno-usun okno-sledzenie" role="dialog" aria-modal="true" aria-labelledby="tytul-sledz-wszystkie">
      <h3 id="tytul-sledz-wszystkie">${esc(N('sledz_wszystkie_tytul'))}</h3>${tresc}
      <div class="ostrzezenie" id="sledz-wszystkie-blad" role="alert" hidden></div>
      <div class="stopka-okna">${stopka}</div></div>`;
    tlo.classList.add('otwarte');
    tlo.querySelector('.stopka-okna button')?.focus();
  }
  const guzikZamknij = klucz => `<button type="button" id="sledz-wszystkie-anuluj">${esc(N(klucz))}</button>`;
  function pokazBlad(tekst) {
    const pole = document.getElementById('sledz-wszystkie-blad');
    if (pole) { pole.textContent = tekst; pole.hidden = false; } else { komunikat(tekst); }
  }
  function zamknij() {
    okno = null;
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

  async function otworz() {
    const moje = okno = { komputer: wybranyKomputer(), podglad: null };
    rama(`<p class="cichy">${esc(N('sledz_wszystkie_wczytuje'))}</p>`, guzikZamknij('sledz_wszystkie_anuluj'));
    try {
      moje.podglad = await zapytaj('/api/sledzenie/wszystkie', moje.komputer, { cache: 'no-store' });
    } catch (err) {
      if (okno === moje) pokazBlad(N('sledz_wszystkie_blad', { blad: err?.message ?? err }));
      return;
    }
    if (okno !== moje) return;
    const p = moje.podglad;
    const lista = p.do_przepiecia.length
      ? `<p>${esc(N('sledz_wszystkie_opis'))}</p><ul class="lista-usun" id="sledz-wszystkie-lista">${pozycje(p.do_przepiecia)}</ul>
         <div class="cichy" id="sledz-wszystkie-kopia">${esc(N('sledz_wszystkie_kopia', { katalog: p.katalog_kopii }))}</div>`
      : `<p>${esc(N('sledz_wszystkie_nic'))}</p>`;
    rama(lista + sekcja('sledz_wszystkie_pominiete', p.pominiete, 'sledz-wszystkie-pominiete'),
      guzikZamknij('sledz_wszystkie_anuluj') + (p.do_przepiecia.length
        ? `<button type="button" class="glowny" id="sledz-wszystkie-potwierdz">${esc(N('sledz_wszystkie_potwierdz'))}</button>` : ''));
  }

  async function potwierdz(guzik) {
    const moje = okno;
    if (!moje?.podglad) return;
    const napis = guzik.textContent;
    guzik.disabled = true; guzik.textContent = N('trwa_sledz');
    let wynik;
    try {
      wynik = await zapytaj('/api/sledzenie/wszystkie', moje.komputer, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ id: moje.podglad.do_przepiecia.map(p => p.id) }),
      });
    } catch (err) {
      if (okno === moje) { guzik.disabled = false; guzik.textContent = napis; pokazBlad(N('sledz_wszystkie_blad', { blad: err?.message ?? err })); }
      return;
    }
    const zdanie = odmiana(wynik.sledzone.length, 'sledz_wszystkie_wynik');
    const pominiete = [...moje.podglad.pominiete, ...wynik.pominiete];
    if (typeof window.odswiez === 'function') window.odswiez();
    if (okno !== moje) { komunikat(zdanie); return; }
    if (!pominiete.length && !wynik.bledy.length) { zamknij(); komunikat(zdanie); return; }
    rama(`<p class="wynik-sledzenia" id="sledz-wszystkie-wynik">${esc(zdanie)}</p>`
      + sekcja('sledz_wszystkie_pominiete', pominiete, 'sledz-wszystkie-pominiete')
      + sekcja('sledz_wszystkie_bledy', wynik.bledy, 'sledz-wszystkie-bledy'), guzikZamknij('sledz_wszystkie_zamknij'));
  }

  document.addEventListener('click', e => {
    const t = e.target;
    if (t.closest('#sledz-wszystkie')) { otworz(); return; }
    if (t === tlo || t.closest('#sledz-wszystkie-anuluj')) { zamknij(); return; }
    const guzik = t.closest('#sledz-wszystkie-potwierdz');
    if (guzik) potwierdz(guzik);
  });
  document.addEventListener('keydown', e => { if (e.key === 'Escape' && okno) zamknij(); });
  window.addEventListener('pulsator:narysowano', rysujPrzycisk);
})();
