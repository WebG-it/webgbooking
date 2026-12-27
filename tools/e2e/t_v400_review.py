"""0.40.0 G7, the changes from Google Calendar somebody has to look at (package Studio of the private repo, view `agenda`; the core closes them: adminReviewDone).
  A  who sees what: the number in the menu, the filter, the note in the booking, the text of the person in escape
  B  who may close: IDOR (A on the bookings of B), "see" without "change", the token in four forms, GET, a doubt that changed meanwhile, twice, a booking cancelled
  C  what goes back to Google: an event deleted there and one of whole days are written again, a time moved over another is not; Google that does not answer
  D  one email to the staff for each doubt, not at each reading
  E  licence not valid: they are seen, not closed
Needs the core and Studio installed with the pretended Google (adv.sh). Never touches a real site.
  python t_v400_review.py <port> <prefix>"""
import threading
from t_pack_lib import *

ANNA, BEA = 'anna@example.invalid', 'bea@example.invalid'
XSS = '<img src=x onerror=alert(1)>'
reset_env()
google_start(['primary', ANNA, BEA])
probe_start()
clean()
licence('valid', 'studio')
sql("INSERT INTO joom_webgbooking_eventtypes (slug,title,state,listed,duration,location,created,modified) VALUES ('g7','Visita',1,1,'30','phone',NOW(),NOW())")
SVC = int(sql("SELECT id FROM joom_webgbooking_eventtypes WHERE slug='g7'"))
D0 = next(n for n in range(10, 17) if datetime.date.fromisoformat(day(n)).weekday() == 0)
MON = day(D0)
A, B = add_op(SVC, 'anna', ANNA), add_op(SVC, 'bea', BEA)
GA, GB, GL = (acl({'group': 'wgb ' + n})['id'] for n in ('anna', 'bea', 'guarda'))
set_rules({'core.manage': {str(g): 1 for g in (GA, GB, GL)}})
perm(A, view=(GA, GL), edit=(GA,))
perm(B, view=(GB, GL), edit=(GB,))
for n, g in (('anna', GA), ('bea', GB), ('guarda', GL)):
    add_user('wgb' + n, group=g)
adm, anna, bea, looks = admin_login(), login('wgbanna', PW), login('wgbbea', PW), login('wgbguarda', PW)
ERR0 = php_errors()

LIST = V('agenda', '&check=1')
ONE = lambda i: V('agenda', '&layout=booking&id=%d' % i)
seen_of = lambda h: (re.findall(r'name="seen" value="([^"]*)"', h) or [''])[0]
count = lambda h: int((re.findall(r'id="wgbAgCheck".*?<span class="badge[^>]*>(\d+)</span>', h, re.S) or ['0'])[0])
menu = lambda h: 'Agenda (' in h


def done(sess, i, seen, tk=None, method='POST', at=None):
    tk = csrf(sess) if tk is None else tk
    d = {'action': 'booking.checked', 'id': str(i), 'seen': seen}
    if tk:
        d[tk] = '1'
    return raw(sess, method, (at or SUBMIT()) + ('&' + urllib.parse.urlencode(d) if method == 'GET' else ''), d if method == 'POST' else None)


def slot_doubt(op, keep, t, t2, name=None):
    """A booking dragged over another one: moved, and to be looked at."""
    i = new(SVC, op, t, MON)
    if name:
        sql('UPDATE %s SET customer_name=%s WHERE id=%d' % (BK, q(name), i))
    tick()
    drag(i, keep, t2, MON)
    tick()
    return i


