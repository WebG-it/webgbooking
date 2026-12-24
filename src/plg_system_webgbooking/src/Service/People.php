<?php

/**
 * @package     WebG Booking
 * @copyright   (C) 2026 Marco Galassi / WebG
 * @license     GNU General Public License version 2 or later; see LICENSE
 */

namespace WebG\Plugin\System\Webgbooking\Service;

\defined('_JEXEC') or die;

use Joomla\CMS\Language\Transliterate;
use Joomla\Database\DatabaseInterface;
use Joomla\Database\ParameterType;

/**
 * Who booked. There is no table of the customers: a person is put together from the bookings, and this class is the only place that says when two bookings
 * are of the same one: the same name (whatever the capitals, the accents, the spaces and the order of the words) AND the same email or the same phone.
 * So a family that shares an address stays apart, and who changes email but not phone keeps one history.
 */
final class People
{
    private const TABLE = '#__webgbooking_bookings';
    private const READ  = 1000;

    /** "ROSSI  Màrio" and "Mario Rossi" are the same words. Pure. */
    public static function nameKey(string $name): string
    {
        $w = self::words($name);
        sort($w);

        return implode(' ', $w);
    }

    /** The digits that count of a phone (without the country code), '' when they are too few to say anything. Pure. */
    public static function phoneKey(?string $phone): string
    {
        $d = (string) preg_replace('/\D/', '', (string) $phone);

        return \strlen($d) >= 8 ? substr($d, -9) : '';
    }

    /**
     * The bookings, one group for each person. Pure.
     *
     * @param   list<object>  $rows  from the latest to the oldest
     * @return  list<list<object>>   each group in the same order, the groups in the order of their latest booking
     */
    public static function group(array $rows): array
    {
        $by   = [];   // mark => group
        $join = [];   // group => the group it was joined to
        $of   = [];
        $top  = static function (int $g) use (&$join): int {
            while (isset($join[$g])) {
                $g = $join[$g];
            }

            return $g;
        };
        foreach ($rows as $i => $r) {
            $n     = self::nameKey((string) $r->customer_name);
            $mail  = mb_strtolower(trim((string) $r->customer_email));
            $tel   = self::phoneKey($r->customer_phone ?? '');
            $marks = array_filter([$mail !== '' ? 'e' . $n . '|' . $mail : '', $tel !== '' ? 'p' . $n . '|' . $tel : '']) ?: ['x' . $i];
            $found = array_values(array_unique(array_map($top, array_intersect_key($by, array_flip($marks)))));
            $g     = $found ? min($found) : $i;
            foreach ($found as $f) {
                if ($f !== $g) {
                    $join[$f] = $g;
                }
            }
            foreach ($marks as $m) {
                $by[$m] = $g;
            }
            $of[$i] = $g;
        }
        $out = [];
        foreach ($rows as $i => $r) {
            $out[$top($of[$i])][] = $r;
        }
        ksort($out);

        return array_values($out);
    }

