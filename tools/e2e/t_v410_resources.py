"""0.41.0 C5, rooms and equipment (WebG Booking Advance: Clinica, on top of Studio): the pages that set them, and what the booking does with them.
  A  nothing there: the menu, the two tabs, who sees them
  B  a room and a device are made, read back, saved again without losing anything; what does not make sense is refused
  C  beyond the capacity nobody gets in: the public page, a request made by hand, the staff, a move, a race
  D  its hours and its closures, and the bookings already taken that they leave out
  E  what a service needs: a room, a device by name, one of a group in the right place; the sentences say what the planner does
  F  Studio: a closure of a room is not one of the site, a device is not offered as a room, who is in a room together
  G  rights, licence, token, somebody else's closure; the web services
Never touches a real site.
  python t_v410_resources.py <port> <prefix>     (run after redeploy.sh; WGB_E2E_ADMIN_PASS must be set; WGB_ADVANCE_DIR = the clone of the packages)"""
import html as htm, subprocess, sys, threading
from t_pack_lib import *

ADV = os.environ.get('WGB_ADVANCE_DIR', os.path.join(HERE, '..', '..', '..', 'webgbooking-advance'))
RS, EX, SR, SC, BR = ('joom_webgbooking_' + t for t in ('resources', 'exceptions', 'service_resource', 'schedules', 'booking_resource'))
C = lambda view='rooms', extra='': V(view, extra, 'clinica')
GONE = 'does not exist'


def ins(table, **f):
    v = lambda x: 'NULL' if x is None else q(x)
    return int(sql('INSERT INTO joom_webgbooking_%s (%s) VALUES (%s); SELECT %s FROM joom_webgbooking_%s' % (table, ','.join(f), ','.join(v(x) for x in f.values()), 'COUNT(*)' if table == 'service_operator' else 'MAX(id)', table)))


def service(slug, *ops):
    s = ins('eventtypes', slug=slug, title=slug.title(), description='', state=1, listed=1, duration='30', buffer_before='', buffer_after='', location='phone', avail_start='', avail_end='', avail_days='',
            avail_notice='', avail_window='', price_amount='', price_currency='', price_label='', custom_fields='', staff_to='', redirect_url='', confirm_manual=0, allow_guest=1, show_newsletter=0, ordering=0,
            created='2026-01-01', modified='2026-01-01')
    for n, o in enumerate(ops):
        ins('service_operator', service_id=s, operator_id=o, visible=1, ordering=n)
    return s


def operator(slug, loc=None):
    return ins('operators', title=slug.title(), slug=slug, use_site_hours=0, state=1, ordering=5, is_default=0, location_id=loc)


def shift(op, a, b, res=None, loc=None, wd=2, **k):
    return ins('schedules', operator_id=op, weekday=wd, start_min=a, end_min=b, location_id=loc, resource_id=res, **k)


def cfg_of(slug):
    return json.loads(htm.unescape(re.search(r'data-wgb="([^"]+)"', http_get('/prenota/' + slug)[2]).group(1)))


slots = lambda cfg, d: month(cfg['ev'], d, d).get(d, [])


def bk(cfg, t, tag, d=None):
    return book(None, d or D, t, email=tag + '@example.invalid', phone='0612345678', cfg=cfg).get('ok') is True


def of(tag, cols='operator_id,resource_id,location_id,booking_time'):
    return sql("SELECT %s FROM %s WHERE customer_email='%s@example.invalid'" % (cols, BK, tag)).split('\t')


links = lambda tag: sorted(int(x) for x in sql("SELECT resource_id FROM %s WHERE booking_id IN (SELECT id FROM %s WHERE customer_email='%s@example.invalid')" % (BR, BK, tag)).split())
text = lambda h: re.sub(r'\s+', ' ', htm.unescape(re.sub(r'<[^>]+>', ' ', h)))
said = lambda h: text(' '.join(re.findall(r'<(?:div|joomla-alert)[^>]*alert.*?</(?:div|joomla-alert)>', h, re.S)) + ' '.join(re.findall(r'joomla\.messages":(\[.*?\])\s*[,}]', h, re.S)))
no_bookings = lambda: sql('DELETE FROM %s; DELETE FROM %s' % (BK, BR))


def send(view, action, pairs, s=None, token=None, **hidden):
    data = [('action', action), (token or csrf(s or adm), '1')] + list(hidden.items()) + pairs
    return raw(s or adm, 'POST', SUBMIT(view, 'clinica'), data)


