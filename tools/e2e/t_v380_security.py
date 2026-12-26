"""0.38.0 S1-12, hostile tests for the findings of the security review (sentinella, 22-12-2026), one group per finding, plus the ones that were missing:
  A  taking the last permission away leaves nothing (never everything), the old roles table and its screen are dead, Denied wins, two permissions add up
  B  "own hours" (webgbooking.schedule.own) can look at the services of an operator but not change price, duration, visibility or which services he takes (403
     in the POST); "structure" is a right of the component, on one operator it gives nothing
  C  the operators table cannot be read (a failing probe) = nothing; the table does not exist = only the permission of the component counts
  D  the engine's write methods need the scope: none given = forbidden, a booking out of it = forbidden, nothing written
  E  a staff move that changes the place (the operator works elsewhere at the new time): the place of the booking follows, out of the scope = forbidden
  F  esc() of the public page escapes the quotes
  G  a name with a line break in the agenda: no header in the mail, no line break in the row
  H  the texts of the emails are not saved or restored with a link (GET), only with a form (POST)
  I  the first operator with hours of his own: a stretch outside the opening hours of the site or of the place never opens a slot
  J  the agenda with hostile ids (SQL, negative, list, huge), a user who may only see and tries to change
The package is built from a clone of the private repo (WGB_ADVANCE_DIR). Never touches a real site.
  python t_v380_security.py <port> <prefix>      (run after redeploy.sh; WGB_E2E_ADMIN_PASS must be set)"""
import sys, os, json, re, io, base64, subprocess, zipfile, html, threading, datetime, urllib.parse, urllib.request, urllib.error
from t_admin_lib import *

import chrome_js
HERE = os.path.dirname(os.path.abspath(__file__))
ADV = os.environ.get('WGB_ADVANCE_DIR', os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', 'webgbooking-advance'))
P = '/administrator/index.php?option=com_webgbooking'
V = lambda view, extra='': BASE + P + '&task=pack.display&pack=studio&view=' + view + extra
SUBMIT = lambda view='agenda': BASE + P + '&task=pack.submit&pack=studio&view=' + view
VALID = {'licence': {'studio': {'state': 'valid', 'pack': 'studio', 'domain': 'x.test', 'expires': 4102444800, 'checked_at': 1796000000}}}
EXPIRED = {'licence': {'studio': {'state': 'expired', 'pack': 'studio', 'domain': 'x.test', 'expires': 1700000000, 'checked_at': 1796000000}}}
PW = 'Agw-' + os.urandom(6).hex() + '-pw'
SECRET_ERR = re.compile(r'(?i)(fatal error|stack trace|uncaught|Warning: |Notice: |Deprecated: )')
BK = 'joom_webgbooking_bookings'
STAFF = 'joom_webgbooking_staff'
TBL = 'joom_webgbooking_eventtypes'
SO = 'joom_webgbooking_service_operator'
NOTE = 'NOTA-INTERNA-RISERVATA-' + os.urandom(3).hex()


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def raw(sess, method, url, data=None):
    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(sess.cj), NoRedirect)
    body = urllib.parse.urlencode(data, doseq=True).encode() if data is not None else None
    try:
        r = op.open(urllib.request.Request(url, data=body, method=method), timeout=120)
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


def add_service(slug, title, **kw):
    f = dict(slug=slug, title=title, description='', state=1, listed=1, duration='30', buffer_before='', buffer_after='', location='meet',
             avail_start='', avail_end='', avail_days='', avail_notice='', avail_window='', price_amount='', price_currency='', price_label='',
             custom_fields='', staff_to='', redirect_url='', confirm_manual=0, allow_guest=1, show_newsletter=0, ordering=0)
    f.update(kw)
    cols = list(f)
    sql('INSERT INTO %s (%s,created,modified) VALUES (%s,NOW(),NOW())' % (TBL, ','.join(cols), ','.join(q(f[k]) for k in cols)))
    return int(sql('SELECT id FROM %s WHERE slug=%s' % (TBL, q(slug))))


def add_operator(slug, title):
    sql('INSERT INTO joom_webgbooking_operators (title,slug,use_site_hours,state,ordering,is_default) VALUES (%s,%s,1,1,5,0)' % (q(title), q(slug)))
    return int(sql('SELECT id FROM joom_webgbooking_operators WHERE slug=%s' % q(slug)))


def enable(service_id, operator_id):
    sql('REPLACE INTO %s (service_id,operator_id,visible,ordering) VALUES (%d,%d,1,0)' % (SO, service_id, operator_id))


def direct_cfg(slug):
    st, h, b = http_get('/prenota/' + slug)
    m = re.search(r'data-wgb="([^"]+)"', b)
    return json.loads(html.unescape(m.group(1)))


def slots_of(slug, d, operator=0):
    cfg = direct_cfg(slug)
    ev = cfg['ev']
    qy = AJAX + '&action=month&from=%s&to=%s&ev=%s' % (d, d, urllib.parse.quote(ev, safe='')) + (('&operator=%d' % operator) if operator else '')
    return json.loads(Sess().get(qy)).get('days', {}).get(d, [])


def weekday_date(start=20):
    for o in range(start, start + 10):
        if datetime.date.fromisoformat(day(o)).weekday() in (1, 2, 3):
            return day(o)


def bk(i):
    cols = 'status,operator_id,booking_date,booking_time,origin,internal_notes,attendance,google_event_id,service_id,customer_name,start_utc,location_id'
    out = sql('SELECT %s FROM %s WHERE id=%d' % (cols, BK, i))
    return dict(zip(cols.split(','), out.split('\t'))) if out else {}


