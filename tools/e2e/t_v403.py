"""0.40.3 + Studio 1.1.1: one search field for the services and the providers of the same page (Marco, 01-01-2027).

- U1-U4: a site with nucleus 0.40.2 and Studio 1.0.0 is taken to 0.40.3 and 1.1.1 by installing over; data stays.
- P1-P3: the panel of the element "providers" (the real element.php) offers the option and hides the own field behind it.
- F1-F9: the two REAL templates in one page with the real find.js, in Chromium.
- O1: Studio 1.1.1 on nucleus 0.40.2 renders as without the option.

Usage: WGB_T403_OLD=<folder with core402.zip and dist/plg_webgbooking_studio-1.0.0.zip> python t_v403.py <port> <prefix>
"""
import glob
import os
from wgbtest import *
from playwright.sync_api import sync_playwright

TBL, OPS, SO = 'joom_webgbooking_eventtypes', 'joom_webgbooking_operators', 'joom_webgbooking_service_operator'
HERE = os.path.dirname(os.path.abspath(__file__))
OLD = os.environ['WGB_T403_OLD']
CORE = os.path.join(HERE, '..', '..', 'dist', 'pkg_webgbooking-0.40.3.zip')
STUDIO = os.path.join(os.environ['WGB_ADVANCE_DIR'], 'dist', 'plg_webgbooking_studio-1.1.1.zip')


def q(v):
    return "'" + str(v).replace('\\', '\\\\').replace("'", "''") + "'"


def install(path):
    sh(['docker', 'cp', path, J + ':/tmp/pkg.zip'])
    return jx('cd /var/www/html && php cli/joomla.php extension:install --path=/tmp/pkg.zip 2>&1 | tail -4')


def version(element, kind):
    return json.loads(sql("SELECT manifest_cache FROM joom_extensions WHERE element='%s' AND type='%s'" % (element, kind)) or '{}').get('version')


def service(slug, title, keywords='', category=''):
    sql("INSERT INTO %s (slug,title,description,state,listed,duration,location,keywords,category,custom_fields,created,modified) "
        "VALUES (%s,%s,'',1,1,'30','place',%s,%s,'',NOW(),NOW())" % (TBL, q(slug), q(title), q(keywords), q(category)))
    return int(sql('SELECT id FROM %s WHERE slug=%s' % (TBL, q(slug))))


def person(slug, name, bio, *sids):
    sql('INSERT INTO %s (title,slug,state,ordering,bio) VALUES (%s,%s,1,9,%s)' % (OPS, q(name), q(slug), q(bio)))
    oid = int(sql('SELECT id FROM %s WHERE slug=%s' % (OPS, q(slug))))
    for sid in sids:
        sql('INSERT INTO %s (service_id,operator_id) VALUES (%d,%d)' % (SO, sid, oid))


HARNESS = open(os.path.join(HERE, 'mock', 'render_el.php'), encoding='utf-8').read()
HARNESS = HARNESS[:HARNESS.index('$configs = ')]
HARNESS = HARNESS.replace('function render_element(array $props): string', 'function render_element(array $props, string $tpl = \'\'): string')
HARNESS = HARNESS.replace('$fn = function () use ($props) {', '$fn = function () use ($props, $tpl) {')
HARNESS = HARNESS.replace("include '/var/www/html/plugins/system/webgbooking/yootheme/elements/booking/templates/template.php';", 'include $tpl;')
SVC = '/var/www/html/plugins/system/webgbooking/yootheme/elements/services/templates/template.php'
PRV = '/var/www/html/plugins/webgbooking/studio/yootheme/elements/providers/templates/template.php'


def render(name, services, providers, only):
    php = HARNESS + """
$lang->load('plg_webgbooking_studio', '/var/www/html/plugins/webgbooking/studio');
@mkdir('/var/www/html/wgbtest', 0777, true);
$assets = '/plugins/system/webgbooking/yootheme/elements/booking/assets';
$html = render_element(json_decode('%s', true) + ['only' => [%s], 'columns' => '3'], '%s') . '<h2>Persone</h2>' . render_element(json_decode('%s', true) + ['columns' => '3', 'show_bio' => true], '%s');
file_put_contents('/var/www/html/wgbtest/%s.html', '<!doctype html><html lang="it"><head><meta charset="utf-8"><link rel="stylesheet" href="' . $assets . '/uikit/css/uikit.min.css"><script src="' . $assets . '/uikit/js/uikit.min.js"></script><script src="' . $assets . '/uikit/js/uikit-icons.min.js"></script></head><body><div class="uk-container">' . $html . '</div></body></html>');
""" % (json.dumps(services), only, SVC, json.dumps(providers), PRV, name)
    sh(['docker', 'exec', '-i', J, 'sh', '-c', 'cat > /tmp/mock/render_403.php'], php.encode())
    return jx('php /tmp/mock/render_403.php 2>&1; chmod -R a+rX /var/www/html/wgbtest')


