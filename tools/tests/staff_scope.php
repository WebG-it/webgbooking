<?php
/**
 * Pure tests of StaffScope (S1-7, roles with a scope): what the rows give at each level, which bookings are in the scope, the SQL condition
 * (only whole numbers inside, never text), operators of a scope, hostile rows. Run: php tools/tests/staff_scope.php (prints "STAFF OK n/n")
 */
define('_JEXEC', 1);
require __DIR__ . '/../../src/plg_system_webgbooking/src/Service/StaffScope.php';
use WebG\Plugin\System\Webgbooking\Service\StaffScope as S;

$n = 0; $ok = 0;
function t(string $name, bool $c, $extra = '') { global $n, $ok; $n++; if ($c) { $ok++; } else { echo "FAIL $name " . json_encode($extra) . "\n"; } }

$rows = [
    ['scope' => 'operator', 'scope_id' => '3', 'level' => 'edit'],
    ['scope' => 'operator', 'scope_id' => 5, 'level' => 'view'],
    ['scope' => 'location', 'scope_id' => 2, 'level' => 'view'],
];
$v = S::build($rows, 'view');
t('view: both operators and the location', $v['operators'] === [3, 5] && $v['locations'] === [2] && !$v['all'] && $v['restricted'], $v);
$e = S::build($rows, 'edit');
t('edit: only the row at edit', $e['operators'] === [3] && $e['locations'] === [] && !$e['all'], $e);
$m = S::build($rows, 'manage');
t('manage: nothing', $m['operators'] === [] && $m['locations'] === [] && !$m['all'], $m);
t('all row', S::build([['scope' => 'all', 'scope_id' => null, 'level' => 'manage']], 'manage')['all'] === true);
t('all row at view does not give manage', S::build([['scope' => 'all', 'scope_id' => null, 'level' => 'view']], 'manage')['all'] === false);
t('no rows = denied (the caller decides "no role")', S::build([], 'view') === S::denied());
t('rows as objects', S::build([(object) ['scope' => 'operator', 'scope_id' => '9', 'level' => 'view']], 'view')['operators'] === [9]);

// hostile or broken rows give nothing, never "all"
foreach ([
    'unknown scope' => ['scope' => 'everything', 'scope_id' => 1, 'level' => 'manage'],
    'scope in capitals' => ['scope' => 'ALL', 'scope_id' => null, 'level' => 'manage'],
    'unknown level' => ['scope' => 'all', 'scope_id' => null, 'level' => 'god'],
    'empty level' => ['scope' => 'all', 'scope_id' => null, 'level' => ''],
    'operator without id' => ['scope' => 'operator', 'scope_id' => null, 'level' => 'manage'],
    'operator id 0' => ['scope' => 'operator', 'scope_id' => 0, 'level' => 'manage'],
    'operator id negative' => ['scope' => 'operator', 'scope_id' => -4, 'level' => 'manage'],
    'operator id text' => ['scope' => 'operator', 'scope_id' => '1 OR 1=1', 'level' => 'manage'],
    'location id text' => ['scope' => 'location', 'scope_id' => 'x', 'level' => 'manage'],
    'missing fields' => [],
] as $name => $r) {
    $s = S::build([$r], 'view');
    t("hostile row ($name) gives nothing", !$s['all'] && !$s['operators'] && !$s['locations'], $s);
}

// allows
$sc = S::build($rows, 'view');
t('allows: booking of an operator in the scope', S::allows($sc, 3, null));
t('allows: booking of another operator and no location', !S::allows($sc, 4, null));
t('allows: booking of another operator in a location of the scope', S::allows($sc, 4, 2));
t('allows: no operator, no location (old row) is not in a limited scope', !S::allows($sc, null, null));
t('allows: operator 0', !S::allows($sc, 0, 0));
t('allows: all', S::allows(S::unrestricted(), null, null));
t('allows: denied', !S::allows(S::denied(), 3, 2));
t('allowsOperator: the operator of the scope', S::allowsOperator($sc, 5) && !S::allowsOperator($sc, 6));
t('allowsOperator: a location never gives an operator', !S::allowsOperator(S::build([['scope' => 'location', 'scope_id' => 2, 'level' => 'manage']], 'view'), 2));
t('allowsOperator: all', S::allowsOperator(S::unrestricted(), 99));
t('operatorsOf filters', S::operatorsOf($sc, [3, 4, 5, '6', 0, -1]) === [3, 5]);
t('operatorsOf for all keeps the valid ones', S::operatorsOf(S::unrestricted(), [3, 0, '7', -2]) === [3, 7]);

// SQL condition
t('condition: all = no limit', S::condition(S::unrestricted(), 'op', 'loc') === null);
t('condition: operators and locations', S::condition($sc, '`operator_id`', '`location_id`') === '(`operator_id` IN (3,5) OR `location_id` IN (2))', S::condition($sc, '`operator_id`', '`location_id`'));
t('condition: only operators', S::condition(S::build([['scope' => 'operator', 'scope_id' => 3, 'level' => 'view']], 'view'), 'o', 'l') === '(o IN (3))');
t('condition: nothing = false', S::condition(S::denied(), 'o', 'l') === '(1 = 0)');
$tampered = ['restricted' => true, 'all' => false, 'operators' => ['3', '1 OR 1=1', "4'); DROP TABLE x;--", -1, 0, 3.9], 'locations' => ['x']];
$cnd = S::condition($tampered, 'o', 'l');
t('condition: only whole numbers get in, whatever the array holds', preg_match('/^\(o IN \(\d+(,\d+)*\)\)$/', (string) $cnd) === 1 && strpos((string) $cnd, 'DROP') === false, $cnd);
t('condition: a scope with "all" absent and key missing is false, not open', S::condition([], 'o', 'l') === '(1 = 0)');
t('allows: a scope with no keys allows nothing', !S::allows([], 3, 2));

// S1-12: the level "none" gives nothing at any level asked, alone or next to a real role
$none = ['scope' => 'all', 'scope_id' => null, 'level' => S::LEVEL_NONE];
t('level none alone: nothing at view, edit and manage', S::build([$none], 'view') === S::denied() && S::build([$none], 'edit') === S::denied() && S::build([$none], 'manage') === S::denied());
t('level none next to a real role adds nothing', S::build([$none, ['scope' => 'operator', 'scope_id' => 3, 'level' => 'edit']], 'view')['operators'] === [3] && S::build([$none, ['scope' => 'operator', 'scope_id' => 3, 'level' => 'edit']], 'view')['all'] === false);

echo $ok === $n ? "STAFF OK $ok/$n\n" : "STAFF FAIL $ok/$n\n";
exit($ok === $n ? 0 : 1);
