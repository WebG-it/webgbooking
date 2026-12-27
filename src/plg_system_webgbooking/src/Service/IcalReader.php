<?php

/**
 * @package     plg_system_webgbooking
 * @copyright   (C) 2026 Marco Galassi / WebG
 * @license     GNU General Public License version 2 or later
 */

namespace WebG\Plugin\System\Webgbooking\Service;

\defined('_JEXEC') or die;

/**
 * Reads an iCalendar text (RFC 5545), the one behind the "secret address" of Google Calendar, Outlook or Apple, and gives back ONLY when the
 * person is busy: [start, end] pairs. Titles, places and people of the appointments are never kept.
 *
 * Not busy: events marked as free (TRANSP:TRANSPARENT, or FREE for Outlook), cancelled ones, invitations the owner declined. Repeated events are
 * worked out in their own time zone (an appointment at 9 stays at 9 when the clocks change), with their exceptions and the moved occurrences.
 * A repetition written in a way this class does not know is counted in "skipped" and its first occurrence is kept: the panel says so.
 */
final class IcalReader
{
    /** Occurrences one rule may produce, and periods it may walk through: a rule written to be endless stops here. */
    private const MAX_STEPS = 20000;

    /** Busy intervals of one calendar (after joining the ones that touch). */
    public const MAX_BUSY = 20000;

    /** Properties of repeated events kept in memory. */
    private const MAX_KEPT = 100000;

    /** The only properties that are read. */
    private const PROPS = ['BEGIN', 'END', 'X-WR-CALNAME', 'X-WR-TIMEZONE', 'FREEBUSY', 'UID', 'DTSTART', 'DTEND', 'DURATION', 'RRULE', 'RDATE', 'EXDATE',
        'RECURRENCE-ID', 'TRANSP', 'STATUS', 'ATTENDEE', 'X-MICROSOFT-CDO-BUSYSTATUS'];

    private const DAYS = ['SU' => 0, 'MO' => 1, 'TU' => 2, 'WE' => 3, 'TH' => 4, 'FR' => 5, 'SA' => 6];

    /** The names Windows and Outlook give to the time zones (without spaces and the last two words), for the servers without the intl extension. */
    private const WINDOWS = [
        'W.Europe' => 'Europe/Berlin', 'CentralEurope' => 'Europe/Budapest', 'Romance' => 'Europe/Paris',
        'CentralEuropean' => 'Europe/Warsaw', 'GMT' => 'Europe/London', 'Greenwich' => 'Atlantic/Reykjavik',
        'E.Europe' => 'Europe/Chisinau', 'FLE' => 'Europe/Kiev', 'GTB' => 'Europe/Bucharest',
        'Eastern' => 'America/New_York', 'Central' => 'America/Chicago', 'Mountain' => 'America/Denver',
        'Pacific' => 'America/Los_Angeles', 'UTC' => 'UTC',
    ];

    private \DateTimeZone $tz;

    /** @var array<string,\DateTimeZone> */
    private array $zones = [];

    private int $from;

    private int $to;

    private float $deadline;

    private int $skipped = 0;

    /**
     * @param  \DateTimeZone  $site     the zone of the site: the one of an all-day event and of a time without a zone
     * @param  int            $from     first instant that matters
     * @param  int            $to       last instant that matters
     * @param  float          $seconds  time the reading may take
     */
    public function __construct(\DateTimeZone $site, int $from, int $to, float $seconds = 8.0)
    {
        $this->tz       = $site;
        $this->from     = $from;
        $this->to       = $to;
        $this->deadline = microtime(true) + $seconds;
    }

