"""0.38.0 S1-12a, sentinel finding 1: a package that moves a booking to another operator in BeforeBook. Price, duration and buffers
must be the ones of the operator the booking ENDS with, never the ones of the operator the server picked first; what a package writes
on money, duration or time taken is ignored; an operator whose price cannot be read refuses (never free).
  A  move from the default operator (service price 50, 30 min) to one with his own 30,00 and 60 min: row and Stripe session say 3000 / 60
  B  move from a paid operator to one with a free override: no hold, confirmed, no amount
  C  a package writes amount_cents / duration_min / status itself: ignored, the server's values stay
  D  move to an operator with an unreadable price: refused, nothing stored
Reuses the probe (mock/probe) and the helpers of the payment kit.   python t_v380_move_pricing.py <port> <prefix>"""
import sys, os, re, json, html, io, zipfile, datetime, urllib.parse
from wgbtest import *
from t_pay_lib import *
import t_pay_lib

HERE = os.path.dirname(os.path.abspath(__file__))
TBL = 'joom_webgbooking_eventtypes'
SO = 'joom_webgbooking_service_operator'


def q(v):
    return "'" + str(v).replace('\\', '\\\\').replace("'", "''") + "'"


def add_service(slug, title, **kw):
    f = dict(slug=slug, title=title, description='', state=1, listed=1, duration='30', buffer_before='', buffer_after='', location='phone',
             avail_start='', avail_end='', avail_days='', avail_notice='', avail_window='', price_amount='', price_currency='', price_label='',
             custom_fields='', staff_to='', redirect_url='', confirm_manual=0, allow_guest=1, show_newsletter=0, ordering=0)
    f.update(kw)
    cols = list(f)
    sql('INSERT INTO %s (%s,created,modified) VALUES (%s,NOW(),NOW())' % (TBL, ','.join(cols), ','.join(q(f[k]) for k in cols)))
    return int(sql('SELECT id FROM %s WHERE slug=%s' % (TBL, q(slug))))


def add_operator(slug, title):
    sql('INSERT INTO joom_webgbooking_operators (title,slug,use_site_hours,state,ordering,is_default) VALUES (%s,%s,1,1,5,0)' % (q(title), q(slug)))
    return int(sql('SELECT id FROM joom_webgbooking_operators WHERE slug=%s' % q(slug)))


def enable(service_id, operator_id, order=0, dur=None, price=None, cur=None):
    def v(x):
        return 'NULL' if x is None else q(x)
    sql('REPLACE INTO %s (service_id,operator_id,duration,buffer_before,buffer_after,price_amount,price_currency,visible,ordering) VALUES (%d,%d,%s,NULL,NULL,%s,%s,1,%d)'
        % (SO, service_id, operator_id, v(dur), v(price), v(cur), order))


def direct_cfg(slug):
    st, h, b = http_get('/prenota/' + slug)
    m = re.search(r'data-wgb="([^"]+)"', b)
    return json.loads(html.unescape(m.group(1)))


def rowd(i, cols='status,operator_id,duration_min,buffer_before,buffer_after,amount_cents,currency,payment_status,hold_until,fx_state,end_utc,start_utc'):
    return dict(zip(cols.split(','), sql('SELECT %s FROM joom_webgbooking_bookings WHERE id=%d' % (cols, i)).split('\t')))


def build_probe():
    buf = io.BytesIO()
    base = os.path.join(HERE, 'mock', 'probe')
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
        for root, _, files in os.walk(base):
            for f in files:
                p = os.path.join(root, f)
                z.write(p, os.path.relpath(p, base).replace(os.sep, '/'))
    return buf.getvalue()


def cfg_set(d):
    sh(['docker', 'exec', '-i', J, 'sh', '-c', 'cat > /tmp/wgb_probe.cfg; chmod 644 /tmp/wgb_probe.cfg'], inp=json.dumps(d).encode())


def last_checkout_amount():
    cs = stripe_calls('POST', '/v1/checkout/sessions')
    f = urllib.parse.parse_qs(cs[-1]['body'] if cs and isinstance(cs[-1]['body'], str) else '', keep_blank_values=True)
    return f.get('line_items[0][price_data][unit_amount]')


def weekday_offset(wd, start=20):
    for o in range(start, start + 8):
        if int(datetime.date.fromisoformat(day(o)).strftime('%w')) == wd:
            return o


