"""0.41.0 C3, the room in the weekly hours and in the special days of an operator (WebG Booking Advance: Studio 1.2.0).
  A  no rooms: no column, no field, saving works as always
  B  the room is chosen, saved, read back and not lost by another save; the booking takes it and the colleague gives way
  C  several places: the room says the place, one of another place is refused, the planner agrees
  D  what is off, gone, a device; the sentences for a room that is closed; hostile input
  E  an extra opening with a room: saved, kept, dropped by a day off
  F  the web services: read, written, a round trip loses nothing
  G  a user of one operator only: his hours with a room, nobody else's
  H  the form in jsdom: the room moves the place, the place drops the room (WGB_JSDOM = the folder with node_modules/jsdom)
python t_v410_schedule_room.py <port> <prefix>     (run after redeploy.sh; WGB_E2E_ADMIN_PASS must be set; WGB_ADVANCE_DIR = the clone of Studio)"""
import os
src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 't_v380_schedule_admin.py'), encoding='utf-8').read()
exec(src[:src.index("print('--- A. screens')")])   # the same helpers, Studio installed, a clean site

BK = 'joom_webgbooking_bookings'
SC = 'joom_webgbooking_schedules'


def ins(table, **f):
    v = lambda x: 'NULL' if x is None else q(x)
    return int(sql('INSERT INTO joom_webgbooking_%s (%s) VALUES (%s); SELECT MAX(id) FROM joom_webgbooking_%s' % (table, ','.join(f), ','.join(v(x) for x in f.values()), table)))


def room(slug, loc=None, typ='room', state=1, title=None, hours=None):
    return ins('resources', title=title or slug, slug=slug, type=typ, capacity=1, state=state, ordering=0, location_id=loc, hours=hours)


def stored(op):
    return sql('SELECT IFNULL(GROUP_CONCAT(weekday,":",start_min,":",IFNULL(location_id,"n"),":",IFNULL(resource_id,"n") ORDER BY weekday,start_min),"") FROM %s WHERE operator_id=%d' % (SC, op))


def page_of(op, s=None):
    return (s or adm).get(V('schedule', '&operator=%d' % op))


def line(h, start):
    """The row of the table that begins at this time."""
    return next((r for r in re.findall(r'<tr data-wgb-spot>.*?</tr>', h, re.S) if 'value="%s"' % start in r), '')


def chosen(row, field):
    m = re.search(r'<select[^>]*\[%s\]".*?</select>' % field, row, re.S)
    m = m and re.search(r'<option value="(\d*)"[^>]*selected', m.group(0))
    return m.group(1) if m else ''


def options(h, name):
    m = re.search(r'<select[^>]*name="%s".*?</select>' % re.escape(name), h, re.S)
    return re.findall(r'<option value="(\d*)"', m.group(0)) if m else None


W = lambda **k: dict(dict(weekday='1', start='09:00', end='12:00'), **k)

print('--- A. no rooms')
h = page_of(ANNA)
check('A1 no column and no field for the room', 'wgbScheduleTable' in h and '[room]' not in h and 'data-wgb-room' not in h)
check('A1b nor in the special days', 'jform[room]' not in adm.get(V('exceptions', '&layout=edit&id=0')))
sch_post(adm, tk, ANNA, [W()])
check('A2 saved as always', stored(ANNA) == '1:540:n:n', stored(ANNA))
check('A3 slots as always for Anna alone', (sql('DELETE FROM joom_webgbooking_service_operator WHERE operator_id=%d' % BOB), slots(cfg, MON))[1] == grid([(540, 720)]))
room('ecografo', None, 'device')
check('A4 with a device only there is still no room to choose', '[room]' not in page_of(ANNA))

