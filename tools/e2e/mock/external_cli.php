<?php
// A change made in Google handed to the engine in a process of its own (t_v400_gcal_copy.py). Arguments: booking, decision, change (JSON). With "stale" the booking
// changes on the site between the reading and the writing.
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
$e = $app->bootPlugin('webgbooking', 'system');
[$id, $what, $in] = [(int) $argv[1], (string) $argv[2], json_decode((string) ($argv[3] ?? '{}'), true)];
if (!empty($in['stale'])) {
    $db  = $c->get(\Joomla\Database\DatabaseInterface::class);
    $row = (new ReflectionMethod($e, 'externalRow'))->invoke($e, $db, $id);
    $db->setQuery('UPDATE #__webgbooking_bookings SET seq = COALESCE(seq, 0) + 1 WHERE id = ' . $id)->execute();
    $r = (new ReflectionMethod($e, 'externalCancel'))->invoke($e, $row);
} else {
    $r = $e->applyExternal($id, $what, $in);
}
echo json_encode(['r' => $r]), "\n";
