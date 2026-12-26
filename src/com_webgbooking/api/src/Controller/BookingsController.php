<?php

/**
 * @package     WebG Booking
 * @copyright   (C) 2026 Marco Galassi / WebG
 * @license     GNU General Public License version 2 or later; see LICENSE
 */

namespace WebG\Component\Webgbooking\Api\Controller;

\defined('_JEXEC') or die;

use Joomla\CMS\Access\Exception\NotAllowed;
use Joomla\CMS\Factory;
use Joomla\CMS\Language\Text;
use Joomla\Database\ParameterType;
use WebG\Component\Webgbooking\Administrator\Model\BookingModel;
use WebG\Plugin\System\Webgbooking\Service\ActivityLog;
use WebG\Plugin\System\Webgbooking\Service\Place;
use WebG\Plugin\System\Webgbooking\Service\StaffScope;

/** The bookings: list, read, make, move, change of state. Nothing is ever deleted from here. */
class BookingsController extends ApiBase
{
    private const T = '#__webgbooking_bookings';

    /** The states a booking can be taken from and to; the ones of a payment under way belong to the engine. */
    private const LIVE = ['pending', 'confirmed', 'completed', 'no-show'];

    public function displayList(): void
    {
        $scope = $this->viewScope();
        $db    = $this->db();
        $q     = $db->getQuery(true)->from($db->quoteName(self::T));
        foreach (['from' => '>=', 'to' => '<='] as $f => $op) {
            $d = self::day($this->filter($f));
            if ($d === null) {
                $this->fail(400, Text::_('COM_WEBGBOOKING_API_ERR_DATE'));

                return;
            }
            if ($d !== '') {
                $q->where($db->quoteName('booking_date') . ' ' . $op . ' ' . $db->quote($d));
            }
        }
        foreach (['operator' => 'operator_id', 'service' => 'service_id', 'place' => 'location_id'] as $f => $col) {
            if ($this->filter($f) !== '') {
                $q->where($db->quoteName($col) . ' = ' . (int) $this->filter($f));
            }
        }
        if ($this->filter('status') !== '') {
            $q->whereIn($db->quoteName('status'), array_map('trim', explode(',', $this->filter('status'))), ParameterType::STRING);
        }
        if ($this->filter('search') !== '') {
            $like = $db->quote('%' . $db->escape(mb_substr($this->filter('search'), 0, 100), true) . '%', false);
            $q->where('(' . implode(' OR ', array_map(static fn(string $c): string => $db->quoteName($c) . ' LIKE ' . $like, ['customer_name', 'customer_email', 'customer_phone'])) . ')');
        }
        $only = StaffScope::condition($scope, $db->quoteName('operator_id'), $db->quoteName('location_id'));
        if ($only !== null) {
            $q->where($only);
        }
        $page   = $this->app->getInput()->get('page', [], 'array');
        $limit  = max(1, min(self::MAX, (int) ($page['limit'] ?? 50)));
        $offset = max(0, (int) ($page['offset'] ?? 0));
        $total  = (int) $db->setQuery((clone $q)->select('COUNT(*)'))->loadResult();
        $rows   = $db->setQuery($q->select('*')->order($db->quoteName('booking_date') . ', ' . $db->quoteName('booking_time') . ', ' . $db->quoteName('id')), $offset, $limit)->loadObjectList() ?: [];
        $this->many('bookings', array_map(fn(object $r): array => $this->show($r), $rows), ['total' => $total, 'offset' => $offset, 'limit' => $limit]);
    }

    public function displayItem(): void
    {
        $this->viewScope();
        $row = $this->model()->getItem($this->app->getInput()->getInt('id', 0));
        $row ? $this->one('bookings', $this->show($row, true)) : $this->fail(404, Text::_('COM_WEBGBOOKING_API_ERR_NOTFOUND'));
    }

