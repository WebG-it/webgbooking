"""Pure checks of the Google Calendar side of the mock (Studio 1.1, step GM): incremental sync, pages, 410, deleted events as cancelled,
forbidden parameters, watch/stop, etag, move, push notification, "Calendar side" edits. No Joomla pages involved: only the mock
inside the container. Usage: python t_mock_gcal.py <port> <prefix>   (e.g. 8196 gm-6)"""
import sys, os, json, time, shlex
from wgbtest import *

G = 'https://www.googleapis.com'


def gc(method, path, body=None, headers=None, base=G):
    """(status, json-or-None, response headers dict lower-case) of a call to the mock, made from inside the container."""
    cmd = "curl -sk -i -X %s %s" % (method, shlex.quote(base + path))
    for k, v in (headers or {}).items():
        cmd += " -H %s" % shlex.quote('%s: %s' % (k, v))
    if body is not None:
        cmd += " -H 'Content-Type: application/json' --data-binary %s" % shlex.quote(json.dumps(body))
    out = jx(cmd).replace('\r\n', '\n')
    head, _, rest = out.partition('\n\n')
    while rest.startswith('HTTP/'):                       # 100-continue and the like
        head, _, rest = rest.partition('\n\n')
    lines = head.split('\n')
    status = int(lines[0].split()[1]) if lines and lines[0].startswith('HTTP/') else 0
    hd = {}
    for l in lines[1:]:
        if ':' in l:
            k, v = l.split(':', 1); hd[k.strip().lower()] = v.strip()
    try:
        data = json.loads(rest) if rest.strip() else None
    except Exception:
        data = None
    return status, data, hd


def ev(summary, hour=9, day_=3):
    d = day(day_)
    return {'summary': summary, 'start': {'dateTime': '%sT%02d:00:00+01:00' % (d, hour)}, 'end': {'dateTime': '%sT%02d:30:00+01:00' % (d, hour)}}


def make(cal, summary, **kw):
    s, d, _ = gc('POST', '/calendar/v3/calendars/%s/events' % cal, ev(summary, **kw))
    assert s == 200 and d and d.get('id'), (s, d)
    return d['id'], d


def lst(cal, qs=''):
    return gc('GET', '/calendar/v3/calendars/%s/events%s' % (cal, ('?' + qs) if qs else ''))


def full(cal, size=250, extra=''):
    """walks every page of a full list: (ids, final nextSyncToken, number of pages, items)"""
    items, pages, tok = [], 0, ''
    while True:
        s, d, _ = lst(cal, 'maxResults=%d%s%s' % (size, extra, ('&pageToken=' + tok) if tok else ''))
        assert s == 200, (s, d)
        pages += 1
        items += d['items']
        tok = d.get('nextPageToken', '')
        if not tok:
            return [i['id'] for i in items], d.get('nextSyncToken'), pages, items


def incr(cal, token, size=250):
    items, tok, pages = [], '', 0
    while True:
        s, d, _ = lst(cal, 'maxResults=%d&syncToken=%s%s' % (size, token, ('&pageToken=' + tok) if tok else ''))
        if s != 200:
            return s, d, None
        pages += 1
        items += d['items']
        tok = d.get('nextPageToken', '')
        if not tok:
            return 200, items, d.get('nextSyncToken'), pages


jx('mkdir -p /tmp/gmock; chmod 777 /tmp/gmock; rm -f /tmp/gmock/events.json /tmp/gmock/log.jsonl /tmp/gmock/push_received.jsonl')
gc('GET', '/__mock/gcal/reset')

