"""0.38.0, what the agenda SHOWS (package Studio of the private repo, view `agenda`, served by the core's controller `pack`): month, week, 3 days, day.
  A  Day: every booking a chip in the cell of its hour (overlaps one below the other), cancelled and expired only when asked, every status with its word,
     the operator colour (a hostile colour is the neutral one), a booking with no operator, a booking whose time cannot be read, the filter of the people
  B  the filter by place and by people (an unknown one is a 403, a hostile value is ignored)
  C  Week (everybody, or the ones asked), 3 days, month
  D  the detail of a booking (internal notes, origin), a number that is not a booking, a hostile number
  E  escape: names, services, notes, internal notes, status and colour written by a hostile hand never reach the page as markup; nothing private in the grid
  F  permissions of Joomla (StaffScope): on one operator, on two, Denied on one, on an operator that does not exist, the old staff table ignored, "see the
     bookings" off, a guest, a blocked user: IDOR by operator=, op=, place=, id=, from=, search and export
  G  licence not valid: the agenda is there (read only) with the notice, and a write sent to it is refused
  H  hostile parameters: mode, date, operator, op, place, id, search as text, lists, SQL: no PHP error, no leak
The package is built from a clone of the private repo (WGB_ADVANCE_DIR). Never touches a real site.
  python t_v380_agenda_view.py <port> <prefix>      (run after redeploy.sh; WGB_E2E_ADMIN_PASS must be set)"""
import sys, os, json, re, io, base64, subprocess, zipfile, urllib.parse, urllib.request, urllib.error
from html.parser import HTMLParser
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
    """A row of the OLD roles table: the product must not read it any more."""
    sql('INSERT INTO %s (user_id,scope,scope_id,level) VALUES (%d,%s,%s,%s)' % (STAFF, uid, q(scope), sid if sid else 'NULL', q(level)))


def acl(d):
    out = jx("php /tmp/wgb_acl.php '%s'" % json.dumps(d))
    for line in reversed(out.strip().splitlines()):
        try:
            return json.loads(line)
        except Exception:
            pass
    raise RuntimeError('acl_unit: ' + out[-800:])


def perm(op, view=(), edit=(), deny_view=(), deny_edit=()):
    """Replaces the permissions of Joomla of one operator (group ids)."""
    r = {}
    for action, yes, no in (('webgbooking.agenda.view', view, deny_view), ('webgbooking.booking.edit', edit, deny_edit)):
        m = {str(g): 1 for g in yes}
        m.update({str(g): 0 for g in no})
        if m:
            r[action] = m
    if not acl({'operator': op, 'rules': r}).get('ok'):
        raise RuntimeError('the permissions of the operator %d were not saved' % op)


class Page(HTMLParser):
    """The chips of the bookings, the day columns, the days of the month and every event attribute the agenda wrote."""
    def __init__(self, h):
        super().__init__()
        self.chips, self.days, self.month, self.on, self._cur, self._cell = [], 0, [], [], None, None
        self.feed(h)

    def handle_starttag(self, tag, attrs):
        a = {k: (v or '') for k, v in attrs}
        cls = a.get('class', '').split()
        if self._cur is not None or any(c.startswith('wgb') for c in cls):
            self.on += [(tag, k) for k in a if k.startswith('on')]
        if 'wgb-day' in cls:
            self.days += 1
        if 'wgb-month-day' in cls:
            self.month.append([a.get('data-date'), 0])
            self._cell = (a.get('data-date'), None)
        if 'wgb-cell' in cls:
            self._cell = (a.get('data-date'), a.get('data-hour'))
        if tag == 'a' and 'wgb-chip' in cls:
            m = re.search(r'[?&]layout=booking&id=(\d+)', a.get('href', ''))
            self._cur = dict(a, id=int(m.group(1)) if m else 0, cls=cls, cell=self._cell, text='')
            self.chips.append(self._cur)
            if self.month:
                self.month[-1][1] += 1

    def handle_endtag(self, tag):
        if tag == 'a':
            self._cur = None

    def handle_data(self, d):
        if self._cur is not None:
            self._cur['text'] += d


def chips(h):
    return Page(h).chips


def blocks(h):
    return sorted(set(c['id'] for c in chips(h)))


def chip(h, i):
    return next((c for c in chips(h) if c['id'] == i), {})


def people_filter(h):
    """{operator id: (name, ticked)} of the filter of the people."""
    return {int(i): (n.strip(), bool(c)) for i, c, n in re.findall(r'<input type="checkbox" name="op\[\]" value="(\d+)"( checked)?> ([^<]*)</label>', h)}


