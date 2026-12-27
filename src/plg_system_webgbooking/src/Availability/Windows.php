<?php

/**
 * @package     WebG Booking
 * @copyright   (C) 2026 Marco Galassi / WebG
 * @license     GNU General Public License version 2 or later; see LICENSE
 */

namespace WebG\Plugin\System\Webgbooking\Availability;

\defined('_JEXEC') or die;

/**
 * The working windows of one candidate for one day (plan 2.2): pure arithmetic, no Joomla and no database. The {@see Planner} reads the
 * rows (schedules, exceptions, the places) and hands them over; the result goes to the engine as the windows of the candidate.
 *
 * Composition, in this order:
 *   1. the base. An operator with his own hours (`own`) has the rows of his schedule that are valid on that date and weekday (several rows
 *      on one day = shifts and pauses), each cut to the opening hours of ITS place when that place has hours of its own. A resource has the hours
 *      written on it, or the whole day (0.41.0): it is only ever booked together with somebody, whose hours already say when. Everybody else
 *      (one who follows his place, a plain site) has the opening hours of his place when it has hours of its own (0.38.0), cut to the
 *      hours and the weekdays of the service when the service has its own; else the one window of the site on a working weekday.
 *   2. the exceptions that cover the date, in the order site, place, operator, resource (and by id inside a scope): `closed` removes a
 *      stretch (the whole day when it has no minutes), `open` adds one (an extra shift). A later one wins over an earlier one, so the most
 *      specific wins; an `open` is exactly what it says, it may open outside the hours of the place or of the site, and on a day the site is closed.
 *   3. what is left is merged (touching or overlapping stretches become one).
 *
 * Minutes are minutes from midnight in the time zone of the place of each stretch (`locations.timezone`; none = the zone of the site). When that
 * zone is not the one of the site the stretch is turned into the wall-clock minutes of the day of the site, so a late shift in New York that
 * falls on the next morning in Rome opens that morning, and what falls on another day is cut off. With no zone on any place nothing is converted.
 * The window of the site itself (the Options of the service) and a site-wide `open` are written in the clock of the site and are never converted:
 * Migration0370 froze `locations.timezone` of the default place to the zone the site had on that day, and a site that moved from UTC to
 * Europe/Rome afterwards must keep the slots of 0.37.0.
 *
 * Whatever comes from the database is untrusted: a row that does not make sense (weekday or minutes out of range, start not before end,
 * dates that are not dates, from after to, a scope or a kind nobody knows) is skipped and never opens anything. The only exception to "skipped":
 * a `closed` exception with minutes outside 0..1440 is clamped to the day, because when in doubt the day stays closed.
 */
final class Windows
{
    private const SCOPE_RANK = ['site' => 0, 'location' => 1, 'operator' => 2, 'resource' => 3];

    /**
     * @param   array{
     *     day:string, operatorId?:int, resourceId?:int, locationId?:int, defaultLocationId?:int,
     *     siteStart:int, siteEnd:int, siteDays:int[], serviceHours?:bool, serviceDays?:bool, placeHours?:bool, placeDays?:bool, own?:bool, shifts?:iterable, locations?:array, exceptions?:iterable,
     *     onlyLocation?:int, resourceHours?:?array
     * }  $c  day = Y-m-d of the site; operatorId/resourceId = who (0 = none); locationId = the place of a candidate who does not name one in
     *        its rows (0 = the default place); siteStart/siteEnd/siteDays = the window of the site (the service); serviceHours/serviceDays = the hours/the
     *        weekdays are the service's own, so they limit the hours of a place too; own = the operator has
     *        his own hours; shifts = his schedule rows; locations = [id => ['hours' => ?array (see parseLocationHours), 'tz' => ?string, 'off'? => bool (nobody can be booked there)]];
     *        exceptions = every exception row (the ones that do not cover the day are skipped here); onlyLocation = only what falls at this place
     *        (0 = every place); resourceHours = the week of a resource with hours of its own (null = the whole day).
     * @param   \DateTimeZone|null  $siteTz  the zone of the site; null = no conversion between zones
     * @return  list<array{0:int,1:int}>  [startMin, endMin] in wall-clock minutes of the day of the site, sorted and merged
     */
    public static function forDay(array $c, ?\DateTimeZone $siteTz = null): array
    {
        return self::merge(self::spots($c, $siteTz));
    }

