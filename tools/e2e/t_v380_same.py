"""0.38.0 S1-0: with ONE operator the slots are identical to the published release (0.37.0).
Installs the old package, reads the slots of the next 60 days for every test element (mock/configs.json, 43 of them) and for two saved event
types (one with a duration and a buffer of its own), installs the new package, reads them again and compares. Leaves the NEW package installed.
Usage: python t_v380_same.py <port> <container-prefix> <old-zip> [new-zip]
  old-zip: the published 0.37.0 package (git show main:dist/pkg_webgbooking-0.37.0.zip > old.zip); new-zip: default the newest in dist/"""
import sys, os, re, json, html, glob
from wgbtest import *

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
args = [a for a in sys.argv[1:] if not a.startswith('--')]
OLD = args[2]
zips = sorted(glob.glob(os.path.join(ROOT, 'dist', 'pkg_webgbooking-*.zip')), key=lambda p: [int(x) for x in re.findall(r'\d+', os.path.basename(p))])
NEW = args[3] if len(args) > 3 else zips[-1]
TBL = 'joom_webgbooking_eventtypes'


def install(zp):
    sh(['docker', 'cp', zp, J + ':/tmp/pkg.zip'])
    out = sh(['docker', 'exec', '-w', '/var/www/html', J, 'php', 'cli/joomla.php', 'extension:install', '--path=/tmp/pkg.zip'])
    jx('php /tmp/mock/init.php >/dev/null')
    return 'successfully' in out


def direct_cfg(slug):
    st, h, b = http_get('/prenota/' + slug)
    return json.loads(html.unescape(re.search(r'data-wgb="([^"]+)"', b).group(1)))


def collect():
    jx('rm -rf /var/www/html/wgbtest; php /tmp/mock/render_el.php /tmp/mock/configs.json >/dev/null; chmod -R a+rX /var/www/html/wgbtest')
    out = {}
    for name in json.load(open(os.path.join(ROOT, 'tools', 'e2e', 'mock', 'configs.json'))):
        try:
            out['el:' + name] = month(page_cfg(name)['ev'], day(1), day(60))
        except Exception as e:
            out['el:' + name] = 'ERR ' + str(e)[:80]
    for slug in ('dir-uno', 'dir-due'):
        out['svc:' + slug] = month(direct_cfg(slug)['ev'], day(1), day(60))
    return out


reset_env()
sql('DELETE FROM joom_webgbooking_service_operator')
sql('DELETE FROM joom_webgbooking_schedules')
sql('DELETE FROM joom_webgbooking_exceptions')
sql('DELETE FROM joom_webgbooking_service_resource')
sql('DELETE FROM joom_webgbooking_resources')
sql('DELETE FROM joom_webgbooking_operators WHERE is_default=0')
sql('DELETE FROM %s' % TBL)
def add_service(slug, **kw):
    f = dict(slug=slug, title=slug, description='', state=1, listed=1, duration='30', buffer_before='', buffer_after='', location='phone',
             avail_start='', avail_end='', avail_days='', avail_notice='', avail_window='', price_amount='', price_currency='', price_label='',
             custom_fields='', staff_to='', redirect_url='', confirm_manual=0, allow_guest=1, show_newsletter=0, ordering=0)
    f.update(kw)
    sql("INSERT INTO %s (%s,created,modified) VALUES (%s,NOW(),NOW())" % (TBL, ','.join(f), ','.join("'" + str(v) + "'" for v in f.values())))


add_service('dir-uno')
add_service('dir-due', duration='45', buffer_before='15')
# a few bookings, so the busy times are part of the comparison
for d, t in ((3, '10:00'), (3, '11:00'), (7, '09:00'), (9, '15:30')):
    sql("INSERT INTO joom_webgbooking_bookings (created,booking_date,booking_time,customer_name,customer_email,status,duration_min,buffer_before,buffer_after) VALUES (UTC_TIMESTAMP(),'%s','%s','X','x@example.invalid','confirmed',30,0,0)" % (day(d), t))

check('S0 the old package installs', install(OLD))
jx(RENDER)
old = collect()
check('S1 the old package gives slots for the elements and the services', sum(1 for v in old.values() if isinstance(v, dict) and v) >= 40, [k for k, v in old.items() if not v][:5])
check('S2 the new package installs over it', install(NEW))
new = collect()
bad = [k for k in old if old[k] != new.get(k)]
check('S3 one operator: the slots of %d elements and services over 60 days are identical to 0.37.0' % len(old), not bad, bad[:5])
check('S4 the new schema is there (link table) and the default operator and place are still the only ones',
      sql("SELECT COUNT(*) FROM information_schema.TABLES WHERE TABLE_SCHEMA='joomla' AND TABLE_NAME='joom_webgbooking_booking_resource'") == '1'
      and sql('SELECT COUNT(*) FROM joom_webgbooking_operators') == '1' and sql('SELECT COUNT(*) FROM joom_webgbooking_locations') == '1', '')
# S1-12b: the default place migrated with a frozen zone (Migration0370 wrote the zone of the site of that day; a site set up in UTC and corrected
# to Europe/Rome afterwards keeps timezone=UTC): the window of the site is read in the clock of the site, so the slots do not move. A zone far
# from any plausible site zone, so the check holds whatever offset the test site has.
sql("UPDATE joom_webgbooking_locations SET timezone='Pacific/Kiritimati' WHERE is_default=1")
frozen = collect()
bad = [k for k in old if old[k] != frozen.get(k)]
check('S5 default place with a frozen zone (Pacific/Kiritimati): the slots of %d elements and services are still identical to 0.37.0' % len(old), not bad, bad[:5])
sql('UPDATE joom_webgbooking_locations SET timezone=NULL WHERE is_default=1')
sql('DELETE FROM %s' % TBL)
sql('DELETE FROM joom_webgbooking_bookings')
print('RESULT pass=%d fail=%d' % (RES['pass'], RES['fail']))