# ------------------------------------------------------------------ setup
r = subprocess.run([sys.executable, 'build.py'], cwd=ADV, capture_output=True, text=True)
m = re.search(r'file\s+(.+\.zip)\s+sha256\s+([0-9a-f]{64})', r.stdout.replace('\r', ''), re.S)
check('S0 the private repo builds the Studio package', r.returncode == 0 and bool(m), r.stdout + r.stderr)
zdata = open(m.group(1).strip(), 'rb').read()
check('S0b the package carries the agenda stylesheet and its asset file', all(n in zipfile.ZipFile(io.BytesIO(zdata)).namelist() for n in ('media/css/agenda.css', 'media/js/agenda.js', 'media/joomla.asset.json', 'tmpl/agenda/grid.php', 'tmpl/agenda/booking.php', 'src/Admin/AgendaScreen.php')))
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
sh(['docker', 'exec', '-i', J, 'sh', '-c', 'cat > /tmp/wgb_acl.php; chmod 644 /tmp/wgb_acl.php'], inp=open(os.path.join(HERE, 'mock', 'acl_unit.php'), 'rb').read())
acl({'clean': 1})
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
D = day(9)   # never in the week of today: "not found" goes back to that week, whose bookings are rightly on the page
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
b['other_day'] = add_bk(ANNA, LOC1, 'Cliente Altro Giorno', day(10), '10:00', 30)
b['def'] = add_bk(OP1, LOC1, 'Cliente Predefinito', D, '15:00', 30)
ALL_D = sorted(v for k, v in b.items() if k not in ('other_day', 'badtime'))
LIVE = sorted(v for v in ALL_D if v not in (b['bob1'], b['bob4']))      # without the cancelled and the expired one


def ids(*names):
    return sorted(b[k] for k in names)


G = {n: acl({'group': 'wgb ' + n})['id'] for n in ('anna', 'sec', 'deny', 'ghost', 'none', 'editonly', 'nomanage')}
uid_anna = add_user('wgbanna', group=G['anna'])
uid_sec = add_user('wgbsec', group=G['sec'])
uid_deny = add_user('wgbdeny', group=G['deny'])
uid_ghost = add_user('wgbghost', group=G['ghost'])
uid_none = add_user('wgbnone', group=G['none'])
uid_editonly = add_user('wgbeditonly', group=G['editonly'])
uid_nomanage = add_user('wgbnomanage', group=G['nomanage'])
uid_free = add_user('wgbfree')                                           # a Manager: the permissions on the component, none on an operator
uid_blocked = add_user('wgbblocked', block=1)
IN = {str(g): 1 for n, g in G.items() if n != 'nomanage'}
MGR = {'core.manage': {'6': 1, **IN}, 'core.create': {'6': 1}, 'core.edit': {'6': 1}, 'core.edit.state': {'6': 1}, 'core.delete': {'6': 1},
       'webgbooking.agenda.view': {'6': 1, str(G['deny']): 1}, 'webgbooking.booking.edit': {'6': 1}, 'webgbooking.schedule.own': {'6': 1}, 'webgbooking.structure': {'6': 0}}
set_rules(MGR)
perm(ANNA, view=[G['anna'], G['sec'], G['nomanage']], edit=[G['anna']])
perm(BOB, view=[G['sec']], edit=[G['editonly']], deny_view=[G['deny']])
perm(999999, view=[G['ghost']], edit=[G['ghost']])
adm = admin_login()
anna = login('wgbanna', PW)
sec = login('wgbsec', PW)
free = login('wgbfree', PW)


def get(s_, extra):
    return raw(s_, 'GET', V('agenda', extra))


# ------------------------------------------------------------------ A. day
print('--- A. day')
st, hd, h = get(adm, '&mode=day&date=' + D)
pg = Page(h)
check('A1 the agenda of a day opens, one column of hours', st == 200 and 'wgb-agenda' in h and pg.days == 1 and not SECRET_ERR.search(h), (st, pg.days))
pf = people_filter(h)
check('A2 the filter of the people lists who is on (the default one, Anna, Bob), not who is off', sorted(pf) == sorted([OP1, ANNA, BOB]) and pf[ANNA][0] == 'Anna Verdi' and pf[BOB][0] == 'Bob Neri', pf)
check('A2b every chip says whose it is; the booking with no operator has none', chip(h, b['anna1']).get('data-operator') == str(ANNA) and chip(h, b['bob2']).get('data-operator') == str(BOB)
      and chip(h, b['none']).get('data-operator') == '0' and 'Anna Verdi' in chip(h, b['anna1']).get('title', '') and 'Anna Verdi' not in chip(h, b['none']).get('title', ''), chip(h, b['none']))
