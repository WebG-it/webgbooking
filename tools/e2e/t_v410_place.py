"""0.41.0 C2, the place on the public page.
  A  one place, or a service that is not held in person, or one with its own list of places: the configuration is the one of always
  B  two places: the question, who works where, closed places, shifts that are over, extra openings
  C  the links: /prenota/<place>, /prenota/<place>/<service>, /prenota/<place>/<service>/<operator>, and the long addresses
  D  the elements: a fixed place in the form and in the button "first opening"
  E  the page that moves an appointment: the times of THAT appointment
  F  the page itself, driven in jsdom (js/wgb_place_flow.js; WGB_JSDOM = the folder with node_modules/jsdom)
python t_v410_place.py <port> <prefix>"""
import os, subprocess, tempfile
src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 't_v410_rooms.py'), encoding='utf-8').read()
exec(src[:src.index("print('--- A. schema')")])   # the same helpers, the same clean site

HERE = os.path.dirname(os.path.abspath(__file__))
WGB = os.path.join(HERE, '..', '..', 'src', 'plg_system_webgbooking', 'yootheme', 'elements', 'booking', 'assets', 'wgb.js')


def held(sid, loc='place'):
    sql("UPDATE joom_webgbooking_eventtypes SET location='%s' WHERE id=%d" % (loc, sid))


def cfg_at(path):
    st, h, b = http_get(path)
    m = re.search(r'data-wgb="([^"]+)"', b)
    return json.loads(html.unescape(m.group(1))) if st == 200 and m else st


def titles(c):
    return [p['title'] for p in c.get('places', [])]


def element(which, props):
    """The real template of an element, rendered in the container."""
    name = 'c2el'
    jx("printf %s " + shlex.quote(json.dumps({name: props})) + " > /tmp/c2el.json; sed 's#elements/booking/templates#elements/" + which + "/templates#' /tmp/mock/render_el.php > /tmp/mock/render_c2.php; php /tmp/mock/render_c2.php /tmp/c2el.json; chmod -R a+rX /var/www/html/wgbtest")
    return Sess().get('%s/wgbtest/%s.html' % (BASE, name))


def days_of(tag, frm=None, to=None, token=None):
    out = Sess().post(AJAX + '&action=month', {'action': 'month', 'from': frm or D, 'to': to or D, 'token': token or of(tag, 'manage_token')[0]})
    return json.loads(out)


LOCKEYS = {'places', 'askPlace', 'place'}
print('--- A. as always')
P, Q = operator('rossi'), operator('bianchi')
sP = service('visita-p', P)
held(sP)
shift(P, 540, 660)
one = cfg_at('/prenota/visita-p')
check('A1 one place: no key, no step, no word about it', not LOCKEYS & set(one) and 'steps' not in one and 'stepPlace' not in one['labels'], sorted(one))
check('A1b and no page of the place', http_get('/prenota/%s' % sql('SELECT slug FROM joom_webgbooking_locations WHERE id=%d' % LOCA))[0] == 404)
h = element('first', {'event_type': sP, 'event_place': sql('SELECT slug FROM joom_webgbooking_locations WHERE id=%d' % LOCA)})
u = html.unescape(re.search(r'<a [^>]*href="([^"]+)"', h).group(1))
check('A1c the button with the only place fixed opens the usual page', re.search(r'(/|event=)visita-p$', u) and http_get(re.sub(r'^https?://[^/]+', '', u))[0] == 200, u)
sql("UPDATE joom_webgbooking_locations SET address='Via Uno 1' WHERE is_default=1")
LOCB = ins('locations', title='Sede <img src=x> B', slug='sede-b', address='Via Due 2', state=1, ordering=1, is_default=0)
LOCC = ins('locations', title='Sede C', slug='sede-c', address='Via Tre 3', state=1, ordering=2, is_default=0)
SLA = sql('SELECT slug FROM joom_webgbooking_locations WHERE id=%d' % LOCA)
check('A2 three places on the site, but the service is held in one: nothing', not LOCKEYS & set(cfg_at('/prenota/visita-p')))
shift(P, 840, 960, None, LOCB)
for way in ('phone', 'meet', 'choice'):
    held(sP, way)
    check('A3 held in two but not in person (%s): nothing' % way, not LOCKEYS & set(cfg_at('/prenota/visita-p')))