    /**
     * The same windows before they are merged, each with where it is: the place and the resource (the room of the shift, 0 = none). They come in the
     * order they were composed, so of two that overlap the later one is the more specific.
     *
     * @return  list<array{0:int,1:int,2:int,3:int}>  [startMin, endMin, locationId, resourceId]
     */
    public static function spots(array $c, ?\DateTimeZone $siteTz = null): array
    {
        $day = (string) $c['day'];
        $locs = (array) ($c['locations'] ?? []);

        // which zones are in play: the dates before and after are looked at only when a place has a zone other than the site's
        $dates = [$day];
        $zone  = [];
        if ($siteTz !== null) {
            foreach ($locs as $id => $l) {
                $z = self::zone($l['tz'] ?? null);
                if ($z !== null && $z->getName() !== $siteTz->getName()) {
                    $zone[(int) $id] = $z;
                }
            }
            if ($zone) {
                $dates = [self::shiftDay($day, -1), $day, self::shiftDay($day, 1)];
            }
        }

        $out = [];
        foreach ($dates as $d) {
            foreach (self::pieces($c, $d) as [$a, $b, $loc, $siteClock, $room]) {
                if (!empty($locs[$loc]['off'])) {
                    continue; // a place that is not active takes no booking, whoever works there and whatever opens it
                }
                if ((int) ($c['onlyLocation'] ?? 0) > 0 && $loc !== (int) $c['onlyLocation']) {
                    continue; // the visitor chose another place
                }
                // a stretch written in the clock of the site (the window of the site, a site-wide `open`) is never converted, whatever zone
                // its place carries: `locations.timezone` of the default place is only the zone the site had when 0.37.0 migrated it
                if ($siteClock) {
                    if ($d === $day) {
                        $out[] = [$a, $b, $loc, $room];
                    }
                } elseif (isset($zone[$loc])) {
                    $conv = self::toSiteDay($d, $zone[$loc], $a, $b, $day, $siteTz);
                    if ($conv !== null) {
                        $out[] = [$conv[0], $conv[1], $loc, $room];
                    }
                } elseif ($d === $day) {
                    $out[] = [$a, $b, $loc, $room];
                }
            }
        }

        return $out;
    }

    /**
     * Where a visit that starts at this minute and lasts so long takes place, out of the stretches of {@see spots()}: it must fit in ONE place and
     * ONE room (stretches of the same place and room that touch are one). null = nowhere: it would begin in a room and end in another.
     *
     * @param   list<array{0:int,1:int,2:int,3:int}>  $spots
     * @return  array{loc:int,res:int}|null
     */
    public static function spotAt(array $spots, int $start, int $minutes): ?array
    {
        $by = [];
        foreach ($spots as [$a, $b, $loc, $room]) {
            $by[$loc . '|' . $room][] = [$a, $b];
        }
        foreach (array_reverse($spots) as [, , $loc, $room]) {
            foreach (self::merge($by[$loc . '|' . $room]) as [$a, $b]) {
                if ($start >= $a && $start + $minutes <= $b) {
                    return ['loc' => $loc, 'res' => $room];
                }
            }
        }

        return null;
    }

    /**
     * The opening hours of a place (`locations.hours`), a JSON week: {"0":[[startMin,endMin],...],...,"6":[...]} with the weekday as key (0 =
     * Sunday), minutes from midnight, a day that is missing or has an empty list = closed. null (the column is NULL) or anything that is not a
     * week of that shape (broken JSON, a list, an empty object) = no opening hours of its own. Pairs that are not two integers 0..1440 with
     * start before end are dropped.
     *
     * @return  array<int,list<array{0:int,1:int}>>|null  by weekday, null = no hours of its own
     */
    public static function parseLocationHours($json): ?array
    {
        if (!\is_string($json) || trim($json) === '') {
            return null;
        }
        $a = json_decode($json, true);
        if (!\is_array($a) || !$a || trim($json)[0] !== '{') { // not array_is_list(): a week written with all its days, from "0" to "6", is one too
            return null;
        }
        $week = [];
        $any  = false;
        for ($d = 0; $d <= 6; $d++) {
            $week[$d] = [];
            if (!isset($a[(string) $d]) && !isset($a[$d])) {
                continue;
            }
            $any = true;
            $day = $a[(string) $d] ?? $a[$d];
            if (!\is_array($day)) {
                continue;
            }
            foreach ($day as $p) {
                if (\is_array($p) && \count($p) === 2 && isset($p[0], $p[1]) && is_numeric($p[0]) && is_numeric($p[1])
                    && (int) $p[0] >= 0 && (int) $p[1] <= 1440 && (int) $p[1] > (int) $p[0]) {
                    $week[$d][] = [(int) $p[0], (int) $p[1]];
                }
            }
        }

        return $any ? $week : null;
    }

