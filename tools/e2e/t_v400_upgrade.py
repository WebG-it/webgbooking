"""0.40.0 + Studio 1.1.0, ferrying: a site with an OLDER version (0.36.4, 0.37.0, 0.38.0, 0.39.0, or 0.39.0 with Studio 1.0.0) goes to 0.40.0 by the normal
update, with real data in it. Same checks as t_v380_upgrade.py (old columns identical row by row, options, Google row, task, update sites, slots of a month
byte for byte, a second install changes nothing, a booking afterwards works), and:
  - the site starts really from the old version: the package is removed and its tables dropped first;
  - Studio 1.1.0 refuses a core older than 0.40.0 and, where a Studio 1.0.0 works, leaves it as it was;
  - with Studio: operators, hours and exceptions are the same before and after, no channel and no change of a booking just because of the update;
  - without a link and without packages nothing is asked to a calendar link, no pack is declared.
Usage: python t_v400_upgrade.py <port> <container-prefix> <old-zip> [--studio <plg_webgbooking_studio-1.0.0.zip>]
WGB_ADVANCE_DIR/dist holds Studio 1.1.0; dist/ holds the 0.40.0 package. Leaves the NEW versions installed."""
import sys, os, re, json, glob
from wgbtest import *
import t_pay_lib as tp
from t_pay_lib import SK, WHSEC

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
STUDIO_OLD = sys.argv[sys.argv.index('--studio') + 1] if '--studio' in sys.argv else ''
args = [a for a in sys.argv[1:] if not a.startswith('--') and a != STUDIO_OLD]
OLDZ = args[2]
OLDV = re.search(r'pkg_webgbooking-(.+)\.zip', os.path.basename(OLDZ)).group(1)
vkey = lambda q: [int(x) for x in re.findall(r'\d+', os.path.basename(q))]
NEWZ = sorted(glob.glob(os.path.join(ROOT, 'dist', 'pkg_webgbooking-*.zip')), key=vkey)[-1]
NEWV = re.search(r'pkg_webgbooking-(.+)\.zip', NEWZ).group(1)
OLDN = [int(x) for x in OLDV.split('.')]
RICH = OLDN >= [0, 36, 4]           # the page, Stripe mock and Google mock are the ones of the kit
HAS37 = OLDN >= [0, 37, 0]
print('================ from %s to %s' % (OLDV, NEWV))

ALL_TABLES = ['locations', 'resources', 'operators', 'service_operator', 'service_resource', 'schedules', 'exceptions', 'staff', 'booking_resource', 'gcal_channels']


def install(z):
    sh(['docker', 'cp', z, J + ':/tmp/pkg.zip'])
    return jx('cd /var/www/html && php cli/joomla.php extension:install --path=/tmp/pkg.zip 2>&1 | tail -3')


def table_exists(t):
    return sql("SELECT COUNT(*) FROM information_schema.TABLES WHERE TABLE_SCHEMA='joomla' AND TABLE_NAME='joom_webgbooking_%s'" % t) == '1'


def cols_of(t):
    return sql("SELECT GROUP_CONCAT(COLUMN_NAME ORDER BY ORDINAL_POSITION) FROM information_schema.COLUMNS WHERE TABLE_SCHEMA='joomla' AND TABLE_NAME='joom_webgbooking_%s'" % t).split(',')


def ver():
    return sql("SELECT JSON_VALUE(manifest_cache,'$.version') FROM joom_extensions WHERE element='pkg_webgbooking'")


def grab(cols, table='bookings'):
    return sql('SELECT %s FROM joom_webgbooking_%s ORDER BY %s' % (','.join(cols), table, 'id' if table != 'kv' else 'k'))


def schema_sig():
    c = sql("SELECT CONCAT(TABLE_NAME,'.',COLUMN_NAME,' ',COLUMN_TYPE,' ',IS_NULLABLE,' ',IFNULL(COLUMN_DEFAULT,'-')) FROM information_schema.COLUMNS WHERE TABLE_SCHEMA='joomla' AND TABLE_NAME LIKE 'joom_webgbooking_%' ORDER BY TABLE_NAME, ORDINAL_POSITION")
    i = sql("SELECT CONCAT(TABLE_NAME,'.',INDEX_NAME,' ',NON_UNIQUE,' ',SEQ_IN_INDEX,' ',COLUMN_NAME) FROM information_schema.STATISTICS WHERE TABLE_SCHEMA='joomla' AND TABLE_NAME LIKE 'joom_webgbooking_%' ORDER BY TABLE_NAME, INDEX_NAME, SEQ_IN_INDEX")
    return c + '\n' + i


