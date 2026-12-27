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


def add_operator(slug, title, cal=None, site_hours=1):
    sql('INSERT INTO joom_webgbooking_operators (title,slug,google_read_calendars,use_site_hours,state,ordering,is_default) VALUES (%s,%s,%s,%d,1,5,0)'
        % (q(title), q(slug), q(json.dumps(cal)) if cal else 'NULL', site_hours))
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

# a package (BeforeBook) gives the booking another operator: allowed only towards a candidate of the service who is free at that time
import io, zipfile
def _probe_zip():
    buf = io.BytesIO()
    base = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'mock', 'probe')
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
        for root, _, files in os.walk(base):
            for f in files:
                p = os.path.join(root, f)
                z.write(p, os.path.relpath(p, base).replace(os.sep, '/'))
    return buf.getvalue()
def _probe_cfg(d):
    sh(['docker', 'exec', '-i', J, 'sh', '-c', 'cat > /tmp/wgb_probe.cfg; chmod 644 /tmp/wgb_probe.cfg'], inp=json.dumps(d).encode())
sh(['docker', 'exec', '-i', J, 'sh', '-c', 'cat > /tmp/probe.zip'], inp=_probe_zip())
jx('cd /var/www/html && php cli/joomla.php extension:install --path=/tmp/probe.zip 2>&1 | tail -1')
jx('touch /tmp/wgb_probe.log; chmod 666 /tmp/wgb_probe.log')
sql("UPDATE joom_extensions SET enabled=1 WHERE element='probe' AND folder='webgbooking'")
# a plugin installed from the CLI may not be seen at once by the web server (opcache, autoload map): wait until the probe answers
_probe_cfg({'refuse': 'probe-ready'})
for _i in range(15):
    if book(None, day(D), '12:30', email='ready@example.invalid', phone='0612345678', cfg=vcfg).get('message') == 'probe-ready':
        break
    sql("DELETE FROM joom_webgbooking_bookings WHERE customer_email='ready@example.invalid'")
    time.sleep(2)
sql("DELETE FROM joom_webgbooking_bookings WHERE customer_email='ready@example.invalid'")
# 10:00: DEF has d@, op2 has b@ -> both busy. 11:00: both free.
_probe_cfg({'set_operator': op2})
r = book(None, day(D), '11:00', email='f@example.invalid', phone='0612345678', cfg=vcfg)
check('T6 a package moves the booking to an operator of the service who is free: stored with him', r.get('ok') is True and sql("SELECT operator_id FROM joom_webgbooking_bookings WHERE customer_email='f@example.invalid'") == str(op2), (r, sql("SELECT operator_id FROM joom_webgbooking_bookings WHERE customer_email='f@example.invalid'"), op2, DEF, jx('tail -c 600 /tmp/wgb_probe.log')))
_probe_cfg({'set_operator': DEF})
sql("UPDATE joom_webgbooking_bookings SET status='cancelled' WHERE customer_email='b@example.invalid'")
r = book(None, day(D), '10:00', email='g@example.invalid', phone='0612345678', cfg=vcfg)
check('T6b the core picks the free operator but the package moves it to one who is busy at that time: refused as taken, nothing stored', r.get('ok') is False and sql("SELECT COUNT(*) FROM joom_webgbooking_bookings WHERE customer_email='g@example.invalid'") == '0', r)
_probe_cfg({'set_operator': 987654})
r = book(None, day(D), '12:00', email='h@example.invalid', phone='0612345678', cfg=vcfg)
check('T6c a package gives an operator that does not serve the service (or does not exist): refused, nothing stored', r.get('ok') is False and sql("SELECT COUNT(*) FROM joom_webgbooking_bookings WHERE customer_email='h@example.invalid'") == '0', r)
_probe_cfg({'set_resource': 987654})
r = book(None, day(D), '12:00', email='i@example.invalid', phone='0612345678', cfg=vcfg)
check('T6d a package gives a resource that is not in the plan: refused, nothing stored', r.get('ok') is False and sql("SELECT COUNT(*) FROM joom_webgbooking_bookings WHERE customer_email='i@example.invalid'") == '0', r)
_probe_cfg({})
r = book(None, day(D), '12:00', email='j@example.invalid', phone='0612345678', cfg=vcfg)
check('T6e with the package neutral the same slot books fine', r.get('ok') is True, r)
sql("UPDATE joom_extensions SET enabled=0 WHERE element='probe' AND folder='webgbooking'")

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

def weekday_offset(wd, start=20):
    """The first offset >= start whose date falls on weekday wd (0 = Sunday ... 6 = Saturday)."""
    for o in range(start, start + 8):
        if int(datetime.date.fromisoformat(day(o)).strftime('%w')) == wd:
            return o


