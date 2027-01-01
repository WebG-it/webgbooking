"""0.40.1: the corrections after the trial on the site of a medical practice (Marco, 01-01-2027).

- B1-B9 (layout): a direct page (/prenota/<slug>) with a day of many times (43) at 1440, 1024, 768 and 390 px, in a real Chromium
  (Playwright): no horizontal scroll; where there is room the month and the times stand side by side and end at about the same height
  (the times never in a narrow column next to an empty one); where there is not, the times go under the month across the whole
  width; on a computer the description goes on top and the booking takes the whole card (bk-wide). A page with few times keeps
  the two columns of before.
- T1-T12 (tone): option "Tono in italiano" (it_tone): "lei" = formal emails, widget and management page in Italian; "tu" = informal;
  empty = formal with the sector Studio medico, informal with the others; English is never touched.
- D1-D4 (dates): the cancellation to the customer says the day of the week ("di venerdi' 8 gennaio 2027"), the staff email writes
  "dell'8" and never "del 8"; Elision unit cases (1, 8, 11, capitals, English, phone numbers).

Usage: python t_v401.py <port> <prefix>   (Playwright with Chromium on the machine that runs the test)
"""
import datetime
from wgbtest import *

TBL = 'joom_webgbooking_eventtypes'
IT_MONTHS = ['gennaio', 'febbraio', 'marzo', 'aprile', 'maggio', 'giugno', 'luglio', 'agosto', 'settembre', 'ottobre', 'novembre', 'dicembre']
IT_DAYS = ['lunedì', 'martedì', 'mercoledì', 'giovedì', 'venerdì', 'sabato', 'domenica']
INFORMAL = re.compile(r'\b(tuo|tua|tuoi|tue|Ciao|Devi|trovi|aprilo|Scegli|Riceverai|ti ricordiamo)\b')
FORMAL = re.compile(r'\b(Suo|Sua|Sue|Gentile|Le ricordiamo|Deve cambiare)\b')


def q(v):
    return "'" + str(v).replace('\\', '\\\\').replace("'", "''") + "'"


def ins(slug, title, start, end, step, dur='30', loc='meet'):
    sql("DELETE FROM %s WHERE slug=%s" % (TBL, q(slug)))
    sql("INSERT INTO %s (slug,title,description,state,listed,duration,location,avail_start,avail_end,avail_days,grid_step,allow_guest,custom_fields,created,modified) "
        "VALUES (%s,%s,%s,1,1,%s,%s,%s,%s,'1,2,3,4,5',%s,0,'',NOW(),NOW())" % (TBL, q(slug), q(title), q('Una visita di prova per la griglia degli orari.'), q(dur), q(loc), q(start), q(end), q(step)))


def site_lang(tag):
    sql("UPDATE joom_extensions SET params=JSON_SET(params,'$.site','%s') WHERE element='com_languages'" % tag)


def fake_italian():
    """The container has only en-GB: a bare it-IT (metadata only) is enough for Joomla to know the language; the words are ours."""
    jx("for b in /var/www/html /var/www/html/administrator; do mkdir -p $b/language/it-IT; sed 's/en-GB/it-IT/g;s/English (en-GB)/Italiano (it-IT)/' $b/language/en-GB/langmetadata.xml > $b/language/it-IT/langmetadata.xml; done; chown -R www-data: /var/www/html/language/it-IT /var/www/html/administrator/language/it-IT")


def page_widget(path):
    st, hd, b = http_get(path)
    m = re.search(r'data-wgb="([^"]+)"', b)
    return st, b, (json.loads(html.unescape(m.group(1))) if m else {})


def last_mails(since):
    return [decode_mail(mail_text(p)) for p in mails()[since:]]


def plain(h):
    return re.sub(r'\s+', ' ', html.unescape(re.sub('<[^>]+>', ' ', h or '')))


reset_env()
fake_italian()
ins("molti-orari", "Visita con molti orari", "08:00", "19:00", "15", dur="15")
ins('pochi-orari', 'Visita con pochi orari', '09:00', '10:30', '30')
ins('telefonica', 'Visita telefonica', '09:00', '13:00', '30', loc='phone')

