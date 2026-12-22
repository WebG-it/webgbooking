"""0.38.0 S1-R, the client of the webhooks never uses the proxy of the Global Configuration (sentinella, 23-12-2026).
The webhook connects to the very address that was checked (CURLOPT_RESOLVE); a proxy would resolve the name again, so a name that answers a public
address at the check and 127.0.0.1 at the second look would get through. With proxy_enable = 1 in the configuration of Joomla:
  - a webhook still reaches the receiver DIRECTLY and the proxy (a listener on 127.0.0.1:3999 that counts connections) sees none;
  - an ordinary call (Google, here the calendar of a free booking) DOES go through the proxy (the proxy is still honoured where it is meant to be).
The configuration is put back at the end. Needs WGB_E2E_ADMIN_PASS."""
import sys, os, re, json, time
from wgbtest import *

reset_env()
D = 6
CFGF = '/var/www/html/' + 'configuration' + '.php'
HITS = '/tmp/proxyhits'


def cfg_proxy(on):
    v = 'true' if on else 'false'
    jx("sed -i -E \"s/^(\\s*public \\$proxy_enable = ).*/\\1%s;/; s/^(\\s*public \\$proxy_host = ).*/\\1'127.0.0.1';/; s/^(\\s*public \\$proxy_port = ).*/\\1'3999';/\" %s; php -l %s | head -1" % (v, CFGF, CFGF))


def hits():
    return int((jx("wc -c < %s 2>/dev/null || echo 0" % HITS).strip() or '0').split()[0])


def hooks(path='/hook'):
    return [l for l in gm_log() if l['host'] == 'www.googleapis.com' and l['path'] == path]


NL = chr(92) + 'n'
base = {'whp1_name': 'crm', 'whp1_headers': 'Authorization: Bearer xproxytest%sHOSTS: www.googleapis.com' % NL, 'webhook_allow_private': '1'}
jx("rm -f /tmp/gmock/log.jsonl /tmp/mail/*.eml %s; true" % HITS)
sql('DELETE FROM joom_webgbooking_bookings'); sql('DELETE FROM joom_webgbooking_kv')
jx("php /tmp/mock/init.php %s >/dev/null" % ' '.join("'%s=%s'" % (k, v) for k, v in base.items()))
# the listener: counts every connection, answers nothing
sh(['docker', 'exec', '-d', J, 'sh', '-c', "php -r '$s=stream_socket_server(\"tcp://127.0.0.1:3999\");while($c=@stream_socket_accept($s,600)){file_put_contents(\"%s\",\"x\",FILE_APPEND);fclose($c);}' >/dev/null 2>&1" % HITS])
time.sleep(1)
cfg_proxy(True)
try:
    check('P0 the proxy is on in the configuration (proxy_enable) and the listener is up', jx("grep -c 'proxy_enable = true' %s" % CFGF).strip() == '1', '')
    jx("rm -f %s" % HITS)
    book('hookother', day(D), '09:00', email='px@example.invalid', name='Proxy Hook')
    time.sleep(2)
    n_hook, n_hits = len(hooks()), hits()
    check('P1 with the proxy on, the webhook reaches the receiver directly (the call is there)', n_hook >= 1, (n_hook, n_hits))
    check('P2 ... and the proxy saw NO connection from the webhook (nothing travels to a place the proxy would resolve again)', n_hits == 0, n_hits)
    jx("rm -f %s" % HITS)
    book('hour', day(D), '10:00', email='px2@example.invalid', name='Proxy Google')
    time.sleep(2)
    check('P3 an ordinary call (Google calendar) goes through the proxy: it is still honoured where it is meant to be', hits() >= 1, hits())
finally:
    cfg_proxy(False)
    jx("pkill -f 3999 || true")
check('P4 the configuration is back to proxy_enable = false', jx("grep -c 'proxy_enable = false' %s" % CFGF).strip() == '1', '')
print('RESULT pass=%d fail=%d' % (RES['pass'], RES['fail']))
