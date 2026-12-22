"""0.38.0 S1-11, the words of the sector (Labels) in the panel, the emails list and the booking page, read from the real output:
  A  generic (the default, and when the option is rubbish): the words of today, no placeholder shows
  B  clinic, courses, barber: the words change in the panel (detail, list of emails, event type link), nothing else
  C  custom: the five words typed in the options, hostile ones escaped, a "%" in a word cannot break a text (HIST sprintf)
  D  the email to the customer is identical in every sector (the fixed texts carry no placeholder for the default templates)
  E  no placeholder is left in any page, no PHP error
  python t_v380_labels.py <port> <prefix>      (run after redeploy.sh; WGB_E2E_ADMIN_PASS must be set)"""
import sys, os, re, json, html
from t_admin_lib import *

P = BASE + '/administrator/index.php?option=com_webgbooking'
reset_env()
D1 = day(3)
r = book('hour', D1, '09:00', name='Paola Verdi', email='paola@example.invalid', phone='+39 333 111 2222')
check('S0 a booking to look at', r.get('ok') is True, r)
bid = last_id()
adm = admin_login()
err0 = int(jx("grep -c -E 'PHP (Fatal|Parse|Warning|Notice|Deprecated)' /var/log/apache2/error.log 2>/dev/null || echo 0").strip().splitlines()[-1] or 0)
PH = re.compile(r'%(operator|customer|location|resource|service)s?(_l)?%')


def pages(lang='en-GB'):
    return {
        'detail': adm.get(P + '&view=booking&id=%d&lang=%s' % (bid, lang)),
        'emails': adm.get(P + '&view=emails&lang=' + lang),
        'types': adm.get(P + '&view=eventtypes&lang=' + lang),
    }


def h3_customer(h):
    m = re.search(r'<h3 id="wgb-bk-h-customer">(.*?)</h3>', h, re.S)
    return html.unescape(m.group(1)).strip() if m else None


def txt(h):
    return re.sub(r'\s+', ' ', re.sub('<[^>]+>', ' ', h))


# ---------------------------------------------------------------- A generic and rubbish
opt_set('sector', 'generic')
pg = pages()
check('A1 generic: the detail heading is "Customer" and the list of emails says "To the customer"', h3_customer(pg['detail']) == 'Customer' and 'To the customer' in txt(pg['emails']), (h3_customer(pg['detail']),))
generic_all = {k: PH.findall(v) for k, v in pg.items()}
check('A2 generic: no placeholder shows in any page', not any(generic_all.values()), generic_all)
opt_set('sector', 'nonsense')
pg2 = pages()
check('A3 an unknown sector in the options is the generic one', h3_customer(pg2['detail']) == 'Customer' and 'To the customer' in txt(pg2['emails']))
opt_set('sector', "x'; DROP TABLE joom_users;--")
pg2 = pages()
check('A4 an hostile sector value is the generic one and nothing happens', h3_customer(pg2['detail']) == 'Customer' and sql('SELECT COUNT(*) FROM joom_users') != '0')

# ---------------------------------------------------------------- B presets
opt_set('sector', 'clinic')
pg = pages()
check('B1 clinic: "Patient" in the detail heading, "To the patient" in the emails list', h3_customer(pg['detail']) == 'Patient' and 'To the patient' in txt(pg['emails']), (h3_customer(pg['detail']),))
check('B2 clinic: no placeholder shows, no raw %', not any(PH.findall(v) for v in pg.values()))
check('B3 clinic: the booking itself is the same (the name of the person is still there)', 'Paola Verdi' in pg['detail'], '')
opt_set('sector', 'courses')
pg = pages()
check('B4 courses: "Student"', h3_customer(pg['detail']) == 'Student' and 'To the student' in txt(pg['emails']), h3_customer(pg['detail']))
opt_set('sector', 'barber')
pg = pages()
check('B5 barber: "Customer" like generic (the barber says customer)', h3_customer(pg['detail']) == 'Customer')
opt_page = adm.get(BASE + '/administrator/index.php?option=com_config&view=component&component=com_webgbooking')
check('B6 the options page has the sector choice and the five custom words', 'name="jform[sector]"' in opt_page and 'name="jform[label_operator]"' in opt_page and 'name="jform[label_customers]"' in opt_page)

