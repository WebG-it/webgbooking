<?php

/**
 * @package     WebG Booking
 * @copyright   (C) 2026 Marco Galassi / WebG
 * @license     GNU General Public License version 2 or later; see LICENSE
 */

namespace WebG\Plugin\System\Webgbooking\Service;

\defined('_JEXEC') or die;

use Joomla\CMS\User\User;
use Joomla\Database\DatabaseInterface;
use WebG\Plugin\System\Webgbooking\Availability\Planner;

/**
 * Roles with a scope (plan 2.3, S1-7). The ACL of the component says WHAT a user may do (the actions below, next to core.*), the rows of
 * `#__webgbooking_staff` say WHERE: all, one operator, one location, at a level (view < edit < manage). ONE filter serves every list and
 * every action on bookings, so a screen cannot forget it:
 *
 *   - a super user and a user with core.admin on the component: no limit (as before);
 *   - a user with NO row: no limit, exactly as today (a site that never uses roles behaves as before);
 *   - a user with rows: only what the rows give, at the level asked, and only if the ACL action for it is allowed to him;
 *   - a guest, an unknown scope, a row without id: nothing (fail closed). A scope that cannot be read from the database: nothing.
 *
 * A booking is in the scope of a row when its operator or its location is the one of the row. A booking with neither (a very old row) is
 * seen by "all" only. A location row never gives the hours, exceptions or services of an operator: those need the operator, or "all".
 */
final class StaffScope
{
    public const ACL_VIEW      = 'webgbooking.agenda.view';
    public const ACL_EDIT      = 'webgbooking.booking.edit';
    public const ACL_SCHEDULE  = 'webgbooking.schedule.own';
    public const ACL_STRUCTURE = 'webgbooking.structure';

    public const LEVELS = ['view' => 1, 'edit' => 2, 'manage' => 3];
    public const SCOPES = ['all', 'operator', 'location'];

    /**
     * The level of the row "no access" (S1-12): a user who had roles and lost the last one is given a row with this level, so that having no rows
     * (= everything, as today) never happens by taking a role away. It is not a rank: build() reads it as 0, which gives nothing at any level asked.
     */
    public const LEVEL_NONE = 'none';

    /** @var array<string,array> */
    private static array $memo = [];

    /** @return array{restricted:bool,all:bool,operators:int[],locations:int[]} */
    public static function unrestricted(): array
    {
        return ['restricted' => false, 'all' => true, 'operators' => [], 'locations' => []];
    }

    /** @return array{restricted:bool,all:bool,operators:int[],locations:int[]} */
    public static function denied(): array
    {
        return ['restricted' => true, 'all' => false, 'operators' => [], 'locations' => []];
    }

    /**
     * The scope the rows give at a minimum level. Pure.
     *
     * @param   iterable<array|object>  $rows  scope, scope_id, level
     * @return  array{restricted:bool,all:bool,operators:int[],locations:int[]}
     */
    public static function build(iterable $rows, string $need = 'view'): array
    {
        $rank = self::LEVELS[$need] ?? 99;
        $out  = self::denied();
        foreach ($rows as $r) {
            $r     = (array) $r;
            $level = self::LEVELS[(string) ($r['level'] ?? '')] ?? 0;
            if ($level < $rank) {
                continue;
            }
            $scope = (string) ($r['scope'] ?? '');
            $id    = \is_numeric($r['scope_id'] ?? null) ? (int) $r['scope_id'] : 0;
            if ($scope === 'all') {
                $out['all'] = true;
            } elseif ($scope === 'operator' && $id > 0) {
                $out['operators'][] = $id;
            } elseif ($scope === 'location' && $id > 0) {
                $out['locations'][] = $id;
            }
        }
        $out['operators'] = array_values(array_unique($out['operators']));
        $out['locations'] = array_values(array_unique($out['locations']));
        sort($out['operators']);
        sort($out['locations']);

        return $out;
    }

    /** Is a booking of this operator and location in the scope? Pure. */
    public static function allows(array $scope, ?int $operatorId, ?int $locationId): bool
    {
        if (!empty($scope['all'])) {
            return true;
        }

        return ($operatorId !== null && $operatorId > 0 && \in_array($operatorId, $scope['operators'] ?? [], true))
            || ($locationId !== null && $locationId > 0 && \in_array($locationId, $scope['locations'] ?? [], true));
    }

    /** May the user act on THIS operator's hours, exceptions and services? "all" or the operator itself; a location never. Pure. */
    public static function allowsOperator(array $scope, int $operatorId): bool
    {
        return !empty($scope['all']) || ($operatorId > 0 && \in_array($operatorId, $scope['operators'] ?? [], true));
    }

