"""G0 (Studio 1.1): the Google calls of one booking, one reschedule and one cancel, as the mock saw them.
Usage: python g0_calls.py <port> <prefix> <out.json> : writes the normalised request list (method, host, path, query keys, body keys).
Run it before and after the Google client is moved into the Service: the two files must be identical (same number and kind of calls)."""
import sys, os, json, re
from wgbtest import *

out_path = sys.argv[3]
reset_env()
D = day(10)
jx('rm -f /tmp/gmock/log.jsonl')
month(None, D[:8] + '01', D[:8] + '28')
r = book('hour', D, '10:00', phone='+39 333 000 1111', location='phone', email='g0@example.invalid', name='G0 prova')
check('G0 booking made', r.get('ok') is True, r)
bid = last_id()
r2 = book('meet30', day(11), '14:00', email='g0m@example.invalid', name='G0 meet')
check('G0 meet booking made', r2.get('ok') is True, r2)
tok = sql('SELECT manage_token FROM joom_webgbooking_bookings WHERE id=%d' % bid)
rs = Sess()
x = json.loads(rs.post(AJAX + '&action=reschedule', {'action': 'reschedule', 'token': tok, 'date': D, 'time': '10:30'}))
check('G0 reschedule ok', x.get('ok') is True, x)
c = rs.post(AJAX + '&action=cancel', {'action': 'cancel', 'token': tok})
check('G0 cancel answered', 'cancel' in c.lower() or 'annull' in c.lower() or c != '', c[:120])


def norm(l):
    p = re.sub(r'/events/[a-z0-9]{10,}', '/events/<id>', l['path'])
    q = l.get('query') or ''
    if isinstance(q, str):
        q = sorted(k.split('=')[0] + '=' + (k.split('=')[1] if '=' in k and k.split('=')[0] in ('sendUpdates', 'conferenceDataVersion') else '') for k in q.split('&') if k)
    b = l.get('body')
    return {'m': l['method'], 'h': l['host'], 'p': p, 'q': q, 'b': sorted(b.keys()) if isinstance(b, dict) else ('<raw>' if b else '')}


calls = [norm(l) for l in gm_log() if l['host'] in ('www.googleapis.com', 'oauth2.googleapis.com')]
json.dump(calls, open(out_path, 'w'), indent=1)
print('G0 calls', len(calls))
for c in calls:
    print(' ', c['m'], c['h'] + c['p'], c['q'])
print('RESULT pass=%d fail=%d' % (RES['pass'], RES['fail']))