held(sP)
sql("UPDATE joom_webgbooking_eventtypes SET inperson=1, inperson_places='[{\"title\":\"Studio\",\"address\":\"Via X 1\"}]' WHERE id=%d" % sP)
c = cfg_at('/prenota/visita-p')
check('A4 a service with its own list of places keeps that one', not LOCKEYS & set(c) and len(c['ways']) == 1, c.get('ways'))
sql('UPDATE joom_webgbooking_eventtypes SET inperson=0, inperson_places=NULL WHERE id=%d' % sP)

print('--- B. two places')
ask = cfg_at('/prenota/visita-p')
check('B1 the question, first, with the two places in order', ask.get('askPlace') is True and [p['id'] for p in ask['places']] == [LOCA, LOCB] and ask['steps'][0]['id'] == 'place' and [s['id'] for s in ask['steps']][1:] == ['day', 'time', 'details'], (ask.get('places'), ask.get('steps')))
check('B2 with name, address and who is there, and no markup', titles(ask)[1] == 'Sede  B' and ask['places'][1]['address'] == 'Via Due 2' and ask['places'][1]['ops'] == [P], ask['places'])
check('B3 the signed keys are still there and the times of each place are its own', slots(ask, D, place=LOCA)[0] == '09:00' and slots(ask, D, place=LOCB)[0] == '14:00')
sql('UPDATE joom_webgbooking_locations SET state=0 WHERE id=%d' % LOCB)
check('B4 a closed place is not offered, and one is no question', not LOCKEYS & set(cfg_at('/prenota/visita-p')))
sql('UPDATE joom_webgbooking_locations SET state=1 WHERE id=%d' % LOCB)
sql("UPDATE joom_webgbooking_schedules SET valid_to='%s' WHERE location_id=%d" % (day(-1), LOCB))
check('B5 a shift that is over does not count', not LOCKEYS & set(cfg_at('/prenota/visita-p')))
sql("UPDATE joom_webgbooking_schedules SET valid_to=NULL, valid_from='%s' WHERE location_id=%d" % (day(200), LOCB))
check('B5b nor one that starts after the last day that can be booked', not LOCKEYS & set(cfg_at('/prenota/visita-p')))
ins('exceptions', scope='operator', scope_id=P, date_from=D2, date_to=D2, start_min=600, end_min=660, kind='open', location_id=LOCC)
check('B6 an extra opening to come does', titles(cfg_at('/prenota/visita-p'))[1:] == ['Sede C'])
sql("UPDATE joom_webgbooking_exceptions SET date_from='%s', date_to='%s'" % (day(-3), day(-3)))
check('B7 one that is over does not', not LOCKEYS & set(cfg_at('/prenota/visita-p')))
sql('DELETE FROM joom_webgbooking_exceptions; UPDATE joom_webgbooking_schedules SET valid_to=NULL, valid_from=NULL')
RB = room('stanza-c', LOCC)
sql('UPDATE joom_webgbooking_schedules SET resource_id=%d WHERE location_id=%d' % (RB, LOCB))
check('B8 the place of a shift with a room is the one of the room', [p['id'] for p in cfg_at('/prenota/visita-p')['places']] == [LOCA, LOCC])
sql('UPDATE joom_webgbooking_schedules SET resource_id=NULL')
sQ = service('visita-q', P, Q)
held(sQ)
shift(Q, 540, 660, None, LOCB)
two = cfg_at('/prenota/visita-q')
check('B9 two operators: the place, then the person', [s['id'] for s in two['steps']][:2] == ['place', 'operator'] and [sorted(p['ops']) for p in two['places']] == [[P], sorted([P, Q])] and two['askOp'], (two['steps'], two['places']))
site = operator('sito')
sql('UPDATE joom_webgbooking_operators SET use_site_hours=1, location_id=%d WHERE id=%d' % (LOCC, site))
sS = service('visita-s', P, site)
held(sS)
check('B10 who follows the hours of the site is at his own place', [p['ops'] for p in cfg_at('/prenota/visita-s')['places']] == [[P], [P], [site]], cfg_at('/prenota/visita-s')['places'])

