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
use WebG\Plugin\System\Webgbooking\Availability\Planner;
use WebG\Plugin\System\Webgbooking\Booking\EventTypes;
use WebG\Plugin\System\Webgbooking\Booking\WidgetConfig;
use WebG\Plugin\System\Webgbooking\Service\InPerson;
use WebG\Plugin\System\Webgbooking\Service\Events;
use WebG\Plugin\System\Webgbooking\Service\StaffScope;

/**
 * What the staff does on a booking from the administration (S1-9): book for a customer, move a booking. It is the engine of the page
 * of the customer with another door: the same availability rules, the same locks per operator (and resource) and day, the same
 * Google check, the same effects (Google event, emails, webhook, Sheet), the same events for the packages. Who may call it (rights,
 * token, the scope of the roles) is decided by the caller: the component or a package. Used by the class Webgbooking.
 */
trait StaffBooking
{
    /**
     * The staff books a service for a customer. The slot must be one the page would offer (no override of the hours: the double booking
     * guard is the same). Nothing is charged here: a paid service is settled at the desk and the booking is confirmed (the staff says so by booking it).
     *
     * @param   array{service:int,operator:int,date:string,time:string,name:string,email:string,phone?:string,notes?:string,internal?:string,location?:string,notify?:bool,scope?:array}  $in
     * @return  array{status:string,id?:int,message?:string}  status: ok | invalid | taken | forbidden | error
     */
    public function adminCreateBooking(array $in): array
    {
        // S1-12: the scope of the roles of who books is mandatory: a call without it writes nothing (and takes no lock); the place and the operator are checked again below
        if (!isset($in['scope']) || !\is_array($in['scope'])) {
            return ['status' => 'forbidden', 'message' => Text::_('JERROR_ALERTNOAUTHOR')];
        }
        $date  = (string) ($in['date'] ?? '');
        $time  = (string) ($in['time'] ?? '');
        // one-line fields: no control character at all (S1-12), so no line break can reach a mail header or a row
        $line  = static fn(string $v): string => (string) preg_replace('/[[:cntrl:]]/', '', $v);
        $name  = mb_substr(trim($line(strip_tags((string) ($in['name'] ?? '')))), 0, 190);
        $email = mb_substr(trim($line((string) ($in['email'] ?? ''))), 0, 190);
        $phone = mb_substr(trim($line(strip_tags((string) ($in['phone'] ?? '')))), 0, 60);
        $notes = mb_substr(trim(strip_tags((string) ($in['notes'] ?? ''))), 0, 2000);
        $inner = mb_substr(trim(strip_tags((string) ($in['internal'] ?? ''))), 0, 2000);
        $sid   = (int) ($in['service'] ?? 0);
        $opId  = max(0, (int) ($in['operator'] ?? 0));
        $bad   = static fn(string $m = 'PLG_SYSTEM_WEBGBOOKING_BOOK_ERR'): array => ['status' => 'invalid', 'message' => Text::_($m)];
        if ($name === '' || !filter_var($email, FILTER_VALIDATE_EMAIL) || $sid <= 0
            || !preg_match('/^\d{4}-\d{2}-\d{2}$/', $date) || !preg_match('/^\d{2}:\d{2}$/', $time) || !checkdate((int) substr($date, 5, 2), (int) substr($date, 8, 2), (int) substr($date, 0, 4))) {
            return $bad();
        }
        $type = EventTypes::get($sid);
        if (!$type) {
            return $bad('PLG_SYSTEM_WEBGBOOKING_ETYPE_GONE');
        }
        $notify = !empty($in['notify']);
        $p      = EventTypes::props($type);
        $actions = [
            'etype'    => $sid,
            'src'      => 'admin',
            'reminder' => [
                'on'      => !isset($p['act_reminder_on']) || !empty($p['act_reminder_on']),
                'times'   => self::parseTimes((string) ($p['reminder_times'] ?? '')),
                'subject' => (string) ($p['reminder_subject'] ?? ''),
                'body'    => (string) ($p['reminder_body'] ?? ''),
            ],
            // the customer is told only if the staff says so; the staff does not mail itself
            'customer' => ['on' => $notify, 'subject' => (string) ($p['email_subject'] ?? ''), 'body' => (string) ($p['email_body'] ?? '')],
            'staff'    => ['on' => false, 'to' => (string) ($p['staff_to'] ?? '')],
            'webhook'  => [
                'on'      => !empty($p['act_webhook_on']),
                'url'     => preg_match('#^https?://[^\s]+$#i', trim((string) ($p['webhook_url'] ?? ''))) ? trim((string) $p['webhook_url']) : '',
                'method'  => (string) ($p['webhook_method'] ?? 'POST'),
                'profile' => mb_substr(trim((string) ($p['webhook_profile'] ?? '')), 0, 60),
            ],
        ];
        $actions = $this->applyEventType($actions);
        if ($actions === null) {
            return $bad('PLG_SYSTEM_WEBGBOOKING_ETYPE_GONE');
        }
        $ev  = $this->resolveEvent((array) ($actions['event'] ?? []));
        $ev  = self::inWay($ev, (string) ($in['way'] ?? ''));
        if ($ev === null) {
            return $bad('PLG_SYSTEM_WEBGBOOKING_WAY_ERR');
        }
        $loc = $this->resolveLocation($ev['loc'], (string) ($in['location'] ?? ''));
        if ($loc === 'phone' && !self::phoneOk($phone)) {
            return $bad('PLG_SYSTEM_WEBGBOOKING_PHONE_REQUIRED');
        }

        $db     = Factory::getContainer()->get(DatabaseInterface::class);
        $locks  = [];
        $before = $this->onlyOperator;
        try {
            $vtz   = new \DateTimeZone($this->siteTz());
            $vnow  = (new \DateTime('now', $vtz))->getTimestamp();
            $vnext = (new \DateTime($date . ' 00:00:00', $vtz))->modify('+1 day')->format('Y-m-d');
            $cfg   = $this->slotConfig($ev);
            // the operator the staff chose: a person who does not take this service is nobody (never the first free one instead)
            $this->onlyOperator = $opId;
            $plan = $this->planData($sid, $date, $vnext, $vtz, false);
            if ($plan === null) {
                return $bad($opId > 0 ? 'PLG_SYSTEM_WEBGBOOKING_BOOK_ERR' : 'PLG_SYSTEM_WEBGBOOKING_CAL_UNAVAILABLE');
            }
            $cands   = $plan['ops'];
            $tryList = $cands;
            if (\count($cands) > 1) {
                $tryList = \array_slice(array_values(array_filter($cands, fn($cand) => $this->candLooksFree($plan, $date, $time, $vtz, $vnow, $this->cfgFor($cfg, $cand), $cand))), 0, 3);
            }
            $startTs   = (new \DateTime($date . ' ' . $time . ':00', $vtz))->getTimestamp();
            $rem       = $this->reminderPlan((array) $actions['reminder']);
            $rem['root'] = \Joomla\CMS\Uri\Uri::root();
            $chosen    = null;
            $chosenRes = [];
            foreach ($tryList as $ci => $cand) {
                $cfgC = $this->cfgFor($cfg, $cand);
                foreach ($this->resourceOptions($plan, $date, $time, $vtz, $vnow, $cfgC, $cand) as $resIds) {
                    $resList = [];
                    foreach ($resIds as $rid) {
                        if (isset($plan['res']['res:' . $rid])) {
                            $resList[] = $plan['res']['res:' . $rid];
                        }
                    }
                    if (\count($resList) !== \count($resIds)) {
                        continue;
                    }
                    $names = $this->candLocks($db, $date, (int) $cand['id'], $resIds);
                    if (!Planner::acquire($db, $names, $ci === \count($tryList) - 1 ? Planner::LOCK_WAIT : 1)) {
                        continue;
                    }
                    try {
                        $free = $this->freeFor($date, $time, $vtz, $vnow, $cfgC, $cand, $resList, $plan['busy']);
                    } catch (\Throwable $e) {
                        Planner::release($db, $names);
                        throw $e;
                    }
                    if ($free) {
                        $chosen    = $cand;
                        $chosenRes = $resList;
                        $locks     = $names;
                        break 2;
                    }
                    Planner::release($db, $names);
                }
            }
            if ($chosen === null) {
                return ['status' => 'taken', 'message' => Text::_('PLG_SYSTEM_WEBGBOOKING_SLOT_TAKEN')];
            }
            // under the locks: the duration and buffers of the operator for the service, never a price (nothing is charged here)
            [$evC] = $this->pricingFor($ev, [], $chosen, '');
            $row = (object) [
                'created'         => Factory::getDate()->toSql(),
                'booking_date'    => $date,
                'booking_time'    => $time,
                'customer_name'   => $name,
                'customer_email'  => $email,
                'customer_phone'  => $phone,
                'notes'           => $notes,
                'status'          => 'confirmed',
                'staff_to'        => $this->cleanRecipients((string) (($actions['staff'] ?? [])['to'] ?? '')),
                'hook_cfg'        => $this->hookCfgJson($actions),
                'cust_cfg'        => (string) json_encode(['on' => $notify, 'subject' => (string) $actions['customer']['subject'], 'body' => (string) $actions['customer']['body']]),
                'source_url'      => '',
                'meeting_url'     => $loc !== 'meet' ? '' : trim((string) $this->params->get('meeting_url', '')),
                'guest_email'     => '',
                'customer_tz'     => null,
                'manage_token'    => bin2hex(random_bytes(16)),
                'google_event_id' => '',
                'custom_data'     => '',
                'location'        => $loc,
                'event_name'      => $ev['name'],
                'reminder_cfg'    => (string) json_encode($rem),
                'reminders_sent'  => (string) json_encode($this->pastOffsets($rem, $startTs, $vnow)),
                'ip_hash'         => '',
                'avail_cfg'       => (string) json_encode(array_filter(['ws' => $ev['ws'], 'we' => $ev['we'], 'wd' => $ev['wd'], 'nt' => $ev['nt'], 'wn' => $ev['wn'], 'at' => $ev['at'] ?? null], static fn($v) => $v !== null)),
                'pending_ctx'     => (string) json_encode(['actions' => $actions, 'newsletter' => 0, 'redirect' => '', 'analytics' => '']),
            ];
            $this->applyPricing($row, $evC, [], false);
            unset($row->base_status);
            if ((int) $chosen['id'] > 0 && Planner::hasColumn($db, 'operator_id')) {
                $row->operator_id = (int) $chosen['id'];
            }
            $locId = Planner::locationFor($db, (int) $chosen['id'], $chosenRes[0]['obj'] ?? null, $date, (int) substr($time, 0, 2) * 60 + (int) substr($time, 3, 2));
            // the scope of the roles of the one who books ("edit"): a booking that would fall outside it is not written, whoever asked
            // S1-12: the scope is mandatory; a call without it (a package that forgot) writes nothing
            if (!isset($in['scope']) || !\is_array($in['scope']) || !StaffScope::allows($in['scope'], (int) $chosen['id'], $locId > 0 ? $locId : null)) {
                return ['status' => 'forbidden', 'message' => Text::_('JERROR_ALERTNOAUTHOR')];
            }
            if ($locId > 0 && Planner::hasColumn($db, 'location_id')) {
                $row->location_id = $locId;
            }
            if ($chosenRes && Planner::hasColumn($db, 'resource_id')) {
                $row->resource_id = (int) $chosenRes[0]['id'];
            }
            if (Planner::hasColumn($db, 'service_id')) {
                $row->service_id = $sid;
            }
            if (Planner::hasColumn($db, 'origin')) {
                $row->origin = 'staff';
            }
            if ($inner !== '' && Planner::hasColumn($db, 'internal_notes')) {
                $row->internal_notes = $inner;
            }
            foreach (Planner::utcRange($db, $date, $time, $vtz, (int) $evC['dur']) as $col => $val) {
                $row->$col = $val;
            }
            $db->insertObject('#__webgbooking_bookings', $row, 'id');
            Planner::linkResources($db, (int) $row->id, array_map(static fn($r) => (int) $r['id'], $chosenRes));
        } catch (\Throwable $e) {
            return ['status' => 'error', 'message' => Text::_('PLG_SYSTEM_WEBGBOOKING_BOOK_ERR')];
        } finally {
            $this->onlyOperator = $before;
            if ($locks) {
                Planner::release($db, $locks);
            }
        }

        try {
            $this->completeBooking($row, $actions, false);
        } catch (\Throwable $e) {
            // stored and flagged: the scheduled task retries the missing steps
            $db->setQuery($db->getQuery(true)->update($db->quoteName('#__webgbooking_bookings'))->set($db->quoteName('fx_state') . ' = ' . $db->quote('retry'))->where($db->quoteName('id') . ' = ' . (int) $row->id))->execute();
        }
        Events::afterBook($row, 'staff');

        return ['status' => 'ok', 'id' => (int) $row->id];
    }

