#!/usr/bin/env python3
"""0.40.0, the page Packages and the licence library carried by the core, with a LOCAL manager and keys made for the test: nothing leaves the containers.
The stack is the one of the kit of webg-license (private repository; its clone is given by WGB_LICENCE_DIR): a Joomla that is both the seller (the manager, answering as
www.webg.it inside the test network) and the customer (WebG Booking and its library). Without that clone the suite says so and stops.
WGB_PACKS_SUBNET=10.231.x.0/24 = where to put the network of the test, on a PC whose Docker has no free one left by itself.
Usage: WGB_LICENCE_DIR=... WGB_ADVANCE_DIR=... python t_v400_packs.py [port] [--old zip-of-0.37.0] [--keep]"""
import glob, io, json, os, re, shutil, sys, tempfile, zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
KIT = os.environ.get('WGB_LICENCE_DIR', '')
ADV = os.environ.get('WGB_ADVANCE_DIR', '')
if not (KIT and ADV and os.path.isfile(os.path.join(KIT, 'e2e', 't_packs.py'))):
    print('SKIP: WGB_LICENCE_DIR (clone of webg-license) and WGB_ADVANCE_DIR are needed')
    sys.exit(0)
os.environ.setdefault('WGP_PREFIX', 'wgbpacks')
sys.path.insert(0, os.path.join(KIT, 'e2e'))
import t_packs as K                     # noqa: E402
import lib, lib_packs                   # noqa: E402
from lib import check, sh               # noqa: E402

if os.environ.get('WGB_PACKS_SUBNET'):
    _sh = lib.sh
    lib.sh = lambda cmd, *a, **k: _sh(cmd[:3] + ['--subnet', os.environ['WGB_PACKS_SUBNET']] + cmd[3:] if cmd[:3] == ['docker', 'network', 'create'] else cmd, *a, **k)
args = [a for a in sys.argv[1:] if not a.startswith('--')]
PORT = int(args[0]) if args and args[0].isdigit() else 8097
OLD = sys.argv[sys.argv.index('--old') + 1] if '--old' in sys.argv else ''
newest = lambda d, p: sorted(glob.glob(os.path.join(d, 'dist', p)), key=lambda f: [int(x) for x in re.findall(r'\d+', os.path.basename(f))])[-1]
CORE = newest(ROOT, 'pkg_webgbooking-*.zip')
STUDIO = newest(ADV, 'plg_webgbooking_studio-*.zip')
import subprocess                       # noqa: E402
_b = subprocess.run([sys.executable, 'build.py', 'clinica'], cwd=ADV, capture_output=True, text=True)      # built now: never an old zip of dist/
CLINICA = (re.findall(r'^file\s+(.+\.zip)\s*$', _b.stdout, re.M) or [''])[0]
PAGE = '/administrator/index.php?option=com_webgbooking&view=packs'
LIST = '/administrator/index.php?option=com_webgbooking&view=bookings'


def ver(st, element):
    r = st.sql("SELECT manifest_cache FROM %sextensions WHERE element='%s' AND type='package'" % (st.P, element))
    return json.loads(r.replace('\\\\', '\\'))['version'] if r else ''


def lib_zip(version, out):
    """The library of the package with another version in its manifest."""
    src = os.path.join(ROOT, 'src', 'pkg_webgbooking', 'libs', 'pkg_webglicense.zip')
    lib.bump_pkg(src, out, version)
    return out


def text(h):
    return re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', re.sub(r'<(script|style).*?</\1>', ' ', h, flags=re.S)))


def studio(st, el='studio'):
    return st.sql("SELECT CONCAT(enabled,':',folder) FROM %sextensions WHERE type='plugin' AND element='%s'" % (st.P, el))


def php_errors(st):
    log = sh(['docker', 'logs', st.j])
    return [l[:300] for l in log.splitlines() if re.search(r'PHP (Fatal|Parse|Warning|Notice|Deprecated)', l) and 'webg' in l.lower()]


