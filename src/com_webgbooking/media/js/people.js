/**
 * WebG Booking, admin: who is already known, while a name, an email or a phone is typed (PersonField writes the attributes). Choosing a person fills the
 * three fields with what is in the bookings, so the history stays one. Works on forms that are added later (the panel of the agenda).
 * @copyright (C) 2026 Marco Galassi / WebG
 * @license   GNU General Public License version 2 or later; see LICENSE
 */
(function () {
  'use strict';
  var timer, asking, list, input, people = [], at = -1, count = 0;

  function form(el) { return el.closest('[data-wgb-person]'); }
  function field(f, k) { return f.querySelector('[data-wgb-p="' + k + '"]'); }
  function say(f, k) { return f.getAttribute('data-t-' + k) || ''; }
  function plain(s) { return s.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().split(/[^\p{L}\p{N}]+/u).filter(Boolean).sort().join(' '); }
  function tel(s) { var d = s.replace(/\D/g, ''); return d.length < 8 ? '' : d.slice(-9); }

  function close() {
    if (list) { list.remove(); list = null; }
    if (input) { input.setAttribute('aria-expanded', 'false'); input.removeAttribute('aria-activedescendant'); }
    at = -1;
  }

  function ask(f, q) {
    if (asking) { asking.abort(); }
    asking = new AbortController();
    var data = new FormData();
    data.append('q', q);
    data.append(Joomla.getOptions('csrf.token', ''), '1');
    return fetch(f.getAttribute('data-wgb-person'), { method: 'POST', body: data, credentials: 'same-origin', signal: asking.signal }).then(function (r) { return r.json(); }).then(function (r) { return r.people || []; });
  }

  function details(p) { return [p.born, p.phone, p.email].filter(Boolean).join(' · '); }

  function open(el) {
    close();
    input = el;
    if (!people.length) { return; }
    var box = el.parentNode;
    box.classList.add('wgb-p-box');
    list = document.createElement('ul');
    list.className = 'wgb-p-list'; list.id = 'wgb-p-' + (++count); list.setAttribute('role', 'listbox'); list.setAttribute('aria-label', say(form(el), 'list'));
    people.forEach(function (p, i) {
      var li = document.createElement('li'), b = document.createElement('strong'), more = document.createElement('span'), info = document.createElement('span');
      li.id = list.id + '-' + i; li.setAttribute('role', 'option'); li.setAttribute('aria-selected', 'false');
      b.textContent = p.name; li.appendChild(b);
      if (p.near) { var e = document.createElement('em'); e.textContent = say(form(el), 'near'); li.appendChild(e); }
      more.textContent = details(p); info.textContent = p.info;
      li.append(more, info);
      // before the field loses the focus
      li.addEventListener('mousedown', function (ev) { ev.preventDefault(); });
      li.addEventListener('click', function () { take(form(el), p); });
      list.appendChild(li);
    });
    box.appendChild(list);
    el.setAttribute('role', 'combobox'); el.setAttribute('aria-autocomplete', 'list'); el.setAttribute('aria-controls', list.id); el.setAttribute('aria-expanded', 'true');
  }

  function note(f, text, person) {
    var box = field(f, 'name').parentNode, p = box.querySelector('.wgb-p-note');
    if (p) { p.remove(); }
    if (!text) { return; }
    p = document.createElement('div');
    p.className = 'wgb-p-note' + (person ? ' is-ask' : ''); p.setAttribute('role', 'status'); p.textContent = text;
    if (person) {
      var b = document.createElement('button');
      b.type = 'button'; b.className = 'btn btn-sm btn-outline-primary d-block'; b.textContent = say(f, 'use');
      b.addEventListener('click', function () { take(f, person); field(f, 'name').focus(); });
      p.appendChild(b);
    }
    box.appendChild(p);
  }

  function take(f, p) {
    ['name', 'email', 'phone'].forEach(function (k) { var el = field(f, k); if (el && p[k]) { el.value = p[k]; } });
    f.wgbTaken = p;
    f.dispatchEvent(new Event('input', { bubbles: true }));
    close();
    note(f, say(f, 'linked') + ' ' + p.info);
  }

  /** Is it one of the people known, but with an email and a phone that nobody would link to him? */
  function check(f) {
    var name = field(f, 'name').value, mail = field(f, 'email').value.trim().toLowerCase(), phone = field(f, 'phone') ? tel(field(f, 'phone').value) : '', key = plain(name);
    if (key.length < 3) { note(f, ''); return; }
    ask(f, name).then(function (found) {
      if (field(f, 'name').value !== name) { return; }
      var same = found.filter(function (p) { return plain(p.name) === key; });
      var linked = same.filter(function (p) { return (mail && p.email.toLowerCase() === mail) || (phone && tel(p.phone) === phone); })[0];
      if (linked) { note(f, say(f, 'linked') + ' ' + linked.info); return; }
      var one = same[0] || found.filter(function (p) { return p.near; })[0];
      note(f, one ? say(f, 'same') + ' ' + one.name + ' (' + details(one) + ').' : '', one);
    }).catch(function () { /* a newer question took its place */ });
  }

  document.addEventListener('input', function (e) {
    var el = e.target;
    if (!el.matches || !el.matches('[data-wgb-p]') || !form(el)) { return; }
    clearTimeout(timer);
    var q = el.value.trim();
    if (q.length < 2) { people = []; close(); return; }
    timer = setTimeout(function () {
      ask(form(el), q).then(function (found) { people = found; if (document.activeElement === el && el.value.trim() === q) { open(el); } }).catch(function () { /* a newer question took its place */ });
    }, 200);
  });
  document.addEventListener('keydown', function (e) {
    if (!list || e.target !== input) { return; }
    var items = list.children;
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      at = (at + (e.key === 'ArrowDown' ? 1 : (at < 0 ? 0 : -1)) + items.length) % items.length;
      Array.prototype.forEach.call(items, function (li, i) { li.setAttribute('aria-selected', i === at ? 'true' : 'false'); });
      items[at].scrollIntoView({ block: 'nearest' });
      input.setAttribute('aria-activedescendant', items[at].id);
    } else if (e.key === 'Enter' && at >= 0) {
      e.preventDefault(); take(form(input), people[at]);
    } else if (e.key === 'Escape') {
      e.preventDefault(); e.stopPropagation(); close();   // only the list, not the panel around it
    }
  }, true);
  document.addEventListener('focusout', function (e) {
    var el = e.target, f = el.matches && el.matches('[data-wgb-p]') ? form(el) : null;
    if (!f) { return; }
    clearTimeout(timer);
    if (el === input) { close(); }
    if (el.value !== el.defaultValue || f.wgbTaken) { check(f); }
  });
}());
