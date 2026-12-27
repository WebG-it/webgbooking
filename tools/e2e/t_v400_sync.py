"""Studio 1.1, steps G3 to G6: what is changed in Google Calendar comes back to the site. Needs the package Studio installed in the container.
  A  the turn of every minute: the calendars are followed, the channels opened (only with an https address), renewed, closed
  B  the address Google notifies: only a true channel with its resource and its secret; everything else is the same 404 and does nothing
  C  the changes: moved, longer, deleted, only the title, whole day, another site, by hand, a colleague's calendar, an echo of our own write
  D  when Google does not answer, when the token is too old, two readings at once, a calendar emptied, no account
Usage: python t_v400_sync.py <port> <container-prefix>"""
import json, re, shlex, time, urllib.parse, urllib.request, urllib.error, datetime, zoneinfo
from wgbtest import *

BK, OP, CH, KV, GG = 'joom_webgbooking_bookings', 'joom_webgbooking_operators', 'joom_webgbooking_gcal_channels', 'joom_webgbooking_kv', 'joom_webgbooking_google'
ANNA, BEA = 'anna@example.invalid', 'bea@example.invalid'
F = '/tmp/gmock/'
TICK = 'plg_task_webgbooking_tick'
PATH = '/index.php?option=com_ajax&group=webgbooking&plugin=studio&action=gcalpush&format=raw'
URL = BASE + PATH


def fail(what=''):
    jx("echo '%s' > %sgoogle_fail; chmod 666 %sgoogle_fail" % (what, F, F) if what else 'rm -f %sgoogle_fail' % F)


def pack_logs():
    return jx("grep -rhi 'studio\\|package' /var/www/html/administrator/logs/*.php 2>/dev/null").splitlines()


LOG0 = set(pack_logs())   # what earlier tests left there on purpose is not ours


def mock(cmd, body=None, **q):
    more = "-X POST -H 'Content-Type: application/json' -d %s " % shlex.quote(json.dumps(body)) if body is not None else ''
    out = jx("curl -sk %s%s" % (more, shlex.quote('https://www.googleapis.com/__mock/gcal/%s?%s' % (cmd, urllib.parse.urlencode(q)))))
    try:
        return json.loads(out)
    except ValueError:
        return {'raw': out[:300]}


def table(cols, name, where):
    r = sql('SELECT %s FROM %s WHERE %s' % (cols, name, where))
    return dict(zip(cols.split(','), r.split('\t'))) if r else {}


def row(i):
    return table('status,booking_date,booking_time,duration_min,operator_id,sync_state,review_why,gcal_calendar,gcal_etag,seq,google_event_id', BK, 'id=%d' % i)


def chan(cal):
    return table('id,channel_id,resource_id,expiration,sync_token,dirty,last_sync,last_error,errors,state,last_try,token_hash,owner_id', CH, "calendar_id='%s' AND state=1" % cal)


def eng(what, **a):
    out = jx("php /tmp/mock/engine_cli.php %s" % shlex.quote('%s=%s' % (what, json.dumps(a)))).strip().splitlines()
    return json.loads(out[-1]) if out and out[-1].startswith('{') else {'raw': out[-3:]}


def new(op, t, d=10):
    before = int(sql('SELECT COALESCE(MAX(id),0) FROM ' + BK))
    r = eng('create', service=SVC, operator=op, date=day(D0 + d), time=t, name='Prova Sync', email='sync-%d-%s@example.invalid' % (d, t.replace(':', '')), phone='+39 333 1112223', notify=True)
    i = last_id()
    if i == before:
        print('  not created:', t, d, r)
    return i


def add_op(slug, cal):
    sql("INSERT INTO %s (title,slug,use_site_hours,state,ordering,is_default,google_write_calendar) VALUES ('%s','%s',1,1,5,0,'%s')" % (OP, slug.title(), slug, cal))
    i = int(sql("SELECT id FROM %s WHERE slug='%s'" % (OP, slug)))
    sql('INSERT INTO joom_webgbooking_service_operator (service_id,operator_id,visible,ordering) VALUES (%d,%d,1,%d)' % (SVC, i, i))
    return i


