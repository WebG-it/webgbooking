/**
 * WebG Booking, admin: the page of a booking. The panels (move, edit, cancel) are dialogs with a form of their own; the times to move to are asked to the
 * server week by week, the same it accepts. Nothing changes until a form is sent.
 * @copyright (C) 2026 Marco Galassi / WebG
 * @license   GNU General Public License version 2 or later; see LICENSE
 */
(function () {
  'use strict';

  function el(tag, text, attrs) {
    var n = document.createElement(tag);
    if (text) { n.textContent = text; }
    Object.keys(attrs || {}).forEach(function (k) { n.setAttribute(k, attrs[k]); });
    return n;
  }

  // ---- days as words: a day of the site is a day everywhere, so it is counted in UTC
  var lang = document.documentElement.lang || undefined;
  function day(s) { return new Date(s + 'T00:00:00Z'); }
  function plus(s, n) { var d = day(s); d.setUTCDate(d.getUTCDate() + n); return d.toISOString().slice(0, 10); }
  function monday(s) { return plus(s, -((day(s).getUTCDay() + 6) % 7)); }
  function words(s, o) { return new Intl.DateTimeFormat(lang, Object.assign({ timeZone: 'UTC' }, o)).format(day(s)); }

  function mover(box) {
    var form = box.querySelector('form'), days = box.querySelector('.wgb-mv-days'), times = box.querySelector('.wgb-mv-times'), to = box.querySelector('.wgb-mv-to');
    var who = form.elements.operator, jump = box.querySelector('input[type=date]'), today = box.dataset.today, week, free = {}, picked = '', turn = 0;
    var say = function (k) { return box.getAttribute('data-t-' + k) || ''; };

    function ask(from, count) {
      var mine = ++turn, data = new FormData();
      data.append('id', box.dataset.id); data.append('from', from); data.append('days', count); data.append('operator', who ? who.value : '0');
      data.append(Joomla.getOptions('csrf.token', ''), '1');
      box.classList.add('wgb-mv-busy');
      return fetch(box.dataset.slots, { method: 'POST', body: data, credentials: 'same-origin' }).then(function (r) { return r.json(); }).catch(function () { return { ok: false, message: say('error') }; }).then(function (r) {
        if (mine !== turn) { return null; }
        box.classList.remove('wgb-mv-busy');
        return r;
      });
    }
    function choose(date, time) {
      form.elements.date.value = time ? date : ''; form.elements.time.value = time || '';
      form.querySelectorAll('button[name=notify]').forEach(function (b) { b.disabled = !time; });
      to.textContent = time ? to.dataset.to.replace('{to}', words(date, { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' }) + ', ' + time + (who && who.value !== box.dataset.operator ? ', ' + who.selectedOptions[0].textContent : '')) : to.dataset.empty;
    }
    function drawTimes() {
      times.replaceChildren();
      var list = free[picked] || [];
      if (!list.length) { times.appendChild(el('p', say('none'))); return; }
      [['am', list.filter(function (t) { return t < '13:00'; })], ['pm', list.filter(function (t) { return t >= '13:00'; })]].forEach(function (part) {
        if (!part[1].length) { return; }
        times.appendChild(el('h3', say(part[0])));
        var g = el('div');
        part[1].forEach(function (t) {
          var b = el('button', t, { type: 'button', 'aria-pressed': 'false' });
          b.addEventListener('click', function () { times.querySelectorAll('button').forEach(function (x) { x.setAttribute('aria-pressed', x === b ? 'true' : 'false'); }); choose(picked, t); });
          g.appendChild(b);
        });
        times.appendChild(g);
      });
    }
    function drawDays() {
      days.replaceChildren();
      for (var i = 0; i < 7; i++) {
        (function (d) {
          var n = (free[d] || []).length, b = el('button', '', { type: 'button', 'aria-pressed': d === picked ? 'true' : 'false', 'aria-label': words(d, { weekday: 'long', day: 'numeric', month: 'long' }) + ', ' + say('free').replace('{n}', n) });
          b.append(el('small', words(d, { weekday: 'short' })), el('b', String(day(d).getUTCDate())), el('small', words(d, { month: 'short' })), el('small', n ? say('free').replace('{n}', n) : '-'));
          b.disabled = !n;
          b.addEventListener('click', function () { picked = d; choose('', ''); drawTimes(); days.querySelectorAll('button').forEach(function (x) { x.setAttribute('aria-pressed', x === b ? 'true' : 'false'); }); });
          days.appendChild(b);
        }(plus(week, i)));
      }
    }
    function show(date) {
      week = monday(date);
      choose('', '');
      box.querySelector('[data-go="-7"]').disabled = week <= monday(today);
      jump.min = today; jump.value = date;
      if (!days.children.length) { times.textContent = say('loading'); }
      return ask(week, 7).then(function (r) {
        if (!r) { return; }
        free = r.ok ? r.days : {};
        picked = free[date] ? date : Object.keys(free).sort()[0] || date;
        drawDays();
        if (r.ok) { drawTimes(); } else { times.replaceChildren(el('p', r.message, { 'class': 'alert alert-danger' })); }
      });
    }
    function first(from, left) {
      ask(from, 28).then(function (r) {
        if (!r) { return; }
        var d = r.ok ? Object.keys(r.days).sort()[0] : '';
        if (d) { show(d); } else if (r.ok && left > 1) { first(plus(from, 28), left - 1); } else { times.replaceChildren(el('p', r.ok ? say('notfound') : r.message)); }
      });
    }
    box.querySelectorAll('[data-go]').forEach(function (b) { b.addEventListener('click', function () { var d = plus(week, Number(b.dataset.go)); show(d < today ? today : d); }); });
    box.querySelector('[data-first]').addEventListener('click', function () { first(today, 4); });
    jump.addEventListener('change', function () { if (jump.value) { show(jump.value < today ? today : jump.value); } });
    if (who) { who.addEventListener('change', function () { show(picked || today); }); }

    return function () { if (!week) { show(box.dataset.date < today ? today : box.dataset.date); } };
  }

  function start() {
    var move = document.getElementById('wgbMove'), ready = move ? mover(move) : null, changed = new Set(), acts = document.querySelector('[data-wgb-lose]'), leaving = false;
    // Enter in "go to the day" or in the name would press the first button, the one that writes to the customer: a move is confirmed with its own button
    if (move) { move.addEventListener('keydown', function (e) { if (e.key === 'Enter' && e.target.matches('input, select')) { e.preventDefault(); } }); }
    document.addEventListener('click', function (e) {
      var o = e.target.closest('[data-wgb-dialog]'), c = e.target.closest('[data-wgb-close]');
      if (o) { var d = document.getElementById(o.dataset.wgbDialog); d.showModal(); if (d === move) { ready(); } }
      if (c) { c.closest('dialog').close(); }
    });
    // a click beside the window closes it: what was typed stays there, and is found again on opening it
    document.querySelectorAll('.wgb-bk-dialog').forEach(function (d) {
      var beside = function (e) {
        var b = d.getBoundingClientRect();
        return e.target === d && (e.clientX < b.left || e.clientX > b.right || e.clientY < b.top || e.clientY > b.bottom);
      }, pressed = false;
      d.addEventListener('mousedown', function (e) { pressed = !e.button && beside(e); });
      d.addEventListener('click', function (e) { if (pressed && beside(e)) { d.close(); } pressed = false; });
    });
    // what was typed and not saved is not lost by leaving the page, nor by pressing the button of another form
    document.querySelectorAll('[data-wgb-guard]').forEach(function (f) {
      var b = f.querySelector('[data-wgb-when-changed]');
      if (b) { b.disabled = true; }
      f.addEventListener('input', function () { changed.add(f); if (b) { b.disabled = false; } });
      f.addEventListener('reset', function () {
        changed.delete(f);
        // the page came back with refused values: "back" must show the saved ones, which only the server has
        if (f.closest('dialog[data-wgb-now]')) { changed.clear(); location.reload(); }
      });
    });
    document.addEventListener('submit', function (e) {
      var other = Array.from(changed).some(function (f) { return f !== e.target; });
      if (other && !window.confirm(acts ? acts.dataset.wgbLose : '')) { e.preventDefault(); return; }
      leaving = true;
      // once is enough; the button pressed still counts, it is read before this runs out
      setTimeout(function () { e.target.querySelectorAll('button[type=submit]').forEach(function (b) { b.disabled = true; }); }, 0);
    });
    window.addEventListener('beforeunload', function (e) { if (changed.size && !leaving) { e.preventDefault(); } });
    window.addEventListener('pageshow', function (e) { if (e.persisted) { location.reload(); } });
    var now = document.querySelector('dialog[data-wgb-now]');
    if (now) { now.showModal(); changed.add(now.querySelector('form')); }
  }
  if (document.readyState === 'loading') { document.addEventListener('DOMContentLoaded', start); } else { start(); }
}());
