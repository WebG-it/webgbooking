<?php
/**
 * Pure tests of Availability\Windows (no Joomla, no database): php windows_pure.php <path to Windows.php>
 * Prints "PASS name" / "FAIL name" and ends with "RESULT pass=N fail=M".
 */
define('_JEXEC', 1);
require $argv[1];

use WebG\Plugin\System\Webgbooking\Availability\Windows;

$GLOBALS['n_ok'] = 0;
$GLOBALS['n_ko'] = 0;
function ok(string $name, bool $cond, $detail = null): void
{
    if ($cond) {
        $GLOBALS['n_ok']++;
        echo "PASS $name\n";
    } else {
        $GLOBALS['n_ko']++;
        echo "FAIL $name " . json_encode($detail) . "\n";
    }
}

$UTC  = new DateTimeZone('UTC');
$ROME = new DateTimeZone('Europe/Rome');
$NY   = new DateTimeZone('America/New_York');

/** 2026-06-01 is a Monday, 06-06 a Saturday. */
function win(array $o = []): array
{
    global $ROME;
    $c = array_merge([
        'day' => '2026-06-01', 'operatorId' => 0, 'resourceId' => 0, 'locationId' => 1, 'defaultLocationId' => 1,
        'siteStart' => 540, 'siteEnd' => 1080, 'siteDays' => [1, 2, 3, 4, 5], 'own' => false, 'shifts' => [], 'locations' => [1 => ['hours' => null, 'tz' => null]], 'exceptions' => [],
    ], $o);
    return Windows::forDay($c, $ROME);
}
function ex(string $scope, int $sid, string $from, string $to, ?int $s, ?int $e, string $kind = 'closed', int $loc = 0, int $id = 1): array
{
    return ['id' => $id, 'scope' => $scope, 'scope_id' => $sid, 'date_from' => $from, 'date_to' => $to, 'start_min' => $s, 'end_min' => $e, 'kind' => $kind, 'location_id' => $loc ?: null];
}
function sh(int $wd, int $s, int $e, ?int $loc = null, ?string $vf = null, ?string $vt = null): array
{
    return ['weekday' => $wd, 'start_min' => $s, 'end_min' => $e, 'location_id' => $loc, 'valid_from' => $vf, 'valid_to' => $vt];
}

// ---- parity: nothing configured
ok('P1 empty tables, working day: the single window of the site', win() === [[540, 1080]], win());
ok('P2 empty tables, closed weekday: no window', win(['day' => '2026-06-06']) === [], win(['day' => '2026-06-06']));
ok('P3 a service with other hours and days', win(['siteStart' => 600, 'siteEnd' => 720, 'siteDays' => [6], 'day' => '2026-06-06']) === [[600, 720]]);
ok('P4 operator who follows the site (own = false) with a schedule is ignored', win(['operatorId' => 5, 'shifts' => [sh(1, 100, 200)]]) === [[540, 1080]]);

// ---- several shifts, pauses
$own = ['operatorId' => 5, 'own' => true];
$w = win($own + ['shifts' => [sh(1, 540, 780), sh(1, 840, 1080)]]);
ok('S1 two shifts on one day = a lunch break', $w === [[540, 780], [840, 1080]], $w);
$w = win($own + ['shifts' => [sh(1, 840, 1080), sh(1, 540, 780), sh(2, 0, 1440)]]);
ok('S2 shifts come out sorted, other weekdays are not mixed in', $w === [[540, 780], [840, 1080]], $w);
$w = win($own + ['shifts' => [sh(1, 540, 780), sh(1, 780, 900), sh(1, 850, 1000)]]);
ok('S3 touching and overlapping shifts merge', $w === [[540, 1000]], $w);
ok('S4 an operator with his own hours works on a day the site is closed (as in 0.37.0)', win($own + ['day' => '2026-06-06', 'shifts' => [sh(6, 600, 720)]]) === [[600, 720]]);
ok('S5 own hours but no row that day: closed, not the site hours', win($own + ['shifts' => [sh(2, 600, 720)]]) === []);
ok('S6 valid_from / valid_to: before, on, after', win($own + ['shifts' => [sh(1, 600, 700, null, '2026-06-02')]]) === [] && win($own + ['shifts' => [sh(1, 600, 700, null, '2026-06-01', '2026-06-01')]]) === [[600, 700]] && win($own + ['shifts' => [sh(1, 600, 700, null, null, '2026-05-31')]]) === []);
ok('S7 a shift that is not valid yet does not hide a valid one', win($own + ['shifts' => [sh(1, 600, 700, null, '2026-07-01'), sh(1, 800, 900)]]) === [[800, 900]]);

