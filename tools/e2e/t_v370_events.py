"""0.37.0 E3: the typed events of the core, Capabilities, Labels, the Licence interface and the registry of the builder elements.
A test plugin of the group `webgbooking` (mock/probe, never shipped) logs every event to /tmp/wgb_probe.log and acts as
/tmp/wgb_probe.cfg says. Nothing is visible while no package is installed or while the probe is neutral.
  python t_v370_events.py <port> <prefix>      (run after redeploy.sh)"""
import sys, os, json, zipfile, io, subprocess, time, datetime
from wgbtest import *

HERE = os.path.dirname(os.path.abspath(__file__))
YT = '/var/www/html/plugins/system/webgbooking/yootheme'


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


def log_clear():
    jx('rm -f /tmp/wgb_probe.log; touch /tmp/wgb_probe.log; chmod 666 /tmp/wgb_probe.log')


def log_read():
    out = jx('cat /tmp/wgb_probe.log 2>/dev/null')
    return [json.loads(l) for l in out.splitlines() if l.strip().startswith('{')]


def names(entries):
    return [e['e'] for e in entries]


def unit(op, arg=None, lang='it-IT'):
    out = jx("php /tmp/mock/events_unit.php %s '%s' %s" % (op, json.dumps(arg if arg is not None else None), lang)).strip().splitlines()
    for l in reversed(out):
        try:
            return json.loads(l)
        except Exception:
            continue
    return {'raw': out[-3:] if out else ''}


def probe_enable(on):
    sql("UPDATE joom_extensions SET enabled=%d WHERE element='probe' AND folder='webgbooking'" % (1 if on else 0))


def cfg_page(name):
    c = page_cfg(name)
    c.pop('form', None)
    c.pop('ev', None)
    return c


reset_env()
# --- install the probe (a plugin of the group webgbooking), disabled at first
sh(['docker', 'exec', '-i', J, 'sh', '-c', 'cat > /tmp/probe.zip'], inp=build_probe())
jx('cd /var/www/html && php cli/joomla.php extension:install --path=/tmp/probe.zip 2>&1 | tail -1')
check('E0 the probe is installed as a plugin of the group webgbooking', sql("SELECT COUNT(*) FROM joom_extensions WHERE element='probe' AND folder='webgbooking' AND type='plugin'") == '1')
probe_enable(False)
cfg_set({})
log_clear()
D = day(9)
while datetime.date.fromisoformat(D).weekday() >= 5:
    D = (datetime.date.fromisoformat(D) + datetime.timedelta(days=1)).isoformat()
M1, M2 = day(1), day(20)

# ------------------------------------------------------------------ A. no package, no change
base_month = month('', M1, M2)
base_cfg = cfg_page('def')
check('A1 no package listening: the month has slots and the widget has no "steps" key', bool(base_month) and 'steps' not in base_cfg, list(base_cfg)[:5])
check('A2 no package: nothing is logged (the probe is off)', log_read() == [])
u = unit('caps')
check('A3 no package: no capability, no pack off, limits one operator / one location / no resource', u.get('all') == [] and u.get('off') == [] and u.get('declared') == [] and u.get('limits') == {'operators': 1, 'locations': 1, 'resources': 0}, u)
u = unit('licence', 'studio')
check('A4 no licence plugin: the state is unknown, the package is off, public booking continues', u.get('state') == 'unknown' and u.get('on') is False and u.get('readOnly') is True and u.get('public') is True, u)
u = unit('elements')
CORE_EL = ['wgb_booking', 'wgb_first', 'wgb_services']      # 0.39.0: the first free day and the list of services are of the core too
check('A5 no package: only the elements of the core are registered, each from its own file', isinstance(u, list) and [e.get('name') for e in u] == CORE_EL and all(e.get('active') is True and e.get('exists') is True and e.get('pack') == '' for e in u), u)
u = unit('menu')
check('A6 no package: no menu entry and nothing drawn', u.get('items') == [] and u.get('html') == '', u)

