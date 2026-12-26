"""0.38.0 S1-9, the agenda writes (package Studio of the private repo, view `agenda`; the engine is the core's: adminCreateBooking, adminRescheduleBooking,
adminCancelBooking): book for a customer, move, cancel (origin staff), internal note and presence.
  A  new booking: the same rules and locks as the page (a taken slot, a time the page does not offer, an operator who does not take the service, a race),
     Google event (mock), confirmation only if asked, internal notes never in a mail, hostile fields, token
  B  move: slot check and locks, Google event moved, mail only if asked, not a cancelled booking, hostile date
  C  cancel: needs the box, Google event removed, the customer told, origin staff for the packages, not twice
  D  internal note (saved, escaped) and what happened (came, did not, confirm a request): only when its time has come, only the offered words
  E  permissions of Joomla: an operator's own bookings yes, the others "not found" and untouched, no booking given to who is not his, a create outside refused
     (also with "anyone"), "see" without "change" only looks, two permissions add up, Denied wins, the rights on the component alone write nothing, the old
     staff table is not read
  F  licence not valid: nothing is written and no form is shown
The package is built from a clone of the private repo (WGB_ADVANCE_DIR). Never touches a real site.
  python t_v380_agenda_write.py <port> <prefix>      (run after redeploy.sh; WGB_E2E_ADMIN_PASS must be set)"""
import sys, os, json, re, io, base64, subprocess, zipfile, html, threading, datetime, urllib.parse, urllib.request, urllib.error
from t_admin_lib import *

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


def sent_to(addr):
    """The mails ADDRESSED to the person (the staff trace of a confirmation quotes his address, it is not sent to him)."""
    return [p for p in mails() if re.search(r'(?im)^To:.*' + re.escape(addr), mail_text(p))]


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
MGR = {'core.manage': {'6': 1}, 'core.create': {'6': 1}, 'core.edit': {'6': 1}, 'core.edit.state': {'6': 1}, 'core.delete': {'6': 1},
       'webgbooking.agenda.view': {'6': 1}, 'webgbooking.booking.edit': {'6': 1}, 'webgbooking.schedule.own': {'6': 1}, 'webgbooking.structure': {'6': 0}}
set_rules(MGR)
adm = admin_login()

# ------------------------------------------------------------------ A. new booking
print('--- A. new booking')
st, hd, h = raw(adm, 'GET', V('agenda', '&layout=new&date=' + D))
check('A1 the form of a new booking opens, with the services on, the operators, a token', st == 200 and 'name="service"' in h and 'Visita' in h and 'Servizio spento' not in h and 'Anna Verdi' in h and tokens(h) and 'booking.create' in h, st)
st, hd, h = raw(adm, 'GET', V('agenda', '&date=' + D))
check('A2 the agenda has the "New booking" button', 'New booking' in h, '')
n0 = n_bk()
mail0 = len(mails())
resp = create(adm, SVC, ANNA, D, T1, 'Cliente Uno', 'uno@example.invalid', notes='nota del cliente', internal=NOTE)
pg = msg_of(adm, resp)
b1 = last_id()
check('A3 the booking is made: redirect to its detail with the message', resp[0] in (301, 302, 303) and 'The booking has been made' in pg and n_bk() == n0 + 1, (resp[0], pg[:200]))
r1 = bk(b1)
check('A4 confirmed, Anna, origin staff, the service, the internal note, the absolute time', r1.get('status') == 'confirmed' and r1.get('operator_id') == str(ANNA) and r1.get('origin') == 'staff' and r1.get('service_id') == str(SVC)
      and r1.get('internal_notes') == NOTE and r1.get('start_utc') not in ('', 'NULL'), r1)
check('A5 the Google event exists (mock) and is written on the booking', r1.get('google_event_id') not in ('', 'NULL') and len(gm_events()) >= 1, (r1.get('google_event_id'), list(gm_events())[:2]))
mu = mail_to('uno@example.invalid')
check('A6 the customer got the confirmation (one mail) because the box was ticked', len(mu) == 1, len(mu))
check('A7 and the staff did not mail itself: no other mail', len(mails()) == mail0 + 1, len(mails()) - mail0)
check('A8 the internal note is in no mail', not any(NOTE in mail_text(p) for p in mails()), '')
check('A9 the packages were told: AfterBook with origin staff', any(e.get('e', '').endswith('after_book') or 'AfterBook' in e.get('e', '') or 'afterBook' in e.get('e', '') for e in probe_log()) and any(e.get('origin') == 'staff' for e in probe_log()), probe_log()[-3:])
check('A10 the slot is gone from the page of the customer for Anna', T1 not in slots_of('visita', D, ANNA), '')
n1 = n_bk()
resp = create(adm, SVC, ANNA, D, T1, 'Cliente Doppio')
check('A11 the same slot for Anna again: refused, nothing written', resp[0] in (301, 302, 303) and n_bk() == n1 and ('taken' in msg_of(adm, resp).lower() or 'no longer' in msg_of(adm, resp).lower() or 'slot' in msg_of(adm, resp).lower()), (resp[0], n_bk()))
resp = create(adm, SVC, BOB, D, T1, 'Cliente Bob', 'bob1@example.invalid', notify='')
bb1 = last_id()
check('A12 Bob at the same time is free: booked, and no mail because the box was not ticked', n_bk() == n1 + 1 and bk(bb1).get('operator_id') == str(BOB) and not mail_to('bob1@example.invalid'), (n_bk(), bk(bb1)))
n2 = n_bk()
resp = create(adm, SVC, 0, D, T1, 'Cliente Chiunque')
check('A13 "anyone" at a time when both are busy: refused', n_bk() == n2, n_bk())
resp = create(adm, SVC, 0, D, T2, 'Cliente Chiunque Due', 'any2@example.invalid')
check('A14 "anyone" when somebody is free: one operator takes it', n_bk() == n2 + 1 and bk(last_id()).get('operator_id') in (str(ANNA), str(BOB)), bk(last_id()))
for label, kw in (('a time the page does not offer (03:00)', dict(time='03:00')), ('25:00', dict(time='25:00')), ('a malformed time', dict(time='9am')),
                  ('an impossible date', dict(date='2027-02-30')), ('a past date', dict(date=day(-3)))):
    n3 = n_bk()
    a = dict(svc=SVC, op=ANNA, date=D, time=T3)
    a.update(kw)
    create(adm, a['svc'], a['op'], a['date'], a['time'], 'Cliente Rifiutato')
    check('A15 %s: refused, nothing written' % label, n_bk() == n3, n_bk())
