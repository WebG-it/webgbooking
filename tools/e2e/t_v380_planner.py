"""0.38.0 S1-0, the limits of the planner closed: ALL the resources of a booking are written, locked, checked and counted (not only the first),
and the opening hours of a place limit the shifts of the operators who have their own hours.
  A  two resources of two requirements written on the booking (bookings.resource_id = the first, the link table has both), a quantity of 2
  B  the SECOND resource occupied blocks the slot, a booking of the old kind (resource_id only) still counts, a cancelled one does not
  C  race on a shared second resource: only one of four wins, no deadlock
  D  hostile input: ids the visitor sends are ignored; a package that names a resource that does not exist, or one outside the plan, is refused
  E  reschedule checks every resource of the booking
  F  a payment that arrives late checks every resource (the second one taken meanwhile = needs_review)
  G  the lock of the second resource is taken (held elsewhere = refused)
  H  the opening hours of a place cut the shifts of an operator with his own hours (NULL, malformed, missing day, several places, exceptions)
  I  one operator: the slots are those of 0.37.0
  K  the link table is missing (failed migration): the old behaviour, no error; and it is created by the install
Needs WGB_E2E_ADMIN_PASS only through the common helpers.   python t_v380_planner.py <port> <prefix>"""
import sys, os, re, json, html, time, threading, subprocess, hashlib, datetime, io, zipfile
from wgbtest import *
from t_pay_lib import *
import t_pay_lib

TBL = 'joom_webgbooking_eventtypes'
BR = 'joom_webgbooking_booking_resource'
HERE = os.path.dirname(os.path.abspath(__file__))


def q(v):
    return "'" + str(v).replace('\\', '\\\\').replace("'", "''") + "'"


def add_service(slug, title, **kw):
    f = dict(slug=slug, title=title, description='', state=1, listed=1, duration='30', buffer_before='', buffer_after='', location='phone',
             avail_start='', avail_end='', avail_days='', avail_notice='', avail_window='', price_amount='', price_currency='', price_label='',
             custom_fields='', staff_to='', redirect_url='', confirm_manual=0, allow_guest=1, show_newsletter=0, ordering=0)
    f.update(kw)
    sql('INSERT INTO %s (%s,created,modified) VALUES (%s,NOW(),NOW())' % (TBL, ','.join(f), ','.join(q(v) for v in f.values())))
    return int(sql('SELECT id FROM %s WHERE slug=%s' % (TBL, q(slug))))


def add_operator(slug, title, site_hours=1):
    sql('INSERT INTO joom_webgbooking_operators (title,slug,use_site_hours,state,ordering,is_default) VALUES (%s,%s,%d,1,5,0)' % (q(title), q(slug), site_hours))
    return int(sql('SELECT id FROM joom_webgbooking_operators WHERE slug=%s' % q(slug)))


def add_res(slug, rtype, cap=1):
    sql("INSERT INTO joom_webgbooking_resources (title,slug,type,capacity,state,ordering) VALUES (%s,%s,%s,%d,1,0)" % (q(slug), q(slug), q(rtype), cap))
    return int(sql('SELECT id FROM joom_webgbooking_resources WHERE slug=%s' % q(slug)))


def need(svc, rtype=None, rid=None, qty=1):
    sql('INSERT INTO joom_webgbooking_service_resource (service_id,resource_type,resource_id,qty) VALUES (%d,%s,%s,%d)' % (svc, q(rtype) if rtype else 'NULL', rid if rid else 'NULL', qty))


def enable(service_id, operator_id, order=0):
    sql('REPLACE INTO joom_webgbooking_service_operator (service_id,operator_id,visible,ordering) VALUES (%d,%d,1,%d)' % (service_id, operator_id, order))


def direct_cfg(slug):
    st, h, b = http_get('/prenota/' + slug)
    m = re.search(r'data-wgb="([^"]+)"', b)
    return json.loads(html.unescape(m.group(1)))


def rowd(i, cols='status,operator_id,resource_id,booking_date,booking_time'):
    return dict(zip(cols.split(','), sql('SELECT %s FROM joom_webgbooking_bookings WHERE id=%d' % (cols, i)).split('\t')))


def links(i):
    return sorted(int(x) for x in sql('SELECT resource_id FROM %s WHERE booking_id=%d' % (BR, i)).split() if x)


def utc_of(d, t, minutes):
    code = ('$z=new DateTimeZone("Europe/Rome");$s=new DateTime("%s %s:00",$z);$e=(clone $s)->modify("+%d minutes");$u=new DateTimeZone("UTC");'
            'echo $s->setTimezone($u)->format("Y-m-d H:i:s")."|".$e->setTimezone($u)->format("Y-m-d H:i:s");') % (d, t, minutes)
    return jx("php -r '%s'" % code).strip().split('|')


def raw_booking(d, t, email, op, res=None, status='confirmed'):
    """A booking written straight in the table, as an older release did: resource_id only, no row in the link table."""
    sql("INSERT INTO joom_webgbooking_bookings (created,booking_date,booking_time,customer_name,customer_email,status,duration_min,operator_id,resource_id,start_utc,end_utc) "
        "VALUES (UTC_TIMESTAMP(),'%s','%s','Raw','%s','%s',30,%d,%s,'%s','%s')" % ((d, t, email, status, op, res if res else 'NULL') + tuple(utc_of(d, t, 30))))
    return last_id()