def tick(dirty=True):
    """One turn of the scheduler, with bookings that were not touched a moment ago."""
    sql('UPDATE %s SET updated=DATE_SUB(UTC_TIMESTAMP(), INTERVAL 10 MINUTE), created=DATE_SUB(UTC_TIMESTAMP(), INTERVAL 10 MINUTE)' % BK)
    if dirty:
        sql('UPDATE %s SET dirty=1 WHERE state=1' % CH)
    sql("UPDATE joom_scheduler_tasks SET locked=NULL, next_execution=DATE_SUB(UTC_TIMESTAMP(), INTERVAL 1 MINUTE) WHERE type='%s'" % TICK)
    return jx('cd /var/www/html && php cli/joomla.php scheduler:run --id=%s 2>&1' % sql("SELECT id FROM joom_scheduler_tasks WHERE type='%s' LIMIT 1" % TICK))


def ripe():
    """The deletions seen have waited enough: the next turn settles them."""
    for l in sql("SELECT k,v FROM %s WHERE k LIKE 'gdel:%%'" % KV).splitlines():
        k, v = l.split('\t')
        d = json.loads(v)
        d['t'] -= 100
        sql("UPDATE %s SET v='%s' WHERE k='%s'" % (KV, json.dumps(d), k))


def waiting():
    return sql("SELECT k FROM %s WHERE k LIKE 'gdel:%%'" % KV).split()


def to(what):
    return [m for m in jx('cat /tmp/mail/*.eml 2>/dev/null | grep -i "^To:"').splitlines() if what in m]


def clear():
    jx('rm -f %slog.jsonl /tmp/mail/*.eml' % F)


def log():
    return jx('cat %slog.jsonl 2>/dev/null' % F)


def iso(d, t):
    return datetime.datetime.fromisoformat('%sT%s:00' % (d, t)).replace(tzinfo=zoneinfo.ZoneInfo('Europe/Rome')).isoformat()


def drag(i, t, t2, d=None):
    d = d or MON
    return mock('side', op='update', id=row(i)['google_event_id'], start=iso(d, t), end=iso(d, t2))


def push(headers, method='POST', data=b''):
    rq = urllib.request.Request(URL, data=data if method == 'POST' else None, method=method, headers=headers)
    t0 = time.time()
    try:
        r = urllib.request.urlopen(rq, timeout=60)
        st, b, h = r.status, r.read(), dict(r.headers)
    except urllib.error.HTTPError as e:
        st, b, h = e.code, e.read(), dict(e.headers)
    return st, b, h, time.time() - t0


NONE = ('NULL', '')
reset_env()
fail()
mock('reset')
jx('mkdir -p /tmp/gmock; touch %sstrict_cal; rm -f %sevents.json' % (F, F))
jx("echo %s > %scalendars.json; chmod 666 %scalendars.json" % (shlex.quote(json.dumps([{'id': c, 'summary': c, 'accessRole': 'owner', 'primary': c == 'primary'} for c in ('primary', ANNA, BEA)])), F, F))
clear()
sql("DELETE FROM %s WHERE k LIKE 'gsync:%%' OR k LIKE 'gdel:%%'" % KV)
sql('DELETE FROM %s' % CH)
sql('DELETE FROM %s' % BK)
sql('DELETE FROM joom_webgbooking_service_operator')
sql('DELETE FROM %s WHERE is_default=0' % OP)
sql('UPDATE %s SET google_write_calendar=NULL, google_read_calendars=NULL' % OP)
sql("DELETE FROM joom_webgbooking_eventtypes WHERE slug='g3'")
sql("INSERT INTO joom_webgbooking_eventtypes (slug,title,state,listed,duration,location,created,modified) VALUES ('g3','Visita',1,1,'30','phone',NOW(),NOW())")
SVC = int(sql("SELECT id FROM joom_webgbooking_eventtypes WHERE slug='g3'"))
DEF = int(sql('SELECT id FROM %s WHERE is_default=1' % OP))
sql('INSERT INTO joom_webgbooking_service_operator (service_id,operator_id,visible,ordering) VALUES (%d,%d,1,0)' % (SVC, DEF))
D0 = next(n for n in range(0, 7) if datetime.date.fromisoformat(day(n + 10)).weekday() == 0)     # day(D0 + 10) is a Monday
MON = day(D0 + 10)
A, B = add_op('anna', ANNA), add_op('bea', BEA)