def save(rid=0, s=None, **f):
    rows = f.pop('rows', [])
    pairs = [('jform[%s]' % k, v) for k, v in dict(dict(title='Uno', capacity='1', place='', own='0', state='1'), **f).items() if v is not None]
    for n, (w, a, b) in enumerate(rows):
        pairs += [('jform[rows][%d][%s]' % (n, k), v) for k, v in (('weekday', str(w)), ('start', a), ('end', b))]
    r = send('rooms', 'room.save', pairs, s, id=str(rid))
    return r, follow(s or adm, r) if r[0] == 303 else ''


def close(rid, xid=0, s=None, **f):
    r = send('rooms', 'closure.save', [('jform[%s]' % k, v) for k, v in dict(dict(date_from=D, date_to=D, whole_day='1', start='', end='', kind='closed', note=''), **f).items() if v is not None], s, id=str(rid), closure=str(xid))
    return r, follow(s or adm, r) if r[0] == 303 else ''


def need(sid, room='', *devices, s=None):
    r = send('needs', 'needs.save', [('jform[services][%d][room]' % sid, str(room))] + [('jform[services][%d][devices][]' % sid, str(d)) for d in devices], s)
    return r, follow(s or adm, r) if r[0] == 303 else ''


res = lambda i: sql("SELECT CONCAT_WS('|',title,type,capacity,IFNULL(location_id,'n'),IFNULL(hours,'n'),state) FROM %s WHERE id=%d" % (RS, i))
top = lambda t=RS: int(sql('SELECT IFNULL(MAX(id),0) FROM ' + t))
asks = lambda sid: sql("SELECT IFNULL(GROUP_CONCAT(IFNULL(resource_id,resource_type) ORDER BY id SEPARATOR ','),'') FROM %s WHERE service_id=%d" % (SR, sid))
row_of = lambda h, sid: next((t for t in re.findall(r'<tr>.*?</tr>', h, re.S) if 'services][%d][' % sid in t), '')

# ------------------------------------------------------------------ the site
for p in re.findall(r'^file\s+(.+\.zip)\s*$', subprocess.run([sys.executable, 'build.py'], cwd=ADV, capture_output=True, text=True).stdout, re.M)[::1]:
    n = 'studio.zip' if 'studio' in os.path.basename(p) else 'clinica.zip'
    sh(['docker', 'exec', '-i', J, 'sh', '-c', 'cat > /tmp/' + n], inp=open(p, 'rb').read())
for n in ('studio.zip', 'clinica.zip'):
    print(n, 'successfully' in jx('cd /var/www/html && php cli/joomla.php extension:install --path=/tmp/' + n + ' 2>&1'))
for el in ('studio', 'clinica'):
    ext_enable('webgbooking', el, True)
reset_env(False)
probe_start()
licence('valid', 'studio', 'clinica')
clean()
sql('UPDATE joom_webgbooking_locations SET hours=NULL, state=1; DELETE FROM joom_webgbooking_kv')
D = next(day(o) for o in range(14, 21) if datetime.date.fromisoformat(day(o)).weekday() == 1)
D2 = (datetime.date.fromisoformat(D) + datetime.timedelta(days=7)).isoformat()
LOC = int(sql('SELECT id FROM joom_webgbooking_locations WHERE is_default=1'))
adm = admin_login()
err0 = php_errors()

print('--- A. nothing there')
h = adm.get(BASE + P + '&view=bookings')
check('A1 one entry in the menu, with the word of the sector', 'Resources and equipment' in h and 'pack=clinica' in h and '%resource' not in h)
h = adm.get(C())
check('A2 the first page: empty, it says what that means, two buttons to add', 'only looks at whether the person is free' in h and h.count('layout=edit&amp;id=0&amp;kind=') == 2 and 'aria-current="page"' in h and 'PLG_WEBGBOOKING' not in h, text(h)[-600:])
check('A3 without a name of the screen it is the same page', 'wgb-clinica-rooms' in adm.get(C('')))
P1, Q1 = operator('rossi'), operator('bianchi')
sP, sQ = service('visita', P1), service('controllo', Q1)
cp, cq = cfg_of('visita'), cfg_of('controllo')
shift(P1, 540, 720), shift(Q1, 540, 720)
ALL = ['09:00', '09:30', '10:00', '10:30', '11:00', '11:30']
h = adm.get(C('needs'))
check('A4 what a booking needs: first a room or a device', 'First add at least one' in h and 'wgbNeeds' not in h)
check('A5 the hours are the usual ones', slots(cp, D) == ALL, slots(cp, D))