# ------------------------------------------------------------------ full list, pages, nextSyncToken only on the last page
ids = [make('primary', 'E%d' % i, hour=8 + i)[0] for i in range(5)]
s, d, _ = lst('primary', 'maxResults=2')
check('L1 first page of a 5-event calendar: 2 items, nextPageToken, NO nextSyncToken', s == 200 and len(d['items']) == 2 and d.get('nextPageToken') and 'nextSyncToken' not in d, (s, d))
got, tok0, pages, items = full('primary', 2)
check('L2 three pages walk all 5 events once, nextSyncToken only at the end', sorted(got) == sorted(ids) and len(set(got)) == 5 and pages == 3 and tok0, (got, pages, tok0))
check('L3 every item carries kind, id, etag (quoted), status confirmed, updated, summary', all(i.get('kind') == 'calendar#event' and i['etag'].startswith('"') and i['etag'].endswith('"') and i['status'] == 'confirmed' and i.get('updated') and i.get('summary') for i in items), items[:1])
s, d, _ = lst('primary', 'maxResults=2&pageToken=garbage')
check('L4 a bad pageToken is a 400', s == 400, (s, d))
s, d, _ = lst('primary', 'maxResults=0')
check('L5 maxResults out of range is a 400', s == 400, s)
s, d, _ = lst('altro@example.invalid')
check('L6 an empty calendar has no items but a sync token', s == 200 and d['items'] == [] and d.get('nextSyncToken'), (s, d))

# ------------------------------------------------------------------ incremental sync
r = incr('primary', tok0)
check('I1 nothing changed: incremental list is empty and gives a new token', r[0] == 200 and r[1] == [] and r[2], r)
tok1 = r[2]
etag_before = {i['id']: i['etag'] for i in items}
s, d, _ = gc('PATCH', '/calendar/v3/calendars/primary/events/%s' % ids[0], {'summary': 'E0 cambiato'})
new_id, _ = make('primary', 'NUOVO', hour=15)
s2, _, _ = gc('DELETE', '/calendar/v3/calendars/primary/events/%s' % ids[1])
r = incr('primary', tok1)
byid = {i['id']: i for i in r[1]}
check('I2 incremental: exactly the changed, the new and the deleted event', r[0] == 200 and set(byid) == {ids[0], new_id, ids[1]}, (r[0], list(byid)))
check('I3 the deleted event is there as status=cancelled (documented behaviour)', byid.get(ids[1], {}).get('status') == 'cancelled' and 'summary' not in byid.get(ids[1], {}), byid.get(ids[1]))
check('I4 the patched event shows its new content and a new etag', byid[ids[0]].get('summary') == 'E0 cambiato' and byid[ids[0]]['etag'] != etag_before[ids[0]], (byid[ids[0]], etag_before[ids[0]]))
tok2 = r[2]
r = incr('primary', tok2)
check('I5 the token moved on: asking again gives nothing', r[0] == 200 and r[1] == [], r)
# incremental with pages
more = [make('primary', 'P%d' % i, hour=10 + i)[0] for i in range(3)]
r = incr('primary', tok2, size=1)
check('I6 incremental in pages of 1: 3 pages, nextSyncToken only on the last, all three events', r[0] == 200 and sorted(i['id'] for i in r[1]) == sorted(more) and r[3] == 3 and r[2], r)
r2 = incr('primary', tok2)
check('I7 the same old token can be reused and returns the same set (token is a position, not consumed)', r2[0] == 200 and sorted(i['id'] for i in r2[1]) == sorted(more), r2)
tok3 = r[2]
# a full list does not show deleted events by default, showDeleted shows them
got, _, _, _ = full('primary')
check('I8 full list without showDeleted: the deleted event is absent', ids[1] not in got and ids[0] in got, got)
got, _, _, its = full('primary', extra='&showDeleted=true')
check('I9 full list with showDeleted=true: the deleted event is present as cancelled', any(i['id'] == ids[1] and i['status'] == 'cancelled' for i in its), '')

# ------------------------------------------------------------------ forbidden parameters with syncToken
for p in ['timeMin=2026-01-01T00:00:00Z', 'timeMax=2030-01-01T00:00:00Z', 'updatedMin=2026-01-01T00:00:00Z', 'q=abc', 'orderBy=updated', 'privateExtendedProperty=a%3Db', 'sharedExtendedProperty=a%3Db', 'iCalUID=x']:
    s, d, _ = lst('primary', 'syncToken=%s&%s' % (tok3, p))
    check('F %s with syncToken = 400' % p.split('=')[0], s == 400, (s, d))