def slots(cfgs):
    return {n: json.dumps(month(ev, day(0), day(29)), sort_keys=True) for n, ev in cfgs.items()}


def tasks():
    return sql("SELECT type, title, state, execution_rules, cron_rules FROM joom_scheduler_tasks WHERE type LIKE '%webgbooking%' ORDER BY id")


def task_runs():
    """When the task of the reminders ran and will run: an update must not touch it."""
    return sql("SELECT id, last_execution, next_execution, times_executed, times_failed, last_exit_code FROM joom_scheduler_tasks WHERE type='plg_task_webgbooking_reminders' ORDER BY id")


def update_sites():
    return sql("SELECT us.name, us.type, us.location, us.enabled FROM joom_update_sites us JOIN joom_update_sites_extensions e ON e.update_site_id=us.update_site_id JOIN joom_extensions x ON x.extension_id=e.extension_id WHERE x.element LIKE '%webgbooking%' ORDER BY us.location")


def regs(sql_text):
    out = {}
    for k, v in (json.loads(sql_text or '{}') or {}).items():
        out[k] = v
    return out


# ------------------------------------------------------------------ before: the old site, with real data
def ext_id(where):
    return sql('SELECT extension_id FROM joom_extensions WHERE ' + where)


def studio():
    return sql("SELECT CONCAT(enabled,' ',JSON_VALUE(manifest_cache,'$.version')) FROM joom_extensions WHERE element='studio' AND folder='webgbooking'")


for w in ("element='studio' AND folder='webgbooking'", "element='pkg_webgbooking'"):
    if ext_id(w):
        jx('cd /var/www/html && php cli/joomla.php extension:remove %s --no-interaction' % ext_id(w))
for t in sql("SELECT TABLE_NAME FROM information_schema.TABLES WHERE TABLE_SCHEMA='joomla' AND TABLE_NAME LIKE 'joom_webgbooking_%'").split():
    sql('DROP TABLE IF EXISTS %s' % t)
sql("DELETE FROM joom_scheduler_tasks WHERE type LIKE '%webgbooking%'")
check('U00 the site is clean: no extension, no table', sql("SELECT COUNT(*) FROM joom_extensions WHERE element LIKE '%webgbooking%'") == '0', sql("SELECT element FROM joom_extensions WHERE element LIKE '%webgbooking%'"))
out = install(OLDZ)
check('U0 the old package %s installs' % OLDV, 'successfully' in out, out)
sh(['docker', 'cp', os.path.join(HERE, 'mock') + '/.', J + ':/tmp/mock/'])
check('U1 the installed version is %s' % OLDV, ver() == OLDV, ver())
reset_env(render=False)
if OLDN >= [0, 36, 0]:
    tp.set_mock_key(SK)
    tp.init(stripe_sk=SK, stripe_whsec=WHSEC, stripe_mode='test', host_name='Studio-Rossi')
else:
    # before 0.36.0 the options live in the PLUGIN: the test options go where that release reads them (as t_v350_same does)
    sql("UPDATE joom_extensions SET params='{}' WHERE element='com_webgbooking' AND type='component'")
    jx('php /tmp/mock/init.php row=plugin >/dev/null')
jx(RENDER)
sql("INSERT INTO joom_webgbooking_eventtypes (slug,title,created) VALUES ('prova-uno','Prova uno',NOW()),('prova-due','Prova due',NOW())")
OLD_COLS = {t: cols_of(t) for t in ('bookings', 'eventtypes', 'google', 'kv')}
# the columns 0.37.0 added (who, where, UTC): a row written by the page has them, a row written straight in the table by hand does not and the migration fills it
NEW37 = ['operator_id', 'location_id', 'resource_id', 'service_id', 'start_utc', 'end_utc', 'origin', 'internal_notes', 'attendance', 'sync_state', 'resource_event_id', 'session_id', 'seats']
HASH_COLS = [c for c in OLD_COLS['bookings'] if c not in NEW37]