n3 = n_bk()
create(adm, SVC, OP1, D, T3, 'Cliente Predefinito')
check('A16 an operator who does not take the service: refused', n_bk() == n3, n_bk())
create(adm, SVC, 99999, D, T3, 'Cliente Inesistente')
check('A17 an operator who does not exist: refused', n_bk() == n3, n_bk())
create(adm, SVC_OFF, ANNA, D, T3, 'Cliente Spento')
check('A18 a service that is off: refused', n_bk() == n3, n_bk())
create(adm, 99999, ANNA, D, T3, 'Cliente Servizio Inesistente')
check('A19 a service that does not exist: refused', n_bk() == n3, n_bk())
for label, kw in (('no name', dict(name='')), ('a bad email', dict(email='non-una-mail')), ('an email with a header injection', dict(email='a@example.invalid\r\nBcc: x@example.invalid'))):
    n4 = n_bk()
    create(adm, SVC, ANNA, D, T3, **{**dict(name='Cliente X'), **kw})
    check('A20 %s: refused' % label, n_bk() == n4, n_bk())
for label, extra in (('a list as the service', {'service': ['1', '2']}), ('SQL in the service', {'service': '%d OR 1=1' % SVC}), ('a list as the operator', {'operator': ['1']}), ('text as the operator', {'operator': 'abc'})):
    n4 = n_bk()
    create(adm, SVC, ANNA, D, T3, 'Cliente Ostile', extra=extra)
    check('A21 %s: refused' % label, n_bk() == n4 and not SECRET_ERR.search(msg_of(adm, raw(adm, 'GET', V('agenda', '&date=' + D)))), n_bk())
n4 = n_bk()
resp = create(adm, SVC, ANNA, D, T3, '<script>alert(1)</script>Cliente Ostile', 'ostile@example.invalid', notes='<img src=x onerror=alert(2)>', internal='<b>x</b>', notify='')
bh = last_id()
rh = sql('SELECT customer_name,notes,internal_notes FROM %s WHERE id=%d' % (BK, bh))
check('A22 a name and notes written with tags: stored without tags (never markup)', n_bk() == n4 + 1 and '<script' not in rh and '<img' not in rh and '<b>' not in rh, rh)
n4 = n_bk()
resp = create(adm, SVC, ANNA, D, T4, 'Cliente Senza Token', token=False)
check('A23 a POST with no token: 403, nothing written', resp[0] == 403 and n_bk() == n4, resp[0])
st, hd, h = raw(adm, 'GET', SUBMIT() + '&action=booking.create&service=%d&operator=%d&date=%s&time=%s&name=Get&email=g@example.invalid' % (SVC, ANNA, D, T4))
check('A24 the same as a GET: nothing written', n_bk() == n4, st)
# race: two parallel creates for the same slot of Bob
n5 = n_bk()
res = []
def go(i):
    s = admin_login()
    res.append(create(s, SVC, BOB, D, T4, 'Cliente Gara %d' % i, 'gara%d@example.invalid' % i, notify=''))
ths = [threading.Thread(target=go, args=(i,)) for i in range(4)]
[t.start() for t in ths]
[t.join() for t in ths]
check('A25 four staff members book the same slot of Bob at once: exactly one booking', n_bk() == n5 + 1 and sql("SELECT COUNT(*) FROM %s WHERE operator_id=%d AND booking_time='%s' AND booking_date='%s' AND status!='cancelled'" % (BK, BOB, T4, D)) == '1', n_bk() - n5)
# a visitor on the page cannot take what the staff took
tkp = page_cfg('direct') if False else None
check('A26 the frontend sees the slot as taken (month for Bob)', T4 not in slots_of('visita', D, BOB), '')

