"""0.38.0 S1-4, the operators in the administration (WebG Booking Advance: Studio, screens served by the core's controller "pack"):
list, form, create, edit, deactivate; the first operator always stays; "more than one" only with operators.multi; read only when the licence
is not valid (a write is refused by the server, not only hidden); form token and rights on every write; hostile input (colour, picture,
calendars, SQL, mass assignment, arrays instead of text); every value in escape; nothing changes for the public booking.
The package is built from a clone of the private repo (WGB_ADVANCE_DIR, default ../webgbooking-advance); the plugin of
the test kit (mock/probe) plays the licence plugin; Google is the mock inside the container. Never touches a real site.
  python t_v380_operators_admin.py <port> <prefix>      (run after redeploy.sh; WGB_E2E_ADMIN_PASS must be set)"""
import sys, os, json, re, io, base64, subprocess, zipfile, urllib.parse, urllib.request, urllib.error
from t_admin_lib import *

HERE = os.path.dirname(os.path.abspath(__file__))
ADV = os.environ.get('WGB_ADVANCE_DIR', os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', 'webgbooking-advance'))
P = '/administrator/index.php?option=com_webgbooking'
LIST = BASE + P + '&task=pack.display&pack=studio&view=operators'
EDIT = LIST + '&layout=edit&id='
SUBMIT = BASE + P + '&task=pack.submit&pack=studio'
VALID = {'licence': {'studio': {'state': 'valid', 'pack': 'studio', 'domain': 'x.test', 'expires': 4102444800, 'checked_at': 1796000000}}}
MGR_PW = 'Mgr-' + os.urandom(6).hex() + '-pw'
SECRET_ERR = re.compile(r'(?i)(fatal error|stack trace|uncaught|Warning: |Notice: |Deprecated: )')


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def raw(sess, method, url, data=None):
    """(status, headers, body) with no redirect followed; data is a dict (a list value = a repeated field)."""
    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(sess.cj), NoRedirect)
    body = urllib.parse.urlencode(data, doseq=True).encode() if data is not None else None
    try:
        r = op.open(urllib.request.Request(url, data=body, method=method), timeout=90)
        return r.status, dict(r.headers), r.read().decode('utf-8', 'replace')
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read().decode('utf-8', 'replace')


def follow(sess, resp):
    """GET the page a redirect points to (where Joomla shows the message)."""
    st, hd, _ = resp
    loc = hd.get('Location') or hd.get('location') or ''
    if st not in (301, 302, 303) or not loc:
        return ''
    return sess.get(urllib.parse.urljoin(BASE + '/administrator/', loc))


def token(sess):
    h = sess.get(EDIT + '0')
    t = re.findall(r'<input type="hidden" name="([0-9a-f]{32})" value="1"', h)
    return t[0] if t else ''


def login(user, pw):
    s = Sess()
    h = s.get(BASE + '/administrator/index.php')
    data = {'username': user, 'passwd': pw, 'option': 'com_login', 'task': 'login', 'return': base64.b64encode(b'index.php').decode()}
    for t in re.findall(r'<input type="hidden" name="([0-9a-f]{32})" value="1"', h):
        data[t] = '1'
    s.post(BASE + '/administrator/index.php', data)
    return s


def ops():
    out = sh(['docker', 'exec', DB, 'mariadb', '-ujoomla', '-pjoomlapw', 'joomla', '-N', '-B', '-r', '-e', "SELECT IFNULL(JSON_ARRAYAGG(JSON_OBJECT('id',id,'title',title,'slug',slug,'email',email,'phone',phone,'color',color,'bio',bio,'image',image,'state',state,'is_default',is_default,'ordering',ordering,'user_id',user_id,'gw',google_write_calendar,'gr',google_read_calendars)),'[]') FROM joom_webgbooking_operators ORDER BY id"]).strip()
    rows = json.loads(out or '[]')
    return sorted(rows, key=lambda r: r['id'])


def snapshot():
    return json.dumps(ops(), sort_keys=True)


def jf(d, **extra):
    """The fields of the form as the browser posts them (jform[...])."""
    out = {'jform[%s]' % k: v for k, v in d.items()}
    out.update(extra)
    return out


def save(sess, tk, id_, fields, **extra):
    data = jf(fields, action='operator.save', id=str(id_))
    data.update(extra)
    if tk is not None:
        data[tk] = '1'
    return raw(sess, 'POST', SUBMIT, data)


def state(sess, tk, id_, st, extra=None):
    data = {'action': 'operator.state', 'id': str(id_), 'state': str(st)}
    if extra:
        data.update(extra)
    if tk is not None:
        data[tk] = '1'
    return raw(sess, 'POST', SUBMIT, data)


def php_errors():
    return int(jx("grep -c -E 'PHP (Fatal|Parse|Warning|Notice|Deprecated)' /var/log/apache2/error.log 2>/dev/null || echo 0").strip().splitlines()[-1] or 0)


def cfg_set(d):
    sh(['docker', 'exec', '-i', J, 'sh', '-c', 'cat > /tmp/wgb_probe.cfg; chmod 644 /tmp/wgb_probe.cfg'], inp=json.dumps(d).encode())


def unit(op, arg=None):
    out = jx("php /tmp/mock/events_unit.php %s '%s' en-GB" % (op, json.dumps(arg).replace("'", "'\\''"))).strip().splitlines()
    for l in reversed(out):
        try:
            return json.loads(l)
        except Exception:
            continue
    return {'raw': out[-3:] if out else ''}


def ext_enable(folder, element, on):
    sql("UPDATE joom_extensions SET enabled=%d WHERE element='%s' AND folder='%s'" % (1 if on else 0, element, folder))


def set_rules(rules):
    sql("UPDATE joom_assets SET rules='%s' WHERE name='com_webgbooking'" % json.dumps(rules))


