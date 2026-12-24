"""0.38.0 S1-8, the agenda in columns, read only (package Studio of the private repo, view `agenda`, served by the core's controller `pack`):
  A  Day: a column per operator, the bookings in the right column and place on the grid, side by side when they overlap, every status with its word, the
     operator colour (a hostile colour is the neutral one), a booking with no operator, a booking whose time cannot be read, the stylesheet of the media folder
  B  the filter by place (an unknown place is a 403, a hostile value is ignored)
  C  Week: one operator, a column per day, the first active operator when none is asked
  D  the detail of a booking (internal notes, origin, presence), a number that is not a booking, a hostile number
  E  escape: names, services, notes, internal notes, status and colour written by a hostile hand never reach the page as markup; nothing private in the grid
  F  roles: a role on an operator, on a place, two roles, a role with the ACL "see the bookings" off, a user with no role, a guest: IDOR by operator=, place=, id=
  G  licence not valid: the agenda is there (read only) with the notice, and a write sent to it is refused
  H  hostile parameters: mode, date, operator, place, id as text, lists, SQL: no PHP error, no leak
The package is built from a clone of the private repo (WGB_ADVANCE_DIR). Never touches a real site.
  python t_v380_agenda_view.py <port> <prefix>      (run after redeploy.sh; WGB_E2E_ADMIN_PASS must be set)"""
import sys, os, json, re, io, base64, subprocess, zipfile, urllib.parse, urllib.request, urllib.error
from t_admin_lib import *

HERE = os.path.dirname(os.path.abspath(__file__))
ADV = os.environ.get('WGB_ADVANCE_DIR', os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', 'webgbooking-advance'))
P = '/administrator/index.php?option=com_webgbooking'
V = lambda view, extra='': BASE + P + '&task=pack.display&pack=studio&view=' + view + extra
SUBMIT = lambda view='': BASE + P + '&task=pack.submit&pack=studio' + (('&view=' + view) if view else '')
VALID = {'licence': {'studio': {'state': 'valid', 'pack': 'studio', 'domain': 'x.test', 'expires': 4102444800, 'checked_at': 1796000000}}}
EXPIRED = {'licence': {'studio': {'state': 'expired', 'pack': 'studio', 'domain': 'x.test', 'expires': 1700000000, 'checked_at': 1796000000}}}
PW = 'Agv-' + os.urandom(6).hex() + '-pw'
SECRET_ERR = re.compile(r'(?i)(fatal error|stack trace|uncaught|Warning: |Notice: |Deprecated: )')
BK = 'joom_webgbooking_bookings'
STAFF = 'joom_webgbooking_staff'


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def raw(sess, method, url, data=None):
    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(sess.cj), NoRedirect)
    body = urllib.parse.urlencode(data, doseq=True).encode() if data is not None else None
    try:
        r = op.open(urllib.request.Request(url, data=body, method=method), timeout=90)
        return r.status, dict(r.headers), r.read().decode('utf-8', 'replace')
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read().decode('utf-8', 'replace')


def follow(sess, resp):
    st, hd, _ = resp
    loc = hd.get('Location') or hd.get('location') or ''
    if st not in (301, 302, 303) or not loc:
        return ''
    return sess.get(urllib.parse.urljoin(BASE + '/administrator/', loc))


def tokens(h):
    return re.findall(r'<input type="hidden" name="([0-9a-f]{32})" value="1"', h)


def login(user, pw):
    s = Sess()
    h = s.get(BASE + '/administrator/index.php')
    data = {'username': user, 'passwd': pw, 'option': 'com_login', 'task': 'login', 'return': base64.b64encode(b'index.php').decode()}
    for t in tokens(h):
        data[t] = '1'
    s.post(BASE + '/administrator/index.php', data)
    return s


def q(v):
    return "'" + str(v).replace('\\', '\\\\').replace("'", "''") + "'"


def set_rules(rules):
    sql("UPDATE joom_assets SET rules='%s' WHERE name='com_webgbooking'" % json.dumps(rules))


def cfg_set(d):
    sh(['docker', 'exec', '-i', J, 'sh', '-c', 'cat > /tmp/wgb_probe.cfg; chmod 644 /tmp/wgb_probe.cfg'], inp=json.dumps(d).encode())


def ext_enable(folder, element, on):
    sql("UPDATE joom_extensions SET enabled=%d WHERE element='%s' AND folder='%s'" % (1 if on else 0, element, folder))


def php_errors():
    return int(jx("grep -c -E 'PHP (Fatal|Parse|Warning|Notice|Deprecated)' /var/log/apache2/error.log 2>/dev/null || echo 0").strip().splitlines()[-1] or 0)