# ------------------------------------------------------------------ A. the channels
check('A0 the script of Studio has created the task of every minute, once', sql("SELECT COUNT(*) FROM joom_scheduler_tasks WHERE type='%s' AND state=1" % TICK) == '1')
out = tick()
check('A1 no https address: the calendars are followed and read, without a channel', sql('SELECT COUNT(*) FROM %s WHERE state=1' % CH) == '3' and sql('SELECT COUNT(*) FROM %s WHERE resource_id IS NOT NULL' % CH) == '0'
      and chan(ANNA).get('last_sync') not in NONE, out[-200:] + sql('SELECT calendar_id,errors,last_error,last_sync FROM ' + CH))
check('A1b nothing is asked to Google about channels', '/watch' not in log())
check('A1c the calendar of one person has its owner, the shared one the default operator', chan(ANNA)['owner_id'] == str(A) and chan('primary')['owner_id'] == str(DEF), chan('primary'))
sql("REPLACE INTO %s (k,v,updated) VALUES ('gsync:root','https://prova.example.invalid/','2026-01-01')" % KV)
tick()
c, st = chan(ANNA), mock('state')
check('A2 with an https address every calendar gets a channel', sql('SELECT COUNT(*) FROM %s WHERE resource_id IS NOT NULL AND state=1' % CH) == '3' and len(st['channels']) == 3, sql('SELECT * FROM ' + CH))
g = st['channels'].get(c['channel_id'], {'token': '', 'address': ''})
check('A2b the name is a UUID, the address is ours', re.match(r'^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$', c['channel_id']) and g['address'] == 'https://prova.example.invalid' + PATH, (c['channel_id'], g['address']))
check('A2c the secret is long and is not kept', len(g['token']) >= 32 and g['token'] not in sql('SELECT * FROM ' + CH) + sql('SELECT * FROM ' + KV))
tick()
check('A3 the next turn leaves them alone', len(mock('state')['channels']) == 3)
sql("UPDATE %s SET expiration=DATE_ADD(UTC_TIMESTAMP(), INTERVAL 20 HOUR) WHERE calendar_id='%s'" % (CH, ANNA))
tick()
c2, st = chan(ANNA), mock('state')
check('A4 a day before the end: a new channel, the old one closed, one alive', c2['channel_id'] != c['channel_id'] and st['channels'][c['channel_id']]['stopped'] and not st['channels'][c2['channel_id']]['stopped']
      and sql("SELECT COUNT(*) FROM %s WHERE calendar_id='%s' AND state=1" % (CH, ANNA)) == '1', sql('SELECT channel_id,state FROM ' + CH))
check('A4b the reading goes on from where it was', c2['sync_token'] not in NONE)
sql('UPDATE %s SET state=0 WHERE id=%d' % (OP, B))
tick()
st = mock('state')
check('A5 a person switched off: the channel is closed and the calendar left', not chan(BEA) and not [1 for x in st['channels'].values() if x['cal'] == BEA and not x['stopped']], sql('SELECT calendar_id,state FROM ' + CH))
sql('UPDATE %s SET state=1 WHERE id=%d' % (OP, B))
tick()
check('A5b switched on again: followed again', chan(BEA).get('resource_id') not in (None, 'NULL'), chan(BEA))

# ------------------------------------------------------------------ B. the address
c = chan(ANNA)
H = {'X-Goog-Channel-ID': c['channel_id'], 'X-Goog-Resource-ID': c['resource_id'], 'X-Goog-Channel-Token': mock('state')['channels'][c['channel_id']]['token'], 'X-Goog-Resource-State': 'exists'}
sql('UPDATE %s SET dirty=0' % CH)
r = push({**H, 'X-Goog-Resource-State': 'sync'})
check('B1 the greeting of a new channel: 200, empty, nothing to do', r[0] == 200 and r[1] == b'' and chan(ANNA)['dirty'] == '0', r)
check('B1b the answer is never kept by a cache', 'no-store' in r[2].get('Cache-Control', ''), r[2])
bad = {
    'no headers': {}, 'a channel that does not exist': {**H, 'X-Goog-Channel-ID': '11111111-2222-4333-8444-555555555555'}, 'a wrong secret': {**H, 'X-Goog-Channel-Token': 'x' * 43},
    'no secret': {k: v for k, v in H.items() if k != 'X-Goog-Channel-Token'}, 'the resource of another channel': {**H, 'X-Goog-Resource-ID': chan(BEA)['resource_id']},
    'the hash instead of the secret': {**H, 'X-Goog-Channel-Token': c['token_hash']}, 'a huge secret': {**H, 'X-Goog-Channel-Token': 'a' * 6000}, 'a huge channel': {**H, 'X-Goog-Channel-ID': 'a' * 6000},
    'SQL in the channel': {**H, 'X-Goog-Channel-ID': "' OR 1=1 -- "}, 'no state': {k: v for k, v in H.items() if k != 'X-Goog-Resource-State'},
}
for what, h in bad.items():
    r = push(h)
    check('B2 404 and nothing done: ' + what, r[0] == 404 and r[1] == b'' and sql('SELECT SUM(dirty) FROM ' + CH) == '0', (r[0], r[1][:80]))
