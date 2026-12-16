<?php

/**
 * @package     WebG Booking
 * @copyright   (C) 2026 Marco Galassi / WebG
 * @license     GNU General Public License version 2 or later; see LICENSE
 */

namespace WebG\Plugin\System\Webgbooking\Event;

\defined('_JEXEC') or die;

/** "onWebgbookingCapabilities": every package declares the capabilities it unlocks (operators.multi, locations.multi, resources, gcal.twoway, waitlist ...). */
final class CapabilitiesEvent extends BookingEvent
{
    public const NAME = 'onWebgbookingCapabilities';

    /** @var array<string,string[]> pack => capabilities */
    private array $declared = [];

    public function __construct()
    {
        parent::__construct(self::NAME, []);
    }

    /** Declare capabilities for a pack (names: lower case, dots and underscores; anything else is ignored). */
    public function declare(string $pack, array $capabilities): void
    {
        if (!self::packOk($pack)) {
            return;
        }
        foreach ($capabilities as $c) {
            if (\is_string($c) && preg_match('/^[a-z][a-z0-9_.]{0,47}$/', $c)) {
                $this->declared[$pack][$c] = $c;
            }
        }
    }

    /** @return array<string,string[]> pack => capabilities */
    public function getDeclared(): array
    {
        return array_map('array_values', $this->declared);
    }
}