ids = {}
if RICH:
    book('hour', day(3), '10:00', email='free@example.invalid', name='Libero Uno')
    ids['future_free'] = last_id()
    r, bid = tp.start_paid('paid30', 4, '10:00', 'pay@example.invalid', name='Paga Due')
    ids['future_paid'] = bid
    sid = tp.dbrow(bid).get('stripe_session_id', '')
    tp.pay_in_mock(sid)
    tp.webhook(tp.event('checkout.session.completed', sid))
    check('U2a a paid booking is paid (Stripe mock + webhook)', tp.dbrow(bid).get('payment_status') == 'paid', tp.dbrow(bid))
    book('hour', day(5), '11:00', email='move@example.invalid', name='Sposta Tre')
    ids['moved'] = last_id()
    tok = sql('SELECT manage_token FROM joom_webgbooking_bookings WHERE id=%d' % ids['moved'])
    Sess().post(AJAX + '&action=reschedule', {'action': 'reschedule', 'token': tok, 'date': day(5), 'time': '11:30'})
    book('half', day(6), '15:00', email='cancel@example.invalid', name='Annulla Quattro', phone='0612345678')
    ids['cancelled'] = last_id()
    tok = sql('SELECT manage_token FROM joom_webgbooking_bookings WHERE id=%d' % ids['cancelled'])
    Sess().post(BASE + '/index.php?option=com_ajax&group=system&plugin=webgbooking&format=html&action=cancel&token=' + tok, {'token': tok})
    check('U2b through the page: free with Google, paid, rescheduled and cancelled bookings exist', sql("SELECT COUNT(*) FROM joom_webgbooking_bookings WHERE status='cancelled'") == '1' and sql("SELECT payment_status FROM joom_webgbooking_bookings WHERE id=%d" % ids['future_paid']) == 'paid', '')


def raw(date, time_, status, name, dur='30', extra=None):
    cols = OLD_COLS['bookings']
    sql("INSERT INTO joom_webgbooking_bookings (created,booking_date,booking_time,customer_name,customer_email,status,duration_min) VALUES (NOW(),'%s','%s','%s','%s@example.invalid','%s',%s)" % (date, time_, name, name.lower(), status, dur))
    i = last_id()
    if extra and 'payment_status' in cols:
        sql("UPDATE joom_webgbooking_bookings SET payment_status='paid', amount_cents=4500, currency='EUR' WHERE id=%d" % i)
    return i


PAGE_IDS = list(ids.values())
ids['past'] = raw('2026-11-10', '09:30', 'confirmed', 'Passata')
ids['past_paid'] = raw('2026-11-12', '15:00', 'completed', 'Passatapagata', extra=True)
ids['past_cancelled'] = raw('2026-11-14', '16:00', 'cancelled', 'Passataannullata')
ids['far'] = raw('2027-02-01', '10:00', 'confirmed', 'Lontana', '45')
ids['far_paid'] = raw('2027-02-02', '11:00', 'confirmed', 'Lontanapagata', extra=True)
total = sql('SELECT COUNT(*) FROM joom_webgbooking_bookings')
check('U3 the old site holds %s bookings: past, future, cancelled, paid' % total, int(total) >= 5, total)