# ------------------------------------------------------------------ A. who sees what
h = adm.get(V('agenda'))
check('A0 nothing to look at: no filter, no number', 'wgbAgCheck' not in h and not menu(h))
a0 = new(SVC, A, '10:00', MON)
b0 = new(SVC, B, '10:00', MON)
clear()
a1 = slot_doubt(A, '10:00', '15:00', '10:30', 'Mario ' + XSS)
STAFF1 = len(to('@')) - len(to('sync-'))
b1 = slot_doubt(B, '10:00', '15:00', '10:30', 'Lucia Bianchi')
check('A1 two bookings moved over others are to be looked at', row(a1)['review_why'] == 'slot' and row(b1)['review_why'] == 'slot', (row(a1), row(b1)))
h = adm.get(LIST)
check('A2 the administrator sees two, in the menu, in the filter and in the list', count(h) == 2 and 'Agenda (2)' in h and 'Lucia Bianchi' in h and 'Mario' in h, count(h))
check('A2b the name is text, not markup', XSS not in h and '&lt;img' in h)
h = anna.get(LIST)
check('A3 Anna sees hers and nothing of Bea, not even in the number', count(h) == 1 and 'Agenda (1)' in h and 'Mario' in h and 'Lucia Bianchi' not in h, count(h))
h = anna.get(LIST + '&op=%d' % B)
check('A4 asking for the ones of Bea gives nothing of hers', 'Lucia Bianchi' not in h)
h = anna.get(ONE(a1))
check('A5 the booking says why and has the button', seen_of(h).startswith('slot.') and 'booking.checked' in h and XSS not in h, seen_of(h))
h = looks.get(ONE(a1))
check('A6 who may only look sees the reason, not the button', 'alert-' in h and 'booking.checked' not in h and count(looks.get(LIST)) == 2)
SA, SB = seen_of(anna.get(ONE(a1))), seen_of(bea.get(ONE(b1)))

# ------------------------------------------------------------------ B. who may close
state = lambda *l: [row(i)['sync_state'] for i in l]
r = done(anna, b1, SB)
check('B1 Anna on the booking of Bea: not found, nothing changed', state(b1) == ['review'] and r[0] in (403, 404, 303) and 'Lucia' not in r[2] + follow(anna, r), r[0])
r = done(looks, a1, SA)
check('B2 "see" without "change": refused', state(a1) == ['review'], r[0])
other = csrf(bea)
for what, kw in (('no token', {'tk': ''}), ('an invented token', {'tk': 'a' * 32}), ('the token of another session', {'tk': other}), ('GET with the right token', {'method': 'GET'})):
    r = done(anna, a1, SA, **kw)
    check('B3 %s: refused' % what, state(a1) == ['review'], r[0])
r = done(Sess(), a1, SA, tk='')
check('B4 a guest: refused', state(a1) == ['review'], r[0])
for bad in ('', 'gone.0', 'slot.999', "slot' OR '1'='1", 'x' * 5000):
    r = done(anna, a1, bad)
    check('B5 a doubt that is not the one shown (%s): "look again"' % bad[:12], state(a1) == ['review'], r[0])
r = follow(anna, done(anna, a1, 'slot.999'))
check('B5b and it is said', re.search(r'alert-(danger|error)|changed', r) is not None)
CHECKED = "SELECT COUNT(*) FROM joom_action_logs WHERE message_language_key='COM_WEBGBOOKING_LOG_CHECKED_STAFF'"
n0 = int(sql(CHECKED))
clear()
res = []
S2 = login('wgbanna', PW)
ts = [threading.Thread(target=lambda s=s: res.append(done(s, a1, SA))) for s in (anna, S2)]
[t.start() for t in ts]
[t.join() for t in ts]
check('B6 closed by two at once: closed, once', state(a1)[0] in NONE and row(a1)['review_why'] in NONE and int(sql(CHECKED)) == n0 + 1, (row(a1), [x[0] for x in res], sql(CHECKED), n0))
check('B6b nobody is written to and Google is not touched', not to('@') and '"PATCH"' not in log(), to('@'))
check('B6c the time stays', row(a1)['booking_time'] == '10:00' and row(a1)['status'] == 'confirmed')
h = anna.get(LIST)
check('B7 nothing left for Anna, one for Bea', count(h) == 0 and not menu(h) and 'Mario' not in h and count(bea.get(LIST)) == 1)
eng('cancel', id=b1, notify=False)
r = done(bea, b1, SB)
check('B8 cancelled meanwhile: nothing to close, still cancelled', row(b1)['status'] == 'cancelled' and count(bea.get(LIST)) == 0, row(b1))
tick()
check('B9 the next reading does not bring the doubt back', state(a1)[0] in NONE, row(a1))