// ---- places
$locs = [1 => ['hours' => null, 'tz' => null], 2 => ['hours' => Windows::parseLocationHours('{"1":[[600,720],[840,960]]}'), 'tz' => null], 3 => ['hours' => Windows::parseLocationHours('{"2":[[0,1440]]}'), 'tz' => null]];
$w = win($own + ['locations' => $locs, 'shifts' => [sh(1, 540, 1080, 2)]]);
ok('L1 a shift is cut to the opening hours of its place', $w === [[600, 720], [840, 960]], $w);
$w = win($own + ['locations' => $locs, 'shifts' => [sh(1, 540, 780, 2), sh(1, 840, 1080, 1)]]);
ok('L2 two shifts in two places: each cut by its own place, the place with no hours leaves it whole', $w === [[600, 720], [840, 1080]], $w);
ok('L3 a place with no hours for the weekday is closed', win($own + ['locations' => $locs, 'shifts' => [sh(1, 540, 1080, 3)]]) === []);
ok('L4 a shift of an unknown place is not cut (no hours known)', win($own + ['locations' => $locs, 'shifts' => [sh(1, 540, 1080, 99)]]) === [[540, 1080]]);
ok('L5 a shift with no place takes the place of the operator (it has hours here)', win($own + ['locationId' => 2, 'locations' => $locs, 'shifts' => [sh(1, 540, 1080)]]) === [[600, 720], [840, 960]]);
ok('L6 who has no hours of his own inherits the ones of his place', win(['locationId' => 2, 'locations' => $locs]) === [[600, 720], [840, 960]]);
ok('L7 ... and the ones of the site when the place has none', win(['locationId' => 1, 'locations' => $locs]) === [[540, 1080]]);