print('--- B. a room, a device')
r, h = save(title='Stanza <b>1</b> & "x"', kind='room')
R1 = top()
check('B1 made and saved', r[0] == 303 and 'Saved' in h and res(R1) == 'Stanza <b>1</b> & "x"|room|1|n|n|1', res(R1))
check('B2 escaped in its page and in the list', 'Stanza &lt;b&gt;1' in h and 'Stanza <b>1' not in h + adm.get(C()))
r, h = save(title='Eco A', kind='device', group='  Ecografo ', capacity='2', place=str(LOC), own='1', rows=[(2, '9:00', '12:00'), (2, '14:00', '18:00')])
E1 = top()
check('B3 a device: group, how many, place, hours', json.loads(res(E1).split('|')[4])['2'] == [[540, 720], [840, 1080]] and res(E1).startswith('Eco A|d:Ecografo|2|%d|' % LOC), res(E1))
r, h = save(title='Eco B', kind='device', group='ECOGRAFO')
E2 = top()
check('B4 the same group typed another way is the same group', res(E2).startswith('Eco B|d:Ecografo|'), res(E2))
h = adm.get(C(extra='&layout=edit&id=%d' % E1))
form = [(k, htm.unescape(v)) for k, v in re.findall(r'<input[^>]*name="(jform[^"]+)"[^>]*value="([^"]*)"', h) if '[del]' not in k and '[own]' not in k]
form += [(re.search(r'name="([^"]+)"', s_).group(1), (re.search(r'<option value="([^"]*)" selected', s_) or [0, ''])[1]) for s_ in re.findall(r'<select.*?</select>', h, re.S) if 'name="jform' in s_] + [('jform[own]', '1')]
was = res(E1)
r = send('rooms', 'room.save', form, id=str(E1))
check('B5 the page saved again as it is: nothing is lost', r[0] == 303 and 'Saved' in follow(adm, r) and res(E1) == was, (was, res(E1), form[:8]))
was, n = res(R1), top()
for name, f, want in (('no name', dict(title=''), 'name is required'), ('capacity 0', dict(capacity='0'), 'from 1 to 99'), ('capacity 1000', dict(capacity='1000'), 'from 1 to 99'), ('capacity as SQL', dict(capacity='1 OR 1=1'), 'from 1 to 99'),
                      ('a place that is not there', dict(place='98765'), 'what you chose does not exist'), ('a place as SQL', dict(place='1 OR 1=1'), 'what you chose does not exist'), ('its own hours, none', dict(own='1'), 'no stretches'),
                      ('hours that end before', dict(own='1', rows=[(1, '12:00', '09:00')]), 'must end after')):
    r, h = save(R1, **f)
    check('B6 %s: refused, said, nothing changes' % name, res(R1) == was and want in h, said(h)[:300])
r, h = save(0, title='Nuovo', kind='device', group='x' * 19)
check('B7 a group that is too long: refused, what was typed is there', top() == n and '18 characters' in h and 'value="Nuovo"' in h and 'wgb_rm_group' in h, said(h)[:300])
save(R1, title='Uno', kind='device', group='Laser')
check('B8 a room never becomes a device', res(R1) == 'Uno|room|1|n|n|1', res(R1))
check('B9 a number that is not there', GONE in save(98765)[1] and GONE in adm.get(C(extra='&layout=edit&id=98765')) and top() == n)
r = raw(adm, 'POST', SUBMIT('rooms', 'clinica'), [('action', 'room.save'), (csrf(adm), '1'), ('id', str(R1)), ('jform[title][]', 'a'), ('jform[capacity][]', '3'), ('jform[rows]', 'x')])
check('B10 lists instead of texts: refused, no error page', r[0] == 303 and res(R1) == 'Uno|room|1|n|n|1', (r[0], res(R1)))