s, d, _ = lst('primary', 'syncToken=%s&showDeleted=true&maxResults=5&singleEvents=true' % tok3)
check('F allowed parameters with syncToken (showDeleted, maxResults, singleEvents) are fine', s == 200, (s, d))
s, d, _ = lst('primary', 'syncToken=not-a-token')
check('F2 a garbage syncToken is a 400', s == 400, (s, d))
s, d, _ = lst('altro@example.invalid', 'syncToken=%s' % tok3)
check('F3 a syncToken of another calendar is a 400', s == 400, (s, d))
s, d, _ = lst('primary', 'orderBy=startTime')
check('F4 orderBy=startTime without singleEvents=true is a 400 (as Google)', s == 400, (s, d))

# ------------------------------------------------------------------ 410
gc('POST', '/__mock/gcal/expire_tokens')
s, d, _ = lst('primary', 'syncToken=%s' % tok3)
check('G1 expired syncToken: 410 with reason fullSyncRequired', s == 410 and d['error']['errors'][0]['reason'] == 'fullSyncRequired', (s, d))
s, d, _ = lst('primary', 'syncToken=%s' % tok0)
check('G2 an older token is 410 as well', s == 410, s)
got, tok4, _, _ = full('primary')
r = incr('primary', tok4)
check('G3 after the full sync a new token works again', tok4 and r[0] == 200 and r[1] == [], (tok4, r))

# ------------------------------------------------------------------ etag
a, _ = make('primary', 'ETAG', hour=17)
s, g1, _ = gc('GET', '/calendar/v3/calendars/primary/events/%s' % a)
s, p1, _ = gc('PATCH', '/calendar/v3/calendars/primary/events/%s' % a, {'summary': 'ETAG'})   # same content on purpose
s, g2, h2 = gc('GET', '/calendar/v3/calendars/primary/events/%s' % a)
check('T1 GET returns etag; a PATCH, even with the same content, changes it', g1['etag'] and p1['etag'] != g1['etag'] and g2['etag'] == p1['etag'], (g1.get('etag'), p1.get('etag'), g2.get('etag')))
s, _, _ = gc('GET', '/calendar/v3/calendars/primary/events/%s' % a, headers={'If-None-Match': g2['etag']})
check('T2 If-None-Match with the current etag = 304', s == 304, s)
s, _, _ = gc('PATCH', '/calendar/v3/calendars/primary/events/%s' % a, {'summary': 'x'}, headers={'If-Match': g1['etag']})
check('T3 If-Match with an old etag = 412, nothing written', s == 412 and gc('GET', '/calendar/v3/calendars/primary/events/%s' % a)[1]['summary'] == 'ETAG', s)
s, p3, _ = gc('PATCH', '/calendar/v3/calendars/primary/events/%s' % a, {'summary': 'y'}, headers={'If-Match': g2['etag']})
check('T4 If-Match with the current etag = 200 and a new etag', s == 200 and p3['etag'] != g2['etag'], (s, p3))
_, _, _, its = full('primary')
check('T5 the etag in the list is the one of GET', {i['id']: i['etag'] for i in its}[a] == p3['etag'], '')
s, c1, _ = gc('POST', '/calendar/v3/calendars/primary/events', ev('conId'))
check('T6 insert answers with id and etag', s == 200 and c1.get('etag') and c1.get('id'), c1)

