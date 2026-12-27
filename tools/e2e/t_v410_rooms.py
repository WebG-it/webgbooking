"""0.41.0 C1, the room written on a shift and the place the visitor chooses.
  A  the schema: a room has hours of its own (resources.hours)
  B  the room of the shift goes on the booking, blocks the other operator, and never makes a visit begin in one room and end in another
  C  a room that is off, that is gone, with its own hours, closed for a day; a shift that does not start on the hour
  D  a service that asks for a room and a machine: the room of the shift is that room, the machine is one of the same place
  E  the place: only its hours, the booking is written there, a place that does not exist gives nothing, who chose it moves inside it
  F  a move picks the room again: the customer, the staff, Google; the room is left when nobody asks for it; nowhere to go = nothing changes
  G  race of two operators for one room: one wins
  H  a move does not lose what the booking has; who is free but has no room is not tried; two moves at once
python t_v410_rooms.py <port> <prefix> [1|2]   1 = A, B, C   2 = D, E, F, G   (two containers side by side); nothing = all"""
import sys, re, json, html, time, shlex, threading, datetime, urllib.parse
from wgbtest import *

BR = 'joom_webgbooking_booking_resource'
BK = 'joom_webgbooking_bookings'


def q(v):
    return 'NULL' if v is None else "'" + str(v).replace('\\', '\\\\').replace("'", "''") + "'"


def ins(table, **f):
    return int(sql('INSERT INTO joom_webgbooking_%s (%s) VALUES (%s); SELECT %s FROM joom_webgbooking_%s' % (table, ','.join(f), ','.join(q(v) for v in f.values()), 'COUNT(*)' if table == 'service_operator' else 'MAX(id)', table)))


def service(slug, *ops):
    s = ins('eventtypes', slug=slug, title=slug, description='', state=1, listed=1, duration='30', buffer_before='', buffer_after='', location='phone', avail_start='', avail_end='', avail_days='',
            avail_notice='', avail_window='', price_amount='', price_currency='', price_label='', custom_fields='', staff_to='', redirect_url='', confirm_manual=0, allow_guest=1, show_newsletter=0, ordering=0,
            created='2026-01-01', modified='2026-01-01')
    for n, o in enumerate(ops):
        ins('service_operator', service_id=s, operator_id=o, visible=1, ordering=n)
    return s


def operator(slug, loc=None):
    return ins('operators', title=slug, slug=slug, use_site_hours=0, state=1, ordering=5, is_default=0, location_id=loc)


def room(slug, loc=None, typ='room', cap=1, **kw):
    return ins('resources', title=slug, slug=slug, type=typ, capacity=cap, state=1, ordering=0, location_id=loc, **kw)


def shift(op, a, b, res=None, loc=None, wd=None):
    return ins('schedules', operator_id=op, weekday=WD if wd is None else wd, start_min=a, end_min=b, location_id=loc, resource_id=res)


def clear():
    for t in ('schedules', 'exceptions', 'service_resource', 'resources', 'service_operator', 'booking_resource', 'bookings', 'kv', 'eventtypes'):
        sql('DELETE FROM joom_webgbooking_' + t)
    sql('DELETE FROM joom_webgbooking_operators WHERE is_default=0; DELETE FROM joom_webgbooking_locations WHERE is_default=0; UPDATE joom_webgbooking_locations SET hours=NULL')


def cfg_of(slug):
    return json.loads(html.unescape(re.search(r'data-wgb="([^"]+)"', http_get('/prenota/' + slug)[2]).group(1)))


def slots(cfg, d, **more):
    u = AJAX + '&action=month&from=%s&to=%s&ev=%s' % (d, d, urllib.parse.quote(cfg['ev'], safe='')) + ''.join('&%s=%s' % kv for kv in more.items())
    days = json.loads(Sess().get(u)).get('days') or {}
    return days.get(d, [])


def bk(cfg, d, t, tag, **extra):
    return book(None, d, t, email=tag + '@example.invalid', phone='0612345678', cfg=cfg, extra=extra).get('ok') is True


def of(tag, cols='operator_id,resource_id,location_id,booking_time'):
    return sql("SELECT %s FROM %s WHERE customer_email='%s@example.invalid'" % (cols, BK, tag)).split('\t')


