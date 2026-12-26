<?php
const _JEXEC = 1;
$_SERVER['HTTP_HOST'] = 'prova.invalid'; $_SERVER['PHP_SELF'] = $_SERVER['SCRIPT_NAME'] = '/index.php';   // as the command line of Joomla does
define('JPATH_BASE', (getenv('WGB_LOCAL_DIR') ?: __DIR__) . '/site');
require_once JPATH_BASE . '/includes/defines.php';
require_once JPATH_BASE . '/includes/framework.php';
use Joomla\CMS\Factory;
$c = Factory::getContainer();
$c->alias('session', 'session.cli')->alias('JSession', 'session.cli')->alias(\Joomla\CMS\Session\Session::class, 'session.cli')->alias(\Joomla\Session\Session::class, 'session.cli')->alias(\Joomla\Session\SessionInterface::class, 'session.cli');
$app = $c->get(\Joomla\Console\Application::class); Factory::$application = $app;
$db = $c->get(\Joomla\Database\DatabaseInterface::class);
// only in this process: the mail is on, and php.ini sends it to the pretend server of the test
$app->getConfig()->set('mailonline', true); $app->getConfig()->set('mailfrom', 'sito@example.invalid'); $app->getConfig()->set('fromname', 'Prova');
require_once JPATH_LIBRARIES . '/namespacemap.php'; (new JNamespacePsr4Map())->load();
$g = \WebG\Plugin\System\Webgbooking\Service\StaffScope::unrestricted();
$e = $app->bootPlugin('webgbooking', 'system');
foreach (\array_slice($argv, 1) as $a) { [$id, $tell] = explode(':', $a); echo json_encode($e->adminCancelBooking((int) $id, $g, $tell === '1')), "\n"; }
