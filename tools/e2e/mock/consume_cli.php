<?php
// One reading of a followed calendar in a process of its own, to run more than one at the same time (t_v400_sync.py). Argument: the id of the channel row.
const _JEXEC = 1;
$_SERVER['HTTP_HOST'] = 'localhost'; $_SERVER['PHP_SELF'] = $_SERVER['SCRIPT_NAME'] = '/index.php';
define('JPATH_BASE', '/var/www/html');
require_once JPATH_BASE . '/includes/defines.php';
require_once JPATH_BASE . '/includes/framework.php';
use Joomla\CMS\Factory;
$c = Factory::getContainer();
$c->alias('session', 'session.cli')->alias('JSession', 'session.cli')->alias(\Joomla\CMS\Session\Session::class, 'session.cli')->alias(\Joomla\Session\Session::class, 'session.cli')->alias(\Joomla\Session\SessionInterface::class, 'session.cli');
$app = $c->get(\Joomla\Console\Application::class); Factory::$application = $app;
require_once JPATH_LIBRARIES . '/namespacemap.php'; (new JNamespacePsr4Map())->load();
$app->bootPlugin('webgbooking', 'system');
(new \WebG\Plugin\Webgbooking\Studio\Sync\Sync($c->get(\Joomla\Database\DatabaseInterface::class)))->consumer()->consume((int) ($argv[1] ?? 0));
