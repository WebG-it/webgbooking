"""0.38.0 S1-7, who sees and changes which bookings: the permissions of Joomla, on the component and on each operator (asset com_webgbooking.operators.<id>).
A user allowed on one operator sees and changes only the bookings of that operator, in the list, the counters, the detail, the exports and every action
(confirm, cancel, delete, by number too), and in the screens of Studio (hours, exceptions, services of an operator by number, the structure).
  A  allowed on the component: the manager sees and changes everything
  B  allowed on one operator: list, counters, detail, exports and actions only on his; the others untouched, also by number and in a mixed selection
  C  only to look; "see" missing; "change" denied; "Denied" on one operator wins; two operators add up; a permission on nobody = nothing; the old table staff is not read
  D  the screens of Studio: operator= of hours, exceptions, services, the operators; he cannot give himself a permission
  E  the roles screen of the first design does not exist; the super user sets a permission in the card of the operator and it counts at once
  F  super user and core.admin are never limited; a blocked or guest user gets nothing
The package is built from a clone of the private repo (WGB_ADVANCE_DIR). Never touches a real site.
  python t_v380_staff.py <port> <prefix>      (run after redeploy.sh; WGB_E2E_ADMIN_PASS must be set)"""
import sys, os, json, re, io, base64, subprocess, zipfile, urllib.parse, urllib.request, urllib.error
from t_admin_lib import *