print('--- C. never beyond the capacity')
sql('UPDATE %s SET resource_id=%d' % (SC, R1))
check('C1 one is in: the colleague in the same room gives way', bk(cp, '09:00', 'c1') and links('c1') == [R1] and slots(cq, D) == ALL[1:], (links('c1'), slots(cq, D)))
r = eng('create', service=sQ, operator=Q1, name='Staff', email='c2@example.invalid', phone='0612345678', date=D, time='09:00', notify=False)
check('C2 asked for by hand it is refused, and to the staff too', not bk(cq, '09:00', 'c2') and r.get('status') != 'ok' and sql('SELECT COUNT(*) FROM %s' % BK) == '1', r)
bk(cq, '10:00', 'c3')
r = eng('move', id=int(of('c3', 'id')[0]), date=D, time='09:00')
check('C3 nor can one be moved there', r.get('status') != 'ok' and of('c3')[3] == '10:00', r)
save(R1, capacity='2')
check('C4 with two at once the second gets in, the third does not', bk(cq, '09:00', 'c4') and links('c4') == [R1] and sql("SELECT COUNT(*) FROM %s WHERE booking_time='09:00'" % BK) == '2' and '09:00' not in slots(cp, D) + slots(cq, D))
r, h = save(R1, capacity='1')
check('C5 back to one: the two already taken stay, and it says so', 'more than it can hold: 2' in said(h) and sql('SELECT COUNT(*) FROM %s' % BK) == '3', said(h)[:400])
no_bookings()
got = {}
ts = [threading.Thread(target=lambda n=n: got.__setitem__(n, bk(cp if n % 2 else cq, '11:00', 'r%d' % n))) for n in range(6)]
[t.start() for t in ts], [t.join() for t in ts]
check('C6 six at the same moment: one', sum(got.values()) == 1 and sql('SELECT COUNT(*) FROM %s' % BK) == '1', got)
no_bookings()

print('--- D. hours and closures')
save(R1, own='1', rows=[(2, '10:00', '11:30')])
check('D1 the hours of the room cut the ones of the person', slots(cp, D) == ['10:00', '10:30', '11:00'], slots(cp, D))
r, h = close(R1, start='10:00', end='10:30', whole_day=None, note='Tinteggiatura')
x = top(EX)
check('D2 closed for half an hour', 'Saved' in h and slots(cp, D) == ['10:30', '11:00'] and sql('SELECT CONCAT_WS("|",scope,scope_id,start_min,end_min,kind,note) FROM %s WHERE id=%d' % (EX, x)) == 'resource|%d|600|630|closed|Tinteggiatura' % R1, slots(cp, D))
check('D3 in its page, in the list', 'Tinteggiatura' in adm.get(C(extra='&layout=edit&id=%d' % R1)) and 'Closures to come: 1' in adm.get(C()))
r, h = close(R1, x, start='09:00', end='10:00', whole_day=None, kind='open')
check('D4 turned into an opening outside its hours, not counted as a closure', 'Closures to come' not in adm.get(C()) and slots(cp, D) == ['09:00', '09:30', '10:00', '10:30', '11:00'], slots(cp, D))
r = send('rooms', 'closure.delete', [], id=str(R1), closure=str(x))
check('D5 deleted: the usual hours', 'deleted' in follow(adm, r) and slots(cp, D) == ['10:00', '10:30', '11:00'] and sql('SELECT COUNT(*) FROM ' + EX) == '0', slots(cp, D))
save(R1)
bk(cp, '10:00', 'd6'), bk(cp, '11:00', 'd7')
r, h = close(R1, start='10:00', end='11:00', whole_day=None)
check('D6 a closure over a booking already taken: it stays, and it is said', 'can no longer be used: 1' in said(h) and of('d6')[3] == '10:00', said(h)[:400])
r, h = close(R1, top(EX))
check('D7 the whole day: both', 'can no longer be used: 2' in said(h) and slots(cp, D) == [], said(h)[:400])
sql('DELETE FROM ' + EX)
r, h = save(R1, state='0')
check('D8 off: nothing can be booked, the two are said', 'can no longer be used: 2' in said(h) and slots(cp, D) == [] and slots(cp, D2) == [], said(h)[:400])
check('D8b and who works in it is named: those hours are gone', 'in the hours of Bianchi, Rossi' in said(h), said(h)[:300])
r = eng('move', id=int(of('d6', 'id')[0]), date=D2, time='10:00')
check('D8c nothing moves into what is off', r.get('status') != 'ok' and of('d6', 'booking_date')[0] == D, r)
r, h = save(R1)
check('D9 on again: nothing to say', 'Warning:' not in said(h) and '10:30' in slots(cp, D), said(h)[:300])
for name, f, want in (('dates the other way round', dict(date_to=day(3)), 'cannot be before'), ('no dates', dict(date_from=''), 'real dates'), ('no times', dict(whole_day=None), 'tick All day'), ('another kind', dict(kind='x'), 'closed or open')):
    r, h = close(R1, **f)
    check('D10 %s: refused' % name, sql('SELECT COUNT(*) FROM ' + EX) == '0' and want.lower() in text(h).lower(), said(h)[:300])
no_bookings()