def n_bk():
    return int(sql('SELECT COUNT(*) FROM ' + BK))


def csrf(sess):
    """The token of the session, also for who cannot open the page where the form is: a refusal must not come from a missing token."""
    m = re.search(r'"csrf\.token":"([0-9a-f]{32})"', sess.get(BASE + '/administrator/index.php'))
    return m.group(1) if m else ''


def acl(d):
    out = jx("php /tmp/wgb_acl.php '%s'" % json.dumps(d))
    for line in reversed(out.strip().splitlines()):
        try:
            return json.loads(line)
        except Exception:
            pass
    raise RuntimeError('acl_unit: ' + out[-800:])


def perm(op, view=(), edit=(), schedule=(), structure=(), deny_view=(), deny_edit=()):
    """Replaces the permissions of Joomla of one operator (group ids); nothing given = everything inherited."""
    r = {}
    for action, yes, no in (('webgbooking.agenda.view', view, deny_view), ('webgbooking.booking.edit', edit, deny_edit),
                            ('webgbooking.schedule.own', schedule, ()), ('webgbooking.structure', structure, ())):
        m = {str(g): 1 for g in yes}
        m.update({str(g): 0 for g in no})
        if m:
            r[action] = m
    if not acl({'operator': op, 'rules': r}).get('ok'):
        raise RuntimeError('the permissions of the operator %d were not saved' % op)


def create(sess, svc, op, date, time, name='Cliente Staff', email=None, phone='+39 333 000 1111', notes='', internal='', notify='1', extra=None, token=True, page=None):
    pg = page or V('agenda', '&layout=new&date=' + date)
    tk = (tokens(sess.get(pg)) or [t for t in [csrf(sess)] if t]) if token else []
    d = {'action': 'booking.create', 'service': str(svc), 'operator': str(op), 'date': date, 'time': time, 'name': name, 'email': email or ('c%s@example.invalid' % os.urandom(3).hex()),
         'phone': phone, 'notes': notes, 'internal': internal}
    if notify:
        d['notify'] = notify
    if extra:
        d.update(extra)
    if token and tk:
        d[tk[0]] = '1'
    return raw(sess, 'POST', SUBMIT(), d)


def act(sess, bid, action, extra=None, page=None, token=True):
    pg = page or V('agenda', '&layout=booking&id=%d' % bid)
    tk = (tokens(sess.get(pg)) or [t for t in [csrf(sess)] if t]) if token else []
    d = {'action': action, 'id': str(bid)}
    if extra:
        d.update(extra)
    if token and tk:
        d[tk[0]] = '1'
    return raw(sess, 'POST', SUBMIT(), d)


def msg_of(sess, resp):
    return follow(sess, resp) if resp[0] in (301, 302, 303) else resp[2]


def probe_log():
    out = jx('cat /tmp/wgb_probe.log 2>/dev/null')
    return [json.loads(l) for l in out.splitlines() if l.strip().startswith('{')]


def mail_to(addr):
    return [p for p in mails() if addr in mail_text(p)]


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
sh(['docker', 'exec', '-i', J, 'sh', '-c', 'cat > /tmp/wgb_acl.php; chmod 644 /tmp/wgb_acl.php'], inp=open(os.path.join(HERE, 'mock', 'acl_unit.php'), 'rb').read())
acl({'clean': 1})
for t in ('exceptions', 'schedules', 'service_operator', 'bookings', 'staff', 'service_resource', 'resources', 'booking_resource', 'kv', 'eventtypes'):
    sql('DELETE FROM joom_webgbooking_' + t)
sql('DELETE FROM joom_webgbooking_operators WHERE is_default=0')
sql('DELETE FROM joom_webgbooking_locations WHERE is_default=0')
jx('rm -f /tmp/wgb_probe.log; touch /tmp/wgb_probe.log; chmod 666 /tmp/wgb_probe.log')
err0 = php_errors()
OP1 = int(sql('SELECT id FROM joom_webgbooking_operators WHERE is_default=1'))
LOC1 = int(sql('SELECT id FROM joom_webgbooking_locations WHERE is_default=1'))
ANNA = add_operator('anna', 'Anna Verdi')
BOB = add_operator('bob', 'Bob Neri')
SVC = add_service('visita', 'Visita')
SVC_OFF = add_service('spenta', 'Servizio spento', state=0)
enable(SVC, ANNA)
enable(SVC, BOB)
D = weekday_date()
SL = slots_of('visita', D)
check('S2 the service offers slots on the day chosen for the tests', len(SL) >= 6, (D, SL))
T1, T2, T3, T4, T5, T6 = SL[0], SL[2], SL[4], SL[5], SL[1], SL[3]
G_ANNA = acl({'group': 'wgb anna'})['id']
G_VIEW = acl({'group': 'wgb view'})['id']
uid_anna = add_user('wgbanna', group=G_ANNA)
uid_view = add_user('wgbview', group=G_VIEW)
uid_sec = add_user('wgbsec')                      # a Manager: the permissions on the component, none on an operator
MGR = {'core.manage': {'6': 1, str(G_ANNA): 1, str(G_VIEW): 1}, 'core.create': {'6': 1}, 'core.edit': {'6': 1}, 'core.edit.state': {'6': 1}, 'core.delete': {'6': 1},
       'webgbooking.agenda.view': {'6': 1}, 'webgbooking.booking.edit': {'6': 1}, 'webgbooking.schedule.own': {'6': 1}, 'webgbooking.structure': {'6': 0}}
