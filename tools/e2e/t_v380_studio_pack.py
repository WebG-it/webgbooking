"""0.38.0 S1-1, the first paid package as an empty shell: WebG Booking Advance: Studio (plg_webgbooking_studio, repo private
WebG-it/webgbooking-advance) installs on Joomla 6 AFTER the core, declares itself in Capabilities, only READS the licence
question, and the core ignores it when it is off. Plus the build gate of the core: no file of a paid package in src/ or in the package.
The package is built from a clone of the private repo (WGB_ADVANCE_DIR, default ../webgbooking-advance);
the plugin of the test kit (mock/probe) plays the licence plugin. Never installs anything on a real site.
  python t_v380_studio_pack.py <port> <prefix>      (run after redeploy.sh)"""
import sys, os, json, re, io, shutil, subprocess, tempfile, zipfile, hashlib
from wgbtest import *

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
ADV = os.environ.get('WGB_ADVANCE_DIR', os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', 'webgbooking-advance'))
V = lambda p, **k: dict({'state': 'valid', 'pack': p, 'domain': 'x.test', 'expires': 4102444800, 'checked_at': 1796000000}, **k)


def build_probe():
    buf = io.BytesIO()
    base = os.path.join(HERE, 'mock', 'probe')
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
        for root, _, files in os.walk(base):
            for f in files:
                p = os.path.join(root, f)
                z.write(p, os.path.relpath(p, base).replace(os.sep, '/'))
    return buf.getvalue()


def cfg_set(d):
    sh(['docker', 'exec', '-i', J, 'sh', '-c', 'cat > /tmp/wgb_probe.cfg; chmod 644 /tmp/wgb_probe.cfg'], inp=json.dumps(d).encode())


def unit(op, arg=None, lang='it-IT'):
    out = jx("php /tmp/mock/events_unit.php %s '%s' %s" % (op, json.dumps(arg if arg is not None else None), lang)).strip().splitlines()
    for l in reversed(out):
        try:
            return json.loads(l)
        except Exception:
            continue
    return {'raw': out[-3:] if out else ''}


def ext_enable(folder, element, on):
    sql("UPDATE joom_extensions SET enabled=%d WHERE element='%s' AND folder='%s'" % (1 if on else 0, element, folder))


def php_errors():
    """Lines with a PHP problem in the Apache log (count), to see that switching the package on and off adds none."""
    return int(jx("grep -c -E 'PHP (Fatal|Parse|Warning|Notice|Deprecated)' /var/log/apache2/error.log 2>/dev/null || echo 0").strip().splitlines()[-1] or 0)


# ------------------------------------------------------------------ A. the package, built from the private repo
r = subprocess.run([sys.executable, 'build.py'], cwd=ADV, capture_output=True, text=True)
m = re.search(r'file\s+(.+\.zip)\s+sha256\s+([0-9a-f]{64})', r.stdout.replace('\r', ''), re.S)
check('A1 the private repo builds plg_webgbooking_studio from its build.py', r.returncode == 0 and bool(m), r.stdout + r.stderr)
zpath = m.group(1).strip()
data = open(zpath, 'rb').read()
check('A2 the zip is the one named in the output (sha256) and the version is 1.0.0', hashlib.sha256(data).hexdigest() == m.group(2) and zpath.endswith('plg_webgbooking_studio-1.0.0.zip'))
z = zipfile.ZipFile(io.BytesIO(data))
xml = z.read('studio.xml').decode('utf-8')
check('A3 manifest: plugin of the group webgbooking, method upgrade, namespace Studio, dlid prefix key=',
      'type="plugin" group="webgbooking" method="upgrade"' in xml and 'WebG\\Plugin\\Webgbooking\\Studio</namespace>' in xml and '<dlid prefix="key=" suffix=""/>' in xml, xml[:300])
check('A4 manifest: update server of Licenze with www, product webgbooking-advance-studio, &amp; in the XML, JED licence elements, name WebG Booking Advance: Studio',
      'https://www.webg.it/index.php?option=com_webglicense&amp;task=updates.xml&amp;product=webgbooking-advance-studio&amp;format=raw' in xml and '<licence>' in xml and '<license>' in xml
      and 'PLG_WEBGBOOKING_STUDIO="WebG Booking Advance: Studio"' in z.read('language/en-GB/plg_webgbooking_studio.sys.ini').decode('utf-8')
      and 'PLG_WEBGBOOKING_STUDIO="WebG Booking Advance: Studio"' in z.read('language/it-IT/plg_webgbooking_studio.sys.ini').decode('utf-8'))
check('A5 every PHP file of the package has the _JEXEC guard, none uses unserialize, no key or token in it',
      all("_JEXEC" in z.read(n).decode('utf-8') and 'unserialize' not in z.read(n).decode('utf-8') for n in z.namelist() if n.endswith('.php'))
      and not any(re.search(r'(?i)(api[_-]?key|secret|token|password)\s*[=:]\s*[\'"][^\'"]{8,}', z.read(n).decode('utf-8', 'replace')) for n in z.namelist()))

reset_env()
sh(['docker', 'exec', '-i', J, 'sh', '-c', 'cat > /tmp/probe.zip'], inp=build_probe())
jx('cd /var/www/html && php cli/joomla.php extension:install --path=/tmp/probe.zip 2>&1 | tail -1')
ext_enable('webgbooking', 'probe', False)
cfg_set({})
D_M1, D_M2 = day(1), day(20)
base_month = month('', D_M1, D_M2)
check('A6 baseline: the core alone answers a month of slots, no package declared', bool(base_month) and unit('caps').get('declared') == [])
err0 = php_errors()

# ------------------------------------------------------------------ B. install after the core (Joomla 6, compat6 off)
sql("DELETE FROM joom_extensions WHERE element='studio' AND folder='webgbooking'")
sh(['docker', 'exec', '-i', J, 'sh', '-c', 'cat > /tmp/studio.zip'], inp=data)
out = jx('cd /var/www/html && php cli/joomla.php extension:install --path=/tmp/studio.zip 2>&1 | tail -3')
check('B1 the package installs without errors', 'installed successfully' in out and 'rror' not in out.replace('0 errors', ''), out)
check('B2 it is a plugin of the group webgbooking, element studio, name WebG Booking Advance: Studio',
      sql("SELECT COUNT(*) FROM joom_extensions WHERE type='plugin' AND folder='webgbooking' AND element='studio' AND name='PLG_WEBGBOOKING_STUDIO'") == '1')
compat = sql("SELECT enabled FROM joom_extensions WHERE type='plugin' AND folder='behaviour' AND element='compat'")
check('B3 Behaviour - Backward Compatibility is OFF on this Joomla (the proof is on Joomla 6 pure)', compat in ('', '0'), compat)
check('B4 the update server of Licenze is registered for it, with www', sql("SELECT COUNT(*) FROM joom_update_sites WHERE location LIKE 'https://www.webg.it/index.php?option=com_webglicense&task=updates.xml&product=webgbooking-advance-studio&format=raw'") == '1',
      sql("SELECT location FROM joom_update_sites WHERE location LIKE '%glicense%'"))
check('B4b FIRST install: the plugin switched itself on (enabled = 1), nothing to do by hand', sql("SELECT enabled FROM joom_extensions WHERE type='plugin' AND folder='webgbooking' AND element='studio'") == '1')
ext_enable('webgbooking', 'studio', False)
sh(['docker', 'exec', '-i', J, 'sh', '-c', 'cat > /tmp/studio.zip'], inp=data)
out2 = jx('cd /var/www/html && php cli/joomla.php extension:install --path=/tmp/studio.zip 2>&1 | tail -3')
check('B4c an UPDATE (same package over itself) does not switch on what the user switched off (enabled stays 0)', 'successfully' in out2 and sql("SELECT enabled FROM joom_extensions WHERE type='plugin' AND folder='webgbooking' AND element='studio'") == '0', out2)
ext_enable('webgbooking', 'studio', True)
check('B5 the manifest is studio.xml (the name Joomla needs to map the namespace) and the language files are installed (both languages)',
      all(jx('test -f /var/www/html/plugins/webgbooking/studio/%s && echo y' % f).strip() == 'y' for f in ('studio.xml', 'language/en-GB/plg_webgbooking_studio.sys.ini', 'language/it-IT/plg_webgbooking_studio.sys.ini')))

# ------------------------------------------------------------------ C. declared in Capabilities, licence only read
u = unit('caps')
check('C1 Studio alone: Capabilities declares pack.studio and operators.multi for the pack "studio"', u.get('declared') == {'studio': ['pack.studio', 'operators.multi']}, u)
check('C2 with no licence plugin the pack is off (unknown), no capability is on, limits as without a package', u.get('all') == [] and u.get('off') == ['studio'] and u.get('limits') == {'operators': 1, 'locations': 1, 'resources': 0}, u)
l = unit('licence', 'studio')
check('C3 Studio does not set the licence state: with no licence plugin "studio" stays unknown, off, read only, public booking goes on', l.get('state') == 'unknown' and l.get('on') is False and l.get('readOnly') is True and l.get('public') is True, l)
check('C4 Studio alone changes nothing for the visitor: the month of slots is the same as without it', month('', D_M1, D_M2) == base_month)
ext_enable('webgbooking', 'probe', True)
cfg_set({'licence': {'studio': V('studio')}})
u = unit('caps')
check('C5 the licence plugin (here the test kit) answers valid: pack.studio and operators.multi are ON (S1-4: more than one operator), locations and resources stay limited', u.get('all') == ['pack.studio', 'operators.multi'] and u.get('off') == [] and u.get('limits') == {'operators': None, 'locations': 1, 'resources': 0}, u)
cfg_set({'licence': {'studio': {'state': 'expired', 'pack': 'studio', 'expires': 1793000000}}})
u = unit('caps')
check('C6 licence expired: the capability is off, the pack is listed off', u.get('all') == [] and u.get('off') == ['studio'], u)
cfg_set({'licence': {'studio': {'state': 'valid', 'pack': 'clinica'}}})
check('C7 an answer for ANOTHER pack is not taken for Studio: unknown', unit('licence', 'studio').get('state') == 'unknown')
cfg_set({'licence': {'studio': V('studio')}})
check('C8 with the package on and licensed the month of slots is still the same (it changes no slot)', month('', D_M1, D_M2) == base_month)

# ------------------------------------------------------------------ D. the core ignores the plugin when it is off
ext_enable('webgbooking', 'studio', False)
u = unit('caps')
check('D1 Studio switched off: nothing declared, no capability, no pack off', u.get('declared') == [] and u.get('all') == [] and u.get('off') == [], u)
check('D2 Studio off: the month of slots is the same, the widget still has no "steps" key', month('', D_M1, D_M2) == base_month and 'steps' not in page_cfg('def'))
Dd = day(9)
while datetime.date.fromisoformat(Dd).weekday() >= 5:
    Dd = (datetime.date.fromisoformat(Dd) + datetime.timedelta(days=1)).isoformat()
r = book('def', Dd, '09:00', email='studio-off@example.invalid')
check('D3 Studio off: a public booking works and is stored', r.get('ok') is True and sql("SELECT COUNT(*) FROM joom_webgbooking_bookings WHERE customer_email='studio-off@example.invalid'") == '1', r)
ext_enable('webgbooking', 'studio', True)
u = unit('caps')
check('D4 switched on again: declared and on again (probe says valid)', u.get('declared') == {'studio': ['pack.studio', 'operators.multi']} and u.get('all') == ['pack.studio', 'operators.multi'], u)
r = book('def', Dd, '09:30', email='studio-on@example.invalid')
check('D5 Studio on: a public booking works and is stored', r.get('ok') is True and sql("SELECT COUNT(*) FROM joom_webgbooking_bookings WHERE customer_email='studio-on@example.invalid'") == '1', r)
check('D6 no PHP error in the Apache log after installing, switching on and off, asking Capabilities and booking', php_errors() == err0, (err0, php_errors()))

# ------------------------------------------------------------------ E. the build gate of the core
def core_zip_path():
    ver = re.search(r'<version>([^<]+)', open(os.path.join(ROOT, 'src', 'pkg_webgbooking', 'pkg_webgbooking.xml'), encoding='utf-8').read()).group(1)
    subprocess.run([sys.executable, os.path.join(ROOT, 'tools', 'build.py')], capture_output=True)
    return os.path.join(ROOT, 'dist', 'pkg_webgbooking-%s.zip' % ver)


def core_copy():
    tmp = tempfile.mkdtemp(prefix='wgb_build_gate_')
    shutil.copytree(os.path.join(ROOT, 'src'), os.path.join(tmp, 'src'), ignore=shutil.ignore_patterns('packages'))
    os.makedirs(os.path.join(tmp, 'tools'))
    for f in ('build.py', 'lang_check.py'):
        shutil.copy(os.path.join(ROOT, 'tools', f), os.path.join(tmp, 'tools', f))
    return tmp


def run_build(tmp):
    r = subprocess.run([sys.executable, os.path.join(tmp, 'tools', 'build.py')], capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr


tmp = core_copy()
try:
    rc, o = run_build(tmp)
    check('E1 a copy of the core builds as it is (the gate does not stop a clean tree)', rc == 0 and 'sha256' in o, o[-300:])
    clean_sha = re.search(r'sha256\s+([0-9a-f]{64})', o).group(1) if rc == 0 else ''
    check('E2 the package of the clean copy has the same sha256 as the package built from the worktree (the gate does not change the package)',
          clean_sha == hashlib.sha256(open(core_zip_path(), 'rb').read()).hexdigest(), clean_sha)
    # a paid package folder inside src/
    shutil.copytree(os.path.join(ADV, 'src', 'plg_webgbooking_studio'), os.path.join(tmp, 'src', 'plg_webgbooking_studio'))
    rc, o = run_build(tmp)
    check('E3 a folder src/plg_webgbooking_studio makes the build FAIL and names it', rc != 0 and 'plg_webgbooking_studio' in o and 'paid package' in o, o[-300:])
    shutil.rmtree(os.path.join(tmp, 'src', 'plg_webgbooking_studio'))
    # the namespace of a paid package in a file of the core
    p = os.path.join(tmp, 'src', 'plg_system_webgbooking', 'src', 'Service', 'Capabilities.php')
    open(p, 'a', encoding='utf-8').write("\n// use WebG\\Plugin\\Webgbooking\\Clinica\\Extension\\Clinica;\n")
    rc, o = run_build(tmp)
    check('E4 the namespace WebG\\Plugin\\Webgbooking\\<Pack> in a file of src/ makes the build FAIL', rc != 0 and 'namespace of a paid package' in o, o[-300:])
    shutil.copy(os.path.join(ROOT, 'src', 'plg_system_webgbooking', 'src', 'Service', 'Capabilities.php'), p)
    # a file of a paid package slipped into a child
    open(os.path.join(tmp, 'src', 'com_webgbooking', 'webgbooking_clinica.xml'), 'w').write('<extension/>')
    rc, o = run_build(tmp)
    check('E5 a file webgbooking_clinica.xml inside a child makes the build FAIL', rc != 0 and 'webgbooking_clinica.xml' in o, o[-300:])
    os.remove(os.path.join(tmp, 'src', 'com_webgbooking', 'webgbooking_clinica.xml'))
    rc, o = run_build(tmp)
    check('E6 back to clean: the build passes again', rc == 0, o[-300:])
finally:
    shutil.rmtree(tmp, ignore_errors=True)
check('E7 nothing of the paid package is in the core of the worktree (src/ and tools/e2e/mock/probe only has the test kit)',
      not any(d.startswith('plg_webgbooking_') for d in os.listdir(os.path.join(ROOT, 'src'))))
bad = [n for n in zipfile.ZipFile(core_zip_path()).namelist() if 'studio' in n.lower() or 'clinica' in n.lower()]
check('E8 the finished package of the core has no entry named studio or clinica', bad == [], bad)

# ------------------------------------------------------------------ F. clean up: Studio out, the test kit off, the core as before
eid = sql("SELECT extension_id FROM joom_extensions WHERE type='plugin' AND folder='webgbooking' AND element='studio'")
out = jx('cd /var/www/html && php cli/joomla.php extension:remove %s --no-interaction 2>&1 | tail -2' % eid) if eid else ''
check('F1 Studio uninstalls cleanly', sql("SELECT COUNT(*) FROM joom_extensions WHERE folder='webgbooking' AND element='studio'") == '0', out)
sql('DELETE FROM joom_webgbooking_bookings')
cfg_set({})
ext_enable('webgbooking', 'probe', False)
check('F2 the core answers as before: no package declared, same month of slots', unit('caps').get('declared') == [] and month('', D_M1, D_M2) == base_month)
print('RESULT pass=%d fail=%d' % (RES['pass'], RES['fail']))
