"""0.37.0 E4, the planner by key: bookings, busy times and locks per operator, and the columns operator_id / location_id / start_utc / end_utc
written by every way a booking is made or moved (book, pay, reschedule).
With ONE operator nothing changes (the first block: columns written, slots as before, a second operator that does not serve the service
changes nothing). With two operators who serve the same saved event type (a "service"): each has its own bookings, its own Google calendars and
its own lock, "any" takes the first one who is free (or the one the service's any_mode picks), a payment that arrives late is checked against
ITS operator, a reschedule stays with its operator. Needs WGB_E2E_ADMIN_PASS only through the common helpers."""
import sys, os, re, json, html, time, threading, subprocess, hashlib, datetime
from wgbtest import *
from t_pay_lib import *
import t_pay_lib

TBL = 'joom_webgbooking_eventtypes'
SITE_TZ = 'Europe/Rome'


def q(v):
    return "'" + str(v).replace('\\', '\\\\').replace("'", "''") + "'"


def add_service(slug, title, **kw):
    f = dict(slug=slug, title=title, description='', state=1, listed=1, duration='30', buffer_before='', buffer_after='', location='phone',
             avail_start='', avail_end='', avail_days='', avail_notice='', avail_window='', price_amount='', price_currency='', price_label='',
             custom_fields='', staff_to='', redirect_url='', confirm_manual=0, allow_guest=1, show_newsletter=0, ordering=0)
    f.update(kw)
    sql('INSERT INTO %s (%s,created,modified) VALUES (%s,NOW(),NOW())' % (TBL, ','.join(f), ','.join(q(v) for v in f.values())))
    return int(sql('SELECT id FROM %s WHERE slug=%s' % (TBL, q(slug))))


def add_operator(slug, title, cal=None):
    sql('INSERT INTO joom_webgbooking_operators (title,slug,google_read_calendars,use_site_hours,state,ordering,is_default) VALUES (%s,%s,%s,1,1,5,0)'
        % (q(title), q(slug), q(json.dumps(cal)) if cal else 'NULL'))
    return int(sql('SELECT id FROM joom_webgbooking_operators WHERE slug=%s' % q(slug)))


def enable(service_id, operator_id, order=0):
    sql('REPLACE INTO joom_webgbooking_service_operator (service_id,operator_id,visible,ordering) VALUES (%d,%d,1,%d)' % (service_id, operator_id, order))


def direct_cfg(slug):
    st, h, b = http_get('/prenota/' + slug)
    m = re.search(r'data-wgb="([^"]+)"', b)
    return json.loads(html.unescape(m.group(1)))


def rowd(i, cols='status,operator_id,location_id,service_id,start_utc,end_utc,origin,booking_date,booking_time'):
    out = sql('SELECT %s FROM joom_webgbooking_bookings WHERE id=%d' % (cols, i))
    return dict(zip(cols.split(','), out.split('\t')))


def utc_of(d, t, minutes):
    code = ('$z=new DateTimeZone("%s");$s=new DateTime("%s %s:00",$z);$e=(clone $s)->modify("+%d minutes");$u=new DateTimeZone("UTC");'
            'echo $s->setTimezone($u)->format("Y-m-d H:i:s")."|".$e->setTimezone($u)->format("Y-m-d H:i:s");') % (SITE_TZ, d, t, minutes)
    return jx("php -r '%s'" % code).strip().split('|')


def busy_set(obj):
    jx("mkdir -p /tmp/gmock; cat > /tmp/gmock/busy.json <<'EOF'\n%s\nEOF" % json.dumps(obj))


def busy_clear():
    jx('rm -f /tmp/gmock/busy.json')


def iso_utc(d, t, minutes=0):
    s = utc_of(d, t, minutes)
    return s[1].replace(' ', 'T') + 'Z' if minutes else s[0].replace(' ', 'T') + 'Z'


def slots(cfg, d):
    return month(cfg['ev'], d, d).get(d, [])


reset_env()
jx('php /tmp/mock/init.php >/dev/null')
sql('DELETE FROM joom_webgbooking_service_operator')
sql("DELETE FROM joom_webgbooking_operators WHERE is_default=0")
sql('DELETE FROM %s' % TBL)
busy_clear()
DEF = int(sql('SELECT id FROM joom_webgbooking_operators WHERE is_default=1'))
LOC = int(sql('SELECT id FROM joom_webgbooking_locations WHERE is_default=1'))
D = 14