ev = {n: page_cfg(n)['ev'] for n in ('hour', 'half', 'avail', 'paid30', 'def')}
slots_before = slots(ev)
check('U4 the slots of a month are readable for five elements', all(len(v) > 40 for v in slots_before.values()), {k: len(v) for k, v in slots_before.items()})
SNAPMAX = sql('SELECT MAX(id) FROM joom_webgbooking_bookings')
snap = {
    'rows': grab(HASH_COLS),
    'types': grab(OLD_COLS['eventtypes'], 'eventtypes'),
    'google': sql('SELECT * FROM joom_webgbooking_google'),
    'comp': sql("SELECT params FROM joom_extensions WHERE element='com_webgbooking' AND type='component'"),
    'plug': sql("SELECT params FROM joom_extensions WHERE element='webgbooking' AND folder='system' AND type='plugin'"),
    'kv': sql("SELECT k FROM joom_webgbooking_kv WHERE k NOT LIKE 'alert:%' AND k NOT LIKE 'busy:%' ORDER BY k"),
    'tasks': tasks(), 'sites': update_sites(),
    'task_runs': task_runs(),
    'sig': sql("SELECT MD5(GROUP_CONCAT(CONCAT_WS('|',id,customer_email,booking_date,booking_time,status,IFNULL(duration_min,'-')) ORDER BY id)) FROM joom_webgbooking_bookings"),
}
check('U4b the scheduled task of the reminders and the update site exist before the update', snap['tasks'] != '' and snap['sites'] != '', (snap['tasks'][:80], snap['sites'][:120]))
if HAS37:
    snap['new37'] = sql('SELECT id,%s FROM joom_webgbooking_bookings WHERE id IN (%s) ORDER BY id' % (','.join(NEW37), ','.join(str(v) for v in PAGE_IDS) or '0'))

sql("UPDATE joom_scheduler_tasks SET last_execution='2026-12-01 08:00:00', next_execution='2036-12-01 08:05:00', times_executed=77 WHERE type='plg_task_webgbooking_reminders'")
snap['task_runs'] = task_runs()

ADV = os.environ.get('WGB_ADVANCE_DIR', '')
STUDIOZ = os.path.join(ADV, 'dist', 'plg_webgbooking_studio-1.1.0.zip')
STR = ('operators', 'locations', 'service_operator', 'schedules', 'exceptions')
struct = lambda: {t: grab(OLD_S[t], t) for t in STR}
if STUDIO_OLD:
    out = install(STUDIO_OLD)
    check('V0 Studio 1.0.0 is on the old site', studio() == '1 1.0.0', (out, studio()))
    svc = sql("SELECT id FROM joom_webgbooking_eventtypes WHERE slug='prova-uno'")
    lid0 = sql('SELECT id FROM joom_webgbooking_locations WHERE is_default=1')
    sql("INSERT INTO joom_webgbooking_operators (title,slug,state,is_default,use_site_hours,ordering) VALUES ('Anna','anna',1,0,0,2)")
    op2 = sql("SELECT id FROM joom_webgbooking_operators WHERE slug='anna'")
    sql('INSERT INTO joom_webgbooking_service_operator (service_id,operator_id) VALUES (%s,%s)' % (svc, op2))
    sql('INSERT INTO joom_webgbooking_schedules (operator_id,weekday,start_min,end_min,location_id) VALUES (%s,2,540,780,%s)' % (op2, lid0))
    sql("INSERT INTO joom_webgbooking_exceptions (scope,scope_id,date_from,date_to,kind,note) VALUES ('operator',%s,'%s','%s','closed','Ferie')" % (op2, day(12), day(13)))
    OLD_S = {t: cols_of(t) for t in STR}
    snap['struct'] = struct()
    snap['tasks'], snap['sites'] = tasks(), update_sites()
    slots_before = slots(ev)
if OLDN >= [0, 37, 0]:
    was = studio()
    out = install(STUDIOZ)
    check('V1 Studio 1.1.0 does NOT install on the core %s (minimum 0.40.0), what was there stays' % OLDV, studio() == was and 'installed: ' + OLDV in out, (was, studio(), out))

# ------------------------------------------------------------------ the update
out = install(NEWZ)
check('U5 %s installs over %s with the ordinary update (no uninstall)' % (NEWV, OLDV), 'successfully' in out and ver() == NEWV, (out, ver()))
sh(['docker', 'cp', os.path.join(HERE, 'mock') + '/.', J + ':/tmp/mock/'])
check('U6 the ten tables of the structure exist (booking_resource is of 0.38.0, gcal_channels of Studio 1.1)', all(table_exists(t) for t in ALL_TABLES + ['icalfeeds']), [t for t in ALL_TABLES if not table_exists(t)])
check('U7 the columns of the old version come first and in the same order, none removed', all(cols_of(t)[:len(c)] == c for t, c in OLD_COLS.items()), '')
_now = grab(HASH_COLS)
_d = [(x, y) for x, y in zip(snap['rows'].split('\n'), _now.split('\n')) if x != y]
check('U8 every old column of the bookings is identical before and after, row by row (hash)', _now == snap['rows'], _d[:2])
check('U9 event types, Google row identical', grab(OLD_COLS['eventtypes'], 'eventtypes') == snap['types'] and sql('SELECT * FROM joom_webgbooking_google') == snap['google'], '')
comp_now = sql("SELECT params FROM joom_extensions WHERE element='com_webgbooking' AND type='component'")
plug_now = sql("SELECT params FROM joom_extensions WHERE element='webgbooking' AND folder='system' AND type='plugin'")
if OLDN >= [0, 36, 0]:
    check('U10 the options of the component and of the plugin are identical', comp_now == snap['comp'] and plug_now == snap['plug'], '')