    /** A time zone by name, or null when the name is empty or not a zone (a broken value never throws: the place then follows the site). */
    public static function zone($name): ?\DateTimeZone
    {
        if (!\is_string($name) || trim($name) === '') {
            return null;
        }
        try {
            return new \DateTimeZone(trim($name));
        } catch (\Throwable $e) {
            return null;
        }
    }

    /**
     * The stretches of one date before any zone conversion: [startMin, endMin, locationId, siteClock, resourceId]. siteClock = true when the stretch is
     * written in the clock of the site (the window of the site from the Options, an `open` of scope site), false when it is in the clock of its
     * place (a shift of an operator with hours of his own, an `open` of a place or of an operator): only the latter are converted.
     *
     * @return  list<array{0:int,1:int,2:int,3:bool,4:int}>
     */
    private static function pieces(array $c, string $date): array
    {
        $w        = (int) (new \DateTime($date . ' 00:00:00', new \DateTimeZone('UTC')))->format('w');
        $locs     = (array) ($c['locations'] ?? []);
        $defLoc   = (int) ($c['defaultLocationId'] ?? 0);
        $baseLoc  = (int) ($c['locationId'] ?? 0) > 0 ? (int) $c['locationId'] : $defLoc;
        $opId     = (int) ($c['operatorId'] ?? 0);
        $resId    = (int) ($c['resourceId'] ?? 0);
        $siteS    = (int) $c['siteStart'];
        $siteE    = (int) $c['siteEnd'];
        $win      = [];
        $at       = [$baseLoc => true];   // the places this candidate works at (a place-wide `open` reaches only the ones he works at)

        if (!empty($c['own']) && $opId > 0 && $resId <= 0) {
            foreach ((array) ($c['shifts'] ?? []) as $r) {
                $r = (array) $r;
                if (!self::validShift($r)) {
                    continue;
                }
                $loc = (int) ($r['location_id'] ?? 0) > 0 ? (int) $r['location_id'] : $baseLoc;
                $at[$loc] = true;
                if ((int) $r['weekday'] !== $w || !self::covers($r['valid_from'] ?? null, $r['valid_to'] ?? null, $date)
                    || (!empty($c['placeDays']) && !\in_array($w, array_map('intval', (array) $c['siteDays']), true))) {
                    continue;
                }
                // each shift stays inside the opening hours of its place; a place with no hours of its own limits nobody
                // and inside the days and hours of the place of a meeting in person, when it has its own
                $from = empty($c['placeHours']) ? (int) $r['start_min'] : max((int) $r['start_min'], $siteS);
                $to   = empty($c['placeHours']) ? (int) $r['end_min'] : min((int) $r['end_min'], $siteE);
                foreach ($to > $from ? self::cut($locs[$loc]['hours'] ?? null, $w, $from, $to) : [] as [$a, $b]) {
                    $win[] = [$a, $b, $loc, false, max(0, (int) ($r['resource_id'] ?? 0))];
                }
            }
        } elseif ($resId > 0) {
            // the closures of the site and of the place are already in the hours of whoever is booked with it: here only what is its own
            foreach (\is_array($c['resourceHours'] ?? null) ? ($c['resourceHours'][$w] ?? []) : [[0, 1440]] as [$a, $b]) {
                $win[] = [$a, $b, $baseLoc, false, 0];
            }
        } elseif (\is_array($locs[$baseLoc]['hours'] ?? null)) {
            // the place has opening hours of its own: whoever has none of his own follows them (several stretches a day = a pause for everybody)
            $lo = empty($c['serviceHours']) ? 0 : $siteS;
            $hi = empty($c['serviceHours']) ? 1440 : $siteE;
            if (empty($c['serviceDays']) || \in_array($w, array_map('intval', (array) $c['siteDays']), true)) {
                foreach (self::cut($locs[$baseLoc]['hours'], $w, $lo, $hi) as [$a, $b]) {
                    $win[] = [$a, $b, $baseLoc, false, 0];
                }
            }
        } elseif (\in_array($w, array_map('intval', (array) $c['siteDays']), true)) {
            // the window of the site is in the clock of the site: same slots as 0.37.0 whatever zone the default place was migrated with
            $win[] = [$siteS, $siteE, $baseLoc, true, 0];
        }

        $ex = [];
        foreach ((array) ($c['exceptions'] ?? []) as $x) {
            $x = (array) $x;
            $n = self::normaliseException($x, $date, $siteS, $siteE);
            if ($n !== null) {
                $ex[] = $n;
            }
        }
        usort($ex, static fn($p, $q) => [self::SCOPE_RANK[$p['scope']], $p['id']] <=> [self::SCOPE_RANK[$q['scope']], $q['id']]);

        foreach ($ex as $x) {
            if ($resId > 0 && $x['scope'] !== 'resource') {
                continue;
            }
            switch ($x['scope']) {
                case 'operator':
                    if ($opId <= 0 || $resId > 0 || $x['scope_id'] !== $opId) {
                        continue 2;
                    }
                    break;
                case 'resource':
                    if ($resId <= 0 || $x['scope_id'] !== $resId) {
                        continue 2;
                    }
                    break;
                case 'location':
                    if ($x['scope_id'] <= 0 || ($x['kind'] === 'open' && empty($at[$x['scope_id']]))) {
                        continue 2;
                    }
                    break;
            }
            if ($x['kind'] === 'open') {
                $loc = $x['scope'] === 'location' ? $x['scope_id'] : ($x['location_id'] > 0 ? $x['location_id'] : $baseLoc);
                $win[] = [$x['start'], $x['end'], $loc, $x['scope'] === 'site' && $x['location_id'] <= 0, $x['scope'] === 'operator' ? $x['resource_id'] : 0];
                continue;
            }
            // closed: the whole day or a stretch, of every place, or only of the place the rule names
            $only = $x['scope'] === 'location' ? $x['scope_id'] : $x['location_id'];
            $cut  = [];
            foreach ($win as [$a, $b, $loc, $sc, $room]) {
                if (($only > 0 && $loc !== $only) || $x['end'] <= $a || $x['start'] >= $b) {
                    $cut[] = [$a, $b, $loc, $sc, $room];
                    continue;
                }
                if ($x['start'] > $a) {
                    $cut[] = [$a, $x['start'], $loc, $sc, $room];
                }
                if ($x['end'] < $b) {
                    $cut[] = [$x['end'], $b, $loc, $sc, $room];
                }
            }
            $win = $cut;
        }

        return $win;
    }

