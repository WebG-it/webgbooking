<?php

/**
 * @package     WebG Booking
 * @copyright   (C) 2026 Marco Galassi / WebG
 * @license     GNU General Public License version 2 or later; see LICENSE
 */

namespace WebG\Plugin\System\Webgbooking\Availability;

\defined('_JEXEC') or die;

use Joomla\Database\DatabaseInterface;

/**
 * The part of the availability that knows the database: who can take a booking (the candidates), which bookings and which Google
 * calendars belong to each of them, which named locks a booking needs, and the absolute start and end written with every booking.
 * The pure arithmetic stays in {@see Engine}.
 *
 * With one operator (webg.it and every site that has not configured anything) this does exactly what the plugin did before:
 * one candidate with the key "site", the Google calendars of the single Google row, every booking counts, and the lock is one
 * per day (the key of the only operator and the date).
 *
 * Nothing here ever throws into a booking: a database that lacks the 0.37.0 tables or columns (a migration that failed) gives the
 * old behaviour, not an error.
 */
final class Planner
{
    /** Waiting time of one named lock, seconds (it was 8 before the lock became per key). */
    public const LOCK_WAIT = 8;

    /** Columns of `#__webgbooking_bookings` that the 0.37.0 schema adds (cached per request). */
    private static ?array $bookingColumns = null;

    /** Operators already read, by service (cached per request). */
    private static array $operatorCache = [];

    /** The default operator (cached per request); false = looked up and none. */
    private static $defaultOp = null;

    private static $defaultLoc = null;

    /** Forget what was read (the tests and a request that changes the structure). */
    public static function reset(): void
    {
        self::$bookingColumns = null;
        self::$operatorCache  = [];
        self::$defaultOp      = null;
        self::$defaultLoc     = null;
        self::$hours          = null;
        self::$exMonth        = [];
        self::$tables         = [];
    }

    /** Tables looked up already (cached per request). @var array<string,bool> */
    private static array $tables = [];

    /**
     * Does this table exist? (the booking_resource table of 0.38.0 may be missing if its migration failed: then the old behaviour, no error).
     * A probe that fails for any other reason than "no such table" answers false for this call but is NOT remembered: a passing error of the
     * database must not stay as "the table is not there" for the rest of the request.
     */
    public static function hasTable(DatabaseInterface $db, string $table): bool
    {
        return self::tableState($db, $table) === 'yes';
    }

    /**
     * Three answers, because "it is not there" and "I could not tell" are not the same (S1-12, sentinella 22-12): `yes`, `no` (the server says the
     * table does not exist: error 1146, or the usual words) and `error` (any other failure of the probe). Only yes and no are cached.
     *
     * @return  string  yes | no | error
     */
    public static function tableState(DatabaseInterface $db, string $table): string
    {
        if (isset(self::$tables[$table])) {
            return self::$tables[$table] ? 'yes' : 'no';
        }
        try {
            $db->setQuery('SELECT 1 FROM ' . $db->quoteName($table) . ' LIMIT 1')->loadResult();
            self::$tables[$table] = true;

            return 'yes';
        } catch (\Throwable $e) {
            if ((int) $e->getCode() === 1146 || preg_match('/\b1146\b|doesn\'t exist|does not exist|no such table/i', $e->getMessage())) {
                self::$tables[$table] = false;

                return 'no';
            }

            return 'error';
        }
    }

    /**
     * Every resource a stored booking uses: the one in bookings.resource_id (the first) and the ones in the link table
     * `#__webgbooking_booking_resource` (0.38.0: a service can ask for several). The first comes first, the others by id.
     *
     * @return  list<int>
     */
    public static function bookingResources(DatabaseInterface $db, object $row): array
    {
        $first = (int) ($row->resource_id ?? 0);
        $ids   = $first > 0 ? [$first] : [];
        $bid   = (int) ($row->id ?? 0);
        if ($bid > 0 && self::hasTable($db, '#__webgbooking_booking_resource')) {
            try {
                $more = $db->setQuery('SELECT ' . $db->quoteName('resource_id') . ' FROM ' . $db->quoteName('#__webgbooking_booking_resource') . ' WHERE ' . $db->quoteName('booking_id') . ' = ' . $bid . ' ORDER BY ' . $db->quoteName('resource_id'))->loadColumn() ?: [];
                foreach ($more as $m) {
                    if ((int) $m > 0 && !\in_array((int) $m, $ids, true)) {
                        $ids[] = (int) $m;
                    }
                }
            } catch (\Throwable $e) {
            }
        }

        return $ids;
    }

    /**
     * Write every resource a new booking uses in the link table (the first one also stays in bookings.resource_id). Run it under the
     * locks, right after the booking is inserted. Without the table nothing is written and nothing fails: the booking then holds its first
     * resource alone, as in 0.37.0.
     *
     * @param  list<int>  $resourceIds
     */
    public static function linkResources(DatabaseInterface $db, int $bookingId, array $resourceIds): void
    {
        $ids = array_values(array_unique(array_filter(array_map('intval', $resourceIds), static fn($i) => $i > 0)));
        if ($bookingId <= 0 || !$ids || !self::hasTable($db, '#__webgbooking_booking_resource')) {
            return;
        }
        try {
            $vals = [];
            foreach ($ids as $i) {
                $vals[] = '(' . $bookingId . ',' . $i . ')';
            }
            $db->setQuery('INSERT IGNORE INTO ' . $db->quoteName('#__webgbooking_booking_resource') . ' (' . $db->quoteName('booking_id') . ',' . $db->quoteName('resource_id') . ') VALUES ' . implode(',', $vals))->execute();
        } catch (\Throwable $e) {
        }
    }

    /** The resources of a booking that moved: the new ones are linked first, then the ones it left are taken off (never a moment without). @param list<int> $resourceIds */
    public static function relinkResources(DatabaseInterface $db, int $bookingId, array $resourceIds): void
    {
        if ($bookingId <= 0 || !self::hasTable($db, '#__webgbooking_booking_resource')) {
            return;
        }
        self::linkResources($db, $bookingId, $resourceIds);
        $ids = array_filter(array_map('intval', $resourceIds), static fn($i) => $i > 0);
        try {
            $db->setQuery('DELETE FROM ' . $db->quoteName('#__webgbooking_booking_resource') . ' WHERE ' . $db->quoteName('booking_id') . ' = ' . $bookingId
                . ($ids ? ' AND ' . $db->quoteName('resource_id') . ' NOT IN (' . implode(',', $ids) . ')' : ''))->execute();
        } catch (\Throwable $e) {
        }
    }

