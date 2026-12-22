"""0.38.0 S1-12a, what the component gives a package when it draws a screen (GET) and when it writes (POST), read from the real request:
  A  a screen (GET, no form token): the package may ACT on nothing (can = none), and is told the real rights of the user only to DRAW (mayShow)
  B  a write (POST with token): the real rights are in can
  C  a user with no right at all: 403 on a write; a screen shows with nothing to draw
  D  a GET that tries to write (task=pack.submit with GET, a token in the address) is refused and reaches no package
  python t_v380_packdisplay.py <port> <prefix>      (run after redeploy.sh; WGB_E2E_ADMIN_PASS must be set)"""
import sys, os, re, json, io, zipfile, urllib.parse, urllib.request, urllib.error
from t_admin_lib import *

HERE = os.path.dirname(os.path.abspath(__file__))
P = '/administrator/index.php?option=com_webgbooking'
DISP = BASE + P + '&task=pack.display&pack=probe&view=x'
SUBM = BASE + P + '&task=pack.submit&pack=probe'


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def raw(sess, method, url, data=None):
    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(sess.cj), NoRedirect)
    body = urllib.parse.urlencode(data, doseq=True).encode() if data is not None else None
    try:
        r = op.open(urllib.request.Request(url, data=body, method=method), timeout=90)
        return r.status, r.read().decode('utf-8', 'replace')
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode('utf-8', 'replace')


def cfg_set(d):
    sh(['docker', 'exec', '-i', J, 'sh', '-c', 'cat > /tmp/wgb_probe.cfg; chmod 644 /tmp/wgb_probe.cfg'], inp=json.dumps(d).encode())


def log_clear():
    jx('rm -f /tmp/wgb_probe.log; touch /tmp/wgb_probe.log; chmod 666 /tmp/wgb_probe.log')


def packlog():
    out = jx('cat /tmp/wgb_probe.log 2>/dev/null')
    return [json.loads(l) for l in out.splitlines() if l.strip().startswith('{') and '"onWebgbookingAdminPack"' in l]


def tok(sess):
    h = sess.get(BASE + P + '&view=bookings')
    t = re.findall(r'<input type="hidden" name="([0-9a-f]{32})" value="1"', h)
    return t[0] if t else ''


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
sql("UPDATE joom_extensions SET enabled=1 WHERE element='probe' AND folder='webgbooking'")
cfg_set({'caps': {'probe': ['probe.cap']}, 'licence': {'probe': {'state': 'valid', 'pack': 'probe', 'domain': 'x.test', 'expires': 4102444800, 'checked_at': 1796000000}}})
adm = admin_login()

# A
log_clear()
st, h = raw(adm, 'GET', DISP)
L = packlog()
check('A1 the screen is drawn (200) and the package was asked once, in display mode', st == 200 and 'probe-screen' in h and len(L) == 1 and L[0]['mode'] == 'display', (st, L))
check('A2 in a display the package may act on nothing (can = none)', L and L[0]['can'] == [False, False, False], L)
check('A3 and is told the real rights of the user to draw with (mayShow = all, the user is a super user)', L and L[0]['show'] == [True, True, True], L)

# B
log_clear()
t = tok(adm)
st, h = raw(adm, 'POST', SUBM, {'action': 'x', t: '1'})
L = packlog()
check('B1 a write (POST with token): the package is asked in submit mode and the user is sent back with the message', st == 303 and len(L) == 1 and L[0]['mode'] == 'submit', (st, L))
check('B2 in a write can holds the real rights, and so does mayShow', L and L[0]['can'] == [True, True, True] and L[0]['show'] == [True, True, True], L)

# C: a manager who may manage the component but write nothing (group 6), and one who may only edit
import base64
MGR_PW = 'Mgr-' + os.urandom(6).hex() + '-pw'
pwh = jx("php -r 'echo password_hash(\"%s\", PASSWORD_BCRYPT);'" % MGR_PW).strip()
sql("DELETE FROM joom_user_usergroup_map WHERE user_id IN (SELECT id FROM joom_users WHERE username='wgbmgr')")
sql("DELETE FROM joom_users WHERE username='wgbmgr'")
sql("INSERT INTO joom_users (name,username,email,password,block,sendEmail,registerDate,lastvisitDate,activation,params,lastResetTime,resetCount,requireReset) VALUES ('Mgr','wgbmgr','mgr@example.invalid','%s',0,0,NOW(),NOW(),'','{}',NOW(),0,0)" % pwh)
sql("INSERT INTO joom_user_usergroup_map (user_id,group_id) SELECT id,6 FROM joom_users WHERE username='wgbmgr'")


def mgr_login():
    sx = Sess()
    h = sx.get(BASE + '/administrator/index.php')
    data = {'username': 'wgbmgr', 'passwd': MGR_PW, 'option': 'com_login', 'task': 'login', 'return': base64.b64encode(b'index.php').decode()}
    for t_ in re.findall(r'<input type="hidden" name="([0-9a-f]{32})" value="1"', h):
        data[t_] = '1'
    sx.post(BASE + '/administrator/index.php', data)
    return sx


def set_rules(rules):
    sql("UPDATE joom_assets SET rules='%s' WHERE name='com_webgbooking'" % json.dumps(rules))


set_rules({'core.manage': {'6': 1}, 'core.create': {'6': 0}, 'core.edit': {'6': 0}, 'core.edit.state': {'6': 0}})
mgr = mgr_login()
log_clear()
st, h = raw(mgr, 'GET', DISP)
L = packlog()
check('C1 a manager with no write right sees the screen: can none, mayShow none', st == 200 and L and L[0]['can'] == [False, False, False] and L[0]['show'] == [False, False, False], (st, L))
log_clear()
t = tok(mgr)
st, h = raw(mgr, 'POST', SUBM, {'action': 'x', t: '1'})
check('C2 the same manager cannot write: refused (403), the package is never asked', st == 403 and not packlog(), (st, packlog()))
set_rules({'core.manage': {'6': 1}, 'core.create': {'6': 0}, 'core.edit': {'6': 1}, 'core.edit.state': {'6': 0}})
mgr = mgr_login()
log_clear()
st, h = raw(mgr, 'GET', DISP)
L = packlog()
check('C3 a manager who may only edit: mayShow edit yes, create and state no; can none (a GET never writes)', st == 200 and L and L[0]['show'] == [False, True, False] and L[0]['can'] == [False, False, False], (st, L))
log_clear()
t = tok(mgr)
st, h = raw(mgr, 'POST', SUBM, {'action': 'x', t: '1'})
L = packlog()
check('C4 and in a write his can is exactly [create no, edit yes, state no]', st == 303 and L and L[0]['can'] == [False, True, False], (st, L))
set_rules({})
sql("DELETE FROM joom_user_usergroup_map WHERE user_id IN (SELECT id FROM joom_users WHERE username='wgbmgr')")
sql("DELETE FROM joom_users WHERE username='wgbmgr'")

# D
log_clear()
t = tok(adm)
st, h = raw(adm, 'GET', SUBM + '&' + t + '=1&action=x')
check('D1 a write asked with GET and the token in the address is refused (403), the package is never asked', st == 403 and not packlog(), (st, packlog()))
st, h = raw(Sess(), 'GET', DISP)
check('D2 a screen without a login is not shown', 'probe-screen' not in h and not packlog(), st)

# clean
cfg_set({})
sql("UPDATE joom_extensions SET enabled=0 WHERE element='probe' AND folder='webgbooking'")
log_clear()
print('RESULT pass=%d fail=%d' % (RES['pass'], RES['fail']))