# ------------------------------------------------------------------ B. move
print('--- B. move')
mail_b = len(mails())
ev_before = json.dumps(gm_events(), sort_keys=True)
resp = act(adm, b1, 'booking.move', {'date': D, 'time': T5, 'notify': '1'})
pg = msg_of(adm, resp)
rb = bk(b1)
check('B1 moved: the new time on the booking, the message', 'has been moved' in pg and rb.get('booking_time') == T5 and rb.get('booking_date') == D, (pg[:150], rb))
check('B2 the Google event moved with it (mock event changed)', json.dumps(gm_events(), sort_keys=True) != ev_before, '')
check('B3 the customer got the mail of the new time (the box was ticked)', len(mail_to('uno@example.invalid')) == 2, len(mail_to('uno@example.invalid')))
check('B4 the packages were told: AfterReschedule with origin staff', any(e.get('origin') == 'staff' and 'prev' in e and e.get('id') == b1 and 'Reschedule' in e.get('e', '') or (e.get('origin') == 'staff' and e.get('id') == b1 and 'prev' in e and ' ' in str(e.get('prev'))) for e in probe_log()), probe_log()[-4:])
check('B5 the slot it left is free again, the one it took is not', T1 in slots_of('visita', D, ANNA) and T5 not in slots_of('visita', D, ANNA), '')
resp = act(adm, b1, 'booking.move', {'date': D, 'time': T1}, page=V('agenda', '&layout=booking&id=%d' % b1))
nm = len(mail_to('uno@example.invalid'))
check('B6 moved again with the box not ticked: moved, no new mail', bk(b1).get('booking_time') == T1 and len(mail_to('uno@example.invalid')) == nm, bk(b1))
resp = act(adm, b1, 'booking.move', {'date': D, 'time': bk(bb1).get('booking_time') if False else T4})
check('B7 onto a slot that Bob... is free for Anna: moved', bk(b1).get('booking_time') == T4, bk(b1))
b_free = bk(b1).get('booking_time')
# a slot that is taken for the same operator: put Anna's second booking on top of the first
create(adm, SVC, ANNA, D, T6, 'Cliente Due', 'due@example.invalid', notify='')
b2 = last_id()
resp = act(adm, b2, 'booking.move', {'date': D, 'time': b_free})
check('B8 onto a taken slot of the same operator: refused, it stays where it was', bk(b2).get('booking_time') == T6, bk(b2))
resp = act(adm, b2, 'booking.move', {'date': D, 'time': '03:00'})
check('B9 onto a time the page does not offer: refused', bk(b2).get('booking_time') == T6, bk(b2))
for label, ex in (('an impossible date', {'date': '2027-02-30', 'time': T6}), ('a malformed time', {'date': D, 'time': 'xx'}), ('SQL in the time', {'date': D, 'time': "10:00' OR 1=1"}), ('a list', {'date[]': D, 'time': T6})):
    act(adm, b2, 'booking.move', ex)
    check('B10 %s: nothing changes' % label, bk(b2).get('booking_time') == T6 and bk(b2).get('booking_date') == D, bk(b2))
resp = act(adm, b2, 'booking.move', {'date': D, 'time': T5}, token=False)
check('B11 with no token: 403, nothing changes', resp[0] == 403 and bk(b2).get('booking_time') == T6, resp[0])
sql("UPDATE %s SET status='cancelled' WHERE id=%d" % (BK, b2))
act(adm, b2, 'booking.move', {'date': D, 'time': T5})
check('B12 a cancelled booking cannot be moved', bk(b2).get('booking_time') == T6, bk(b2))
sql("UPDATE %s SET status='confirmed' WHERE id=%d" % (BK, b2))

# ------------------------------------------------------------------ C. cancel
print('--- C. cancel')
b3_resp = create(adm, SVC, ANNA, D, T5, 'Cliente Annullo', 'annullo@example.invalid', internal=NOTE)
b3 = last_id()
nm = len(mails())
act(adm, b3, 'booking.cancel')
check('C1 without the box ticked: nothing', bk(b3).get('status') == 'confirmed', bk(b3))
ge = bk(b3).get('google_event_id')
act(adm, b3, 'booking.cancel', {'confirm': '1'}, token=False)
check('C2 without a token: nothing', bk(b3).get('status') == 'confirmed', bk(b3))
resp = act(adm, b3, 'booking.cancel', {'confirm': '1'})
pg = msg_of(adm, resp)
check('C3 cancelled with the box ticked', bk(b3).get('status') == 'cancelled' and 'has been cancelled' in pg, (bk(b3), pg[:120]))
check('C4 the customer was told (a cancellation mail)', len(mail_to('annullo@example.invalid')) >= 2, len(mail_to('annullo@example.invalid')))
check('C5 the Google event was removed (mock log has a delete)', any('DELETE' in json.dumps(l).upper() and ge in json.dumps(l) for l in gm_log()), [l for l in gm_log()][-2:])
check('C6 the packages were told: AfterCancel from staff', any(e.get('origin') == 'staff' and e.get('id') == b3 and e.get('prev') == 'confirmed' for e in probe_log()), probe_log()[-3:])
check('C7 the slot is free again', T5 in slots_of('visita', D, ANNA), '')
resp = act(adm, b3, 'booking.cancel', {'confirm': '1'})
check('C8 a second cancellation: refused, no new mail', len(mail_to('annullo@example.invalid')) == 2 or 'waiting or confirmed' in msg_of(adm, resp), len(mail_to('annullo@example.invalid')))
check('C9 the internal note is in no mail, whatever happened above', not any(NOTE in mail_text(p) for p in mails()), '')

# ------------------------------------------------------------------ D. note and outcome
print('--- D. note and outcome')
resp = act(adm, b1, 'booking.note', {'internal': 'prima nota <b>grassetto</b>', 'attendance': 'arrived'})
rd = bk(b1)
check('D1 the note is saved; a presence sent by hand (the field of before) writes nothing', rd.get('internal_notes') == 'prima nota <b>grassetto</b>' and rd.get('attendance') in ('NULL', '') and 'saved' in msg_of(adm, resp).lower(), rd)
st, hd, h = raw(adm, 'GET', V('agenda', '&layout=booking&id=%d' % b1))
check('D2 the note is shown as text (escaped), inside its box', '&lt;b&gt;grassetto&lt;/b&gt;' in h and '<b>grassetto</b>' not in h and 'name="internal"' in h and 'name="attendance"' not in h, st)
check('D3 a confirmed booking still to come: nobody can have turned up, no button of the outcome', 'booking.outcome' not in h, '')
nb = bk(b1)
for to in ('completed', 'no-show'):
    act(adm, b1, 'booking.outcome', {'to': to})
    check('D3b "%s" sent by hand before the time of the booking: nothing changes' % to, bk(b1) == nb, bk(b1))