    /**
     * The people whose name, email or phone holds every word of the search. When the exact words find few, also who has nearly that name ("Rosi" for "Rossi").
     * The words are bound values; "%" and "_" typed by the user are letters.
     *
     * @param   string|null   $scope    the condition of StaffScope on the bookings the user may see, null = all of them
     * @param   list<string>  $columns  what to read of each booking (the name, the email, the phone and the day must be there)
     * @return  list<array{near:bool,rows:list<object>}>  who booked last first; near = the name is only similar
     */
    public static function search(DatabaseInterface $db, ?string $scope, string $search, array $columns, int $limit, bool $near = false): array
    {
        $typed = \array_slice(array_values(array_filter(preg_split('/\s+/u', trim($search)) ?: [], static fn($w): bool => $w !== '')), 0, 5);
        if (mb_strlen(implode('', $typed)) < 2) {
            return [];
        }
        $n    = $db->quoteName(...);
        $like = [];
        $q    = self::query($db, $scope, $columns);
        // only digits and what goes between them: a phone, "+39 333 12 34 567" as well as "3331234567"
        $phones = preg_match('/^[\d\s+().\/-]+$/', $search) ? self::phonePatterns($search) : [];
        if ($phones) {
            $or = [];
            foreach ($phones as $i => $p) {
                $like[$i] = '%' . $p . '%';
                $or[]     = self::digits($n('customer_phone')) . ' LIKE :a' . $i;
                $q->bind(':a' . $i, $like[$i]);
            }
            $q->where('(' . implode(' OR ', $or) . ')');
            $typed = [];
        }
        foreach ($typed as $i => $w) {
            $like[$i] = '%' . addcslashes($w, '%_\\') . '%';
            $or       = [$n('customer_name') . ' LIKE :a' . $i, $n('customer_email') . ' LIKE :b' . $i];
            $q->bind(':a' . $i, $like[$i])->bind(':b' . $i, $like[$i]);
            // a phone is compared by its digits: "333 12" finds "+39 33312..."
            $digits = (string) preg_replace('/\D/', '', $w);
            if (\strlen($digits) >= 3) {
                $like['p' . $i] = '%' . $digits . '%';
                $or[]           = self::digits($n('customer_phone')) . ' LIKE :c' . $i;
                $q->bind(':c' . $i, $like['p' . $i]);
            }
            $q->where('(' . implode(' OR ', $or) . ')');
        }
        $out = array_map(static fn(array $g): array => ['near' => false, 'rows' => $g], \array_slice(self::group($db->setQuery($q, 0, self::READ)->loadObjectList() ?: []), 0, $limit));

        $words = self::words($search);
        if (!$near || \count($out) >= 3 || !$words || preg_match('/[@\d]/', $search) || max(array_map('strlen', $words)) < 4) {
            return $out;
        }
        $q  = self::query($db, $scope, $columns);
        $or = [];
        foreach (\array_slice($words, 0, 5) as $i => $w) {
            $like['n' . $i] = '%' . mb_substr($w, 0, mb_strlen($w) > 4 ? 3 : 2) . '%';
            $or[]           = $n('customer_name') . ' LIKE :n' . $i;
            $q->bind(':n' . $i, $like['n' . $i]);
        }
        $q->where('(' . implode(' OR ', $or) . ')');
        $seen = [];
        foreach ($out as $p) {
            foreach ($p['rows'] as $r) {
                $seen[(int) $r->id] = true;
            }
        }
        foreach (self::group($db->setQuery($q, 0, self::READ)->loadObjectList() ?: []) as $g) {
            if (\count($out) >= $limit) {
                break;
            }
            if (!isset($seen[(int) $g[0]->id]) && self::alike($words, self::words((string) $g[0]->customer_name))) {
                $out[] = ['near' => true, 'rows' => $g];
            }
        }

        return $out;
    }

    /**
     * Every booking of the person of this one, itself included, from the latest to the oldest.
     *
     * @return  list<object>
     */
    public static function bookingsOf(DatabaseInterface $db, ?string $scope, object $row, array $columns): array
    {
        $n    = $db->quoteName(...);
        $key  = self::nameKey((string) $row->customer_name);
        $rows = [$row];
        $seen = 0;
        // who changed email and then phone is reached one step at a time
        for ($step = 0; $step < 4 && \count($rows) !== $seen; $step++) {
            $seen  = \count($rows);
            $mails = array_values(array_unique(array_filter(array_map(static fn(object $r): string => mb_strtolower(trim((string) $r->customer_email)), $rows), 'strlen')));
            $tels  = array_values(array_unique(array_filter(array_map(static fn(object $r): string => self::phoneKey($r->customer_phone ?? ''), $rows), 'strlen')));
            $q     = self::query($db, $scope, $columns);
            $or    = [];
            if ($mails) {
                $or[] = $n('customer_email') . ' IN (' . implode(',', $q->bindArray($mails, ParameterType::STRING)) . ')';
            }
            foreach ($tels as $i => $t) {
                $tels[$i] = '%' . $t;
                $or[]     = self::digits($n('customer_phone')) . ' LIKE :tel' . $i;
                $q->bind(':tel' . $i, $tels[$i]);
            }
            if (!$or) {
                return [];
            }
            $rows = array_values(array_filter($db->setQuery($q->where('(' . implode(' OR ', $or) . ')'), 0, self::READ)->loadObjectList() ?: [], static fn(object $r): bool => self::nameKey((string) $r->customer_name) === $key));
            if (!$rows) {
                return [];
            }
        }

        return $rows;
    }

