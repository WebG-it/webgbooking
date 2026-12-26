<?php

/**
 * @package     com_webgbooking
 * @copyright   (C) 2026 Marco Galassi / WebG
 * @license     GNU General Public License version 2 or later
 */

namespace WebG\Component\Webgbooking\Administrator\Model;

\defined('_JEXEC') or die;

use Joomla\CMS\Factory;
use Joomla\CMS\MVC\Model\BaseDatabaseModel;
use Joomla\CMS\Plugin\PluginHelper;
use WebG\Plugin\System\Webgbooking\Service\StaffScope;
use WebG\Plugin\System\Webgbooking\Service\ActivityLog;

/**
 * Single-booking operations for the admin: read one, change status, delete.
 */
class BookingModel extends BaseDatabaseModel
{
    /** Allowed booking statuses (shared vocabulary with the plugin). */
    public const STATUSES = ['pending', 'confirmed', 'cancelled', 'completed', 'no-show', 'awaiting_payment', 'expired', 'needs_review'];

    /** Load one booking by id. */
    public function getItem(int $id): ?object
    {
        if ($id <= 0) {
            return null;
        }

        $db = $this->getDatabase();
        $q  = $db->getQuery(true)
            ->select('*')
            ->from($db->quoteName('#__webgbooking_bookings'))
            ->where($db->quoteName('id') . ' = :id')
            ->bind(':id', $id, \Joomla\Database\ParameterType::INTEGER);
        // permissions of Joomla (S1-7): a booking out of the scope does not exist for the user (the same answer as a number that is not a booking)
        $scope = StaffScope::condition(StaffScope::forView($db, Factory::getApplication()->getIdentity()), $db->quoteName('operator_id'), $db->quoteName('location_id'));
        if ($scope !== null) {
            $q->where($scope);
        }

        return $db->setQuery($q)->loadObject() ?: null;
    }

    /**
     * Of these ids, the ones the user may CHANGE (S1-7: level edit and ACL booking.edit; everything for a user with no role). Every action on
     * bookings of this model starts here, so a number sent by hand for somebody else's booking is dropped before anything is touched.
     *
     * @param   int[]  $ids
     * @return  int[]
     */
    private function editable(array $ids): array
    {
        $ids = array_values(array_filter(array_map('intval', $ids), static fn($i) => $i > 0));
        if (!$ids) {
            return [];
        }
        $db    = $this->getDatabase();
        $scope = StaffScope::condition(StaffScope::forEdit($db, Factory::getApplication()->getIdentity()), $db->quoteName('operator_id'), $db->quoteName('location_id'));
        if ($scope === null) {
            return $ids;
        }

        return array_map('intval', $db->setQuery(
            $db->getQuery(true)->select($db->quoteName('id'))->from($db->quoteName('#__webgbooking_bookings'))
                ->whereIn($db->quoteName('id'), $ids)->where($scope)
        )->loadColumn() ?: []);
    }

    /** Outcome of the last deleteItems() call (Google events removed with the rows). */
    public array $deleteReport = ['google_ok' => 0, 'google_fail' => 0, 'engine' => true, 'sheet' => ''];

    /** Outcome of the last cancelBookings() call, for the admin message. */
    public array $cancelReport = ['done' => 0, 'already' => 0, 'google_ok' => 0, 'google_fail' => 0, 'mail_ok' => 0, 'mail_fail' => 0, 'quiet' => 0, 'nomail' => 0, 'refund' => 0, 'engine' => true];

