"""0.38.0 S1-2, hours and exceptions in the planner (plan 2.2): the windows of a candidate = (hours of the site or of the place) x shifts of the
operator (use_site_hours = 0) - exceptions (site, place, operator, resource; closed and open), the same windows at the booking, at the move and at the late payment.
  Z  the pure tests of Availability\\Windows (windows_pure.php, run inside the container) all pass
  A  no schedule and no exception: the grid of the site, nothing changes
  B  several shifts, a lunch break, validity dates of a shift
  C  holidays and closed stretches of an operator; the booking posted straight into a closed hour is refused
  D  the site closed; a place closed (each shift is held at ITS place, not only the default one); a place with a time zone of its own
  E  an extra shift (open), on a day the site is closed and outside the opening hours of a place
  F  daylight saving: the two changes of 2027 (28 March, 31 October) as booked, slots and UTC
  G  hostile rows in the database: unknown scope or kind, dates inverted or not dates, start after end, ids that do not exist, weekday out of range:
     ignored, nothing opens, no error
  H  the move to a closed hour is refused; the late payment into a closed hour goes to review
  I  the keys of the two tables exist and a reinstall brings back a dropped key without touching a row
Needs WGB_E2E_ADMIN_PASS only through the common helpers.   python t_v380_windows.py <port> <prefix>"""
import sys, os, re, json, html, time, hashlib, datetime
from wgbtest import *
from t_pay_lib import *
import t_pay_lib

TBL = 'joom_webgbooking_eventtypes'
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))


def q(v):
    return "'" + str(v).replace('\\', '\\\\').replace("'", "''") + "'"


def add_service(slug, title, **kw):
    f = dict(slug=slug, title=title, description='', state=1, listed=1, duration='30', buffer_before='', buffer_after='', location='phone',
             avail_start='', avail_end='', avail_days='', avail_notice='', avail_window='', price_amount='', price_currency='', price_label='',
             custom_fields='', staff_to='', redirect_url='', confirm_manual=0, allow_guest=1, show_newsletter=0, ordering=0)
    f.update(kw)
    sql('INSERT INTO %s (%s,created,modified) VALUES (%s,NOW(),NOW())' % (TBL, ','.join(f), ','.join(q(v) for v in f.values())))
    return int(sql('SELECT id FROM %s WHERE slug=%s' % (TBL, q(slug))))


def add_operator(slug, title, site_hours=0):
    sql('INSERT INTO joom_webgbooking_operators (title,slug,use_site_hours,state,ordering,is_default) VALUES (%s,%s,%d,1,5,0)' % (q(title), q(slug), site_hours))
    return int(sql('SELECT id FROM joom_webgbooking_operators WHERE slug=%s' % q(slug)))


def enable(service_id, operator_id, order=0):
    sql('REPLACE INTO joom_webgbooking_service_operator (service_id,operator_id,visible,ordering) VALUES (%d,%d,1,%d)' % (service_id, operator_id, order))


def add_loc(slug, hours=None, tz=None):
    sql("INSERT INTO joom_webgbooking_locations (title,slug,state,ordering,is_default,hours,timezone) VALUES (%s,%s,1,1,0,%s,%s)" % (q(slug), q(slug), q(hours) if hours else 'NULL', q(tz) if tz else 'NULL'))
    return int(sql('SELECT id FROM joom_webgbooking_locations WHERE slug=%s' % q(slug)))


def shift(op, wd, s, e, loc=None, vf=None, vt=None):
    sql('INSERT INTO joom_webgbooking_schedules (operator_id,weekday,start_min,end_min,location_id,valid_from,valid_to) VALUES (%d,%d,%d,%d,%s,%s,%s)'
        % (op, wd, s, e, loc if loc else 'NULL', q(vf) if vf else 'NULL', q(vt) if vt else 'NULL'))


def exc(scope, sid, d1, d2, s=None, e=None, kind='closed', loc=None):
    sql('INSERT INTO joom_webgbooking_exceptions (scope,scope_id,date_from,date_to,start_min,end_min,kind,location_id) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)'
        % (q(scope), sid if sid is not None else 'NULL', q(d1), q(d2), 'NULL' if s is None else s, 'NULL' if e is None else e, q(kind), loc if loc else 'NULL'))


