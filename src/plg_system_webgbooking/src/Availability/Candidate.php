<?php

/**
 * @package     WebG Booking
 * @copyright   (C) 2026 Marco Galassi / WebG
 * @license     GNU General Public License version 2 or later; see LICENSE
 */

namespace WebG\Plugin\System\Webgbooking\Availability;

\defined('_JEXEC') or die;

/**
 * One bookable subject (an operator, a resource, or "the site" in the single-calendar case) for one day.
 * Plain data, no Joomla and no database.
 */
final class Candidate
{
    /**
     * @param   array  $windows   Working intervals [startTs, endTs]. An optional 3rd and 4th element give the same
     *                            interval as wall-clock minutes of the day [.., .., startMin, endMin] (endMin may exceed
     *                            1440); when present the grid walks wall-clock minutes exactly like the single-calendar
     *                            code always did, otherwise they are derived from the timestamps.
     * @param   array  $busy      Google busy intervals [startTs, endTs].
     * @param   array  $local     Local bookings [startTs, endTs, bufferBeforeSec, bufferAfterSec].
     * @param   int    $capacity  Parallel bookings allowed; a slot is full when this many local bookings overlap it.
     */
    public function __construct(
        public readonly array $windows,
        public readonly array $busy = [],
        public readonly array $local = [],
        public readonly int $capacity = 1,
    ) {
    }
}
