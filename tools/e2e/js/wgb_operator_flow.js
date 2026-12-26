// S1-6: the booking widget (wgb.js) driven in jsdom with the REAL data-wgb of a page and a mock of the server:
// operator step, price of the operator before paying, back to the operator step, "any operator" hidden when prices differ.
// node wgb_operator_flow.js <wgb.js> <cfg.json> [jsdom dir]   prints PASS/FAIL lines and "RESULT pass=n fail=n".
const fs = require('fs');
const path = require('path');
const [, , wgbPath, cfgPath, jsdomDir] = process.argv;
let JSDOM;
try { ({ JSDOM } = require(require.resolve('jsdom', { paths: [jsdomDir || '.', process.cwd(), '/tmp/jsd/node_modules/..'] }))); } catch (e) { console.log('SKIP jsdom not installed'); process.exit(0); }
const cfg = Object.assign({ ajaxUrl: 'http://localhost/index.php?option=com_ajax&plugin=webgbooking&group=system&format=json' }, JSON.parse(fs.readFileSync(cfgPath, 'utf8')));
const src = fs.readFileSync(wgbPath, 'utf8');
let pass = 0, fail = 0;
function check(name, cond, extra) { if (cond) { pass++; console.log('PASS ' + name); } else { fail++; console.log('FAIL ' + name + (extra !== undefined ? ' | ' + extra : '')); } }
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

function iso(d) { const p = (n) => (n < 10 ? '0' : '') + n; return d.getFullYear() + '-' + p(d.getMonth() + 1) + '-' + p(d.getDate()); }
async function run(name, c, steps) {
  const dom = new JSDOM('<!doctype html><html><body><div id="r" data-wgb=""></div></body></html>', { runScripts: 'outside-only', pretendToBeVisual: true, url: 'http://localhost/' });
  const w = dom.window;
  const calls = [];
  const day = new Date(); day.setDate(day.getDate() + 3);
  w.fetch = (url, opt) => {
    calls.push({ url: String(url), opt });
    let body = {};
    if (/action=month/.test(url)) { const o = {}; for (let i = 1; i < 60; i++) { const d = new Date(); d.setDate(d.getDate() + i); o[iso(d)] = ['09:00', '09:30']; } body = { days: o }; }
    else if (/action=token/.test(url)) body = { token: 'a'.repeat(32) };
    else body = { ok: true, message: 'ok' };
    return Promise.resolve({ ok: true, json: () => Promise.resolve(body), text: () => Promise.resolve(JSON.stringify(body)) });
  };
  w.document.getElementById('r').setAttribute('data-wgb', JSON.stringify(c));
  w.eval(src);
  await sleep(50);
  const root = w.document.getElementById('r');
  const ctx = { w, root, calls, text: () => root.textContent.replace(/\s+/g, ' ').trim(), click: async (sel) => { const e = root.querySelector(sel); if (!e) throw new Error('no ' + sel + ' in: ' + root.textContent.slice(0, 200)); e.click(); await sleep(50); }, has: (sel) => !!root.querySelector(sel) };
  try { await steps(ctx); } catch (e) { check(name + ' ran without error', false, e.message); }
  w.close();
}

