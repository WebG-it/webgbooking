"""0.38.0 S1-6, the operator in the public page: choice of the operator (or "any") with duration and price of each, direct link
/prenota/<service>/<operator>, the operator of the request narrows the candidates on the server.
  A  two operators: the page lists them with duration and price of the operator, the step "operator" comes first; one operator: nothing to choose
  B  link of an operator: pinned, no list; an operator of another service or an unknown one = 404
  C  month and book with an operator that does not take the service: nothing available, booking refused; the right one is booked (his duration)
python t_v380_frontop.py <port> <prefix>"""
import sys, os, re, json, html, time, subprocess, datetime, urllib.parse
from wgbtest import *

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


def reset_struct():
    for t in ('schedules', 'exceptions', 'service_resource', 'resources', 'service_operator', 'booking_resource', 'bookings', 'kv', 'eventtypes'):
        sql('DELETE FROM joom_webgbooking_' + t)
    sql('DELETE FROM joom_webgbooking_operators WHERE is_default=0')
    sql('DELETE FROM joom_webgbooking_locations WHERE is_default=0')
    sql('UPDATE joom_webgbooking_locations SET hours=NULL')

reset_struct()
sa = add_service('s16a', 'Servizio A')
sb = add_service('s16b', 'Servizio B')
o1 = add_operator('uno', 'Uno')
o2 = add_operator('due', 'Due')
o3 = add_operator('tre', 'Tre')
enable(sa, o1, 1)
enable(sa, o2, 2, dur='45', price='50', cur='EUR')
enable(sb, o3, 1)
enable(sb, o1, 2, visible=0)

cfg = direct_cfg('s16a')
ops = cfg.get('operators') or []
check('A two operators listed', [o['slug'] for o in ops] == ['uno', 'due'])
check('A duration and price of the operator', ops and ops[1].get('dur') == 45 and ops[1].get('price', {}).get('amt') == 5000 and 'dur' not in ops[0])
check('A step operator first', (cfg.get('steps') or [{}])[0].get('id') == 'operator')
cb = direct_cfg('s16b')
check('A one operator: nothing to choose', not cb.get('operators') and (cb.get('steps') is None or cb['steps'][0]['id'] != 'operator'))

c2 = direct_cfg('s16a/due')
check('B link pins the operator', c2.get('operator') == o2 and not c2.get('operators'))
st, h, b = http_get('/prenota/s16a/tre')
check('B operator of another service = 404', st == 404)
st, h, b = http_get('/prenota/s16a/nessuno')
check('B unknown operator = 404', st == 404)
st, h, b = http_get('/prenota/s16b/uno')
check('B hidden row = 404', st == 404)

d = None
for off in range(3, 40):
    dd = day(off)
    if month(cfg['ev'], dd, dd).get(dd):
        d = dd
        break
check('C there is a free day', d is not None)
if d:
    ev = cfg['ev']
    q = AJAX + '&action=month&from=%s&to=%s&ev=%s&operator=%d' % (d, d, urllib.parse.quote(ev, safe=''), o3)
    r = json.loads(Sess().get(q))
    check('C foreign operator: no slots', not r.get('days', {}).get(d))
    slot = month(ev, d, d)[d][0]
    t = slot if isinstance(slot, str) else (slot.get('time') or slot.get('t'))
    r = book('s16a', d, t, phone='0612345678', cfg=cfg, extra={'operator': str(o3)})
    check('C foreign operator: booking refused', r.get('ok') is not True)
    check('C no row written', sql("SELECT COUNT(*) FROM joom_webgbooking_bookings") == '0')
    r = book('s16a', d, t, phone='0612345678', cfg=cfg, extra={'operator': str(o1)})
    check('C right operator: booked', r.get('ok') is True)
    row = sql("SELECT operator_id,duration_min FROM joom_webgbooking_bookings ORDER BY id DESC LIMIT 1").split('\t')
    check('C booked with that operator', row and int(row[0]) == o1)

print('RESULT pass=%d fail=%d' % (RES['pass'], RES['fail']))

