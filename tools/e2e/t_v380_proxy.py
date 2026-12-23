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
    # the configuration of a new Joomla has no proxy lines at all: add them (on) or take them away (off)
    jx("sed -i '/\\$proxy_/d' %s" % CFGF)
    if on:
        jx("sed -i \"/public \\$helpurl/a public \\$proxy_enable = true; public \\$proxy_host = '127.0.0.1'; public \\$proxy_port = '3999';\" %s" % CFGF)
    jx("php -l %s | head -1" % CFGF)


def hits():
    return int((jx("wc -c < %s 2>/dev/null || echo 0" % HITS).strip() or '0').split()[0])


def hooks(path='/hook'):
    return [l for l in gm_log() if l['host'] == 'www.googleapis.com' and l['path'] == path]


NL = chr(92) + 'n'
base = {'whp2_name': 'zap', 'whp2_headers': 'URL: https://www.googleapis.com/hook2%sX-Zap: xproxytest' % NL, 'webhook_allow_private': '1'}
jx("rm -f /tmp/gmock/log.jsonl /tmp/mail/*.eml %s; true" % HITS)
sql('DELETE FROM joom_webgbooking_bookings'); sql('DELETE FROM joom_webgbooking_kv')
jx("php /tmp/mock/init.php %s >/dev/null" % ' '.join("'%s=%s'" % (k, v) for k, v in base.items()))
# the listener: counts every connection, answers nothing
sh(['docker', 'exec', '-d', J, 'sh', '-c', "php -r '$s=stream_socket_server(\"tcp://127.0.0.1:3999\");while($c=@stream_socket_accept($s,600)){file_put_contents(\"%s\",\"x\",FILE_APPEND);fclose($c);}' >/dev/null 2>&1" % HITS])
time.sleep(1)
sql('DELETE FROM joom_webgbooking_google')       # no Google for the first booking: its calendar check would itself go through the proxy and stop the booking
cfg_proxy(True)
try:
    check('P0 the proxy is on in the configuration (proxy_enable) and the listener is up', jx("grep -c 'proxy_enable = true' %s" % CFGF).strip() == '1', '')
    jx("rm -f %s" % HITS)
    book('hookprof_url', day(D), '09:00', email='px@example.invalid', name='Proxy Hook')
    time.sleep(2)
    n_hook, n_hits = len(hooks('/hook2')), hits()
    check('P1 with the proxy on, the webhook reaches the receiver directly (the call is there)', n_hook >= 1, (n_hook, n_hits, sql('SELECT fx_steps FROM joom_webgbooking_bookings ORDER BY id DESC LIMIT 1'), jx('tail -c 600 /var/www/html/administrator/logs/webgbooking.php 2>/dev/null')))
    check('P2 ... and the proxy saw NO connection from the webhook (nothing travels to a place the proxy would resolve again)', n_hits == 0, n_hits)
    jx("rm -f %s" % HITS)
    jx("php /tmp/mock/init.php %s >/dev/null" % ' '.join("'%s=%s'" % (k, v) for k, v in base.items()))       # Google is back
    book('hour', day(D), '10:00', email='px2@example.invalid', name='Proxy Google')
    time.sleep(2)
    check('P3 an ordinary call (Google calendar) goes through the proxy: it is still honoured where it is meant to be', hits() >= 1, hits())
finally:
    cfg_proxy(False)
    jx("pkill -f 3999 || true")
check('P4 the configuration is back as it was (no proxy lines)', jx("grep -c '$proxy_' %s" % CFGF).strip() == '0', '')
print('RESULT pass=%d fail=%d' % (RES['pass'], RES['fail']))