    /**
     * @param   callable(string,int,int):bool|null  $own  is this UID, from and to these instants, a booking of this site? (it already blocks its time here)
     *
     * @return  array{busy:list<array{0:int,1:int}>,name:string,events:int,skipped:int}
     *
     * @throws  \UnexpectedValueException  'notical' (it is not a calendar), 'toobig' (too many appointments, or too long to read)
     */
    public function read(string $text, ?callable $own = null): array
    {
        if (strncmp($text, "\xEF\xBB\xBF", 3) === 0) {
            $text = substr($text, 3);
        }
        $text = ltrim($text);
        if (strncasecmp($text, 'BEGIN:VCALENDAR', 15) !== 0 || stripos($text, 'END:VCALENDAR') === false) {
            throw new \UnexpectedValueException('notical');
        }

        $name   = '';
        $stack  = [];
        $cur    = null;
        $busy   = [];
        $kept   = 0;    // properties kept in memory
        $owner  = '';
        $series = [];   // uid => the events that repeat, with their moved occurrences (the others are worked out at once: years of history take no memory)
        $events = 0;
        $free   = [];
        foreach ($this->lines($text) as $line) {
            [$prop, $par, $val] = self::split($line);
            if ($prop === 'BEGIN') {
                $stack[] = strtoupper($val);
                if ($stack === ['VCALENDAR', 'VEVENT']) {
                    $cur = [];
                } elseif ($stack === ['VCALENDAR', 'VFREEBUSY']) {
                    $events++;
                }
                continue;
            }
            if ($prop === 'END') {
                if ($stack === ['VCALENDAR', 'VEVENT'] && $cur !== null) {
                    $events++;
                    $uid = (string) ($cur['UID'][0][1] ?? '');
                    if (isset($cur['RRULE']) || isset($cur['RDATE']) || isset($cur['RECURRENCE-ID'])) {
                        $series[$uid !== '' ? $uid : '#' . $events][] = $cur;
                        $kept += array_sum(array_map('count', $cur));
                    } else {
                        foreach ($this->busyOf([$cur]) as $b) {
                            if ($own === null || $uid === '' || !$own($uid, $b[0], $b[1])) {
                                $busy[] = $b;
                            }
                        }
                    }
                    $cur = null;
                    if ($kept > self::MAX_KEPT || \count($busy) > 2 * self::MAX_BUSY) {
                        throw new \UnexpectedValueException('toobig');
                    }
                }
                array_pop($stack);
                continue;
            }
            if ($stack === ['VCALENDAR']) {
                if ($prop === 'X-WR-CALNAME') {
                    $name  = self::text($val);
                    $owner = filter_var($name, FILTER_VALIDATE_EMAIL) ? strtolower($name) : '';   // Google names the main calendar after its owner
                } elseif ($prop === 'X-WR-TIMEZONE') {
                    $this->zones[''] = $this->zone($val);
                }
            } elseif ($prop === 'FREEBUSY' && $stack === ['VCALENDAR', 'VFREEBUSY']) {     // a calendar that gives only the busy hours
                if (strtoupper($par['FBTYPE'] ?? 'BUSY') !== 'FREE') {
                    foreach (explode(',', $val) as $v) {
                        $this->period($free, $par, $v);
                    }
                }
            } elseif ($cur !== null && \count($stack) === 2) {      // what is inside an alarm is not of the event
                switch ($prop) {
                    case 'UID': case 'DTSTART': case 'DTEND': case 'DURATION': case 'RRULE': case 'RDATE': case 'EXDATE':
                    case 'RECURRENCE-ID': case 'TRANSP': case 'STATUS': case 'X-MICROSOFT-CDO-BUSYSTATUS':
                        if (\count($cur[$prop] ?? []) >= 5000) {
                            throw new \UnexpectedValueException('toobig');
                        }
                        $cur[$prop][] = [$par, $val];
                        break;
                    case 'ATTENDEE':                                // of the people invited only the answer of the owner matters
                        if ($owner !== '' && strtoupper($par['PARTSTAT'] ?? '') === 'DECLINED' && strtolower((string) preg_replace('/^mailto:/i', '', trim($val))) === $owner) {
                            $cur['DECLINED'] = [[[], '1']];
                        }
                }
            }
        }

        $busy = array_merge($busy, $free);
        foreach ($series as $list) {
            foreach ($this->busyOf($list) as $b) {
                $busy[] = $b;
            }
            if (\count($busy) > 4 * self::MAX_BUSY) {
                $busy = self::join($busy);
            }
            $this->tick();
        }

        $busy = self::join($busy);
        if (\count($busy) > self::MAX_BUSY) {
            throw new \UnexpectedValueException('toobig');
        }

        return ['busy' => $busy, 'name' => mb_substr($name, 0, 190), 'events' => $events, 'skipped' => $this->skipped];
    }