// ---- exceptions
$w = win(['exceptions' => [ex('site', 0, '2026-06-01', '2026-06-01', null, null)]]);
ok('E1 site closed all day', $w === [], $w);
ok('E2 a range of days: inside closed, edges closed, outside open', win(['day' => '2026-06-03', 'exceptions' => [ex('site', 0, '2026-06-01', '2026-06-05', null, null)]]) === [] && win(['day' => '2026-06-05', 'exceptions' => [ex('site', 0, '2026-06-01', '2026-06-05', null, null)]]) === [] && win(['day' => '2026-06-08', 'exceptions' => [ex('site', 0, '2026-06-01', '2026-06-05', null, null)]]) === [[540, 1080]]);
$w = win(['exceptions' => [ex('site', 0, '2026-06-01', '2026-06-01', 780, 840)]]);
ok('E3 closed a stretch: a lunch break from the site', $w === [[540, 780], [840, 1080]], $w);
$w = win(['exceptions' => [ex('site', 0, '2026-06-01', '2026-06-01', 0, 600)]]);
ok('E4 closed the morning, from before the opening', $w === [[600, 1080]], $w);
$w = win(['exceptions' => [ex('site', 0, '2026-06-01', '2026-06-01', 600, 1440)]]);
ok('E5 closed from 10:00 to the end of the day', $w === [[540, 600]], $w);
$w = win(['day' => '2026-06-06', 'exceptions' => [ex('site', 0, '2026-06-06', '2026-06-06', 600, 720, 'open')]]);
ok('E6 open on a closed day: an extra Saturday morning', $w === [[600, 720]], $w);
$w = win(['day' => '2026-06-06', 'exceptions' => [ex('site', 0, '2026-06-06', '2026-06-06', null, null, 'open')]]);
ok('E7 open with no minutes = the window of the service', $w === [[540, 1080]], $w);
$w = win($own + ['shifts' => [sh(1, 540, 780)], 'exceptions' => [ex('operator', 5, '2026-06-01', '2026-06-01', 900, 1020, 'open')]]);
ok('E8 an extra shift of the operator is added to his hours', $w === [[540, 780], [900, 1020]], $w);
ok('E9 holidays of the operator', win($own + ['shifts' => [sh(1, 540, 780)], 'exceptions' => [ex('operator', 5, '2026-05-30', '2026-06-07', null, null)]]) === []);
ok('E10 holidays of ANOTHER operator do not touch him', win($own + ['shifts' => [sh(1, 540, 780)], 'exceptions' => [ex('operator', 6, '2026-05-30', '2026-06-07', null, null)]]) === [[540, 780]]);
// 0.41.0: by itself a resource is there the whole day, the hours are those of who is booked with it
ok('E11 the closing of a resource does not touch an operator, nor the other way', win($own + ['shifts' => [sh(1, 540, 780)], 'exceptions' => [ex('resource', 5, '2026-06-01', '2026-06-01', null, null)]]) === [[540, 780]] && win(['resourceId' => 7, 'exceptions' => [ex('operator', 7, '2026-06-01', '2026-06-01', null, null)]]) === [[0, 1440]]);
ok('E12 a resource closed for its day', win(['resourceId' => 7, 'exceptions' => [ex('resource', 7, '2026-06-01', '2026-06-01', null, null)]]) === []);
ok('E13 a resource is never an operator: an operator exception with the same id does not reach it', win(['resourceId' => 7, 'operatorId' => 7, 'exceptions' => [ex('operator', 7, '2026-06-01', '2026-06-01', null, null)]]) === [[0, 1440]]);
// the place
$w = win(['locationId' => 2, 'locations' => $locs, 'exceptions' => [ex('location', 2, '2026-06-01', '2026-06-01', null, null)]]);
ok('E14 a place closed for the day: who follows the site there is closed', $w === [], $w);
ok('E15 ... but a candidate at another place is not', win(['locationId' => 1, 'locations' => $locs, 'exceptions' => [ex('location', 2, '2026-06-01', '2026-06-01', null, null)]]) === [[540, 1080]]);
$w = win($own + ['locations' => $locs, 'shifts' => [sh(1, 540, 780, 1), sh(1, 840, 1080, 2)], 'exceptions' => [ex('location', 1, '2026-06-01', '2026-06-01', null, null)]]);
ok('E16 a place closed removes only the shifts HELD AT that place (S1-2 fixes the default-place-only application)', $w === [[840, 960]], $w);
$w = win($own + ['locations' => $locs, 'shifts' => [sh(1, 540, 780, 1), sh(1, 840, 1080, 1)], 'exceptions' => [ex('location', 2, '2026-06-01', '2026-06-01', null, null)]]);
ok('E17 a closed place that holds none of his shifts does not touch him', $w === [[540, 780], [840, 1080]], $w);
$w = win($own + ['shifts' => [sh(1, 540, 780, 1), sh(1, 840, 1080, 2)], 'locations' => [1 => ['hours' => null, 'tz' => null], 2 => ['hours' => null, 'tz' => null]], 'exceptions' => [ex('operator', 5, '2026-06-01', '2026-06-01', null, null, 'closed', 2)]]);
ok('E18 an operator closed rule that names a place only closes that place', $w === [[540, 780]], $w);
$w = win(['day' => '2026-06-06', 'locationId' => 2, 'locations' => $locs, 'exceptions' => [ex('location', 2, '2026-06-06', '2026-06-06', 600, 660, 'open')]]);
ok('E19 a place opened extra reaches who follows the site there', $w === [[600, 660]], $w);
ok('E20 ... and does not reach a candidate at another place', win(['day' => '2026-06-06', 'locationId' => 1, 'locations' => $locs, 'exceptions' => [ex('location', 2, '2026-06-06', '2026-06-06', 600, 660, 'open')]]) === []);
// order and who wins
$w = win($own + ['shifts' => [sh(1, 540, 780)], 'exceptions' => [ex('operator', 5, '2026-06-01', '2026-06-01', 600, 660, 'open', 0, 9), ex('site', 0, '2026-06-01', '2026-06-01', null, null, 'closed', 0, 10)]]);
ok('E21 the order is site, place, operator, resource, whatever the order in the table: an operator open comes after a site closed', $w === [[600, 660]], $w);
$w = win($own + ['shifts' => [sh(1, 540, 780)], 'exceptions' => [ex('resource', 5, '2026-06-01', '2026-06-01', null, null, 'closed', 0, 1), ex('operator', 5, '2026-06-01', '2026-06-01', 900, 960, 'open', 0, 2)]]);
ok('E22 a resource closed does not take away an operator\'s hours', $w === [[540, 780], [900, 960]], $w);
$w = win(['resourceId' => 7, 'exceptions' => [ex('site', 0, '2026-06-01', '2026-06-01', 600, 660, 'open', 0, 1), ex('resource', 7, '2026-06-01', '2026-06-01', 600, 1080, 'closed', 0, 2)]]);
ok('E23 a resource closed comes after a site open: it wins', $w === [[0, 600], [1080, 1440]], $w);
$w = win(['exceptions' => [ex('site', 0, '2026-06-01', '2026-06-01', 600, 700, 'closed', 0, 2), ex('site', 0, '2026-06-01', '2026-06-01', 650, 800, 'closed', 0, 1)]]);
ok('E24 overlapping closed rules', $w === [[540, 600], [800, 1080]], $w);
$w = win(['exceptions' => [ex('site', 0, '2026-06-01', '2026-06-01', 600, 700, 'closed', 0, 1), ex('site', 0, '2026-06-01', '2026-06-01', 620, 640, 'open', 0, 2)]]);
ok('E25 within one scope a later row wins: a hole opened again inside a closed stretch', $w === [[540, 600], [620, 640], [700, 1080]], $w);

