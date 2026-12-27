"""Shared by the suites of 0.40.0 on the packages: Google Calendar pretended (changes made by hand, notifications, turns of the scheduler), users with groups and
permissions of Joomla, the licence as the probe says it. It starts nothing by itself: a suite calls google_start() and probe_start()."""
import io, os, json, re, base64, zipfile, shlex, time, urllib.parse, urllib.request, urllib.error, datetime, zoneinfo
from t_admin_lib import *

HERE = os.path.dirname(os.path.abspath(__file__))
BK, OP, CH, KV, GG = 'joom_webgbooking_bookings', 'joom_webgbooking_operators', 'joom_webgbooking_gcal_channels', 'joom_webgbooking_kv', 'joom_webgbooking_google'
F = '/tmp/gmock/'
TICK = 'plg_task_webgbooking_tick'
PATH = '/index.php?option=com_ajax&group=webgbooking&plugin=studio&action=gcalpush&format=raw'
URL = BASE + PATH
NONE = ('NULL', '')
P = '/administrator/index.php?option=com_webgbooking'
V = lambda view, extra='', pack='studio': BASE + P + '&task=pack.display&pack=' + pack + '&view=' + view + extra
SUBMIT = lambda view='agenda', pack='studio': BASE + P + '&task=pack.submit&pack=' + pack + '&view=' + view
PW = 'Lib-' + os.urandom(6).hex() + '-pw'


def licence(state, *packs):
    """What the probe answers for the licence of the packages."""
    cfg_set({'licence': {p: {'state': state, 'pack': p, 'domain': 'x.test', 'expires': 4102444800 if state == 'valid' else 1700000000, 'checked_at': 1796000000} for p in (packs or ('studio',))}})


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


def fail(what=''):
    jx("echo '%s' > %sgoogle_fail; chmod 666 %sgoogle_fail" % (what, F, F) if what else 'rm -f %sgoogle_fail' % F)


def mock(cmd, body=None, **q):
    more = "-X POST -H 'Content-Type: application/json' -d %s " % shlex.quote(json.dumps(body)) if body is not None else ''
    out = jx("curl -sk %s%s" % (more, shlex.quote('https://www.googleapis.com/__mock/gcal/%s?%s' % (cmd, urllib.parse.urlencode(q)))))
    try:
        return json.loads(out)
    except ValueError:
        return {'raw': out[:300]}


def table(cols, name, where):
    r = sql('SELECT %s FROM %s WHERE %s' % (cols, name, where))
    return dict(zip(cols.split(','), r.split('\t'))) if r else {}


def row(i):
    return table('status,booking_date,booking_time,duration_min,operator_id,sync_state,review_why,gcal_calendar,gcal_etag,seq,google_event_id', BK, 'id=%d' % i)


def chan(cal):
    return table('id,channel_id,resource_id,expiration,sync_token,dirty,last_sync,last_error,errors,state,last_try,token_hash,owner_id', CH, "calendar_id='%s' AND state=1" % cal)


def eng(what, **a):
    out = jx("php /tmp/mock/engine_cli.php %s" % shlex.quote('%s=%s' % (what, json.dumps(a)))).strip().splitlines()
    return json.loads(out[-1]) if out and out[-1].startswith('{') else {'raw': out[-3:]}


def new(svc, op, t, d):
    before = int(sql('SELECT COALESCE(MAX(id),0) FROM ' + BK))
    r = eng('create', service=svc, operator=op, date=d, time=t, name='Prova Sync', email='sync-%s-%s@example.invalid' % (d[-2:], t.replace(':', '')), phone='+39 333 1112223', notify=True)
    i = last_id()
    if i == before:
        print('  not created:', t, d, r)
    return i


def add_op(svc, slug, cal=''):
    sql("INSERT INTO %s (title,slug,use_site_hours,state,ordering,is_default,google_write_calendar) VALUES ('%s','%s',1,1,5,0,%s)" % (OP, slug.title(), slug, q(cal) if cal else 'NULL'))
    i = int(sql("SELECT id FROM %s WHERE slug='%s'" % (OP, slug)))
    sql('INSERT INTO joom_webgbooking_service_operator (service_id,operator_id,visible,ordering) VALUES (%d,%d,1,%d)' % (svc, i, i))
    return i