    /** The operators the user may act on, among these ids. Pure. */
    public static function operatorsOf(array $scope, array $ids): array
    {
        return array_values(array_filter(array_map('intval', $ids), static fn(int $i): bool => $i > 0 && self::allowsOperator($scope, $i)));
    }

    /**
     * The SQL condition that keeps only the bookings of the scope, or null for no limit. Only whole numbers go in, never text. Pure.
     * $operatorColumn and $locationColumn are column names already quoted by the caller.
     */
    public static function condition(array $scope, string $operatorColumn, string $locationColumn): ?string
    {
        if (!empty($scope['all'])) {
            return null;
        }
        $parts = [];
        $ops   = array_values(array_unique(array_filter(array_map('intval', $scope['operators'] ?? []), static fn(int $i): bool => $i > 0)));
        $locs  = array_values(array_unique(array_filter(array_map('intval', $scope['locations'] ?? []), static fn(int $i): bool => $i > 0)));
        if ($ops) {
            $parts[] = $operatorColumn . ' IN (' . implode(',', $ops) . ')';
        }
        if ($locs) {
            $parts[] = $locationColumn . ' IN (' . implode(',', $locs) . ')';
        }

        return $parts ? '(' . implode(' OR ', $parts) . ')' : '(1 = 0)';
    }

    // ------------------------------------------------------------------ the database and the user

    /** Bookings the user may see (level view, ACL agenda.view). */
    public static function forView(DatabaseInterface $db, ?User $user): array
    {
        return self::forUser($db, $user, 'view', self::ACL_VIEW);
    }

    /** Bookings the user may change, cancel or delete (level edit, ACL booking.edit). */
    public static function forEdit(DatabaseInterface $db, ?User $user): array
    {
        return self::forUser($db, $user, 'edit', self::ACL_EDIT);
    }

    /** Operators whose hours, exceptions and services the user may change (level edit, ACL schedule.own). */
    public static function forSchedule(DatabaseInterface $db, ?User $user): array
    {
        return self::forUser($db, $user, 'edit', self::ACL_SCHEDULE);
    }

    /** The structure (operators, services, roles): level manage on "all", ACL structure. */
    public static function forStructure(DatabaseInterface $db, ?User $user): array
    {
        return self::forUser($db, $user, 'manage', self::ACL_STRUCTURE);
    }

    public static function forUser(DatabaseInterface $db, ?User $user, string $need, string $acl): array
    {
        if ($user === null || (int) $user->id <= 0) {
            return self::denied();
        }
        $key = (int) $user->id . '|' . $need . '|' . $acl;
        if (isset(self::$memo[$key])) {
            return self::$memo[$key];
        }

        return self::$memo[$key] = self::load($db, $user, $need, $acl);
    }

    public static function reset(): void
    {
        self::$memo = [];
    }

    /** Does this user have any row (a user with none is not limited)? */
    public static function hasRows(DatabaseInterface $db, int $userId): bool
    {
        if ($userId <= 0) {
            return false;
        }
        $t = Planner::tableState($db, '#__webgbooking_staff');
        if ($t === 'error') {
            return true; // could not tell: treated as "has roles" (the safe answer, nobody is widened)
        }
        if ($t === 'no') {
            return false;
        }

        $r = self::rows($db, $userId);

        return $r !== null && \count($r) > 0;
    }

    /** @return array<int,object>|null  null = the table could not be read */
    private static function rows(DatabaseInterface $db, int $userId): ?array
    {
        try {
            return $db->setQuery(
                $db->getQuery(true)
                    ->select([$db->quoteName('scope'), $db->quoteName('scope_id'), $db->quoteName('level')])
                    ->from($db->quoteName('#__webgbooking_staff'))
                    ->where($db->quoteName('user_id') . ' = ' . (int) $userId)
            )->loadObjectList() ?: [];
        } catch (\Throwable $e) {
            return null;
        }
    }

    private static function load(DatabaseInterface $db, User $user, string $need, string $acl): array
    {
        try {
            if ($user->authorise('core.admin') || $user->authorise('core.admin', 'com_webgbooking')) {
                return self::unrestricted();
            }
        } catch (\Throwable $e) {
            return self::denied();
        }
        $t = Planner::tableState($db, '#__webgbooking_staff');
        if ($t === 'error') {
            return self::denied(); // the probe failed for a reason other than "no such table": in doubt, nothing (S1-12)
        }
        if ($t === 'no') {
            return self::unrestricted(); // a site where the table was never made: no roles, as before
        }
        $rows = self::rows($db, (int) $user->id);
        if ($rows === null) {
            return self::denied();
        }
        if (!$rows) {
            return self::unrestricted(); // no row = as today
        }
        try {
            if (!$user->authorise($acl, 'com_webgbooking')) {
                return self::denied();
            }
        } catch (\Throwable $e) {
            return self::denied();
        }

        return self::build($rows, $need);
    }
}