    /** The event for the way that was asked; not said = the usual one. null = a way it does not offer, or a service held in several places and none was chosen. */
    private static function inWay(array $ev, string $way): ?array
    {
        $loc = (string) ($ev['loc'] ?? 'meet');
        if (!empty($ev['pl'])) {
            return $way === '' && $loc !== 'place' ? $ev : InPerson::apply($ev, $way);
        }
        if ($way !== '' && !\in_array($way, $loc === 'choice' ? ['meet', 'phone'] : [$loc], true)) {
            return null;
        }

        return $way === '' ? $ev : ['loc' => $way] + $ev;
    }

    /**
     * The free times of a service, the ones its page would show (for the web services of Joomla). $operator 0 = whoever is free.
     *
     * @return array<string,list<string>>|null  day => times; null = the calendars could not be read, or the service is not there
     */
    public function adminFreeSlots(int $service, string $from, string $to, int $operator = 0, string $way = ''): ?array
    {
        $type = EventTypes::get($service);
        if (!$type) {
            return null;
        }
        $ev = self::inWay($this->resolveEvent(WidgetConfig::eventCfg(EventTypes::props($type))), $way);
        if ($ev === null) {
            return [];
        }
        $before             = $this->onlyOperator;
        $this->onlyOperator = max(0, $operator);
        try {
            return $this->freeDays($from, $to, ['svc' => $service] + $ev);
        } finally {
            $this->onlyOperator = $before;
        }
    }

