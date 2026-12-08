/* Przełącznik języka w stopce: POST /api/jezyk zapisuje język w katalogu danych, potem przeładowanie. */
'use strict';
(() => {
  const ramka = document.getElementById('przelacznik-jezyka');
  if (!ramka) return;
  for (const przycisk of ramka.querySelectorAll('[data-jezyk]')) {
    przycisk.setAttribute('aria-pressed', String(przycisk.dataset.jezyk === JEZYK));
  }
  ramka.addEventListener('click', async e => {
    const przycisk = e.target.closest('[data-jezyk]');
    if (!przycisk || przycisk.dataset.jezyk === JEZYK) return;
    const odp = await fetch('/api/jezyk', {
      method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ jezyk: przycisk.dataset.jezyk }),
    }).catch(() => null);
    if (!odp || !odp.ok) { komunikat(N('jezyk_blad')); return; }
    window.location.reload();
  });
})();
