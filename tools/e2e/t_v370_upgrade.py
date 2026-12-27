"""0.37.0 "fondamenta": the update from 0.36.4 is invisible. The new schema is born (locations, resources, operators, service_operator, service_resource,
schedules, exceptions, staff, four columns on the event types, thirteen on the bookings), one default location and one default operator are created,
every booking gets its operator, location and absolute start / end (UTC), and NOTHING else changes.

Installs the published 0.36.4 package, makes bookings the old way (free with Google, paid with Stripe, rescheduled, cancelled, plus rows written straight in
the table around the clock changes of Europe/Rome and one with a time that does not parse), takes a snapshot of every old column and of the slots of a month
for several elements, installs the NEW package over it and checks:
  - the old columns of every old table are identical, the Google row and the options too;
  - the new columns and tables exist, with the indexes, and `sessions` does NOT exist yet;
  - ONE default location (title = site name, hours NULL, site time zone) and ONE default operator (title = host option, use_site_hours 1, calendars NULL);
  - operator_id / location_id on every booking; start_utc / end_utc right (checked by hand on a winter and a summer case and on one that straddles the
    spring change), a row that does not parse stays empty and nothing breaks;
  - the slots of the month are byte for byte the ones of 0.36.4, and a booking made after the update works;
  - a second postflight (the same package again) changes nothing at all, also without the register migr:0370, and a row written by the old code
    after the update (empty columns) is completed.
The old package is dist/pkg_webgbooking-0.36.4.zip (WGB_E2E_OLDZIP), the new one the newest zip in dist/ (WGB_E2E_NEWZIP).
Run it on a container with the mock Google (up.sh) and WGB_E2E_ADMIN_PASS set:  python t_v370_upgrade.py <port> <prefix>"""
import sys, os, re, json, glob
from wgbtest import *
import t_pay_lib as tp
from t_pay_lib import SK, WHSEC

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))


def vkey(q):
    return [int(x) for x in re.findall(r'\d+', os.path.basename(q))]


OLDZ = os.environ.get('WGB_E2E_OLDZIP') or os.path.join(ROOT, 'dist', 'pkg_webgbooking-0.36.4.zip')
_z = sorted(glob.glob(os.path.join(ROOT, 'dist', 'pkg_webgbooking-*.zip')), key=vkey)
NEWZ = os.environ.get('WGB_E2E_NEWZIP') or _z[-1]

NEW_TABLES = ['locations', 'resources', 'operators', 'service_operator', 'service_resource', 'schedules', 'exceptions', 'staff', 'booking_resource']
NEW_BOOKING_COLS = ['operator_id', 'location_id', 'resource_id', 'service_id', 'start_utc', 'end_utc', 'origin', 'internal_notes', 'attendance', 'sync_state', 'resource_event_id', 'session_id', 'seats', 'gcal_etag', 'gcal_calendar']
NEW_SERVICE_COLS = ['kind', 'grid_step', 'any_mode', 'category']
NEW_INDEXES = ['idx_operator_start', 'idx_resource_start', 'idx_location_start', 'idx_session']


def install(zipfile):
    sh(['docker', 'cp', zipfile, J + ':/tmp/pkg.zip'])
    return jx('cd /var/www/html && php cli/joomla.php extension:install --path=/tmp/pkg.zip 2>&1 | tail -3')


def revert_schema():
    """Put the database back as a 0.36.4 site has it (a container used before may already hold the 0.37 schema)."""
    for t in NEW_TABLES + ['sessions', 'gcal_channels']:
        sql('DROP TABLE IF EXISTS joom_webgbooking_%s' % t)
    for ix in NEW_INDEXES:
        if sql("SHOW INDEX FROM joom_webgbooking_bookings WHERE Key_name='%s'" % ix):
            sql('ALTER TABLE joom_webgbooking_bookings DROP INDEX %s' % ix)
    for c in NEW_BOOKING_COLS:
        if sql("SHOW COLUMNS FROM joom_webgbooking_bookings LIKE '%s'" % c):
            sql('ALTER TABLE joom_webgbooking_bookings DROP COLUMN %s' % c)
    for c in NEW_SERVICE_COLS:
        if sql("SHOW COLUMNS FROM joom_webgbooking_eventtypes LIKE '%s'" % c):
            sql('ALTER TABLE joom_webgbooking_eventtypes DROP COLUMN %s' % c)
    sql("DELETE FROM joom_webgbooking_kv WHERE k='migr:0370'")