    public function add(): void
    {
        $scope = $this->editScope();
        if (!$this->app->getIdentity()->authorise('core.create', 'com_webgbooking')) {
            throw new NotAllowed(Text::_('JERROR_ALERTNOAUTHOR'), 403);
        }
        $b      = $this->body();
        $engine = $this->engine();
        if ($b === null || $engine === null) {
            $this->fail($b === null ? 400 : 503, Text::_($b === null ? 'COM_WEBGBOOKING_API_ERR_BODY' : 'COM_WEBGBOOKING_API_ERR_ENGINE'));

            return;
        }
        $s = static fn(string $k): string => \is_scalar($b[$k] ?? null) ? (string) $b[$k] : '';
        $r = $engine->adminCreateBooking([
            'service' => (int) $s('service'), 'operator' => (int) $s('operator'), 'date' => $s('date'), 'time' => $s('time'), 'way' => $s('way'),
            'name' => $s('name'), 'email' => $s('email'), 'phone' => $s('phone'), 'notes' => $s('notes'), 'internal' => $s('internal_notes'), 'location' => $s('location'),
            'notify' => ($b['notify'] ?? false) === true, 'scope' => $scope,
        ]);
        if (($r['status'] ?? '') !== 'ok') {
            $this->refuse($r);

            return;
        }
        $this->result((int) $r['id'], 201);
    }

    /** One thing at a time: a new day and time, a new state, or the note of the staff. */
    public function edit(): void
    {
        $scope = $this->editScope();
        $id    = $this->app->getInput()->getInt('id', 0);
        $b     = $this->body();
        $row   = $this->model()->getItem($id);
        if (!$row) {
            $this->fail(404, Text::_('COM_WEBGBOOKING_API_ERR_NOTFOUND'));

            return;
        }
        if (!StaffScope::allows($scope, (int) ($row->operator_id ?? 0), (int) ($row->location_id ?? 0) ?: null)) {
            throw new NotAllowed(Text::_('JERROR_ALERTNOAUTHOR'), 403);
        }
        $move  = isset($b['date']) || isset($b['time']);
        $state = isset($b['status']);
        $note  = \is_array($b) && \array_key_exists('internal_notes', $b);
        if ((int) $move + (int) $state + (int) $note !== 1) {
            $this->fail(400, Text::_('COM_WEBGBOOKING_API_ERR_ONE'));

            return;
        }
        if (isset($b['notify']) && !\is_bool($b['notify'])) {
            $this->fail(400, Text::_('COM_WEBGBOOKING_API_ERR_NOTIFY')); // "false" or 0 would be read as yes when cancelling

            return;
        }
        $notify = ($b['notify'] ?? false) === true;
        if ($move) {
            if (!\is_string($b['date'] ?? '') || !\is_string($b['time'] ?? '')) {
                $this->fail(400, Text::_('COM_WEBGBOOKING_API_ERR_DATE'));

                return;
            }
            $engine = $this->engine();
            if ($engine === null) {
                $this->fail(503, Text::_('COM_WEBGBOOKING_API_ERR_ENGINE'));

                return;
            }
            $date = $b['date'] ?? (string) $row->booking_date;
            $time = $b['time'] ?? (string) $row->booking_time;
            $r    = $engine->adminRescheduleBooking($id, $date, $time, $notify, $scope);
            if (!\in_array($r['status'] ?? '', ['ok', 'same'], true)) {
                $this->refuse($r);

                return;
            }
        } elseif ($state) {
            $new = \is_string($b['status']) ? $b['status'] : '';
            if (!\in_array($new, [...self::LIVE, 'cancelled'], true)) {
                $this->fail(400, Text::_('COM_WEBGBOOKING_API_ERR_STATUS'));

                return;
            }
            if ($new !== (string) $row->status) {
                if (!\in_array((string) $row->status, self::LIVE, true)) {
                    $this->fail(409, Text::_('COM_WEBGBOOKING_API_ERR_CLOSED'));

                    return;
                }
                $this->engine();
                $done = $new === 'confirmed' && $notify && $row->status === 'pending'
                    ? ($this->model()->confirmAndNotify($id)['status'] ?? '') === 'ok'
                    : $this->model()->setStatus([$id], $new, ($b['notify'] ?? true) !== false) > 0;
                if (!$done) {
                    $this->fail(409, Text::_('COM_WEBGBOOKING_API_ERR_NOTDONE'));

                    return;
                }
            }
        } else {
            $db   = $this->db();
            $text = \is_scalar($b['internal_notes']) ? mb_substr(trim(strip_tags((string) $b['internal_notes'])), 0, 2000) : '';
            $db->setQuery($db->getQuery(true)->update($db->quoteName(self::T))->set($db->quoteName('internal_notes') . ' = :n')->set($db->quoteName('updated') . ' = ' . $db->quote(Factory::getDate()->toSql()))
                ->where($db->quoteName('id') . ' = :id')->bind(':n', $text)->bind(':id', $id, ParameterType::INTEGER))->execute();
            if ($text !== (string) ($row->internal_notes ?? '')) {
                ActivityLog::noted($row);
            }
        }
        $this->result($id, 200);
    }