# ------------------------------------------------------------------------------------------------ B: layout of many times
try:
    from playwright.sync_api import sync_playwright
    HAVE_PW = True
except Exception:
    HAVE_PW = False
check('B0 Playwright with Chromium is there (the layout is measured in a real browser)', HAVE_PW)
MEASURE = """()=>{const r=e=>e?e.getBoundingClientRect():null;const two=document.querySelector('.wgb-two'),cal=document.querySelector('.wgb-two-cal'),sl=document.querySelector('.wgb-two-slots'),
 w=document.querySelector('.bk-widget'),g=document.querySelector('.bk-grid'),c=document.querySelector('.bk-content'),grid=sl?sl.querySelector('div[style*=grid]'):null;
 const cols=grid?getComputedStyle(grid).gridTemplateColumns.split(' ').length:0;
 return {n:document.querySelectorAll('.wgb-slot').length,many:!!document.querySelector('.wgb-many'),wide:g?g.classList.contains('bk-wide'):null,sw:document.documentElement.scrollWidth,iw:innerWidth,
 cal:r(cal)&&[r(cal).left,r(cal).right,r(cal).top,r(cal).bottom],sl:r(sl)&&[r(sl).left,r(sl).right,r(sl).top,r(sl).bottom],w:r(w)&&r(w).width,content:r(c)&&r(c).width,cols:cols}}"""
if HAVE_PW:
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        for w in (1440, 1024, 768, 390):
            g = b.new_page(viewport={'width': w, 'height': 900}, device_scale_factor=1)
            g.goto(BASE + '/index.php/prenota/molti-orari', wait_until='networkidle')
            try:
                g.wait_for_selector('.wgb-slot', timeout=15000)
            except Exception:
                pass
            g.wait_for_timeout(600)
            # today may have only its last few times left: a full working day (the first weekday from tomorrow)
            full = next(dd for dd in (datetime.date.today() + datetime.timedelta(days=i) for i in range(1, 8)) if dd.weekday() < 5).isoformat()
            if g.locator('[data-date="%s"]' % full).count():
                g.click('[data-date="%s"]' % full)
                g.wait_for_selector('.wgb-slot', timeout=15000)
                g.wait_for_timeout(600)
            m = g.evaluate(MEASURE)
            check('B1 %d px: the first free day shows its many times (%s)' % (w, m['n']), m['n'] > 12 and m['many'], m)
            check('B2 %d px: no horizontal scroll' % w, m['sw'] <= m['iw'], m)
            if m['cal'] and m['sl']:
                side = m['sl'][0] >= m['cal'][1] - 1
                hc, hs = m['cal'][3] - m['cal'][2], m['sl'][3] - m['sl'][2]
                if w >= 1024:
                    check('B3 %d px: the booking takes the whole card, the description on top (bk-wide)' % w, m['wide'] is True and m['w'] >= 0.9 * m['content'], m)
                    check('B4 %d px: the month and the times side by side' % w, side, m)
                if side:
                    check('B5 %d px: side by side the two columns end at about the same height (times %d px, month %d px)' % (w, hs, hc), hs <= 1.6 * hc, m)
                else:
                    check('B6 %d px: under the month the times use the whole width (%d columns)' % (w, m['cols']), (m['sl'][1] - m['sl'][0]) >= 0.9 * (m['w'] - 40) and m['cols'] >= 4, m)
                if w == 390:
                    check('B7 390 px: on the phone the times go under the month', not side, m)
            g.close()
        g = b.new_page(viewport={'width': 1440, 'height': 900})
        g.goto(BASE + '/index.php/prenota/pochi-orari', wait_until='networkidle')
        try:
            g.wait_for_selector('.wgb-slot', timeout=15000)
        except Exception:
            pass
        g.wait_for_timeout(600)
        m = g.evaluate(MEASURE)
        check('B8 few times (%d): the page keeps the two columns of before (no bk-wide, no wgb-many)' % m['n'], 0 < m['n'] <= 12 and not m['many'] and m['wide'] is False, m)
        g.close()
        b.close()