def table_exists(t):
    return sql("SELECT COUNT(*) FROM information_schema.TABLES WHERE TABLE_SCHEMA='joomla' AND TABLE_NAME='joom_webgbooking_%s'" % t) == '1'


def cols_of(t):
    return sql("SELECT GROUP_CONCAT(COLUMN_NAME ORDER BY ORDINAL_POSITION) FROM information_schema.COLUMNS WHERE TABLE_SCHEMA='joomla' AND TABLE_NAME='joom_webgbooking_%s'" % t).split(',')


def schema_sig():
    """Every column (type, null, default) and every index of every webgbooking table: the whole schema as one string."""
    c = sql("SELECT CONCAT(TABLE_NAME,'.',COLUMN_NAME,' ',COLUMN_TYPE,' ',IS_NULLABLE,' ',IFNULL(COLUMN_DEFAULT,'-')) FROM information_schema.COLUMNS WHERE TABLE_SCHEMA='joomla' AND TABLE_NAME LIKE 'joom_webgbooking_%' ORDER BY TABLE_NAME, ORDINAL_POSITION")
    i = sql("SELECT CONCAT(TABLE_NAME,'.',INDEX_NAME,' ',NON_UNIQUE,' ',SEQ_IN_INDEX,' ',COLUMN_NAME) FROM information_schema.STATISTICS WHERE TABLE_SCHEMA='joomla' AND TABLE_NAME LIKE 'joom_webgbooking_%' ORDER BY TABLE_NAME, INDEX_NAME, SEQ_IN_INDEX")
    return c + '\n' + i


def ver():
    return sql("SELECT JSON_VALUE(manifest_cache,'$.version') FROM joom_extensions WHERE element='pkg_webgbooking'")


def grab(cols, table='bookings'):
    return sql('SELECT %s FROM joom_webgbooking_%s ORDER BY %s' % (','.join(cols), table, 'id' if table != 'kv' else 'k'))


def slots(cfgs):
    out = {}
    for n, ev in cfgs.items():
        out[n] = json.dumps(month(ev, day(0), day(29)), sort_keys=True)
    return out


def counts():
    return {t: sql('SELECT COUNT(*) FROM joom_webgbooking_%s' % t) for t in ('locations', 'operators', 'bookings')}


SITE = 'wgbtest'          # JOOMLA_SITE_NAME of up.sh
HOST = 'Studio-Rossi'          # (init.php takes its arguments split on spaces)

# ------------------------------------------------------------------ before: the 0.36.4 site
revert_schema()
out = install(OLDZ)
check('U0 the published 0.36.4 package installs', 'successfully' in out, out)
sh(['docker', 'cp', os.path.join(HERE, 'mock') + '/.', J + ':/tmp/mock/'])
check('U1 the installed version is 0.36.4 and the 0.37 schema does not exist', ver() == '0.36.4' and not any(table_exists(t) for t in NEW_TABLES) and not (set(NEW_BOOKING_COLS) & set(cols_of('bookings'))), (ver(), cols_of('bookings')[-4:]))
reset_env(render=False)
tp.set_mock_key(SK)
tp.init(stripe_sk=SK, stripe_whsec=WHSEC, stripe_mode='test', host_name=HOST)
jx(RENDER)

OLD_BOOKING_COLS = cols_of('bookings')
OLD_SERVICE_COLS = cols_of('eventtypes')
sql("INSERT INTO joom_webgbooking_eventtypes (slug,title,created) VALUES ('prova-uno','Prova uno',NOW()),('prova-due','Prova due',NOW())")

ids = {}
r = book('hour', day(3), '10:00', email='free@example.invalid', name='Libero Uno')
ids['free'] = last_id()
check('U2a a free booking with Google (the mock calendar) is made', r.get('ok') is True and sql('SELECT google_event_id FROM joom_webgbooking_bookings WHERE id=%d' % ids['free']) != '', r)
r, bid = tp.start_paid('paid30', 4, '10:00', 'pay@example.invalid', name='Paga Due')
ids['paid'] = bid
sid = tp.dbrow(bid).get('stripe_session_id', '')
tp.pay_in_mock(sid)
tp.webhook(tp.event('checkout.session.completed', sid))
check('U2b a paid booking is paid (Stripe mock + webhook)', tp.dbrow(bid).get('payment_status') == 'paid', tp.dbrow(bid))
r = book('hour', day(5), '11:00', email='move@example.invalid', name='Sposta Tre')
ids['moved'] = last_id()
tok = sql('SELECT manage_token FROM joom_webgbooking_bookings WHERE id=%d' % ids['moved'])
x = json.loads(Sess().post(AJAX + '&action=reschedule', {'action': 'reschedule', 'token': tok, 'date': day(5), 'time': '11:30'}))
check('U2c a booking is rescheduled by the customer', x.get('ok') is True and sql('SELECT booking_time FROM joom_webgbooking_bookings WHERE id=%d' % ids['moved']) == '11:30', x)
r = book('half', day(6), '15:00', email='cancel@example.invalid', name='Annulla Quattro', phone='0612345678')
ids['cancelled'] = last_id()
tok = sql('SELECT manage_token FROM joom_webgbooking_bookings WHERE id=%d' % ids['cancelled'])
Sess().post(BASE + '/index.php?option=com_ajax&group=system&plugin=webgbooking&format=html&action=cancel&token=' + tok, {'token': tok})
check('U2d a booking is cancelled by the customer', sql('SELECT status FROM joom_webgbooking_bookings WHERE id=%d' % ids['cancelled']) == 'cancelled', '')

