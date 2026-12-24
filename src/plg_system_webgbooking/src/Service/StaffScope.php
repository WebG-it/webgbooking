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
 * Who sees and changes which bookings: the permissions of Joomla and nothing else. Every operator has an asset of his own
 * (`com_webgbooking.operators.<id>`, child of the component, created by Joomla the first time a permission is set on it), so a user group is
 * allowed or denied on one operator as it is on a category of articles: what is not set on the operator is inherited from the component,
 * and "Denied" always wins. ONE filter serves every list and every action on bookings, so a screen cannot forget it:
 *
 *   - a super user and a user with core.admin on the component: no limit;
 *   - allowed on the component and denied on no operator: everything;
 *   - otherwise: only the operators he is allowed on;
 *   - a guest, an operator without id, a database that cannot be read: nothing (fail closed).
 *
 * A booking with no operator (a very old row) is seen only by who sees everything. The table `#__webgbooking_staff` of 0.37.0 was never used and is not read.
 */
final class StaffScope
{
    public const ACL_VIEW      = 'webgbooking.agenda.view';
    public const ACL_EDIT      = 'webgbooking.booking.edit';
    public const ACL_SCHEDULE  = 'webgbooking.schedule.own';
    public const ACL_STRUCTURE = 'webgbooking.structure';

    /** The asset of an operator is this prefix and his id (the name Joomla gives it from the address of the screen of the operator). */
    public const ASSET = 'com_webgbooking.operators.';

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
     * The scope from what Joomla answered: allowed on the component or not, the operators that exist, the ones he is allowed on. Pure.
     * "Everything" needs the component AND every operator: one "Denied" on an operator is enough to have a list instead.
     *
     * @param   int[]  $ids      the operators that exist
     * @param   int[]  $allowed  the ones the user is allowed on
     * @return  array{restricted:bool,all:bool,operators:int[],locations:int[]}
     */
    public static function compose(bool $component, array $ids, array $allowed): array
    {
        $valid   = static fn(array $l): array => array_values(array_unique(array_filter(array_map('intval', $l), static fn(int $i): bool => $i > 0)));
        $ids     = $valid($ids);
        $allowed = array_values(array_intersect($valid($allowed), $ids));
        if ($component && \count($allowed) === \count($ids)) {
            return self::unrestricted();
        }
        sort($allowed);

        return ['operators' => $allowed] + self::denied();
    }

    /** Does the scope give anything at all? Pure. */
    public static function any(array $scope): bool
    {
        return !empty($scope['all']) || !empty($scope['operators']) || !empty($scope['locations']);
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

    /** May the user act on THIS operator's hours, special days and services? "all" or the operator itself; a location never. Pure. */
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

    /** Bookings the user may see. */
    public static function forView(DatabaseInterface $db, ?User $user): array
    {
        return self::forUser($db, $user, self::ACL_VIEW);
    }

    /** Bookings the user may change, cancel or delete: only among the ones he may see. */
    public static function forEdit(DatabaseInterface $db, ?User $user): array
    {
        $edit = self::forUser($db, $user, self::ACL_EDIT);
        $view = self::forUser($db, $user, self::ACL_VIEW);
        if (!empty($view['all'])) {
            return $edit;
        }
        if (!empty($edit['all'])) {
            return $view;
        }

        return ['operators' => array_values(array_intersect($edit['operators'], $view['operators']))] + self::denied();
    }

    /** Operators whose hours, special days and services the user may change. */
    public static function forSchedule(DatabaseInterface $db, ?User $user): array
    {
        return self::forUser($db, $user, self::ACL_SCHEDULE);
    }

    /** The structure (operators, services): a permission of the component, never of one operator. */
    public static function forStructure(DatabaseInterface $db, ?User $user): array
    {
        return self::forUser($db, $user, self::ACL_STRUCTURE);
    }

    public static function forUser(DatabaseInterface $db, ?User $user, string $acl): array
    {
        if ($user === null || (int) $user->id <= 0) {
            return self::denied();
        }
        $key = (int) $user->id . '|' . $acl;
        if (isset(self::$memo[$key])) {
            return self::$memo[$key];
        }

        return self::$memo[$key] = self::load($db, $user, $acl);
    }

    public static function reset(): void
    {
        self::$memo = [];
    }

    private static function load(DatabaseInterface $db, User $user, string $acl): array
    {
        try {
            if ($user->authorise('core.admin') || $user->authorise('core.admin', 'com_webgbooking')) {
                return self::unrestricted();
            }
            $component = (bool) $user->authorise($acl, 'com_webgbooking');
            if ($acl === self::ACL_STRUCTURE) {
                return $component ? self::unrestricted() : self::denied();
            }
            $t = Planner::tableState($db, '#__webgbooking_operators');
            if ($t === 'error') {
                return self::denied(); // could not tell: in doubt, nothing
            }
            if ($t === 'no') {
                return $component ? self::unrestricted() : self::denied(); // a site with no operators: the permission of the component is all there is
            }
            $ids = array_map('intval', $db->setQuery(
                $db->getQuery(true)->select($db->quoteName('id'))->from($db->quoteName('#__webgbooking_operators'))
            )->loadColumn() ?: []);
            $own = array_flip($db->setQuery(
                $db->getQuery(true)->select($db->quoteName('name'))->from($db->quoteName('#__assets'))
                    ->where($db->quoteName('name') . ' LIKE ' . $db->quote(self::ASSET . '%'))
            )->loadColumn() ?: []);
            $allowed = [];
            foreach ($ids as $id) {
                // an operator nobody set a permission on has no asset: he inherits the component
                if (isset($own[self::ASSET . $id]) ? (bool) $user->authorise($acl, self::ASSET . $id) : $component) {
                    $allowed[] = $id;
                }
            }

            return self::compose($component, $ids, $allowed);
        } catch (\Throwable $e) {
            return self::denied();
        }
    }
}
