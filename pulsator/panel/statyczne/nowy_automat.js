// Okno nowego automatu ze skilla: skille z GET /api/skille, zapis przez POST /api/automaty.
// Wszystkie napisy z /api/napisy (pl.json); otwiera przycisk #nowy albo window.otworzOknoNowego().
(() => {
  let N = {};
  const gotoweNapisy = fetch('/api/napisy').then(o => o.json()).then(n => { N = n; });
  const DNI = ['pn', 'wt', 'sr', 'cz', 'pt', 'sb', 'nd'];
  const POZIOMY = ['auto', 'dontAsk', 'acceptEdits', 'bypassPermissions'];
  const NOWA_GRUPA = '__nowa__';

  let skille = [];
  let strefa = null;
  let komputerOkna = null;
  let wybranySkill = '';
  let tryb = 'dzien';
  let dniWybrane = new Set(['pn', 'wt', 'sr', 'cz', 'pt']);

  const tlo = () => document.getElementById('tlo-okna');
  const wstaw = (wzor, wartosci) => String(wzor ?? '').replace(/\{(\w+)\}/g, (_, k) => wartosci[k] ?? '');
  const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));

  function ustalKomputer(podany) {
    if (typeof podany === 'string') return podany.trim() || null;
    if (typeof window.wybranyKomputer === 'function') return window.wybranyKomputer() || null;
    return null;
  }

  function adresOkna(sciezka) {
    if (typeof window.adresZKomputerem === 'function') return window.adresZKomputerem(sciezka, komputerOkna);
    if (!komputerOkna) return sciezka;
    return sciezka + (sciezka.includes('?') ? '&' : '?') + 'komputer=' + encodeURIComponent(komputerOkna);
  }

  function komunikat(t) {
    const k = document.getElementById('komunikat');
    if (!k) return;
    k.textContent = t;
    k.style.display = 'block';
    clearTimeout(k._t);
    k._t = setTimeout(() => { k.style.display = 'none'; }, 3000);
  }

  function pokazBlad(t) {
    const b = document.getElementById('nowy-blad');
    if (!b) return;
    b.textContent = t || '';
    b.hidden = !t;
  }

  function rysujSkille(filtr) {
    const kontener = document.getElementById('lista-skilli');
    if (!kontener) return;
    const fraza = (filtr || '').trim().toLowerCase();
    const pasujace = skille.filter(s => !fraza || s.nazwa.toLowerCase().includes(fraza) || (s.opis || '').toLowerCase().includes(fraza));
    if (!pasujace.length) {
      const brak = komputerOkna ? wstaw(N.nowy_brak_skilli_komputer, { komputer: komputerOkna }) : N.nowy_brak_skilli;
      kontener.innerHTML = `<div class="cichy">${esc(brak)}</div>`;
      return;
    }
    if (!wybranySkill || !pasujace.some(s => s.nazwa === wybranySkill)) wybranySkill = pasujace[0].nazwa;
    kontener.innerHTML = pasujace.map(s => `<label><input type="radio" name="skill" value="${esc(s.nazwa)}" ${s.nazwa === wybranySkill ? 'checked' : ''}><b>${esc(s.nazwa)}</b><span>${esc(s.opis)}</span></label>`).join('');
  }

  function rysujPolaKiedy() {
    const kontener = document.getElementById('pola-kiedy');
    if (!kontener) return;
    if (tryb === 'dzien') {
      kontener.innerHTML = `${esc(N.nowy_o_godzinie)} <input type="time" id="nowy-godz" value="07:00">`;
    } else if (tryb === 'co') {
      kontener.innerHTML = `${esc(N.nowy_co_slowo)} <input type="number" id="nowy-co-n" value="30" min="1" max="59" style="width:74px">` +
        ` <select id="nowy-jedn"><option value="min">${esc(N.nowy_jedn_min)}</option><option value="godz">${esc(N.nowy_jedn_godz)}</option></select>`;
    } else {
      const przyciskiDni = DNI.map(d => `<button type="button" data-dzien="${d}" aria-pressed="${dniWybrane.has(d)}">${esc(N['dzien_' + d] ?? d)}</button>`).join('');
      kontener.innerHTML = `<div class="dni">${przyciskiDni}</div> ${esc(N.nowy_o_godzinie)} <input type="time" id="nowy-godz" value="07:00">`;
    }
    podsumuj();
  }

  function opisKiedy() {
    const godz = document.getElementById('nowy-godz')?.value || '07:00';
    if (tryb === 'dzien') return wstaw(N.nowy_kiedy_dzien, { godzina: godz });
    if (tryb === 'co') {
      const n = document.getElementById('nowy-co-n')?.value || '30';
      const j = document.getElementById('nowy-jedn')?.value || 'min';
      return wstaw(j === 'min' ? N.nowy_kiedy_co_min : N.nowy_kiedy_co_godz, { n });
    }
    const nazwy = DNI.filter(d => dniWybrane.has(d)).map(d => N['dzien_' + d] ?? d);
    if (!nazwy.length) return wstaw(N.nowy_kiedy_dni_brak, { godzina: godz });
    return wstaw(N.nowy_kiedy_dni, { dni: nazwy.join(', '), godzina: godz });
  }

  function biezacaGrupa() {
    const wybor = document.getElementById('grupa-nowego')?.value || N.nowy_grupa_domyslna;
    if (wybor === NOWA_GRUPA) return (document.getElementById('nowa-grupa')?.value || '').trim();
    return wybor;
  }

  function podsumuj() {
    const pod = document.getElementById('podsumowanie');
    if (!pod) return;
    const skill = document.querySelector('#tlo-okna input[name=skill]:checked')?.value || wybranySkill || N.brak_wartosci;
    const grupa = biezacaGrupa() || N.brak_wartosci;
    const zgoda = document.getElementById('nowy-zgoda')?.value || 'auto';
    const opisZgody = N['zgoda_' + zgoda] ?? zgoda;
    pod.textContent = wstaw(N.nowy_podsumowanie, {
      skill,
      kiedy: opisKiedy(),
      grupa,
      zgoda: opisZgody,
    });
  }

  function rysujOkno(grupy) {
    const listaGrup = grupy.length ? grupy : [N.nowy_grupa_domyslna];
    const opcjeGrup = listaGrup.map(g => `<option value="${esc(g)}">${esc(g)}</option>`).join('') +
      `<option value="${NOWA_GRUPA}">${esc(N.nowy_grupa_dodaj)}</option>`;
    const opcjeZgody = POZIOMY.map(z => `<option value="${z}" ${z === 'auto' ? 'selected' : ''}>${esc(N['zgoda_' + z] ?? z)}</option>`).join('');
    const tytul = komputerOkna ? wstaw(N.nowy_tytul_komputer, { komputer: komputerOkna }) : N.nowy_tytul;
    tlo().innerHTML = `
      <div class="okno" role="dialog" aria-modal="true" aria-labelledby="tytul-okna">
        <h3 id="tytul-okna">${esc(tytul)}</h3>
        <div class="cichy">${esc(N.nowy_podtytul)}</div>
        <div class="krok">
          <b>${esc(N.nowy_krok_skill)}</b>
          ${skille.length > 6 ? `<input type="search" class="szukaj-skilla" id="szukaj-skilla" placeholder="${esc(N.nowy_szukaj_skilla)}" aria-label="${esc(N.nowy_szukaj_skilla)}">` : ''}
          <div class="skille" id="lista-skilli"></div>
        </div>
        <div class="krok">
          <b>${esc(N.nowy_krok_co)}</b>
          <textarea class="co-pole" id="nowy-co" rows="2" placeholder="${esc(N.nowy_co_podpowiedz)}"></textarea>
        </div>
        <div class="krok">
          <b>${esc(N.nowy_krok_kiedy)}</b>
          <div class="tryby" id="tryby">
            <button type="button" data-tryb="dzien" aria-pressed="true">${esc(N.nowy_tryb_dzien)}</button>
            <button type="button" data-tryb="co" aria-pressed="false">${esc(N.nowy_tryb_co)}</button>
            <button type="button" data-tryb="dni" aria-pressed="false">${esc(N.nowy_tryb_dni)}</button>
          </div>
          <div class="pola" id="pola-kiedy"></div>
          <div class="cichy" id="strefa-pory">${esc(napisStrefy(strefa))}</div>
        </div>
        <div class="krok">
          <b>${esc(N.nowy_krok_grupa)}</b>
          <select id="grupa-nowego">${opcjeGrup}</select>
          <input type="text" class="nowa-grupa" id="nowa-grupa" placeholder="${esc(N.nowy_grupa_podpowiedz)}" hidden>
        </div>
        <div class="krok">
          <b>${esc(N.nowy_krok_zgoda)}</b>
          <select id="nowy-zgoda">${opcjeZgody}</select>
          <div class="ostrzezenie" id="nowy-ostrzezenie-bypass" role="alert" hidden>${esc(N.zgoda_ostrzezenie_bypass)}</div>
        </div>
        <div class="podsumowanie" id="podsumowanie"></div>
        <div class="ostrzezenie" id="nowy-blad" role="alert" hidden></div>
        <div class="stopka-okna">
          <button type="button" id="anuluj">${esc(N.nowy_anuluj)}</button>
          <button type="button" class="glowny" id="dodaj" ${skille.length ? '' : 'disabled'}>${esc(N.nowy_dodaj)}</button>
        </div>
      </div>`;
    rysujSkille('');
    rysujPolaKiedy();
  }

  function zamknijOkno() {
    tlo()?.classList.remove('otwarte');
  }

  async function otworzOknoNowego(komputer) {
    await gotoweNapisy;
    komputerOkna = ustalKomputer(komputer);
    tryb = 'dzien';
    dniWybrane = new Set(['pn', 'wt', 'sr', 'cz', 'pt']);
    wybranySkill = '';
    let odpSkille;
    let odpStan;
    try {
      [odpSkille, odpStan] = await Promise.all([
        fetch(adresOkna('/api/skille')),
        fetch(adresOkna('/api/stan')),
      ]);
    } catch {
      komunikat(N.nowy_blad_ladowania);
      return;
    }
    if (!odpSkille.ok) {
      const blad = await odpSkille.json().catch(() => ({}));
      komunikat(blad.blad || N.nowy_blad_ladowania);
      return;
    }
    const daneSkilli = await odpSkille.json();
    const daneStanu = odpStan.ok ? await odpStan.json() : { grupy: [] };
    skille = Array.isArray(daneSkilli.skille) ? daneSkilli.skille : [];
    const grupy = Array.isArray(daneStanu.grupy) ? daneStanu.grupy : [];
    strefa = daneStanu.strefa ?? null;
    rysujOkno(grupy);
    tlo().classList.add('otwarte');
  }

  function zbudujPore() {
    if (tryb === 'dzien') return { tryb: 'dzien', godzina: document.getElementById('nowy-godz')?.value || '' };
    if (tryb === 'co') {
      return {
        tryb: 'co',
        co: Number.parseInt(document.getElementById('nowy-co-n')?.value || '', 10),
        jednostka: document.getElementById('nowy-jedn')?.value || 'min',
      };
    }
    return {
      tryb: 'dni',
      dni: DNI.filter(d => dniWybrane.has(d)),
      godzina: document.getElementById('nowy-godz')?.value || '',
    };
  }

  async function zapiszAutomat() {
    pokazBlad('');
    const skill = document.querySelector('#tlo-okna input[name=skill]:checked')?.value || wybranySkill;
    if (!skill) { pokazBlad(N.blad_brak_skilla); return; }
    const grupa = biezacaGrupa();
    if (!grupa) { pokazBlad(N.pusta_nazwa_grupy); return; }
    const co = (document.getElementById('nowy-co')?.value || '').trim();
    const poziom = document.getElementById('nowy-zgoda')?.value || 'auto';
    const ladunek = {
      skill,
      co_ma_zrobic: co || null,
      pora: zbudujPore(),
      grupa,
      poziom_zgody: poziom,
    };
    let odp;
    try {
      odp = await fetch(adresOkna('/api/automaty'), {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(ladunek),
      });
    } catch {
      pokazBlad(N.nowy_blad_zapisu);
      return;
    }
    const dane = await odp.json().catch(() => ({}));
    if (!odp.ok) { pokazBlad(dane.blad || N.nowy_blad_zapisu); return; }
    zamknijOkno();
    komunikat(wstaw(N.nowy_dodano, { nazwa: dane.nazwa || skill, grupa: dane.grupa || grupa }));
    window.dispatchEvent(new CustomEvent('pulsator:zmiana', { detail: { ...dane, komputer: komputerOkna } }));
    if (typeof window.odswiez === 'function') window.odswiez();
  }

  document.addEventListener('click', e => {
    const cel = e.target;
    if (cel.closest('#nowy, [data-nowy-automat]')) { otworzOknoNowego(); return; }
    if (cel.id === 'tlo-okna' || cel.closest('#tlo-okna #anuluj')) { zamknijOkno(); return; }
    const tr = cel.closest('#tlo-okna [data-tryb]');
    if (tr) {
      tryb = tr.dataset.tryb;
      document.querySelectorAll('#tlo-okna [data-tryb]').forEach(b => b.setAttribute('aria-pressed', String(b === tr)));
      rysujPolaKiedy();
      return;
    }
    const dz = cel.closest('#tlo-okna [data-dzien]');
    if (dz) {
      const kod = dz.dataset.dzien;
      if (dniWybrane.has(kod)) dniWybrane.delete(kod); else dniWybrane.add(kod);
      dz.setAttribute('aria-pressed', String(dniWybrane.has(kod)));
      podsumuj();
      return;
    }
    if (cel.closest('#tlo-okna #dodaj')) { zapiszAutomat(); }
  });

  document.addEventListener('input', e => {
    if (!tlo()?.classList.contains('otwarte')) return;
    if (e.target.id === 'szukaj-skilla') { rysujSkille(e.target.value); }
    podsumuj();
  });

  document.addEventListener('change', e => {
    if (!tlo()?.classList.contains('otwarte')) return;
    const id = e.target.id;
    if (e.target.name === 'skill') wybranySkill = e.target.value;
    if (id === 'grupa-nowego') {
      const pole = document.getElementById('nowa-grupa');
      if (pole) {
        pole.hidden = e.target.value !== NOWA_GRUPA;
        if (!pole.hidden) pole.focus();
      }
    }
    if (id === 'nowy-zgoda') {
      const ostrz = document.getElementById('nowy-ostrzezenie-bypass');
      if (ostrz) ostrz.hidden = e.target.value !== 'bypassPermissions';
    }
    if (id === 'nowy-jedn') {
      const coPole = document.getElementById('nowy-co-n');
      if (coPole) coPole.max = e.target.value === 'godz' ? '23' : '59';
    }
    podsumuj();
  });

  document.addEventListener('keydown', e => { if (e.key === 'Escape') zamknijOkno(); });
  window.otworzOknoNowego = otworzOknoNowego;
})();