check('A3 the live bookings of the day are on the grid, not the cancelled and the expired one, not the one of another day nor the one with a time that cannot be read', blocks(h) == LIVE, (blocks(h), LIVE))
st, hd, hall = get(adm, '&mode=day&all=1&date=' + D)
check('A3b "show cancelled" adds them: nothing is lost', blocks(hall) == ALL_D, (blocks(hall), ALL_D))
check('A4 the unreadable one is listed apart, by name, with a link to its detail', 'Cliente Orario Rotto' in h and ('id=%d' % b['badtime']) in h and b['badtime'] not in blocks(h))
check('A5 the booking of another day is not in the page', 'Cliente Altro Giorno' not in h)
for name, word in (('anna1', 'Confirmed'), ('anna2', 'Waiting for confirmation'), ('bob1', 'Cancelled'), ('anna3', 'Completed'), ('bob2', 'No-show'), ('bob3', 'Waiting for payment'),
                   ('bob4', 'Expired'), ('bob5', 'To review'), ('evil', 'Unknown state')):
    c = chip(hall, b[name])
    check('A6 the state is told with a word on the chip: ' + word, c.get('title', '').endswith(', ' + word) and word in c.get('text', ''), (c.get('title'), c.get('text')))
check('A7 a state that is not in the list never reaches a class or an attribute (the word is "Unknown state")', 'wgb-st-unknown' in chip(h, b['evil']).get('cls', []) and 'x"onmouseover' not in h and not any('onmouseover' in c for c in chip(h, b['evil']).get('cls', [])), chip(h, b['evil']).get('cls'))
check('A8 the operator colour of Anna is on her chips and on her line of the filter', all(chip(h, b[k]).get('style') == '--wgb-c:#ff0000' for k in ('anna1', 'anna2', 'anna3', 'evil')) and h.count('--wgb-c:#ff0000') >= 5, h.count('--wgb-c:#ff0000'))
check('A9 the colour of Bob (not #rrggbb) is the neutral one: nothing of it in the page', 'background:url' not in h and 'red;' not in h and chip(h, b['bob2']).get('style') == '--wgb-c:#6c757d', chip(h, b['bob2']).get('style'))
order = [c['id'] for c in chips(h) if c['cell'] == (D, '09')]
check('A10 two bookings that overlap are both readable, in the cell of their hour, one below the other in order of time', order == [b['anna1'], b['anna2']], order)
check('A11 a chip carries only a colour in its style', bool(chips(h)) and all(re.fullmatch(r'--wgb-c:#[0-9a-f]{6}', c.get('style', '')) for c in chips(h)), [c.get('style') for c in chips(h)][:3])
check('A12 nothing private in the grid: no e-mail, no phone, no notes', '@example.invalid' not in h and '555 0101' not in h and 'nota cliente uno' not in h and 'riservata' not in h)
c = chip(h, b['anna1'])
check('A13 a link to the detail of each booking, with the way back', 'mode=day' in c.get('href', '') and ('date=' + D) in c.get('href', ''), c.get('href'))
m_css = re.search(r'href="([^"]*agenda\.css[^"]*)"', h)
check('A14 the page links the stylesheet of the media folder', bool(m_css), '')
if m_css:
    st, hd, css = raw(adm, 'GET', urllib.parse.urljoin(BASE + '/administrator/', m_css.group(1).replace('&amp;', '&')))
    check('A15 and the file is served', st == 200 and '.wgb-chip' in css and 'text/css' in (hd.get('Content-Type') or hd.get('content-type') or ''), (st, hd.get('Content-Type')))
else:
    check('A15 and the file is served', False)
check('A16 previous, today, next and the four views are there', all(x in h for x in ('Previous', 'Today', 'Next', '>Month<', '>Week<', '>3 days<', '>Day<')))
check('A17 two places or more: the filter by place lists them, with "All"', 'name="place"' in h and 'Sede Due' in h and 'Sede Tre' in h and '>All<' in h)

# ------------------------------------------------------------------ B. place and people
print('--- B. place and people')
st, hd, h = get(adm, '&mode=day&date=%s&place=%d' % (D, LOC2))
check('B1 the filter by place shows only the bookings of that place', st == 200 and blocks(h) == [b['anna3']], blocks(h))
st, hd, h = get(adm, '&mode=day&date=%s&place=%d' % (D, LOC3))
check('B2 another place', blocks(h) == [b['bob2']], blocks(h))
st, hd, h = get(adm, '&mode=day&date=%s&place=999999' % D)
check('B3 a place that does not exist: 403, nothing read', st == 403 and 'Cliente' not in h, st)
for bad in ('abc', '1%20OR%201=1', '-3', '0'):
    st, hd, h = get(adm, '&mode=day&date=%s&place=%s' % (D, bad))
    check('B4 place=%s is ignored: the whole day' % bad, st == 200 and blocks(h) == LIVE and not SECRET_ERR.search(h), (st, blocks(h)))
