<?php
// What PushReceiver of Studio decides for one notification, without a web server (t_v400_gcal_security.py). Argument: the headers and "method" in JSON.
const _JEXEC = 1;
$_SERVER['HTTP_HOST'] = 'localhost'; $_SERVER['PHP_SELF'] = $_SERVER['SCRIPT_NAME'] = '/index.php';
define('JPATH_BASE', '/var/www/html');
require_once JPATH_BASE . '/includes/defines.php';
require_once JPATH_BASE . '/includes/framework.php';
use Joomla\CMS\Factory;
$c = Factory::getContainer();
$c->alias('session', 'session.cli')->alias('JSession', 'session.cli')->alias(\Joomla\CMS\Session\Session::class, 'session.cli')->alias(\Joomla\Session\Session::class, 'session.cli')->alias(\Joomla\Session\SessionInterface::class, 'session.cli');
Factory::$application = $c->get(\Joomla\Console\Application::class);
require_once JPATH_LIBRARIES . '/namespacemap.php'; (new JNamespacePsr4Map())->load();
$a = json_decode($argv[1] ?? '{}', true);
$s = new \WebG\Plugin\Webgbooking\Studio\Sync\ChannelStore($c->get(\Joomla\Database\DatabaseInterface::class));
echo json_encode((new \WebG\Plugin\Webgbooking\Studio\Sync\PushReceiver($s))->receive($a['method'] ?? 'POST', $a)), "\n";
