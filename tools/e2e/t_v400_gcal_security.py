"""0.40.0, the hostile side of the sync with Google Calendar (package Studio). What t_v400_sync.py already proves of the address is not repeated here.
  A  the address Google notifies: a thousand notifications in a row, true and false, never slow, never more than one reading every ten seconds, nothing in the answer
  B  the screen "Google Calendar sync": who opens it, who may press "Realign now", the token in four forms, GET, names in escape, an action that does not exist
  C  licence not valid: the calendars go on, the button does not
  D  a secretary with some of the providers sees and closes only what is theirs
Needs the core and Studio installed with the pretended Google (adv.sh). Never touches a real site.
  python t_v400_gcal_security.py <port> <prefix>"""
import concurrent.futures
from t_pack_lib import *

ANNA, BEA = 'anna@example.invalid', 'bea@example.invalid'
XSS = '"><img src=x onerror=alert(1)>@example.invalid'
reset_env()
google_start(['primary', ANNA, BEA, XSS])
probe_start()
clean()
licence('valid', 'studio')
sql("INSERT INTO joom_webgbooking_eventtypes (slug,title,state,listed,duration,location,created,modified) VALUES ('g8','Visita',1,1,'30','phone',NOW(),NOW())")
SVC = int(sql("SELECT id FROM joom_webgbooking_eventtypes WHERE slug='g8'"))
MON = day(next(n for n in range(10, 17) if datetime.date.fromisoformat(day(n)).weekday() == 0))
A, B, C = add_op(SVC, 'anna', ANNA), add_op(SVC, 'bea', BEA), add_op(SVC, 'carla', XSS)
sql("REPLACE INTO %s (k,v,updated) VALUES ('gsync:root','https://prova.example.invalid/','2026-01-01')" % KV)
tick()
sh(['docker', 'exec', '-i', J, 'sh', '-c', 'cat > /tmp/push_unit.php'], inp=open(os.path.join(HERE, 'mock', 'push_unit.php'), 'rb').read())
ERR0 = php_errors()
chans = mock('state')['channels']
c = chan(ANNA)
H = {'X-Goog-Channel-ID': c['channel_id'], 'X-Goog-Resource-ID': c['resource_id'], 'X-Goog-Channel-Token': chans[c['channel_id']]['token'], 'X-Goog-Resource-State': 'exists'}
dirty = lambda: sql('SELECT COALESCE(SUM(dirty),0) FROM ' + CH)

# ------------------------------------------------------------------ A. the address
other = chan(BEA)
for what, h in {'the secret of another channel': {**H, 'X-Goog-Channel-Token': chans[other['channel_id']]['token']}, 'the name in capitals': {**H, 'X-Goog-Channel-ID': c['channel_id'].upper()},
                'the name of a calendar without a channel': {**H, 'X-Goog-Channel-ID': 'poll-' + '0' * 40}, 'a huge state': {**H, 'X-Goog-Resource-State': 'e' * 5000}, 'a huge resource': {**H, 'X-Goog-Resource-ID': 'r' * 6000},
                'an empty secret': {**H, 'X-Goog-Channel-Token': ''}}.items():
    sql('UPDATE %s SET dirty=0' % CH)
    r = push(h)
    check('A1 404, empty, nothing done: ' + what, r[0] == 404 and r[1] == b'' and dirty() == '0', (r[0], r[1][:80], dirty()))
r = push({}, data=urllib.parse.urlencode({'channel': H['X-Goog-Channel-ID'], 'resource': H['X-Goog-Resource-ID'], 'token': H['X-Goog-Channel-Token'], 'state': 'exists', 'HTTP_X_GOOG_CHANNEL_ID': H['X-Goog-Channel-ID']}).encode())
check('A1b the right values in the body instead of the headers: 404', r[0] == 404 and dirty() == '0', r[0])

fail('events')          # and Google does not even answer: the notifications must not notice
clear()
sql('UPDATE %s SET dirty=0, last_try=UTC_TIMESTAMP() WHERE state=1' % CH)
bad = {**H, 'X-Goog-Channel-Token': 'x' * 43}
with concurrent.futures.ThreadPoolExecutor(4) as ex:
    rs = list(ex.map(lambda n: (n % 2, push(H if n % 2 else bad)), range(1000)))