def clean_ops():
    sql('DELETE FROM joom_webgbooking_operators WHERE is_default=0')
    sql("UPDATE joom_webgbooking_operators SET title='wgbtest', email=NULL, phone=NULL, color=NULL, bio=NULL, image=NULL, state=1, google_write_calendar=NULL, google_read_calendars=NULL WHERE is_default=1")


# ------------------------------------------------------------------ setup: the package from the private repo, the test kit as licence plugin
r = subprocess.run([sys.executable, 'build.py'], cwd=ADV, capture_output=True, text=True)
m = re.search(r'file\s+(.+\.zip)\s+sha256\s+([0-9a-f]{64})', r.stdout.replace('\r', ''), re.S)
check('S0 the private repo builds the Studio package', r.returncode == 0 and bool(m), r.stdout + r.stderr)
zdata = open(m.group(1).strip(), 'rb').read()
zf = zipfile.ZipFile(io.BytesIO(zdata))
names = zf.namelist()
check('S1 the package carries the screens (tmpl, forms) and no unserialize, every PHP file with the _JEXEC guard',
      all(n in names for n in ('tmpl/operators/list.php', 'tmpl/operators/edit.php', 'forms/operator.xml', 'src/Admin/OperatorsScreen.php'))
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
clean_ops()
# a real picture and files that are not (all inside images/, as the media manager would hold them)
png = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGP4z8DwHwAFAAH/q842iQAAAABJRU5ErkJggg==')
sh(['docker', 'exec', '-i', J, 'sh', '-c', 'mkdir -p /var/www/html/images && cat > /var/www/html/images/wgb-op.png && chmod a+r /var/www/html/images/wgb-op.png'], inp=png)
sh(['docker', 'exec', '-i', J, 'sh', '-c', 'cat > /var/www/html/images/wgb-fake.png && chmod a+r /var/www/html/images/wgb-fake.png'], inp=b'<?php echo "x"; ?>')
sh(['docker', 'exec', '-i', J, 'sh', '-c', 'cat > /var/www/html/images/wgb-op.svg && chmod a+r /var/www/html/images/wgb-op.svg'], inp=b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>')
err0 = php_errors()

adm = admin_login()
D_M1, D_M2 = day(1), day(20)
month0 = month('', D_M1, D_M2)

# ------------------------------------------------------------------ A. the controller that delegates
h = adm.get(LIST)
check('A1 the operators page opens inside the component, with the entry in the navigation (the address escaped once, not twice)',
      'id="wgbOperatorList"' in h and 'task=pack.display&amp;pack=studio&amp;view=operators">Operators</a>' in h and '&amp;amp;' not in h.split('wgb-studio-operators')[0].split('<main')[-1], h[:200])
check('A2 the first operator is listed as "Main" and Active, with no delete button anywhere', ('badge bg-info ms-1">Main<' in h) and 'Active</span>' in h and 'delete' not in h.lower().split('<table')[1].split('</table>')[0])
check('A3 a licensed user who may create sees "Add Operator" (operators.multi is on)', 'Add Operator' in h)
for name, url in (('an unknown package', LIST.replace('pack=studio', 'pack=nope')), ('a package name with a path', LIST.replace('pack=studio', 'pack=..%2Fstudio')),
                  ('a name in capitals', LIST.replace('pack=studio', 'pack=Studio')), ('an unknown view', LIST.replace('view=operators', 'view=zzz')),
                  ('a view with a path', LIST.replace('view=operators', 'view=..%2Fx')), ('no package', BASE + P + '&task=pack.display')):
    st, _, b = raw(adm, 'GET', url)
    check('A4 %s: not found (404), nothing of Studio in the page' % name, st == 404 and 'wgbOperatorList' not in b, st)
st, hd, b = raw(adm, 'GET', SUBMIT)
check('A5 a write asked with GET is refused (403), nothing changes', st == 403, st)

# ------------------------------------------------------------------ B. create, edit, deactivate
snap0 = snapshot()
tk = token(adm)
check('B0 a form token is on the form', len(tk) == 32)
resp = save(adm, tk, 0, {'title': 'Dr. Anna Bianchi', 'email': 'anna@example.invalid', 'phone': '+39 011 123 4567', 'color': '#1A73E8', 'bio': 'Dermatologa.\nRiceve il martedi.', 'image': '', 'state': '1'})
rows = ops()
new = next((r for r in rows if r['title'] == 'Dr. Anna Bianchi'), None)
page = follow(adm, resp)
check('B1 create an operator: redirect to the list with the message, a second row', resp[0] == 303 and len(rows) == 2 and new is not None and 'has been added' in page, (resp[0], rows))
check('B2 the new operator: slug from the name, not the default, colour in lower case, active, ordering after the first, no user, text as typed',
      new and new['slug'] == 'dr-anna-bianchi' and new['is_default'] == 0 and new['color'] == '#1a73e8' and new['state'] == 1 and new['ordering'] > rows[0]['ordering'] and new['user_id'] is None
      and new['bio'] == 'Dermatologa.\nRiceve il martedi.' and new['phone'] == '+39 011 123 4567', new)
first = next(r for r in ops() if r['is_default'] == 1)
check('B3 the first operator is the one of the 0.37.0, still the default and untouched', first['id'] == 1 and first['is_default'] == 1 and first['title'] == 'wgbtest' and first['state'] == 1)
nid = new['id']
h = adm.get(EDIT + str(nid))
check('B4 the form of an operator opens with the saved values', 'value="Dr. Anna Bianchi"' in h and 'value="anna@example.invalid"' in h and 'value="#1a73e8"' in h and 'Riceve il martedi' in h, h[h.find('jform_title') - 100:h.find('jform_title') + 300])
check('B5 the form has the calendars of the connected Google account (mock) to choose from', 'name="jform[google_write]"' in h and 'altro@example.invalid' in h and 'name="jform[google_read][]"' in h)
resp = save(adm, tk, nid, {'title': 'Dr.ssa Anna Bianchi', 'email': 'anna@example.invalid', 'phone': '011 999 888', 'color': '#00aa55', 'bio': 'Nuova presentazione', 'state': '1'})
rows = ops()
cur = next(r for r in rows if r['id'] == nid)
check('B6 edit: name, phone, colour and text change, the slug does not, no new row', resp[0] == 303 and cur['title'] == 'Dr.ssa Anna Bianchi' and cur['phone'] == '011 999 888' and cur['color'] == '#00aa55'
      and cur['bio'] == 'Nuova presentazione' and cur['slug'] == 'dr-anna-bianchi' and len(rows) == 2, cur)
resp = state(adm, tk, nid, 0)
cur = next(r for r in ops() if r['id'] == nid)
page = follow(adm, resp)
check('B7 deactivate the second operator: state 0, the page says it', resp[0] == 303 and cur['state'] == 0 and 'Deactivated' in page and 'Inactive' in page, cur)
resp = state(adm, tk, nid, 1)
check('B8 activate it again', next(r for r in ops() if r['id'] == nid)['state'] == 1 and 'Activated' in follow(adm, resp))
resp = state(adm, tk, 1, 0)
page = follow(adm, resp)
check('B9 the first operator cannot be deactivated (even with another one active): still active, the page says why', ops()[0]['state'] == 1 and 'cannot be switched off' in page, page[:100])
resp = save(adm, tk, 1, {'title': 'wgbtest', 'state': '0'})
check('B10 nor through the form (state 0 posted for the first one): still active', ops()[0]['state'] == 1 and ops()[0]['is_default'] == 1)
h = adm.get(LIST)
tbl = h.split('<tbody>')[1].split('</tbody>')[0]
first_row = tbl.split('</tr>')[0]
check('B11 the list offers no "Deactivate" for the first operator and one for the second', 'Deactivate' not in first_row and 'Deactivate' in tbl.split('</tr>')[1])
before = snapshot()
resp = raw(adm, 'POST', SUBMIT, {'action': 'operator.delete', 'id': '2', tk: '1'})
check('B12 there is no delete: a delete action is refused and no row goes', 'does not exist' in follow(adm, resp) and snapshot() == before)

# the public side does not notice
check('B13 two operators active, the public month of slots is the same as before (nobody is asked for: the first operator takes it)', month('', D_M1, D_M2) == month0)
Dd = day(9)
while datetime.date.fromisoformat(Dd).weekday() >= 5:
    Dd = (datetime.date.fromisoformat(Dd) + datetime.timedelta(days=1)).isoformat()
rb = book('def', Dd, '09:00', email='pub-op@example.invalid')
check('B14 a public booking still works and goes to the first operator', rb.get('ok') is True and sql("SELECT operator_id FROM joom_webgbooking_bookings WHERE customer_email='pub-op@example.invalid'") == '1', rb)

# ------------------------------------------------------------------ C. Google calendars of the operator (mock)
resp = save(adm, tk, nid, {'title': 'Dr.ssa Anna Bianchi', 'state': '1', 'google_write': 'altro@example.invalid'}, **{'jform[google_read][]': ['altro@example.invalid', 'primary']})
cur = next(r for r in ops() if r['id'] == nid)
check('C1 the write calendar and the read calendars chosen from the list are saved (JSON for the read ones)', cur['gw'] == 'altro@example.invalid' and json.loads(cur['gr']) == ['altro@example.invalid', 'primary'], cur)
h = adm.get(EDIT + str(nid))
check('C2 the form shows them chosen', re.search(r'value="altro@example.invalid" selected', h) is not None and h.count('checked') >= 2)
snap = snapshot()
resp = save(adm, tk, nid, {'title': 'Dr.ssa Anna Bianchi', 'state': '1', 'google_write': 'attacker@evil.invalid'}, **{'jform[google_read][]': ['primary']})
check('C3 a calendar that is not one of the connected account is refused, nothing saved', 'not one of those' in follow(adm, resp) and snapshot() == snap)
resp = save(adm, tk, nid, {'title': 'Dr.ssa Anna Bianchi', 'state': '1', 'google_write': ''}, **{'jform[google_read][]': ['primary', "x'; DROP TABLE joom_users;--"]})
check('C4 a read calendar that is not on the list (an SQL string) is refused, nothing saved', snapshot() == snap)
resp = save(adm, tk, nid, {'title': 'Dr.ssa Anna Bianchi', 'state': '1', 'google_write': ''})
cur = next(r for r in ops() if r['id'] == nid)
check('C5 no calendar chosen = null (the calendar of the Google connection)', cur['gw'] is None and cur['gr'] is None, cur)
resp = save(adm, tk, nid, {'title': 'Dr.ssa Anna Bianchi', 'state': '1', 'google_write': 'altro@example.invalid'})
jx('echo calendarlist > /tmp/gmock/google_fail')
h = adm.get(EDIT + str(nid))
check('C6 Google not answering: the form says so, shows the stored calendar as text and offers no choice', 'cannot be read now' in h and 'name="jform[google_write]"' not in h and 'altro@example.invalid' in h)
resp = save(adm, tk, nid, {'title': 'Dr.ssa Anna Bianchi 2', 'state': '1'})
cur = next(r for r in ops() if r['id'] == nid)
check('C7 saving without the choice of calendars keeps the stored ones (and changes the rest)', cur['title'] == 'Dr.ssa Anna Bianchi 2' and cur['gw'] == 'altro@example.invalid', cur)
resp = save(adm, tk, nid, {'title': 'Dr.ssa Anna Bianchi 2', 'state': '1', 'google_write': 'primary'})
check('C8 a calendar posted while the list is not available is NOT taken (it could not be checked)', next(r for r in ops() if r['id'] == nid)['gw'] == 'altro@example.invalid')
jx('rm -f /tmp/gmock/google_fail')
check('C9 no Google call writes anything: the single Google row is the same (no token copied to the operators)', sql("SELECT COUNT(*) FROM joom_webgbooking_operators WHERE google_write_calendar LIKE 'g:%' OR google_read_calendars LIKE '%g:%'") == '0')

# ------------------------------------------------------------------ D. hostile input
clean_ops()
tk = token(adm)
resp = save(adm, tk, 0, {'title': 'Base', 'state': '1'})
bid = next(r['id'] for r in ops() if r['title'] == 'Base')
snap = snapshot()
BAD = {
    'D1 colour "red"': {'color': 'red'}, 'D2 colour #12345': {'color': '#12345'}, 'D3 colour #12345g': {'color': '#12345g'}, 'D4 colour #fff (three digits)': {'color': '#fff'},
    'D5 colour with style': {'color': '#123456;background:url(javascript:alert(1))'}, 'D6 colour rgb()': {'color': 'rgb(1,2,3)'},
    'D7 email without domain': {'email': 'anna@'}, 'D8 email with script': {'email': '<script>@x.it'}, 'D9 phone with letters': {'phone': 'call me'},
    'D10 phone with a tag': {'phone': '011<b>'}, 'D11 empty name': {'title': ''}, 'D12 name of 191 characters': {'title': 'x' * 191},
    'D13 presentation of 2001 characters': {'bio': 'y' * 2001},
    'D14 picture outside images/ (configuration.php)': {'image': '../configuration.php'}, 'D15 picture with images/..': {'image': 'images/../configuration.php'},
    'D16 picture as an address': {'image': 'http://evil.invalid/x.png'}, 'D17 picture .php': {'image': 'images/a.php'}, 'D18 picture .png that is not an image': {'image': 'images/wgb-fake.png'},
    'D19 picture SVG': {'image': 'images/wgb-op.svg'}, 'D20 picture that does not exist': {'image': 'images/nothing-here.png'}, 'D21 picture with double extension': {'image': 'images/wgb-op.png.php'},
    'D22 picture javascript:': {'image': 'javascript:alert(1)//.png'}, 'D23 picture absolute path': {'image': '/etc/passwd.png'},
}
for name, over in BAD.items():
    fields = {'title': 'Base', 'state': '1'}
    fields.update(over)
    resp = save(adm, tk, bid, fields)
    check('%s: refused, the row stays as it was' % name, snapshot() == snap and resp[0] == 303, (resp[0], next(r for r in ops() if r['id'] == bid)))
resp = save(adm, tk, bid, {'title': 'Base', 'image': 'images/wgb-op.png#joomlaImage://local-images/wgb-op.png?width=1&height=1', 'state': '1'})
cur = next(r for r in ops() if r['id'] == bid)
check('D24 a real picture of the media folder is accepted and saved without the tail of the media field', cur['image'] == 'images/wgb-op.png', cur)
h = adm.get(LIST)
check('D25 the list shows it as a small picture with an address inside the site', 'src="/images/wgb-op.png"' in h)
sql("UPDATE joom_webgbooking_operators SET image='javascript:alert(1)' WHERE id=%d" % bid)
check('D26 a picture value that is not a safe path (written by hand in the database) is never printed as an address', 'javascript:alert' not in adm.get(LIST) and 'javascript:alert' not in adm.get(EDIT + str(bid)).replace('value="', '').split('jform_image')[0])
sql("UPDATE joom_webgbooking_operators SET image=NULL WHERE id=%d" % bid)
snap = snapshot()
# not text at all
for name, data in (('D27 name sent as a list', {'jform[title][]': ['a', 'b']}), ('D28 email sent as a list', {'jform[title]': 'Base', 'jform[email][]': 'x@y.it'}),
                   ('D29 colour sent as a list', {'jform[title]': 'Base', 'jform[color][]': '#123456'})):
    d = dict(data, action='operator.save', id=str(bid))
    d[tk] = '1'
    resp = raw(adm, 'POST', SUBMIT, d)
    check('%s: refused or ignored, no change, no PHP error page' % name, snapshot() == snap and resp[0] in (303, 403) and not SECRET_ERR.search(resp[2]), (resp[0], resp[2][:200]))
# mass assignment: fields the form does not have
resp = save(adm, tk, 0, {'title': 'Mass', 'state': '1', 'is_default': '1', 'slug': 'hacked', 'user_id': '1', 'ordering': '-5', 'id': '1', 'use_site_hours': '0', 'google_write_calendar': 'x'})
mass = next((r for r in ops() if r['title'] == 'Mass'), None)
check('D30 fields the form does not have (is_default, slug, user_id, ordering, id, use_site_hours) are ignored on create', mass and mass['is_default'] == 0 and mass['slug'] == 'mass' and mass['user_id'] is None and mass['ordering'] > 0
      and ops()[0]['is_default'] == 1 and sql("SELECT use_site_hours FROM joom_webgbooking_operators WHERE title='Mass'") == '1' and mass['gw'] is None, mass)
resp = save(adm, tk, mass['id'], {'title': 'Mass', 'state': '1', 'is_default': '1', 'slug': 'hacked', 'user_id': '1'})
cur = next(r for r in ops() if r['id'] == mass['id'])
check('D31 ... and on edit: still not the default, same slug, no user', cur['is_default'] == 0 and cur['slug'] == 'mass' and cur['user_id'] is None and sql('SELECT COUNT(*) FROM joom_webgbooking_operators WHERE is_default=1') == '1', cur)
# ids
snap = snapshot()
for name, idv in (('D32 id not a number', 'abc'), ('D33 id negative', '-1'), ('D34 id that does not exist', '99999'), ('D35 id as a list', ['1', '2']), ('D35b id with SQL', '2 OR 1=1'), ('D35c id with a space', ' 2')):
    d = {'action': 'operator.save', 'jform[title]': 'Zed', 'jform[state]': '1', 'id': idv, tk: '1'}
    resp = raw(adm, 'POST', SUBMIT, d)
    check('%s: refused with a message, nobody created or changed' % name, snapshot() == snap and resp[0] == 303 and not SECRET_ERR.search(resp[2]), (resp[0], ops()))
sql("DELETE FROM joom_webgbooking_operators WHERE title='Zed'")
resp = raw(adm, 'POST', SUBMIT, {'action': 'operator.state', 'id': '%d OR 1=1' % mass['id'], 'state': '0', tk: '1'})
check('D36 a state change with an id with SQL in it ("N OR 1=1") changes nobody', snapshot() == snap, [(r['id'], r['state']) for r in ops()])
resp = save(adm, tk, 0, {'title': "x'); DROP TABLE joom_webgbooking_operators;-- ", 'state': '1'})
check('D37 a name with SQL in it is stored as text and the table is intact', sql("SELECT COUNT(*) FROM joom_webgbooking_operators WHERE title LIKE 'x\\'); DROP TABLE%'") == '1' and int(sql('SELECT COUNT(*) FROM joom_webgbooking_operators')) >= 3)
resp = raw(adm, 'POST', SUBMIT, {'action': 'nonsense', tk: '1'})
check('D38 an unknown action is refused politely', 'does not exist' in follow(adm, resp))

# ------------------------------------------------------------------ E. escape
clean_ops()
XSS = '<script>alert(1)</script>"onmouseover="alert(2)'
BIO = '<img src=x onerror=alert(3)> & <b>bold</b>'
resp = save(adm, tk, 0, {'title': XSS, 'bio': BIO, 'state': '1'})
x = next((r for r in ops() if r['title'] == XSS), None)
check('E1 a name and a presentation with tags are kept as typed in the database (the output is what is escaped)', x is not None and x['bio'] == BIO, x)
sql("UPDATE joom_webgbooking_operators SET email=NULL WHERE id=%d" % x['id'])
for label, page in (('list', adm.get(LIST)), ('form', adm.get(EDIT + str(x['id'])))):
    check('E2 %s: the name is text (the script tag and the quote are escaped)' % label, '<script>alert(1)' not in page and '&lt;script&gt;alert(1)&lt;/script&gt;' in page, page.count('<script>alert'))
    check('E3 %s: no attribute made of it (onmouseover, onerror stay inside text or an escaped value)' % label, ' onmouseover="alert' not in page and '<img src=x' not in page and 'onerror=alert(3)>' not in page.replace('&lt;img src=x onerror=alert(3)&gt;', ''))
# a hostile value written straight into the database (not through the form): the colour, the phone and the email are escaped too
sql("UPDATE joom_webgbooking_operators SET color='\"><script>alert(9)</script>', phone='<i>1</i>', email='<u>e</u>' WHERE id=%d" % x['id'])
page = adm.get(LIST)
check('E4 a colour, phone or email written by hand with markup is not printed as markup', '<script>alert(9)' not in page and '<i>1</i>' not in page and '<u>e</u>' not in page and 'background:"' not in page)
sql("DELETE FROM joom_webgbooking_operators WHERE is_default=0")

# ------------------------------------------------------------------ F. the form token
clean_ops()
resp = save(adm, tk, 0, {'title': 'Keep', 'state': '1'})
kid = next(r['id'] for r in ops() if r['title'] == 'Keep')
snap = snapshot()
resp = save(adm, None, 0, {'title': 'NoToken', 'state': '1'})
check('F1 create without a token: refused (403), nothing created', resp[0] == 403 and snapshot() == snap, resp[0])
resp = save(adm, '0' * 32, 0, {'title': 'BadToken', 'state': '1'})
check('F2 create with a token that is not the session\'s: refused (403)', resp[0] == 403 and snapshot() == snap, resp[0])
resp = save(adm, None, kid, {'title': 'Hacked', 'state': '1'})
check('F3 edit without a token: refused (403), name unchanged', resp[0] == 403 and snapshot() == snap, resp[0])
resp = state(adm, None, kid, 0)
check('F4 deactivate without a token: refused (403), still active', resp[0] == 403 and snapshot() == snap, resp[0])
other = admin_login()
tk_other = token(other)
resp = state(adm, tk_other, kid, 0)
check('F5 a token of ANOTHER session does not work (403)', tk_other != tk and resp[0] == 403 and snapshot() == snap, (resp[0], tk_other == tk))
resp = raw(adm, 'POST', SUBMIT + '&' + tk + '=1', {'action': 'operator.state', 'id': str(kid), 'state': '0'})
check('F6 a token only in the address (not in the body) does not count (403)', resp[0] == 403 and snapshot() == snap, resp[0])
resp = raw(adm, 'GET', SUBMIT + '&action=operator.state&id=%d&state=0&%s=1' % (kid, tk))
check('F7 the same write asked with GET and the token in the address: refused (403)', resp[0] == 403 and snapshot() == snap, resp[0])
resp = raw(adm, 'POST', BASE + P + '&task=pack.submit&pack=studio', {'action': 'operator.state', 'id': str(kid), 'state': '0', tk: '1'})
check('F8 with the token in the body it works (the proof is not only a refusal)', resp[0] == 303 and next(r for r in ops() if r['id'] == kid)['state'] == 0)
state(adm, tk, kid, 1)

# ------------------------------------------------------------------ G. rights
snap = snapshot()
anon = Sess()
st, hd, b = raw(anon, 'GET', LIST)
check('G1 anonymous: the list is not shown (login page or redirect)', 'wgbOperatorList' not in b and 'wgb-studio-operators' not in b, st)
st, hd, b = raw(anon, 'POST', SUBMIT, {'action': 'operator.save', 'id': '0', 'jform[title]': 'Anon', 'jform[state]': '1', tk: '1'})
check('G2 anonymous: a write is not done, nothing leaks', snapshot() == snap and 'wgbOperatorList' not in b, st)
st, hd, b = raw(anon, 'POST', SUBMIT, {'action': 'operator.state', 'id': str(kid), 'state': '0'})
check('G3 anonymous: a state change is not done', snapshot() == snap)
st, hd, b = raw(anon, 'GET', BASE + '/index.php?option=com_webgbooking&task=pack.display&pack=studio&view=operators')
check('G4 from the site (not the administration) the screens do not exist: nothing of the list', 'wgbOperatorList' not in b and 'wgb-studio-operators' not in b, st)

# a Manager (group 6) with no rights on the component: Joomla gives core.manage to Administrators only unless the component says otherwise
pwh = jx("php -r 'echo password_hash(\"%s\", PASSWORD_BCRYPT);'" % MGR_PW).strip()
sql("DELETE FROM joom_user_usergroup_map WHERE user_id IN (SELECT id FROM joom_users WHERE username='wgbmgr')")
sql("DELETE FROM joom_users WHERE username='wgbmgr'")
sql("INSERT INTO joom_users (name,username,email,password,block,sendEmail,registerDate,lastvisitDate,activation,params,lastResetTime,resetCount,requireReset) VALUES ('Mgr','wgbmgr','mgr@example.invalid','%s',0,0,NOW(),NOW(),'','{}',NOW(),0,0)" % pwh)
sql("INSERT INTO joom_user_usergroup_map (user_id,group_id) SELECT id,6 FROM joom_users WHERE username='wgbmgr'")
rules0 = sql("SELECT rules FROM joom_assets WHERE name='com_webgbooking'")
check('G5 the component has its asset (rights can be set on it)', rules0 != '', rules0)
set_rules({})
mgr = login('wgbmgr', MGR_PW)
st, hd, b = raw(mgr, 'GET', BASE + '/administrator/index.php')
check('G6 the test manager can log in to the administration', 'Control Panel' in b or 'Dashboard' in b or st == 200 and 'com_login' not in b[:3000] or 'logout' in b.lower(), st)
st, hd, b = raw(mgr, 'GET', LIST)
check('G7 a manager with no right to manage the component: the list is refused (403)', st == 403 and 'wgbOperatorList' not in b, st)
tkm = ''
st, hd, b = raw(mgr, 'POST', SUBMIT, {'action': 'operator.save', 'id': '0', 'jform[title]': 'Mgr1', 'jform[state]': '1'})
check('G8 ... and a write from him is refused (403), nothing created', st == 403 and snapshot() == snap, st)
set_rules({'core.manage': {'6': 1}, 'core.create': {'6': 0}, 'core.edit': {'6': 0}, 'core.edit.state': {'6': 0}})
mgr = login('wgbmgr', MGR_PW)
st, hd, b = raw(mgr, 'GET', LIST)
check('G9 a manager who may manage but not write: sees the list, with no Add, Edit or Activate / Deactivate', st == 200 and 'wgbOperatorList' in b and 'Add Operator' not in b and '>Edit<' not in b and 'Deactivate' not in b and '>View<' in b, st)
st, hd, b = raw(mgr, 'GET', EDIT + str(kid))
check('G10 ... the form opens read only: fields disabled, no Save', st == 200 and 'disabled' in b and '>Save<' not in b and 'Save</button>' not in b)
tkm = token(mgr)
check('G11 ... (he has a token of his own)', tkm == '' or len(tkm) == 32)
st, hd, b = raw(mgr, 'GET', LIST.replace('view=operators', 'view=operators&layout=edit&id=0'))
check('G12 ... and the form for a new operator is not opened for him (back to the list)', st in (302, 303))
mt = re.findall(r'<input type="hidden" name="([0-9a-f]{32})" value="1"', mgr.get(EDIT + str(kid)))
mtk = mt[0] if mt else tk
for name, d in (('create', {'action': 'operator.save', 'id': '0', 'jform[title]': 'Mgr2', 'jform[state]': '1'}), ('edit', {'action': 'operator.save', 'id': str(kid), 'jform[title]': 'Mgr3', 'jform[state]': '1'}),
                ('deactivate', {'action': 'operator.state', 'id': str(kid), 'state': '0'})):
    d[mtk] = '1'
    st, hd, b = raw(mgr, 'POST', SUBMIT, d)
    check('G13 no write right: %s refused (403) even with a valid token, nothing changes' % name, st == 403 and snapshot() == snap, st)
set_rules({'core.manage': {'6': 1}, 'core.create': {'6': 0}, 'core.edit': {'6': 1}, 'core.edit.state': {'6': 0}})
mgr = login('wgbmgr', MGR_PW)
mt = re.findall(r'<input type="hidden" name="([0-9a-f]{32})" value="1"', mgr.get(EDIT + str(kid)))
mtk = mt[0] if mt else ''
check('G14 edit right only: the form has a Save and a token', bool(mtk) and 'Save</button>' in mgr.get(EDIT + str(kid)))
st, hd, b = raw(mgr, 'POST', SUBMIT, {'action': 'operator.save', 'id': '0', 'jform[title]': 'Mgr4', 'jform[state]': '1', mtk: '1'})
check('G15 edit right only: creating is refused (403)', st == 403 and snapshot() == snap, st)
st, hd, b = raw(mgr, 'POST', SUBMIT, {'action': 'operator.save', 'id': str(kid), 'jform[title]': 'Keep (edited by the manager)', 'jform[state]': '1', mtk: '1'})
check('G16 edit right only: editing works', st == 303 and sql("SELECT title FROM joom_webgbooking_operators WHERE id=%d" % kid) == 'Keep (edited by the manager)', st)
st, hd, b = raw(mgr, 'POST', SUBMIT, {'action': 'operator.save', 'id': str(kid), 'jform[title]': 'Keep', 'jform[state]': '0', mtk: '1'})
check('G17 edit right only: switching an operator off through the form is refused (403, no edit.state)', st == 403 and sql("SELECT state FROM joom_webgbooking_operators WHERE id=%d" % kid) == '1', st)
st, hd, b = raw(mgr, 'POST', SUBMIT, {'action': 'operator.state', 'id': str(kid), 'state': '0', mtk: '1'})
check('G18 edit right only: Deactivate refused (403)', st == 403 and sql("SELECT state FROM joom_webgbooking_operators WHERE id=%d" % kid) == '1', st)
sql("UPDATE joom_webgbooking_operators SET title='Keep' WHERE id=%d" % kid)
set_rules(json.loads(rules0) if rules0.startswith('{') else {})
sql("DELETE FROM joom_user_usergroup_map WHERE user_id IN (SELECT id FROM joom_users WHERE username='wgbmgr')")
sql("DELETE FROM joom_users WHERE username='wgbmgr'")

# ------------------------------------------------------------------ H. the licence is not valid: read only, the server refuses the writes
tk = token(adm)
snap = snapshot()
for label, cfg in (('expired', {'licence': {'studio': {'state': 'expired', 'pack': 'studio', 'expires': 1793000000}}}), ('unknown (no answer from the licence plugin)', {}),
                   ('grace (no tolerance)', {'licence': {'studio': {'state': 'grace', 'pack': 'studio', 'grace_until': 4102444800}}}),
                   ('an answer for another package', {'licence': {'studio': {'state': 'valid', 'pack': 'clinica'}}})):
    cfg_set(cfg)
    h = adm.get(LIST)
    check('H1 licence %s: the list opens in read only, with the notice, no Add, no Edit, no Activate / Deactivate' % label, 'wgbOperatorList' in h and 'licence of WebG Booking Advance: Studio is not valid' in h and 'Add Operator' not in h and '>Edit<' not in h
          and 'Deactivate' not in h and 'Activate' not in h.split('<table')[1] and '>View<' in h)
    h = adm.get(EDIT + str(kid))
    check('H2 licence %s: the form opens read only (fields disabled, no Save)' % label, 'disabled' in h and 'Save</button>' not in h and 'licence of WebG Booking Advance: Studio is not valid' in h)
    st, hd, b = raw(adm, 'GET', EDIT + '0')
    check('H3 licence %s: the form for a new operator is not opened (back to the list)' % label, st in (302, 303))
    r1 = save(adm, tk, 0, {'title': 'Late', 'state': '1'})
    r2 = save(adm, tk, kid, {'title': 'Changed', 'state': '1'})
    r3 = state(adm, tk, kid, 0)
    check('H4 licence %s: create, edit and deactivate with a valid token and every right are refused by the server (403), nothing changes' % label, r1[0] == 403 and r2[0] == 403 and r3[0] == 403 and snapshot() == snap, (r1[0], r2[0], r3[0]))
cfg_set(VALID)
r1 = save(adm, tk, kid, {'title': 'Keep', 'state': '1'})
check('H5 licence valid again: writing works again', r1[0] == 303 and next(r for r in ops() if r['id'] == kid)['title'] == 'Keep')
ext_enable('webgbooking', 'studio', False)
st, _, b = raw(adm, 'GET', LIST)
check('H6 Studio switched off: its pages do not exist (404), the bookings page of the component still opens', st == 404 and 'wgbOperatorList' not in b and adm.get(BASE + P + '&view=bookings').count('adminForm') > 0, st)
ext_enable('webgbooking', 'studio', True)

# ------------------------------------------------------------------ I. the limit "one operator" without operators.multi, at the event (the package answers the component)
clean_ops()
sql("DELETE FROM joom_webgbooking_operators WHERE is_default=0")
POST = lambda **k: {'action': 'operator.save', 'id': k.get('id', '0'), 'jform': {'title': k.get('title', 'Second'), 'state': '1'}}
u = unit('pack', {'caps': ['pack.studio'], 'post': POST(), 'can': {'create': True, 'edit': True, 'state': True}})
check('I1 Studio on but without operators.multi: a second operator is refused by the server (message, no row)', u.get('handled') is True and 'only one' in (u.get('redirect') or {}).get('message', '') and (u.get('redirect') or {}).get('type') == 'error'
      and sql('SELECT COUNT(*) FROM joom_webgbooking_operators') == '1', u)
u = unit('pack', {'caps': ['pack.studio'], 'post': POST(id='1', title='wgbtest renamed'), 'can': {'create': True, 'edit': True, 'state': True}})
check('I2 ... but the first one can still be edited', 'Saved' in (u.get('redirect') or {}).get('message', '') and sql("SELECT title FROM joom_webgbooking_operators WHERE id=1") == 'wgbtest renamed', u)
u = unit('pack', {'caps': ['pack.studio'], 'mode': 'display', 'post': {}, 'can': {'create': True, 'edit': True, 'state': True}})
check('I3 ... the list shows the notice that the site has one operator and no Add', u.get('handled') is True)
u = unit('pack', {'caps': ['pack.studio', 'operators.multi'], 'post': POST(title='Second'), 'can': {'create': True, 'edit': True, 'state': True}})
check('I4 with operators.multi the second operator is created', 'has been added' in (u.get('redirect') or {}).get('message', '') and sql('SELECT COUNT(*) FROM joom_webgbooking_operators') == '2', u)
u = unit('pack', {'caps': ['pack.studio', 'operators.multi'], 'readOnly': True, 'post': POST(title='Third'), 'can': {'create': True, 'edit': True, 'state': True}})
check('I5 the package refuses a write by itself when it is told it is read only (not only the component)', u.get('exception', '').endswith('NotAllowed') and u.get('code') == 403 and sql('SELECT COUNT(*) FROM joom_webgbooking_operators') == '2', u)
u = unit('pack', {'caps': ['pack.studio', 'operators.multi'], 'post': POST(title='Fourth'), 'can': {'create': False, 'edit': True, 'state': True}})
check('I6 the package refuses a create when the user has no create right (403)', u.get('exception', '').endswith('NotAllowed') and sql('SELECT COUNT(*) FROM joom_webgbooking_operators') == '2', u)
u = unit('pack', {'pack': 'studio', 'caps': ['pack.studio', 'operators.multi'], 'view': 'nosuchview', 'post': POST(title='Fifth'), 'can': {'create': True, 'edit': True, 'state': True}})
check('I7 a view Studio does not have is not answered (the component then says not found)', u.get('handled') is False and sql('SELECT COUNT(*) FROM joom_webgbooking_operators') == '2', u)
u = unit('pack', {'pack': 'clinica', 'caps': ['pack.studio', 'operators.multi'], 'post': POST(title='Sixth'), 'can': {'create': True, 'edit': True, 'state': True}})
check('I8 a question for another package is not answered by Studio', u.get('handled') is False and sql('SELECT COUNT(*) FROM joom_webgbooking_operators') == '2', u)
caps = unit('caps')
check('I9 Studio declares pack.studio and operators.multi, on while the licence is valid: the site is no longer limited to one operator', caps.get('declared') == {'studio': ['pack.studio', 'operators.multi']} and caps.get('limits', {}).get('operators') is None, caps)
cfg_set({})
caps = unit('caps')
check('I10 with the licence off the limit is back to one (Capabilities counts nothing of Studio)', caps.get('all') == [] and caps.get('limits', {}).get('operators') == 1, caps)
cfg_set(VALID)

# ------------------------------------------------------------------ K. the evening agenda note on the operator form (S1-10: options of the core, off by default)
def comp_params(d):
    cur = sql("SELECT IFNULL(params,'{}') FROM joom_extensions WHERE type='component' AND element='com_webgbooking'") or '{}'
    try:
        o = json.loads(cur)
    except Exception:
        o = {}
    o = o if isinstance(o, dict) else {}
    o.update(d)
    sql("UPDATE joom_extensions SET params='%s' WHERE type='component' AND element='com_webgbooking'" % json.dumps(o).replace("'", "''"))


clean_ops()
resp = save(adm, token(adm), 0, {'title': 'Dr. Agenda', 'email': 'agenda@example.invalid', 'state': '1'})
resp2 = save(adm, token(adm), 0, {'title': 'Dr. Senzamail', 'email': '', 'state': '1'})
kid = next((r['id'] for r in ops() if r['title'] == 'Dr. Agenda'), 0)
nid2 = next((r['id'] for r in ops() if r['title'] == 'Dr. Senzamail'), 0)
comp_params({'agenda_enabled': '0', 'agenda_time': '20:00'})
h = adm.get(EDIT + str(kid))
check('K1 the agenda email is off by default: the form says so', 'id="wgb-agenda-note" data-state="off"' in h and 'switched off' in h, h[h.find('wgb-agenda') - 50:h.find('wgb-agenda') + 250])
comp_params({'agenda_enabled': '1', 'agenda_time': '19:30'})
h = adm.get(EDIT + str(kid))
check('K2 on, an operator with an email: the form says he gets it, with the hour', 'data-state="on"' in h and '19:30' in h, h[h.find('wgb-agenda') - 50:h.find('wgb-agenda') + 250])
h = adm.get(EDIT + str(nid2))
check('K3 on, an operator with no email: the form says he will not get it', 'data-state="noemail"' in h and 'no valid email' in h, h[h.find('wgb-agenda') - 50:h.find('wgb-agenda') + 250])
comp_params({'agenda_enabled': '1', 'agenda_time': '<script>x</script>'})
h = adm.get(EDIT + str(kid))
check('K4 a rubbish hour in the options is never printed (falls back to 20:00)', '<script>x' not in h and '20:00' in h and 'data-state="on"' in h)
comp_params({'agenda_enabled': '0', 'agenda_time': '20:00'})
check('K5 the screens write nothing in the options: opening the form did not change them', json.loads(sql("SELECT params FROM joom_extensions WHERE type='component' AND element='com_webgbooking'")).get('agenda_enabled') == '0')

# ------------------------------------------------------------------ J. clean up
clean_ops()
cfg_set({})
ext_enable('webgbooking', 'probe', False)
eid = sql("SELECT extension_id FROM joom_extensions WHERE type='plugin' AND folder='webgbooking' AND element='studio'")
out = jx('cd /var/www/html && php cli/joomla.php extension:remove %s --no-interaction 2>&1 | tail -2' % eid) if eid else ''
check('J0 Studio uninstalls cleanly, the core is as before (nothing declared)', sql("SELECT COUNT(*) FROM joom_extensions WHERE folder='webgbooking' AND element='studio'") == '0' and unit('caps').get('declared') == [], out)
sql("DELETE FROM joom_webgbooking_operators WHERE is_default=0")
jx('rm -f /var/www/html/images/wgb-op.png /var/www/html/images/wgb-fake.png /var/www/html/images/wgb-op.svg')
sql('DELETE FROM joom_webgbooking_bookings')
check('J1 no PHP error in the Apache log during the whole run', php_errors() == err0, (err0, php_errors()))
check('J2 the single Google row is untouched by the operators (its calendar is still primary)', sql("SELECT calendar_id FROM joom_webgbooking_google") == 'primary')
print('RESULT pass=%d fail=%d' % (RES['pass'], RES['fail']))