def user(st, name, rules):
    """An administrator of the back end who is no Super User; rules = the permissions of the component for the group Manager."""
    pw = 'Pk-' + os.urandom(6).hex()
    h = st.jx("php -r 'echo password_hash(\"%s\", PASSWORD_BCRYPT);'" % pw).strip()
    st.sql("DELETE FROM %susers WHERE username='%s'" % (st.P, name))
    st.sql("INSERT INTO %susers (name,username,email,password,block,sendEmail,registerDate,activation,params,resetCount,requireReset) VALUES ('%s','%s','%s@example.invalid','%s',0,0,NOW(),'','{}',0,0)" % (st.P, name, name, name, h))
    uid = st.sql("SELECT id FROM %susers WHERE username='%s'" % (st.P, name))
    st.sql('INSERT INTO %suser_usergroup_map (user_id,group_id) VALUES (%s,6)' % (st.P, uid))
    st.sql("UPDATE %sassets SET rules='%s' WHERE name='com_webgbooking'" % (st.P, json.dumps(rules)))
    return st.login(name, pw)


class Client(K.Client):
    """The administrator of the customer, on the page of the core."""

    def page(self):
        p = self.s.get(PAGE)
        self.token = K.csrf_token(p)
        return p


def g_library(st, z, S):
    """The core installs the library only when it is missing or older, and never counts on it."""
    if OLD:
        st.install(OLD)
        check('L1 0.37.0 is installed and brings no library', ver(st, 'pkg_webglicense') == '' and st.sql("SELECT COUNT(*) FROM %sextensions WHERE element='com_webgbooking'" % st.P) == '1')
    before = st.sql("SELECT COUNT(*) FROM %supdate_sites WHERE location LIKE '%%webgbooking%%'" % st.P)
    out = st.install(CORE)
    check('L2 the core installs' + (' over 0.37.0' if OLD else ''), 'success' in out.lower(), out[-300:])
    check('L3 the library is there, in the version of the package', ver(st, 'pkg_webglicense') == '1.2.3', ver(st, 'pkg_webglicense'))
    after = st.sql("SELECT COUNT(*) FROM %supdate_sites WHERE location LIKE '%%webgbooking%%'" % st.P)
    check('L4 one update site for the core', after == '1' and before in ('0', '1'), (before, after))
    st.install(lib_zip('9.9.9', os.path.join(S['work'], 'newer.zip')))
    st.install(CORE)
    check('L5 a newer library is never replaced by the older one', ver(st, 'pkg_webglicense') == '9.9.9', ver(st, 'pkg_webglicense'))
    st.install(lib_zip('1.0.0', os.path.join(S['work'], 'older.zip')))
    st.install(CORE)
    check('L6 an older library is brought up to date', ver(st, 'pkg_webglicense') == '1.2.3', ver(st, 'pkg_webglicense'))
    check('L7 nothing is left in the temporary folder', st.jx('ls -d /var/www/html/tmp/wgl_* 2>/dev/null').strip() == '')
    bad = os.path.join(S['work'], 'badlib.zip')
    lib.rezip(CORE, bad, lambda n, d: b'not a zip' if n == 'libs/pkg_webglicense.zip' else d)
    eid = st.sql("SELECT extension_id FROM %sextensions WHERE element='pkg_webglicense'" % st.P)
    st.jx('cd /var/www/html && echo yes | HTTP_HOST=localhost php cli/joomla.php extension:remove %s 2>&1 | tail -1' % eid, user='www-data')
    out = st.install(bad)
    check('L8 a library that cannot be installed does not stop the core', 'success' in out.lower() and ver(st, 'pkg_webglicense') == '', out[-300:])


def g_plain(st, z, S):
    """A site without packages, and the page without the library (g_library left the site like that)."""
    s = st.login()
    h = s.get(LIST)
    check('N1 without packages the lists have no strip and no entry Packages', 'view=packs' not in h and 'id="adminForm"' in h, text(h)[:200])
    h = s.get(PAGE)
    check('N2 without the library the page lists the packages and how to have them, with no key box and no button', 'id="wgbPacks"' in h and 'Studio' in h and 'Clinica' in h and 'data-wgl' not in h and 'alert-info' in h, text(h)[:300])
    m = user(st, 'pk_manager', {'core.manage': {'6': 1}, 'webgbooking.structure': {'6': 1}, 'core.edit': {'6': 1}})
    st1 = m.req(PAGE)
    check('N3 who does not administer the component gets 403', st1[0] == 403 and 'wgbPacks' not in st1[1], st1[0])
    out = st.install(CORE)
    check('N4 the library comes back with the next installation of the core', ver(st, 'pkg_webglicense') == '1.2.3', out[-200:])


