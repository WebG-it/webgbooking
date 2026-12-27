"""0.40.0, a copy of the site (staging, a restored backup) that has the Google connection of the real one, and the other corrections of the security review.
  A  an update: nothing was written down, so it is the real site and it goes on writing
  B  on a copy: nothing is written to Google (event, move, cancellation, Sheet), nothing is taken from there, no channel; the busy times are still read; one email
  C  the panel says it, and "This is the real site" wants the permission of the administrator, POST and the token
  D  confirmed: what was left behind goes into the calendar; a copy seen from a browser is a copy for the command line too
  E  the address Google writes to: a visit through another name does not change it, the button does
  F  the busy times: a calendar that is not in the answer of Google is not taken for free
  G  a deletion made in Google together with a change made on the site; a change that never goes through ends among those to check
Needs the core and Studio installed with the pretended Google (adv.sh). Never touches a real site.
  python t_v400_gcal_copy.py <port> <prefix>"""
from t_pack_lib import *

ANNA, BEA = 'anna@example.invalid', 'bea@example.invalid'
reset_env()
google_start(['primary', ANNA, BEA])
probe_start()
clean()
licence('valid', 'studio')
sql("INSERT INTO joom_webgbooking_eventtypes (slug,title,state,listed,duration,location,created,modified) VALUES ('cp','Visita',1,1,'30','phone',NOW(),NOW())")
SVC = int(sql("SELECT id FROM joom_webgbooking_eventtypes WHERE slug='cp'"))
MON = day(next(n for n in range(10, 17) if datetime.date.fromisoformat(day(n)).weekday() == 0))
A, B = add_op(SVC, 'anna', ANNA), add_op(SVC, 'bea', BEA)
ROOT = 'https://prova.example.invalid/'
sql("REPLACE INTO %s (k,v,updated) VALUES ('gsync:root','%s','2026-01-01')" % (KV, ROOT))
sql("UPDATE %s SET sheet_id='1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789', sheet_tab='Prenotazioni'" % GG)
sql("DELETE FROM %s WHERE k LIKE 'ginst%%' OR k LIKE 'alert:%%'" % KV)
ERR0 = php_errors()
adm = admin_login()
GPAGE = BASE + P + '&view=google'
SY = V('sync')
kv = lambda k: sql("SELECT v FROM %s WHERE k='%s'" % (KV, k))
steps = lambda i: json.loads(sql('SELECT fx_steps FROM %s WHERE id=%d' % (BK, i)) or '{}')
alerts = lambda: [m for m in mails() if re.search('copia del sito|copy of the site', decode_mail(mail_text(m))['subject'])]
there = lambda i: row(i).get('google_event_id') in mock('state')['meta']


def wrote():
    """Every request that changes something at Google: the calendar, the channels, the Sheet."""
    return ['%s %s' % (l.get('method'), l['path']) for l in gm_log() if l.get('method') in ('POST', 'PATCH', 'PUT', 'DELETE') and re.search(r'/events|/channels|/spreadsheets', l['path'])]


def copy_of(what='db'):
    d = json.loads(kv('ginst'))
    d[what] = '0' * 64
    sql("UPDATE %s SET v='%s' WHERE k='ginst'" % (KV, json.dumps(d)))


# ------------------------------------------------------------------ A. an update
tick()
g = json.loads(kv('ginst') or '{}')
check('A1 the first turn after the update writes down where the site is, and says nothing to anybody', len(g.get('db', '')) == 64 and g.get('path') == '' and not alerts(), g)
b1, b2, b3 = new(SVC, A, '09:00', MON), new(SVC, A, '09:30', MON), new(SVC, B, '09:00', MON)
check('A2 the bookings go into the calendar as before', all(there(i) for i in (b1, b2, b3)) and any('/spreadsheets' in w for w in wrote()), (row(b1), wrote()))
h = adm.get(GPAGE)
check('A3 a page of the panel adds the folder; no warning anywhere', len(json.loads(kv('ginst'))['path']) == 64 and 'id="wgb-copy"' not in h and 'wgbSyncCopy' not in adm.get(SY), kv('ginst'))
tick()
check('A4 the channels are open', sql('SELECT COUNT(*) FROM %s WHERE state=1 AND resource_id IS NOT NULL' % CH) == '3', sql('SELECT calendar_id,state FROM ' + CH))