    /** Does the bookings table have this column (so the planner can write it)? */
    public static function hasColumn(DatabaseInterface $db, string $column): bool
    {
        if (self::$bookingColumns === null) {
            try {
                self::$bookingColumns = array_keys($db->getTableColumns('#__webgbooking_bookings'));
            } catch (\Throwable $e) {
                self::$bookingColumns = [];
            }
        }

        return \in_array($column, self::$bookingColumns, true);
    }

    /** The operator who takes every booking nobody else is asked for (is_default = 1), or null if there is no operator table. */
    public static function defaultOperator(DatabaseInterface $db): ?object
    {
        if (self::$defaultOp === null) {
            self::$defaultOp = false;
            try {
                $o = $db->setQuery('SELECT * FROM ' . $db->quoteName('#__webgbooking_operators') . ' WHERE ' . $db->quoteName('is_default') . ' = 1 ORDER BY ' . $db->quoteName('id'), 0, 1)->loadObject();
                self::$defaultOp = $o ?: false;
            } catch (\Throwable $e) {
            }
        }

        return self::$defaultOp ?: null;
    }

    public static function defaultLocationId(DatabaseInterface $db): int
    {
        if (self::$defaultLoc === null) {
            self::$defaultLoc = 0;
            try {
                self::$defaultLoc = (int) $db->setQuery('SELECT ' . $db->quoteName('id') . ' FROM ' . $db->quoteName('#__webgbooking_locations') . ' WHERE ' . $db->quoteName('is_default') . ' = 1 ORDER BY ' . $db->quoteName('id'), 0, 1)->loadResult();
            } catch (\Throwable $e) {
            }
        }

        return self::$defaultLoc;
    }

    /**
     * The operators who can take a booking of this service, in the order they are tried. A service with no row in service_operator
     * (and every hand-made event, service 0) is taken by the default operator alone. Inactive operators and rows hidden
     * (visible = 0) are never candidates. Empty list = no operator table: the single calendar of before.
     *
     * @return  list<object>
     */
    public static function operators(DatabaseInterface $db, int $serviceId): array
    {
        if (isset(self::$operatorCache[$serviceId])) {
            return self::$operatorCache[$serviceId];
        }
        $out = [];
        try {
            $def = self::defaultOperator($db);
            if ($def !== null) {
                $out = [$def];
                if ($serviceId > 0 && self::structureOn()) {
                    $rows = $db->setQuery(
                        'SELECT o.*, so.' . $db->quoteName('duration') . ' AS so_duration, so.' . $db->quoteName('buffer_before') . ' AS so_buffer_before, so.' . $db->quoteName('buffer_after') . ' AS so_buffer_after, so.' . $db->quoteName('price_amount') . ' AS so_price_amount, so.' . $db->quoteName('price_currency') . ' AS so_price_currency FROM ' . $db->quoteName('#__webgbooking_service_operator', 'so')
                        . ' JOIN ' . $db->quoteName('#__webgbooking_operators', 'o') . ' ON o.' . $db->quoteName('id') . ' = so.' . $db->quoteName('operator_id')
                        . ' WHERE so.' . $db->quoteName('service_id') . ' = ' . $serviceId . ' AND so.' . $db->quoteName('visible') . ' = 1 AND o.' . $db->quoteName('state') . ' = 1'
                        . ' ORDER BY so.' . $db->quoteName('ordering') . ', o.' . $db->quoteName('ordering') . ', o.' . $db->quoteName('id')
                    )->loadObjectList();
                    if ($rows) {
                        $out = $rows;
                    }
                }
            }
        } catch (\Throwable $e) {
            $out = [];
        }

        return self::$operatorCache[$serviceId] = $out;
    }

    /**
     * The operators a visitor may choose for a service, for the page: id, slug, title, and what the operator changes for the service
     * (minutes, price as cents with its currency). Empty unless two or more operators take the service (one operator = nothing to choose).
     * Read from the database on the server; the page only shows it, the booking recomputes everything from the operator id.
     *
     * @return  list<array{id:int,slug:string,title:string,dur?:int,price?:array{amt:int,cur:?string}}>
     */
    public static function publicOperators(DatabaseInterface $db, int $serviceId): array
    {
        $rows = self::operators($db, $serviceId);
        if ($serviceId <= 0 || \count($rows) < 2) {
            return [];
        }
        $out = [];
        foreach ($rows as $o) {
            $row = ['id' => (int) $o->id, 'slug' => (string) ($o->slug ?? ''), 'title' => mb_substr((string) ($o->title ?? ''), 0, 120)];
            $ov  = self::overrideOf($o);
            if (!empty($ov['price']['invalid'])) {
                continue; // a price that cannot be read: the booking would be refused, so the operator is not offered
            }
            if (isset($ov['dur'])) {
                $row['dur'] = (int) $ov['dur'];
            }
            if (isset($ov['price']['amt'])) {
                $row['price'] = ['amt' => (int) $ov['price']['amt'], 'cur' => $ov['price']['cur'] ?? null];
            }
            $out[] = $row;
        }

        return \count($out) < 2 ? [] : $out;
    }

    /** The id of the operator with this slug among those who take the service (0 = none: the link is refused). */
    public static function operatorIdBySlug(DatabaseInterface $db, int $serviceId, string $slug): int
    {
        foreach (self::publicOperators($db, $serviceId) as $o) {
            if ($o['slug'] !== '' && strcasecmp($o['slug'], $slug) === 0) {
                return $o['id'];
            }
        }

        return 0;
    }

    /**
     * Do the operators, places and resources already configured keep working in the public booking? The ONE reading of
     * Licence::publicBookingWhenOff() (plan 7, point 4): when a package is off and the rule says "stop", only the default operator
     * takes bookings and no resource is asked for; with the rule at true (today, always) nothing is cut.
     */
    public static function structureOn(): bool
    {
        try {
            if (\WebG\Plugin\System\Webgbooking\Service\Licence::publicBookingWhenOff()) {
                return true;
            }

            return !\WebG\Plugin\System\Webgbooking\Service\Capabilities::packsOff();
        } catch (\Throwable $e) {
            return true;
        }
    }