bobs = ids('bob1', 'bob2', 'bob3', 'bob4', 'bob5')
st, hd, h = get(adm, '&mode=day&all=1&date=%s&operator=%d' % (D, BOB))
check('B5 operator=Bob in the day: his bookings only, he is the one ticked', blocks(h) == bobs and [i for i, v in people_filter(h).items() if v[1]] == [BOB], (blocks(h), people_filter(h)))
both = sorted(bobs + ids('anna1', 'anna2', 'anna3', 'evil'))
for how, extra in (('op=Anna,Bob (a link)', '&op=%d,%d' % (ANNA, BOB)), ('op[] (the boxes of the form)', '&op%%5B%%5D=%d&op%%5B%%5D=%d' % (ANNA, BOB))):
    st, hd, h = get(adm, '&mode=day&all=1&date=%s%s' % (D, extra))
    check('B6 two people with %s: the bookings of the two' % how, st == 200 and blocks(h) == both, (st, blocks(h)))
st, hd, h = get(adm, '&mode=day&date=%s&op=%d,999999' % (D, ANNA))
check('B7 a mix with a person who does not exist: 403, nothing read', st == 403 and 'Cliente' not in h, st)

# ------------------------------------------------------------------ C. week, 3 days, month
print('--- C. week, 3 days, month')
of_anna = set(ids('anna1', 'anna2', 'anna3', 'evil'))
st, hd, h = get(adm, '&mode=week&date=%s&operator=%d' % (D, ANNA))
check('C1 the week of Anna: seven columns, a day each', st == 200 and Page(h).days == 7, Page(h).days)
check('C2 her bookings of that week are there, none of Bob or the default operator', set(blocks(h)) >= of_anna and not (set(blocks(h)) & {b['bob2'], b['bob3'], b['def'], b['none']}), blocks(h))
pf = people_filter(h)
check('C3 the others stay in the filter, Anna is the one ticked, who is off is not offered', BOB in pf and OP1 in pf and pf[ANNA][1] and not pf[BOB][1] and CARLO not in pf, pf)
st, hd, h = get(adm, '&mode=week&date=%s' % D)
check('C4 a week with nobody asked: everybody, the booking with no operator too', st == 200 and Page(h).days == 7 and set(blocks(h)) >= set(LIVE) and not SECRET_ERR.search(h), (st, blocks(h)))
st, hd, h = get(adm, '&mode=week&all=1&date=%s&operator=%d' % (D, BOB))
check('C5 the week of Bob', set(blocks(h)) >= set(bobs) and not (set(blocks(h)) & of_anna), blocks(h))
st, hd, h = get(adm, '&mode=week&date=%s&operator=999999' % D)
check('C6 a week of an operator that does not exist: 403', st == 403 and 'Cliente' not in h, st)
st, hd, h = get(adm, '&mode=week&date=%s&operator=%d&place=%d' % (D, ANNA, LOC2))
check('C7 the week with a place: only the bookings of that place', blocks(h) == [b['anna3']], blocks(h))
prev = re.search(r'data-wgb-nav href="([^"]*)" rel="nofollow" title="Previous"', h)
nxt = re.search(r'data-wgb-nav href="([^"]*)" rel="nofollow" title="Next"', h)
check('C8 the arrows go a week back and forward, keeping person and place', bool(prev and nxt) and all('mode=week' in x.group(1) and ('op=%d' % ANNA) in x.group(1) and ('place=%d' % LOC2) in x.group(1) for x in (prev, nxt))
      and ('date=' + day(2)) in prev.group(1) and ('date=' + day(16)) in nxt.group(1), (prev and prev.group(1), nxt and nxt.group(1)))
st, hd, h = get(adm, '&mode=3days&date=%s' % D)
check('C9 three days: three columns, the booking of the next day in', st == 200 and Page(h).days == 3 and set(blocks(h)) == set(LIVE) | {b['other_day']}, (Page(h).days, blocks(h)))
st, hd, h = get(adm, '&mode=month&date=%s' % D)
pg = Page(h)
n_day = dict(pg.month).get(D, 0)
check('C10 the month is made of whole weeks, a day shows at most four bookings and a link to the others', st == 200 and len(pg.month) % 7 == 0 and len(pg.month) >= 28 and n_day == 4 and 'class="wgb-more"' in h, (len(pg.month), n_day))
check('C11 nothing private in the month either', '@example.invalid' not in h and '555 0101' not in h and 'riservata' not in h)