print('--- B. one place')
R1 = room('uno', None, title='Stanza <b>1</b> & "x"')
R2 = room('due')
h = page_of(ANNA)
ln = line(h, '09:00')
check('B1 the column is there, escaped, with the two rooms and not the device', options(ln, re.search(r'name="(jform\[rows\]\[\d+\]\[room\])"', ln).group(1)) == ['', str(R2), str(R1)] and 'Stanza &lt;b&gt;1&lt;/b&gt;' in h and 'Stanza <b>' not in h, ln[:600])
check('B1b no place column with one place', '[location]' not in h)
page = follow(adm, sch_post(adm, tk, ANNA, [W(room=str(R1)), W(weekday='2')]))
check('B2 saved, only where it was chosen', stored(ANNA) == '1:540:n:%d,2:540:n:n' % R1 and 'Saved' in page, stored(ANNA))
h = page_of(ANNA)
check('B3 read back', chosen(line(h, '09:00'), 'room') == str(R1))
fields = {k: html.unescape(v) for k, v in re.findall(r'<input[^>]*name="(jform\[rows\][^"]+)"[^>]*value="([^"]*)"', h) if '[del]' not in k}
for sel in re.findall(r'<select.*?</select>', h, re.S):
    n = re.search(r'name="(jform\[rows\][^"]+)"', sel)
    if n:
        m = re.search(r'<option value="(\d*)"[^>]*selected', sel)
        fields[n.group(1)] = m.group(1) if m else ''
was = stored(ANNA)
raw(adm, 'POST', SUBMIT('schedule'), dict(fields, **{'action': 'schedule.save', 'operator': str(ANNA), 'jform[use_site_hours]': '0', tk: '1'}))
check('B4 the page saved again as it is: nothing is lost', stored(ANNA) == was, (was, stored(ANNA)))
sch_post(adm, tk, BOB, [W(room=str(R1))])
sql('REPLACE INTO joom_webgbooking_service_operator (service_id,operator_id,visible,ordering) VALUES (%d,%d,1,1)' % (svc, BOB))
cfg = direct_cfg('visita')
ok = book(None, MON, '09:00', email='c3a@example.invalid', phone='0612345678', cfg=cfg)
row = sql("SELECT operator_id,resource_id FROM %s WHERE customer_email='c3a@example.invalid'" % BK).split('\t')
check('B5 the booking takes the room of the stretch', ok.get('ok') is True and row[1:] == [str(R1)], (ok, row))
check('B6 and the colleague in the same room gives way: the time is gone for both', '09:00' not in slots(cfg, MON) and '10:00' in slots(cfg, MON), slots(cfg, MON))
sch_post(adm, tk, BOB, [W(room=str(R2))])
check('B7 in another room he can be booked', '09:00' in slots(cfg, MON), slots(cfg, MON))
sql('DELETE FROM %s' % BK)