print('--- E. what a service needs')
sql('UPDATE %s SET resource_id=NULL' % SC)
save(E1, title='Eco A', group='Ecografo'), save(E2, title='Eco B', group='Ecografo')
h = adm.get(C('needs'))
check('E1 for each service the room, the group and the devices by name', 'Any of the group Ecografo' in row_of(h, sP) and 'Eco A' in row_of(h, sP) and 'value="any"' in row_of(h, sP) and 'alert' not in row_of(h, sP))
r, h = need(sP, 'any', 'd:Ecografo')
need(sQ, 'any', E1)
check('E2 saved, the room first', asks(sP) == 'room,d:Ecografo' and asks(sQ) == 'room,%d' % E1 and 'Saved' in h, (asks(sP), asks(sQ)))
check('E3 a booking takes a room and a device; the room is the one written on it', bk(cp, '09:00', 'e3') and links('e3') == sorted([R1, E1]) and of('e3')[1] == str(R1), (links('e3'), of('e3')))
check('E4 no second room: the colleague gives way', '09:00' not in slots(cq, D), slots(cq, D))
save(title='Due', kind='room')
R2 = top()
check('E5 a second room, but the device asked for by name is taken: still no', '09:00' not in slots(cq, D), slots(cq, D))
need(sQ, 'any', 'd:Ecografo')
check('E6 any of the group: the other one is taken', bk(cq, '09:00', 'e6') and links('e6') == sorted([R2, E2]), links('e6'))
no_bookings()
need(sP, '', 'd:Ecografo', E1)
check('E7 the one by name and one more of the group: never the same twice', asks(sP) == '%d,d:Ecografo' % E1 and bk(cp, '09:30', 'e7') and links('e7') == sorted([E1, E2]), (asks(sP), links('e7')))
no_bookings()
was = asks(sP)
for name, a in (('a room that is not there', ('98765',)), ('a device as a room', (E1,)), ('a room as a device', ('', R1)), ('a group that is not there', ('', 'd:Laser')), ('SQL', ("1 OR 1=1",))):
    r, h = need(sP, *a)
    check('E8 %s: refused, nothing changes' % name, asks(sP) == was and 'Nothing was saved' in said(h), (asks(sP), said(h)[:200]))
