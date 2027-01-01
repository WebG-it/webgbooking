"""0.40.2: the search of the service cards finds a service by its speciality too (Marco, 01-01-2027).

- K1-K2 (data): the column "keywords" comes back with an update of the package on a site that lacks it; the panel saves it.
- S1-S9 (search), in a real Chromium on the real element template and the real find.js: part of a word, keywords, category,
  the name of the person (also when only one takes the service), capitals and accents, one to three letters = start of a word.

Usage: python t_v402.py <port> <prefix>   (Playwright with Chromium on the machine that runs the test)
"""
import glob
import os
from wgbtest import *
from t_admin_lib import admin_login, post_pairs, FormParser
from playwright.sync_api import sync_playwright

TBL, OPS, SO = 'joom_webgbooking_eventtypes', 'joom_webgbooking_operators', 'joom_webgbooking_service_operator'
HERE = os.path.dirname(os.path.abspath(__file__))


def q(v):
    return "'" + str(v).replace('\\', '\\\\').replace("'", "''") + "'"


def column():
    return sql("SHOW COLUMNS FROM %s LIKE 'keywords'" % TBL)


reset_env()
# ------------------------------------------------------------------------------------------------ K: the column and the panel
if column():
    sql('ALTER TABLE %s DROP COLUMN keywords' % TBL)
zips = sorted(glob.glob(os.path.join(HERE, '..', '..', 'dist', 'pkg_webgbooking-*.zip')), key=os.path.getmtime)
sh(['docker', 'cp', zips[-1], J + ':/tmp/upd.zip'])
jx('cd /var/www/html && php cli/joomla.php extension:install --path=/tmp/upd.zip')
check('K1 an update on a site without the column adds it', 'keywords' in column(), column())

sql("DELETE FROM %s WHERE slug LIKE 't402-%%'" % TBL)
sql("DELETE FROM %s WHERE slug LIKE 't402-%%'" % OPS)


def service(slug, title, keywords='', category=''):
    sql("INSERT INTO %s (slug,title,description,state,listed,duration,location,keywords,category,custom_fields,created,modified) "
        "VALUES (%s,%s,'',1,1,'30','place',%s,%s,'',NOW(),NOW())" % (TBL, q(slug), q(title), q(keywords), q(category)))
    return int(sql('SELECT id FROM %s WHERE slug=%s' % (TBL, q(slug))))


def person(slug, name, sid):
    sql('INSERT INTO %s (title,slug,state,ordering) VALUES (%s,%s,1,9)' % (OPS, q(name), q(slug)))
    oid = int(sql('SELECT id FROM %s WHERE slug=%s' % (OPS, q(slug))))
    sql('INSERT INTO %s (service_id,operator_id) VALUES (%d,%d)' % (SO, sid, oid))


orl = service('t402-orl', 'Visita specialistica ORL', 'otorinolaringoiatria otorino ORL orecchio naso gola')
card = service('t402-cardio', 'Visita cardiologica + ECG', 'cardiologia cardiologo cuore', 'Cardiologia')
botox = service('t402-botox', 'Trattamento infiltrativo Botox', 'medicina estetica')
eco = service('t402-eco', 'Ecocolordoppler aorta', 'chirurgia vascolare')
cat = service('t402-cat', 'Seduta', '', 'Fisioterapia')
person('t402-provetti', 'Dott. Nicolò Provetti', orl)
person('t402-prova', 'Dott. Aldo Prova', card)
person('t402-saggio', 'Dott. Elio Saggio', card)

harness = open(os.path.join(HERE, 'mock', 'render_el.php'), encoding='utf-8').read()
harness = harness[:harness.index('$configs = ')].replace('elements/booking/templates/template.php', 'elements/services/templates/template.php')
harness += """
@mkdir('/var/www/html/wgbtest', 0777, true);
$assets = '/plugins/system/webgbooking/yootheme/elements/booking/assets';
$html = render_element(['show_search' => true, 'only' => [%s], 'columns' => '3']);
file_put_contents('/var/www/html/wgbtest/find.html', '<!doctype html><html lang="it"><head><meta charset="utf-8"><link rel="stylesheet" href="' . $assets . '/uikit/css/uikit.min.css"></head><body>' . $html . '<script src="' . $assets . '/find.js"></script></body></html>');
""" % ','.join(str(i) for i in (orl, card, botox, eco, cat))
sh(['docker', 'exec', '-i', J, 'sh', '-c', 'cat > /tmp/mock/render_find.php'], harness.encode())
out = jx('php /tmp/mock/render_find.php; chmod -R a+rX /var/www/html/wgbtest')

with sync_playwright() as p:
    b = p.chromium.launch(headless=True)
    g = b.new_page()
    g.goto(BASE + '/wgbtest/find.html', wait_until='networkidle')

    def found(text):
        g.fill('[data-wgb-find-input]', text)
        return sorted(g.evaluate("()=>[...document.querySelectorAll('[data-wgb-find]')].filter(c=>!c.hidden).map(c=>c.querySelector('.el-title').textContent.trim())"))

    ORL, CARD, ECO, CAT = 'Visita specialistica ORL', 'Visita cardiologica + ECG', 'Ecocolordoppler aorta', 'Seduta'
    check('S0 all five cards are there with an empty field', len(found('')) == 5, (found(''), out[-400:]))
    for name, words, want in (
            ('S1 "oto", "otorino", "orl" find the ear-nose-throat visit only', ('oto', 'otorino', 'orl', 'OTORINO'), [ORL]),
            ('S2 the speciality of the keywords: "cardio", "cuore"', ('cardio', 'cuore'), [CARD]),
            ('S3 part of a word from four letters: "doppler", "laringo"', ('doppler',), [ECO]),
            ('S4 part of a word: "laringo"', ('laringo',), [ORL]),
            ('S5 the category', ('fisio',), [CAT]),
            ('S6 the only person of a service, without accents', ('nicolo', 'NICOLÒ provetti'), [ORL]),
            ('S7 one of two people', ('saggio',), [CARD]),
            ('S8 two words, both needed', ('visita cuore',), [CARD])):
        got = [(w, found(w)) for w in words]
        check(name, all(r == want for _, r in got), got)
    found('zzz')
    check('S9 nothing found is said', g.locator('[data-wgb-find-none]').is_visible())

    b.close()

# the panel keeps what is written in the field (the form of the page, sent back as the browser sends it)
adm = admin_login()
edit = BASE + '/administrator/index.php?option=com_webgbooking&task=eventtype.edit&id=%d' % eco
fp = FormParser()
fp.feed(adm.get(edit))
has = any(k == 'jform[keywords]' for k, v in fp.pairs)
pairs = [(k, v) for k, v in fp.pairs if k not in ('jform[keywords]', 'task')] + [('jform[keywords]', '  angiologo   <b>vene</b> '), ('task', 'eventtype.apply')]
post_pairs(adm, urllib.parse.urljoin(BASE + '/administrator/', fp.action), pairs)
saved = sql('SELECT keywords FROM %s WHERE id=%d' % (TBL, eco))
check('K2 the panel has the field and saves it cleaned', has and saved == 'angiologo vene', (has, saved))

sql("DELETE FROM %s WHERE slug LIKE 't402-%%'" % TBL)
sql("DELETE FROM %s WHERE operator_id IN (SELECT id FROM %s WHERE slug LIKE 't402-%%')" % (SO, OPS))
sql("DELETE FROM %s WHERE slug LIKE 't402-%%'" % OPS)
print('RESULT pass=%d fail=%d' % (RES['pass'], RES['fail']))