def add_user(username, block=0, group=6):
    pwh = jx("php -r 'echo password_hash(\"%s\", PASSWORD_BCRYPT);'" % PW).strip()
    sql("DELETE FROM joom_user_usergroup_map WHERE user_id IN (SELECT id FROM joom_users WHERE username=%s)" % q(username))
    sql("DELETE FROM joom_users WHERE username=%s" % q(username))
    sql("INSERT INTO joom_users (name,username,email,password,block,sendEmail,registerDate,lastvisitDate,activation,params,lastResetTime,resetCount,requireReset) VALUES (%s,%s,%s,%s,%d,0,NOW(),NOW(),'','{}',NOW(),0,0)"
        % (q(username), q(username), q(username + '@example.invalid'), q(pwh), block))
    uid = int(sql('SELECT id FROM joom_users WHERE username=%s' % q(username)))
    sql('INSERT INTO joom_user_usergroup_map (user_id,group_id) VALUES (%d,%d)' % (uid, group))
    return uid


def add_op(slug, title, color='NULL', state=1):
    sql('INSERT INTO joom_webgbooking_operators (title,slug,use_site_hours,state,ordering,is_default,color) VALUES (%s,%s,1,%d,5,0,%s)' % (q(title), q(slug), state, color if color == 'NULL' else q(color)))
    return int(sql('SELECT id FROM joom_webgbooking_operators WHERE slug=%s' % q(slug)))


def add_loc(slug, title):
    sql("INSERT INTO joom_webgbooking_locations (title,slug,state,ordering,is_default) VALUES (%s,%s,1,3,0)" % (q(title), q(slug)))
    return int(sql("SELECT id FROM joom_webgbooking_locations WHERE slug=%s" % q(slug)))


def add_bk(op, loc, name, date, time='10:00', dur=30, status='confirmed', service='Visita', notes='', internal='', origin='web', att='', sync='ok'):
    sql("INSERT INTO %s (created,booking_date,booking_time,customer_name,customer_email,customer_phone,status,event_name,operator_id,location_id,manage_token,duration_min,notes,internal_notes,origin,attendance,sync_state) "
        "VALUES (NOW(),%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)"
        % (BK, q(date), q(time), q(name), q('mail' + os.urandom(4).hex() + '@example.invalid'), q('+39 333 555 0101'), q(status), q(service), op if op else 'NULL', loc if loc else 'NULL', q(os.urandom(16).hex()),
           dur, q(notes), q(internal), q(origin), q(att) if att else 'NULL', q(sync)))
    return int(sql('SELECT MAX(id) FROM %s' % BK))


def role(uid, scope, sid, level):
    sql('INSERT INTO %s (user_id,scope,scope_id,level) VALUES (%d,%s,%s,%s)' % (STAFF, uid, q(scope), sid if sid else 'NULL', q(level)))


def blocks(h):
    return sorted(int(x) for x in re.findall(r'data-booking="(\d+)"', h))


def heads(h):
    return [re.sub(r'<[^>]+>', '', x).strip() for x in re.findall(r'<h3 class="wgb-ag-head">(.*?)</h3>', h, re.S)]


# ------------------------------------------------------------------ setup
r = subprocess.run([sys.executable, 'build.py'], cwd=ADV, capture_output=True, text=True)
m = re.search(r'file\s+(.+\.zip)\s+sha256\s+([0-9a-f]{64})', r.stdout.replace('\r', ''), re.S)
check('S0 the private repo builds the Studio package', r.returncode == 0 and bool(m), r.stdout + r.stderr)
zdata = open(m.group(1).strip(), 'rb').read()
check('S0b the package carries the agenda stylesheet and its asset file', all(n in zipfile.ZipFile(io.BytesIO(zdata)).namelist() for n in ('media/css/agenda.css', 'media/joomla.asset.json', 'tmpl/agenda/grid.php', 'tmpl/agenda/booking.php', 'src/Admin/AgendaScreen.php')))
reset_env()
buf = io.BytesIO()
base = os.path.join(HERE, 'mock', 'probe')
with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
    for root, _, files in os.walk(base):
        for f in files:
            p = os.path.join(root, f)
            z.write(p, os.path.relpath(p, base).replace(os.sep, '/'))
