"""0.38.0 S1-3, who takes a booking: the enablement of an operator for a service with its own duration, buffers, price and visibility
(table service_operator), and "any operator" with any_mode first / round / least and a fallback of at most three candidates under their locks.
  A  no row, or a row that changes nothing = the slots and the booking of 0.37.0
  B  duration and buffers of the operator: slots, stored booking, reschedule and late payment use the values the booking was made with
  C  operators with different durations in "any": the union of slots, the one that fits takes it
  D  visibility: a hidden row is never a candidate, an operator id sent by the visitor is ignored
  E  any_mode first / round / least
  F  races: parallel "any" gives different operators, nobody is booked twice, a third is refused
  G  fallback: three candidates at most, and the ones that look free first
  H  price of the operator: Stripe session, stored amount, webhook (right amount confirmed, the price of the service = needs_review),
     free override, paid override on a free service, currency, unreadable override refused
  I  hostile input: price, amount, duration, operator and service sent by the visitor are ignored; a forged signed config is refused
Needs WGB_E2E_ADMIN_PASS only through the common helpers.   python t_v380_operators.py <port> <prefix>"""
import sys, os, re, json, html, time, threading, subprocess, hashlib, datetime, base64, urllib.parse
from wgbtest import *
from t_pay_lib import *
import t_pay_lib

SK, WHSEC = t_pay_lib.SK, t_pay_lib.WHSEC
TBL = 'joom_webgbooking_eventtypes'
SO = 'joom_webgbooking_service_operator'


def q(v):
    return "'" + str(v).replace('\\', '\\\\').replace("'", "''") + "'"


def add_service(slug, title, **kw):
    f = dict(slug=slug, title=title, description='', state=1, listed=1, duration='30', buffer_before='', buffer_after='', location='phone',
             avail_start='', avail_end='', avail_days='', avail_notice='', avail_window='', price_amount='', price_currency='', price_label='',
             custom_fields='', staff_to='', redirect_url='', confirm_manual=0, allow_guest=1, show_newsletter=0, ordering=0)
    f.update(kw)
    cols = [k for k in f if k != 'any_mode']
    sql('INSERT INTO %s (%s,created,modified) VALUES (%s,NOW(),NOW())' % (TBL, ','.join(cols), ','.join(q(f[k]) for k in cols)))
    sid = int(sql('SELECT id FROM %s WHERE slug=%s' % (TBL, q(slug))))
    if 'any_mode' in f:
        sql('UPDATE %s SET any_mode=%s WHERE id=%d' % (TBL, q(f['any_mode']), sid))
    return sid


def add_operator(slug, title):
    sql('INSERT INTO joom_webgbooking_operators (title,slug,use_site_hours,state,ordering,is_default) VALUES (%s,%s,1,1,5,0)' % (q(title), q(slug)))
    return int(sql('SELECT id FROM joom_webgbooking_operators WHERE slug=%s' % q(slug)))


def enable(service_id, operator_id, order=0, visible=1, dur=None, bb=None, ba=None, price=None, cur=None):
    def v(x):
        return 'NULL' if x is None else q(x)
    sql('REPLACE INTO %s (service_id,operator_id,duration,buffer_before,buffer_after,price_amount,price_currency,visible,ordering) VALUES (%d,%d,%s,%s,%s,%s,%s,%d,%d)'
        % (SO, service_id, operator_id, v(dur), v(bb), v(ba), v(price), v(cur), visible, order))


def direct_cfg(slug):
    st, h, b = http_get('/prenota/' + slug)
    m = re.search(r'data-wgb="([^"]+)"', b)
    return json.loads(html.unescape(m.group(1)))


def rowd(i, cols='status,operator_id,booking_date,booking_time,duration_min,buffer_before,buffer_after,amount_cents,currency,payment_status,service_id'):
    return dict(zip(cols.split(','), sql('SELECT %s FROM joom_webgbooking_bookings WHERE id=%d' % (cols, i)).split('\t')))


def utc_of(d, t, minutes):
    code = ('$z=new DateTimeZone("Europe/Rome");$s=new DateTime("%s %s:00",$z);$e=(clone $s)->modify("+%d minutes");$u=new DateTimeZone("UTC");'
            'echo $s->setTimezone($u)->format("Y-m-d H:i:s")."|".$e->setTimezone($u)->format("Y-m-d H:i:s");') % (d, t, minutes)
    return jx("php -r '%s'" % code).strip().split('|')


def raw_booking(d, t, email, op, minutes=30, status='confirmed', svc=None):
    sql("INSERT INTO joom_webgbooking_bookings (created,booking_date,booking_time,customer_name,customer_email,status,duration_min,operator_id,service_id,start_utc,end_utc) "
        "VALUES (UTC_TIMESTAMP(),'%s','%s','Raw','%s','%s',%d,%d,%s,'%s','%s')" % ((d, t, email, status, minutes, op, svc if svc else 'NULL') + tuple(utc_of(d, t, minutes))))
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