# ------------------------------------------------------------------ B. the probe listens, neutral
probe_enable(True)
log_clear()
cfg_set({})
neutral_month = month('', M1, M2)
check('B1 a neutral package changes nothing: same month of slots', neutral_month == base_month and bool(neutral_month))
l = log_read()
check('B2 Candidates and SlotsFilter were dispatched for the days scanned (candidate key "site")', 'onWebgbookingCandidates' in names(l) and 'onWebgbookingSlotsFilter' in names(l) and all(e['keys'] == ['site'] for e in l if e['e'] == 'onWebgbookingCandidates'), l[:3])
sh(['docker', 'exec', J, 'php', '/tmp/mock/render_el.php', '/tmp/mock/configs.json'])
jx('chmod -R a+rX /var/www/html/wgbtest')
neutral_cfg = cfg_page('def')
check('B3 a neutral package changes nothing: the widget configuration is the same (no "steps" key)', neutral_cfg == base_cfg, set(neutral_cfg) ^ set(base_cfg))
check('B3b StepList was dispatched with the three steps of the flow', any(e['e'] == 'onWebgbookingStepList' and e['ids'] == ['day', 'time', 'details'] for e in log_read()))
u = unit('event_rules')
check('B4 event contracts: candidates only removed or reordered, slots never invented, columns allow-listed, first refusal stays, steps validated, elements validated, origin defaults to web, getBooking is a copy',
      u.get('cands') == ['b'] and u.get('cands_same') is True and u.get('slots') == {'site': ['09:30']} and u.get('before') == [{'operator_id': 12}, True, 'first']
      and u.get('steps') == ['time'] and u.get('steps_keep') == ['day'] and u.get('elements') == ['wgb_ok'] and u.get('origin') == ['web', 5], u)
u = unit('external')
check('B5 ExternalChange: only a known decision counts', u.get('before') is None and u.get('after') == 'review' and u.get('name') == 'onWebgbookingExternalChange', u)

# ------------------------------------------------------------------ C. SlotsFilter / Candidates act
cfg_set({'remove_slots': ['10:00']})
m = month('', M1, M2)
check('C1 a package removes the 10:00 slot: gone from every day, others stay', bool(m) and all('10:00' not in v for v in m.values()) and any('09:00' in v for v in m.values()), list(m.items())[:1])
r = book('def', D, '10:00', email='removed@example.invalid')
check('C2 the same filter applies when the booking arrives (slot refused, nothing stored)', r.get('ok') is False and sql("SELECT COUNT(*) FROM joom_webgbooking_bookings WHERE customer_email='removed@example.invalid'") == '0', r)
cfg_set({'invent_slot': True})
m = month('', M1, M2)
check('C3 a package cannot invent a slot', all('03:33' not in v for v in m.values()) and m == base_month)
cfg_set({'drop_candidates': True})
m = month('', M1, M2)
check('C4 a package that removes the candidate leaves no slots', m == {} or m == [], m)
cfg_set({})

# ------------------------------------------------------------------ D. BeforeBook
jx('rm -f /tmp/mail/*.eml')
cfg_set({'refuse': 'Posti riservati ai pazienti del pacchetto.'})
log_clear()
r = book('def', D, '09:00', email='refused@example.invalid')
check('D1 a package refuses: the visitor gets its message, nothing stored, no email', r.get('ok') is False and r.get('message') == 'Posti riservati ai pazienti del pacchetto.' and sql("SELECT COUNT(*) FROM joom_webgbooking_bookings WHERE customer_email='refused@example.invalid'") == '0' and not mails(), r)
check('D1b BeforeBook was dispatched with date, time and the customer', any(e['e'] == 'onWebgbookingBeforeBook' and e['date'] == D and e['time'] == '09:00' and e['email'] == 'refused@example.invalid' for e in log_read()))
cfg_set({})
r = book('def', D, '09:00', email='after-refusal@example.invalid')
check('D2 once the package stops refusing, the same slot books fine', r.get('ok') is True, r)
added = False
if sql("SELECT COUNT(*) FROM information_schema.COLUMNS WHERE TABLE_SCHEMA='joomla' AND TABLE_NAME='joom_webgbooking_bookings' AND COLUMN_NAME='sync_state'") == '0':
    sql('ALTER TABLE joom_webgbooking_bookings ADD sync_state VARCHAR(10) NULL')
    added = True