    /** Intervals in order, the ones that touch or overlap made one. */
    public static function join(array $busy): array
    {
        sort($busy);
        $out = [];
        foreach ($busy as [$s, $e]) {
            $n = \count($out) - 1;
            if ($n >= 0 && $s <= $out[$n][1]) {
                $out[$n][1] = max($out[$n][1], $e);
            } else {
                $out[] = [$s, $e];
            }
        }

        return $out;
    }

    /** What one event keeps busy, with its repetitions. */
    private function busyOf(array $list): array
    {
        $out   = [];
        $moved = [];
        foreach ($list as $ev) {
            if (isset($ev['RECURRENCE-ID'])) {
                $at = $this->when($ev['RECURRENCE-ID'][0]);
                if ($at !== null) {
                    $moved[$at->getTimestamp()] = true;     // this occurrence is described apart (moved, changed or cancelled)
                }
                if (isset($ev['RECURRENCE-ID'][0][0]['RANGE'])) {
                    $this->skipped++;                       // "this one and the ones after it": only this one is read
                }
            }
        }
        foreach ($list as $ev) {
            $start = isset($ev['DTSTART']) ? $this->when($ev['DTSTART'][0]) : null;
            if (!$this->blocks($ev)) {
                continue;
            }
            if ($start === null) {
                $this->skipped++;
                continue;
            }
            $allDay = self::isDate($ev['DTSTART'][0]);
            $end    = $this->ender($ev, $start, $allDay);
            if (isset($ev['RECURRENCE-ID']) || (!isset($ev['RRULE']) && !isset($ev['RDATE']))) {
                $this->add($out, $start, $end);
                continue;
            }
            $skip = $moved;
            foreach ($ev['EXDATE'] ?? [] as [$par, $val]) {
                foreach (explode(',', $val) as $v) {
                    $x = $this->when([$par, $v]);
                    if ($x !== null) {
                        $skip[$x->getTimestamp()] = true;
                    }
                }
            }
            $starts = [$start];
            foreach ($ev['RRULE'] ?? [] as [, $rule]) {
                $starts = array_merge($starts, $this->repeat($start, $rule, $allDay, $end));
            }
            foreach ($ev['RDATE'] ?? [] as [$par, $val]) {
                foreach (explode(',', $val) as $v) {
                    if (strpos($v, '/') !== false) {
                        $this->period($out, $par, $v);
                        continue;
                    }
                    $x = $this->when([$par, $v]);
                    if ($x !== null) {
                        $starts[] = $x;
                    }
                }
            }
            $seen = [];
            foreach ($starts as $s) {
                $ts = $s->getTimestamp();
                if (!isset($skip[$ts]) && !isset($seen[$ts])) {
                    $seen[$ts] = true;
                    $this->add($out, $s, $end);
                }
            }
        }

        return $out;
    }

    private function add(array &$out, \DateTimeImmutable $start, callable $end): void
    {
        $s = $start->getTimestamp();
        $e = $end($start);
        if ($e > $s && $e > $this->from && $s < $this->to) {
            $out[] = [$s, $e];
        }
    }

    /** "start/end" or "start/length". */
    private function period(array &$out, array $par, string $text): void
    {
        [$a, $b] = explode('/', $text, 2) + [1 => ''];
        $start   = $this->when([$par, $a]);
        if ($start === null || $b === '') {
            $this->skipped++;

            return;
        }
        $this->add($out, $start, $this->ender([preg_match('/^\+?P/i', trim($b)) ? 'DURATION' : 'DTEND' => [[$par, trim($b)]]], $start, false));
    }