# ------------------------------------------------------------------ B. a copy
real = json.dumps(mock('state')['meta'], sort_keys=True)
copy_of()
clear()
r = eng('create', service=SVC, operator=A, date=MON, time='10:00', name='Copia Uno', email='copia1@example.invalid', phone='+39 333 1112223', notify=True)
c1 = last_id()
check('B1 on the copy a booking is taken and its emails leave, without a word to Google', r.get('status') == 'ok' and to('copia1@') and not wrote() and steps(c1).get('google') == 'copy' and steps(c1).get('sheet') == 'copy', (r, wrote(), steps(c1)))
r = eng('move', id=b1, date=MON, time='11:00')
check('B2 moving a real one leaves its event where it is', r.get('status') == 'ok' and row(b1)['booking_time'] == '11:00' and row(b1)['gcal_etag'] == '!' and not wrote(), (r, row(b1), wrote()))
r = eng('cancel', id=b2)
check('B3 cancelling does not take the event of the real site away', row(b2)['status'] == 'cancelled' and not wrote() and there(b2), (r, wrote()))
r = eng('edit', id=b3, **{'in': {'name': 'Altro Nome', 'email': 'altro@example.invalid', 'phone': '+39 333 1112223', 'notes': 'x'}})
check('B4 changing the data does not either', not wrote(), (r, wrote()))
drag(b3, '15:00', '15:30', MON)
real = json.dumps(mock('state')['meta'], sort_keys=True)
jx('rm -f %slog.jsonl' % F)
for _ in range(2):
    tick()
check('B5 the turns take nothing from Google, open and close no channel, repeat nothing', row(b3)['booking_time'] == '09:00' and not wrote() and not [l for l in gm_log() if '/events' in l['path']], (row(b3), [l['path'] for l in gm_log()]))
check('B6 and the calendar is as it was', json.dumps(mock('state')['meta'], sort_keys=True) == real)
o = datetime.datetime.fromisoformat(iso(MON, '16:00')).astimezone(datetime.timezone.utc)
z = lambda x: x.strftime('%Y-%m-%dT%H:%M:%SZ')
jx("echo '%s' > %sbusy.json" % (json.dumps({'primary': [[z(o), z(o + datetime.timedelta(minutes=30))]]}), F))
r = eng('slots', service=SVC, op=A, **{'from': MON})
check('B7 the busy times are still read', '16:30' in json.dumps(r) and '16:00' not in json.dumps((r.get('days') or r).get(MON, r) if isinstance(r, dict) else r), json.dumps(r)[:400])
jx('rm -f %sbusy.json' % F)
check('B8 the staff got one email about it, not one for each thing', len(alerts()) == 1, len(alerts()))

# ------------------------------------------------------------------ C. the panel
h = adm.get(GPAGE)
s = adm.get(SY)
check('C1 the Google page says it and has the button; the sync page says it and has none', 'id="wgb-copy"' in h and 'google.thissite' in h and 'wgbSyncCopy' in s and 'sync.realign' not in s)
jx('rm -f %slog.jsonl' % F)
r = raw(adm, 'POST', SUBMIT('sync'), {'action': 'sync.realign', csrf(adm): '1'})
check('C2 "Realign now" by hand: refused, nothing read', r[0] == 303 and not [l for l in gm_log() if '/events' in l['path']], r[0])
base = json.loads(sql("SELECT rules FROM joom_assets WHERE name='com_webgbooking'") or '{}')
set_rules({**base, 'core.manage': {**(base.get('core.manage') or {}), '6': 1}, 'webgbooking.structure': {'6': 1}, 'webgbooking.agenda.view': {'6': 1}})
add_user('wgbcopia', group=6)
mgr = login('wgbcopia', PW)
THIS = BASE + P + '&task=google.thissite'
still = lambda: json.loads(kv('ginst'))['db'] == '0' * 64
for what, a in {'without a token': (adm, 'POST', THIS, {}), 'a made-up token': (adm, 'POST', THIS, {'0' * 32: '1'}), 'GET with the token': (adm, 'GET', THIS + '&' + csrf(adm) + '=1', None),
                'who is not an administrator': (mgr, 'POST', THIS, {csrf(mgr): '1'})}.items():
    r = raw(*a)
    check('C3 the button, %s: refused' % what, still() and r[0] != 200, (r[0], kv('ginst')))
sql("UPDATE joom_assets SET rules=%s WHERE name='com_webgbooking'" % q(json.dumps(base)))

# ------------------------------------------------------------------ D. the real site after all
clear()
r = raw(adm, 'POST', THIS, {csrf(adm): '1'})
check('D1 the button: this is the real site, no warning any more', r[0] == 303 and not still() and kv('ginst:copy') == '' and 'id="wgb-copy"' not in adm.get(GPAGE), (r[0], kv('ginst')))
check('D2 the event of what was moved meanwhile is moved', mock('state')['meta'] and row(b1)['gcal_etag'] not in ('!',) + NONE, row(b1))
tick()
for _ in range(2):
    sql('UPDATE %s SET updated=DATE_SUB(UTC_TIMESTAMP(), INTERVAL 10 MINUTE)' % BK)
    jx('cd /var/www/html && php cli/joomla.php scheduler:run --all 2>&1')
    sql("UPDATE joom_scheduler_tasks SET locked=NULL, next_execution=DATE_SUB(UTC_TIMESTAMP(), INTERVAL 1 MINUTE)")