def idof(tag):
    return int(of(tag, 'id')[0])


def links(tag):
    return sorted(int(x) for x in sql('SELECT resource_id FROM %s WHERE booking_id=%d' % (BR, idof(tag))).split())


def move(tag, d, t, **extra):
    sql("UPDATE %s SET updated=DATE_SUB(UTC_TIMESTAMP(), INTERVAL 5 MINUTE)" % BK)
    out = Sess().post(AJAX + '&action=reschedule', {'token': of(tag, 'manage_token')[0], 'date': d, 'time': t, 'tz': '', 'ts': '0', **extra})
    return '"ok":true' in out


def engine(what, **j):
    return json.loads(jx('php /tmp/mock/engine_cli.php ' + shlex.quote(what + '=' + json.dumps(j))).strip().splitlines()[-1])


def google(tag, d, t, op=0):
    s = jx("php -r '$s=new DateTime(\"%s %s:00\",new DateTimeZone(\"Europe/Rome\"));$s->setTimezone(new DateTimeZone(\"UTC\"));echo $s->format(\"Y-m-d H:i:s\"),\"|\",$s->modify(\"+30 minutes\")->format(\"Y-m-d H:i:s\");'" % (d, t)).strip().split('|')
    return json.loads(jx('php /tmp/mock/external_cli.php %d move %s' % (idof(tag), shlex.quote(json.dumps({'start': s[0], 'end': s[1], 'operator': op})))).strip().splitlines()[-1])['r']


reset_env(False)
clear()
D = next(day(o) for o in range(14, 21) if datetime.date.fromisoformat(day(o)).weekday() == 1)
D2 = (datetime.date.fromisoformat(D) + datetime.timedelta(days=1)).isoformat()
WD = 2
LOCA = int(sql('SELECT id FROM joom_webgbooking_locations WHERE is_default=1'))

print('--- A. schema')
check('A1 resources.hours is there and empty by itself', sql("SELECT IS_NULLABLE FROM information_schema.COLUMNS WHERE TABLE_SCHEMA='joomla' AND TABLE_NAME='joom_webgbooking_resources' AND COLUMN_NAME='hours'") == 'YES')

