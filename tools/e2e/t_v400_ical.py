# The reader of a calendar connected with a link (IcalReader): runs anywhere with PHP, no site needed.
#   PHP="php" python t_v400_ical.py       (python-dateutil, if installed, checks 600 random repetitions against another implementation)
import datetime as D, json, os, random, shlex, subprocess, sys, time
from zoneinfo import ZoneInfo
H = os.path.dirname(os.path.abspath(__file__)); PHP = shlex.split(os.environ.get('PHP', 'php'))
RM = ZoneInfo('Europe/Rome'); UTC = D.timezone.utc
ok = [0, 0]
def ck(t, c, d=''):
    ok[1] += 1; ok[0] += bool(c)
    if not c: print('FAIL', t, str(d)[:700])
def run(items):
    r = subprocess.run(PHP + [H + '/mock/ical_read.php'], input='\n'.join(json.dumps(i) for i in items) + '\n', capture_output=True, text=True, encoding='utf-8')
    if r.stderr.strip(): print(r.stderr[:500])
    return [json.loads(l) for l in r.stdout.splitlines() if l[:1] == '{']
ts = lambda s, z=RM: int(D.datetime.strptime(s, '%Y-%m-%d %H:%M').replace(tzinfo=z).timestamp())
A, B = ts('2027-01-01 00:00'), ts('2027-12-31 00:00')
cal = lambda *ev, head='': 'BEGIN:VCALENDAR\r\nVERSION:2.0\r\n' + head + ''.join('BEGIN:VEVENT\r\nUID:u%d@x\r\n%s\r\nEND:VEVENT\r\n' % (n, '\r\n'.join(e.split('|'))) for n, e in enumerate(ev)) + 'END:VCALENDAR\r\n'
ONE = 'DTSTART;TZID=Europe/Rome:20270112T100000|DTEND;TZID=Europe/Rome:20270112T110000'
R = lambda *p: [[ts(a), ts(b)] for a, b in p]
D12 = R(('2027-01-12 10:00', '2027-01-12 11:00'))
WEEK = 'DTSTART;TZID=Europe/Rome:20270315T090000|DTEND;TZID=Europe/Rome:20270315T093000|RRULE:FREQ=WEEKLY;COUNT=4'
W4 = [('2027-03-15 09:00', '2027-03-15 09:30'), ('2027-03-22 09:00', '2027-03-22 09:30'), ('2027-03-29 09:00', '2027-03-29 09:30'), ('2027-04-05 09:00', '2027-04-05 09:30')]
same = lambda ics, want, **k: (dict({'ics': ics, 'from': A, 'to': B}, **k), want)
T = {
 'one event': same(cal(ONE), D12),
 'UTC': same(cal('DTSTART:20270112T090000Z|DTEND:20270112T100000Z'), D12),
 'duration': same(cal('DTSTART;TZID=Europe/Rome:20270112T100000|DURATION:PT1H'), D12),
 'marked as free': same(cal(ONE + '|TRANSP:TRANSPARENT'), []),
 'free in Outlook': same(cal(ONE + '|X-MICROSOFT-CDO-BUSYSTATUS:FREE'), []),
 'cancelled': same(cal(ONE + '|STATUS:CANCELLED'), []),
 'tentative keeps busy': same(cal(ONE + '|STATUS:TENTATIVE'), D12),
 'declined by the owner': same(cal(ONE + '|ATTENDEE;CN="A, B: C";PARTSTAT=DECLINED:mailto:Me@example.org', head='X-WR-CALNAME:me@example.org\r\n'), []),
 'declined by someone else': same(cal(ONE + '|ATTENDEE;PARTSTAT=DECLINED:mailto:you@example.org', head='X-WR-CALNAME:me@example.org\r\n'), D12),
 'all day': same(cal('DTSTART;VALUE=DATE:20270112|DTEND;VALUE=DATE:20270114'), R(('2027-01-12 00:00', '2027-01-14 00:00'))),
 'all day, no end': same(cal('DTSTART;VALUE=DATE:20270112'), R(('2027-01-12 00:00', '2027-01-13 00:00'))),
 'all day over the clock change': same(cal('DTSTART;VALUE=DATE:20270328|DTEND;VALUE=DATE:20270329'), R(('2027-03-28 00:00', '2027-03-29 00:00'))),
 'no length': same(cal('DTSTART;TZID=Europe/Rome:20270112T100000'), []),
 'weekly over the clock change stays at 9': same(cal(WEEK), R(*W4)),
 'exception': same(cal(WEEK + '|EXDATE;TZID=Europe/Rome:20270322T090000'), R(W4[0], W4[2], W4[3])),
 'moved occurrence': same(cal(WEEK, ).replace('END:VCALENDAR', 'BEGIN:VEVENT\r\nUID:u0@x\r\nRECURRENCE-ID;TZID=Europe/Rome:20270322T090000\r\nDTSTART;TZID=Europe/Rome:20270323T150000\r\nDTEND;TZID=Europe/Rome:20270323T160000\r\nEND:VEVENT\r\nEND:VCALENDAR'), R(W4[0], ('2027-03-23 15:00', '2027-03-23 16:00'), W4[2], W4[3])),
 'cancelled occurrence': same(cal(WEEK, ).replace('END:VCALENDAR', 'BEGIN:VEVENT\r\nUID:u0@x\r\nRECURRENCE-ID:20270322T080000Z\r\nDTSTART:20270322T080000Z\r\nSTATUS:CANCELLED\r\nEND:VEVENT\r\nEND:VCALENDAR'), R(W4[0], W4[2], W4[3])),
 'until, a day': same(cal('DTSTART;TZID=Europe/Rome:20270315T090000|DTEND;TZID=Europe/Rome:20270315T093000|RRULE:FREQ=WEEKLY;UNTIL=20270329'), R(*W4[:3])),
 'until, an instant': same(cal('DTSTART;TZID=Europe/Rome:20270315T090000|DTEND;TZID=Europe/Rome:20270315T093000|RRULE:FREQ=WEEKLY;UNTIL=20270329T065959Z'), R(*W4[:2])),
 'extra date': same(cal(ONE + '|RDATE;TZID=Europe/Rome:20270113T100000'), R(('2027-01-12 10:00', '2027-01-12 11:00'), ('2027-01-13 10:00', '2027-01-13 11:00'))),
 'last Friday of the month': same(cal('DTSTART;TZID=Europe/Rome:20270129T100000|DTEND;TZID=Europe/Rome:20270129T110000|RRULE:FREQ=MONTHLY;BYDAY=-1FR;COUNT=3'), R(('2027-01-29 10:00', '2027-01-29 11:00'), ('2027-02-26 10:00', '2027-02-26 11:00'), ('2027-03-26 10:00', '2027-03-26 11:00'))),
 'the 31st, in the months that have it': same(cal('DTSTART;TZID=Europe/Rome:20270131T100000|DTEND;TZID=Europe/Rome:20270131T110000|RRULE:FREQ=MONTHLY;COUNT=3'), R(('2027-01-31 10:00', '2027-01-31 11:00'), ('2027-03-31 10:00', '2027-03-31 11:00'), ('2027-05-31 10:00', '2027-05-31 11:00'))),
 'yearly from long ago': same(cal('DTSTART;VALUE=DATE:19800506|DTEND;VALUE=DATE:19800507|RRULE:FREQ=YEARLY'), R(('2027-05-06 00:00', '2027-05-07 00:00'))),
 'overlapping become one': same(cal(ONE, 'DTSTART;TZID=Europe/Rome:20270112T103000|DTEND;TZID=Europe/Rome:20270112T120000'), R(('2027-01-12 10:00', '2027-01-12 12:00'))),
 'Outlook time zone': same(cal('DTSTART;TZID=W. Europe Standard Time:20270112T100000|DTEND;TZID=W. Europe Standard Time:20270112T110000'), D12),
 'long time zone name': same(cal('DTSTART;TZID="/citadel.org/20250101_1/Europe/Rome":20270112T100000|DTEND;TZID="/citadel.org/20250101_1/Europe/Rome":20270112T110000'), D12),
 'no zone: the one of the calendar': same(cal('DTSTART:20270112T040000|DTEND:20270112T050000', head='X-WR-TIMEZONE:America/New_York\r\n'), D12),
 'folded lines, bare newlines, BOM': same('\ufeff' + cal(ONE.replace('Europe/Rome:20270112T100000', 'Europe/Ro\r\n me:20270112T100000')).replace('\r\n', '\n'), D12),
 'an alarm inside does not count': same(cal(ONE + '|BEGIN:VALARM|TRIGGER:-PT10M|DURATION:PT5M|UID:zzz|END:VALARM'), D12),
 'a title that looks like a property': same(cal('SUMMARY:DTSTART:20270601T100000Z STATUS:CANCELLED|' + ONE), D12),
 'bad date is skipped': same(cal('DTSTART:20271399T990000Z|DTEND:20271399T990000Z', ONE), D12),
 'impossible hour is skipped, the rest is read': same(cal('DTSTART:20270112T990000Z|DTEND:20270112T995900Z', ONE), D12),
 'extra date with its own length': same(cal(ONE + '|RDATE;VALUE=PERIOD:20270113T080000Z/20270113T170000Z,20270114T080000Z/PT2H'), R(('2027-01-12 10:00', '2027-01-12 11:00'), ('2027-01-13 09:00', '2027-01-13 18:00'), ('2027-01-14 09:00', '2027-01-14 11:00'))),
 'only busy hours': same('BEGIN:VCALENDAR\r\nBEGIN:VFREEBUSY\r\nFREEBUSY:20270112T090000Z/20270112T100000Z\r\nFREEBUSY;FBTYPE=FREE:20270113T090000Z/PT1H\r\nEND:VFREEBUSY\r\nEND:VCALENDAR', D12),
 'end before the start': same(cal('DTSTART:20270112T090000Z|DTEND:20270112T080000Z'), []),
 'a booking of this site': same(cal(ONE), [], own='u0@x'),
 'outside the window': same(cal('DTSTART:20200112T090000Z|DTEND:20200112T100000Z'), []),
 'long one that started before the window': same(cal('DTSTART;VALUE=DATE:20261220|DTEND;VALUE=DATE:20270107'), R(('2026-12-20 00:00', '2027-01-07 00:00'))),
}
res = run([x[0] for x in T.values()]); ck('the reader answers every time (PHP with mbstring)', len(res) == len(T), len(res))
for (t, (i, want)), r in zip(T.items(), res): ck(t, r.get('busy') == want, (r, want))
bad = run([{'ics': x, 'from': A, 'to': B} for x in ('', '<html>login</html>', 'BEGIN:VCALENDAR\r\nBEGIN:VEVENT', 'BEGIN:VCALENDAR\r\nEND:VCALENDAR')])
ck('not a calendar', [b.get('err') for b in bad] == ['notical'] * 3 + [None] and bad[3]['busy'] == [], bad)
r = run([{'ics': cal(ONE + '|RRULE:FREQ=HOURLY;COUNT=5'), 'from': A, 'to': B}, {'ics': cal(ONE + '|RRULE:FREQ=YEARLY;BYWEEKNO=20'), 'from': A, 'to': B}, {'ics': cal(ONE + '|RRULE:FREQ=MONTHLY;BYMONTHDAY=31;BYMONTH=2;COUNT=9'), 'from': A, 'to': B}])
ck('a repetition not known is declared, the first date stays', all(x['skipped'] == 1 and x['busy'] == D12 for x in r[:2]), r); ck('a rule that never matches ends', r[2]['busy'] == D12 and r[2]['ms'] < 9000, r[2])
r = run([{'ics': cal(WEEK).replace('END:VCALENDAR', 'BEGIN:VEVENT\r\nUID:u0@x\r\nRECURRENCE-ID;RANGE=THISANDFUTURE;TZID=Europe/Rome:20270322T090000\r\nDTSTART;TZID=Europe/Rome:20270322T150000\r\nDTEND;TZID=Europe/Rome:20270322T160000\r\nEND:VEVENT\r\nEND:VCALENDAR'), 'from': A, 'to': B}, {'ics': cal('DTSTART:20271399T990000Z', ONE), 'from': A, 'to': B}])
ck('what is not read completely is declared', [x['skipped'] for x in r] == [1, 1], r)
big = run([{'ics': cal(*(['DTSTART:20100101T090000Z|DTEND:20100101T100000Z|RRULE:FREQ=DAILY'] * 3000)), 'from': A, 'to': B, 'sec': 1}, {'ics': cal(*['DTSTART:2020%02d%02dT090000Z|DTEND:20200101T100000Z' % (1 + i % 12, 1 + i % 28) for i in range(20000)]), 'from': A, 'to': B}])
ck('too long to read: stops by itself', big[0].get('err') == 'toobig' and big[0]['ms'] < 2500, big[0]); ck('20000 old events are fast', big[1].get('events') == 20000 and big[1]['ms'] < 4000, big[1].get('ms'))
r = run([{'ics': cal(*['DTSTART:2020%02d%02dT090000Z|DTEND:2020%02d%02dT100000Z|ATTENDEE;CN=a;PARTSTAT=DECLINED:mailto:a%d@x.it' % (1 + i % 12, 1 + i % 28, 1 + i % 12, 1 + i % 28, i) for i in range(60000)]), 'from': A, 'to': B},
         {'ics': cal('A;B=' + ',' * 60 + ';:') .replace('DTSTART', 'X') + '', 'from': A, 'to': B}, {'ics': 'BEGIN:VCALENDAR\r\n' + ('UID;B=' + ',' * 40 + ';:\r\n') * 20000 + 'END:VCALENDAR', 'from': A, 'to': B},
         {'ics': cal('DTSTART:20270101T100000Z|DURATION:PT1H|RRULE:FREQ=MONTHLY;COUNT=20000;BYDAY=' + ','.join(['MO'] * 20000)), 'from': A, 'to': B}])
