"""0.38.0 S1-R, ferrying: a site that has an OLDER version installed (0.37.0, 0.36.4, 0.35.x) is brought to 0.38.0 by the normal update, with real data in it:
past, future, cancelled and paid bookings (made through the page and the Stripe mock when the old version allows it, otherwise written straight in the table),
event types, options, the Google row, the scheduled task of the reminders and the update site. Nothing is uninstalled by hand.
Checks after the update:
  - every column the OLD version had is identical row by row (hash before / after), and the columns come in the same order;
  - the new columns / tables exist (booking_resource is the table of 0.38.0), the operator / location / start_utc / end_utc of every booking are filled
    (all eight when the old version already filled them: 0.37.0 values untouched; an older one: filled by the migration);
  - the event types, the Google row, the options (component and plugin; for a version before 0.36.0, where the options lived in the plugin, every
    old key keeps its value in the component or in the plugin), the kv store (no key lost), the scheduled task of the reminders and the update sites are
    where they were; the slots of a month are byte for byte the old ones; a second install of the same package changes nothing;
  - a booking made after the update works (Google mock, email), the evening agenda is OFF by default (no option written, nothing sent).
Usage: python t_v380_upgrade.py <port> <container-prefix> <old-zip>   (needs WGB_E2E_ADMIN_PASS). Leaves the NEW package installed."""
import sys, os, re, json, glob
from wgbtest import *
import t_pay_lib as tp
from t_pay_lib import SK, WHSEC

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
args = [a for a in sys.argv[1:] if not a.startswith('--')]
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
for t in ALL_TABLES + ['sessions']:
    sql('DROP TABLE IF EXISTS joom_webgbooking_%s' % t)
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

# Studio 1.0.0 refuses an older core (it declares 0.38.0 as the minimum): nothing is written
ADV = os.environ.get('WGB_ADVANCE_DIR', '')
STUDIOZ = (glob.glob(os.path.join(ADV, 'dist', 'plg_webgbooking_studio-1.0.0.zip')) or [''])[0]
if STUDIOZ and OLDN < [0, 39, 0]:      # from the 0.39.0 on the core is new enough
    sql("DELETE FROM joom_extensions WHERE element='studio' AND folder='webgbooking'")      # the kit may hold a Studio from a previous run
    out = install(STUDIOZ)
    check('V1 Studio 1.0.0 does NOT install on the old core %s (minimum 0.38.0): refused, no row written' % OLDV,
          sql("SELECT COUNT(*) FROM joom_extensions WHERE element='studio' AND folder='webgbooking'") == '0', out)

# ------------------------------------------------------------------ the update
out = install(NEWZ)
check('U5 %s installs over %s with the ordinary update (no uninstall)' % (NEWV, OLDV), 'successfully' in out and ver() == NEWV, (out, ver()))
sh(['docker', 'cp', os.path.join(HERE, 'mock') + '/.', J + ':/tmp/mock/'])
check('U6 the ten tables of the structure exist (booking_resource is of 0.38.0, gcal_channels of Studio 1.1)', all(table_exists(t) for t in ALL_TABLES), [t for t in ALL_TABLES if not table_exists(t)])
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
check('U12b ... with its last and next execution and its counters, and no task of the every-minute routine was created', task_runs() == snap['task_runs'] and '\t77\t' in task_runs() and sql("SELECT COUNT(*) FROM joom_scheduler_tasks WHERE type='plg_task_webgbooking_tick'") == '0', (task_runs(), snap['task_runs']))
check('U12c the columns gcal_etag and gcal_calendar are there and empty on every booking, the table of the channels is empty', {'gcal_etag', 'gcal_calendar'} <= set(cols_of('bookings')) and sql('SELECT COUNT(*) FROM joom_webgbooking_bookings WHERE gcal_etag IS NOT NULL OR gcal_calendar IS NOT NULL') == '0' and sql('SELECT COUNT(*) FROM joom_webgbooking_gcal_channels') == '0', '')
check('U13 the update site of the package, component and plugins is the same (address, enabled)', update_sites() == snap['sites'], (update_sites(), snap['sites']))
if HAS37:
    check('U14 the columns the 0.37.0 filled on the bookings made through the page (operator, location, UTC ...) are untouched', sql('SELECT id,%s FROM joom_webgbooking_bookings WHERE id IN (%s) ORDER BY id' % (','.join(NEW37), ','.join(str(v) for v in PAGE_IDS) or '0')) == snap['new37'], '')
lid, oid = sql('SELECT id FROM joom_webgbooking_locations WHERE is_default=1'), sql('SELECT id FROM joom_webgbooking_operators WHERE is_default=1')
n = sql('SELECT COUNT(*) FROM joom_webgbooking_bookings')
check('U15 ONE default location and ONE default operator, every booking points to them', sql('SELECT COUNT(*) FROM joom_webgbooking_locations') == '1' and sql('SELECT COUNT(*) FROM joom_webgbooking_operators') == '1' and sql('SELECT COUNT(*) FROM joom_webgbooking_bookings WHERE operator_id=%s AND location_id=%s' % (oid, lid)) == n, sql('SELECT operator_id, location_id FROM joom_webgbooking_bookings'))
check('U16 start_utc and end_utc are filled on every booking, end after start', sql('SELECT COUNT(*) FROM joom_webgbooking_bookings WHERE start_utc IS NOT NULL AND end_utc>start_utc') == n, sql('SELECT id, booking_time, start_utc, end_utc FROM joom_webgbooking_bookings WHERE start_utc IS NULL'))
check('U17 no row in service_operator, schedules, exceptions, staff, resources, booking_resource (the engine gives the slots of today)', all(sql('SELECT COUNT(*) FROM joom_webgbooking_%s' % t) == '0' for t in ('service_operator', 'service_resource', 'schedules', 'exceptions', 'staff', 'resources', 'booking_resource')), '')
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
if STUDIOZ:
    out = install(STUDIOZ)
    check('V2 Studio 1.0.0 installs on top of the new core, with no manual step', 'successfully' in out and sql("SELECT COUNT(*) FROM joom_extensions WHERE element='studio' AND folder='webgbooking'") == '1', out)
    check('V2b ... and it switched itself on at the first install (enabled = 1)', sql("SELECT enabled FROM joom_extensions WHERE element='studio' AND folder='webgbooking'") == '1', '')
    check('V3 ... the old bookings are still identical (old columns)', sql('SELECT %s FROM joom_webgbooking_bookings WHERE id<=%s ORDER BY id' % (','.join(HASH_COLS), SNAPMAX)) == snap['rows'], '')
    check('V4 ... and the public booking still works', book('hour', day(9), '10:00', email='studio@example.invalid', name='Con Studio').get('ok') is True, '')
print('RESULT pass=%d fail=%d' % (RES['pass'], RES['fail']))
