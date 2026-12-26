"""0.38.0 S1-6, the operator in the public page: choice of the operator (or "any") with duration and price of each, direct link
/prenota/<service>/<operator>, the operator of the request narrows the candidates on the server.
  A  two operators: the page lists them with duration and price of the operator, the step "operator" comes first; one operator: nothing to choose
  B  link of an operator: pinned, no list; an operator of another service or an unknown one = 404
  C  month and book with an operator that does not take the service: nothing available, booking refused; the right one is booked (his duration)
  D  the price of each operator written as the page writes a price, "any" only when the prices are the same, an unreadable price is not offered
  E  a package that takes the operator step away (onWebgbookingStepList): honoured with equal prices, ignored with different ones
  F  the widget driven in node + jsdom with the real configuration (skipped where they are missing)
python t_v380_frontop.py <port> <prefix>"""
import sys, os, re, json, html, time, subprocess, datetime, urllib.parse
from wgbtest import *
import chrome_js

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
check('A duration and price of the operator, written as the page writes a price', ops and ops[1].get('dur') == 45 and re.search(r'50[.,]00', ops[1].get('ptext', '')) and 'dur' not in ops[0] and 'price' not in ops[1])
check('A step operator first', (cfg.get('steps') or [{}])[0].get('id') == 'operator')
cb = direct_cfg('s16b')
check('A one operator: nothing to choose', not cb.get('operators') and (cb.get('steps') is None or cb['steps'][0]['id'] != 'operator'))

c2 = direct_cfg('s16a/due')
check('B link pins the operator: no question, the list stays only to read his price', c2.get('operator') == o2 and c2.get('askOp') is False and c2['steps'][0]['id'] != 'operator' if c2.get('steps') else c2.get('operator') == o2 and c2.get('askOp') is False)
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
    mq = AJAX + '&action=month&from=%s&to=%s&ev=%s&operator=%d' % (d, d, urllib.parse.quote(ev, safe=''), o3)
    r = json.loads(Sess().get(mq))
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


# ------------------------------------------------------------------ D the price of each operator, before the visitor pays
reset_struct()
sp = add_service('s16p', 'Servizio con prezzo', price_amount='30', price_currency='EUR')
sn = add_service('s16n', 'Servizio gratuito')
se = add_service('s16e', 'Servizio prezzo uguale', price_amount='30', price_currency='EUR')
ox = add_operator('ics', 'Ics')
oy = add_operator('ipsilon', 'Ipsilon')
oz = add_operator('zeta', 'Zeta')
enable(sp, ox, 1)                           # inherits the 30 of the service
enable(sp, oy, 2, price='50', cur='EUR')    # his own price
enable(sn, ox, 1)                           # free
enable(sn, oy, 2, price='20')               # pays, the service is free
enable(se, ox, 1)
enable(se, oy, 2, price='30', cur='EUR')    # same as the service
enable(se, oz, 3, price='abc')              # unreadable: never offered
c = direct_cfg('s16p')
t = {o['slug']: o.get('ptext') for o in c.get('operators', [])}
check('D1 the operator without his own price shows the price of the service, the other his own', re.search(r'30[.,]00', t.get('ics', '')) and re.search(r'50[.,]00', t.get('ipsilon', '')), t)
check('D2 prices differ: "any operator" is not offered, the question is asked', c.get('anyOk') is False and c.get('askOp') is True and c.get('anyPrice') == '')
c = direct_cfg('s16n')
t = {o['slug']: o.get('ptext') for o in c.get('operators', [])}
check('D3 a free service with an operator who charges: free for one, the price for the other', t.get('ics') == '' and re.search(r'20[.,]00', t.get('ipsilon', '')) and c.get('anyOk') is False, t)
c = direct_cfg('s16e')
t = [o['slug'] for o in c.get('operators', [])]
check('D4 an operator whose price cannot be read is not offered', t == ['ics', 'ipsilon'], t)
check('D5 same price for everybody: "any operator" is offered with the price and the hold time is sent', c.get('anyOk') is True and re.search(r'30[.,]00', c.get('anyPrice', '')) and c.get('hold', 0) >= 30, (c.get('anyOk'), c.get('anyPrice'), c.get('hold')))
c = direct_cfg('s16p/ipsilon')
check('D6 the link of one operator pins him and the list stays for his price', c.get('operator') == oy and c.get('askOp') is False and any(o['id'] == oy and re.search(r'50[.,]00', o.get('ptext', '')) for o in c.get('operators', [])), (c.get('operator'), c.get('askOp')))

