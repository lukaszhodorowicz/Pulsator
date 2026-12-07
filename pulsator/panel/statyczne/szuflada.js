// Szuflada szczegółów automatu: dane z GET /api/automat/{id}, napisy z /api/napisy (pl.json).
// Otwiera ją klik w element z data-otworz albo w .wiersz[data-id], adres #automat=<id>
// albo wywołanie window.otworzSzuflade(id).
(() => {
  let N = {};
  const gotoweNapisy = fetch('/api/napisy').then(o => o.json()).then(n => {
    N = n;
    if (!Object.keys(NAPISY).length) NAPISY = n;
  });
  let biezacy = null, zaladowane = 0, numerOtwarcia = 0, kontroler = null;
  const PORCJA_WIECEJ = 50;

  const KOLORY = { ok: 'var(--ok)', blad: 'var(--blad)', pominiety: 'var(--pominiety)' };
  const POZIOMY = ['auto', 'dontAsk', 'acceptEdits', 'bypassPermissions'];
  // Godziny w strefie komputera z odpowiedzi /api/automat (formatWStrefie z narzedzia.js).
  let fGodz, fData, aktualnaStrefa = undefined;
  function ustawStrefe(strefa) {
    const cel = strefa || null;
    if (cel === aktualnaStrefa && fGodz) return;
    aktualnaStrefa = cel;
    fGodz = formatWStrefie('pl-PL', { hour: '2-digit', minute: '2-digit' }, cel);
    fData = formatWStrefie('pl-PL', { day: 'numeric', month: 'numeric', hour: '2-digit', minute: '2-digit' }, cel);
  }
  ustawStrefe(null);

  const el = () => document.getElementById('szuflada');
  const tloUsun = () => document.getElementById('tlo-usun');
  const wstaw = (wzor, wartosci) => String(wzor ?? '').replace(/\{(\w+)\}/g, (_, k) => wartosci[k] ?? '');
  const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));

  function kiedyTemu(t) {
    const ms = new Date(t).getTime(), r = (Date.now() - ms) / 60000;
    if (r < 1) return N.czas_przed_chwila;
    if (r < 60) return wstaw(N.czas_min_temu, { n: Math.round(r) });
    if (r < 60 * 12) return wstaw(N.czas_godz_temu, { n: Math.round(r / 60) });
    return fData.format(ms);
  }
  function czasTrwania(s) {
    if (s == null) return N.brak_wartosci;
    if (s < 60) return wstaw(N.czas_s, { n: (Math.round(s * 10) / 10).toString().replace('.', ',') });
    return wstaw(N.czas_min, { n: Math.round(s / 60) });
  }
  function procent(p) {
    if (p == null) return '?';
    return (p >= 99.95 ? '100' : p.toFixed(1).replace('.', ',')) + '%';
  }
  const slowoWyniku = w => N['wynik_' + w] ?? w;
  const slowoStanu = s => N['stan_' + s] ?? s;
  // Ikona z zestawu SVG w narzedzia.js; podpowiedź to słowo stanu albo wyniku przebiegu.
  function ikona(stan, maly) {
    return maly ? ikonaStanu(stan, slowoWyniku(stan), 'title', ' maly') : ikonaStanu(stan, slowoStanu(stan), 'title', ' glowny-stan');
  }

  function wykres(przebiegi) {
    const seria = przebiegi.slice(0, 30).reverse();
    const maks = Math.max(1, ...seria.map(x => x.czas_s || 0));
    const sz = 100 / 30;
    return seria.map((x, i) => {
      const wys = x.wynik === 'pominiety' ? 25 : x.czas_s == null ? 100 : Math.max(4, 100 * x.czas_s / maks);
      const kolor = KOLORY[kolorStanu(x.wynik)] ?? 'var(--szary)';
      const czas = x.wynik === 'pominiety' ? '' : ' ' + czasTrwania(x.czas_s);
      return `<rect x="${(30 - seria.length + i) * sz + 0.3}%" y="${100 - wys}%" width="${sz - 0.6}%" height="${wys}%" fill="${kolor}" rx="1.5">` +
        `<title>${fGodz.format(new Date(x.t))} ${esc(slowoWyniku(x.wynik))}${czas}</title></rect>`;
    }).join('');
  }

  function lista(przebiegi) {
    if (!przebiegi.length) return `<li><span></span><span>${esc(N.szuflada_bez_przebiegow)}</span><span></span></li>`;
    return przebiegi.map(x => `<li>${ikona(x.wynik, true)}<span>${esc(kiedyTemu(x.t))} · ${esc(slowoWyniku(x.wynik))}` +
      `${x.powod && x.wynik !== 'pominiety' ? `<br><span class="powod">${esc(x.powod)}</span>` : ''}</span>` +
      `<span class="kiedy-z">${x.wynik === 'pominiety' ? N.brak_wartosci : czasTrwania(x.czas_s)}</span></li>`).join('');
  }

  function przyciski(a) {
    const p = a.przyciski, b = [];
    if (p.uruchom) b.push(`<button class="glowny" data-akcja="uruchom">${esc(N.przycisk_uruchom)}</button>`);
    if (p.wstrzymaj) b.push(`<button data-akcja="wstrzymaj">${esc(N.przycisk_wstrzymaj)}</button>`);
    if (p.wznow) b.push(`<button data-akcja="wznow">${esc(N.przycisk_wznow)}</button>`);
    if (p.usun) b.push(`<button class="usun" data-usun>${esc(N.przycisk_usun)}</button>`);
    if (p.sledz) b.push(`<button data-akcja="sledz">${esc(N.przycisk_sledz)}</button>`);
    if (p.przestan_sledzic) b.push(`<div class="sledzenie-pasek"><span class="plakietka-sledzony" data-tip="${esc(N.sledzony_tip)}">${esc(N.sledzony_plakietka)}</span><button type="button" data-przestan-sledzic>${esc(N.przycisk_przestan_sledzic)}</button></div>`);
    if (p.poziom_zgody) b.push(`<button data-zgoda class="${p.zgoda_wyrozniona ? 'wyrozniony' : ''}">${esc(N.przycisk_poziom_zgody)}</button>`);
    if (p.sledz) b.push(`<div class="sledzenie-opis cichy">${esc(N.sledz_opis)}</div>`);
    return b.join('');
  }

  function formularzZgody(a) {
    const opcje = POZIOMY.map(z => `<option value="${z}" ${z === a.poziom_zgody ? 'selected' : ''}>${esc(N['zgoda_' + z] ?? z)}</option>`).join('');
    return `<div class="zgoda" id="zgoda" hidden><label>${esc(N.zgoda_etykieta)} <select id="zgoda-poziom">${opcje}</select></label>` +
      `<div class="ostrzezenie" id="zgoda-ostrzezenie" ${a.poziom_zgody === 'bypassPermissions' ? '' : 'hidden'}>${esc(N.zgoda_ostrzezenie_bypass)}</div>` +
      `<button class="glowny" data-akcja="poziom-zgody">${esc(N.zgoda_zapisz)}</button></div>`;
  }

  function opisRodzaju(a) {
    if (a.skill) return N.rodzaj_skill;
    return N['rodzaj_' + a.zrodlo] ?? a.zrodlo;
  }

  function rysuj(a) {
    ustawStrefe(a.strefa);
    const l = a.liczby7, t = a.techniczne;
    const kody = [t.polecenie, t.wzor && wstaw(N.szuflada_wzor_crona, { wzor: t.wzor }), t.opis_systemu].filter(Boolean);
    el().innerHTML = `
      <button class="zamknij" id="zamknij" aria-label="${esc(N.zamknij)}">×</button>
      ${ikona(a.stan)}
      <h3>${esc(a.nazwa)}</h3>
      ${a.opis && a.opis !== a.nazwa ? `<div class="opis-pelny">${esc(a.opis)}</div>` : ''}
      <div class="cichy">${esc(a.grupa)} · ${esc(a.kiedy)} · ${esc(opisRodzaju(a))}${a.wstrzymany ? ` · <span class="wstrzymany-z">${svgIkony('pauza')} ${esc(N.szuflada_wstrzymany)}</span>` : ''}</div>
      <div class="przyciski">${przyciski(a)}</div>
      ${a.przyciski.zgoda_wyrozniona ? `<div class="ostrzezenie">${esc(N.zgoda_podpowiedz)}</div>` : ''}
      ${a.przyciski.poziom_zgody ? formularzZgody(a) : ''}
      <div class="liczby">
        <div><b>${l.razem}</b><span>${esc(N.szuflada_przebiegow7)}</span></div>
        <div><b>${procent(l.procent)}</b><span>${esc(l.procent == null && a.zrodlo === 'cron' ? N.szuflada_udanych_cron : N.szuflada_udanych)}</span></div>
        <div><b>${l.sredni_s == null ? '?' : czasTrwania(l.sredni_s)}</b><span>${esc(N.szuflada_srednio)}</span></div>
      </div>
      <b>${esc(N.szuflada_wykres)}${a.przebiegi.some(x => x.czas_s != null) ? ' ' + esc(N.szuflada_wykres_wysokosc) : ''}</b>
      <svg class="wykres" preserveAspectRatio="none">${wykres(a.przebiegi)}</svg>
      <div class="os-wykresu"><span>${esc(N.szuflada_starsze)}</span><span>${esc(N.szuflada_najnowszy)}</span></div>
      <b>${esc(N.szuflada_nastepny)}</b> ${esc(kiedyZa(a.nastepny, a.teraz ? new Date(a.teraz).getTime() : teraz(), a.strefa))}
      <ul class="lista-p" id="lista-przebiegow">${lista(a.przebiegi)}</ul>
      ${a.ma_wiecej ? `<button class="pokaz-wiecej" data-wiecej>${esc(N.szuflada_pokaz_wiecej)}</button>` : ''}
      <details><summary>${esc(N.szuflada_techniczne)}</summary>
        ${kody.map(k => `<code>${esc(k)}</code>`).join('')}
        <div class="cichy">${esc(wstaw(N.szuflada_techniczne_opis, { id: a.id, zrodlo: a.zrodlo, maszyna: t.maszyna, zgoda: a.poziom_zgody }))}</div>
        ${a.koniec_wydruku ? `<b>${esc(N.szuflada_koniec_wydruku)}</b><pre>${esc(a.koniec_wydruku)}</pre>` : ''}
      </details>`;
  }

  function komunikat(t) {
    const k = document.getElementById('komunikat');
    if (!k) return;
    k.textContent = t; k.style.display = 'block';
    clearTimeout(k._t); k._t = setTimeout(() => { k.style.display = 'none'; }, 3000);
  }

  async function otworzSzuflade(id) {
    const moj = ++numerOtwarcia;
    if (kontroler) kontroler.abort();
    kontroler = new AbortController();
    await gotoweNapisy;
    let odp;
    let dane;
    try {
      odp = await fetch(adresZKomputerem('/api/automat/' + encodeURIComponent(id)), { signal: kontroler.signal });
      dane = await odp.json();
    } catch (err) {
      if (err?.name !== 'AbortError' && moj === numerOtwarcia) komunikat(N.szczegoly_blad_polaczenia);
      return;
    }
    if (moj !== numerOtwarcia) return;
    if (!odp.ok) { komunikat(dane.blad ?? N.akcja_blad); return; }
    biezacy = dane;
    zaladowane = dane.przebiegi.length;
    rysuj(dane);
    el().classList.add('otwarta');
    document.getElementById('zamknij').focus();
  }

  async function doladujWiecej(przycisk) {
    if (!biezacy || przycisk.disabled) return;
    const id = biezacy.id, moj = numerOtwarcia;
    przycisk.disabled = true;
    try {
      const url = adresZKomputerem(`/api/automat/${encodeURIComponent(id)}?pomin=${zaladowane}&limit=${PORCJA_WIECEJ}`);
      const odp = await fetch(url);
      if (!odp.ok || moj !== numerOtwarcia) return;
      const dane = await odp.json();
      if (moj !== numerOtwarcia) return;
      const ul = document.getElementById('lista-przebiegow');
      if (ul && dane.przebiegi.length) {
        ul.insertAdjacentHTML('beforeend', lista(dane.przebiegi));
        zaladowane += dane.przebiegi.length;
      }
      if (!dane.ma_wiecej || !dane.przebiegi.length) przycisk.remove();
      else przycisk.disabled = false;
    } catch {
      przycisk.disabled = false;
    }
  }

  function zamknijPotwierdzenie() {
    const t = tloUsun();
    if (t) { t.classList.remove('otwarte'); t.innerHTML = ''; }
  }

  function otworzPotwierdzenie() {
    const t = tloUsun();
    if (!biezacy || !t) { brakAutomatu(); return; }
    const a = biezacy;
    const pozycje = Array.isArray(a.do_usuniecia) ? a.do_usuniecia : [];
    t.innerHTML = `
      <div class="okno okno-usun" role="dialog" aria-modal="true" aria-labelledby="tytul-usun">
        <h3 id="tytul-usun">${esc(wstaw(N.usun_tytul, { nazwa: a.nazwa }))}</h3>
        <p>${esc(N.usun_opis)}</p>
        <ul class="lista-usun">${pozycje.map(x => `<li>${esc(x)}</li>`).join('')}</ul>
        <div class="cichy">${esc(N.usun_kopia_info)}</div>
        <div class="ostrzezenie" id="usun-blad" role="alert" hidden></div>
        <div class="stopka-okna">
          <button type="button" id="usun-anuluj">${esc(N.usun_anuluj)}</button>
          <button type="button" class="usun-na-stale" id="usun-potwierdz">${esc(N.przycisk_usun_na_stale)}</button>
        </div>
      </div>`;
    t.classList.add('otwarte');
    document.getElementById('usun-anuluj')?.focus();
  }

  // Okno albo przycisk bez wybranego automatu: zamknięcie z komunikatem, nigdy ciche wyjście.
  function brakAutomatu() {
    zamknij();
    komunikat(N.akcja_brak_automatu);
  }

  // POST akcji automatu: null po sukcesie albo tekst błędu (odpowiedź z błędem, brak połączenia).
  async function wyslijAkcje(a, nazwa, opcje = {}) {
    let odp;
    try {
      odp = await fetch(adresZKomputerem(`/api/automat/${encodeURIComponent(a.id)}/${nazwa}`), { method: 'POST', ...opcje });
    } catch {
      return wstaw(N.akcja_blad_polaczenia, { nazwa: a.nazwa });
    }
    if (odp.status === 501) return wstaw(N.akcja_niegotowa, { nazwa: a.nazwa });
    if (odp.ok) return null;
    const dane = await odp.json().catch(() => ({}));
    return wstaw(N.akcja_blad, { nazwa: a.nazwa, blad: dane.blad ?? odp.status });
  }

  // Przycisk na czas pracy jest wyłączony i pokazuje napis „w trakcie”; praca zwraca tekst błędu
  // albo null. Błąd i każdy wyjątek trafiają do pokazBlad, a przycisk wraca do stanu sprzed kliknięcia.
  async function zPrzyciskiem(guzik, wTrakcie, a, pokazBlad, praca) {
    const napis = guzik ? guzik.textContent : '';
    if (guzik) { guzik.disabled = true; guzik.textContent = wTrakcie ?? napis; }
    let blad;
    try {
      blad = await praca();
    } catch (err) {
      blad = wstaw(N.akcja_blad, { nazwa: a.nazwa, blad: err?.message ?? err });
    }
    if (guzik) { guzik.disabled = false; guzik.textContent = napis; }
    if (blad != null) pokazBlad(blad);
  }

  // Potwierdzenie w oknie: błąd pokazuje się w oknie (pole `idBledu`), a gdy okna już nie ma, w komunikacie.
  async function potwierdz(idGuzika, idBledu, wTrakcie, praca) {
    if (!biezacy) { brakAutomatu(); return; }
    const a = biezacy;
    const guzik = document.getElementById(idGuzika);
    const pole = document.getElementById(idBledu);
    if (pole) { pole.hidden = true; pole.textContent = ''; }
    const pokazBlad = tekst => {
      if (pole?.isConnected) { pole.textContent = tekst; pole.hidden = false; } else { komunikat(tekst); }
    };
    await zPrzyciskiem(guzik, wTrakcie, a, pokazBlad, () => praca(a));
  }

  function potwierdzUsuniecie() {
    return potwierdz('usun-potwierdz', 'usun-blad', N.trwa_usun, async a => {
      const blad = await wyslijAkcje(a, 'usun');
      if (blad != null) return blad;
      zamknij();
      komunikat(wstaw(N.akcja_ok_usun, { nazwa: a.nazwa }));
      if (typeof window.odswiez === 'function') window.odswiez();
      return null;
    });
  }

  function otworzPotwierdzenieSledzenia() {
    const t = tloUsun();
    if (!biezacy || !t) { brakAutomatu(); return; }
    const a = biezacy;
    t.innerHTML = `
      <div class="okno okno-usun" role="dialog" aria-modal="true" aria-labelledby="tytul-przestan-sledzic">
        <h3 id="tytul-przestan-sledzic">${esc(wstaw(N.przestan_sledzic_tytul, { nazwa: a.nazwa }))}</h3>
        <p>${esc(N.przestan_sledzic_opis)}</p>
        <div class="ostrzezenie" id="przestan-sledzic-blad" role="alert" hidden></div>
        <div class="stopka-okna">
          <button type="button" id="przestan-sledzic-anuluj">${esc(N.przestan_sledzic_anuluj)}</button>
          <button type="button" class="glowny" id="przestan-sledzic-potwierdz">${esc(N.przycisk_przestan_sledzic)}</button>
        </div>
      </div>`;
    t.classList.add('otwarte');
    document.getElementById('przestan-sledzic-anuluj')?.focus();
  }

  function potwierdzPrzestanSledzic() {
    return potwierdz('przestan-sledzic-potwierdz', 'przestan-sledzic-blad', N.trwa_przestan_sledzic, async a => {
      const blad = await wyslijAkcje(a, 'sledz', {
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ wylacz: true }),
      });
      if (blad != null) return blad;
      zamknijPotwierdzenie();
      komunikat(wstaw(N.akcja_ok_przestan_sledzic, { nazwa: a.nazwa }));
      if (typeof window.odswiez === 'function') window.odswiez();
      await otworzSzuflade(a.id);
      return null;
    });
  }

  function zamknij() {
    zamknijPotwierdzenie();
    numerOtwarcia++;
    if (kontroler) { kontroler.abort(); kontroler = null; }
    el()?.classList.remove('otwarta');
    biezacy = null;
    zaladowane = 0;
  }

  async function akcja(nazwa, guzik) {
    if (!biezacy) { brakAutomatu(); return; }
    const a = biezacy;
    const klucz = nazwa.replace('-', '_');
    const opcje = {};
    if (nazwa === 'poziom-zgody') {
      opcje.headers = { 'Content-Type': 'application/json' };
      opcje.body = JSON.stringify({ poziom_zgody: document.getElementById('zgoda-poziom').value });
    }
    await zPrzyciskiem(guzik, N['trwa_' + klucz], a, komunikat, async () => {
      const blad = await wyslijAkcje(a, nazwa, opcje);
      if (blad != null) return blad;
      komunikat(wstaw(N['akcja_ok_' + klucz], { nazwa: a.nazwa }));
      if (typeof window.odswiez === 'function') window.odswiez();
      await otworzSzuflade(a.id);
      return null;
    });
  }

  document.addEventListener('click', e => {
    const t = e.target;
    if (t.id === 'tlo-usun' || t.closest('#usun-anuluj, #przestan-sledzic-anuluj')) { zamknijPotwierdzenie(); return; }
    if (t.closest('#usun-potwierdz')) { potwierdzUsuniecie(); return; }
    if (t.closest('#przestan-sledzic-potwierdz')) { potwierdzPrzestanSledzic(); return; }
    if (t.closest('#tlo-usun')) return;
    if (t.closest('#zamknij')) { zamknij(); return; }
    if (t.closest('#szuflada [data-usun]')) { otworzPotwierdzenie(); return; }
    if (t.closest('#szuflada [data-przestan-sledzic]')) { otworzPotwierdzenieSledzenia(); return; }
    const ak = t.closest('#szuflada [data-akcja]');
    if (ak) { if (!ak.disabled) akcja(ak.dataset.akcja, ak); return; }
    const w = t.closest('#szuflada [data-wiecej]');
    if (w) { doladujWiecej(w); return; }
    if (t.closest('#szuflada [data-zgoda]')) { const f = document.getElementById('zgoda'); f.hidden = !f.hidden; return; }
    if (t.closest('#szuflada')) return;
    const o = t.closest('[data-otworz]');
    if (o) { otworzSzuflade(o.dataset.otworz); return; }
    const wiersz = t.closest('.wiersz[data-id]');
    if (wiersz && !t.closest('.uchwyt, button')) otworzSzuflade(wiersz.dataset.id);
  });
  document.addEventListener('change', e => {
    if (e.target.id === 'zgoda-poziom') document.getElementById('zgoda-ostrzezenie').hidden = e.target.value !== 'bypassPermissions';
  });
  document.addEventListener('keydown', e => {
    if (e.key !== 'Escape') return;
    if (tloUsun()?.classList.contains('otwarte')) { zamknijPotwierdzenie(); return; }
    zamknij();
  });
  const zAdresu = () => { const m = location.hash.match(/^#automat=(.+)$/); if (m) otworzSzuflade(decodeURIComponent(m[1])); };
  window.addEventListener('hashchange', zAdresu);
  zAdresu();
  window.otworzSzuflade = otworzSzuflade;
  window.zamknijSzuflade = zamknij;
})();