def clean_structure():
    for t in ('schedules', 'exceptions', 'service_resource', 'resources', 'service_operator'):
        sql('DELETE FROM joom_webgbooking_' + t)
    sql('DELETE FROM joom_webgbooking_operators WHERE is_default=0; UPDATE joom_webgbooking_operators SET location_id=NULL')
    sql('DELETE FROM joom_webgbooking_bookings')
    sql('DELETE FROM joom_webgbooking_kv')


# ============================================================ 6. hours and exceptions per operator
print('--- 6. hours and exceptions')
t_pay_lib.init()
opt_set('work_days', '1,2,3,4,5')   # the site works Monday to Friday (the test default is every day)
clean_structure()
sql('DELETE FROM %s' % TBL)
svc = add_service('orari', 'Orari')
opA = DEF
opB = add_operator('sabato', 'Sabato', site_hours=0)
enable(svc, opA, 0)
enable(svc, opB, 1)
ocfg = direct_cfg('orari')
SAT, SUN, MON = day(weekday_offset(6)), day(weekday_offset(0)), day(weekday_offset(1))
sql("INSERT INTO joom_webgbooking_schedules (operator_id,weekday,start_min,end_min) VALUES (%d,6,600,720),(%d,6,840,1020)" % (opB, opB))
sl = slots(ocfg, SAT)
check('H1 an operator with his own hours works on a day the site is closed: his two shifts (10-12, 14-17), nothing between', sl and sl[0] == '10:00' and '11:30' in sl and '12:00' not in sl and '13:30' not in sl and '14:00' in sl and '16:30' in sl and '17:00' not in sl, sl)
check('H1b the default operator is still closed on Saturday (the hours of the event), and open on Monday', slots(ocfg, MON)[:1] == ['09:00'])
r1 = book(None, SAT, '10:00', email='h1@example.invalid', phone='0612345678', cfg=ocfg)
check('H2 a Saturday booking goes to the operator who works Saturday', r1.get('ok') is True and sql("SELECT operator_id FROM joom_webgbooking_bookings WHERE customer_email='h1@example.invalid'") == str(opB), r1)
r2 = book(None, SAT, '13:00', email='h2@example.invalid', phone='0612345678', cfg=ocfg)
check('H2b a time in his pause is refused', r2.get('ok') is False, r2)
sql("INSERT INTO joom_webgbooking_exceptions (scope,scope_id,date_from,date_to,start_min,end_min,kind) VALUES ('operator',%d,'%s','%s',NULL,NULL,'closed')" % (opB, SAT, SAT))
check('H3 an exception "closed" of the operator for the whole day: nothing that Saturday', slots(ocfg, SAT) == [])
sql('DELETE FROM joom_webgbooking_exceptions')
sql("INSERT INTO joom_webgbooking_exceptions (scope,scope_id,date_from,date_to,start_min,end_min,kind) VALUES ('operator',%d,'%s','%s',840,900,'closed')" % (opB, SAT, SAT))
sl = slots(ocfg, SAT)
check('H3b closed for 14-15 only: the rest of the shift stays', '14:00' not in sl and '14:30' not in sl and '15:00' in sl and '10:30' in sl, sl)
sql('DELETE FROM joom_webgbooking_exceptions')
sql("INSERT INTO joom_webgbooking_exceptions (scope,scope_id,date_from,date_to,start_min,end_min,kind) VALUES ('site',NULL,'%s','%s',NULL,NULL,'closed')" % (MON, MON))
check('H4 the site closed for a day (holiday): nobody, default operator included', slots(ocfg, MON) == [])
sql('DELETE FROM joom_webgbooking_exceptions')
sql("INSERT INTO joom_webgbooking_exceptions (scope,scope_id,date_from,date_to,start_min,end_min,kind) VALUES ('operator',%d,'%s','%s',480,600,'open')" % (opA, SUN, SUN))
sl = slots(ocfg, SUN)
check('H5 an extra shift ("open") on a Sunday for the default operator: 8:00-10:00', sl[:1] == ['08:00'] and '09:30' in sl and '10:00' not in sl, sl)
sql('DELETE FROM joom_webgbooking_exceptions')
sql("DELETE FROM joom_webgbooking_schedules WHERE 1")
sql("INSERT INTO joom_webgbooking_schedules (operator_id,weekday,start_min,end_min,valid_from,valid_to) VALUES (%d,6,600,720,'%s','%s')" % (opB, day(weekday_offset(6, 8)), day(weekday_offset(6, 8))))
check('H6 a row valid only on one date does not open the other Saturdays', slots(ocfg, SAT) == [] and slots(ocfg, day(weekday_offset(6, 8))) != [])
check('H7 with no schedule and no exception the default operator has the hours of the event, as in 0.36.4 (09:00 first, last 17:30)', slots(ocfg, MON)[:1] == ['09:00'] and slots(ocfg, MON)[-1:] == ['17:30'], slots(ocfg, MON)[-2:])