if GROUPS[0] in ('all', '1'):
    print('--- B. the room of the shift')
    R1, R2 = room('uno'), room('due')
    P, Q = operator('rossi'), operator('bianchi')
    sP, sQ = service('visita-p', P), service('visita-q', Q)
    cp, cq = cfg_of('visita-p'), cfg_of('visita-q')
    shift(P, 555, 675, R1), shift(P, 840, 960, R2), shift(Q, 555, 675, R1)
    check('B1 a shift from 9:15: its times are offered, the room does not move them', slots(cp, D) == ['09:15', '09:45', '10:15', '10:45', '14:00', '14:30', '15:00', '15:30'], slots(cp, D))
    check('B2 the booking has the room of the shift, in the row and in the link table', bk(cp, D, '09:15', 'b2') and of('b2')[:2] == [str(P), str(R1)] and links('b2') == [R1], of('b2'))
    check('B3 the other operator, free but in the same room, does not offer that time', '09:15' not in slots(cq, D) and '09:45' in slots(cq, D), slots(cq, D))
    check('B4 and cannot be booked then', not bk(cq, D, '09:15', 'b4'))
    sql('UPDATE joom_webgbooking_resources SET capacity=2 WHERE id=%d' % R1)
    check('B5 a room for two takes both, and no third', bk(cq, D, '09:15', 'b5') and sql('SELECT COUNT(*) FROM %s WHERE resource_id=%d' % (BR, R1)) == '2')
    sql('UPDATE joom_webgbooking_resources SET capacity=1 WHERE id=%d; DELETE FROM %s; DELETE FROM %s; DELETE FROM joom_webgbooking_schedules' % (R1, BK, BR))
    shift(P, 600, 675, R1), shift(P, 675, 750, R2)
    check('B6 two shifts that touch in two rooms: no visit across them', slots(cp, D) == ['10:00', '10:30', '11:30', '12:00'], slots(cp, D))
    check('B7 asked for by hand, it is refused', not bk(cp, D, '11:00', 'b7'))
    sql('UPDATE joom_webgbooking_schedules SET resource_id=%d' % R1)
    check('B8 the same two shifts in one room: the visit across is offered', '11:00' in slots(cp, D), slots(cp, D))

    print('--- C. a room off, gone, with hours')
    sql('DELETE FROM joom_webgbooking_schedules')
    shift(P, 540, 720, R1)
    sql('UPDATE joom_webgbooking_resources SET state=0 WHERE id=%d' % R1)
    check('C1 a room that is off: nothing', slots(cp, D) == [] and not bk(cp, D, '10:00', 'c1'), slots(cp, D))
    sql('UPDATE joom_webgbooking_resources SET state=1, hours=%s WHERE id=%d' % (q('{"2":[[570,660]]}'), R1))
    check('C2 a room with hours of its own cuts the shift', slots(cp, D) == ['09:30', '10:00', '10:30'], slots(cp, D))
    sql('UPDATE joom_webgbooking_resources SET hours=NULL WHERE id=%d' % R1)
    ins('exceptions', scope='resource', scope_id=R1, date_from=D, date_to=D, start_min=540, end_min=660, kind='closed')
    check('C3 a room closed for two hours', slots(cp, D) == ['11:00', '11:30'], slots(cp, D))
    sql('DELETE FROM joom_webgbooking_exceptions; UPDATE joom_webgbooking_schedules SET resource_id=987654')
    check('C4 a room that is gone does not stop the operator', len(slots(cp, D)) == 6 and bk(cp, D, '10:00', 'c4') and of('c4')[1] == 'NULL', of('c4'))
    sql('DELETE FROM joom_webgbooking_schedules')
    shift(P, 540, 600, None, None, 5)
    ins('exceptions', scope='operator', scope_id=P, date_from=D, date_to=D, start_min=600, end_min=660, kind='open', resource_id=R2)
    check('C5 an extra opening with a room', slots(cp, D) == ['10:30'] and bk(cp, D, '10:30', 'c5') and links('c5') == [R2], slots(cp, D))