check('A2 a thousand in a row, half true and half false: each its answer', all(r[0] == (200 if ok else 404) and r[1] == b'' for ok, r in rs), {(ok, r[0]) for ok, r in rs})
times = sorted(r[3] for _, r in rs)
check('A2b they never wait for Google: the median under 0.4 s with four at a time', times[500] < 0.4, (times[500], times[990]))
check('A2c not one reading started by them, one mark on one calendar', 'syncToken' not in log() and 'events' not in log() and dirty() == '1', (dirty(), log()[-300:]))
fail()
one = lambda **k: json.loads(jx("php /tmp/push_unit.php %s" % shlex.quote(json.dumps({'channel': H['X-Goog-Channel-ID'], 'resource': H['X-Goog-Resource-ID'], 'token': H['X-Goog-Channel-Token'], 'state': 'exists', **k}))).strip().splitlines()[-1])
sql('UPDATE %s SET last_try=DATE_SUB(UTC_TIMESTAMP(), INTERVAL 3 SECOND), errors=0' % CH)
check('A3 read three seconds ago: accepted, not read again', one() == {'status': 200, 'consume': 0}, one())
sql('UPDATE %s SET last_try=DATE_SUB(UTC_TIMESTAMP(), INTERVAL 11 SECOND)' % CH)
check('A3b eleven seconds ago: this calendar, once', one() == {'status': 200, 'consume': int(c['id'])}, one())
check('A3c the greeting never starts a reading', one(state='sync') == {'status': 200, 'consume': 0})
sql('UPDATE %s SET errors=2' % CH)
check('A3d a calendar in error waits for its turn', one() == {'status': 200, 'consume': 0}, one())
check('A3e false values never start a reading', one(token='x')['status'] == 404 and one(channel=['a'])['status'] == 404 and one(method='GET')['status'] == 404)
sql('UPDATE %s SET errors=0' % CH)

# ------------------------------------------------------------------ B. the screen
G = {n: acl({'group': 'wgb ' + n})['id'] for n in ('tutto', 'legge', 'nuda', 'sede')}
rules = lambda **k: set_rules({a.replace('__', '.'): {str(G[g]): 1 for g in gs} for a, gs in k.items()})
rules(core__manage=G, webgbooking__structure=['tutto', 'legge'], webgbooking__agenda__view=['tutto', 'legge'], webgbooking__booking__edit=['tutto'])
for n in G:
    add_user('wgb' + n, group=G[n])
adm = admin_login()
S = {n: login('wgb' + n, PW) for n in G}
SY = V('sync')
h = adm.get(SY)
check('B1 the administrator sees the four calendars and the button', h.count('<th scope="row">') == 4 and 'sync.realign' in h, h.count('<th scope="row">'))
check('B1b the name of a calendar is text', '<img src=x' not in h and '&lt;img src=x' in h)
check('B1c no secret, no name of a channel, no token of Google on the page', not any(v['token'] in h or k in h for k, v in chans.items()) and c['resource_id'] not in h and c['token_hash'] not in h)
check('B2 the structure is enough: seen, with the button', 'wgbSyncList' in S['legge'].get(SY) and 'sync.realign' in S['legge'].get(SY))
for n in ('nuda', 'sede'):
    r = raw(S[n], 'GET', SY)
    check('B3 without the structure: 403 (%s)' % n, r[0] == 403 and ANNA not in r[2], r[0])


def realign(sess, tk, method='POST', action='sync.realign'):
    d = {'action': action}
    if tk:
        d[tk] = '1'
    return raw(sess, method, SUBMIT('sync') + ('&' + urllib.parse.urlencode(d) if method == 'GET' else ''), d if method == 'POST' else None)


asked = lambda: 'events' in log()
clear()
for what, a in {'no token': (adm, ''), 'a made-up token': (adm, '0' * 32), 'the token of another person': (adm, csrf(S['legge'])), 'GET with the right token': (adm, csrf(adm), 'GET')}.items():
    r = realign(*a)
    check('B4 refused and nothing read: ' + what, r[0] in (303, 403, 405) and not asked(), (r[0], r[1].get('Location')))
