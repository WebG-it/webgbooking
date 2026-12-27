"""Studio 1.1, step G1: the table of the Google channels, the column gcal_etag and the turn of the packages (onWebgbookingTick, routine
plg_task_webgbooking_tick). The test plugin of the group `webgbooking` (mock/probe) plays the package. The core never creates the task: here the
test does, as the script of a package will.
Usage: python t_v400_tick.py <port> <container-prefix>. Leaves no task of the routine and the probe off."""
import io, os, json, zipfile
from wgbtest import *

HERE = os.path.dirname(os.path.abspath(__file__))
TICK, REM = 'plg_task_webgbooking_tick', 'plg_task_webgbooking_reminders'
EV = 'onWebgbookingTick'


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


def ticks():
    return [json.loads(l) for l in jx('cat /tmp/wgb_probe.log').splitlines() if EV in l]


def probe_enable(on):
    sql("UPDATE joom_extensions SET enabled=%d WHERE element='probe' AND folder='webgbooking'" % (1 if on else 0))


def due(ty):
    sql("UPDATE joom_scheduler_tasks SET locked=NULL, next_execution=DATE_SUB(UTC_TIMESTAMP(), INTERVAL 1 MINUTE) WHERE type='%s'" % ty)


def run(ty):
    due(ty)
    return jx('cd /var/www/html && php cli/joomla.php scheduler:run --id=%s 2>&1' % sql("SELECT id FROM joom_scheduler_tasks WHERE type='%s' LIMIT 1" % ty))


def row(ty, cols):
    return sql("SELECT %s FROM joom_scheduler_tasks WHERE type='%s'" % (cols, ty)).split('\t')


reset_env()
sql("DELETE FROM joom_scheduler_tasks WHERE type='%s'" % TICK)
jx('rm -f /var/www/html/administrator/logs/webgbooking.php')

# ------------------------------------------------------------------ A. the schema
t = 'joom_webgbooking_gcal_channels'
cols = sql("SELECT GROUP_CONCAT(COLUMN_NAME ORDER BY ORDINAL_POSITION) FROM information_schema.COLUMNS WHERE TABLE_SCHEMA='joomla' AND TABLE_NAME='%s'" % t)
check('A1 the table of the channels has the columns of the plan', sorted(cols.split(',')) == sorted('id,calendar_id,owner_type,owner_id,channel_id,resource_id,token_hash,expiration,sync_token,dirty,dirty_at,last_sync,last_try,last_error,errors,state'.split(',')), cols)
sql('DELETE FROM %s' % t)     # the true package, when it is installed too, has already its own
sql("INSERT INTO %s (calendar_id,owner_id,channel_id,token_hash) VALUES ('a@example.invalid',1,'chan-1',SHA2('x',256))" % t)
check('A2 a new channel starts clean: not dirty, no errors, active, of an operator', sql('SELECT owner_type,dirty,errors,state,sync_token IS NULL FROM %s' % t) == 'operator\t0\t0\t1\t1', sql('SELECT * FROM %s' % t))
dup = sql("INSERT INTO %s (calendar_id,owner_id,channel_id,token_hash) VALUES ('b@example.invalid',2,'chan-1',SHA2('y',256))" % t)
check('A3 the same channel id twice is refused by the database', 'Duplicate' in dup and sql('SELECT COUNT(*) FROM %s' % t) == '1', dup)
sql('DELETE FROM %s' % t)
r = book('hour', day(3), '10:00', email='etag@example.invalid', name='Prova Etag')
check('A4 a booking works and the version of its Google event is on it (step G2)', r.get('ok') is True and sql("SELECT gcal_etag IS NOT NULL AND google_event_id<>'' FROM joom_webgbooking_bookings WHERE customer_email='etag@example.invalid'") == '1', r)

# ------------------------------------------------------------------ B. without a package
sh(['docker', 'exec', '-i', J, 'sh', '-c', 'cat > /tmp/probe.zip'], inp=build_probe())
jx('cd /var/www/html && php cli/joomla.php extension:install --path=/tmp/probe.zip 2>&1 | tail -1')
check('B0 the probe is installed', sql("SELECT COUNT(*) FROM joom_extensions WHERE element='probe' AND folder='webgbooking'") == '1')
probe_enable(False)
cfg_set({})
log_clear()
check('B1 the core has no task of the every-minute routine', sql("SELECT COUNT(*) FROM joom_scheduler_tasks WHERE type='%s'" % TICK) == '0')
run(REM)
check('B2 the task of the reminders runs as always and gives no turn to anybody', row(REM, 'last_exit_code')[0] == '0' and ticks() == [], row(REM, 'last_exit_code'))
probe_enable(True)
run(REM)
check('B3 not even with a package that listens: the turn belongs to the other routine', row(REM, 'last_exit_code')[0] == '0' and ticks() == [], ticks())
probe_enable(False)