r = push(H, 'GET')
check('B3 GET with everything right: the same 404', r[0] == 404 and r[1] == b'' and sql('SELECT SUM(dirty) FROM ' + CH) == '0', r[0])
sql("UPDATE %s SET state=0 WHERE channel_id='%s'" % (CH, c['channel_id']))
r = push(H)
check('B3b a channel being closed is not listened to', r[0] == 404, r[0])
sql("UPDATE %s SET state=1 WHERE channel_id='%s'" % (CH, c['channel_id']))
clear()
rs = [push(H, data=b'{"id":1,"status":"cancelled"}') for _ in range(30)]
check('B4 thirty true notifications: 200 each time, one mark, Google asked at most once', all(x[0] == 200 and x[1] == b'' for x in rs) and chan(ANNA)['dirty'] == '1' and log().count('syncToken') <= 1, [x[0] for x in rs])
check('B4b quick', sorted(x[3] for x in rs)[15] < 0.4, sorted(x[3] for x in rs)[15])
sql("UPDATE joom_extensions SET enabled=0 WHERE element='studio' AND folder='webgbooking'")
sql('UPDATE %s SET dirty=0' % CH)
r = push(H)
check('B5 Studio off: nothing happens, nothing is said', r[1].strip() in (b'', b'[]') and sql('SELECT SUM(dirty) FROM ' + CH) == '0', r[:2])
sql("UPDATE joom_extensions SET enabled=1 WHERE element='studio' AND folder='webgbooking'")

