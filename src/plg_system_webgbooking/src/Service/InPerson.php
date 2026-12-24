<?php

/**
 * @package     WebG Booking
 * @copyright   (C) 2026 Marco Galassi / WebG
 * @license     GNU General Public License version 2 or later; see LICENSE
 */

namespace WebG\Plugin\System\Webgbooking\Service;

\defined('_JEXEC') or die;

/**
 * Meetings in person as a choice beside the usual one of an event type (video call, phone call): switched on and off on each event type, with one or more
 * places, each with its address, its directions and, if it wants, its own days and hours. Off, or without places, the event type works as it always did.
 * Pure: no database, no Joomla.
 */
final class InPerson
{
    public const MAX = 20;

    /** What the administrator wrote (a list of rows, or its JSON) as the clean list the rest of the code reads; rows without a name are dropped. */
    public static function places(mixed $raw): array
    {
        if (\is_string($raw)) {
            $raw = json_decode($raw, true);
        }
        $out = [];
        foreach (\is_array($raw) ? $raw : [] as $r) {
            $r     = (array) $r;
            $title = self::line($r['title'] ?? '', 120);
            if ($title === '' || \count($out) >= self::MAX) {
                continue;
            }
            $from = self::time($r['from'] ?? '');
            $to   = self::time($r['to'] ?? '');
            if ($from === null || $to === null || $from >= $to) {
                $from = $to = null;
            }
            $days = array_values(array_unique(array_map('intval', array_filter((array) ($r['days'] ?? []), static fn($d): bool => \is_scalar($d) && preg_match('/^[0-6]$/', (string) $d) === 1))));
            sort($days);
            $p      = ['t' => $title, 'a' => self::line($r['address'] ?? '', 200), 'i' => self::line($r['info'] ?? '', 300), 'd' => $days, 'f' => $from, 'u' => $to];
            $k      = substr(hash('sha256', (string) json_encode([$p['t'], $p['a'], $days, $from, $to])), 0, 10);
            $out[$k] = ['k' => $k] + $p;
        }

        return array_values($out);
    }

    /** The first thing wrong in what the administrator wrote: '' | 'title' | 'address' | 'hours' | 'many' | 'none'. */
    public static function problem(mixed $raw, bool $on): string
    {
        $rows = array_values(array_filter(\is_array($raw) ? $raw : [], 'is_array'));
        if ($on && !$rows) {
            return 'none';
        }
        if (\count($rows) > self::MAX) {
            return 'many';
        }
        foreach ($rows as $r) {
            if (self::line($r['title'] ?? '', 120) === '') {
                return 'title';
            }
            if (self::line($r['address'] ?? '', 200) === '') {
                return 'address';
            }
            [$f, $t] = [trim((string) ($r['from'] ?? '')), trim((string) ($r['to'] ?? ''))];
            if (($f !== '' || $t !== '') && (self::time($f) === null || self::time($t) === null || self::time($f) >= self::time($t))) {
                return 'hours';
            }
        }

        return '';
    }

    /**
     * The ways the customer can choose from: the ones the event type always had, then the places. Empty = no places, the usual flow.
     *
     * @return list<string> 'meet' | 'phone' | 'p:<key of a place>'
     */
    public static function ways(string $location, array $places): array
    {
        if (!$places) {
            return [];
        }
        $base = ['phone' => ['phone'], 'choice' => ['meet', 'phone'], 'place' => []][$location] ?? ['meet'];

        return array_merge($base, array_map(static fn(array $p): string => 'p:' . $p['k'], $places));
    }

    /**
     * The event as it is for the way that was chosen: the days and hours of the place, if it has its own, and what to remember on the booking ('at').
     * null = a way this event does not offer. Without places nothing is touched, whatever is asked.
     */
    public static function apply(array $ev, string $way): ?array
    {
        $places = (array) ($ev['pl'] ?? []);
        $ways   = self::ways((string) ($ev['loc'] ?? 'meet'), $places);
        if (!$ways) {
            return $ev;
        }
        if ($way === '' && \count($ways) === 1) {
            $way = $ways[0];
        }
        if (!\in_array($way, $ways, true)) {
            return null;
        }
        if (!str_starts_with($way, 'p:')) {
            $ev['loc'] = $way;

            return $ev;
        }
        foreach ($places as $p) {
            if ('p:' . $p['k'] === $way) {
                $ev['loc'] = 'place';
                $ev['at']  = ['t' => $p['t'], 'a' => $p['a'], 'i' => $p['i']];
                if ($p['f'] !== null) {
                    $ev['ws'] = $p['f'];
                    $ev['we'] = $p['u'];
                    $ev['at']['h'] = 1;   // these hours are the place's: they hold for who works by his own hours too
                }
                if ($p['d']) {
                    $ev['wd'] = $p['d'];
                    $ev['at']['d'] = 1;
                }

                return $ev;
            }
        }

        return null;
    }

    /** What the booking remembers of the place, or null (a booking made any other way). @return array{t:string,a:string,i:string}|null */
    public static function of(object $row): ?array
    {
        if (($row->location ?? '') !== 'place') {
            return null;
        }
        $at = json_decode((string) ($row->avail_cfg ?? ''), true)['at'] ?? null;

        return \is_array($at) && trim((string) ($at['t'] ?? '')) !== '' ? ['t' => (string) $at['t'], 'a' => (string) ($at['a'] ?? ''), 'i' => (string) ($at['i'] ?? '')] : null;
    }

    private static function time(mixed $v): ?string
    {
        return \is_scalar($v) && preg_match('/^([01]?\d|2[0-3]):([0-5]\d)$/', trim((string) $v), $m) ? sprintf('%02d:%s', (int) $m[1], $m[2]) : null;
    }

    private static function line(mixed $v, int $max): string
    {
        return \is_scalar($v) ? mb_substr(trim((string) preg_replace('/\s+/u', ' ', strip_tags((string) $v))), 0, $max) : '';
    }
}
