"""0.41.0 C4, the package Clinica as a shell (plg_webgbooking_clinica, private repo WebG-it/webgbooking-advance): it lives on top of the core AND of Studio.
  A  the package: manifest, languages, the gates of build.py (Studio alone, the minimums of a release)
  B  without the core, without Studio or on old ones the installation stops, writes nothing and says what to do first; with Studio (also switched off) it goes
  C  what it unlocks, only with ITS licence; an update keeps what the user switched off
  D  Studio off, old, removed: Clinica stops and says it (entry of the menu, page, link), the public booking goes on
  E  who may see the page, writes, unknown screens, licence not valid
  F  it goes away without touching Studio, the bookings, the core
The plugin of the test kit plays the licence plugin. Never touches a real site.
  python t_v410_clinica_pack.py <port> <prefix>     (run after redeploy.sh; WGB_E2E_ADMIN_PASS must be set; WGB_ADVANCE_DIR = the clone of the packages)"""
import shutil, subprocess, sys, tempfile, html as htm
from t_pack_lib import *

ADV = os.environ.get('WGB_ADVANCE_DIR', os.path.join(HERE, '..', '..', '..', 'webgbooking-advance'))
EXT = lambda el, folder='webgbooking': "type='plugin' AND folder='%s' AND element='%s'" % (folder, el)
one = lambda what, el, folder='webgbooking': sql('SELECT %s FROM joom_extensions WHERE %s' % (what, EXT(el, folder)))
C = lambda view='status', extra='': V(view, extra, 'clinica')
IT, EN = 'it-IT', 'en-GB'