sh(['docker', 'exec', '-i', J, 'sh', '-c', 'cat > /tmp/probe.zip'], inp=buf.getvalue())
jx('cd /var/www/html && php cli/joomla.php extension:install --path=/tmp/probe.zip 2>&1 | tail -1')
sql("DELETE FROM joom_extensions WHERE element='studio' AND folder='webgbooking'")
sh(['docker', 'exec', '-i', J, 'sh', '-c', 'cat > /tmp/studio.zip'], inp=zdata)
out = jx('cd /var/www/html && php cli/joomla.php extension:install --path=/tmp/studio.zip 2>&1 | tail -3')
check('S1 Studio installs on Joomla 6', 'installed successfully' in out, out)
ext_enable('webgbooking', 'probe', True)
ext_enable('webgbooking', 'studio', True)
cfg_set(VALID)
jx('php /tmp/mock/init.php >/dev/null')
for t in ('exceptions', 'schedules', 'service_operator', 'bookings', 'staff'):
    sql('DELETE FROM joom_webgbooking_' + t)
sql('DELETE FROM joom_webgbooking_operators WHERE is_default=0')
sql('DELETE FROM joom_webgbooking_locations WHERE is_default=0')
err0 = php_errors()
OP1 = int(sql('SELECT id FROM joom_webgbooking_operators WHERE is_default=1'))
LOC1 = int(sql('SELECT id FROM joom_webgbooking_locations WHERE is_default=1'))
LOC2 = add_loc('sede-due', 'Sede Due')
LOC3 = add_loc('sede-tre', 'Sede Tre')
ANNA = add_op('anna', 'Anna Verdi', '#ff0000')
BOB = add_op('bob', 'Bob Neri', 'red;background:url(')       # a colour that is not #rrggbb
CARLO = add_op('carlo', 'Carlo Off', '#00aa00', 0)              # off, no booking: no column
D = day(5)
X = '<script>alert(1)</script>'
b = {}
b['anna1'] = add_bk(ANNA, LOC1, 'Cliente Anna Uno', D, '09:00', 60, 'confirmed', 'Visita lunga', 'nota cliente uno', 'nota interna riservata uno', 'staff', 'arrived')
b['anna2'] = add_bk(ANNA, LOC1, 'Cliente Anna Due', D, '09:30', 60, 'pending')          # overlaps anna1
b['anna3'] = add_bk(ANNA, LOC2, 'Cliente Anna Tre', D, '14:00', 30, 'completed')
b['bob1'] = add_bk(BOB, LOC1, 'Cliente Bob Uno', D, '10:00', 45, 'cancelled')
b['bob2'] = add_bk(BOB, LOC3, 'Cliente Bob Due', D, '11:00', 30, 'no-show')
b['bob3'] = add_bk(BOB, LOC1, 'Cliente Bob Tre', D, '12:00', 30, 'awaiting_payment')
b['bob4'] = add_bk(BOB, LOC1, 'Cliente Bob Quattro', D, '12:30', 30, 'expired')
b['bob5'] = add_bk(BOB, LOC1, 'Cliente Bob Cinque', D, '13:00', 30, 'needs_review', 'Visita', '', '', 'google', '', 'review')
b['evil'] = add_bk(ANNA, LOC1, X + 'Z', D, '16:00', 30, 'x"onmouseover=1', '"><img src=x onerror=alert(2)>', X + 'nota', X + 'interna', 'web')
b['none'] = add_bk(None, None, 'Cliente Senza Operatore', D, '17:00', 30)
b['badtime'] = add_bk(ANNA, LOC1, 'Cliente Orario Rotto', D, '99:99', 30)
b['other_day'] = add_bk(ANNA, LOC1, 'Cliente Altro Giorno', day(6), '10:00', 30)
b['def'] = add_bk(OP1, LOC1, 'Cliente Predefinito', D, '15:00', 30)
ALL_D = sorted(v for k, v in b.items() if k not in ('other_day', 'badtime'))
uid_anna = add_user('wgbanna')
uid_sec = add_user('wgbsec')
uid_free = add_user('wgbfree')
uid_noacl = add_user('wgbnoacl')
uid_blocked = add_user('wgbblocked', block=1)
MGR = {'core.manage': {'6': 1}, 'core.create': {'6': 1}, 'core.edit': {'6': 1}, 'core.edit.state': {'6': 1}, 'core.delete': {'6': 1},
       'webgbooking.agenda.view': {'6': 1}, 'webgbooking.booking.edit': {'6': 1}, 'webgbooking.schedule.own': {'6': 1}, 'webgbooking.structure': {'6': 0}}
set_rules(MGR)
adm = admin_login()
anna = login('wgbanna', PW)
sec = login('wgbsec', PW)
free = login('wgbfree', PW)

