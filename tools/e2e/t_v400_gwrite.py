"""Studio 1.1, step G2: every operator writes on his own Google calendar. The mock is strict (file strict_cal): an event answers only in the calendar it is
in, so an update or a deletion sent to the wrong calendar is seen.
Usage: python t_v400_gwrite.py <port> <container-prefix>"""
import json, re, shlex, urllib.parse
from wgbtest import *

BK, OP = 'joom_webgbooking_bookings', 'joom_webgbooking_operators'
ALTRO, ALIEN, READER = 'altro@example.invalid', 'estraneo@example.invalid', 'sololettura@example.invalid'
F = '/tmp/gmock/'


def fail(what=''):
    jx("echo '%s' > %sgoogle_fail; chmod 666 %sgoogle_fail" % (what, F, F) if what else 'rm -f %sgoogle_fail' % F)


def calls():
    """The calls about calendars since the last clear: (method, calendar, what follows, query, body)."""
    out = []
    for l in jx('cat %slog.jsonl 2>/dev/null' % F).splitlines():
        try:
            c = json.loads(l)
        except ValueError:
            continue
        p = c.get('path', '')
        if 'calendarList' in p:
            out.append(('LIST', '', '', '', None))
        m = re.match(r'/calendar/v3/calendars/([^/]+)/events(/.*)?$', p)
        if m:
            q, b = c.get('query') or '', c.get('body')
            out.append((c['method'], urllib.parse.unquote(m[1]), m[2] or '', q if isinstance(q, str) else json.dumps(q), b if isinstance(b, dict) else json.loads(b or 'null')))
    return out


def clear():
    jx('rm -f %slog.jsonl /tmp/mail/*.eml' % F)


def short(cs):
    return [(c[0], c[1], 'move' if c[2].endswith('/move') else '') for c in cs]


def row(i, cols='gcal_calendar,gcal_etag,google_event_id,operator_id,status,fx_state,booking_time'):
    return dict(zip(cols.split(','), sql('SELECT %s FROM %s WHERE id=%d' % (cols, BK, i)).split('\t')))


def meta(i):
    """Where the mock has the event of a booking, and its version."""
    st = json.loads(jx('cat %sgcal.json 2>/dev/null' % F) or '{}')
    return st.get('meta', {}).get(row(i)['google_event_id'], {})


GID = lambda i: row(i)['google_event_id']


def meta_of(gid):
    return json.loads(jx('cat %sgcal.json 2>/dev/null' % F) or '{}').get('meta', {}).get(gid)


def fits(i, cal):
    r, m = row(i), meta(i)
    return r['gcal_calendar'] == cal and m.get('cal') == cal and r['gcal_etag'] == m.get('etag')


def eng(what, **a):
    out = jx("php /tmp/mock/engine_cli.php %s" % shlex.quote('%s=%s' % (what, json.dumps(a)))).strip().splitlines()
    return json.loads(out[-1]) if out and out[-1].startswith('{') else {'raw': out[-3:]}


def new(op, t, d=10):
    r = eng('create', service=SVC, operator=op, date=day(D0 + d), time=t, name='Prova Calendario', email='g2-%s@example.invalid' % t.replace(':', ''), phone='+39 333 1112223', notify=True)
    return r, last_id()


def add_op(slug, cal, reads=None):
    sql("INSERT INTO %s (title,slug,use_site_hours,state,ordering,is_default,google_write_calendar,google_read_calendars) VALUES ('%s','%s',1,1,5,0,%s,%s)" % (OP, slug.title(), slug, "'" + cal + "'" if cal else 'NULL', "'" + json.dumps(reads) + "'" if reads else 'NULL'))
    i = int(sql("SELECT id FROM %s WHERE slug='%s'" % (OP, slug)))
    sql('INSERT INTO joom_webgbooking_service_operator (service_id,operator_id,visible,ordering) VALUES (%d,%d,1,%d)' % (SVC, i, i))
    return i


reset_env()
sql('DELETE FROM joom_webgbooking_service_operator')
sql('DELETE FROM %s WHERE is_default=0' % OP)
sql('UPDATE %s SET google_write_calendar=NULL, google_read_calendars=NULL' % OP)
sql("DELETE FROM joom_webgbooking_eventtypes WHERE slug='g2'")
sql("INSERT INTO joom_webgbooking_eventtypes (slug,title,state,listed,duration,location,created,modified) VALUES ('g2','Visita',1,1,'30','phone',NOW(),NOW())")
SVC = int(sql("SELECT id FROM joom_webgbooking_eventtypes WHERE slug='g2'"))
DEF = int(sql('SELECT id FROM %s WHERE is_default=1' % OP))
sql('INSERT INTO joom_webgbooking_service_operator (service_id,operator_id,visible,ordering) VALUES (%d,%d,1,0)' % (SVC, DEF))
D0 = next(n for n in range(0, 7) if datetime.date.fromisoformat(day(n + 10)).weekday() == 0)     # day(D0 + 10) is a Monday
jx('mkdir -p /tmp/gmock; touch %sstrict_cal' % F)