    /**
     * Cancel bookings the way the customer's own "cancel" does: the status changes, the Google Calendar event is
     * deleted and the customer gets the cancellation email. The logic lives in the system plugin (single copy);
     * if the plugin is not available the status is still set, and the report says nothing else was done.
     * $tell false: the customer is not written to. Returns the number of bookings cancelled now.
     */
    public function cancelBookings(array $ids, bool $tell = true): int
    {
        $ids = $this->editable($ids);
        $this->cancelReport = ['done' => 0, 'already' => 0, 'google_ok' => 0, 'google_fail' => 0, 'mail_ok' => 0, 'mail_fail' => 0, 'quiet' => 0, 'nomail' => 0, 'refund' => 0, 'engine' => true];

        if (!$ids) {
            return 0;
        }

        $engine = null;
        try {
            if (PluginHelper::isEnabled('system', 'webgbooking')) {
                $candidate = Factory::getApplication()->bootPlugin('webgbooking', 'system');
                if (method_exists($candidate, 'adminCancelBooking')) {
                    $engine = $candidate;
                }
            }
        } catch (\Throwable $e) {
            $engine = null;
        }

        if ($engine === null) {
            $this->cancelReport['engine'] = false;

            return $this->writeStatus($ids, 'cancelled');
        }

        // S1-12: the engine takes the scope of the user (level edit) and checks it on every booking again
        $scope = StaffScope::forEdit($this->getDatabase(), Factory::getApplication()->getIdentity());
        foreach ($ids as $id) {
            $r = $engine->adminCancelBooking($id, $scope, $tell);

            if (($r['status'] ?? '') === 'already') {
                $this->cancelReport['already']++;
                continue;
            }
            if (($r['status'] ?? '') !== 'ok') {
                continue;
            }

            $this->cancelReport['done']++;
            if (!empty($r['refund'])) {
                $this->cancelReport['refund']++;
            }
            // A booking that was never confirmed (unpaid hold) has no email and no Google event: nothing to report.
            if (($r['google'] ?? null) === null && empty($r['mail']) && empty($r['refund']) && empty($r['quiet']) && empty($r['nomail'])) {
                continue;
            }
            if (($r['google'] ?? null) === true) {
                $this->cancelReport['google_ok']++;
            } elseif (($r['google'] ?? null) === false) {
                $this->cancelReport['google_fail']++;
            }
            $this->cancelReport[!empty($r['nomail']) ? 'nomail' : (!empty($r['quiet']) ? 'quiet' : (!empty($r['mail']) ? 'mail_ok' : 'mail_fail'))]++;
        }

        return $this->cancelReport['done'];
    }

    /**
     * Set the status on one or more bookings. Returns the number of affected rows.
     * "cancelled" goes through cancelBookings() (Google event + customer email).
     */
    public function setStatus(array $ids, string $status, bool $tell = true): int
    {
        $ids = $this->editable($ids);

        if (!$ids || !\in_array($status, self::STATUSES, true)) {
            return 0;
        }

        if ($status === 'cancelled') {
            return $this->cancelBookings($ids, $tell);
        }

        return $this->writeStatus($ids, $status);
    }

    /**
     * Pending -> confirmed AND the confirmation email to the customer, through the booking engine (the plugin).
     * Returns ['status' => ok|already|missing|error, 'mail' => bool].
     */
    public function confirmAndNotify(int $id): array
    {
        if (!$this->editable([$id])) {
            return ['status' => 'missing', 'mail' => false];
        }
        try {
            if (PluginHelper::isEnabled('system', 'webgbooking')) {
                $engine = Factory::getApplication()->bootPlugin('webgbooking', 'system');
                if (method_exists($engine, 'adminConfirmBooking')) {
                    return $engine->adminConfirmBooking($id);
                }
            }
        } catch (\Throwable $e) {
        }

        return ['status' => 'error', 'mail' => false];
    }

    /** The engine of the bookings (the system plugin), null when it is off or too old for what is asked. */
    public function engine(string $method): ?object
    {
        try {
            $engine = PluginHelper::isEnabled('system', 'webgbooking') ? Factory::getApplication()->bootPlugin('webgbooking', 'system') : null;

            return $engine !== null && method_exists($engine, $method) ? $engine : null;
        } catch (\Throwable $e) {
            return null;
        }
    }

    /**
     * One question to the engine about one booking, with the scope of the user who asks: "edit" as in the rest of this model.
     *
     * @return  array{status:string,message?:string}
     */
    public function ask(string $method, callable $call): array
    {
        $engine = $this->engine($method);

        return $engine === null ? ['status' => 'error'] : $call($engine, StaffScope::forEdit($this->getDatabase(), Factory::getApplication()->getIdentity()));
    }