    /** A schedule row that makes sense: weekday 0..6, minutes 0..1440 with start before end, dates empty or real. */
    private static function validShift(array $r): bool
    {
        return isset($r['weekday'], $r['start_min'], $r['end_min'])
            && is_numeric($r['weekday']) && (int) $r['weekday'] >= 0 && (int) $r['weekday'] <= 6
            && is_numeric($r['start_min']) && is_numeric($r['end_min'])
            && (int) $r['start_min'] >= 0 && (int) $r['end_min'] <= 1440 && (int) $r['end_min'] > (int) $r['start_min']
            && self::dateOk($r['valid_from'] ?? null) && self::dateOk($r['valid_to'] ?? null);
    }

    private static function dateOk($v): bool
    {
        return $v === null || $v === '' || (\is_string($v) && preg_match('/^\d{4}-\d{2}-\d{2}/', $v) === 1);
    }

    private static function covers($from, $to, string $date): bool
    {
        return ($from === null || $from === '' || substr((string) $from, 0, 10) <= $date) && ($to === null || $to === '' || substr((string) $to, 0, 10) >= $date);
    }

    /**
     * An exception row that covers the date and makes sense, in a fixed shape; null = skipped. See the class comment for what is skipped.
     *
     * @return  array{scope:string,scope_id:int,kind:string,start:int,end:int,location_id:int,resource_id:int,id:int}|null
     */
    private static function normaliseException(array $x, string $date, int $siteS, int $siteE): ?array
    {
        $scope = (string) ($x['scope'] ?? '');
        $kind  = (string) ($x['kind'] ?? '');
        if (!isset(self::SCOPE_RANK[$scope]) || !\in_array($kind, ['closed', 'open'], true)) {
            return null;
        }
        $df = $x['date_from'] ?? null;
        $dt = $x['date_to'] ?? null;
        if (!\is_string($df) || !\is_string($dt) || !self::dateOk($df) || !self::dateOk($dt) || $df === '' || $dt === '') {
            return null;
        }
        $df = substr($df, 0, 10);
        $dt = substr($dt, 0, 10);
        if ($df > $dt || $df > $date || $dt < $date) {
            return null;
        }
        $sm = $x['start_min'] ?? null;
        $em = $x['end_min'] ?? null;
        if ($kind === 'closed') {
            // a closed day written with empty minutes ('' instead of NULL) still closes the whole day: in doubt the day stays closed
            $sm = $sm === '' ? null : $sm;
            $em = $em === '' ? null : $em;
        }
        if (($sm !== null && !is_numeric($sm)) || ($em !== null && !is_numeric($em))) {
            return null;
        }
        if ($kind === 'closed') {
            $s = $sm === null ? 0 : max(0, min(1440, (int) $sm));
            $e = $em === null ? 1440 : max(0, min(1440, (int) $em));
        } else {
            $s = $sm === null ? $siteS : (int) $sm;
            $e = $em === null ? $siteE : (int) $em;
            if ($s < 0 || $e > 1440) {
                return null;
            }
        }
        if ($e <= $s) {
            return null;
        }

        return ['scope' => $scope, 'scope_id' => (int) ($x['scope_id'] ?? 0), 'kind' => $kind, 'start' => $s, 'end' => $e,
                'location_id' => max(0, (int) ($x['location_id'] ?? 0)), 'resource_id' => max(0, (int) ($x['resource_id'] ?? 0)), 'id' => (int) ($x['id'] ?? 0)];
    }