# ---------------------------------------------------------------- C custom
opt_set('sector', 'custom')
opt_set('label_customer', 'Ospite')
opt_set('label_customers', 'Ospiti')
pg = pages()
check('C1 custom: the word typed in the options is used', h3_customer(pg['detail']) == 'Ospite' and 'To the ospite' in txt(pg['emails']), (h3_customer(pg['detail']),))
opt_set('label_customer', '<script>alert(1)</script>')
pg = pages()
check('C2 a word with HTML is escaped everywhere', '<script>alert(1)' not in pg['detail'] and '<script>alert(1)' not in pg['emails'] and ('script' not in (h3_customer(pg['detail']) or '') or '&lt;script&gt;' in pg['detail']), (h3_customer(pg['detail']), [m.start() for m in re.finditer('alert', pg['detail'])][:3], pg['detail'][pg['detail'].find('wgb-bk-h-customer')-20:][:200]))
opt_set('label_customer', '100% %s %d Paziente')
pg = pages()
check('C3 a word with % and sprintf letters does not break the page: the % are dropped on purpose, the rest shows', 'Fatal error' not in pg['detail'] and 'ValueError' not in pg['detail'] and h3_customer(pg['detail']) == '100 s d Paziente', h3_customer(pg['detail']))
opt_set('label_customer', '%operator% %customer%')
pg = pages()
check('C4 a word that is itself a placeholder does not loop or show raw placeholders as a crash', 'Fatal error' not in pg['detail'] and pg['detail'].count('<h3 id="wgb-bk-h-customer">') == 1)
opt_set('label_customer', '')
pg = pages()
check('C5 an empty custom word falls back to the generic one', h3_customer(pg['detail']) == 'Customer', h3_customer(pg['detail']))
opt_set('label_customer', 'x' * 400)
pg = pages()
check('C6 a very long word does not break the page', 'Fatal error' not in pg['detail'] and h3_customer(pg['detail']) is not None)

# ---------------------------------------------------------------- D the email to the customer
def customer_mail(sector):
    opt_set('sector', sector)
    reset_env()
    dd = day(4)
    rr = book('hour', dd, '10:00', name='Mario Rossi', email='mario@example.invalid')
    ms = [decode_mail(mail_text(p)) for p in mails()]
    cm = [m for m in ms if 'mario@example.invalid' in m['rcpt']]
    return rr, (cm[0] if cm else None), dd


bodies = {}
for sec in ('generic', 'clinic', 'courses'):
    rr, m, dd = customer_mail(sec)
    ok = rr.get('ok') is True and m is not None
    check('D1 %s: the booking is made and the customer is mailed' % sec, ok, rr)
    if ok:
        b = re.sub(r'\d+|[A-Za-z0-9_-]{24,}', '#', m['subject'] + ' ' + txt(m['html']))
        bodies[sec] = b
        check('D2 %s: no placeholder in the email' % sec, not PH.findall(b), PH.findall(b))
check('D3 the email to the customer is the same in generic, clinic and courses (only date, time and links differ)', len(set(bodies.values())) == 1 if bodies else False, {k: len(v) for k, v in bodies.items()})

# ---------------------------------------------------------------- E clean
opt_set('sector', 'generic')
for k in ('label_customer', 'label_customers'):
    opt_set(k, '')
err1 = int(jx("grep -c -E 'PHP (Fatal|Parse|Warning|Notice|Deprecated)' /var/log/apache2/error.log 2>/dev/null || echo 0").strip().splitlines()[-1] or 0)
check('E1 no PHP error in the Apache log during the run', err1 == err0, (err0, err1))
print('RESULT pass=%d fail=%d' % (RES['pass'], RES['fail']))
