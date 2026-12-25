<?php
/**
 * Test kit only: user groups and permissions of Joomla for the end-to-end tests, set through the Table classes of Joomla (nested sets right).
 *   php acl_unit.php '{"group":"wgb anna"}'                                       -> the id of the group (made under Public when missing), allowed into the administration
 *   php acl_unit.php '{"operator":5,"rules":{"webgbooking.agenda.view":{"12":1}}}' -> replaces the permissions of the operator 5 (an empty object = everything inherited)
 *   php acl_unit.php '{"clean":1}'                                                -> removes the assets of the operators and the groups "wgb ..."
 */
const _JEXEC = 1;
define('JPATH_BASE', '/var/www/html');
require_once JPATH_BASE . '/includes/defines.php';
require_once JPATH_BASE . '/includes/framework.php';
use Joomla\CMS\Factory;
use Joomla\CMS\Table\Asset;
use Joomla\CMS\Table\Usergroup;

$c = Factory::getContainer();
$c->alias('session', 'session.cli')->alias('JSession', 'session.cli')->alias(\Joomla\CMS\Session\Session::class, 'session.cli')
    ->alias(\Joomla\Session\Session::class, 'session.cli')->alias(\Joomla\Session\SessionInterface::class, 'session.cli');
Factory::$application = $c->get(\Joomla\Console\Application::class);
$db = $c->get(\Joomla\Database\DatabaseInterface::class);
$in = json_decode((string) ($argv[1] ?? ''), true) ?: [];

$rootLogin = static function (int $group, bool $on) use ($db): void {
    $a = new Asset($db);
    $a->loadByName('root.1');
    $r = json_decode((string) $a->rules, true) ?: [];
    if ($on) {
        $r['core.login.admin'][$group] = 1;
    } else {
        unset($r['core.login.admin'][$group]);
    }
    $a->rules = json_encode($r, JSON_FORCE_OBJECT);
    $a->store();
};

if (isset($in['group'])) {
    $g = new Usergroup($db);
    if (!$g->load(['title' => (string) $in['group']])) {
        $g->save(['title' => (string) $in['group'], 'parent_id' => 1]);
    }
    $rootLogin((int) $g->id, true);
    echo json_encode(['id' => (int) $g->id]), "\n";
} elseif (isset($in['operator'])) {
    $name = 'com_webgbooking.operators.' . (int) $in['operator'];
    $a    = new Asset($db);
    if (!$a->loadByName($name)) {
        $p = new Asset($db);
        $p->loadByName('com_webgbooking');
        $a = new Asset($db);
        $a->setLocation((int) $p->id, 'last-child');
        $a->name  = $name;
        $a->title = $name;
    }
    $a->rules = json_encode((array) ($in['rules'] ?? []), JSON_FORCE_OBJECT);
    echo json_encode(['ok' => $a->check() && $a->store()]), "\n";
} elseif (!empty($in['clean'])) {
    foreach ($db->setQuery("SELECT id FROM #__assets WHERE name LIKE 'com_webgbooking.operators.%'")->loadColumn() as $id) {
        (new Asset($db))->delete((int) $id);
    }
    foreach ($db->setQuery("SELECT id FROM #__usergroups WHERE title LIKE 'wgb %'")->loadColumn() as $id) {
        $rootLogin((int) $id, false);
        (new Usergroup($db))->delete((int) $id);
    }
    echo json_encode(['ok' => true]), "\n";
}