# ============================================================ 1. one operator: the same as before, plus the columns
print('--- 1. one operator')
cfg = page_cfg('half')
before = month(cfg['ev'], day(D), day(D + 6))
r = book('half', day(D), '10:00', email='uno@example.invalid', phone='0612345678')
b1 = last_id()
rw = rowd(b1)
check('U1 the booking carries the default operator and location, origin web', r.get('ok') is True and rw['operator_id'] == str(DEF) and rw['location_id'] == str(LOC) and rw['origin'] == 'web', (r, rw))
su, eu = utc_of(day(D), '10:00', 30)
check('U2 start_utc / end_utc are the local time in the zone of the site, as UTC, with the booking length', rw['start_utc'] == su and rw['end_utc'] == eu, (rw, su, eu))
check('U3 an element made by hand has no service', rw['service_id'] in ('NULL', ''), rw)
after = month(cfg['ev'], day(D), day(D + 6))
exp = {k: [t for t in v if not (k == day(D) and t == '10:00')] for k, v in before.items()}
exp = {k: v for k, v in exp.items() if v}
check('U4 the slots are those of before minus the booked one (same days, same order)', after == exp, (len(after), len(exp)))
# a second operator that serves no service: nothing changes, his bookings do not block the default one
op2 = add_operator('secondo', 'Secondo')
check('U5 an operator that serves nobody changes no slot', month(cfg['ev'], day(D), day(D + 6)) == after)
sql("INSERT INTO joom_webgbooking_bookings (created,booking_date,booking_time,customer_name,customer_email,status,duration_min,operator_id,start_utc,end_utc) VALUES (UTC_TIMESTAMP(),'%s','11:00','Altro','altro@example.invalid','confirmed',30,%d,'%s','%s')" % ((day(D),) + (op2,) + tuple(utc_of(day(D), '11:00', 30))))
check('U6 a booking of ANOTHER operator does not block the default one (11:00 still offered)', '11:00' in slots(cfg, day(D)))
sql("UPDATE joom_webgbooking_bookings SET operator_id=NULL WHERE customer_email='altro@example.invalid'")
check('U6b a booking with no operator (never migrated) blocks everybody, the safe side', '11:00' not in slots(cfg, day(D)))
sql("DELETE FROM joom_webgbooking_bookings WHERE customer_email='altro@example.invalid'")

# reschedule keeps the operator and moves the absolute time
tok = sql('SELECT manage_token FROM joom_webgbooking_bookings WHERE id=%d' % b1)
sql("UPDATE joom_webgbooking_bookings SET updated=DATE_SUB(UTC_TIMESTAMP(), INTERVAL 5 MINUTE) WHERE id=%d" % b1)
s = Sess()
out = s.post(AJAX + '&action=reschedule', {'token': tok, 'date': day(D + 1), 'time': '15:30', 'tz': '', 'ts': '0'})
rw = rowd(b1)
su, eu = utc_of(day(D + 1), '15:30', 30)
check('U7 reschedule: same operator, new date and time, start_utc / end_utc moved with them', rw['booking_date'] == day(D + 1) and rw['booking_time'] == '15:30' and rw['operator_id'] == str(DEF) and rw['start_utc'] == su and rw['end_utc'] == eu, (out[:120], rw, su, eu))

# ============================================================ 2. two operators for one service
print('--- 2. two operators, one service')
reset_env()
sql('DELETE FROM joom_webgbooking_service_operator')
sql('DELETE FROM %s' % TBL)
op2 = int(sql("SELECT id FROM joom_webgbooking_operators WHERE slug='secondo'"))
svc = add_service('visita', 'Visita')
enable(svc, DEF, 0)
enable(svc, op2, 1)
vcfg = direct_cfg('visita')
check('T1 the direct page of the service is there', vcfg.get('form') and vcfg.get('ev'), list(vcfg)[:5])
rs = []
for i, em in enumerate(['a', 'b', 'c']):
    rs.append(book(None, day(D), '10:00', email=em + '@example.invalid', phone='0612345678', cfg=vcfg))