def slots(cfg, d):
    return month(cfg['ev'], d, d).get(d, [])


def weekday_offset(wd, start=20):
    for o in range(start, start + 8):
        if int(datetime.date.fromisoformat(day(o)).strftime('%w')) == wd:
            return o


def reset_struct():
    for t in ('schedules', 'exceptions', 'service_resource', 'resources', 'service_operator', 'booking_resource', 'bookings', 'kv', 'eventtypes'):
        sql('DELETE FROM joom_webgbooking_' + t)
    sql('DELETE FROM joom_webgbooking_operators WHERE is_default=0')
    sql('DELETE FROM joom_webgbooking_locations WHERE is_default=0')
    sql('UPDATE joom_webgbooking_locations SET hours=NULL')
    sql('DELETE FROM joom_webgbooking_kv')


def lock_name(key):
    return 'wgb:' + hashlib.md5(('joomla|joom_|' + key).encode()).hexdigest()[:24]


def hold(name, secs=14):
    p = subprocess.Popen(['docker', 'exec', DB, 'mariadb', '-ujoomla', '-pjoomlapw', 'joomla', '-e', "SELECT GET_LOCK('%s',60); SELECT SLEEP(%d);" % (name, secs)], env=ENV, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    time.sleep(2)
    return p


def reschedule(bid, d, t):
    tok = sql('SELECT manage_token FROM joom_webgbooking_bookings WHERE id=%d' % bid)
    sql("UPDATE joom_webgbooking_bookings SET updated=DATE_SUB(UTC_TIMESTAMP(), INTERVAL 5 MINUTE) WHERE id=%d" % bid)
    return Sess().post(AJAX + '&action=reschedule', {'token': tok, 'date': d, 'time': t, 'tz': '', 'ts': '0'})


def probe_zip():
    buf = io.BytesIO()
    base = os.path.join(HERE, 'mock', 'probe')
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
        for root, _, files in os.walk(base):
            for f in files:
                p = os.path.join(root, f)
                z.write(p, os.path.relpath(p, base).replace(os.sep, '/'))
    return buf.getvalue()


def probe_cfg(d):
    sh(['docker', 'exec', '-i', J, 'sh', '-c', 'cat > /tmp/wgb_probe.cfg; chmod 644 /tmp/wgb_probe.cfg'], inp=json.dumps(d).encode())


reset_env()
jx('php /tmp/mock/init.php >/dev/null')
reset_struct()
DEF = int(sql('SELECT id FROM joom_webgbooking_operators WHERE is_default=1'))
LOC = int(sql('SELECT id FROM joom_webgbooking_locations WHERE is_default=1'))
D7 = day(weekday_offset(2, 14))

# ============================================================ 0. the schema
print('--- 0. schema')
check('K0 the link table exists with the primary key (booking_id, resource_id) and an index on resource_id',
      sql("SELECT GROUP_CONCAT(COLUMN_NAME ORDER BY SEQ_IN_INDEX) FROM information_schema.STATISTICS WHERE TABLE_SCHEMA='joomla' AND TABLE_NAME='%s' AND INDEX_NAME='PRIMARY'" % BR) == 'booking_id,resource_id'
      and sql("SELECT COUNT(*) FROM information_schema.STATISTICS WHERE TABLE_SCHEMA='joomla' AND TABLE_NAME='%s' AND INDEX_NAME='idx_resource' AND COLUMN_NAME='resource_id'" % BR) == '1', '')

# ============================================================ A. two resources written
print('--- A. two resources written')
op2 = add_operator('secondo', 'Secondo')
lab = add_service('lab', 'Laboratorio')
enable(lab, DEF, 0)
ROOM = add_res('stanza-1', 'room')
EQ = add_res('attrezzo-1', 'equip')
need(lab, 'room')
need(lab, 'equip')
labcfg = direct_cfg('lab')
before = slots(labcfg, D7)
check('A0 a service that asks for a room AND an equipment is offered while both are free', '10:00' in before and '10:30' in before, before[:4])
r = book(None, D7, '10:00', email='a1@example.invalid', phone='0612345678', cfg=labcfg)
b1 = last_id()
check('A1 the booking is stored with the first resource in resource_id and BOTH in the link table', r.get('ok') is True and rowd(b1)['resource_id'] == str(ROOM) and links(b1) == sorted([ROOM, EQ]), (r, rowd(b1), links(b1)))
after = slots(labcfg, D7)
check('A2 10:00 is not offered any more, 10:30 still is', '10:00' not in after and '10:30' in after, after[:4])
check('A3 the same booking twice in the link table is impossible (primary key)', sql("INSERT IGNORE INTO %s (booking_id,resource_id) VALUES (%d,%d); SELECT COUNT(*) FROM %s WHERE booking_id=%d" % (BR, b1, EQ, BR, b1)) in ('2',), '')

# one requirement with a quantity of 2: both rooms are written
reset_struct()
duo = add_service('duo', 'Duo')
enable(duo, DEF, 0)
RA, RB = add_res('sala-a', 'hall'), add_res('sala-b', 'hall')
RC = add_res('sala-c', 'hall')
need(duo, 'hall', qty=2)
duocfg = direct_cfg('duo')
r = book(None, D7, '09:00', email='a2@example.invalid', phone='0612345678', cfg=duocfg)
bq = last_id()
check('A4 a quantity of 2: two halls are written, the first one in resource_id, the third is left free', r.get('ok') is True and links(bq) == sorted([RA, RB]) and rowd(bq)['resource_id'] == str(RA), (r, links(bq), rowd(bq)))
r = book(None, D7, '09:00', email='a3@example.invalid', phone='0612345678', cfg=duocfg)
check('A5 a second booking at the same time needs two halls and only one is free: refused, nothing stored, nothing linked', r.get('ok') is False and sql("SELECT COUNT(*) FROM joom_webgbooking_bookings WHERE customer_email='a3@example.invalid'") == '0' and sql('SELECT COUNT(*) FROM %s' % BR) == '2', (r, sql('SELECT COUNT(*) FROM %s' % BR)))

# ============================================================ B. the second resource blocks
print('--- B. the second resource')
reset_struct()
op2 = add_operator('secondo', 'Secondo')
op3 = add_operator('terzo', 'Terzo')
lab = add_service('lab', 'Laboratorio')
solo_eq = add_service('solo-attrezzo', 'Solo attrezzo')
solo_room = add_service('solo-stanza', 'Solo stanza')
enable(lab, DEF, 0)
enable(solo_eq, op2, 0)
enable(solo_room, op3, 0)
ROOM = add_res('stanza-1', 'room')
EQ = add_res('attrezzo-1', 'equip')
need(lab, 'room')
need(lab, 'equip')
need(solo_eq, 'equip')
need(solo_room, 'room')
labcfg, eqcfg, roomcfg = direct_cfg('lab'), direct_cfg('solo-attrezzo'), direct_cfg('solo-stanza')
r = book(None, D7, '11:00', email='b1@example.invalid', phone='0612345678', cfg=eqcfg)
bq = last_id()
check('B1 a booking of a service that needs only the equipment (another operator) takes the equipment', r.get('ok') is True and links(bq) == [EQ] and rowd(bq)['resource_id'] == str(EQ), (r, links(bq)))
sl = slots(labcfg, D7)
check('B2 the laboratory (operator and room free) is NOT offered at 11:00 because its SECOND resource is taken; 10:30 is', '11:00' not in sl and '10:30' in sl and '11:30' in sl, sl[:6])
r = book(None, D7, '11:00', email='b2@example.invalid', phone='0612345678', cfg=labcfg)
check('B3 a booking forced at 11:00 is refused, nothing stored, nothing linked', r.get('ok') is False and sql("SELECT COUNT(*) FROM joom_webgbooking_bookings WHERE customer_email='b2@example.invalid'") == '0' and sql('SELECT COUNT(*) FROM %s' % BR) == '1', r)
check('B4 the service that needs only the room is still offered at 11:00 (the room is free)', '11:00' in slots(roomcfg, D7))
raw_booking(D7, '12:00', 'old@example.invalid', op2, EQ)
check('B5 a booking of the old kind (resource_id only, no link row) still blocks the resource', '12:00' not in slots(labcfg, D7) and book(None, D7, '12:00', email='b3@example.invalid', phone='0612345678', cfg=labcfg).get('ok') is False, slots(labcfg, D7)[:8])
sql("UPDATE joom_webgbooking_bookings SET status='cancelled' WHERE id=%d" % bq)
sl = slots(labcfg, D7)
check('B6 a cancelled booking frees every resource it had (its link rows may stay)', '11:00' in sl and links(bq) == [EQ], sl[:6])
sql("UPDATE joom_webgbooking_bookings SET status='needs_review' WHERE customer_email='old@example.invalid'")
check('B7 a booking waiting for a review does not block (as before)', '12:00' in slots(labcfg, D7))

# ============================================================ C. race on a shared second resource
print('--- C. race')
reset_struct()
op2 = add_operator('secondo', 'Secondo')
la = add_service('lab-a', 'Lab A')
lb = add_service('lab-b', 'Lab B')
enable(la, DEF, 0)
enable(lb, op2, 0)
R1, R2, EQ = add_res('stanza-1', 'room'), add_res('stanza-2', 'room'), add_res('attrezzo-1', 'equip')
need(la, rid=R1)
need(la, rid=EQ)
need(lb, rid=R2)
need(lb, rid=EQ)
ca, cb = direct_cfg('lab-a'), direct_cfg('lab-b')
res = {}


def go(tag, cfg):
    res[tag] = book(None, D7, '13:00', phone='0612345678', email=tag + '@example.invalid', cfg=cfg)


ts = [threading.Thread(target=go, args=(t, c)) for t, c in (('ra', ca), ('rb', cb), ('rc', ca), ('rd', cb))]
t0 = time.time()
[t.start() for t in ts]
[t.join() for t in ts]
dt = time.time() - t0
wins = [t for t, v in res.items() if v.get('ok')]
check('C1 four visitors at once on two services that share the equipment (different operators, different rooms): exactly one books', len(wins) == 1 and sql("SELECT COUNT(*) FROM joom_webgbooking_bookings WHERE booking_time='13:00'") == '1', (res, wins))
check('C2 the winner has both of its resources linked, and nobody waited for the lock (no ring)', sql('SELECT COUNT(*) FROM %s' % BR) == '2' and dt < 40, (sql('SELECT COUNT(*) FROM %s' % BR), round(dt, 1)))
res = {}
ts = [threading.Thread(target=go, args=(t, ca)) for t in ('sa', 'sb', 'sc')]
sql('DELETE FROM joom_webgbooking_bookings')
sql('DELETE FROM %s' % BR)
[t.start() for t in ts]
[t.join() for t in ts]
check('C3 the same service, three visitors at once: exactly one books and writes its two resources', len([t for t, v in res.items() if v.get('ok')]) == 1 and sql('SELECT COUNT(*) FROM %s' % BR) == '2', res)

# ============================================================ D. hostile input
print('--- D. hostile input')
reset_struct()
lab = add_service('lab', 'Laboratorio')
enable(lab, DEF, 0)
ROOM, EQ = add_res('stanza-1', 'room'), add_res('attrezzo-1', 'equip')
OTHER = add_res('altro-servizio', 'other')
FOREIGN = add_service('altro', 'Altro')
need(FOREIGN, 'other')
need(lab, 'room')
need(lab, 'equip')
labcfg = direct_cfg('lab')
r = book(None, D7, '10:00', email='d1@example.invalid', phone='0612345678', cfg=labcfg,
         extra={'resource_id': str(OTHER), 'resource': '999999', 'resource_ids[]': str(OTHER), 'resources': '1,2,3', 'service_id': str(FOREIGN), 'operator_id': '777', 'booking_id': '1'})
bd = last_id()
check('D1 resource, service and operator ids sent by the visitor are ignored: the booking has the resources of the service', r.get('ok') is True and links(bd) == sorted([ROOM, EQ]) and rowd(bd)['resource_id'] == str(ROOM) and rowd(bd, 'operator_id')['operator_id'] == str(DEF), (r, links(bd), rowd(bd)))
sql('DELETE FROM joom_webgbooking_bookings')
sql('DELETE FROM %s' % BR)
sh(['docker', 'exec', '-i', J, 'sh', '-c', 'cat > /tmp/probe.zip'], inp=probe_zip())
jx('cd /var/www/html && php cli/joomla.php extension:install --path=/tmp/probe.zip 2>&1 | tail -1')
jx('touch /tmp/wgb_probe.log; chmod 666 /tmp/wgb_probe.log')
sql("UPDATE joom_extensions SET enabled=1 WHERE element='probe' AND folder='webgbooking'")
probe_cfg({'refuse': 'probe-ready'})
for _i in range(15):
    if book(None, D7, '16:00', email='ready@example.invalid', phone='0612345678', cfg=labcfg).get('message') == 'probe-ready':
        break
    sql("DELETE FROM joom_webgbooking_bookings WHERE customer_email='ready@example.invalid'")
    sql('DELETE FROM %s' % BR)
    time.sleep(2)
for label, rid in (('a resource that does not exist', 987654), ('a resource of ANOTHER service', OTHER), ('id 0 is no resource', 0)):
    probe_cfg({'set_resource': rid} if rid else {})
    r = book(None, D7, '10:30', email='d2@example.invalid', phone='0612345678', cfg=labcfg)
    n = sql("SELECT COUNT(*) FROM joom_webgbooking_bookings WHERE customer_email='d2@example.invalid'")
    if rid:
        check('D2 a package names %s: refused as taken, nothing stored, nothing linked' % label, r.get('ok') is False and n == '0' and sql('SELECT COUNT(*) FROM %s' % BR) == '0', (r, n))
    else:
        check('D2 with the package neutral the same time books and links both', r.get('ok') is True and len(links(last_id())) == 2, r)
        sql('DELETE FROM joom_webgbooking_bookings')
        sql('DELETE FROM %s' % BR)
probe_cfg({'set_resource': EQ})
r = book(None, D7, '14:00', email='d3@example.invalid', phone='0612345678', cfg=labcfg)
bm = last_id()
check('D3 a package names another resource of the plan (the equipment): it becomes the only resource, free at that time, linked once', r.get('ok') is True and rowd(bm)['resource_id'] == str(EQ) and links(bm) == [EQ], (r, rowd(bm), links(bm)))
ROOM2 = add_res('stanza-2', 'room')
probe_cfg({'set_resource': ROOM})
op2 = add_operator('secondo', 'Secondo')
raw_booking(D7, '14:30', 'busy@example.invalid', op2, ROOM)
r = book(None, D7, '14:30', email='d4@example.invalid', phone='0612345678', cfg=labcfg)
check('D4 a package names a resource of the plan that is BUSY at that time: refused, nothing stored', r.get('ok') is False and sql("SELECT COUNT(*) FROM joom_webgbooking_bookings WHERE customer_email='d4@example.invalid'") == '0', r)
probe_cfg({})
sql("UPDATE joom_extensions SET enabled=0 WHERE element='probe' AND folder='webgbooking'")

# ============================================================ E. reschedule
print('--- E. reschedule')
reset_struct()
op2 = add_operator('secondo', 'Secondo')
lab = add_service('lab', 'Laboratorio')
solo_eq = add_service('solo-attrezzo', 'Solo attrezzo')
enable(lab, DEF, 0)
enable(solo_eq, op2, 0)
ROOM, EQ = add_res('stanza-1', 'room'), add_res('attrezzo-1', 'equip')
need(lab, 'room')
need(lab, 'equip')
need(solo_eq, 'equip')
labcfg, eqcfg = direct_cfg('lab'), direct_cfg('solo-attrezzo')
book(None, D7, '10:00', email='e1@example.invalid', phone='0612345678', cfg=labcfg)
be = last_id()
book(None, D7, '14:00', email='e2@example.invalid', phone='0612345678', cfg=eqcfg)
out = reschedule(be, D7, '14:00')
check('E1 reschedule onto a time when the SECOND resource is taken (operator and room are free): refused, nothing moved', rowd(be)['booking_time'] == '10:00', (out[:140], rowd(be)))
out = reschedule(be, D7, '15:00')
check('E2 onto a free time: moved, and it keeps both resources', rowd(be)['booking_time'] == '15:00' and links(be) == sorted([ROOM, EQ]), (out[:140], rowd(be), links(be)))
holder = hold(lock_name('res:%d:%s' % (EQ, D7)), 14)
t0 = time.time()
out = reschedule(be, D7, '16:00')
check('E3 the lock of the second resource is held elsewhere: the move waits (~8 s) and is refused', rowd(be)['booking_time'] == '15:00' and 6 <= time.time() - t0 <= 14, (out[:140], round(time.time() - t0, 1)))
holder.communicate()
raw_booking(D7, '17:00', 'old2@example.invalid', op2, EQ)
out = reschedule(be, D7, '17:00')
check('E4 the second resource taken by a booking of the old kind: refused too', rowd(be)['booking_time'] == '15:00', (out[:140], rowd(be)))

# ============================================================ F. late payment
print('--- F. payment')
reset_struct()
t_pay_lib.fresh()
op2 = add_operator('secondo', 'Secondo')
lab = add_service('lab', 'Laboratorio', price_amount='29', price_currency='EUR')
solo_eq = add_service('solo-attrezzo', 'Solo attrezzo')
enable(lab, DEF, 0)
enable(solo_eq, op2, 0)
ROOM, EQ = add_res('stanza-1', 'room'), add_res('attrezzo-1', 'equip')
need(lab, 'room')
need(lab, 'equip')
need(solo_eq, 'equip')
labcfg = direct_cfg('lab')
r = book(None, D7, '10:00', email='f1@example.invalid', phone='0612345678', cfg=labcfg)
bp = last_id()
check('F1 a paid booking holds both resources while it waits for the payment', r.get('ok') is True and rowd(bp)['status'] == 'awaiting_payment' and links(bp) == sorted([ROOM, EQ]) and '10:00' not in slots(labcfg, D7), (r, rowd(bp), links(bp)))
sid = dbrow(bp)['stripe_session_id']
sql("UPDATE joom_webgbooking_bookings SET hold_until=DATE_SUB(UTC_TIMESTAMP(), INTERVAL 5 MINUTE), status='expired', payment_status='expired' WHERE id=%d" % bp)
pay_in_mock(sid)
st, out = webhook(event('checkout.session.completed', sid))
check('F2 the hold lapsed, nobody took anything: the late payment is confirmed', out.get('result') == 'confirmed' and rowd(bp)['status'] == 'confirmed', (out, rowd(bp)))
r = book(None, D7, '11:00', email='f2@example.invalid', phone='0612345678', cfg=labcfg)
b2 = last_id()
sid2 = dbrow(b2)['stripe_session_id']
sql("UPDATE joom_webgbooking_bookings SET hold_until=DATE_SUB(UTC_TIMESTAMP(), INTERVAL 5 MINUTE), status='expired', payment_status='expired' WHERE id=%d" % b2)
book(None, D7, '11:00', email='f3@example.invalid', phone='0612345678', cfg=direct_cfg('solo-attrezzo'))     # the equipment, at the same time, another operator
pay_in_mock(sid2)
st, out = webhook(event('checkout.session.completed', sid2))
check('F3 the hold lapsed and the SECOND resource was taken meanwhile (operator and room still free): needs_review, paid, nobody double booked', out.get('result') == 'review' and rowd(b2)['status'] == 'needs_review', (out, rowd(b2)))
r = book(None, D7, '14:00', email='f4@example.invalid', phone='0612345678', cfg=labcfg)
b4 = last_id()
sid4 = dbrow(b4)['stripe_session_id']
sql("UPDATE joom_webgbooking_bookings SET hold_until=DATE_SUB(UTC_TIMESTAMP(), INTERVAL 5 MINUTE), status='expired', payment_status='expired' WHERE id=%d" % b4)
sql('UPDATE joom_webgbooking_resources SET state=0 WHERE id=%d' % ROOM)
pay_in_mock(sid4)
st, out = webhook(event('checkout.session.completed', sid4))
check('F4 the hold lapsed and the room was switched off meanwhile: needs_review, not confirmed', b4 > b2 and out.get('result') == 'review' and rowd(b4)['status'] == 'needs_review', (out, rowd(b4)))
t_pay_lib.init()

# ============================================================ G. the lock of the second resource
print('--- G. locks')
reset_struct()
lab = add_service('lab', 'Laboratorio')
enable(lab, DEF, 0)
ROOM, EQ = add_res('stanza-1', 'room'), add_res('attrezzo-1', 'equip')
need(lab, 'room')
need(lab, 'equip')
labcfg = direct_cfg('lab')
holder = hold(lock_name('res:%d:%s' % (EQ, D7)), 14)
t0 = time.time()
r = book(None, D7, '12:00', email='g1@example.invalid', phone='0612345678', cfg=labcfg)
check('G1 the lock of the SECOND resource is held elsewhere: the booking waits (~8 s), is refused, nothing stored or linked', r.get('ok') is False and 6 <= time.time() - t0 <= 14 and sql("SELECT COUNT(*) FROM joom_webgbooking_bookings WHERE booking_time='12:00'") == '0' and sql('SELECT COUNT(*) FROM %s' % BR) == '0', (r, round(time.time() - t0, 1)))
holder.communicate()
r = book(None, D7, '12:00', email='g2@example.invalid', phone='0612345678', cfg=labcfg)
check('G2 once released the same time books', r.get('ok') is True, r)

# ============================================================ K. the link table is missing
print('--- K. no link table')
sql('DROP TABLE %s' % BR)
check('K1 without the link table the slots are those of before (the booking of G2 still blocks through resource_id)', '12:00' not in slots(labcfg, D7) and '12:30' in slots(labcfg, D7), slots(labcfg, D7)[:6])
r = book(None, D7, '12:30', email='k1@example.invalid', phone='0612345678', cfg=labcfg)
bk = last_id()
check('K2 and a booking works, with its first resource only, no error', r.get('ok') is True and rowd(bk)['resource_id'] == str(ROOM), (r, rowd(bk)))
out = reschedule(bk, D7, '13:30')
check('K3 reschedule works too', rowd(bk)['booking_time'] == '13:30', (out[:140], rowd(bk)))
sql('CREATE TABLE %s (booking_id INT UNSIGNED NOT NULL, resource_id INT UNSIGNED NOT NULL, PRIMARY KEY (booking_id, resource_id), KEY idx_resource (resource_id)) DEFAULT CHARSET=utf8mb4' % BR)

# ============================================================ H. the opening hours of a place
print('--- H. opening hours of a place')
t_pay_lib.init()
opt_set('work_days', '1,2,3,4,5')
reset_struct()
svc = add_service('orari', 'Orari')
opB = add_operator('sabato', 'Sabato', site_hours=0)
enable(svc, DEF, 0)
enable(svc, opB, 1)
SAT, MON = day(weekday_offset(6)), day(weekday_offset(1))
ocfg = direct_cfg('orari')
sql("INSERT INTO joom_webgbooking_schedules (operator_id,weekday,start_min,end_min) VALUES (%d,6,600,720),(%d,6,840,1020)" % (opB, opB))
base = slots(ocfg, SAT)
check('H1 the default place has NULL hours (the hours of the site): the shifts of 0.37.0 are untouched even on a day the site is closed (10-12, 14-17)', base[:1] == ['10:00'] and '11:30' in base and '12:00' not in base and '14:00' in base and '16:30' in base and '17:00' not in base, base)
sql("INSERT INTO joom_webgbooking_locations (title,slug,state,ordering,is_default,hours) VALUES ('Sede B','sede-b',1,1,0,%s)" % q('{"6":[[660,900]]}'))
LB = int(sql("SELECT id FROM joom_webgbooking_locations WHERE slug='sede-b'"))
sql("UPDATE joom_webgbooking_schedules SET location_id=%d" % LB)
sl = slots(ocfg, SAT)
check('H2 the place is open 11:00-15:00 on Saturday: the shifts are cut (10-12 -> 11-12, 14-17 -> 14-15)', sl and sl[0] == '11:00' and '10:30' not in sl and '11:30' in sl and '12:00' not in sl and '14:00' in sl and '14:30' in sl and '15:00' not in sl, sl)
r = book(None, SAT, '10:00', email='h1@example.invalid', phone='0612345678', cfg=ocfg)
check('H2b a booking at a time outside the place is refused, one inside books with the operator', r.get('ok') is False and book(None, SAT, '11:00', email='h2@example.invalid', phone='0612345678', cfg=ocfg).get('ok') is True, r)
sql('DELETE FROM joom_webgbooking_bookings')
sql("UPDATE joom_webgbooking_locations SET hours=%s WHERE id=%d" % (q('{"1":[[540,1080]]}'), LB))
check('H3 a place with no hours for that weekday is closed: no shift that day', slots(ocfg, SAT) == [], slots(ocfg, SAT))
sql("UPDATE joom_webgbooking_locations SET hours=%s WHERE id=%d" % (q('{"6":[]}'), LB))
check('H3b an empty list for the day = closed', slots(ocfg, SAT) == [])
for label, h in (('broken JSON', '{"6":[[660,900]'), ('a list, not a week', '[[660,900]]'), ('an empty object', '{}'), ('a string', '"11:00-15:00"'), ('numbers', '5'), ('empty text', '')):
    sql("UPDATE joom_webgbooking_locations SET hours=%s WHERE id=%d" % (q(h), LB))
    check('H4 hours that are %s: no hours of its own, the shifts are as in 0.37.0, never an error' % label, slots(ocfg, SAT) == base, slots(ocfg, SAT))
sql("UPDATE joom_webgbooking_locations SET hours=%s WHERE id=%d" % (q('{"6":[[660,900],["x",1],[900,700],[-5,50],[1000,9999]]}'), LB))
sl = slots(ocfg, SAT)
check('H4b pairs that are not valid are dropped, the good one still cuts', sl[:1] == ['11:00'] and '15:00' not in sl, sl)
sql("UPDATE joom_webgbooking_locations SET hours=%s WHERE id=%d" % (q('{"6":[[660,900]]}'), LB))
sql("INSERT INTO joom_webgbooking_exceptions (scope,scope_id,date_from,date_to,start_min,end_min,kind) VALUES ('operator',%d,'%s','%s',480,600,'open')" % (opB, SAT, SAT))
sl = slots(ocfg, SAT)
check('H5 an exception "open" comes AFTER the place and wins: 8:00-10:00 is added outside the opening hours', sl[:1] == ['08:00'] and '09:30' in sl and '11:00' in sl, sl[:8])
sql('DELETE FROM joom_webgbooking_exceptions')
sql('DELETE FROM joom_webgbooking_exceptions')
sql("UPDATE joom_webgbooking_schedules SET location_id=NULL")
sql("UPDATE joom_webgbooking_locations SET hours=%s WHERE is_default=1" % q('{"6":[[600,660]]}'))
sl = slots(ocfg, SAT)
check('H6 a shift with no place belongs to the default place, whose own hours cut it (10-11 only)', sl == ['10:00', '10:30'], sl)
check('H6b the default operator has no hours of his own and follows his place: open on Saturday only, so nobody on Monday', slots(ocfg, MON) == [], slots(ocfg, MON)[-2:])
sql("UPDATE joom_webgbooking_locations SET hours=NULL")
sql("UPDATE joom_webgbooking_operators SET use_site_hours=1 WHERE id=%d" % opB)
sql("UPDATE joom_webgbooking_locations SET hours=%s WHERE is_default=1" % q('{"1":[[600,660]]}'))
check('H6c whoever follows the place has exactly its hours (Monday 10-11, for both), nothing on Saturday', slots(ocfg, MON) == ['10:00', '10:30'] and slots(ocfg, SAT) == [], (slots(ocfg, MON), slots(ocfg, SAT)))
t_pay_lib.init()

# ============================================================ I. one operator: the slots of 0.37.0
print('--- I. one operator')
reset_struct()
svc = add_service('uno', 'Uno')
enable(svc, DEF, 0)
ucfg = direct_cfg('uno')
sl = slots(ucfg, D7)
check('I1 one operator, no schedule, no exception, a place with hours: the grid of the site as in 0.37.0 (09:00 first, 17:30 last, 18 slots)', sl[:1] == ['09:00'] and sl[-1:] == ['17:30'] and len(sl) == 18, sl[-2:])
sql("UPDATE joom_webgbooking_locations SET hours=%s WHERE is_default=1" % q('{"2":[[600,660]]}'))
_tue = datetime.date.fromisoformat(D7).isoweekday() == 2
check('I2 the default place gets hours of its own (Tuesday 10-11): the operator who follows it has those', slots(ucfg, D7) == (['10:00', '10:30'] if _tue else []), slots(ucfg, D7))
sql('UPDATE joom_webgbooking_locations SET hours=NULL')
check('I2b and with the hours taken away he is back to the grid of the site', slots(ucfg, D7) == sl)
sql("UPDATE joom_webgbooking_locations SET hours=NULL")

# ============================================================ J. the first operator with hours of his own (S1-13)
print('--- J. first operator own hours')
reset_struct()
svc = add_service('primo', 'Primo')
enable(svc, DEF, 0)
pcfg = direct_cfg('primo')
SITEG = ['%02d:%02d' % (m // 60, m % 60) for m in range(540, 1080 - 29, 30)]
check('J0 no rows, use_site_hours = 1: the grid of the site on Monday and Saturday (the site is open on both)', slots(pcfg, MON) == SITEG and slots(pcfg, SAT) == SITEG, slots(pcfg, MON)[:3])
sql('UPDATE joom_webgbooking_operators SET use_site_hours=0 WHERE id=%d' % DEF)
check('J1 use_site_hours = 0 but no row: the first operator keeps following the site (the others would be closed)', slots(pcfg, MON) == SITEG and slots(pcfg, SAT) == SITEG, slots(pcfg, MON)[:3])
sql("INSERT INTO joom_webgbooking_schedules (operator_id,weekday,start_min,end_min) VALUES (%d,1,600,720),(%d,1,900,1020),(%d,6,540,660)" % (DEF, DEF, DEF))
want = ['10:00', '10:30', '11:00', '11:30', '15:00', '15:30', '16:00', '16:30']
check('J2 own hours: Monday = 10-12 and 15-17 only, Saturday opens (09-11), Tuesday closed', slots(pcfg, MON) == want and slots(pcfg, SAT) == ['09:00', '09:30', '10:00', '10:30'] and slots(pcfg, D7) == [], slots(pcfg, MON))
r = book(None, MON, '09:00', phone='0612345678', email='j1@example.invalid', cfg=pcfg)
r2 = book(None, MON, '10:00', phone='0612345678', email='j2@example.invalid', cfg=pcfg)
check('J3 a booking outside his stretch is refused, one inside books with him', r.get('ok') is False and r2.get('ok') is True and rowd(last_id())['operator_id'] == str(DEF), (r, r2))
check('J3b the booked slot is gone, the others stay', '10:00' not in slots(pcfg, MON) and '10:30' in slots(pcfg, MON))
sql('DELETE FROM joom_webgbooking_bookings')
sql('UPDATE joom_webgbooking_operators SET use_site_hours=1 WHERE id=%d' % DEF)
check('J4 back to "follows the site": the rows are kept but not used, slots = the site grid', slots(pcfg, MON) == SITEG and slots(pcfg, SAT) == SITEG and sql('SELECT COUNT(*) FROM joom_webgbooking_schedules WHERE operator_id=%d' % DEF) == '3')
sql('UPDATE joom_webgbooking_operators SET use_site_hours=0 WHERE id=%d' % DEF)
# the place cuts him as it cuts the others; an exception wins over his hours
sql("UPDATE joom_webgbooking_locations SET hours=%s WHERE is_default=1" % q('{"1":[[660,960]]}'))
check('J5 the opening hours of the default place cut his stretches (Mon 11-16: 11:00-12:00 and 15:00-16:00)', slots(pcfg, MON) == ['11:00', '11:30', '15:00', '15:30'], slots(pcfg, MON))
sql("UPDATE joom_webgbooking_locations SET hours=NULL")
sql("INSERT INTO joom_webgbooking_exceptions (scope,scope_id,date_from,date_to,start_min,end_min,kind) VALUES ('operator',%d,'%s','%s',600,660,'closed'),('site',NULL,'%s','%s',NULL,NULL,'closed')" % (DEF, MON, MON, SAT, SAT))
check('J6 exceptions as today: his closed hour is cut out of Monday, a closed day of the site closes his Saturday', slots(pcfg, MON) == ['11:00', '11:30', '15:00', '15:30', '16:00', '16:30'] and slots(pcfg, SAT) == [], (slots(pcfg, MON), slots(pcfg, SAT)))
sql('DELETE FROM joom_webgbooking_exceptions')
# two operators: the second one follows the site, the first has his own hours; "any" = the union, the first one is the one tried first
opC = add_operator('secondo', 'Secondo', site_hours=1)
enable(svc, opC, 1)
pcfg = direct_cfg('primo')
check('J7 two operators, "any": the union (the second follows the site: the whole grid), nothing lost', slots(pcfg, MON) == SITEG, slots(pcfg, MON))
r = book(None, MON, '09:00', phone='0612345678', email='j3@example.invalid', cfg=pcfg)
check('J8 at 09:00 the first operator is not working: the second one takes it (the fallback of the planner when the others are not free)', r.get('ok') is True and rowd(last_id())['operator_id'] == str(opC), (r, rowd(last_id())))
r = book(None, MON, '10:00', phone='0612345678', email='j4@example.invalid', cfg=pcfg)
check('J9 at 10:00 the first operator is free and works: he takes it (order of the service)', r.get('ok') is True and rowd(last_id())['operator_id'] == str(DEF), (r, rowd(last_id())))
sql('DELETE FROM joom_webgbooking_bookings')
sql('UPDATE joom_webgbooking_operators SET use_site_hours=0 WHERE id=%d' % opC)
sql("INSERT INTO joom_webgbooking_schedules (operator_id,weekday,start_min,end_min) VALUES (%d,1,720,780)" % opC)
check('J10 both with own hours: the union of 10-12, 15-17 and 12-13', slots(pcfg, MON) == ['10:00', '10:30', '11:00', '11:30', '12:00', '12:30', '15:00', '15:30', '16:00', '16:30'], slots(pcfg, MON))
sql('DELETE FROM joom_webgbooking_operators WHERE id=%d' % opC)
sql('DELETE FROM joom_webgbooking_schedules WHERE operator_id=%d' % opC)
# a service nobody is enabled for goes to the first operator alone: his hours count
sql('DELETE FROM joom_webgbooking_service_operator')
pcfg = direct_cfg('primo')
check('J11 a service with no operator row is taken by the first operator alone, with his own hours', slots(pcfg, MON) == want, slots(pcfg, MON))
# a booking he already has still blocks the slot
r = book(None, MON, '15:00', phone='0612345678', email='j5@example.invalid', cfg=pcfg)
check('J12 a booking taken is not offered again; his other slots stay', r.get('ok') is True and '15:00' not in slots(pcfg, MON) and '15:30' in slots(pcfg, MON))
sql('DELETE FROM joom_webgbooking_bookings')
sql('UPDATE joom_webgbooking_operators SET use_site_hours=1')
sql('DELETE FROM joom_webgbooking_schedules')

# ============================================================ end
reset_struct()
jx('rm -f /tmp/wgb_probe.cfg')
print('RESULT pass=%d fail=%d' % (RES['pass'], RES['fail']))