# ------------------------------------------------------------------ D. detail
print('--- D. detail')
st, hd, h = get(adm, '&layout=booking&id=%d&mode=day&date=%s' % (b['anna1'], D))
check('D1 the detail opens', st == 200 and 'Cliente Anna Uno' in h and not SECRET_ERR.search(h), st)
check('D2 it tells state, service, operator, notes, internal notes and origin', all(x in h for x in ('Confirmed', 'Visita lunga', 'Anna Verdi', 'nota cliente uno', 'nota interna riservata uno', 'Internal notes', 'The staff')), '')
check('D3 and the way back and the link to the list of bookings of the core', 'Back to the agenda' in h and ('view=booking&amp;id=%d' % b['anna1']) in h)
st, hd, h = get(adm, '&layout=booking&id=%d' % b['evil'])
check('D4 hostile name, service, notes and internal notes are text on the page', st == 200 and '<script>alert' not in h and '&lt;script&gt;alert(1)&lt;/script&gt;' in h and '<img src=x' not in h and 'x"onmouseover' not in h, '')
for i, bad in (('a number that is not a booking', '999999'), ('zero', '0'), ('negative', '-4'), ('text', 'abc'), ('SQL', '%d%%20OR%%201=1' % b['bob1']), ('a list', '1&id[]=2')):
    resp = raw(adm, 'GET', V('agenda', '&layout=booking&id=' + bad))
    pg = follow(adm, resp) if resp[0] in (301, 302, 303) else resp[2]
    check('D5 detail of %s: back to the agenda with "not found", nothing of any booking' % i, resp[0] in (301, 302, 303) and 'Booking not found' in pg and 'Cliente Bob' not in pg, resp[0])

# ------------------------------------------------------------------ E. escape
print('--- E. escape')
st, hd, h = get(adm, '&mode=day&date=%s' % D)
check('E1 the hostile name is escaped in the grid', '<script>alert' not in h and '&lt;script&gt;alert(1)&lt;/script&gt;Z' in h, '')
check('E2 the hostile service is escaped in the grid', '<img src=x' not in h and '&quot;&gt;&lt;img src=x onerror=alert(2)&gt;' in h)
check('E3 no event attribute in the elements the agenda wrote', bool(chips(h)) and Page(h).on == [], Page(h).on)
for q_ in ('mode=%22%3E%3Cscript%3Ealert(1)%3C/script%3E', 'date=%22%3E%3Cscript%3Ealert(1)%3C/script%3E', 'operator=%22%3E%3Cscript%3Ealert(1)%3C/script%3E', 'op=%22%3E%3Cscript%3Ealert(1)%3C/script%3E',
           'place=%3Cscript%3Ealert(1)%3C/script%3E', 'all=%22%3E%3Cscript%3Ealert(1)%3C/script%3E', 'layout=%22%3E%3Cscript%3Ealert(1)%3C/script%3E'):
    st, hd, h = get(adm, '&' + q_)
    check('E4 %s is not reflected' % q_.split('=')[0], '<script>alert(1)' not in h and 'alert(1)</script>' not in h and st in (200, 403), st)
st, hd, h = raw(adm, 'POST', V('agenda', '&layout=search'), {'q': '"><script>alert(1)</script>'})
check('E5 the words searched are text on the page', st == 200 and '<script>alert(1)' not in h and '&lt;script&gt;alert(1)' in h, st)

# ------------------------------------------------------------------ F. permissions
print('--- F. permissions')


def not_found(s_, names, label):
    for name in names:
        resp = raw(s_, 'GET', V('agenda', '&layout=booking&id=%d' % b[name]))
        pg = follow(s_, resp) if resp[0] in (301, 302, 303) else resp[2]
        mail = sql('SELECT customer_email FROM %s WHERE id=%d' % (BK, b[name]))
        check('%s the detail of %s by number: "not found", the same answer as a number that is not a booking' % (label, name),
              resp[0] in (301, 302, 303) and 'Booking not found' in pg and mail not in pg and not any(x in pg for x in ('Cliente Bob', 'Cliente Predefinito', 'Cliente Senza')), resp[0])


