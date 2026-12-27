<?php

/**
 * @package     WebG Booking
 * @copyright   (C) 2026 Marco Galassi / WebG
 * @license     GNU General Public License version 2 or later; see LICENSE
 */

namespace WebG\Plugin\System\Webgbooking\Availability;

\defined('_JEXEC') or die;

/**
 * Pure availability engine: no Joomla, no database, no clock of its own. Given a DayInput it returns, for every
 * candidate, the "HH:MM" slots that are free. The rules are the ones the single-calendar computeDay() always had.
 */
final class Engine
{
    /**
     * @return  array<string,string[]>  [candidateKey => ['HH:MM', ...]]
     */
    public static function slots(DayInput $in): array
    {
        $result = [];
        foreach ($in->candidates as $key => $cand) {
            $result[$key] = [];
        }

        // Working day and booking window are enforced here, so they bind every caller.
        $tz       = $in->tz;
        $dayStart = (new \DateTime($in->day . ' 00:00:00', $tz))->getTimestamp();
        if ($in->clock === null) {
            $today = new \DateTime('today', $tz);
        } else {
            $today = (new \DateTime('@' . $in->clock))->setTimezone($tz)->modify('today');
        }
        $maxTs = $today->modify('+' . $in->windowDays . ' days')->getTimestamp();
        if ($dayStart > $maxTs || !\in_array((int) (new \DateTime($in->day . ' 00:00:00', $tz))->format('w'), $in->workDays, true)) {
            return $result;
        }

        foreach ($in->candidates as $key => $cand) {
            $slots = [];
            foreach ($cand->windows as $w) {
                foreach (self::windowSlots($in, $cand, $w) as $label) {
                    $slots[$label] = true;
                }
            }
            $labels = array_keys($slots);
            if (\count($cand->windows) > 1) {
                sort($labels, SORT_STRING);
            }
            $result[$key] = $labels;
        }

        return $result;
    }

    /** Free slots of one candidate inside one working window. */
    private static function windowSlots(DayInput $in, Candidate $cand, array $w): array
    {
        [$startMin, $endMin] = self::wallMinutes($in, $w);
        $out = [];

        for ($m = $startMin; $m + $in->durationMin <= $endMin; $m += $in->stepMin) {
            $hh = intdiv($m, 60);
            $mm = $m % 60;
            $slotDate = new \DateTime(sprintf('%s %02d:%02d:00', $in->day, $hh, $mm), $in->tz);
            // The hour the clocks skip in spring does not exist: PHP reads 02:30 as 03:30, and the same moment would be sold twice.
            if ($m < 1440 && $slotDate->format('H:i') !== sprintf('%02d:%02d', $hh, $mm)) {
                continue;
            }
            $slotStart = $slotDate->getTimestamp();
            $slotEnd   = $slotStart + $in->durationMin * 60;

            if ($slotStart < $in->now + $in->noticeSec) {
                continue;
            }

            // Buffer padding around the slot keeps a gap before/after other events.
            $winStart = $slotStart - $in->bufferBeforeSec;
            $winEnd   = $slotEnd + $in->bufferAfterSec;

            $conflict = false;
            foreach ($cand->busy as $b) {
                if ($winStart < $b[1] && $winEnd > $b[0]) {
                    $conflict = true;
                    break;
                }
            }

            // Existing bookings: the padded new slot must clear their raw time, and their own buffers must clear
            // the raw new slot (the gap is the larger of the two buffers, not their sum). With capacity N the
            // slot is full only when N bookings collide with it.
            if (!$conflict) {
                $hits = 0;
                foreach ($cand->local as $b) {
                    if (($winStart < $b[1] && $winEnd > $b[0]) || ($slotStart < $b[1] + $b[3] && $slotEnd > $b[0] - $b[2])) {
                        if (++$hits >= max(1, $cand->capacity)) {
                            $conflict = true;
                            break;
                        }
                    }
                }
            }

            if (!$conflict) {
                $out[] = sprintf('%02d:%02d', $hh, $mm);
            }
        }

        return $out;
    }

    /** Window as wall-clock minutes of the day: the explicit hint if given, otherwise derived from the timestamps. */
    private static function wallMinutes(DayInput $in, array $w): array
    {
        if (isset($w[2], $w[3])) {
            return [(int) $w[2], (int) $w[3]];
        }

        $s = (new \DateTime('@' . (int) $w[0]))->setTimezone($in->tz);
        $e = (new \DateTime('@' . (int) $w[1]))->setTimezone($in->tz);
        $startMin = (int) $s->format('G') * 60 + (int) $s->format('i');
        $endMin   = (int) $e->format('G') * 60 + (int) $e->format('i');
        $dayDiff  = (int) (new \DateTime($in->day, $in->tz))->diff(new \DateTime($e->format('Y-m-d'), $in->tz))->format('%r%a');
        $startDiff = (int) (new \DateTime($in->day, $in->tz))->diff(new \DateTime($s->format('Y-m-d'), $in->tz))->format('%r%a');

        return [$startMin + $startDiff * 1440, $endMin + $dayDiff * 1440];
    }
}
