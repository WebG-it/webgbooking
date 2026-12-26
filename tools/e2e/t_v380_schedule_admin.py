"""0.38.0 S1-5, weekly hours, exceptions and services of each operator in the administration (WebG Booking Advance: Studio, screens served by
the core's controller "pack"): save and read back, the warning when a stretch goes outside the opening hours of its place, and the slots the public
booking offers change as expected after every save (read through the slots endpoint). Hostile input, form token, rights, licence, escape.
  A  the three screens open inside the component, the menu has them, an unknown view is 404
  B  weekly hours: save, read back, own / site hours, the slots change; warning outside the place; hostile input; the first operator
  C  exceptions: closed and open, per site / place / operator, edit, delete, list by date; the planner reads them by month, not the whole table
  D  services of an operator: enable, override duration / buffer / price / visibility, the slots change; hostile input
  E  form token, rights (create / edit), licence not valid = read only and refused by the server, anonymous, Studio off
  F  escape of every value in the three screens
The package is built from a clone of the private repo (WGB_ADVANCE_DIR); the test kit plugin plays the licence plugin; Google is the mock in the container.
Never touches a real site.   python t_v380_schedule_admin.py <port> <prefix>   (run after redeploy.sh; WGB_E2E_ADMIN_PASS must be set)"""
import sys, os, json, re, io, base64, subprocess, zipfile, urllib.parse, urllib.request, urllib.error, datetime
from t_admin_lib import *

