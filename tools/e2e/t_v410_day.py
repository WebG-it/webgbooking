"""0.41.0 C6, the day in columns (WebG Booking Advance: Clinica, on top of Studio) and the same day on paper.
  A  without rooms and with one place: one column for each person, no other tab
  B  columns by person, by room or device, by place: every booking where it belongs, and nowhere else; what has none is in a column of its own
  C  the hours: grey where the planner has nothing open, closures with their words, a long booking goes on in the hours after
  D  filters (place, people, cancelled, empty columns, day), hostile values
  E  who sees what: the same as the agenda of Studio, also for the rooms, the closures and the paper
  F  the paper: a sheet for each column, one alone, initials; never the phone, the email or the notes
  G  licence, token, escape
  J  in a real Chrome (playwright): a booking opens in the panel, it is dragged to another person, the scroll stays, the button prints
Two parts that can run side by side on two sites: 1 = A to G, 2 = J (without --part, both). Never touches a real site.
  python t_v410_day.py <port> <prefix> [--keep] [--shots <folder>] [--part 1|2]     (run after redeploy.sh; WGB_E2E_ADMIN_PASS must be set; WGB_ADVANCE_DIR = the clone of the packages)"""
import html as htm, subprocess, sys
from t_pack_lib import *
import chrome_js

ADV = os.environ.get('WGB_ADVANCE_DIR', os.path.join(HERE, '..', '..', '..', 'webgbooking-advance'))
C = lambda extra='', view='day': V(view, extra, 'clinica')
PART = sys.argv[sys.argv.index('--part') + 1] if '--part' in sys.argv else ''
text = lambda h: re.sub(r'\s+', ' ', htm.unescape(re.sub(r'<[^>]+>', ' ', h)))


def ins(table, **f):
    v = lambda x: 'NULL' if x is None else q(x)
    return int(sql('INSERT INTO joom_webgbooking_%s (%s) VALUES (%s); SELECT MAX(id) FROM joom_webgbooking_%s' % (table, ','.join(f), ','.join(v(x) for x in f.values()), table)))


operator = lambda title, **k: ins('operators', **dict(dict(title=title, slug=re.sub(r'\W+', '-', title.lower()), use_site_hours=1, state=1, ordering=5, is_default=0), **k))
place = lambda title, **k: ins('locations', **dict(dict(title=title, slug=title.lower().replace(' ', '-'), state=1, ordering=3, is_default=0), **k))
room = lambda title, **k: ins('resources', **dict(dict(title=title, slug=title.lower(), type='room', capacity=1, state=1, ordering=1), **k))


def bk(name, op, t, dur=30, loc=None, res=(), d=None, **k):
    i = ins('bookings', **dict(dict(created='2026-01-01 00:00:00', booking_date=d or D, booking_time=t, customer_name=name, customer_email='segreta@example.invalid', customer_phone='0655544433', status='confirmed', event_name='Visita',
                                    operator_id=op, location_id=loc, resource_id=res[0] if res else None, manage_token='tok%s' % os.urandom(8).hex(), duration_min=dur, notes='nota-cliente', internal_notes='nota-interna'), **k))
    for r in res:
        sql('INSERT INTO joom_webgbooking_booking_resource (booking_id,resource_id) VALUES (%d,%d)' % (i, r))
    return i


def cols(h):
    """{column: {'title', 'cells': {hour: html}, 'names': [...]}}, in order"""
    out = {}
    for m in re.finditer(r'<section class="wgb-day" data-col="(\d+)">(.*?)</section>', h, re.S):
        cells = {int(a): c for a, c in zip(re.findall(r'grid-row:(\d+)"', m.group(2)), re.findall(r'<div class="wgb-cell.*?</div>', m.group(2), re.S))}
        first = int(re.search(r'<span class="wgb-hour"[^>]*>(\d\d):00', h).group(1))
        out[int(m.group(1))] = {'title': text(re.search(r'<h3.*?</h3>', m.group(2), re.S).group(0)).strip(), 'cells': {r - 2 + first: c for r, c in cells.items()}, 'names': [htm.unescape(x) for x in re.findall(r'wgb-chip-name">([^<]*)<', m.group(2))]}
    return out


names = lambda h: {k: sorted(v['names']) for k, v in cols(h).items()}
sheets = lambda h: {int(a): b for a, b in re.findall(r'<section class="wgb-sheet" data-col="(\d+)">(.*?)</section>', h, re.S)}
code = lambda s, url: raw(s, 'GET', url)[0]

