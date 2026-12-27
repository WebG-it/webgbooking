"""0.40.0, the calendar connected with a link together with the package Studio and with Google connected as well (t_v400_ical_site.py is the same calendar on a site with nothing else).
  A  the panel connects a link, the busy hour disappears from the public page and only for its provider
  B  the same calendar connected twice, with Google and with the link: a booking moved in Google is not taken for busy with itself
  C  the race: in the same instant a booking is moved in the calendar and a visitor books that hour on the site
Needs the core and Studio installed with the pretended Google (adv.sh). Never touches a real site.
  python t_v400_ical_docker.py <port> <prefix>"""
import threading
from t_pack_lib import *

ANNA, BEA = 'anna@example.invalid', 'bea@example.invalid'
X = 'joom_webgbooking_icalfeeds'
reset_env()
google_start(['primary', ANNA, BEA])
probe_start()
clean()
licence('valid', 'studio')
sql('DELETE FROM ' + X)
sql("INSERT INTO joom_webgbooking_eventtypes (slug,title,state,listed,duration,location,created,modified) VALUES ('ic','Visita',1,1,'30','phone',NOW(),NOW())")
SVC = int(sql("SELECT id FROM joom_webgbooking_eventtypes WHERE slug='ic'"))
MON = day(next(n for n in range(10, 17) if datetime.date.fromisoformat(day(n)).weekday() == 0))
A, B = add_op(SVC, 'anna', ANNA), add_op(SVC, 'bea', BEA)
sql("REPLACE INTO %s (k,v,updated) VALUES ('gsync:root','https://prova.example.invalid/','2026-01-01')" % KV)
opt_set('webhook_allow_private', '1')
ERR0 = php_errors()
jx("mkdir -p /tmp/ical && chmod 777 /tmp/ical; (ss -ltn 2>/dev/null || true) >/dev/null; pkill -f '127.0.0.1:9922' || true")
sh(['docker', 'exec', '-d', J, 'php', '-S', '127.0.0.1:9922', '-t', '/tmp/ical'])
time.sleep(1)


def ev(uid, a, b):
    return 'BEGIN:VEVENT\r\nUID:%s\r\nDTSTART;TZID=Europe/Rome:%sT%s00\r\nDTEND;TZID=Europe/Rome:%sT%s00\r\nSUMMARY:Titolo Riservato\r\nEND:VEVENT\r\n' % (uid, MON.replace('-', ''), a.replace(':', ''), MON.replace('-', ''), b.replace(':', ''))


def ics(name, *events):
    sh(['docker', 'exec', '-i', J, 'sh', '-c', 'cat > /tmp/ical/%s.ics' % name], inp=('BEGIN:VCALENDAR\r\nVERSION:2.0\r\nX-WR-CALNAME:Agenda\r\n' + ''.join(events) + 'END:VCALENDAR\r\n').encode())


def old():
    """The reading is no longer fresh: whoever asks reads the calendar again."""
    sql('UPDATE %s SET read_ok=read_ok-400, tried=tried-400' % X)


adm = admin_login()


def feed(task, **d):
    r = raw(adm, 'POST', BASE + P + '&task=google.' + task, {csrf(adm): '1', **d})
    return follow(adm, r)


slots = lambda op: (eng('slots', service=SVC, op=op, **{'from': MON}).get('days') or {}).get(MON) or []
cfg = lambda: json.loads(html.unescape(re.search(r'data-wgb="([^"]+)"', http_get('/prenota/ic')[2]).group(1)))
shown = lambda: month(cfg()['ev'], MON, MON).get(MON, [])

# ------------------------------------------------------------------ A. the link and the providers
ics('anna', ev('visita-1', '10:00', '10:30'))
a0, b0 = slots(A), slots(B)
check('A0 both are free at 10:00', '10:00' in a0 and '10:00' in b0, (a0, b0))
h = feed('addfeed', ical_url='http://127.0.0.1:9922/anna.ics', ical_operator=str(A), ical_title='Anna')
check('A1 connected from the panel to one provider, one busy time', sql('SELECT operator_id,events,error FROM ' + X) == '%d\t1' % A, (sql('SELECT operator_id,events,error FROM ' + X), re.findall(r'"joomla.messages":(.*?\])', h)))
check('A2 the hour is busy for that provider and only for that one', '10:00' not in slots(A) and '10:30' in slots(A) and slots(B) == b0, (slots(A), slots(B)))
check('A3 the public page still offers it, with the other provider', '10:00' in shown())
sql('UPDATE %s SET state=0 WHERE id=%d' % (OP, B))
check('A4 with that provider alone the hour is not on the public page', '10:00' not in shown() and '10:30' in shown(), shown())
r = book(None, MON, '10:00', phone='0612345678', email='ic1@example.invalid', cfg=cfg())
check('A5 nor can it be booked by hand', r.get('ok') is False and sql("SELECT COUNT(*) FROM %s WHERE customer_email='ic1@example.invalid'" % BK) == '0', r)
sql('UPDATE %s SET state=1 WHERE id=%d' % (OP, B))
licence('expired', 'studio')
check('A6 licence not valid: the link still counts', '10:00' not in slots(A), slots(A))
licence('valid', 'studio')

