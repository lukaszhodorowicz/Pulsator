/* Pulsator: przełącznik komputerów w nagłówku (GET /api/komputery), linia odczytu zdalnego komputera,
   okno »Dodaj komputer« z postępem instalacji, »Zaktualizuj« i »Usuń z panelu«. Napisy z pl.json. */
'use strict';
(() => {
  const ODSWIEZANIE_LISTY_MS = 30000, ODPYTYWANIE_PRACY_MS = 400;
  let KOMPUTERY = [];
  /* Praca, której postęp pokazuje okno: { numer, tryb: 'dodaj' | 'aktualizacja', nazwa }. */
  let pracaOkna = null;

  const tlo = () => $('tlo-komputer');
  const glowny = () => KOMPUTERY.find(k => k.glowny) || null;
  const wpisWybranego = () => {
    const k = wybranyKomputer();
    return k ? KOMPUTERY.find(x => x.nazwa === k) || null : glowny();
  };
  const czyZdalnyWybrany = () => { const k = wybranyKomputer(); return !!k && !KOMPUTERY.find(x => x.nazwa === k)?.glowny; };

  /* Kropka stanu: połączony, brak połączenia albo danych (nie_zbiera: powód w k.blad), starsza wersja
     albo czeka na pierwszy odczyt. */
  function stanKomputera(k) {
    if (!k || k.glowny) return 'polaczony';
    if (k.blad) return 'brak';
    if (k.commit && !k.aktualny) return 'starszy';
    if (!k.ostatni_odczyt) return 'czeka';
    return 'polaczony';
  }
  function opisStanu(k) {
    const s = stanKomputera(k);
    if (s === 'brak' && k.nie_zbiera) return k.blad;
    if (s === 'brak') return k.ostatni_odczyt ? N('komputer_stan_brak', { godzina: odKiedy(k.ostatni_odczyt) }) : N('komputer_stan_brak_nigdy');
    if (s === 'starszy') return N('komputer_stan_starszy', { tam: k.commit, tutaj: glowny()?.commit || '?' });
    if (s === 'czeka') return N('komputer_stan_czeka');
    return N('komputer_stan_polaczony');
  }

  function rysujKropke() {
    const k = wpisWybranego();
    $('kropka-maszyny').className = 'kropka k-' + stanKomputera(k);
  }
  function pozycja(k) {
    const wybrany = wybranyKomputer();
    const aktywny = k.glowny ? !wybrany || wybrany === k.nazwa : k.nazwa === wybrany;
    const przyciski = k.glowny ? '' :
      (stanKomputera(k) === 'starszy' || (k.commit && !k.aktualny) || k.usluga_nie_dziala
        ? `<button type="button" class="komputer-akcja zaktualizuj" data-zaktualizuj="${esc(k.nazwa)}" data-tip="${esc(N(k.usluga_nie_dziala && k.aktualny ? 'komputer_przycisk_napraw_tip' : 'komputer_przycisk_zaktualizuj_tip'))}">${esc(N('komputer_przycisk_zaktualizuj'))}</button>` : '') +
      `<button type="button" class="komputer-akcja usun" data-usun-komputer="${esc(k.nazwa)}">${esc(N('komputer_przycisk_usun'))}</button>`;
    const opis = [k.system, opisStanu(k)].filter(Boolean).join(' · ');
    const tip = k.blad ? N('odczyt_blad_tip', { blad: k.blad }) : k.adres || '';
    return `<div class="komputer-poz${aktywny ? ' wybrany' : ''}" role="option" aria-selected="${aktywny}" tabindex="0" data-komputer="${esc(k.glowny ? '' : k.nazwa)}"${tip ? ` data-tip="${esc(tip)}"` : ''}>
      <span class="kropka k-${stanKomputera(k)}"></span>
      <span class="komputer-opis"><b>${esc(k.nazwa)}</b>${k.glowny ? ` <span class="cichy">· ${esc(N('komputer_glowny'))}</span>` : ''}<span class="komputer-stan">${esc(opis)}</span></span>
      <span class="komputer-przyciski">${przyciski}</span>
    </div>`;
  }
  function rysujListe() {
    $('lista-komputerow').innerHTML = `<h2>${esc(N('komputery_lista'))}</h2><div role="listbox" aria-label="${esc(N('komputery_lista'))}">${KOMPUTERY.map(pozycja).join('')}</div>` +
      `<button type="button" class="dodaj-komputer" id="dodaj-komputer">${esc(N('komputer_dodaj_przycisk'))}</button>`;
  }
  function pokazListe(widac) {
    $('lista-komputerow').hidden = !widac;
    $('przelacznik-komputerow').setAttribute('aria-expanded', String(widac));
    if (widac) rysujListe();
  }

  async function pobierzKomputery() {
    const odp = await fetch('/api/komputery', { cache: 'no-store' }).catch(() => null);
    if (!odp || !odp.ok) return;
    KOMPUTERY = (await odp.json()).komputery || [];
    rysujKropke();
    rysujPasekOdczytu();
    if (!$('lista-komputerow').hidden) rysujListe();
  }

  /* „sprzed 40 s” liczone zegarem panelu (teraz_panelu), bo migawka niesie czas tamtego odczytu. */
  function ileTemu(t) {
    const terazMs = D.teraz_panelu ? new Date(D.teraz_panelu).getTime() + (Date.now() - START) : teraz();
    const s = Math.max(0, Math.round((terazMs - new Date(t).getTime()) / 1000));
    if (s < 60) return N('czas_s', { n: s });
    if (s < 3600) return N('czas_min', { n: Math.floor(s / 60) });
    return N('czas_godz', { n: Math.floor(s / 3600) });
  }
  function rysujPasekOdczytu() {
    const p = $('pasek-odczytu'), k = wybranyKomputer();
    if (!k || !D || !('odczyt' in D) || !czyZdalnyWybrany()) { p.hidden = true; return; }
    let tekst;
    if (D.blad && D.nie_zbiera) tekst = D.blad;
    else if (D.blad) tekst = D.odczyt ? N('odczyt_blad', { komputer: k, godzina: odKiedy(D.odczyt) }) : N('odczyt_blad_bez_odczytu', { komputer: k, blad: D.blad });
    else tekst = D.odczyt ? N('odczyt_sprzed', { czas: ileTemu(D.odczyt) }) : N('odczyt_czeka', { komputer: k });
    if (p.textContent !== tekst) p.textContent = tekst;
    p.classList.toggle('blad', !!D.blad);
    if (D.blad) p.dataset.tip = N('odczyt_blad_tip', { blad: D.blad }); else delete p.dataset.tip;
    p.hidden = false;
  }

  /* Wybór z listy przełącza kafle, oś doby, grupy, dzwonek i szczegóły na ten komputer. */
  async function wybierz(nazwa) {
    pokazListe(false);
    const cel = nazwa || null;
    if (cel === wybranyKomputer()) return;
    wybierzKomputer(cel);
    window.zamknijSzuflade?.();
    rysujKropke();
    $('pasek-odczytu').hidden = true;
    odswiezTrwanie();
    await odswiez();
  }

  function oknoPracy(tytul, gornaCzesc, przycisk) {
    tlo().innerHTML = `<div class="okno okno-komputer" role="dialog" aria-modal="true" aria-labelledby="tytul-komputer">
      <h3 id="tytul-komputer">${esc(tytul)}</h3>
      ${gornaCzesc}
      <ol class="postep-komputera" id="postep-komputera" aria-live="polite" hidden></ol>
      <div class="ostrzezenie" id="blad-komputera" role="alert" hidden></div>
      <div class="stopka-okna">
        <button type="button" id="komputer-zamknij">${esc(N('komputer_okno_anuluj'))}</button>
        <button type="button" class="glowny" id="komputer-start">${esc(przycisk)}</button>
      </div>
    </div>`;
    tlo().classList.add('otwarte');
  }
  function otworzDodawanie() {
    pokazListe(false);
    pracaOkna = null;
    oknoPracy(N('komputer_dodaj_tytul'), `
      <p class="cichy">${esc(N('komputer_dodaj_opis'))}</p>
      <p class="klucz-ssh">${esc(N('komputer_dodaj_klucz'))}</p>
      <label class="pole-adresu" for="adres-komputera"><b>${esc(N('komputer_dodaj_adres'))}</b></label>
      <input id="adres-komputera" class="adres-komputera" type="text" autocomplete="off" autocapitalize="off" spellcheck="false" placeholder="${esc(N('komputer_dodaj_przyklad'))}" aria-describedby="podpowiedz-adresu">
      <div class="cichy podpowiedz-adresu" id="podpowiedz-adresu">${esc(N('komputer_dodaj_podpowiedz'))}</div>
      <label class="pole-adresu" for="nazwa-komputera"><b>${esc(N('komputer_dodaj_nazwa'))}</b></label>
      <input id="nazwa-komputera" class="adres-komputera nazwa-komputera" type="text" autocomplete="off" spellcheck="false" placeholder="${esc(N('komputer_dodaj_nazwa_przyklad'))}" aria-describedby="podpowiedz-nazwy">
      <div class="cichy podpowiedz-adresu" id="podpowiedz-nazwy">${esc(N('komputer_dodaj_nazwa_podpowiedz'))}</div>`, N('komputer_dodaj_zainstaluj'));
    $('komputer-start').dataset.tryb = 'dodaj';
    $('adres-komputera').focus();
  }
  /* Placeholder pola nazwy: nazwa, którą komputer dostanie przy pustym polu (znana z listy albo z adresu). */
  function podpowiedzNazwe() {
    const adres = $('adres-komputera').value.trim();
    const znany = KOMPUTERY.find(k => !k.glowny && k.adres === adres);
    $('nazwa-komputera').placeholder = adres ? (znany ? znany.nazwa : adres.slice(adres.lastIndexOf('@') + 1)) : N('komputer_dodaj_nazwa_przyklad');
  }
  function otworzAktualizacje(nazwa) {
    pokazListe(false);
    pracaOkna = null;
    oknoPracy(N('komputer_aktualizacja_tytul', { nazwa }), '', N('komputer_przycisk_zaktualizuj'));
    $('komputer-start').dataset.tryb = 'aktualizacja';
    $('komputer-start').dataset.nazwa = nazwa;
    zacznij();
  }
  function zamknijOkno() {
    pracaOkna = null;
    tlo().classList.remove('otwarte');
    tlo().innerHTML = '';
    pobierzKomputery();
  }

  function pokazBlad(tekst) {
    const b = $('blad-komputera'); if (!b) return;
    b.textContent = tekst || ''; b.hidden = !tekst;
  }
  function wTrakcie(trwa) {
    const start = $('komputer-start');
    if (start) { start.disabled = trwa; start.textContent = trwa ? N('komputer_dodaj_trwa') : start.dataset.tryb === 'dodaj' ? N('komputer_dodaj_zainstaluj') : N('komputer_przycisk_zaktualizuj'); }
    blokujPola(trwa);
  }
  function blokujPola(blokada) {
    for (const id of ['adres-komputera', 'nazwa-komputera']) { const pole = $(id); if (pole) pole.disabled = blokada; }
  }
  function rysujPostep(linie) {
    const ol = $('postep-komputera'); if (!ol) return;
    ol.hidden = !linie.length;
    ol.innerHTML = linie.map(l => `<li>${esc(l)}</li>`).join('');
    ol.scrollTop = ol.scrollHeight;
  }

  async function zacznij() {
    const start = $('komputer-start'); if (!start || start.disabled) return;
    const tryb = start.dataset.tryb;
    pokazBlad(null);
    let odp;
    if (tryb === 'dodaj') {
      const adres = $('adres-komputera').value.trim();
      if (!adres) { pokazBlad(N('komputer_dodaj_puste')); return; }
      wTrakcie(true);
      rysujPostep([]);
      odp = await fetch('/api/komputery', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ adres, nazwa: $('nazwa-komputera').value.trim() }) }).catch(() => null);
    } else {
      wTrakcie(true);
      rysujPostep([]);
      odp = await fetch(`/api/komputery/${encodeURIComponent(start.dataset.nazwa)}/zaktualizuj`, { method: 'POST' }).catch(() => null);
    }
    const dane = odp ? await odp.json().catch(() => ({})) : {};
    if (!odp || !odp.ok) { koniecZBledem(dane.blad || N('komputer_okno_blad_polaczenia'), dane.pole); return; }
    const praca = { numer: dane.praca, tryb, nazwa: start.dataset.nazwa || null };
    pracaOkna = praca;
    rysujPostep(dane.linie || []);
    sledzPrace(praca);
  }
  /* Postęp z GET /api/komputery/praca/{numer} co chwilę, aż praca się skończy albo okno zniknie. */
  async function sledzPrace(praca) {
    while (pracaOkna === praca) {
      await new Promise(r => setTimeout(r, ODPYTYWANIE_PRACY_MS));
      if (pracaOkna !== praca) return;
      const odp = await fetch('/api/komputery/praca/' + encodeURIComponent(praca.numer), { cache: 'no-store' }).catch(() => null);
      if (pracaOkna !== praca) return;
      if (!odp) continue;
      const dane = await odp.json().catch(() => ({}));
      if (!odp.ok) { koniecZBledem(dane.blad || N('komputer_okno_blad_polaczenia')); return; }
      rysujPostep(dane.linie || []);
      if (dane.koniec) { await zakonczPrace(praca, dane); return; }
    }
  }
  /* `pole` to pole okna, którego dotyczy błąd (np. nazwa): po odblokowaniu wraca do niego kursor. */
  function koniecZBledem(tekst, pole) {
    pracaOkna = null;
    wTrakcie(false);
    pokazBlad(tekst);
    if (pole === 'nazwa') $('nazwa-komputera')?.focus();
  }
  async function zakonczPrace(praca, dane) {
    if (dane.blad) { koniecZBledem(dane.blad); return; }
    pracaOkna = null;
    const nazwa = dane.komputer || praca.nazwa;
    const ol = $('postep-komputera');
    if (ol) ol.insertAdjacentHTML('beforeend', `<li class="gotowe">${esc(N(praca.tryb === 'dodaj' ? 'komputer_okno_gotowe' : 'komputer_okno_gotowe_aktualizacja', { nazwa }))}</li>`);
    const start = $('komputer-start'), zamknij = $('komputer-zamknij');
    if (start) start.remove();
    blokujPola(true);
    if (zamknij) { zamknij.textContent = N('komputer_okno_zamknij'); zamknij.className = 'glowny'; zamknij.focus(); }
    await pobierzKomputery();
    if (praca.tryb === 'dodaj') await wybierz(nazwa);
    else if (nazwa === wybranyKomputer()) await odswiez();
  }

  function otworzUsuwanie(nazwa) {
    pokazListe(false);
    pracaOkna = null;
    tlo().innerHTML = `<div class="okno okno-usun" role="dialog" aria-modal="true" aria-labelledby="tytul-usun-komputer">
      <h3 id="tytul-usun-komputer">${esc(N('komputer_usun_tytul', { nazwa }))}</h3>
      <p>${esc(N('komputer_usun_opis'))}</p>
      <div class="ostrzezenie" id="blad-komputera" role="alert" hidden></div>
      <div class="stopka-okna">
        <button type="button" id="komputer-zamknij">${esc(N('komputer_okno_anuluj'))}</button>
        <button type="button" class="usun-na-stale" id="usun-komputer-potwierdz" data-nazwa="${esc(nazwa)}">${esc(N('komputer_usun_potwierdz'))}</button>
      </div>
    </div>`;
    tlo().classList.add('otwarte');
    $('komputer-zamknij').focus();
  }
  async function usunKomputer(guzik) {
    const nazwa = guzik.dataset.nazwa;
    guzik.disabled = true;
    const odp = await fetch(`/api/komputery/${encodeURIComponent(nazwa)}/usun`, { method: 'POST' }).catch(() => null);
    const dane = odp ? await odp.json().catch(() => ({})) : {};
    if (!odp || !odp.ok) {
      guzik.disabled = false;
      pokazBlad(N('komputer_usun_blad', { nazwa, blad: dane.blad || N('komputer_okno_blad_polaczenia') }));
      return;
    }
    zamknijOkno();
    komunikat(N('komputer_usuniety_panel', { nazwa }));
    if (wybranyKomputer() === nazwa) await wybierz(null);
    await pobierzKomputery();
  }

  document.addEventListener('click', e => {
    const t = e.target;
    if (t.closest('#przelacznik-komputerow')) { pokazListe($('lista-komputerow').hidden); return; }
    if (t.closest('#dodaj-komputer')) { otworzDodawanie(); return; }
    const z = t.closest('[data-zaktualizuj]'); if (z) { otworzAktualizacje(z.dataset.zaktualizuj); return; }
    const u = t.closest('[data-usun-komputer]'); if (u) { otworzUsuwanie(u.dataset.usunKomputer); return; }
    const poz = t.closest('.komputer-poz'); if (poz) { wybierz(poz.dataset.komputer); return; }
    if (!t.closest('#lista-komputerow')) pokazListe(false);
    if (t.closest('#komputer-start')) { zacznij(); return; }
    if (t.closest('#usun-komputer-potwierdz')) { usunKomputer(t.closest('#usun-komputer-potwierdz')); return; }
    if (t.closest('#komputer-zamknij') || t.id === 'tlo-komputer') zamknijOkno();
  });
  document.addEventListener('keydown', e => {
    if (e.key === 'Enter' && (e.target.id === 'adres-komputera' || e.target.id === 'nazwa-komputera')) { zacznij(); return; }
    if (e.key === 'Enter' && e.target.classList?.contains('komputer-poz')) { wybierz(e.target.dataset.komputer); return; }
    if (e.key !== 'Escape') return;
    if (tlo().classList.contains('otwarte')) zamknijOkno();
    else if (!$('lista-komputerow').hidden) pokazListe(false);
  });
  document.addEventListener('input', e => { if (e.target.id === 'adres-komputera') podpowiedzNazwe(); });
  window.addEventListener('pulsator:narysowano', () => { rysujKropke(); rysujPasekOdczytu(); });

  pobierzKomputery();
  setInterval(pobierzKomputery, ODSWIEZANIE_LISTY_MS);
  setInterval(() => { if (D && wybranyKomputer()) rysujPasekOdczytu(); }, 1000);
  window.wybierzKomputerPanelu = wybierz;
})();