# ------------------------------------------------------------------ C. what goes back to Google
c1 = new(SVC, A, '12:00', MON)
tick()
ev = row(c1)['google_event_id']
mock('side', {'start': {'date': MON, 'dateTime': None}, 'end': {'date': day(D0 + 1), 'dateTime': None}}, op='update', id=ev)
tick()
check('C1 an event of whole days: to be looked at', row(c1)['review_why'] == 'shape', row(c1))
r = done(anna, c1, seen_of(anna.get(ONE(c1))))
e = json.loads(jx('cat %sevents.json' % F))[ev]
check('C1b checked: in Google it has its hours again', state(c1)[0] in NONE and 'date' not in e['start'] and MON + 'T12:00' in e['start'].get('dateTime', '') and row(c1)['gcal_etag'] not in ('!', '-'), (e['start'], row(c1)))
tick()
check('C1c and it is not a change to look at again', state(c1)[0] in NONE and row(c1)['booking_time'] == '12:00', row(c1))


def lost(i):
    """The state after a calendar emptied: event deleted there, booking kept and to be looked at."""
    mock('side', op='delete', id=row(i)['google_event_id'])
    tick()
    for l in sql("SELECT v FROM %s WHERE k='gdel:%d'" % (KV, i)).splitlines():
        sql("UPDATE %s SET v=%s WHERE k='gdel:%d'" % (KV, q(json.dumps({**json.loads(l), 'quiet': True})), i))
    ripe()
    tick()


c2 = new(SVC, A, '16:00', MON)
tick()
clear()
lost(c2)
check('C2 the event is gone and the booking stays, to be looked at', row(c2)['review_why'] == 'gone' and row(c2)['gcal_etag'] == '-' and not to('sync-'), row(c2))
tick()
check('C2b nobody has looked yet: it is not put back', row(c2)['gcal_etag'] == '-', row(c2))
r = done(anna, c2, seen_of(anna.get(ONE(c2))))
check('C2c checked: the event is in the calendar again', row(c2)['google_event_id'] in mock('state')['meta'] and row(c2)['gcal_etag'] not in ('-', '!') and state(c2)[0] in NONE, row(c2))
tick()
ripe()
tick()
check('C2d and the booking is still there', row(c2)['status'] == 'confirmed' and not waiting(), row(c2))
c3 = new(SVC, A, '16:30', MON)
tick()
lost(c3)
s = seen_of(anna.get(ONE(c3)))
fail('events')
h = follow(anna, done(anna, c3, s))
check('C3 Google does not answer: closed here, and it is said that the calendar comes later', state(c3)[0] in NONE and 'alert-warning' in h and row(c3)['gcal_etag'] == '-', row(c3))
fail()
sql('UPDATE %s SET last_try=NULL,errors=0' % CH)
tick()
check('C3b at the next turn the event is back', row(c3)['google_event_id'] in mock('state')['meta'] and row(c3)['gcal_etag'] not in ('-', '!'), row(c3))
c4 = new(SVC, A, '17:00', MON)
tick()
lost(c4)
eng('move', id=c4, date=MON, time='17:30', notify=False)
check('C4 moved from the panel instead: the doubt is closed and the event is back at the new time', state(c4)[0] in NONE and row(c4)['google_event_id'] in mock('state')['meta'] and '17:30' in json.loads(jx('cat %sevents.json' % F))[row(c4)['google_event_id']]['start']['dateTime'], row(c4))

# ------------------------------------------------------------------ D. one email for each doubt
check('D1 the staff had one email for the first doubt', STAFF1 == 1, STAFF1)
clear()
d1 = slot_doubt(A, '10:00', '11:00', '10:30')
n = len(to('@')) - len(to('sync-'))
tick()
mock('expire_tokens')
tick()
check('D2 read again and again: still one', n == 1 and len(to('@')) - len(to('sync-')) == 1, to('@'))

# ------------------------------------------------------------------ E. the licence
s = seen_of(anna.get(ONE(d1)))
licence('expired', 'studio')
h = anna.get(LIST)
o = anna.get(ONE(d1))
check('E1 licence over: they are seen', count(h) == 1 and 'alert-' in o, count(h))
check('E1b without the button', 'booking.checked' not in o)
r = done(anna, d1, s)
check('E2 and a request made by hand closes nothing', state(d1) == ['review'], r[0])
licence('valid', 'studio')
r = done(anna, d1, s)
check('E3 licence back: closed', state(d1)[0] in NONE, r[0])
check('Z no error of PHP', php_errors() == ERR0, php_errors() - ERR0)

fail()
set_rules({})
clean()
google_start([])
jx('rm -f %scalendars.json' % F)
probe_stop()
print('RESULT pass=%d fail=%d' % (RES['pass'], RES['fail']))