    /** Plain status update (no side effects). */
    private function writeStatus(array $ids, string $status): int
    {

        $db = $this->getDatabase();

        // the statuses before the change: the packages are told what moved from what
        $before = [];
        try {
            $before = $db->setQuery($db->getQuery(true)->select([$db->quoteName('id'), $db->quoteName('status')])->from($db->quoteName('#__webgbooking_bookings'))->whereIn($db->quoteName('id'), $ids))->loadAssocList('id', 'status');
        } catch (\Throwable $e) {
        }

        $query = $db->getQuery(true)
            ->update($db->quoteName('#__webgbooking_bookings'))
            ->set($db->quoteName('status') . ' = ' . $db->quote($status))
            ->set($db->quoteName('updated') . ' = ' . $db->quote(Factory::getDate()->toSql()))
            ->whereIn($db->quoteName('id'), $ids);

        $db->setQuery($query)->execute();
        $n = (int) $db->getAffectedRows();

        // the row in the Google Sheet follows the new status (completed, no-show ...); a Google error never undoes the change
        try {
            if (!PluginHelper::isEnabled('system', 'webgbooking')) {
                // nobody tells the packages, but who did it is written all the same
                foreach ($before ? $db->setQuery($db->getQuery(true)->select('*')->from($db->quoteName('#__webgbooking_bookings'))->whereIn($db->quoteName('id'), array_map('intval', array_keys($before))))->loadObjectList() : [] as $r) {
                    if ((string) $before[(int) $r->id] !== (string) $r->status) {
                        ActivityLog::status($r, 'staff');
                    }
                }
            } else {
                $engine = Factory::getApplication()->bootPlugin('webgbooking', 'system');
                if (method_exists($engine, 'adminSheetSync')) {
                    $engine->adminSheetSync($ids);
                }
                if ($before && method_exists($engine, 'adminStatusChanged')) {
                    $engine->adminStatusChanged($before);
                }
            }
        } catch (\Throwable $e) {
        }

        return $n;
    }

    /**
     * Permanently delete one or more bookings. Returns the number of deleted rows.
     */
    public function deleteItems(array $ids): int
    {
        $ids = $this->editable($ids);
        $this->deleteReport = ['google_ok' => 0, 'google_fail' => 0, 'engine' => true];

        if (!$ids) {
            return 0;
        }

        // Take the Google event away (and close an open Stripe session) BEFORE the rows disappear.
        $engine = null;
        try {
            if (PluginHelper::isEnabled('system', 'webgbooking')) {
                $candidate = Factory::getApplication()->bootPlugin('webgbooking', 'system');
                if (method_exists($candidate, 'adminBeforeDelete')) {
                    $engine = $candidate;
                }
            }
        } catch (\Throwable $e) {
            $engine = null;
        }
        if ($engine === null) {
            $this->deleteReport['engine'] = false;
        } else {
            foreach ($ids as $id) {
                $r = $engine->adminBeforeDelete($id);
                if (($r['google'] ?? null) === true) {
                    $this->deleteReport['google_ok']++;
                } elseif (($r['google'] ?? null) === false) {
                    $this->deleteReport['google_fail']++;
                }
            }
        }

        // the rows in the Google Sheet go first (one pass for all), before the bookings disappear; a Google error never blocks the deletion
        try {
            if ($engine !== null && method_exists($engine, 'adminSheetRemove')) {
                $this->deleteReport['sheet'] = $engine->adminSheetRemove($ids);
            }
        } catch (\Throwable $e) {
        }

        $db   = $this->getDatabase();
        $gone = [];
        try {
            $gone = $db->setQuery($db->getQuery(true)->select('*')->from($db->quoteName('#__webgbooking_bookings'))->whereIn($db->quoteName('id'), $ids))->loadObjectList();
        } catch (\Throwable $e) {
        }
        $db->setQuery(
            $db->getQuery(true)
                ->delete($db->quoteName('#__webgbooking_bookings'))
                ->whereIn($db->quoteName('id'), $ids)
        )->execute();
        $n = (int) $db->getAffectedRows();
        foreach ($n > 0 ? $gone : [] as $row) {
            ActivityLog::deleted($row);
        }

        return $n;
    }
}