    /** Does this event keep its owner busy? */
    private function blocks(array $ev): bool
    {
        return !isset($ev['DECLINED']) && strtoupper($ev['TRANSP'][0][1] ?? '') !== 'TRANSPARENT' && strtoupper($ev['STATUS'][0][1] ?? '') !== 'CANCELLED'
            && strtoupper($ev['X-MICROSOFT-CDO-BUSYSTATUS'][0][1] ?? '') !== 'FREE';
    }

    /** From the start of an occurrence to its end: the same length for the hours, the same number of days for an all-day event. */
    private function ender(array $ev, \DateTimeImmutable $start, bool $allDay): callable
    {
        if (isset($ev['DTEND'])) {
            $end = $this->when($ev['DTEND'][0]);
            if ($end !== null) {
                if ($allDay) {
                    $days = max(1, (int) round(($end->getTimestamp() - $start->getTimestamp()) / 86400));

                    return static fn(\DateTimeImmutable $s): int => $s->modify('+' . $days . ' days')->getTimestamp();
                }
                $len = $end->getTimestamp() - $start->getTimestamp();

                return static fn(\DateTimeImmutable $s): int => $s->getTimestamp() + $len;
            }
        }
        if (preg_match('/^\+?P(?:(\d{1,4})W)?(?:(\d{1,5})D)?(?:T(?:(\d{1,5})H)?(?:(\d{1,6})M)?(?:(\d{1,8})S)?)?$/', strtoupper($ev['DURATION'][0][1] ?? ''), $m)) {
            $days = 7 * (int) ($m[1] ?? 0) + (int) ($m[2] ?? 0);
            $secs = 3600 * (int) ($m[3] ?? 0) + 60 * (int) ($m[4] ?? 0) + (int) ($m[5] ?? 0);

            return static fn(\DateTimeImmutable $s): int => $s->modify('+' . $days . ' days')->getTimestamp() + $secs;
        }

        return $allDay ? static fn(\DateTimeImmutable $s): int => $s->modify('+1 day')->getTimestamp() : static fn(\DateTimeImmutable $s): int => $s->getTimestamp();
    }