// ---- hostile input: skipped, never opens, never throws
$base = win();
$hostile = [
    'unknown scope'        => ex('planet', 0, '2026-06-01', '2026-06-01', null, null),
    'scope empty'          => ex('', 0, '2026-06-01', '2026-06-01', null, null),
    'unknown kind'         => ex('site', 0, '2026-06-01', '2026-06-01', null, null, 'maybe'),
    'dates inverted'       => ex('site', 0, '2026-06-05', '2026-05-30', null, null),
    'dates not dates'      => ex('site', 0, 'abc', 'xyz', null, null),
    'dates empty'          => ex('site', 0, '', '', null, null),
    'start after end'      => ex('site', 0, '2026-06-01', '2026-06-01', 900, 600),
    'start equal end'      => ex('site', 0, '2026-06-01', '2026-06-01', 600, 600),
    'minutes not numbers'  => ['start_min' => 'x'] + ex('site', 0, '2026-06-01', '2026-06-01', null, null),
    'operator id missing'  => ex('operator', 99999, '2026-06-01', '2026-06-01', null, null),
    'resource id missing'  => ex('resource', 99999, '2026-06-01', '2026-06-01', null, null),
    'place id missing'     => ex('location', 99999, '2026-06-01', '2026-06-01', null, null),
    'place id zero'        => ex('location', 0, '2026-06-01', '2026-06-01', null, null),
];
foreach ($hostile as $name => $x) {
    $w = win(['exceptions' => [$x]]);
    ok("H1 $name: the window is the one of the site", $w === $base, $w);
}
foreach ([
    'open, minutes below zero' => ex('site', 0, '2026-06-06', '2026-06-06', -60, 600, 'open'),
    'open, minutes above 1440' => ex('site', 0, '2026-06-06', '2026-06-06', 600, 3000, 'open'),
    'open, start after end'    => ex('site', 0, '2026-06-06', '2026-06-06', 900, 600, 'open'),
    'open, dates inverted'     => ex('site', 0, '2026-06-09', '2026-06-01', 600, 700, 'open'),
    'open, unknown scope'      => ex('galaxy', 0, '2026-06-06', '2026-06-06', 600, 700, 'open'),
    'open, minutes are text'   => ['id' => 1, 'scope' => 'site', 'scope_id' => 0, 'date_from' => '2026-06-06', 'date_to' => '2026-06-06', 'start_min' => 'abc', 'end_min' => '700', 'kind' => 'open', 'location_id' => null],
] as $name => $x) {
    $w = win(['day' => '2026-06-06', 'exceptions' => [$x]]);
    ok("H2 $name: ignored, a closed day stays closed", $w === [], $w);
}
$w = win(['exceptions' => [ex('site', 0, '2026-06-01', '2026-06-01', -500, 99999)]]);
ok('H3 a CLOSED rule with minutes out of range is clamped to the day (in doubt, closed)', $w === [], $w);
$w = win(['exceptions' => [ex('site', 0, '2026-06-01', '2026-06-01', 600, 99999)]]);
ok('H3b ... a closed rule up to a huge end closes from 10:00 on', $w === [[540, 600]], $w);
foreach ([
    'weekday 9'         => sh(9, 0, 1440),
    'weekday -1'        => sh(-1, 0, 1440),
    'weekday text'      => ['weekday' => 'mon', 'start_min' => 0, 'end_min' => 1440],
    'start after end'   => sh(1, 900, 600),
    'start equal end'   => sh(1, 600, 600),
    'end above 1440'    => sh(1, 600, 5000),
    'start below zero'  => sh(1, -10, 600),
    'dates not dates'   => sh(1, 600, 700, null, 'soon', null),
    'minutes missing'   => ['weekday' => 1],
] as $name => $r) {
    $w = win($own + ['shifts' => [$r]]);
    ok("H4 schedule row with $name: skipped, no hours opened", $w === [], $w);
}
ok('H5 hours value that is nonsense, a zone that is nonsense: never an error', win(['locations' => [1 => ['hours' => 'nonsense', 'tz' => 'Mars/Olympus']]]) === [[540, 1080]]);
ok('H6 no locations at all', win(['locations' => []]) === [[540, 1080]]);