# ------------------------------------------------------------------ move
m1, _ = make('primary', 'DA SPOSTARE', hour=11)
_, tokA, _, _ = full('primary')
_, tokB, _, _ = full('secondo@example.invalid')
s, mv, _ = gc('POST', '/calendar/v3/calendars/primary/events/%s/move?destination=secondo%%40example.invalid' % m1)
check('M1 events.move answers 200 with the event, same id, new etag', s == 200 and mv['id'] == m1 and mv.get('summary') == 'DA SPOSTARE', (s, mv))
rA = incr('primary', tokA); rB = incr('secondo@example.invalid', tokB)
check('M2 source calendar: the event is there as cancelled', rA[0] == 200 and [(i['id'], i['status']) for i in rA[1]] == [(m1, 'cancelled')], rA)
check('M3 destination calendar: the event is there, confirmed, with its content', rB[0] == 200 and [(i['id'], i['status'], i.get('summary')) for i in rB[1]] == [(m1, 'confirmed', 'DA SPOSTARE')], rB)
got, _, _, _ = full('primary'); gotB, _, _, _ = full('secondo@example.invalid')
check('M4 full lists: gone from the source, present in the destination', m1 not in got and m1 in gotB, '')
s, _, _ = gc('POST', '/calendar/v3/calendars/primary/events/%s/move?destination=secondo%%40example.invalid' % m1)
check('M5 moving again from the old calendar is a 404', s == 404, s)
s, _, _ = gc('POST', '/calendar/v3/calendars/secondo%%40example.invalid/events/%s/move' % m1)
check('M6 no destination = 400', s == 400, s)
s, _, _ = gc('POST', '/calendar/v3/calendars/secondo%%40example.invalid/events/%s/move?destination=secondo%%40example.invalid' % m1)
check('M7 destination equal to source = 400', s == 400, s)
check('M8 events.json keeps its old shape (id -> event, no mock fields added)', 'etag' not in gm_events()[m1] and gm_events()[m1].get('summary') == 'DA SPOSTARE', gm_events().get(m1))

# ------------------------------------------------------------------ "Calendar side" commands
x, _ = make('primary', 'LATO CALENDAR', hour=12)
_, tk, _, _ = full('primary')
s, u, _ = gc('POST', '/__mock/gcal/side?op=update&id=%s&summary=Rinominato&start=%sT16:00:00%%2B01:00' % (x, day(3)))
r = incr('primary', tk)
check('S1 side update: content changed (summary, start), new etag, in the incremental list', s == 200 and u['summary'] == 'Rinominato' and [i['id'] for i in r[1]] == [x] and r[1][0]['start']['dateTime'].startswith(day(3) + 'T16:00'), (s, u, r))
tk = r[2]
s, _, _ = gc('POST', '/__mock/gcal/side?op=move&id=%s&to=secondo%%40example.invalid' % x)
r = incr('primary', tk)
check('S2 side move: cancelled in the source calendar, present in the other', s == 200 and [(i['id'], i['status']) for i in r[1]] == [(x, 'cancelled')] and x in full('secondo@example.invalid')[0], (s, r))
s, _, _ = gc('POST', '/__mock/gcal/side?op=delete&id=%s' % x)
_, tkb, _, _ = full('secondo@example.invalid')
y, _ = make('secondo@example.invalid', 'Y', hour=13)
gc('POST', '/__mock/gcal/side?op=delete&id=%s' % y)
rB = incr('secondo@example.invalid', tkb)
check('S3 side delete: gone from events.json, cancelled in the incremental list', s == 200 and x not in gm_events() and [(i['id'], i['status']) for i in rB[1]] == [(y, 'cancelled')], (s, rB))
s, _, _ = gc('POST', '/__mock/gcal/side?op=delete&id=nonesiste')
check('S4 side command on an unknown event = 404, unknown op = 400', s == 404 and gc('POST', '/__mock/gcal/side?op=boh&id=%s' % ids[0])[0] == 400, s)

# ------------------------------------------------------------------ filters of the full list
_, _, _, its = full('primary', extra='&q=nuovo')
check('Q1 q filters the full list by text (case-insensitive)', [i['id'] for i in its] == [new_id], [i.get('summary') for i in its])
_, _, _, its = full('primary', extra='&timeMin=2099-01-01T00:00:00Z')
check('Q2 timeMin in the far future: nothing', its == [], its)
_, _, _, its = full('primary', extra='&orderBy=startTime&singleEvents=true')
st = [i['start']['dateTime'] for i in its]
check('Q3 orderBy=startTime with singleEvents=true is sorted', st == sorted(st) and len(st) > 2, st)