print('--- C. several places')
LOCB = ins('locations', title='Sede B', slug='sede-b', address='Via Due 2', state=1, ordering=1, is_default=0)
RB = room('bi', LOCB)
RA = room('a', LOC)
h = page_of(ANNA)
ln = line(h, '09:00')
check('C1 the rooms are under their place, the ones of no place first', re.search(r'data-place="0".*?<optgroup label="[^"]+">\s*<option value="%d" data-place="%d".*?<optgroup label="Sede B">\s*<option value="%d" data-place="%d"' % (RA, LOC, RB, LOCB), ln, re.S) is not None, ln[-900:])
sch_post(adm, tk, ANNA, [W(room=str(RB), location='')])
check('C2 the room says the place', stored(ANNA) == '1:540:%d:%d' % (LOCB, RB), stored(ANNA))
sch_post(adm, tk, ANNA, [W(room=str(R1), location=str(LOCB))])
check('C3 a room of no place keeps the place that was chosen', stored(ANNA) == '1:540:%d:%d' % (LOCB, R1), stored(ANNA))
sch_post(adm, tk, ANNA, [W(room=str(RB), location=str(LOCB))])
was = stored(ANNA)
page = follow(adm, sch_post(adm, tk, ANNA, [W(room=str(RB), location=str(LOC))]))
check('C4 a room of another place: refused, said, nothing changes, what was typed is there', stored(ANNA) == was and 'do not go together' in page and chosen(line(page, '09:00'), 'room') == str(RB) and chosen(line(page, '09:00'), 'location') == str(LOC), page[page.find('alert'):][:300])
sql('UPDATE joom_webgbooking_resources SET location_id=%d WHERE id=%d' % (LOC, RB))
ln = line(page_of(ANNA), '09:00')
check('C5 the room was moved to another place: the page follows, and saves', chosen(ln, 'location') == str(LOC) and (sch_post(adm, tk, ANNA, [W(room=str(RB), location=chosen(ln, 'location'))]), stored(ANNA))[1] == '1:540:%d:%d' % (LOC, RB), stored(ANNA))
sql('UPDATE joom_webgbooking_resources SET location_id=%d WHERE id=%d' % (LOCB, RB))
sch_post(adm, tk, ANNA, [W(room=str(RB))])
ok = book(None, MON, '11:00', email='c3b@example.invalid', phone='0612345678', cfg=cfg, extra={'operator': ANNA})
row = sql("SELECT operator_id,location_id,resource_id FROM %s WHERE customer_email='c3b@example.invalid'" % BK).split('\t')
check('C6 a booking of Anna is in that place and room', row == [str(ANNA), str(LOCB), str(RB)], (ok, row))
sql('DELETE FROM %s' % BK)

print('--- D. off, closed, hostile')
sql('UPDATE joom_webgbooking_resources SET state=0 WHERE id=%d' % RB)
h = page_of(ANNA)
check('D1 a room that is off: still written there, marked, and the page says it takes no booking', chosen(line(h, '09:00'), 'room') == str(RB) and 'not in use)' in h and 'is not in use, so nothing' in h)
d2 = json.loads(Sess().get(AJAX + '&action=month&from=%s&to=%s&operator=%d&ev=%s' % (MON, MON, ANNA, urllib.parse.quote(cfg['ev'], safe=''))))
check('D2 and it is true', isinstance(d2.get('days'), (dict, list)) and 'error' not in d2 and not (d2['days'] or {}).get(MON), str(d2)[:200])
check('D3 the others do not find it in the list', str(RB) not in (options(page_of(BOB), re.search(r'name="(jform\[rows\]\[\d+\]\[room\])"', page_of(BOB)).group(1)) or [str(RB)]))
sch_post(adm, tk, ANNA, [W(room=str(RB)), W(weekday='3')])
check('D4 saving something else does not take it away', stored(ANNA) == '1:540:%d:%d,3:540:n:n' % (LOCB, RB), stored(ANNA))
sql("UPDATE joom_webgbooking_resources SET state=1, hours='%s' WHERE id=%d" % (json.dumps({'1': [[600, 660]], '3': []}), RB))
page = follow(adm, sch_post(adm, tk, ANNA, [W(room=str(RB)), W(weekday='3', room=str(RB))]))
check('D5 the hours of the room: what stays, and the day it is closed', 'only 10:00-11:00 can be booked' in page and 'is outside the hours of' in page and 'Wednesday 09:00-12:00' in page, page[page.find('alert'):][:500])
sql("UPDATE joom_webgbooking_locations SET hours='%s' WHERE id=%d" % (json.dumps({'1': [[540, 630]], '3': [[540, 720]]}), LOCB))
h = page_of(ANNA)
check('D6 place and room together: the last sentence is what is left of both', 'only 09:00-10:30 can be booked' in h and 'only 10:00-10:30 can be booked' in h)
one = json.loads(Sess().get(AJAX + '&action=month&from=%s&to=%s&operator=%d&ev=%s' % (MON, MON, ANNA, urllib.parse.quote(cfg['ev'], safe='')))).get('days', {}).get(MON, [])
check('D7 and it is what can be booked', one == ['10:00'], one)
sql('UPDATE joom_webgbooking_locations SET hours=NULL; UPDATE joom_webgbooking_resources SET hours=NULL')
was = stored(ANNA)
for name, v in (('not there', '99999'), ('SQL', '%d OR 1=1' % R1), ('negative', '-1'), ('zero', '0'), ('markup', '"><script>alert(9)</script>')):
    resp = sch_post(adm, tk, ANNA, [W(room=v)])
    page = follow(adm, resp)
    check('D8 room %s: refused, nothing changes' % name, resp[0] == 303 and stored(ANNA) == was and 'does not exist' in page and '<script>alert(9)' not in page and not SECRET_ERR.search(page), (resp[0], stored(ANNA)))