def panel():
    php = HARNESS + """
$lang->load('plg_webgbooking_studio', '/var/www/html/plugins/webgbooking/studio');
$el = include '/var/www/html/plugins/webgbooking/studio/yootheme/elements/providers/element.php';
echo 'JSON' . json_encode(['fields' => $el['fields'], 'fieldset' => $el['fieldset']]);
"""
    sh(['docker', 'exec', '-i', J, 'sh', '-c', 'cat > /tmp/mock/panel_403.php'], php.encode())
    out = jx('php /tmp/mock/panel_403.php 2>&1')
    return json.loads(out[out.index('JSON') + 4:]), out


reset_env()
sql("UPDATE joom_extensions SET enabled=0 WHERE type='plugin' AND folder='behaviour' AND element LIKE 'compat%'")
# ------------------------------------------------------------------------------------------------ U: from what the site has today
sql("DELETE FROM joom_extensions WHERE element='studio' AND folder='webgbooking'")
jx('rm -rf /var/www/html/plugins/webgbooking/studio')
a = install(os.path.join(OLD, 'core402.zip'))
b = install(os.path.join(OLD, 'dist', 'plg_webgbooking_studio-1.0.0.zip'))
check('U1 the starting point is nucleus 0.40.2 and Studio 1.0.0', (version('pkg_webgbooking', 'package'), version('studio', 'plugin')) == ('0.40.2', '1.0.0'), (a, b))

sql("DELETE FROM %s WHERE slug LIKE 't403-%%'" % TBL)
sql("DELETE FROM %s WHERE operator_id IN (SELECT id FROM %s WHERE slug LIKE 't403-%%')" % (SO, OPS))
sql("DELETE FROM %s WHERE slug LIKE 't403-%%'" % OPS)
orl = service('t403-orl', 'Visita specialistica ORL', 'otorinolaringoiatria otorino ORL orecchio naso gola')
card = service('t403-cardio', 'Visita cardiologica + ECG', 'cardiologia cardiologo cuore', 'Cardiologia')
botox = service('t403-botox', 'Trattamento infiltrativo Botox', 'medicina estetica')
eco = service('t403-eco', 'Ecocolordoppler aorta', 'chirurgia vascolare')
only = ','.join(str(i) for i in (orl, card, botox, eco))
person('t403-provetti', 'Dott. Nicolò Provetti', 'Specialista in audiologia', orl)
person('t403-prova', 'Dott. Aldo Prova', '', card)
person('t403-saggio', 'Dott. Elio Saggio', '', card, botox)

# --------------------------------------------------------------- O: Studio 1.1.1 on the nucleus 0.40.2: the option does nothing
c = install(STUDIO)
out = render('old', {'show_search': True}, {'follow_search': True}, only)
page = jx('cat /var/www/html/wgbtest/old.html')
p_old, raw = panel()
check('O1 Studio 1.1.1 on nucleus 0.40.2: renders, no follow mark, no follow field in the panel, no error',
      version('studio', 'plugin') == '1.1.1' and 'data-wgb-find-follow' not in page and 'Dott. Aldo Prova' in page and 'follow_search' not in p_old['fields'] and 'Error' not in out + raw, (out[-300:], raw[:300]))

before = sql('SELECT COUNT(*) FROM %s' % OPS), sql('SELECT COUNT(*) FROM %s' % TBL)
d = install(CORE)
check('U2 nucleus 0.40.3 installs over 0.40.2', version('pkg_webgbooking', 'package') == '0.40.3', d)
check('U3 Studio is 1.1.1 and still on', version('studio', 'plugin') == '1.1.1' and sql("SELECT enabled FROM joom_extensions WHERE element='studio' AND folder='webgbooking'") == '1', c)
check('U4 providers and services are all there', (sql('SELECT COUNT(*) FROM %s' % OPS), sql('SELECT COUNT(*) FROM %s' % TBL)) == before)

# ------------------------------------------------------------------------------------------------ P: the panel
pn, raw = panel()
f = pn['fields']
check('P1 the panel has "follow_search" as a checkbox with its words translated', f.get('follow_search', {}).get('type') == 'checkbox' and not f['follow_search']['text'].startswith('PLG_'), raw[:400])
check('P2 the own field stays and hides when following', f.get('show_search', {}).get('show') == '!follow_search' and f['search_label']['show'] == 'show_search && !follow_search', f.get('show_search'))
check('P3 the fields are in the first tab', all(k in json.dumps(pn['fieldset']) for k in ('follow_search', 'show_search', 'search_placeholder')))

# ------------------------------------------------------------------------------------------------ F: the page
render('both', {'show_search': True}, {'follow_search': True}, only)
render('off', {'show_search': True}, {}, only)
render('own', {'show_search': True}, {'show_search': True}, only)

