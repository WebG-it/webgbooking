<?php

/**
 * @package     WebG Booking
 * @copyright   (C) 2026 Marco Galassi / WebG
 * @license     GNU General Public License version 2 or later; see LICENSE
 */

namespace WebG\Plugin\System\Webgbooking\Event;

\defined('_JEXEC') or die;

/** "onWebgbookingAfterCancel": the booking is cancelled (by the customer or by the staff), after the write. */
final class AfterCancelEvent extends BookingEvent
{
    public const NAME = 'onWebgbookingAfterCancel';

    public function __construct(private object $booking, private string $origin = self::ORIGIN_WEB, private string $previousStatus = '')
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

    /** The status before the cancellation ('' when unknown). */
    public function getPreviousStatus(): string
    {
        return $this->previousStatus;
    }
}