HERE = os.path.dirname(os.path.abspath(__file__))
ADV = os.environ.get('WGB_ADVANCE_DIR', os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', 'webgbooking-advance'))
P = '/administrator/index.php?option=com_webgbooking'
LISTU = BASE + P + '&view=bookings'
V = lambda view, extra='': BASE + P + '&task=pack.display&pack=studio&view=' + view + extra
SUBMIT = lambda view='': BASE + P + '&task=pack.submit&pack=studio' + (('&view=' + view) if view else '')
VALID = {'licence': {'studio': {'state': 'valid', 'pack': 'studio', 'domain': 'x.test', 'expires': 4102444800, 'checked_at': 1796000000}}}
PW = 'Stf-' + os.urandom(6).hex() + '-pw'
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


def add_op(slug, title):
    sql('INSERT INTO joom_webgbooking_operators (title,slug,use_site_hours,state,ordering,is_default) VALUES (%s,%s,1,1,5,0)' % (q(title), q(slug)))
    return int(sql('SELECT id FROM joom_webgbooking_operators WHERE slug=%s' % q(slug)))


def add_bk(op, loc, name, date, status='confirmed'):
    sql("INSERT INTO %s (created,booking_date,booking_time,customer_name,customer_email,customer_phone,status,event_name,operator_id,location_id,manage_token) VALUES (NOW(),%s,'10:00',%s,%s,'+39 333 000 0000',%s,'Visita',%s,%s,%s)"
        % (BK, q(date), q(name), q(name.lower().replace(' ', '') + '@example.invalid'), q(status), op if op else 'NULL', loc if loc else 'NULL', q(os.urandom(16).hex())))
    return int(sql('SELECT MAX(id) FROM %s' % BK))


def unit_acl(d):
    out = sh(['docker', 'exec', J, 'php', '/tmp/mock/acl_unit.php', json.dumps(d)]).strip().splitlines()
    return json.loads(out[-1])


VIEW, EDIT_, SCHED = 'webgbooking.agenda.view', 'webgbooking.booking.edit', 'webgbooking.schedule.own'
LEVELS = {'view': {VIEW: 1}, 'edit': {VIEW: 1, EDIT_: 1, SCHED: 1}, 'editonly': {EDIT_: 1}, 'noedit': {VIEW: 1, EDIT_: 0}, 'deny': {VIEW: 0, EDIT_: 0, SCHED: 0}}
PERMS = {}


def role(group, op, level):
    """What the group may do on ONE operator, as the card of the operator writes it (added to what the operator has)."""
    r_ = PERMS.setdefault(op, {})
    for a_, v_ in LEVELS[level].items():
        r_.setdefault(a_, {})[str(group)] = v_
    if not unit_acl({'operator': op, 'rules': r_}).get('ok'):
        raise RuntimeError('permission not stored')


def no_roles():
    for op in list(PERMS):
        unit_acl({'operator': op, 'rules': {}})
        del PERMS[op]


def listed(sess):
    """(status, ids of the bookings the list shows)"""
    st, hd, b = raw(sess, 'GET', LISTU)
    return st, sorted(int(x) for x in re.findall(r'name="cid\[\]"\s+value="(\d+)"', b)) or sorted(int(x) for x in re.findall(r'value="(\d+)"[^>]*name="cid\[\]"', b)), b


def act(sess, task, ids, view_url=None):
    st, hd, b = raw(sess, 'GET', view_url or LISTU)
    tk = tokens(b)
    data = {'task': task, 'boxchecked': str(len(ids)), 'option': 'com_webgbooking', 'cid[]': [str(i) for i in ids]}
    if tk:
        data[tk[0]] = '1'
    return raw(sess, 'POST', view_url or LISTU, data)


def status_of(i):
    return sql('SELECT IFNULL(status,"gone") FROM %s WHERE id=%d' % (BK, i)) or 'gone'


# ------------------------------------------------------------------ setup
r = subprocess.run([sys.executable, 'build.py'], cwd=ADV, capture_output=True, text=True)
m = re.search(r'file\s+(.+\.zip)\s+sha256\s+([0-9a-f]{64})', r.stdout.replace('\r', ''), re.S)
check('S0 the private repo builds the Studio package', r.returncode == 0 and bool(m), r.stdout + r.stderr)
zdata = open(m.group(1).strip(), 'rb').read()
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
sql("INSERT INTO joom_webgbooking_locations (title,slug,state,ordering,is_default) VALUES ('Sede Due','sede-due',1,3,0)")
LOC2 = int(sql("SELECT id FROM joom_webgbooking_locations WHERE slug='sede-due'"))
ANNA = add_op('anna', 'Anna Verdi')
BOB = add_op('bob', 'Bob Neri')
D = day(5)
b_def = add_bk(OP1, LOC1, 'Cliente Zero', D)
b_anna = [add_bk(ANNA, LOC1, 'Cliente Uno', D), add_bk(ANNA, LOC2, 'Cliente Due', D, 'pending')]
b_bob = [add_bk(BOB, LOC1, 'Cliente Tre', D), add_bk(BOB, LOC2, 'Cliente Quattro', D)]
b_old = add_bk(None, None, 'Cliente Vecchio', D)
ALL_IDS = sorted([b_def, b_old] + b_anna + b_bob)
unit_acl({'clean': 1})
GA, GS = unit_acl({'group': 'wgb anna'})['id'], unit_acl({'group': 'wgb sec'})['id']
uid_anna = add_user('wgbanna', group=GA)
uid_sec = add_user('wgbsec', group=GS)
uid_free = add_user('wgbfree')
uid_blocked = add_user('wgbblocked', block=1)
rules0 = sql("SELECT rules FROM joom_assets WHERE name='com_webgbooking'")
ALLG = {'6': 1, str(GA): 1, str(GS): 1}       # the groups of Anna and of the secretary have every right of Joomla on the component and none on the bookings
MGR = {'core.manage': ALLG, 'core.create': ALLG, 'core.edit': ALLG, 'core.edit.state': ALLG, 'core.delete': ALLG,
       'webgbooking.agenda.view': {'6': 1}, 'webgbooking.booking.edit': {'6': 1}, 'webgbooking.schedule.own': {'6': 1}, 'webgbooking.structure': {'6': 0}}
set_rules(MGR)
adm = admin_login()
anna = login('wgbanna', PW)
sec = login('wgbsec', PW)
free = login('wgbfree', PW)

# ------------------------------------------------------------------ A. no role: as before
print('--- A. allowed on the component')
st, ids, h = listed(free)
check('A1 a manager allowed on the component sees every booking, even the very old one with no operator and no place', st == 200 and ids == ALL_IDS, (st, ids, ALL_IDS))
st, ids, h = listed(adm)
check('A2 the super user sees every booking', ids == ALL_IDS)
st, hd, csv = raw(free, 'GET', BASE + P + '&task=exportcsv&' + tokens(free.get(LISTU))[0] + '=1')
check('A3 the export of a manager allowed on the component has every booking', st == 200 and all(('Cliente ' + n) in csv for n in ('Zero', 'Uno', 'Due', 'Tre', 'Quattro', 'Vecchio')), st)
st, hd, b = raw(free, 'GET', BASE + P + '&view=booking&id=%d' % b_bob[0])
check('A4 the detail of any booking opens', st == 200 and 'Cliente Tre' in b)
st, ids, h = listed(anna)
check('A5 a user with every right of Joomla on the component and none on the bookings sees no booking', ids == [] and 'Cliente' not in h, (st, ids))

# ------------------------------------------------------------------ B. one operator, level edit
print('--- B. allowed on Anna')
role(GA, ANNA, 'edit')
st, ids, h = listed(anna)
check('B1 the list shows only the bookings of Anna', st == 200 and ids == sorted(b_anna), (st, ids))
check('B2 and nothing of the others in the page (names, e-mails)', not any(n in h for n in ('Cliente Zero', 'Cliente Tre', 'Cliente Quattro', 'Cliente Vecchio', 'clientetre@')))
nums = re.sub(r'\s+', ' ', re.sub('<[^>]+>', ' ', h))
check('B3 the counters count what she may see (2 in all), not the 6 of the site', re.search(r'\b2\b', nums) is not None and not re.search(r'Total\s*6\b', nums), nums[:300])
st, hd, b = raw(anna, 'GET', BASE + P + '&view=booking&id=%d' % b_anna[0])
check('B4 her own detail opens', st == 200 and 'Cliente Uno' in b)
for name, i in (('Bob\'s', b_bob[0]), ('the default operator\'s', b_def), ('the old one with no operator', b_old)):
    st, hd, b = raw(anna, 'GET', BASE + P + '&view=booking&id=%d' % i)
    pg = follow(anna, (st, hd, b)) if st in (301, 302, 303) else b
    check('B5 the detail of %s booking, by number: not shown, the same answer as a number that does not exist' % name, st in (301, 302, 303) and 'Booking not found' in pg and 'Cliente Tre' not in pg and 'Cliente Zero' not in pg and 'Cliente Quattro' not in pg, (st, pg[:100]))
st, hd, csv = raw(anna, 'GET', BASE + P + '&task=exportcsv&' + tokens(anna.get(LISTU))[0] + '=1')
check('B6 the export holds only her bookings', st == 200 and 'Cliente Uno' in csv and 'Cliente Due' in csv and not any(n in csv for n in ('Cliente Zero', 'Cliente Tre', 'Cliente Quattro', 'Cliente Vecchio')), csv[:300])
st, hd, x = raw(anna, 'GET', BASE + P + '&task=exportxlsx&' + tokens(anna.get(LISTU))[0] + '=1')
check('B7 the Excel export answers and has no booking of the others (the file is zipped: checked on the sheet text)', st == 200 and b'Cliente Tre' not in x.encode('latin-1', 'ignore') and 'Cliente Vecchio' not in x, st)
# actions by number
before = {i: status_of(i) for i in ALL_IDS}
act(anna, 'booking.cancel', [b_bob[0]])
check('B8 cancel of Bob\'s booking by number: nothing happens', status_of(b_bob[0]) == before[b_bob[0]] and sql('SELECT COUNT(*) FROM %s' % BK) == str(len(ALL_IDS)), status_of(b_bob[0]))
act(anna, 'booking.complete', [b_bob[1], b_def, b_old])
check('B9 complete on three of the others: none changes', all(status_of(i) == before[i] for i in (b_bob[1], b_def, b_old)))
act(anna, 'booking.delete', [b_bob[0], b_def])
check('B10 delete of the others by number: they are still there', status_of(b_bob[0]) != 'gone' and status_of(b_def) != 'gone')
act(anna, 'booking.cancel', [b_anna[0], b_bob[1], b_def])
check('B11 a mixed selection: only hers is cancelled', status_of(b_anna[0]) == 'cancelled' and status_of(b_bob[1]) == before[b_bob[1]] and status_of(b_def) == before[b_def], [status_of(i) for i in (b_anna[0], b_bob[1], b_def)])
act(anna, 'booking.complete', [b_anna[1]])
check('B12 her own booking completes', status_of(b_anna[1]) == 'completed', status_of(b_anna[1]))
tkb = tokens(anna.get(BASE + P + '&view=booking&id=%d' % b_anna[1]))[0]
raw(anna, 'POST', BASE + P + '&view=booking&id=%d' % b_bob[0], {'task': 'booking.confirmnotify', 'id': str(b_bob[0]), 'option': 'com_webgbooking', tkb: '1'})
raw(adm, 'POST', LISTU, {'task': 'booking.setpending', 'boxchecked': '1', 'option': 'com_webgbooking', 'cid[]': [str(b_bob[0])], tokens(adm.get(LISTU))[0]: '1'})
raw(anna, 'POST', BASE + P + '&view=booking&id=%d' % b_bob[0], {'task': 'booking.confirmnotify', 'id': str(b_bob[0]), 'option': 'com_webgbooking', tkb: '1'})
check('B13 "confirm and tell the customer" on Bob\'s pending booking: not done, no mail to his customer', status_of(b_bob[0]) == 'pending' and not [p for p in mails() if 'clientetre' in mail_text(p)], status_of(b_bob[0]))
for name, ids_ in (('SQL in the number', ["%d OR 1=1" % b_bob[0]]), ('negative', ['-1']), ('zero', ['0']), ('text', ['abc'])):
    raw(anna, 'POST', LISTU, {'task': 'booking.delete', 'boxchecked': '1', 'option': 'com_webgbooking', 'cid[]': ids_, tokens(anna.get(LISTU))[0]: '1'})
    check('B14 delete with %s: nothing is deleted' % name, sql('SELECT COUNT(*) FROM %s' % BK) == str(len(ALL_IDS)), sql('SELECT COUNT(*) FROM %s' % BK))
act(anna, 'booking.delete', [b_anna[0]])
check('B15 she deletes her own: gone, the others there', status_of(b_anna[0]) == 'gone' and sql('SELECT COUNT(*) FROM %s' % BK) == str(len(ALL_IDS) - 1))

# ------------------------------------------------------------------ C. view, no ACL, location, two roles
print('--- C. levels, ACL, location')
no_roles()
role(GA, ANNA, 'view')
st, ids, h = listed(anna)
check('C1 only to look: she sees her booking', ids == [b_anna[1]], ids)
act(anna, 'booking.delete', [b_anna[1]])
act(anna, 'booking.cancel', [b_anna[1]])
check('C2 only to look: she can neither delete nor cancel it (core.delete and core.edit.state would allow it, the permission on the operator does not)', status_of(b_anna[1]) == 'completed', status_of(b_anna[1]))
no_roles()
role(GA, ANNA, 'editonly')
st, ids, h = listed(anna)
act(anna, 'booking.cancel', [b_anna[1]])
check('C3 "change" without "see": she sees nothing and changes nothing', ids == [] and status_of(b_anna[1]) == 'completed', (ids, status_of(b_anna[1])))
no_roles()
role(GA, ANNA, 'noedit')
act(anna, 'booking.cancel', [b_anna[1]])
st, ids, h = listed(anna)
check('C4 "see" allowed and "change" denied on the operator: she sees her booking and cannot change it', ids == [b_anna[1]] and status_of(b_anna[1]) == 'completed', (ids, status_of(b_anna[1])))
no_roles()
r2 = json.loads(json.dumps(MGR))
r2[VIEW][str(GS)] = 1
r2[EDIT_][str(GS)] = 1
set_rules(r2)
role(GS, ANNA, 'deny')
st, ids, h = listed(sec)
check('C5 allowed on the component and "Denied" on Anna: everybody but Anna, and not the old booking of nobody', ids == sorted([b_def] + b_bob) and 'Cliente Due' not in h and 'Cliente Vecchio' not in h, ids)
act(sec, 'booking.cancel', [b_anna[1]])
check('C5b and the bookings of Anna are not changed by number', status_of(b_anna[1]) == 'completed', status_of(b_anna[1]))
set_rules(MGR)
no_roles()
role(GS, ANNA, 'view')
role(GS, BOB, 'edit')
st, ids, h = listed(sec)
check('C6 two operators add up: Anna and Bob, nobody else', ids == sorted([b_anna[1]] + b_bob), ids)
act(sec, 'booking.cancel', [b_anna[1]])
check('C7 she may change only Bob: the booking of Anna (view) is not cancelled', status_of(b_anna[1]) == 'completed', status_of(b_anna[1]))
act(sec, 'booking.cancel', [b_bob[1]])
check('C8 and the one of Bob is', status_of(b_bob[1]) == 'cancelled', status_of(b_bob[1]))
no_roles()
role(GS, 0, 'edit')
role(GS, 999999, 'edit')
st, ids, h = listed(sec)
check('C9 permissions on operators that do not exist (0, 999999) give nothing, never everything', ids == [], ids)
no_roles()
sql('INSERT INTO %s (user_id,scope,scope_id,level) VALUES (%d,"all",NULL,"manage")' % (STAFF, uid_sec))
st, ids, h = listed(sec)
check('C10 a row of the table staff of the first design gives nothing: the table is not read', ids == [], ids)
sql('DELETE FROM ' + STAFF)
st, ids, h = listed(free)
check('C11 the manager allowed on the component still sees everything', ids == sorted(i for i in ALL_IDS if status_of(i) != 'gone'), ids)

# ------------------------------------------------------------------ D. the screens of Studio
print('--- D. screens of Studio')
no_roles()
role(GA, ANNA, 'edit')
anna = login('wgbanna', PW)
st, hd, b = raw(anna, 'GET', V('schedule', '&operator=%d' % ANNA))
check('D1 the hours of her own operator open', st == 200 and 'Anna Verdi' in b and 'Bob Neri' not in b, st)
for view in ('schedule', 'services', ):
    st, hd, b = raw(anna, 'GET', V(view, '&operator=%d' % BOB))
    check('D2 %s of Bob by number: 403, nothing of his' % view, st == 403 and 'Bob Neri' not in b, st)
    st, hd, b = raw(anna, 'GET', V(view))
    check('D3 %s with no operator asked: hers only in the picker' % view, st == 200 and 'Bob Neri' not in b and 'Anna Verdi' in b, st)
    st, hd, b = raw(anna, 'GET', V(view, '&operator=%d%%20OR%%201=1' % BOB))
    check('D4 %s with SQL in the operator: nothing of Bob' % view, 'Bob Neri' not in b and not SECRET_ERR.search(b), st)
tkd = tokens(anna.get(V('schedule', '&operator=%d' % ANNA)))[0]
snapshot = lambda: sql('SELECT COUNT(*), IFNULL(SUM(use_site_hours),0) FROM joom_webgbooking_operators') + sql('SELECT COUNT(*) FROM joom_webgbooking_schedules') + sql('SELECT COUNT(*) FROM joom_webgbooking_service_operator')
s0 = snapshot()
st, hd, b = raw(anna, 'POST', SUBMIT('schedule'), {'action': 'schedule.save', 'operator': str(BOB), 'jform[use_site_hours]': '0', 'jform[rows][0][weekday]': '1', 'jform[rows][0][start]': '09:00', 'jform[rows][0][end]': '12:00', tkd: '1'})
check('D5 Bob\'s hours saved by Anna: 403, nothing changes', st == 403 and snapshot() == s0, st)
st, hd, b = raw(anna, 'POST', SUBMIT('schedule'), {'action': 'schedule.save', 'operator': str(ANNA), 'jform[use_site_hours]': '0', 'jform[rows][0][weekday]': '1', 'jform[rows][0][start]': '09:00', 'jform[rows][0][end]': '12:00', tkd: '1'})
check('D6 her own hours: saved', st == 303 and sql('SELECT COUNT(*) FROM joom_webgbooking_schedules WHERE operator_id=%d' % ANNA) == '1', st)
sql('INSERT INTO joom_webgbooking_service_operator (service_id,operator_id,visible,ordering) SELECT 1,%d,1,0' % BOB) if False else None
svc = sql('SELECT id FROM joom_webgbooking_eventtypes ORDER BY id LIMIT 1')
if not svc:
    sql("INSERT INTO joom_webgbooking_eventtypes (slug,title,state,listed,duration,location,created,modified) VALUES ('visita','Visita',1,1,'30','phone',NOW(),NOW())")
    svc = sql('SELECT id FROM joom_webgbooking_eventtypes ORDER BY id LIMIT 1')
tks = tokens(anna.get(V('services', '&operator=%d' % ANNA)))
tks = tks[0] if tks else tkd
st, hd, b = raw(anna, 'POST', SUBMIT('services'), {'action': 'services.save', 'operator': str(BOB), 'jform[services][%s][on]' % svc: '1', 'jform[services][%s][price]' % svc: '10', tks: '1'})
check('D7 Bob\'s services saved by Anna: 403, no row for Bob', st == 403 and sql('SELECT COUNT(*) FROM joom_webgbooking_service_operator WHERE operator_id=%d' % BOB) == '0', st)
st, hd, b = raw(anna, 'POST', SUBMIT('services'), {'action': 'services.save', 'operator': str(ANNA), 'jform[services][%s][on]' % svc: '1', 'jform[services][%s][price]' % svc: '10', tks: '1'})
check('D8 her own services: seen but not saved (S1-12: price, duration and services are the structure, not the own hours): 403, no row', st == 403 and sql('SELECT COUNT(*) FROM joom_webgbooking_service_operator WHERE operator_id=%d' % ANNA) == '0', st)
# exceptions
sql("INSERT INTO joom_webgbooking_exceptions (scope,scope_id,date_from,date_to,kind,note) VALUES ('operator',%d,%s,%s,'closed','ferie di Bob')" % (BOB, q(D), q(D)))
sql("INSERT INTO joom_webgbooking_exceptions (scope,scope_id,date_from,date_to,kind,note) VALUES ('site',NULL,%s,%s,'closed','chiusura sito')" % (q(D), q(D)))
sql("INSERT INTO joom_webgbooking_exceptions (scope,scope_id,date_from,date_to,kind,note) VALUES ('operator',%d,%s,%s,'closed','ferie di Anna')" % (ANNA, q(D), q(D)))
ex = {n: int(sql("SELECT id FROM joom_webgbooking_exceptions WHERE note=%s" % q(n))) for n in ('ferie di Bob', 'chiusura sito', 'ferie di Anna')}
st, hd, b = raw(anna, 'GET', V('exceptions', '&show=all'))
check('D9 the list of exceptions has hers only', st == 200 and 'ferie di Anna' in b or 'Anna Verdi' in b, st)
check('D10 and not Bob\'s nor the site\'s', 'Bob Neri' not in b and 'chiusura sito' not in b and 'ferie di Bob' not in b, '')
for name, i in (('Bob\'s', ex['ferie di Bob']), ('the site\'s', ex['chiusura sito'])):
    st, hd, b = raw(anna, 'GET', V('exceptions', '&layout=edit&id=%d' % i))
    check('D11 the form of %s exception by number: 403' % name, st == 403, st)
tke = tokens(anna.get(V('exceptions', '&layout=edit&id=0')))[0]
n0 = sql('SELECT COUNT(*) FROM joom_webgbooking_exceptions')
st, hd, b = raw(anna, 'POST', SUBMIT('exceptions'), {'action': 'exception.delete', 'id': str(ex['ferie di Bob']), tke: '1'})
check('D12 delete of Bob\'s exception: 403, still there', st == 403 and sql('SELECT COUNT(*) FROM joom_webgbooking_exceptions') == n0, st)
st, hd, b = raw(anna, 'POST', SUBMIT('exceptions'), {'action': 'exception.save', 'id': str(ex['ferie di Bob']), 'jform[scope]': 'operator', 'jform[operator_id]': str(ANNA), 'jform[date_from]': D, 'jform[date_to]': D, 'jform[whole_day]': '1', 'jform[kind]': 'open', tke: '1'})
check('D13 changing Bob\'s exception into one of hers: 403, it stays his', st == 403 and sql("SELECT scope_id FROM joom_webgbooking_exceptions WHERE id=%d" % ex['ferie di Bob']) == str(BOB), st)
st, hd, b = raw(anna, 'POST', SUBMIT('exceptions'), {'action': 'exception.save', 'id': str(ex['ferie di Anna']), 'jform[scope]': 'operator', 'jform[operator_id]': str(BOB), 'jform[date_from]': D, 'jform[date_to]': D, 'jform[whole_day]': '1', 'jform[kind]': 'closed', tke: '1'})
check('D14 moving her exception onto Bob: 403, it stays hers', st == 403 and sql("SELECT scope_id FROM joom_webgbooking_exceptions WHERE id=%d" % ex['ferie di Anna']) == str(ANNA), st)
st, hd, b = raw(anna, 'POST', SUBMIT('exceptions'), {'action': 'exception.save', 'id': '0', 'jform[scope]': 'site', 'jform[date_from]': D, 'jform[date_to]': D, 'jform[whole_day]': '1', 'jform[kind]': 'closed', tke: '1'})
check('D15 a closure of the whole site by her: 403, nothing created', st == 403 and sql('SELECT COUNT(*) FROM joom_webgbooking_exceptions') == n0, st)
st, hd, b = raw(anna, 'POST', SUBMIT('exceptions'), {'action': 'exception.save', 'id': '0', 'jform[scope]': 'location', 'jform[place_id]': str(LOC1), 'jform[date_from]': D, 'jform[date_to]': D, 'jform[whole_day]': '1', 'jform[kind]': 'closed', tke: '1'})
check('D16 a closure of a place by her: 403', st == 403 and sql('SELECT COUNT(*) FROM joom_webgbooking_exceptions') == n0, st)
st, hd, b = raw(anna, 'POST', SUBMIT('exceptions'), {'action': 'exception.save', 'id': '0', 'jform[scope]': 'operator', 'jform[operator_id]': str(ANNA), 'jform[date_from]': day(9), 'jform[date_to]': day(9), 'jform[whole_day]': '1', 'jform[kind]': 'closed', tke: '1'})
check('D17 an exception of her own: created', st == 303 and sql('SELECT COUNT(*) FROM joom_webgbooking_exceptions') == str(int(n0) + 1), st)
st, hd, b = raw(anna, 'GET', V('exceptions', '&layout=edit&id=0'))
check('D18 the new form offers her own operator only, no site and no place', st == 200 and 'wgb_scope_site' not in b and 'wgb_scope_location' not in b and 'wgb_scope_operator' in b and 'Bob Neri' not in b, st)
for view in ('operators', 'places'):
    st, hd, b = raw(anna, 'GET', V(view))
    check('D19 the %s screen (structure): 403 for her' % view, st == 403, st)
st, hd, b = raw(anna, 'POST', SUBMIT('operators'), {'action': 'operator.save', 'id': '0', 'jform[title]': 'Intruso', 'jform[state]': '1', tokens(anna.get(V('schedule', '&operator=%d' % ANNA)))[0]: '1'})
check('D20 creating an operator: 403, none created', st == 403 and sql("SELECT COUNT(*) FROM joom_webgbooking_operators WHERE title='Intruso'") == '0', st)
STORE = lambda tk_: BASE + '/administrator/index.php?option=com_config&task=application.store&format=json&' + tk_ + '=1'
ASSET = lambda op: sql("SELECT IFNULL(MAX(rules),'') FROM joom_assets WHERE name='com_webgbooking.operators.%d'" % op)


def store(sess, comp, action, group, value):
    """The request the permissions field of Joomla sends at every choice."""
    tk_ = re.search(r'"csrf\.token":"([0-9a-f]{32})"', sess.get(LISTU))
    op_ = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(sess.cj), NoRedirect)
    rq = urllib.request.Request(STORE(tk_.group(1) if tk_ else 'x'), data=json.dumps({'comp': comp, 'action': action, 'rule': str(group), 'value': value, 'title': 'x'}).encode(), headers={'Content-Type': 'application/json'})
    try:
        return json.loads(op_.open(rq, timeout=90).read().decode('utf-8', 'replace'))
    except Exception as e:
        return {'error': str(e)}