# ------------------------------------------------------------------ C. the changes
b = new(A, '10:00')
tick()
clear()
r0 = row(b)
check('C0 the booking is in the calendar of Anna', r0['gcal_calendar'] == ANNA and r0['status'] == 'confirmed', r0)
drag(b, '11:00', '11:30')
r = mock('push', channel=chan(ANNA)['channel_id'], state='exists', to='http://127.0.0.1' + PATH)
check('C1 the notification arrives', r.get('http') == 200 and chan(ANNA)['dirty'] == '1', r)
tick(dirty=False)
r1 = row(b)
check('C1b moved in the calendar: moved on the site', r1['booking_time'] == '11:00' and r1['booking_date'] == MON and int(r1['seq']) == int(r0['seq']) + 1 and r1['sync_state'] in NONE, r1)
check('C1c the UTC times follow', sql("SELECT CONCAT(TIMESTAMPDIFF(MINUTE,start_utc,end_utc),' ',start_utc) FROM %s WHERE id=%d" % (BK, b)) == '30 %s' % datetime.datetime.fromisoformat(iso(MON, '11:00')).astimezone(datetime.timezone.utc).strftime('%Y-%m-%d %H:%M:%S'))
check('C1d one email to who booked, nothing written to Google', len(to('sync-10-1000')) == 1 and '"PATCH"' not in log(), to('@'))
m = jx("cat /tmp/mail/*.eml").replace('=\n', '')
check('C1e the links of the email lead to the site, not to the command line', 'cli/' not in m and 'joomla.php' not in m and 'http' in m, re.findall(r'https?://\S{0,80}', m)[:5])
clear()
tick()
tick()
check('C2 the same change read again does nothing', row(b)['seq'] == r1['seq'] and not to('sync-'), to('sync-'))
mock('side', op='update', id=r0['google_event_id'], summary='Un altro titolo')
clear()
tick()
r2 = row(b)
check('C3 only the title: no effect, no email, the version is known', r2['seq'] == r1['seq'] and r2['gcal_etag'] != r1['gcal_etag'] and not to('sync-'), r2)
drag(b, '11:00', '12:00')
tick()
check('C4 made longer in the calendar', row(b)['duration_min'] == '60', row(b))
eng('move', id=b, date=MON, time='14:00', notify=False)
m = row(b)
clear()
tick()
check('C5 our own move does not come back', m['booking_time'] == '14:00' and row(b)['seq'] == m['seq'] and row(b)['booking_time'] == '14:00' and not to('sync-'), (m, row(b)))
b2 = new(A, '15:30')
tick()
clear()
drag(b, '15:30', '16:00')
tick()
r = row(b)
check('C6 moved over another appointment: done, and to be looked at', r['booking_time'] == '15:30' and r['sync_state'] == 'review' and r['review_why'] == 'slot', r)
check('C6b one email to who booked', len(to('sync-10-1000')) == 1, to('@'))
drag(b, '16:30', '17:00')
tick()
check('C6c moved where it is free: the doubt goes away', row(b)['booking_time'] == '16:30' and row(b)['sync_state'] in NONE, row(b))
ev = row(b)['google_event_id']
mock('side', {'start': {'date': MON}, 'end': {'date': day(D0 + 11)}}, op='update', id=ev)
clear()
tick()
check('C7 made a whole day: the time stays, to be looked at', row(b)['booking_time'] == '16:30' and row(b)['review_why'] == 'shape' and not to('sync-10-1000'), row(b))
drag(b, '16:30', '17:00')
tick()
mark = mock('side', {}, op='update', id=row(b2)['google_event_id']).get('extendedProperties')
mock('side', {'extendedProperties': {'private': {'wgb_id': str(b2), 'wgb_site': 'un-altro-sito'}}, 'start': {'dateTime': iso(MON, '09:00')}, 'end': {'dateTime': iso(MON, '09:30')}}, op='update', id=row(b2)['google_event_id'])
tick()
check('C8 an event with the mark of another site is not ours', row(b2)['booking_time'] == '15:30' and row(b2)['sync_state'] in NONE, row(b2))
mock('side', {'extendedProperties': {}, 'start': {'dateTime': iso(MON, '15:00')}, 'end': {'dateTime': iso(MON, '15:30')}}, op='update', id=row(b2)['google_event_id'])
tick()
check('C8b an event of before the mark is known by its number', row(b2)['booking_time'] == '15:00', row(b2))
mock('side', {'extendedProperties': mark}, op='update', id=row(b2)['google_event_id'])
n = sql('SELECT COUNT(*) FROM ' + BK)
ev1 = {'id': 'amano1', 'summary': 'Dentista di Anna', 'start': {'dateTime': iso(MON, '08:00')}, 'end': {'dateTime': iso(MON, '08:30')}}
jx("""curl -sk -X POST -H 'Content-Type: application/json' -d %s https://www.googleapis.com/calendar/v3/calendars/%s/events""" % (shlex.quote(json.dumps(ev1)), urllib.parse.quote(ANNA)))
tick()
check('C9 an event written by hand is not a booking', sql('SELECT COUNT(*) FROM ' + BK) == n)
check('C9b and is kept nowhere', 'Dentista' not in sql('SELECT * FROM ' + KV) + sql('SELECT * FROM ' + CH) and jx('grep -rl Dentista /var/www/html/administrator/logs 2>/dev/null').strip() == '')
b3 = new(A, '12:00')
tick()
clear()
mock('side', op='delete', id=row(b3)['google_event_id'])
tick()
check('C10 deleted: for one turn it waits', row(b3)['status'] == 'confirmed' and waiting() == ['gdel:%d' % b3], (row(b3), waiting()))
ripe()
tick()
check('C10b then it is cancelled, with one email to who booked', row(b3)['status'] == 'cancelled' and len(to('sync-10-1200')) == 1 and not waiting(), (row(b3), to('@')))
clear()
tick()
check('C10c once', not to('sync-'))
b4 = new(A, '12:30')
tick()
clear()
mock('side', op='move', id=row(b4)['google_event_id'], to=BEA)
tick()
ripe()
tick()
r = row(b4)
check('C11 moved to the calendar of a colleague: it is theirs, not cancelled', r['status'] == 'confirmed' and r['operator_id'] == str(B) and r['gcal_calendar'] == BEA and not waiting(), r)
r = eng('move', id=b4, date=MON, time='12:30', operator=A, notify=False)
clear()
tick()
ripe()
tick()
check('C12 given back from the panel: the trace left behind cancels nothing', row(b4)['status'] == 'confirmed' and row(b4)['operator_id'] == str(A), (r, row(b4)))
b5 = new(A, '09:00')
eng('cancel', id=b5, notify=False)
clear()
tick()
ripe()
tick()
check('C13 cancelled on the site: the event taken away says nothing new', row(b5)['status'] == 'cancelled' and not to('sync-10-0900'))
b6 = new(A, '09:30')
sql("UPDATE %s SET payment_status='paid' WHERE id=%d" % (BK, b6))
tick()
clear()
mock('side', op='delete', id=row(b6)['google_event_id'])
tick()
ripe()
tick()
check('C14 paid and deleted: cancelled, the payment is not touched', row(b6)['status'] == 'cancelled' and sql('SELECT payment_status FROM %s WHERE id=%d' % (BK, b6)) == 'paid', row(b6))
check('C15 the activity log knows it comes from the calendar', 'GOOGLE' in sql("SELECT GROUP_CONCAT(message,' ',message_language_key) FROM joom_action_logs WHERE item_id=%d" % b).upper(), sql("SELECT message FROM joom_action_logs WHERE item_id=%d" % b)[:500])