(async () => {
  const ops = cfg.operators || [];
  // 1 operator step first, with the price of each operator
  await run('1', cfg, async (c) => {
    check('1.1 the first thing shown is the choice of the person', c.has('[data-op]') && !c.has('[data-date]:not([disabled])'), c.text().slice(0, 120));
    const btns = Array.from(c.root.querySelectorAll('[data-op]'));
    check('1.2 one button per operator' + (cfg.anyOk === false ? '' : ' plus "any"'), btns.length === ops.length + (cfg.anyOk === false ? 0 : 1), btns.length);
    ops.forEach((o) => { if (o.ptext) check('1.3 the price of ' + o.title + ' is written on his button', c.text().includes(o.ptext), c.text().slice(0, 300)); });
    if (cfg.anyOk === false) check('1.4 prices differ: "any operator" is not offered', !c.has('[data-op="0"]'));
    else check('1.4 prices equal: "any operator" is offered', c.has('[data-op="0"]'));
    // choose the last operator
    const last = ops[ops.length - 1];
    await c.click('[data-op="' + last.id + '"]');
    check('1.5 after the choice the calendar opens and the person chosen stays visible with a way back', c.has('[data-act="backop"]') && c.text().includes(last.title), c.text().slice(0, 200));
    check('1.6 the availability of that person only is asked (operator in the address)', c.calls.some((x) => /action=month/.test(x.url) && new RegExp('operator=' + last.id + '(&|$)').test(x.url)), JSON.stringify(c.calls.map((x) => x.url)));
    // back to the operator step, choose the first one
    await c.click('[data-act="backop"]');
    check('1.7 Back from the calendar returns to the choice of the person', c.has('[data-op]') && !c.has('[data-date]:not([disabled])'), c.text().slice(0, 120));
    const first = ops[0];
    c.calls.length = 0;
    await c.click('[data-op="' + first.id + '"]');
    check('1.8 a new choice asks the availability again with the new operator', c.calls.some((x) => new RegExp('operator=' + first.id + '(&|$)').test(x.url)), JSON.stringify(c.calls.map((x) => x.url)));
    // day, time: the time header carries the price of the chosen operator
    const d = c.root.querySelector('[data-date]:not([disabled])');
    check('1.9 there are days to choose', !!d);
    if (d) {
      await c.click('[data-date]:not([disabled])');
      check('1.10 the time step shows the price of the chosen person' + (first.ptext ? '' : ' (none: free)'), first.ptext ? c.text().includes(first.ptext) : !/€|\$|£/.test(c.text()), c.text().slice(0, 300));
      if (first.dur) check('1.11 and his duration', c.text().includes(first.dur + ' '), c.text().slice(0, 300));
      await c.click('[data-time]');
      check('1.12 the form step names the person chosen', c.text().includes(first.title), c.text().slice(0, 300));
      const btn = c.root.querySelector('[data-act="book"]');
      check('1.13 the button that books carries the true price of that person' + (first.ptext ? '' : ' (free: no price)'), btn && (first.ptext ? btn.textContent.includes(first.ptext) : !/€|\$|£/.test(btn.textContent)), btn && btn.textContent);
      // Back from the form goes to the time, then to the day, then to the person
      await c.click('[data-act="back"]');
      check('1.14 Back from the form: the times of the day', c.has('[data-time]'));
      check('1.15 ... next to the calendar (0.39.0: one step), with the way back to the person', c.has('[data-date]:not([disabled])') && c.has('[data-act="backop"]') && !c.has('[data-act="back"]'));
      await c.click('[data-act="backop"]');
      check('1.16 Back once more: the person', c.has('[data-op]') && !c.has('[data-date]:not([disabled])'));
    }
    // the booking sends the operator
    await c.click('[data-op="' + ops[ops.length - 1].id + '"]');
    await c.click('[data-date]:not([disabled])');
    await c.click('[data-time]');
    c.root.querySelector('.wgb-f-name').value = 'Mario';
    c.root.querySelector('.wgb-f-email').value = 'mario@example.invalid';
    c.root.querySelector('.wgb-f-privacy').checked = true;
    const phone = c.root.querySelector('.wgb-f-phone'); if (phone) phone.value = '0612345678';
    c.calls.length = 0;
    await c.click('[data-act="book"]');
    await sleep(100);
    const post = c.calls.find((x) => x.opt && x.opt.body && typeof x.opt.body.get === 'function' && x.opt.body.get('action') === 'book');
    check('1.17 the booking carries the operator chosen', post && String(post.opt.body.get('operator')) === String(ops[ops.length - 1].id), post && post.opt.body.get('operator'));
  });

  // 2 reschedule mode: no operator step, no back button
  await run('2', Object.assign({}, cfg, { mode: 'reschedule' }), async (c) => {
    check('2.1 a reschedule never asks for the person', !c.has('[data-op]') && !c.has('[data-act="backop"]'), c.text().slice(0, 100));
  });
  // 3 a pinned operator (link): no choice, no back to it
  const pinned = Object.assign({}, cfg, { operator: ops[0] ? ops[0].id : 0, askOp: false });
  await run('3', pinned, async (c) => {
    check('3.1 a link of one person: straight to the calendar, no choice, no back to the choice', c.has('[data-date]:not([disabled])') && !c.has('[data-op]') && !c.has('[data-act="backop"]'), c.text().slice(0, 100));
    if (ops[0] && ops[0].ptext) {
      await c.click('[data-date]:not([disabled])');
      check('3.2 and the price shown is the one of that person', c.text().includes(ops[0].ptext), c.text().slice(0, 300));
    }
  });
  // 4 the step taken away (askOp false, prices equal): books with any, shows the common price
  if (cfg.anyOk !== false) {
    await run('4', Object.assign({}, cfg, { askOp: false }), async (c) => {
      check('4.1 step taken away: the calendar first, no choice of person', c.has('[data-date]:not([disabled])') && !c.has('[data-op]'), c.text().slice(0, 100));
    });
  }
  console.log('RESULT pass=' + pass + ' fail=' + fail);
})();
