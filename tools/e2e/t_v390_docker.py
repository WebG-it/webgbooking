"""0.39.0 in the Docker kit: confirm or decline from the email of the staff (t_v380_decide.py) and the same with Google, Sheet and webhook connected, plus the
booking of the staff without an email (t_v390_google.py). The two tests are the ones of the local Joomla: here only what is around them changes (table prefix,
the mailbox, the pretend Google of the kit), never what they check. Usage: python t_v390_docker.py <port> <container-prefix>   (needs WGB_E2E_ADMIN_PASS)"""
import shlex
from wgbtest import *

HERE = os.path.dirname(os.path.abspath(__file__))
KEY = 'chiave-inventata-' + os.urandom(8).hex()     # made up here for this throwaway site: the test signs links of other moments with it
jx("cd /var/www/html && php cli/joomla.php config:set secret=%s >/dev/null 2>&1; rm -f administrator/cache/autoload_psr4.php" % KEY)
reset_env()
os.environ.update(WGB_URL=BASE + '/', WGB_URL2='http://127.0.0.1:%s/' % PORT, WGB_MAIL='-', WGB_SQL='-', WGB_ADMIN='admin', WGB_ADMIN_PASS=os.environ['WGB_E2E_ADMIN_PASS'], WGB_SITE_KEY=KEY,
                  WGB_STATE='-', WGB_ENGINE='-', WGB_DECIDE='-')


def dex(cmd, inp=None):
    r = subprocess.run(['docker', 'exec', '-i', J, 'sh', '-c', cmd], capture_output=True, env=ENV, input=inp)
    return r.stdout.decode('utf-8', 'replace')


def kit_sql(q):
    """Raw answer: the options are read and written back, and the batch mode of the client doubles every backslash."""
    r = subprocess.run(['docker', 'exec', DB, 'mariadb', '-ujoomla', '-pjoomlapw', 'joomla', '-N', '-B', '-r', '-e', q], capture_output=True, env=ENV)
    if r.returncode:
        raise SystemExit(r.stderr.decode('utf-8', 'replace'))
    return r.stdout.decode('utf-8', 'replace').strip()


def kit_mark():
    """Where the mailbox is now: the number of the last message (the clock of the container is not the one of the PC)."""
    return int(dex('ls /tmp/mail | sed -n "s/\\.eml$//p" | sort -n | tail -1').strip() or 0)


def kit_mails(since):
    import email, email.policy
    out = []
    for f in dex('ls /tmp/mail | sed -n "s/\\.eml$//p" | sort -n').split():
        if int(f) > since:
            b = subprocess.run(['docker', 'exec', J, 'cat', '/tmp/mail/%s.eml' % f], capture_output=True, env=ENV).stdout
            rc = re.match(rb'X-Rcpt: ([^\r\n]*)', b)[1].decode()
            m = email.message_from_bytes(b, policy=email.policy.default)
            g = lambda k: (lambda p: p.get_content() if p else '')(m.get_body((k,)))
            out.append((rc, str(m['Subject']), html.unescape(g('html')) + '\n' + g('plain'), m.as_string()))
    return out


def one(src, a, b):
    assert src.count(a) == 1, (src.count(a), a[:80])
    return src.replace(a, b)


SINK = {'kit_sql': kit_sql, 'kit_mails': kit_mails, 'kit_mark': kit_mark, 'kit_engine': lambda a: dex('php /tmp/mock/engine_cli.php ' + ' '.join(shlex.quote(x) for x in a)),
        'kit_log': gm_log, 'kit_events': gm_events, 'kit_file': lambda n: dex('cat /tmp/gmock/%s 2>/dev/null' % n),
        'kit_fail': lambda v: dex('rm -f /tmp/gmock/google_fail' if v is None else 'printf %s > /tmp/gmock/google_fail; chmod 666 /tmp/gmock/google_fail' % v)}


def kit(src):
    return src.replace('jp_', 'joom_').replace('time.time_ns()', 'kit_mark()')


D = kit(open(os.path.join(HERE, 't_v380_decide.py'), encoding='utf-8').read())
D = one(D, 'def sql(q):', 'sql=kit_sql\ndef sql_unused(q):')
D = one(D, 'def book(', 'mails=kit_mails\ndef book(')
G = kit(open(os.path.join(HERE, 't_v390_google.py'), encoding='utf-8').read())
G = one(G, "src=open(os.environ['WGB_DECIDE'],encoding='utf-8').read()", 'src=KIT_DECIDE')
G = re.sub(r'(?m)^log=.*$', 'log=kit_log', G)
G = re.sub(r'(?m)^ev=.*$', 'ev=kit_events', G)
G = re.sub(r'(?m)^sh=.*$', "sh=lambda:json.loads(kit_file('sheet.json') or '{\"tabs\":{\"Prenotazioni\":[]}}')['tabs']['Prenotazioni']", G)
G = one(G, "r=subprocess.run(EN+['%s=%s'%(m,json.dumps(x)) for m,x in a],capture_output=True,text=True,encoding='utf-8'); o=[json.loads(l) for l in r.stdout.splitlines() if l[:1] in '{[']",
        "r=kit_engine(['%s=%s'%(m,json.dumps(x)) for m,x in a]); o=[json.loads(l) for l in r.splitlines() if l[:1] in '{[']")
G = one(G, 'return o if o else [r.stdout[-300:]+r.stderr[-600:]]', 'return o if o else [{"status":"no answer","out":r[-600:]}]')
G = one(G, "open(ST+'/google_fail','w').write('delete')", "kit_fail('delete')")
G = one(G, "os.remove(ST+'/google_fail')", 'kit_fail(None)')


def run(name, src, setup=None):
    import io, contextlib
    if setup:
        setup()
    buf = io.StringIO()
    err = ''
    with contextlib.redirect_stdout(buf):
        try:
            exec(compile(src, name, 'exec'), dict(SINK, KIT_DECIDE=D, __name__='__kit__'))
        except (Exception, SystemExit) as e:
            import traceback
            err = traceback.format_exc()[-1500:]
    out = buf.getvalue()
    for l in out.splitlines():
        if l.startswith('FAIL'):
            check(name + ': ' + l[5:], False)
    m = re.search(r'(\d+)/(\d+)\s*$', out)
    check('%s: arrived at the end (%s)' % (name, m.group(0).strip() if m else '-'), bool(m) and not err, err or out[-600:])
    if m:
        for _ in range(int(m.group(1))):
            check(name, True)


def connected():
    reset_env()
    jx('php /tmp/mock/init.php booking_webhook=https://www.googleapis.com/hook booking_webhook_method=POST >/dev/null')
    sql("UPDATE joom_webgbooking_google SET sheet_id='SHEET123', sheet_tab='Prenotazioni'")


which = sys.argv[3:] or ['decide', 'google']
if 'decide' in which:
    run('decide', D)
if 'google' in which:
    run('google', G, connected)
reset_env()
print('RESULT pass=%d fail=%d' % (RES['pass'], RES['fail']))