for n in ('nuda', 'sede'):
    r = realign(S[n], csrf(S[n]))
    check('B5 with his own token, without the permission: 403 (%s)' % n, r[0] == 403 and not asked(), r[0])
r = realign(adm, csrf(adm), action='sync.elsewhere')
check('B6 an action that does not exist does nothing, and says so on this page', r[0] == 303 and 'view=sync' in r[1].get('Location', '') and not asked(), (r[0], r[1].get('Location')))
r = realign(S['legge'], csrf(S['legge']))
check('B7 with the structure: every calendar is read from the start', r[0] == 303 and asked() and 'syncToken' not in log() and sql('SELECT COUNT(*) FROM %s WHERE state=1 AND errors=0 AND sync_token IS NOT NULL' % CH) == '4', (r[0], sql('SELECT calendar_id,errors,sync_token FROM ' + CH)))

# ------------------------------------------------------------------ C. the licence
b = new(SVC, A, '10:00', MON)
for state in ('expired', 'unknown'):
    licence(state, 'studio')
    h = adm.get(SY)
    clear()
    r = realign(adm, csrf(adm))
    check('C1 licence %s: the calendars are listed, the button is not there, by hand 403' % state, 'wgbSyncList' in h and 'sync.realign' not in h and r[0] == 403 and not asked(), r[0])
sql("REPLACE INTO %s (k,v,updated) VALUES ('gsync:root','https://localhost:%s/','2026-01-01')" % (KV, PORT))
adm.get(SY)
check('C1b one visit in http does not take the https address of the same site away', sql("SELECT v FROM %s WHERE k='gsync:root'" % KV) == 'https://localhost:%s/' % PORT)
tick()
c = chan(ANNA)
H = {**H, 'X-Goog-Channel-ID': c['channel_id'], 'X-Goog-Resource-ID': c['resource_id'], 'X-Goog-Channel-Token': mock('state')['channels'][c['channel_id']]['token']}
drag(b, '11:00', '11:30', MON)
r = push(H)
tick(dirty=False)
check('C2 and the calendar is still followed: a booking moved there is moved here', r[0] == 200 and row(b)['booking_time'] == '11:00', row(b))
licence('valid', 'studio')

# ------------------------------------------------------------------ D. a secretary for some of the providers
perm(A, view=(G['sede'],), edit=(G['sede'],))
perm(B, view=(G['sede'],), edit=(G['sede'],))
ids = {}
for n, op in (('A', A), ('B', B), ('C', C)):
    x, ids[n] = new(SVC, op, '15:00', MON), new(SVC, op, '16:00', MON)
    sql("UPDATE %s SET customer_name='Cliente %s' WHERE id=%d" % (BK, n, ids[n]))
tick()
for i in ids.values():
    drag(i, '15:00', '15:30', MON)
tick()
check('D0 three bookings to look at', all(row(i)['review_why'] == 'slot' for i in ids.values()), [row(i) for i in ids.values()])
s = S['sede']
h = s.get(V('agenda', '&check=1'))
check('D1 the secretary sees those of the two providers, not the third', 'Cliente A' in h and 'Cliente B' in h and 'Cliente C' not in h)
seen = lambda i: (re.findall(r'name="seen" value="([^"]*)"', adm.get(V('agenda', '&layout=booking&id=%d' % i))) or [''])[0]
close = lambda i: raw(s, 'POST', SUBMIT(), {'action': 'booking.checked', 'id': str(i), 'seen': seen(i), csrf(s): '1'})
r = close(ids['C'])
check('D2 not even by hand with the right values', row(ids['C'])['review_why'] == 'slot', r[0])
r = close(ids['B'])
check('D3 and closes those of theirs', row(ids['B'])['review_why'] in NONE, (r[0], row(ids['B'])))
check('Z no PHP error', php_errors() == ERR0, (ERR0, php_errors()))
probe_stop()
clean()
google_start(['primary'])
print('RESULT pass=%d fail=%d' % (RES['pass'], RES['fail']))