resp = sch_post(adm, tk, ANNA, [W()], extra={'jform[rows][1][room][]': str(R1)})
check('D9 a list instead of a room: no error page', resp[0] == 303 and not SECRET_ERR.search(resp[2]), resp[0])
sch_post(adm, tk, ANNA, [W(room=str(RB))])
sql('DELETE FROM joom_webgbooking_resources WHERE id=%d' % RB)
h = page_of(ANNA)
check('D10 a room that was deleted: the page opens, and saves without it', chosen(line(h, '09:00'), 'room') == '' and (sch_post(adm, tk, ANNA, [W(location=str(LOCB))]), stored(ANNA))[1] == '1:540:%d:n' % LOCB, stored(ANNA))
RB = room('bi', LOCB)

sch_post(adm, tk, ANNA, [W(room=str(RB))])
sql('UPDATE joom_webgbooking_locations SET state=0 WHERE id=%d' % LOCB)
h = page_of(ANNA)
check('D11 the place of the room is off: the page says it takes no booking', 'is not active, so nothing of it' in h)
sql('UPDATE joom_webgbooking_locations SET state=1 WHERE id=%d' % LOCB)
DEV = int(sql("SELECT id FROM joom_webgbooking_resources WHERE slug='ecografo'"))
was = stored(ANNA)
follow(adm, sch_post(adm, tk, ANNA, [W(room=str(DEV))]))
check('D12 a device is not a room, even when the form is made by hand', stored(ANNA) == was, stored(ANNA))