set_rules(MGR)
adm = admin_login()



def unit(op, arg=None):
    out = jx("php /tmp/mock/sec_unit.php %s '%s' en-GB" % (op, json.dumps(arg if arg is not None else None))).strip().splitlines()
    for l in reversed(out):
        try:
            return json.loads(l)
        except Exception:
            continue
    return {'raw': out[-3:] if out else ''}


def role_post(sess, action, fields):
    """A write of the roles screen of before, sent by hand with a good token."""
    d = {'action': action}
    d.update(fields)
    d[csrf(sess)] = '1'
    return raw(sess, 'POST', SUBMIT('roles'), d)


def old_row(uid, scope, sid, level):
    sql('INSERT INTO %s (user_id,scope,scope_id,level) VALUES (%d,"%s",%s,"%s")' % (STAFF, uid, scope, sid if sid else 'NULL', level))


def scope_of(user):
    return unit('scope', {'user': user})


def nothing(s_):
    return all(not s_[k]['all'] and s_[k]['operators'] == [] and s_[k]['locations'] == [] for k in ('view', 'edit'))


def only(s_, ops):
    return all(not s_[k]['all'] and sorted(s_[k]['operators']) == sorted(ops) and s_[k]['locations'] == [] for k in ('view', 'edit'))


def everything(s_):
    return s_['view']['all'] is True and s_['edit']['all'] is True


def export(sess):
    return raw(sess, 'GET', BASE + P + '&task=export&what=bookings&as=csv&%s=1' % csrf(sess))


# bookings to look at: one of Anna, one of Bob (made by the staff, as in the agenda tests)
create(adm, SVC, ANNA, D, T1, 'Cliente Uno', 'uno@example.invalid', notify='')
b_anna = last_id()
create(adm, SVC, BOB, D, T1, 'Cliente Bob', 'bob1@example.invalid', notify='')
b_bob = last_id()
check('S3 two bookings to look at, one of Anna and one of Bob', b_anna > 0 and b_bob > b_anna and bk(b_anna).get('operator_id') == str(ANNA) and bk(b_bob).get('operator_id') == str(BOB), (b_anna, b_bob))
before_bob = bk(b_bob)
before_anna = bk(b_anna)

# ------------------------------------------------------------------ A. the last permission
print('--- A. permissions taken away')
perm(ANNA, view=[G_ANNA], edit=[G_ANNA])
sc = scope_of('wgbanna')
check('A1 a user with a permission on Anna sees and changes only Anna', only(sc, [ANNA]), sc)
anna = login('wgbanna', PW)
st, hd, h = raw(anna, 'GET', V('agenda', '&layout=booking&id=%d' % b_anna))
check('A1b (control) her booking is shown to her', st == 200 and 'Cliente Uno' in h, st)
perm(ANNA)
sc = scope_of('wgbanna')
check('A2 the last permission is taken away: she sees and changes NOTHING (not everything)', nothing(sc), sc)
st, hd, h = raw(anna, 'GET', V('agenda', '&layout=booking&id=%d' % b_bob))
check('A3 the same session: Bob\'s booking by number is not shown to her', 'Cliente Bob' not in msg_of(anna, (st, hd, h)), st)
st, hd, h = raw(anna, 'GET', V('agenda', '&layout=booking&id=%d' % b_anna))
check('A3b not even the one that was hers', st == 403 and 'Cliente Uno' not in h, st)
nb = bk(b_anna)
resp = act(anna, b_anna, 'booking.note', {'internal': 'NO-MORE'})
check('A3c and a write is refused', resp[0] == 403 and bk(b_anna) == nb, resp[0])
st, hd, h = raw(anna, 'GET', BASE + P + '&view=bookings')
check('A4 the list of the bookings of the component shows none of them', not any(x in h for x in ('Cliente Bob', 'Cliente Uno', 'bob1@example.invalid', 'uno@example.invalid')), st)
st, hd, h = export(sec := login('wgbsec', PW))
check('A5 (control) the export of who sees everything holds the two', st == 200 and 'Cliente Bob' in h and 'Cliente Uno' in h, (st, h[:200]))
st, hd, h = export(anna)
check('A5b hers holds none', 'Cliente Bob' not in h and 'Cliente Uno' not in h, (st, h[:200]))
old_row(uid_anna, 'all', None, 'manage')
old_row(uid_anna, 'operator', BOB, 'manage')
sc = scope_of('wgbanna')
check('A6 rows "everything" in the old staff table give nothing', nothing(sc), sc)
old_row(uid_sec, 'all', None, 'none')
old_row(uid_sec, 'operator', ANNA, 'view')
sc = scope_of('wgbsec')
check('A6b nor do old rows limit who has the permissions on the component', everything(sc), sc)
adm = admin_login()
st, hd, h = raw(adm, 'GET', V('roles'))
check('A7 the roles screen is gone', st == 404 and 'role.add' not in h, st)
rows0 = sql('SELECT IFNULL(GROUP_CONCAT(CONCAT_WS(":",user_id,scope,scope_id,level) ORDER BY id),"") FROM ' + STAFF)
rid = int(sql('SELECT MIN(id) FROM %s WHERE user_id=%d' % (STAFF, uid_anna)))
codes = [role_post(adm, 'role.add', {'jform[user_id]': str(uid_anna), 'jform[scope]': 'all', 'jform[level]': 'manage'})[0],
         role_post(adm, 'role.delete', {'id': str(rid), 'confirm': '1'})[0], role_post(adm, 'role.delete', {'id': '1 OR 1=1'})[0]]
