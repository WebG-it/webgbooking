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
use WebG\Plugin\System\Webgbooking\Service\ActivityLog;
use WebG\Plugin\System\Webgbooking\Service\Events;
use WebG\Plugin\System\Webgbooking\Service\People;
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
        $lang = $this->keepLanguage();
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
        if ($name === '' || $sid <= 0
            || !preg_match('/^\d{4}-\d{2}-\d{2}$/', $date) || !preg_match('/^\d{2}:\d{2}$/', $time) || !checkdate((int) substr($date, 5, 2), (int) substr($date, 8, 2), (int) substr($date, 0, 4))) {
            return $bad();
        }
        // who has no email is booked with the phone: one way to reach him there must be
        if ($email !== '' ? !filter_var($email, FILTER_VALIDATE_EMAIL) : !self::phoneOk($phone)) {
            return $bad($email !== '' ? 'PLG_SYSTEM_WEBGBOOKING_EDIT_EMAIL' : 'PLG_SYSTEM_WEBGBOOKING_CONTACT_NEEDED');
        }
        $type = EventTypes::get($sid);
        if (!$type) {
            return $bad('PLG_SYSTEM_WEBGBOOKING_ETYPE_GONE');
        }
        $notify = !empty($in['notify']) && $email !== '';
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
            if ($opId === 0 && empty($in['scope']['all'])) {
                // "whoever is free", for a role on some operators or places: among those
                $at    = (int) substr($time, 0, 2) * 60 + (int) substr($time, 3, 2);
                $cands = array_values(array_filter($cands, static fn($c): bool => self::inScope($db, $in['scope'], (int) $c['id'], $date, $at)));
            }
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
            // who is already known keeps the name he has: "rossi mario" typed in a hurry does not make a second person
            $name = People::settle($db, StaffScope::condition($in['scope'], $db->quoteName('operator_id'), $db->quoteName('location_id')), $name, $email, $phone);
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

    /** Would a booking of this operator, at this day and minute, be inside the scope of the roles? */
    private static function inScope(DatabaseInterface $db, array $scope, int $op, string $day, int $minute): bool
    {
        if (StaffScope::allowsOperator($scope, $op)) {
            return true;
        }
        $at = empty($scope['locations']) ? 0 : Planner::locationFor($db, $op, null, $day, $minute);

        return $at > 0 && StaffScope::allows($scope, $op, $at);
    }

    /**
     * The free times for a new booking made by the staff: the ones adminCreateBooking would accept from this user, for $days days from $from (31 at most).
     * $operator 0 = whoever is free among the ones he may book for.
     *
     * @param   array|null  $scope  the scope of the roles at level edit (StaffScope), never omitted
     * @return array{status:string,message?:string,days?:array<string,list<string>>}  status: ok | invalid | forbidden | error
     */
    public function adminNewSlots(int $service, string $from, int $days, ?array $scope, int $operator = 0, string $way = ''): array
    {
        if ($scope === null || !StaffScope::any($scope)) {
            return ['status' => 'forbidden', 'message' => Text::_('JERROR_ALERTNOAUTHOR')];
        }
        if ($service <= 0 || $operator < 0 || !preg_match('/^\d{4}-\d{2}-\d{2}$/', $from) || !checkdate((int) substr($from, 5, 2), (int) substr($from, 8, 2), (int) substr($from, 0, 4))) {
            return ['status' => 'invalid', 'message' => Text::_('PLG_SYSTEM_WEBGBOOKING_BOOK_ERR')];
        }
        try {
            $db    = Factory::getContainer()->get(DatabaseInterface::class);
            $first = max($from, (new \DateTime('now', new \DateTimeZone($this->siteTz())))->format('Y-m-d'));
            $to    = (new \DateTimeImmutable($from . ' 00:00:00', new \DateTimeZone('UTC')))->modify('+' . (max(1, min(31, $days)) - 1) . ' days')->format('Y-m-d');
            $ops   = [$operator];
            if ($operator > 0 && !isset($this->operatorsFor((object) ['service_id' => $service])[$operator])) {
                return ['status' => 'invalid', 'message' => Text::_('PLG_SYSTEM_WEBGBOOKING_NEW_NOT_HIS')];
            }
            if ($operator === 0 && empty($scope['all'])) {
                $ops = array_keys($this->operatorsFor((object) ['service_id' => $service]));
                $ops = array_filter($ops, static fn(int $o): bool => StaffScope::allowsOperator($scope, $o) || !empty($scope['locations']));
            }
            $out = [];
            foreach ($first <= $to ? $ops : [] as $op) {
                $free = $this->adminFreeSlots($service, $first, $to, $op, $way);
                if ($free === null) {
                    return ['status' => 'error', 'message' => Text::_('PLG_SYSTEM_WEBGBOOKING_CAL_UNAVAILABLE')];
                }
                foreach ($free as $day => $times) {
                    if (empty($scope['all'])) {
                        $times = array_filter($times, static fn(string $t): bool => self::inScope($db, $scope, $op, (string) $day, (int) substr($t, 0, 2) * 60 + (int) substr($t, 3, 2)));
                    }
                    if ($times) {
                        $out[$day] = array_values(array_unique(array_merge($out[$day] ?? [], $times)));
                        sort($out[$day]);
                    }
                }
            }
            ksort($out);

            return ['status' => 'ok', 'days' => $out];
        } catch (\Throwable $e) {
            return ['status' => 'error', 'message' => Text::_('PLG_SYSTEM_WEBGBOOKING_BOOK_ERR')];
        }
    }

    /** Has who booked an email to write to? The staff can book who only has a phone. */
    private static function hasMail(object $row): bool
    {
        return trim((string) ($row->customer_email ?? '')) !== '';
    }

    /** How to reach who booked, for the notices to the staff: the email, or the phone of who has none. */
    private static function contactOf(object $row): string
    {
        return self::hasMail($row) ? (string) $row->customer_email : (string) ($row->customer_phone ?? '');
    }

    /** The emails that tell the staff what was done do not say "the customer was told" of who has no email. @return ?array<string,string> */
    private static function noMailTexts(string $key, object $row): ?array
    {
        $k = ['staff_confirmed_admin' => 'CONFIRMED', 'staff_cancelled_quiet' => 'CANCELLED'][$key] ?? '';

        return $k === '' || self::hasMail($row) ? null : ['text' => Text::_('PLG_SYSTEM_WEBGBOOKING_EM_NOMAIL_' . $k . '_TEXT')];
    }

    /**
     * The staff moves a booking to another day or time. The same checks and locks as the customer's own move, without the debounce and the paid
     * window (the staff decides); the Google event, the Sheet and the webhook follow; the customer is told only if the staff says so.
     *
     * The scope of the roles of the one who moves (S1-12) is mandatory: a call without it is `forbidden`, and so is a booking out of the scope
     * (checked on the row, and again on the place the new time falls in, under the lock).
     *
     * $operator > 0 gives the booking to another operator who takes the same service (the day and time may stay as they are): length and price
     * remain the ones the customer booked.
     *
     * @param   array|null  $scope  the scope of the roles at level edit (StaffScope), never omitted
     * @return array{status:string,message?:string,mail?:bool}  mail = did it leave, only when it was asked for; status: ok | same | missing | invalid | taken | forbidden | error
     */
    public function adminRescheduleBooking(int $id, string $date, string $time, bool $notify = false, ?array $scope = null, int $operator = 0): array
    {
        $lang = $this->keepLanguage();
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
        $notify = $notify && self::hasMail($row);
        if (!\in_array((string) $row->status, ['pending', 'confirmed'], true)) {
            return ['status' => 'invalid', 'message' => Text::_('PLG_SYSTEM_WEBGBOOKING_BOOK_ERR')];
        }
        $was  = $this->candOfRow($db, $row);
        $swap = $operator > 0 && $operator !== (int) $was['id'];
        if (!$swap && $row->booking_date === $date && $row->booking_time === $time) {
            return ['status' => 'same'];
        }
        if ($swap && !isset($this->operatorsFor($row)[$operator])) {
            return ['status' => 'invalid', 'message' => Text::_('PLG_SYSTEM_WEBGBOOKING_BOOK_ERR')];
        }
        if ($swap && !StaffScope::allowsOperator($scope, $operator) && empty($scope['locations'])) {
            return ['status' => 'forbidden', 'message' => Text::_('JERROR_ALERTNOAUTHOR')]; // before looking at his times: "taken" would tell when he works
        }
        $stay = $swap && $row->booking_date === $date && $row->booking_time === $time;
        if ($swap) {
            $row->_prevOperator = (int) $was['id'];
            $row->operator_id   = $operator;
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
            $rb   = $this->rowBusy($row, $date, $next, $tz, $this->ownBusy($row, $was, $cand, $tz));
            if ($rb === null) {
                return ['status' => 'error', 'message' => Text::_('PLG_SYSTEM_WEBGBOOKING_CAL_UNAVAILABLE')];
            }
            $locked = Planner::acquire($db, $locks);
            if (!$locked) {
                return ['status' => 'taken', 'message' => Text::_('PLG_SYSTEM_WEBGBOOKING_RESCHEDULE_TAKEN')];
            }
            try {
                $slotOk = $this->freeFor($date, $time, $tz, $now, $stay ? self::sameTime($this->slotConfig($ev)) : $this->slotConfig($ev), $rb['cand'], $rb['res'], $rb['busy'], (int) $row->id);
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
                    if ($swap) {
                        $changes->operator_id = $operator;
                    }
                    if (($row->sync_state ?? '') === 'review') {
                        // the staff has chosen a time: the doubt that came from the calendar is over
                        $changes->sync_state = $changes->review_why = '';
                    }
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
                $this->patchGoogleEvent($row, [], $notify ? 'all' : 'none'); // "without telling" goes for Google too
            }
            $row->_prevDate = $prevDate;
            $row->_prevTime = $prevTime;
            $mail = $notify ? ['mail' => $this->notify($row, true, 'customer')] : [];
            $this->fireHook($row, 'booking.rescheduled', ['previous_date' => $prevDate, 'previous_time' => $prevTime, 'rescheduled_by' => 'staff']);
            $this->sheetSync((int) $row->id);
            Events::afterReschedule($row, $prevDate, $prevTime, 'staff');
        } catch (\Throwable $e) {
            return ['status' => 'error', 'message' => Text::_('PLG_SYSTEM_WEBGBOOKING_BOOK_ERR')];
        }

        return ['status' => 'ok'] + $mail;
    }

    /** The operators who may take the service of a booking, id => name. A booking without a service stays with whoever has it. @return array<int,string> */
    private function operatorsFor(object $row): array
    {
        $out = [];
        if ((int) ($row->service_id ?? 0) > 0) {
            foreach (Planner::operators(Factory::getContainer()->get(DatabaseInterface::class), (int) $row->service_id) as $o) {
                $out[(int) $o->id] = (string) ($o->title ?? '');
            }
        }

        return $out;
    }

    /** Another person at the same time (somebody is ill): the notice, the days ahead and the steps are rules for who books, this appointment is already there. */
    private static function sameTime(array $cfg): array
    {
        return ['iv' => 5, 'notice' => 0, 'window' => 3650] + $cfg;
    }

    /** The time the booking holds on Google, not to be counted against itself. With another operator who only reads calendars of his own it is not there: what he has at that very minute is something else. */
    private function ownBusy(object $row, array $was, array $cand, \DateTimeZone $tz): ?array
    {
        if (empty($row->google_event_id)) {
            return null;
        }
        $reads = $cand['cal'] ?? null;
        $in    = trim((string) ($row->gcal_calendar ?? ''));
        $conn  = $in !== '' ? $this->googleConn() : null;
        if ($conn !== null) {
            // it is known where the event is: it counts only if that calendar is one of those read
            $read = array_map(static fn($c): string => self::calendarKey((string) $c, $conn), \is_array($reads) ? $reads : $this->googleReads($conn));
            if (!\in_array(self::calendarKey($in, $conn), $read, true)) {
                return null;
            }
        } elseif ($reads !== ($was['cal'] ?? null) && \is_array($reads)) {
            // the main calendar has two names: "primary" and the address of the account
            $conn = $this->googleConn();
            $main = (string) ($conn->account_email ?? '');
            $on   = (string) ($conn->calendar_id ?? '') ?: 'primary';
            $on   = $on === 'primary' || $on === $main ? array_filter(['primary', $main]) : [$on];
            if (!array_intersect($on, $reads)) {
                return null;
            }
        }
        $start = (new \DateTime($row->booking_date . ' ' . $row->booking_time . ':00', $tz))->getTimestamp();

        return [$start, $start + $this->rowDuration($row) * 60];
    }

    /**
     * Where a booking can be moved to: the times adminRescheduleBooking would accept, for $days days from $from (31 at most), and the operators who can take it.
     *
     * @return array{status:string,message?:string,days?:array<string,list<string>>,operators?:array<int,string>,operator?:int}  status: ok | missing | invalid | forbidden | error
     */
    public function adminMoveSlots(int $id, string $from, int $days, ?array $scope, int $operator = 0): array
    {
        $db  = Factory::getContainer()->get(DatabaseInterface::class);
        $row = $id > 0 ? $db->setQuery($db->getQuery(true)->select('*')->from($db->quoteName('#__webgbooking_bookings'))->where($db->quoteName('id') . ' = ' . (int) $id))->loadObject() : null;
        if (!$row) {
            return ['status' => 'missing'];
        }
        $loc = (int) ($row->location_id ?? 0);
        if ($scope === null || !StaffScope::allows($scope, (int) ($row->operator_id ?? 0), $loc > 0 ? $loc : null)) {
            return ['status' => 'forbidden', 'message' => Text::_('JERROR_ALERTNOAUTHOR')];
        }
        $was = $this->candOfRow($db, $row);
        // a role on some operators only moves among them; a role on a place too sees the others, whose times are then kept to that place
        $ops = array_filter($this->operatorsFor($row), static fn(int $o): bool => $o === (int) $was['id'] || StaffScope::allowsOperator($scope, $o) || !empty($scope['locations']), ARRAY_FILTER_USE_KEY);
        $op  = $operator > 0 ? $operator : (int) $was['id'];
        if (!\in_array((string) $row->status, ['pending', 'confirmed'], true) || !preg_match('/^\d{4}-\d{2}-\d{2}$/', $from) || !checkdate((int) substr($from, 5, 2), (int) substr($from, 8, 2), (int) substr($from, 0, 4))
            || ($op !== (int) $was['id'] && !isset($ops[$op]))) {
            return ['status' => 'invalid', 'message' => Text::_('PLG_SYSTEM_WEBGBOOKING_BOOK_ERR')];
        }
        try {
            $tz    = new \DateTimeZone($this->siteTz());
            $now   = (new \DateTime('now', $tz))->getTimestamp();
            $first = new \DateTimeImmutable(max($from, (new \DateTime('now', $tz))->format('Y-m-d')) . ' 00:00:00', $tz);
            $end   = (new \DateTimeImmutable($from . ' 00:00:00', $tz))->modify('+' . max(1, min(31, $days)) . ' days');
            if ($op !== (int) $was['id']) {
                $row->operator_id = $op;
            }
            $cand = $this->candOfRow($db, $row);
            $out  = [];
            if ($first < $end) {
                $rb = $this->rowBusy($row, $first->format('Y-m-d'), $end->format('Y-m-d'), $tz, $this->ownBusy($row, $was, $cand, $tz));
                if ($rb === null) {
                    return ['status' => 'error', 'message' => Text::_('PLG_SYSTEM_WEBGBOOKING_CAL_UNAVAILABLE')];
                }
                $cfg = $this->slotConfig($this->eventFromRow($row));
                // the place follows the operator, unless the booking holds a resource (it stays where that is)
                $follow = (int) ($row->resource_id ?? 0) <= 0 && $op > 0 && Planner::hasColumn($db, 'location_id');
                for ($d = $first; $d < $end; $d = $d->modify('+1 day')) {
                    $day   = $d->format('Y-m-d');
                    $times = $this->freeTimes($day, $tz, $now, $cfg, $rb['cand'], $rb['res'], $rb['busy'], (int) $row->id);
                    if (!StaffScope::allowsOperator($scope, $op)) {
                        $times = array_filter($times, static function (string $t) use ($follow, $db, $op, $day, $loc, $scope): bool {
                            $l = $follow ? Planner::locationFor($db, $op, null, $day, (int) substr($t, 0, 2) * 60 + (int) substr($t, 3, 2)) : $loc;

                            return StaffScope::allows($scope, $op, $l > 0 ? $l : null);
                        });
                    }
                    if ($day === (string) $row->booking_date) {
                        $own   = (string) $row->booking_time;
                        $times = array_diff($times, [$own]);
                        if ($op !== (int) $was['id'] && $this->freeFor($day, $own, $tz, $now, self::sameTime($cfg), $rb['cand'], $rb['res'], $rb['busy'], (int) $row->id)
                            && (StaffScope::allowsOperator($scope, $op) || StaffScope::allows($scope, $op, $follow ? Planner::locationFor($db, $op, null, $day, (int) substr($own, 0, 2) * 60 + (int) substr($own, 3, 2)) : $loc))) {
                            $times[] = $own;
                            sort($times);
                        }
                    }
                    if ($times) {
                        $out[$day] = array_values($times);
                    }
                }
            }
        } catch (\Throwable $e) {
            return ['status' => 'error', 'message' => Text::_('PLG_SYSTEM_WEBGBOOKING_BOOK_ERR')];
        }

        return ['status' => 'ok', 'days' => $out, 'operators' => $ops, 'operator' => $op];
    }

    /** What the staff may correct on a booking, and how long it may be. */
    private const EDITABLE = ['customer_name' => 190, 'customer_email' => 190, 'customer_phone' => 60, 'guest_email' => 190, 'notes' => 2000, 'internal_notes' => 2000];

    /** A mark of the data of a booking as they were shown: if it is not the same when they are saved, somebody else changed them meanwhile. */
    public static function bookingMark(object $row): string
    {
        return substr(hash('sha256', (string) json_encode(array_map(static fn(string $k): string => (string) ($row->$k ?? ''), array_keys(self::EDITABLE)))), 0, 16);
    }

    /** How many times in 24 hours the staff may send the confirmation of one booking. */
    public const RESEND_MAX = 3;

    /**
     * Takes one of the RESEND_MAX places of the last 24 hours, before anything is written or sent. The row is written only if nobody took a place
     * meanwhile, so two requests together never share one.
     *
     * @return  array{status:string,message:string}|null  null = taken
     */
    private function claimResend(DatabaseInterface $db, object $row, string $say = 'RESEND_LIMIT'): ?array
    {
        if (!property_exists($row, 'resends')) {
            return null;   // the column is not there (its migration failed): the confirmation goes out as before
        }
        $now  = time();
        $sent = array_values(array_filter(array_map('intval', explode(',', (string) $row->resends)), static fn(int $t): bool => $t > $now - 86400));
        if (\count($sent) >= self::RESEND_MAX) {
            $again = (new \DateTime('@' . (min($sent) + 86400)))->setTimezone(new \DateTimeZone($this->siteTz()));

            return ['status' => 'limit', 'message' => Text::sprintf('PLG_SYSTEM_WEBGBOOKING_' . $say, self::RESEND_MAX, $again->format('d-m-Y'), $again->format('H:i'))];
        }
        try {
            $new = implode(',', [...$sent, $now]);
            if (!$this->swapResends($db, (int) $row->id, $row->resends === null ? null : (string) $row->resends, $new)) {
                return ['status' => 'changed', 'message' => Text::_('PLG_SYSTEM_WEBGBOOKING_EDIT_CHANGED')];
            }
            $row->resends = $new;
        } catch (\Throwable $e) {
            return ['status' => 'error', 'message' => Text::_('PLG_SYSTEM_WEBGBOOKING_BOOK_ERR')];
        }

        return null;
    }

    /** Gives the place back: the confirmation did not go out. */
    private function releaseResend(DatabaseInterface $db, object $row, string $before): void
    {
        try {
            if (property_exists($row, 'resends')) {
                $this->swapResends($db, (int) $row->id, (string) $row->resends, $before);
            }
        } catch (\Throwable $e) {
            // one place less until tomorrow, nothing else
        }
    }

    /** Writes $new only where $old still is. */
    private function swapResends(DatabaseInterface $db, int $id, ?string $old, string $new): bool
    {
        $col   = $db->quoteName('resends');
        $query = $db->getQuery(true)->update($db->quoteName('#__webgbooking_bookings'))->set($col . ' = ' . $db->quote($new))
            ->where($db->quoteName('id') . ' = ' . $id)->where($old === null ? $col . ' IS NULL' : $col . ' = ' . $db->quote($old));
        $db->setQuery($query)->execute();

        return $db->getAffectedRows() === 1;
    }

    /**
     * The staff corrects the data of who booked, the notes of the customer or its own. Only the fields given are touched. The Google event and the Sheet
     * follow, without a mail from Google; the confirmation goes out again, with the right data, only if $resend.
     *
     * @param   array<string,string>  $in     the fields of EDITABLE to write
     * @param   array|null            $scope  the scope of the roles at level edit (StaffScope), never omitted
     * @param   string                $mark   bookingMark() of the data that were on the screen, '' = do not compare
     * @return  array{status:string,message?:string,mail?:bool}  status: ok | same | missing | invalid | limit | changed | forbidden | error; mail only when it was asked for
     */
    public function adminEditBooking(int $id, array $in, ?array $scope, string $mark = '', bool $resend = false): array
    {
        $lang = $this->keepLanguage();
        $db  = Factory::getContainer()->get(DatabaseInterface::class);
        $row = $id > 0 ? $db->setQuery($db->getQuery(true)->select('*')->from($db->quoteName('#__webgbooking_bookings'))->where($db->quoteName('id') . ' = ' . (int) $id))->loadObject() : null;
        if (!$row) {
            return ['status' => 'missing'];
        }
        if ($scope === null || !StaffScope::allows($scope, (int) ($row->operator_id ?? 0), (int) ($row->location_id ?? 0) > 0 ? (int) $row->location_id : null)) {
            return ['status' => 'forbidden', 'message' => Text::_('JERROR_ALERTNOAUTHOR')];
        }
        if ($mark !== '' && !hash_equals(self::bookingMark($row), $mark)) {
            return ['status' => 'changed', 'message' => Text::_('PLG_SYSTEM_WEBGBOOKING_EDIT_CHANGED')];
        }
        $bad     = static fn(string $m): array => ['status' => 'invalid', 'message' => Text::_($m)];
        $changes = [];
        foreach (self::EDITABLE as $k => $max) {
            if (!isset($in[$k]) || !\is_string($in[$k]) || !property_exists($row, $k)) {
                continue;
            }
            $v = strip_tags($in[$k]);
            // one-line fields: no control character at all, so no line break can reach a mail header
            $v = str_ends_with($k, 'notes') ? str_replace("\r\n", "\n", $v) : (string) preg_replace('/[[:cntrl:]]/', '', $v);
            $v = mb_substr(trim($v), 0, $max);
            if ($v !== str_replace("\r\n", "\n", trim((string) $row->$k))) {
                $changes[$k] = $v;
            }
        }
        // only what changes is judged: a booking of long ago, taken with other rules, can still have its note
        if (isset($changes['customer_name']) && $changes['customer_name'] === '') {
            return $bad('PLG_SYSTEM_WEBGBOOKING_EDIT_NAME');
        }
        if ((($changes['customer_email'] ?? '') !== '' && !filter_var($changes['customer_email'], FILTER_VALIDATE_EMAIL)) || (($changes['guest_email'] ?? '') !== '' && !filter_var($changes['guest_email'], FILTER_VALIDATE_EMAIL))) {
            return $bad('PLG_SYSTEM_WEBGBOOKING_EDIT_EMAIL');
        }
        if (isset($changes['customer_phone']) && ($changes['customer_phone'] !== '' || $this->rowLocation($row) === 'phone') && !self::phoneOk($changes['customer_phone'])) {
            return $bad('PLG_SYSTEM_WEBGBOOKING_PHONE_REQUIRED');
        }
        $mailTo = $changes['customer_email'] ?? trim((string) $row->customer_email);
        if ($mailTo === '' && (isset($changes['customer_email']) || isset($changes['customer_phone']))
            && ((string) $row->status === 'awaiting_payment' || !self::phoneOk($changes['customer_phone'] ?? (string) $row->customer_phone))) {
            return $bad('PLG_SYSTEM_WEBGBOOKING_CONTACT_NEEDED');
        }
        $live   = \in_array((string) $row->status, ['pending', 'confirmed'], true);
        $resend = $resend && $live;
        if ($resend && $mailTo === '') {
            return $bad('PLG_SYSTEM_WEBGBOOKING_RESEND_NOMAIL');
        }
        if (!$changes && !$resend) {
            return ['status' => 'same'];
        }
        $before = (string) ($row->resends ?? '');
        if ($resend && ($refused = $this->claimResend($db, $row)) !== null) {
            return $refused;
        }
        try {
            if ($changes) {
                // another address: the link to move or cancel, sent to the wrong one, stops working. Not while he is paying: nothing was
                // sent yet, and the way back from the payment finds the booking by this very token
                if (isset($changes['customer_email']) && (string) $row->status !== 'awaiting_payment' && mb_strtolower($changes['customer_email']) !== mb_strtolower(trim((string) $row->customer_email))) {
                    $told                    = $changes['customer_email'] === '' ? null : false;   // no address left: nobody to tell
                    $row->manage_token = bin2hex(random_bytes(16));
                    $changes['manage_token'] = $row->manage_token;
                }
                $write = (object) ($changes + ['id' => (int) $row->id, 'updated' => Factory::getDate()->toSql()]);
                $db->updateObject('#__webgbooking_bookings', $write, 'id');
                foreach ($changes as $k => $v) {
                    $row->$k = $v;
                }
                $fields = array_values(array_diff(array_keys($changes), ['internal_notes', 'manage_token']));
                if (isset($changes['internal_notes'])) {
                    ActivityLog::noted($row);
                }
                if ($fields) {
                    ActivityLog::edited($row, $fields);
                }
            }
        } catch (\Throwable $e) {
            if ($resend) {
                $this->releaseResend($db, $row, $before);
            }

            return ['status' => 'error', 'message' => Text::_('PLG_SYSTEM_WEBGBOOKING_BOOK_ERR')];
        }
        $mail = null;
        try {
            $this->useSiteLanguage();
            if (!empty($fields)) {
                if ($live && !empty($row->google_event_id)) {
                    $this->patchGoogleEvent($row, ['summary' => $this->gcalSummary($row)] + (array_intersect(['customer_email', 'guest_email'], $fields) ? ['attendees' => self::gcalAttendees($row)] : []), 'none');
                }
                $this->sheetSync((int) $row->id);
            }
            if ($resend) {
                $cc = json_decode((string) ($row->cust_cfg ?? ''), true);
                $cc = \is_array($cc) ? $cc : [];
                $row->_custOn         = true;
                $row->emailSubjectTpl = (string) ($cc['subject'] ?? '');
                $row->emailBodyTpl    = (string) ($cc['body'] ?? '');
                $mail = $this->notify($row, false, 'customer');
            }
        } catch (\Throwable $e) {
            $mail = $resend ? false : null;
        }
        if ($resend) {
            // the ones that did not go out are not counted: the staff may try again
            $mail ? ActivityLog::resent($row) : $this->releaseResend($db, $row, $before);
        }

        // told = false: the address is new and nothing was sent to it
        return ['status' => 'ok'] + ($mail === null ? (isset($told) && $live ? ['told' => $told] : []) : ['mail' => $mail]);
    }
}