print('--- E. special days')
X = dict(scope='operator', operator_id=str(ANNA), only_place='', date_from=SAT, date_to=SAT, start='10:00', end='12:00', kind='open', note='')
ex = lambda: sql('SELECT IFNULL(GROUP_CONCAT(kind,":",IFNULL(location_id,"n"),":",IFNULL(resource_id,"n") ORDER BY id),"") FROM joom_webgbooking_exceptions')
h = adm.get(V('exceptions', '&layout=edit&id=0'))
check('E1 the field is there', options(h, 'jform[room]') and str(RB) in options(h, 'jform[room]') and 'data-wgb-spot' in h)
ex_post(adm, tk, 0, dict(X, room=str(RB)))
check('E2 an extra opening with a room, at its place', ex() == 'open:%d:%d' % (LOCB, RB), ex())
eid = int(sql('SELECT MAX(id) FROM joom_webgbooking_exceptions'))
h = adm.get(V('exceptions', '&layout=edit&id=%d' % eid))
check('E3 read back, and named in the list', re.search(r'<option value="%d"[^>]*selected' % RB, h[h.find('wgb_ex_room'):]) is not None and ', bi' in adm.get(V('exceptions', '&show=all')))
ok = book(None, SAT, '10:00', email='c3e@example.invalid', phone='0612345678', cfg=cfg)
row = sql("SELECT operator_id,location_id,resource_id FROM %s WHERE customer_email='c3e@example.invalid'" % BK).split('\t')
check('E4 a booking there takes the room', row == [str(ANNA), str(LOCB), str(RB)], (ok, row))
page = follow(adm, ex_post(adm, tk, eid, dict(X, room=str(RB), only_place=str(LOC))))
check('E5 a room of another place: refused', ex() == 'open:%d:%d' % (LOCB, RB) and 'do not go together' in page, ex())
follow(adm, ex_post(adm, tk, eid, dict(X, room='99999')))
check('E6 a room that is not there: refused', ex() == 'open:%d:%d' % (LOCB, RB), ex())
ex_post(adm, tk, eid, dict(X, kind='closed', room=str(RB)))
check('E7 a day off has no room and stays a day off everywhere', ex() == 'closed:n:n', ex())
ex_post(adm, tk, eid, dict(X, scope='site', kind='open', room=str(RB)))
check('E8 nor has an opening of the whole site', ex() == 'open:n:n', ex())
sql('DELETE FROM joom_webgbooking_exceptions; DELETE FROM %s' % BK)
page = follow(adm, ex_post(adm, tk, 0, dict(X, room=str(RB), only_place=str(LOC))))
check('E9 a refused form keeps the room that was chosen', re.search(r'<option value="%d"[^>]*selected' % RB, page[page.find('wgb_ex_room'):]) is not None and ex() == '', ex())
ex_post(adm, tk, 0, dict(X, room=str(RB)))
eid = int(sql('SELECT MAX(id) FROM joom_webgbooking_exceptions'))
sql('UPDATE joom_webgbooking_resources SET location_id=%d WHERE id=%d' % (LOC, RB))
h = adm.get(V('exceptions', '&layout=edit&id=%d' % eid))
at = (re.search(r'<option value="(\d+)" selected', h[h.find('id="wgb_ex_only"'):h.find('id="wgb_ex_room"')]) or [0, ''])[1]
ex_post(adm, tk, eid, dict(X, room=str(RB), only_place=at))
check('E10 the room was moved to another place: the page follows, and saves', at == str(LOC) and ex() == 'open:%d:%d' % (LOC, RB), (at, ex()))
sql('UPDATE joom_webgbooking_resources SET location_id=%d, state=0 WHERE id=%d' % (LOCB, RB))
page = follow(adm, ex_post(adm, tk, eid, dict(X, room=str(RB))))
check('E11 a room that is off stays where it is written, and the save says it takes no booking', ex() == 'open:%d:%d' % (LOCB, RB) and 'is not in use, so nothing' in page, ex())
sql("UPDATE joom_webgbooking_resources SET state=1, hours='%s' WHERE id=%d" % (json.dumps({'6': [[600, 660]]}), RB))
page = follow(adm, ex_post(adm, tk, eid, dict(X, room=str(RB))))
got = slots(cfg, SAT)
check('E12 the hours of the room: said, and true', 'only 10:00-11:00 can be booked' in page and got == ['10:00', '10:30'], (got, page[page.find('alert'):][:300]))
sql('UPDATE joom_webgbooking_resources SET hours=NULL')
page = follow(adm, ex_post(adm, tk, eid, dict(X, room=str(RB))))
check('E13 nothing to say: no warning', 'Warning:' not in page)
sql('UPDATE joom_webgbooking_locations SET state=0 WHERE id=%d; UPDATE joom_webgbooking_operators SET location_id=%d WHERE id=%d' % (LOCB, LOCB, ANNA))
page = follow(adm, ex_post(adm, tk, eid, dict(X, room=str(R1))))
check('E14 the usual place of the person is off: said, and true', 'is not active, so nothing of it' in page and slots(cfg, SAT) == [], slots(cfg, SAT))
sql('UPDATE joom_webgbooking_locations SET state=1; UPDATE joom_webgbooking_operators SET location_id=NULL WHERE id=%d' % ANNA)
sql('DELETE FROM joom_webgbooking_exceptions')