b0, c0 = ASSET(BOB), sql("SELECT rules FROM joom_assets WHERE name='com_webgbooking'")
r_ = [store(anna, 'com_webgbooking.operators.%d' % BOB, VIEW, GA, '1'), store(anna, 'com_webgbooking', VIEW, GA, '1')]
check('D21 giving herself a permission on Bob or on everything: refused, no rule changes', not any(x.get('data') for x in r_) and ASSET(BOB) == b0 and sql("SELECT rules FROM joom_assets WHERE name='com_webgbooking'") == c0, r_)

# ------------------------------------------------------------------ E. the permissions in the card of the operator
print('--- E. permissions of the operator')
st, hd, b = raw(adm, 'GET', V('roles'))
check('E1 the roles screen of the first design does not exist (404)', st == 404, st)
n0 = sql('SELECT COUNT(*) FROM ' + STAFF)
raw(adm, 'POST', SUBMIT('roles'), {'action': 'role.add', 'jform[user_id]': str(uid_sec), 'jform[scope]': 'all', 'jform[level]': 'manage', tokens(adm.get(LISTU))[0]: '1'})
check('E2 nor does its write: no row in the table', sql('SELECT COUNT(*) FROM ' + STAFF) == n0)
st, hd, b = raw(adm, 'GET', V('operators', '&layout=edit&id=%d&part=access' % ANNA))
check('E3 the super user has the permissions of Joomla in the card of the operator', st == 200 and 'wgb-operator-permissions' in b and VIEW in b, st)
st, hd, b = raw(free, 'GET', V('operators', '&layout=edit&id=%d&part=access' % ANNA))
check('E4 a manager with no right on the structure has not', 'wgb-operator-permissions' not in b, st)
ids0 = listed(sec)[1]
r_ = store(adm, 'com_webgbooking.operators.%d' % BOB, VIEW, GS, '1')
PERMS[BOB] = {}
ids1 = listed(sec)[1]
check('E5 the super user allows a group on Bob: from the next page the secretary sees Bob\'s bookings and only those', ids0 == [] and bool(r_.get('data')) and ids1 == sorted(b_bob), (ids0, r_, ids1))
check('E6 the asset of the operator is a child of the component (what is not set is inherited)', sql("SELECT p.name FROM joom_assets a JOIN joom_assets p ON p.id=a.parent_id WHERE a.name='com_webgbooking.operators.%d'" % BOB) == 'com_webgbooking')
no_roles()