    /**
     * What the plugin works with for one operator: its id, the key of its candidate and the Google calendars it reads (null = those of the
     * single Google row). One candidate keeps the key "site" (the key the packages have always seen); several are "op:<id>".
     *
     * @param   list<object>  $operators
     * @return  list<array{id:int,key:string,cal:?array,ov?:array}>  "ov" is only there when the operator has an override for the service (see overrideOf)
     */
    public static function candidates(array $operators): array
    {
        if (!$operators) {
            return [['id' => 0, 'key' => 'site', 'cal' => null]];
        }
        $solo = \count($operators) === 1;
        $out  = [];
        foreach ($operators as $o) {
            $c  = ['id' => (int) $o->id, 'key' => $solo ? 'site' : 'op:' . (int) $o->id, 'cal' => self::readCalendars($o)];
            $ov = self::overrideOf($o);
            if ($ov !== null) {
                $c['ov'] = $ov;
            }
            $out[] = $c;
        }

        return $out;
    }

    /**
     * What one operator changes for one service (the row of service_operator; empty or unreadable = the value of the service, absent in the
     * result = nothing changed): "dur" minutes (5..480), "bb" and "ba" buffers in minutes (0..240), "price" = ['amt' => cents, 'cur' => ?string]
     * (amt 0 = free for this operator, cur null = the currency of the service) or ['invalid' => true] when the text cannot be read as an amount
     * or the currency is not supported (a price nobody can read is never sold for free: the booking is refused). Read only from the database
     * on the server, never from the request.
     *
     * @return  array{dur?:int,bb?:int,ba?:int,price?:array}|null
     */
    public static function overrideOf(object $o): ?array
    {
        $num = static function ($v, int $lo, int $hi): ?int {
            $v = trim((string) ($v ?? ''));

            return ($v !== '' && is_numeric($v) && (int) $v >= $lo) ? max($lo, min($hi, (int) $v)) : null;
        };
        $out = [];
        $d   = $num($o->so_duration ?? null, 1, 480);
        if ($d !== null) {
            $out['dur'] = max(5, $d);
        }
        $b = $num($o->so_buffer_before ?? null, 0, 240);
        if ($b !== null) {
            $out['bb'] = $b;
        }
        $a = $num($o->so_buffer_after ?? null, 0, 240);
        if ($a !== null) {
            $out['ba'] = $a;
        }
        $raw = trim((string) ($o->so_price_amount ?? ''));
        if ($raw !== '') {
            $amt = \WebG\Plugin\System\Webgbooking\Extension\Webgbooking::parseAmountStrict($raw);
            $cur = strtoupper(trim((string) ($o->so_price_currency ?? '')));
            if ($amt === null || ($cur !== '' && !\in_array($cur, \WebG\Plugin\System\Webgbooking\Extension\Webgbooking::CURRENCIES, true))) {
                $out['price'] = ['invalid' => true];
            } else {
                $out['price'] = ['amt' => (int) $amt, 'cur' => $cur !== '' ? $cur : null];
            }
        }

        return $out ?: null;
    }

    /** The calendars an operator reads for busy times: its own list, or null for "those of the Google row". */
    public static function readCalendars(object $operator): ?array
    {
        $a = json_decode((string) ($operator->google_read_calendars ?? ''), true);
        if (!\is_array($a)) {
            return null;
        }
        $a = array_values(array_unique(array_filter(array_map(static fn($v) => trim((string) $v), $a), static fn($v) => $v !== '')));

        return $a ?: null;
    }

    /** The operator a stored booking belongs to (a booking from before the migration, with no operator, is the default one's). 0 = single calendar. */
    public static function operatorOfRow(DatabaseInterface $db, object $row): int
    {
        $id = (int) ($row->operator_id ?? 0);
        if ($id > 0) {
            return $id;
        }
        $d = self::defaultOperator($db);

        return $d !== null ? (int) $d->id : 0;
    }

    /** Candidate data of one operator by id (calendars), for a booking that already has one. */
    public static function candidateOfId(DatabaseInterface $db, int $operatorId): array
    {
        if ($operatorId <= 0) {
            return ['id' => 0, 'key' => 'site', 'cal' => null];
        }
        try {
            $o = $db->setQuery('SELECT * FROM ' . $db->quoteName('#__webgbooking_operators') . ' WHERE ' . $db->quoteName('id') . ' = ' . $operatorId)->loadObject();
            if ($o) {
                return ['id' => $operatorId, 'key' => 'op:' . $operatorId, 'cal' => self::readCalendars($o)];
            }
        } catch (\Throwable $e) {
        }

        return ['id' => $operatorId, 'key' => 'op:' . $operatorId, 'cal' => null];
    }

    /**
     * Put the candidates in the order they are tried when the visitor does not choose ("any"): first = the order of the service,
     * round = the one assigned longest ago, least = the one with fewer bookings that day. Anything else, or any failure, keeps the order.
     *
     * @param   list<array{id:int,key:string,cal:?array}>  $cands
     * @return  list<array{id:int,key:string,cal:?array}>
     */
    public static function order(DatabaseInterface $db, array $cands, string $mode, string $date): array
    {
        if (\count($cands) < 2 || !\in_array($mode, ['round', 'least'], true)) {
            return $cands;
        }
        try {
            $ids  = array_map(static fn($c) => (int) $c['id'], $cands);
            $in   = implode(',', $ids);
            $b    = $db->quoteName('#__webgbooking_bookings');
            $live = $db->quoteName('status') . ' NOT IN (' . $db->quote('cancelled') . ',' . $db->quote('expired') . ')';
            if ($mode === 'round') {
                $rows  = $db->setQuery('SELECT ' . $db->quoteName('operator_id') . ' AS k, MAX(' . $db->quoteName('created') . ') AS v FROM ' . $b . ' WHERE ' . $live . ' AND ' . $db->quoteName('operator_id') . ' IN (' . $in . ') GROUP BY ' . $db->quoteName('operator_id'))->loadObjectList();
            } else {
                $rows  = $db->setQuery('SELECT ' . $db->quoteName('operator_id') . ' AS k, COUNT(*) AS v FROM ' . $b . ' WHERE ' . $live . ' AND ' . $db->quoteName('booking_date') . ' = ' . $db->quote($date) . ' AND ' . $db->quoteName('operator_id') . ' IN (' . $in . ') GROUP BY ' . $db->quoteName('operator_id'))->loadObjectList();
            }
            $score = [];
            foreach ($rows as $r) {
                $score[(int) $r->k] = $r->v;
            }
            $pos = 0;
            $idx = [];
            foreach ($cands as $c) {
                $idx[(int) $c['id']] = $pos++;
            }
            usort($cands, static function ($a, $b) use ($score, $idx, $mode) {
                $x = $score[(int) $a['id']] ?? ($mode === 'round' ? '' : 0);
                $y = $score[(int) $b['id']] ?? ($mode === 'round' ? '' : 0);
                $c = $mode === 'round' ? strcmp((string) $x, (string) $y) : ((int) $x <=> (int) $y);

                return $c !== 0 ? $c : $idx[(int) $a['id']] <=> $idx[(int) $b['id']];
            });
        } catch (\Throwable $e) {
        }

        return $cands;
    }