print('--- F. web services')
def api(tok, path, method='GET', js=None):
    r = urllib.request.Request(BASE + '/api/index.php/v1/webgbooking/packs/studio/' + path, data=json.dumps(js).encode() if js is not None else None, method=method,
                               headers={'Accept': 'application/vnd.api+json', 'Content-Type': 'application/json', 'Authorization': 'Bearer ' + tok})
    try:
        r = urllib.request.urlopen(r, timeout=60)
        return r.status, json.loads(r.read() or b'{}')
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b'{}')


sql("UPDATE joom_extensions SET enabled=1 WHERE element='webgbooking' AND folder='webservices'")
SU = sh(['docker', 'exec', J, 'php', '/tmp/mock/api_token.php', sql("SELECT id FROM joom_users WHERE username='admin'")]).strip().splitlines()[-1]
sch_post(adm, tk, ANNA, [W(room=str(RB)), W(weekday='2')])
was = stored(ANNA)
c, j = api(SU, 'operators/%d/schedule' % ANNA)
a = j.get('data', {}).get('attributes', {})
check('F1 the room is in the answer', c == 200 and [x.get('room_id', '-') for x in a.get('hours', [])] == [RB, None] and a['hours'][0]['place_id'] == LOCB, (c, str(j)[:300]))
c, j = api(SU, 'operators/%d/schedule' % ANNA, 'PATCH', {'own': True, 'hours': a.get('hours', [])})
check('F2 sent back as it came: nothing is lost', c == 200 and stored(ANNA) == was, (c, stored(ANNA), str(j)[:200]))
for name, v, want in (('not there', 99999, 'does not exist'), ('text', 'x', ''), ('of another place', RA, 'do not go together'), ('that is a device', DEV, 'cannot be used')):
    c, j = api(SU, 'operators/%d/schedule' % ANNA, 'PATCH', {'hours': [{'weekday': 1, 'start': '09:00', 'end': '10:00', 'place_id': LOCB, 'room_id': v}]})
    check('F3 a room %s: 400, nothing changes, no placeholder in the sentence' % name, c == 400 and stored(ANNA) == was and want in json.dumps(j) and '%resource' not in json.dumps(j), (c, str(j)[:200]))
c, j = api(SU, 'exceptions', 'POST', {'scope': 'operator', 'operator_id': ANNA, 'date_from': SAT, 'date_to': SAT, 'start': '10:00', 'end': '12:00', 'kind': 'open', 'room_id': RB})
xid = int(j['data']['id']) if c in (200, 201) else 0
c, j = api(SU, 'exceptions/%d' % xid, 'PATCH', {'note': 'solo la nota'})
check('F4 a special day: changing the note keeps the room', c == 200 and ex() == 'open:%d:%d' % (LOCB, RB) and j['data']['attributes']['room_id'] == RB, (c, ex(), str(j)[:200]))
c, j = api(SU, 'exceptions/%d' % xid, 'PATCH', {'room_id': RA})
check('F5 another room alone: the opening goes where that room is', c == 200 and ex() == 'open:%d:%d' % (LOC, RA), (c, ex(), str(j)[:200]))
ex_ = lambda **k: api(SU, 'exceptions/%d' % xid, 'PATCH', k)
ex_(only_place=LOCB, room_id=R1)
c, j = ex_(room_id=R2)
check('F5b a room of no place alone: the place that was written stays', c == 200 and ex() == 'open:%d:%d' % (LOCB, R2), (c, ex()))
GONE = room('gone', LOCB)
sql('UPDATE joom_webgbooking_exceptions SET resource_id=%d; UPDATE %s SET resource_id=%d WHERE operator_id=%d AND weekday=1' % (GONE, SC, GONE, ANNA))
sql('DELETE FROM joom_webgbooking_resources WHERE id=%d' % GONE)
c, j = api(SU, 'exceptions/%d' % xid, 'PATCH', {'note': 'due'})
c2, j2 = api(SU, 'operators/%d/schedule' % ANNA)
hrs = j2['data']['attributes']['hours']
c3, j3 = api(SU, 'operators/%d/schedule' % ANNA, 'PATCH', {'own': True, 'hours': hrs})
check('F6 a room that was deleted: null in the answers, and the round trip works', c == 200 and j['data']['attributes']['room_id'] is None and hrs[0]['room_id'] is None and c3 == 200, (c, c3, str(hrs)[:200], str(j3)[:200]))
sql('DELETE FROM joom_webgbooking_exceptions')
sch_post(adm, tk, ANNA, [W(room=str(RB)), W(weekday='2')])