# ------------------------------------------------------------------ the site
for p in re.findall(r'^file\s+(.+\.zip)\s*$', subprocess.run([sys.executable, 'build.py'], cwd=ADV, capture_output=True, text=True).stdout, re.M):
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
sql('UPDATE joom_webgbooking_locations SET hours=NULL, state=1')
D = next(day(o) for o in range(14, 21) if datetime.date.fromisoformat(day(o)).weekday() == 1)
D2 = (datetime.date.fromisoformat(D) + datetime.timedelta(days=1)).isoformat()
ON = '&date=' + D
LOC = int(sql('SELECT id FROM joom_webgbooking_locations WHERE is_default=1'))
DEF = int(sql('SELECT id FROM %s WHERE is_default=1' % OP))
adm = admin_login()
err0 = php_errors()

print('--- A. no rooms, one place')
A_, B_ = operator('Anna Rossi', color='#aa3355'), operator('Bruno Neri')
bk('Uno', A_, '09:00')
h = adm.get(C(ON))
check('A1 a column for each person, in use', set(cols(h)) == {DEF, A_, B_} and names(h)[A_] == ['Uno'] and names(h)[B_] == [], names(h))
check('A2 nothing else to choose from, and asking for it gives the people', 'data-by="operator"' in h and 'by=room' not in h and 'by=place' not in h and 'data-by="operator"' in adm.get(C(ON + '&by=room')))
check('A3 no missing word', 'PLG_WEBGBOOKING' not in h and '%operator' not in h and '%resource' not in h)
m = adm.get(BASE + P + '&view=bookings')
check('A4 an entry of its own in the menu, and the one of the rooms', 'Day in columns' in m and 'view=rooms' in m)
check('A5 the entry is the one on display, the other is not', re.search(r'active fw-bold" aria-current="page"[^>]*>Day in columns', h) is not None and len(re.findall(r'nav-link active fw-bold', h)) == 1 and re.search(r'aria-current="page"[^>]*>Resources', adm.get(C('', 'rooms'))) is not None)

print('--- B. people, rooms, places')
L2 = place('Sede B')
R1, R2, R3 = room('Stanza 1', location_id=LOC), room('Stanza 2', location_id=L2), room('Stanza spenta', state=0)
E1 = room('Ecografo', type='d:Eco')
sql('DELETE FROM ' + BK)
i1 = bk('Maria Verdi', A_, '09:15', 90, LOC, (R1, E1))
bk('Luca Blu', B_, '09:30', 30, L2, (R2,))
bk('Senza Stanza', B_, '11:00', 30, LOC)
bk('Senza Nessuno', None, '12:00', 30, None)
bk('Vecchia Stanza', A_, '15:00', 30, LOC, (R3,))
bk('Altro Giorno', A_, '09:00', 30, LOC, (R1,), d=D2)
h = adm.get(C(ON))
check('B1 by person', names(h) == {DEF: [], A_: ['Maria Verdi', 'Vecchia Stanza'], B_: ['Luca Blu', 'Senza Stanza'], 0: ['Senza Nessuno']}, names(h))
check('B2 the room and the device are written on the booking', 'Visita · ' in h and re.search(r'wgb-chip-2">Visita · (Stanza 1, Ecografo|Ecografo, Stanza 1)<', h) is not None)
h = adm.get(C(ON + '&by=room'))
check('B3 by room: with a device it is in both, the one switched off is there for its booking', names(h) == {R1: ['Maria Verdi'], R2: ['Luca Blu'], R3: ['Vecchia Stanza'], E1: ['Maria Verdi'], 0: ['Senza Nessuno', 'Senza Stanza']}, names(h))
check('B4 the rooms first, then the devices, then what has none; the place under the name', list(cols(h))[-2:] == [E1, 0] and 'Sede B' in cols(h)[R2]['title'], [c['title'] for c in cols(h).values()])
check('B5 off and with no booking: no column', R3 not in cols(adm.get(C('&by=room&date=' + D2))) and R1 in cols(adm.get(C('&by=room&date=' + D2))))
h = adm.get(C(ON + '&by=place'))
check('B6 by place', names(h) == {LOC: ['Maria Verdi', 'Senza Stanza', 'Vecchia Stanza'], L2: ['Luca Blu'], 0: ['Senza Nessuno']}, names(h))
check('B7 in the columns of people an hour can be booked and dropped on, elsewhere not', 'wgb-add' in adm.get(C(ON)) and 'wgb-add' not in h and 'data-hour' not in h and 'data-stay="column"' in h and 'data-movable' not in h)
bk('Ora Rotta', A_, '25:99', 30, LOC)
h = adm.get(C(ON))
check('B8 a time that cannot be read: said, not lost', 'Ora Rotta' in h and 'Ora Rotta' not in str(names(h)), names(h))
check('B9 a booking opens in the agenda of Studio, with this day', re.search(r'class="wgb-chip[^>]*href="[^"]*pack=studio&amp;view=agenda&amp;layout=booking&amp;id=%d&amp;mode=day&amp;date=%s' % (i1, D), h) is not None)