ORL, CARD, BOT, ECO = 'Visita specialistica ORL', 'Visita cardiologica + ECG', 'Trattamento infiltrativo Botox', 'Ecocolordoppler aorta'
P1, P2, P3 = 'Dott. Nicolò Provetti', 'Dott. Aldo Prova', 'Dott. Elio Saggio'
with sync_playwright() as p:
    br = p.chromium.launch(headless=True)
    g = br.new_page()
    errors = []
    g.on('pageerror', lambda e: errors.append(str(e)))
    g.on('console', lambda m: errors.append(m.text) if m.type == 'error' and 'favicon' not in m.text and '404' not in m.text else None)

    def titles(scope):
        return g.evaluate("(s)=>[...document.querySelectorAll(s+' [data-wgb-find], '+s+' .el-title')].filter(e=>e.matches('.el-title')&&e.offsetParent!==null).map(e=>e.textContent.trim()).filter(t=>t!=='wgbtest')", scope)   # the site's own default calendar does the other test services

    def found(text, box=0):
        g.locator('[data-wgb-find-input]').nth(box).fill(text)
        return sorted(titles('.wgb-services')), sorted(titles('.wgb-providers'))

    def none():
        return g.locator('[data-wgb-find-none]').nth(0).is_visible()

    g.goto(BASE + '/wgbtest/both.html', wait_until='networkidle')
    check('F0 one field only on the page, everything shown', g.locator('[data-wgb-find-input]').count() == 1 and [len(x) for x in found('')] == [4, 3], found(''))
    got = [(w, found(w), none()) for w in ('oto', 'otorino', 'orl', 'ORL')]
    check('F1 "oto", "otorino", "orl": the ORL visit and its doctor only', all(r == ([ORL], [P1]) and not n for _, r, n in got), got)
    got = [(w, found(w)) for w in ('cardio', 'cuore')]
    check('F2 speciality: the visit and both doctors who do it', all(r == ([CARD], [P2, P3]) for _, r in got), got)
    got = [(w, found(w)) for w in ('nicolo', 'saggio')]
    check('F3 by name: the doctor and what he does', got[0][1] == ([ORL], [P1]) and got[1][1] == (sorted([CARD, BOT]), [P3]), got)
    r, n = found('audiologia'), none()
    check('F4 found only among the doctors (presentation): no "nothing found"', r == ([], [P1]) and not n, (r, n))
    r, n = found('vascolare'), none()
    check('F5 found only among the services: no "nothing found"', r == ([ECO], []) and not n, (r, n))
    r, n = found('zzz'), none()
    check('F6 nothing in either list: said', r == ([], []) and n, (r, n))
    r, n = found(''), none()
    check('F7 empty field shows everything again', [len(x) for x in r] == [4, 3] and not n, (r, n))
    found('orl')
    g.evaluate("()=>{const d=document.querySelector('.wgb-providers');d.outerHTML=d.outerHTML.replace(/ hidden=\"\"/g,'');}")
    g.wait_for_timeout(500)
    check('F8 a list written again (customizer) is filtered with what is in the field', sorted(titles('.wgb-providers')) == [P1], titles('.wgb-providers'))
    g.evaluate("()=>{const b=document.querySelector('.wgb-services [data-wgb-find-box]');b.outerHTML=b.outerHTML;}")
    g.wait_for_timeout(500)
    check('F13 the field written again (customizer) is empty and the doctors are all back', len(titles('.wgb-providers')) == 3, titles('.wgb-providers'))
    g.goto(BASE + '/wgbtest/off.html', wait_until='networkidle')
    r = found('orl')
    check('F9 without the option the doctors stay all there, as before', r == ([ORL], sorted([P1, P2, P3])), r)
    g.goto(BASE + '/wgbtest/own.html', wait_until='networkidle')
    r1, r2 = found('orl', 0), found('saggio', 1)
    check('F10 two own fields: each filters its list only', r1 == ([ORL], sorted([P1, P2, P3])) and r2 == ([ORL], [P3]), (r1, r2))
    render('nobio', {'show_search': True}, {'follow_search': True, 'show_bio': False}, only)
    g.goto(BASE + '/wgbtest/nobio.html', wait_until='networkidle')
    check('F12 presentation not shown: not written in the page either', 'audiologia' not in g.content())
    check('F11 no error in the console', not errors, errors)
    br.close()

sql("DELETE FROM %s WHERE slug LIKE 't403-%%'" % TBL)
sql("DELETE FROM %s WHERE operator_id IN (SELECT id FROM %s WHERE slug LIKE 't403-%%')" % (SO, OPS))
sql("DELETE FROM %s WHERE slug LIKE 't403-%%'" % OPS)
print('RESULT pass=%d fail=%d' % (RES['pass'], RES['fail']))