    private function result(int $id, int $status): void
    {
        $row = $this->model()->getItem($id);
        $row ? $this->one('bookings', $this->show($row, true), $status) : $this->fail(404, Text::_('COM_WEBGBOOKING_API_ERR_NOTFOUND'));
    }

    /** What the engine answered, as a status of HTTP. */
    private function refuse(array $r): void
    {
        $status = ['invalid' => 400, 'forbidden' => 403, 'missing' => 404, 'taken' => 409][$r['status'] ?? ''] ?? 503;
        $this->fail($status, (string) ($r['message'] ?? '') ?: Text::_('COM_WEBGBOOKING_API_ERR_NOTDONE'));
    }

    private function model(): BookingModel
    {
        return $this->app->bootComponent('com_webgbooking')->getMVCFactory()->createModel('Booking', 'Administrator', ['ignore_request' => true]);
    }

    /**
     * What is told of a booking: a list written here, never "all the columns" (the row has tokens, payment references and settings nobody asked for).
     * With personal=0 whoever booked is not named at all: for the reports and the tools that do not need to know.
     */
    private function show(object $r, bool $full = false): array
    {
        $out = [
            'id'             => (int) $r->id,
            'date'           => (string) $r->booking_date,
            'time'           => (string) $r->booking_time,
            'duration'       => (int) ($r->duration_min ?? 0),
            'status'         => (string) $r->status,
            'service_id'     => (int) ($r->service_id ?? 0),
            'service'        => (string) ($r->event_name ?? ''),
            'operator_id'    => (int) ($r->operator_id ?? 0),
            'place_id'       => (int) ($r->location_id ?? 0),
            'location'       => Place::kind($r),
            'where'          => Place::kind($r) === 'place' ? Place::addressFor($r) : '',
            'origin'         => (string) ($r->origin ?? ''),
            'payment_status' => (string) ($r->payment_status ?? ''),
            'amount'         => ($r->amount_cents ?? null) !== null ? round((int) $r->amount_cents / 100, 2) : null,
            'currency'       => (string) ($r->currency ?? ''),
            'created'        => (string) $r->created,
        ];
        if ($this->app->getInput()->getInt('personal', 1) === 0) {
            return $out;
        }
        $out += ['name' => (string) $r->customer_name, 'email' => (string) $r->customer_email, 'phone' => (string) $r->customer_phone];
        if ($full) {
            $answers = [];
            foreach (json_decode((string) ($r->custom_data ?? ''), true) ?: [] as $a) {
                if (isset($a['l'])) {
                    $answers[] = ['question' => (string) $a['l'], 'answer' => (string) ($a['v'] ?? '')];
                }
            }
            $out += ['notes' => (string) ($r->notes ?? ''), 'internal_notes' => (string) ($r->internal_notes ?? ''), 'answers' => $answers];
        }

        return $out;
    }
}