# ------------------------------------------------------------------ C. the routine
sql("INSERT INTO joom_scheduler_tasks (asset_id,title,type,execution_rules,cron_rules,state,last_exit_code,next_execution,times_executed,times_failed,priority,ordering,cli_exclusive,params,created,created_by) "
    "SELECT 0,'Giro',%s,'{\"rule-type\":\"interval-minutes\",\"interval-minutes\":\"1\"}','{\"type\":\"interval\",\"exp\":\"PT1M\"}',1,0,UTC_TIMESTAMP(),0,0,0,0,0,params,NOW(),0 FROM joom_scheduler_tasks WHERE type='%s' LIMIT 1" % ("'" + TICK + "'", REM))
rem_before = row(REM, 'state,execution_rules,cron_rules,last_execution,next_execution,times_executed')
out = run(TICK)
check('C1 a task of the routine runs with no package listening: fine, nothing done', row(TICK, 'last_exit_code,times_executed,times_failed') == ['0', '1', '0'] and ticks() == [], (out[-300:], row(TICK, 'last_exit_code,times_executed,times_failed')))
probe_enable(True)
log_clear()
run(TICK)
k = ticks()
check('C2 with a package listening: ONE event per run, with the time of the turn and time still available', len(k) == 1 and k[0]['at'] > 1700000000 and k[0]['over'] is False, k)
nx = sql("SELECT TIMESTAMPDIFF(SECOND, UTC_TIMESTAMP(), next_execution) FROM joom_scheduler_tasks WHERE type='%s'" % TICK)
check('C3 the next turn is within a minute', -5 <= int(nx) <= 61, nx)
cfg_set({'tick': [2, 1]})
jx('rm -f /var/www/html/administrator/logs/joomla_scheduler.php')
run(TICK)
out = jx('cat /var/www/html/administrator/logs/joomla_scheduler.php')
check('C4 what the package reports adds up and is in the log of the task; a name that is not of a package is ignored', re.search(r'WARNING.*probe: 3 \D+1 ', out) is not None and 'Bad name' not in out, out[-600:])
cfg_set({'throw_tick': 1})
run(TICK)
lg = jx('cat /var/www/html/administrator/logs/webgbooking.php 2>/dev/null')
check('C5 a package that fails: the run is marked as failed, not silent', row(TICK, 'last_exit_code,times_failed') != ['0', '0'] and int(row(TICK, 'times_failed')[0]) == 1, row(TICK, 'last_exit_code,times_failed'))
check('C6 ... with the event and the class in the log, never the text of the exception', EV + ': RuntimeException' in lg and 'probe tick misbehaves' not in lg, lg[-300:])
cfg_set({})
run(TICK)
check('C7 the next turn is fine again', row(TICK, 'last_exit_code')[0] == '0', row(TICK, 'last_exit_code'))
check('C8 the task of the reminders was not touched by all this', row(REM, 'state,execution_rules,cron_rules,last_execution,next_execution,times_executed') == rem_before, row(REM, '*'))
n = int(row(REM, 'times_executed')[0])
due(TICK)
due(REM)
sql("UPDATE joom_scheduler_tasks SET next_execution=DATE_SUB(next_execution, INTERVAL 3 MINUTE) WHERE type='%s'" % REM)
jx('cd /var/www/html && php cli/joomla.php scheduler:run --all 2>&1')
check('C9 both due: the reminders run too, the every-minute turn does not take their place', int(row(REM, 'times_executed')[0]) == n + 1, (n, row(REM, 'times_executed')))
sql("UPDATE joom_extensions SET enabled=0 WHERE element='webgbooking' AND folder='system'")
log_clear()
run(TICK)
check('C10 the system plugin off: nothing is sent and nothing breaks', row(TICK, 'last_exit_code')[0] == '0' and ticks() == [], row(TICK, 'last_exit_code'))
sql("UPDATE joom_extensions SET enabled=1 WHERE element='webgbooking' AND folder='system'")
r = json.loads(jx('php /tmp/mock/events_unit.php tick').strip().splitlines()[-1])
r['results'].pop('studio', None)     # the true package, when it is installed too
check('C11 a package that fails does not take the turn away from the next one, and the run is still marked as failed', r == {'ok': False, 'results': {'second': {'done': 4, 'failed': 0}}}, r)

# ------------------------------------------------------------------ D. tidy
jx('rm -f /var/www/html/administrator/logs/webgbooking.php')     # written by the command line as root here: the web server could not add to it
sql("DELETE FROM joom_scheduler_tasks WHERE type='%s'" % TICK)
probe_enable(False)
cfg_set({})
r = book('hour', day(4), '10:00', email='dopo@example.invalid', name='Dopo Giro')
check('D1 the public booking works as before', r.get('ok') is True, r)
print('RESULT pass=%d fail=%d' % (RES['pass'], RES['fail']))
