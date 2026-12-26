<?php
/**
 * Pure tests of Windows for the place of an operator (0.38.0): who has no hours of his own follows the opening hours of his place, the service's own
 * hours and weekdays still limit him, the special days of the place reach him and his own win, an inactive place takes nobody.
 * Run: php tools/tests/place_hours.php (prints "PLACE OK n/n")
 */
define('_JEXEC', 1);
require __DIR__ . '/../../src/plg_system_webgbooking/src/Availability/Windows.php';
use WebG\Plugin\System\Webgbooking\Availability\Windows as W;

$n = 0; $ok = 0;
function t(string $name, $got, $want) { global $n, $ok; $n++; if ($got === $want) { $ok++; } else { echo "FAIL $name " . json_encode($got) . ' want ' . json_encode($want) . "\n"; } }

$week = W::parseLocationHours('{"1":[[480,780],[840,1140]],"2":[[480,780]],"6":[[540,720]]}'); // Mon with a pause, Tue morning, Sat morning
$base = ['operatorId' => 7, 'locationId' => 2, 'defaultLocationId' => 1, 'siteStart' => 540, 'siteEnd' => 1080, 'siteDays' => [1, 2, 3, 4, 5],
    'locations' => [1 => ['hours' => null, 'tz' => null], 2 => ['hours' => $week, 'tz' => null], 3 => ['hours' => null, 'tz' => null, 'off' => true]]];
$f = static fn(string $day, array $x = []): array => W::forDay(['day' => $day] + $x + $GLOBALS['base']);
[$mon, $tue, $wed, $sat] = ['2027-01-11', '2027-01-12', '2027-01-13', '2027-01-16'];

$all  = W::parseLocationHours('{"0":[],"1":[[480,780]],"2":[],"3":[],"4":[],"5":[],"6":[[540,720]]}'); // as the panel writes it: every day is there
t('a week with all its days', [$all[1], $all[6], $all[0]], [[[480, 780]], [[540, 720]], []]);
t('a list is not a week', W::parseLocationHours('[[480,780]]'), null);

t('inherits both stretches of the place', $f($mon), [[480, 780], [840, 1140]]);
t('a day the place is open and the site is not', $f($sat), [[540, 720]]);
t('a day the place is closed and the site is open', $f($wed), []);
t('a place with no hours: the site, as before', $f($wed, ['locationId' => 1]), [[540, 1080]]);
t('no place named: the default place', $f($wed, ['locationId' => 0]), [[540, 1080]]);
t('the service has its own hours: both', $f($mon, ['serviceHours' => true, 'siteStart' => 600, 'siteEnd' => 900]), [[600, 780], [840, 900]]);
t('the service has its own weekdays', $f($mon, ['serviceDays' => true, 'siteDays' => [2]]), []);
t('the weekdays of the site do not limit the place', $f($sat, ['siteDays' => [1]]), [[540, 720]]);
$x = static fn(array $r): array => $r + ['id' => 1, 'date_from' => '2027-01-11', 'date_to' => '2027-01-11', 'start_min' => null, 'end_min' => null, 'location_id' => null];
t('a special day of the place closes who inherits', $f($mon, ['exceptions' => [$x(['scope' => 'location', 'scope_id' => 2, 'kind' => 'closed'])]]), []);
t('a special day of another place does not', $f($mon, ['exceptions' => [$x(['scope' => 'location', 'scope_id' => 1, 'kind' => 'closed'])]]), [[480, 780], [840, 1140]]);
t('his own special day wins over the one of the place', $f($mon, ['exceptions' => [$x(['scope' => 'location', 'scope_id' => 2, 'kind' => 'closed']), $x(['id' => 2, 'scope' => 'operator', 'scope_id' => 7, 'kind' => 'open', 'start_min' => 600, 'end_min' => 660])]]), [[600, 660]]);
t('a holiday of his own', $f($mon, ['exceptions' => [$x(['scope' => 'operator', 'scope_id' => 7, 'kind' => 'closed'])]]), []);
t('a holiday of a colleague', $f($mon, ['exceptions' => [$x(['scope' => 'operator', 'scope_id' => 8, 'kind' => 'closed'])]]), [[480, 780], [840, 1140]]);
$own = ['own' => true, 'shifts' => [['weekday' => 1, 'start_min' => 420, 'end_min' => 900, 'location_id' => null]]];
t('his own hours stay inside his place', $f($mon, $own), [[480, 780], [840, 900]]);
t('his own hours: a special day of his place reaches a row with no place', $f($mon, $own + ['exceptions' => [$x(['scope' => 'location', 'scope_id' => 2, 'kind' => 'closed'])]]), []);
t('a day he does not work', $f($tue, $own), []);
t('an inactive place takes nobody', $f($mon, ['locationId' => 3]), []);
t('... not even with a special opening', $f($mon, ['locationId' => 3, 'exceptions' => [$x(['scope' => 'operator', 'scope_id' => 7, 'kind' => 'open', 'start_min' => 600, 'end_min' => 660])]]), []);
echo $ok === $n ? "PLACE OK $ok/$n\n" : "PLACE FAIL $ok/$n\n";
exit($ok === $n ? 0 : 1);