    // ------------------------------------------------------------------------------------------------
    // Bookings of one operator
    // ------------------------------------------------------------------------------------------------

    /**
     * The bookings that can block a slot between two days (the day before and the day after are read too, for the buffers and the
     * events that cross midnight), with the same filters the plugin always had: not cancelled, not expired, not waiting for a review,
     * an unpaid hold only while it has not lapsed. $operatorId > 0 keeps the ones of that operator and the ones with no operator at
     * all (never migrated, they belong to the default operator and block the others too, which is the safe side); 0 = every booking.
     *
     * @return  list<object>
     */
    public static function bookingRows(DatabaseInterface $db, string $from, string $toExclusive, \DateTimeZone $tz, string $nowSql, int $operatorId = 0, int $resourceId = 0): array
    {
        $lo = (new \DateTime($from . ' 00:00:00', $tz))->modify('-1 day')->format('Y-m-d');
        $hi = (new \DateTime($toExclusive . ' 00:00:00', $tz))->modify('+1 day')->format('Y-m-d');
        $q  = $db->getQuery(true)
            ->select('*')
            ->from($db->quoteName('#__webgbooking_bookings'))
            ->where($db->quoteName('status') . ' NOT IN (' . $db->quote('cancelled') . ',' . $db->quote('expired') . ',' . $db->quote('needs_review') . ')')
            // an unpaid hold blocks the slot only while it has not lapsed
            ->where('(' . $db->quoteName('status') . ' != ' . $db->quote('awaiting_payment') . ' OR ' . $db->quoteName('hold_until') . ' >= ' . $db->quote($nowSql) . ')')
            ->where($db->quoteName('booking_date') . ' >= ' . $db->quote($lo))
            ->where($db->quoteName('booking_date') . ' <= ' . $db->quote($hi));
        if ($resourceId > 0) {
            // a resource is used by the bookings that name it in resource_id (the first) or in the link table (all of them, 0.38.0)
            $named = $db->quoteName('resource_id') . ' = ' . $resourceId;
            if (self::hasTable($db, '#__webgbooking_booking_resource')) {
                $named .= ' OR ' . $db->quoteName('id') . ' IN (SELECT ' . $db->quoteName('booking_id') . ' FROM ' . $db->quoteName('#__webgbooking_booking_resource') . ' WHERE ' . $db->quoteName('resource_id') . ' = ' . $resourceId . ')';
            }
            $q->where('(' . $named . ')');
        } elseif ($operatorId > 0 && self::hasColumn($db, 'operator_id')) {
            $q->where('(' . $db->quoteName('operator_id') . ' = ' . $operatorId . ' OR ' . $db->quoteName('operator_id') . ' IS NULL)');
        }

        return $db->setQuery($q)->loadObjectList() ?: [];
    }

    // ------------------------------------------------------------------------------------------------
    // Working windows of an operator or a resource (schedules and exceptions), and the resources a service asks for
    // ------------------------------------------------------------------------------------------------

    /** All schedules, the places and the resources, read once per request (the tables are small). @var array{s:array,l:array,r:array}|null */
    private static ?array $hours = null;

    /** The exceptions that touch a calendar month, one read per month asked for (never the whole table). @var array<string,list<object>> by 'Y-m' */
    private static array $exMonth = [];

    private static function loadHours(DatabaseInterface $db): array
    {
        if (self::$hours === null) {
            self::$hours = ['s' => [], 'l' => [], 'r' => []];
            try {
                foreach ($db->setQuery('SELECT * FROM ' . $db->quoteName('#__webgbooking_schedules') . ' ORDER BY ' . $db->quoteName('id'))->loadObjectList() ?: [] as $r) {
                    self::$hours['s'][(int) $r->operator_id][] = $r;
                }
                try {
                    $locs = $db->setQuery('SELECT ' . $db->quoteName('id') . ', ' . $db->quoteName('hours') . ', ' . $db->quoteName('timezone') . ', ' . $db->quoteName('state') . ' FROM ' . $db->quoteName('#__webgbooking_locations'))->loadObjectList() ?: [];
                } catch (\Throwable $e) {
                    // a table without the timezone column: the hours alone, every place follows the zone of the site
                    $locs = $db->setQuery('SELECT ' . $db->quoteName('id') . ', ' . $db->quoteName('hours') . ' FROM ' . $db->quoteName('#__webgbooking_locations'))->loadObjectList() ?: [];
                }
                foreach ($locs as $l) {
                    self::$hours['l'][(int) $l->id] = ['hours' => Windows::parseLocationHours($l->hours), 'tz' => isset($l->timezone) && Windows::zone($l->timezone) !== null ? trim((string) $l->timezone) : null, 'off' => isset($l->state) && (int) $l->state !== 1];
                }
            } catch (\Throwable $e) {
            }
            try {
                foreach ($db->setQuery('SELECT * FROM ' . $db->quoteName('#__webgbooking_resources'))->loadObjectList() ?: [] as $r) {
                    self::$hours['r'][(int) $r->id] = ['hours' => Windows::parseLocationHours($r->hours ?? null), 'state' => (int) $r->state, 'obj' => $r];
                }
            } catch (\Throwable $e) {
            }
            foreach (self::$hours['s'] as $rows) {
                array_walk($rows, self::roomPlace(...));
            }
        }

        return self::$hours;
    }