    /**
     * The occurrences of a rule after the first one (which is always there), up to the end of the window.
     *
     * @return  list<\DateTimeImmutable>
     */
    private function repeat(\DateTimeImmutable $start, string $rule, bool $allDay, callable $end): array
    {
        $r = [];
        foreach (explode(';', strtoupper(trim($rule))) as $p) {
            if (strpos($p, '=') !== false) {
                [$k, $v] = explode('=', $p, 2);
                $r[$k]   = $v;
            }
        }
        $freq = $r['FREQ'] ?? '';
        $int  = max(1, min(1000, (int) ($r['INTERVAL'] ?? 1)));
        if (!\in_array($freq, ['DAILY', 'WEEKLY', 'MONTHLY', 'YEARLY'], true) || array_diff(array_keys($r), ['FREQ', 'INTERVAL', 'COUNT', 'UNTIL', 'BYDAY', 'BYMONTHDAY', 'BYMONTH', 'BYSETPOS', 'WKST'])) {
            $this->skipped++;

            return [];
        }
        $left  = isset($r['COUNT']) ? max(0, (int) $r['COUNT']) - 1 : PHP_INT_MAX;    // the first one counts
        $until = $this->to;
        if (isset($r['UNTIL'])) {
            $u = $this->when([[], $r['UNTIL']], $start->getTimezone());
            if ($u !== null) {
                $until = min($until, self::isDate([[], $r['UNTIL']]) ? $u->modify('+1 day')->getTimestamp() - 1 : $u->getTimestamp());
            }
        }
        $months = self::ints($r['BYMONTH'] ?? '', 1, 12);
        $mdays  = self::ints($r['BYMONTHDAY'] ?? '', -31, 31);
        $pos    = self::ints($r['BYSETPOS'] ?? '', -366, 366);
        $bydays = [];
        foreach (array_unique(array_filter(explode(',', $r['BYDAY'] ?? ''))) as $d) {
            if (!preg_match('/^([+-]?\d{1,2})?(SU|MO|TU|WE|TH|FR|SA)$/', trim($d), $m)) {
                $this->skipped++;

                return [];
            }
            $bydays[] = [(int) ($m[1] ?? 0), self::DAYS[$m[2]]];
            if (\count($bydays) > 400) {
                $this->skipped++;

                return [];
            }
        }

        $wk    = self::DAYS[$r['WKST'] ?? 'MO'] ?? 1;
        $utc   = new \DateTimeZone('UTC');
        $first = new \DateTimeImmutable($start->format('Y-m-d'), $utc);      // the days are walked in UTC: no clock change in the way
        $base  = match ($freq) {
            'DAILY'   => $first,
            'WEEKLY'  => $first->modify('-' . (((int) $first->format('w') - $wk + 7) % 7) . ' days'),
            'MONTHLY' => $first->modify('first day of this month'),
            'YEARLY'  => new \DateTimeImmutable($first->format('Y') . '-01-01', $utc),
        };
        $unit = ['DAILY' => 'days', 'WEEKLY' => 'weeks', 'MONTHLY' => 'months', 'YEARLY' => 'years'][$freq];
        $n    = 0;
        if ($left === PHP_INT_MAX) {
            // without a count nothing has to be counted: start next to the window, not years before it
            $gap  = max(0, $this->from - $start->getTimestamp() - max(0, $end($start) - $start->getTimestamp())) / 86400;
            $n    = max(0, (int) floor($gap / (['DAILY' => 1, 'WEEKLY' => 7, 'MONTHLY' => 31, 'YEARLY' => 366][$freq] * $int)) - 1);
        }
        $time = $start->format('H:i:s');
        $out  = [];
        for ($i = 0; $i < self::MAX_STEPS && $left > 0; $i++, $n++) {
            if ($i % 20 === 19) {
                $this->tick();
            }
            $p = $base->modify('+' . ($n * $int) . ' ' . $unit);
            if ($p->getTimestamp() - 86400 > $until) {
                return $out;
            }
            foreach ($this->daysOf($freq, $p, $first, $months, $mdays, $bydays, $pos) as $day) {
                if ($day <= $first->format('Y-m-d')) {
                    continue;
                }
                $at = new \DateTimeImmutable($day . ' ' . $time, $start->getTimezone());
                if ($at->getTimestamp() > $until) {
                    return $out;
                }
                $out[] = $at;
                if (--$left <= 0) {
                    return $out;
                }
            }
        }
        if ($left > 0) {
            $this->skipped++;   // more than this class walks through: the ones found are kept, and the panel says it is not complete
        }

        return $out;
    }