# rows written straight in the table (the clock changes are far away: the booking page would refuse them); Europe/Rome is the site zone
def raw(date, time_, dur, name):
    sql("INSERT INTO joom_webgbooking_bookings (created,booking_date,booking_time,customer_name,customer_email,status,duration_min) VALUES (NOW(),'%s','%s','%s','%s@example.invalid','confirmed',%s)" % (date, time_, name, name.lower(), dur))
    return last_id()


ids['winter'] = raw('2027-01-15', '10:00', '45', 'Inverno')          # CET  = UTC+1: 09:00 -> 09:45 UTC
ids['summer'] = raw('2027-07-15', '10:00', 'NULL', 'Estate')         # CEST = UTC+2, no stored length -> the Options' 30 minutes: 08:00 -> 08:30 UTC
ids['spring'] = raw('2027-03-28', '01:30', '60', 'Primavera')        # 01:30 CET (00:30 UTC) + 60 real minutes = 03:30 CEST = 01:30 UTC
ids['bad'] = raw('2027-02-01', 'xx:xx', '30', 'Rotta')               # a time that does not parse: left empty, never guessed
EXPECT = {
    ids['winter']: ('2027-01-15 09:00:00', '2027-01-15 09:45:00'),
    ids['summer']: ('2027-07-15 08:00:00', '2027-07-15 08:30:00'),
    ids['spring']: ('2027-03-28 00:30:00', '2027-03-28 01:30:00'),
    ids['bad']: ('NULL', 'NULL'),
}
# the same instants worked out by the container's own PHP (a check that does not use the migration code): the four booked through the page
for k in ('free', 'paid', 'moved', 'cancelled'):
    d, t, dur = sql('SELECT booking_date, booking_time, IFNULL(duration_min,30) FROM joom_webgbooking_bookings WHERE id=%d' % ids[k]).split('\t')
    s = jx("php -r '$s=new DateTime(\"%s %s:00\",new DateTimeZone(\"Europe/Rome\"));$e=(clone $s)->setTimestamp($s->getTimestamp()+%d*60);$u=new DateTimeZone(\"UTC\");echo $s->setTimezone($u)->format(\"Y-m-d H:i:s\"),\"|\",$e->setTimezone($u)->format(\"Y-m-d H:i:s\");'" % (d, t, int(dur))).strip().split('|')
    EXPECT[ids[k]] = (s[0], s[1])

check('U3 the old rows have no operator and no instants (nothing of the new schema yet)', sql('SELECT COUNT(*) FROM joom_webgbooking_bookings') == '8', sql('SELECT COUNT(*) FROM joom_webgbooking_bookings'))

# what the 0.36.4 site shows
ev = {'hour': page_cfg('hour')['ev'], 'half': page_cfg('half')['ev'], 'avail': page_cfg('avail')['ev'], 'paid30': page_cfg('paid30')['ev'], 'def': page_cfg('def')['ev']}
slots_before = slots(ev)
check('U4 the slots of a month are readable for five elements (and not empty)', all(len(v) > 40 for v in slots_before.values()), {k: len(v) for k, v in slots_before.items()})
snap = {
    'rows': grab(OLD_BOOKING_COLS),
    'types': grab(OLD_SERVICE_COLS, 'eventtypes'),
    'google': sql('SELECT * FROM joom_webgbooking_google'),
    'comp': sql("SELECT params FROM joom_extensions WHERE element='com_webgbooking' AND type='component'"),
    'plug': sql("SELECT params FROM joom_extensions WHERE element='webgbooking' AND folder='system' AND type='plugin'"),
    'kv': sql("SELECT k FROM joom_webgbooking_kv WHERE k NOT LIKE 'alert:%' AND k NOT LIKE 'busy:%' ORDER BY k"),
}