# ------------------------------------------------------------------ A. day
print('--- A. day')
st, hd, h = raw(adm, 'GET', V('agenda', '&mode=day&date=' + D))
check('A1 the agenda of a day opens', st == 200 and 'wgb-agenda' in h and not SECRET_ERR.search(h), st)
check('A2 one column per operator who is on (the default one, Anna, Bob), a column for the booking with no operator, none for the one who is off', heads(h) == ['Operator', 'Anna Verdi', 'Bob Neri', 'No operator'] or
      sorted(heads(h)) == sorted([sql('SELECT title FROM joom_webgbooking_operators WHERE id=%d' % OP1), 'Anna Verdi', 'Bob Neri', 'No operator']), heads(h))
check('A3 the bookings of the day are on the grid, the one of another day and the one with a time that cannot be read are not', blocks(h) == ALL_D, (blocks(h), ALL_D))
check('A4 the unreadable one is listed apart, by name, with a link to its detail', 'Cliente Orario Rotto' in h and ('id=%d' % b['badtime']) in h and 'data-booking="%d"' % b['badtime'] not in h)
check('A5 the booking of another day is not in the page', 'Cliente Altro Giorno' not in h)
for s_ in ('Confirmed', 'Waiting for confirmation', 'Cancelled', 'Completed', 'No-show', 'Waiting for payment', 'Expired', 'To review', 'Unknown state'):
    check('A6 the state is told with a word: ' + s_, s_ in h, s_)
check('A7 a state that is not in the list never reaches a class or an attribute (the word is "Unknown state")', 'onmouseover' not in h and 'wgb-st-unknown' in h, '')
check('A8 the operator colour of Anna is on her column and her bookings', h.count('--wgb-c:#ff0000') >= 1 + 4)
check('A9 the colour of Bob (not #rrggbb) is the neutral one: nothing of it in the page', 'background:url' not in h and 'red;' not in h and '--wgb-c:#6c757d' in h)
anna_blocks = re.findall(r'<li class="wgb-ag-b[^"]*"\s+style="([^"]*)"\s+data-booking="%d"' % b['anna1'], h)
anna_blocks2 = re.findall(r'<li class="wgb-ag-b[^"]*"\s+style="([^"]*)"\s+data-booking="%d"' % b['anna2'], h)
check('A10 two bookings that overlap sit side by side (two lanes, lanes 0 and 1)', anna_blocks and anna_blocks2 and '--lanes:2' in anna_blocks[0] and '--lanes:2' in anna_blocks2[0] and '--lane:0' in anna_blocks[0] and '--lane:1' in anna_blocks2[0], (anna_blocks, anna_blocks2))
check('A11 a block carries only whole numbers and a colour in its style', all(re.fullmatch(r'(--(top|h|lane|lanes):\d+(px)?;?|--wgb-c:#[0-9a-f]{6};?)+', s_.replace(' ', '')) for s_ in re.findall(r'<li class="wgb-ag-b[^"]*"\s+style="([^"]*)"', h)), re.findall(r'<li class="wgb-ag-b[^"]*"\s+style="([^"]*)"', h)[:3])
check('A12 nothing private in the grid: no e-mail, no phone, no notes', '@example.invalid' not in h and '555 0101' not in h and 'nota cliente uno' not in h and 'riservata' not in h)
check('A13 a link to the detail of each booking, with the way back', ('layout=booking&amp;id=%d' % b['anna1']) in h and 'mode=day' in h and ('date=' + D) in h)
m_css = re.search(r'href="([^"]*agenda\.css[^"]*)"', h)
check('A14 the page links the stylesheet of the media folder', bool(m_css), '')
if m_css:
    st, hd, css = raw(adm, 'GET', urllib.parse.urljoin(BASE + '/administrator/', m_css.group(1).replace('&amp;', '&')))
    check('A15 and the file is served', st == 200 and '.wgb-ag-b' in css and 'text/css' in (hd.get('Content-Type') or hd.get('content-type') or ''), (st, hd.get('Content-Type')))
else:
    check('A15 and the file is served', False)
check('A16 previous, today, next, day and week links are there', all(x in h for x in ('Previous', 'Today', 'Next', '>Day<', '>Week<')))
check('A17 two places or more: the filter by place lists them, with "All"', 'Sede Due' in h and 'Sede Tre' in h and '>All<' in h)