check('A8 the writes of that screen sent by hand by the super user write nothing', sql('SELECT IFNULL(GROUP_CONCAT(CONCAT_WS(":",user_id,scope,scope_id,level) ORDER BY id),"") FROM ' + STAFF) == rows0 and all(c in (303, 403, 404) for c in codes) and nothing(scope_of('wgbanna')), codes)
sql('DELETE FROM ' + STAFF)
perm(ANNA, view=[G_ANNA], edit=[G_ANNA])
sc = scope_of('wgbanna')
check('A9 the permission given again: Anna again, only her', only(sc, [ANNA]), sc)
perm(BOB, view=[G_ANNA], edit=[G_ANNA])
sc = scope_of('wgbanna')
check('A10 two permissions add up', only(sc, [ANNA, BOB]), sc)
perm(BOB)
sc = scope_of('wgbanna')
check('A10b one taken away, the other stays', only(sc, [ANNA]), sc)
perm(ANNA)
perm(999999, view=[G_ANNA], edit=[G_ANNA])
sc = scope_of('wgbanna')
check('A11 a permission on an operator that does not exist gives nothing', nothing(sc), sc)
perm(BOB, deny_view=[6], deny_edit=[6])
sc = scope_of('wgbsec')
check('A12 allowed on the component and Denied on Bob: a list without Bob, Denied wins', not sc['view']['all'] and not sc['edit']['all'] and BOB not in sc['view']['operators'] + sc['edit']['operators']
      and sorted(sc['view']['operators']) == sorted([OP1, ANNA]), sc)
perm(BOB)

# ------------------------------------------------------------------ B. "own hours" does not touch price or services
print('--- B. own hours and services')
perm(ANNA, view=[G_ANNA], edit=[G_ANNA], schedule=[G_ANNA])
SVC2 = add_service('seconda', 'Seconda visita', duration='60', price_amount='80', price_currency='EUR')
sql('DELETE FROM %s WHERE operator_id=%d' % (SO, ANNA))
sql('REPLACE INTO %s (service_id,operator_id,visible,ordering,price_amount,price_currency,duration) VALUES (%d,%d,1,0,50,"EUR",30)' % (SO, SVC, ANNA))
snap = lambda: sql('SELECT IFNULL(GROUP_CONCAT(CONCAT_WS("|",service_id,operator_id,visible,IFNULL(price_amount,"n"),IFNULL(duration,"n")) ORDER BY service_id,operator_id),"") FROM %s' % SO)
s0 = snap()
anna = login('wgbanna', PW)
page = anna.get(V('services', '&operator=%d' % ANNA))
check('B1 with "own hours" the services page opens to look at: fields disabled, no Save, the notice says why', 'wgbServicesTable' in page and 'disabled' in page and 'form="adminForm"' not in page and 'type="submit"' not in page[page.index('wgb-studio-services'):page.index('</form>', page.index('wgb-studio-services'))] and 'set by who manages the structure' in page, len(page))
d = {'action': 'services.save', 'operator': str(ANNA), 'jform[services][%d][on]' % SVC: '1', 'jform[services][%d][price]' % SVC: '0', 'jform[services][%d][currency]' % SVC: 'EUR', 'jform[services][%d][duration]' % SVC: '5',
     'jform[services][%d][on]' % SVC2: '1', 'jform[services][%d][visible]' % SVC: '0'}
d[csrf(anna)] = '1'
resp = raw(anna, 'POST', SUBMIT('services'), d)
check('B2 the POST by hand: 403, price, duration, visibility and services unchanged', resp[0] == 403 and snap() == s0, (resp[0], snap(), s0))
perm(ANNA, view=[G_ANNA], edit=[G_ANNA], schedule=[G_ANNA], structure=[G_ANNA])
resp = raw(anna, 'POST', SUBMIT('services'), d)
check('B2b "structure" set on the operator instead of the component gives nothing: 403', resp[0] == 403 and snap() == s0, (resp[0], snap()))
perm(ANNA, view=[G_ANNA], edit=[G_ANNA], schedule=[G_ANNA])
st, hd, h = raw(anna, 'GET', V('services', '&operator=%d' % BOB))
resp = raw(anna, 'POST', SUBMIT('services'), dict(d, operator=str(BOB)))
check('B2c the services of Bob by number: neither shown nor written', st == 403 and resp[0] == 403 and snap() == s0, (st, resp[0]))
adm = admin_login()
tka = tokens(adm.get(V('services', '&operator=%d' % ANNA)))
d2 = {k: v for k, v in d.items() if len(k) != 32}
d2['jform[services][%d][price]' % SVC] = '45'
d2['jform[services][%d][duration]' % SVC] = '30'
d2['jform[services][%d][visible]' % SVC] = '1'
d2[tka[0]] = '1'
resp = raw(adm, 'POST', SUBMIT('services'), d2)
check('B3a (control) who may change finds the Save buttons of the form', 'form="adminForm"' in adm.get(V('services', '&operator=%d' % ANNA)), '')
check('B3 the same POST from the super user: saved (the right is not lost for who has it)', resp[0] in (301, 302, 303) and '45' in snap() and 'EUR' in sql('SELECT IFNULL(price_currency,"") FROM %s WHERE service_id=%d AND operator_id=%d' % (SO, SVC, ANNA)), (resp[0], snap()))
sql('REPLACE INTO %s (service_id,operator_id,visible,ordering,price_amount,price_currency,duration) VALUES (%d,%d,1,0,50,"EUR",30)' % (SO, SVC, ANNA))
sql('DELETE FROM %s WHERE service_id=%d' % (SO, SVC2))
r3 = dict(MGR)
r3['webgbooking.structure'] = {'6': 1}
set_rules(r3)
sec = login('wgbsec', PW)
tks = tokens(sec.get(V('services', '&operator=%d' % ANNA)))
d3 = {k: v for k, v in d2.items() if len(k) != 32}
d3['jform[services][%d][price]' % SVC] = '41'
if tks:
    d3[tks[0]] = '1'
