<?php

/**
 * @package     WebG Booking
 * @copyright   (C) 2026 Marco Galassi / WebG
 * @license     GNU General Public License version 2 or later; see LICENSE
 */

namespace WebG\Plugin\System\Webgbooking\Event;

\defined('_JEXEC') or die;

/** "onWebgbookingAfterReschedule": the booking moved to another date or time (outside the lock). */
final class AfterRescheduleEvent extends BookingEvent
{
    public const NAME = 'onWebgbookingAfterReschedule';

    public function __construct(private object $booking, private string $origin = self::ORIGIN_WEB, private string $previousDate = '', private string $previousTime = '')
    {
        parent::__construct(self::NAME, []);
        $this->origin = self::originOrWeb($origin);
    }

    /** A copy of the booking row (as written): changing it changes nothing. */
    public function getBooking(): object
    {
        return clone $this->booking;
    }

    /** web, staff, google or import. */
    public function getOrigin(): string
    {
        return $this->origin;
    }

    public function getPreviousDate(): string
    {
        return $this->previousDate;
    }

    public function getPreviousTime(): string
    {
        return $this->previousTime;
    }
}