ck('years of history: little memory', r[0].get('events') == 60000 and r[0]['mb'] < 40, (r[0].get('mb'), r[0].get('err'))); ck('hostile lines cost nothing', all(x['ms'] < 3000 for x in r[1:]), [x['ms'] for x in r])
try:
    from dateutil.rrule import rrulestr
    rnd = random.Random(400); W = ['MO', 'TU', 'WE', 'TH', 'FR', 'SA', 'SU']; items, want, rules = [], [], []
    for _ in range(600):
        s = D.datetime(rnd.choice([2019, 2024, 2026, 2027]), rnd.randint(1, 12), rnd.randint(1, 28), rnd.randint(4, 22), rnd.choice([0, 30])); f = rnd.choice(['DAILY', 'WEEKLY', 'MONTHLY', 'YEARLY']); p = ['FREQ=' + f]
        if rnd.random() < .5: p.append('INTERVAL=%d' % rnd.randint(1, 4))
        if f == 'WEEKLY' and rnd.random() < .7: p.append('BYDAY=' + ','.join(rnd.sample(W, rnd.randint(1, 4))))
        if f == 'WEEKLY' and rnd.random() < .3: p.append('WKST=' + rnd.choice(['SU', 'MO']))
        if f == 'DAILY' and rnd.random() < .3: p.append('BYDAY=MO,TU,WE,TH,FR')
        if f == 'MONTHLY': p += rnd.choice([[], ['BYDAY=%d%s' % (rnd.choice([1, 2, 3, 4, -1, -2]), rnd.choice(W))], ['BYMONTHDAY=' + ','.join(map(str, rnd.sample([1, 5, 15, 29, 31, -1, -3], 2)))], ['BYDAY=MO,TU,WE,TH,FR', 'BYSETPOS=' + rnd.choice(['1', '-1', '2'])]])
        if f == 'YEARLY': p += rnd.choice([[], ['BYMONTH=%d' % rnd.randint(1, 12)], ['BYMONTH=%d' % rnd.randint(1, 12), 'BYDAY=%d%s' % (rnd.choice([1, 2, -1]), rnd.choice(W))]])
        z = rnd.random()
        if z < .35: p.append('COUNT=%d' % rnd.randint(1, 60))
        elif z < .6: p.append('UNTIL=' + (s + D.timedelta(days=rnd.randint(1, 1500))).strftime('%Y%m%dT235900'))
        rule = ';'.join(p); a, b = D.datetime(2027, 1, 1), D.datetime(2027, 12, 31); cnt = 'COUNT' in rule
        occ = list(rrulestr(rule, dtstart=s).between(a - D.timedelta(days=1), b, inc=True)); first_in = next(iter(rrulestr(rule, dtstart=s)), None) == s
        if not first_in:
            if cnt: continue        # dateutil does not count a first date that is not of the rule; the RFC leaves it open
            occ = sorted(set(occ + ([s] if a <= s < b else [])))
        e = [[int(o.replace(tzinfo=RM).timestamp()), int(o.replace(tzinfo=RM).timestamp()) + 1800] for o in occ if a <= o < b]
        items.append({'ics': cal('DTSTART;TZID=Europe/Rome:%s|DURATION:PT30M|RRULE:%s' % (s.strftime('%Y%m%dT%H%M%S'), rule)), 'from': A, 'to': B}); want.append(e); rules.append((str(s), rule))
    res = run(items); bad = [(u, len(w), len(r['busy']), [x for x in r['busy'] if x not in w][:2], [x for x in w if x not in r['busy']][:2]) for r, w, u in zip(res, want, rules) if r.get('busy') != w]
    ck('%d random repetitions, same dates as dateutil' % len(items), len(res) == len(items) and not bad, (len(bad), bad[:4]))
except ImportError: print('dateutil not installed: random repetitions not compared')
print('ICAL reader %d/%d' % tuple(ok)); sys.exit(ok[0] != ok[1])
