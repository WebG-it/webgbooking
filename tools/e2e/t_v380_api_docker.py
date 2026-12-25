"""0.38.0, the API of the core (web services of Joomla) in the containers: who may enter, what a user limited to one operator sees, filters, create, move, note,
state, cancel, wrong and hostile requests, plugin off. The wider suite t_v380_api.py wants a local Joomla with the demo data; this one runs with the others.
  python t_v380_api_docker.py <port> <prefix>      (run after redeploy.sh)"""
import urllib.request, urllib.error
from wgbtest import *

BK = 'joom_webgbooking_bookings'
A = BASE + '/api/index.php/v1/webgbooking/'
unit = lambda d: json.loads(sh(['docker', 'exec', J, 'php', '/tmp/mock/acl_unit.php', json.dumps(d)]).strip().splitlines()[-1])
rules = lambda name: json.loads(sql("SELECT rules FROM joom_assets WHERE name='%s'" % name) or '{}') or {}
put = lambda name, r: sql("UPDATE joom_assets SET rules='%s' WHERE name='%s'" % (json.dumps(r), name))


def user(name, group):
    sql("DELETE FROM joom_users WHERE username='%s'" % name)
    sql("INSERT INTO joom_users (name,username,email,password,block,sendEmail,registerDate,params) VALUES ('%s','%s','%s@example.invalid','x',0,0,NOW(),'{}')" % (name, name, name))
    uid = int(sql("SELECT id FROM joom_users WHERE username='%s'" % name))
    sql('INSERT INTO joom_user_usergroup_map (user_id,group_id) VALUES (%d,%d)' % (uid, group))
    return uid


def api(tok, path, method='GET', js=None):
    h = {'Accept': 'application/vnd.api+json'}
    if tok:
        h['Authorization'] = 'Bearer ' + tok
    b = None
    if js is not None:
        b = js if isinstance(js, bytes) else json.dumps(js).encode()
        h['Content-Type'] = 'application/json'
    try:
        r = urllib.request.urlopen(urllib.request.Request(A + path, data=b, headers=h, method=method), timeout=60)
        c, x = r.status, r.read()
    except urllib.error.HTTPError as e:
        c, x = e.code, e.read()
    try:
        return c, json.loads(x)
    except ValueError:
        return c, {'raw': x[:300].decode('utf-8', 'replace')}


at = lambda j: [d['attributes'] for d in j.get('data', [])]
reset_env(render=False)
root0, comp0 = rules('root.1'), rules('com_webgbooking')
tok_par = sql("SELECT params FROM joom_extensions WHERE element='token' AND folder='user'")
sql("DELETE FROM joom_webgbooking_operators WHERE slug='api-anna'")
sql('DELETE FROM %s' % BK)
sql("INSERT INTO joom_webgbooking_operators (title,slug,use_site_hours,state,ordering,is_default) VALUES ('Anna Api','api-anna',1,1,5,0)")
ANNA = int(sql("SELECT id FROM joom_webgbooking_operators WHERE slug='api-anna'"))
DEF = int(sql('SELECT id FROM joom_webgbooking_operators WHERE is_default=1'))
G, N = unit({'group': 'wgb api'})['id'], unit({'group': 'wgb noapi'})['id']
r = rules('root.1')
r.setdefault('core.login.api', {}).update({str(G): 1, str(N): 1})
put('root.1', r)
r = rules('com_webgbooking')
r.setdefault('core.manage', {}).update({str(G): 1, str(N): 1})
r.setdefault('core.api', {}).update({str(G): 1})
put('com_webgbooking', r)
unit({'operator': ANNA, 'rules': {'webgbooking.agenda.view': {str(G): 1}, 'webgbooking.booking.edit': {str(G): 1}}})
sql("UPDATE joom_extensions SET params='%s' WHERE element='token' AND folder='user'" % json.dumps({'allowedUserGroups': [8, G, N]}))
sql("UPDATE joom_extensions SET enabled=1 WHERE element='webgbooking' AND folder='webservices'")
sql("DELETE FROM joom_webgbooking_eventtypes WHERE slug='api-visita'")
sql("INSERT INTO joom_webgbooking_eventtypes (slug,title,state,listed,duration,location,created,modified) VALUES ('api-visita','Api visita',1,1,'30','phone',NOW(),NOW())")
SID = int(sql("SELECT id FROM joom_webgbooking_eventtypes WHERE slug='api-visita'"))


