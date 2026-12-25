/* Screenshots of member pages (new-dawn nd.py check): signs up, gets a pass at the demo studio, books a class on a chosen
   mat and leaves its address in window.SEED (class = booked, open = a class with free mats). */
(async function () {
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  async function until(fn, what, ms) {
    const end = Date.now() + (ms || 40000);
    while (Date.now() < end) { try { const v = fn(); if (v) return v; } catch (e) {} await sleep(150); }
    throw new Error('timed out waiting for: ' + what);
  }
  const $ = (s) => document.querySelector(s), $$ = (s) => Array.from(document.querySelectorAll(s));
  const seen = (e) => e && e.getClientRects().length > 0;
  const btn = (re, inDialog) => $$('button').find((b) => re.test(b.innerText.trim()) && seen(b) && (!inDialog || b.closest('.hb-dialog, .modal, .anvil-modal')));
  const modal = (re) => $$('.modal, .anvil-modal').find((m) => seen(m) && re.test(m.innerText));
  function type(i, v) { i.focus(); i.value = v; i.dispatchEvent(new Event('input', { bubbles: true })); i.dispatchEvent(new Event('change', { bubbles: true })); }
  async function open(h) { window.UI_READY = false; location.hash = h; await until(() => window.UI_READY && location.hash === h, h); await sleep(900); }
  try {
    await open('#auth/signup');
    const inputs = await until(() => { const l = $$('.au-card input[type=text], .au-card input[type=email], .au-card input[type=password]'); return l.length >= 3 && l; }, 'form');
    type(inputs[0], 'Sam Rivera'); type(inputs[1], 'shots' + Date.now() + Math.floor(Math.random() * 1e6) + '@example.com'); type(inputs[2], 'Hb-' + Math.random().toString(36).slice(2) + '-Kq7');
    const tick = $('.au-card input[type=checkbox]'); if (tick && !tick.checked) tick.click();
    $$('.anvil-role-btn-block button').find((b) => /Create account/.test(b.textContent)).click();
    await until(() => location.hash === '#discover' && window.UI_READY, 'discover', 60000);
    await open('#studio/sage-and-stone');
    const links = $$('.hb-class').filter((c) => /mats? left/.test(c.innerText) && !/Only/.test(c.innerText)).map((c) => c.querySelector('h3 a').getAttribute('href'));
    window.SEED = { open: links[3] || links[0], home: '#practice', usual: links[2] };
    await open(links[2]);
    const mat = await until(() => $$('.hb-mat').filter((m) => !m.disabled && !/gap/.test(m.className)).slice(innerWidth < 700 ? -1 : 0)[0], 'a free mat');
    mat.click(); await sleep(400);
    btn(/^Book mat/).click();
    let m = await until(() => modal(/waiver|sign/i), 'waiver');
    const name = $$('.modal input[type=text], .anvil-modal input[type=text]').filter(seen).pop(); type(name, 'Sam Rivera');
    $$('.modal input[type=checkbox], .anvil-modal input[type=checkbox]').forEach((c) => { if (seen(c) && !c.checked) c.click(); });
    btn(/sign/i, true).click();
    await until(() => modal(/pass/i) && btn(/^(Get|Choose|Use|Continue)/, true), 'shop');
    await sleep(500); btn(/^(Get|Choose|Use|Continue)/, true).click();
    m = await until(() => modal(/You're booked/), 'booked');
    window.SEED.booked = links[2];
    btn(/^Close$/, true).click(); await sleep(700);
    return window.SEED;
  } catch (e) {
    return { error: String(e && e.message || e) + ' | page says: ' + $$('.anvil-alert, .alert, .modal').filter(seen).map((x) => x.innerText).join(' / ').slice(0, 300) };
  }
})();
