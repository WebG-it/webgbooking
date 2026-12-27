<?php

/**
 * @package     plg_system_webgbooking
 * @author      Marco Galassi (WebG)
 * @copyright   (C) 2026 Marco Galassi / WebG
 * @license     GNU General Public License version 2 or later
 */

namespace WebG\Plugin\System\Webgbooking\Extension;

\defined('_JEXEC') or die;

use Joomla\CMS\Factory;
use Joomla\CMS\Language\Text;
use Joomla\Database\DatabaseInterface;
use Joomla\Database\ParameterType;
use WebG\Plugin\System\Webgbooking\Availability\Planner;
use WebG\Plugin\System\Webgbooking\Service\ActivityLog;
use WebG\Plugin\System\Webgbooking\Service\Events;
use WebG\Plugin\System\Webgbooking\Service\StaffScope;

/**
 * A change made in Google Calendar by who works there, applied to the booking. The core never asks Google for changes by itself: a package reads them
 * (Studio), decides what each one means and calls applyExternal(). Used by the class Webgbooking.
 *
 *  - what was done in the calendar is a fact: it is accepted also when it clashes with something, and then the booking is put among the ones to look at;
 *  - the same emails as when the staff does it in the panel, and nothing is written back to Google (it would come back as another change);
 *  - under the same locks as a booking from the site, so of two people who want the same time one always sees the other.
 */
trait ExternalBooking
{
    /** The event in Google is behind the booking (a write of ours did not go through): its differences are ours, not somebody's. */
    public const GCAL_BEHIND = '!';
    /** The event was deleted in Google and the booking was kept: that it is not there says nothing new. */
    public const GCAL_GONE = '-';

    /**
     * Apply a change that comes from the calendar.
     *
     * @param   string  $decision  move | cancel | review (see ExternalChangeEvent)
     * @param   array   $change    start, end (UTC "Y-m-d H:i:s"), calendar, etag, operator (the new one, 0 = the same), why (review only), quiet (review
     *                             only: no email), seq (the version of the booking the change was compared with)
     *
     * @return  string  ok | same (nothing to do) | retry (not now, ask again) | ignored
     */
    public function applyExternal(int $id, string $decision, array $change): string
    {
        $lang = $this->keepLanguage();
        try {
            $this->useSiteLanguage();
            $db  = Factory::getContainer()->get(DatabaseInterface::class);
            $row = $this->externalRow($db, $id);
            if ($row === null || !\in_array((string) $row->status, ['pending', 'confirmed'], true)) {
                return 'ignored';
            }
            if (isset($change['seq']) && (int) $change['seq'] !== (int) ($row->seq ?? 0)) {
                return 'retry';
            }

            return match ($decision) {
                'move'   => $this->externalMove($db, $row, $change),
                'cancel' => $this->externalCancel($row),
                'review' => $this->externalReview($db, $row, (string) ($change['why'] ?? 'other'), $change, empty($change['quiet'])),
                default  => 'ignored',
            };
        } catch (\Throwable $e) {
            // only the class: the message of an exception may carry values of the customer
            $this->wlog('Google: a change to booking ' . $id . ' could not be applied: ' . \get_class($e));

            return 'retry';
        }
    }

    /**
     * Write to Google again the date and the time of a booking whose event stayed behind. Nobody is told: who had to know was told when it changed.
     * True when Google has it now.
     */
    public function syncGoogleEvent(int $id): bool
    {
        $lang = $this->keepLanguage();
        try {
            $this->useSiteLanguage();
            $db  = Factory::getContainer()->get(DatabaseInterface::class);
            $row = $this->externalRow($db, $id);
            if ($row === null || empty($row->google_event_id) || !\in_array((string) $row->status, ['pending', 'confirmed'], true)) {
                return false;
            }
            $this->rootFrom($row);
            $row->_whole = true;   // it may have become an event of whole days
            $this->patchGoogleEvent($row, [], 'none');

            return !\in_array($this->externalRow($db, $id)->gcal_etag ?? '', [self::GCAL_BEHIND, self::GCAL_GONE], true);
        } catch (\Throwable $e) {
            return false;
        }
    }