r = send('needs', 'needs.save', [('jform[services][98765][room]', 'any'), ('jform[services][%d][room][]' % sP, 'any')])
check('E9 a service that is not there writes nothing', sql('SELECT COUNT(*) FROM %s WHERE service_id=98765' % SR) == '0' and r[0] == 303)
need(sP, '', 'd:Ecografo')
save(E1, title='Eco A', group='Ultrasuoni')
check('E10 one leaves the group, another is still there: the service asks for the same', asks(sP) == 'd:Ecografo', asks(sP))
save(E2, title='Eco B', group='Ecotomografo')
check('E11 the last one takes the name along', asks(sP) == 'd:Ecotomografo' and slots(cp, D) == ALL, asks(sP))
save(E2, title='Eco B', group='')
check('E12 without a group: the service asks for that one', asks(sP) == str(E2) and res(E2).startswith('Eco B|device|') and slots(cp, D) == ALL, asks(sP))
save(E2, title='Eco B', state='0')
h = adm.get(C('needs'))
check('E13 off: the page says it cannot be booked, and it is true; it is still ticked', 'something it needs is not active' in row_of(h, sP) and slots(cp, D) == [] and re.search(r'value="%d" checked' % E2, row_of(h, sP)) is not None)
save(E2, title='Eco B')
LOCB = ins('locations', title='Sede B', slug='sede-b', state=1, ordering=1, is_default=0)
save(E2, title='Eco B', place=str(LOCB))
h = adm.get(C('needs'))
check('E14 the device is at a place where nobody who does it works: said, and true', 'where the people who do it work' in row_of(h, sP) and slots(cp, D) == [], slots(cp, D))
shift(P1, 840, 900, None, LOCB)
h = adm.get(C('needs'))
check('E15 he works there too, in the afternoon: only there', 'missing: ' in row_of(h, sP) and 'Sede B' not in text(row_of(h, sP)).split('missing: ')[1].split('.')[0] and slots(cp, D) == ['14:00', '14:30'], (slots(cp, D), text(row_of(h, sP))[:300]))
save(E1, title='Eco A', group='Ecografo', place=str(LOC)), save(E2, title='Eco B', group='Ecografo', place=str(LOCB))
r, h = need(sP, '', 'd:Ecografo')
check('E16 one of the group at each place: everywhere, each with its own', 'Warning:' not in said(h) and slots(cp, D) == ALL + ['14:00', '14:30'] and bk(cp, '09:00', 'e16') and links('e16') == [E1] and bk(cp, '14:00', 'e17') and links('e17') == [E2] and of('e17')[2] == str(LOCB), (links('e16'), links('e17')))
no_bookings()
sql('UPDATE %s SET resource_id=%d WHERE operator_id=%d AND start_min=540' % (SC, R2, P1))
r, h = need(sP, R1)
check('E17 a room by name and another one on the hours: both are taken, and it says so', 'takes both' in row_of(h, sP) and bk(cp, '09:00', 'e18') and links('e18') == sorted([R1, R2]), (links('e18'), text(row_of(h, sP))[:300]))
need(sP, 'any')
no_bookings()
check('E18 any room, and one on the hours: that one', bk(cp, '09:00', 'e19') and links('e19') == [R2], links('e19'))
no_bookings()
ins('service_resource', service_id=sP, resource_type='altro', qty=1)
need(sP)
check('E19 nothing needed any more; what this page does not know stays', asks(sP) == 'altro', asks(sP))
sql('DELETE FROM ' + SR)
sql('UPDATE %s SET resource_id=NULL' % SC)
save(R2, title='Due', state='0')
need(sQ, 'any')
bk(cq, '09:00', 'e20')
save(R1, state='0'), save(R2, title='Due')
r = eng('move', id=int(of('e20', 'id')[0]), date=D, time='10:00')
check('E20 the room of a booking is switched off, it moves: another one is taken', r.get('status') == 'ok' and links('e20') == [R2] and of('e20')[1] == str(R2), (r, links('e20')))
save(R2, title='Due', state='0')
r = eng('move', id=int(of('e20', 'id')[0]), date=D, time='11:00')
check('E21 none is left: refused, nothing changes', r.get('status') != 'ok' and of('e20')[3] == '10:00' and links('e20') == [R2], r)
save(R1), save(R2, title='Due')
no_bookings()
sql('DELETE FROM ' + SR)
save(E1, title='Eco A', group='Laser'), save(E2, title='Eco B', group='Ecografo')
r, h = need(sP, '', 'd:Laser', E1)
check('E22 the only one of its group, asked for by name too: said, and true', 'asked for twice' in row_of(h, sP) and slots(cp, D) == [], slots(cp, D))
need(sP, '', 'd:Laser', 'd:Ecografo')
save(E1, title='Eco A', group='Ecografo')
check('E23 two groups become one: the service asks for it once', asks(sP) == 'd:Ecografo' and slots(cp, D) != [], asks(sP))
need(sP, '', 'd:Ecografo')
save(E1, title='Eco A', group='Laser'), save(E2, title='Eco B', group='ecografo')
check('E24 the way a group is written can be corrected, and the page follows', res(E2).startswith('Eco B|d:ecografo|') and re.search(r'value="d:ecografo" checked', row_of(adm.get(C('needs')), sP)) is not None, res(E2))
save(E2, title='Eco B', group='Ecografo', place=str(LOCB))
sql('UPDATE joom_webgbooking_locations SET state=0 WHERE id=%d' % LOCB)
check('E25 its place is off, one place is left: said, and true', 'something it needs is not active' in row_of(adm.get(C('needs')), sP) and slots(cp, D) == [], slots(cp, D))
sql('UPDATE joom_webgbooking_locations SET state=1')
sql('DELETE FROM ' + SR)
save(E1, title='Eco A', group='Ecografo', place=str(LOC)), save(E2, title='Eco B', group='Ecografo', place=str(LOCB))
sql('UPDATE %s SET resource_id=%d WHERE operator_id=%d AND start_min=540' % (SC, R2, P1))