# ------------------------------------------------------------------ A. one operator without a calendar of his own: as always, plus the two properties
clear()
r = book('hour', day(D0 + 10), '09:00', phone='+39 333 000 1111', email='uno@example.invalid')
b = last_id()
c = calls()
check('A1 the event goes to the calendar of the connection and the list of the calendars is not asked', r.get('ok') is True and short(c)[:1] == [('POST', 'primary', '')] and not [x for x in c if x[0] == 'LIST'], (r, short(c)))
p = (c[0][4] or {}).get('extendedProperties', {}) if c else {}
MARK = p.get('private', {}).get('wgb_site') or ''
check('A2 the event carries the booking and the mark of the site, both for the site only', p == {'private': {'wgb_id': str(b), 'wgb_site': MARK}} and re.fullmatch('[0-9a-f]{16}', MARK) is not None, p)
# the comparison is made inside the container and only yes / no comes out: the key of the site is never read here
leak = jx("php /tmp/mock/key_leak.php %slog.jsonl" % F).strip()
check('A2b the key of the site is nowhere in what was sent to Google', leak == 'no', leak[:40])
check('A3 calendar and version of the event are on the booking', fits(b, 'primary'), (row(b), meta(b)))
r = book('meet30', day(D0 + 10), '11:00', email='meet@example.invalid')
m = last_id()
check('A4 with Google Meet (insert, then the link in the text): the version kept is the LAST one', r.get('ok') is True and 'meet.google.com' in sql('SELECT meeting_url FROM %s WHERE id=%d' % (BK, m)) and fits(m, 'primary'), (row(m), meta(m)))
sql('UPDATE %s SET gcal_calendar=NULL, gcal_etag=NULL WHERE id=%d' % (BK, b))
r = eng('move', id=b, date=day(D0 + 10), time='09:30')
check('A5 a booking of before the update (no calendar written) is still moved, and from now on it is known', r.get('status') == 'ok' and fits(b, 'primary'), (r, row(b), meta(b)))
sql('UPDATE %s SET gcal_calendar=NULL, gcal_etag=NULL WHERE id=%d' % (BK, b))
clear()
r = eng('cancel', id=b)
check('A6 ... and still cancelled', r.get('google') is True and short(calls()) == [('DELETE', 'primary', '')] and meta(b) == {}, (r, short(calls())))

# ------------------------------------------------------------------ B. an operator with his own calendar
ANNA = add_op('anna', ALTRO)
clear()
r, a = new(ANNA, '10:00')
c = [x for x in calls() if x[0] == 'POST']
check('B1 the event of Anna is in the calendar of Anna', r.get('status') == 'ok' and short(c) == [('POST', ALTRO, '')] and fits(a, ALTRO), (r, short(c), row(a)))
check('B2 ... same mark of the site, her booking', bool(c) and c[0][4]['extendedProperties']['private'] == {'wgb_id': str(a), 'wgb_site': MARK}, '')
clear()
r, a2 = new(ANNA, '15:00')
check('B3 the list of the calendars is not asked again at every booking', r.get('status') == 'ok' and not [x for x in calls() if x[0] == 'LIST'] and fits(a2, ALTRO), short(calls()))
r, d1 = new(DEF, '10:00')
check('B4 at the same time the other operator writes on the calendar of the connection', r.get('status') == 'ok' and fits(d1, 'primary'), (r, row(d1)))
clear()
r = eng('move', id=a, date=day(D0 + 10), time='12:00')
check('B5 same operator, another time: changed where it is, no move', r.get('status') == 'ok' and short(calls()) == [('PATCH', ALTRO, '')] and fits(a, ALTRO), (r, short(calls())))

# ------------------------------------------------------------------ C. the booking passes to another operator
gid = row(a)['google_event_id']
clear()
r = eng('move', id=a, date=day(D0 + 10), time='12:00', operator=DEF, notify=True)
c = calls()
check('C1 to another operator: MOVED to his calendar and then updated, never deleted and made again', r.get('status') == 'ok' and short(c) == [('POST', ALTRO, 'move'), ('PATCH', 'primary', '')], (r, short(c)))
check('C2 same event, new calendar, right version', row(a)['google_event_id'] == gid and fits(a, 'primary') and row(a)['operator_id'] == str(DEF), (row(a), meta(a)))
check('C3 the move itself tells nobody (the update does, when the staff asks)', bool(c) and 'none' in c[0][3] and 'all' in c[-1][3], [x[3] for x in c])
fail('move')
clear()
r = eng('move', id=a, date=day(D0 + 10), time='12:00', operator=ANNA)
fail()
check('C4 Google refuses the move: the booking changes operator, the event stays where it is and is updated THERE', r.get('status') == 'ok' and row(a)['operator_id'] == str(ANNA) and short(calls())[-1:] == [('PATCH', 'primary', '')] and fits(a, 'primary'), (r, short(calls()), row(a), meta(a)))
eng('move', id=a, date=day(D0 + 10), time='12:30')
check('C5 the next change, whatever it is, puts it right by itself', fits(a, ALTRO), (row(a), meta(a)))
fail('move_lost')
clear()
r = eng('move', id=a, date=day(D0 + 10), time='12:00', operator=DEF)
fail()
check('C6 the move is done but the answer is lost: found in the new calendar and updated there', r.get('status') == 'ok' and short(calls())[-1:] == [('PATCH', 'primary', '')] and fits(a, 'primary'), (r, short(calls()), row(a), meta(a)))

