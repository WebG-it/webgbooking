<?php

/**
 * @package     WebG Booking
 * @copyright   (C) 2026 Marco Galassi / WebG
 * @license     GNU General Public License version 2 or later; see LICENSE
 */

namespace WebG\Plugin\System\Webgbooking\Event;

\defined('_JEXEC') or die;

/** "onWebgbookingAfterBook": the booking is written, outside the lock (Google per operator, waiting list, report, webhook of a package). */
final class AfterBookEvent extends BookingEvent
{
    public const NAME = 'onWebgbookingAfterBook';

    public function __construct(private object $booking, private string $origin = self::ORIGIN_WEB)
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
}