    /**
     * A stretch cut to the opening hours of its place on that weekday (the intersection); no hours of its own (null) = left as it is. Public so the
     * screen that edits the hours warns with exactly the arithmetic the planner uses: what this returns is what can be booked.
     *
     * @param   array<int,list<array{0:int,1:int}>>|null  $open  the week of {@see parseLocationHours()}
     * @return  list<array{0:int,1:int}>
     */
    public static function cut($open, int $weekday, int $start, int $end): array
    {
        if (!\is_array($open)) {
            return [[$start, $end]];
        }
        $out = [];
        foreach ($open[$weekday] ?? [] as [$a, $b]) {
            $s = max($start, $a);
            $e = min($end, $b);
            if ($e > $s) {
                $out[] = [$s, $e];
            }
        }

        return $out;
    }

    /** Sort and merge: stretches that touch or overlap become one. */
    private static function merge(array $win): array
    {
        usort($win, static fn($a, $b) => $a[0] <=> $b[0]);
        $merged = [];
        foreach ($win as $x) {
            $n = \count($merged);
            if ($n && $x[0] <= $merged[$n - 1][1]) {
                $merged[$n - 1][1] = max($merged[$n - 1][1], $x[1]);
            } else {
                $merged[] = [$x[0], $x[1]];
            }
        }

        return $merged;
    }

    private static function shiftDay(string $day, int $delta): string
    {
        return (new \DateTime($day . ' 00:00:00', new \DateTimeZone('UTC')))->modify(($delta >= 0 ? '+' : '') . $delta . ' day')->format('Y-m-d');
    }

    /**
     * A stretch of a date in another zone as wall-clock minutes of the day of the site, cut to that day (what falls on the day before or after is
     * not this day's). The two ends are turned as instants, so a day with a change of clock (23 or 25 hours) is exact.
     *
     * @return  array{0:int,1:int}|null
     */
    private static function toSiteDay(string $placeDay, \DateTimeZone $placeTz, int $a, int $b, string $siteDay, \DateTimeZone $siteTz): ?array
    {
        $utc  = new \DateTimeZone('UTC');
        $base = new \DateTimeImmutable($siteDay . ' 00:00:00', $utc);
        $wall = static function (int $m) use ($placeDay, $placeTz, $siteTz, $utc, $base): int {
            $t = (new \DateTimeImmutable($placeDay . ' 00:00:00', $placeTz))->setTime(intdiv($m, 60), $m % 60)->setTimezone($siteTz);
            $d = (int) $base->diff(new \DateTimeImmutable($t->format('Y-m-d') . ' 00:00:00', $utc))->format('%r%a');

            return $d * 1440 + (int) $t->format('G') * 60 + (int) $t->format('i');
        };
        $s = max(0, $wall($a));
        $e = min(1440, $wall($b));

        return $e > $s ? [$s, $e] : null;
    }
}