# ------------------------------------------------------------------------------------------------ T/D: tone and dates in Italian
# a second run on the same container must find the slots free: the bookings of a previous run go
sql("DELETE FROM joom_webgbooking_bookings WHERE customer_email LIKE 'paziente@example.invalid' OR customer_email LIKE 'due%@example.invalid' OR customer_email LIKE 'op%@example.invalid' OR customer_name='Paziente Tel'")
site_lang('it-IT')
opt_set('sector', 'clinic')
opt_set('it_tone', 'lei')


def pick_day():
    """A weekday within the window whose day of the month wants the elision (1, 8, 11)."""
    for off in range(1, 60):
        d = datetime.date.today() + datetime.timedelta(days=off)
        if d.day in (1, 8, 11) and d.weekday() < 5:
            return d
    return None


D = pick_day()
check('T0 a weekday on the 1st, 8th or 11th within 60 days', D is not None)
st, b, cfg = page_widget('/index.php/prenota/molti-orari')
labels = json.dumps(cfg.get('labels', {}), ensure_ascii=False)
check('T1 lei: the widget speaks with Lei ("Scelga un orario", "I Suoi dati")', 'Scelga un orario' in labels and 'I Suoi dati' in labels and 'Scegli un orario' not in labels, labels[:400])
since = len(mails())
r = book('', D.isoformat(), '09:00', name='Paziente Prova', email='paziente@example.invalid', cfg=cfg, extra={'lang': 'it-IT'})
check('T2 booking in Italian accepted', r.get('ok') is True, r)
bid = last_id()
ms = last_mails(since)
cust = next((m for m in ms if 'paziente@example.invalid' in m['rcpt']), None)
txt = plain(cust and cust['html'])
check('T3 lei: the confirmation says "Il Suo appuntamento è confermato" and "Gentile"', cust is not None and 'Il Suo appuntamento è confermato' in txt and 'Gentile Paziente Prova' in txt, txt[:400])
check('T4 lei: no "tu" in the confirmation (tuo, Ciao, Devi, trovi, aprilo ...)', cust is not None and not INFORMAL.search(txt + ' ' + cust['subject']), INFORMAL.findall(txt))
check('T5 lei: "Deve cambiare qualcosa?" over the links', 'Deve cambiare qualcosa?' in txt, txt[-400:])
tok = sql('SELECT manage_token FROM joom_webgbooking_bookings WHERE id=%d' % bid)
mp = Sess().get(BASE + '/index.php?option=com_ajax&group=system&plugin=webgbooking&format=html&action=manage&token=' + tok)
check('T6 lei: the management page says "Il Suo appuntamento"', 'Il Suo appuntamento' in html.unescape(mp) and 'Il tuo appuntamento' not in html.unescape(mp), plain(mp)[:300])
since = len(mails())
cs = Sess()
cs.post(BASE + '/index.php?option=com_ajax&group=system&plugin=webgbooking&format=html&action=cancel&token=' + tok, {'token': tok})
ms = last_mails(since)
cust = next((m for m in ms if 'paziente@example.invalid' in m['rcpt']), None)
staff = next((m for m in ms if 'paziente@example.invalid' not in m['rcpt']), None)
txt = plain(cust and cust['html'])
longday = '%s %d %s %d' % (IT_DAYS[D.weekday()], D.day, IT_MONTHS[D.month - 1], D.year)
check('D1 the cancellation says the day of the week: "il Suo appuntamento di %s alle 09:00"' % longday, ('il Suo appuntamento di %s alle 09:00' % longday) in txt, txt[:400])
check('D2 no "del %d" in the customer email' % D.day, ('del %d ' % D.day) not in txt and ('il %d ' % D.day) not in txt, txt[:400])
stxt = plain(staff and staff['html']) + ' ' + (staff['subject'] if staff else '')
art = "dell'%d %s" % (D.day, IT_MONTHS[D.month - 1])
check('D3 the staff email writes "%s" (never "del %d")' % (art, D.day), staff is not None and art in stxt and ('del %d ' % D.day) not in stxt, stxt[:400])
check('T7 the staff email is not turned into Lei (it is for the practice)', staff is not None and 'Il Suo appuntamento' not in stxt, stxt[:300])