ops = sql("SELECT GROUP_CONCAT(COALESCE(operator_id,'-') ORDER BY id) FROM joom_webgbooking_bookings WHERE booking_time='10:00' AND booking_date='%s'" % day(D))
check('T2 "any": the first takes the first operator, the second the second, the third finds nobody (two bookings, same time, different operators)', [x.get('ok') for x in rs] == [True, True, False] and ops == '%d,%d' % (DEF, op2), (rs, ops))
check('T2b the bookings carry the service', sql("SELECT COUNT(*) FROM joom_webgbooking_bookings WHERE service_id=%d" % svc) == '2')
check('T3 10:00 is not offered any more (both are busy), 10:30 is', '10:00' not in slots(vcfg, day(D)) and '10:30' in slots(vcfg, day(D)))
# one is free again: cancel the booking of the first operator, the slot is back and goes to him
sql("UPDATE joom_webgbooking_bookings SET status='cancelled' WHERE operator_id=%d" % DEF)
check('T4 one operator free again: the slot is offered', '10:00' in slots(vcfg, day(D)))
r = book(None, day(D), '10:00', email='d@example.invalid', phone='0612345678', cfg=vcfg)
check('T4b and it is booked with him, not with the one who is busy', r.get('ok') is True and sql("SELECT operator_id FROM joom_webgbooking_bookings WHERE customer_email='d@example.invalid'") == str(DEF), r)

# any_mode least: the operator with fewer bookings that day comes first
sql("UPDATE %s SET any_mode='least' WHERE id=%d" % (TBL, svc))
sql("DELETE FROM joom_webgbooking_bookings")
for t in ('09:00', '09:30'):
    sql("INSERT INTO joom_webgbooking_bookings (created,booking_date,booking_time,customer_name,customer_email,status,duration_min,operator_id,start_utc,end_utc) VALUES (UTC_TIMESTAMP(),'%s','%s','X','x@example.invalid','confirmed',30,%d,'%s','%s')" % ((day(D), t, DEF) + tuple(utc_of(day(D), t, 30))))
r = book(None, day(D), '14:00', email='e@example.invalid', phone='0612345678', cfg=vcfg)
check('T5 any_mode "least": the one with fewer bookings that day (the second operator) takes it', r.get('ok') is True and sql("SELECT operator_id FROM joom_webgbooking_bookings WHERE customer_email='e@example.invalid'") == str(op2), r)
sql("UPDATE %s SET any_mode=NULL WHERE id=%d" % (TBL, svc))

# ============================================================ 3. each operator reads his own calendars
print('--- 3. calendars per operator')
sql("DELETE FROM joom_webgbooking_bookings")
sql("UPDATE joom_webgbooking_operators SET google_read_calendars=%s WHERE id=%d" % (q(json.dumps(['cal-uno'])), DEF))
sql("UPDATE joom_webgbooking_operators SET google_read_calendars=%s WHERE id=%d" % (q(json.dumps(['cal-due'])), op2))
sql("DELETE FROM joom_webgbooking_kv WHERE k LIKE 'fb:%'")
jx('rm -f /tmp/gmock/log.jsonl')
busy_set({'cal-uno': [[iso_utc(day(D), '11:00'), iso_utc(day(D), '11:00', 30)]], 'cal-due': [[iso_utc(day(D), '11:30'), iso_utc(day(D), '11:30', 30)]]})
sl = slots(vcfg, day(D))
check('C1 a slot busy for ONE operator is still offered (the other is free), one busy for both is not', '11:00' in sl and '11:30' in sl, sl[:8])
busy_set({'cal-uno': [[iso_utc(day(D), '12:00'), iso_utc(day(D), '12:00', 30)]], 'cal-due': [[iso_utc(day(D), '12:00'), iso_utc(day(D), '12:00', 30)]]})
sql("DELETE FROM joom_webgbooking_kv WHERE k LIKE 'fb:%'")
check('C1b busy on both calendars: not offered', '12:00' not in slots(vcfg, day(D)))
busy_set({'cal-uno': [[iso_utc(day(D), '11:00'), iso_utc(day(D), '11:00', 30)]], 'cal-due': []})
sql("DELETE FROM joom_webgbooking_kv WHERE k LIKE 'fb:%'")
r = book(None, day(D), '11:00', email='f@example.invalid', phone='0612345678', cfg=vcfg)
check('C2 the booking goes to the operator whose calendar is free at that time', r.get('ok') is True and sql("SELECT operator_id FROM joom_webgbooking_bookings WHERE customer_email='f@example.invalid'") == str(op2), r)
reqs = [l for l in gm_log() if l['host'] == 'www.googleapis.com' and l['path'] == '/calendar/v3/freeBusy']
asked = sorted({it['id'] for l in reqs for it in (l['body'] or {}).get('items', [])}) if reqs else []
check('C3 Google is asked for the calendars of each operator', 'cal-uno' in asked and 'cal-due' in asked, asked)