print('--- G. one operator only')
unit = lambda d: json.loads(sh(['docker', 'exec', J, 'php', '/tmp/mock/acl_unit.php', json.dumps(d)]).strip().splitlines()[-1])
root0 = sql("SELECT rules FROM joom_assets WHERE name='root.1'")
comp0 = sql("SELECT rules FROM joom_assets WHERE name='com_webgbooking'")
G = unit({'group': 'wgb c3'})['id']
r = json.loads(root0)
for a_ in ('core.login.admin', 'core.login.api'):
    r.setdefault(a_, {})[str(G)] = 1
sql("UPDATE joom_assets SET rules='%s' WHERE name='root.1'" % json.dumps(r))
r = json.loads(comp0 or '{}') or {}
for a_ in ('core.manage', 'core.api'):
    r.setdefault(a_, {})[str(G)] = 1
sql("UPDATE joom_assets SET rules='%s' WHERE name='com_webgbooking'" % json.dumps(r))
unit({'operator': BOB, 'rules': {'webgbooking.agenda.view': {str(G): 1}, 'webgbooking.schedule.own': {str(G): 1}}})
sql("DELETE FROM joom_users WHERE username='c3bob'; INSERT INTO joom_users (name,username,email,password,block,sendEmail,registerDate,params) VALUES ('c3bob','c3bob','c3bob@example.invalid','x',0,0,NOW(),'{}')")
uid = int(sql("SELECT id FROM joom_users WHERE username='c3bob'"))
sql('INSERT INTO joom_user_usergroup_map (user_id,group_id) VALUES (%d,%d)' % (uid, G))
par0 = sql("SELECT params FROM joom_extensions WHERE element='token' AND folder='user'")
sql("UPDATE joom_extensions SET params='%s' WHERE element='token' AND folder='user'" % json.dumps({'allowedUserGroups': [8, G]}))
LIM = sh(['docker', 'exec', J, 'php', '/tmp/mock/api_token.php', str(uid)]).strip().splitlines()[-1]
wasA = stored(ANNA)
c, j = api(LIM, 'operators/%d/schedule' % BOB, 'PATCH', {'own': True, 'hours': [{'weekday': 1, 'start': '09:00', 'end': '12:00', 'room_id': RB}]})
check('G1 his own hours, with a room', c == 200 and stored(BOB) == '1:540:%d:%d' % (LOCB, RB), (c, str(j)[:200], stored(BOB)))
c, j = api(LIM, 'operators/%d/schedule' % ANNA, 'PATCH', {'own': True, 'hours': []})
check('G2 the hours of a colleague: 403, nothing changes', c == 403 and stored(ANNA) == wasA, (c, stored(ANNA)))
c, j = api(LIM, 'exceptions', 'POST', {'scope': 'operator', 'operator_id': BOB, 'date_from': SAT, 'date_to': SAT, 'start': '10:00', 'end': '12:00', 'kind': 'open', 'room_id': RB})
check('G3 an extra opening of his with a room', c in (200, 201) and ex() == 'open:%d:%d' % (LOCB, RB), (c, ex(), str(j)[:200]))
c, j = api(LIM, 'exceptions', 'POST', {'scope': 'operator', 'operator_id': ANNA, 'date_from': SAT, 'date_to': SAT, 'start': '10:00', 'end': '12:00', 'kind': 'open', 'room_id': RB})
check('G4 one of a colleague: refused', c == 403 and ex() == 'open:%d:%d' % (LOCB, RB), (c, ex()))
sql('DELETE FROM joom_webgbooking_exceptions')
sql("UPDATE joom_assets SET rules='%s' WHERE name='root.1'" % root0)
sql("UPDATE joom_assets SET rules='%s' WHERE name='com_webgbooking'" % comp0)
sql("UPDATE joom_extensions SET params='%s' WHERE element='token' AND folder='user'" % par0)
sql("DELETE FROM joom_users WHERE username='c3bob'; DELETE FROM joom_user_usergroup_map WHERE user_id=%d" % uid)