def middle():
    print('--- C. the hours')
    h = cols(adm.get(C(ON)))
    grey = lambda c: [k for k, v in c['cells'].items() if 'wgb-grey' in v]
    check('C1 outside his hours it is grey; who follows the site has the ones of the site', grey(h[B_]) == [8] + list(range(12, 19)) and grey(h[A_]) == [8, 18], (grey(h[B_]), grey(h[A_])))
    sql("UPDATE joom_extensions SET params=JSON_SET(params,'$.work_days',JSON_ARRAY('1','2','3','4','5')) WHERE " + OPTIONS_ROW)
    sat = (datetime.date.fromisoformat(D) + datetime.timedelta(days=4)).isoformat()
    h_ = cols(adm.get(C('&date=' + sat)))
    check('C1b on a day the site is closed it is grey from top to bottom', len(grey(h_[A_])) == len(h_[A_]['cells']), grey(h_[A_]))
    ins('eventtypes', slug='solito', title='Solito', description='', state=1, listed=1, duration='30', buffer_before='', buffer_after='', location='phone', avail_start='06:00', avail_end='', avail_days='', avail_notice='', avail_window='', price_amount='',
        price_currency='', price_label='', custom_fields='', staff_to='', redirect_url='', confirm_manual=0, allow_guest=1, show_newsletter=0, ordering=0, created='2026-01-01', modified='2026-01-01')
    ins('eventtypes', slug='sabato', title='Sabato', description='', state=1, listed=1, duration='30', buffer_before='', buffer_after='', location='phone', avail_start='10:00', avail_end='12:00', avail_days='6', avail_notice='', avail_window='', price_amount='',
        price_currency='', price_label='', custom_fields='', staff_to='', redirect_url='', confirm_manual=0, allow_guest=1, show_newsletter=0, ordering=0, created='2026-01-01', modified='2026-01-01')
    h_ = cols(adm.get(C('&date=' + sat)))
    check('C1c a service with its own hours on that day opens them', [k for k in h_[A_]['cells'] if k not in grey(h_[A_])] == [10, 11], grey(h_[A_]))
    sun = (datetime.date.fromisoformat(D) + datetime.timedelta(days=5)).isoformat()
    x = ins('exceptions', scope='site', date_from=sun, date_to=sun, kind='open')
    h_ = cols(adm.get(C('&date=' + sun)))
    check('C1d an extra opening, all day, on a closed day: the hours of the site', grey(h_[A_]) == [8, 18], grey(h_[A_]))
    sql('DELETE FROM joom_webgbooking_exceptions WHERE id=%d' % x)
    sql("UPDATE joom_webgbooking_eventtypes SET inperson=1, inperson_places=%s WHERE slug='solito'" % q(json.dumps([{'title': 'Ambulatorio', 'address': 'Via Uno 1', 'days': ['0'], 'from': '15:00', 'to': '17:00'}])))
    h_ = cols(adm.get(C('&date=' + sun)))
    check('C1e a place of a meeting in person open on that day', [k for k in h_[A_]['cells'] if k not in grey(h_[A_])] == [15, 16], grey(h_[A_]))
    sql("UPDATE joom_extensions SET params=JSON_SET(params,'$.work_days',JSON_ARRAY('0','1','2','3','4','5','6')) WHERE " + OPTIONS_ROW)
    check('C2 a booking that goes on is in the hours after, not in the one it ends at', 'until 10:45, Maria Verdi' in h[A_]['cells'][10] and 'until' not in h[A_]['cells'][9] + h[A_]['cells'][11] + h[B_]['cells'][10])
    sql("UPDATE joom_webgbooking_resources SET hours='{\"2\":[[540,660]]}' WHERE id=%d" % R1)
    ins('exceptions', scope='resource', scope_id=R1, date_from=D, date_to=D, start_min=600, end_min=660, kind='closed', note='Tinteggiatura')
    ins('exceptions', scope='resource', scope_id=E1, date_from=D, date_to=D2, kind='closed', note='Guasto')
    ins('exceptions', scope='location', scope_id=L2, date_from=D, date_to=D, kind='closed', note='Patrono')
    ins('exceptions', scope='operator', scope_id=A_, date_from=D, date_to=D, start_min=1200, end_min=1260, kind='closed', note='Corso')
    h = cols(adm.get(C(ON + '&by=room')))
    check('C3 a room: its hours, its closure, its words', grey(h[R1]) == [8] + list(range(10, 19)) and 'Tinteggiatura' in h[R1]['cells'][10] and '10:00-11:00' in h[R1]['cells'][10] and 'view=rooms&amp;layout=closure&amp;id=%d' % R1 in h[R1]['cells'][10], grey(h[R1]))
    check('C4 the whole day is under the name, and grey', 'All day Guasto' in h[E1]['title'] and len(grey(h[E1])) == len(h[E1]['cells']) and len(grey(h[R2])) == 11 and len(grey(h[R3])) == 11 and 'Patrono' not in h[R2]['title'], (h[E1]['title'], grey(h[R2])))
    h = adm.get(C(ON + '&by=place'))
    check('C5 a place', 'Patrono' in cols(h)[L2]['title'] and grey(cols(h)[LOC]) == [] and 'Tinteggiatura' not in h)
    h = cols(adm.get(C(ON)))
    check('C6 a person: the hour of the closure is shown even if it is late', 'Corso' in h[A_]['cells'][20] and grey(h[A_]) == [8, 18, 19, 20], grey(h[A_]))

    print('--- D. filters')
    h = adm.get(C(ON + '&by=room&place=%d' % L2))
    check('D1 one place: its rooms, the ones that are carried around, its bookings', names(h) == {R2: ['Luca Blu'], E1: []}, names(h))
    h = adm.get(C(ON + '&op=%d' % B_))
    check('D2 one person', names(h) == {B_: ['Luca Blu', 'Senza Stanza']}, names(h))
    check('D3 more than one, and the other columns follow', set(names(adm.get(C(ON + '&op=%d,%d' % (A_, B_))))) == {A_, B_} and names(adm.get(C(ON + '&by=place&op=%d' % B_)))[LOC] == ['Senza Stanza'])
    check('D4 without the empty ones', DEF not in cols(adm.get(C(ON + '&hide=1'))) and A_ in cols(adm.get(C(ON + '&hide=1'))))
    x = bk('Annullata', B_, '09:00', 120, LOC, (R1,), status='cancelled')
    h = adm.get(C(ON + '&all=1'))
    check('D5 a cancelled one only when asked, and it does not go on', 'Annullata' not in adm.get(C(ON)) and 'Annullata' in names(h)[B_] and 'until 11:00, Annullata' not in h)
    h = adm.get(C('&date=2031-01-07'))
    check('D6 a day with nothing: said, the columns are there', 'No booking on this day' in h and A_ in cols(h))
    bad = ["&by[]=room", "&by=x'", '&date=2027-02-31', '&date[]=x', '&op=x', '&op[]=1%20OR%201', '&place=abc', '&place[]=1', '&hide[]=1', '&all=2', '&layout=x', '&layout=print&short[]=1', "&date=1';--"]
    check('D7 hostile values: the page, never an error', [b for b in bad if code(adm, C(b)) != 200] == [], [(b, code(adm, C(b))) for b in bad])
    check('D8 a person or a place that is not there', [code(adm, C(ON + e)) for e in ('&op=98765', '&place=98765', '&layout=print&op=98765')] == [403] * 3)

    print('--- E. who sees what')
    g = {n: acl({'group': 'wgb c6 ' + n})['id'] for n in ('anna', 'none')}
    root0 = sql("SELECT rules FROM joom_assets WHERE name='root.1'")
    rules = json.loads(root0)
    for i in g.values():
        rules.setdefault('core.login.admin', {})[str(i)] = 1
    sql("UPDATE joom_assets SET rules=%s WHERE name='root.1'" % q(json.dumps(rules)))
    set_rules({'core.manage': {str(i): 1 for i in g.values()}})
    perm(A_, view=[g['anna']])
    add_user('wgbanna', group=g['anna']), add_user('wgbnone', group=g['none'])
    anna, none = login('wgbanna', PW), login('wgbnone', PW)
    h = anna.get(C(ON))
    check('E1 only her bookings, only her column', names(h) == {A_: ['Maria Verdi', 'Vecchia Stanza']} and not re.search('Luca|Bruno|Senza', h), names(h))
    ids = lambda h_: sorted(set(re.findall(r'layout=booking&amp;id=(\d+)', h_)))
    check('E2 the same as in the agenda of Studio', ids(h) == ids(anna.get(V('agenda', '&mode=day' + ON))) and ids(h) != [], (ids(h), ids(anna.get(V('agenda', '&mode=day' + ON)))))
    check('E2b and for who administers', ids(adm.get(C(ON))) == ids(adm.get(V('agenda', '&mode=day' + ON))))
    h = anna.get(C(ON + '&by=room'))
    check('E3 only the rooms of her bookings, with no note of a closure', set(cols(h)) == {R1, R3, E1} and 'Stanza 2' not in h and 'Tinteggiatura' not in h and 'layout=closure' not in h and '10:00-11:00' in h, (list(cols(h)),))
    h = anna.get(C(ON + '&by=place'))
    check('E4 only her place', 'Sede B' not in h and 'Patrono' not in h)
    check('E5 by number: another person, another place, the sheet of another column', [code(anna, C(ON + e)) for e in ('&op=%d' % B_, '&place=%d' % L2, '&layout=print&col=%d' % B_, '&layout=print&by=room&col=%d' % R2, '&layout=print&col=0', '&layout=print&col=98765')] == [403] * 6)
    p_ = anna.get(C(ON + '&layout=print&tmpl=component'))
    check('E6 her paper has only hers', set(sheets(p_)) == {A_} and not re.search('Luca|Bruno|Senza', p_), list(sheets(p_)))
    check('E7 she may look, not change: no hour to book, nothing to drag', 'wgb-add' not in anna.get(C(ON)) and 'data-movable' not in anna.get(C(ON)) and 'data-stay="right"' in anna.get(C(ON)))
    check('E7b by room, on a day with no room of hers: the page stays by room', 'data-by="room"' in anna.get(C('&by=room&date=2031-01-07')))
    set_rules({'core.manage': {str(i): 1 for i in g.values()}, 'core.create': {str(g['anna']): 1}, 'core.edit': {str(g['anna']): 1}})
    perm(A_, view=[g['anna']], edit=[g['anna']]), perm(B_, view=[g['anna']])
    h = anna.get(C(ON))
    sec = lambda o: re.search(r'data-col="%d">.*?</section>' % o, h, re.S).group(0)
    check('E7c she sees two and may change one: only in hers an hour can be booked or dropped on', 'wgb-add' in sec(A_) and 'data-hour' in sec(A_) and 'Luca Blu' in sec(B_) and 'wgb-add' not in sec(B_) and 'data-hour' not in sec(B_))
    acl({'operator': A_, 'rules': {'webgbooking.agenda.view': {str(g['anna']): 1}, 'webgbooking.booking.edit': {str(g['anna']): 1}, 'webgbooking.schedule.own': {str(g['anna']): 1}}})
    acl({'operator': B_, 'rules': {'webgbooking.agenda.view': {str(g['anna']): 1}, 'webgbooking.booking.edit': {str(g['anna']): 1}}})
    n_ = lambda o: anna.get(V('agenda', '&layout=new&date=%s&time=14:00&operator=%d' % (D, o)))
    quick = lambda h__: ('block.close' in h__, text(' '.join(re.findall(r'<button type="submit" form="wgbOffForm"[^>]*>([^<]*)<', h__))))
    a_, b_ = quick(n_(A_)), quick(n_(B_))
    check('E7e "not there" for somebody whose hours she may not change is never offered for another one', a_[0] and 'Anna Rossi 14:00' in a_[1] and b_ == (True, ''), (a_, b_))
    sql('UPDATE %s SET state=0 WHERE id=%d' % (OP, B_))
    h = adm.get(C(ON))
    check('E7d somebody switched off, with a booking: the column is there, nothing to book in it', 'Luca Blu' in sec(B_) and 'wgb-add' not in sec(B_) and 'data-hour' in sec(B_))
    sql('UPDATE %s SET state=1' % OP)
    perm(B_), perm(A_, view=[g['anna']])
    set_rules({'core.manage': {str(i): 1 for i in g.values()}})
    m = anna.get(BASE + P + '&view=bookings')
    check('E8 her menu has the day, not the rooms', 'Day in columns' in m and 'view=rooms' not in m)
    check('E9 who sees no booking: 403, and no entry', code(none, C(ON)) == 403 and code(none, C(ON + '&layout=print')) == 403 and 'Day in columns' not in none.get(BASE + P + '&view=bookings'))
    check('E10 who is not logged in gets no name', 'Maria' not in Sess().get(C(ON)) and 'Maria' not in Sess().get(C(ON + '&layout=print&tmpl=component')))

    print('--- F. the paper')
    h = adm.get(C(U + '&by=room'))
    s_ = sheets(h)
    check('F1 a sheet for each room that has somebody', set(s_) == {R1, R2, R3, E1, 0} and 'Maria Verdi' in s_[R1] and 'Maria Verdi' in s_[E1] and 'Luca' not in s_[R1] and '09:15-10:45' in s_[R1] and 'Anna Rossi' in s_[R1], list(s_))
    check('F2 never the phone, the email, the notes', not re.search(r'segreta@|0655544433|nota-cliente|nota-interna', h))
    check('F3 one alone, also with nobody in it', set(sheets(adm.get(C(U + '&by=room&col=%d' % R2)))) == {R2} and 'No booking on this day' in sheets(adm.get(C(U + '&col=%d' % DEF)))[DEF])
    check('F4 what is not a number, or is not there', [code(adm, C(U + '&col=' + e)) for e in ('98765', 'x', '-1', '0x')] == [403] * 4)
    check('F4b a list instead of a number is not an error page', code(adm, C(U + '&col[]=1')) in (200, 403))
    h = adm.get(C(U + '&by=room&short=1'))
    check('F5 initials', 'M. V.' in h and not re.search('Maria|Verdi|Luca|Blu<|Rotta', h))
    h = adm.get(C(U))
    check('F6 by person the room is written', 'Stanza 1' in sheets(h)[A_] and '<button' in h and 'print.css' in h and 'print.js' in h)
    bk('Domani Presto', A_, '08:00', 30, LOC, status='pending')
    t_ = text(sheets(adm.get(C(U)))[A_])
    check('F7 in order of time, and a state that is not the usual one is written', t_.index('Domani Presto') < t_.index('Maria Verdi') and re.search(r'Domani Presto \([^)]+\)', t_) is not None, t_)
    check('F8 a day with nothing', 'No booking on this day' in adm.get(C('&layout=print&date=2031-01-07')))

    print('--- G. licence, token, escape')
    sql("UPDATE %s SET customer_name='<img src=x onerror=alert(1)>', event_name='<b>x</b>' WHERE id=%d" % (BK, i1))
    sql("UPDATE joom_webgbooking_resources SET title='\"><script>alert(2)</script>' WHERE id=%d" % R1)
    sql("UPDATE %s SET title='<i>Anna</i>', color='red;background:url(x)' WHERE id=%d" % (OP, A_))
    allh = ''.join(adm.get(C(ON + e)) for e in ('', '&by=room', '&by=place', '&layout=print', '&layout=print&by=room', '&layout=print&short=1'))
    check('G1 nothing typed by somebody becomes markup', not re.search(r'<img src=x|<b>x</b>|<script>alert\(2|<i>Anna|url\(x\)', allh) and '&lt;img src=x' in allh)
    was = sql('SELECT GROUP_CONCAT(id,booking_time,status) FROM ' + BK)
    r = raw(adm, 'POST', SUBMIT('day', 'clinica'), [('action', 'booking.cancel'), ('id', str(i1)), ('confirm', '1'), (csrf(adm), '1')])
    check('G2 nothing can be written here', r[0] == 403 and sql('SELECT GROUP_CONCAT(id,booking_time,status) FROM ' + BK) == was, r[0])
    licence('expired', 'studio', 'clinica')
    h = adm.get(C(ON))
    check('G3 licence not valid: it is read, with the notice, nothing to change', 'no valid licence' in h and 'Luca Blu' in h and 'wgb-add' not in h and 'data-movable' not in h and set(sheets(adm.get(C(U)))) != set())
    cfg_set({'licence': {'studio': {'state': 'expired', 'pack': 'studio', 'domain': 'x.test', 'expires': 1700000000, 'checked_at': 1796000000}, 'clinica': {'state': 'valid', 'pack': 'clinica', 'domain': 'x.test', 'expires': 4102444800, 'checked_at': 1796000000}}})
    h = adm.get(C(ON))
    check('G4 only the one of Studio is not valid: nothing to change either', 'Luca Blu' in h and 'wgb-add' not in h and 'data-movable' not in h and 'Studio is not valid' in h and 'licence for Clinica' not in h, text(h)[-300:])
    licence('valid', 'studio', 'clinica')
    sql("UPDATE %s SET customer_name='Maria Verdi', event_name='Visita' WHERE id=%d" % (BK, i1))
    sql("UPDATE joom_webgbooking_resources SET title='Stanza 1' WHERE id=%d" % R1)
    sql("UPDATE %s SET title='Anna Rossi', color='#aa3355' WHERE id=%d" % (OP, A_))
    set_rules({})
    sql("UPDATE joom_assets SET rules=%s WHERE name='root.1'" % q(root0))