def release(st, path, product):
    name = os.path.basename(path)
    v = re.search(r'(\d+\.\d+\.\d+)', name).group(1)
    sh(['docker', 'cp', path, st.j + ':/tmp/' + name])
    st.jx('chmod 644 /tmp/' + name)
    K.ph(st, r"""
$dir = Settings::storagePath(); if (!is_dir($dir)) { mkdir($dir, 0755, true); }
copy('/tmp/' . getenv('N'), $dir . '/' . getenv('N'));
$p = Catalog::product(getenv('P'));
Repo::insert('releases', ['product_id' => (int) $p['id'], 'version' => getenv('V'), 'stability' => 'stable', 'file' => getenv('N'), 'sha256' => getenv('H'), 'size' => filesize($dir . '/' . getenv('N')), 'php_min' => '8.1', 'target' => '6\\.[0-9]+', 'state' => 1, 'created' => Repo::now()]);
return 1;""", {'N': name, 'V': v, 'H': lib.sha256_of(path), 'P': product})


def g_studio_release(st, z, S):
    """The manager offers the real Studio."""
    release(st, STUDIO, 'webgbooking-advance-studio')


def g_page(st, z, S):
    """Key, state, Install: the whole way of the customer on the page of the core."""
    K.reset_day(st)
    K.ph(st, "Store::set(['key' => null, 'key_hint' => null, 'check' => null, 'attest' => null, 'host' => null, 'auto' => null, 'seen' => null, 'lock' => null]); return 1;")
    cli = S['cli'] = Client(st)
    h = cli.page()
    check('P1 the page has the key box, Activate and Check now, and no Install before the key', all(t in h for t in ('id="wgbPacks"', 'data-wgl="activate"', 'data-wgl="verify"')) and 'data-wgl="install"' not in h, text(h)[:300])
    d = cli.call('install', {'product': 'webgbooking', 'pack': 'studio'})
    check('P2 Install without a licence is refused', d['ok'] is False and studio(st) == '', d)
    d = cli.call('activate', {'product': 'webgbooking', 'key': 'wgk_' + 'A' * 43, 'auto': '1'})
    check('P3 a wrong key does not switch anything on', d['ok'] is False or 'active' not in json.dumps(K.ph(st, "return array_map(fn ($s) => $s->value, License::packs('webgbooking'));")), d)
    d = cli.call('activate', {'product': 'webgbooking', 'key': S['key'], 'auto': '1'})
    packs = K.ph(st, "return array_map(fn ($s) => $s->value, License::packs('webgbooking'));")
    check('P4 the test key: Studio is Active', d['ok'] is True and packs.get('studio') == 'active', (d, packs))
    h = cli.page()
    check('P5 the page shows Install for Studio only (Clinica is not in the licence) and the key by its last characters', len(re.findall(r'data-wgl="install"', h)) == 1 and S['key'] not in h and S['key'][-4:] in h, re.findall(r'data-wgl="install"[^>]*', h))
    m = user(st, 'pk_admin', {'core.manage': {'6': 1}, 'core.admin': {'6': 1}})
    m.base_host = K.HOST
    mh = m.get(PAGE)
    check('P6 who administers only the component reads the page, without buttons and without the key', 'id="wgbPacks"' in mh and 'data-wgl="install"' not in mh and 'data-wgl="activate"' not in mh and S['key'] not in mh, text(mh)[:300])
    tk = re.search(r'"csrf.token":"([0-9a-f]{32})"', mh)
    r = m.req('/administrator/index.php?option=com_ajax&plugin=webglicense&group=system&format=json&task=install', {'product': 'webgbooking', 'pack': 'studio', tk.group(1) if tk else 'x': '1'})
    check('P7 nor can that user install by calling the address', studio(st) == '' and '"ok":true' not in r[1], r[1][:200])
    r = cli.s.req('/administrator/index.php?option=com_ajax&plugin=webglicense&group=system&format=json&task=install', {'product': 'webgbooking', 'pack': 'studio'})
    check('P8 nor the Super User without the token', studio(st) == '' and '"ok":true' not in r[1], r[1][:200])
    K.front_log(st, clear=True)
    d = cli.call('install', {'product': 'webgbooking', 'pack': 'studio'})
    fl = K.front_log(st)
    check('P9 Install brings the real Studio, switched on', d['ok'] is True and studio(st) == '1:webgbooking', (d, studio(st)))
    check('P10 the key travels in the header, never in an address', fl and S['key'] not in json.dumps(fl) and all('key=' not in e['path'] for e in fl), fl)
    h = cli.page()
    check('P11 now Studio is installed: no Install left, and the strip shows its screens and Packages', 'data-wgl="install"' not in h and 'view=agenda' in h and 'view=packs' in h, text(h)[:300])
    h = cli.s.get(LIST)
    check('P12 the list of the bookings has the entry Packages too', 'view=packs' in h)
    a = cli.s.req('/administrator/index.php?option=com_webgbooking&task=pack.display&pack=studio&view=agenda')
    check('P13 the agenda of Studio opens, writable', a[0] == 200 and 'wgb' in a[1] and K.ph(st, r"return \WebG\Plugin\System\Webgbooking\Service\Licence::readOnly('studio');") is False, (a[0], text(a[1])[:300]))


