<?php
// sec_unit.php <op> [json] : calls the engine and the scope of the core 0.38.0 (S1-12 prove ostili) inside the Joomla CLI and prints one JSON line. Test kit only.
const _JEXEC = 1;
define('JPATH_BASE', '/var/www/html');
require_once JPATH_BASE . '/includes/defines.php';
require_once JPATH_BASE . '/includes/framework.php';
use Joomla\CMS\Factory;

$c = Factory::getContainer();
$c->alias('session', 'session.cli')->alias('JSession', 'session.cli')->alias(\Joomla\CMS\Session\Session::class, 'session.cli')->alias(\Joomla\Session\Session::class, 'session.cli')->alias(\Joomla\Session\SessionInterface::class, 'session.cli');
$app = $c->get(\Joomla\Console\Application::class);
Factory::$application = $app;
$app->createExtensionNamespaceMap();
$lang = $argv[3] ?? 'it-IT';
if ($lang !== 'en-GB') {
    $l = Factory::getContainer()->get(\Joomla\CMS\Language\LanguageFactoryInterface::class)->createLanguage($lang, false);
    Factory::$language = $l;
    (function () use ($l) { $this->language = $l; })->call($app);
}
use WebG\Plugin\System\Webgbooking\Service as S;
use WebG\Plugin\System\Webgbooking\Event as E;

use WebG\Plugin\System\Webgbooking\Service\StaffScope;

$app->loadIdentity(Factory::getContainer()->get(\Joomla\CMS\User\UserFactoryInterface::class)->loadUserByUsername('admin'));
$db  = Factory::getContainer()->get(\Joomla\Database\DatabaseInterface::class);
$op  = $argv[1] ?? '';
$arg = json_decode($argv[2] ?? 'null', true);
$out = null;
$userOf = static fn(string $n) => Factory::getContainer()->get(\Joomla\CMS\User\UserFactoryInterface::class)->loadUserByUsername($n);
switch ($op) {
    case 'scope': // the scope of a user for view and edit
        StaffScope::reset();
        $u   = $userOf($arg['user']);
        $out = ['view' => StaffScope::forView($db, $u), 'edit' => StaffScope::forEdit($db, $u)];
        break;
    case 'noscope': // the three write methods of the engine with no scope: all forbidden
        $eng = $app->bootPlugin('webgbooking', 'system');
        $out = [
            'create'     => $eng->adminCreateBooking(['service' => $arg['service'], 'operator' => $arg['operator'], 'date' => $arg['date'], 'time' => $arg['time'], 'name' => 'Senza ambito', 'email' => 'nos@example.invalid']),
            'reschedule' => $eng->adminRescheduleBooking((int) $arg['id'], $arg['date'], $arg['time']),
            'cancel'     => $eng->adminCancelBooking((int) $arg['id']),
        ];
        break;
    case 'reschedule': // with a scope given as json
        $eng = $app->bootPlugin('webgbooking', 'system');
        $out = $eng->adminRescheduleBooking((int) $arg['id'], $arg['date'], $arg['time'], false, $arg['scope']);
        break;
    case 'cancel':
        $eng = $app->bootPlugin('webgbooking', 'system');
        $out = $eng->adminCancelBooking((int) $arg['id'], $arg['scope']);
        break;
}
echo json_encode($out) . "\n";