    /**
     * The staff has looked at a booking the calendar put a doubt on, and it is fine as it is here. When the calendar shows something else (the event is
     * gone, or has no time any more) it is written there again.
     *
     * @param   ?array  $scope  the scope of the permissions for "edit": without it nothing is done
     * @param   string  $seen   the doubt that was on the screen (see reviewMark): another one that came meanwhile is not closed
     *
     * @return  array{status:string,google:?bool}  ok | changed | missing | forbidden; google: null = nothing to write there, false = it did not go through
     */
    public function adminReviewDone(int $id, ?array $scope, string $seen): array
    {
        if ($scope === null) {
            return ['status' => 'forbidden', 'google' => null];
        }
        $db  = Factory::getContainer()->get(DatabaseInterface::class);
        $row = $this->externalRow($db, $id);
        if ($row === null) {
            return ['status' => 'missing', 'google' => null];
        }
        if (!StaffScope::allows($scope, (int) ($row->operator_id ?? 0), (int) ($row->location_id ?? 0) > 0 ? (int) $row->location_id : null)) {
            return ['status' => 'forbidden', 'google' => null];
        }
        if (!\in_array((string) $row->status, ['pending', 'confirmed'], true) || ($row->sync_state ?? '') !== 'review' || !hash_equals(self::reviewMark($row), $seen)) {
            return ['status' => 'changed', 'google' => null];
        }
        $why = (string) ($row->review_why ?? '');
        $seq = (int) ($row->seq ?? 0);
        $n   = $db->quoteName(...);
        $q   = $db->getQuery(true)->update($n('#__webgbooking_bookings'))->set($n('sync_state') . ' = NULL')->set($n('review_why') . ' = NULL')
            ->where($n('id') . ' = :id')->where($n('status') . " IN ('pending', 'confirmed')")->where($n('sync_state') . " = 'review'")
            ->where('COALESCE(' . $n('review_why') . ", '') = :why")->where('COALESCE(' . $n('seq') . ', 0) = :seq')
            ->bind(':id', $id, ParameterType::INTEGER)->bind(':why', $why)->bind(':seq', $seq, ParameterType::INTEGER);
        $db->setQuery($q)->execute();
        if ($db->getAffectedRows() < 1) {
            return ['status' => 'changed', 'google' => null];
        }
        ActivityLog::checked($row);

        return ['status' => 'ok', 'google' => empty($row->google_event_id) || \in_array($why, ['slot', 'past', 'service'], true) ? null : $this->syncGoogleEvent($id)];
    }

    /** What the doubt on a booking is, and on which version of it: it goes with the page and comes back with the button. */
    public static function reviewMark(object $row): string
    {
        return (string) ($row->review_why ?? '') . '.' . (int) ($row->seq ?? 0);
    }

    private function externalRow(DatabaseInterface $db, int $id): ?object
    {
        return $id > 0 ? $db->setQuery($db->getQuery(true)->select('*')->from($db->quoteName('#__webgbooking_bookings'))->where($db->quoteName('id') . ' = ' . $id))->loadObject() : null;
    }