HERE = os.path.dirname(os.path.abspath(__file__))
ADV = os.environ.get('WGB_ADVANCE_DIR', os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', 'webgbooking-advance'))
P = '/administrator/index.php?option=com_webgbooking'
V = lambda view, extra='': BASE + P + '&task=pack.display&pack=studio&view=' + view + extra
SUBMIT = lambda view: BASE + P + '&task=pack.submit&pack=studio&view=' + view
VALID = {'licence': {'studio': {'state': 'valid', 'pack': 'studio', 'domain': 'x.test', 'expires': 4102444800, 'checked_at': 1796000000}}}
MGR_PW = 'Mgr-' + os.urandom(6).hex() + '-pw'
SECRET_ERR = re.compile(r'(?i)(fatal error|stack trace|uncaught|Warning: |Notice: |Deprecated: )')
TBL = 'joom_webgbooking_eventtypes'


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


def php_errors():
    return int(jx("grep -c -E 'PHP (Fatal|Parse|Warning|Notice|Deprecated)' /var/log/apache2/error.log 2>/dev/null || echo 0").strip().splitlines()[-1] or 0)


def cfg_set(d):
    sh(['docker', 'exec', '-i', J, 'sh', '-c', 'cat > /tmp/wgb_probe.cfg; chmod 644 /tmp/wgb_probe.cfg'], inp=json.dumps(d).encode())


def ext_enable(folder, element, on):
    sql("UPDATE joom_extensions SET enabled=%d WHERE element='%s' AND folder='%s'" % (1 if on else 0, element, folder))


def set_rules(rules):
    sql("UPDATE joom_assets SET rules='%s' WHERE name='com_webgbooking'" % json.dumps(rules))


def dbj(table, cols):
    out = sh(['docker', 'exec', DB, 'mariadb', '-ujoomla', '-pjoomlapw', 'joomla', '-N', '-B', '-r', '-e',
              "SELECT IFNULL(JSON_ARRAYAGG(JSON_OBJECT(%s)),'[]') FROM (SELECT * FROM %s ORDER BY 1,2) t" % (','.join("'%s',%s" % (c, c) for c in cols), table)]).strip()
    return out


def snap():
    return '|'.join([dbj('joom_webgbooking_schedules', ['id', 'operator_id', 'weekday', 'start_min', 'end_min', 'location_id', 'valid_from', 'valid_to']),
                     dbj('joom_webgbooking_exceptions', ['id', 'scope', 'scope_id', 'date_from', 'date_to', 'start_min', 'end_min', 'kind', 'location_id', 'note']),
                     dbj('joom_webgbooking_service_operator', ['service_id', 'operator_id', 'duration', 'buffer_before', 'buffer_after', 'price_amount', 'price_currency', 'visible']),
                     sql('SELECT GROUP_CONCAT(id,":",use_site_hours,":",state ORDER BY id) FROM joom_webgbooking_operators')])


def add_service(slug, title, **kw):
    f = dict(slug=slug, title=title, description='', state=1, listed=1, duration='30', buffer_before='', buffer_after='', location='phone',
             avail_start='', avail_end='', avail_days='', avail_notice='', avail_window='', price_amount='', price_currency='', price_label='',
             custom_fields='', staff_to='', redirect_url='', confirm_manual=0, allow_guest=1, show_newsletter=0, ordering=0)
    f.update(kw)
    sql('INSERT INTO %s (%s,created,modified) VALUES (%s,NOW(),NOW())' % (TBL, ','.join(f), ','.join(q(v) for v in f.values())))
    return int(sql('SELECT id FROM %s WHERE slug=%s' % (TBL, q(slug))))


def add_operator(slug, title, site_hours=1):
    sql('INSERT INTO joom_webgbooking_operators (title,slug,use_site_hours,state,ordering,is_default) VALUES (%s,%s,%d,1,5,0)' % (q(title), q(slug), site_hours))
    return int(sql('SELECT id FROM joom_webgbooking_operators WHERE slug=%s' % q(slug)))


def direct_cfg(slug):
    st, h, b = http_get('/prenota/' + slug)
    m = re.search(r'data-wgb="([^"]+)"', b)
    return json.loads(html.unescape(m.group(1)))


def slots(cfg, d):
    return month(cfg['ev'], d, d).get(d, [])


def grid(ranges, dur=30, step=30):
    out = []
    for a, b in ranges:
        m = a
        while m + dur <= b:
            out.append('%02d:%02d' % (m // 60, m % 60))
            m += step
    return sorted(set(out))


def weekday_offset(wd, start=20):
    for o in range(start, start + 8):
        if int(datetime.date.fromisoformat(day(o)).strftime('%w')) == wd:
            return o


def reset_struct():
    for t in ('schedules', 'exceptions', 'service_resource', 'resources', 'service_operator', 'booking_resource', 'bookings', 'kv', 'eventtypes'):
        sql('DELETE FROM joom_webgbooking_' + t)
    sql('DELETE FROM joom_webgbooking_operators WHERE is_default=0')
    sql('DELETE FROM joom_webgbooking_locations WHERE is_default=0')
    sql('UPDATE joom_webgbooking_locations SET hours=NULL, timezone=NULL')


def rows_fields(rows):
    """jform[rows][n][...] as the form posts them; rows = list of dicts (weekday, start, end, location, from, to, del)."""
    out = {}
    for i, r in enumerate(rows, 1):
        for k, v in r.items():
            out['jform[rows][%d][%s]' % (i, k)] = v
    return out


def sch_post(sess, tk, op, rows, use='0', extra=None, notoken=False):
    d = {'action': 'schedule.save', 'operator': str(op), 'jform[use_site_hours]': use}
    d.update(rows_fields(rows))
    if extra:
        d.update(extra)
    if tk and not notoken:
        d[tk] = '1'
    return raw(sess, 'POST', SUBMIT('schedule'), d)


def ex_post(sess, tk, id_, fields, action='exception.save'):
    d = {'action': action, 'id': str(id_)}
    d.update({'jform[%s]' % k: v for k, v in fields.items()})
    if tk:
        d[tk] = '1'
    return raw(sess, 'POST', SUBMIT('exceptions'), d)


def sv_post(sess, tk, op, services, extra=None):
    d = {'action': 'services.save', 'operator': str(op)}
    for sid, f in services.items():
        for k, v in f.items():
            d['jform[services][%s][%s]' % (sid, k)] = v
    if extra:
        d.update(extra)
    if tk:
        d[tk] = '1'
    return raw(sess, 'POST', SUBMIT('services'), d)


# ------------------------------------------------------------------ setup
r = subprocess.run([sys.executable, 'build.py'], cwd=ADV, capture_output=True, text=True)
m = re.search(r'file\s+(.+\.zip)\s+sha256\s+([0-9a-f]{64})', r.stdout.replace('\r', ''), re.S)
check('S0 the private repo builds the Studio package', r.returncode == 0 and bool(m), r.stdout + r.stderr)
zdata = open(m.group(1).strip(), 'rb').read()
zf = zipfile.ZipFile(io.BytesIO(zdata))
names = zf.namelist()
check('S1 the package carries the new screens and layouts, every PHP file has the _JEXEC guard and none unserializes',
      all(n in names for n in ('tmpl/schedule/edit.php', 'tmpl/exceptions/list.php', 'tmpl/exceptions/edit.php', 'tmpl/services/edit.php', 'tmpl/common/provider.php',
                               'src/Admin/ScheduleScreen.php', 'src/Admin/ExceptionsScreen.php', 'src/Admin/ServicesScreen.php'))
      and all('_JEXEC' in zf.read(n).decode('utf-8') and 'unserialize' not in zf.read(n).decode('utf-8') for n in names if n.endswith('.php')))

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
check('S2 Studio installs on Joomla 6 (compat plugin off)', 'installed successfully' in out and sql("SELECT IFNULL(enabled,0) FROM joom_extensions WHERE type='plugin' AND folder='behaviour' AND element='compat'") in ('', '0'), out)
ext_enable('webgbooking', 'probe', True)
ext_enable('webgbooking', 'studio', True)
cfg_set(VALID)
jx('php /tmp/mock/init.php >/dev/null')
opt_set('work_days', '1,2,3,4,5')
reset_struct()
err0 = php_errors()
DEF = int(sql('SELECT id FROM joom_webgbooking_operators WHERE is_default=1'))
LOC = int(sql('SELECT id FROM joom_webgbooking_locations WHERE is_default=1'))
MON = day(weekday_offset(1, 20))
TUE = (datetime.date.fromisoformat(MON) + datetime.timedelta(days=1)).isoformat()
WED = (datetime.date.fromisoformat(MON) + datetime.timedelta(days=2)).isoformat()
SAT = day(weekday_offset(6, 20))
SITE = grid([(540, 1080)])
svc = add_service('visita', 'Visita')
cfg = direct_cfg('visita')
ANNA = add_operator('anna', 'Anna Verdi', 1)
BOB = add_operator('bob', 'Bob Neri', 1)
sql('REPLACE INTO joom_webgbooking_service_operator (service_id,operator_id,visible,ordering) VALUES (%d,%d,1,0),(%d,%d,1,1)' % (svc, ANNA, svc, BOB))
adm = admin_login()
tkx = lambda s: (tokens(s.get(V('exceptions', '&layout=edit&id=0'))) or [''])[0]
tk = tkx(adm)

# ------------------------------------------------------------------ A. the screens
print('--- A. screens')
h = adm.get(V('schedule'))
check('A1 the hours page opens inside the component, with the three entries in the navigation', 'wgbScheduleTable' in h and all(('view=%s">' % v) in h for v in ('schedule', 'services', 'exceptions', 'operators')), h[:200])
check('A2 the hours page offers the operators to pick and has a token', 'Anna Verdi' in h and 'Bob Neri' in h and len(tokens(h)) >= 1)
check('A3 the exceptions page opens (empty list message)', 'wgb-studio-exceptions' in adm.get(V('exceptions')) and 'There are no special days' in adm.get(V('exceptions')))
check('A4 the services page opens and lists the service', 'wgbServicesTable' in adm.get(V('services')) and 'Visita' in adm.get(V('services')))
st, _, b = raw(adm, 'GET', V('nothere'))
check('A5 an unknown view is not found (404)', st == 404)
check('A6 the pages are the same as the operators page for a write with GET: refused', raw(adm, 'GET', SUBMIT('schedule'))[0] == 403 and raw(adm, 'GET', SUBMIT('exceptions'))[0] == 403 and raw(adm, 'GET', SUBMIT('services'))[0] == 403)

# ------------------------------------------------------------------ B. weekly hours
print('--- B. weekly hours')
before = slots(cfg, MON)
check('B0 before anything, operators follow the site: the grid of the site on Monday, nothing on Saturday', before == SITE and slots(cfg, SAT) == [], before[:3])
rows = [dict(weekday='1', start='09:00', end='12:00'), dict(weekday='1', start='14:00', end='17:00'), dict(weekday='2', start='10:00', end='11:00')]
resp = sch_post(adm, tk, ANNA, rows, use='0')
page = follow(adm, resp)
db = sql('SELECT GROUP_CONCAT(weekday,":",start_min,"-",end_min,":",IFNULL(location_id,"n"),":",IFNULL(valid_from,"n") ORDER BY weekday,start_min) FROM joom_webgbooking_schedules WHERE operator_id=%d' % ANNA)
check('B1 save own hours: three stretches stored, minutes right, no place, no dates, the operator has own hours', resp[0] == 303 and db == '1:540-720:n:n,1:840-1020:n:n,2:600-660:n:n' and sql('SELECT use_site_hours FROM joom_webgbooking_operators WHERE id=%d' % ANNA) == '0' and 'Saved' in page, (resp[0], db))
h = adm.get(V('schedule', '&operator=%d' % ANNA))
vals = re.findall(r'name="jform\[rows\]\[\d+\]\[(start|end)\]"[^>]*value="([^"]*)"', h)
check('B2 read back: the page shows the stored times and own hours selected', ('start', '09:00') in vals and ('end', '12:00') in vals and ('start', '14:00') in vals and ('end', '11:00') in vals and re.search(r'id="wgb_use_own" value="0" checked', h) is not None, vals[:8])
# Anna and Bob are both candidates; "qualsiasi" gets the union: Bob follows the site, so check with Anna alone
sql('DELETE FROM joom_webgbooking_service_operator WHERE operator_id=%d' % BOB)
check('B3 the slots of the public booking changed: Monday = the two stretches of Anna only', slots(cfg, MON) == grid([(540, 720), (840, 1020)]) and slots(cfg, TUE) == grid([(600, 660)]) and slots(cfg, WED) == [], slots(cfg, MON))
resp = sch_post(adm, tk, ANNA, rows, use='1')
check('B4 back to the hours of the site: the stretches are kept but not used, the slots are the grid of the site again', slots(cfg, MON) == SITE and sql('SELECT COUNT(*) FROM joom_webgbooking_schedules WHERE operator_id=%d' % ANNA) == '3', slots(cfg, MON)[:3])
sch_post(adm, tk, ANNA, rows, use='0')
# an extra stretch: Wednesday
rows2 = rows + [dict(weekday='3', start='08:30', end='12:00')]
sch_post(adm, tk, ANNA, rows2, use='0')
check('B5 a stretch added: Wednesday now has slots (08:30-12:00), the others are as before', slots(cfg, WED) == grid([(510, 720)]) and slots(cfg, MON) == grid([(540, 720), (840, 1020)]), slots(cfg, WED))
h = adm.get(V('schedule', '&operator=%d' % ANNA))
n = re.search(r'name="jform\[rows\]\[(\d+)\]\[start\]"[^>]*value="08:30"', h)
rows3 = [dict(weekday='1', start='09:00', end='12:00'), dict(weekday='1', start='14:00', end='17:00'), dict(weekday='2', start='10:00', end='11:00'), dict(weekday='3', start='08:30', end='12:00', **{'del': '1'}), dict(weekday='4', start='', end='')]
sch_post(adm, tk, ANNA, rows3, use='0')
check('B6 a stretch ticked "Remove" and an empty line are not saved', slots(cfg, WED) == [] and sql('SELECT COUNT(*) FROM joom_webgbooking_schedules WHERE operator_id=%d' % ANNA) == '3')
sch_post(adm, tk, ANNA, [dict(weekday='5', start='13:00', end='24:00')], use='0')
FRI = (datetime.date.fromisoformat(MON) + datetime.timedelta(days=4)).isoformat()
check('B7 an end of 24:00 is accepted (1440 minutes)', sql('SELECT end_min FROM joom_webgbooking_schedules WHERE operator_id=%d' % ANNA) == '1440', sql('SELECT end_min FROM joom_webgbooking_schedules WHERE operator_id=%d' % ANNA))
# the warning against the opening hours of the place
sql("UPDATE joom_webgbooking_locations SET hours='%s' WHERE id=%d" % (json.dumps({'1': [[540, 780]], '2': []}), LOC))
resp = sch_post(adm, tk, ANNA, [dict(weekday='1', start='08:00', end='18:00'), dict(weekday='2', start='10:00', end='11:00'), dict(weekday='3', start='09:00', end='10:00')], use='0')
page = follow(adm, resp)
check('B8 a stretch outside the opening hours is saved WITH a warning that says what stays (09:00-13:00); a day the place is closed says so', resp[0] == 303 and 'Monday 08:00-18:00' in page and 'only 09:00-13:00 can be booked' in page and 'Tuesday 10:00-11:00' in page and 'closed' in page, re.sub(r'\s+', ' ', page[page.find('alert'):page.find('alert') + 600]))
h = adm.get(V('schedule', '&operator=%d' % ANNA))
check('B9 the warning stays on the page (not only after the save)', 'only 09:00-13:00 can be booked' in h and 'alert-warning' in h)
check('B10 and it is the truth: the slots of Monday are the intersection (09:00-13:00), Tuesday nothing, Wednesday (place closed too: no hours that day) nothing', slots(cfg, MON) == grid([(540, 780)]) and slots(cfg, TUE) == [] and slots(cfg, WED) == [], (slots(cfg, MON), slots(cfg, TUE)))
resp = sch_post(adm, tk, ANNA, [dict(weekday='1', start='09:00', end='12:00')], use='0')
page = follow(adm, resp)
check('B11 a stretch inside the opening hours: saved with no warning', 'Saved' in page and 'goes outside' not in page and 'only 09:00' not in page)
sql('UPDATE joom_webgbooking_locations SET hours=NULL WHERE id=%d' % LOC)
resp = sch_post(adm, tk, ANNA, [dict(weekday='1', start='08:00', end='23:00')], use='0')
page = follow(adm, resp)
check('B12 a place with no hours of its own limits nobody: no warning', 'Saved' in page and 'goes outside' not in page and 'is on a day the place is closed' not in page)
resp = sch_post(adm, tk, ANNA, [dict(weekday='1', start='', end='')], use='0')
check('B13 own hours with no stretch at all: saved with a warning that nobody can book', 'nobody can book' in follow(adm, resp) and slots(cfg, MON) == [], slots(cfg, MON)[:3])
# hostile input: nothing changes
sch_post(adm, tk, ANNA, rows, use='0')
sn = snap()
BAD = {
    'B20 time 9': [dict(weekday='1', start='9', end='10:00')], 'B21 time 25:00': [dict(weekday='1', start='09:00', end='25:00')], 'B22 time 09:60': [dict(weekday='1', start='09:60', end='10:00')],
    'B23 start 24:00': [dict(weekday='1', start='24:00', end='24:00')], 'B24 end before start': [dict(weekday='1', start='11:00', end='10:00')], 'B25 end equal start': [dict(weekday='1', start='10:00', end='10:00')],
    'B26 one time only': [dict(weekday='1', start='10:00', end='')], 'B27 weekday 7': [dict(weekday='7', start='09:00', end='10:00')], 'B28 weekday -1': [dict(weekday='-1', start='09:00', end='10:00')],
    'B29 weekday abc': [dict(weekday='abc', start='09:00', end='10:00')], 'B30 place that does not exist': [dict(weekday='1', start='09:00', end='10:00', location='9999')],
    'B31 place with SQL': [dict(weekday='1', start='09:00', end='10:00', location='1 OR 1=1')], 'B32 date not a date': [dict(weekday='1', start='09:00', end='10:00', **{'from': '2026-02-30'})],
    'B33 dates inverted': [dict(weekday='1', start='09:00', end='10:00', **{'from': '2027-02-01', 'to': '2027-01-01'})], 'B34 date as text': [dict(weekday='1', start='09:00', end='10:00', to='tomorrow')],
    'B35 time with a tag': [dict(weekday='1', start='<b>9:00', end='10:00')], 'B36 time with SQL': [dict(weekday='1', start="9:00'; DROP TABLE joom_users;--", end='10:00')],
    'B37 101 stretches': [dict(weekday='1', start='09:00', end='09:30')] * 101,
}
for name, r_ in BAD.items():
    resp = sch_post(adm, tk, ANNA, r_, use='0')
    check('%s: refused, nothing changes, no PHP error page' % name, snap() == sn and resp[0] == 303 and not SECRET_ERR.search(resp[2]), (resp[0], resp[2][:150]))
for name, extra in (('B38 rows missing', {'del_rows': '1'}), ('B39 rows as a text', {'jform[rows]': 'abc'}), ('B40 a row as a text', {'jform[rows][1]': 'x'})):
    d = {'action': 'schedule.save', 'operator': str(ANNA), 'jform[use_site_hours]': '0', tk: '1'}
    d.update(extra)
    resp = raw(adm, 'POST', SUBMIT('schedule'), d)
    check('%s: refused, the hours are not wiped, no PHP error page' % name, snap() == sn and resp[0] == 303 and not SECRET_ERR.search(resp[2]), (resp[0], resp[2][:150]))
h = follow(adm, sch_post(adm, tk, ANNA, [dict(weekday='1', start='11:00', end='10:00', location='x"><script>alert(7)</script>')], use='0'))
check('B41 after a refused save the form shows what was typed, escaped', '<script>alert(7)' not in h and 'Monday' in h)
# ids
for name, op in (('B42 operator that does not exist', '99999'), ('B43 operator with SQL', '%d OR 1=1' % ANNA), ('B44 operator negative', '-1'), ('B45 no operator', '')):
    resp = sch_post(adm, tk, op, rows, use='0')
    check('%s: not found, nothing changes' % name, snap() == sn and resp[0] == 303 and 'does not exist' in follow(adm, resp), (resp[0],))
# the operator of a row is never taken from the row
sch_post(adm, tk, BOB, [dict(weekday='1', start='09:00', end='10:00', operator_id=str(ANNA))], use='0', extra={'jform[rows][1][operator_id]': str(ANNA)})
check('B46 a row that carries another operator id is saved for the operator of the form only (Anna keeps her own hours)', sql('SELECT COUNT(*) FROM joom_webgbooking_schedules WHERE operator_id=%d' % BOB) == '1'
      and sql('SELECT COUNT(*) FROM joom_webgbooking_schedules WHERE operator_id=%d' % ANNA) == '3')
sch_post(adm, tk, BOB, [dict(weekday='1', start='', end='')], use='1')
check('B47 saving Bob never touches the stretches of Anna', sql('SELECT COUNT(*) FROM joom_webgbooking_schedules WHERE operator_id=%d' % ANNA) == '3' and sql('SELECT COUNT(*) FROM joom_webgbooking_schedules WHERE operator_id=%d' % BOB) == '0')
sn = snap()
h = adm.get(V('schedule', '&operator=%d' % DEF))
check('B48 the first operator (S1-13): the page says he follows the hours of the site until he has his own, and has the form to save', 'follows the hours of their place until you give them their own' in h and 'value="schedule.save"' in h and 'id="wgb_use_own"' in h and ' disabled' not in h[h.find('wgb_use_site') - 80:h.find('wgb_use_site') + 400], h[h.find('wgb-studio-schedule'):][:300])
resp = sch_post(adm, tk, DEF, rows, use='0')
check('B49 a write for the first operator is accepted now: three stretches stored for him, own hours', resp[0] == 303 and sql('SELECT COUNT(*) FROM joom_webgbooking_schedules WHERE operator_id=%d' % DEF) == '3' and sql('SELECT use_site_hours FROM joom_webgbooking_operators WHERE id=%d' % DEF) == '0' and 'Saved' in follow(adm, resp))
sql('DELETE FROM joom_webgbooking_schedules WHERE operator_id=%d' % DEF)
sql('UPDATE joom_webgbooking_operators SET use_site_hours=1 WHERE id=%d' % DEF)
sn = snap()
resp = raw(adm, 'POST', SUBMIT('schedule'), {'action': 'schedule.zap', 'operator': str(ANNA), tk: '1'})
check('B50 an unknown action is refused politely', snap() == sn and 'does not exist' in follow(adm, resp))

# ------------------------------------------------------------------ C. exceptions
print('--- C. exceptions')
sql('DELETE FROM joom_webgbooking_schedules')
sql('UPDATE joom_webgbooking_operators SET use_site_hours=1')
sql('DELETE FROM joom_webgbooking_service_operator')
sql('REPLACE INTO joom_webgbooking_service_operator (service_id,operator_id,visible,ordering) VALUES (%d,%d,1,0)' % (svc, DEF))
check('C0 clean ground: the grid of the site', slots(cfg, MON) == SITE)
resp = ex_post(adm, tk, 0, {'scope': 'site', 'date_from': MON, 'date_to': MON, 'whole_day': '1', 'kind': 'closed', 'note': 'Ferragosto'})
row = sql('SELECT CONCAT_WS("|",scope,IFNULL(scope_id,"n"),date_from,date_to,IFNULL(start_min,"n"),IFNULL(end_min,"n"),kind,IFNULL(location_id,"n"),note) FROM joom_webgbooking_exceptions ORDER BY id DESC LIMIT 1')
check('C1 a closed day for the site is saved (no minutes = the whole day)', resp[0] == 303 and row == 'site|n|%s|%s|n|n|closed|n|Ferragosto' % (MON, MON) and 'has been added' in follow(adm, resp), row)
check('C2 the public slots of that day are gone, the day after is untouched', slots(cfg, MON) == [] and slots(cfg, TUE) == SITE, slots(cfg, MON)[:3])
exid = int(sql('SELECT MAX(id) FROM joom_webgbooking_exceptions'))
h = adm.get(V('exceptions', '&layout=edit&id=%d' % exid))
check('C3 read back in the form: dates, all day, closed, the note', 'value="%s"' % MON in h and 'name="jform[whole_day]" id="wgb_ex_whole" value="1" checked' in h and 'value="Ferragosto"' in h and 'id="wgb_kind_closed" value="closed" checked' in h, h[h.find('wgb_ex_from') - 80:h.find('wgb_ex_from') + 200])
check('C4 the list shows it (to come) with the day, "All day", "Closed"', datetime.date.fromisoformat(MON).strftime('%d %B %Y') in adm.get(V('exceptions')) and 'All day' in adm.get(V('exceptions')) and 'Closed' in adm.get(V('exceptions')))
resp = ex_post(adm, tk, exid, {'scope': 'site', 'date_from': MON, 'date_to': MON, 'start': '13:00', 'end': '15:00', 'kind': 'closed', 'note': 'Lunch'})
check('C5 edit: a closed stretch of two hours, no new row, the slots lose exactly those', resp[0] == 303 and sql('SELECT COUNT(*) FROM joom_webgbooking_exceptions') == '1' and slots(cfg, MON) == grid([(540, 780), (900, 1080)]), slots(cfg, MON))
resp = ex_post(adm, tk, 0, {'scope': 'operator', 'operator_id': str(DEF), 'date_from': SAT, 'date_to': SAT, 'start': '10:00', 'end': '12:00', 'kind': 'open', 'note': 'Extra'})
check('C6 an open exception for an operator on a day the site is closed (Saturday) = an extra shift: slots appear', resp[0] == 303 and slots(cfg, SAT) == grid([(600, 720)]), slots(cfg, SAT))
resp = ex_post(adm, tk, 0, {'scope': 'location', 'place_id': str(LOC), 'date_from': TUE, 'date_to': TUE, 'whole_day': '1', 'kind': 'closed'})
check('C7 a closed day for a place closes the day of the operators who work there', resp[0] == 303 and slots(cfg, TUE) == [], slots(cfg, TUE)[:3])
resp = ex_post(adm, tk, 0, {'scope': 'operator', 'operator_id': str(ANNA), 'only_place': str(LOC), 'date_from': WED, 'date_to': WED, 'whole_day': '1', 'kind': 'closed'})
check('C8 an exception of an operator limited to one place is saved with the place', resp[0] == 303 and sql('SELECT location_id FROM joom_webgbooking_exceptions ORDER BY id DESC LIMIT 1') == str(LOC))
h = adm.get(V('exceptions'))
check('C9 the list says who each applies to (the site, a place, a person with the place)', 'The whole site' in h and 'One place' in h and 'One person: Anna Verdi' in h)
last = int(sql('SELECT MAX(id) FROM joom_webgbooking_exceptions'))
tdel = tkx(adm)
resp = ex_post(adm, tdel, last, {}, action='exception.delete')
check('C10 delete: the row goes, only that one', resp[0] == 303 and sql('SELECT COUNT(*) FROM joom_webgbooking_exceptions WHERE id=%d' % last) == '0' and sql('SELECT COUNT(*) FROM joom_webgbooking_exceptions') == '3')
tid = int(sql("SELECT id FROM joom_webgbooking_exceptions WHERE scope='location'"))
ex_post(adm, tdel, tid, {}, action='exception.delete')
check('C11 deleting the closed day of the place gives the day back', slots(cfg, TUE) == SITE, slots(cfg, TUE)[:3])
# old ones
old = (datetime.date.today() - datetime.timedelta(days=400)).isoformat()
sql("INSERT INTO joom_webgbooking_exceptions (scope,scope_id,date_from,date_to,kind,note) VALUES ('site',NULL,'%s','%s','closed','vecchia')" % (old, old))
check('C12 the list shows only what is to come, "All" shows the old ones too', 'vecchia' not in adm.get(V('exceptions')) and 'vecchia' in adm.get(V('exceptions', '&show=all')))
# the planner reads by month, never the whole table
sql("INSERT INTO joom_webgbooking_exceptions (scope,scope_id,date_from,date_to,kind,note) SELECT 'site',NULL,DATE_ADD('2020-01-01',INTERVAL seq DAY),DATE_ADD('2020-01-01',INTERVAL seq DAY),'closed','hist' FROM (SELECT a.n+b.n*10+c.n*100 AS seq FROM (SELECT 0 n UNION SELECT 1 UNION SELECT 2 UNION SELECT 3 UNION SELECT 4 UNION SELECT 5 UNION SELECT 6 UNION SELECT 7 UNION SELECT 8 UNION SELECT 9) a, (SELECT 0 n UNION SELECT 1 UNION SELECT 2 UNION SELECT 3 UNION SELECT 4 UNION SELECT 5 UNION SELECT 6 UNION SELECT 7 UNION SELECT 8 UNION SELECT 9) b, (SELECT 0 n UNION SELECT 1 UNION SELECT 2 UNION SELECT 3 UNION SELECT 4 UNION SELECT 5 UNION SELECT 6 UNION SELECT 7 UNION SELECT 8 UNION SELECT 9) c) s")
sh(['docker', 'exec', DB, 'mariadb', '-uroot', '-prootpw', '-e', "SET GLOBAL log_output='TABLE'; SET GLOBAL general_log=0; TRUNCATE mysql.general_log; SET GLOBAL general_log=1;"])
start_ = min(MON, SAT)
got = month(cfg['ev'], start_, (datetime.date.fromisoformat(start_) + datetime.timedelta(days=20)).isoformat())
sh(['docker', 'exec', DB, 'mariadb', '-uroot', '-prootpw', '-e', "SET GLOBAL general_log=0;"])
logq = sh(['docker', 'exec', DB, 'mariadb', '-uroot', '-prootpw', '-N', '-B', '-e', "SELECT argument FROM mysql.general_log WHERE argument LIKE '%webgbooking_exceptions%' AND argument LIKE 'SELECT%'"]).strip().splitlines()
check('C13 the planner asks for the exceptions of a month with dates (never SELECT * of the whole table): %d reads' % len(logq), logq and all('date_from' in l and 'date_to' in l for l in logq) and len(logq) <= 3, logq[:2])
check('C14 with 1000 old exceptions in the table the slots of the month are right (the closed lunch of Monday, the extra Saturday)', got.get(MON) == grid([(540, 780), (900, 1080)]) and got.get(SAT) == grid([(600, 720)]), (got.get(MON), got.get(SAT)))
sql("DELETE FROM joom_webgbooking_exceptions WHERE note IN ('hist','vecchia')")
sn = snap()
BADX = {
    'C20 scope unknown': dict(scope='planet', date_from=MON, date_to=MON, whole_day='1', kind='closed'), 'C21 operator that does not exist': dict(scope='operator', operator_id='9999', date_from=MON, date_to=MON, whole_day='1', kind='closed'),
    'C22 place that does not exist': dict(scope='location', place_id='9999', date_from=MON, date_to=MON, whole_day='1', kind='closed'), 'C23 operator with SQL': dict(scope='operator', operator_id='1 OR 1=1', date_from=MON, date_to=MON, whole_day='1', kind='closed'),
    'C24 only_place that does not exist': dict(scope='operator', operator_id=str(ANNA), only_place='9999', date_from=MON, date_to=MON, whole_day='1', kind='closed'),
    'C25 date not a date': dict(scope='site', date_from='2026-13-40', date_to=MON, whole_day='1', kind='closed'), 'C26 date missing': dict(scope='site', date_from='', date_to=MON, whole_day='1', kind='closed'),
    'C27 dates inverted': dict(scope='site', date_from=TUE, date_to=MON, whole_day='1', kind='closed'), 'C28 eleven years': dict(scope='site', date_from='2026-01-01', date_to='2037-06-01', whole_day='1', kind='closed'),
    'C29 year 1999': dict(scope='site', date_from='1999-01-01', date_to='1999-01-02', whole_day='1', kind='closed'), 'C30 times missing': dict(scope='site', date_from=MON, date_to=MON, kind='closed'),
    'C31 end before start': dict(scope='site', date_from=MON, date_to=MON, start='15:00', end='14:00', kind='closed'), 'C32 time 25:00': dict(scope='site', date_from=MON, date_to=MON, start='09:00', end='25:00', kind='closed'),
    'C33 kind unknown': dict(scope='site', date_from=MON, date_to=MON, whole_day='1', kind='maybe'), 'C34 note of 256 characters': dict(scope='site', date_from=MON, date_to=MON, whole_day='1', kind='closed', note='n' * 256),
}
for name, f in BADX.items():
    resp = ex_post(adm, tk, 0, f)
    check('%s: refused, nothing changes, no PHP error page' % name, snap() == sn and resp[0] == 303 and not SECRET_ERR.search(resp[2]), (resp[0], resp[2][:150]))
for name, idv in (('C40 edit of an id that does not exist', '9999'), ('C41 edit with an id as text', 'abc'), ('C42 edit with SQL in the id', '%d OR 1=1' % exid), ('C43 negative id', '-3')):
    resp = ex_post(adm, tk, idv, dict(scope='site', date_from=MON, date_to=MON, whole_day='1', kind='closed'))
    check('%s: refused, nothing changes' % name, snap() == sn and resp[0] == 303 and 'does not exist' in follow(adm, resp), (resp[0],))
for name, idv in (('C44 delete of an id that does not exist', '9999'), ('C45 delete with SQL in the id', '%d OR 1=1' % exid), ('C46 delete with id 0', '0')):
    resp = ex_post(adm, tk, idv, {}, action='exception.delete')
    check('%s: refused, nothing is deleted' % name, snap() == sn and resp[0] == 303, (resp[0],))
resp = raw(adm, 'POST', SUBMIT('exceptions'), {'action': 'exception.save', 'id': '0', 'jform[scope]': 'site', 'jform[date_from][]': [MON], 'jform[date_to]': MON, 'jform[whole_day]': '1', 'jform[kind]': 'closed', tk: '1'})
check('C47 a date sent as a list is refused, no PHP error page', snap() == sn and not SECRET_ERR.search(resp[2]), (resp[0],))
resp = ex_post(adm, tk, 0, dict(scope='site', date_from=MON, date_to=MON, whole_day='1', kind='closed', note='<script>alert(5)</script>', id='1', scope_id='7', resource_id='3'))
newrow = sql("SELECT CONCAT_WS('|',IFNULL(scope_id,'n'),IFNULL(resource_id,'n'),id) FROM joom_webgbooking_exceptions WHERE note LIKE '%alert(5)%'")
check('C48 fields the form does not have (id, scope_id, resource_id) are ignored: a new row, no scope id, no resource', newrow.startswith('n|n|') and newrow.split('|')[2] != '1', newrow)
h = adm.get(V('exceptions')) + adm.get(V('exceptions', '&layout=edit&id=' + newrow.split('|')[2]))
check('C49 the note with a script tag is text everywhere (list and form)', '<script>alert(5)' not in h and '&lt;script&gt;alert(5)' in h)
sql("DELETE FROM joom_webgbooking_exceptions WHERE note LIKE '%alert(5)%'")

# ------------------------------------------------------------------ D. services
print('--- D. services of an operator')
sql('DELETE FROM joom_webgbooking_exceptions')
sql('DELETE FROM joom_webgbooking_service_operator')
sql('REPLACE INTO joom_webgbooking_service_operator (service_id,operator_id,visible,ordering) VALUES (%d,%d,1,0)' % (svc, DEF))
svc2 = add_service('seconda', 'Seconda visita', duration='60', price_amount='80', price_currency='EUR')
resp = sv_post(adm, tk, ANNA, {str(svc): {'on': '1', 'duration': '45', 'buffer_before': '10', 'buffer_after': '5', 'price': '40,50', 'currency': 'EUR', 'visible': '1'}, str(svc2): {'on': ''}})
page = follow(adm, resp)
row = sql('SELECT CONCAT_WS("|",duration,buffer_before,buffer_after,price_amount,price_currency,visible) FROM joom_webgbooking_service_operator WHERE service_id=%d AND operator_id=%d' % (svc, ANNA))
check('D1 enable a service for Anna with her own duration, buffers, price and currency: the row is saved', resp[0] == 303 and row == '45|10|5|40,50|EUR|1' and 'Saved' in page, row)
check('D2 the other service (not ticked) has no row', sql('SELECT COUNT(*) FROM joom_webgbooking_service_operator WHERE service_id=%d' % svc2) == '0')
check('D3 the first operator has a row for this service here, so the saved page does not warn about him', 'no longer' not in page and 'listed for them' not in page)
h = adm.get(V('services', '&operator=%d' % ANNA))
vals = dict(re.findall(r'name="jform\[services\]\[%d\]\[(duration|buffer_before|buffer_after|price)\]"[^>]*value="([^"]*)"' % svc, h))
check('D4 read back in the page: ticked, duration 45, buffers 10 and 5, price 40,50, currency EUR', vals == {'duration': '45', 'buffer_before': '10', 'buffer_after': '5', 'price': '40,50'} and re.search(r'name="jform\[services\]\[%d\]\[on\]" value="1" checked' % svc, h) and re.search(r'<option value="EUR" selected>', h), vals)
# slots: Anna and the first operator both take it; "any" = union. Take the first away to see Anna alone.
sql('DELETE FROM joom_webgbooking_service_operator WHERE operator_id=%d' % DEF)
want = grid([(540, 1080)], dur=45 + 10 + 5, step=30)
got_ = slots(cfg, MON)
check('D5 the slots of the public booking follow the override: 45 minutes with 10 before and 5 after (the last slot ends earlier)', got_ and got_ != SITE and got_[-1] < SITE[-1], (got_[-3:], want[-3:]))
sv_post(adm, tk, ANNA, {str(svc): {'on': '1', 'visible': '0'}})
check('D6 an operator not shown for the service is not a candidate: the first operator takes it again, slots of the site', slots(cfg, MON) == SITE and sql('SELECT visible FROM joom_webgbooking_service_operator WHERE operator_id=%d' % ANNA) == '0', slots(cfg, MON)[:3])
resp = sv_post(adm, tk, ANNA, {str(svc): {'on': '1', 'visible': '1', 'duration': '', 'price': '0'}})
row = sql('SELECT CONCAT_WS("|",IFNULL(duration,"n"),IFNULL(price_amount,"n"),IFNULL(price_currency,"n"),visible) FROM joom_webgbooking_service_operator WHERE operator_id=%d' % ANNA)
check('D7 empty boxes = the value of the service (null), a price of 0 is kept (free for this person)', row == 'n|0|n|1' and slots(cfg, MON) == SITE, row)
resp = sv_post(adm, tk, ANNA, {str(svc2): {'on': '1'}})
page = follow(adm, resp)
check('D8 a service that now has Anna but not the first operator: the page warns that the first one no longer takes it', 'listed for them' in page and 'Seconda visita' in page, re.sub(r'\s+', ' ', page[page.find('Saved'):page.find('Saved') + 300]))
sv_post(adm, tk, ANNA, {str(svc2): {'on': ''}})
check('D9 unticking removes the row', sql('SELECT COUNT(*) FROM joom_webgbooking_service_operator WHERE service_id=%d AND operator_id=%d' % (svc2, ANNA)) == '0')
sn = snap()
GOOD = {'on': '1'}
BADS = {
    'D20 duration 4': {'duration': '4'}, 'D21 duration 481': {'duration': '481'}, 'D22 duration abc': {'duration': 'abc'}, 'D23 duration -5': {'duration': '-5'}, 'D24 duration 1e2': {'duration': '1e2'},
    'D25 duration with SQL': {'duration': "30'; DROP TABLE joom_users;--"}, 'D26 buffer 241': {'buffer_before': '241'}, 'D27 buffer -1': {'buffer_after': '-1'}, 'D28 buffer abc': {'buffer_before': 'abc'},
    'D29 price abc': {'price': 'abc'}, 'D30 price -5': {'price': '-5'}, 'D31 price 1e3': {'price': '1e3'}, 'D32 price 4.999': {'price': '4.999'}, 'D33 price with a tag': {'price': '<b>5'}, 'D34 price of 9 digits': {'price': '123456789'},
    'D35 currency XXX': {'price': '5', 'currency': 'XXX'}, 'D36 currency with SQL': {'price': '5', 'currency': "EUR'--"},
}
for name, over in BADS.items():
    f = dict(GOOD)
    f.update(over)
    resp = sv_post(adm, tk, ANNA, {str(svc): f})
    check('%s: refused, nothing changes, no PHP error page' % name, snap() == sn and resp[0] == 303 and not SECRET_ERR.search(resp[2]), (resp[0], resp[2][:150]))
for name, sv in (('D40 a service that does not exist', {'99999': GOOD}), ('D41 a service id with SQL', {'%d OR 1=1' % svc: GOOD}), ('D42 a service id as text', {'abc': GOOD}), ('D43 a negative service id', {'-1': GOOD})):
    resp = sv_post(adm, tk, ANNA, sv)
    check('%s: refused, nothing changes' % name, snap() == sn and resp[0] == 303, (resp[0],))
for name, op in (('D44 an operator that does not exist', '99999'), ('D45 an operator with SQL', '%d OR 1=1' % ANNA), ('D46 no operator', '')):
    resp = sv_post(adm, tk, op, {str(svc): GOOD})
    check('%s: not found, nothing changes' % name, snap() == sn and resp[0] == 303 and 'does not exist' in follow(adm, resp), (resp[0],))
resp = raw(adm, 'POST', SUBMIT('services'), {'action': 'services.save', 'operator': str(ANNA), 'jform[services]': 'abc', tk: '1'})
check('D47 services sent as a text: refused, no PHP error page', snap() == sn and not SECRET_ERR.search(resp[2]), resp[0])
sv_post(adm, tk, BOB, {str(svc): {'on': '1', 'duration': '20'}}, extra={'jform[services][%d][operator_id]' % svc: str(ANNA)})
check('D48 an operator id inside a row is ignored: the row is Bob\'s and Anna\'s row did not change', sql('SELECT COUNT(*) FROM joom_webgbooking_service_operator WHERE service_id=%d AND operator_id=%d' % (svc, BOB)) == '1'
      and sql('SELECT IFNULL(duration,"n") FROM joom_webgbooking_service_operator WHERE service_id=%d AND operator_id=%d' % (svc, ANNA)) == 'n')
sql('DELETE FROM joom_webgbooking_service_operator WHERE operator_id=%d' % BOB)

# ------------------------------------------------------------------ D2. a price above 500 (S1-6): confirmed in the form, saved all the same, said again after
print('--- D2. price above 500')
h = adm.get(V('services', '&operator=%d' % ANNA))
check('D50 the services form carries the confirmation of a price above 500 (the script is in the page)', 'adminForm' in h and 'window.confirm' in h and '500' in h.split('window.confirm')[0][-400:] + h.split('window.confirm')[1][:100], '')
resp = sv_post(adm, tk, ANNA, {str(svc): {'on': '1', 'price': '500', 'currency': 'EUR', 'visible': '1'}})
page = follow(adm, resp)
check('D51 exactly 500: saved, no warning', sql('SELECT price_amount FROM joom_webgbooking_service_operator WHERE service_id=%d AND operator_id=%d' % (svc, ANNA)) == '500' and 'check it is not a typo' not in page, (sql('SELECT price_amount FROM joom_webgbooking_service_operator WHERE service_id=%d AND operator_id=%d' % (svc, ANNA)), 'check it is not a typo' in page, re.sub(r'\s+', ' ', re.sub('<[^>]+>', ' ', page))[:300]))
resp = sv_post(adm, tk, ANNA, {str(svc): {'on': '1', 'price': '500,01', 'currency': 'EUR', 'visible': '1'}})
page = follow(adm, resp)
check('D52 500,01: saved all the same and the answer warns, naming the service', sql('SELECT price_amount FROM joom_webgbooking_service_operator WHERE service_id=%d AND operator_id=%d' % (svc, ANNA)) == '500,01' and 'check it is not a typo' in page and 'alert-warning' in page, re.sub(r'\s+', ' ', re.sub('<[^>]+>', ' ', page))[-400:])
resp = sv_post(adm, tk, ANNA, {str(svc): {'on': '1', 'price': '1234', 'currency': 'EUR', 'visible': '1'}, str(svc2): {'on': '1', 'price': '10'}})
page = follow(adm, resp)
mm = re.search(r'the price of (.*?) is above 500', re.sub(r'\s+', ' ', re.sub('<[^>]+>', ' ', page)))
check('D53 two services, one high: only the high one is named', bool(mm) and mm.group(1).strip() == 'Visita', mm and mm.group(1))
resp = sv_post(adm, tk, ANNA, {str(svc): {'on': '1', 'price': '5000000', 'currency': 'EUR', 'visible': '1'}})
check('D54 an absurd amount that the form accepts (7 digits) is still just a warning, saved', sql('SELECT price_amount FROM joom_webgbooking_service_operator WHERE service_id=%d AND operator_id=%d' % (svc, ANNA)) == '5000000')
sv_post(adm, tk, ANNA, {str(svc): {'on': '1', 'price': '<script>alert(1)</script>', 'currency': 'EUR'}})
check('D55 a price with HTML is refused and the saved one is untouched', sql('SELECT price_amount FROM joom_webgbooking_service_operator WHERE service_id=%d AND operator_id=%d' % (svc, ANNA)) == '5000000')
sv_post(adm, tk, ANNA, {str(svc): {'on': '1', 'duration': '45', 'buffer_before': '10', 'buffer_after': '5', 'price': '40,50', 'currency': 'EUR', 'visible': '1'}, str(svc2): {'on': ''}})
sql('DELETE FROM joom_webgbooking_service_operator WHERE operator_id=%d AND service_id=%d' % (ANNA, svc2))

# ------------------------------------------------------------------ D3. the step of the operator in the public page (S1-6): the option of Studio, the licence, different prices
print('--- D3. step list')


def studio_param(v):
    sql("UPDATE joom_extensions SET params='%s' WHERE element='studio' AND folder='webgbooking'" % json.dumps({'operator_step': v}))


steps_svc = add_service('perpassi', 'Per i passi', duration='30')
sql('REPLACE INTO joom_webgbooking_service_operator (service_id,operator_id,visible,ordering) VALUES (%d,%d,1,0),(%d,%d,1,1)' % (steps_svc, ANNA, steps_svc, BOB))
studio_param('1')
c = direct_cfg('perpassi')
check('D60 option on (default): the page starts by asking who', [x['id'] for x in c.get('steps', [])][:1] == ['operator'] and c.get('askOp') is True and c.get('anyOk') is True, c.get('steps'))
studio_param('0')
c = direct_cfg('perpassi')
check('D61 option off, same price for all: no question, calendar first, "any operator" implied', 'operator' not in [x['id'] for x in c.get('steps', [])] and c.get('askOp') is False and c.get('operators'), (c.get('steps'), c.get('askOp')))
sql('UPDATE joom_webgbooking_service_operator SET price_amount=20, price_currency="EUR" WHERE service_id=%d AND operator_id=%d' % (steps_svc, BOB))
c = direct_cfg('perpassi')
check('D62 option off but the prices differ: the question stays (the price must be clear before paying)', [x['id'] for x in c.get('steps', [])][:1] == ['operator'] and c.get('askOp') is True and c.get('anyOk') is False, (c.get('steps'), c.get('anyOk')))
sql('UPDATE joom_webgbooking_service_operator SET price_amount=NULL, price_currency=NULL WHERE service_id=%d' % steps_svc)
cfg_set({})
c = direct_cfg('perpassi')
check('D63 licence not valid: Studio changes nothing, the public page keeps the core steps (the question is asked)', [x['id'] for x in c.get('steps', [])][:1] == ['operator'] and c.get('askOp') is True, c.get('steps'))
cfg_set(VALID)
studio_param('1')
sql('DELETE FROM joom_webgbooking_service_operator WHERE service_id=%d' % steps_svc)
sql('DELETE FROM joom_webgbooking_eventtypes WHERE id=%d' % steps_svc)

# ------------------------------------------------------------------ E. token, rights, licence
print('--- E. token, rights, licence')
sql('DELETE FROM joom_webgbooking_service_operator')
sql('REPLACE INTO joom_webgbooking_service_operator (service_id,operator_id,visible,ordering) VALUES (%d,%d,1,0)' % (svc, ANNA))
sql("INSERT INTO joom_webgbooking_exceptions (scope,scope_id,date_from,date_to,kind,note) VALUES ('site',NULL,'%s','%s','closed','keep')" % (MON, MON))
KEEP = int(sql("SELECT id FROM joom_webgbooking_exceptions WHERE note='keep'"))
sch_post(adm, tk, ANNA, rows, use='0')
sn = snap()
G_SCH = lambda s, t: sch_post(s, t, ANNA, [dict(weekday='4', start='09:00', end='10:00')], use='0')
G_EXC = lambda s, t: ex_post(s, t, 0, dict(scope='site', date_from=TUE, date_to=TUE, whole_day='1', kind='closed'))
G_EXD = lambda s, t: ex_post(s, t, KEEP, {}, action='exception.delete')
G_SVC = lambda s, t: sv_post(s, t, ANNA, {str(svc): {'on': '1', 'duration': '50'}})
WRITES = (('hours', G_SCH), ('exception create', G_EXC), ('exception delete', G_EXD), ('services', G_SVC))
other = admin_login()
tk_other = tkx(other)
for name, fn in WRITES:
    r1 = fn(adm, None)
    r2 = fn(adm, '0' * 32)
    r3 = fn(adm, tk_other)
    check('E1 %s: no token, a made-up token, a token of another session: all refused (403), nothing changes' % name, r1[0] == 403 and r2[0] == 403 and r3[0] == 403 and snap() == sn and tk_other != tk, (r1[0], r2[0], r3[0]))
resp = raw(adm, 'POST', SUBMIT('schedule') + '&' + tk + '=1', {'action': 'schedule.save', 'operator': str(ANNA), 'jform[use_site_hours]': '0'})
check('E2 a token only in the address (not in the body) does not count (403)', resp[0] == 403 and snap() == sn)
resp = raw(adm, 'GET', SUBMIT('exceptions') + '&action=exception.delete&id=%d&%s=1' % (KEEP, tk))
check('E3 a delete asked with GET and the token in the address: refused (403)', resp[0] == 403 and snap() == sn)
anon = Sess()
for name, fn in WRITES:
    st, hd, b = fn(anon, tk)
    check('E4 anonymous: %s is not done and nothing leaks' % name, snap() == sn and 'wgbScheduleTable' not in b and 'wgbServicesTable' not in b, st)
for v in ('schedule', 'exceptions', 'services'):
    st, hd, b = raw(anon, 'GET', V(v))
    check('E5 anonymous: the %s page is not shown' % v, 'wgbScheduleTable' not in b and 'wgb-studio-exceptions' not in b and 'wgbServicesTable' not in b, st)
st, hd, b = raw(anon, 'GET', BASE + '/index.php?option=com_webgbooking&task=pack.display&pack=studio&view=schedule')
check('E6 from the site (not the administration) the screens do not exist', 'wgbScheduleTable' not in b, st)
# a manager
pwh = jx("php -r 'echo password_hash(\"%s\", PASSWORD_BCRYPT);'" % MGR_PW).strip()
sql("DELETE FROM joom_user_usergroup_map WHERE user_id IN (SELECT id FROM joom_users WHERE username='wgbmgr')")
sql("DELETE FROM joom_users WHERE username='wgbmgr'")
sql("INSERT INTO joom_users (name,username,email,password,block,sendEmail,registerDate,lastvisitDate,activation,params,lastResetTime,resetCount,requireReset) VALUES ('Mgr','wgbmgr','mgr@example.invalid','%s',0,0,NOW(),NOW(),'','{}',NOW(),0,0)" % pwh)
sql("INSERT INTO joom_user_usergroup_map (user_id,group_id) SELECT id,6 FROM joom_users WHERE username='wgbmgr'")
rules0 = sql("SELECT rules FROM joom_assets WHERE name='com_webgbooking'")
set_rules({})
mgr = login('wgbmgr', MGR_PW)
for v in ('schedule', 'exceptions', 'services'):
    st, _, b = raw(mgr, 'GET', V(v))
    check('E7 a manager with no right on the component: the %s page is refused (403)' % v, st == 403, st)
ON, OFF = {'6': 1}, {'6': 0}
CORE = {'core.manage': ON, 'core.create': ON, 'core.edit': ON, 'core.edit.state': ON, 'core.delete': ON}
NOCORE = {'core.manage': ON, 'core.create': OFF, 'core.edit': OFF, 'core.edit.state': OFF, 'core.delete': OFF}
# permissions of the product decide, not the rights of Joomla on the component: with every core right and none of ours nothing opens and nothing is written
for label, rules_ in (('every right of Joomla but none on hours and structure', CORE), ('only the right to see the agenda', dict(CORE, **{'webgbooking.agenda.view': ON}))):
    set_rules(rules_)
    mgr = login('wgbmgr', MGR_PW)
    for v in ('schedule', 'exceptions', 'services'):
        st, _, h = raw(mgr, 'GET', V(v, '&operator=%d' % ANNA))
        check('E8 %s: the %s page is refused (403), nothing of it shown' % (label, v), st == 403 and 'wgbScheduleTable' not in h and 'wgbServicesTable' not in h and 'wgbExceptionList' not in h, st)
    mt = (tokens(mgr.get(BASE + P + '&view=bookings')) or [''])[0]
    check('E8b (he has a valid token of his own)', len(mt) == 32)
    for name, fn in WRITES:
        st, hd, b = fn(mgr, mt)
        check('E13 %s: %s refused (403) even with a valid token, nothing changes' % (label, name), st == 403 and snap() == sn, st)
# the permission on the hours alone, with no right of Joomla to create or edit: hours and special days yes, services no
set_rules(dict(NOCORE, **{'webgbooking.schedule.own': ON}))
mgr = login('wgbmgr', MGR_PW)
h = mgr.get(V('schedule', '&operator=%d' % ANNA))
mt = (tokens(h) or [''])[0]
check('E14 permission on the hours: the hours page has the form to save', 'value="schedule.save"' in h and len(mt) == 32)
sn = snap()
st, _, b = G_SVC(mgr, mt)
check('E16 permission on the hours: the services (price and duration) are refused (403)', st == 403 and snap() == sn, st)
st, _, b = G_EXC(mgr, mt)
check('E15 permission on the hours: a special day can be created', st == 303 and sql("SELECT COUNT(*) FROM joom_webgbooking_exceptions WHERE date_from='%s' AND note IS NULL" % TUE) == '1', st)
sql("DELETE FROM joom_webgbooking_exceptions WHERE date_from='%s'" % TUE)
st, _, b = G_SCH(mgr, mt)
check('E18 permission on the hours: the hours can be saved', st == 303 and sql('SELECT COUNT(*) FROM joom_webgbooking_schedules WHERE operator_id=%d AND weekday=4' % ANNA) == '1', st)
st, _, b = G_EXD(mgr, mt)
check('E20 permission on the hours: a special day can be deleted', st == 303 and sql('SELECT COUNT(*) FROM joom_webgbooking_exceptions WHERE id=%d' % KEEP) == '0', st)
# the permission on the structure alone: the services yes, the hours of the people no
set_rules(dict(NOCORE, **{'webgbooking.structure': ON}))
mgr = login('wgbmgr', MGR_PW)
mt = (tokens(mgr.get(V('operators', '&layout=edit&id=%d' % ANNA))) or [''])[0]
sn = snap()
for name, fn in (('hours', G_SCH), ('exception create', G_EXC)):
    st, _, b = fn(mgr, mt)
    check('E17 permission on the structure only: %s refused (403), nothing changes' % name, len(mt) == 32 and st == 403 and snap() == sn, st)
set_rules(json.loads(rules0) if rules0.startswith('{') else {})
sql("DELETE FROM joom_user_usergroup_map WHERE user_id IN (SELECT id FROM joom_users WHERE username='wgbmgr')")
sql("DELETE FROM joom_users WHERE username='wgbmgr'")
# the licence
sql("DELETE FROM joom_webgbooking_exceptions WHERE note='keep'")
sql("INSERT INTO joom_webgbooking_exceptions (scope,scope_id,date_from,date_to,kind,note) VALUES ('site',NULL,'%s','%s','closed','keep')" % (MON, MON))
KEEP = int(sql("SELECT id FROM joom_webgbooking_exceptions WHERE note='keep'"))
sv_post(adm, tk, ANNA, {str(svc): {'on': '1', 'duration': '50'}})      # her own duration, used by E26
sch_post(adm, tk, ANNA, rows, use='0')
sn = snap()
G_EXD = lambda s, t: ex_post(s, t, KEEP, {}, action='exception.delete')
WRITES = (('hours', G_SCH), ('exception create', G_EXC), ('exception delete', G_EXD), ('services', G_SVC))
for label, c in (('expired', {'licence': {'studio': {'state': 'expired', 'pack': 'studio', 'expires': 1793000000}}}), ('unknown', {}),
                 ('grace (no tolerance)', {'licence': {'studio': {'state': 'grace', 'pack': 'studio', 'grace_until': 4102444800}}})):
    cfg_set(c)
    h1, h2, h3 = adm.get(V('schedule', '&operator=%d' % ANNA)), adm.get(V('exceptions')), adm.get(V('services', '&operator=%d' % ANNA))
    check('E21 licence %s: the three screens open read only with the notice (no Save, no Add)' % label, all('licence of WebG Booking Advance: Studio is not valid' in x for x in (h1, h2, h3)) and 'Save</button>' not in h1 + h3 and 'Add special day' not in h2)
    st, _, b = raw(adm, 'GET', V('exceptions', '&layout=edit&id=0'))
    check('E22 licence %s: the form for a new exception is not opened' % label, st in (302, 303))
    res = [fn(adm, tk) for _, fn in WRITES]
    check('E23 licence %s: every write with a valid token and every right is refused by the server (403), nothing changes' % label, all(r_[0] == 403 for r_ in res) and snap() == sn, [r_[0] for r_ in res])
cfg_set(VALID)
st, _, b = G_SCH(adm, tk)
check('E24 licence valid again: writing works again', st == 303 and sql('SELECT COUNT(*) FROM joom_webgbooking_schedules WHERE operator_id=%d AND weekday=4' % ANNA) == '1', st)
ext_enable('webgbooking', 'studio', False)
check('E25 Studio switched off: the three pages do not exist (404)', all(raw(adm, 'GET', V(v))[0] == 404 for v in ('schedule', 'exceptions', 'services')))
ext_enable('webgbooking', 'studio', True)
# the public booking does not notice a licence that is off: what was configured keeps working
cfg_set({})
THU = (datetime.date.fromisoformat(MON) + datetime.timedelta(days=3)).isoformat()
check('E26 licence off: the public booking keeps using the hours already configured (Anna: Thursday 09:00-10:00 with her own duration of 50 minutes, nothing on Monday)', slots(cfg, THU) == grid([(540, 600)], dur=50) and slots(cfg, MON) == [], (slots(cfg, THU)[:3], slots(cfg, MON)[:3]))
cfg_set(VALID)

# ------------------------------------------------------------------ F. escape
print('--- F. escape')
XSS = '<script>alert(1)</script>"onmouseover="alert(2)'
sql("UPDATE joom_webgbooking_operators SET title=%s WHERE id=%d" % (q(XSS), ANNA))
sql("UPDATE joom_webgbooking_locations SET title=%s WHERE id=%d" % (q('<img src=x onerror=alert(3)>'), LOC))
sql("UPDATE %s SET title=%s WHERE id=%d" % (TBL, q('<i>svc</i>"><script>alert(4)</script>'), svc))
sql("INSERT INTO joom_webgbooking_exceptions (scope,scope_id,date_from,date_to,kind,note,location_id) VALUES ('operator',%d,'%s','%s','closed',%s,%d)" % (ANNA, TUE, TUE, q('<b>n</b>"><svg onload=alert(5)>'), LOC))
sql("UPDATE joom_webgbooking_locations SET hours='%s' WHERE id=%d" % (json.dumps({'1': [[540, 600]]}), LOC))
sch_post(adm, tk, ANNA, [dict(weekday='1', start='09:00', end='12:00')], use='0')
for label, page in (('hours', adm.get(V('schedule', '&operator=%d' % ANNA))), ('services', adm.get(V('services', '&operator=%d' % ANNA))), ('exceptions list', adm.get(V('exceptions'))),
                    ('exception form', adm.get(V('exceptions', '&layout=edit&id=%s' % sql("SELECT MAX(id) FROM joom_webgbooking_exceptions"))))):
    bad = [s for s in ('<script>alert', '<img src=x', '<i>svc', '<svg onload', ' onmouseover="alert') if s in page]
    check('F1 %s: names, places, services and notes with markup are shown as text' % label, not bad, bad)
check('F2 the warning with the name of a place that has markup is escaped too', '&lt;img src=x onerror=alert(3)&gt;' in adm.get(V('schedule', '&operator=%d' % ANNA)))
h = adm.get(V('schedule', '&operator=%d' % ANNA))
check('F3 the picker link of an operator carries only a number', re.findall(r'href="[^"]*[?;]operator=([^"&]*)', h) and all(x.isdigit() for x in re.findall(r'href="[^"]*[?;]operator=([^"&]*)', h)))
st_, _, h = raw(adm, 'GET', V('schedule', '&operator=%s' % urllib.parse.quote('"><script>alert(9)</script>', safe='')))
check('F4 a hostile operator in the address (a script tag) is stopped by the .htaccess of Joomla (403) or read as a number: never a script in a page', st_ == 403 or ('<script>alert(9)' not in h and 'wgbScheduleTable' in h), (st_, re.sub(r'\s+', ' ', h[:200])))
st_, _, h = raw(adm, 'GET', V('schedule', '&operator=' + urllib.parse.quote("%d OR 1=1" % ANNA, safe='')))
check('F4b an operator with SQL in the address is read as a number: a page of the hours screen, no PHP error', st_ == 200 and 'wgb-studio-schedule' in h and not re.search(r'(?i)(fatal error|stack trace|uncaught)', h), (st_, re.sub(r'\s+', ' ', h[:200])))
h = adm.get(V('exceptions', '&layout=edit&id=%s' % urllib.parse.quote('"><script>alert(8)</script>')))
check('F5 a hostile id in the address of the form: no script, no PHP error', '<script>alert(8)' not in h and not SECRET_ERR.search(h))

# ------------------------------------------------------------------ G. the first operator with his own hours (S1-13)
print('--- G. first operator own hours')
for t in ('schedules', 'exceptions', 'service_operator'):
    sql('DELETE FROM joom_webgbooking_' + t)
sql('UPDATE joom_webgbooking_operators SET use_site_hours=1')
sql('UPDATE joom_webgbooking_locations SET hours=NULL, timezone=NULL')
sql('REPLACE INTO joom_webgbooking_service_operator (service_id,operator_id,visible,ordering) VALUES (%d,%d,1,0)' % (svc, DEF))
check('G0 the first operator alone, no rows, follows the site (as the 0.37.0): the grid of the site, nothing on Saturday', slots(cfg, MON) == SITE and slots(cfg, SAT) == [], slots(cfg, MON)[:3])
# own hours with no stretch: the first operator keeps the site (the others would be closed); the page says so
resp = sch_post(adm, tk, DEF, [dict(weekday='1', start='', end='')], use='0')
page = follow(adm, resp)
check('G1 own hours without a stretch for the first operator: saved, a warning that he follows the site, and the slots are the site grid', resp[0] == 303 and sql('SELECT use_site_hours FROM joom_webgbooking_operators WHERE id=%d' % DEF) == '0' and 'until you add one they follow the hours of the place' in page and slots(cfg, MON) == SITE, re.sub(r'\s+', ' ', page[page.find('Saved'):page.find('Saved') + 200]))
check('G1b the same page, shown again, keeps the warning', 'until you add one they follow the hours of the place' in adm.get(V('schedule', '&operator=%d' % DEF)))
rowsF = [dict(weekday='1', start='10:00', end='12:00'), dict(weekday='1', start='15:00', end='16:30'), dict(weekday='6', start='09:00', end='11:00')]
resp = sch_post(adm, tk, DEF, rowsF, use='0')
check('G2 own hours with stretches: stored for the first operator only (Anna untouched)', resp[0] == 303 and sql('SELECT COUNT(*) FROM joom_webgbooking_schedules WHERE operator_id=%d' % DEF) == '3' and sql('SELECT COUNT(*) FROM joom_webgbooking_schedules WHERE operator_id=%d' % ANNA) == '0')
check('G3 the public slots follow him: Monday = his two stretches, Saturday opens (his own Saturday), Tuesday nothing', slots(cfg, MON) == grid([(600, 720), (900, 990)]) and slots(cfg, SAT) == grid([(540, 660)]) and slots(cfg, TUE) == [], slots(cfg, MON))
h = adm.get(V('schedule', '&operator=%d' % DEF))
vals = re.findall(r'name="jform\[rows\]\[\d+\]\[(start|end)\]"[^>]*value="([^"]*)"', h)
check('G4 read back: the page shows his stored times, own hours selected', ('start', '10:00') in vals and ('end', '16:30') in vals and re.search(r'id="wgb_use_own" value="0" checked', h) is not None)
# the intersection with the place, as for the others
sql("UPDATE joom_webgbooking_locations SET hours='%s' WHERE id=%d" % (json.dumps({'1': [[660, 960]]}), LOC))
check('G5 cut to the opening hours of the place (Mon 11:00-16:00): his stretches 10-12 and 15-16:30 give 11-12 and 15-16', slots(cfg, MON) == grid([(660, 720), (900, 960)]), slots(cfg, MON))
page = adm.get(V('schedule', '&operator=%d' % DEF))
check('G6 the page warns about the stretch that goes out of the place (same sentences as for the others)', 'alert-warning' in page and 'Monday' in page)
sql('UPDATE joom_webgbooking_locations SET hours=NULL WHERE id=%d' % LOC)
# exceptions as today
resp = ex_post(adm, tk, 0, {'scope': 'operator', 'operator_id': str(DEF), 'date_from': MON, 'date_to': MON, 'start': '10:00', 'end': '11:00', 'kind': 'closed'})
check('G7 an exception of the first operator still works on top of his own hours', resp[0] == 303 and slots(cfg, MON) == grid([(660, 720), (900, 990)]), slots(cfg, MON))
sql('DELETE FROM joom_webgbooking_exceptions')
# back to the site
resp = sch_post(adm, tk, DEF, rowsF, use='1')
check('G8 back to "the hours of the site": the stretches stay but are not used, the grid of the site is back (Saturday closed)', resp[0] == 303 and sql('SELECT COUNT(*) FROM joom_webgbooking_schedules WHERE operator_id=%d' % DEF) == '3' and slots(cfg, MON) == SITE and slots(cfg, SAT) == [], slots(cfg, MON)[:3])
resp = sch_post(adm, tk, DEF, [dict(weekday='1', start='', end='')], use='1')
check('G9 saving "site" with no rows empties his stretches; the grid is the site', sql('SELECT COUNT(*) FROM joom_webgbooking_schedules WHERE operator_id=%d' % DEF) == '0' and slots(cfg, MON) == SITE)
# hostile POSTs on the first operator: same refusals as for the others, nothing changes
sn = snap()
for name, r_ in {'G10 time 25:00': [dict(weekday='1', start='25:00', end='26:00')], 'G11 end before start': [dict(weekday='1', start='12:00', end='10:00')], 'G12 weekday 7': [dict(weekday='7', start='09:00', end='10:00')],
                 'G13 time with SQL': [dict(weekday='1', start="9:00'; DROP TABLE joom_users;--", end='10:00')], 'G14 place that does not exist': [dict(weekday='1', start='09:00', end='10:00', location='999')],
                 'G15 101 stretches': [dict(weekday='1', start='09:00', end='09:30')] * 101}.items():
    resp = sch_post(adm, tk, DEF, r_, use='0')
    check('%s: refused, nothing changes, no PHP error page' % name, snap() == sn and resp[0] == 303 and not SECRET_ERR.search(resp[2]), (resp[0], resp[2][:150]))
resp = sch_post(adm, tk, DEF, rowsF, use='0', notoken=True)
check('G16 without the token: refused, nothing changes', snap() == sn and resp[0] in (303, 403), resp[0])
resp = sch_post(adm, tk, DEF, [dict(weekday='1', start='09:00', end='10:00', operator_id=str(ANNA))], use='0', extra={'jform[rows][1][operator_id]': str(ANNA)})
check('G17 a row that carries another operator id is saved for the operator of the form only', sql('SELECT COUNT(*) FROM joom_webgbooking_schedules WHERE operator_id=%d' % ANNA) == '0' and sql('SELECT COUNT(*) FROM joom_webgbooking_schedules WHERE operator_id=%d' % DEF) == '1')
sch_post(adm, tk, DEF, [dict(weekday='1', start='', end='')], use='1')
sql('UPDATE joom_webgbooking_operators SET use_site_hours=1')
sql('DELETE FROM joom_webgbooking_schedules')

# ------------------------------------------------------------------ J. clean up
reset_struct()
cfg_set({})
ext_enable('webgbooking', 'probe', False)
eid = sql("SELECT extension_id FROM joom_extensions WHERE type='plugin' AND folder='webgbooking' AND element='studio'")
out = jx('cd /var/www/html && php cli/joomla.php extension:remove %s --no-interaction 2>&1 | tail -2' % eid) if eid else ''
check('J0 Studio uninstalls cleanly', sql("SELECT COUNT(*) FROM joom_extensions WHERE folder='webgbooking' AND element='studio'") == '0', out)
check('J1 no PHP error in the Apache log during the whole run', php_errors() == err0, (err0, php_errors()))
print('RESULT pass=%d fail=%d' % (RES['pass'], RES['fail']))
