<?php
const _JEXEC = 1;
define('JPATH_BASE', (getenv('WGB_LOCAL_DIR') ?: __DIR__) . '/site');
require_once JPATH_BASE . '/includes/defines.php';
require_once JPATH_BASE . '/includes/framework.php';
use Joomla\CMS\Factory;
$c = Factory::getContainer();
$c->alias('session', 'session.cli')->alias('JSession', 'session.cli')->alias(\Joomla\CMS\Session\Session::class, 'session.cli')->alias(\Joomla\Session\Session::class, 'session.cli')->alias(\Joomla\Session\SessionInterface::class, 'session.cli');
$app = $c->get(\Joomla\Console\Application::class); Factory::$application = $app;
$db = $c->get(\Joomla\Database\DatabaseInterface::class);
$pw = getenv('ACL_PW');
$gid = [];
foreach (['wgb Segreteria','wgb Medico','wgb Niente','wgb Escluso'] as $t) {
    $g = new \Joomla\CMS\Table\Usergroup($db);
    if (!$g->load(['title' => $t])) { $g->save(['title' => $t, 'parent_id' => 1]); }
    $gid[$t] = (int) $g->id;
}
$set = function (string $name, array $add) use ($db) {
    $a = new \Joomla\CMS\Table\Asset($db); $a->loadByName($name); $r = json_decode($a->rules, true) ?: [];
    foreach ($add as $act => $gs) foreach ($gs as $g => $v) { $r[$act][$g] = $v; }
    $a->rules = json_encode($r, JSON_FORCE_OBJECT); $a->store();
};
[$s,$m,$n,$x] = array_values($gid);
$set('root.1', ['core.login.admin' => [$s=>1,$m=>1,$n=>1,$x=>1]]);
$set('com_webgbooking', ['core.manage' => [$s=>1,$m=>1,$n=>1,$x=>1], 'webgbooking.agenda.view' => [$s=>1,$x=>1], 'webgbooking.booking.edit' => [$s=>1,$x=>1]]);
$db->setQuery("DELETE FROM #__assets WHERE name LIKE 'com_webgbooking.operators.%'")->execute();
foreach (['t_super'=>8,'t_mgr'=>7,'t_seg'=>$s,'t_med'=>$m,'t_nil'=>$n,'t_esc'=>$x] as $u => $g) {
    $id = (int) $db->setQuery('SELECT id FROM #__users WHERE username=' . $db->quote($u))->loadResult();
    $o = (object) ['id'=>$id ?: null,'name'=>$u,'username'=>$u,'email'=>$u.'@example.invalid','password'=>password_hash($pw, PASSWORD_BCRYPT),'block'=>0,'params'=>'{}','registerDate'=>'2026-12-24 00:00:00'];
    if ($id) { $db->updateObject('#__users', $o, 'id'); } else { unset($o->id); $db->insertObject('#__users', $o); $id = (int) $db->insertid(); }
    $db->setQuery("DELETE FROM #__user_usergroup_map WHERE user_id=$id")->execute();
    $db->setQuery("INSERT INTO #__user_usergroup_map (user_id,group_id) VALUES ($id,$g)")->execute();
}
echo json_encode($gid), "\n";