print('--- C. links')
pin = cfg_at('/prenota/sede-b/visita-p')
check('C1 the link of a place: fixed, no question', isinstance(pin, dict) and pin['place'] == LOCB and pin['askPlace'] is False and len(pin['places']) == 1 and 'steps' not in pin, pin if not isinstance(pin, dict) else (pin.get('place'), pin.get('steps')))
b = http_get('/prenota/sede-b/visita-p')[2]
check('C2 the page says where, escaped', 'Via Due 2' in b and '<img src=x>' not in b)
c = cfg_at('/prenota/sede-b/visita-q/rossi')
check('C3 place, service and operator', isinstance(c, dict) and c['place'] == LOCB and c['operator'] == P and not c.get('askOp'), c if not isinstance(c, dict) else '')
check('C4 an operator who is not there: not found', cfg_at('/prenota/%s/visita-q/bianchi' % SLA) == 404)
c = cfg_at('/prenota/visita-q/rossi')
check('C5 the link of an operator: only his places are asked', isinstance(c, dict) and c['askPlace'] and [p['ops'] for p in c['places']] == [[P], [P]])
check('C6 and with one place only, no question', not LOCKEYS & set(cfg_at('/prenota/visita-q/bianchi')))
check('C7 not found: a place that is not there, one where the service is not held, a service that is not there, one segment too many',
      [http_get(u)[0] for u in ('/prenota/boh/visita-p', '/prenota/sede-c/visita-p', '/prenota/sede-b/boh', '/prenota/visita-p/rossi/altro', '/prenota/sede-b/visita-q/rossi/x')] == [404] * 5)
held(sP, 'phone')
check('C8 a service by phone has no place', http_get('/prenota/sede-b/visita-p')[0] == 404)
held(sP)
sql('UPDATE joom_webgbooking_locations SET state=0 WHERE id=%d' % LOCB)
check('C9 a closed place: not found', http_get('/prenota/sede-b/visita-p')[0] == 404 and http_get('/prenota/sede-b')[0] == 404)
sql('UPDATE joom_webgbooking_locations SET state=1 WHERE id=%d' % LOCB)
st, h, b = http_get('/prenota/sede-c')
check('C10 the page of a place lists what is held there, and the links keep it', st == 200 and 'sede-c/visita-s' in b and 'visita-p' not in b and 'visita-q' not in b and 'Sede C' in b, (st, re.findall(r'href="([^"]*prenota[^"]*)"', b)))
sql('UPDATE joom_webgbooking_eventtypes SET listed=0 WHERE id=%d' % sS)
check('C11 a service out of the list is not told, its link works', http_get('/prenota/sede-c')[0] == 404 and http_get('/prenota/sede-c/visita-s')[0] == 200)
sql('UPDATE joom_webgbooking_eventtypes SET listed=1 WHERE id=%d' % sS)
opt_set('direct_index', '0')
check('C12 list off: no page of the place either', http_get('/prenota/sede-c')[0] == 404)
opt_set('direct_index', '1')
sX = service('sede-b', P)
c = cfg_at('/prenota/sede-b')
check('C13 a service with the same address as a place wins: the links of always', isinstance(c, dict) and c['location'] == 'phone')
b = http_get('/index.php?option=com_webgbooking&view=book&place=sede-b')[2]
u = [html.unescape(x) for x in re.findall(r'href="([^"]*visita-p[^"]*)"', b)]
check('C13b and the links of the place still open it', u and isinstance(cfg_at(u[0].replace(BASE, '')), dict) and cfg_at(u[0].replace(BASE, ''))['place'] == LOCB, u)
sql('DELETE FROM joom_webgbooking_eventtypes WHERE id=%d; DELETE FROM joom_webgbooking_service_operator WHERE service_id=%d' % (sX, sX))
L = '/index.php?option=com_webgbooking&view=book'
check('C14 the long addresses', isinstance(cfg_at(L + '&event=visita-p&place=sede-b'), dict) and cfg_at(L + '&event=visita-p&place=sede-b')['place'] == LOCB and http_get(L + '&event=visita-p&place=boh')[0] == 404 and http_get(L + '&place=sede-c')[0] == 200 and http_get(L + '&place=boh')[0] == 404)
check('C15 the links with capital letters', isinstance(cfg_at('/prenota/Sede-B/Visita-P'), dict))