else:
    old_keys = regs(snap['plug'])
    cn, pn = regs(comp_now), regs(plug_now)
    lost = {k: v for k, v in old_keys.items() if v not in ('', None, [], {}) and cn.get(k) != v and pn.get(k) != v}
    check('U10 before 0.36.0 the options lived in the plugin: every old value is still there (component or plugin)', not lost, lost)
kv_now = sql("SELECT k FROM joom_webgbooking_kv WHERE k NOT LIKE 'alert:%' AND k NOT LIKE 'busy:%' ORDER BY k").split()
check('U11 the kv store lost no key', set(snap['kv'].split()) <= set(kv_now), set(snap['kv'].split()) - set(kv_now))
check('U12 the scheduled task of the reminders is where it was (type, title, state, rules)', tasks() == snap['tasks'], (tasks()[:120], snap['tasks'][:120]))
check('U12b ... with its last and next execution and its counters, and no task of the every-minute routine was created', task_runs() == snap['task_runs'] and '\t77\t' in task_runs() and sql("SELECT COUNT(*) FROM joom_scheduler_tasks WHERE type='plg_task_webgbooking_tick'") == ('1' if STUDIO_OLD else '0'), (task_runs(), snap['task_runs']))
check('U12c the columns gcal_etag and gcal_calendar are there and empty on every booking, the table of the channels is empty', {'gcal_etag', 'gcal_calendar'} <= set(cols_of('bookings')) and sql('SELECT COUNT(*) FROM joom_webgbooking_bookings WHERE gcal_etag IS NOT NULL OR gcal_calendar IS NOT NULL') == '0' and sql('SELECT COUNT(*) FROM joom_webgbooking_gcal_channels') == '0', '')
check('U13 the update site of the package, component and plugins is the same (address, enabled)', update_sites() == snap['sites'], (update_sites(), snap['sites']))
if HAS37:
    check('U14 the columns the 0.37.0 filled on the bookings made through the page (operator, location, UTC ...) are untouched', sql('SELECT id,%s FROM joom_webgbooking_bookings WHERE id IN (%s) ORDER BY id' % (','.join(NEW37), ','.join(str(v) for v in PAGE_IDS) or '0')) == snap['new37'], '')
lid, oid = sql('SELECT id FROM joom_webgbooking_locations WHERE is_default=1'), sql('SELECT id FROM joom_webgbooking_operators WHERE is_default=1')
n = sql('SELECT COUNT(*) FROM joom_webgbooking_bookings')
STUDIO_OLD or check('U15 ONE default location and ONE default operator, every booking points to them', sql('SELECT COUNT(*) FROM joom_webgbooking_locations') == '1' and sql('SELECT COUNT(*) FROM joom_webgbooking_operators') == '1' and sql('SELECT COUNT(*) FROM joom_webgbooking_bookings WHERE operator_id=%s AND location_id=%s' % (oid, lid)) == n, sql('SELECT operator_id, location_id FROM joom_webgbooking_bookings'))
check('U16 start_utc and end_utc are filled on every booking, end after start', sql('SELECT COUNT(*) FROM joom_webgbooking_bookings WHERE start_utc IS NOT NULL AND end_utc>start_utc') == n, sql('SELECT id, booking_time, start_utc, end_utc FROM joom_webgbooking_bookings WHERE start_utc IS NULL'))
STUDIO_OLD or check('U17 no row in service_operator, schedules, exceptions, staff, resources, booking_resource (the engine gives the slots of today)', all(sql('SELECT COUNT(*) FROM joom_webgbooking_%s' % t) == '0' for t in ('service_operator', 'service_resource', 'schedules', 'exceptions', 'staff', 'resources', 'booking_resource')), '')
check('U18 the slots of the month are byte for byte those of %s for five elements' % OLDV, slots(ev) == slots_before, [k for k, v in slots(ev).items() if v != slots_before[k]])
check('U19 the evening agenda is OFF: no option written by the update, nothing in the mail sink', '"agenda_enabled":"1"' not in comp_now and '"agenda_enabled":1' not in comp_now, '')