resp = raw(sec, 'POST', SUBMIT('services'), d3)
check('B4 the permissions on the component with the structure right: allowed', resp[0] in (301, 302, 303) and sql('SELECT price_amount FROM %s WHERE service_id=%d AND operator_id=%d' % (SO, SVC, ANNA)) in ('41', '41.00'), (resp[0], snap()))
set_rules(MGR)

# ------------------------------------------------------------------ C. an operators table that cannot be read
print('--- C. the operators table')
OPT = 'joom_webgbooking_operators'
perm(ANNA, view=[G_ANNA], edit=[G_ANNA])
sc = scope_of('wgbanna')
check('C0 baseline: the limited user is limited', only(sc, [ANNA]), sc)
sql('RENAME TABLE %s TO zz_ops_real' % OPT)
try:
    sql('CREATE TABLE zz_b LIKE zz_ops_real')
    sql('CREATE VIEW %s AS SELECT * FROM zz_b' % OPT)
    sql('DROP TABLE zz_b')
    a, m, su = scope_of('wgbanna'), scope_of('wgbsec'), scope_of('admin')
    check('C1 the probe fails for another reason than "no such table" (a view that points nowhere): nothing, not everything, also with the permissions on the component', nothing(a) and nothing(m), (a, m))
    check('C1b the super user is not locked out', everything(su), su)
    anna = login('wgbanna', PW)
    st, hd, h = raw(anna, 'GET', BASE + P + '&view=bookings')
    check('C1c and the list of the component shows her no booking', not any(x in h for x in ('Cliente Bob', 'Cliente Uno')), st)
    sql('DROP VIEW %s' % OPT)
    a, m = scope_of('wgbanna'), scope_of('wgbsec')
    check('C2 the table is really not there: a permission on an operator gives nothing, the one of the component is all there is', nothing(a) and everything(m), (a, m))
finally:
    sql('DROP VIEW IF EXISTS %s' % OPT)
    sql('RENAME TABLE zz_ops_real TO %s' % OPT)
sc = scope_of('wgbanna')
check('C3 the table is back: the limit is back', only(sc, [ANNA]), sc)
sql('RENAME TABLE %s TO zz_staff_real' % STAFF)
a, m = scope_of('wgbanna'), scope_of('wgbsec')
sql('RENAME TABLE zz_staff_real TO %s' % STAFF)
check('C4 without the old staff table nothing changes: it is not read', only(a, [ANNA]) and everything(m), (a, m))

# ------------------------------------------------------------------ D. the engine needs the scope
print('--- D. the engine and the scope')
nb = n_bk()
r = unit('noscope', {'service': SVC, 'operator': ANNA, 'date': D, 'time': T3, 'id': b_anna})
check('D1 create, move and cancel with no scope: all forbidden', r.get('create', {}).get('status') == 'forbidden' and r.get('reschedule', {}).get('status') == 'forbidden' and r.get('cancel', {}).get('status') == 'forbidden', r)
check('D2 and nothing was written: no new booking, Anna\'s booking as it was', n_bk() == nb and bk(b_anna) == before_anna, (n_bk() - nb, bk(b_anna)))
SC_BOB = {'restricted': True, 'all': False, 'operators': [BOB], 'locations': []}
SC_ALL = {'restricted': False, 'all': True, 'operators': [], 'locations': []}
r1 = unit('reschedule', {'id': b_anna, 'date': D, 'time': T3, 'scope': SC_BOB})
r2 = unit('cancel', {'id': b_anna, 'scope': SC_BOB})
r3_ = unit('reschedule', {'id': b_anna, 'date': D, 'time': T3, 'scope': {}})
check('D3 a scope that does not hold the booking (or an empty one): forbidden, the booking is untouched', r1.get('status') == 'forbidden' and r2.get('status') == 'forbidden' and r3_.get('status') == 'forbidden' and bk(b_anna) == before_anna, (r1, r2, r3_))
r4 = unit('reschedule', {'id': b_anna, 'date': D, 'time': T3, 'scope': SC_ALL})
check('D4 with the scope of everything the move works', r4.get('status') == 'ok' and bk(b_anna).get('booking_time') == T3, (r4, bk(b_anna)))
r5 = unit('cancel', {'id': b_bob, 'scope': {'restricted': True, 'all': False, 'operators': [BOB], 'locations': []}})
check('D5 a scope that holds the booking: the cancel works', r5.get('status') == 'ok' and bk(b_bob).get('status') == 'cancelled', (r5, bk(b_bob)))

