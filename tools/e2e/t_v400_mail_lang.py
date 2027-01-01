"""0.40.0: the emails speak the language of who booked, the dates are written out.

- L1-L3: the language the page sends with the booking is kept on the row (`lang`); a language the site does not have, or a made-up value,
  falls back to the language of the request; nothing sent = the language of the request.
- L4-L7: a booking made in Italian and cancelled from the panel by an admin who works in English: the customer gets the Italian email
  (subject, body, day and month names), the staff gets the email in the language of the site.
- L8: a booking of before 0.40.0 (no `lang`) follows the language of the site, as until 0.39.0.
- L9-L10: the reminder of an Italian booking is Italian, the one of an English booking English, whatever the site language.
- P1-P4: the long date from the strings of the two language files (the same steps as Webgbooking::longDay).

Usage: python t_v400_mail_lang.py <port> <prefix>
"""
from wgbtest import *
from t_admin_lib import admin_login as _login, post_pairs as post_multi


def admin_login():
    s = _login()
    out = s.get(BASE + '/administrator/index.php?option=com_webgbooking&view=bookings')
    return s, 'option=com_webgbooking' in out and 'name="passwd"' not in out, re.sub(r'\s+', ' ', out)[-300:]

reset_env()
IT_MONTHS = ['gennaio', 'febbraio', 'marzo', 'aprile', 'maggio', 'giugno', 'luglio', 'agosto', 'settembre', 'ottobre', 'novembre', 'dicembre']
IT_DAYS = ['domenica', 'lunedì', 'martedì', 'mercoledì', 'giovedì', 'venerdì', 'sabato']


def lang_of(id_):
    return sql('SELECT IFNULL(lang, \'NULL\') FROM joom_webgbooking_bookings WHERE id=%d' % id_).strip()


def site_lang(tag):
    sql("UPDATE joom_extensions SET params=JSON_SET(params,'$.site','%s') WHERE element='com_languages'" % tag)


def last_mails(since):
    return [decode_mail(mail_text(p)) for p in mails()[since:]]


site_lang('en-GB')
D = day(9)
# ---------------------------------------------------------------- L1-L3 the language on the row
r = book('hour', D, '09:00', email='it@example.invalid', name='Paziente Italiano', extra={'lang': 'it-IT'})
check('L0 booking with lang=it-IT accepted', r.get('ok') is True, r)
id_it = last_id()
# the container has no Italian site language pack: the plugin accepts only a language the site knows, else the one of the request
known_it = 'it-IT' in jx('ls /var/www/html/language')
check('L1 the language of the page is kept on the booking when the site has it (else the one of the request)', lang_of(id_it) == ('it-IT' if known_it else 'en-GB'), (lang_of(id_it), known_it))
r = book('hour', D, '11:00', email='xx@example.invalid', name='Made Up', extra={'lang': "x'); DROP--"})
id_x = last_id()
check('L2 a made-up language is never written: the language of the request', r.get('ok') is True and lang_of(id_x) == 'en-GB', (r, lang_of(id_x)))
r = book('hour', D, '13:00', email='none@example.invalid', name='No Lang')
id_n = last_id()
check('L3 nothing sent = the language of the request', r.get('ok') is True and lang_of(id_n) == 'en-GB', lang_of(id_n))