# informal and automatic
def confirm_text(tone, sector, lang='it-IT', t='10:00'):
    opt_set('it_tone', tone)
    opt_set('sector', sector)
    st, b, cfg = page_widget('/index.php/prenota/molti-orari')
    since = len(mails())
    r = book('', D.isoformat(), t, name='Paziente Due', email='due%s@example.invalid' % t.replace(':', ''), cfg=cfg, extra={'lang': lang})
    ms = last_mails(since)
    c = next((m for m in ms if 'due%s@example.invalid' % t.replace(':', '') in m['rcpt']), None)
    return r, plain(c and c['html']), json.dumps(cfg.get('labels', {}), ensure_ascii=False)


r, txt, lab = confirm_text('tu', 'clinic', t='10:00')
check('T8 tu: "Ciao" and "Il tuo appuntamento è confermato", widget "Scegli un orario"', r.get('ok') and 'Il tuo appuntamento è confermato' in txt and 'Ciao Paziente Due' in txt and 'Scegli un orario' in lab, (r, txt[:300]))
r, txt, lab = confirm_text('', 'clinic', t='10:30')
check('T9 automatic with Studio medico = formal', r.get('ok') and 'Il Suo appuntamento è confermato' in txt and not INFORMAL.search(txt), (r, txt[:300]))
r, txt, lab = confirm_text('', 'generic', t='11:00')
check('T10 automatic with Generico = informal, as before', r.get('ok') and 'Il tuo appuntamento è confermato' in txt and 'Scegli un orario' in lab, (r, txt[:300]))
r, txt, lab = confirm_text('lei', 'clinic', lang='en-GB', t='11:30')
check('T11 lei never touches English', r.get('ok') and 'Your appointment is confirmed' in txt and not FORMAL.search(txt), (r, txt[:300]))
ov = jx('cat /var/www/html/plugins/system/webgbooking/language/it-IT/plg_system_webgbooking_lei.ini')
it = jx('cat /var/www/html/plugins/system/webgbooking/language/it-IT/plg_system_webgbooking.ini')
check('T13 the three buttons are the same in both tones: "Prenota ora", "Verifica la disponibilità", "Prenota"', all(('PLG_SYSTEM_WEBGBOOKING_%s="%s"' % (k, v)) in it and ('PLG_SYSTEM_WEBGBOOKING_%s=' % k) not in ov for k, v in (('BOOK_NOW', 'Prenota ora'), ('DEFAULT_BUTTON', 'Verifica la disponibilità'), ('DIRECT_BOOK', 'Prenota'))), ov[:200])
check('T12 the formal file is installed with the plugin', 'PLG_SYSTEM_WEBGBOOKING_EM_CUSTOMER_CONFIRMED_TITLE="Il Suo appuntamento è confermato"' in ov, ov[:200])

# Elision, pure cases
php = r"""define('_JEXEC',1); require '/var/www/html/plugins/system/webgbooking/src/Service/Elision.php'; $E='WebG\\Plugin\\System\\Webgbooking\\Service\\Elision';
foreach (['del 8 gennaio 2027','Il 1 marzo','al 11 aprile','dal 8 maggio','del 18 gennaio','del 8','on 8 January','chiama al 8 800 123','sul 11 dicembre','Del 1 luglio'] as $s) echo $E::it($s),"|";"""
out = jx("cat > /tmp/el.php <<'PHPEOF'\n<?php " + php + "\nPHPEOF\nphp /tmp/el.php")
exp = "dell'8 gennaio 2027|L'1 marzo|all'11 aprile|dall'8 maggio|del 18 gennaio|del 8|on 8 January|chiama al 8 800 123|sull'11 dicembre|Dell'1 luglio|"
check('D4 Elision: 1, 8, 11 before a month, capitals kept; 18, no month, English and phone numbers untouched', out.strip() == exp, out)