sql("UPDATE %s SET use_site_hours=0 WHERE id=%d" % (OP, B_))
ins('schedules', operator_id=B_, weekday=2, start_min=540, end_min=720)
U = ON + '&layout=print&tmpl=component'
if PART != '2':
    middle()
print('--- J. in Chrome')
if PART == '1':
    print('  in the other part')
elif not chrome_js.available():
    print('  SKIP playwright is not installed')
else:
    from playwright.sync_api import sync_playwright
    shots = sys.argv[sys.argv.index('--shots') + 1] if '--shots' in sys.argv else ''
    for n in range(9):
        operator('Medico %d' % n, color='#2f%d0a%d' % (n, n))
    sql("DELETE FROM %s WHERE customer_name='Ora Rotta'" % BK)
    svc = ins('eventtypes', slug='visita', title='Visita', description='', state=1, listed=1, duration='30', buffer_before='', buffer_after='', location='phone', avail_start='', avail_end='', avail_days='', avail_notice='', avail_window='', price_amount='',
              price_currency='', price_label='', custom_fields='', staff_to='', redirect_url='', confirm_manual=0, allow_guest=1, show_newsletter=0, ordering=0, created='2026-01-01', modified='2026-01-01')
    for o in (A_, B_):
        sql('INSERT INTO joom_webgbooking_service_operator (service_id,operator_id,visible,ordering) VALUES (%d,%d,1,%d)' % (svc, o, o))
    sql('UPDATE %s SET service_id=%d' % (BK, svc))
    with sync_playwright() as pw:
        try:
            b = pw.chromium.launch(channel='chrome', headless=True)
        except Exception:
            b = pw.chromium.launch(headless=True)
        ctx = b.new_context(viewport={'width': 1440, 'height': 900})
        ctx.set_default_timeout(10000)
        ctx.add_cookies([{'name': c.name, 'value': c.value, 'url': BASE + '/administrator/'} for c in adm.cj])
        pg = ctx.new_page()
        errs = []
        pg.on('pageerror', lambda e: errs.append(str(e)))
        snap = lambda n: shots and pg.screenshot(path=os.path.join(shots, n + '.png'))
        go = lambda e='': (pg.goto(C(ON + e)), pg.wait_for_selector('.wgb-js'))
        go()
        snap('persone')
        drag = lambda src, dst: (pg.evaluate("document.querySelector('.wgb-ag-main').scrollIntoView({behavior: 'instant'})"), src.drag_to(dst))   # a page that scrolls half way loses the drag
        box = pg.evaluate("(() => { const c = document.querySelector('.wgb-cols'); c.scrollLeft = 300; c.scrollTop = 60; const h = c.querySelector('.wgb-hour').getBoundingClientRect(), k = c.querySelector('.wgb-day > h3').getBoundingClientRect(), r = c.getBoundingClientRect(); return [c.scrollWidth > c.clientWidth, Math.abs(h.left - r.left) < 3, Math.abs(k.top - r.top) < 3, document.documentElement.scrollWidth <= innerWidth]; })()")
        check('J1 many people: the day scrolls inside itself, hours and names stay in sight', box == [True] * 4, box)
        pg.check('#wgbDayHide')
        pg.wait_for_url('**hide=1**')
        check('J2 a box of the filter works at once', pg.locator('.wgb-day').count() < 12 and pg.locator('[data-wgb-agenda].wgb-js').count() == 1, pg.locator('.wgb-day').count())
        go()
        pg.evaluate("document.querySelector('.wgb-cols').scrollLeft = 250")
        pg.click('.wgb-chip:has-text("Luca Blu")')
        pg.wait_for_selector('dialog[open] [data-wgb-detail]')
        snap('pannello')
        check('J3 a booking opens in its panel, on this page', 'Luca Blu' in pg.inner_text('dialog') and 'view=day' in pg.url)
        pg.keyboard.press('Escape')
        src, dst = pg.locator('.wgb-chip:has-text("Senza Stanza")'), pg.locator('.wgb-cell[data-op="%d"][data-hour="14"]' % A_)
        drag(src, dst)
        pg.wait_for_selector('dialog[open] [data-wgb-move]')
        said = pg.inner_text('dialog [data-wgb-moveto]')
        check('J4 dragged on the column of another person: day, hour and name are in the words, nothing is changed yet', '14:00' in said and 'Anna Rossi' in said, said)
        check('J5 and in the form', pg.input_value('dialog [data-wgb-move] [name=time]') == '14:00' and sql("SELECT booking_time FROM %s WHERE customer_name='Senza Stanza'" % BK) == '11:00', pg.input_value('dialog [data-wgb-move] [name=time]'))
        pg.keyboard.press('Escape')
        drag(pg.locator('.wgb-chip:has-text("Senza Stanza")'), pg.locator('.wgb-cell[data-op="%d"][data-hour="10"]' % B_))
        pg.wait_for_selector('dialog[open] [data-wgb-move]')
        said = pg.inner_text('dialog [data-wgb-moveto]')
        check('J6 in his own column only the time changes', '10:00' in said and 'Bruno' not in said, said)
        pg.keyboard.press('Escape')
        go('&by=room')
        snap('stanze')
        drag(pg.locator('.wgb-chip:has-text("Luca Blu")'), pg.locator('.wgb-day[data-col="%d"] .wgb-cell >> nth=5' % R1))
        check('J7 in the columns of the rooms it does not move, and it says why', 'cannot be dragged here' in pg.inner_text('.wgb-flash') and pg.locator('dialog[open]').count() == 0)
        pg.goto(C(U + '&by=room'))
        snap('stampa')
        pg.evaluate('window.print = () => { window.printed = 1; }')
        pg.click('[data-wgb-print]')
        check('J8 the button prints; on paper no menu and no button, a page for each sheet', pg.evaluate('window.printed') == 1 and not pg.is_visible('nav[aria-label="WebG Booking"]'))
        pdf = pg.pdf(format='A4')
        check('J8b as many pages as sheets', len(re.findall(rb'/Type\s*/Page\b', pdf)) == pg.locator('.wgb-sheet').count(), (len(re.findall(rb'/Type\s*/Page\b', pdf)), pg.locator('.wgb-sheet').count()))
        pg.set_viewport_size({'width': 390, 'height': 800})
        pg.emulate_media(color_scheme='dark')
        go()
        pg.evaluate("document.documentElement.setAttribute('data-bs-theme','dark'); document.documentElement.setAttribute('data-color-scheme','dark')")
        pg.wait_for_timeout(800)
        pg.evaluate("document.querySelector('.wgb-ag-bar').scrollIntoView({behavior: 'instant'})")
        snap('telefono')
        pg.evaluate("document.querySelector('.wgb-cols').scrollIntoView({behavior: 'instant'})")
        snap('telefono2')
        check('J9 on a phone the page does not go out of the screen', pg.evaluate('document.documentElement.scrollWidth <= innerWidth + 1'), pg.evaluate('[document.documentElement.scrollWidth, innerWidth]'))
        check('J10 no error of the scripts', errs == [], errs)
        b.close()

check('Z1 no PHP errors in the log', php_errors() == err0, php_error_lines()[-4:])
if '--keep' not in sys.argv:
    clean()
    probe_stop()
print('RESULT pass=%d fail=%d' % (RES['pass'], RES['fail']))