def tick(dirty=True):
    """One turn of the scheduler, with bookings that were not touched a moment ago."""
    sql('UPDATE %s SET updated=DATE_SUB(UTC_TIMESTAMP(), INTERVAL 10 MINUTE), created=DATE_SUB(UTC_TIMESTAMP(), INTERVAL 10 MINUTE)' % BK)
    if dirty:
        sql('UPDATE %s SET dirty=1 WHERE state=1' % CH)
    sql("UPDATE joom_scheduler_tasks SET locked=NULL, next_execution=DATE_SUB(UTC_TIMESTAMP(), INTERVAL 1 MINUTE) WHERE type='%s'" % TICK)
    return jx('cd /var/www/html && php cli/joomla.php scheduler:run --id=%s 2>&1' % sql("SELECT id FROM joom_scheduler_tasks WHERE type='%s' LIMIT 1" % TICK))


def ripe():
    """The deletions seen have waited enough: the next turn settles them."""
    for l in sql("SELECT k,v FROM %s WHERE k LIKE 'gdel:%%'" % KV).splitlines():
        k, v = l.split('\t')
        d = json.loads(v)
        d['t'] -= 100
        sql("UPDATE %s SET v='%s' WHERE k='%s'" % (KV, json.dumps(d), k))


def waiting():
    return sql("SELECT k FROM %s WHERE k LIKE 'gdel:%%'" % KV).split()


def to(what):
    return [m for m in jx('cat /tmp/mail/*.eml 2>/dev/null | grep -i "^To:"').splitlines() if what in m]


def clear():
    jx('rm -f %slog.jsonl /tmp/mail/*.eml' % F)


def log():
    return jx('cat %slog.jsonl 2>/dev/null' % F)


def iso(d, t):
    return datetime.datetime.fromisoformat('%sT%s:00' % (d, t)).replace(tzinfo=zoneinfo.ZoneInfo('Europe/Rome')).isoformat()


def drag(i, t, t2, d):
    return mock('side', op='update', id=row(i)['google_event_id'], start=iso(d, t), end=iso(d, t2))


def push(headers, method='POST', data=b''):
    rq = urllib.request.Request(URL, data=data if method == 'POST' else None, method=method, headers=headers)
    t0 = time.time()
    try:
        r = urllib.request.urlopen(rq, timeout=60)
        st, b, h = r.status, r.read(), dict(r.headers)
    except urllib.error.HTTPError as e:
        st, b, h = e.code, e.read(), dict(e.headers)
    return st, b, h, time.time() - t0


def google_start(calendars):
    """A clean pretended Google with these calendars, and no trace of a reading of before."""
    fail()
    mock('reset')
    jx('mkdir -p /tmp/gmock; touch %sstrict_cal; rm -f %sevents.json' % (F, F))
    jx("echo %s > %scalendars.json; chmod 666 %scalendars.json" % (shlex.quote(json.dumps([{'id': c, 'summary': c, 'accessRole': 'owner', 'primary': c == 'primary'} for c in calendars])), F, F))
    clear()
    sql("DELETE FROM %s WHERE k LIKE 'gsync:%%' OR k LIKE 'gdel:%%'" % KV)
    sql('DELETE FROM %s' % CH)


def clean():
    """No booking, no person but the default one, no permission, no user of the tests."""
    acl({'clean': 1})
    for t in ('exceptions', 'schedules', 'service_operator', 'bookings', 'staff', 'service_resource', 'resources', 'booking_resource', 'eventtypes'):
        sql('DELETE FROM joom_webgbooking_' + t)
    sql('DELETE FROM %s WHERE is_default=0' % OP)
    sql('DELETE FROM joom_webgbooking_locations WHERE is_default=0')
    sql("DELETE FROM joom_user_usergroup_map WHERE user_id IN (SELECT id FROM joom_users WHERE username LIKE 'wgb%')")
    sql("DELETE FROM joom_users WHERE username LIKE 'wgb%'")


def probe_start():
    buf = io.BytesIO()
    base = os.path.join(HERE, 'mock', 'probe')
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
        for root, _, files in os.walk(base):
            for f in files:
                p = os.path.join(root, f)
                z.write(p, os.path.relpath(p, base).replace(os.sep, '/'))
    sh(['docker', 'exec', '-i', J, 'sh', '-c', 'cat > /tmp/probe.zip'], inp=buf.getvalue())
    jx('cd /var/www/html && php cli/joomla.php extension:install --path=/tmp/probe.zip 2>&1 | tail -1')
    ext_enable('webgbooking', 'probe', True)
    sh(['docker', 'exec', '-i', J, 'sh', '-c', 'cat > /tmp/wgb_acl.php; chmod 644 /tmp/wgb_acl.php'], inp=open(os.path.join(HERE, 'mock', 'acl_unit.php'), 'rb').read())


def probe_stop():
    cfg_set({})
    ext_enable('webgbooking', 'probe', False)