    private function externalMove(DatabaseInterface $db, object $row, array $change): string
    {
        $tz    = new \DateTimeZone($this->siteTz());
        $utc   = new \DateTimeZone('UTC');
        $start = new \DateTimeImmutable((string) $change['start'], $utc);
        $end   = new \DateTimeImmutable((string) $change['end'], $utc);
        $from  = $start->setTimezone($tz);
        $date  = $from->format('Y-m-d');
        $time  = $from->format('H:i');
        $dur   = (int) round(($end->getTimestamp() - $start->getTimestamp()) / 60);
        if ($dur < 1 || $dur > 1440) {
            return $this->externalReview($db, $row, 'shape', $change);
        }
        $this->onlyLocation = 0; // a place is chosen by the visitors, never by who works here
        $was  = $this->candOfRow($db, $row);
        $op   = (int) ($change['operator'] ?? 0);
        $swap = $op > 0 && $op !== (int) $was['id'];
        if (!$swap && $row->booking_date === $date && $row->booking_time === $time && $this->rowDuration($row) === $dur) {
            return 'same';
        }
        $why = '';
        if ($swap) {
            if (Planner::operatorById($db, $op) === null) {
                return 'ignored';
            }
            // whoever works in the calendar gave it to somebody who does not take this service: done, and to be looked at
            $why                = isset($this->operatorsFor($row)[$op]) || (int) ($row->service_id ?? 0) <= 0 ? '' : 'service';
            $row->_prevOperator = (int) $was['id'];
            $row->operator_id   = $op;
        }
        $prevDate = (string) $row->booking_date;
        $prevTime = (string) $row->booking_time;
        $seen     = (int) ($row->seq ?? 0);
        $now      = time();
        $ts       = $start->getTimestamp();

        $row->duration_min = $dur;
        $cand  = $this->candOfRow($db, $row);
        $next  = (new \DateTime($date . ' 00:00:00', $tz))->modify('+1 day')->format('Y-m-d');
        // the calendars that cannot be read do not stop what has already been done in one of them
        $rb    = $this->rowBusy($row, $date, $next, $tz) ?? ['cand' => $cand, 'res' => [], 'busy' => []];
        $busy  = $rb['busy'];
        if (isset($busy[$cand['key']])) {
            // Google already has the event at the new time, perhaps joined with what stands next to it: that stretch is the booking itself
            $busy[$cand['key']] = self::withoutStretch($busy[$cand['key']], $ts, $end->getTimestamp());
        }
        $rb['busy'] = $busy;
        $cfg = ['iv' => 1] + self::sameTime($this->slotConfig($this->eventFromRow($row)));
        // it is where the calendar says, free or not: when there is no room for it there, it keeps the resources it has and somebody looks at it
        $got   = $ts < $now || $why !== '' ? ['locks' => [], 'res' => null, 'busy' => false] : $this->takeFor($db, $rb, $date, $time, $tz, $now, $cfg, (int) $row->id);
        $locks = $got['locks'];
        if ($got['res'] === null && !$got['busy']) {
            $locks = $this->candLocks($db, $date, (int) $cand['id'], Planner::bookingResources($db, $row));
            $got['busy'] = !Planner::acquire($db, $locks);
        }
        if ($got['busy']) {
            return 'retry';
        }
        try {
            $fresh = $this->externalRow($db, (int) $row->id);
            if ($fresh === null || !\in_array((string) $fresh->status, ['pending', 'confirmed'], true)) {
                return 'ignored';
            }
            if ((int) ($fresh->seq ?? 0) !== $seen) {
                return 'retry';
            }
            if ($ts < $now) {
                $why = 'past';
            } elseif ($why === '' && $got['res'] === null) {
                $why = 'slot';
            }
            $changes = (object) (['id' => (int) $row->id, 'booking_date' => $date, 'booking_time' => $time, 'duration_min' => $dur, 'updated' => Factory::getDate()->toSql(), 'seq' => $seen + 1]
                + Planner::utcRange($db, $date, $time, $tz, $dur) + $this->externalState($change));
            if ($swap) {
                $changes->operator_id = $op;
            }
            // without the resources it needs there, a booking that has one stays where that is
            $loc = $this->placeAfter($db, $row, $got['res'] === null ? ['plan' => null] + $rb : $rb, $cfg, $date, $time, $tz);
            if ($loc > 0 && $loc !== (int) ($row->location_id ?? 0)) {
                $changes->location_id = $row->location_id = $loc;
            }
            $plan = json_decode((string) ($row->reminder_cfg ?? ''), true);
            if (\is_array($plan)) {
                $changes->reminders_sent = (string) json_encode($this->pastOffsets($plan, $ts, $now));
            }
            // a new time clears the doubt of the old one, or brings its own
            $changes->sync_state = $why === '' ? null : 'review';
            $changes->review_why = $why === '' ? null : $why;
            if (!$this->writeMove($db, $row, $changes, $rb, $got['res'])) {
                return 'retry';
            }
        } finally {
            Planner::release($db, $locks);
        }

        foreach (get_object_vars($changes) as $k => $v) {
            $row->$k = $v;
        }
        $row->_prevDate = $prevDate;
        $row->_prevTime = $prevTime;
        // an appointment dragged into the past is somebody putting the calendar in order, not news for who booked
        if ($why !== 'past' && self::hasMail($row)) {
            $this->notify($row, true, 'customer');
        }
        $this->fireHook($row, 'booking.rescheduled', ['previous_date' => $prevDate, 'previous_time' => $prevTime, 'rescheduled_by' => 'staff', 'via' => 'google_calendar']);
        $this->sheetSync((int) $row->id);
        Events::afterReschedule($row, $prevDate, $prevTime, 'google');
        if ($why !== '') {
            $this->tellReview($row, $why);
        }

        return 'ok';
    }

