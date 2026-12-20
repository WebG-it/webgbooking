"""0.38.0 S1-10, the evening agenda to each operator (system plugin runOperatorAgenda, run by the reminders task):
  A  option off (default) or hour not reached = nothing sent
  B  two operators with email: each gets ONE mail with only his bookings of tomorrow (hour, service, name), sorted by hour
  C  a cancelled booking in the middle is not listed; an operator whose only booking is cancelled, or with no booking, or with no email, gets nothing
  D  a second run (and a parallel one) the same day sends nothing more; a booking added later is not sent again that day
  E  nothing sensitive (notes, phone, email of the customer) and hostile names are escaped
  F  a failed send gives the claim back (the next run sends)
  python t_v380_agenda.py <port> <prefix>"""
import sys, os, re, json, time, threading
from wgbtest import *

OPS = 'joom_webgbooking_operators'
BK = 'joom_webgbooking_bookings'


def q(v):
    return "'" + str(v).replace('\\', '\\\\').replace("'", "''") + "'"


def add_op(slug, title, email):
    sql('INSERT INTO %s (title,slug,email,use_site_hours,state,ordering,is_default) VALUES (%s,%s,%s,1,1,5,0)' % (OPS, q(title), q(slug), q(email) if email else 'NULL'))
    return int(sql('SELECT id FROM %s WHERE slug=%s' % (OPS, q(slug))))


def add_bk(op, date, time_, name, status='confirmed', svc='Visita', notes='dolore al petto', phone='+39 333 000 1111', email='cli@example.invalid'):
    sql("INSERT INTO %s (created,booking_date,booking_time,customer_name,customer_email,customer_phone,notes,status,event_name,operator_id) VALUES (NOW(),%s,%s,%s,%s,%s,%s,%s,%s,%s)"
        % (BK, q(date), q(time_), q(name), q(email), q(phone), q(notes), q(status), q(svc), op if op else 'NULL'))
    return int(sql('SELECT MAX(id) FROM %s' % BK))


def run_task():
    tid = sql("SELECT id FROM joom_scheduler_tasks WHERE type LIKE '%webg%' ORDER BY id LIMIT 1")
    sql("UPDATE joom_scheduler_tasks SET locked=NULL, next_execution=DATE_SUB(NOW(), INTERVAL 1 MINUTE) WHERE id=%s" % tid)
    return jx('cd /var/www/html && php cli/joomla.php scheduler:run --id=%s 2>&1 | tail -3' % tid)


def agenda_mails(since=0):
    return [decode_mail(mail_text(p)) for p in mails()[since:]]


def kv_rows():
    return sql("SELECT k FROM joom_webgbooking_kv WHERE k LIKE 'agenda:%' ORDER BY k").split()


reset_env()
D = day(1)
default_id = int(sql('SELECT id FROM %s WHERE is_default=1 ORDER BY id LIMIT 1' % OPS))
opA = add_op('s110-a', 'Dott. Anna Verdi', 'anna@example.invalid')
opB = add_op('s110-b', 'Dott. Bruno Neri', 'bruno@example.invalid')
opC = add_op('s110-c', 'Dott. Carla Gialli', '')
opD = add_op('s110-d', 'Dott. Dario Blu', 'dario@example.invalid')
sql("UPDATE %s SET email='default@example.invalid' WHERE id=%d" % (OPS, default_id))

add_bk(opA, D, '15:00', 'Zeta Cliente')
add_bk(opA, D, '09:30', 'Alfa Cliente', svc='Controllo')
add_bk(opA, D, '11:00', 'Annullato Cliente', status='cancelled')
add_bk(opB, D, '10:00', 'Beta <script>alert(1)</script> Cliente', status='pending')
add_bk(opC, D, '10:00', 'Senza Email Cliente')
add_bk(opD, D, '12:00', 'Solo Annullato', status='cancelled')
add_bk(None, D, '08:00', 'Senza Operatore Cliente')
add_bk(opA, day(2), '09:00', 'Dopodomani Cliente')
add_bk(opA, day(0), '23:00', 'Oggi Cliente')

# A: off by default
check('A0 default is off', opts_get().get('agenda_enabled', '0') in ('0', 0, '') )
run_task()
check('A1 option off: nothing', len(mails()) == 0 and kv_rows() == [], mails())
opt_set('agenda_enabled', '1')
opt_set('agenda_time', '23:59')
run_task()
check('A2 hour not reached (23:59): nothing', len(mails()) == 0, mails())

# B, C
opt_set('agenda_time', '00:00')
run_task()
ms = agenda_mails()
rc = sorted(m['rcpt'].strip().strip('<>') for m in ms)
check('B1 mails to Anna, Bruno and the default operator only', rc == ['anna@example.invalid', 'bruno@example.invalid', 'default@example.invalid'], rc)
by = {m['rcpt'].strip().strip('<>'): m for m in ms}
a = by.get('anna@example.invalid', {})
at = a.get('text', '') + a.get('html', '')
check('B2 Anna: both of her bookings, sorted by hour', 'Alfa Cliente' in at and 'Zeta Cliente' in at and at.index('09:30') < at.index('15:00'), a.get('text'))
check('B3 Anna: day after and today not listed, ONE mail', 'Dopodomani' not in at and 'Oggi Cliente' not in at and sum(1 for m in ms if m['rcpt'].strip().strip('<>') == 'anna@example.invalid') == 1)
check('C1 cancelled not listed', 'Annullato' not in at)
check('C2 nobody for Carla (no email) and Dario (only cancelled)', 'Senza Email' not in ''.join(m.get('text', '') for m in ms) and 'dario@example.invalid' not in rc)
d = by.get('default@example.invalid', {})
check('C3 booking without operator goes to the default operator', 'Senza Operatore Cliente' in d.get('text', ''), d.get('text'))
check('B4 service and subject', 'Controllo' in at and 'Visita' in at and dmy(D) in a.get('subject', ''), a.get('subject'))
b = by.get('bruno@example.invalid', {})
bt = b.get('html', '')
check('E1 hostile name escaped in the html', '<script>' not in bt and '&lt;script&gt;' in bt, bt[:400])
allt = ''.join((m.get('text', '') + m.get('html', '')) for m in ms)
check('E2 no notes, phone, customer email', 'dolore' not in allt and '333 000' not in allt and 'cli@example.invalid' not in allt)
check('B5 register: one row per operator sent', len(kv_rows()) == 3, kv_rows())

# D
n = len(mails())
run_task()
check('D1 second run: nothing more', len(mails()) == n, len(mails()) - n)
add_bk(opA, D, '16:00', 'Tardivo Cliente')
run_task()
check('D2 booking added later: not sent again the same day', len(mails()) == n)
ts = [threading.Thread(target=run_task) for _ in range(3)]
[t.start() for t in ts]; [t.join() for t in ts]
check('D3 parallel runs: nothing more', len(mails()) == n, len(mails()) - n)

# F: failed send gives the claim back
sql("DELETE FROM joom_webgbooking_kv WHERE k LIKE 'agenda:%'")
jx('rm -f /tmp/mail/*.eml')
jx('pkill -f smtpsink.php; sleep 1')
run_task()
check('F1 SMTP down: nothing in the sink and no register left', len(mails()) == 0 and kv_rows() == [], kv_rows())
jx('nohup php /tmp/mock/smtpsink.php > /tmp/smtpsink.log 2>&1 &')
time.sleep(2)
run_task()
check('F2 SMTP back: sent now', len(mails()) >= 3 and len(kv_rows()) >= 3, (len(mails()), kv_rows()))

print('RESULT pass=%d fail=%d' % (RES['pass'], RES['fail']))