    /** A row with a room is where the room is: the place written on the row counts only for a room that has none. */
    private static function roomPlace(object $row): void
    {
        $loc = (int) (self::$hours['r'][(int) ($row->resource_id ?? 0)]['obj']->location_id ?? 0);
        if ($loc > 0) {
            $row->location_id = $loc;
        }
    }

    /**
     * The exceptions that can matter on one day: the rows whose dates reach into the calendar month of that day, one day more on each side (the
     * zone of a place can move a stretch to the next or the previous day). One read per month asked for, with the dates as bound values, so a long
     * history of closed days is never read to answer one day. A row that is not a date range is not returned by the query and Windows skips it anyway.
     *
     * @return  list<object>
     */
    private static function exceptionsFor(DatabaseInterface $db, string $date): array
    {
        if (!preg_match('/^(\d{4})-(\d{2})-\d{2}$/', $date, $m)) {
            return [];
        }
        $key = $m[1] . '-' . $m[2];
        if (!isset(self::$exMonth[$key])) {
            self::$exMonth[$key] = [];

            try {
                $first = new \DateTimeImmutable($key . '-01', new \DateTimeZone('UTC'));
                $from  = $first->modify('-1 day')->format('Y-m-d');
                $to    = $first->modify('last day of this month')->modify('+1 day')->format('Y-m-d');
                $q     = $db->getQuery(true)->select('*')->from($db->quoteName('#__webgbooking_exceptions'))
                    ->where($db->quoteName('date_from') . ' <= :to')->where($db->quoteName('date_to') . ' >= :from')->order($db->quoteName('id'))
                    ->bind(':to', $to)->bind(':from', $from);
                self::$exMonth[$key] = $db->setQuery($q)->loadObjectList() ?: [];
                self::loadHours($db);
                foreach (self::$exMonth[$key] as $x) {
                    if ($x->scope === 'operator') {
                        self::roomPlace($x);
                    }
                }
            } catch (\Throwable $e) {
            }
        }

        return self::$exMonth[$key];
    }

    /**
     * The opening hours of a location (`#__webgbooking_locations.hours`), a JSON week: {"0":[[startMin,endMin],...],...,"6":[...]} with the
     * weekday as key (0 = Sunday), minutes from midnight in the time zone of the site, a day that is missing or has an empty list = closed.
     * null (the column is NULL) or anything that is not a week of that shape (broken JSON, a list, an empty object) = no opening hours of its
     * own: the location follows the site and does not limit anybody. Pairs that are not two integers 0..1440 with start before end are dropped.
     *
     * @return  array<int,list<array{0:int,1:int}>>|null  by weekday, null = no hours of its own
     */
    public static function parseLocationHours($json): ?array
    {
        return Windows::parseLocationHours($json);
    }

    /**
     * The working windows of one day as [startMin, endMin] pairs of wall-clock minutes (plan 2.2); the arithmetic is {@see Windows::forDay()},
     * this reads what it needs. The base is the opening hours of his place, when it has them, or the hours of the site (the service's own
     * hours and days) for an operator who has none of his own (use_site_hours = 1; the first operator too until he has hours of his own) and when nothing is configured: on a working day that is one window, otherwise
     * none. An operator with his own hours has exactly the rows of his schedule that are valid on that date and weekday (several rows = shifts and
     * pauses), each cut to the opening hours of its place when that place has hours of its own (`locations.hours`; a place with NULL hours limits
     * nobody, so an operator with his own hours can still work on a day the site is closed, as in 0.37.0). The exceptions then win, in the order
     * site, place, operator, resource: closed removes a stretch (or the day), open adds one. A place-wide exception applies to the place of each shift,
     * and the minutes of a place with a time zone of its own are turned into the clock of the site. With the tables empty the result is the single
     * window of the site, which is what the plugin always did.
     *
     * @param   int[]                $siteDays  working weekdays of the site (0 = Sunday)
     * @param   \DateTimeZone|null   $siteTz    zone of the site, for the places that have a zone of their own (null = no conversion)
     * @param   bool                 $serviceHours  $siteStart and $siteEnd are the service's own (they limit the hours of a place too)
     * @param   bool                 $serviceDays   $siteDays are the service's own
     * @param   bool                 $placeHours    $siteStart and $siteEnd are of the place of a meeting in person: the shifts stay inside them too
     * @param   bool                 $placeDays     $siteDays are of the place of a meeting in person
     * @param   int                  $onlyLocation  only what falls at this place, for the visitor who chose it (0 = every place)
     * @return  list<array{0:int,1:int}>
     */
    public static function windows(DatabaseInterface $db, int $operatorId, int $resourceId, int $locationId, string $date, int $siteStart, int $siteEnd, array $siteDays, ?\DateTimeZone $siteTz = null, bool $serviceHours = false, bool $serviceDays = false, bool $placeHours = false, bool $placeDays = false, int $onlyLocation = 0): array
    {
        return Windows::forDay(self::dayRows($db, $operatorId, $resourceId, $locationId, $date, $siteStart, $siteEnd, $siteDays, $serviceHours, $serviceDays, $placeHours, $placeDays, $onlyLocation), $siteTz);
    }

    /**
     * The windows of an operator with where each one is (see {@see Windows::spots()}); same arguments as {@see windows()}.
     *
     * @return  list<array{0:int,1:int,2:int,3:int}>
     */
    public static function spots(DatabaseInterface $db, int $operatorId, string $date, int $siteStart, int $siteEnd, array $siteDays, ?\DateTimeZone $siteTz = null, bool $serviceHours = false, bool $serviceDays = false, bool $placeHours = false, bool $placeDays = false, int $onlyLocation = 0): array
    {
        return Windows::spots(self::dayRows($db, $operatorId, 0, self::defaultLocationId($db), $date, $siteStart, $siteEnd, $siteDays, $serviceHours, $serviceDays, $placeHours, $placeDays, $onlyLocation), $siteTz);
    }

