<?php
// What the staff does, asked to the engine in a process of its own (t_v390_docker.py). Arguments: <what>=<json>, one line of JSON for each answer.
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
$g = \WebG\Plugin\System\Webgbooking\Service\StaffScope::unrestricted();
$e = $app->bootPlugin('webgbooking', 'system');
foreach (\array_slice($argv, 1) as $a) {
    [$what, $j] = explode('=', $a, 2); $in = json_decode($j, true);
    $r = match ($what) {
        'slots'   => $e->adminNewSlots((int) $in['service'], $in['from'], 14, $g, (int) ($in['op'] ?? 0)),
        'create'  => $e->adminCreateBooking($in + ['scope' => $g]),
        'move'    => $e->adminRescheduleBooking((int) $in['id'], $in['date'], $in['time'], (bool) ($in['notify'] ?? false), $g, (int) ($in['operator'] ?? 0)),
        'edit'    => $e->adminEditBooking((int) $in['id'], $in['in'], $g, '', (bool) ($in['resend'] ?? false)),
        'confirm' => $e->adminConfirmBooking((int) $in['id']),
        'cancel'  => $e->adminCancelBooking((int) $in['id'], $g, (bool) ($in['notify'] ?? true)),
    };
    echo json_encode($r, JSON_UNESCAPED_UNICODE | JSON_PARTIAL_OUTPUT_ON_ERROR), "\n";
}