# ------------------------------------------------------------------ D. the calendar of the operator changes afterwards
r, a3 = new(ANNA, '16:30')
sql('UPDATE %s SET google_write_calendar=NULL WHERE id=%d' % (OP, ANNA))
clear()
r = eng('move', id=a3, date=day(D0 + 10), time='17:00')
check('D1 Anna has no calendar of her own any more: at the next change her event follows, moved and not made again', r.get('status') == 'ok' and short(calls()) == [('POST', ALTRO, 'move'), ('PATCH', 'primary', '')] and fits(a3, 'primary'), (r, short(calls())))
clear()
r = eng('cancel', id=a2)
check('D2 ... and really taken away from there when cancelled', r.get('google') is True and short(calls()) == [('DELETE', ALTRO, '')] and meta(a2) == {}, (r, short(calls())))
sql("UPDATE %s SET google_write_calendar='%s' WHERE id=%d" % (OP, ALTRO, ANNA))

# ------------------------------------------------------------------ E. a calendar that is not of the account
WARN = ('calendario Google scelto', 'Google calendar chosen')
warned = lambda: [x for x in (mail_text(y) for y in mails()) if any(w in ' '.join(x.split()) for w in WARN)]
EVE = add_op('eve', ALIEN)
clear()
r, e = new(EVE, '10:00')
w = warned()
check('E1 a calendar of somebody else written in the database: refused, the event goes to the calendar of the connection', r.get('status') == 'ok' and not [x for x in calls() if x[1] == ALIEN] and fits(e, 'primary'), (r, short(calls())))
check('E2 the staff is told, once, without the address of the calendar', len(w) == 1 and 'Eve' in w[0] and ALIEN not in w[0], (len(w), len(mails())))
lg = jx('cat /var/www/html/administrator/logs/webgbooking.php 2>/dev/null')
check('E3 a line in the log, no address', 'calendar of operator %d' % EVE in lg and ALIEN not in lg, lg[-300:])
clear()
r, e2 = new(EVE, '11:00')
check('E4 the second time no second email', r.get('status') == 'ok' and warned() == [], '')
jx("echo '%s' > %scalendars.json" % (json.dumps([{'id': 'owner@wgbtest.invalid', 'primary': True, 'accessRole': 'owner'}, {'id': ALTRO, 'accessRole': 'writer'}, {'id': READER, 'accessRole': 'reader'}]), F))
sql("UPDATE %s SET google_write_calendar='%s' WHERE id=%d" % (OP, READER, EVE))
r, e3 = new(EVE, '14:00')
check('E5 a calendar the account can only read is refused as well', r.get('status') == 'ok' and fits(e3, 'primary'), (r, row(e3)))
sql("UPDATE %s SET google_write_calendar='owner@wgbtest.invalid' WHERE id=%d" % (OP, EVE))
clear()
r, e4 = new(EVE, '15:00')
check('E6 the address of the account IS the main calendar: nothing to ask, nothing to move', r.get('status') == 'ok' and short(calls()) == [('POST', 'primary', '')], short(calls()))

# ------------------------------------------------------------------ F. Google does not say which calendars there are
sql("DELETE FROM joom_webgbooking_kv WHERE k LIKE 'gcals:%'")
fail('calendarlist')
clear()
r, f = new(ANNA, '16:00')
check('F1 no list: the booking is taken, no event is written anywhere, the step stays to do', r.get('status') == 'ok' and not [x for x in calls() if x[0] == 'POST'] and row(f)['google_event_id'] in ('', 'NULL') and row(f)['fx_state'] == 'retry', (r, short(calls()), row(f)))
fail()
sql("UPDATE %s SET fx_last='2026-01-01 00:00:00' WHERE id=%d" % (BK, f))
jx("php /tmp/mock/events_unit.php engine '{\"m\":\"retryEffects\"}'")
check('F2 the task writes it as soon as Google answers, on the calendar of Anna', fits(f, ALTRO) and row(f)['fx_state'] != 'retry', (row(f), meta(f)))