cfg_set({'set_sync_state': 'review'})
r = book('def', D, '09:30', email='sync@example.invalid')
st = sql("SELECT sync_state FROM joom_webgbooking_bookings WHERE customer_email='sync@example.invalid'")
check('D3 a package fills sync_state; a column outside the allow-list ("evil") is ignored and the booking works', r.get('ok') is True and st == 'review', (r, st))
if added:
    cfg_set({})
    sql('ALTER TABLE joom_webgbooking_bookings DROP COLUMN sync_state')
    cfg_set({'set_sync_state': 'review'})
    r = book('def', D, '10:00', email='nocol@example.invalid')
    check('D4 the column is missing in the table (older schema): it is skipped, the booking still works', r.get('ok') is True, r)
cfg_set({})

# ------------------------------------------------------------------ E. After* events
log_clear()
r = book('def', D, '11:00', email='after@example.invalid', name='Dopo')
bid = last_id()
l = [e for e in log_read() if e['e'] == 'onWebgbookingAfterBook']
check('E1 AfterBook: once, with the stored booking (id, confirmed) and origin web', len(l) == 1 and l[0]['id'] == bid and l[0]['status'] == 'confirmed' and l[0]['origin'] == 'web', l)
tok = sql('SELECT manage_token FROM joom_webgbooking_bookings WHERE id=%d' % bid)
rs = Sess()
log_clear()
x = json.loads(rs.post(AJAX + '&action=reschedule', {'action': 'reschedule', 'token': tok, 'date': D, 'time': '12:00'}))
l = [e for e in log_read() if e['e'] == 'onWebgbookingAfterReschedule']
check('E2 AfterReschedule: previous date and time, new date and time, origin web', x.get('ok') is True and len(l) == 1 and l[0]['prev'] == '%s 11:00' % D and l[0]['date'].startswith(D + ' 12:00'), (x, l))
log_clear()
cs = Sess()
page = cs.post(BASE + '/index.php?option=com_ajax&group=system&plugin=webgbooking&format=html&action=cancel&token=' + tok, {'token': tok})
l = [e for e in log_read() if e['e'] == 'onWebgbookingAfterCancel']
check('E3 AfterCancel by the customer: origin web, previous status confirmed, status cancelled', len(l) == 1 and l[0]['id'] == bid and l[0]['prev'] == 'confirmed' and l[0]['status'] == 'cancelled' and l[0]['origin'] == 'web', (l, page[:100]))
r = book('def', D, '14:00', email='adm@example.invalid')
aid = last_id()
log_clear()
unit('engine', {'m': 'adminCancelBooking', 'id': aid})
l = [e for e in log_read() if e['e'] == 'onWebgbookingAfterCancel']
check('E4 AfterCancel by the staff: origin staff', len(l) == 1 and l[0]['id'] == aid and l[0]['origin'] == 'staff', l)
r = book('def', D, '15:00', email='pend@example.invalid')
pid = last_id()
sql("UPDATE joom_webgbooking_bookings SET status='pending' WHERE id=%d" % pid)
log_clear()
unit('engine', {'m': 'adminConfirmBooking', 'id': pid})
l = [e for e in log_read() if e['e'] == 'onWebgbookingAfterStatusChange']
check('E5 StatusChange on "Confirm and tell the customer": pending -> confirmed, origin staff', len(l) == 1 and l[0]['id'] == pid and l[0]['prev'] == 'pending' and l[0]['status'] == 'confirmed' and l[0]['origin'] == 'staff', l)
log_clear()
u = unit('status_changed', {'ids': [pid], 'status': 'completed'})
l = [e for e in log_read() if e['e'] == 'onWebgbookingAfterStatusChange']
check('E6 StatusChange from the admin list (completed): confirmed -> completed, origin staff', u.get('n') == 1 and len(l) == 1 and l[0]['prev'] == 'confirmed' and l[0]['status'] == 'completed' and l[0]['origin'] == 'staff', (u, l))
log_clear()
u = unit('status_changed', {'ids': [pid], 'status': 'completed'})
check('E6b the same status again: no event (nothing changed)', not [e for e in log_read() if e['e'] == 'onWebgbookingAfterStatusChange'])