def g_end(st, z, S):
    """The end of the licence: configuration read only at once, the public booking goes on, the page says it."""
    cli = S['cli']
    K.reset_day(st)
    K.ph(st, "Repo::update('licenses', ['expires' => gmdate('Y-m-d H:i:s', time() - 3600)], ['id' => (int) getenv('L')]); return 1;", {'L': str(S['lid'])})
    cli.call('verify', {'product': 'webgbooking'})
    ro = K.ph(st, r"return [\WebG\Plugin\System\Webgbooking\Service\Licence::readOnly('studio'), array_map(fn ($s) => $s->value, License::packs('webgbooking'))];")
    check('E1 an expired licence: Studio is read only, with no days of grace', ro[0] is True, ro)
    h = cli.page()
    check('E2 the page still opens and offers no Install', 'id="wgbPacks"' in h and 'data-wgl="install"' not in h, text(h)[:300])
    a = cli.s.req('/administrator/index.php?option=com_webgbooking&task=pack.display&pack=studio&view=agenda')
    check('E3 the agenda can still be read', a[0] == 200, a[0])
    pub = lib.Sess('http://127.0.0.1:%d' % st.port).req('/')
    check('E4 the site answers', pub[0] == 200, pub[0])
    K.ph(st, "Repo::update('licenses', ['expires' => gmdate('Y-m-d H:i:s', time() + 365 * 86400)], ['id' => (int) getenv('L')]); return 1;", {'L': str(S['lid'])})
    K.reset_day(st)
    cli.call('verify', {'product': 'webgbooking'})
    check('E5 renewed: writable again', K.ph(st, r"return \WebG\Plugin\System\Webgbooking\Service\Licence::readOnly('studio');") is False)