    /** The days ("Y-m-d", in order) a rule gives in one period. */
    private function daysOf(string $freq, \DateTimeImmutable $p, \DateTimeImmutable $first, array $months, array $mdays, array $bydays, array $pos): array
    {
        $days = [];
        $wd   = array_column($bydays, 1);
        if ($freq === 'DAILY' || $freq === 'WEEKLY') {
            for ($i = 0; $i < ($freq === 'DAILY' ? 1 : 7); $i++) {
                $d = $p->modify('+' . $i . ' days');
                $w = (int) $d->format('w');
                if ($bydays ? !\in_array($w, $wd, true) : ($freq === 'WEEKLY' && $w !== (int) $first->format('w'))) {
                    continue;
                }
                if (($months && !\in_array((int) $d->format('n'), $months, true)) || ($mdays && !self::isMonthDay($d, $mdays))) {
                    continue;
                }
                $days[] = $d->format('Y-m-d');
            }
        } elseif ($freq === 'YEARLY' && $bydays && !$months && !$mdays) {
            $days = self::weekdays($p, $p->modify('+1 year'), $bydays);       // "the 20th Monday of the year"
        } else {
            $list = $freq === 'MONTHLY' ? [(int) $p->format('n')] : ($months ?: ($mdays ? range(1, 12) : [(int) $first->format('n')]));
            foreach ($list as $m) {
                if ($freq === 'MONTHLY' && $months && !\in_array($m, $months, true)) {
                    continue;
                }
                $a    = $p->setDate((int) $p->format('Y'), $m, 1);
                $last = (int) $a->format('t');
                if ($bydays) {
                    $got = self::weekdays($a, $a->modify('+1 month'), $bydays);
                    if ($mdays) {
                        $got = array_filter($got, static fn($d) => self::isMonthDay(new \DateTimeImmutable($d), $mdays));
                    }
                } else {
                    $got = [];
                    foreach ($mdays ?: [(int) $first->format('j')] as $d) {
                        $d = $d < 0 ? $last + 1 + $d : $d;
                        if ($d >= 1 && $d <= $last) {                         // the 31st, in the months that have it
                            $got[] = $a->setDate((int) $a->format('Y'), $m, $d)->format('Y-m-d');
                        }
                    }
                }
                array_push($days, ...array_values($got));
            }
        }
        $days = array_values(array_unique($days));
        sort($days);
        if ($pos) {
            $pick = [];
            foreach ($pos as $i) {
                $k = $i > 0 ? $i - 1 : \count($days) + $i;
                if (isset($days[$k])) {
                    $pick[] = $days[$k];
                }
            }
            $days = array_values(array_unique($pick));
            sort($days);
        }

        return $days;
    }

    /** The days of a weekday in a stretch: all of them (0), the second (2), the last (-1). */
    private static function weekdays(\DateTimeImmutable $a, \DateTimeImmutable $b, array $bydays): array
    {
        $out = [];
        foreach ($bydays as [$nth, $w]) {
            $all = [];
            for ($d = $a->modify('+' . (($w - (int) $a->format('w') + 7) % 7) . ' days'); $d < $b; $d = $d->modify('+7 days')) {
                $all[] = $d->format('Y-m-d');
            }
            if ($nth === 0) {
                array_push($out, ...$all);
            } elseif (isset($all[$k = $nth > 0 ? $nth - 1 : \count($all) + $nth])) {
                $out[] = $all[$k];
            }
        }

        return $out;
    }

    private static function isMonthDay(\DateTimeImmutable $d, array $mdays): bool
    {
        return \in_array((int) $d->format('j'), $mdays, true) || \in_array((int) $d->format('j') - (int) $d->format('t') - 1, $mdays, true);
    }

    private static function ints(string $list, int $lo, int $hi): array
    {
        return array_values(array_unique(array_filter(array_map('intval', $list === '' ? [] : explode(',', $list)), static fn($v) => $v !== 0 && $v >= $lo && $v <= $hi)));
    }

    /** Is the value a day without an hour? */
    private static function isDate(array $prop): bool
    {
        return (bool) preg_match('/^\d{8}$/', trim($prop[1]));
    }

    /** A date or an instant of the file. null = it cannot be read. */
    private function when(array $prop, ?\DateTimeZone $zone = null): ?\DateTimeImmutable
    {
        [$par, $val] = $prop;
        if (!preg_match('/^(\d{4})(\d\d)(\d\d)(?:T(\d\d)(\d\d)(\d\d)?(Z)?)?$/i', trim($val), $m) || !checkdate((int) $m[2], (int) $m[3], (int) $m[1])
            || (int) ($m[4] ?? 0) > 23 || (int) ($m[5] ?? 0) > 59) {
            return null;
        }
        $day = $m[1] . '-' . $m[2] . '-' . $m[3];
        if (!isset($m[4]) || $m[4] === '') {
            return new \DateTimeImmutable($day . ' 00:00:00', $zone ?? $this->tz);
        }
        $tz = !empty($m[7]) ? new \DateTimeZone('UTC') : ($zone ?? (isset($par['TZID']) ? $this->zone($par['TZID']) : ($this->zones[''] ?? $this->tz)));

        return new \DateTimeImmutable($day . ' ' . $m[4] . ':' . $m[5] . ':' . (($m[6] ?? '') !== '' ? min('59', $m[6]) : '00'), $tz);
    }

