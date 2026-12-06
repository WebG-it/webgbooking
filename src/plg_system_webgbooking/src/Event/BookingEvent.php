<?php

/**
 * @package     WebG Booking
 * @copyright   (C) 2026 Marco Galassi / WebG
 * @license     GNU General Public License version 2 or later; see LICENSE
 */

namespace WebG\Plugin\System\Webgbooking\Event;

\defined('_JEXEC') or die;

use Joomla\CMS\Event\AbstractEvent;

/**
 * Base of the typed events of the core (group "webgbooking"). Arguments live in the event; the classes below expose them
 * through getters (and setters only where a package may change something). Never a generic array of arguments.
 */
abstract class BookingEvent extends AbstractEvent
{
    /** Where a booking comes from (the value stored in the "origin" column, plan 2.4). */
    public const ORIGIN_WEB    = 'web';
    public const ORIGIN_STAFF  = 'staff';
    public const ORIGIN_GOOGLE = 'google';
    public const ORIGIN_IMPORT = 'import';

    public const ORIGINS = [self::ORIGIN_WEB, self::ORIGIN_STAFF, self::ORIGIN_GOOGLE, self::ORIGIN_IMPORT];

    /** A package name: lower case letters, digits, underscore. */
    public static function packOk(string $pack): bool
    {
        return (bool) preg_match('/^[a-z][a-z0-9_]{0,31}$/', $pack);
    }

    protected static function originOrWeb(string $origin): string
    {
        return \in_array($origin, self::ORIGINS, true) ? $origin : self::ORIGIN_WEB;
    }
}
