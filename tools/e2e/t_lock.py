import hashlib
from wgbtest import *
reset_env()


def lock_name(key):
    """The name of a named lock: the plugin hashes the database name, the prefix and the key of the lock ("op:<operator id>:<day>")."""
    return 'wgb:' + hashlib.md5(('joomla|joom_|' + key).encode()).hexdigest()[:24]


def hold(name, secs=14):
    p = subprocess.Popen(['docker', 'exec', DB, 'mariadb', '-ujoomla', '-pjoomlapw', 'joomla', '-e', "SELECT GET_LOCK('%s',60); SELECT SLEEP(%d);" % (name, secs)], env=ENV, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    time.sleep(2)
    return p


DEF = sql('SELECT id FROM joom_webgbooking_operators WHERE is_default=1')
D = day(20)
# 0.37.0: the lock is per operator and day ("op:<id>:<day>"), not per day for the whole site any more. With ONE operator that is still one lock per day.
holder = hold(lock_name('op:%s:%s' % (DEF, D)))
t0 = time.time()
r = book('half', D, '10:00', phone='0612345678', email='lock@example.invalid')
dt = time.time() - t0
check('while another session holds the day lock of the operator the booking waits (~8 s) and is refused, nothing stored', r.get('ok') is False and 7 <= dt <= 12 and sql("SELECT COUNT(*) FROM joom_webgbooking_bookings WHERE booking_date='%s'" % D) == '0', (r, round(dt, 1)))
holder.communicate()
r = book('half', D, '10:00', phone='0612345678', email='lock2@example.invalid')
check('after the lock is released the same slot books fine', r.get('ok') is True, r)
# a different day is not blocked by that lock
D2 = day(21)
holder = hold(lock_name('op:%s:%s' % (DEF, D)))
t0 = time.time()
r = book('half', D2, '10:00', phone='0612345678', email='lock3@example.invalid')
check('a lock on one day does not hold up another day', r.get('ok') is True and time.time() - t0 < 6, (r, round(time.time() - t0, 1)))
holder.communicate()

# ---- two operators of one service: each has his own lock
import re, html, json
sql('DELETE FROM joom_webgbooking_service_operator')
sql("DELETE FROM joom_webgbooking_operators WHERE is_default=0")
sql("DELETE FROM joom_webgbooking_eventtypes")
sql("INSERT INTO joom_webgbooking_operators (title,slug,use_site_hours,state,ordering,is_default) VALUES ('Secondo','secondo',1,1,5,0)")
OP2 = sql("SELECT id FROM joom_webgbooking_operators WHERE slug='secondo'")
sql("INSERT INTO joom_webgbooking_eventtypes (slug,title,description,state,listed,duration,location,custom_fields,staff_to,redirect_url,created,modified) VALUES ('visita','Visita','',1,1,'30','phone','','','',NOW(),NOW())")
SVC = sql("SELECT id FROM joom_webgbooking_eventtypes WHERE slug='visita'")
sql('INSERT INTO joom_webgbooking_service_operator (service_id,operator_id,visible,ordering) VALUES (%s,%s,1,0),(%s,%s,1,1)' % (SVC, DEF, SVC, OP2))
st, h, b = http_get('/prenota/visita')
cfg = json.loads(html.unescape(re.search(r'data-wgb="([^"]+)"', b).group(1)))
D3 = day(22)

# the first operator is held by somebody else: "any" does not wait for him, it books the second at once
holder = hold(lock_name('op:%s:%s' % (DEF, D3)), 20)
t0 = time.time()
r = book(None, D3, '10:00', phone='0612345678', email='two1@example.invalid', cfg=cfg)
dt = time.time() - t0
op = sql("SELECT operator_id FROM joom_webgbooking_bookings WHERE customer_email='two1@example.invalid'")
check('the lock of operator 1 is busy: "any" takes operator 2 (it waits a second for the first, then goes on)', r.get('ok') is True and op == OP2, (r, op, round(dt, 1)))
holder.communicate()

# two bookings in parallel for the two operators, same time: neither waits for the other, both succeed with different operators
sql("DELETE FROM joom_webgbooking_bookings")
res = {}


def go(tag):
    res[tag] = book(None, D3, '11:00', phone='0612345678', email=tag + '@example.invalid', cfg=cfg)


ts = [threading.Thread(target=go, args=(t,)) for t in ('pa', 'pb')]
t0 = time.time()
[t.start() for t in ts]
[t.join() for t in ts]
ops = sorted(sql("SELECT operator_id FROM joom_webgbooking_bookings WHERE booking_date='%s' AND booking_time='11:00'" % D3).split('\n'))
check('two visitors at the same time, two operators: both book, one each', all(v.get('ok') for v in res.values()) and ops == sorted([DEF, OP2]), (res, ops))
# a third at the same time: nobody is left
r = book(None, D3, '11:00', phone='0612345678', email='pc@example.invalid', cfg=cfg)
check('a third one at that time is refused', r.get('ok') is False, r)

# the same operator contended in parallel: exactly one wins
sql("DELETE FROM joom_webgbooking_service_operator WHERE operator_id=%s" % OP2)
sql("DELETE FROM joom_webgbooking_bookings")
res = {}
ts = [threading.Thread(target=go, args=(t,)) for t in ('qa', 'qb', 'qc', 'qd')]
[t.start() for t in ts]
[t.join() for t in ts]
wins = [t for t, v in res.items() if v.get('ok')]
check('the same operator, four visitors at once: exactly one books and the table has one row', len(wins) == 1 and sql("SELECT COUNT(*) FROM joom_webgbooking_bookings WHERE booking_date='%s' AND booking_time='11:00'" % D3) == '1', (res, wins))
# the same room asked by two different operators at once: the room is one, exactly one booking wins
sql("DELETE FROM joom_webgbooking_service_operator")
sql('INSERT INTO joom_webgbooking_service_operator (service_id,operator_id,visible,ordering) VALUES (%s,%s,1,0),(%s,%s,1,1)' % (SVC, DEF, SVC, OP2))
sql("INSERT INTO joom_webgbooking_resources (title,slug,type,capacity,state,ordering) VALUES ('Stanza','stanza','room',1,1,0)")
sql("INSERT INTO joom_webgbooking_service_resource (service_id,resource_type,qty) VALUES (%s,'room',1)" % SVC)
sql("DELETE FROM joom_webgbooking_bookings")
st, h, b = http_get('/prenota/visita')
cfg = json.loads(html.unescape(re.search(r'data-wgb="([^"]+)"', b).group(1)))
res = {}
ts = [threading.Thread(target=go, args=(t,)) for t in ('ra', 'rb', 'rc')]
[t.start() for t in ts]
[t.join() for t in ts]
wins = [t for t, v in res.items() if v.get('ok')]
check('one room, two operators, three visitors at once: exactly one books (the room is the contended key)', len(wins) == 1 and sql("SELECT COUNT(*) FROM joom_webgbooking_bookings WHERE booking_date='%s' AND booking_time='11:00'" % D3) == '1', (res, wins))
# the lock of the room is held by somebody else: nobody books in it until it is released
sql("DELETE FROM joom_webgbooking_bookings")
RID = sql("SELECT id FROM joom_webgbooking_resources WHERE slug='stanza'")
holder = hold(lock_name('res:%s:%s' % (RID, D3)), 14)
t0 = time.time()
r = book(None, D3, '12:00', phone='0612345678', email='room1@example.invalid', cfg=cfg)
check('the lock of the room is held elsewhere: the booking waits (~8 s) and is refused, nothing stored', r.get('ok') is False and sql("SELECT COUNT(*) FROM joom_webgbooking_bookings WHERE booking_time='12:00'") == '0', (r, round(time.time() - t0, 1)))
holder.communicate()
sql('DELETE FROM joom_webgbooking_service_resource')
sql('DELETE FROM joom_webgbooking_resources')
sql('DELETE FROM joom_webgbooking_service_operator')
sql("DELETE FROM joom_webgbooking_operators WHERE is_default=0")
sql("DELETE FROM joom_webgbooking_eventtypes")
print('RESULT pass=%d fail=%d' % (RES['pass'], RES['fail']))