// ---- daylight saving: the minutes of the day are wall-clock
function ts(string $day, int $min, DateTimeZone $tz): int
{
    return (new DateTime($day . ' 00:00:00', $tz))->setTime(intdiv($min, 60), $min % 60)->getTimestamp();
}
foreach (['2026-03-29' => 23, '2026-10-25' => 25, '2027-03-28' => 23, '2027-10-31' => 25] as $d => $hours) {
    $len = ts((new DateTime($d, $UTC))->modify('+1 day')->format('Y-m-d'), 0, $ROME) - ts($d, 0, $ROME);
    ok("D1 $d is a day of $hours hours in Rome", $len === $hours * 3600, $len);
    $w = Windows::forDay(['day' => $d, 'siteStart' => 0, 'siteEnd' => 1440, 'siteDays' => [0, 1, 2, 3, 4, 5, 6], 'locationId' => 1, 'defaultLocationId' => 1, 'locations' => [1 => ['hours' => null, 'tz' => null]]], $ROME);
    ok("D2 $d: a window of the whole day stays [0,1440] in wall minutes", $w === [[0, 1440]], $w);
    $w = Windows::forDay(['day' => $d, 'siteStart' => 540, 'siteEnd' => 1080, 'siteDays' => [0, 1, 2, 3, 4, 5, 6], 'locationId' => 1, 'defaultLocationId' => 1, 'locations' => [1 => ['hours' => null, 'tz' => null]],
        'exceptions' => [ex('site', 0, $d, $d, 780, 840)]], $ROME);
    ok("D3 $d: a lunch break 13:00-14:00 is the same wall minutes whatever the clock change", $w === [[540, 780], [840, 1080]], $w);
}

// ---- time zone of the place. New York is 6 hours behind Rome in June.
$nyLocs = [1 => ['hours' => null, 'tz' => null], 4 => ['hours' => null, 'tz' => 'America/New_York']];
function nyday(string $d, array $shifts, array $extra = []): array
{
    global $ROME, $nyLocs;
    $dow = (int) (new DateTime($d, new DateTimeZone('UTC')))->format('w');
    return Windows::forDay($extra + ['day' => $d, 'operatorId' => 5, 'own' => true, 'locationId' => 1, 'defaultLocationId' => 1, 'siteStart' => 540, 'siteEnd' => 1080, 'siteDays' => [$dow], 'locations' => $nyLocs, 'shifts' => $shifts], $ROME);
}
$w = nyday('2026-06-01', [sh(1, 540, 1080, 4)]);
ok('T1 a New York shift 09:00-18:00 on a Monday = 15:00-24:00 in Rome that Monday', $w === [[900, 1440]], $w);
$w = nyday('2026-06-02', [sh(1, 540, 1080, 4)]);
ok('T2 ... and Tuesday in Rome gets nothing of it (it ended at 24:00)', $w === [], $w);
$w = nyday('2026-06-02', [sh(1, 720, 1320, 4)]);
ok('T3 a New York shift 12:00-22:00 on Monday = 18:00-04:00 Tuesday in Rome: Tuesday gets 00:00-04:00', $w === [[0, 240]], $w);
$w = nyday('2026-06-01', [sh(1, 720, 1320, 4)]);
ok('T3b ... and Monday gets 18:00-24:00', $w === [[1080, 1440]], $w);
foreach (['2026-03-02', '2026-03-09', '2026-03-30', '2026-10-26', '2026-11-02', '2027-03-15', '2027-03-29', '2027-10-25', '2027-11-01'] as $d) {
    $dow = (int) (new DateTime($d, $UTC))->format('w');
    $gap = (int) (((new DateTime($d . ' 12:00:00', $ROME))->getOffset() - (new DateTime($d . ' 12:00:00', $NY))->getOffset()) / 60);
    $w = nyday($d, [sh($dow, 360, 600, 4)]);
    ok("T4 $d: New York 06:00-10:00 is $gap minutes later in Rome (the gap is not always 6 hours: the clocks change on different days)", $w === [[360 + $gap, 600 + $gap]], [$w, $gap]);
}
$w = Windows::forDay(['day' => '2026-06-01', 'operatorId' => 0, 'own' => false, 'locationId' => 4, 'defaultLocationId' => 1, 'siteStart' => 540, 'siteEnd' => 1080, 'siteDays' => [1],
    'locations' => $nyLocs, 'exceptions' => [ex('location', 4, '2026-06-01', '2026-06-01', 600, 660)]], $ROME);
