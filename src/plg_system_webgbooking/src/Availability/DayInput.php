<?php

/**
 * @package     WebG Booking
 * @copyright   (C) 2026 Marco Galassi / WebG
 * @license     GNU General Public License version 2 or later; see LICENSE
 */

namespace WebG\Plugin\System\Webgbooking\Availability;

\defined('_JEXEC') or die;

/**
 * Everything the availability engine needs for one day: the rules of the service, already resolved, and the
 * candidates with their own windows, busy times and bookings. Plain data, no Joomla and no database.
 */
final class DayInput
{
    /**
     * @param   string               $day           Y-m-d, in $tz.
     * @param   \DateTimeZone        $tz            Site timezone.
     * @param   int                  $now           Reference instant for the notice rule (0 = no notice cut-off).
     * @param   int                  $durationMin   Slot length, minutes.
     * @param   int                  $stepMin       Grid step, minutes.
     * @param   int                  $bufferBeforeSec
     * @param   int                  $bufferAfterSec
     * @param   int                  $noticeSec     Minimum notice, seconds.
     * @param   int                  $windowDays    How many days ahead may be booked.
     * @param   array                $workDays      Working weekdays (0 = Sunday .. 6 = Saturday), ints.
     * @param   array<string,Candidate> $candidates Candidates by key.
     * @param   int|null             $clock         Instant used for "today" in the booking-window rule; null = real clock.
     */
    public function __construct(
        public readonly string $day,
        public readonly \DateTimeZone $tz,
        public readonly int $now,
        public readonly int $durationMin,
        public readonly int $stepMin,
        public readonly int $bufferBeforeSec,
        public readonly int $bufferAfterSec,
        public readonly int $noticeSec,
        public readonly int $windowDays,
        public readonly array $workDays,
        public readonly array $candidates,
        public readonly ?int $clock = null,
    ) {
    }
}