# ------------------------------------------------------------------ watch / stop
t0 = int(time.time() * 1000)
n_events = len(gm_events())
s, w, _ = gc('POST', '/calendar/v3/calendars/primary/events/watch', {'id': 'chan-1', 'type': 'web_hook', 'address': 'https://sito.example.invalid/push', 'token': 'tok-abc', 'params': {'ttl': '3600'}})
check('W1 watch: kind api#channel, id, resourceId, token echoed', s == 200 and w['kind'] == 'api#channel' and w['id'] == 'chan-1' and w['resourceId'] and w['token'] == 'tok-abc', (s, w))
check('W2 expiration is a string of milliseconds, about now + ttl', isinstance(w['expiration'], str) and abs(int(w['expiration']) - (t0 + 3600 * 1000)) < 60000, w.get('expiration'))
s, w2, _ = gc('POST', '/calendar/v3/calendars/primary/events/watch', {'id': 'chan-2', 'type': 'web_hook', 'address': 'https://sito.example.invalid/push'})
check('W3 without ttl the default is one week; no token key when none was given', s == 200 and abs(int(w2['expiration']) - (t0 + 604800 * 1000)) < 60000 and 'token' not in w2, w2)
check('W4 watch does NOT create an event', len(gm_events()) == n_events, (n_events, len(gm_events())))
s, _, _ = gc('POST', '/calendar/v3/calendars/primary/events/watch', {'id': 'chan-1', 'type': 'web_hook', 'address': 'https://sito.example.invalid/push'})
check('W5 a channel id already used = 400', s == 400, s)
s, _, _ = gc('POST', '/calendar/v3/calendars/primary/events/watch', {'id': 'chan-3', 'type': 'web_hook', 'address': 'http://sito.example.invalid/push'})
check('W6 a non-https address = 400', s == 400, s)
s, _, _ = gc('POST', '/calendar/v3/calendars/primary/events/watch', {'type': 'web_hook', 'address': 'https://sito.example.invalid/push'})
check('W7 no channel id = 400', s == 400, s)
s, _, _ = gc('POST', '/calendar/v3/channels/stop', {'id': 'chan-1', 'resourceId': 'sbagliato'})
check('W8 stop with a wrong resourceId = 404, channel still alive', s == 404, s)
s, b, _ = gc('POST', '/calendar/v3/channels/stop', {'id': 'chan-2', 'resourceId': w2['resourceId']})
check('W9 stop = 204 with empty body', s == 204 and b is None, (s, b))
s, _, _ = gc('POST', '/calendar/v3/channels/stop', {'id': 'chan-2', 'resourceId': w2['resourceId']})
check('W10 stopping a stopped channel = 404', s == 404, s)

# ------------------------------------------------------------------ push notification
jx('nohup php -S 127.0.0.1:9099 -t /tmp/mock /tmp/mock/pushsink.php >/tmp/pushsink.log 2>&1 &')
time.sleep(1.5)


def received():
    out = jx('cat /tmp/gmock/push_received.jsonl 2>/dev/null')
    return [json.loads(l) for l in out.splitlines() if l.startswith('{')]