st, hd, h = get(free, '&mode=day&all=1&date=' + D)
check('F1 the permissions on the component and none on an operator: everything, the booking with no operator too', st == 200 and blocks(h) == ALL_D, (st, blocks(h)))
hers = ids('anna1', 'anna2', 'anna3', 'evil')
st, hd, h = get(anna, '&mode=day&all=1&date=' + D)
check('F2 a permission on Anna alone: her bookings only', st == 200 and blocks(h) == hers, (st, blocks(h)))
check('F3 nothing of the others in the page: names, people, places', not any(n in h for n in ('Cliente Bob', 'Cliente Predefinito', 'Cliente Senza', 'Bob Neri', 'Sede Tre')), '')
for label, extra in (('F4 operator=Bob', '&operator=%d' % BOB), ('F5 operator=the default one', '&operator=%d' % OP1), ('F6 the week of Bob', '&mode=week&operator=%d' % BOB),
                     ('F6b op=Anna,Bob, hers mixed with his', '&op=%d,%d' % (ANNA, BOB)), ('F6c op[]=Anna&op[]=Bob', '&op%%5B%%5D=%d&op%%5B%%5D=%d' % (ANNA, BOB)), ('F6d the month of Bob', '&mode=month&op=%d' % BOB)):
    st, hd, h = get(anna, '&date=%s%s' % (D, extra))
    check('%s by number: 403, nothing of his' % label, st == 403 and 'Cliente' not in h and 'Bob Neri' not in h, st)
for mode in ('week', '3days', 'month'):
    st, hd, h = get(anna, '&mode=%s&date=%s' % (mode, D))
    check('F7 her %s with nobody asked is hers only' % mode, st == 200 and b['anna1'] in blocks(h) and not any(n in h for n in ('Cliente Bob', 'Cliente Predefinito', 'Cliente Senza')), st)
st, hd, h = get(anna, '&date=%s&place=%d' % (D, LOC3))
check('F8 a place where only Bob works: 403', st == 403 and 'Cliente Bob' not in h, st)
st, hd, h = get(anna, '&mode=day&date=%s&place=%d' % (D, LOC2))
check('F9 a place where she works: only her booking', st == 200 and blocks(h) == [b['anna3']], blocks(h))
not_found(anna, ('bob1', 'bob2', 'def', 'none'), 'F10')
st, hd, h = get(anna, '&layout=booking&id=%d' % b['anna1'])
check('F11 her own detail opens', st == 200 and 'Cliente Anna Uno' in h, st)

# the search, the form of a new booking "for the same person" and the export: the same limit
st, hd, h = raw(adm, 'POST', V('agenda', '&layout=search'), {'q': 'Cliente Bob'})
check('F12 (control) the search of who sees everything finds the customers of Bob', st == 200 and 'class="wgb-person"' in h, st)
st, hd, h = raw(anna, 'POST', V('agenda', '&layout=search'), {'q': 'Cliente Bob'})
check('F12b the same search by Anna: nobody', st == 200 and 'class="wgb-person"' not in h and '@example.invalid' not in h, st)
st, hd, h = raw(anna, 'POST', V('agenda', '&layout=search'), {'q': 'Cliente'})
check('F12c a search that matches everybody gives her only her own people', st == 200 and 'Cliente Anna' in h and not any(n in h for n in ('Cliente Bob', 'Cliente Predefinito', 'Cliente Senza', 'Bob Neri')), st)
st, hd, h = get(anna, '&layout=new&from=%d' % b['anna1'])
check('F13 (control) "new booking for the same person" from her own booking fills the name', st == 200 and 'value="Cliente Anna Uno"' in h, st)
st, hd, h = get(anna, '&layout=new&from=%d' % b['bob2'])
em = sql('SELECT customer_email FROM %s WHERE id=%d' % (BK, b['bob2']))
check('F13b from= a booking of Bob: nothing of his customer, and Bob is not offered', st == 200 and 'Cliente Bob' not in h and em not in h and 'Bob Neri' not in h, st)
tk = tokens(anna.get(V('agenda', '&date=' + D)))
st, hd, csv = raw(anna, 'GET', BASE + P + '&task=export&what=bookings&as=csv&%s=1' % (tk[0] if tk else 'x'))
check('F14 the export of Anna holds her bookings and none of the others', st == 200 and 'Cliente Anna Uno' in csv and not any(n in csv for n in ('Cliente Bob', 'Cliente Predefinito', 'Cliente Senza')), (st, csv[:200]))

