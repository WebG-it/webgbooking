<?php

/**
 * @package     WebG Booking
 * @copyright   (C) 2026 Marco Galassi / WebG
 * @license     GNU General Public License version 2 or later; see LICENSE
 */

namespace WebG\Plugin\System\Webgbooking\Service;

\defined('_JEXEC') or die;

use WebG\Plugin\System\Webgbooking\Event\BookingEvent;
use WebG\Plugin\System\Webgbooking\Event\LicenceStatusEvent;

/**
 * What the core knows about a package's licence (plan 7). It asks the licence plugin with the typed event
 * onWebgbookingLicenceStatus and keeps the (validated) answer for the request, no longer. Three states only, no grace
 * (Marco, 06-12): valid = on; expired, unknown and a late "grace" = off.
 * The core holds no keys, secrets or verification addresses: the attestation is checked by the licence plugin.
 */
final class Licence
{
    public const VALID   = 'valid';
    public const EXPIRED = 'expired';
    public const UNKNOWN = 'unknown';

    /** @var array<string,array> */
    private static array $cache = [];

    /**
     * @return  array{state:string,pack:string,domain:string,expires:?int,checked_at:?int}
     */
    public static function status(string $pack): array
    {
        if (!BookingEvent::packOk($pack)) {
            return self::normalise($pack, null);
        }
        if (!isset(self::$cache[$pack])) {
            $raw = null;
            if (Events::listening(LicenceStatusEvent::NAME)) {
                $raw = Events::dispatch(new LicenceStatusEvent($pack))->getStatus();
            }
            self::$cache[$pack] = self::normalise($pack, $raw);
        }

        return self::$cache[$pack];
    }

    /** Is the package on? Only a valid licence turns it on. */
    public static function isActive(string $pack): bool
    {
        return self::status($pack)['state'] === self::VALID;
    }

    /** The package's functions are read only (nothing configurable changes, bookings stay visible). */
    public static function readOnly(string $pack): bool
    {
        return !self::isActive($pack);
    }

    /**
     * The ONE place that says whether public booking goes on when a package is off (Marco, 06-12: yes, it continues).
     * Read by the Planner and by nothing else.
     */
    public static function publicBookingWhenOff(): bool
    {
        return true;
    }

    /** Forget the answers kept for this request (tests, and after a key was activated). */
    public static function reset(): void
    {
        self::$cache = [];
    }

    /**
     * The answer of the licence plugin, made safe: a missing or malformed answer is "unknown", "grace" counts as expired,
     * a "valid" whose expires (Unix seconds) is before now is expired, a null expires stays valid, expires and checked_at
     * that are not an integer above zero become null, grace_until is dropped.
     *
     * @param   mixed  $raw
     * @return  array{state:string,pack:string,domain:string,expires:?int,checked_at:?int}
     */
    public static function normalise(string $pack, $raw, ?int $now = null): array
    {
        $out = ['state' => self::UNKNOWN, 'pack' => $pack, 'domain' => '', 'expires' => null, 'checked_at' => null];

        if (!\is_array($raw) || !isset($raw['state']) || !\is_string($raw['state'])) {
            return $out;
        }
        if (isset($raw['pack']) && $raw['pack'] !== $pack) {
            return $out;
        }

        $state = $raw['state'];
        if ($state === 'grace') {
            $state = self::EXPIRED;
        }
        if (!\in_array($state, [self::VALID, self::EXPIRED, self::UNKNOWN], true)) {
            return $out;
        }

        // expires and checked_at: Unix seconds (an integer above zero) or null; anything else (a string, 0, a float) is null
        $ts = static fn($v): ?int => \is_int($v) && $v > 0 ? $v : null;
        $out['domain']     = isset($raw['domain']) && \is_string($raw['domain']) ? mb_substr($raw['domain'], 0, 190) : '';
        $out['expires']    = $ts($raw['expires'] ?? null);
        $out['checked_at'] = $ts($raw['checked_at'] ?? null);

        if ($state === self::VALID && $out['expires'] !== null && $out['expires'] < ($now ?? time())) {
            $state = self::EXPIRED;
        }
        $out['state'] = $state;

        return $out;
    }
}