    /** What {@see Windows} works on for one day of one operator or resource. */
    private static function dayRows(DatabaseInterface $db, int $operatorId, int $resourceId, int $locationId, string $date, int $siteStart, int $siteEnd, array $siteDays, bool $serviceHours, bool $serviceDays, bool $placeHours, bool $placeDays, int $onlyLocation): array
    {
        $h   = self::loadHours($db);
        $own = false;
        if ($operatorId > 0 && $resourceId <= 0) {
            $op  = self::operatorById($db, $operatorId);
            // 0.38.0 (S1-13): the first operator (is_default) follows the site until he has hours of his own: he is "own" only when he asked for
            // them (use_site_hours = 0) AND has at least one row; without rows he follows the site, so nothing changes from 0.37.0. The others as before.
            $own = $op !== null && empty($op->use_site_hours) && (empty($op->is_default) || !empty($h['s'][$operatorId]));
            $locationId = self::operatorPlace($db, $op);
        }

        return [
            'day'               => $date,
            'operatorId'        => $operatorId,
            'resourceId'        => $resourceId,
            'locationId'        => $locationId,
            'defaultLocationId' => self::defaultLocationId($db),
            'siteStart'         => $siteStart,
            'siteEnd'           => $siteEnd,
            'siteDays'          => $siteDays,
            'serviceHours'      => $serviceHours,
            'serviceDays'       => $serviceDays,
            'placeHours'        => $placeHours,
            'placeDays'         => $placeDays,
            'own'               => $own,
            'shifts'            => $own ? ($h['s'][$operatorId] ?? []) : [],
            'locations'         => $h['l'],
            'exceptions'        => self::exceptionsFor($db, $date),
            'onlyLocation'      => $resourceId > 0 ? 0 : $onlyLocation,
            'resourceHours'     => $h['r'][$resourceId]['hours'] ?? null,
        ];
    }

    // ------------------------------------------------------------------------------------------------
    // The room written on a shift, and the places (0.41.0)
    // ------------------------------------------------------------------------------------------------

    /** Has the site more than one place, open or not? (closing one does not take away the links of the others) */
    public static function severalPlaces(DatabaseInterface $db): bool
    {
        return \count(self::loadHours($db)['l']) > 1;
    }

    /** How many places take bookings. */
    public static function placesOpen(DatabaseInterface $db): int
    {
        return \count(array_filter(self::loadHours($db)['l'], static fn($l) => empty($l['off'])));
    }

    /**
     * The open places where these operators work, in the order of the list: the ones of their shifts and extra openings that are not over, and their
     * own when they follow the hours of the site. Each with who works there. What the visitor chooses from; the hours are the business of the planner.
     *
     * @param   int[]   $operatorIds
     * @param   string  $until  the last day that can be booked: what starts later is not there yet
     * @return  list<array{id:int,slug:string,title:string,address:string,ops:list<int>}>
     */
    public static function publicPlaces(DatabaseInterface $db, array $operatorIds, string $today, string $until): array
    {
        $at = [];
        try {
            $h   = self::loadHours($db);
            $ids = array_values(array_filter(array_map('intval', $operatorIds), static fn(int $i): bool => $i > 0));
            if (!$ids || self::placesOpen($db) < 1) {
                return [];
            }
            foreach ($ids as $id) {
                $op   = self::operatorById($db, $id);
                $base = self::operatorPlace($db, $op);
                if ($op === null || !empty($op->use_site_hours) || (!empty($op->is_default) && empty($h['s'][$id]))) {
                    $at[$base][$id] = true;
                    continue;
                }
                foreach ($h['s'][$id] ?? [] as $r) {
                    if ((empty($r->valid_to) || substr((string) $r->valid_to, 0, 10) >= $today) && (empty($r->valid_from) || substr((string) $r->valid_from, 0, 10) <= $until)) {
                        $at[(int) ($r->location_id ?? 0) ?: $base][$id] = true;
                    }
                }
            }
            $q = $db->getQuery(true)->select('*')->from($db->quoteName('#__webgbooking_exceptions'))->where($db->quoteName('scope') . ' = ' . $db->quote('operator'))
                ->where($db->quoteName('kind') . ' = ' . $db->quote('open'))->where($db->quoteName('date_to') . ' >= :today')->where($db->quoteName('date_from') . ' <= :until')->whereIn($db->quoteName('scope_id'), $ids)
                ->bind(':today', $today)->bind(':until', $until);
            foreach ($db->setQuery($q)->loadObjectList() ?: [] as $x) {
                self::roomPlace($x);
                $at[(int) ($x->location_id ?? 0) ?: self::operatorPlace($db, self::operatorById($db, (int) $x->scope_id))][(int) $x->scope_id] = true;
            }
            $out = [];
            foreach ($db->setQuery($db->getQuery(true)->select('*')->from($db->quoteName('#__webgbooking_locations'))->where($db->quoteName('state') . ' = 1')
                ->order($db->quoteName('ordering') . ', ' . $db->quoteName('id')))->loadObjectList() ?: [] as $l) {
                if (isset($at[(int) $l->id])) {
                    $out[] = ['id' => (int) $l->id, 'slug' => (string) ($l->slug ?? ''), 'title' => mb_substr(trim(strip_tags((string) $l->title)), 0, 120),
                        'address' => mb_substr(trim((string) preg_replace('/\s+/u', ' ', strip_tags((string) ($l->address ?? '')))), 0, 200), 'ops' => array_keys($at[(int) $l->id])];
                }
            }

            return $out;
        } catch (\Throwable $e) {
            return [];
        }
    }

