<?php
/**
 * Pure tests of StaffScope (S1-7, permissions of Joomla): what the answers of Joomla give, which bookings are in the scope, the SQL condition
 * (only whole numbers inside, never text), operators of a scope, hostile rows. Run: php tools/tests/staff_scope.php (prints "STAFF OK n/n")
 */
define('_JEXEC', 1);
require __DIR__ . '/../../src/plg_system_webgbooking/src/Service/StaffScope.php';
use WebG\Plugin\System\Webgbooking\Service\StaffScope as S;

$n = 0; $ok = 0;
function t(string $name, bool $c, $extra = '') { global $n, $ok; $n++; if ($c) { $ok++; } else { echo "FAIL $name " . json_encode($extra) . "\n"; } }

// compose: what Joomla answered, operator by operator
t('allowed on the component and on every operator = everything', S::compose(true, [3, 4], [3, 4]) === S::unrestricted());
t('allowed on the component, denied on one = the others only', S::compose(true, [3, 4, 5], [5, 3]) === ['operators' => [3, 5]] + S::denied());
t('not allowed on the component but on every operator = a list, never everything', S::compose(false, [3, 4], [3, 4])['all'] === false && S::compose(false, [3, 4], [3, 4])['operators'] === [3, 4]);
t('nothing allowed = denied', S::compose(false, [3, 4], []) == S::denied() && S::compose(true, [3], []) == S::denied());
t('no operators on the site: the component decides', S::compose(true, [], []) === S::unrestricted() && S::compose(false, [], []) == S::denied());
t('an operator that does not exist is not given', S::compose(false, [3], [3, 99])['operators'] === [3]);
t('hostile ids give nothing', S::compose(false, [3, 0, -1, 'x'], ['x', 0, -1, '1 OR 1=1']) == S::denied());

// allows
$sc = ['operators' => [3, 5], 'locations' => [2]] + S::denied();
t('allows: booking of an operator in the scope', S::allows($sc, 3, null));
t('allows: booking of another operator and no location', !S::allows($sc, 4, null));
t('allows: booking of another operator in a location of the scope', S::allows($sc, 4, 2));
t('allows: no operator, no location (old row) is not in a limited scope', !S::allows($sc, null, null));
t('allows: operator 0', !S::allows($sc, 0, 0));
t('allows: all', S::allows(S::unrestricted(), null, null));
t('allows: denied', !S::allows(S::denied(), 3, 2));
t('allowsOperator: the operator of the scope', S::allowsOperator($sc, 5) && !S::allowsOperator($sc, 6));
t('allowsOperator: a location never gives an operator', !S::allowsOperator(['locations' => [2]] + S::denied(), 2));
t('allowsOperator: all', S::allowsOperator(S::unrestricted(), 99));
t('operatorsOf filters', S::operatorsOf($sc, [3, 4, 5, '6', 0, -1]) === [3, 5]);
t('operatorsOf for all keeps the valid ones', S::operatorsOf(S::unrestricted(), [3, 0, '7', -2]) === [3, 7]);

// SQL condition
t('condition: all = no limit', S::condition(S::unrestricted(), 'op', 'loc') === null);
t('condition: operators and locations', S::condition($sc, '`operator_id`', '`location_id`') === '(`operator_id` IN (3,5) OR `location_id` IN (2))', S::condition($sc, '`operator_id`', '`location_id`'));
t('condition: only operators', S::condition(['operators' => [3]] + S::denied(), 'o', 'l') === '(o IN (3))');
t('condition: nothing = false', S::condition(S::denied(), 'o', 'l') === '(1 = 0)');
$tampered = ['restricted' => true, 'all' => false, 'operators' => ['3', '1 OR 1=1', "4'); DROP TABLE x;--", -1, 0, 3.9], 'locations' => ['x']];
$cnd = S::condition($tampered, 'o', 'l');
t('condition: only whole numbers get in, whatever the array holds', preg_match('/^\(o IN \(\d+(,\d+)*\)\)$/', (string) $cnd) === 1 && strpos((string) $cnd, 'DROP') === false, $cnd);
t('condition: a scope with "all" absent and key missing is false, not open', S::condition([], 'o', 'l') === '(1 = 0)');
t('allows: a scope with no keys allows nothing', !S::allows([], 3, 2));

echo $ok === $n ? "STAFF OK $ok/$n\n" : "STAFF FAIL $ok/$n\n";
exit($ok === $n ? 0 : 1);