# paid event: AfterBook with the held booking, then StatusChange when the money arrives
sys.path.insert(0, HERE)
from t_pay_lib import *
import t_pay_lib
fresh()
cfg_set({})
log_clear()
r, b1 = start_paid('paid30', 11, '10:00', 'pay@example.invalid', name='Pagante')
l = [e for e in log_read() if e['e'] == 'onWebgbookingAfterBook']
check('E7 paid event: AfterBook with the held booking (awaiting_payment)', r.get('ok') is True and len(l) == 1 and l[0]['status'] == 'awaiting_payment', (r, l))
sid = dbrow(b1)['stripe_session_id']
log_clear()
pay_in_mock(sid)
ev = event('checkout.session.completed', sid)
webhook(ev)
l = [e for e in log_read() if e['e'] == 'onWebgbookingAfterStatusChange']
check('E8 payment arrives: StatusChange awaiting_payment -> confirmed (origin web)', dbrow(b1)['status'] == 'confirmed' and len(l) == 1 and l[0]['prev'] == 'awaiting_payment' and l[0]['status'] == 'confirmed', (dbrow(b1), l))
r, b2 = start_paid('paid30', 11, '11:00', 'expire@example.invalid', name='Scade')
sql("UPDATE joom_webgbooking_bookings SET hold_until=DATE_SUB(UTC_TIMESTAMP(), INTERVAL 5 MINUTE) WHERE id=%d" % b2)
log_clear()
unit('engine', {'m': 'expireHolds'})
l = [e for e in log_read() if e['e'] == 'onWebgbookingAfterStatusChange']
check('E9 a hold that lapses: StatusChange awaiting_payment -> expired', dbrow(b2)['status'] == 'expired' and len(l) == 1 and l[0]['prev'] == 'awaiting_payment' and l[0]['status'] == 'expired', (dbrow(b2), l))

# a package that throws never breaks the booking
reset_env()
# a log left by a CLI run (root) is not writable by the web user: start from none, as on a clean site
jx('rm -f /var/www/html/administrator/logs/webgbooking.php')
cfg_set({'throw_after': True})
r = book('def', D, '16:00', email='throws@example.invalid')
check('E10 a package that throws in an After event: the booking still works and is stored', r.get('ok') is True and sql("SELECT COUNT(*) FROM joom_webgbooking_bookings WHERE customer_email='throws@example.invalid'") == '1', r)
lg = jx("cat /var/www/html/administrator/logs/webgbooking.php 2>/dev/null; cat /var/www/html/logs/webgbooking.php 2>/dev/null")
check('E10b the failure is in the log with the event name and the class of the exception, not its message, and no data of the customer', 'listener of a package failed in onWebgbookingAfterBook: RuntimeException' in lg and 'probe misbehaves' not in lg and 'throws@example.invalid' not in lg and 'Mario' not in lg, lg[-300:])
cfg_set({})

# ------------------------------------------------------------------ F. StepList
cfg_set({'steps': True})
sh(['docker', 'exec', J, 'php', '/tmp/mock/render_el.php', '/tmp/mock/configs.json'])
jx('chmod -R a+rX /var/www/html/wgbtest')
c = cfg_page('def')
check('F1 a package adds a step: the widget configuration carries the list (day, time, details, operator)', [s['id'] for s in c.get('steps', [])] == ['day', 'time', 'details', 'operator'], c.get('steps'))
cfg_set({})
sh(['docker', 'exec', J, 'php', '/tmp/mock/render_el.php', '/tmp/mock/configs.json'])
jx('chmod -R a+rX /var/www/html/wgbtest')
check('F2 and when the package stops, the configuration is again the old one', cfg_page('def') == base_cfg)