# ------------------------------------------------------------------ B. place
print('--- B. place')
st, hd, h = raw(adm, 'GET', V('agenda', '&date=%s&place=%d' % (D, LOC2)))
check('B1 the filter by place shows only the bookings of that place', st == 200 and blocks(h) == [b['anna3']], blocks(h))
st, hd, h = raw(adm, 'GET', V('agenda', '&date=%s&place=%d' % (D, LOC3)))
check('B2 another place', blocks(h) == [b['bob2']], blocks(h))
st, hd, h = raw(adm, 'GET', V('agenda', '&date=%s&place=999999' % D))
check('B3 a place that does not exist: 403, nothing read', st == 403 and 'Cliente' not in h, st)
for bad in ('abc', '1%20OR%201=1', '-3', '0'):
    st, hd, h = raw(adm, 'GET', V('agenda', '&date=%s&place=%s' % (D, bad)))
    check('B4 place=%s is ignored: the whole day' % bad, st == 200 and blocks(h) == ALL_D and not SECRET_ERR.search(h), (st, blocks(h)))
st, hd, h = raw(adm, 'GET', V('agenda', '&date=%s&operator=%d' % (D, BOB)))
check('B5 operator=Bob in the day: his column only, his bookings', heads(h) == ['Bob Neri'] and blocks(h) == sorted(b[k] for k in ('bob1', 'bob2', 'bob3', 'bob4', 'bob5')), (heads(h), blocks(h)))

# ------------------------------------------------------------------ C. week
print('--- C. week')
st, hd, h = raw(adm, 'GET', V('agenda', '&mode=week&date=%s&operator=%d' % (D, ANNA)))
check('C1 the week of Anna: seven columns, a day each', st == 200 and len(heads(h)) == 7, heads(h))
check('C2 her bookings of that week are there (the two of the next day too if it is the same week), none of Bob or the default operator', set(blocks(h)) >= {b['anna1'], b['anna2'], b['anna3'], b['evil']} and not (set(blocks(h)) & {b['bob1'], b['bob2'], b['def'], b['none']}), blocks(h))
check('C3 the other operators are links, Anna is the current one', 'Bob Neri' in h and 'Anna Verdi' in h and 'Carlo Off' not in h)
st, hd, h = raw(adm, 'GET', V('agenda', '&mode=week&date=%s' % D))
check('C4 a week with no operator asked: the first one who is on (the default one), not an error', st == 200 and len(heads(h)) == 7 and not SECRET_ERR.search(h), st)
st, hd, h = raw(adm, 'GET', V('agenda', '&mode=week&date=%s&operator=%d' % (D, BOB)))
check('C5 the week of Bob', set(blocks(h)) >= {b['bob1'], b['bob2'], b['bob3'], b['bob4'], b['bob5']} and not (set(blocks(h)) & {b['anna1'], b['anna3']}))
st, hd, h = raw(adm, 'GET', V('agenda', '&mode=week&date=%s&operator=999999' % D))
check('C6 a week of an operator that does not exist: 403', st == 403 and 'Cliente' not in h, st)
st, hd, h = raw(adm, 'GET', V('agenda', '&mode=week&date=%s&operator=%d&place=%d' % (D, ANNA, LOC2)))
check('C7 the week with a place: only the bookings of that place', blocks(h) == [b['anna3']], blocks(h))
dprev = re.search(r'href="([^"]*)"[^>]*rel="nofollow"><span class="icon-chevron-left', h)
check('C8 the arrows go a week back and forward', bool(dprev) and 'mode=week' in dprev.group(1))

# ------------------------------------------------------------------ D. detail
print('--- D. detail')
st, hd, h = raw(adm, 'GET', V('agenda', '&layout=booking&id=%d&mode=day&date=%s' % (b['anna1'], D)))
check('D1 the detail opens', st == 200 and 'Cliente Anna Uno' in h and not SECRET_ERR.search(h), st)
check('D2 it tells state, service, operator, place, notes, internal notes (not for the customer), presence, origin', all(x in h for x in ('Confirmed', 'Visita lunga', 'Anna Verdi', 'Default' if False else 'nota cliente uno', 'nota interna riservata uno', 'never sent to the customer', 'Arrived', 'The staff')), '')
check('D3 and the way back and the link to the list of bookings of the core', 'Back to the agenda' in h and ('view=booking&amp;id=%d' % b['anna1']) in h)
st, hd, h = raw(adm, 'GET', V('agenda', '&layout=booking&id=%d' % b['evil']))
check('D4 hostile name, service, notes and internal notes are text on the page', st == 200 and '<script>alert' not in h and '&lt;script&gt;alert(1)&lt;/script&gt;' in h and '<img src=x' not in h and 'x"onmouseover' not in h, '')
for i, bad in (('a number that is not a booking', '999999'), ('zero', '0'), ('negative', '-4'), ('text', 'abc'), ('SQL', '%d%%20OR%%201=1' % b['bob1']), ('a list', '1&id[]=2')):
    resp = raw(adm, 'GET', V('agenda', '&layout=booking&id=' + bad))
    pg = follow(adm, resp) if resp[0] in (301, 302, 303) else resp[2]
    check('D5 detail of %s: back to the agenda with "not found", nothing of any booking' % i, resp[0] in (301, 302, 303) and 'Booking not found' in pg and 'Cliente Bob' not in pg, resp[0])