print('--- F. Studio')
close(R1, note='Solo la stanza')
x = top(EX)
h = adm.get(V('exceptions', '&show=all'))
check('F1 the closure of a room is not among the special days', 'Solo la stanza' not in h and 'wgb-studio-exceptions' in h)
form = [('jform[%s]' % k, v) for k, v in dict(scope='site', date_from=D, date_to=D, whole_day='1', kind='closed', note='tutto').items()]
raw(adm, 'POST', SUBMIT('exceptions', 'studio'), [('action', 'exception.save'), ('id', str(x)), (csrf(adm), '1')] + form)
raw(adm, 'POST', SUBMIT('exceptions', 'studio'), [('action', 'exception.delete'), ('id', str(x)), (csrf(adm), '1')])
check('F2 nor can it be changed or deleted from there', sql('SELECT CONCAT(scope,note) FROM %s WHERE id=%d' % (EX, x)) == 'resourceSolo la stanza' and GONE in adm.get(V('exceptions', '&layout=edit&id=%d' % x)))
sql('DELETE FROM ' + EX)
h = adm.get(V('schedule', '&operator=%d' % P1))
offered = re.findall(r'<option value="(\d+)" data-place', re.search(r'<select[^>]*\[room\]".*?</select>', h, re.S).group(0))
check('F3 in the hours the rooms are offered, no device of a group', sorted(offered) == sorted([str(R1), str(R2)]), offered)
sql('UPDATE %s SET resource_id=%d' % (SC, R1))
h = adm.get(C(extra='&layout=edit&id=%d' % R1))
check('F4 who is in it, and when they are too many', 'Tuesday 09:00-12:00 these are there together: Bianchi, Rossi' in text(h) and 'More people than it holds' in adm.get(C()) and 'Tuesday 14:00-15:00, Rossi' in text(h), text(h)[-700:])
sql("UPDATE %s SET valid_from='2028-01-01' WHERE operator_id=%d" % (SC, Q1))
sql("UPDATE %s SET valid_to='2027-12-31' WHERE operator_id=%d" % (SC, P1))
check('F5 one after the other they are not together', 'there together' not in text(adm.get(C(extra='&layout=edit&id=%d' % R1))))
sql('UPDATE %s SET valid_from=NULL, valid_to=NULL' % SC)
save(R1, capacity='2')
check('F6 with room for two they are not too many', 'there together' not in text(adm.get(C(extra='&layout=edit&id=%d' % R1))))
sql('UPDATE joom_webgbooking_operators SET use_site_hours=1 WHERE id=%d' % Q1)
check('F7 who follows the hours of the site is not in it', 'Bianchi' not in adm.get(C(extra='&layout=edit&id=%d' % R1)))
sql('UPDATE joom_webgbooking_operators SET use_site_hours=0')
save(R1)

print('--- G. who, how')
close(R1)
x = top(EX)
snap = lambda: (sql('SELECT GROUP_CONCAT(CONCAT_WS("|",id,title,type,capacity,state,IFNULL(hours,"n")) ORDER BY id) FROM ' + RS), sql('SELECT GROUP_CONCAT(id,scope,scope_id,kind) FROM ' + EX), sql('SELECT COUNT(*) FROM ' + SR))
was = snap()
r = follow(adm, send('rooms', 'closure.delete', [], id=str(R2), closure=str(x)))
r2, h2 = close(R2, x, kind='open')
check('G1 the closure of another room: not found, nothing changes', snap() == was and GONE in r and GONE in h2 and GONE in adm.get(C(extra='&layout=closure&id=%d&closure=%d' % (R2, x))), snap())
a = raw(adm, 'POST', SUBMIT('rooms', 'clinica'), [('action', 'room.save'), ('id', str(R1)), ('jform[title]', 'x'), ('jform[capacity]', '9')])
b = raw(adm, 'GET', SUBMIT('rooms', 'clinica') + '&action=room.save&id=%d&jform[title]=x&jform[capacity]=9&%s=1' % (R1, csrf(adm)))
c = raw(adm, 'GET', C(extra='&action=closure.delete&id=%d&closure=%d' % (R1, x)))
check('G2 no token, or an address: nothing is written', a[0] == 403 and b[0] == 403 and c[0] == 200 and snap() == was, (a[0], b[0], c[0]))
r = send('rooms', 'x.y', [], id=str(R1))
check('G3 an action that is not there', snap() == was and r[0] == 303 and raw(adm, 'GET', C('nothing'))[0] == 404)
licence('expired', 'studio', 'clinica')
h = adm.get(C(extra='&layout=edit&id=%d' % R1))
codes = [save(R1, title='x')[0][0], close(R1, x, kind='open')[0][0], need(sP, 'any')[0][0]]
check('G4 licence not valid: read only, no button, every write refused; the public page goes on', codes == [403] * 3 and snap() == was and 'no valid licence' in h and 'button-apply btn' not in h and 'no valid licence' in adm.get(C('needs')) and '09:00' in slots(cp, D2), (codes, slots(cp, D2)))
check('G5 nor is there a form for a new one', 'no valid licence' in adm.get(C(extra='&layout=edit&id=0&kind=room')) and 'wgb_rm_title' not in adm.get(C(extra='&layout=edit&id=0&kind=room')))
licence('valid', 'studio', 'clinica')
g = acl({'group': 'wgb c5'})['id']
root0 = sql("SELECT rules FROM joom_assets WHERE name='root.1'")
rules = json.loads(root0)
rules.setdefault('core.login.admin', {})[str(g)] = 1
sql("UPDATE joom_assets SET rules='%s' WHERE name='root.1'" % json.dumps(rules))
base = {'core.manage': {str(g): 1}, 'webgbooking.agenda.view': {str(g): 1}, 'webgbooking.schedule.own': {str(g): 1}}
set_rules(dict(base, **{'core.create': {str(g): 1}, 'core.edit': {str(g): 1}}))
add_user('wgbc5', group=g)
low = login('wgbc5', PW)
a = [raw(low, 'GET', C())[0], raw(low, 'GET', C('needs'))[0], raw(low, 'GET', C(extra='&layout=edit&id=%d' % R1))[0], save(R1, s=low, title='x')[0][0], close(R1, s=low)[0][0], need(sP, 'any', s=low)[0][0]]
check('G6 who may not change the structure: 403 everywhere, no entry in the menu', a == [403] * 6 and snap() == was and 'pack=clinica' not in low.get(BASE + P + '&view=bookings'), a)
struct = re.search(r"ACL_STRUCTURE\s*=\s*'([^']+)'", open(os.path.join(HERE, '..', '..', 'src', 'plg_system_webgbooking', 'src', 'Service', 'StaffScope.php'), encoding='utf-8').read()).group(1)
set_rules(dict(base, **{struct: {str(g): 1}}))
low = login('wgbc5', PW)
save(R1, s=low, title='Uno bis')
check('G7 who may change the structure works here without administering the component', res(R1).startswith('Uno bis|') and 'wgbRoomList' in low.get(C()) and 'pack=clinica' in low.get(BASE + P + '&view=bookings') and raw(low, 'GET', C('status'))[0] == 403, res(R1))
set_rules({})
sql("UPDATE joom_assets SET rules=%s WHERE name='root.1'" % q(root0))
sql("UPDATE joom_extensions SET enabled=1 WHERE element='webgbooking' AND folder='webservices'")
SU = sh(['docker', 'exec', J, 'php', '/tmp/mock/api_token.php', sql("SELECT id FROM joom_users WHERE username='admin'")]).strip().splitlines()[-1]