    private function zone(string $id): \DateTimeZone
    {
        $id = trim($id);
        if (isset($this->zones[$id])) {
            return $this->zones[$id];
        }
        $try = [$id, self::WINDOWS[(string) preg_replace('/Standard Time$| /', '', $id)] ?? ''];
        if (class_exists(\IntlTimeZone::class)) {
            $try[] = (string) (@\IntlTimeZone::getIDForWindowsID($id) ?: '');
        }
        if (preg_match('~([A-Za-z_]+/[A-Za-z_+\-0-9]+(?:/[A-Za-z_]+)?)$~', $id, $m)) {
            $try[] = $m[1];          // "/citadel.org/20250101_1/Europe/Rome"
        }
        foreach (array_filter($try) as $t) {
            try {
                return $this->zones[$id] = new \DateTimeZone($t);
            } catch (\Throwable $e) {
            }
        }

        return $this->zones[$id] = $this->zones[''] ?? $this->tz;
    }

    /** The lines of the file, the folded ones put together. */
    private function lines(string $text): \Generator
    {
        $len  = \strlen($text);
        $line = '';
        $n    = 0;
        for ($at = 0; $at < $len; $at = $nl + 1) {
            if (++$n % 500 === 0) {
                $this->tick();
            }
            $nl = strpos($text, "\n", $at);
            $nl = $nl === false ? $len : $nl;
            $l  = rtrim(substr($text, $at, $nl - $at), "\r");
            if ($l !== '' && ($l[0] === ' ' || $l[0] === "\t")) {
                if (\strlen($line) < 65536) {
                    $line .= substr($l, 1);
                }
                continue;
            }
            if ($line !== '' && $this->wanted($line)) {
                yield $line;
            }
            $line = $l;
        }
        if ($line !== '' && $this->wanted($line)) {
            yield $line;
        }
    }

    /** Titles, notes and the like are not even looked at. A line that matters and is too long to be true is declared. */
    private function wanted(string $line): bool
    {
        if (!\in_array(strtoupper(substr($line, 0, strcspn($line, ';:'))), self::PROPS, true)) {
            return false;
        }
        if (\strlen($line) >= 65536) {
            $this->skipped++;

            return false;
        }

        return true;
    }

    /** NAME;PARAM=value;PARAM="va:lue":value @return array{0:string,1:array<string,string>,2:string} */
    private static function split(string $line): array
    {
        if (!preg_match('/^([A-Za-z0-9-]+)((?:;[A-Za-z0-9-]+=(?:"[^"]*"|[^";:,])*+(?:,(?:"[^"]*"|[^";:,])*+)*+)*+):(.*)$/s', $line, $m)) {
            return ['', [], ''];
        }
        $par = [];
        if ($m[2] !== '' && preg_match_all('/;([A-Za-z0-9-]+)=("[^"]*"|[^;]*)/', $m[2], $p, PREG_SET_ORDER)) {
            foreach ($p as $x) {
                $par[strtoupper($x[1])] = trim($x[2], '"');
            }
        }

        return [strtoupper($m[1]), $par, $m[3]];
    }

    private static function text(string $v): string
    {
        return trim((string) preg_replace('/[\x00-\x1F\x7F]+/', ' ', strtr($v, ['\\n' => ' ', '\\N' => ' ', '\\,' => ',', '\\;' => ';', '\\\\' => '\\'])));
    }

    private function tick(): void
    {
        if (microtime(true) > $this->deadline) {
            throw new \UnexpectedValueException('toobig');
        }
    }
}
