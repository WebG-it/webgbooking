<?php

/**
 * @package     WebG Booking
 * @copyright   (C) 2026 Marco Galassi / WebG
 * @license     GNU General Public License version 2 or later; see LICENSE
 */

namespace WebG\Plugin\System\Webgbooking\Event;

\defined('_JEXEC') or die;

/**
 * "onWebgbookingExternalChange": the Google sync (package Studio) read a change made on the calendar side. The package
 * decides: move, cancel, block or review. Defined here so the contract is fixed; the core 0.37.0 has no incoming sync and
 * does not dispatch it, the Studio package does.
 */
final class ExternalChangeEvent extends BookingEvent
{
    public const NAME = 'onWebgbookingExternalChange';

    public const DECISIONS = ['move', 'cancel', 'block', 'review'];

    private ?string $decision = null;

    /** @param array $change what Google reported (start, end, status) */
    public function __construct(private object $booking, private array $change)
    {
        parent::__construct(self::NAME, []);
    }

    public function getBooking(): object
    {
        return clone $this->booking;
    }

    public function getChange(): array
    {
        return $this->change;
    }

    public function decide(string $decision): void
    {
        if (\in_array($decision, self::DECISIONS, true)) {
            $this->decision = $decision;
        }
    }

    public function getDecision(): ?string
    {
        return $this->decision;
    }
}
