<?php

/**
 * Parity test for Availability\Engine.
 *
 * refComputeDay() below is the ORIGINAL computeDay() of 0.36.4 (origin/main before the extraction), copied verbatim.
 * 10,000 random days are given to it and to the engine through the same adapter computeDay() now uses; the outputs
 * must be identical, but for the hour the clocks skip in spring: the original offered it, the engine does not.
 * Then 20 hand-made cases with capacity 2.
 *
 * Run:  php tools/tests/engine_parity.php        (prints "PARITY OK 10000/10000" and "CAPACITY OK 24/24")
 */

\define('_JEXEC', 1);

$base = \dirname(__DIR__, 2) . '/src/plg_system_webgbooking/src/Availability/';
require $base . 'Candidate.php';
require $base . 'DayInput.php';
require $base . 'Engine.php';

use WebG\Plugin\System\Webgbooking\Availability\Candidate;
use WebG\Plugin\System\Webgbooking\Availability\DayInput;
use WebG\Plugin\System\Webgbooking\Availability\Engine;

/** ORIGINAL computeDay() from 0.36.4, only turned into a plain function. */
function refComputeDay(string $dayStr, \DateTimeZone $tz, array $busy, int $now, array $c, array $local = []): array
{
    $slots = [];

    $dayStart = (new \DateTime($dayStr . ' 00:00:00', $tz))->getTimestamp();
    $maxTs    = (new \DateTime('today', $tz))->modify('+' . (int) $c['window'] . ' days')->getTimestamp();
    if ($dayStart > $maxTs || !\in_array((int) (new \DateTime($dayStr . ' 00:00:00', $tz))->format('w'), $c['days'], true)) {
        return [];
    }

    for ($m = $c['start']; $m + $c['dur'] <= $c['end']; $m += $c['iv']) {
        $hh = intdiv($m, 60);
        $mm = $m % 60;
        $slotStart = (new \DateTime(sprintf('%s %02d:%02d:00', $dayStr, $hh, $mm), $tz))->getTimestamp();
        $slotEnd   = $slotStart + $c['dur'] * 60;

        if ($slotStart < $now + $c['notice']) {
            continue;
        }

        $winStart = $slotStart - $c['bufBefore'];
        $winEnd   = $slotEnd + $c['bufAfter'];
        $conflict = false;
        foreach ($busy as $b) {
            if ($winStart < $b[1] && $winEnd > $b[0]) {
                $conflict = true;
                break;
            }
        }

        if (!$conflict) {
            foreach ($local as $b) {
                if (($winStart < $b[1] && $winEnd > $b[0]) || ($slotStart < $b[1] + $b[3] && $slotEnd > $b[0] - $b[2])) {
                    $conflict = true;
                    break;
                }
            }
        }

        if (!$conflict) {
            $slots[] = sprintf('%02d:%02d', $hh, $mm);
        }
    }

    return $slots;
}

/** The adapter: exactly what Webgbooking::computeDay() now does. */
function newComputeDay(string $dayStr, \DateTimeZone $tz, array $busy, int $now, array $c, array $local = []): array
{
    $win = [(new \DateTime(sprintf('%s %02d:%02d:00', $dayStr, intdiv($c['start'], 60), $c['start'] % 60), $tz))->getTimestamp(),
            (new \DateTime($dayStr . ' 00:00:00', $tz))->modify('+' . (int) $c['end'] . ' minutes')->getTimestamp(),
            (int) $c['start'], (int) $c['end']];
    $in = new DayInput($dayStr, $tz, $now, (int) $c['dur'], (int) $c['iv'], (int) $c['bufBefore'], (int) $c['bufAfter'], (int) $c['notice'], (int) $c['window'], $c['days'], ['site' => new Candidate([$win], $busy, $local, 1)]);

    return Engine::slots($in)['site'];
}

mt_srand(20261206);
$zones = ['Europe/Rome', 'Europe/Rome', 'Europe/Rome', 'Asia/Kolkata', 'America/Phoenix'];
$dstDays = ['2025-03-30', '2025-10-26', '2026-03-29', '2026-10-25', '2024-03-31', '2024-10-27'];
$today = new \DateTime('today', new \DateTimeZone('Europe/Rome'));