perm(ANNA, view=[G_ANNA], edit=[G_ANNA])
SC_ANNA = scope_of('wgbanna')['edit']
bob0 = bk(b_bob)
r1 = unit('reschedule', {'id': b_bob, 'date': D, 'time': T4, 'scope': SC_ANNA})
r2 = unit('cancel', {'id': b_bob, 'scope': SC_ANNA})
check('D6 the scope that the permissions give to who has Anna: a booking of Bob is forbidden to the engine, untouched', only({'view': SC_ANNA, 'edit': SC_ANNA}, [ANNA]) and r1.get('status') == 'forbidden' and r2.get('status') == 'forbidden' and bk(b_bob) == bob0, (SC_ANNA, r1, r2))

# ------------------------------------------------------------------ E. the place follows the move
print('--- E. a move that changes the place')
sql("INSERT INTO joom_webgbooking_locations (title,slug,state,ordering,is_default,hours) VALUES ('Sede B','sede-b',1,1,0,NULL)")
LOCB = int(sql("SELECT id FROM joom_webgbooking_locations WHERE slug='sede-b'"))
W = int(datetime.date.fromisoformat(D).strftime('%w'))
sql('UPDATE joom_webgbooking_operators SET use_site_hours=0 WHERE id=%d' % ANNA)
sql('DELETE FROM joom_webgbooking_schedules WHERE operator_id=%d' % ANNA)
sql('INSERT INTO joom_webgbooking_schedules (operator_id,weekday,start_min,end_min,location_id) VALUES (%d,%d,540,720,%d),(%d,%d,840,1020,%d)' % (ANNA, W, LOC1, ANNA, W, LOCB))
sql("UPDATE %s SET status='cancelled' WHERE operator_id=%d" % (BK, ANNA))
create(adm, SVC, ANNA, D, '10:00', 'Cliente Sede A', 'sedea@example.invalid', notify='')
bl = last_id()
check('E0 a booking at 10:00 of Anna, in the place A', bk(bl).get('booking_time') == '10:00' and bk(bl).get('location_id') == str(LOC1), bk(bl))
SC_A = {'restricted': True, 'all': False, 'operators': [], 'locations': [LOC1]}
before_l = bk(bl)
r6 = unit('reschedule', {'id': bl, 'date': D, 'time': '15:00', 'scope': SC_A})
check('E1 a user with a role on the place A moves it to 15:00 (Anna is in the place B then): forbidden, the booking is where it was', r6.get('status') == 'forbidden' and bk(bl) == before_l, (r6, bk(bl)))
r7 = unit('reschedule', {'id': bl, 'date': D, 'time': '10:30', 'scope': SC_A})
check('E2 within the place A: moved, the place stays A', r7.get('status') == 'ok' and bk(bl).get('booking_time') == '10:30' and bk(bl).get('location_id') == str(LOC1), (r7, bk(bl)))
r8 = unit('reschedule', {'id': bl, 'date': D, 'time': '15:00', 'scope': SC_ALL})
check('E3 the user with everything: moved to 15:00 and the place of the booking is now B', r8.get('status') == 'ok' and bk(bl).get('booking_time') == '15:00' and bk(bl).get('location_id') == str(LOCB), (r8, bk(bl)))
SC_B = {'restricted': True, 'all': False, 'operators': [], 'locations': [LOCB]}
r9 = unit('reschedule', {'id': bl, 'date': D, 'time': '11:00', 'scope': SC_B})
check('E4 the user with the place B moves it back to 11:00 (place A): forbidden', r9.get('status') == 'forbidden' and bk(bl).get('booking_time') == '15:00', (r9, bk(bl)))

before_l = bk(bl)
r10 = unit('reschedule', {'id': bl, 'date': D, 'time': '11:00', 'scope': {'restricted': True, 'all': False, 'operators': [BOB], 'locations': []}})
check('E5 who has Bob does not move a booking of Anna, whatever the place', r10.get('status') == 'forbidden' and bk(bl) == before_l, (r10, bk(bl)))
r11 = unit('reschedule', {'id': bl, 'date': D, 'time': '11:00', 'scope': SC_ANNA})
check('E6 a permission follows the person, not the place: who has Anna moves it back to the place A, the place of the booking follows', r11.get('status') == 'ok' and bk(bl).get('booking_time') == '11:00' and bk(bl).get('location_id') == str(LOC1), (r11, bk(bl)))

# ------------------------------------------------------------------ F. esc()
print('--- F. esc() of the public page')
NODE = subprocess.run(['sh', '-c', 'command -v node'], capture_output=True, text=True).stdout.strip()
WGB = os.path.join(HERE, '..', '..', 'src', 'plg_system_webgbooking', 'yootheme', 'elements', 'booking', 'assets', 'wgb.js')
JSD = os.environ.get('WGB_JSDOM_DIR', '/tmp/jsd')
if NODE and os.path.isdir(os.path.join(JSD, 'node_modules', 'jsdom')):
    js = ("const {JSDOM}=require(process.argv[2]+'/node_modules/jsdom');const w=new JSDOM('<p></p>').window;global.document=w.document;"
          "const src=require('fs').readFileSync(process.argv[1],'utf8');const m=src.match(/function esc\\(s\\)\\{[^\\n]*?\\}(?=\\n)/);const esc=eval('('+m[0].replace('function esc','function')+')');"
          "const bad=['\" autofocus onfocus=alert(1) x=\"',\"' onmouseover='alert(1)\",'<img src=x onerror=alert(1)>','a&b'];"
          "console.log(JSON.stringify(bad.map(esc)));")
    r = subprocess.run([NODE, '-e', js, WGB, JSD], capture_output=True, text=True, timeout=120)
    try:
        outs = json.loads(r.stdout.strip().splitlines()[-1])
    except Exception:
        outs = None
    ok = outs is not None and all('"' not in o and "'" not in o and '<' not in o for o in outs) and outs[3] == 'a&amp;b'
    check('F1 esc() leaves no double quote, no apostrophe and no < in what it returns (a value in an attribute cannot get out)', ok, (outs, r.stderr[-300:]))
