<?php

/**
 * @package     WebG Booking
 * @copyright   (C) 2026 Marco Galassi / WebG
 * @license     GNU General Public License version 2 or later; see LICENSE
 */

namespace WebG\Plugin\System\Webgbooking\Service;

\defined('_JEXEC') or die;

use WebG\Plugin\System\Webgbooking\Event\CapabilitiesEvent;

/**
 * What the installed packages unlock. Asked once per request with onWebgbookingCapabilities; a capability counts only while
 * the licence of the package that declares it is valid. Without packages the list is empty and the core behaves as ever.
 */
final class Capabilities
{
    /** @var array<string,string[]>|null pack => capabilities */
    private static ?array $declared = null;

    /** Every capability declared by an installed package, licensed or not. @return array<string,string[]> */
    public static function declared(): array
    {
        if (self::$declared === null) {
            self::$declared = [];
            if (Events::listening(CapabilitiesEvent::NAME)) {
                self::$declared = Events::dispatch(new CapabilitiesEvent())->getDeclared();
            }
        }

        return self::$declared;
    }

    /** The capabilities that are on now. @return string[] */
    public static function all(): array
    {
        $on = [];
        foreach (self::declared() as $pack => $caps) {
            if (Licence::isActive($pack)) {
                $on = array_merge($on, $caps);
            }
        }

        return array_values(array_unique($on));
    }

    /**
     * What the site may have right now: without a package one operator, one location, no resource (null = no limit).
     * "operators.multi", "locations.multi" and "resources" lift the limits.
     *
     * @return  array{operators:?int,locations:?int,resources:?int}
     */
    public static function limits(): array
    {
        return [
            'operators' => self::has('operators.multi') ? null : 1,
            'locations' => self::has('locations.multi') ? null : 1,
            'resources' => self::has('resources') ? null : 0,
        ];
    }

    public static function has(string $capability): bool
    {
        return \in_array($capability, self::all(), true);
    }

    /** Packs installed but off (expired, unknown): their functions are read only. @return string[] */
    public static function packsOff(): array
    {
        return array_values(array_filter(array_keys(self::declared()), static fn($p) => !Licence::isActive((string) $p)));
    }

    public static function reset(): void
    {
        self::$declared = null;
    }
}