sql("UPDATE %s SET booking_date='%s' WHERE id=%d" % (BK, day(-3), b1))
nb = bk(b1)
st, hd, h = raw(adm, 'GET', V('agenda', '&layout=booking&id=%d' % b1))
check('D3c once its time has come the two outcomes are offered', 'booking.outcome' in h and 'value="completed"' in h and 'value="no-show"' in h, st)
for label, ex in (('cancelled', {'to': 'cancelled'}), ('expired', {'to': 'expired'}), ('pending', {'to': 'pending'}), ('markup', {'to': 'completed"><script>'}), ('SQL', {'to': "completed' OR 1=1"}), ('a list', {'to[]': 'completed'}), ('nothing', {})):
    act(adm, b1, 'booking.outcome', ex)
    check('D3d an outcome that is not one of the offered (%s): nothing changes' % label, bk(b1) == nb, bk(b1))
resp = act(adm, b1, 'booking.outcome', {'to': 'completed'}, token=False)
check('D3e with no token: 403, nothing changes', resp[0] == 403 and bk(b1) == nb, resp[0])
for to in ('completed', 'no-show', 'confirmed'):
    act(adm, b1, 'booking.outcome', {'to': to})
    check('D3f the outcome "%s" is written, the note stays' % to, bk(b1).get('status') == to and bk(b1).get('internal_notes') == nb.get('internal_notes'), bk(b1))
sql("UPDATE %s SET booking_date='%s' WHERE id=%d" % (BK, D, b1))
D2 = weekday_date(12)
SL2 = slots_of('visita', D2, ANNA)
create(adm, SVC, ANNA, D2, SL2[0], 'Cliente Richiesta', 'richiesta@example.invalid')
bp = last_id()
sql("UPDATE %s SET status='pending' WHERE id=%d" % (BK, bp))
nm = len(sent_to('richiesta@example.invalid'))
act(adm, bp, 'booking.outcome', {'to': 'confirm'})
check('D3g "confirm" on a request: confirmed, the customer told once', bk(bp).get('status') == 'confirmed' and len(sent_to('richiesta@example.invalid')) == nm + 1, (bk(bp), len(sent_to('richiesta@example.invalid')) - nm))
act(adm, bp, 'booking.outcome', {'to': 'confirm'})
check('D3h a second "confirm": no other mail', len(sent_to('richiesta@example.invalid')) == nm + 1, len(sent_to('richiesta@example.invalid')) - nm)
act(adm, b1, 'booking.note', {'internal': 'nota\ndi un collega'})
resp = act(adm, b1, 'booking.note', {'internal': 'la mia', 'was': 'quella che vedevo'})
check('D3i a note that somebody else changed while the panel was open is not covered, and the page says so', bk(b1).get('internal_notes', '').startswith('nota') and 'Somebody changed the internal notes' in msg_of(adm, resp), bk(b1).get('internal_notes'))
long_ = ('riga lunga\n' * 181)[:1995]
sql("UPDATE %s SET internal_notes=%s WHERE id=%d" % (BK, q(long_), b1))
act(adm, b1, 'booking.note', {'internal': 'corta', 'was': long_.replace('\n', '\r\n')})
check('D3k a long note with many lines, near the limit, can be changed', bk(b1).get('internal_notes') == 'corta', str(bk(b1).get('internal_notes'))[:60])
act(adm, b1, 'booking.note', {'internal': 'nota\ndi un collega'})
act(adm, b1, 'booking.note', {'internal': 'la mia', 'was': 'nota\r\ndi un collega '})
check('D3j with the note that was really there (line ends do not matter) it is saved', bk(b1).get('internal_notes') == 'la mia', bk(b1).get('internal_notes'))
act(adm, b1, 'booking.note', {'internal': 'x'})
act(adm, b1, 'booking.note', {'internal': 'y' * 5000})
check('D4 a very long note is cut at 2000', len(sql('SELECT internal_notes FROM %s WHERE id=%d' % (BK, b1))) == 2000, '')
act(adm, b1, 'booking.note', {'internal': 'senza token'}, token=False)
check('D5 with no token: nothing changes', bk(b1).get('internal_notes') != 'senza token', '')
act(adm, 999999, 'booking.note', {'internal': 'z'})
check('D6 a number that is not a booking: nothing written anywhere', sql("SELECT COUNT(*) FROM %s WHERE internal_notes='z'" % BK) == '0', '')
for bad in ('abc', '-1', '0', '%d OR 1=1' % b1):
    tk = tokens(adm.get(V('agenda', '&layout=booking&id=%d' % b1)))
    raw(adm, 'POST', SUBMIT(), {'action': 'booking.note', 'id': bad, 'internal': 'SQL-HIT', tk[0]: '1'})
check('D7 hostile ids: no row is touched', sql("SELECT COUNT(*) FROM %s WHERE internal_notes='SQL-HIT'" % BK) == '0', '')
st, hd, h = raw(adm, 'POST', SUBMIT(), {'action': 'booking.destroy', 'id': str(b1), tokens(adm.get(V('agenda', '&layout=booking&id=%d' % b1)))[0]: '1'})
check('D8 an unknown action does nothing', n_bk() >= 1 and bk(b1).get('status') in ('confirmed',), st)