def add(op, name, d):
    sql("INSERT INTO %s (created,booking_date,booking_time,customer_name,customer_email,status,event_name,operator_id,manage_token,duration_min) VALUES (NOW(),'%s','10:00','%s','%s@example.invalid','confirmed','Visita',%d,'%s',30)"
        % (BK, d, name, name.lower().replace(' ', ''), op, os.urandom(16).hex()))
    return int(sql('SELECT MAX(id) FROM %s' % BK))


D1, D2 = day(20), day(21)
b_def, b_anna = add(DEF, 'Cliente Def', D1), add(ANNA, 'Cliente Anna', D2)
tk = lambda uid: sh(['docker', 'exec', J, 'php', '/tmp/mock/api_token.php', str(uid)]).strip().splitlines()[-1]
SU, LIM, NOA = tk(int(sql("SELECT id FROM joom_users WHERE username='admin'"))), tk(user('wgbapi', G)), tk(user('wgbnoapi', N))
LISTS = ['bookings', 'services', 'operators', 'places', 'slots?filter[service]=%d&filter[from]=%s&filter[to]=%s' % (SID, day(3), day(12)), 'report?filter[from]=%s&filter[to]=%s' % (D1, D2)]
for p in LISTS:
    n = p.split('?')[0]
    check('A1 %s without a token: 401' % n, api(None, p)[0] == 401)
    c, j = api(NOA, p)
    check('A2 %s without the permission on the API: 403, no data' % n, c == 403 and 'data' not in j, (c, str(j)[:200]))
    c, j = api(SU, p)
    check('A3 %s, super user: 200 with data' % n, c == 200 and len(j.get('data', [])) > 0, (c, str(j)[:300]))
c, j = api(SU, 'bookings')
check('B1 every booking for the super user, no secret field', sorted(int(d['id']) for d in j['data']) == sorted([b_def, b_anna]) and not any(k in json.dumps(j) for k in ('manage_token', 'ip_hash', 'hook_cfg', 'stripe', 'staff_to')), str(j)[:300])
c, j = api(SU, 'bookings?filter[from]=%s&filter[to]=%s' % (D1, D1))
check('B2 filter[from] and filter[to] are read', [int(d['id']) for d in j['data']] == [b_def], str(j)[:200])
c, j = api(SU, 'bookings?page[limit]=1')
check('B3 page[limit] is read and the total is told', len(j['data']) == 1 and j['meta']['total'] == 2, j.get('meta'))
check('B4 personal=0: no name, no address', not any(k in json.dumps(api(SU, 'bookings?personal=0')[1]) for k in ('Cliente', '@example')))
c, j = api(SU, 'bookings/%d' % b_def)
check('B5 one booking by number', c == 200 and 'Cliente Def' in json.dumps(j), (c, str(j)[:200]))
c, j = api(LIM, 'bookings')
check('C1 limited to Anna: only her bookings', c == 200 and [int(d['id']) for d in j['data']] == [b_anna], (c, str(j)[:200]))
check('C2 the booking of another by number: 404, as one that does not exist', api(LIM, 'bookings/%d' % b_def)[0] == 404 and api(LIM, 'bookings/999999')[0] == 404)
for js in ({'status': 'cancelled'}, {'date': D2}, {'internal_notes': 'HACK'}):
    c, j = api(LIM, 'bookings/%d' % b_def, 'PATCH', js)
    check('C3 changing it (%s): 404, nothing changes' % list(js)[0], c == 404 and sql("SELECT CONCAT(status,'|',booking_date,'|',IFNULL(internal_notes,'')) FROM %s WHERE id=%d" % (BK, b_def)) == 'confirmed|%s|' % D1, c)
free = [x for x in at(api(SU, LISTS[4])[1]) if x['times']]
d1, h1 = free[0]['date'], free[0]['times'][0]
d2, h2 = free[1]['date'], free[1]['times'][-1]
NEW = {'service': SID, 'date': d1, 'time': h1, 'name': 'Prova Api', 'email': 'prova.api@example.invalid', 'phone': '+39 333 000 1111'}
for label, js in (('not JSON', b'xx'), ('a list', [1]), ('no address', dict(NEW, email='no')), ('a day that does not exist', dict(NEW, date='2027-02-31'))):
    check('D1 create, %s: 400, nothing written' % label, api(SU, 'bookings', 'POST', js)[0] == 400 and sql('SELECT COUNT(*) FROM ' + BK) == '2')
