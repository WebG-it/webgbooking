// 0.41.0 C2: the booking widget (wgb.js) driven in jsdom with the REAL data-wgb of the pages and a mock of the server: the question of the place.
// node wgb_place_flow.js <wgb.js> <cfgs.json> [jsdom dir]   cfgs = {ask, pin, plain, two, site, manage}; prints PASS/FAIL lines and "RESULT pass=n fail=n".
const fs = require('fs');
const [, , wgbPath, cfgPath, jsdomDir] = process.argv;
const { JSDOM } = require(require.resolve('jsdom', { paths: [jsdomDir || '.', process.cwd()] }));
const cfgs = JSON.parse(fs.readFileSync(cfgPath, 'utf8'));
const src = fs.readFileSync(wgbPath, 'utf8');
let pass = 0, fail = 0;
function check(name, cond, extra) { if (cond) { pass++; console.log('PASS ' + name); } else { fail++; console.log('FAIL ' + name + (extra !== undefined ? ' | ' + extra : '')); } }
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const iso = (d) => d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0');
async function run(name, c, steps, hash, slow) {
  const dom = new JSDOM('<!doctype html><html><body><span id="wgb-m-where">prima</span><div id="r"></div></body></html>', { runScripts: 'outside-only', pretendToBeVisual: true, url: 'http://localhost/' + (hash || '') });
  const w = dom.window, calls = [];
  w.fetch = (url, opt) => {
    calls.push({ url: String(url), opt });
    let body = { ok: true, message: 'ok', where: 'dopo' }, wait = 0;
    if (/action=month/.test(url)) {
      const o = {}, late = slow && new RegExp('place=' + slow + '(&|$)').test(url);
      for (let i = 0; i < 60; i++) { const d = new Date(); d.setDate(d.getDate() + i); o[iso(d)] = late ? ['07:00'] : ['09:00', '09:30']; }
      body = { days: o }; wait = late ? 150 : 0;
    } else if (/action=token/.test(url)) body = { token: 'a'.repeat(32) };
    const r = { ok: true, json: () => Promise.resolve(body) };
    return wait ? new Promise((z) => setTimeout(() => z(r), wait)) : Promise.resolve(r);
  };
  const root = w.document.getElementById('r');
  root.setAttribute('data-wgb', JSON.stringify(c));
  w.eval(src);
  await sleep(40);
  const x = { w, root, calls, text: () => root.textContent.replace(/\s+/g, ' ').trim(), has: (s) => !!root.querySelector(s), all: (s) => Array.from(root.querySelectorAll(s)),
    click: async (s) => { const e = root.querySelector(s); if (!e) throw new Error('no ' + s + ' in: ' + root.textContent.slice(0, 200)); e.click(); await sleep(40); },
    months: () => calls.filter((k) => /action=month/.test(k.url)).map((k) => k.url) };
  try { await steps(x); } catch (e) { check(name + ' ran without error', false, e.message); }
  w.close();
}
async function send(x) {
  await x.click('[data-time]');
  x.root.querySelector('.wgb-f-name').value = 'Mario'; x.root.querySelector('.wgb-f-email').value = 'm@example.invalid';
  x.root.querySelector('.wgb-f-privacy').checked = true; x.root.querySelector('.wgb-f-phone').value = '0612345678';
  await x.click('[data-act="book"]'); await sleep(60);
  const p = x.calls.find((k) => k.opt && k.opt.body && k.opt.body.get && k.opt.body.get('action') === 'book');
  return p ? p.opt.body : null;
}
(async () => {
  const A = cfgs.ask.places[0], B = cfgs.ask.places[1];
  await run('1', cfgs.ask, async (x) => {
    check('1.1 the place first, one button each with its address, and nothing asked of the server yet', x.all('[data-pl]').length === cfgs.ask.places.length && x.text().includes(A.title) && x.text().includes(A.address) && !x.has('[data-date]') && x.months().length === 0, x.text());
    check('1.2 the name of a place is text, never markup', !x.has('img') && !x.has('[data-pl] i'), x.root.innerHTML.slice(0, 400));
    await x.click('[data-pl="' + A.id + '"]');
    check('1.3 then the calendar, with the place and the way back', x.has('[data-date]:not([disabled])') && x.has('[data-act="backpl"]') && x.text().includes(A.title), x.text().slice(0, 200));
    check('1.4 the times asked are those of the place', x.months().length > 0 && x.months().every((u) => u.includes('&place=' + A.id)), x.months());
    x.calls.length = 0;
    await x.click('[data-act="backpl"]');
    check('1.5 the way back asks again', x.has('[data-pl]') && !x.has('[data-date]'));
    await x.click('[data-pl="' + B.id + '"]');
    check('1.6 another place, other times', x.months().every((u) => u.includes('&place=' + B.id)) && x.months().length > 0, x.months());
    check('1.7 the address next to the times', x.text().includes(B.label), x.text().slice(0, 400));
    const p = await send(x);
    check('1.8 the booking carries the place', p && p.get('place') === String(B.id), p && p.get('place'));
    check('1.9 and the end page says where', x.text().includes(B.label), x.text().slice(0, 300));
  });
  await run('2', cfgs.ask, async (x) => {
    x.root.querySelector('[data-pl="' + A.id + '"]').click();
    x.root.querySelector('[data-act="backpl"]').click();
    x.root.querySelector('[data-pl="' + B.id + '"]').click();
    await sleep(300);
    check('2.1 a slow answer about the first place is not shown for the second', x.all('[data-time]').length === 2 && !x.text().includes('07:00'), x.text().slice(0, 300));
  }, '', A.id);
  await run('3', cfgs.pin, async (x) => {
    check('3.1 a link of the place: no question, no way back, its times', !x.has('[data-pl]') && !x.has('[data-act="backpl"]') && x.has('[data-date]:not([disabled])') && x.months().every((u) => u.includes('&place=' + cfgs.pin.place)), x.text().slice(0, 200));
    const p = await send(x);
    check('3.2 and the booking carries it', p && p.get('place') === String(cfgs.pin.place));
  });
  await run('4', cfgs.plain, async (x) => {
    check('4.1 one place: the calendar at once, nothing about places', !x.has('[data-pl]') && !x.has('[data-act="backpl"]') && x.has('[data-date]:not([disabled])') && x.months().every((u) => !u.includes('place=')), x.text().slice(0, 200));
    const p = await send(x);
    check('4.2 and nothing in the booking', p && !p.has('place'));
  });
  const T = cfgs.two, solo = T.places.find((p) => p.ops.length === 1), both = T.places.find((p) => p.ops.length === 2);
  await run('5', T, async (x) => {
    check('5.1 the place comes before the person', x.has('[data-pl]') && !x.has('[data-op]'));
    await x.click('[data-pl="' + both.id + '"]');
    check('5.2 two people there: they are asked for, with the way back to the place', x.all('[data-op]').filter((b) => b.getAttribute('data-op') !== '0').length === 2 && x.has('[data-act="backpl"]'), x.text());
    await x.click('[data-op="' + both.ops[0] + '"]');
    check('5.3 both ways back, both in the question', x.has('[data-act="backpl"]') && x.has('[data-act="backop"]') && x.months().some((u) => u.includes('&operator=' + both.ops[0]) && u.includes('&place=' + both.id)), x.months());
    await x.click('[data-act="backpl"]');
    x.calls.length = 0;
    await x.click('[data-pl="' + solo.id + '"]');
    const only = T.operators.find((o) => o.id === solo.ops[0]);
    check('5.4 one person there: named, not asked, and the first choice is forgotten', !x.has('[data-op]') && !x.has('[data-act="backop"]') && x.text().includes(only.title) && x.months().every((u) => u.includes('&operator=' + only.id + '&') || u.endsWith('&operator=' + only.id)), x.months());
    const p = await send(x);
    check('5.5 the booking carries both', p && p.get('operator') === String(only.id) && p.get('place') === String(solo.id));
  });
  const d = new Date(); d.setDate(d.getDate() + 1);
  await run('6', T, async (x) => {
    check('6.1 the link of "first opening" does not jump over the place', x.has('[data-pl]') && x.months().length === 0, x.text().slice(0, 200));
    await x.click('[data-pl="' + both.id + '"]');
    check('6.2 and once it is chosen goes to the details at that time', x.has('.wgb-f-name') && x.text().includes('09:00'), x.text().slice(0, 200));
  }, '#wgb=' + iso(d) + 'T09:00');
  await run('6b', T, async (x) => {
    await x.click('[data-pl="' + both.id + '"]'); await sleep(60);
    check('6.3 a time that is not free there: the calendar on the first free day', !x.has('.wgb-f-name') && x.has('[data-time]'), x.text().slice(0, 200));
  }, '#wgb=' + iso(d) + 'T11:00');
  const S = cfgs.site;
  await run('9', S, async (x) => {
    const b = x.all('[data-op]');
    check('9.1 one place, two people: the person first, as always, and no word about places', b.length === 3 && !x.has('[data-pl]') && !x.has('[data-act="backpl"]') && x.months().length === 0, x.text());
    await x.click('[data-op="' + S.operators[0].id + '"]');
    check('9.2 then the calendar with the way back to the person', x.has('[data-act="backop"]') && x.months().every((u) => u.includes('&operator=' + S.operators[0].id) && !u.includes('place=')), x.months());
    await x.click('[data-act="backop"]');
    check('9.3 and back', x.all('[data-op]').length === 3);
  });
  await run('9b', S, async (x) => { check('9.4 the link of "first opening" goes to the details with anyone', x.has('.wgb-f-name'), x.text().slice(0, 200)); }, '#wgb=' + iso(d) + 'T09:00');
  await run('7', cfgs.pin, async (x) => { check('7.1 with the place in the link it goes to the details', x.has('.wgb-f-name'), x.text().slice(0, 200)); }, '#wgb=' + iso(d) + 'T09:00');
  await run('8', cfgs.manage, async (x) => {
    const m = x.calls.filter((k) => /action=month/.test(k.url));
    check('8.1 moving an appointment: its key in the body, never in the address', m.length > 0 && m.every((k) => k.opt.method === 'POST' && k.opt.body.get('token') === cfgs.manage.token && !k.url.includes(cfgs.manage.token) && !k.url.includes('ev=')), JSON.stringify(m.map((k) => k.url)));
    check('8.2 no question of the place', !x.has('[data-pl]') && x.has('[data-date]:not([disabled])'));
    await x.click('[data-time]'); await x.click('[data-act="rebook"]'); await sleep(40);
    check('8.3 the page says where it is now', x.w.document.getElementById('wgb-m-where').textContent === 'dopo');
  });
  console.log('RESULT pass=' + pass + ' fail=' + fail);
})();