def build(where, *args):
    r = subprocess.run([sys.executable, 'build.py', *args], cwd=where, capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr, re.findall(r'^file\s+(.+\.zip)\s*$', r.stdout, re.M)


def put(data, name):
    sh(['docker', 'exec', '-i', J, 'sh', '-c', 'cat > /tmp/%s' % name], inp=data)


CLI_ERR = []      # what the command line of Joomla complains about: it is not in the log of the site


def cli(cmd):
    out = jx('cd /var/www/html && ' + cmd + ' 2>&1')
    CLI_ERR.extend(l for l in out.splitlines() if re.search(r'(PHP )?(Fatal error|Parse error|Warning|Notice|Deprecated):', l))
    return re.sub(r'\s+', ' ', out)


def install(name):
    return cli('php cli/joomla.php extension:install --path=/tmp/%s' % name)


def remove(el):
    i = one('extension_id', el)
    return cli('echo yes | php cli/joomla.php extension:remove %s' % i) if i else ''


def version_as(el, v, folder='webgbooking'):
    """The version Joomla believes is installed (only its cache: the files stay)."""
    old = json.loads(sql('SELECT manifest_cache FROM joom_extensions WHERE ' + EXT(el, folder)).replace('\\\\', '\\'))['version']
    sql("UPDATE joom_extensions SET manifest_cache=JSON_SET(manifest_cache,'$.version',%s) WHERE %s" % (q(v), EXT(el, folder)))
    return old


def unit(op, arg=None):
    out = jx("php /tmp/mock/events_unit.php %s '%s' it-IT" % (op, json.dumps(arg))).strip().splitlines()
    return next((json.loads(l) for l in reversed(out) if l.startswith('{')), {'raw': out[-3:]})


def text(h):
    return re.sub(r'\s+', ' ', htm.unescape(re.sub(r'<[^>]+>', ' ', h)))


def ini(z, tag, sys_=False):
    s = z.read('language/%s/plg_webgbooking_clinica.%sini' % (tag, 'sys.' if sys_ else '')).decode('utf-8')
    return dict(re.findall(r'^([A-Z0-9_]+)="(.*)"$', s, re.M))


# ------------------------------------------------------------------ A. the package
rc, out, files = build(ADV)
zips = {re.search(r'webgbooking_([a-z]+)-', f).group(1): f for f in files}
check('A1 build.py makes the two packages, each with its own name', rc == 0 and sorted(zips) == ['clinica', 'studio'], out)
rc, out, only = build(ADV, 'studio')
check('A2 one package can be asked for by name, an unknown one is refused', rc == 0 and only == [zips['studio']] and build(ADV, 'corsi')[0] != 0, out)
CLI, STU = open(zips['clinica'], 'rb').read(), open(zips['studio'], 'rb').read()
z = zipfile.ZipFile(io.BytesIO(CLI))
xml = z.read('clinica.xml').decode('utf-8')
check('A3 manifest: plugin of the group webgbooking, its namespace, key prefix, update server of its own product with www',
      'type="plugin" group="webgbooking" method="upgrade"' in xml and 'WebG\\Plugin\\Webgbooking\\Clinica</namespace>' in xml and '<dlid prefix="key=" suffix=""/>' in xml
      and 'https://www.webg.it/index.php?option=com_webglicense&amp;task=updates.xml&amp;product=webgbooking-advance-clinica&amp;format=raw' in xml)
listed = {f for f in re.findall(r'<(?:folder|filename)[^>]*>([^<]+)</', xml)} | {'clinica.xml', 'script.php'}
check('A4 every file of the zip is named by the manifest', all(n.split('/')[0] in listed or (n.startswith('media/') and 'folder="media"' in xml and n.split('/')[1] in listed) for n in z.namelist()), z.namelist())
keys = [(s, ini(z, IT, s), ini(z, EN, s)) for s in (False, True)]
check('A5 Italian and English have the same keys and the same places for the numbers', all(set(a) == set(b) and a and all(sorted(re.findall(r'%\d\$s', a[k])) == sorted(re.findall(r'%\d\$s', b[k])) for k in a) for _, a, b in keys))
used = set()
for n in z.namelist():
    if n.endswith('.php'):
        used |= set(re.findall(r"PLG_WEBGBOOKING_CLINICA_[A-Z_]*[A-Z]\b", z.read(n).decode('utf-8')))
known = set(keys[0][1]) | set(keys[1][1])
check('A6 no sentence without a translation (whole keys; the ones built from pieces are read on the screen below)', not [k for k in used if k not in known and not any(x.startswith(k) for x in known)], used - known)
tmp = tempfile.mkdtemp(prefix='wgb_clinica_')
try:
    for d in ('src', 'build.py'):
        s = os.path.join(ADV, d)
        shutil.copytree(s, os.path.join(tmp, d)) if os.path.isdir(s) else shutil.copy(s, tmp)
    base = os.path.join(tmp, 'src', 'plg_webgbooking_clinica')

    def swap(f, a, b):
        p = os.path.join(base, *f.split('/'))
        t = open(p, encoding='utf-8').read()
        open(p, 'w', encoding='utf-8').write(re.sub(a, b, t, count=1))

    swap('clinica.xml', r'<version>[^<]+', '<version>1.0.0')
    swap('script.php', r"(CORE_MINIMUM\s*=\s*')[^']+", r'\g<1>0.40.0')
    for f in ('script.php', 'src/Service/Companion.php'):
        swap(f, r"(STUDIO_MINIMUM\s*=\s*')[^']+", r'\g<1>1.1.0')
    rc, out, _ = build(tmp, 'clinica')
    check('A7 a release with the minimums still low does not come out of build.py', rc != 0 and '0.41.0' in out and '1.2.0' in out, out)
    swap('script.php', r"(CORE_MINIMUM\s*=\s*')[^']+", r'\g<1>0.41.0')
    swap('script.php', r"(STUDIO_MINIMUM\s*=\s*')[^']+", r'\g<1>1.2.0')
    rc, out, _ = build(tmp, 'clinica')
    check('A8 nor one where the two places say different numbers', rc != 0 and 'differs' in out, out)
    swap('src/Service/Companion.php', r"(STUDIO_MINIMUM\s*=\s*')[^']+", r'\g<1>1.2.0')
    rc, out, _ = build(tmp, 'clinica')
    check('A9 with the right ones it does', rc == 0, out)
finally:
    shutil.rmtree(tmp, ignore_errors=True)

# ------------------------------------------------------------------ B. the installation
reset_env()
for el in ('clinica', 'studio'):
    remove(el)
probe_start()
cfg_set({})
sql('DELETE FROM joom_webgbooking_bookings')
put(CLI, 'clinica.zip')
put(STU, 'studio.zip')
D1, D2 = day(1), day(20)
base_month = month('', D1, D2)
ERR0 = php_errors()
gone = lambda: one('COUNT(*)', 'clinica') == '0' and jx('ls -d /var/www/html/plugins/webgbooking/clinica 2>/dev/null').strip() == '' and sql("SELECT COUNT(*) FROM joom_update_sites WHERE location LIKE '%advance-clinica%'") == '0'
out = install('clinica.zip')
check('B1 without Studio the installation stops, says to install Studio first and leaves nothing behind', 'Install Studio first' in out and 'successfully' not in out and gone(), out[-500:])
out = install('studio.zip')
check('B2 Studio installs', 'successfully' in out, out[-300:])
now = version_as('studio', '1.0.0')
out = install('clinica.zip')
check('B3 on an older Studio it stops and says both numbers', 'installed: 1.0.0' in out and 'Update Studio first' in out and gone(), out[-500:])
version_as('studio', now)
core = version_as('webgbooking', '0.39.0', 'system')
out = install('clinica.zip')
check('B4 on an older core the same', 'installed: 0.39.0' in out and 'Update WebG Booking first' in out and gone(), out[-500:])
version_as('webgbooking', core, 'system')
sql("UPDATE joom_extensions SET element='webgbooking_x' WHERE " + EXT('webgbooking', 'system'))
out = install('clinica.zip')
sql("UPDATE joom_extensions SET element='webgbooking' WHERE " + EXT('webgbooking_x', 'system'))
check('B4b without the core it stops and gives the order: WebG Booking, Studio, Clinica', 'Install WebG Booking first' in out and gone(), out[-500:])
sql('UPDATE joom_extensions SET state=-1 WHERE ' + EXT('studio'))
out = install('clinica.zip')
check('B4c a Studio only found by Discover, never installed, does not count', 'Install Studio first' in out and gone(), out[-500:])
sql('UPDATE joom_extensions SET state=0 WHERE ' + EXT('studio'))
ext_enable('webgbooking', 'studio', False)
out = install('clinica.zip')
check('B5 with Studio there, also switched off, it installs and switches itself on; Studio stays off', 'successfully' in out and one('enabled', 'clinica') == '1' and one('enabled', 'studio') == '0', out[-300:])
check('B6 its update server is there once', sql("SELECT COUNT(*) FROM joom_update_sites WHERE location LIKE 'https://www.webg.it/%product=webgbooking-advance-clinica%'") == '1')
ext_enable('webgbooking', 'studio', True)
remove('clinica')
jx('mkdir -p /var/www/html/plugins/webgbooking/clinica && cd /var/www/html/plugins/webgbooking/clinica && php -r \'$z=new ZipArchive;$z->open("/tmp/clinica.zip");$z->extractTo(".");\'')
cli('php cli/joomla.php extension:discover')
out = cli('php cli/joomla.php extension:discover:install --eid=%s' % one('extension_id', 'clinica'))
check('B7 copied by hand and installed with Discover: installed and switched on too', one("CONCAT(state,':',enabled)", 'clinica') == '0:1', out[-400:])
install('clinica.zip')

# ------------------------------------------------------------------ C. what it unlocks
ALL = ['locations.multi', 'pack.clinica', 'resources']
lim = lambda: unit('caps').get('limits')
u = unit('caps')
check('C1 with Studio it declares several places, rooms and equipment', sorted(u.get('declared', {}).get('clinica', [])) == ALL and 'studio' in u['declared'], u)
check('C2 with no licence nothing is on', u.get('all') == [] and sorted(u.get('off', [])) == ['clinica', 'studio'] and lim() == {'operators': 1, 'locations': 1, 'resources': 0}, u)
licence('valid', 'studio')
check('C3 with the licence of Studio only, Clinica stays off', lim() == {'operators': None, 'locations': 1, 'resources': 0} and unit('caps').get('off') == ['clinica'], unit('caps'))
licence('valid', 'studio', 'clinica')
check('C4 with the licence of both everything is on', lim() == {'operators': None, 'locations': None, 'resources': None} and unit('caps').get('off') == [], unit('caps'))
licence('expired', 'studio', 'clinica')
check('C5 expired: off from that day', lim() == {'operators': 1, 'locations': 1, 'resources': 0})
licence('valid', 'studio', 'clinica')
check('C6 the public page offers the same times with Clinica on', month('', D1, D2) == base_month and bool(base_month))
ext_enable('webgbooking', 'clinica', False)
out = install('clinica.zip')
check('C7 an update does not switch on what was switched off', 'successfully' in out and one('enabled', 'clinica') == '0', out[-300:])
ext_enable('webgbooking', 'clinica', True)

# ------------------------------------------------------------------ D. Studio is not there
adm = admin_login()
LIST = BASE + P + '&view=bookings'
MENU = 'Clinica: to be completed'
h = adm.get(LIST)
check('D1 all well: no entry of Clinica in the menu, the page says that nothing is missing', MENU not in h and 'view=agenda' in h and 'nothing is missing' in text(adm.get(C())) and 'alert-warning' not in adm.get(C()).split('id="wgbClinicaStatus"')[1])


def stopped(sentence, link, name, studio_menu=False):
    u, h, p = unit('caps'), adm.get(LIST), adm.get(C())
    body = p.split('id="wgbClinicaStatus"')[1].split('</section>')[0] if 'wgbClinicaStatus' in p else ''
    check(name, u.get('declared', {}).get('clinica') == ['pack.clinica'] and lim()['resources'] == 0 and lim()['locations'] == 1 and MENU in h and ('view=agenda' in h) == studio_menu
          and sentence in text(body) and link in htm.unescape(body) and 'PLG_WEBGBOOKING' not in p, (u, MENU in h, text(body)[:400]))


ext_enable('webgbooking', 'studio', False)
stopped('installed but switched off', 'option=com_plugins&view=plugins', 'D2 Studio switched off: only its name is declared, the menu and the page say it, with the link to the plugins')
ext_enable('webgbooking', 'studio', True)
version_as('studio', '1.0.0')
stopped('here there is 1.0.0', 'option=com_installer&view=update', 'D3 an older Studio: the page says both numbers, with the link to the updates', True)
version_as('studio', now)
remove('studio')
stopped('which is not installed', 'option=com_webgbooking&view=packs', 'D4 Studio removed: the page sends to the packages')
Dd = next(day(n) for n in range(9, 16) if datetime.date.fromisoformat(day(n)).weekday() == 2)
same = month('', D1, D2) == base_month
r = book('def', Dd, '09:00', email='clinica-off@example.invalid')
check('D5 without Studio the public booking goes on: same times, one is taken', same and r.get('ok') is True and sql("SELECT COUNT(*) FROM joom_webgbooking_bookings WHERE customer_email='clinica-off@example.invalid'") == '1', r)
r = install('clinica.zip')
check('D6 an update of Clinica without Studio stops too, and what was there stays', 'Install Studio first' in r and one('COUNT(*)', 'clinica') == '1' and 'wgbClinicaStatus' in adm.get(C()), r[-400:])

# ------------------------------------------------------------------ E. who, how, licence
g = acl({'group': 'wgb clinica'})['id']
set_rules({'core.manage': {str(g): 1}, 'core.edit': {str(g): 1}})
add_user('wgbclinica', group=g)
low = login('wgbclinica', PW)
a, b = raw(low, 'GET', C()), low.get(LIST)
check('E1 who does not administer the component: 403 on the page, no entry in the menu', a[0] == 403 and 'wgbClinicaStatus' not in a[2] and MENU not in b and 'id="adminForm"' in b, a[0])
a = raw(Sess(), 'GET', C())
check('E2 nobody without login', 'wgbClinicaStatus' not in a[2] and a[0] in (200, 303, 401, 403) and ('com_login' in a[2] + str(a[1]) or a[0] in (303, 401, 403)), a[0])
check('E3 without Studio the page without the name of the screen is the same one; the other screens are 404', 'wgbClinicaStatus' in adm.get(C('')) and [raw(adm, 'GET', C(v))[0] for v in ('rooms', 'needs', 'nothing')] == [404] * 3)
tk = csrf(adm)
NOTFOUND = re.search(r'COM_WEBGBOOKING_PACK_NOTFOUND="([^"]+)"', open(os.path.join(HERE, '..', '..', 'src', 'com_webgbooking', 'admin', 'language', EN, 'com_webgbooking.ini'), encoding='utf-8').read()).group(1)
a = raw(adm, 'POST', SUBMIT('status', 'clinica'), {tk: '1', 'action': 'x'})
check('E4 a write has no answer: an error, never "saved"', a[0] in (302, 303) and NOTFOUND in follow(adm, a), a[0])
licence('expired', 'studio', 'clinica')
h = adm.get(C())
check('E5 licence not valid: the page says it, with one link only to the packages', 'no valid licence' in text(h) and 'nothing is missing' not in text(h) and 'alert-success' not in h.split('id="wgbClinicaStatus"')[1] and h.split('id="wgbClinicaStatus"')[1].split('</section>')[0].count('view=packs') == 1, text(h)[-600:])
check('E6 and a write is refused by the component', raw(adm, 'POST', SUBMIT('status', 'clinica'), {csrf(adm): '1'})[0] == 403)
licence('valid', 'studio', 'clinica')

# ------------------------------------------------------------------ F. away
install('studio.zip')
check('F1 Studio is back: Clinica starts again by itself', lim() == {'operators': None, 'locations': None, 'resources': None} and MENU not in adm.get(LIST))
n = sql('SELECT COUNT(*) FROM joom_webgbooking_bookings')
remove('clinica')
check('F2 Clinica goes away: files, row and update server; Studio and the bookings stay', gone() and one('enabled', 'studio') == '1' and sql('SELECT COUNT(*) FROM joom_webgbooking_bookings') == n and 'clinica' not in unit('caps').get('declared', {}))
check('F3 no PHP error in the log of the site, nor from the command line', php_errors() == ERR0 and not CLI_ERR, (php_error_lines()[-4:], CLI_ERR[:4]))
jx("echo '<?php echo $wgb_nothing;' > /var/www/html/wgbtest/zz_err.php; chmod a+r /var/www/html/wgbtest/zz_err.php")
http_get('/wgbtest/zz_err.php')
time.sleep(1)
check('F4 (control) an error made on purpose is seen', php_errors() == ERR0 + 1)
jx('rm -f /var/www/html/wgbtest/zz_err.php')
sql('DELETE FROM joom_webgbooking_bookings')
sql("DELETE FROM joom_users WHERE username='wgbclinica'")
set_rules({})
cfg_set({})
print('RESULT pass=%d fail=%d' % (RES['pass'], RES['fail']))