t_pay_lib.init()   # work_days back to the test default
# ============================================================ 7. resources
print('--- 7. resources')
clean_structure()
sql('DELETE FROM %s' % TBL)
svc = add_service('sala', 'Visita in sala')
opB = add_operator('secondo2', 'Secondo')
enable(svc, DEF, 0)
enable(svc, opB, 1)
sql("INSERT INTO joom_webgbooking_locations (title,slug,state,ordering,is_default) VALUES ('Sede B','sede-b',1,1,0)")
LOCB = int(sql("SELECT id FROM joom_webgbooking_locations WHERE slug='sede-b'"))
# 0.41.0: with several places a room is only for who works where the room is
sql("UPDATE joom_webgbooking_operators SET location_id=%d" % LOCB)
sql("INSERT INTO joom_webgbooking_resources (location_id,title,slug,type,capacity,state,ordering) VALUES (%d,'Stanza 1','stanza-1','room',1,1,0)" % LOCB)
RES1 = int(sql("SELECT id FROM joom_webgbooking_resources WHERE slug='stanza-1'"))
sql("INSERT INTO joom_webgbooking_service_resource (service_id,resource_type,qty) VALUES (%d,'room',1)" % svc)
rcfg = direct_cfg('sala')
D7 = day(weekday_offset(2, 14))
r1 = book(None, D7, '10:00', email='s1@example.invalid', phone='0612345678', cfg=rcfg)
rw1 = rowd(last_id(), 'operator_id,resource_id,location_id,status')
check('S1 a service that asks for a room: the booking carries the room and the place of the room', r1.get('ok') is True and rw1['resource_id'] == str(RES1) and rw1['location_id'] == str(LOCB) and rw1['operator_id'] == str(DEF), (r1, rw1))
check('S2 one room, two operators: at the same time the room is taken, the second operator is free but the time is not offered', '10:00' not in slots(rcfg, D7) and '10:30' in slots(rcfg, D7), slots(rcfg, D7)[:4])
r2 = book(None, D7, '10:00', email='s2@example.invalid', phone='0612345678', cfg=rcfg)
check('S2b a second booking at that time is refused (no room), nothing stored', r2.get('ok') is False and sql("SELECT COUNT(*) FROM joom_webgbooking_bookings WHERE customer_email='s2@example.invalid'") == '0', r2)
sql("UPDATE joom_webgbooking_resources SET capacity=2 WHERE id=%d" % RES1)
check('S3 capacity 2: the same time is offered again', '10:00' in slots(rcfg, D7))
r3 = book(None, D7, '10:00', email='s3@example.invalid', phone='0612345678', cfg=rcfg)
check('S3b two people in the room with two operators: both book, then a third is refused', r3.get('ok') is True and book(None, D7, '10:00', email='s4@example.invalid', phone='0612345678', cfg=rcfg).get('ok') is False)
sql("UPDATE joom_webgbooking_resources SET capacity=1 WHERE id=%d" % RES1)
sql("INSERT INTO joom_webgbooking_resources (location_id,title,slug,type,capacity,state,ordering) VALUES (%d,'Stanza 2','stanza-2','room',1,1,1)" % LOCB)
RES2 = int(sql("SELECT id FROM joom_webgbooking_resources WHERE slug='stanza-2'"))
sql('DELETE FROM joom_webgbooking_bookings')
book(None, D7, '11:00', email='t1@example.invalid', phone='0612345678', cfg=rcfg)
book(None, D7, '11:00', email='t2@example.invalid', phone='0612345678', cfg=rcfg)
rr = sql("SELECT GROUP_CONCAT(resource_id ORDER BY id) FROM joom_webgbooking_bookings WHERE booking_time='11:00' AND booking_date='%s'" % D7)
check('S4 two rooms of the same type: the second booking takes the other room', rr == '%d,%d' % (RES1, RES2), rr)
sql("UPDATE joom_webgbooking_resources SET google_calendar_id='cal-stanza' WHERE id=%d" % RES2)
sql("DELETE FROM joom_webgbooking_bookings")
sql("DELETE FROM joom_webgbooking_kv")
busy_set({'cal-stanza': [[iso_utc(D7, '15:00'), iso_utc(D7, '15:00', 30)]]})
r = book(None, D7, '15:00', email='u1@example.invalid', phone='0612345678', cfg=rcfg)
check('S5 the calendar of a room is busy: the booking takes the other room', r.get('ok') is True and sql("SELECT resource_id FROM joom_webgbooking_bookings WHERE customer_email='u1@example.invalid'") == str(RES1), r)
r = book(None, D7, '15:00', email='u2@example.invalid', phone='0612345678', cfg=rcfg)
check('S5b both rooms taken (one booked, one busy in Google): refused', r.get('ok') is False, r)
busy_clear()
# reschedule keeps the room and checks it
bid = int(sql("SELECT id FROM joom_webgbooking_bookings WHERE customer_email='u1@example.invalid'"))
tok = sql('SELECT manage_token FROM joom_webgbooking_bookings WHERE id=%d' % bid)
book(None, D7, '16:00', email='u3@example.invalid', phone='0612345678', cfg=rcfg)    # room 1 taken at 16:00 by u3's operator
book(None, D7, '16:00', email='u4@example.invalid', phone='0612345678', cfg=rcfg)    # room 2 taken at 16:00
sql("UPDATE joom_webgbooking_bookings SET updated=DATE_SUB(UTC_TIMESTAMP(), INTERVAL 5 MINUTE)")
out = Sess().post(AJAX + '&action=reschedule', {'token': tok, 'date': D7, 'time': '16:00', 'tz': '', 'ts': '0'})
check('S6 reschedule onto a time when no room is left: refused, nothing moved', rowd(bid, 'booking_time,resource_id')['booking_time'] == '15:00', (out[:120], rowd(bid, 'booking_time,resource_id')))
sql("UPDATE joom_webgbooking_bookings SET updated=DATE_SUB(UTC_TIMESTAMP(), INTERVAL 5 MINUTE)")
out = Sess().post(AJAX + '&action=reschedule', {'token': tok, 'date': D7, 'time': '17:00', 'tz': '', 'ts': '0'})
check('S6b onto a free time: moved, same room', rowd(bid, 'booking_time,resource_id')['booking_time'] == '17:00' and rowd(bid, 'booking_time,resource_id')['resource_id'] == str(RES1), (out[:120], rowd(bid, 'booking_time,resource_id')))