# a calendar that cannot be read: nobody is offered, nothing booked (fail closed)
jx('echo freebusy > /tmp/gmock/google_fail')
sql("DELETE FROM joom_webgbooking_kv WHERE k LIKE 'fb:%'")
r = book(None, day(D), '16:00', email='g@example.invalid', phone='0612345678', cfg=vcfg)
check('C4 Google down: the booking is refused, nothing stored', r.get('ok') is False and sql("SELECT COUNT(*) FROM joom_webgbooking_bookings WHERE customer_email='g@example.invalid'") == '0', r)
jx('rm -f /tmp/gmock/google_fail')
busy_clear()
sql("UPDATE joom_webgbooking_operators SET google_read_calendars=NULL")
sql("DELETE FROM joom_webgbooking_kv WHERE k LIKE 'fb:%'")

# ============================================================ 4. reschedule stays with the operator
print('--- 4. reschedule')
sql("DELETE FROM joom_webgbooking_bookings")
r = book(None, day(D), '10:00', email='r1@example.invalid', phone='0612345678', cfg=vcfg)      # operator 1
r = book(None, day(D), '10:00', email='r2@example.invalid', phone='0612345678', cfg=vcfg)      # operator 2
r = book(None, day(D), '12:00', email='r3@example.invalid', phone='0612345678', cfg=vcfg)      # operator 1 at 12:00
r2 = int(sql("SELECT id FROM joom_webgbooking_bookings WHERE customer_email='r2@example.invalid'"))
tok = sql('SELECT manage_token FROM joom_webgbooking_bookings WHERE id=%d' % r2)
sql("UPDATE joom_webgbooking_bookings SET updated=DATE_SUB(UTC_TIMESTAMP(), INTERVAL 5 MINUTE)")
out = Sess().post(AJAX + '&action=reschedule', {'token': tok, 'date': day(D), 'time': '12:00', 'tz': '', 'ts': '0'})
rw = rowd(r2)
# 12:00 is taken by operator 1, but r2 belongs to operator 2, who is free at 12:00: the move works and he stays with operator 2
check('R1 the move is checked against HIS operator (free at 12:00 although the other one is busy then): done, same operator', rw['booking_time'] == '12:00' and rw['operator_id'] == str(op2), (out[:140], rw))
sql("UPDATE joom_webgbooking_bookings SET updated=DATE_SUB(UTC_TIMESTAMP(), INTERVAL 5 MINUTE)")
out = Sess().post(AJAX + '&action=reschedule', {'token': tok, 'date': day(D), 'time': '10:00', 'tz': '', 'ts': '0'})
rw = rowd(r2)
check('R2 back to 10:00, where the other operator is busy but HIS is not (he moved away): allowed', rw['booking_time'] == '10:00' and rw['operator_id'] == str(op2), (out[:140], rw))
r4 = book(None, day(D), '13:00', email='r4@example.invalid', phone='0612345678', cfg=vcfg)
r5 = book(None, day(D), '13:00', email='r5@example.invalid', phone='0612345678', cfg=vcfg)
b5 = int(sql("SELECT id FROM joom_webgbooking_bookings WHERE customer_email='r5@example.invalid'"))
tok5 = sql('SELECT manage_token FROM joom_webgbooking_bookings WHERE id=%d' % b5)
sql("UPDATE joom_webgbooking_bookings SET updated=DATE_SUB(UTC_TIMESTAMP(), INTERVAL 5 MINUTE)")