    private function externalCancel(object $row): string
    {
        // taken first, on the version that was looked at: a cancellation or a move done on the site at the same moment is not repeated or lost
        $db  = Factory::getContainer()->get(DatabaseInterface::class);
        $n   = $db->quoteName(...);
        $id  = (int) $row->id;
        $seq = (int) ($row->seq ?? 0);
        $db->setQuery($db->getQuery(true)->update($n('#__webgbooking_bookings'))->set($n('status') . " = 'cancelled'")
            ->where($n('id') . ' = :id')->where($n('status') . " IN ('pending', 'confirmed')")->where('COALESCE(' . $n('seq') . ', 0) = :seq')
            ->bind(':id', $id, ParameterType::INTEGER)->bind(':seq', $seq, ParameterType::INTEGER))->execute();
        if ($db->getAffectedRows() < 1) {
            return 'retry';
        }
        $this->cancelRow($row, true, true, '', 'google');
        $paid = ($row->payment_status ?? '') === 'paid';
        $this->alertStaff('gcancel:' . (int) $row->id . ':' . (int) $row->seq, Text::sprintf('PLG_SYSTEM_WEBGBOOKING_GCAL_CANCELLED_SUBJECT', (int) $row->id),
            Text::_('PLG_SYSTEM_WEBGBOOKING_GCAL_CANCELLED_BODY') . ($paid ? "\n" . Text::_('PLG_SYSTEM_WEBGBOOKING_GCAL_CANCELLED_PAID') : ''), 24, $row);

        return 'ok';
    }

    /** Nothing changes in the appointment: it goes among the ones to look at, with the reason. */
    private function externalReview(DatabaseInterface $db, object $row, string $why, array $change, bool $tell = true): string
    {
        $why = preg_match('/^[a-z]{1,16}$/D', $why) ? $why : 'other';
        $new = ($row->sync_state ?? '') !== 'review' || ($row->review_why ?? '') !== $why;
        $upd = (object) (['id' => (int) $row->id, 'sync_state' => 'review', 'review_why' => $why] + $this->externalState($change));
        $db->updateObject('#__webgbooking_bookings', $upd, 'id');
        if ($new && $tell) {
            $this->tellReview($row, $why);
        }

        return 'ok';
    }

    /** The event as it is now in the calendar: from here on this is the version the booking knows. */
    private function externalState(array $change): array
    {
        $out = [];
        foreach (['etag' => 'gcal_etag', 'calendar' => 'gcal_calendar'] as $k => $col) {
            if (trim((string) ($change[$k] ?? '')) !== '') {
                $out[$col] = mb_substr((string) $change[$k], 0, 190);
            }
        }

        return $out;
    }

    /** Many appointments deleted together in a calendar: the customers are not written to, and the staff gets one email for all of them. */
    public function tellMany(string $calendar, int $count): void
    {
        $lang = $this->keepLanguage();
        $this->useSiteLanguage();
        $this->alertStaff('gmany:' . md5($calendar), Text::_('PLG_SYSTEM_WEBGBOOKING_GCAL_MANY_SUBJECT'), Text::sprintf('PLG_SYSTEM_WEBGBOOKING_GCAL_MANY_BODY', $count, $calendar), 6);
    }

    /** One email to the staff for each thing to look at. */
    private function tellReview(object $row, string $why): void
    {
        $key = 'PLG_SYSTEM_WEBGBOOKING_GCAL_REVIEW_' . strtoupper($why);
        $this->alertStaff('greview:' . (int) $row->id . ':' . (int) ($row->seq ?? 0) . ':' . $why, Text::sprintf('PLG_SYSTEM_WEBGBOOKING_GCAL_REVIEW_SUBJECT', (int) $row->id),
            Text::_(Factory::getApplication()->getLanguage()->hasKey($key) ? $key : 'PLG_SYSTEM_WEBGBOOKING_GCAL_REVIEW_OTHER'), 24, $row);
    }

    /** Busy times without one stretch: what goes over its edges stays. @param list<array{0:int,1:int}> $busy */
    private static function withoutStretch(array $busy, int $from, int $to): array
    {
        $out = [];
        foreach ($busy as $b) {
            if ($b[1] <= $from || $b[0] >= $to) {
                $out[] = $b;
                continue;
            }
            if ($b[0] < $from) {
                $out[] = [$b[0], $from];
            }
            if ($b[1] > $to) {
                $out[] = [$to, $b[1]];
            }
        }

        return $out;
    }
}