# ------------------------------------------------------------------ E. permissions
print('--- E. permissions')
G = {n: acl({'group': 'wgb ' + n})['id'] for n in ('anna', 'view', 'sec', 'both', 'ghost', 'noedit', 'deny')}
uid_anna = add_user('wgbanna', group=G['anna'])
uid_view = add_user('wgbview', group=G['view'])
uid_sec = add_user('wgbsec', group=G['sec'])
uid_both = add_user('wgbboth', group=G['both'])
uid_ghost = add_user('wgbghost', group=G['ghost'])
uid_noacl = add_user('wgbnoedit', group=G['noedit'])
uid_deny = add_user('wgbdeny', group=G['deny'])
RULES = {k: dict(v) for k, v in MGR.items()}
for g in G.values():
    RULES['core.manage'][str(g)] = 1
for action in ('core.create', 'core.edit', 'core.edit.state', 'core.delete'):
    RULES[action][str(G['noedit'])] = 1
RULES['webgbooking.agenda.view'].update({str(G['noedit']): 1, str(G['deny']): 1})
RULES['webgbooking.booking.edit'][str(G['deny'])] = 1
set_rules(RULES)
perm(ANNA, view=[G['anna'], G['view'], G['sec'], G['both']], edit=[G['anna'], G['sec'], G['both']])
perm(BOB, view=[G['sec'], G['both']], edit=[G['both']], deny_edit=[G['deny']])
perm(999999, view=[G['ghost']], edit=[G['ghost']])
b_anna = b1
b_bob = bb1
before_bob = bk(b_bob)
FORMS = ('booking.note', 'booking.move', 'booking.cancel')
WRITES = (('booking.note', {'internal': 'HACK'}), ('booking.move', {'date': D2, 'time': SL2[1]}), ('booking.cancel', {'confirm': '1'}))


def detail(s_, i):
    return raw(s_, 'GET', V('agenda', '&layout=booking&id=%d' % i))


def slots_ask(s_, i, operator=0):
    st_, hd_, body = raw(s_, 'POST', BASE + P + '&task=booking.slots', {'id': str(i), 'from': D, 'days': '7', 'operator': str(operator), csrf(s_): '1'})
    try:
        return st_, json.loads(body)
    except Exception:
        return st_, {}


anna = login('wgbanna', PW)
check('E0 (control) the limited user has a token to send with his writes', bool(csrf(anna)), '')
st, hd, h = detail(anna, b_anna)
check('E1 her own booking: the forms are there (her permission on the operator is enough, she has no right to edit the component)', st == 200 and all(x in h for x in FORMS) and str(G['anna']) not in RULES['core.edit'], st)
check('E1b the move offers no other person: she may change only herself', 'name="operator"' not in h, '')
st, hd, h = raw(anna, 'GET', V('agenda', '&date=' + D))
check('E2 and the button for a new booking', 'New booking' in h, '')
resp = act(anna, b_anna, 'booking.note', {'internal': 'nota di Anna'})
check('E3 she saves a note on her own booking', bk(b_anna).get('internal_notes') == 'nota di Anna', bk(b_anna))
for action, ex in WRITES:
    resp = act(anna, b_bob, action, ex, page=V('agenda', '&layout=booking&id=%d' % b_anna))
    pg = msg_of(anna, resp)
    check('E4 %s on a booking of Bob by number: "not found", nothing changes' % action, bk(b_bob) == before_bob and 'not found' in pg.lower(), (resp[0], bk(b_bob)))
sql("UPDATE %s SET booking_date='%s' WHERE id=%d" % (BK, day(-3), b_bob))
past_bob = bk(b_bob)
for to in ('completed', 'no-show'):
    resp = act(anna, b_bob, 'booking.outcome', {'to': to}, page=V('agenda', '&layout=booking&id=%d' % b_anna))
    check('E4b the outcome "%s" on a booking of Bob by number: "not found", nothing changes' % to, bk(b_bob) == past_bob and 'not found' in msg_of(anna, resp).lower(), (resp[0], bk(b_bob)))
sql("UPDATE %s SET booking_date='%s' WHERE id=%d" % (BK, D, b_bob))
st, hd, h = detail(anna, b_bob)
check('E5 the detail of Bob is not shown to her', 'Cliente Bob' not in msg_of(anna, (st, hd, h)), st)
n6 = n_bk()
resp = create(anna, SVC, BOB, D, T2, 'Cliente Fuori Ambito', page=V('agenda', '&layout=new&date=' + D))
check('E6 a new booking for Bob: 403, nothing written', resp[0] == 403 and n_bk() == n6, resp[0])
n6 = n_bk()
resp = create(anna, SVC, 0, D, T1, 'Cliente Chiunque Anna', 'anyanna@example.invalid')
who = bk(last_id()).get('operator_id') if n_bk() == n6 + 1 else None
check('E7 "anyone" for her: a booking, and only with her as the operator (or refused when the one who is free is Bob), never one of Bob\'s', (n_bk() == n6 and resp[0] in (403, 303)) or who == str(ANNA), (resp[0], who))
n6 = n_bk()
# make Anna busy at T3, Bob free: "anyone" would pick Bob, which is outside her permissions
sql("UPDATE %s SET status='cancelled' WHERE operator_id=%d AND booking_time='%s' AND booking_date='%s'" % (BK, BOB, T3, D))
resp = create(anna, SVC, 0, D, T3, 'Cliente Chiunque Fuori', 'anyfuori@example.invalid')
created = n_bk() - n6
op_new = bk(last_id()).get('operator_id') if created else None
check('E8 "anyone" at a time where Anna is busy and Bob is free: nothing for Bob is written', created == 0 or op_new == str(ANNA), (resp[0], created, op_new))
# giving her own booking to somebody else
mine = bk(b_anna)
for label, ex in (('another day, to Bob', {'date': D2, 'time': SL2[2], 'operator': str(BOB)}), ('the same time, to Bob', {'date': D, 'time': mine.get('booking_time'), 'operator': str(BOB)})):
    resp = act(anna, b_anna, 'booking.move', ex)
    check('E8b she moves her booking %s: 403, nothing changes' % label, resp[0] == 403 and bk(b_anna) == mine, (resp[0], bk(b_anna)))