# P1-P2: a visit by phone, with Lei the customer reads "La chiamiamo noi", the staff email is not turned into Lei
st, b, cfg = page_widget('/index.php/prenota/telefonica')
since = len(mails())
r = book('', D.isoformat(), '09:30', name='Paziente Tel', email='paziente@example.invalid', phone='+39 333 1234567', cfg=cfg, extra={'lang': 'it-IT'})
ms = last_mails(since)
cust = next((m for m in ms if 'paziente@example.invalid' in m['rcpt']), None)
staff = next((m for m in ms if 'paziente@example.invalid' not in m['rcpt']), None)
ctxt = plain(cust and cust['html'])
stxt2 = plain(staff and staff['html'])
check('P1 phone visit with Lei: the customer email says "La chiamiamo noi al numero" and not "Ti chiamo io"', r.get('ok') is True and 'La chiamiamo noi al numero' in ctxt and 'Ti chiamo io' not in ctxt, (r, ctxt[:400]))
check('P2 phone visit: the staff email is not turned into Lei ("La chiamiamo noi")', staff is not None and 'La chiamiamo noi' not in stxt2 and '1234567' in stxt2, stxt2[-400:])
sql("DELETE FROM joom_webgbooking_bookings WHERE customer_name='Paziente Tel'")

# O1-O2: the doctor's row in the box of the email appears only with two or more active operators
OPS = 'joom_webgbooking_operators'
saved = sql('SELECT id,state FROM %s' % OPS)
sql("DELETE FROM %s WHERE slug='v401-extra'" % OPS)
sql('UPDATE %s SET state=0 WHERE is_default=0' % OPS)
sql('UPDATE %s SET state=1 WHERE is_default=1' % OPS)
deftitle = sql('SELECT title FROM %s WHERE is_default=1 LIMIT 1' % OPS)
sql("UPDATE %s SET title='Dott. Primo Prova' WHERE is_default=1" % OPS)
opt_set('it_tone', 'lei')
opt_set('sector', 'clinic')
site_lang('it-IT')


def op_mail(t, mail):
    st, b, cfg = page_widget('/index.php/prenota/molti-orari')
    since = len(mails())
    r = book('', D.isoformat(), t, name='Paziente Op', email=mail, cfg=cfg, extra={'lang': 'it-IT'})
    bk = sql("SELECT operator_id FROM joom_webgbooking_bookings WHERE customer_email='%s' ORDER BY id DESC LIMIT 1" % mail)
    title = sql('SELECT title FROM %s WHERE id=%d' % (OPS, int(bk or 0))) if bk else ''
    c = next((m for m in last_mails(since) if mail in m['rcpt']), None)
    return r, title, plain(c and c['html'])


r, title, txt = op_mail('12:00', 'op1@example.invalid')
check('O2 one active operator: the doctor is not written in the box of the email', r.get('ok') is True and title != '' and title not in txt, (r, title, txt[:300]))
sql("INSERT INTO %s (title,slug,use_site_hours,state,ordering,is_default) VALUES ('Dott. Secondo Prova','v401-extra',1,1,9,0)" % OPS)
r, title, txt = op_mail('12:30', 'op2@example.invalid')
check('O1 two active operators: the doctor of the booking is in the box of the email', r.get('ok') is True and title != '' and title in txt, (r, title, txt[:300]))
sql("DELETE FROM %s WHERE slug='v401-extra'" % OPS)
sql("UPDATE %s SET title='%s' WHERE is_default=1" % (OPS, deftitle.replace("'", "''")))
for line in saved.splitlines():
    i, stt = line.split('\t')
    sql('UPDATE %s SET state=%s WHERE id=%s' % (OPS, stt, i))

opt_set('it_tone', '')
opt_set('sector', 'generic')
site_lang('en-GB')
sql("DELETE FROM %s WHERE slug IN ('molti-orari','pochi-orari')" % TBL)
reset_env()
print('RESULT pass=%d fail=%d' % (RES['pass'], RES['fail']))