    /**
     * How to write the name of who is already known: the way it is in the bookings ("Mario Rossi", not "rossi mario" typed in a hurry). A name that was
     * stored all in capitals or all in small letters gives way to one written properly, one without its accents to one that has them.
     */
    public static function settle(DatabaseInterface $db, ?string $scope, string $name, string $email, string $phone): string
    {
        foreach (self::bookingsOf($db, $scope, (object) ['customer_name' => $name, 'customer_email' => $email, 'customer_phone' => $phone], ['id', 'customer_name', 'customer_email', 'customer_phone']) as $r) {
            $was = trim((string) $r->customer_name);
            if ($was !== mb_strtolower($was) && $was !== mb_strtoupper($was)) {
                $typed = $name !== mb_strtolower($name) && $name !== mb_strtoupper($name);

                return $typed && preg_match('/[^\x00-\x7F]/', $name) && !preg_match('/[^\x00-\x7F]/', $was) ? $name : $was;
            }
        }

        return $name;
    }

    /** When and where the person was born, if a question of the booking form asked for it: what was answered, in the words of the person. Pure. */
    public static function born(array $rows): string
    {
        foreach ($rows as $r) {
            $said = [];
            foreach (json_decode((string) ($r->custom_data ?? ''), true) ?: [] as $a) {
                if (\is_array($a) && trim((string) ($a['v'] ?? '')) !== '' && preg_match('/\b(nascita|nato|nata|birth|birthday|birthplace|born|dob)\b/iu', (string) ($a['l'] ?? ''))) {
                    $said[] = mb_substr(trim((string) $a['v']), 0, 80);
                }
            }
            if ($said) {
                return implode(', ', array_unique($said));
            }
        }

        return '';
    }

    /** The same for rows read without their answers. */
    public static function bornOf(DatabaseInterface $db, array $rows): string
    {
        $ids = array_map(static fn(object $r): int => (int) $r->id, \array_slice($rows, 0, 50));
        if (!$ids) {
            return '';
        }
        $n = $db->quoteName(...);

        return self::born($db->setQuery($db->getQuery(true)->select($n(['id', 'custom_data']))->from($n(self::TABLE))->whereIn($n('id'), $ids)->order($n('id') . ' DESC'))->loadObjectList() ?: []);
    }

    /** Is every word that was typed nearly one of the name? The beginning of a word is enough: the search runs while typing. Pure. */
    private static function alike(array $typed, array $name): bool
    {
        foreach ($typed as $t) {
            $ok = false;
            foreach ($name as $w) {
                $max = \strlen($t) < 4 ? 0 : (\strlen($t) < 7 ? 1 : 2);
                $ok  = $ok || levenshtein($t, $w) <= $max || levenshtein($t, substr($w, 0, \strlen($t))) <= $max;
            }
            if (!$ok) {
                return false;
            }
        }

        return true;
    }

    /** The words of a name, small and without accents or punctuation. @return list<string> */
    private static function words(string $name): array
    {
        $s = strtolower(Transliterate::utf8_latin_to_ascii(mb_strtolower($name)));

        return array_values(array_filter(preg_split('/[^\p{L}\p{N}]+/u', $s) ?: [], static fn($w): bool => $w !== ''));
    }

    /** What to look for of a phone typed so far: its last nine digits, or all of them; with a country code also what may follow it. @return list<string> */
    private static function phonePatterns(string $typed): array
    {
        $d = (string) preg_replace('/\D/', '', $typed);
        if (\strlen($d) >= 9) {
            return [substr($d, -9)];
        }
        $out = \strlen($d) >= 3 ? [$d] : [];
        if (preg_match('/^\s*(\+|00)/', $typed)) {
            $d = (string) preg_replace('/^00/', '', $d);
            foreach ([1, 2, 3] as $code) {
                if (\strlen($d) - $code >= 4) {
                    $out[] = substr($d, $code);
                }
            }
        }

        return $out;
    }

    private static function digits(string $column): string
    {
        return "REPLACE(REPLACE(REPLACE(REPLACE(REPLACE(REPLACE(REPLACE(" . $column . ", ' ', ''), '-', ''), '.', ''), '/', ''), '(', ''), ')', ''), '+', '')";
    }

    private static function query(DatabaseInterface $db, ?string $scope, array $columns): \Joomla\Database\QueryInterface
    {
        $n = $db->quoteName(...);

        return $db->getQuery(true)->select($db->quoteName($columns))->from($n(self::TABLE))->where($scope ?? '1 = 1')->order($n('booking_date') . ' DESC')->order($n('booking_time') . ' DESC')->order($n('id') . ' DESC');
    }
}
