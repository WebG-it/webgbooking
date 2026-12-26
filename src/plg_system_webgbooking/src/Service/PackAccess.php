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

/** Where a user may act and what he may do in the packages: worked out once, for the screens (PackController) and for the web services. */
final class PackAccess
{
    /** @return array{scopes:array<string,array>,can:array{create:bool,edit:bool,state:bool}} */
    public static function of(DatabaseInterface $db, User $user): array
    {
        // where this user may act, from the permissions of Joomla on the component and on each operator; a package limits its screens and its writes to it
        $scopes = [
            'view'      => StaffScope::forView($db, $user),
            'edit'      => StaffScope::forEdit($db, $user),
            'schedule'  => StaffScope::forSchedule($db, $user),
            'structure' => StaffScope::forStructure($db, $user),
        ];

        // who may change the bookings or the hours of one operator needs no core.edit on the component (that would open the event types and the emails
        // too): his own permission is enough to write, and every screen of a package checks the scope of what is written
        $books = StaffScope::any($scopes['edit']);
        $works = $books || StaffScope::any($scopes['schedule']) || StaffScope::any($scopes['structure']);

        return ['scopes' => $scopes, 'can' => [
            'create' => $works || (bool) $user->authorise('core.create', 'com_webgbooking'),
            'edit'   => $works || (bool) $user->authorise('core.edit', 'com_webgbooking'),
            'state'  => $books || StaffScope::any($scopes['structure']) || (bool) $user->authorise('core.edit.state', 'com_webgbooking'),
        ]];
    }
}