resp = act(anna, b_anna, 'booking.move', {'date': D2, 'time': SL2[2], 'operator': '999999'})
check('E8c to a person who does not exist: nothing changes', bk(b_anna) == mine, (resp[0], bk(b_anna)))
# the two questions of the screen: the free times of a move, the people already known
st, js = slots_ask(anna, b_anna)
check('E8d the free times of her own booking are told', st == 200 and js.get('ok') is True, (st, js.get('ok'), js.get('message')))
st, js = slots_ask(anna, b_bob)
check('E8e the free times of a booking of Bob: not told', js.get('ok') is not True and 'days' not in js, (st, js))
st, js = slots_ask(anna, b_anna, BOB)
check('E8f the free times of Bob through her own booking: not told', js.get('ok') is not True and 'days' not in js, (st, js))
st, hd, body = raw(anna, 'POST', BASE + P + '&task=booking.people', {'q': 'Cliente', csrf(anna): '1'})
check('E8g the people suggested while she types are hers only', st == 200 and 'Cliente Uno' in body and 'Cliente Bob' not in body and 'bob1@example.invalid' not in body, (st, body[:300]))

# "see" without "change" on one operator
view = login('wgbview', PW)
st, hd, h = detail(view, b_anna)
check('E9 who may only see: the detail opens, no form, no button', st == 200 and 'Cliente Uno' in h and not any(x in h for x in FORMS + ('booking.outcome',)), st)
st, hd, h = raw(view, 'GET', V('agenda', '&date=' + D))
check('E10 and no "New booking"', st == 200 and 'New booking' not in h, st)
nb = bk(b_anna)
for action, ex in WRITES:
    resp = act(view, b_anna, action, ex)
    check('E11 %s from who may only see: 403, nothing changes' % action, resp[0] == 403 and bk(b_anna) == nb, (resp[0], bk(b_anna)))
n7 = n_bk()
resp = create(view, SVC, ANNA, D, T5, 'Cliente Solo Guarda')
st, hd, h = raw(view, 'GET', V('agenda', '&layout=new&date=' + D))
check('E12 the form of a new booking: 403, and so is the POST', st == 403 and resp[0] == 403 and n_bk() == n7, (st, resp[0]))

# permissions on an operator that does not exist
ghost = login('wgbghost', PW)
nb = bk(b_anna)
n7 = n_bk()
codes = [act(ghost, b_anna, a, ex)[0] for a, ex in WRITES]
codes.append(create(ghost, SVC, ANNA, D, T5, 'Cliente Fantasma')[0])
check('E13 a permission on an operator that does not exist: every write 403, nothing written', bool(csrf(ghost)) and codes == [403] * 4 and n_bk() == n7 and bk(b_anna) == nb, codes)

# sees two, changes one
sec = login('wgbsec', PW)
nbob = bk(b_bob)
st, hd, h = detail(sec, b_bob)
check('E13b she sees Bob and changes Anna only: the detail of Bob opens without forms', st == 200 and 'Cliente Bob' in h and not any(x in h for x in FORMS), st)
for action, ex in WRITES:
    resp = act(sec, b_bob, action, ex)
    check('E13c %s on the booking of Bob she only sees: nothing changes' % action, bk(b_bob) == nbob and 'not found' in msg_of(sec, resp).lower(), (resp[0], bk(b_bob)))
n7 = n_bk()
resp = create(sec, SVC, BOB, D2, SL2[3], 'Cliente Sec Bob')
check('E13d nor books for him: 403', resp[0] == 403 and n_bk() == n7, resp[0])

# the permissions on two operators add up
both = login('wgbboth', PW)
n7 = n_bk()
create(both, SVC, ANNA, D2, SL2[3], 'Cliente Due Permessi A', 'dueA@example.invalid', notify='')
a1 = bk(last_id()).get('operator_id')
create(both, SVC, BOB, D2, SL2[3], 'Cliente Due Permessi B', 'dueB@example.invalid', notify='')
a2 = bk(last_id()).get('operator_id')
check('E14 permissions on two operators: she books for both', n_bk() == n7 + 2 and a1 == str(ANNA) and a2 == str(BOB), (n_bk() - n7, a1, a2))
st, hd, h = detail(both, b_anna)
check('E14b and the move offers the two', 'name="operator"' in h and ('<option value="%d"' % BOB) in h, st)
mine = bk(b_anna)
act(both, b_anna, 'booking.move', {'date': D2, 'time': SL2[4], 'operator': str(BOB)})
check('E14c (control of E8b) who may change both gives the booking to Bob', bk(b_anna).get('operator_id') == str(BOB) and bk(b_anna).get('booking_time') == SL2[4], bk(b_anna))
act(both, b_anna, 'booking.move', {'date': D, 'time': mine.get('booking_time'), 'operator': str(ANNA)})
check('E14d and back to Anna', bk(b_anna).get('operator_id') == str(ANNA) and bk(b_anna).get('booking_date') == D, bk(b_anna))