# Denied on one operator
deny = login('wgbdeny', PW)
want = sorted(ids('anna1', 'anna2', 'anna3', 'evil', 'def'))
st, hd, h = get(deny, '&mode=day&all=1&date=' + D)
check('F15 allowed on the component and Denied on Bob: everybody but Bob, and not the booking with no operator', st == 200 and blocks(h) == want and 'Bob Neri' not in h and 'Cliente Bob' not in h, (blocks(h), want))
for label, extra in (('operator=Bob', '&operator=%d' % BOB), ('a place where only Bob works', '&place=%d' % LOC3), ('op=Anna,Bob', '&op=%d,%d' % (ANNA, BOB))):
    st, hd, h = get(deny, '&date=%s%s' % (D, extra))
    check('F16 Denied wins: %s is a 403' % label, st == 403 and 'Cliente' not in h, st)
not_found(deny, ('bob2', 'none'), 'F17')

# two permissions add up
st, hd, h = get(sec, '&mode=day&all=1&date=' + D)
check('F18 permissions on Anna and on Bob add up: the two, nothing else', st == 200 and blocks(h) == both and 'Cliente Predefinito' not in h and 'Cliente Senza' not in h, (blocks(h), both))
not_found(sec, ('def', 'none'), 'F19')

# nothing
ghost = login('wgbghost', PW)
st, hd, h = get(ghost, '&mode=day&date=' + D)
check('F20 a permission on an operator that does not exist gives nothing: 403, never everything', st == 403 and 'Cliente' not in h, st)
for who, label in (('wgbnone', 'no permission at all'), ('wgbeditonly', '"change" on Bob without "see"')):
    st, hd, h = get(login(who, PW), '&mode=day&date=' + D)
    check('F21 %s: 403, nothing' % label, st == 403 and 'Cliente' not in h, st)
# the old staff table is not read
role(uid_ghost, 'all', None, 'manage')
role(uid_anna, 'all', None, 'manage')
role(uid_anna, 'operator', BOB, 'manage')
role(uid_free, 'operator', ANNA, 'view')
st, hd, h = get(login('wgbghost', PW), '&mode=day&date=' + D)
check('F22 rows "everything" in the old staff table give nothing', st == 403 and 'Cliente' not in h, st)
st, hd, h = get(login('wgbanna', PW), '&mode=day&all=1&date=' + D)
check('F23 nor do they widen a limited user', st == 200 and blocks(h) == hers, blocks(h))
st, hd, h = get(login('wgbfree', PW), '&mode=day&all=1&date=' + D)
check('F24 nor do they limit who sees everything', st == 200 and blocks(h) == ALL_D, blocks(h))
sql('DELETE FROM ' + STAFF)
# "see the bookings" off on the component
r2 = dict(MGR)
r2['webgbooking.agenda.view'] = {'6': 0}
set_rules(r2)
st, hd, h = get(login('wgbfree', PW), '&mode=day&date=' + D)
check('F25 "see the bookings" off (and "change" on): 403, nothing', st == 403 and 'Cliente' not in h, st)
set_rules(MGR)
st, hd, h = raw(Sess(), 'GET', V('agenda', '&date=' + D))
check('F26 a guest gets the login page, no booking', 'Cliente' not in h and st in (200, 303, 401, 403), st)
bl = login('wgbblocked', PW)
st, hd, h = get(bl, '&date=' + D)
check('F27 a blocked user cannot log in: no booking', 'Cliente' not in h, st)
st, hd, h = get(login('wgbnomanage', PW), '&date=' + D)
check('F28 a permission on an operator without the right to manage the component: 403 from the core, nothing', st in (403, 303) and 'Cliente' not in h, st)

# ------------------------------------------------------------------ G. licence
print('--- G. licence')
cfg_set(EXPIRED)
adm = admin_login()
st, hd, h = get(adm, '&mode=day&date=' + D)
check('G1 with the licence expired the agenda is there, read only, with the notice', st == 200 and blocks(h) == LIVE and 'licence of WebG Booking Advance' in h and 'data-movable' not in h, st)
st, hd, h = get(adm, '&layout=booking&id=%d' % b['anna1'])
check('G2 and so is the detail', st == 200 and 'Cliente Anna Uno' in h and 'licence of WebG Booking Advance' in h, st)
STATE = 'SELECT GROUP_CONCAT(CONCAT_WS("|",status,internal_notes,booking_time) ORDER BY id) FROM ' + BK
st0 = sql(STATE)
n0 = sql('SELECT COUNT(*) FROM ' + BK)


def csrf(s_):
    m = re.search(r'"csrf\.token":"([0-9a-f]{32})"', s_.get(BASE + '/administrator/index.php'))
    return m.group(1) if m else ''