def lock_name(key):
    return 'wgb:' + hashlib.md5(('joomla|joom_|' + key).encode()).hexdigest()[:24]


def hold(name, secs=14):
    p = subprocess.Popen(['docker', 'exec', DB, 'mariadb', '-ujoomla', '-pjoomlapw', 'joomla', '-e', "SELECT GET_LOCK('%s',60); SELECT SLEEP(%d);" % (name, secs)], env=ENV, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    time.sleep(2)
    return p


def reschedule(bid, d, t):
    tok = sql('SELECT manage_token FROM joom_webgbooking_bookings WHERE id=%d' % bid)
    sql("UPDATE joom_webgbooking_bookings SET updated=DATE_SUB(UTC_TIMESTAMP(), INTERVAL 5 MINUTE) WHERE id=%d" % bid)
    return json.loads(Sess().post(AJAX + '&action=reschedule', {'token': tok, 'date': d, 'time': t, 'tz': '', 'ts': '0'}))


def parallel(n, d, t, cfg, tag):
    res = {}

    def go(i):
        res[i] = book(None, d, t, phone='0612345678', email='%s%d@example.invalid' % (tag, i), cfg=cfg)

    ts = [threading.Thread(target=go, args=(i,)) for i in range(n)]
    [x.start() for x in ts]
    [x.join() for x in ts]
    return res


def op_of(email):
    return sql("SELECT operator_id FROM joom_webgbooking_bookings WHERE customer_email=%s" % q(email))


fresh()
reset_struct()
DEF = int(sql('SELECT id FROM joom_webgbooking_operators WHERE is_default=1'))
D = day(weekday_offset(2, 14))     # a Tuesday
D2 = day(weekday_offset(3, 14))    # a Thursday

# ============================================================ A. nothing configured = 0.37.0
print('--- A. nothing changed')
plain = add_service('plain', 'Plain')
base = slots(direct_cfg('plain'), D)
check('A1 a service with no row in service_operator is taken by the default operator: the slots of the site (09:00 ... 17:30)', base[:2] == ['09:00', '09:30'] and base[-1] == '17:30', base[:3] + base[-2:])
enable(plain, DEF, 0)
check('A2 a row that changes nothing (all NULL) gives the same slots', slots(direct_cfg('plain'), D) == base, '')
op2 = add_operator('secondo', 'Secondo')
enable(plain, op2, 1)
check('A3 two operators with the same site hours and no override: the same slots', slots(direct_cfg('plain'), D) == base, '')
sql("UPDATE %s SET duration='' , buffer_before='  ', price_amount='' WHERE service_id=%d" % (SO, plain))
check('A4 empty and blank texts in the override are "nothing changed"', slots(direct_cfg('plain'), D) == base, '')
r = book(None, D, '10:00', phone='0612345678', email='a5@example.invalid', cfg=direct_cfg('plain'))
b = last_id()
rw = rowd(b)
check('A5 the booking carries the duration and buffers of the service and the first operator; no price', r.get('ok') is True and rw['operator_id'] == str(DEF) and rw['duration_min'] == '30' and rw['buffer_before'] == '0' and rw['amount_cents'] == 'NULL' and rw['status'] == 'confirmed', (r, rw))

# ============================================================ B. duration and buffers
print('--- B. duration and buffers')
reset_struct()
op2 = add_operator('secondo', 'Secondo')
lungo = add_service('lungo', 'Lungo')
enable(lungo, op2, 0, dur='60', bb='10', ba='5')
lcfg = direct_cfg('lungo')
sl = slots(lcfg, D)
check('B1 the only operator of the service takes 60 minutes: the last slot is 17:00 (not 17:30), the first 09:00', sl[0] == '09:00' and sl[-1] == '17:00', sl[:2] + sl[-2:])
r = book(None, D, '10:00', phone='0612345678', email='b2@example.invalid', cfg=lcfg)
b1 = last_id()
rw = rowd(b1)
st_u, en_u = sql('SELECT start_utc,end_utc FROM joom_webgbooking_bookings WHERE id=%d' % b1).split('\t')
mins = int(sql("SELECT TIMESTAMPDIFF(MINUTE,'%s','%s')" % (st_u, en_u)))
check('B2 the booking stores 60 minutes and the buffers 10 / 5 of the operator, and the absolute end is one hour after the start', r.get('ok') is True and rw['operator_id'] == str(op2) and rw['duration_min'] == '60' and rw['buffer_before'] == '10' and rw['buffer_after'] == '5' and mins == 60, (r, rw, mins))
sl = slots(lcfg, D)
check('B3 the booking blocks its hour and the buffers: 09:00 (its hour ends at 10:05 with the buffer), 09:30, 10:00, 10:30 and 11:00 (starts 10:50) are gone, 11:30 is offered', all(x not in sl for x in ('09:00', '09:30', '10:00', '10:30', '11:00')) and '11:30' in sl, sl[:6])
# a booking of 30 minutes by another operator does not clash with it
reset_struct()
op2 = add_operator('secondo', 'Secondo')
lungo = add_service('lungo', 'Lungo')
enable(lungo, op2, 0, dur='60', bb='10', ba='5')
lcfg = direct_cfg('lungo')
r = book(None, D, '10:00', phone='0612345678', email='b4@example.invalid', cfg=lcfg)
b1 = last_id()
raw_booking(D, '12:00', 'b5@example.invalid', op2, 30)
r2 = reschedule(b1, D, '11:30')
check('B4 reschedule keeps the 60 minutes the booking was made with: 11:30 would end at 12:30 over the booking at 12:00, refused', r2.get('ok') is False and rowd(b1)['booking_time'] == '10:00', (r2, rowd(b1)))
r2 = reschedule(b1, D2, '14:00')
check('B5 reschedule to a free time works and the operator, the duration and the buffers stay', r2.get('ok') is True and rowd(b1)['operator_id'] == str(op2) and rowd(b1)['duration_min'] == '60' and rowd(b1)['booking_time'] == '14:00', (r2, rowd(b1)))
# a service of the site with the same operator is not changed by the override of another service
other = add_service('altro', 'Altro')
enable(other, op2, 0)
check('B6 the override belongs to the pair (service, operator): another service of the same operator keeps its 30 minutes', slots(direct_cfg('altro'), D)[-1] == '17:30', slots(direct_cfg('altro'), D)[-3:])
# buffers alone
reset_struct()
op2 = add_operator('secondo', 'Secondo')
sol = add_service('solo-buffer', 'Solo buffer')
enable(sol, op2, 0, ba='30')
scfg = direct_cfg('solo-buffer')
r = book(None, D, '10:00', phone='0612345678', email='b6@example.invalid', cfg=scfg)
sl = slots(scfg, D)
rw = rowd(last_id())
check('B7 only the buffer after is changed: the duration stays 30 (service), the buffer is 30, 09:30 and 10:30 are blocked by it (09:30 + 30 minutes of buffer reaches the booking), 09:00 and 11:00 are free', rw['duration_min'] == '30' and rw['buffer_after'] == '30' and '10:30' not in sl and '11:00' in sl and '09:00' in sl and '09:30' not in sl, (rw, sl[:6]))
# unreadable and extreme values
reset_struct()
op2 = add_operator('secondo', 'Secondo')
odd = add_service('odd', 'Odd')
enable(odd, op2, 0, dur='abc', bb='-5', ba='99999')
ocfg = direct_cfg('odd')
r = book(None, D, '10:00', phone='0612345678', email='b8@example.invalid', cfg=ocfg)
rw = rowd(last_id())
check('B8 a text that is not a number is the value of the service, a negative one too, a huge buffer is cut at 240', r.get('ok') is True and rw['duration_min'] == '30' and rw['buffer_before'] == '0' and rw['buffer_after'] == '240', (r, rw))
reset_struct()
op2 = add_operator('secondo', 'Secondo')
tiny = add_service('tiny', 'Tiny')
enable(tiny, op2, 0, dur='1')
r = book(None, D, '10:00', phone='0612345678', email='b9@example.invalid', cfg=direct_cfg('tiny'))
check('B9 a duration under the minimum is raised to 5 minutes', r.get('ok') is True and rowd(last_id())['duration_min'] == '5', (r, rowd(last_id())))

# ============================================================ C. different durations in "any"
print('--- C. different durations in any')
reset_struct()
op2 = add_operator('secondo', 'Secondo')
misto = add_service('misto', 'Misto')
enable(misto, DEF, 0)
enable(misto, op2, 1, dur='60')
mcfg = direct_cfg('misto')
sl = slots(mcfg, D)
check('C1 the union of the slots: 17:30 is offered (the default operator, 30 minutes) although the second one needs an hour', sl[-1] == '17:30' and '17:00' in sl, sl[-3:])
r = book(None, D, '17:30', phone='0612345678', email='c2@example.invalid', cfg=mcfg)
check('C2 at 17:30 only the 30-minute operator fits: he takes it', r.get('ok') is True and op_of('c2@example.invalid') == str(DEF), (r, op_of('c2@example.invalid')))
r = book(None, D, '17:30', phone='0612345678', email='c3@example.invalid', cfg=mcfg)
check('C3 a second visitor at 17:30: the other operator cannot (an hour does not fit), refused, nothing stored', r.get('ok') is False and sql("SELECT COUNT(*) FROM joom_webgbooking_bookings WHERE customer_email='c3@example.invalid'") == '0', r)
raw_booking(D, '10:00', 'c4@example.invalid', DEF, 30)
r = book(None, D, '10:00', phone='0612345678', email='c5@example.invalid', cfg=mcfg)
rw = rowd(last_id())
check('C4 at 10:00 the first is busy: the second takes it with HIS hour', r.get('ok') is True and rw['operator_id'] == str(op2) and rw['duration_min'] == '60', (r, rw))
sl = slots(mcfg, D)
check('C5 10:30 is still offered (the default operator is free then), 10:00 is gone for both', '10:00' not in sl and '10:30' in sl, sl[:6])

# ============================================================ D. visibility and the operator the visitor names
print('--- D. visibility')
reset_struct()
op2 = add_operator('secondo', 'Secondo')
op3 = add_operator('terzo', 'Terzo')
vis = add_service('vis', 'Vis')
enable(vis, DEF, 0)
enable(vis, op2, 1, visible=0)
enable(vis, op3, 2)
vcfg = direct_cfg('vis')
raw_booking(D, '10:00', 'd1@example.invalid', DEF, 30)
raw_booking(D, '10:00', 'd1b@example.invalid', op3, 30)
check('D1 the hidden operator is free at 10:00 but the slot is not offered: he is not a candidate', '10:00' not in slots(vcfg, D), slots(vcfg, D)[:4])
r = book(None, D, '10:00', phone='0612345678', email='d2@example.invalid', cfg=vcfg, extra={'operator_id': str(op2), 'operator': str(op2), 'staff_id': str(op2)})
check('D2 naming the hidden operator in the request does not help: refused, nothing stored', r.get('ok') is False and sql("SELECT COUNT(*) FROM joom_webgbooking_bookings WHERE customer_email='d2@example.invalid'") == '0', r)
r = book(None, D, '11:00', phone='0612345678', email='d3@example.invalid', cfg=vcfg, extra={'operator_id': str(op2), 'location_id': '999', 'resource_id': '1'})
check('D3 at a free time the booking goes to a candidate of the service, never to the one the request names', r.get('ok') is True and op_of('d3@example.invalid') in (str(DEF), str(op3)), (r, op_of('d3@example.invalid')))
sql("UPDATE joom_webgbooking_operators SET state=0 WHERE id=%d" % op3)
raw_booking(D, '12:00', 'd4@example.invalid', DEF, 30)
check('D4 an operator who is switched off is not a candidate either', '12:00' not in slots(vcfg, D), slots(vcfg, D)[6:10])
sql("UPDATE joom_webgbooking_operators SET state=1 WHERE id=%d" % op3)
r = book(None, D, '13:00', phone='0612345678', email='d5@example.invalid', cfg=vcfg, extra={'operator': str(op3)})
check('D5 the operator named in the request narrows the candidates (S1-6): a candidate of the service gets the booking', r.get('ok') is True and op_of('d5@example.invalid') == str(op3), (r, op_of('d5@example.invalid')))
r = book(None, D, '13:30', phone='0612345678', email='d6@example.invalid', cfg=vcfg, extra={'operator': '999999'})
check('D6 an operator who does not take the service, named in the request, is refused and nothing is stored', r.get('ok') is False and sql("SELECT COUNT(*) FROM joom_webgbooking_bookings WHERE customer_email='d6@example.invalid'") == '0', r)

# ============================================================ E. any_mode
print('--- E. any_mode')
reset_struct()
op2 = add_operator('secondo', 'Secondo')
op3 = add_operator('terzo', 'Terzo')
first = add_service('primo', 'Primo', any_mode='first')
for i, o in enumerate((DEF, op2, op3)):
    enable(first, o, i)
fcfg = direct_cfg('primo')
r = [book(None, D, ('09:00', '09:30', '10:00')[i], phone='0612345678', email='e1_%d@example.invalid' % i, cfg=fcfg) for i in range(3)]
check('E1 first: always the first of the list while he is free', all(x.get('ok') for x in r) and [op_of('e1_%d@example.invalid' % i) for i in range(3)] == [str(DEF)] * 3, [op_of('e1_%d@example.invalid' % i) for i in range(3)])
raw_booking(D, '14:00', 'e2@example.invalid', DEF, 30)
r = book(None, D, '14:00', phone='0612345678', email='e2b@example.invalid', cfg=fcfg)
check('E2 first: when the first is busy, the next in the list', op_of('e2b@example.invalid') == str(op2), op_of('e2b@example.invalid'))

reset_struct()
op2 = add_operator('secondo', 'Secondo')
op3 = add_operator('terzo', 'Terzo')
rr = add_service('giro', 'Giro', any_mode='round')
for i, o in enumerate((DEF, op2, op3)):
    enable(rr, o, i)
rcfg = direct_cfg('giro')
seq = []
for i in range(4):
    book(None, D, '%02d:00' % (9 + i), phone='0612345678', email='e3_%d@example.invalid' % i, cfg=rcfg)
    seq.append(op_of('e3_%d@example.invalid' % i))
    time.sleep(1.1)   # the "assigned longest ago" is told by the second
check('E3 round: each booking goes to the one assigned longest ago (default, second, third, then the default again)', seq == [str(DEF), str(op2), str(op3), str(DEF)], seq)

reset_struct()
op2 = add_operator('secondo', 'Secondo')
op3 = add_operator('terzo', 'Terzo')
le = add_service('meno', 'Meno', any_mode='least')
for i, o in enumerate((DEF, op2, op3)):
    enable(le, o, i)
lcfg = direct_cfg('meno')
raw_booking(D, '09:00', 'e4a@example.invalid', DEF)
raw_booking(D, '09:30', 'e4b@example.invalid', DEF)
raw_booking(D, '09:00', 'e4c@example.invalid', op2)
book(None, D, '15:00', phone='0612345678', email='e4d@example.invalid', cfg=lcfg)
a = op_of('e4d@example.invalid')
book(None, D, '15:30', phone='0612345678', email='e4e@example.invalid', cfg=lcfg)
b2 = op_of('e4e@example.invalid')
check('E4 least: the one with fewer bookings that day (the third has none), then the tie goes to the order of the list (second before third)', a == str(op3) and b2 == str(op2), (a, b2))
book(None, D2, '15:00', phone='0612345678', email='e4f@example.invalid', cfg=lcfg)
check('E5 least counts the day of the booking only: on another day nobody has any and the first of the list wins', op_of('e4f@example.invalid') == str(DEF), op_of('e4f@example.invalid'))
sql("UPDATE %s SET any_mode='nonsense' WHERE id=%d" % (TBL, le))
book(None, D2, '16:00', phone='0612345678', email='e4g@example.invalid', cfg=lcfg)
check('E6 an unknown any_mode is "first"', op_of('e4g@example.invalid') == str(DEF), op_of('e4g@example.invalid'))

# ============================================================ F. races
print('--- F. races')
reset_struct()
op2 = add_operator('secondo', 'Secondo')
duo = add_service('due', 'Due')
enable(duo, DEF, 0)
enable(duo, op2, 1)
dcfg = direct_cfg('due')
res = parallel(4, D, '14:00', dcfg, 'f1_')
ok = [i for i, v in res.items() if v.get('ok')]
ops = sorted(sql("SELECT operator_id FROM joom_webgbooking_bookings WHERE booking_date='%s' AND booking_time='14:00'" % D).split('\n'))
check('F1 four visitors at the same time, two operators: two book, with DIFFERENT operators, two are refused, no overlap', len(ok) == 2 and ops == sorted([str(DEF), str(op2)]), (res, ops))

reset_struct()
op2 = add_operator('secondo', 'Secondo')
op3 = add_operator('terzo', 'Terzo')
tre = add_service('tre', 'Tre', any_mode='round')
for i, o in enumerate((DEF, op2, op3)):
    enable(tre, o, i)
tcfg = direct_cfg('tre')
res = parallel(3, D, '15:00', tcfg, 'f2_')
ops = sorted(sql("SELECT operator_id FROM joom_webgbooking_bookings WHERE booking_date='%s' AND booking_time='15:00'" % D).split('\n'))
check('F2 three visitors at once, three operators (round): all three book, one each', all(v.get('ok') for v in res.values()) and ops == sorted([str(DEF), str(op2), str(op3)]), (res, ops))
# two operators with different hours of work: parallel at the same time book different operators and never the same one twice
t0 = time.time()
res = parallel(2, D, '16:00', tcfg, 'f3_')
check('F3 two operators in parallel do not wait for each other (no 8 s wait)', time.time() - t0 < 7 and all(v.get('ok') for v in res.values()), round(time.time() - t0, 1))

# ============================================================ G. the fallback: three at most, the ones that look free first
print('--- G. fallback')
reset_struct()
ops = [DEF] + [add_operator('op%d' % i, 'Op %d' % i) for i in range(2, 6)]
cinque = add_service('cinque', 'Cinque')
for i, o in enumerate(ops):
    enable(cinque, o, i)
ccfg = direct_cfg('cinque')
raw_booking(D, '10:00', 'g1a@example.invalid', ops[0])
raw_booking(D, '10:00', 'g1b@example.invalid', ops[1])
raw_booking(D, '10:00', 'g1c@example.invalid', ops[2])
r = book(None, D, '10:00', phone='0612345678', email='g1@example.invalid', cfg=ccfg)
check('G1 the first three look busy: the fourth (free) takes it, not refused for being the fourth in the list', r.get('ok') is True and op_of('g1@example.invalid') == str(ops[3]), (r, op_of('g1@example.invalid')))
sql("DELETE FROM joom_webgbooking_bookings")
holders = [hold(lock_name('op:%d:%s' % (o, D)), 16) for o in ops[:3]]
t0 = time.time()
r = book(None, D, '11:00', phone='0612345678', email='g2@example.invalid', cfg=ccfg)
dt = time.time() - t0
[h.communicate() for h in holders]
check('G2 at most three candidates are tried: the first three are held by someone else, the booking is refused after the last wait (the fourth and fifth are not used)', r.get('ok') is False and sql("SELECT COUNT(*) FROM joom_webgbooking_bookings WHERE customer_email='g2@example.invalid'") == '0' and 9 <= dt <= 14, (r, round(dt, 1)))
holder = hold(lock_name('op:%d:%s' % (ops[0], D)), 16)
t0 = time.time()
r = book(None, D, '11:30', phone='0612345678', email='g3@example.invalid', cfg=ccfg)
dt = time.time() - t0
holder.communicate()
check('G3 the first is held elsewhere: the second takes it after a short wait (about a second), not 8', r.get('ok') is True and op_of('g3@example.invalid') == str(ops[1]) and dt < 6, (r, round(dt, 1)))

# ============================================================ H. the price of the operator
print('--- H. price')
fresh()
reset_struct()
op2 = add_operator('secondo', 'Secondo')
op3 = add_operator('terzo', 'Terzo')
pag = add_service('pagato', 'Pagato', price_amount='50,00', price_currency='EUR')
enable(pag, DEF, 0)
enable(pag, op2, 1, price='30,00')
pcfg = direct_cfg('pagato')
# the default operator takes it at the price of the service
r = book(None, D, '09:00', phone='0612345678', email='h1@example.invalid', cfg=pcfg)
b1 = last_id()
rw = rowd(b1)
sid1 = sql('SELECT stripe_session_id FROM joom_webgbooking_bookings WHERE id=%d' % b1)
check('H1 the operator with no price of his own sells at the price of the service: 5000 EUR on the row and in the Stripe session', r.get('ok') is True and rw['operator_id'] == str(DEF) and rw['amount_cents'] == '5000' and rw['currency'] == 'EUR' and sessions().get(sid1, {}).get('amount_total') == 5000, (r, rw, sessions().get(sid1)))
# the first is busy: the second takes it, at HIS price
raw_booking(D, '10:00', 'h2a@example.invalid', DEF)
r = book(None, D, '10:00', phone='0612345678', email='h2@example.invalid', cfg=pcfg)
b2 = last_id()
rw = rowd(b2)
sid2 = sql('SELECT stripe_session_id FROM joom_webgbooking_bookings WHERE id=%d' % b2)
cs = stripe_calls('POST', '/v1/checkout/sessions')
f = urllib.parse.parse_qs(cs[-1]['body'] if cs and isinstance(cs[-1]['body'], str) else '', keep_blank_values=True)
check('H2 the second operator sells at his own 3000: stored, and the Checkout Session asked Stripe for 3000 EUR', r.get('ok') is True and rw['operator_id'] == str(op2) and rw['amount_cents'] == '3000' and f.get('line_items[0][price_data][unit_amount]') == ['3000'] and f.get('line_items[0][price_data][currency]') == ['eur'] and sessions().get(sid2, {}).get('amount_total') == 3000, (r, rw, f.get('line_items[0][price_data][unit_amount]')))
pay_in_mock(sid2)
st, out = webhook(event('checkout.session.completed', sid2))
check('H3 the webhook with the amount of the operator confirms the booking', out.get('result') == 'confirmed' and rowd(b2)['status'] == 'confirmed' and rowd(b2)['payment_status'] == 'paid', (out, rowd(b2)))
# paid at the price of the SERVICE (the amount does not match the operator's) = needs_review
raw_booking(D, '11:00', 'h4a@example.invalid', DEF)
r = book(None, D, '11:00', phone='0612345678', email='h4@example.invalid', cfg=pcfg)
b4 = last_id()
sid4 = sql('SELECT stripe_session_id FROM joom_webgbooking_bookings WHERE id=%d' % b4)
pay_in_mock(sid4, amount=5000)
st, out = webhook(event('checkout.session.completed', sid4))
check('H4 a payment of 5000 for a booking that costs 3000 is not confirmed: needs_review (the price of the operator is the one that counts in the webhook too)', out.get('result') == 'mismatch' and rowd(b4)['status'] == 'needs_review', (out, rowd(b4)))
# a lower amount than the operator's
raw_booking(D, '12:00', 'h5a@example.invalid', DEF)
r = book(None, D, '12:00', phone='0612345678', email='h5@example.invalid', cfg=pcfg)
b5 = last_id()
sid5 = sql('SELECT stripe_session_id FROM joom_webgbooking_bookings WHERE id=%d' % b5)
pay_in_mock(sid5, amount=100)
st, out = webhook(event('checkout.session.completed', sid5))
check('H5 a payment of 100 is not confirmed either', out.get('result') == 'mismatch' and rowd(b5)['status'] == 'needs_review', (out, rowd(b5)))
# a late payment, the hold lapsed, the operator's own hour taken by somebody else meanwhile
reset_struct()
op2 = add_operator('secondo', 'Secondo')
lp = add_service('tardi', 'Tardi', price_amount='50,00', price_currency='EUR')
enable(lp, op2, 0, dur='60', price='30,00')
lpcfg = direct_cfg('tardi')
r = book(None, D, '10:00', phone='0612345678', email='h6@example.invalid', cfg=lpcfg)
b6 = last_id()
sid6 = sql('SELECT stripe_session_id FROM joom_webgbooking_bookings WHERE id=%d' % b6)
sql("UPDATE joom_webgbooking_bookings SET hold_until=DATE_SUB(UTC_TIMESTAMP(), INTERVAL 5 MINUTE) WHERE id=%d" % b6)
raw_booking(D, '10:30', 'h6a@example.invalid', op2, 30)
pay_in_mock(sid6)
st, out = webhook(event('checkout.session.completed', sid6))
check('H6 a late payment checks the HOUR the booking was made with (60 min): somebody took 10:30 meanwhile, so needs_review, paid', out.get('result') == 'review' and rowd(b6)['status'] == 'needs_review' and rowd(b6)['payment_status'] == 'paid', (out, rowd(b6)))
# free override of a paid service
reset_struct()
op2 = add_operator('secondo', 'Secondo')
gr = add_service('gratis', 'Gratis', price_amount='50,00', price_currency='EUR')
enable(gr, op2, 0, price='0')
n0 = len(stripe_calls('POST', '/v1/checkout/sessions'))
r = book(None, D, '10:00', phone='0612345678', email='h7@example.invalid', cfg=direct_cfg('gratis'))
rw = rowd(last_id())
check('H7 an operator who gives the service for free: confirmed at once, no payment, no Stripe session', r.get('ok') is True and 'redirect' not in r and rw['status'] == 'confirmed' and rw['amount_cents'] in ('NULL', '0') and len(stripe_calls('POST', '/v1/checkout/sessions')) == n0, (r, rw))
# paid override of a free service, in another currency
reset_struct()
op2 = add_operator('secondo', 'Secondo')
fr = add_service('libero', 'Libero')
enable(fr, op2, 0, price='20,00', cur='USD')
r = book(None, D, '10:00', phone='0612345678', email='h8@example.invalid', cfg=direct_cfg('libero'))
b8 = last_id()
rw = rowd(b8)
sid8 = sql('SELECT stripe_session_id FROM joom_webgbooking_bookings WHERE id=%d' % b8)
check('H8 a free service the operator charges for: held until paid, 2000 USD, the session asks for 2000 usd', r.get('ok') is True and rw['status'] == 'awaiting_payment' and rw['amount_cents'] == '2000' and rw['currency'] == 'USD' and sessions().get(sid8, {}).get('amount_total') == 2000 and sessions().get(sid8, {}).get('currency') == 'usd', (r, rw, sessions().get(sid8)))
# an override nobody can read is refused, never sold for free
reset_struct()
op2 = add_operator('secondo', 'Secondo')
rot = add_service('rotto', 'Rotto', price_amount='10,00')
enable(rot, op2, 0, price='abc')
n0 = len(stripe_calls('POST', '/v1/checkout/sessions'))
r = book(None, D, '10:00', phone='0612345678', email='h9@example.invalid', cfg=direct_cfg('rotto'))
check('H9 a price of the operator that cannot be read: refused, nothing stored, no Stripe session (it is never sold for free)', r.get('ok') is False and sql("SELECT COUNT(*) FROM joom_webgbooking_bookings WHERE customer_email='h9@example.invalid'") == '0' and len(stripe_calls('POST', '/v1/checkout/sessions')) == n0, r)
sql("DELETE FROM %s" % SO)
enable(rot, DEF, 0)
r = book(None, D, '10:00', phone='0612345678', email='h9b@example.invalid', cfg=direct_cfg('rotto'))
check('H9b the default operator, with no override, still sells it at 10,00', r.get('ok') is True and rowd(last_id())['amount_cents'] == '1000', (r, rowd(last_id())))
for bad_cur in ('XYZ',):
    sql("DELETE FROM %s" % SO)
    sql("DELETE FROM joom_webgbooking_bookings")
    enable(rot, op2, 0, price='15,00', cur=bad_cur)
    r = book(None, D, '10:00', phone='0612345678', email='h10@example.invalid', cfg=direct_cfg('rotto'))
    check('H10 an unsupported currency in the override is refused too', r.get('ok') is False, r)
# the choice among several: an unreadable override on ONE operator does not block the others
sql("DELETE FROM %s" % SO)
enable(rot, DEF, 0)
enable(rot, op2, 1, price='abc')
raw_booking(D, '10:00', 'h11a@example.invalid', DEF)
r = book(None, D, '10:00', phone='0612345678', email='h11@example.invalid', cfg=direct_cfg('rotto'))
check('H11 when the default is busy and the second has an unreadable price, that booking is refused (not sold for free); at a time when the default is free it is booked', r.get('ok') is False, r)
r = book(None, D, '11:00', phone='0612345678', email='h11b@example.invalid', cfg=direct_cfg('rotto'))
check('H11b ... and at a time when the default is free it books at 10,00', r.get('ok') is True and op_of('h11b@example.invalid') == str(DEF) and rowd(last_id())['amount_cents'] == '1000', (r, rowd(last_id())))

# ============================================================ I. hostile input
print('--- I. hostile input')
reset_struct()
op2 = add_operator('secondo', 'Secondo')
op3 = add_operator('terzo', 'Terzo')
caro = add_service('caro', 'Caro', price_amount='50,00', price_currency='EUR')
altro = add_service('altro', 'Altro', price_amount='5,00', price_currency='EUR')
enable(caro, DEF, 0)
enable(caro, op2, 1, price='30,00', dur='60')
enable(altro, op3, 0)
ccfg = direct_cfg('caro')
evil = {'price': '1', 'amount': '1', 'amount_cents': '1', 'price_amount': '1', 'total': '1', 'currency': 'JPY', 'tip': '1000', 'discount': '100',
        'duration': '5', 'dur': '5', 'duration_min': '5', 'buffer_before': '0', 'buffer_after': '0', 'operator_id': str(op3),
        'service_id': str(altro), 'service': str(altro), 'etype': str(altro), 'event': str(altro), 'status': 'confirmed', 'payment_status': 'paid', 'any_mode': 'least'}
r = book(None, D, '09:00', phone='0612345678', email='i1@example.invalid', cfg=ccfg, extra=evil)
b1 = last_id()
rw = rowd(b1)
check('I1 price, amount, tip, discount, currency, duration, operator, service and status sent in the request are ignored: the row is the service "caro" at 5000 EUR, 30 minutes, an operator of that service, held for payment',
      r.get('ok') is True and rw['service_id'] == str(caro) and rw['operator_id'] == str(DEF) and rw['amount_cents'] == '5000' and rw['currency'] == 'EUR' and rw['duration_min'] == '30' and rw['status'] == 'awaiting_payment' and rw['payment_status'] == 'pending', (r, rw))
raw_booking(D, '10:00', 'i2a@example.invalid', DEF)
r = book(None, D, '10:00', phone='0612345678', email='i2@example.invalid', cfg=ccfg, extra=evil)
rw = rowd(last_id())
check('I2 the same with the operator who has an override: 3000 and 60 minutes from the database, whatever the request says', r.get('ok') is True and rw['operator_id'] == str(op2) and rw['amount_cents'] == '3000' and rw['duration_min'] == '60' and rw['currency'] == 'EUR', (r, rw))
sid = sql('SELECT stripe_session_id FROM joom_webgbooking_bookings WHERE id=%d' % last_id())
check('I3 and Stripe was asked for 3000 EUR', sessions().get(sid, {}).get('amount_total') == 3000 and sessions().get(sid, {}).get('currency') == 'eur', sessions().get(sid))
# a forged signed config
conf = form_actions(ccfg['form'])
sig = ccfg['form'].rsplit('.', 1)[1]
n = sql('SELECT COUNT(*) FROM joom_webgbooking_bookings')
for name, mod in (('price', lambda c: c.__setitem__('price', {'amt': 100, 'cur': 'EUR'})), ('service', lambda c: c.__setitem__('etype', altro)), ('free', lambda c: c.__setitem__('price', {}))):
    c2 = json.loads(json.dumps(conf))
    mod(c2)
    forged = base64.b64encode(json.dumps(c2).encode()).decode() + '.' + sig
    r = book(None, D, '13:00', phone='0612345678', email='i4@example.invalid', cfg={**ccfg, 'form': forged})
    check('I4 a signed config with its %s changed is refused' % name, r.get('ok') is False, r)
check('I4b nothing stored for the forgeries', sql('SELECT COUNT(*) FROM joom_webgbooking_bookings') == n, '')
# the availability token cannot name an operator
tok = ccfg['ev']
sl0 = slots(ccfg, D)
sl1 = json.loads(Sess().get(AJAX + '&action=month&from=%s&to=%s&ev=%s&operator_id=%d&svc=%d' % (D, D, urllib.parse.quote(tok, safe=''), op3, altro))).get('days', {}).get(D, [])
check('I5 asking for the availability of the month with an operator or a service in the query changes nothing', sl0 == sl1, (sl0[:3], sl1[:3]))

print('RESULT pass=%d fail=%d' % (RES['pass'], RES['fail']))