# the rights of Joomla on the component do not give the writes of the bookings
noedit = login('wgbnoedit', PW)
nb = bk(b_anna)
n7 = n_bk()
st, hd, h = detail(noedit, b_anna)
check('E15 create, edit, edit state and delete on the component but no "change the bookings": the detail has no forms', st == 200 and 'Cliente Uno' in h and not any(x in h for x in FORMS), st)
codes = [act(noedit, b_anna, a, ex)[0] for a, ex in WRITES]
codes.append(create(noedit, SVC, ANNA, D, T5, 'Cliente Senza Permesso')[0])
check('E15b and every write is a 403, nothing written', codes == [403] * 4 and n_bk() == n7 and bk(b_anna) == nb, codes)
# Denied wins over the permission on the component
deny = login('wgbdeny', PW)
nbob = bk(b_bob)
st, hd, h = detail(deny, b_bob)
check('E16 "change" allowed on the component and Denied on Bob: his booking is shown without forms', st == 200 and 'Cliente Bob' in h and not any(x in h for x in FORMS), st)
for action, ex in WRITES:
    resp = act(deny, b_bob, action, ex)
    check('E16b %s on the booking of Bob: nothing changes' % action, bk(b_bob) == nbob and 'not found' in msg_of(deny, resp).lower(), (resp[0], bk(b_bob)))
n7 = n_bk()
resp = create(deny, SVC, BOB, D, T5, 'Cliente Negato')
check('E16c and no new booking for Bob', resp[0] == 403 and n_bk() == n7, resp[0])
act(deny, b_anna, 'booking.note', {'internal': 'nota di chi ha il negato'})
check('E16d (control) on Anna she writes', bk(b_anna).get('internal_notes') == 'nota di chi ha il negato', bk(b_anna))
# the old staff table is not read
for uid in (uid_anna, uid_view):
    sql('INSERT INTO %s (user_id,scope,scope_id,level) VALUES (%d,"all",NULL,"manage")' % (STAFF, uid))
nbob = bk(b_bob)
nb = bk(b_anna)
anna = login('wgbanna', PW)
view = login('wgbview', PW)
act(anna, b_bob, 'booking.note', {'internal': 'STAFF-HACK'})
act(view, b_anna, 'booking.note', {'internal': 'STAFF-HACK'})
check('E17 rows "everything, manage" in the old staff table give nothing more', bk(b_bob) == nbob and bk(b_anna) == nb, (bk(b_bob), bk(b_anna)))
sql('DELETE FROM ' + STAFF)
set_rules(MGR)

# ------------------------------------------------------------------ F. licence
print('--- F. licence')
cfg_set(EXPIRED)
adm = admin_login()
nb = bk(b_anna)
n8 = n_bk()
act(adm, b_anna, 'booking.note', {'internal': 'LIC-HACK'}, page=V('agenda', '&layout=booking&id=%d' % b_anna))
act(adm, b_anna, 'booking.cancel', {'confirm': '1'}, page=V('agenda', '&layout=booking&id=%d' % b_anna))
act(adm, b_anna, 'booking.move', {'date': D, 'time': T2}, page=V('agenda', '&layout=booking&id=%d' % b_anna))
resp = create(adm, SVC, ANNA, D, T2, 'Cliente Licenza', page=V('agenda', '&date=' + D))
check('F1 with the licence expired nothing is written: note, cancel, move, new', bk(b_anna) == nb and n_bk() == n8, (bk(b_anna), n_bk() - n8))
sql("UPDATE %s SET booking_date='%s' WHERE id=%d" % (BK, day(-3), b_anna))
nb = bk(b_anna)
resp = act(adm, b_anna, 'booking.outcome', {'to': 'completed'})
check('F1b nor an outcome: 403', resp[0] == 403 and bk(b_anna) == nb, (resp[0], bk(b_anna)))
st, hd, h = raw(adm, 'GET', V('agenda', '&layout=booking&id=%d' % b_anna))
check('F2 the detail shows the notice and no form', st == 200 and 'licence' in h.lower() and not any(x in h for x in FORMS + ('booking.outcome',)), st)
st, hd, h = raw(adm, 'GET', V('agenda', '&date=' + D))
check('F3 no "New booking" button', 'New booking' not in h, '')
cfg_set(VALID)

# ------------------------------------------------------------------ G. in a real browser: what the script of the agenda does (skipped where Chrome is missing)
print('--- G. browser')
CHROME = os.environ.get('WGB_CHROME', r'C:\Program Files\Google\Chrome\Application\chrome.exe')
if not os.path.isfile(CHROME):
    print('SKIP G: no Chrome')