print('--- H. the form')
JSD = os.environ.get('WGB_JSDOM', '')
if JSD and os.path.isdir(os.path.join(JSD, 'node_modules', 'jsdom')):
    js = open(os.path.join(ADV, 'src', 'plg_webgbooking_studio', 'media', 'js', 'studio.js'), encoding='utf-8').read()
    prog = r'''
const {JSDOM}=require('jsdom');let s='';process.stdin.on('data',d=>s+=d).on('end',()=>{const i=JSON.parse(s);
const d=new JSDOM(i.html,{runScripts:'outside-only',url:'http://localhost/'});const w=d.window;w.eval(i.js);
w.document.dispatchEvent(new w.Event('DOMContentLoaded'));
const row=[...w.document.querySelectorAll('[data-wgb-spot]')].find(r=>r.querySelector('input[value="09:00"]'));
const p=row.querySelector('[data-wgb-place]'),r=row.querySelector('[data-wgb-room]');const out=[];
const set=(n,v)=>{n.value=v;n.dispatchEvent(new w.Event('change',{bubbles:true}));out.push([p.value,r.value]);};
set(p,'');set(r,i.rb);set(p,i.la);set(r,i.ra);set(r,i.r1);set(p,i.lb);set(r,i.rb);set(p,'');
console.log(JSON.stringify(out));});'''
    exc = prog.replace(".find(r=>r.querySelector('input[value=\"09:00\"]'))", '[0]')
    sch_post(adm, tk, ANNA, [W(room=str(RB))])
    pr = subprocess.run(['node', '-e', prog], cwd=JSD, input=json.dumps(dict(html=page_of(ANNA), js=js, rb=str(RB), ra=str(RA), r1=str(R1), la=str(LOC), lb=str(LOCB))), capture_output=True, text=True, encoding='utf-8')
    got = json.loads(pr.stdout or '[]')
    a_, b_, z = str(LOC), str(LOCB), ''
    check('H1 the room moves the place, another place drops the room, a room of no place stays', got == [[z, z], [b_, str(RB)], [a_, z], [a_, str(RA)], [a_, str(R1)], [b_, str(R1)], [b_, str(RB)], [z, z]], (got, pr.stderr[:300]))
    pr = subprocess.run(['node', '-e', exc], cwd=JSD, input=json.dumps(dict(html=adm.get(V('exceptions', '&layout=edit&id=0')), js=js, rb=str(RB), ra=str(RA), r1=str(R1), la=a_, lb=b_)), capture_output=True, text=True, encoding='utf-8')
    got = json.loads(pr.stdout or '[]')
    check('H2 the same in a special day, where "everywhere" keeps the room', got == [[z, z], [b_, str(RB)], [a_, z], [a_, str(RA)], [a_, str(R1)], [b_, str(R1)], [b_, str(RB)], [z, str(RB)]], (got, pr.stderr[:300]))
else:
    check('H the form in jsdom: NOT DONE, set WGB_JSDOM', False)

check('Z1 no PHP errors in the log', php_errors() == err0, (err0, php_errors()))
reset_struct()
print('RESULT pass=%d fail=%d' % (RES['pass'], RES['fail']))