elif chrome_js.available():
    js = ("const src=require('fs').readFileSync('wgb.js','utf8');const m=src.match(/function esc\\(s\\)\\{[^\\n]*?\\}(?=\\r?\\n)/);const esc=eval('('+m[0].replace('function esc','function')+')');"
          "const bad=['\" autofocus onfocus=alert(1) x=\"',\"' onmouseover='alert(1)\",'<img src=x onerror=alert(1)>','a&b'];console.log('JSON '+JSON.stringify(bad.map(esc)));")
    out = chrome_js.run(js, {'wgb.js': open(WGB, encoding='utf-8').read()}, BASE)
    outs = json.loads(out[5:]) if out.startswith('JSON ') else None
    check('F1 esc() in Chrome leaves no double quote, no apostrophe and no < in what it returns (a value in an attribute cannot get out)',
          outs is not None and all('"' not in o and "'" not in o and '<' not in o for o in outs) and outs[3] == 'a&amp;b', outs if outs is not None else out[-300:])
else:
    print('SKIP F: neither node with jsdom nor playwright here')

# ------------------------------------------------------------------ G. line breaks in the name
print('--- G. a name with a line break')
nm0 = len(mails())
INJ = 'inj%s@example.invalid' % os.urandom(3).hex()
sql("UPDATE %s SET status='cancelled' WHERE operator_id=%d" % (BK, BOB))
create(adm, SVC, BOB, D, T2, 'Mario\r\nBcc: %s' % INJ, 'crlf@example.invalid', phone='+39 333 1\r\n222', notify='1')
bg = last_id()
nmrow = sql('SELECT CONCAT(customer_name,"~",customer_phone) FROM %s WHERE id=%d' % (BK, bg)) if bg else ''
check('G1 the booking is made and the name and the phone have no line break', bg > 0 and bk(bg).get('operator_id') == str(BOB) and '\r' not in nmrow and '\\n' not in nmrow and sql("SELECT COUNT(*) FROM %s WHERE id=%d AND (customer_name LIKE CONCAT('%%',CHAR(10),'%%') OR customer_name LIKE CONCAT('%%',CHAR(13),'%%'))" % (BK, bg)) == '0', nmrow)
heads = []
for p in mails()[nm0:]:
    rw = mail_text(p)
    heads.append(re.split(r'\r?\n\r?\n', rw, 1)[0])
check('G2 the customer mail left, and in no mail a header Bcc or the injected address among the recipients', len(heads) >= 1 and all(not re.search(r'(?im)^(bcc|cc):', h) and INJ not in h for h in heads), heads[:1])

# ------------------------------------------------------------------ H. the texts of the emails
print('--- H. email texts: GET refused')
adm = admin_login()
tkc = tokens(adm.get(BASE + P + '&view=email&key=customer_confirmed&lang=en-GB'))
key = 'customer_confirmed'
body_before = sql("SELECT COUNT(*) FROM joom_webgbooking_kv WHERE k LIKE 'email%'")
for task in ('email.save', 'email.restore', 'email.convert', 'email.sendtest'):
    st, hd, h = raw(adm, 'GET', BASE + P + '&task=%s&key=%s&lang=en-GB&%s=1&jform[subject]=HACKED-SUBJECT' % (task, key, tkc[0] if tkc else 'x'))
    check('H1 %s with a link (GET) and a good token: refused (403)' % task, st == 403, st)
check('H2 and nothing was saved', sql("SELECT COUNT(*) FROM joom_webgbooking_kv WHERE v LIKE '%HACKED-SUBJECT%'") == '0', '')
nmail = len(mails())
st, hd, h = raw(adm, 'POST', BASE + P + '&task=email.sendtest&format=raw', {'key': key, 'lang': 'en-GB', (tkc[0] if tkc else 'x'): '1'})
check('H3 the test mail with a form (POST) and the token: still works', st == 200 and '"ok"' in h.replace(' ', ''), (st, h[:160]))