# ---------------------------------------------------------------- L4-L7 cancelled from the panel, customer Italian, staff site language
site_lang('en-GB')
sql("UPDATE joom_webgbooking_bookings SET lang='it-IT' WHERE id=%d" % id_it)   # as it is written by an Italian page of a site with it-IT
adm, ok, out = admin_login()
check('L4 admin login (the admin works in English)', ok, out[:200])
lst = adm.get(BASE + '/administrator/index.php?option=com_webgbooking&view=bookings')
tokf = re.findall(r'<input type="hidden" name="([0-9a-f]{32})" value="1"', lst)[0]
since = len(mails())
post_multi(adm, BASE + '/administrator/index.php?option=com_webgbooking&view=bookings', [('task', 'booking.cancel'), ('boxchecked', '1'), ('option', 'com_webgbooking'), (tokf, '1'), ('cid[]', str(id_it))])
ms = last_mails(since)
cust = next((m for m in ms if 'it@example.invalid' in m['rcpt']), None)
staff = next((m for m in ms if 'it@example.invalid' not in m['rcpt']), None)
dt = datetime.date.fromisoformat(D)
it_day = '%s %d %s %d' % (IT_DAYS[(dt.weekday() + 1) % 7], dt.day, IT_MONTHS[dt.month - 1], dt.year)
check('L5 the customer email is Italian: subject "Annullato", the day written out ("%s")' % it_day, cust is not None and cust['subject'].startswith('Annullato') and it_day in cust['subject'], cust and cust['subject'])
check('L6 the body of the customer email is Italian, with the month name and without the old 00/00/0000', cust is not None and 'annullato' in cust['html'].lower() and IT_MONTHS[dt.month - 1] in cust['html'] and dt.strftime('%d/%m/%Y') not in cust['html'], cust and re.sub(r'\s+', ' ', re.sub('<[^>]+>', ' ', cust['html']))[:400])
EN_MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December']
en_day = '%s, %d %s %d' % (dt.strftime('%A'), dt.day, EN_MONTHS[dt.month - 1], dt.year)
check('L7b the English email writes the day out too ("%s")' % en_day, staff is not None and en_day in re.sub(r'\s+', ' ', re.sub('<[^>]+>', ' ', staff['html'])), staff and re.sub(r'\s+', ' ', re.sub('<[^>]+>', ' ', staff['html']))[:300])
check('L7 the staff email is in the language of the site (English)', staff is not None and staff['subject'].startswith('Cancel'), staff and staff['subject'])

# ---------------------------------------------------------------- L8 a booking of before 0.40.0
site_lang('it-IT')
sql("UPDATE joom_webgbooking_bookings SET lang=NULL WHERE id=%d" % id_n)
lst = adm.get(BASE + '/administrator/index.php?option=com_webgbooking&view=bookings')
tokf = re.findall(r'<input type="hidden" name="([0-9a-f]{32})" value="1"', lst)[0]
since = len(mails())
post_multi(adm, BASE + '/administrator/index.php?option=com_webgbooking&view=bookings', [('task', 'booking.cancel'), ('boxchecked', '1'), ('option', 'com_webgbooking'), (tokf, '1'), ('cid[]', str(id_n))])
ms = last_mails(since)
cust = next((m for m in ms if 'none@example.invalid' in m['rcpt']), None)
staff = next((m for m in ms if 'none@example.invalid' not in m['rcpt']), None)
check('L8 a booking without language (made before 0.40.0) follows the site language, for the customer and the staff', cust is not None and cust['subject'].startswith('Annullato') and staff is not None and staff['subject'].startswith('Annullato'), (cust and cust['subject'], staff and staff['subject']))


# ---------------------------------------------------------------- L9-L10 reminders
def rome(plus_min=0):
    return jx("php -r 'echo (new DateTime(\"now\", new DateTimeZone(\"Europe/Rome\")))->modify(\"%+d minutes\")->format(\"Y-m-d H:i\");'" % plus_min).strip().split(' ')


r1 = book('def', day(10), '09:00', email='rem-it@example.invalid', name='Promemoria IT')
a = last_id()
r2 = book('def', day(10), '10:00', email='rem-en@example.invalid', name='Reminder EN')
b = last_id()
d, t = rome(50)
sql("UPDATE joom_webgbooking_bookings SET booking_date='%s', booking_time='%s', reminders_sent='[1440]', lang='it-IT' WHERE id=%d" % (d, t, a))
d2, t2 = rome(55)
sql("UPDATE joom_webgbooking_bookings SET booking_date='%s', booking_time='%s', reminders_sent='[1440]', lang='en-GB' WHERE id=%d" % (d2, t2, b))
site_lang('it-IT')
since = len(mails())
jx('php /tmp/mock/runrem.php')
ms = last_mails(since)
mi = next((m for m in ms if 'rem-it@' in m['rcpt']), None)
me = next((m for m in ms if 'rem-en@' in m['rcpt']), None)
check('L9 the reminder of an Italian booking is Italian', mi is not None and mi['subject'].startswith('Promemoria'), mi and mi['subject'])
check('L10 the reminder of an English booking is English even on an Italian site', me is not None and me['subject'].lower().startswith('reminder'), me and me['subject'])
site_lang('en-GB')