    /**
     * The rooms these operators have on their shifts and on their extra openings between two dates, by id. A room that is not there any more is left out.
     *
     * @param   int[]  $operatorIds
     * @return  array<int,object>
     */
    public static function rooms(DatabaseInterface $db, array $operatorIds, string $from, string $to): array
    {
        if (!self::structureOn()) {
            return [];
        }
        $h   = self::loadHours($db);
        $ids = [];
        foreach ($operatorIds as $op) {
            foreach ($h['s'][(int) $op] ?? [] as $r) {
                if (($r->valid_from === null || $r->valid_from <= $to) && ($r->valid_to === null || $r->valid_to >= $from)) {
                    $ids[(int) ($r->resource_id ?? 0)] = true;
                }
            }
        }
        if ($h['r']) {
            $m = substr($from, 0, 7);
            for ($n = 0; $n < 24 && $m <= substr($to, 0, 7); $n++) {
                foreach (self::exceptionsFor($db, $m . '-01') as $x) {
                    if ($x->scope === 'operator' && $x->kind === 'open' && $x->date_from <= $to && $x->date_to >= $from && \in_array((int) $x->scope_id, array_map('intval', $operatorIds), true)) {
                        $ids[(int) ($x->resource_id ?? 0)] = true;
                    }
                }
                $m = (new \DateTimeImmutable($m . '-01', new \DateTimeZone('UTC')))->modify('+1 month')->format('Y-m');
            }
        }
        $out = [];
        foreach (array_keys($ids) as $id) {
            if (isset($h['r'][$id])) {
                $out[$id] = $h['r'][$id]['obj'];
            }
        }

        return $out;
    }

    /** Is this resource the room of a shift or of an extra opening, of anybody, at any time? */
    public static function isShiftRoom(DatabaseInterface $db, int $resourceId): bool
    {
        foreach (self::loadHours($db)['s'] as $rows) {
            foreach ($rows as $r) {
                if ((int) ($r->resource_id ?? 0) === $resourceId) {
                    return true;
                }
            }
        }
        try {
            return (int) $db->setQuery('SELECT COUNT(*) FROM ' . $db->quoteName('#__webgbooking_exceptions') . ' WHERE ' . $db->quoteName('kind') . ' = ' . $db->quote('open') . ' AND ' . $db->quoteName('resource_id') . ' = ' . $resourceId)->loadResult() > 0;
        } catch (\Throwable $e) {
            return false;
        }
    }

    /**
     * What a visit asks for where it takes place ({@see Windows::spotAt()}): the room of the shift comes first, and is one of the resources the
     * service asks for when it can be; with several places the others must be of that place. null = it cannot be held there (no single room
     * for all of it, or a room that is off).
     *
     * @param   list<array{qty:int,resources:list<object>}>  $reqs  the requirements of the service
     * @param   array{loc:int,res:int}|null                  $spot
     * @return  list<array{qty:int,resources:list<object>,room?:bool}>|null
     */
    public static function requirementsAt(DatabaseInterface $db, array $reqs, ?array $spot): ?array
    {
        if ($spot === null) {
            return null;
        }
        $h    = self::loadHours($db);
        $room = $h['r'][$spot['res']] ?? null;
        if ($room !== null && $room['state'] !== 1) {
            return null;
        }
        if (self::placesOpen($db) > 1) {
            foreach ($reqs as $i => $r) {
                $reqs[$i]['resources'] = array_values(array_filter($r['resources'], static fn($x) => \in_array((int) ($x->location_id ?? 0), [0, $spot['loc']], true)));
            }
        }
        if ($room === null) {
            return $reqs;
        }
        foreach ($reqs as $i => $r) {
            if (\in_array($spot['res'], array_map(static fn($x) => (int) $x->id, $r['resources']), true)) {
                if ($r['qty'] > 1) {
                    $reqs[$i]['qty']--;
                } else {
                    unset($reqs[$i]);
                }
                break;
            }
        }

        return array_merge([['qty' => 1, 'resources' => [$room['obj']], 'room' => true]], array_values($reqs));
    }

    /** The place an operator belongs to: his own if it is still there, else the default one. */
    public static function operatorPlace(DatabaseInterface $db, ?object $op): int
    {
        $id = (int) ($op->location_id ?? 0);

        return $id > 0 && isset(self::loadHours($db)['l'][$id]) ? $id : self::defaultLocationId($db);
    }

    /** One operator by id (cached). */
    public static function operatorById(DatabaseInterface $db, int $id): ?object
    {
        static $cache = [];
        if (!\array_key_exists($id, $cache)) {
            $cache[$id] = null;
            try {
                $cache[$id] = $db->setQuery('SELECT * FROM ' . $db->quoteName('#__webgbooking_operators') . ' WHERE ' . $db->quoteName('id') . ' = ' . $id)->loadObject() ?: null;
            } catch (\Throwable $e) {
            }
        }

        return $cache[$id];
    }

    /**
     * What a service asks for besides the operator (table service_resource): each row is one requirement, a given resource or any of a
     * type, with a quantity. Empty = nothing asked (every service of 0.36.4). Each requirement comes with the active resources that can
     * satisfy it, in order.
     *
     * @return  list<array{qty:int,resources:list<object>}>
     */
    public static function requirements(DatabaseInterface $db, int $serviceId): array
    {
        if ($serviceId <= 0 || !self::structureOn()) {
            return [];
        }
        static $cache = [];
        if (isset($cache[$serviceId])) {
            return $cache[$serviceId];
        }
        $out = [];
        try {
            foreach ($db->setQuery('SELECT * FROM ' . $db->quoteName('#__webgbooking_service_resource') . ' WHERE ' . $db->quoteName('service_id') . ' = ' . $serviceId . ' ORDER BY ' . $db->quoteName('id'))->loadObjectList() ?: [] as $r) {
                $q = 'SELECT * FROM ' . $db->quoteName('#__webgbooking_resources') . ' WHERE ' . $db->quoteName('state') . ' = 1 AND ';
                $q .= (int) $r->resource_id > 0
                    ? $db->quoteName('id') . ' = ' . (int) $r->resource_id
                    : $db->quoteName('type') . ' = ' . $db->quote((string) $r->resource_type);
                $list = $db->setQuery($q . ' ORDER BY ' . $db->quoteName('ordering') . ',' . $db->quoteName('id'))->loadObjectList() ?: [];
                // a requirement nobody can satisfy makes the service unbookable: that is what "needs a room" means
                $out[] = ['qty' => max(1, (int) $r->qty), 'resources' => $list];
            }
        } catch (\Throwable $e) {
            $out = [];
        }

        return $cache[$serviceId] = $out;
    }