# ------------------------------------------------------------------ the update
out = install(NEWZ)
check('U5 the new package (%s) installs over it' % os.path.basename(NEWZ), 'successfully' in out, out)
sh(['docker', 'cp', os.path.join(HERE, 'mock') + '/.', J + ':/tmp/mock/'])

check('U6 the nine new tables exist (the ninth, booking_resource, is 0.38.0) with `gcal_channels` (Studio 1.1), and `sessions` does not (it belongs to a later release)', all(table_exists(t) for t in NEW_TABLES) and table_exists('gcal_channels') and not table_exists('sessions'), [t for t in NEW_TABLES if not table_exists(t)])
check('U7 the fourteen new columns of the bookings, the four of the event types and the four indexes exist',
      set(NEW_BOOKING_COLS) <= set(cols_of('bookings')) and set(NEW_SERVICE_COLS) <= set(cols_of('eventtypes')) and all(sql("SHOW INDEX FROM joom_webgbooking_bookings WHERE Key_name='%s'" % ix) for ix in NEW_INDEXES),
      (set(NEW_BOOKING_COLS) - set(cols_of('bookings')), set(NEW_SERVICE_COLS) - set(cols_of('eventtypes'))))
check('U8 the new columns come after the old ones (nothing moved, nothing removed)', cols_of('bookings')[:len(OLD_BOOKING_COLS)] == OLD_BOOKING_COLS and cols_of('eventtypes')[:len(OLD_SERVICE_COLS)] == OLD_SERVICE_COLS, '')

check('U9 every OLD column of the bookings is identical before and after, row by row', grab(OLD_BOOKING_COLS) == snap['rows'], '')
check('U10 the event types are identical, and "kind" is appointment on the old ones', grab(OLD_SERVICE_COLS, 'eventtypes') == snap['types'] and sql("SELECT COUNT(*) FROM joom_webgbooking_eventtypes WHERE kind='appointment' AND grid_step IS NULL AND any_mode IS NULL AND category IS NULL") == '2', '')
check('U11 the Google row, the options of the component and of the plugin are identical', sql('SELECT * FROM joom_webgbooking_google') == snap['google'] and sql("SELECT params FROM joom_extensions WHERE element='com_webgbooking' AND type='component'") == snap['comp'] and sql("SELECT params FROM joom_extensions WHERE element='webgbooking' AND folder='system' AND type='plugin'") == snap['plug'], '')
kv_now = sql("SELECT k FROM joom_webgbooking_kv WHERE k NOT LIKE 'alert:%' AND k NOT LIKE 'busy:%' ORDER BY k").split()
check('U12 the kv store lost nothing and gained only the register migr:0370', set(snap['kv'].split()) <= set(kv_now) and set(kv_now) - set(snap['kv'].split()) == {'migr:0370'}, kv_now)

# the defaults
loc = sql('SELECT title, slug, timezone, IFNULL(hours,"NULL"), state, is_default FROM joom_webgbooking_locations').split('\n')
opr = sql('SELECT title, user_id IS NULL, use_site_hours, google_write_calendar IS NULL, google_read_calendars IS NULL, state, is_default FROM joom_webgbooking_operators').split('\n')
# 0.38.0 (S1-12b): the zone of the default place is NULL = the zone of the site, read live (a zone written at migration time would be frozen)
check('U13 ONE default location: title = name of the site, hours NULL (= the Options), time zone NULL (= the site, read live), active', loc == ['%s\tdefault\tNULL\tNULL\t1\t1' % SITE], loc)
check('U14 ONE default operator: title = the host option, follows the hours of the site, calendars NULL (= the Google row), active', opr == ['%s\t1\t1\t1\t1\t1\t1' % HOST], opr)
check('U15 no row in service_operator, service_resource, schedules, exceptions, staff, resources (the engine must give the slots of today)', all(sql('SELECT COUNT(*) FROM joom_webgbooking_%s' % t) == '0' for t in ('service_operator', 'service_resource', 'schedules', 'exceptions', 'staff', 'resources')), '')

