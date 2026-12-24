"""0.38.0 S1-9, the agenda writes (package Studio of the private repo, view `agenda`; the engine is the core's: adminCreateBooking, adminRescheduleBooking,
adminCancelBooking): book for a customer, move, cancel (origin staff), internal note and presence.
  A  new booking: the same rules and locks as the page (a taken slot, a time the page does not offer, an operator who does not take the service, a race),
     Google event (mock), confirmation only if asked, internal notes never in a mail, hostile fields, token
  B  move: slot check and locks, Google event moved, mail only if asked, not a cancelled booking, hostile date
  C  cancel: needs the box, Google event removed, the customer told, origin staff for the packages, not twice
  D  internal note and presence: saved, escaped, an unknown presence is nothing
  E  roles: an operator's own bookings yes, the others "not found" and untouched, a create outside the scope refused (also with "anyone"), level view only looks,
     a role on a place, the ACL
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


def create(sess, svc, op, date, time, name='Cliente Staff', email=None, phone='+39 333 000 1111', notes='', internal='', notify='1', extra=None, token=True, page=None):
    pg = page or V('agenda', '&layout=new&date=' + date)
    tk = tokens(sess.get(pg))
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
    tk = tokens(sess.get(pg))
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
uid_anna = add_user('wgbanna')
uid_view = add_user('wgbview')
uid_sec = add_user('wgbsec')
uid_noacl = add_user('wgbnoedit')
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

# ------------------------------------------------------------------ D. note and presence
print('--- D. note and presence')
resp = act(adm, b1, 'booking.note', {'internal': 'prima nota <b>grassetto</b>', 'attendance': 'arrived'})
rd = bk(b1)
check('D1 note and presence saved', rd.get('internal_notes') == 'prima nota <b>grassetto</b>' and rd.get('attendance') == 'arrived' and 'saved' in msg_of(adm, resp).lower(), rd)
st, hd, h = raw(adm, 'GET', V('agenda', '&layout=booking&id=%d' % b1))
check('D2 the note is shown as text (escaped), the presence selected', '&lt;b&gt;grassetto&lt;/b&gt;' in h and '<b>grassetto</b>' not in h and re.search(r'<option value="arrived" selected', h), '')
act(adm, b1, 'booking.note', {'internal': 'x', 'attendance': 'inventata"><script>'})
rd = bk(b1)
check('D3 an unknown presence is nothing (NULL), the note is kept', rd.get('attendance') in ('NULL', '') and rd.get('internal_notes') == 'x', rd)
act(adm, b1, 'booking.note', {'internal': 'y' * 5000, 'attendance': 'done'})
check('D4 a very long note is cut at 2000', len(sql('SELECT internal_notes FROM %s WHERE id=%d' % (BK, b1))) == 2000, '')
act(adm, b1, 'booking.note', {'internal': 'senza token', 'attendance': ''}, token=False)
check('D5 with no token: nothing changes', bk(b1).get('internal_notes') != 'senza token', '')
act(adm, 999999, 'booking.note', {'internal': 'z'})
check('D6 a number that is not a booking: nothing written anywhere', sql("SELECT COUNT(*) FROM %s WHERE internal_notes='z'" % BK) == '0', '')
for bad in ('abc', '-1', '0', '%d OR 1=1' % b1):
    act(adm, b1, 'booking.note', {'internal': 'sql', 'attendance': ''}, page=V('agenda'))
    # the id is the last form field: send a hostile one
    tk = tokens(adm.get(V('agenda', '&layout=booking&id=%d' % b1)))
    raw(adm, 'POST', SUBMIT(), {'action': 'booking.note', 'id': bad, 'internal': 'SQL-HIT', 'attendance': 'done', tk[0]: '1'})
check('D7 hostile ids: no row is touched', sql("SELECT COUNT(*) FROM %s WHERE internal_notes='SQL-HIT'" % BK) == '0', '')
st, hd, h = raw(adm, 'POST', SUBMIT(), {'action': 'booking.destroy', 'id': str(b1), tokens(adm.get(V('agenda', '&layout=booking&id=%d' % b1)))[0]: '1'})
check('D8 an unknown action does nothing', n_bk() >= 1 and bk(b1).get('status') in ('confirmed',), st)

# ------------------------------------------------------------------ E. roles
print('--- E. roles')
sql('DELETE FROM ' + STAFF)
sql('INSERT INTO %s (user_id,scope,scope_id,level) VALUES (%d,"operator",%d,"edit")' % (STAFF, uid_anna, ANNA))
anna = login('wgbanna', PW)
b_anna = b1
b_bob = bb1
before_bob = bk(b_bob)
st, hd, h = raw(anna, 'GET', V('agenda', '&layout=booking&id=%d' % b_anna))
check('E1 her own booking: the forms are there', st == 200 and 'booking.note' in h and 'booking.move' in h and 'booking.cancel' in h, st)
st, hd, h = raw(anna, 'GET', V('agenda', '&date=' + D))
check('E2 and the button for a new booking', 'New booking' in h, '')
resp = act(anna, b_anna, 'booking.note', {'internal': 'nota di Anna', 'attendance': 'arrived'})
check('E3 she saves a note on her own booking', bk(b_anna).get('internal_notes') == 'nota di Anna', bk(b_anna))
for action, ex in (('booking.note', {'internal': 'HACK', 'attendance': 'done'}), ('booking.move', {'date': D, 'time': T4}), ('booking.cancel', {'confirm': '1'})):
    resp = act(anna, b_bob, action, ex, page=V('agenda', '&layout=booking&id=%d' % b_anna))
    pg = msg_of(anna, resp)
    check('E4 %s on Bob\'s booking by number: "not found", nothing changes' % action, bk(b_bob) == before_bob and 'not found' in pg.lower(), (resp[0], bk(b_bob)))
st, hd, h = raw(anna, 'GET', V('agenda', '&layout=booking&id=%d' % b_bob))
check('E5 Bob\'s detail is not shown to her', 'Cliente Bob' not in msg_of(anna, (st, hd, h)), st)
n6 = n_bk()
resp = create(anna, SVC, BOB, D, T2, 'Cliente Fuori Ambito', page=V('agenda', '&layout=new&date=' + D))
check('E6 a new booking for Bob: 403, nothing written', resp[0] == 403 and n_bk() == n6, resp[0])
n6 = n_bk()
resp = create(anna, SVC, 0, D, T1, 'Cliente Chiunque Anna', 'anyanna@example.invalid')
who = bk(last_id()).get('operator_id') if n_bk() == n6 + 1 else None
check('E7 "anyone" for her: a booking, and only with her as the operator (or refused when the one who is free is Bob), never one of Bob\'s', (n_bk() == n6 and resp[0] in (403, 303)) or who == str(ANNA), (resp[0], who))
n6 = n_bk()
# make Anna busy at T4 for sure, Bob free: "anyone" would pick Bob, which is outside her scope
sql("UPDATE %s SET status='cancelled' WHERE operator_id=%d AND booking_time='%s' AND booking_date='%s'" % (BK, BOB, T3, D))
resp = create(anna, SVC, 0, D, T3, 'Cliente Chiunque Fuori', 'anyfuori@example.invalid')
created = n_bk() - n6
op_new = bk(last_id()).get('operator_id') if created else None
check('E8 "anyone" at a time where Anna is busy and Bob is free: nothing for Bob is written', created == 0 or op_new == str(ANNA), (resp[0], created, op_new))
sql('DELETE FROM ' + STAFF)
sql('INSERT INTO %s (user_id,scope,scope_id,level) VALUES (%d,"operator",%d,"view")' % (STAFF, uid_view, ANNA))
view = login('wgbview', PW)
st, hd, h = raw(view, 'GET', V('agenda', '&layout=booking&id=%d' % b_anna))
check('E9 a role at level view: the detail opens, no form, no button', st == 200 and 'Cliente Uno' in h and 'booking.note' not in h and 'booking.move' not in h and 'booking.cancel' not in h, st)
st, hd, h = raw(view, 'GET', V('agenda', '&date=' + D))
check('E10 and no "New booking"', 'New booking' not in h, '')
nb = bk(b_anna)
act(view, b_anna, 'booking.note', {'internal': 'VIEW-HACK', 'attendance': 'done'}, page=V('agenda', '&layout=booking&id=%d' % b_anna))
act(view, b_anna, 'booking.cancel', {'confirm': '1'}, page=V('agenda', '&layout=booking&id=%d' % b_anna))
check('E11 a POST from a user who may only look: nothing changes', bk(b_anna) == nb, bk(b_anna))
st, hd, h = raw(view, 'GET', V('agenda', '&layout=new&date=' + D))
check('E12 the form of a new booking: 403', st == 403, st)
# a role on a place
sql('DELETE FROM ' + STAFF)
sql('INSERT INTO %s (user_id,scope,scope_id,level) VALUES (%d,"location",9999,"edit")' % (STAFF, uid_sec))
sec = login('wgbsec', PW)
n7 = n_bk()
resp = create(sec, SVC, ANNA, D, T5, 'Cliente Altra Sede', 'altrasede@example.invalid', notify='', page=V('agenda', '&date=' + D))
check('E13 a role on another place: the booking would fall outside it, not written (403)', n_bk() == n7 and resp[0] == 403, (resp[0], n_bk() - n7))
sql('DELETE FROM ' + STAFF)
sql('INSERT INTO %s (user_id,scope,scope_id,level) VALUES (%d,"location",%d,"edit")' % (STAFF, uid_sec, LOC1))
sec = login('wgbsec', PW)
n7 = n_bk()
resp = create(sec, SVC, ANNA, D, T5, 'Cliente Sede', 'sede@example.invalid', notify='')
check('E14 a role on the place: she books for an operator of that place', n_bk() == n7 + 1 and bk(last_id()).get('location_id') in (str(LOC1),), (n_bk() - n7, bk(last_id())))
# the ACL
sql('DELETE FROM ' + STAFF)
r2 = dict(MGR)
r2['core.edit'] = {'6': 0}
set_rules(r2)
noedit = login('wgbnoedit', PW)
nb = bk(b_anna)
act(noedit, b_anna, 'booking.note', {'internal': 'ACL-HACK', 'attendance': 'done'}, page=V('agenda', '&layout=booking&id=%d' % b_anna))
act(noedit, b_anna, 'booking.move', {'date': D, 'time': T2}, page=V('agenda', '&layout=booking&id=%d' % b_anna))
check('E15 without the right to edit the component: note and move refused', bk(b_anna) == nb, bk(b_anna))
st, hd, h = raw(noedit, 'GET', V('agenda', '&layout=booking&id=%d' % b_anna))
check('E16 and the forms for them are not drawn', 'booking.note' not in h and 'booking.move' not in h, st)
set_rules(MGR)

# ------------------------------------------------------------------ F. licence
print('--- F. licence')
cfg_set(EXPIRED)
adm = admin_login()
nb = bk(b_anna)
n8 = n_bk()
act(adm, b_anna, 'booking.note', {'internal': 'LIC-HACK', 'attendance': 'done'}, page=V('agenda', '&layout=booking&id=%d' % b_anna))
act(adm, b_anna, 'booking.cancel', {'confirm': '1'}, page=V('agenda', '&layout=booking&id=%d' % b_anna))
act(adm, b_anna, 'booking.move', {'date': D, 'time': T2}, page=V('agenda', '&layout=booking&id=%d' % b_anna))
resp = create(adm, SVC, ANNA, D, T2, 'Cliente Licenza', page=V('agenda', '&date=' + D))
check('F1 with the licence expired nothing is written: note, cancel, move, new', bk(b_anna) == nb and n_bk() == n8, (bk(b_anna), n_bk() - n8))
st, hd, h = raw(adm, 'GET', V('agenda', '&layout=booking&id=%d' % b_anna))
check('F2 the detail shows the notice and no form', st == 200 and 'licence' in h.lower() and 'booking.note' not in h and 'booking.move' not in h and 'booking.cancel' not in h, st)
st, hd, h = raw(adm, 'GET', V('agenda', '&date=' + D))
check('F3 no "New booking" button', 'New booking' not in h, '')
cfg_set(VALID)

# ------------------------------------------------------------------ J. clean
cfg_set({})
ext_enable('webgbooking', 'probe', False)
eid = sql("SELECT extension_id FROM joom_extensions WHERE type='plugin' AND folder='webgbooking' AND element='studio'")
if eid:
    jx('cd /var/www/html && php cli/joomla.php extension:remove %s --no-interaction 2>&1 | tail -1' % eid)
set_rules({})
for t in ('exceptions', 'schedules', 'service_operator', 'bookings', 'staff', 'eventtypes'):
    sql('DELETE FROM joom_webgbooking_' + t)
sql('DELETE FROM joom_webgbooking_operators WHERE is_default=0')
sql('DELETE FROM joom_webgbooking_locations WHERE is_default=0')
sql("DELETE FROM joom_user_usergroup_map WHERE user_id IN (SELECT id FROM joom_users WHERE username LIKE 'wgb%')")
sql("DELETE FROM joom_users WHERE username LIKE 'wgb%'")
check('J1 no PHP error in the Apache log during the whole run', php_errors() == err0, (err0, php_errors()))
print('RESULT pass=%d fail=%d' % (RES['pass'], RES['fail']))