ok('T5 the window of the site is in the site clock and the cut is made in the same clock: base 09:00-18:00 with 10:00-11:00 closed = 09:00-10:00 and 11:00-18:00 (no conversion)', $w === [[540, 600], [660, 1080]], $w);
$w = Windows::forDay(['day' => '2026-06-01', 'operatorId' => 0, 'own' => false, 'locationId' => 4, 'defaultLocationId' => 1, 'siteStart' => 540, 'siteEnd' => 1080, 'siteDays' => [1],
    'locations' => [4 => ['hours' => null, 'tz' => 'Europe/Rome']]], $ROME);
ok('T6 a place with the zone of the site is not converted', $w === [[540, 1080]], $w);
ok('T7 a place with a broken zone name follows the site', Windows::forDay(['day' => '2026-06-01', 'locationId' => 4, 'defaultLocationId' => 1, 'siteStart' => 540, 'siteEnd' => 1080, 'siteDays' => [1], 'locations' => [4 => ['hours' => null, 'tz' => 'Nowhere/Land']]], $ROME) === [[540, 1080]]);
ok('T8 no site zone given: nothing is converted', Windows::forDay(['day' => '2026-06-01', 'locationId' => 4, 'defaultLocationId' => 1, 'siteStart' => 540, 'siteEnd' => 1080, 'siteDays' => [1], 'locations' => $nyLocs], null) === [[540, 1080]]);

// 0.41.0: where each stretch is
$room = static fn(int $s, int $e, int $res, ?int $loc = null): array => ['resource_id' => $res] + sh(1, $s, $e, $loc);
$base = ['day' => '2026-06-01', 'operatorId' => 7, 'own' => true, 'locationId' => 1, 'defaultLocationId' => 1, 'siteStart' => 540, 'siteEnd' => 1080, 'siteDays' => [1], 'locations' => [1 => ['hours' => null, 'tz' => null], 2 => ['hours' => null, 'tz' => null]]];
$sp = Windows::spots($base + ['shifts' => [$room(540, 720, 3), $room(720, 900, 4, 2)]], $ROME);
ok('U1 each stretch with its place and its room', $sp === [[540, 720, 1, 3], [720, 900, 2, 4]], $sp);
ok('U2 merged they are the window of always', Windows::forDay($base + ['shifts' => [$room(540, 720, 3), $room(720, 900, 4, 2)]], $ROME) === [[540, 900]]);
ok('U3 a visit is in one room: before, after, never across', Windows::spotAt($sp, 690, 30) === ['loc' => 1, 'res' => 3] && Windows::spotAt($sp, 720, 30) === ['loc' => 2, 'res' => 4] && Windows::spotAt($sp, 700, 30) === null);
ok('U4 two stretches that touch in the same room are one', Windows::spotAt([[540, 600, 1, 3], [600, 660, 1, 3]], 585, 30) === ['loc' => 1, 'res' => 3]);
ok('U5 of two that overlap the later, more specific one wins', Windows::spotAt([[540, 720, 1, 3], [540, 720, 1, 4]], 600, 30)['res'] === 4);
ok('U6 only one place', Windows::forDay($base + ['shifts' => [$room(540, 720, 3), $room(720, 900, 4, 2)], 'onlyLocation' => 2], $ROME) === [[720, 900]]);
ok('U7 a resource has the whole day, or its own hours', Windows::forDay(['operatorId' => 0, 'resourceId' => 3] + $base, $ROME) === [[0, 1440]]
    && Windows::forDay(['operatorId' => 0, 'resourceId' => 3, 'resourceHours' => [1 => [[600, 660]]]] + $base, $ROME) === [[600, 660]]
    && Windows::forDay(['operatorId' => 0, 'resourceId' => 3, 'resourceHours' => [2 => [[600, 660]]]] + $base, $ROME) === []);

echo 'RESULT pass=' . $GLOBALS['n_ok'] . ' fail=' . $GLOBALS['n_ko'] . "\n";
exit($GLOBALS['n_ko'] ? 1 : 0);
