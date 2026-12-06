<?php

/**
 * @package     WebG Booking
 * @copyright   (C) 2026 Marco Galassi / WebG
 * @license     GNU General Public License version 2 or later; see LICENSE
 */

namespace WebG\Plugin\System\Webgbooking\Event;

\defined('_JEXEC') or die;

/** "onWebgbookingAfterStatusChange": the status changed in a way that is not a cancellation (confirmed, paid, expired, completed, no-show ...). */
final class AfterStatusChangeEvent extends BookingEvent
{
    public const NAME = 'onWebgbookingAfterStatusChange';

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

    public function getPreviousStatus(): string
    {
        return $this->previousStatus;
    }

    public function getStatus(): string
    {
        return (string) ($this->booking->status ?? '');
    }
}