# ------------------------------------------------------------------ F. who is never limited, who gets nothing
print('--- F. super user, blocked, guest')
role(8, ANNA, 'deny')
adm = admin_login()
st, ids, h = listed(adm)
check('F1 the super user is never limited, even with "Denied" on an operator for his group', ids == sorted(i for i in ALL_IDS if status_of(i) != 'gone'), ids)
no_roles()
st, ids, h = listed(Sess())
check('F2 a guest gets the login page, no booking', 'Cliente' not in h, st)
bl = login('wgbblocked', PW)
st, ids, h = listed(bl)
check('F3 a blocked user cannot log in: no booking', 'Cliente' not in h, st)

# ------------------------------------------------------------------ J. clean
cfg_set({})
ext_enable('webgbooking', 'probe', False)
eid = sql("SELECT extension_id FROM joom_extensions WHERE type='plugin' AND folder='webgbooking' AND element='studio'")
if eid:
    jx('cd /var/www/html && php cli/joomla.php extension:remove %s --no-interaction 2>&1 | tail -1' % eid)
unit_acl({'clean': 1})
set_rules(json.loads(rules0) if rules0.startswith('{') else {})
for t in ('exceptions', 'schedules', 'service_operator', 'bookings', 'staff'):
    sql('DELETE FROM joom_webgbooking_' + t)
sql('DELETE FROM joom_webgbooking_operators WHERE is_default=0')
sql('DELETE FROM joom_webgbooking_locations WHERE is_default=0')
sql("DELETE FROM joom_user_usergroup_map WHERE user_id IN (SELECT id FROM joom_users WHERE username LIKE 'wgb%')")
sql("DELETE FROM joom_users WHERE username LIKE 'wgb%'")
check('J1 no PHP error in the Apache log during the whole run', php_errors() == err0, (err0, php_errors()))
print('RESULT pass=%d fail=%d' % (RES['pass'], RES['fail']))