rw5 = rowd(b5)
sql("INSERT INTO joom_webgbooking_bookings (created,booking_date,booking_time,customer_name,customer_email,status,duration_min,operator_id,start_utc,end_utc) VALUES (UTC_TIMESTAMP(),'%s','15:00','Z','z@example.invalid','confirmed',30,%s,'%s','%s')" % ((day(D), rw5['operator_id']) + tuple(utc_of(day(D), '15:00', 30))))
sql("UPDATE joom_webgbooking_bookings SET updated=DATE_SUB(UTC_TIMESTAMP(), INTERVAL 5 MINUTE)")
out = Sess().post(AJAX + '&action=reschedule', {'token': tok5, 'date': day(D), 'time': '15:00', 'tz': '', 'ts': '0'})
check('R3b onto a time taken by his own operator: refused, nothing moved', rowd(b5)['booking_time'] == '13:00' and rowd(b5)['start_utc'] == rw5['start_utc'], (out[:140], rowd(b5)))

# ============================================================ 5. payment that arrives late
print('--- 5. payment')
sql("DELETE FROM joom_webgbooking_bookings")
t_pay_lib.fresh()
sql("UPDATE %s SET price_amount='29', price_currency='EUR' WHERE id=%d" % (TBL, svc))
pcfg = direct_cfg('visita')
r = book(None, day(D), '10:00', email='p1@example.invalid', phone='0612345678', cfg=pcfg)
bp = last_id()
rw = rowd(bp)
check('Y1 a paid booking is held with its operator, location and absolute time (nobody else gets the slot of that operator)', r.get('ok') is True and rw['status'] == 'awaiting_payment' and rw['operator_id'] == str(DEF) and rw['start_utc'] != 'NULL', (r, rw))
r = book(None, day(D), '10:00', email='p2@example.invalid', phone='0612345678', cfg=pcfg)
check('Y2 the second visitor at the same time gets the other operator (the hold blocks only its own)', r.get('ok') is True and sql("SELECT operator_id FROM joom_webgbooking_bookings WHERE customer_email='p2@example.invalid'") == str(op2), r)
sid = dbrow(bp)['stripe_session_id']
sql("UPDATE joom_webgbooking_bookings SET hold_until=DATE_SUB(UTC_TIMESTAMP(), INTERVAL 5 MINUTE), status='expired', payment_status='expired', start_utc=NULL, end_utc=NULL WHERE id=%d" % bp)
pay_in_mock(sid)
st, out = webhook(event('checkout.session.completed', sid))
rw = rowd(bp)
check('Y3 late payment, the slot of his operator still free (the other booking is the other operator\'s): confirmed, operator kept, start_utc written back', out.get('result') == 'confirmed' and rw['status'] == 'confirmed' and rw['operator_id'] == str(DEF) and rw['start_utc'] != 'NULL', (out, rw))
r = book(None, day(D), '11:00', email='p3@example.invalid', phone='0612345678', cfg=pcfg)
b3 = last_id()
sid3 = dbrow(b3)['stripe_session_id']
op3 = sql('SELECT operator_id FROM joom_webgbooking_bookings WHERE id=%d' % b3)
sql("UPDATE joom_webgbooking_bookings SET hold_until=DATE_SUB(UTC_TIMESTAMP(), INTERVAL 5 MINUTE), status='expired', payment_status='expired' WHERE id=%d" % b3)
sql("INSERT INTO joom_webgbooking_bookings (created,booking_date,booking_time,customer_name,customer_email,status,duration_min,operator_id,start_utc,end_utc) VALUES (UTC_TIMESTAMP(),'%s','11:00','Prende','prende@example.invalid','confirmed',30,%s,'%s','%s')" % ((day(D), op3) + tuple(utc_of(day(D), '11:00', 30))))
pay_in_mock(sid3)
st, out = webhook(event('checkout.session.completed', sid3))
check('Y4 late payment, the slot of HIS operator taken meanwhile: needs_review, paid (nobody is double booked)', out.get('result') == 'review' and rowd(b3)['status'] == 'needs_review', (out, rowd(b3)))
t_pay_lib.init()
# leave the container as found: the other suites count operators and event types
sql('DELETE FROM joom_webgbooking_service_operator')
sql('DELETE FROM joom_webgbooking_operators WHERE is_default=0')
sql('DELETE FROM %s' % TBL)
busy_clear()

print('RESULT pass=%d fail=%d' % (RES['pass'], RES['fail']))