# ------------------------------------------------------------------ I. the first operator with hours of his own
print('--- I. first operator, own hours outside the site')
sql('UPDATE joom_webgbooking_operators SET use_site_hours=1 WHERE id=%d' % ANNA)
sql('DELETE FROM joom_webgbooking_schedules')
svc1 = add_service('primo', 'Primo operatore')
enable(svc1, OP1)
sql('UPDATE joom_webgbooking_operators SET use_site_hours=0 WHERE id=%d' % OP1)
sql('INSERT INTO joom_webgbooking_schedules (operator_id,weekday,start_min,end_min) VALUES (%d,%d,300,480)' % (OP1, W))   # 05:00-08:00, the site opens at 09:00
# the hours of an operator with his own hours are his own: the hours of the SITE do not cut them (plan 2.2, as in 0.37.0 for the others); only the hours of a place with hours do (I2)
sql('UPDATE joom_webgbooking_operators SET use_site_hours=0 WHERE id=%d' % ANNA)
sql('INSERT INTO joom_webgbooking_schedules (operator_id,weekday,start_min,end_min) VALUES (%d,%d,300,480)' % (ANNA, W))
enable(svc1, ANNA)
sl1, sl2 = slots_of('primo', D, OP1), slots_of('primo', D, ANNA)
check('I1 a stretch before the opening of the site: the first operator and any other operator get the same slots (the same rule for all; the site hours do not cut own hours)', sl1 == sl2 and sl1[:1] == ['05:00'], (sl1[:3], sl2[:3]))
sql('DELETE FROM %s WHERE operator_id=%d' % (SO, ANNA))
sql('UPDATE joom_webgbooking_operators SET use_site_hours=1 WHERE id=%d' % ANNA)
sql('DELETE FROM joom_webgbooking_schedules WHERE operator_id=%d' % ANNA)
sql('DELETE FROM joom_webgbooking_schedules')
sql('INSERT INTO joom_webgbooking_schedules (operator_id,weekday,start_min,end_min,location_id) VALUES (%d,%d,540,720,%d)' % (OP1, W, LOCB))
sql('UPDATE joom_webgbooking_locations SET hours=%s WHERE id=%d' % (q('{"%d":[[780,840]]}' % W), LOCB))   # the place B opens 13:00-14:00 that day
check('I2 a stretch in the morning in a place that opens in the afternoon: no slot', slots_of('primo', D) == [], slots_of('primo', D)[:3])
sql('UPDATE joom_webgbooking_locations SET hours=NULL')
sql('UPDATE joom_webgbooking_operators SET use_site_hours=1 WHERE id=%d' % OP1)
sql('DELETE FROM joom_webgbooking_schedules')

# ------------------------------------------------------------------ J. hostile ids in the agenda, level view
print('--- J. the agenda with hostile numbers')
perm(ANNA, view=[G_ANNA], edit=[G_ANNA])
perm(BOB, view=[G_VIEW])
view = login('wgbview', PW)
st, hd, h = raw(view, 'GET', V('agenda', '&layout=booking&id=%d' % b_bob))
check('J0 (control) who may only see Bob opens his booking', st == 200 and 'Cliente Bob' in h, st)
bob_row = bk(b_bob)
e0 = php_errors()
for hid in ('1 OR 1=1', '-1', '0', '99999999999', '1;DROP TABLE x', '%27', 'abc'):
    st, hd, h = raw(view, 'GET', V('agenda', '&layout=booking&id=' + urllib.parse.quote(hid)))
    pg = msg_of(view, (st, hd, h))
    check('J1 the detail with the number "%s": no booking shown, no error page' % hid, 'Cliente Uno' not in pg and 'Cliente Sede A' not in pg and not SECRET_ERR.search(pg), st)
st, hd, h = raw(view, 'GET', V('agenda', '&layout=booking&id[]=%d&id[]=%d' % (b_anna, bl)))
check('J2 a list as the number: nothing shown', 'Cliente Uno' not in msg_of(view, (st, hd, h)) and 'Cliente Sede A' not in msg_of(view, (st, hd, h)), st)
nb2 = bk(bl)
for action, ex in (('booking.note', {'internal': 'VIEW-HACK', 'attendance': 'done'}), ('booking.move', {'date': D, 'time': T4}), ('booking.cancel', {'confirm': '1'})):
    act(view, bl, action, ex, page=V('agenda'))
check('J3 a user who may only see (and only Bob): note, move and cancel on a booking of another operator refused, nothing changes', bk(bl) == nb2, bk(bl))
b_view = b_bob
sql("UPDATE %s SET status='confirmed' WHERE id=%d" % (BK, b_view))
nbv = bk(b_view)
for action, ex in (('booking.note', {'internal': 'VIEW-HACK', 'attendance': 'done'}), ('booking.move', {'date': D, 'time': T4}), ('booking.cancel', {'confirm': '1'})):
    act(view, b_view, action, ex, page=V('agenda', '&layout=booking&id=%d' % b_view))
check('J4 on a booking he may see, with no right to change it: refused too, nothing changes', bk(b_view) == nbv, bk(b_view))
for hid in ('1 OR 1=1', '-1', '99999999999'):
    act(adm, 0, 'booking.note', {'id': hid, 'internal': 'X'}, page=V('agenda'))
check('J5 a note with a hostile number even from the super user: no booking touched', bk(b_bob) == nbv, bk(b_bob))
check('J6 no PHP error in the log for all these requests', php_errors() == e0, (e0, php_errors()))

# ------------------------------------------------------------------ clean
cfg_set({})
ext_enable('webgbooking', 'probe', False)
eid = sql("SELECT extension_id FROM joom_extensions WHERE type='plugin' AND folder='webgbooking' AND element='studio'")
if eid:
    jx('cd /var/www/html && php cli/joomla.php extension:remove %s --no-interaction 2>&1 | tail -1' % eid)
set_rules({})
acl({'clean': 1})
for t in ('exceptions', 'schedules', 'service_operator', 'bookings', 'staff', 'eventtypes'):
    sql('DELETE FROM joom_webgbooking_' + t)
sql('DELETE FROM joom_webgbooking_operators WHERE is_default=0')
sql('UPDATE joom_webgbooking_operators SET use_site_hours=1')
sql('DELETE FROM joom_webgbooking_locations WHERE is_default=0')
sql("DELETE FROM joom_user_usergroup_map WHERE user_id IN (SELECT id FROM joom_users WHERE username LIKE 'wgb%')")
sql("DELETE FROM joom_users WHERE username LIKE 'wgb%'")
check('Z1 no PHP error in the Apache log during the whole run', php_errors() == err0, (err0, php_errors()))
print('RESULT pass=%d fail=%d' % (RES['pass'], RES['fail']))
