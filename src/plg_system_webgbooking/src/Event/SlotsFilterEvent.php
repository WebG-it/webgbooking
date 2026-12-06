<?php

/**
 * @package     WebG Booking
 * @copyright   (C) 2026 Marco Galassi / WebG
 * @license     GNU General Public License version 2 or later; see LICENSE
 */

namespace WebG\Plugin\System\Webgbooking\Event;

\defined('_JEXEC') or die;

/** "onWebgbookingSlotsFilter": slots calculated (by candidate key), before the answer. A package may remove slots and attach information (seats left, waiting list), never add a slot. */
final class SlotsFilterEvent extends BookingEvent
{
    public const NAME = 'onWebgbookingSlotsFilter';

    /** @var array<string,array<string,mixed>> */
    private array $info = [];

    /** @param array<string,string[]> $slots "HH:MM" by candidate key */
    public function __construct(private string $day, private array $slots)
    {
        parent::__construct(self::NAME, []);
    }

    public function getDay(): string
    {
        return $this->day;
    }

    /** @return array<string,string[]> */
    public function getSlots(): array
    {
        return $this->slots;
    }

    /** Only slots that were already there survive (a package cannot invent a time the engine did not offer). */
    public function setSlots(array $slots): void
    {
        $next = [];
        foreach ($this->slots as $key => $list) {
            if (isset($slots[$key]) && \is_array($slots[$key])) {
                $next[$key] = array_values(array_intersect($list, $slots[$key]));
            }
        }
        $this->slots = $next;
    }

    /** Extra information for a slot ("seats" left, "waitlist" available ...): scalars only. */
    public function setInfo(string $key, string $time, string $name, $value): void
    {
        if (isset($this->slots[$key]) && \is_scalar($value) && preg_match('/^[a-z][a-z0-9_]{0,23}$/', $name)) {
            $this->info[$key][$time][$name] = $value;
        }
    }

    public function getInfo(): array
    {
        return $this->info;
    }
}