def g_clinica(st, z, S):
    """A licence with Studio and Clinica (as Clinica is sold): the two buttons, and Clinica that waits for Studio."""
    check('K0 the package Clinica is built from its sources', bool(CLINICA), _b.stdout + _b.stderr)
    if not CLINICA:
        return
    cli = S['cli']
    release(st, CLINICA, 'webgbooking-advance-clinica')
    key = K.ph(st, r"""$n = Repo::now();
Repo::insert('plans', ['title' => 'Clinica with Studio', 'code' => 'adv-both', 'product_codes' => json_encode(['webgbooking-advance-studio', 'webgbooking-advance-clinica']), 'category_ids' => '[]', 'sites' => 3, 'months' => 12, 'price_cents' => 29000,
    'currency' => 'EUR', 'vat_included' => 1, 'vat_rate' => 22, 'pick' => 0, 'visible' => 1, 'state' => 1, 'ordering' => 1, 'created' => $n, 'modified' => $n]);
return Licenser::issue(['plan' => 'adv-both', 'email' => 'clinica@example.com', 'name' => 'Clinica Prova', 'months' => 12])['key'];""")
    K.KEYS.append(key)
    eid = st.sql("SELECT extension_id FROM %sextensions WHERE type='plugin' AND element='studio'" % st.P)
    st.jx('cd /var/www/html && echo yes | HTTP_HOST=localhost php cli/joomla.php extension:remove %s 2>&1 | tail -1' % eid, user='www-data')
    K.reset_day(st)
    cli.page()
    d = cli.call('activate', {'product': 'webgbooking', 'key': key, 'auto': '1'})
    h = cli.page()
    check('K1 the key of Clinica switches both on: two buttons', d['ok'] is True and studio(st) == '' and len(re.findall(r'data-wgl="install"', h)) == 2, (d, re.findall(r'data-wgl="install"[^>]*', h)))
    d = cli.call('install', {'product': 'webgbooking', 'pack': 'clinica'})
    check('K2 the page says to install Studio first; who tries Clinica anyway is refused', 'id="wgbStudioFirst"' in h and 'Install Studio first' in h and d['ok'] is False and studio(st, 'clinica') == '', d)
    d = [cli.call('install', {'product': 'webgbooking', 'pack': p}) for p in ('studio', 'clinica')]
    h = cli.page()
    check('K3 Studio and then Clinica: both installed and switched on, no button left', all(x['ok'] is True for x in d) and studio(st) == studio(st, 'clinica') == '1:webgbooking' and 'data-wgl="install"' not in h and 'wgbStudioFirst' not in h, d)
    r = K.ph(st, r"return [\WebG\Plugin\System\Webgbooking\Service\Licence::readOnly('clinica'), \WebG\Plugin\System\Webgbooking\Service\Capabilities::limits()];")
    check('K4 with the attestation of the licence Clinica is on: places, rooms and equipment without a limit', r[0] is False and r[1] == {'operators': None, 'locations': None, 'resources': None}, r)
    a = cli.s.req('/administrator/index.php?option=com_webgbooking&task=pack.display&pack=clinica')
    check('K5 its page opens and nothing is missing', a[0] == 200 and 'nothing is missing' in a[1] and 'no valid licence' not in a[1], (a[0], text(a[1])[:300]))
    S['key2'] = key


def g_clean(st, z, S):
    zf = zipfile.ZipFile(CORE)
    names = [n for n in zf.namelist() if not n.startswith('libs/')]
    blob = b''.join(zf.read(n) for n in names)
    inner = b''.join(zipfile.ZipFile(io.BytesIO(zf.read(n))).read(m) for n in names if n.endswith('.zip') for m in zipfile.ZipFile(io.BytesIO(zf.read(n))).namelist())
    check('C1 the core holds no key and no address of the checks of the licence', not re.search(rb'wgk_[A-Za-z0-9]{8}|updates\.attest|updates\.webg\.it|wga1\.', blob + inner))
    e = php_errors(st)
    check('C2 no PHP error of ours in the log', not e, e[:4])
    logs = st.jx('cat /var/www/html/administrator/logs/*.php 2>/dev/null') + sh(['docker', 'logs', st.j])
    check('C3 the key is in no log', S['key'] not in logs and S.get('key2', S['key']) not in logs)


def main():
    st = lib_packs.PackStack('6', PORT)
    work = tempfile.mkdtemp(prefix='wgbpacks_')
    z = {'client': CORE, 'core': CORE, 'manager': newest(KIT, 'pkg_webglicense_manager-*.zip')}
    S = {'work': work}
    try:
        os.makedirs(os.path.join(work, 'data'))
        st.up(os.path.join(work, 'data'))
        st.sql("UPDATE %sextensions SET enabled=0 WHERE type='plugin' AND folder='behaviour' AND element IN ('compat','compat6')" % st.P)
        K.g_setup_static = lambda *a: None            # what the release files of the licence say is the matter of their own suite
        for g in (g_library, g_plain, K.g_setup, g_studio_release, g_page, g_end, g_clinica, g_clean):
            print('---- ' + g.__name__, flush=True)
            try:
                g(st, z, S)
            except Exception as e:
                import traceback
                traceback.print_exc()
                check('CRASH in ' + g.__name__, False, repr(e))
        print('RESULT pass=%d fail=%d' % (lib.RES['pass'], lib.RES['fail']))
        return 0 if lib.RES['fail'] == 0 else 1
    finally:
        shutil.rmtree(work, ignore_errors=True)
        if '--keep' not in sys.argv:
            st.down()


if __name__ == '__main__':
    sys.exit(main())