def api(path, method='GET', js=None, tok=None):
    rq = urllib.request.Request(BASE + '/api/index.php/v1/webgbooking/packs/clinica/' + path, data=json.dumps(js).encode() if js is not None else None, method=method,
                                headers={'Accept': 'application/vnd.api+json', 'Content-Type': 'application/json', 'Authorization': 'Bearer ' + (SU if tok is None else tok)})
    try:
        a_ = urllib.request.urlopen(rq, timeout=60)
        return a_.status, json.loads(a_.read() or b'{}')
    except urllib.error.HTTPError as e_:
        return e_.code, json.loads(e_.read() or b'{}')


c, j = api('rooms')
rows = {int(x_['id']): x_['attributes'] for x_ in j.get('data', [])}
check('G8 the web services list them, with kind, group, place', c == 200 and sorted(rows) == sorted([R1, R2, E1, E2]) and rows[E1]['kind'] == 'device' and rows[E1]['group'] == 'Ecografo' and rows[E1]['place_id'] == LOC and rows[R1]['kind'] == 'room' and rows[R1]['group'] is None and 'google_calendar_id' not in rows[R1], (c, str(j)[:400]))
save(R1, own='1', rows=[(2, '10:00', '11:30')])
c, j = api('rooms/%d' % R1)
check('G9 one, with its hours', c == 200 and j['data']['attributes']['hours'] == [{'weekday': 2, 'start': '10:00', 'end': '11:30'}], (c, str(j)[:300]))
check('G10 one that is not there, no token, a write: 404, 401, no address', api('rooms/98765')[0] == 404 and api('rooms', tok='x')[0] in (401, 403) and api('rooms', 'POST', {'title': 'x'})[0] == 404 and api('needs')[0] == 404)
sql("UPDATE joom_extensions SET enabled=0 WHERE element='studio' AND folder='webgbooking'")
check('G11 without Studio: no pages, no web services, and the booking still keeps to the rooms', raw(adm, 'GET', C())[0] == 404 and api('rooms')[0] == 404 and 'wgbClinicaStatus' in adm.get(C('')) and slots(cp, D2) == ['10:00', '10:30', '11:00'], slots(cp, D2))
sql("UPDATE joom_extensions SET enabled=1 WHERE element='studio' AND folder='webgbooking'")

check('Z1 no PHP errors in the log', php_errors() == err0, php_error_lines()[-4:])
if '--keep' not in sys.argv:
    clean()
    probe_stop()
print('RESULT pass=%d fail=%d' % (RES['pass'], RES['fail']))