    /**
     * Pick the resources for a time from what is free (resource id => true): for each requirement in turn, the first free ones, never the
     * same resource twice. null when a requirement cannot be met.
     *
     * @param   list<array{qty:int,resources:list<object>}>  $reqs
     * @param   array<int,bool>                              $free
     * @return  list<int>|null  ids, the first one is the resource written on the booking
     */
    public static function pickResources(array $reqs, array $free): ?array
    {
        $taken = [];
        foreach ($reqs as $r) {
            $n = 0;
            foreach ($r['resources'] as $res) {
                $id = (int) $res->id;
                if (!empty($free[$id]) && !isset($taken[$id])) {
                    $taken[$id] = true;
                    if (++$n >= $r['qty']) {
                        break;
                    }
                }
            }
            if ($n < $r['qty']) {
                return null;
            }
        }

        return array_keys($taken);
    }

    /** The place of a booking: the place of its resource, else of the extra opening or of the schedule row that covers the time, else the one of the operator. */
    public static function locationFor(DatabaseInterface $db, int $operatorId, ?object $resource, string $date, int $timeMin): int
    {
        if ($resource !== null && (int) ($resource->location_id ?? 0) > 0) {
            return (int) $resource->location_id;
        }
        $w    = (int) (new \DateTime($date . ' 00:00:00'))->format('w');
        $rows = self::loadHours($db)['s'][$operatorId] ?? [];
        foreach (array_reverse(self::exceptionsFor($db, $date)) as $x) {
            if ($operatorId > 0 && $x->scope === 'operator' && $x->kind === 'open' && (int) $x->scope_id === $operatorId && (int) ($x->location_id ?? 0) > 0 && $x->start_min !== null && $x->end_min !== null
                && $x->date_from <= $date && $x->date_to >= $date && $timeMin >= (int) $x->start_min && $timeMin < (int) $x->end_min) {
                return (int) $x->location_id;
            }
        }
        foreach ($rows as $r) {
            if ((int) $r->weekday === $w && (int) ($r->location_id ?? 0) > 0 && $timeMin >= (int) $r->start_min && $timeMin < (int) $r->end_min
                && ($r->valid_from === null || $r->valid_from <= $date) && ($r->valid_to === null || $r->valid_to >= $date)) {
                return (int) $r->location_id;
            }
        }

        return self::operatorPlace($db, $operatorId > 0 ? self::operatorById($db, $operatorId) : null);
    }

    // ------------------------------------------------------------------------------------------------
    // Named locks, one per key and day
    // ------------------------------------------------------------------------------------------------

    /** The key of a lock: "op:<id>:<date>" or "res:<id>:<date>". */
    public static function lockKey(string $kind, int $id, string $date): string
    {
        return $kind . ':' . $id . ':' . $date;
    }

    /**
     * The lock names a booking needs: its operator and all its resources (an id or a list of ids), for the day. Sorted, so two bookings that need the same two keys
     * always take them in the same order and can never wait for each other. $salt keeps the names apart between sites on one server.
     *
     * @return  list<string>
     */
    public static function lockNames(string $salt, string $date, int $operatorId, int|array $resourceId = 0): array
    {
        $keys = [];
        // no operator table: the key of "the site", which is one lock per day as before
        $keys[] = self::lockKey('op', max(0, $operatorId), $date);
        // one resource (the old call) or the list of all the resources of the booking: one lock each
        foreach (array_unique(array_map('intval', (array) $resourceId)) as $rid) {
            if ($rid > 0) {
                $keys[] = self::lockKey('res', $rid, $date);
            }
        }
        sort($keys, SORT_STRING);
        return array_map(static fn($k) => 'wgb:' . substr(md5($salt . '|' . $k), 0, 24), $keys);
    }

    private static function mysql(DatabaseInterface $db): bool
    {
        try {
            return stripos((string) $db->getServerType(), 'mysql') !== false;
        } catch (\Throwable $e) {
            return false;
        }
    }

    /**
     * Take every lock, in the order given (already sorted). All or none: if one cannot be had within LOCK_WAIT the ones already
     * taken are released and false comes back. On a driver without named locks (or if the server cannot say) it proceeds, as before.
     *
     * @param   list<string>  $names
     * @param   int           $wait   seconds to wait for each lock (a candidate who is not the last is waited for briefly: another one may be free)
     */
    public static function acquire(DatabaseInterface $db, array $names, int $wait = self::LOCK_WAIT): bool
    {
        if (!self::mysql($db)) {
            return true;
        }
        $held = [];
        foreach ($names as $name) {
            try {
                $ok = (int) $db->setQuery('SELECT GET_LOCK(' . $db->quote($name) . ', ' . max(0, $wait) . ')')->loadResult() === 1;
            } catch (\Throwable $e) {
                $ok = true; // the lock is a safety net, not a reason to refuse when the server cannot give one
            }
            if (!$ok) {
                self::release($db, $held);

                return false;
            }
            $held[] = $name;
        }

        return true;
    }

    /** @param list<string> $names */
    public static function release(DatabaseInterface $db, array $names): void
    {
        if (!self::mysql($db)) {
            return;
        }
        foreach (array_reverse($names) as $name) {
            try {
                $db->setQuery('SELECT RELEASE_LOCK(' . $db->quote($name) . ')')->loadResult();
            } catch (\Throwable $e) {
            }
        }
    }

    // ------------------------------------------------------------------------------------------------
    // Absolute start and end
    // ------------------------------------------------------------------------------------------------

    /**
     * The columns start_utc and end_utc of a booking: the local date and time in the zone of the site, as UTC, with the elapsed length
     * (the same arithmetic as the migration, no buffer). Empty when the table does not have them.
     *
     * @return  array{start_utc?:string,end_utc?:string}
     */
    public static function utcRange(DatabaseInterface $db, string $date, string $time, \DateTimeZone $tz, int $durationMin): array
    {
        if (!self::hasColumn($db, 'start_utc') || !self::hasColumn($db, 'end_utc')) {
            return [];
        }
        try {
            $utc   = new \DateTimeZone('UTC');
            $start = new \DateTimeImmutable($date . ' ' . $time . ':00', $tz);
            $end   = $start->setTimestamp($start->getTimestamp() + max(1, $durationMin) * 60);

            return ['start_utc' => $start->setTimezone($utc)->format('Y-m-d H:i:s'), 'end_utc' => $end->setTimezone($utc)->format('Y-m-d H:i:s')];
        } catch (\Throwable $e) {
            return [];
        }
    }
}