jx('cd /var/www/html && php cli/joomla.php scheduler:run --all 2>&1')
check('D3 what was booked meanwhile goes into the calendar and into the Sheet, once, and its emails are not sent again', there(c1) and steps(c1).get('google') is True and steps(c1).get('sheet') is True and not to('copia1@'), (row(c1), steps(c1), to('copia1@')))
copy_of('path')
jx('rm -f %slog.jsonl' % F)
x1 = new(SVC, B, '12:00', MON)
seen = bool(wrote())
adm.get(GPAGE)
jx('rm -f %slog.jsonl' % F)
x2 = new(SVC, B, '12:30', MON)
check('D4 a copy in another folder of the same database: seen from a browser, and from then on for the command line too', seen and kv('ginst:copy') == '1' and not wrote() and steps(x2).get('google') == 'copy', (seen, kv('ginst:copy'), wrote()))
sql("DELETE FROM %s WHERE k LIKE 'ginst%%'" % KV)
adm.get(GPAGE)

# ------------------------------------------------------------------ E. the address of the notifications
adm.get(SY)
check('E1 a page of the panel opened through another name leaves the address as it is, and says so', kv('gsync:root') == ROOT and ROOT in adm.get(SY), kv('gsync:root'))
sql("UPDATE %s SET v='http://localhost:%s/' WHERE k='gsync:root'" % (KV, PORT))
adm.get(SY)
check('E2 with the same address there is nothing to say', 'prova.example' not in adm.get(SY))
sql("UPDATE %s SET v='%s' WHERE k='gsync:root'" % (KV, ROOT))
r = raw(adm, 'POST', SUBMIT('sync'), {'action': 'sync.realign', csrf(adm): '1'})
check('E3 the button from the new address changes it', r[0] == 303 and 'localhost' in kv('gsync:root'), (r[0], kv('gsync:root')))
sql("UPDATE %s SET v='%s' WHERE k='gsync:root'" % (KV, ROOT))

# ------------------------------------------------------------------ F. a calendar missing from the answer
sql("UPDATE %s SET google_read_calendars='%s' WHERE id=%d" % (OP, json.dumps([ANNA, BEA]), A))
TUE = (datetime.date.fromisoformat(MON) + datetime.timedelta(days=1)).isoformat()
n = lambda r: len(re.findall(r'\d\d:\d\d', json.dumps(r)))
full = n(eng('slots', service=SVC, op=A, **{'from': TUE}))
fail('freebusy_missing')
sql("DELETE FROM %s WHERE k LIKE 'fb:%%'" % KV)
none = n(eng('slots', service=SVC, op=A, **{'from': TUE}))
fail()
check('F1 a calendar left out of the answer: no time is offered, instead of all of them', full > 5 and none == 0, (full, none))

# ------------------------------------------------------------------ G. two things at once
g1 = new(SVC, B, '10:00', TUE)
tick()
CLI = lambda i, d, c: json.loads(jx("php /tmp/mock/external_cli.php %d %s %s" % (i, d, shlex.quote(json.dumps(c)))).strip().splitlines()[-1])
clear()
jx("for i in 1 2 3; do php /tmp/mock/external_cli.php %d cancel '{}' > /tmp/x$i 2>/dev/null & done; wait" % g1)
rs = jx('cat /tmp/x1 /tmp/x2 /tmp/x3; rm -f /tmp/x1 /tmp/x2 /tmp/x3')
check('G1 a deletion in Google applied by three processes together: once, one email', rs.count('"ok"') == 1 and row(g1)['status'] == 'cancelled' and len(to('sync-')) == 1, (rs, to('sync-')))
g2 = new(SVC, B, '11:00', TUE)
tick()
clear()
r = CLI(g2, 'cancel', {'stale': True})
check('G2 the booking changes on the site just before the cancellation is written: put off, not applied over it', r['r'] == 'retry' and row(g2)['status'] == 'confirmed' and not to('sync-'), (r, row(g2)))
drag(g2, '14:00', '14:30', TUE)
for _ in range(12):
    # always just touched on the site: the change is put off every time
    sql('UPDATE %s SET updated=UTC_TIMESTAMP() WHERE id=%d' % (BK, g2))
    sql('UPDATE %s SET dirty=1 WHERE state=1' % CH)
    sql("UPDATE joom_scheduler_tasks SET locked=NULL, next_execution=DATE_SUB(UTC_TIMESTAMP(), INTERVAL 1 MINUTE) WHERE type='%s'" % TICK)
    jx('cd /var/www/html && php cli/joomla.php scheduler:run --id=%s 2>&1' % sql("SELECT id FROM joom_scheduler_tasks WHERE type='%s' LIMIT 1" % TICK))
check('G3 a change that never goes through is not forgotten: after some turns it is among those to check', row(g2)['sync_state'] == 'review', row(g2))
check('G4 no error of PHP in all this', php_errors() == ERR0, (ERR0, php_errors()))

jx('rm -f %sstrict_cal %scalendars.json' % (F, F))
clean()
sql("UPDATE %s SET sheet_id=NULL, sheet_tab=NULL" % GG)
probe_stop()
print('RESULT pass=%d fail=%d' % (RES['pass'], RES['fail']))
