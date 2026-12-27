"""0.37.0, a NEW install (not an update): the package is installed on a Joomla that has never had it. The tables of the new schema exist, the default
location (title = name of the site) and the default operator (no host option yet: also the name of the site) are created, `sessions`
does not exist, and a booking works. Run it once on a container where the package was just installed and init.php was NOT run:
  up.sh, then  docker cp <pkg>.zip <container>:/tmp/new.zip; docker exec -w /var/www/html <container> php cli/joomla.php extension:install --path=/tmp/new.zip
  python t_v370_fresh.py <port> <prefix>"""
import sys, os, datetime
from wgbtest import *

NEW_TABLES = ['locations', 'resources', 'operators', 'service_operator', 'service_resource', 'schedules', 'exceptions', 'staff', 'booking_resource', 'gcal_channels']


def has(t):
    return sql("SELECT COUNT(*) FROM information_schema.TABLES WHERE TABLE_SCHEMA='joomla' AND TABLE_NAME='joom_webgbooking_%s'" % t) == '1'


def cols(t):
    return sql("SELECT GROUP_CONCAT(COLUMN_NAME) FROM information_schema.COLUMNS WHERE TABLE_SCHEMA='joomla' AND TABLE_NAME='joom_webgbooking_%s'" % t).split(',')


check('F1 the ten tables of the new schema exist on a new install, `sessions` does not', all(has(t) for t in NEW_TABLES) and not has('sessions'), [t for t in NEW_TABLES if not has(t)])
check('F2 the bookings and the event types carry the new columns', {'operator_id', 'location_id', 'resource_id', 'service_id', 'start_utc', 'end_utc', 'origin', 'internal_notes', 'attendance', 'sync_state', 'resource_event_id', 'session_id', 'seats', 'gcal_etag', 'gcal_calendar'} <= set(cols('bookings')) and {'kind', 'grid_step', 'any_mode', 'category'} <= set(cols('eventtypes')), '')
loc = sql('SELECT title, timezone, IFNULL(hours,"NULL"), is_default FROM joom_webgbooking_locations').split('\n')
opr = sql('SELECT title, use_site_hours, google_write_calendar IS NULL, is_default FROM joom_webgbooking_operators').split('\n')
check('F3 one default location (site name, hours NULL, zone NULL = the site, read live (0.38.0)) and one default operator (site name: no host option on a new site, follows the site hours)', loc == ['wgbtest\tNULL\tNULL\t1'] and opr == ['wgbtest\t1\t1\t1'], (loc, opr))
reg = sql("SELECT v FROM joom_webgbooking_kv WHERE k='migr:0370'")
check('F4 the register migr:0370 is there, no booking to fill', '"utc_filled":0' in reg, reg)
d = (datetime.date.today() + datetime.timedelta(days=1))
while d.weekday() >= 5:
    d += datetime.timedelta(days=1)
jx(RENDER)
sql('DELETE FROM joom_webgbooking_bookings')
jx('rm -f /tmp/mail/*.eml')
r = book('def', d.isoformat(), '10:00', email='nuovo@example.invalid', name='Nuovo Sito')
check('F5 a booking works on the new install (confirmed, an email to the customer)', r.get('ok') is True and any('nuovo@example.invalid' in mail_text(p)[:400] for p in mails()), r)
check('F6 ONE scheduled task, the one of the reminders: the every-minute routine has no row until a package asks for it', sql("SELECT type FROM joom_scheduler_tasks WHERE type LIKE '%webgbooking%'") == 'plg_task_webgbooking_reminders', '')
print('RESULT pass=%d fail=%d' % (RES['pass'], RES['fail']))