# ------------------------------------------------------------------ D. when something is wrong
b7 = new(A, '10:30')
tick()
clear()
fail('events')
tick()
r = chan(ANNA)
check('D1 Google does not answer: nothing changes, the error is on the row', row(b7)['status'] == 'confirmed' and int(r['errors']) == 1 and r['last_error'] not in NONE and not waiting(), r)
fail()
tick()
check('D1b before the wait is over it is not asked again', chan(ANNA)['errors'] == '1')
sql('UPDATE %s SET last_try=DATE_SUB(UTC_TIMESTAMP(), INTERVAL 1 HOUR)' % CH)
tick()
check('D1c after it, everything is in order', chan(ANNA)['errors'] == '0' and chan(ANNA)['last_error'] in NONE, chan(ANNA))
s0 = {i: row(i)['seq'] for i in (b, b2, b4, b7)}
drag(b7, '10:00', '10:30')
mock('expire_tokens')
clear()
tick()
check('D2 the token is too old: all is read again, one change, nobody touched twice', row(b7)['booking_time'] == '10:00' and int(row(b7)['seq']) == int(s0[b7]) + 1 and all(row(i)['seq'] == s0[i] for i in (b, b2, b4))
      and len(to('sync-')) == 1, (row(b7), to('@')))
b8 = new(A, '17:30')
tick()
mock('side', op='delete', id=row(b8)['google_event_id'])
jx("""php -r '$f="/tmp/gmock/gcal.json";$e=json_decode(file_get_contents($f),true);$e["tomb"]=[];file_put_contents($f,json_encode($e));'""")
mock('expire_tokens')
tick()
check('D3 deleted while the token was lost: what is not in the list is found', waiting() == ['gdel:%d' % b8], waiting())
ripe()
fail('events')
tick(dirty=False)
check('D3b if Google does not answer it is not cancelled', row(b8)['status'] == 'confirmed' and waiting() == ['gdel:%d' % b8], row(b8))
fail()
ripe()
tick(dirty=False)
check('D3c then it is', row(b8)['status'] == 'cancelled', row(b8))
sql('UPDATE %s SET last_try=NULL,errors=0' % CH)
drag(b7, '09:00', '09:30')
clear()
sql('UPDATE %s SET updated=DATE_SUB(UTC_TIMESTAMP(), INTERVAL 10 MINUTE)' % BK)
sql('UPDATE %s SET dirty=1' % CH)
s = row(b7)['seq']
out = jx('for i in 1 2 3 4; do php /tmp/mock/consume_cli.php %s & done; wait' % chan(ANNA)['id'])
check('D4 four readings at once: one change, one email', int(row(b7)['seq']) == int(s) + 1 and len(to('sync-10-1030')) == 1, (row(b7), s, to('@'), out[-300:]))
jx('echo 1 > %spage_max; chmod 666 %spage_max' % (F, F))
bp = [new(A, t, 11) for t in ('09:00', '10:00', '11:00')]
tick()
clear()
for i, t, t2 in zip(bp, ('09:30', '10:30', '11:30'), ('10:00', '11:00', '12:00')):
    drag(i, t, t2, day(D0 + 11))