def direct_cfg(slug):
    st, h, b = http_get('/prenota/' + slug)
    m = re.search(r'data-wgb="([^"]+)"', b)
    return json.loads(html.unescape(m.group(1)))


def rowd(i, cols='status,operator_id,booking_date,booking_time,start_utc,end_utc'):
    return dict(zip(cols.split(','), sql('SELECT %s FROM joom_webgbooking_bookings WHERE id=%d' % (cols, i)).split('\t')))


def slots(cfg, d):
    return month(cfg['ev'], d, d).get(d, [])


def grid(ranges, dur=30, step=30):
    out = []
    for a, b in ranges:
        m = a
        while m + dur <= b:
            out.append('%02d:%02d' % (m // 60, m % 60))
            m += step
    return sorted(set(out))


def weekday_offset(wd, start=20):
    for o in range(start, start + 8):
        if int(datetime.date.fromisoformat(day(o)).strftime('%w')) == wd:
            return o


def reset_struct():
    for t in ('schedules', 'exceptions', 'service_resource', 'resources', 'service_operator', 'booking_resource', 'bookings', 'kv', 'eventtypes'):
        sql('DELETE FROM joom_webgbooking_' + t)
    sql('DELETE FROM joom_webgbooking_operators WHERE is_default=0')
    sql('DELETE FROM joom_webgbooking_locations WHERE is_default=0')
    sql('UPDATE joom_webgbooking_locations SET hours=NULL, timezone=NULL')
    sql('DELETE FROM joom_webgbooking_kv')


def reschedule(bid, d, t):
    tok = sql('SELECT manage_token FROM joom_webgbooking_bookings WHERE id=%d' % bid)
    sql("UPDATE joom_webgbooking_bookings SET updated=DATE_SUB(UTC_TIMESTAMP(), INTERVAL 5 MINUTE) WHERE id=%d" % bid)
    return Sess().post(AJAX + '&action=reschedule', {'token': tok, 'date': d, 'time': t, 'tz': '', 'ts': '0'})


def try_book(cfg, d, t, tag):
    return book(None, d, t, email=tag + '@example.invalid', phone='0612345678', cfg=cfg)


def stored(tag):
    return int(sql("SELECT COUNT(*) FROM joom_webgbooking_bookings WHERE customer_email='%s@example.invalid'" % tag))


reset_env()
jx('php /tmp/mock/init.php >/dev/null')
opt_set('work_days', '1,2,3,4,5')
reset_struct()
DEF = int(sql('SELECT id FROM joom_webgbooking_operators WHERE is_default=1'))
LOC = int(sql('SELECT id FROM joom_webgbooking_locations WHERE is_default=1'))
# the two Mondays are a week apart and BOTH inside the booking horizon (30 days), whatever the weekday of today (the old pair was 33 days out on a Wednesday)
_M = weekday_offset(1, 14)
MON = day(_M)
MON2 = day(_M + 7)
SAT = day(weekday_offset(6, 20))
TUE = (datetime.date.fromisoformat(MON) + datetime.timedelta(days=1)).isoformat()

# ============================================================ Z. the pure tests
print('--- Z. pure tests of Windows')
jx('mkdir -p /tmp/wgbpure')
sh(['docker', 'cp', os.path.join(ROOT, 'src', 'plg_system_webgbooking', 'src', 'Availability', 'Windows.php'), J + ':/tmp/wgbpure/Windows.php'])
sh(['docker', 'cp', os.path.join(HERE, 'windows_pure.php'), J + ':/tmp/wgbpure/windows_pure.php'])
out = jx('php /tmp/wgbpure/windows_pure.php /tmp/wgbpure/Windows.php')
m = re.search(r'RESULT pass=(\d+) fail=(\d+)', out)
check('Z1 the pure tests of Windows: all pass (%s)' % (m.group(0) if m else 'no result'), bool(m) and int(m.group(2)) == 0 and int(m.group(1)) >= 100, '\n'.join(l for l in out.splitlines() if l.startswith('FAIL'))[:900])

# ============================================================ A. nothing configured
print('--- A. empty tables')
svc = add_service('base', 'Base')
enable(svc, DEF, 0)
cfg = direct_cfg('base')
check('A1 no schedule, no exception: the grid of the site (09:00-17:30), the weekend closed', slots(cfg, MON) == grid([(540, 1080)]) and slots(cfg, SAT) == [], slots(cfg, MON)[:3])
check('A2 the tables are empty', sql('SELECT (SELECT COUNT(*) FROM joom_webgbooking_schedules)+(SELECT COUNT(*) FROM joom_webgbooking_exceptions)') == '0')
BASE_MON = slots(cfg, MON)

# ============================================================ B. shifts
print('--- B. shifts and pauses')
reset_struct()
ob = add_operator('turni', 'Turni')
svc = add_service('turni', 'Turni')
enable(svc, ob, 0)
tcfg = direct_cfg('turni')
shift(ob, 1, 540, 780)
shift(ob, 1, 840, 1080)
check('B1 two shifts on a Monday = a lunch break 13:00-14:00', slots(tcfg, MON) == grid([(540, 780), (840, 1080)]), slots(tcfg, MON))
check('B2 no shift on Tuesday = closed, the hours of the site do not leak in', slots(tcfg, TUE) == [], slots(tcfg, TUE))
r = try_book(tcfg, MON, '13:00', 'b1')
check('B3 a booking posted straight into the break is refused and nothing is stored', r.get('ok') is False and stored('b1') == 0, r)
r = try_book(tcfg, MON, '14:00', 'b2')
check('B4 one right after the break is accepted and written to this operator', r.get('ok') is True and rowd(last_id())['operator_id'] == str(ob), r)
sql('DELETE FROM joom_webgbooking_bookings')
sql("UPDATE joom_webgbooking_schedules SET valid_from=%s WHERE start_min=840" % q(MON2))
check('B5 the afternoon shift starts being valid next Monday: only the morning today', slots(tcfg, MON) == grid([(540, 780)]) and slots(tcfg, MON2) == grid([(540, 780), (840, 1080)]), slots(tcfg, MON))
sql("UPDATE joom_webgbooking_schedules SET valid_from=NULL, valid_to=%s WHERE start_min=840" % q(MON))
check('B6 valid_to is inclusive: today yes, next Monday no', slots(tcfg, MON) == grid([(540, 780), (840, 1080)]) and slots(tcfg, MON2) == grid([(540, 780)]), slots(tcfg, MON2))
sql("UPDATE joom_webgbooking_schedules SET valid_to=NULL")

# ============================================================ C. holidays, closed stretches
print('--- C. holidays and closed stretches')
exc('operator', ob, MON, TUE)
check('C1 holidays of the operator Monday and Tuesday: no slot', slots(tcfg, MON) == [] and slots(tcfg, TUE) == [], '')
check('C2 the week after he works', slots(tcfg, MON2) == grid([(540, 780), (840, 1080)]), '')
r = try_book(tcfg, MON, '10:00', 'c1')
check('C3 a booking posted straight on a holiday is refused (the check under the lock uses the same windows)', r.get('ok') is False and stored('c1') == 0, r)
sql('DELETE FROM joom_webgbooking_exceptions')
exc('operator', ob, MON, MON, 600, 720)
check('C4 closed 10:00-12:00 for the operator: 09:00-09:30 and 12:00-12:30, then the afternoon', slots(tcfg, MON) == grid([(540, 600), (720, 780), (840, 1080)]), slots(tcfg, MON))
check('C5 posted into the closed stretch: refused; just after it: accepted', try_book(tcfg, MON, '10:30', 'c2').get('ok') is False and stored('c2') == 0 and try_book(tcfg, MON, '12:00', 'c3').get('ok') is True, '')
sql('DELETE FROM joom_webgbooking_bookings')
sql('DELETE FROM joom_webgbooking_exceptions')
other = add_operator('altro', 'Altro')
shift(other, 1, 540, 1080)
enable(svc, other, 1)
exc('operator', other, MON, MON)
check('C6 the holidays of ANOTHER operator do not touch the first one', slots(tcfg, MON) == grid([(540, 780), (840, 1080)]), slots(tcfg, MON))
sql('DELETE FROM joom_webgbooking_exceptions')
sql('DELETE FROM joom_webgbooking_operators WHERE id=%d' % other)
sql('DELETE FROM joom_webgbooking_service_operator WHERE operator_id=%d' % other)
sql('DELETE FROM joom_webgbooking_schedules WHERE operator_id=%d' % other)

# ============================================================ D. site, place, zone
print('--- D. site and places')
exc('site', None, MON, MON)
check('D1 the site closed for a day: the operator with his own hours is closed too', slots(tcfg, MON) == [] and slots(tcfg, MON2) != [], '')
check('D2 the same for the default operator who follows the site', slots(cfg, MON) == [], slots(cfg, MON)[:3])
r = try_book(tcfg, MON, '10:00', 'd1')
check('D3 a booking posted straight into a day the site is closed is refused', r.get('ok') is False and stored('d1') == 0, r)
sql('DELETE FROM joom_webgbooking_exceptions')
sql('DELETE FROM joom_webgbooking_schedules')
L2 = add_loc('sede-2')
shift(ob, 1, 540, 780)               # no place = the default place
shift(ob, 1, 840, 1080, L2)
check('D4 two places, no exception: both shifts', slots(tcfg, MON) == grid([(540, 780), (840, 1080)]), '')
exc('location', L2, MON, MON)
check('D5 the second place closed: ITS shift (the afternoon) goes, the morning at the default place stays (0.38.0: before, only the default place was looked at)', slots(tcfg, MON) == grid([(540, 780)]), slots(tcfg, MON))
r = try_book(tcfg, MON, '14:30', 'd2')
check('D6 posted into the closed place: refused', r.get('ok') is False and stored('d2') == 0, r)
check('D7 the second place is closed that day only', slots(tcfg, MON2) == grid([(540, 780), (840, 1080)]), '')
sql('DELETE FROM joom_webgbooking_exceptions')
exc('location', LOC, MON, MON)
check('D8 the default place closed: the morning goes, the afternoon at the second place stays', slots(tcfg, MON) == grid([(840, 1080)]), slots(tcfg, MON))
sql('DELETE FROM joom_webgbooking_exceptions')
exc('location', 99999, MON, MON)
exc('operator', 99999, MON, MON)
exc('resource', 99999, MON, MON)
check('D9 closures of a place, an operator and a resource that do not exist: ignored', slots(tcfg, MON) == grid([(540, 780), (840, 1080)]), slots(tcfg, MON))
sql('DELETE FROM joom_webgbooking_exceptions')
# the time zone of the place
sql('DELETE FROM joom_webgbooking_schedules')
NY = add_loc('new-york', tz='America/New_York')
shift(ob, 1, 540, 1080, NY)
check('D10 a place in New York: 09:00-18:00 there is 15:00-24:00 in Rome (the site clock) in winter', slots(tcfg, MON) == grid([(900, 1440)]), slots(tcfg, MON))
r1, r2 = try_book(tcfg, MON, '14:30', 'd3'), try_book(tcfg, MON, '15:00', 'd4')
check('D11 14:30 Rome (08:30 New York) refused, 15:00 accepted and written as 14:00 UTC', r1.get('ok') is False and r2.get('ok') is True and rowd(last_id())['start_utc'].endswith('14:00:00'), (r1, r2, rowd(last_id())))
sql('DELETE FROM joom_webgbooking_bookings')
sql("UPDATE joom_webgbooking_locations SET timezone='Europe/Rome' WHERE id=%d" % NY)
check('D12 the zone of the site written on the place: not converted (09:00-17:30)', slots(tcfg, MON) == grid([(540, 1080)]), slots(tcfg, MON))
sql("UPDATE joom_webgbooking_locations SET timezone='Nowhere/Land' WHERE id=%d" % NY)
check('D13 a zone name that is not a zone: the place follows the site, no error', slots(tcfg, MON) == grid([(540, 1080)]), slots(tcfg, MON))
sql("UPDATE joom_webgbooking_locations SET timezone=NULL WHERE id=%d" % NY)
check('D14 no zone: the clock of the site', slots(tcfg, MON) == grid([(540, 1080)]), slots(tcfg, MON))

# ============================================================ E. an extra shift
print('--- E. extra shifts')
reset_struct()
svc = add_service('base', 'Base')
enable(svc, DEF, 0)
cfg = direct_cfg('base')
exc('site', None, SAT, SAT, 600, 720, 'open')
check('E1 the site is open on Saturday 10:00-12:00 only that day (the default operator follows the site)', slots(cfg, SAT) == grid([(600, 720)]), slots(cfg, SAT))
check('E2 the next Saturday is closed again', slots(cfg, day(weekday_offset(6, 28))) == [], '')
r = try_book(cfg, SAT, '10:30', 'e1')
check('E3 a booking in the extra shift is accepted', r.get('ok') is True, r)
sql('DELETE FROM joom_webgbooking_bookings')
sql('DELETE FROM joom_webgbooking_exceptions')
exc('operator', DEF, SAT, SAT, 540, 600, 'open')
check('E4 an extra shift of the operator on a closed day', slots(cfg, SAT) == grid([(540, 600)]), slots(cfg, SAT))
sql('DELETE FROM joom_webgbooking_exceptions')
exc('site', None, MON, MON, 780, 840)
exc('site', None, MON, MON, 780, 810, 'open')
check('E5 a closed stretch then an open one on the same site: the later one wins (13:00 reopened for half an hour)', slots(cfg, MON) == grid([(540, 780), (780, 810), (840, 1080)]), slots(cfg, MON))
sql('DELETE FROM joom_webgbooking_exceptions')
reset_struct()
ob = add_operator('turni', 'Turni')
svc = add_service('turni', 'Turni')
enable(svc, ob, 0)
tcfg = direct_cfg('turni')
LB = add_loc('sede-b', hours='{"1":[[660,900]]}')
shift(ob, 1, 600, 1020, LB)
check('E6 a shift cut to the hours of its place: 11:00-15:00', slots(tcfg, MON) == grid([(660, 900)]), slots(tcfg, MON))
exc('operator', ob, MON, MON, 480, 600, 'open')
check('E7 an `open` of the operator is what it says: it may open OUTSIDE the hours of the place (08:00-10:00 added)', slots(tcfg, MON) == grid([(480, 600), (660, 900)]), slots(tcfg, MON))
sql('DELETE FROM joom_webgbooking_exceptions')
exc('site', None, MON, MON)
exc('operator', ob, MON, MON, 840, 900, 'open')
check('E8 the site closed and an extra shift of the operator the same day: the operator opens it again (the most specific wins)', slots(tcfg, MON) == grid([(840, 900)]), slots(tcfg, MON))

# ============================================================ F. daylight saving
print('--- F. daylight saving')
opt_set('window_days', '400')
reset_struct()
ob = add_operator('notte', 'Notte')
svc = add_service('notte', 'Notte')
enable(svc, ob, 0)
fcfg = direct_cfg('notte')
shift(ob, 0, 0, 1440)
GONE = {'2027-03-28': ['02:00', '02:30']}  # the hour the clocks skip in spring: it does not exist, so it is not offered
DST = [('2027-03-28', 'spring: 23 hours', 2, 3), ('2027-10-31', 'autumn: 25 hours', 1, 2)]
for d, label, off_after, _ in DST:
    sl = slots(fcfg, d)
    check('F1 %s (%s): a window of the whole day gives the wall-clock slots of the grid that exist, sorted, no error' % (d, label), len(sl) == 48 - len(GONE.get(d, [])) and not set(sl) & set(GONE.get(d, [])) and sl == sorted(sl) and sl[0] == '00:00' and sl[-1] == '23:30', (len(sl), sl[:3], sl[-2:]))
for d, label, off_after, _ in DST:
    exc('site', None, d, d, 780, 840)
    sl = slots(fcfg, d)
    check('F2 %s: a lunch break 13:00-14:00 is the same wall minutes (12:30 and 14:00 free, 13:00 and 13:30 gone)' % d, '12:30' in sl and '14:00' in sl and '13:00' not in sl and '13:30' not in sl and len(sl) == 46 - len(GONE.get(d, [])), (len(sl), sl[24:30]))
    r = try_book(fcfg, d, '14:00', 'f' + d[-5:].replace('-', ''))
    utc = rowd(last_id())['start_utc'] if r.get('ok') else ''
    want = '%02d:00:00' % (14 - off_after)
    check('F3 %s: a booking at 14:00 is written with its real UTC (%s)' % (d, want), r.get('ok') is True and utc.endswith(want), (r, utc))
    r = try_book(fcfg, d, '13:00', 'g' + d[-5:].replace('-', ''))
    check('F4 %s: posted into the break: refused' % d, r.get('ok') is False, r)
sql('DELETE FROM joom_webgbooking_exceptions')
sql('DELETE FROM joom_webgbooking_bookings')
# the night that has a change of clock inside a shift: 01:00-04:00
sql('DELETE FROM joom_webgbooking_schedules')
shift(ob, 0, 60, 240)
for d, label, off_after, _ in DST:
    sl = slots(fcfg, d)
    check('F5 %s: a shift 01:00-04:00 across the change gives the wall slots 01:00 to 03:30 that exist, no error' % d, sl == [x for x in grid([(60, 240)]) if x not in GONE.get(d, [])], sl)
reset_struct()
opt_set('window_days', '30')

# ============================================================ G. hostile rows
print('--- G. hostile rows in the database')
reset_struct()
ob = add_operator('turni', 'Turni')
svc = add_service('turni', 'Turni')
svc0 = add_service('base', 'Base')
enable(svc, ob, 0)
enable(svc0, DEF, 0)
tcfg, bcfg = direct_cfg('turni'), direct_cfg('base')
shift(ob, 1, 540, 1080)
good_t, good_b = slots(tcfg, MON), slots(bcfg, MON)
sat_t, sat_b = slots(tcfg, SAT), slots(bcfg, SAT)
check('G0 the starting point', good_t == grid([(540, 1080)]) and good_b == grid([(540, 1080)]) and sat_t == [] and sat_b == [], '')
for scope, kind in (('planet', 'closed'), ('planet', 'open'), ('', 'closed'), ('site', 'maybe'), ('site', ''), ('operator', 'close'), ('LOCATION', 'closed'), ('Site', 'open')):
    exc(scope, ob, MON, MON, 600, 700, kind)
    exc(scope, ob, SAT, SAT, 600, 700, kind)
check('G1 unknown scope or kind (any case): ignored, nothing closes and nothing opens', slots(tcfg, MON) == good_t and slots(bcfg, MON) == good_b and slots(tcfg, SAT) == [] and slots(bcfg, SAT) == [], (slots(tcfg, MON)[:3], slots(tcfg, SAT)))
sql('DELETE FROM joom_webgbooking_exceptions')
exc('site', None, MON2, MON, None, None, 'closed')                 # dates inverted
exc('site', None, SAT, SAT, 900, 600, 'open')                       # start after end
exc('operator', ob, SAT, SAT, 600, 600, 'open')                     # start equal end
exc('site', None, SAT, SAT, 3000, 4000, 'open')                     # minutes beyond the day
exc('operator', ob, SAT, SAT, 0, 5000, 'open')                      # end beyond the day
exc('site', None, MON, MON, 5000, 6000, 'closed')                   # a closed stretch that starts after the day: nothing to close
check('G2 dates inverted, start after or equal to end, minutes beyond the day: a day that is closed stays closed, an open day stays open', slots(tcfg, MON) == good_t and slots(bcfg, MON) == good_b and slots(tcfg, SAT) == [] and slots(bcfg, SAT) == [], (slots(tcfg, MON)[:3], slots(tcfg, SAT), slots(bcfg, SAT)))
sql('DELETE FROM joom_webgbooking_exceptions')
exc('site', None, MON, MON, 600, 65535, 'closed')                   # closed up to a huge end: clamped to the day, in doubt closed
check('G3 a CLOSED rule with an end far beyond the day closes from its start to the end of the day', slots(bcfg, MON) == grid([(540, 600)]), slots(bcfg, MON))
sql('DELETE FROM joom_webgbooking_exceptions')
exc('operator', 999999, MON, MON)
exc('resource', 999999, MON, MON)
exc('location', 999999, MON, MON)
exc('operator', 0, MON, MON)
exc('location', 0, MON, MON)
sql("INSERT INTO joom_webgbooking_exceptions (scope,scope_id,date_from,date_to,kind) VALUES ('operator',NULL,%s,%s,'closed')" % (q(MON), q(MON)))
check('G4 ids that do not exist, id 0 and no id: nothing is closed', slots(tcfg, MON) == good_t and slots(bcfg, MON) == good_b, '')
sql('DELETE FROM joom_webgbooking_exceptions')
shift(ob, 9, 0, 1440)                                               # weekday out of range
shift(ob, 200, 0, 1440)
shift(ob, 6, 900, 600)                                              # start after end
shift(ob, 6, 600, 600)
shift(ob, 6, 600, 5000)                                             # end beyond the day
shift(ob, 6, 3000, 4000)
shift(ob, 6, 0, 1440, 999999)                                       # a place that does not exist: the shift stays whole (no hours known)
sql('DELETE FROM joom_webgbooking_schedules WHERE end_min=1440 AND location_id=999999')
check('G5 schedule rows with weekday out of range, start after end, minutes beyond the day: skipped, Saturday stays closed, Monday intact', slots(tcfg, SAT) == [] and slots(tcfg, MON) == good_t, (slots(tcfg, SAT), slots(tcfg, MON)[:3]))
shift(ob, 6, 600, 720, 999999)
check('G6 a shift whose place does not exist is kept whole (no hours known to cut it): 10:00-12:00 Saturday', slots(tcfg, SAT) == grid([(600, 720)]), slots(tcfg, SAT))
sql('DELETE FROM joom_webgbooking_schedules WHERE weekday=6')
sql("UPDATE joom_webgbooking_locations SET hours='{\"x\":[[1,2]],\"9\":[[1,2]]}', timezone='Not/A_Zone' WHERE is_default=1")
check('G7 hours of the default place that name no weekday (junk keys only) and a zone that is junk: no hours of its own, no error', slots(tcfg, MON) == good_t and slots(bcfg, MON) == good_b, slots(tcfg, MON)[:3])
sql("UPDATE joom_webgbooking_locations SET hours='{\"1\":[[\"a\",\"b\"],[900,100],[-5,10],[0,9999]]}' WHERE is_default=1")
check('G7b a Monday with only junk pairs is a Monday with no hours = closed (in doubt, closed): the operator with his own hours loses it, and so does who follows the place (its hours are his)', slots(tcfg, MON) == [] and slots(bcfg, MON) == [], (slots(tcfg, MON)[:3], slots(bcfg, MON)[:3]))
sql("UPDATE joom_webgbooking_locations SET hours=NULL, timezone=NULL")
r = try_book(tcfg, SAT, '10:00', 'g1')
check('G8 a booking posted on a Saturday that only junk rows try to open: refused', r.get('ok') is False and stored('g1') == 0, r)
check('G9 the answer is still JSON for every probe (no PHP warning printed into the response)', all(isinstance(month(c['ev'], d, d), dict) for c in (tcfg, bcfg) for d in (MON, SAT)), '')

# ============================================================ H. reschedule and late payment
print('--- H. reschedule and late payment')
reset_struct()
t_pay_lib.fresh()
ob = add_operator('turni', 'Turni')
svc = add_service('turni', 'Turni')
enable(svc, ob, 0)
tcfg = direct_cfg('turni')
shift(ob, 1, 540, 1080)
try_book(tcfg, MON, '12:00', 'h1')
bk = last_id()
exc('operator', ob, MON, MON, 840, 960)
out = reschedule(bk, MON, '14:30')
check('H1 a move into an hour closed by an exception is refused, the booking stays at 12:00', rowd(bk)['booking_time'] == '12:00', (out[:140], rowd(bk)))
out = reschedule(bk, MON, '16:00')
check('H2 a move to an open hour works', rowd(bk)['booking_time'] == '16:00', (out[:140], rowd(bk)))
sql('DELETE FROM joom_webgbooking_exceptions')
sql('DELETE FROM joom_webgbooking_bookings')
paid = add_service('pagato', 'Pagato', price_amount='29', price_currency='EUR')
enable(paid, ob, 0)
pcfg = direct_cfg('pagato')
r = try_book(pcfg, MON, '10:00', 'h2')
bp = last_id()
check('H3 a paid booking waits for the payment', r.get('ok') is True and rowd(bp)['status'] == 'awaiting_payment', (r, rowd(bp)))
sid = dbrow(bp)['stripe_session_id']
sql("UPDATE joom_webgbooking_bookings SET hold_until=DATE_SUB(UTC_TIMESTAMP(), INTERVAL 5 MINUTE), status='expired', payment_status='expired' WHERE id=%d" % bp)
exc('operator', ob, MON, MON, 540, 1080)                           # the operator is on leave that day, decided after the booking began
pay_in_mock(sid)
st, out = webhook(event('checkout.session.completed', sid))
check('H4 the hold lapsed, then the operator was closed for that day, then the money arrived: paid but NOT confirmed (review), nobody booked into a closed hour', out.get('result') == 'review' and rowd(bp)['status'] == 'needs_review', (out, rowd(bp)))
t_pay_lib.init()

# ============================================================ I. the keys, and a reinstall
print('--- I. keys and reinstall')
reset_struct()
ob = add_operator('turni', 'Turni')
shift(ob, 1, 540, 1080)
shift(ob, 1, 600, 700, None, MON)
exc('site', None, MON, MON, 600, 700)
exc('operator', ob, MON, MON, 800, 900, 'open')


def keycols(table, key):
    return sql("SELECT GROUP_CONCAT(COLUMN_NAME ORDER BY SEQ_IN_INDEX) FROM information_schema.STATISTICS WHERE TABLE_SCHEMA='joomla' AND TABLE_NAME='%s' AND INDEX_NAME='%s'" % (table, key))


check('I1 schedules has a key on (operator_id, weekday), exceptions on (scope, scope_id, date_from, date_to)', keycols('joom_webgbooking_schedules', 'idx_operator_day') == 'operator_id,weekday' and keycols('joom_webgbooking_exceptions', 'idx_scope') == 'scope,scope_id,date_from,date_to', (keycols('joom_webgbooking_schedules', 'idx_operator_day'), keycols('joom_webgbooking_exceptions', 'idx_scope')))
snap = lambda: (sql('SELECT MD5(GROUP_CONCAT(CONCAT_WS("|",id,operator_id,weekday,start_min,end_min,IFNULL(location_id,"n"),IFNULL(valid_from,"n"),IFNULL(valid_to,"n")) ORDER BY id)) FROM joom_webgbooking_schedules'),
                sql('SELECT MD5(GROUP_CONCAT(CONCAT_WS("|",id,scope,IFNULL(scope_id,"n"),date_from,date_to,IFNULL(start_min,"n"),IFNULL(end_min,"n"),kind) ORDER BY id)) FROM joom_webgbooking_exceptions'))
before = snap()
sql('ALTER TABLE joom_webgbooking_schedules DROP KEY idx_operator_day')
sql('ALTER TABLE joom_webgbooking_exceptions DROP KEY idx_scope')
check('I2 both keys dropped (to simulate a table that has none)', keycols('joom_webgbooking_schedules', 'idx_operator_day') in ('', 'NULL') and keycols('joom_webgbooking_exceptions', 'idx_scope') in ('', 'NULL'), '')
out = sh(['docker', 'exec', '-w', '/var/www/html', J, 'php', 'cli/joomla.php', 'extension:install', '--path=/tmp/new.zip'])
check('I3 a reinstall of the package brings both keys back and does not touch a row', keycols('joom_webgbooking_schedules', 'idx_operator_day') == 'operator_id,weekday' and keycols('joom_webgbooking_exceptions', 'idx_scope') == 'scope,scope_id,date_from,date_to' and snap() == before, (out[-200:], snap(), before))
out = sh(['docker', 'exec', '-w', '/var/www/html', J, 'php', 'cli/joomla.php', 'extension:install', '--path=/tmp/new.zip'])
check('I4 a second reinstall with the keys in place: nothing changes, nothing breaks', snap() == before and keycols('joom_webgbooking_exceptions', 'idx_scope') == 'scope,scope_id,date_from,date_to', out[-200:])

reset_struct()
jx('rm -rf /tmp/wgbpure')
print('RESULT pass=%d fail=%d' % (RES['pass'], RES['fail']))