# ------------------------------------------------------------------ E. escape
print('--- E. escape')
st, hd, h = raw(adm, 'GET', V('agenda', '&date=%s' % D))
check('E1 the hostile name is escaped in the grid', '<script>alert' not in h and '&lt;script&gt;alert(1)&lt;/script&gt;Z' in h, '')
check('E2 the hostile service is escaped in the grid', '<img src=x' not in h and '&quot;&gt;&lt;img src=x onerror=alert(2)&gt;' in h)
check('E3 no inline script or event attribute in the page that the agenda wrote', not re.search(r'<li class="wgb-ag-b[^>]*\son\w+=', h) and not re.search(r'<a [^>]*wgb-ag[^>]*\son\w+=', h))
for q_ in ('mode=%22%3E%3Cscript%3Ealert(1)%3C/script%3E', 'date=%22%3E%3Cscript%3Ealert(1)%3C/script%3E', 'operator=%22%3E%3Cscript%3Ealert(1)%3C/script%3E', 'place=%3Cscript%3Ealert(1)%3C/script%3E', 'layout=%22%3E%3Cscript%3Ealert(1)%3C/script%3E'):
    st, hd, h = raw(adm, 'GET', V('agenda', '&' + q_))
    check('E4 %s is not reflected' % q_.split('=')[0], '<script>alert(1)' not in h and 'alert(1)</script>' not in h and st in (200, 403), st)

# ------------------------------------------------------------------ F. roles
print('--- F. roles')
st, hd, h = raw(free, 'GET', V('agenda', '&date=' + D))
check('F1 a manager with no role sees everything, the booking with no operator too', st == 200 and blocks(h) == ALL_D, (st, blocks(h)))
role(uid_anna, 'operator', ANNA, 'view')
anna = login('wgbanna', PW)
st, hd, h = raw(anna, 'GET', V('agenda', '&date=' + D))
check('F2 a role on Anna: her column and her bookings only', st == 200 and heads(h) == ['Anna Verdi'] and blocks(h) == sorted(b[k] for k in ('anna1', 'anna2', 'anna3', 'evil')), (st, heads(h), blocks(h)))
check('F3 nothing of the others in the page: names, places', not any(n in h for n in ('Cliente Bob', 'Cliente Predefinito', 'Cliente Senza', 'Bob Neri', 'Sede Tre')), '')
st, hd, h = raw(anna, 'GET', V('agenda', '&date=%s&operator=%d' % (D, BOB)))
check('F4 operator=Bob by number: 403, nothing of his', st == 403 and 'Cliente Bob' not in h and 'Bob Neri' not in h, st)
st, hd, h = raw(anna, 'GET', V('agenda', '&date=%s&operator=%d' % (D, OP1)))
check('F5 operator=the default one: 403', st == 403 and 'Cliente Predefinito' not in h, st)
st, hd, h = raw(anna, 'GET', V('agenda', '&mode=week&date=%s&operator=%d' % (D, BOB)))
check('F6 the week of Bob by number: 403', st == 403 and 'Cliente Bob' not in h, st)
st, hd, h = raw(anna, 'GET', V('agenda', '&mode=week&date=%s' % D))
check('F7 her week with no operator asked is hers', st == 200 and 'Anna Verdi' in h and 'Cliente Bob' not in h and set(blocks(h)) >= {b['anna1']}, st)
st, hd, h = raw(anna, 'GET', V('agenda', '&date=%s&place=%d' % (D, LOC3)))
check('F8 a place where only Bob works: 403', st == 403 and 'Cliente Bob' not in h, st)
st, hd, h = raw(anna, 'GET', V('agenda', '&date=%s&place=%d' % (D, LOC2)))
check('F9 a place where she works: only her booking', st == 200 and blocks(h) == [b['anna3']], blocks(h))
for name in ('bob1', 'def', 'none'):
    resp = raw(anna, 'GET', V('agenda', '&layout=booking&id=%d' % b[name]))
    pg = follow(anna, resp) if resp[0] in (301, 302, 303) else resp[2]
    check('F10 the detail of %s by number: "not found", the same answer as a number that is not a booking' % name, resp[0] in (301, 302, 303) and 'Booking not found' in pg and 'Cliente Bob' not in pg and 'Predefinito' not in pg and 'Senza Operatore' not in pg, resp[0])