fail('events_lost')
r, h = new(ANNA, '09:00')
fail()
check('F3 the event is made but the answer is lost: where it went is written down', r.get('status') == 'ok' and row(h)['google_event_id'] in ('', 'NULL') and row(h)['gcal_calendar'] == ALTRO, (r, row(h)))
sql('UPDATE %s SET google_write_calendar=NULL WHERE id=%d' % (OP, ANNA))
sql("UPDATE %s SET fx_last='2026-01-01 00:00:00' WHERE id=%d" % (BK, h))
fail('quota')
clear()
jx("php /tmp/mock/events_unit.php engine '{\"m\":\"retryEffects\"}'")
fail()
check('F3b Google answers "too many calls" when asked where it is: not known, so nothing is made', not [x for x in calls() if x[0] == 'POST'] and row(h)['fx_state'] == 'retry' and row(h)['gcal_calendar'] == ALTRO, (short(calls()), row(h)))
sql("UPDATE %s SET fx_last='2026-01-01 00:00:00' WHERE id=%d" % (BK, h))
clear()
jx("php /tmp/mock/events_unit.php engine '{\"m\":\"retryEffects\"}'")
c = [x for x in short(calls()) if x[0] == 'POST']
check('F4 Anna changes calendar before the retry: the same event is found and moved, not a second one', c == [('POST', ALTRO, 'move')] and fits(h, 'primary') and row(h)['fx_state'] != 'retry', (short(calls()), row(h), meta(h)))
sql("UPDATE %s SET gcal_calendar='%s' WHERE id=%d" % (BK, ALTRO, h))
jx("echo move > %sgoogle_fail" % F)
r = eng('move', id=h, date=day(D0 + 10), time='09:30')
fail()
check('F5 the site believes the event is in the old calendar: found in the one of the operator and updated', r.get('status') == 'ok' and fits(h, 'primary'), (r, row(h), meta(h)))
sql("UPDATE %s SET gcal_calendar='%s' WHERE id=%d" % (BK, ALTRO, h))
r = eng('cancel', id=h)
check('F6 ... and cancelling takes it away for real, no event left behind', r.get('google') is True and meta_of(GID(h)) is None, (r, row(h)))
sql("UPDATE %s SET google_write_calendar='%s' WHERE id=%d" % (OP, ALTRO, ANNA))

# ------------------------------------------------------------------ G. the time of its own event
ZOE = add_op('zoe', 'primary', [ALTRO])
r, z = new(ZOE, '10:00', d=11)
o = datetime.datetime.fromisoformat(sql('SELECT start_utc FROM %s WHERE id=%d' % (BK, z)))
iso = lambda x: x.strftime('%Y-%m-%dT%H:%M:%SZ')
jx("echo '%s' > %sbusy.json" % (json.dumps({ALTRO: [[iso(o), iso(o + datetime.timedelta(minutes=30))]]}), F))
# another person at the same minute is the case where only this check stands between the two appointments
r1 = eng('slots', service=SVC, **{'from': day(D0 + 11), 'op': ZOE})
sql("UPDATE %s SET booking_time='11:00', start_utc=DATE_ADD(start_utc, INTERVAL 60 MINUTE), end_utc=DATE_ADD(end_utc, INTERVAL 60 MINUTE) WHERE id=%d" % (BK, z))
jx("echo '%s' > %sbusy.json" % (json.dumps({ALTRO: [[iso(o + datetime.timedelta(minutes=60)), iso(o + datetime.timedelta(minutes=90))]]}), F))
sql("UPDATE joom_webgbooking_eventtypes SET duration='60' WHERE id=%d" % SVC)
sql('UPDATE %s SET duration_min=60, end_utc=DATE_ADD(start_utc, INTERVAL 60 MINUTE) WHERE id=%d' % (BK, z))
r2 = eng('move', id=z, date=day(D0 + 11), time='10:30')
r3 = eng('move', id=z, date=day(D0 + 11), time='14:00')
check('G1 busy at the very time of the booking in a calendar where its event is NOT: it is another appointment, and stays busy', r.get('status') == 'ok' and r2.get('status') == 'taken' and r3.get('status') == 'ok', (r, r2, r3))
jx('rm -f %sbusy.json' % F)

# ------------------------------------------------------------------ tidy
jx('rm -f %sstrict_cal %scalendars.json /var/www/html/administrator/logs/webgbooking.php' % (F, F))
sql('DELETE FROM joom_webgbooking_service_operator')
sql('DELETE FROM %s WHERE is_default=0' % OP)
sql("DELETE FROM joom_webgbooking_eventtypes WHERE slug='g2'")
sql('DELETE FROM %s' % BK)
print('RESULT pass=%d fail=%d' % (RES['pass'], RES['fail']))