# ------------------------------------------------------------------ B. Google and the link on the same calendar
b = new(SVC, A, '15:00', MON)
uid = row(b)['google_event_id'] + '@google.com'
tick()
ics('anna', ev(uid, '15:00', '15:30'))
old()
drag(b, '16:00', '16:30', MON)
ics('anna', ev(uid, '16:00', '16:30'))
old()
tick()
x = row(b)
check('B1 moved in Google, the link already says so: moved here, no doubt', x['booking_time'] == '16:00' and x['review_why'] in NONE, x)
drag(b, '17:00', '17:30', MON)
tick()
x = row(b)
check('B2 moved in Google, the link is still behind: moved here, no doubt', x['booking_time'] == '17:00' and x['review_why'] in NONE, x)
ics('anna', ev(uid, '17:00', '17:30'))
old()
s = slots(A)
check('B3 the hour it left is free again, the new one is not', '15:00' in s and '16:00' in s and '17:00' not in s, s)
eng('cancel', id=b)
s = slots(A)
check('B4 cancelled on the site: free, even while the link still shows it', '17:00' in s, s)
ics('anna')
old()

# ------------------------------------------------------------------ C. the race
sql('UPDATE %s SET state=0 WHERE id=%d' % (OP, B))
sh(['docker', 'exec', '-i', J, 'sh', '-c', 'cat > /tmp/consume_cli.php'], inp=open(os.path.join(HERE, 'mock', 'consume_cli.php'), 'rb').read())
C = cfg()
web = 0
ok, seen = True, []
for n in range(8):
    sql('DELETE FROM ' + BK)
    b = new(SVC, A, '15:00', MON)
    tick()
    drag(b, '11:00', '11:30', MON)
    sql('UPDATE %s SET updated=DATE_SUB(UTC_TIMESTAMP(), INTERVAL 10 MINUTE), created=DATE_SUB(UTC_TIMESTAMP(), INTERVAL 10 MINUTE)' % BK)
    sql('UPDATE %s SET dirty=1,last_try=NULL,errors=0 WHERE state=1' % CH)
    ch = chan(ANNA)['id']
    res = {}

    def staff():
        jx('php /tmp/consume_cli.php ' + ch)

    def visitor():
        time.sleep(0.25 * n)
        res['r'] = book(None, MON, '11:00', phone='0612345678', email='gara%d@example.invalid' % n, cfg=C)

    ts = [threading.Thread(target=f) for f in (staff, visitor)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    tick()
    m = row(b)
    v = sql("SELECT COUNT(*) FROM %s WHERE customer_email='gara%d@example.invalid' AND status='confirmed'" % (BK, n)) == '1'
    web += v
    good = m['booking_time'] == '11:00' and bool(res['r'].get('ok')) == v and (m['review_why'] == 'slot' if v else m['review_why'] in NONE)
    ok = ok and good
    seen.append((v, m['booking_time'], m['review_why']))
check('C1 eight races: the calendar always wins, and if the visitor got in first the double hour is marked to be looked at', ok, seen)
check('C2 and it went both ways, so the two really met', 0 < web < 8, web)

h = feed('removefeed', id=sql('SELECT id FROM %s LIMIT 1' % X))
check('Z1 removed from the panel', sql('SELECT COUNT(*) FROM ' + X) == '0')
check('Z no PHP error', php_errors() == ERR0, (ERR0, php_errors()))
opt_set('webhook_allow_private', '0')
jx("pkill -f '127.0.0.1:9922' || true; rm -rf /tmp/ical")
probe_stop()
clean()
google_start(['primary'])
print('RESULT pass=%d fail=%d' % (RES['pass'], RES['fail']))