    /**
     * The staff moves a booking to another day or time. The same checks and locks as the customer's own move, without the debounce and the paid
     * window (the staff decides); the Google event, the Sheet and the webhook follow; the customer is told only if the staff says so.
     *
     * The scope of the roles of the one who moves (S1-12) is mandatory: a call without it is `forbidden`, and so is a booking out of the scope
     * (checked on the row, and again on the place the new time falls in, under the lock).
     *
     * @param   array|null  $scope  the scope of the roles at level edit (StaffScope), never omitted
     * @return array{status:string,message?:string}  status: ok | same | missing | invalid | taken | forbidden | error
     */
    public function adminRescheduleBooking(int $id, string $date, string $time, bool $notify = false, ?array $scope = null): array
    {
        if ($scope === null) {
            return ['status' => 'forbidden', 'message' => Text::_('JERROR_ALERTNOAUTHOR')];
        }
        if (!preg_match('/^\d{4}-\d{2}-\d{2}$/', $date) || !preg_match('/^\d{2}:\d{2}$/', $time) || !checkdate((int) substr($date, 5, 2), (int) substr($date, 8, 2), (int) substr($date, 0, 4))) {
            return ['status' => 'invalid', 'message' => Text::_('PLG_SYSTEM_WEBGBOOKING_BOOK_ERR')];
        }
        $db  = Factory::getContainer()->get(DatabaseInterface::class);
        $row = $id > 0 ? $db->setQuery($db->getQuery(true)->select('*')->from($db->quoteName('#__webgbooking_bookings'))->where($db->quoteName('id') . ' = ' . (int) $id))->loadObject() : null;
        if (!$row) {
            return ['status' => 'missing'];
        }
        if (!StaffScope::allows($scope, (int) ($row->operator_id ?? 0), (int) ($row->location_id ?? 0) > 0 ? (int) $row->location_id : null)) {
            return ['status' => 'forbidden', 'message' => Text::_('JERROR_ALERTNOAUTHOR')];
        }
        if (!\in_array((string) $row->status, ['pending', 'confirmed'], true)) {
            return ['status' => 'invalid', 'message' => Text::_('PLG_SYSTEM_WEBGBOOKING_BOOK_ERR')];
        }
        if ($row->booking_date === $date && $row->booking_time === $time) {
            return ['status' => 'same'];
        }
        $cand     = $this->candOfRow($db, $row);
        $locks    = $this->candLocks($db, $date, (int) $cand['id'], Planner::bookingResources($db, $row));
        $locked   = false;
        $slotOk   = false;
        $denied   = false;
        $prevDate = (string) $row->booking_date;
        $prevTime = (string) $row->booking_time;
        try {
            $tz   = new \DateTimeZone($this->siteTz());
            $now  = (new \DateTime('now', $tz))->getTimestamp();
            $next = (new \DateTime($date . ' 00:00:00', $tz))->modify('+1 day')->format('Y-m-d');
            $ev   = $this->eventFromRow($row);
            $own  = null;
            if (!empty($row->google_event_id)) {
                $oldStart = (new \DateTime($row->booking_date . ' ' . $row->booking_time . ':00', $tz))->getTimestamp();
                $own      = [$oldStart, $oldStart + $this->rowDuration($row) * 60];
            }
            $rb = $this->rowBusy($row, $date, $next, $tz, $own);
            if ($rb === null) {
                return ['status' => 'error', 'message' => Text::_('PLG_SYSTEM_WEBGBOOKING_CAL_UNAVAILABLE')];
            }
            $locked = Planner::acquire($db, $locks);
            if (!$locked) {
                return ['status' => 'taken', 'message' => Text::_('PLG_SYSTEM_WEBGBOOKING_RESCHEDULE_TAKEN')];
            }
            try {
                $slotOk = $this->freeFor($date, $time, $tz, $now, $this->slotConfig($ev), $rb['cand'], $rb['res'], $rb['busy'], (int) $row->id);
                // S1-12: the place of the new time (the operator may work somewhere else then); out of the scope = not moved. A booking with a resource stays where the resource is.
                $newLoc = (int) ($row->location_id ?? 0);
                if ($slotOk && (int) ($row->resource_id ?? 0) <= 0 && (int) ($row->operator_id ?? 0) > 0 && Planner::hasColumn($db, 'location_id')) {
                    $newLoc = Planner::locationFor($db, (int) $row->operator_id, null, $date, (int) substr($time, 0, 2) * 60 + (int) substr($time, 3, 2));
                }
                if ($slotOk && !StaffScope::allows($scope, (int) ($row->operator_id ?? 0), $newLoc > 0 ? $newLoc : null)) {
                    $slotOk = false;
                    $denied = true;
                }
                if ($slotOk) {
                    $seq     = (int) ($row->seq ?? 0) + 1;
                    $newTs   = (new \DateTime($date . ' ' . $time . ':00', $tz))->getTimestamp();
                    $plan    = json_decode((string) ($row->reminder_cfg ?? ''), true);
                    $changes = (object) ['id' => $row->id, 'booking_date' => $date, 'booking_time' => $time, 'updated' => Factory::getDate()->toSql(), 'seq' => $seq];
                    if ($newLoc > 0 && $newLoc !== (int) ($row->location_id ?? 0) && Planner::hasColumn($db, 'location_id')) {
                        $changes->location_id = $newLoc;
                        $row->location_id     = $newLoc;
                    }
                    foreach (Planner::utcRange($db, $date, $time, $tz, $this->rowDuration($row)) as $col => $val) {
                        $changes->$col = $val;
                    }
                    if (\is_array($plan)) {
                        $changes->reminders_sent = (string) json_encode($this->pastOffsets($plan, $newTs, $now));
                    }
                    $db->updateObject('#__webgbooking_bookings', $changes, 'id');
                    $row->booking_date = $date;
                    $row->booking_time = $time;
                    $row->seq          = $seq;
                }
            } finally {
                if ($locked) {
                    Planner::release($db, $locks);
                }
            }
            if ($denied) {
                return ['status' => 'forbidden', 'message' => Text::_('JERROR_ALERTNOAUTHOR')];
            }
            if (!$slotOk) {
                return ['status' => 'taken', 'message' => Text::_('PLG_SYSTEM_WEBGBOOKING_RESCHEDULE_TAKEN')];
            }
            if (!empty($row->google_event_id)) {
                $this->patchGoogleEvent($row);
            }
            $row->_prevDate = $prevDate;
            $row->_prevTime = $prevTime;
            if ($notify) {
                $this->notify($row, true, 'customer');
            }
            $this->fireHook($row, 'booking.rescheduled', ['previous_date' => $prevDate, 'previous_time' => $prevTime, 'rescheduled_by' => 'staff']);
            $this->sheetSync((int) $row->id);
            Events::afterReschedule($row, $prevDate, $prevTime, 'staff');
        } catch (\Throwable $e) {
            return ['status' => 'error', 'message' => Text::_('PLG_SYSTEM_WEBGBOOKING_BOOK_ERR')];
        }

        return ['status' => 'ok'];
    }
}