print('--- D. elements')
cfg_el = lambda h: json.loads(html.unescape(re.search(r'data-wgb="([^"]+)"', h).group(1)))
c = cfg_el(element('booking', {'event_type': sP, 'event_place': 'sede-b'}))
check('D1 the form with a fixed place', c.get('place') == LOCB and c['askPlace'] is False)
c = cfg_el(element('booking', {'event_type': sP, 'event_place': 'sede-c'}))
check('D2 a place where the service is not held pins nothing: the usual question', c.get('askPlace') is True and c['place'] == 0)
c = cfg_el(element('booking', {'event_type': sQ, 'event_place': SLA, 'event_operator': 'bianchi'}))
check('D3 nor one where the fixed operator is not', not LOCKEYS & set(c) and c['operator'] == Q)
h = element('first', {'event_type': sP, 'event_place': 'sede-b'})
f = json.loads(html.unescape(re.search(r'data-wgb-first="([^"]+)"', h).group(1)))
check('D4 the button: the first opening of the place, and its link', '&place=%d' % LOCB in f['url'] and re.search(r'href="[^"]*(sede-b/visita-p|event=visita-p&amp;place=sede-b)"', h), (f, h[-900:]))
r = json.loads(Sess().get(BASE + f['url'].replace(BASE, '') + '&ev=' + urllib.parse.quote(f['ev'], safe='')))
check('D5 and it is a time of that place', r.get('ok') and r['time'] >= '14:00', r)
h = element('first', {'event_type': sP})
check('D6 without a place the button is the one of always', 'place=' not in h and 'sede-b' not in h)

print('--- E. the page that moves an appointment')
check('E0 booked at the second place', bk(ask, D, '14:00', 'e1', place=LOCB) and bk(ask, D, '09:00', 'e2') and bk(two, D, '10:00', 'e3', operator=Q, place=LOCB))
page = Sess().get(AJAX.replace('format=json', 'format=html') + '&action=manage&token=' + of('e1', 'manage_token')[0])
man = cfg_el(page)
e1 = days_of('e1')['days'].get(D, [])
check('E1 who chose the place sees only its times, his own time is not among them and does not block the next', e1 == ['14:30', '15:00', '15:30'], e1)
e2 = days_of('e2')['days'].get(D, [])
check('E2 who did not choose sees every place, without the time taken by others', e2 == ['09:30', '10:00', '10:30', '14:30', '15:00', '15:30'], e2)
e3 = days_of('e3')['days'].get(D, [])
check('E3 the times are those of HIS operator, not of the first of the service', e3 == ['09:00', '09:30', '10:30'], e3)
good = [move('e3', D, t) for t in e3]
check('E4 every time offered is accepted', all(good), good)
check('E5 one that is not offered is refused', not move('e3', D, '14:30') and not move('e1', D, '09:30'))
check('E6 a wrong key: nothing', not days_of('e1', token='0' * 64)['days'])
anon = json.loads(Sess().get(AJAX + '&action=month&from=%s&to=%s&ev=%s' % (D, D, urllib.parse.quote(ask['ev'], safe=''))))
check('E7 the key in the address is not read: the usual public answer', '09:30' in anon['days'][D] and json.loads(Sess().get(AJAX + '&action=month&from=%s&to=%s&ev=%s&token=%s' % (D, D, urllib.parse.quote(ask['ev'], safe=''), of('e1', 'manage_token')[0]))) == anon, anon)
check('E8 odd dates: nothing, no error', all(not days_of('e1', a, b)['days'] for a, b in (('x', D), (D, '2026-1-1'), (D, day(1)))))
wide = days_of('e1', day(0), day(400))['days']
check('E9 a long range stops at the days that can be booked', wide and max(wide) <= day(62), (min(wide), max(wide)) if wide else wide)
check('E10 the page has the row of the place', 'id="wgb-m-where"' in page and 'Via Due 2' in page)
out = json.loads(Sess().post(AJAX + '&action=reschedule', {'token': of('e2', 'manage_token')[0], 'date': D, 'time': '15:30', 'tz': '', 'ts': '0'}))
check('E11 moved to the other place: the answer says where', out.get('ok') and 'Via Due 2' in out.get('where', ''), out)
R1 = room('uno-b', LOCB)
sql('UPDATE joom_webgbooking_schedules SET resource_id=%d WHERE location_id=%d' % (R1, LOCB))
sql('DELETE FROM %s; DELETE FROM %s' % (BK, BR))
shift(Q, 840, 900, R1)
cq = cfg_at('/prenota/visita-q')
ok = bk(cq, D, '14:00', 'r1', operator=Q, place=LOCB) and bk(cq, D, '15:00', 'r2', operator=P, place=LOCB)
check('E12 with rooms: a time whose room is taken by a colleague is not offered', ok and days_of('r2')['days'].get(D) == ['14:30', '15:30'], (ok, days_of('r2')))
sql("UPDATE %s SET status='cancelled' WHERE customer_email='r1@example.invalid'" % BK)
check('E13 a cancelled booking has nowhere to go', not days_of('r1')['days'])
opt_set('cancel_hours', '2400')
check('E14 too late to move: nothing', not days_of('r2')['days'])
opt_set('cancel_hours', '0')