def posts(s_, token):
    out = []
    for data in ({'action': 'cancel'}, {'action': 'save', 'status': 'cancelled'}, {}, {'action': 'booking.cancel', 'confirm': '1'}, {'action': 'booking.note', 'internal': 'HACK'}):
        d2 = dict(data, id=str(b['anna1']))
        if token:
            d2[token] = '1'
        out.append(raw(s_, 'POST', SUBMIT('agenda'), d2)[0])
    return out


def unchanged():
    return sql(STATE) == st0 and sql('SELECT COUNT(*) FROM ' + BK) == n0


tk = csrf(adm)
res = posts(adm, tk)
check('G3 with the licence expired every write sent by hand, with a valid token, is a 403 and nothing changes', bool(tk) and res == [403] * 5 and unchanged(), res)
cfg_set(VALID)
adm = admin_login()
tk = csrf(adm)
res = []
for data in ({'action': 'cancel'}, {'action': 'save', 'status': 'cancelled'}, {}):
    res.append(raw(adm, 'POST', SUBMIT('agenda'), dict(data, id=str(b['anna1']), **{tk: '1'}))[0])
check('G3b with a valid licence an action that does not exist does nothing', bool(tk) and all(s_ in (303, 403) for s_ in res) and unchanged(), res)
res = posts(adm, '')
check('G4 with no token: refused, nothing changes', all(s_ in (403, 303) for s_ in res) and unchanged(), res)

# ------------------------------------------------------------------ H. hostile parameters
print('--- H. hostile parameters')
for q_ in ('mode=year', 'mode[]=week', 'mode=week%27', 'date=2027-02-30', 'date=1999-01-01', 'date[]=2027-01-01', 'date=abc', 'date=%27%20OR%201=1', 'operator[]=1', 'operator=1%20OR%201=1', 'operator=-1', 'operator=abc',
           'op=%27', 'op=1%20OR%201=1', 'op=-1,abc,', 'op[]=abc', 'op[][]=1', 'op=99999999999999999999', 'place[]=1', 'place=0%27', 'all[]=1', 'id[]=1', 'layout=booking&id=%27%20OR%20%271%27=%271', 'layout[]=booking', 'layout=booking',
           'layout=search', 'layout=new&from=%27', 'layout=new&from[]=1', 'layout=new&time=%27', 'mode=week&date=2100-12-31', 'mode=month&date=2100-12-31', 'mode=week&date=2000-01-01'):
    st, hd, h = get(adm, '&' + q_)
    check('H1 %s: no PHP error, nothing leaked' % q_, st in (200, 303, 403) and not SECRET_ERR.search(h), st)
for label, data in (('a list', {'q[]': 'Cliente'}), ('SQL', {'q': "' OR 1=1 -- "}), ('percent', {'q': '%%'}), ('very long', {'q': 'a' * 5000})):
    st, hd, h = raw(adm, 'POST', V('agenda', '&layout=search'), data)
    check('H1b search with %s: no PHP error, nobody found' % label, st == 200 and not SECRET_ERR.search(h) and 'class="wgb-person"' not in h, st)
st, hd, h = get(adm, '&mode=year&date=' + D)
check('H2 an unknown mode is the week', 'data-mode="week"' in h, '')
st, hd, h = get(adm, '&date=2027-02-30')
check('H3 an impossible date is today', st == 200 and 'wgb-agenda' in h and 'wgb-today' in h, st)
st, hd, h = get(adm, '&date=2100-12-31&mode=week')
check('H4 the limit of the calendar does not break the arrows', st == 200 and not SECRET_ERR.search(h), st)

# ------------------------------------------------------------------ J. clean
cfg_set({})
ext_enable('webgbooking', 'probe', False)
eid = sql("SELECT extension_id FROM joom_extensions WHERE type='plugin' AND folder='webgbooking' AND element='studio'")
if eid:
    jx('cd /var/www/html && php cli/joomla.php extension:remove %s --no-interaction 2>&1 | tail -1' % eid)
set_rules({})
acl({'clean': 1})
for t in ('exceptions', 'schedules', 'service_operator', 'bookings', 'staff'):
    sql('DELETE FROM joom_webgbooking_' + t)
sql('DELETE FROM joom_webgbooking_operators WHERE is_default=0')
sql('DELETE FROM joom_webgbooking_locations WHERE is_default=0')
sql("DELETE FROM joom_user_usergroup_map WHERE user_id IN (SELECT id FROM joom_users WHERE username LIKE 'wgb%')")
sql("DELETE FROM joom_users WHERE username LIKE 'wgb%'")
check('J1 no PHP error in the Apache log during the whole run', php_errors() == err0, (err0, php_errors()))
print('RESULT pass=%d fail=%d' % (RES['pass'], RES['fail']))