if GROUPS[0] in ('all', '2'):
    print('--- D. a room and a machine')
    clear()
    LOCB = ins('locations', title='Sede B', slug='sede-b', state=1, ordering=1, is_default=0)
    A1, B1 = room('a-uno', LOCA), room('b-uno', LOCB)
    A0 = room('a-zero', LOCA)
    MA, MB = room('eco-a', LOCA, 'eco'), room('eco-b', LOCB, 'eco')
    P, Q = operator('rossi'), operator('bianchi')
    sP, sQ = service('visita-p', P), service('visita-q', Q)
    cp, cq = cfg_of('visita-p'), cfg_of('visita-q')
    ins('service_resource', service_id=sP, resource_type='room', qty=1), ins('service_resource', service_id=sP, resource_type='eco', qty=1)
    shift(P, 540, 660, A1), shift(P, 840, 960, B1, LOCA)
    check('D1 one room, the one of the shift, and the machine of that place', bk(cp, D, '09:00', 'd1') and links('d1') == sorted([A1, MA]) and of('d1')[1] == str(A1), links('d1'))
    check('D2 the place is the one of the room, whatever the shift says', bk(cp, D, '14:00', 'd2') and links('d2') == sorted([B1, MB]) and of('d2')[2] == str(LOCB), (links('d2'), of('d2')))
    sql('UPDATE joom_webgbooking_resources SET state=0 WHERE id=%d' % MB)
    check('D3 no machine in that place: the machine of the other one is not lent', slots(cp, D)[-1:] == ['10:30'], slots(cp, D))
    sql('UPDATE joom_webgbooking_resources SET state=1 WHERE id=%d' % MB)

    print('--- E. the place')
    sql('DELETE FROM %s; DELETE FROM %s; DELETE FROM joom_webgbooking_service_resource' % (BK, BR))
    a, b = slots(cp, D, place=LOCA), slots(cp, D, place=LOCB)
    check('E1 only the hours of the place', a[0] == '09:00' and a[-1] == '10:30' and b[0] == '14:00' and len(slots(cp, D)) == len(a) + len(b), (a, b))
    check('E2 a place that is not there, or a word: nothing, and everything', slots(cp, D, place=98765) == [] and slots(cp, D, place='x') == slots(cp, D), slots(cp, D, place=98765))
    check('E3 a time of another place is refused', not bk(cp, D, '14:00', 'e3', place=LOCA) and bk(cp, D, '09:00', 'e4', place=LOCA) and of('e4')[2] == str(LOCA))
    check('E4 the booking remembers the place, and only if it was chosen', json.loads(of('e4', 'avail_cfg')[0]).get('lc') == LOCA and bk(cp, D, '09:30', 'e5') and 'lc' not in of('e5', 'avail_cfg')[0])
    check('E5 who chose it moves inside it, whatever the request says', not move('e4', D, '14:30', place=LOCB) and move('e4', D, '10:30') and of('e4')[2:] == [str(LOCA), '10:30'], of('e4'))
    sql('UPDATE joom_webgbooking_locations SET state=0 WHERE id=%d' % LOCB)
    check('E6 a place that is off has no hours', slots(cp, D, place=LOCB) == [] and slots(cp, D)[-1:] == ['10:00'], slots(cp, D))
    sql('UPDATE joom_webgbooking_locations SET state=1 WHERE id=%d' % LOCB)
    sql('UPDATE joom_webgbooking_schedules SET resource_id=NULL, location_id=IF(start_min<700,%d,%d)' % (LOCA, LOCB))
    check('E7 without rooms too: who did not choose moves anywhere and the address follows', bk(cp, D, '10:00', 'e7') and of('e7')[2] == str(LOCA) and move('e7', D, '15:00') and of('e7')[2] == str(LOCB), of('e7'))

    print('--- F. a move picks the room again')
    sql('DELETE FROM %s; DELETE FROM %s; DELETE FROM joom_webgbooking_schedules' % (BK, BR))
    shift(P, 540, 660, A1), shift(P, 840, 960, B1), shift(P, 1020, 1080), shift(Q, 840, 960, B1)
    ok = bk(cp, D, '09:00', 'f1')
    check('F1 the customer goes to the afternoon: the room and the place of the afternoon', ok and move('f1', D, '14:00') and of('f1') == [str(P), str(B1), str(LOCB), '14:00'] and links('f1') == [B1], (of('f1'), links('f1')))
    check('F2 the room he left is free, the new one is taken', '09:00' in slots(cp, D) and '14:00' not in slots(cq, D), slots(cq, D))
    check('F3 to a shift without a room: it has none any more', move('f1', D, '17:00') and of('f1')[1] == 'NULL' and links('f1') == [], (of('f1'), links('f1')))
    check('F4 and back', move('f1', D, '09:30') and links('f1') == [A1] and of('f1')[2] == str(LOCA), of('f1'))
    check('F5 the room there is taken by a colleague: nothing changes', bk(cq, D, '15:00', 'f5') and not move('f1', D, '15:00') and of('f1') == [str(P), str(A1), str(LOCA), '09:30'] and links('f1') == [A1], of('f1'))
    r = engine('move', id=idof('f1'), date=D, time='14:30')
    check('F6 the staff moves it: same thing', r['status'] == 'ok' and of('f1') == [str(P), str(B1), str(LOCB), '14:30'] and links('f1') == [B1], (r, of('f1')))
    r = engine('create', service=sP, operator=P, name='Nuovo', email='f7@example.invalid', phone='0612345678', date=D, time='10:00', notify=False)
    check('F7 the staff books: the room of the shift', r['status'] == 'ok' and of('f7') == [str(P), str(A1), str(LOCA), '10:00'] and links('f7') == [A1], (r, of('f7')))
    g = google('f7', D, '15:30')
    check('F8 moved in Google: the room follows', of('f7') == [str(P), str(B1), str(LOCB), '15:30'] and links('f7') == [B1] and of('f7', 'sync_state')[0] in ('', 'NULL'), (g, of('f7')))
    g = google('f7', D, '15:00')
    check('F9 in Google where the room is taken: done, to be looked at, with the room it had', of('f7', 'booking_time,sync_state,review_why') == ['15:00', 'review', 'slot'] and links('f7') == [B1], (g, of('f7', 'booking_time,sync_state,review_why'), links('f7')))
    check('F10 a day without shifts: refused', not move('f1', D2, '10:00') and of('f1')[3] == '14:30')

    print('--- G. race')
    sql('DELETE FROM %s; DELETE FROM %s' % (BK, BR))
    res = {}
    ts = [threading.Thread(target=lambda n=n: res.__setitem__(n, bk(cp if n % 2 else cq, D, '14:00', 'g%d' % n))) for n in range(4)]
    [t.start() for t in ts], [t.join() for t in ts]
    check('G1 four visitors, two operators, one room: one booking, one room', sum(res.values()) == 1 and sql('SELECT COUNT(*) FROM %s' % BK) == '1' and sql('SELECT COUNT(*) FROM %s' % BR) == '1', res)

    print('--- H. what a move must not lose, who is tried, two moves at once')
    sql('DELETE FROM %s; DELETE FROM %s; DELETE FROM joom_webgbooking_schedules' % (BK, BR))
    shift(P, 540, 660, None, LOCA), shift(P, 840, 960, None, LOCA)
    ins('service_resource', service_id=sP, resource_type='eco', qty=1)
    ok = bk(cp, D, '09:00', 'h1') and links('h1') == [MA]
    sql('DELETE FROM joom_webgbooking_service_resource')
    check('H1 the service does not ask for the machine any more: a booking that has it keeps it when it moves', ok and move('h1', D, '14:00') and links('h1') == [MA] and of('h1')[1] == str(MA), (ok, links('h1')))
    sql('UPDATE joom_webgbooking_schedules SET resource_id=%d' % A1)
    check('H2 and with a room on the shift it has both', move('h1', D, '09:30') and links('h1') == sorted([A1, MA]), links('h1'))
    sql('DELETE FROM %s; DELETE FROM %s; DELETE FROM joom_webgbooking_schedules' % (BK, BR))
    many = [operator('m%d' % n) for n in range(4)]
    sM = service('molti', *many)
    cm = cfg_of('molti')
    for n, o in enumerate(many):
        shift(o, 540, 660, A1 if n < 3 else A0)
    shift(P, 540, 660, A1)
    check('H3 three free operators in a taken room, a fourth in a free one: offered, and booked with him', bk(cp, D, '09:00', 'h3') and '09:00' in slots(cm, D) and bk(cm, D, '09:00', 'h4') and of('h4')[:2] == [str(many[3]), str(A0)], of('h4'))
    sql('DELETE FROM %s; DELETE FROM %s; DELETE FROM joom_webgbooking_schedules' % (BK, BR))
    shift(P, 540, 660, A1), shift(P, 540, 660, B1, None, WD + 1), shift(P, 540, 660, A0, None, WD + 2)
    D3 = (datetime.date.fromisoformat(D) + datetime.timedelta(days=2)).isoformat()
    want, bad = {D: A1, D2: B1, D3: A0}, []
    bk(cp, D, '09:00', 'h5')
    for n in range(4):
        there = [d for d in want if d != of('h5', 'booking_date')[0]]
        sql("UPDATE %s SET updated=DATE_SUB(UTC_TIMESTAMP(), INTERVAL 5 MINUTE)" % BK)
        jx(' '.join("(php /tmp/mock/engine_cli.php '%s') >/dev/null 2>&1 &" % ('move=' + json.dumps(dict(id=idof('h5'), date=d, time='10:00'))) for d in there) + ' wait')
        if links('h5') != [want[of('h5', 'booking_date')[0]]] or of('h5')[1] != str(links('h5')[0]):
            bad.append((of('h5', 'booking_date,resource_id'), links('h5')))
    check('H4 two moves at once to two days: the room is the one of the day it ended on', not bad and of('h5')[3] == '10:00', (bad, of('h5')))

log = jx("cat /var/www/html/administrator/logs/*.php 2>/dev/null | grep -i 'fatal\\|undefined' | head -3")
check('G2 no error in the logs', log.strip() == '', log[:300])
clear()
print('RESULT pass=%d fail=%d' % (RES['pass'], RES['fail']))