sql('DELETE FROM %s; DELETE FROM %s; DELETE FROM joom_webgbooking_schedules; UPDATE joom_webgbooking_locations SET state=0 WHERE is_default=0' % (BK, BR))
K1, K2, RL = room('polt-uno', None, 'polt'), room('polt-due', None, 'polt'), room('stanza-poi')
sK, sL = service('cura-p', P), service('cura-q', Q)
for s in (sK, sL):
    ins('service_resource', service_id=s, resource_type='polt', qty=1)
shift(P, 540, 660), shift(Q, 540, 660), shift(P, 540, 600, RL, None, 5)
fri = (datetime.date.fromisoformat(D) + datetime.timedelta(days=3)).isoformat()
sql("UPDATE joom_webgbooking_schedules SET valid_from='%s' WHERE resource_id=%d" % (fri, RL))
ck, cl = cfg_at('/prenota/cura-p'), cfg_at('/prenota/cura-q')
ok = bk(ck, D, '09:00', 'k1') and bk(cl, D, '09:30', 'k2')
sql('UPDATE %s SET resource_id=%d WHERE booking_id=%d' % (BR, K1, idof('k2'))), sql('UPDATE %s SET resource_id=%d WHERE id=%d' % (BK, K1, idof('k2')))
w = days_of('k1', D, fri)['days']
check('E15 a room later in the month changes nothing on a day without it: the chair he has is taken then, the time is not offered', ok and links('k1') == [K1] and w.get(D) == ['10:00', '10:30'] and fri in w, (ok, links('k1'), w))
check('E16 and it would be refused; the ones offered are accepted', not move('k1', D, '09:30') and all(move('k1', D, t) for t in w.get(D, [])))
sql('DELETE FROM joom_webgbooking_service_resource WHERE service_id IN (%d,%d); DELETE FROM joom_webgbooking_schedules; UPDATE joom_webgbooking_locations SET state=1' % (sK, sL))
shift(P, 540, 660), shift(P, 840, 960, None, LOCB), shift(Q, 540, 660, None, LOCB)

print('--- F. the page, driven')
sql('DELETE FROM %s; DELETE FROM %s' % (BK, BR))
sql('DELETE FROM joom_webgbooking_schedules WHERE resource_id=%d AND operator_id=%d AND start_min=840; UPDATE joom_webgbooking_schedules SET resource_id=NULL' % (R1, Q))
only, both = service('visita-u', Q), service('visita-w', Q, site)
held(only), held(both)
sql('UPDATE joom_webgbooking_operators SET location_id=%d WHERE id=%d' % (LOCB, site))
cfgs = {'ask': dict(cfg_at('/prenota/visita-p')), 'pin': cfg_at('/prenota/sede-b/visita-p'), 'plain': cfg_at('/prenota/visita-u'), 'two': cfg_at('/prenota/visita-q'), 'site': cfg_at('/prenota/visita-w'), 'manage': man}
cfgs['ask']['places'][0]['title'] = '<i>Uno</i><img src=x>'
with tempfile.NamedTemporaryFile('w', suffix='.json', delete=False, encoding='utf-8') as fh:
    json.dump(cfgs, fh)
r = subprocess.run(['node', os.path.join(HERE, 'js', 'wgb_place_flow.js'), WGB, fh.name, os.environ.get('WGB_JSDOM', '.')], capture_output=True, text=True, encoding='utf-8', timeout=120)
os.unlink(fh.name)
print(r.stdout)
m = re.search(r'RESULT pass=(\d+) fail=(\d+)', r.stdout)
check('F1 the page', m and m.group(2) == '0' and int(m.group(1)) > 20, r.stderr[-600:])

log = jx("cat /var/www/html/administrator/logs/*.php 2>/dev/null | grep -i 'fatal\\|undefined' | head -3")
check('G1 no error in the logs', log.strip() == '', log[:300])
clear()
sql("UPDATE joom_webgbooking_locations SET address='' WHERE is_default=1")
print('RESULT pass=%d fail=%d' % (RES['pass'], RES['fail']))