tick()
check('D4b a list in three pages: all of it is read', log().count('pageToken') >= 2 and [row(i)['booking_time'] for i in bp] == ['09:30', '10:30', '11:30'], [row(i) for i in bp])
jx('rm -f %spage_max' % F)
b9 = new(A, '14:30', 11)
tick()
fail('events')
eng('move', id=b9, date=day(D0 + 11), time='15:00', notify=False)
fail()
mock('side', op='delete', id=row(b9)['google_event_id'])
late = row(b9)['gcal_etag']
tick()
ripe()
tick()
check('D4c deleted there while a write of ours was late: cancelled here too', row(b9)['status'] == 'cancelled' and not waiting(), (late, row(b9)))
ids = [new(A, '%02d:%02d' % (h, m), d) for d in (17, 18) for h in range(9, 13) for m in (0, 30)]
ids += [new(A, t, 19) for t in ('09:00', '09:30')]
ids = sorted(set(ids))
tick()
clear()
for i in ids:
    mock('side', op='delete', id=row(i)['google_event_id'])
sql("DELETE FROM %s WHERE k LIKE 'alert:gmany%%'" % KV)
tick()
ripe()
tick()
tick()
many = [m for m in mails() if 'eliminati insieme' in decode_mail(mail_text(m))['subject'] or 'deleted together' in decode_mail(mail_text(m))['subject']]
r = sql('SELECT status,sync_state,review_why,COUNT(*) FROM %s WHERE id IN (%s) GROUP BY 1,2,3' % (BK, ','.join(map(str, ids))))
check('D5 a calendar emptied: nobody is cancelled nor written to, all to be looked at', len(ids) > 15 and r == 'confirmed\treview\tgone\t%d' % len(ids) and not to('sync-'), r)
check('D5c ... and the staff gets one email for all of them', len(many) == 1, many)
sql("UPDATE %s SET sync_state=NULL, review_why=NULL WHERE id IN (%s)" % (BK, ','.join(map(str, ids))))
sql("UPDATE %s SET status='cancelled' WHERE id IN (%s)" % (BK, ','.join(map(str, ids[1:]))))
tick()
check('D5a kept by the staff: the event goes back into the calendar by itself', row(ids[0])['gcal_etag'] not in NONE + ('-', '!') and row(ids[0])['google_event_id'] in mock('state')['meta'], row(ids[0]))
sql("UPDATE %s SET status='confirmed' WHERE id IN (%s)" % (BK, ','.join(map(str, ids))))
sql("UPDATE %s SET status='cancelled' WHERE id IN (%s)" % (BK, ','.join(map(str, ids[3:]))))
mock('expire_tokens')
clear()
tick()
ripe()
tick()
check('D5b kept by the staff: read again from the start, they are not cancelled', not waiting() and not to('sync-') and all(row(i)['status'] == 'confirmed' for i in ids[:3]), (waiting(), row(ids[0])))
sql("UPDATE %s SET status='confirmed' WHERE id IN (%s)" % (BK, ','.join(map(str, ids))))
sql('DROP TABLE IF EXISTS joom_wgb_e2e_google')
sql('CREATE TABLE joom_wgb_e2e_google AS SELECT * FROM ' + GG)
sql('DELETE FROM ' + GG)
tick()
check('D6 no account any more: no channel is followed, no booking changes', sql('SELECT COUNT(*) FROM %s WHERE state=1' % CH) == '0' and row(b7)['status'] == 'confirmed', sql('SELECT calendar_id,state FROM ' + CH))
sql('INSERT INTO %s SELECT * FROM joom_wgb_e2e_google' % GG)
sql('DROP TABLE joom_wgb_e2e_google')
clear()
tick()
tick()
check('D7 connected again, first reading: nothing is cancelled for what is missing', not waiting() and not to('sync-') and int(sql("SELECT COUNT(*) FROM %s WHERE status='confirmed'" % BK)) >= len(ids), waiting())
logs = '\n'.join(l for l in pack_logs() if l not in LOG0)
check('D8 no error of PHP in the turns', not re.search(r'listener of a package failed|could not', logs), logs)

sql('DELETE FROM %s WHERE is_default=0' % OP)
sql("DELETE FROM joom_webgbooking_eventtypes WHERE slug='g3'")
sql('DELETE FROM %s' % BK)
sql('DELETE FROM %s' % CH)
sql("DELETE FROM %s WHERE k LIKE 'gsync:%%' OR k LIKE 'gdel:%%'" % KV)
jx('rm -f %scalendars.json' % F)
print('RESULT pass=%d fail=%d' % (RES['pass'], RES['fail']))