# ---------------------------------------------------------------- P pure: the long date from the language files
def ini(lang):
    p = os.path.join(os.path.dirname(__file__), '..', '..', 'src', 'plg_system_webgbooking', 'language', lang, 'plg_system_webgbooking.ini')
    out = {}
    for line in open(p, encoding='utf-8'):
        m = re.match(r'^([A-Z0-9_]+)="(.*)"\s*$', line)
        if m:
            out[m.group(1)] = m.group(2)
    return out


def long_day(strings, y, mo, d, weekday=True):
    """The same steps as Webgbooking::longDay."""
    P = 'PLG_SYSTEM_WEBGBOOKING_'
    dt = datetime.date(y, mo, d)
    key = P + ('MAIL_DATE_LONG' if weekday else 'MAIL_DATE_MID')
    fmt = strings.get(key, key)
    dn = strings.get(P + 'MAIL_DAY_%d' % ((dt.weekday() + 1) % 7))
    mn = strings.get(P + 'MAIL_MONTHLONG_%d' % mo)
    if mn is None:
        return (dn + ' ' if weekday else '') + dt.strftime('%d/%m/%Y')
    return fmt.replace('%1$s', dn).replace('%2$s', str(d)).replace('%3$s', mn).replace('%4$s', str(y))


it, en = ini('it-IT'), ini('en-GB')
check('P1 Italian: "lunedì 4 gennaio 2027"', long_day(it, 2027, 1, 4) == 'lunedì 4 gennaio 2027', long_day(it, 2027, 1, 4))
check('P2 English: "Monday, 4 January 2027"', long_day(en, 2027, 1, 4) == 'Monday, 4 January 2027', long_day(en, 2027, 1, 4))
check('P3 the date without the weekday: "4 gennaio 2027" and "4 January 2027"', long_day(it, 2027, 1, 4, False) == '4 gennaio 2027' and long_day(en, 2027, 1, 4, False) == '4 January 2027')
check('P4 the two files have the same keys for months and formats', all(('PLG_SYSTEM_WEBGBOOKING_MAIL_MONTHLONG_%d' % i) in it and ('PLG_SYSTEM_WEBGBOOKING_MAIL_MONTHLONG_%d' % i) in en for i in range(1, 13)) and 'PLG_SYSTEM_WEBGBOOKING_MAIL_DATE_MID' in it and 'PLG_SYSTEM_WEBGBOOKING_MAIL_DATE_MID' in en)
# the PHP function itself, in the container, booted by Joomla (the plugin namespace comes from the autoloader of the site)
php = ("define('_JEXEC',1);define('JPATH_BASE','/var/www/html');require JPATH_BASE.'/includes/defines.php';require JPATH_BASE.'/includes/framework.php';JLoader::registerNamespace('WebG\\\\Plugin\\\\System\\\\Webgbooking',JPATH_PLUGINS.'/system/webgbooking/src');"
       "foreach(['it-IT','en-GB'] as $l){$s=parse_ini_file(JPATH_PLUGINS.'/system/webgbooking/language/'.$l.'/plg_system_webgbooking.ini');"
       "echo \\WebG\\Plugin\\System\\Webgbooking\\Extension\\Webgbooking::longDay(new DateTime('2027-01-04'),fn($k)=>$s[$k]??$k),'|',"
       "\\WebG\\Plugin\\System\\Webgbooking\\Extension\\Webgbooking::longDay(new DateTime('2027-01-04'),fn($k)=>$s[$k]??$k,false),'|';}"
       "echo \\WebG\\Plugin\\System\\Webgbooking\\Extension\\Webgbooking::longDay(new DateTime('2027-01-04'),fn($k)=>$k);")
open('/tmp/wgb_longday.php', 'w').write('<?php ' + php)
sh(['docker', 'cp', '/tmp/wgb_longday.php', J + ':/tmp/wgb_longday.php'])
out = jx('php /tmp/wgb_longday.php 2>&1')
check('P5 the PHP longDay: "lunedì 4 gennaio 2027", "4 gennaio 2027", "Monday, 4 January 2027", "4 January 2027", and without the names the format of before',
      out.strip().endswith('lunedì 4 gennaio 2027|4 gennaio 2027|Monday, 4 January 2027|4 January 2027|PLG_SYSTEM_WEBGBOOKING_MAIL_DAY_1 04/01/2027'), out[-300:])
print('RESULT pass=%d fail=%d' % (RES['pass'], RES['fail']))