$ok = 0;
$bad = 0;
$nonEmpty = 0;
$total = 10000;
for ($i = 0; $i < $total; $i++) {
    $tz = new \DateTimeZone($zones[mt_rand(0, \count($zones) - 1)]);
    if ($i % 4 === 0) {
        $dayStr = $dstDays[mt_rand(0, \count($dstDays) - 1)];
    } else {
        $dayStr = (clone $today)->modify((mt_rand(-400, 60)) . ' days')->format('Y-m-d');
    }
    $dayTs = (new \DateTime($dayStr . ' 00:00:00', $tz))->getTimestamp();

    $start = mt_rand(0, 276) * 5;               // 00:00 .. 23:00
    $end   = min(1439, $start + mt_rand(1, 240) * 5);
    if (mt_rand(0, 40) === 0) {
        $end = max(0, $start - mt_rand(0, 60));  // empty window
    }
    $days = [];
    for ($d = 0; $d < 7; $d++) {
        if (mt_rand(0, 100) < 70) {
            $days[] = $d;
        }
    }
    if (!$days) {
        $days = [1, 2, 3, 4, 5];
    }
    $c = [
        'start' => $start, 'end' => $end,
        'iv' => mt_rand(1, 12) * 5, 'dur' => mt_rand(1, 48) * 5,
        'notice' => mt_rand(0, 48) * 3600, 'window' => mt_rand(1, 400),
        'days' => $days,
        'bufBefore' => mt_rand(0, 12) * 5 * 60, 'bufAfter' => mt_rand(0, 12) * 5 * 60,
    ];
    $now = mt_rand(0, 5) === 0 ? 0 : $dayTs + mt_rand(-2 * 86400, 86400);

    $busy = [];
    for ($k = mt_rand(0, 6); $k > 0; $k--) {
        $s = $dayTs + mt_rand(-6 * 3600, 30 * 3600);
        $busy[] = [$s, $s + mt_rand(1, 300) * 60];
    }
    $local = [];
    for ($k = mt_rand(0, 6); $k > 0; $k--) {
        $s = $dayTs + mt_rand(-6 * 3600, 30 * 3600);
        $local[] = [$s, $s + mt_rand(1, 240) * 60, mt_rand(0, 12) * 5 * 60, mt_rand(0, 12) * 5 * 60];
    }

    $a = refComputeDay($dayStr, $tz, $busy, $now, $c, $local);
    $a = array_values(array_filter($a, static fn(string $t): bool => (new \DateTime("$dayStr $t:00", $tz))->format('H:i') === $t));
    $b = newComputeDay($dayStr, $tz, $busy, $now, $c, $local);
    if ($a) {
        $nonEmpty++;
    }
    if ($a === $b) {
        $ok++;
    } else {
        $bad++;
        if ($bad <= 5) {
            fwrite(STDERR, "MISMATCH #$i $dayStr " . $tz->getName() . ' ' . json_encode($c) . "\n ref=" . json_encode($a) . "\n new=" . json_encode($b) . "\n");
        }
    }
}
echo ($bad === 0 ? 'PARITY OK ' : 'PARITY FAIL ') . "$ok/$total\n";

// ---- 20 hand-made cases with capacity 2 ----
$tz = new \DateTimeZone('Europe/Rome');
$day = (clone $today)->modify('+3 days');
while (!\in_array((int) $day->format('w'), [1, 2, 3, 4, 5], true)) {
    $day->modify('+1 day');
}
$dayStr = $day->format('Y-m-d');
$ts = static fn(string $hm): int => (new \DateTime($dayStr . ' ' . $hm . ':00', $tz))->getTimestamp();
$mk = static function (int $cap, array $local, int $dur, int $iv) use ($dayStr, $tz, $ts): array {
    $in = new DayInput($dayStr, $tz, 0, $dur, $iv, 0, 0, 0, 60, [0, 1, 2, 3, 4, 5, 6], ['x' => new Candidate([[$ts('09:00'), $ts('13:00'), 540, 780]], [], $local, $cap)]);

    return Engine::slots($in)['x'];
};
$capOk = 0;
$capTot = 0;
$check = static function (bool $cond, string $what) use (&$capOk, &$capTot): void {
    $capTot++;
    if ($cond) {
        $capOk++;
    } else {
        fwrite(STDERR, "CAPACITY FAIL: $what\n");
    }
};
foreach ([[30, 30], [30, 15], [60, 30], [45, 15], [20, 20]] as [$dur, $iv]) {
    $one = [[$ts('10:00'), $ts('10:00') + $dur * 60, 0, 0]];
    $two = [$one[0], $one[0]];
    $check(\in_array('10:00', $mk(2, $one, $dur, $iv), true), "cap2 one booking leaves 10:00 free ($dur/$iv)");
    $check(!\in_array('10:00', $mk(2, $two, $dur, $iv), true), "cap2 two bookings fill 10:00 ($dur/$iv)");
    $check(!\in_array('10:00', $mk(1, $one, $dur, $iv), true), "cap1 one booking fills 10:00 ($dur/$iv)");
    $check($mk(2, $one, $dur, $iv) === $mk(2, [], $dur, $iv), "cap2 one booking changes nothing ($dur/$iv)");
}
// ---- the days the clocks change: 02:00-03:00 is not there in spring, and is there once in autumn ----
$night = static fn(string $d, string $zone = 'Europe/Rome', int $from = 60, int $to = 240, int $iv = 30): array => Engine::slots(new DayInput($d, new \DateTimeZone($zone), 0, 30, $iv, 0, 0, 0, 3650, [0, 1, 2, 3, 4, 5, 6], ['x' => new Candidate([[0, 0, $from, $to]], [], [], 1)]))['x'];
$check($night('2026-03-29') === ['01:00', '01:30', '03:00', '03:30'], 'spring: the skipped hour is not offered');
$check($night('2026-10-25') === ['01:00', '01:30', '02:00', '02:30', '03:00', '03:30'], 'autumn: every hour once');
$check($night('2027-10-03', 'Australia/Lord_Howe', 90, 210, 15) === ['01:30', '01:45', '02:30', '02:45', '03:00'], 'Lord Howe: only half an hour is skipped');
$check($night('2027-03-28', 'Asia/Beirut', 0, 120, 15) === ['01:00', '01:15', '01:30'], 'Beirut: the hour skipped is the first of the day');
echo ($capOk === $capTot ? 'CAPACITY OK ' : 'CAPACITY FAIL ') . "$capOk/$capTot\n";
exit($bad === 0 && $capOk === $capTot ? 0 : 1);