# ------------------------------------------------------------------ G. AdminMenu
cfg_set({'menu': True})
u = unit('menu')
check('G1 a package adds a menu entry (an address outside the component is dropped); the words follow the sector', len(u.get('items', [])) == 1 and u['items'][0]['link'].startswith('index.php?option=com_webgbooking') and 'Agenda Fornitori' in u.get('html', '') and 'evil' not in u.get('html', ''), u)
cfg_set({})

# ------------------------------------------------------------------ H. Licence, Capabilities
V = lambda p, **k: dict({'state': 'valid', 'pack': p, 'domain': 'x.test', 'expires': 4102444800, 'checked_at': 1796000000}, **k)
cfg_set({'caps': {'studio': ['operators.multi', 'resources', 'Bad Cap'], 'clinica': ['waitlist']},
         'licence': {'studio': V('studio'), 'clinica': {'state': 'expired', 'pack': 'clinica', 'expires': 1793000000}}})
u = unit('caps')
check('H1 capabilities: only those of a package with a valid licence are on (studio yes, clinica expired no), bad names dropped, the pack off is listed', u.get('all') == ['operators.multi', 'resources'] and u.get('off') == ['clinica'] and u.get('declared', {}).get('clinica') == ['waitlist'] and u.get('limits') == {'operators': None, 'locations': 1, 'resources': None}, u)
for state, expect in [('grace', 'expired'), ('expired', 'expired'), ('unknown', 'unknown'), ('banana', 'unknown')]:
    cfg_set({'licence': {'studio': {'state': state, 'pack': 'studio', 'grace_until': '2099-01-01'}}})
    u = unit('licence', 'studio')
    check('H2 state %s is %s and the package is off (no grace, grace_until ignored)' % (state, expect), u.get('state') == expect and u.get('on') is False and 'grace_until' not in u, u)
cfg_set({'licence': {'studio': V('studio', pack='clinica')}})
check('H3 an answer for another package is unknown', unit('licence', 'studio').get('state') == 'unknown')
cfg_set({'licence': {'studio': V('studio', expires=1577836800)}})
check('H4 "valid" with an expiry date already past is expired', unit('licence', 'studio').get('state') == 'expired')
cfg_set({'licence': {'studio': 'rubbish'}})
check('H5 a malformed answer is unknown', unit('licence', 'studio').get('state') == 'unknown')
cfg_set({'licence': {'studio': V('studio')}})
u = unit('licence', 'studio')
check('H6 valid: on, not read only; public booking keeps going also when off', u.get('state') == 'valid' and u.get('on') is True and u.get('readOnly') is False and u.get('public') is True, u)
check('H7 a pack name that is not valid is unknown', unit('licence', 'Bad Pack!').get('state') == 'unknown')
u = unit('normalise', {'pack': 'studio', 'raw': {'state': 'valid', 'expires': 1796000000}, 'now': 1797000000})
check('H8 normalise is pure: a valid state whose expires (Unix seconds) is before "now" is expired', u.get('state') == 'expired' and u.get('expires') == 1796000000, u)
u = unit('normalise', {'pack': 'studio', 'raw': {'state': 'valid', 'expires': None, 'checked_at': 1796000000}, 'now': 1797000000})
check('H9 expires null stays valid', u.get('state') == 'valid' and u.get('expires') is None and u.get('checked_at') == 1796000000, u)
u = unit('normalise', {'pack': 'studio', 'raw': {'state': 'valid', 'expires': '2020-01-01', 'checked_at': 0}, 'now': 1797000000})
check('H10 a string (or 0) in expires / checked_at is ignored (null), the state is not touched by it', u.get('state') == 'valid' and u.get('expires') is None and u.get('checked_at') is None, u)
u = unit('normalise', {'pack': 'studio', 'raw': {'state': 'valid', 'expires': 1797000000}, 'now': 1797000000})
check('H11 expires equal to now is still valid (expired means expires < now)', u.get('state') == 'valid', u)