st, hd, h = raw(anna, 'GET', V('agenda', '&layout=booking&id=%d' % b['anna1']))
check('F11 her own detail opens', st == 200 and 'Cliente Anna Uno' in h, st)
# a role on a place
sql('DELETE FROM ' + STAFF)
role(uid_sec, 'location', LOC1, 'view')
sec = login('wgbsec', PW)
st, hd, h = raw(sec, 'GET', V('agenda', '&date=' + D))
want = sorted(b[k] for k in ('anna1', 'anna2', 'evil', 'bob1', 'bob3', 'bob4', 'bob5', 'def'))
check('F12 a role on a place: the bookings of that place, whoever the operator; none of the other places, none with no place', st == 200 and blocks(h) == want, (blocks(h), want))
check('F13 the operators of those bookings are the columns (Anna, Bob, the default one), the place filter offers her place only', 'Anna Verdi' in h and 'Bob Neri' in h and 'Sede Due' not in h and 'Sede Tre' not in h, heads(h))
st, hd, h = raw(sec, 'GET', V('agenda', '&date=%s&place=%d' % (D, LOC2)))
check('F14 another place by number: 403', st == 403 and 'Cliente Anna Tre' not in h, st)
st, hd, h = raw(sec, 'GET', V('agenda', '&mode=week&date=%s&operator=%d' % (D, BOB)))
check('F15 the week of Bob: only what is in her place (not his booking in Sede Tre)', st == 200 and b['bob2'] not in blocks(h) and b['bob1'] in blocks(h), blocks(h))
for name in ('bob2', 'anna3', 'none'):
    resp = raw(sec, 'GET', V('agenda', '&layout=booking&id=%d' % b[name]))
    pg = follow(sec, resp) if resp[0] in (301, 302, 303) else resp[2]
    check('F16 the detail of %s (another place or none): not found' % name, resp[0] in (301, 302, 303) and 'Booking not found' in pg, resp[0])
# two roles
role(uid_sec, 'operator', BOB, 'view')
sec = login('wgbsec', PW)
st, hd, h = raw(sec, 'GET', V('agenda', '&date=' + D))
check('F17 two roles add up: her place and all of Bob', st == 200 and set(blocks(h)) == set(want) | {b['bob2']}, blocks(h))
# the ACL
sql('DELETE FROM ' + STAFF)
role(uid_noacl, 'all', None, 'manage')
r2 = dict(MGR)
r2['webgbooking.agenda.view'] = {'6': 0}
set_rules(r2)
noacl = login('wgbnoacl', PW)
st, hd, h = raw(noacl, 'GET', V('agenda', '&date=' + D))
check('F18 a role but the ACL "see the bookings" off: 403, nothing', st == 403 and 'Cliente' not in h, st)
set_rules(MGR)
# broken rows
sql('DELETE FROM ' + STAFF)
sql('INSERT INTO %s (user_id,scope,scope_id,level) VALUES (%d,"operator",0,"manage")' % (STAFF, uid_free))
sql('INSERT INTO %s (user_id,scope,scope_id,level) VALUES (%d,"everything",NULL,"manage")' % (STAFF, uid_free))
free = login('wgbfree', PW)
st, hd, h = raw(free, 'GET', V('agenda', '&date=' + D))
check('F19 a user whose only rows are broken sees nothing: 403, never everything', st == 403 and 'Cliente' not in h, st)
sql('DELETE FROM %s WHERE user_id=%d' % (STAFF, uid_free))
free = login('wgbfree', PW)
st, hd, h = raw(free, 'GET', V('agenda', '&date=' + D))
check('F20 with the rows gone he is a user with no role again: everything', st == 200 and blocks(h) == ALL_D, st)
st, hd, h = raw(Sess(), 'GET', V('agenda', '&date=' + D))
check('F21 a guest gets the login page, no booking', 'Cliente' not in h and st in (200, 303, 401, 403), st)
bl = login('wgbblocked', PW)
st, hd, h = raw(bl, 'GET', V('agenda', '&date=' + D))
check('F22 a blocked user cannot log in: no booking', 'Cliente' not in h, st)
r4 = dict(MGR)
r4['core.manage'] = {'6': 0}
set_rules(r4)
free = login('wgbfree', PW)
st, hd, h = raw(free, 'GET', V('agenda', '&date=' + D))
check('F23 a user who may not manage the component: 403 from the core, nothing', st in (403, 303) and 'Cliente' not in h, st)
set_rules(MGR)

