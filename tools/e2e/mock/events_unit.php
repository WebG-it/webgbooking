<?php
// events_unit.php <op> [json] : calls the services of the core 0.37.0 inside the Joomla CLI and prints one JSON line. Test kit only.
const _JEXEC = 1;
$_SERVER['HTTP_HOST'] = 'joomla.invalid'; $_SERVER['SCRIPT_NAME'] = $_SERVER['PHP_SELF'] = '/index.php';      // as the command line of Joomla does: without an address the action log cannot build its links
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

$op  = $argv[1] ?? '';
$arg = json_decode($argv[2] ?? 'null', true);
$out = null;
switch ($op) {
    case 'caps':
        $out = ['all' => S\Capabilities::all(), 'declared' => S\Capabilities::declared(), 'off' => S\Capabilities::packsOff(), 'limits' => S\Capabilities::limits()];
        break;
    case 'licence':
        $out = S\Licence::status((string) $arg);
        $out['on'] = S\Licence::isActive((string) $arg);
        $out['readOnly'] = S\Licence::readOnly((string) $arg);
        $out['public'] = S\Licence::publicBookingWhenOff();
        break;
    case 'normalise':
        $out = S\Licence::normalise($arg['pack'], $arg['raw'], $arg['now'] ?? null);
        break;
    case 'elements':
        $dir = JPATH_PLUGINS . '/system/webgbooking/yootheme';
        $out = S\ElementRegistry::all($dir);
        foreach ($out as &$el) {
            $el['exists'] = is_file($el['path']);
            if (!$el['active']) {
                $cfg = include $el['path'];
                $el['cfg_name'] = $cfg['name'] ?? '';
                $el['tpl_exists'] = is_file($cfg['templates']['render'] ?? '') && is_file($cfg['templates']['content'] ?? '');
                $ob = '';
                ob_start();
                include $cfg['templates']['render'];
                $el['render'] = ob_get_clean();
            }
        }
        break;
    case 'menu':
        $out = ['items' => S\AdminMenu::items(), 'html' => S\AdminMenu::render()];
        break;
    case 'labels':
        S\Labels::reset();
        $out = ['sector' => S\Labels::sector(), 'op' => S\Labels::fill('%operator%|%operators%|%customer%|%customers%|%location%|%locations%|%resource%|%resources%|%service%|%services%'), 'agenda' => S\Labels::text('Agenda %operators%')];
        break;
    case 'external':
        $e = new E\ExternalChangeEvent((object) ['id' => 1], ['start' => 'x']);
        $e->decide('nonsense');
        $a = $e->getDecision();
        $e->decide('review');
        $out = ['before' => $a, 'after' => $e->getDecision(), 'name' => $e->getName()];
        break;
    case 'event_rules':
        // typed events keep their contract without any listener
        $cand = new WebG\Plugin\System\Webgbooking\Availability\Candidate([[0, 1]], [], [], 1);
        $ce = new E\CandidatesEvent('2026-12-07', ['a' => $cand, 'b' => $cand]);
        $ce->setCandidates(['b' => $cand, 'z' => $cand, 'a' => new WebG\Plugin\System\Webgbooking\Availability\Candidate([[0, 2]])]);
        $se = new E\SlotsFilterEvent('2026-12-07', ['site' => ['09:00', '09:30']]);
        $se->setSlots(['site' => ['09:30', '10:00'], 'other' => ['x']]);
        $be = new E\BeforeBookEvent((object) ['a' => 1], '2026-12-07', '09:00');
        $be->set('operator_id', '12');
        $be->set('operator_id', -3);
        $be->set('location_id', 'abc');
        $be->set('sync_state', 'bogus');
        $be->set('status', 'confirmed');
        $be->refuse('first');
        $be->refuse('second');
        $st = new E\StepListEvent([['id' => 'day', 'label' => 'Day']]);
        $st->setSteps([['id' => 'Bad Id', 'label' => 'x'], ['id' => 'time', 'label' => 'T'], ['id' => 'time', 'label' => 'dup']]);
        $st2 = new E\StepListEvent([['id' => 'day', 'label' => 'Day']]);
        $st2->setSteps([['id' => 'Bad', 'label' => 'x']]);
        $be2 = new E\BuilderElementsEvent();
        $be2->add('studio', 'wgb_booking', '/x');
        $be2->add('Studio', 'wgb_a', '/x');
        $be2->add('studio', 'other', '/x');
        $be2->add('studio', 'wgb_ok', '/x');
        $af = new E\AfterBookEvent((object) ['id' => 5], 'nonsense');
        $af->getBooking()->id = 99;
        $out = [
            'cands' => array_keys($ce->getCandidates()),
            'cands_same' => $ce->getCandidates()['b'] === $cand,
            'slots' => $se->getSlots(),
            'before' => [$be->getChanges(), $be->isRefused(), $be->getMessage()],
            'steps' => array_column($st->getSteps(), 'id'),
            'steps_keep' => array_column($st2->getSteps(), 'id'),
            'elements' => array_column($be2->getElements(), 'name'),
            'origin' => [$af->getOrigin(), $af->getBooking()->id],
        ];
        break;
    case 'pack':
        // 0.38.0 S1-4: an onWebgbookingAdminPack event as the controller of the component would send it, answered by the packages installed
        $_POST = $arg['post'] ?? [];
        $ev = new E\PackAdminEvent((string) ($arg['pack'] ?? 'studio'), (string) ($arg['mode'] ?? 'submit'), (string) ($arg['view'] ?? 'operators'), new \Joomla\Input\Input(), !empty($arg['readOnly']), (array) ($arg['caps'] ?? []), (array) ($arg['can'] ?? ['create' => true, 'edit' => true, 'state' => true]));
        try {
            $ev  = S\Events::adminPack($ev);
            $out = ['handled' => $ev->isHandled(), 'redirect' => $ev->getRedirect()];
        } catch (\Throwable $x) {
            $out = ['exception' => get_class($x), 'code' => $x->getCode()];
        }
        break;
    case 'engine':
        $eng = $app->bootPlugin('webgbooking', 'system');
        $out = isset($arg['id']) ? ($arg['m'] === 'adminCancelBooking' ? $eng->adminCancelBooking((int) $arg['id'], \WebG\Plugin\System\Webgbooking\Service\StaffScope::unrestricted()) : $eng->{$arg['m']}((int) $arg['id'])) : $eng->{$arg['m']}();
        break;
    case 'tick':
        // Studio 1.1 G1: two packages, the first one fails: the second still has its turn
        S\Events::listening(E\TickEvent::NAME);
        $app->getDispatcher()->addListener(E\TickEvent::NAME, static function () { throw new \LogicException('first one fails'); }, 5);
        $app->getDispatcher()->addListener(E\TickEvent::NAME, static function (E\TickEvent $e) { $e->report('second', 4); $e->report('second', -3, -1); }, 1);
        $out = S\Events::tick();
        break;
    case 'status_changed':
        // the model is the admin's: it acts for a user (roles with a scope, S1-7), here the super user of the test site
        $app->loadIdentity(Factory::getContainer()->get(\Joomla\CMS\User\UserFactoryInterface::class)->loadUserByUsername('admin'));
        $m = new WebG\Component\Webgbooking\Administrator\Model\BookingModel([], new \Joomla\CMS\MVC\Factory\MVCFactory('WebG\Component\Webgbooking'));
        $m->setDatabase(Factory::getContainer()->get(\Joomla\Database\DatabaseInterface::class));
        $out = ['n' => $m->setStatus($arg['ids'], $arg['status'])];
        break;
}
echo json_encode($out) . "\n";