# ------------------------------------------------------------------ E a package takes the operator step away (onWebgbookingStepList)
import io, zipfile
HERE = os.path.dirname(os.path.abspath(__file__))
buf = io.BytesIO()
base = os.path.join(HERE, 'mock', 'probe')
with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
    for root, _, files in os.walk(base):
        for f in files:
            p = os.path.join(root, f)
            z.write(p, os.path.relpath(p, base).replace(os.sep, '/'))
sh(['docker', 'exec', '-i', J, 'sh', '-c', 'cat > /tmp/probe.zip'], inp=buf.getvalue())
jx('cd /var/www/html && php cli/joomla.php extension:install --path=/tmp/probe.zip 2>&1 | tail -1')
sql("UPDATE joom_extensions SET enabled=1 WHERE element='probe' AND folder='webgbooking'")


def cfg_set(d):
    sh(['docker', 'exec', '-i', J, 'sh', '-c', 'cat > /tmp/wgb_probe.cfg; chmod 644 /tmp/wgb_probe.cfg'], inp=json.dumps(d).encode())


cfg_set({'drop_step': ['operator']})
c = direct_cfg('s16e')
ids = [s_['id'] for s_ in c.get('steps', [])]
check('E1 equal prices: the package takes the step away, the page starts at the calendar and books with "any operator"', 'operator' not in ids and c.get('askOp') is False and c.get('anyOk') is True, (ids, c.get('askOp')))
c = direct_cfg('s16p')
ids = [s_['id'] for s_ in c.get('steps', [])]
check('E2 different prices: the step stays whatever a package says (the price must be clear before paying)', ids and ids[0] == 'operator' and c.get('askOp') is True, ids)
cfg_set({})

# ------------------------------------------------------------------ F the widget, driven with the real configuration of the page (node + jsdom, skipped where they are missing)
NODE = subprocess.run(['sh', '-c', 'command -v node'], capture_output=True, text=True).stdout.strip()
WGB = os.path.join(HERE, '..', '..', 'src', 'plg_system_webgbooking', 'yootheme', 'elements', 'booking', 'assets', 'wgb.js')
JSD = os.environ.get('WGB_JSDOM_DIR', '/tmp/jsd')
if NODE and os.path.isdir(os.path.join(JSD, 'node_modules', 'jsdom')):
    import tempfile
    for slug in ('s16p', 's16e'):
        c = direct_cfg(slug)
        fd, path = tempfile.mkstemp(suffix='.json')
        os.write(fd, json.dumps(c).encode())
        os.close(fd)
        r = subprocess.run([NODE, os.path.join(HERE, 'js', 'wgb_operator_flow.js'), WGB, path, JSD], capture_output=True, text=True, timeout=300)
        os.unlink(path)
        m = re.search(r'RESULT pass=(\d+) fail=(\d+)', r.stdout)
        bad = [l for l in r.stdout.splitlines() if l.startswith('FAIL')]
        check('F the widget on the page of %s: %s checks, none failing' % (slug, m.group(1) if m else '?'), bool(m) and m.group(2) == '0', bad[:4] or r.stderr[-300:])
elif chrome_js.available():
    for slug in ('s16p', 's16e'):
        out = chrome_js.run(open(os.path.join(HERE, 'js', 'wgb_operator_flow.js'), encoding='utf-8').read(), {'wgb.js': open(WGB, encoding='utf-8').read(), 'cfg.json': json.dumps(direct_cfg(slug))}, BASE)
        m = re.search(r'RESULT pass=(\d+) fail=(\d+)', out)
        check('F the widget on the page of %s, in Chrome: %s checks, none failing' % (slug, m.group(1) if m else '?'), bool(m) and m.group(2) == '0', [l for l in out.splitlines() if l.startswith('FAIL')][:6] or out[-300:])
else:
    print('SKIP F: neither node with jsdom (npm i jsdom in WGB_JSDOM_DIR) nor playwright here; run it where they are')

reset_struct()
sql("UPDATE joom_extensions SET enabled=0 WHERE element='probe' AND folder='webgbooking'")
print('RESULT pass=%d fail=%d' % (RES['pass'], RES['fail']))