# ------------------------------------------------------------------ I. builder elements registry
pk = '/tmp/el_ops.php'
jx("printf '%s' '<?php return [\"name\"=>\"wgb_operators\"];' > " + pk)
cfg_set({'elements': {'studio': {'wgb_operators': pk, 'wgb_booking': '/etc/passwd'}}, 'licence': {'studio': V('studio')}})
u = unit('elements')
check('I1 a package with a valid licence registers its element from its own path; it cannot take the place of wgb_booking', [e.get('name') for e in u] == CORE_EL + ['wgb_operators'] and u[-1]['path'] == pk and u[-1]['active'] is True and u[0]['path'].endswith('elements/booking/element.php'), u)
cfg_set({'elements': {'studio': {'wgb_operators': pk}}, 'licence': {'studio': {'state': 'expired', 'pack': 'studio'}}})
u = unit('elements')
ph = u[-1] if len(u) > len(CORE_EL) else {}
check('I2 licence off: a placeholder with the SAME type name takes its place (file in the Joomla cache), prints nothing, the core element stays', [e.get('name') for e in u] == CORE_EL + ['wgb_operators'] and ph.get('active') is False and ph.get('cfg_name') == 'wgb_operators' and ph.get('tpl_exists') is True and ph.get('render') == '' and '/webgbooking/placeholder_wgb_operators.php' in ph.get('path', ''), u)
cfg_set({'elements': {'studio': {'wgb_operators': pk}}})
check('I3 licence unknown (no answer): placeholder too', unit('elements')[-1].get('active') is False)

# ------------------------------------------------------------------ J. Labels
cfg_set({})
u = unit('labels')
check('J1 default sector generic: Fornitore / Cliente / Sede / Risorsa / Servizio, singular and plural', u.get('sector') == 'generic' and u.get('op') == 'Fornitore|Fornitori|Cliente|Clienti|Sede|Sedi|Risorsa|Risorse|Servizio|Servizi' and u.get('agenda') == 'Agenda %operators%'.replace('%operators%', 'Fornitori'), u)
u = unit('labels', None, 'en-GB')
check('J2 English generic', u.get('op') == 'Provider|Providers|Customer|Customers|Location|Locations|Resource|Resources|Service|Services', u)
for sec, expect in [('clinic', 'Medico|Medici|Paziente|Pazienti|Sede|Sedi|Ambulatorio|Ambulatori|Prestazione|Prestazioni'), ('barber', 'Barbiere|Barbieri|Cliente|Clienti|Negozio|Negozi|Poltrona|Poltrone|Servizio|Servizi'), ('courses', 'Insegnante|Insegnanti|Partecipante|Partecipanti|Sede|Sedi|Sala|Sale|Lezione|Lezioni')]:
    opt_set('sector', sec)
    u = unit('labels')
    check('J3 sector %s' % sec, u.get('sector') == sec and u.get('op') == expect, u)
opt_set('sector', 'custom')
opt_set('label_operator', 'Dottore')
opt_set('label_operators', 'Dottori')
u = unit('labels')
check('J4 custom sector: the names from the Options, the missing ones fall back to generic', u.get('op', '').startswith('Dottore|Dottori|Cliente|Clienti'), u)
opt_set('sector', 'nonsense')
check('J5 an unknown sector is generic', unit('labels').get('sector') == 'generic')
opt_set('sector', 'generic')
sql("UPDATE joom_extensions SET params=JSON_REMOVE(params,'$.sector','$.label_operator','$.label_operators') WHERE %s" % OPTIONS_ROW)
log_clear()
cfg_set({})
probe_enable(False)
month('', M1, M2)
check('J6 with the probe off again nothing is logged and the month still answers', log_read() == [])
print('RESULT pass=%d fail=%d' % (RES['pass'], RES['fail']))