# the bookings
lid, oid = sql('SELECT id FROM joom_webgbooking_locations'), sql('SELECT id FROM joom_webgbooking_operators')
check('U16 every booking points to the default operator and location', sql('SELECT COUNT(*) FROM joom_webgbooking_bookings WHERE operator_id=%s AND location_id=%s' % (oid, lid)) == '8', sql('SELECT operator_id, location_id FROM joom_webgbooking_bookings'))
check('U17 seats = 1 everywhere, the other new columns empty', sql('SELECT COUNT(*) FROM joom_webgbooking_bookings WHERE seats=1 AND resource_id IS NULL AND service_id IS NULL AND origin IS NULL AND internal_notes IS NULL AND attendance IS NULL AND sync_state IS NULL AND resource_event_id IS NULL AND session_id IS NULL') == '8', '')
got = {int(l.split('\t')[0]): (l.split('\t')[1], l.split('\t')[2]) for l in sql("SELECT id, IFNULL(start_utc,'NULL'), IFNULL(end_utc,'NULL') FROM joom_webgbooking_bookings").split('\n')}
bad = {i: (got.get(i), e) for i, e in EXPECT.items() if got.get(i) != e}
check('U18 start_utc / end_utc are right on all eight (four through the page, winter, summer, the spring change by hand, and the broken row left empty)', not bad, bad)
check('U19 the winter row is 09:00 UTC (CET) and the summer one 08:00 UTC (CEST), the spring one ends 01:30 UTC (an hour of real time over the change)', got[ids['winter']][0] == '2027-01-15 09:00:00' and got[ids['summer']][0] == '2027-07-15 08:00:00' and got[ids['spring']][1] == '2027-03-28 01:30:00', '')
reg = sql("SELECT v FROM joom_webgbooking_kv WHERE k='migr:0370'")
check('U20 the register migr:0370 says what was done', '"utc_filled":7' in reg and '"utc_skipped":1' in reg, reg)

# what the 0.37.0 site shows
check('U21 the slots of the month are byte for byte those of 0.36.4 for five elements', slots(ev) == slots_before, [k for k, v in slots(ev).items() if v != slots_before[k]])

# ------------------------------------------------------------------ the second postflight
# what the 0.36.4 code leaves on a row written after the update: empty new columns (a cancelled row, so the slots do not move)
sql("INSERT INTO joom_webgbooking_bookings (created,booking_date,booking_time,customer_name,customer_email,status,duration_min) VALUES (NOW(),'%s','14:00','Tardiva','tardiva@example.invalid','cancelled',30)" % day(10))
nid = last_id()
sig, rows_all, cnt = schema_sig(), grab(['id'] + OLD_BOOKING_COLS[1:] + NEW_BOOKING_COLS), counts()
out = install(NEWZ)
check('U23 the same package installs again', 'successfully' in out, out)
sh(['docker', 'cp', os.path.join(HERE, 'mock') + '/.', J + ':/tmp/mock/'])
check('U24 second postflight: still one location and one operator, same schema to the last index', counts() == cnt and schema_sig() == sig, (counts(), cnt))
after_all = grab(['id'] + OLD_BOOKING_COLS[1:] + NEW_BOOKING_COLS)
check('U25 ... the row left empty by the old code is completed, every other row is untouched (all columns, old and new)', sql("SELECT operator_id=%s AND location_id=%s AND start_utc IS NOT NULL AND end_utc>start_utc FROM joom_webgbooking_bookings WHERE id=%d" % (oid, lid, nid)) == '1'
      and [l for l in after_all.split('\n') if not l.startswith('%d\t' % nid)] == [l for l in rows_all.split('\n') if not l.startswith('%d\t' % nid)], '')
# without the register: still nothing duplicated
sql("DELETE FROM joom_webgbooking_kv WHERE k='migr:0370'")
out = install(NEWZ)
check('U26 third postflight without the register: nothing duplicated, the register is written again', counts() == cnt and sql("SELECT COUNT(*) FROM joom_webgbooking_kv WHERE k='migr:0370'") == '1' and schema_sig() == sig and sql('SELECT COUNT(*) FROM joom_webgbooking_locations WHERE is_default=1') == '1' and sql('SELECT COUNT(*) FROM joom_webgbooking_operators WHERE is_default=1') == '1', counts())
check('U27 ... and the slots are still the same', slots(ev) == slots_before, '')
rr = book('hour', day(8), '10:00', email='dopo@example.invalid', name='Dopo Aggiornamento')
check('U28 a booking made after the update works (Google, email)', rr.get('ok') is True and sql("SELECT COUNT(*) FROM joom_webgbooking_bookings WHERE customer_email='dopo@example.invalid' AND google_event_id IS NOT NULL AND google_event_id<>''") == '1', rr)

print('RESULT pass=%d fail=%d' % (RES['pass'], RES['fail']))