else:
    import tempfile, shutil, html as H
    sql("UPDATE joom_extensions SET enabled=0 WHERE type='plugin' AND folder='system' AND element='guidedtours'")      # the welcome tour of Joomla goes to the home page by itself, in the middle of the test
    adm = admin_login()
    DG = weekday_date(14)
    create(adm, SVC, ANNA, DG, slots_of('visita', DG, ANNA)[1], 'Cliente Browser', 'browser@example.invalid')
    bg = last_id()
    g0, mg = bk(bg), len(sent_to('browser@example.invalid'))
    js = r"""
const R={},f=document.getElementById('f'),wait=ms=>new Promise(r=>setTimeout(r,ms));
const until=async g=>{for(let i=0;i<60;i++){const v=g();if(v)return v;await wait(150);}throw new Error('timeout '+g);};
(async()=>{try{
 const l=new DOMParser().parseFromString(await (await fetch('/administrator/index.php')).text(),'text/html'),p=new FormData(l.querySelector('#form-login'));
 p.set('username','admin');p.set('passwd',PASSWORD);await fetch('/administrator/index.php',{method:'POST',body:p});
 f.src=AGENDA;await new Promise(r=>f.onload=r);const d=f.contentDocument,w=f.contentWindow;
 const chip=await until(()=>d.querySelector('.wgb-chip[href*="id=ID&"], .wgb-chip[href$="id=ID"]'));
 chip.click();let box=await until(()=>d.querySelector('dialog[open] [data-wgb-move]'));
 d.querySelector('dialog [data-wgb-part="'+box.id+'"]').click();
 R.enterDate=box.querySelector('[name=date]').dispatchEvent(new w.KeyboardEvent('keydown',{key:'Enter',bubbles:true,cancelable:true}));
 const sel=box.querySelector('[name=operator]');R.enterSel=!sel||!sel.dispatchEvent(new w.KeyboardEvent('keydown',{key:'Enter',bubbles:true,cancelable:true}));
 R.enterTime=box.querySelector('[name=time]').dispatchEvent(new w.KeyboardEvent('keydown',{key:'Enter',bubbles:true,cancelable:true}));
 d.querySelector('dialog .wgb-dialog-x').click();
 const cell=[...d.querySelectorAll('[data-drop][data-hour]')].filter(c=>!c.contains(chip))[0],ev=(n,t)=>t.dispatchEvent(new w.DragEvent(n,{bubbles:true,cancelable:true,dataTransfer:new w.DataTransfer()}));
 ev('dragstart',chip);ev('drop',cell);ev('dragend',chip);
 const words=await until(()=>d.querySelector('dialog[open] [data-wgb-moveto]:not([hidden])'));await wait(200);
 R.focusOnWords=d.activeElement===words;R.words=words.textContent;d.querySelector('dialog .wgb-dialog-x').click();
 const add=await until(()=>[...d.querySelectorAll('.wgb-add')].find(x=>x.offsetParent)),nf=()=>d.querySelector('dialog[open] form.wgb-ag-form');
 const beside=()=>{const g=d.querySelector('dialog');for(const n of ['mousedown','click'])g.dispatchEvent(new w.MouseEvent(n,{bubbles:true,clientX:1,clientY:1}));};
 add.click();let n=await until(nf);n.elements.name.value='Mario A Meta';n.elements.phone.value='333 1';beside();
 R.closed=!d.querySelector('dialog').open;
 chip.isConnected?chip.click():d.querySelector('.wgb-chip').click();await until(()=>d.querySelector('dialog[open] [data-wgb-detail]')&&!nf());beside();
 add.click();n=await until(nf);R.back=n.elements.name.value+'|'+n.elements.phone.value;R.told=d.querySelector('dialog [role=status]').textContent;
 d.querySelector('dialog .wgb-dialog-x').click();add.click();n=await until(nf);R.after=n.elements.name.value;
}catch(e){R.err=String(e);}document.title='M:'+JSON.stringify(R);document.documentElement.dataset.done='1';})();
""".replace('PASSWORD', json.dumps(os.environ['WGB_E2E_ADMIN_PASS'])).replace('AGENDA', json.dumps(V('agenda', '&mode=week&date=' + DG).replace(BASE, ''))).replace('ID', str(bg))
    page = '<!doctype html><title>x</title><body style="margin:0"><iframe id="f" style="width:1300px;height:900px;border:0"></iframe><script>' + js + '</script>'
    sh(['docker', 'exec', '-i', J, 'sh', '-c', 'mkdir -p /var/www/html/wgbtest && cat > /var/www/html/wgbtest/_agenda.html && chmod -R a+rX /var/www/html/wgbtest'], inp=page.encode())
    prof = tempfile.mkdtemp(prefix='wgb-ag-')
    try:
        o = subprocess.run([CHROME, '--headless=new', '--disable-gpu', '--no-first-run', '--no-default-browser-check', '--user-data-dir=' + prof, '--window-size=1300,900', '--virtual-time-budget=40000', '--dump-dom', BASE + '/wgbtest/_agenda.html'],
                           capture_output=True, timeout=180).stdout.decode('utf-8', 'replace')
    finally:
        jx('rm -f /var/www/html/wgbtest/_agenda.html')      # it has the throwaway password in it
        shutil.rmtree(prof, ignore_errors=True)
    m = re.search(r'<title>M:(.*?)</title>', o, re.S)
    g = json.loads(H.unescape(m.group(1))) if m else {'err': 'no answer from the page: ' + o[-200:]}
    check('G0 the script of the agenda runs to the end', 'err' not in g, g.get('err'))
    check('G1 Enter in the day or in the time of a move is stopped (it would press "move and tell the customer")', g.get('enterDate') is False and g.get('enterTime') is False and g.get('enterSel') is True, g)
    check('G2 after a drag the focus is on the words that say what moves, not on a button', g.get('focusOnWords') is True and bool(g.get('words')), g)
    check('G3 a click beside the panel closes a new booking half written', g.get('closed') is True, g)
    check('G4 ... and the next new booking has again what was typed, even with another card opened and closed in between, and says so', g.get('back') == 'Mario A Meta|333 1' and 'writing before' in (g.get('told') or ''), g)
    check('G5 ... once: closed with the cross, the one after is empty', g.get('after') == '', g)
    check('G6 nothing of all this moved the booking or wrote to the customer', bk(bg) == g0 and len(sent_to('browser@example.invalid')) == mg, (bk(bg), g0))

# ------------------------------------------------------------------ J. clean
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
sql('DELETE FROM joom_webgbooking_locations WHERE is_default=0')
sql("DELETE FROM joom_user_usergroup_map WHERE user_id IN (SELECT id FROM joom_users WHERE username LIKE 'wgb%')")
sql("DELETE FROM joom_users WHERE username LIKE 'wgb%'")
check('J1 no PHP error in the Apache log during the whole run', php_errors() == err0, (err0, php_errors()))
print('RESULT pass=%d fail=%d' % (RES['pass'], RES['fail']))