def minutes(rw):
    a = datetime.datetime.fromisoformat(rw['start_utc'])
    b = datetime.datetime.fromisoformat(rw['end_utc'])
    return int((b - a).total_seconds() // 60)


fresh()
sh(['docker', 'exec', '-i', J, 'sh', '-c', 'cat > /tmp/probe.zip'], inp=build_probe())
jx('cd /var/www/html && php cli/joomla.php extension:install --path=/tmp/probe.zip 2>&1 | tail -1')
sql("UPDATE joom_extensions SET enabled=1 WHERE element='probe' AND folder='webgbooking'")
cfg_set({})
sql('DELETE FROM %s' % SO)
DEF = int(sql('SELECT id FROM joom_webgbooking_operators WHERE is_default=1'))
D = day(weekday_offset(2, 14))
op2 = add_operator('secondo', 'Secondo')
op3 = add_operator('terzo', 'Terzo')
op4 = add_operator('quarto', 'Quarto')

# ---------------------------------------------------------------- A. moved to a paid, longer operator
print('--- A. move to the operator with his own price and duration')
pag = add_service('pagato', 'Pagato', price_amount='50,00', price_currency='EUR')
enable(pag, DEF, 0)
enable(pag, op2, 1, dur='60', price='30,00')
enable(pag, op3, 2, price='0')
enable(pag, op4, 3, price='abc')
pcfg = direct_cfg('pagato')
cfg_set({'set_operator': op2})
r = book(None, D, '09:00', phone='0612345678', email='a1@example.invalid', cfg=pcfg)
b1 = last_id()
rw = rowd(b1)
sid1 = sql('SELECT stripe_session_id FROM joom_webgbooking_bookings WHERE id=%d' % b1)
check('A1 the package moved the booking to the second operator: his 3000 EUR on the row and asked to Stripe, not the 5000 of the first',
      r.get('ok') is True and rw['operator_id'] == str(op2) and rw['amount_cents'] == '3000' and rw['status'] == 'awaiting_payment' and last_checkout_amount() == ['3000']
      and sessions().get(sid1, {}).get('amount_total') == 3000, (r, rw, last_checkout_amount()))
check('A2 and his 60 minutes: duration and the absolute end written on the row', rw['duration_min'] == '60' and minutes(rw) == 60, rw)
# the hour after is taken for op2 by another booking: the move must be refused under his locks (the server checks the time with HIS duration)
cfg_set({})
sql("INSERT INTO joom_webgbooking_bookings (created,booking_date,booking_time,customer_name,customer_email,status,duration_min,buffer_before,buffer_after,operator_id,service_id,manage_token) VALUES (NOW(),'%s','10:30','X','busy@example.invalid','confirmed',30,0,0,%d,%d,'t%d')" % (D, op2, pag, op2))
cfg_set({'set_operator': op2})
n0 = sql('SELECT COUNT(*) FROM joom_webgbooking_bookings')
r = book(None, D, '10:00', phone='0612345678', email='a3@example.invalid', cfg=pcfg)
check('A3 moved to an operator whose 60 minutes would overlap his next booking: refused as taken, nothing stored', r.get('ok') is False and sql('SELECT COUNT(*) FROM joom_webgbooking_bookings') == n0, r)

# ---------------------------------------------------------------- B. moved to a free operator
print('--- B. move to a free operator')
cfg_set({'set_operator': op3})
r = book(None, D, '11:00', phone='0612345678', email='b1@example.invalid', cfg=pcfg)
rw = rowd(last_id())
check('B1 moved to the operator who works for free: confirmed at once, no amount, no hold, effects started (pending, or done when they ran inside the request)', r.get('ok') is True and rw['operator_id'] == str(op3) and rw['status'] == 'confirmed' and rw['amount_cents'] == 'NULL' and rw['hold_until'] == 'NULL' and rw['fx_state'] in ('pending', 'done') and rw['duration_min'] == '30', (r, rw))

# ---------------------------------------------------------------- C. the package writes money itself
print('--- C. hostile writes')
cfg_set({'set_money': 1})
r = book(None, D, '12:00', phone='0612345678', email='c1@example.invalid', cfg=pcfg)
rw = rowd(last_id())
check('C1 a package that writes amount_cents, duration_min and status itself is ignored: 5000, 30 minutes, awaiting payment', r.get('ok') is True and rw['amount_cents'] == '5000' and rw['duration_min'] == '30' and rw['status'] == 'awaiting_payment' and minutes(rw) == 30, (r, rw))

# ---------------------------------------------------------------- D. unreadable price of the new operator
print('--- D. unreadable override')
cfg_set({'set_operator': op4})
n0 = sql('SELECT COUNT(*) FROM joom_webgbooking_bookings')
r = book(None, D, '14:00', phone='0612345678', email='d1@example.invalid', cfg=pcfg)
check('D1 moved to an operator whose price cannot be read: refused (payment unavailable), never sold free, nothing stored', r.get('ok') is False and sql('SELECT COUNT(*) FROM joom_webgbooking_bookings') == n0, r)
cfg_set({})
sql("UPDATE joom_extensions SET enabled=0 WHERE element='probe' AND folder='webgbooking'")
print('RESULT pass=%d fail=%d' % (RES['pass'], RES['fail']))
