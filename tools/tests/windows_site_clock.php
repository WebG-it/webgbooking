<?php

/**
 * Windows::forDay(): the window of the site is read in the clock of the site, never converted with the zone that `locations.timezone` of the
 * default place was frozen with by Migration0370 (S1-12b, rilievo 1 della revisione del 20-12-2026).
 *
 * Run:  php tools/tests/windows_site_clock.php        (prints "SITE CLOCK OK ..." lines and "ALL OK")
 */

\define('_JEXEC', 1);

require \dirname(__DIR__, 2) . '/src/plg_system_webgbooking/src/Availability/Windows.php';

use WebG\Plugin\System\Webgbooking\Availability\Windows;

$fail = 0;
$ok   = static function (bool $cond, string $msg) use (&$fail): void {
    echo ($cond ? 'OK   ' : 'FAIL ') . $msg . "\n";
    if (!$cond) {
        $fail++;
    }
};

$rome = new \DateTimeZone('Europe/Rome');

// 1. Site migrated to 0.37.0 while offset was UTC, then set to Europe/Rome: the default place carries timezone = UTC.
//    60 days from 01-03-2026 (across the change to summer time on 29-03-2026): the window must be 09:00-18:00 every day, as in 0.37.0.
$base = ['operatorId' => 1, 'resourceId' => 0, 'locationId' => 0, 'defaultLocationId' => 1,
         'siteStart' => 540, 'siteEnd' => 1080, 'siteDays' => [0, 1, 2, 3, 4, 5, 6], 'own' => false, 'shifts' => [],
         'locations' => [1 => ['hours' => null, 'tz' => 'UTC']], 'exceptions' => []];
$same = 0;
for ($i = 0; $i < 60; $i++) {
    $d = (new \DateTime('2026-03-01', $rome))->modify('+' . $i . ' days')->format('Y-m-d');
    if (Windows::forDay($base + ['day' => $d], $rome) === [[540, 1080]]) {
        $same++;
    }
}
$ok($same === 60, "SITE CLOCK OK $same/60 days: default place frozen at UTC, site Europe/Rome, window 09:00-18:00 unchanged (incl. 29-03 DST)");

// 1b. Same, across the return to winter time (25-10-2026) and with the place frozen at a far zone.
$far  = $base;
$far['locations'][1]['tz'] = 'America/New_York';
$same = 0;
for ($i = 0; $i < 60; $i++) {
    $d = (new \DateTime('2026-10-01', $rome))->modify('+' . $i . ' days')->format('Y-m-d');
    if (Windows::forDay($far + ['day' => $d], $rome) === [[540, 1080]]) {
        $same++;
    }
}
$ok($same === 60, "SITE CLOCK OK $same/60 days: default place at America/New_York, site window still 09:00-18:00 (incl. 25-10 DST)");

// 1c. Without a site zone (null) the result is the same: no conversion anywhere.
$ok(Windows::forDay($base + ['day' => '2026-06-10'], null) === [[540, 1080]], 'SITE CLOCK OK with siteTz null');

// 2. An operator with hours of his own at a place with another zone IS converted (the conversion stays for shifts).
//    Lisbon (UTC+1 in summer) shift 09:00-12:00 on a Wednesday = 10:00-13:00 in Rome.
$own = $base;
$own['own']       = true;
$own['locations'] = [1 => ['hours' => null, 'tz' => 'Europe/Lisbon']];
$own['shifts']    = [['weekday' => 3, 'start_min' => 540, 'end_min' => 720, 'location_id' => 1, 'valid_from' => null, 'valid_to' => null]];
$ok(Windows::forDay($own + ['day' => '2026-06-10'], $rome) === [[600, 780]], 'SHIFT CONVERTED OK: Lisbon 09:00-12:00 -> Rome 10:00-13:00');

// 2b. Same shift, place without a zone of its own: taken as the clock of the site.
$own['locations'] = [1 => ['hours' => null, 'tz' => null]];
$ok(Windows::forDay($own + ['day' => '2026-06-10'], $rome) === [[540, 720]], 'SHIFT NO ZONE OK: 09:00-12:00 as written');

// 3. A site-wide `open` on a closed weekday is in the clock of the site too (default place frozen at UTC).
$op = $base;
$op['siteDays']   = [1, 2, 3, 4, 5];
$op['exceptions'] = [['id' => 1, 'scope' => 'site', 'scope_id' => 0, 'kind' => 'open', 'date_from' => '2026-06-13', 'date_to' => '2026-06-13',
                      'start_min' => 600, 'end_min' => 780, 'location_id' => 0]];
$ok(Windows::forDay($op + ['day' => '2026-06-13'], $rome) === [[600, 780]], 'SITE OPEN OK: Saturday 10:00-13:00 as written, not shifted');

// 4. A site-wide `closed` cuts the window (the flag travels through the cut).
$cl = $base;
$cl['exceptions'] = [['id' => 2, 'scope' => 'site', 'scope_id' => 0, 'kind' => 'closed', 'date_from' => '2026-06-10', 'date_to' => '2026-06-10',
                      'start_min' => 720, 'end_min' => 840, 'location_id' => 0]];
$ok(Windows::forDay($cl + ['day' => '2026-06-10'], $rome) === [[540, 720], [840, 1080]], 'SITE CLOSED CUT OK: 09-12 and 14-18');

// 5. Rilievo 5: `closed` with '' minutes (not NULL) closes the whole day.
$cl['exceptions'][0]['start_min'] = '';
$cl['exceptions'][0]['end_min']   = '';
$ok(Windows::forDay($cl + ['day' => '2026-06-10'], $rome) === [], "CLOSED EMPTY MINUTES OK: '' treated as NULL, day closed");

echo $fail === 0 ? "ALL OK\n" : "FAILED: $fail\n";
exit($fail === 0 ? 0 : 1);