# ============================================================ 8. one freeBusy for everybody
print('--- 8. a single freeBusy')
clean_structure()
sql('DELETE FROM %s' % TBL)
svc = add_service('uno-solo', 'Uno solo')
opB = add_operator('terzo', 'Terzo', cal=['cal-b'])
sql("UPDATE joom_webgbooking_operators SET google_read_calendars=%s WHERE id=%d" % (q(json.dumps(['cal-a'])), DEF))
enable(svc, DEF, 0)
enable(svc, opB, 1)
sql("INSERT INTO joom_webgbooking_resources (title,slug,type,capacity,google_calendar_id,state,ordering) VALUES ('Sala','sala-g','room',1,'cal-sala',1,0)")
sql("INSERT INTO joom_webgbooking_service_resource (service_id,resource_type,qty) VALUES (%d,'room',1)" % svc)
gcfg = direct_cfg('uno-solo')
jx('rm -f /tmp/gmock/log.jsonl')
sql('DELETE FROM joom_webgbooking_kv')
slots(gcfg, day(weekday_offset(3, 14)))
reqs = [l for l in gm_log() if l['host'] == 'www.googleapis.com' and l['path'] == '/calendar/v3/freeBusy']
ids = sorted({it['id'] for l in reqs for it in (l['body'] or {}).get('items', [])})
check('G1 two operators and a room, three calendars: ONE freeBusy call with all of them', len(reqs) == 1 and ids == ['cal-a', 'cal-b', 'cal-sala'], (len(reqs), ids))
jx('rm -f /tmp/gmock/log.jsonl')
sql('DELETE FROM joom_webgbooking_kv')
book(None, day(weekday_offset(3, 14)), '10:00', email='g1@example.invalid', phone='0612345678', cfg=gcfg)
reqs = [l for l in gm_log() if l['host'] == 'www.googleapis.com' and l['path'] == '/calendar/v3/freeBusy']
check('G2 a booking reads Google once, before taking the lock', len(reqs) == 1, len(reqs))
SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'src')
users = set()
for dp, dn, fn in os.walk(SRC):
    for f in fn:
        if f.endswith('.php'):
            for l in open(os.path.join(dp, f), encoding='utf-8', errors='replace'):
                if 'publicBookingWhenOff' in l and not l.strip().startswith(('*', '//', '/*')):
                    users.add(f)
check('L1 Licence::publicBookingWhenOff() is defined in Licence and read by the Planner and by nothing else', users == {'Licence.php', 'Planner.php'}, users)

clean_structure()
sql('DELETE FROM %s' % TBL)
# leave the container as found: the other suites count operators and event types
sql('DELETE FROM joom_webgbooking_service_operator')
sql('DELETE FROM joom_webgbooking_operators WHERE is_default=0')
sql('DELETE FROM %s' % TBL)
busy_clear()

print('RESULT pass=%d fail=%d' % (RES['pass'], RES['fail']))