c, j = api(LIM, 'bookings', 'POST', dict(NEW, operator=DEF))
check('D2 create for an operator who is not his: refused, nothing written', c in (400, 403, 404, 409) and sql('SELECT COUNT(*) FROM ' + BK) == '2', c)
c, j = api(SU, 'bookings', 'POST', NEW)
bid = int(j['data']['id']) if c == 201 else 0
check('D3 create: 201, the row has what was sent', c == 201 and sql('SELECT CONCAT(customer_name,"|",booking_date,"|",LEFT(booking_time,5)) FROM %s WHERE id=%d' % (BK, bid)) == 'Prova Api|%s|%s' % (d1, h1), (c, str(j)[:300]))
check('D4 the same time again: 409', api(SU, 'bookings', 'POST', NEW)[0] == 409)
c, j = api(SU, 'bookings/%d' % bid, 'PATCH', {'date': d2, 'time': h2})
check('E1 move', c == 200 and j['data']['attributes']['date'] == d2, (c, str(j)[:300]))
check('E2 two things at once, nothing, a bad date, a bad state: 400', [api(SU, 'bookings/%d' % bid, 'PATCH', x)[0] for x in ({'time': h2, 'status': 'completed'}, {}, {'date': '2027-13-01'}, {'status': 'expired'})] == [400] * 4)
c, j = api(SU, 'bookings/%d' % bid, 'PATCH', {'internal_notes': '<b>portare</b> referto'})
check('E3 internal note, as text', c == 200 and j['data']['attributes']['internal_notes'] == 'portare referto', (c, str(j)[:200]))
check('E3b notify that is not true or false ("false", 0): 400, the booking stays', [api(SU, 'bookings/%d' % bid, 'PATCH', {'status': 'cancelled', 'notify': x})[0] for x in ('false', 0, 'no')] == [400] * 3 and sql('SELECT status FROM %s WHERE id=%d' % (BK, bid)) != 'cancelled')
c, j = api(SU, 'bookings/%d' % bid, 'PATCH', {'status': 'cancelled', 'notify': False})
check('E4 cancel, and it stays cancelled', c == 200 and j['data']['attributes']['status'] == 'cancelled' and api(SU, 'bookings/%d' % bid, 'PATCH', {'status': 'confirmed'})[0] == 409, c)
check('E5 there is no delete', api(SU, 'bookings/%d' % bid, 'DELETE')[0] in (404, 405) and sql('SELECT COUNT(*) FROM %s WHERE id=%d' % (BK, bid)) == '1')
for p in ("bookings?filter[search]=%27%20OR%201%3D1--", "bookings?filter[status]=x%27)%20OR%201%3D1--"):
    c, j = api(SU, p)
    check('F1 SQL in a filter finds nothing', c == 200 and j['data'] == [], (c, str(j)[:200]))
for p in ('bookings?filter[from]=2027-02-31', 'report?filter[from]=x&filter[to]=2027-01-01', 'slots'):
    check('F2 %s: 400' % p, api(SU, p)[0] == 400)
sql("UPDATE joom_extensions SET enabled=0 WHERE element='webgbooking' AND folder='webservices'")
check('G1 with the plugin off (as it is installed) the API is not there: 404', api(SU, 'bookings')[0] == 404)
# clean
unit({'clean': 1})
put('com_webgbooking', comp0)
sql("UPDATE joom_extensions SET params='%s' WHERE element='token' AND folder='user'" % (tok_par or '{}'))
sql("DELETE FROM joom_user_profiles WHERE profile_key LIKE 'joomlatoken.%'")
sql("DELETE FROM joom_user_usergroup_map WHERE user_id IN (SELECT id FROM joom_users WHERE username IN ('wgbapi','wgbnoapi'))")
sql("DELETE FROM joom_users WHERE username IN ('wgbapi','wgbnoapi')")
sql('DELETE FROM %s' % BK)
sql("DELETE FROM joom_webgbooking_eventtypes WHERE slug='api-visita'")
sql("DELETE FROM joom_webgbooking_operators WHERE slug='api-anna'")
r = rules('root.1')
r['core.login.api'] = root0.get('core.login.api', {})
put('root.1', r)
print('RESULT pass=%d fail=%d' % (RES['pass'], RES['fail']))