s, p, _ = gc('POST', '/__mock/gcal/push?channel=chan-1&to=' + 'http%3A%2F%2F127.0.0.1%3A9099%2Fnotifica')
rc = received()
h = {k.lower(): v for k, v in (rc[0]['headers'] if rc else {}).items()}
check('P1 first push is state sync, with channel id, resource id, token, message number 1', s == 200 and len(rc) == 1 and rc[0]['method'] == 'POST' and h.get('x-goog-resource-state') == 'sync' and h.get('x-goog-channel-id') == 'chan-1' and h.get('x-goog-resource-id') == w['resourceId'] and h.get('x-goog-channel-token') == 'tok-abc' and h.get('x-goog-message-number') == '1', (s, p, rc))
check('P2 the push also carries resource URI and channel expiration; empty body', 'calendar/v3/calendars/primary/events' in h.get('x-goog-resource-uri', '') and h.get('x-goog-channel-expiration', '').endswith('GMT') and rc[0]['body'] == '', h)
gc('POST', '/__mock/gcal/push?channel=chan-1&to=http%3A%2F%2F127.0.0.1%3A9099%2Fnotifica')
rc = received(); h2 = {k.lower(): v for k, v in rc[1]['headers'].items()} if len(rc) > 1 else {}
check('P3 second push is state exists, message number 2', h2.get('x-goog-resource-state') == 'exists' and h2.get('x-goog-message-number') == '2', h2)
gc('POST', '/__mock/gcal/push?channel=chan-1&state=not_exists&to=http%3A%2F%2F127.0.0.1%3A9099%2Fnotifica')
rc = received()
check('P4 state can be forced (not_exists)', len(rc) == 3 and {k.lower(): v for k, v in rc[2]['headers'].items()}.get('x-goog-resource-state') == 'not_exists', rc[-1:])
s, _, _ = gc('POST', '/__mock/gcal/push?channel=chan-1&state=boh&to=http%3A%2F%2F127.0.0.1%3A9099%2F')
check('P5 invalid state = 400, nothing sent', s == 400 and len(received()) == 3, s)
s, _, _ = gc('POST', '/__mock/gcal/push?channel=chan-2&to=http%3A%2F%2F127.0.0.1%3A9099%2F')
check('P6 a stopped channel gets no push (410), nothing sent', s == 410 and len(received()) == 3, s)
s, w3, _ = gc('POST', '/calendar/v3/calendars/primary/events/watch', {'id': 'chan-4', 'type': 'web_hook', 'address': 'https://sito.example.invalid/push'})
gc('POST', '/__mock/gcal/expire_channel?channel=chan-4')
s, _, _ = gc('POST', '/__mock/gcal/push?channel=chan-4&to=http%3A%2F%2F127.0.0.1%3A9099%2F')
check('P7 an expired channel gets no push (410)', s == 410 and len(received()) == 3, s)
s, w5, _ = gc('POST', '/calendar/v3/calendars/primary/events/watch', {'id': 'chan-5', 'type': 'web_hook', 'address': 'https://sito.example.invalid/push'})
gc('POST', '/__mock/gcal/push?channel=chan-5&to=http%3A%2F%2F127.0.0.1%3A9099%2F')
rc = received()
check('P8 a channel without token sends no X-Goog-Channel-Token header', len(rc) == 4 and 'x-goog-channel-token' not in {k.lower() for k in rc[3]['headers']}, rc[-1:])
s, _, _ = gc('POST', '/__mock/gcal/push?channel=nessuno')
check('P9 unknown channel = 404', s == 404, s)

# ------------------------------------------------------------------ the old calls still behave
s, e1, _ = gc('POST', '/calendar/v3/calendars/primary/events', dict(ev('con id'), id='abcde12345'))
s2, _, _ = gc('POST', '/calendar/v3/calendars/primary/events', dict(ev('doppio'), id='abcde12345'))
s3, _, _ = gc('DELETE', '/calendar/v3/calendars/primary/events/abcde12345')
s4, _, _ = gc('DELETE', '/calendar/v3/calendars/primary/events/abcde12345')
check('O1 client-chosen id: 409 on duplicate, delete 204 then 410 (unchanged)', s == 200 and s2 == 409 and s3 == 204 and s4 == 410, (s, s2, s3, s4))
os.system('true')
secret = jx("grep -rEl 'AIza|ya29|BEGIN PRIVATE|client_secret' /tmp/mock/gcal_side.php /tmp/mock/pushsink.php 2>/dev/null")
check('Z1 no secret-looking string in the new mock files', secret.strip() == '', secret)

print('\nRESULT pass=%d fail=%d' % (RES['pass'], RES['fail']))
sys.exit(1 if RES['fail'] else 0)