# ------------------------------------------------------------------ G. licence
print('--- G. licence')
cfg_set(EXPIRED)
adm = admin_login()
st, hd, h = raw(adm, 'GET', V('agenda', '&date=' + D))
check('G1 with the licence expired the agenda is there, read only, with the notice', st == 200 and blocks(h) == ALL_D and 'licence of WebG Booking Advance' in h, st)
st, hd, h = raw(adm, 'GET', V('agenda', '&layout=booking&id=%d' % b['anna1']))
check('G2 and so is the detail', st == 200 and 'Cliente Anna Uno' in h and 'licence of WebG Booking Advance' in h, st)
cfg_set(VALID)
adm = admin_login()
tk = tokens(adm.get(V('agenda', '&date=' + D)))
st0 = sql('SELECT GROUP_CONCAT(status ORDER BY id) FROM ' + BK)
n0 = sql('SELECT COUNT(*) FROM ' + BK)
res = []
for data in ({'action': 'cancel', 'id': str(b['anna1'])}, {'action': 'save', 'id': str(b['anna1']), 'status': 'cancelled'}, {}):
    d2 = dict(data)
    if tk:
        d2[tk[0]] = '1'
    res.append(raw(adm, 'POST', SUBMIT('agenda'), d2)[0])
check('G3 a write sent to the agenda, even with a valid token and licence, is refused (403) and nothing changes (S1-8 only reads)', all(s_ == 403 for s_ in res) and sql('SELECT GROUP_CONCAT(status ORDER BY id) FROM ' + BK) == st0 and sql('SELECT COUNT(*) FROM ' + BK) == n0, res)
st, hd, h = raw(adm, 'POST', SUBMIT('agenda'), {'action': 'cancel', 'id': str(b['anna1'])})
check('G4 with no token: refused too', st in (403, 303) and sql('SELECT status FROM %s WHERE id=%d' % (BK, b['anna1'])) == 'confirmed', st)

# ------------------------------------------------------------------ H. hostile parameters
print('--- H. hostile parameters')
for q_ in ('mode=month', 'mode[]=week', 'mode=week%27', 'date=2027-02-30', 'date=1999-01-01', 'date[]=2027-01-01', 'date=abc', 'date=%27%20OR%201=1', 'operator[]=1', 'operator=1%20OR%201=1', 'operator=-1', 'operator=abc',
           'place[]=1', 'place=0%27', 'id[]=1', 'layout=booking&id=%27%20OR%20%271%27=%271', 'layout[]=booking', 'layout=booking', 'mode=week&date=2100-12-31', 'mode=week&date=2000-01-01'):
    st, hd, h = raw(adm, 'GET', V('agenda', '&' + q_))
    check('H1 %s: no PHP error, nothing leaked' % q_, st in (200, 303, 403) and not SECRET_ERR.search(h), st)
st, hd, h = raw(adm, 'GET', V('agenda', '&mode=month&date=' + D))
check('H2 an unknown mode is the day', 'data-mode="day"' in h, '')
st, hd, h = raw(adm, 'GET', V('agenda', '&date=2027-02-30'))
check('H3 an impossible date is today', st == 200 and 'wgb-agenda' in h, st)
st, hd, h = raw(adm, 'GET', V('agenda', '&date=2100-12-31&mode=week'))
check('H4 the limit of the calendar does not break the arrows', st == 200 and not SECRET_ERR.search(h), st)

# ------------------------------------------------------------------ J. clean
cfg_set({})
ext_enable('webgbooking', 'probe', False)
eid = sql("SELECT extension_id FROM joom_extensions WHERE type='plugin' AND folder='webgbooking' AND element='studio'")
if eid:
    jx('cd /var/www/html && php cli/joomla.php extension:remove %s --no-interaction 2>&1 | tail -1' % eid)
set_rules({})
for t in ('exceptions', 'schedules', 'service_operator', 'bookings', 'staff'):
    sql('DELETE FROM joom_webgbooking_' + t)
sql('DELETE FROM joom_webgbooking_operators WHERE is_default=0')
sql('DELETE FROM joom_webgbooking_locations WHERE is_default=0')
sql("DELETE FROM joom_user_usergroup_map WHERE user_id IN (SELECT id FROM joom_users WHERE username LIKE 'wgb%')")
sql("DELETE FROM joom_users WHERE username LIKE 'wgb%'")
check('J1 no PHP error in the Apache log during the whole run', php_errors() == err0, (err0, php_errors()))
print('RESULT pass=%d fail=%d' % (RES['pass'], RES['fail']))