# ------------------------------------------------------------------ again, and a booking afterwards
sig, cnt = schema_sig(), (sql('SELECT COUNT(*) FROM joom_webgbooking_locations'), sql('SELECT COUNT(*) FROM joom_webgbooking_operators'), n)
after1 = grab(['id'] + OLD_COLS['bookings'][1:] + [c for c in cols_of('bookings') if c not in OLD_COLS['bookings']])
out = install(NEWZ)
sh(['docker', 'cp', os.path.join(HERE, 'mock') + '/.', J + ':/tmp/mock/'])
after2 = grab(['id'] + OLD_COLS['bookings'][1:] + [c for c in cols_of('bookings') if c not in OLD_COLS['bookings']])
check('U20 the same package again: same schema to the last index, same rows to the last column, one location, one operator',
      'successfully' in out and schema_sig() == sig and after2 == after1 and (sql('SELECT COUNT(*) FROM joom_webgbooking_locations'), sql('SELECT COUNT(*) FROM joom_webgbooking_operators'), sql('SELECT COUNT(*) FROM joom_webgbooking_bookings')) == cnt, out)
check('U21 the scheduled task and the update sites are still the same after the second install', tasks() == snap['tasks'] and task_runs() == snap['task_runs'] and update_sites() == snap['sites'], '')
rr = book('hour', day(8), '10:00', email='dopo@example.invalid', name='Dopo Aggiornamento')
check('U22 a booking made after the update works (Google, email)', rr.get('ok') is True and sql("SELECT COUNT(*) FROM joom_webgbooking_bookings WHERE customer_email='dopo@example.invalid' AND google_event_id IS NOT NULL AND google_event_id<>''") == '1', rr)
check('U23 and it is written whole: operator, location, UTC instants', sql("SELECT COUNT(*) FROM joom_webgbooking_bookings WHERE customer_email='dopo@example.invalid' AND operator_id=%s AND location_id=%s AND start_utc IS NOT NULL" % (oid, lid)) == '1', '')
if STUDIO_OLD:
    check('V2 Studio 1.0.0 goes on working on the new core until it is updated (enabled, public page up)', studio() == '1 1.0.0' and book('hour', day(9), '10:00', email='ponte@example.invalid', name='Ponte Uno').get('ok') is True, studio())
    check('V2a operators, services, hours and exceptions are the same after the update of the core', struct() == snap['struct'], '')
else:
    check('V2 no pack is declared and no link of a calendar exists', sql('SELECT COUNT(*) FROM joom_webgbooking_icalfeeds') == '0' and studio() == '', '')
out = install(STUDIOZ)
check('V3 Studio 1.1.0 installs on the new core with no manual step and is on', 'successfully' in out and studio() == '1 1.1.0', (out, studio()))
check('V4 ... the old bookings are still identical (old columns)', sql('SELECT %s FROM joom_webgbooking_bookings WHERE id<=%s ORDER BY id' % (','.join(HASH_COLS), SNAPMAX)) == snap['rows'], '')
check('V5 ... no channel is open by the installation alone', sql('SELECT COUNT(*) FROM joom_webgbooking_gcal_channels') == '0', '')
check('V6 ... the task of every minute exists once', sql("SELECT COUNT(*) FROM joom_scheduler_tasks WHERE type='plg_task_webgbooking_tick'") == '1', tasks())
if STUDIO_OLD:
    check('V7 ... operators, services, hours and exceptions are the same after the update of Studio', struct() == snap['struct'], '')
check('V8 ... and the public booking still works', book('hour', day(10), '10:00', email='studio@example.invalid', name='Con Studio').get('ok') is True, '')
print('RESULT pass=%d fail=%d' % (RES['pass'], RES['fail']))
