<?php

/**
 * @package     WebG Booking
 * @copyright   (C) 2026 Marco Galassi / WebG
 * @license     GNU General Public License version 2 or later; see LICENSE
 */

namespace WebG\Component\Webgbooking\Api\Controller;

\defined('_JEXEC') or die;

use Joomla\CMS\Access\Exception\NotAllowed;
use Joomla\CMS\Language\Text;
use WebG\Component\Webgbooking\Administrator\Model\BookingModel;
use WebG\Plugin\System\Webgbooking\Service\ActivityLog;
use WebG\Plugin\System\Webgbooking\Service\Attention;
use WebG\Plugin\System\Webgbooking\Service\People;
use WebG\Plugin\System\Webgbooking\Service\Place;
use WebG\Plugin\System\Webgbooking\Service\StaffScope;

/** The bookings: list, read, make, move, change of state. Nothing is ever deleted from here. */
class BookingsController extends ApiBase
{
    /** The data of who booked and the notes: the names of the web services, the columns the engine corrects. */
    private const DATA = ['name' => 'customer_name', 'email' => 'customer_email', 'phone' => 'customer_phone', 'guest_email' => 'guest_email', 'notes' => 'notes', 'internal_notes' => 'internal_notes'];

    /** The states a booking can be taken from and to; the ones of a payment under way belong to the engine. */
    private const LIVE = ['pending', 'confirmed', 'completed', 'no-show'];

    public function displayList(): void
    {
        $this->viewScope();
        // the list of the panel, with its permissions and its searches
        $m = $this->app->bootComponent('com_webgbooking')->getMVCFactory()->createModel('Bookings', 'Administrator', ['ignore_request' => true]);
        foreach (['from', 'to'] as $f) {
            $d = self::day($this->filter($f));
            if ($d === null) {
                $this->fail(400, Text::_('COM_WEBGBOOKING_API_ERR_DATE'));

                return;
            }
            $m->setState('filter.date_' . $f, $d);
        }
        $since = $this->filter('updated');
        if ($since !== '') {
            if (!preg_match('/^(\d{4}-\d{2}-\d{2})(?:T([01]\d|2[0-3]):([0-5]\d):([0-5]\d)Z)?$/', $since, $x) || !self::day($x[1])) {
                $this->fail(400, Text::_('COM_WEBGBOOKING_API_ERR_DATE'));

                return;
            }
            $m->setState('filter.updated', isset($x[2]) ? $x[1] . ' ' . $x[2] . ':' . $x[3] . ':' . $x[4] : $x[1] . ' 00:00:00');
        }
        foreach (['operator', 'service', 'place'] as $f) {
            $m->setState('filter.' . $f, $this->filter($f));
        }
        $m->setState('filter.search', mb_substr($this->filter('search'), 0, 100));
        // "attention" is the one of the panel: the bookings somebody has to look at
        $this->filter('status') === 'attention' ? $m->setState('filter.status', 'attention') : $m->setState('filter.statuses', $this->filters('status'));
        $m->setState('filter.origin', $this->filters('origin'));
        $m->setState('filter.payment', $this->filters('payment'));
        $list = $this->app->getInput()->get('list', [], 'array');
        $sort = \is_string($list['ordering'] ?? null) && $list['ordering'] !== '' ? $list['ordering'] : 'date';
        $by   = ['date' => 'booking_date', 'created' => 'created', 'id' => 'id', 'name' => 'customer_name', 'status' => 'status'][$sort] ?? null;
        $dir  = strtoupper(\is_string($list['direction'] ?? null) && $list['direction'] !== '' ? $list['direction'] : 'asc');
        if ($by === null || !\in_array($dir, ['ASC', 'DESC'], true)) {
            $this->fail(400, Text::_('COM_WEBGBOOKING_API_ERR_ORDER'));

            return;
        }
        [$offset, $limit] = $this->page();
        $m->setState('list.ordering', $by);
        $m->setState('list.direction', $dir);
        $m->setState('list.limit', $limit);
        $m->setState('list.start', $offset);
        $total = (int) $m->getTotal();
        $rows  = $offset < $total ? ($m->getItems() ?: []) : []; // past the end there is nothing: the model would go back to the last page
        $this->many('bookings', array_map(fn(object $r): array => $this->show($r), $rows), $this->paged($total, $offset, $limit));
    }

    public function displayItem(): void
    {
        $this->viewScope();
        $row = $this->model()->getItem((int) $this->route('id'));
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

    /** The times this booking can be moved to: filter[from], filter[days] (31 at most) and, if wanted, filter[operator]. */
    public function slots(): void
    {
        $this->editScope();
        $id   = (int) $this->route('id');
        $from = self::day($this->filter('from'));
        if (!$from) {
            $this->fail(400, Text::_('COM_WEBGBOOKING_API_ERR_DATE'));

            return;
        }
        if (!$this->model()->getItem($id)) {
            $this->fail(404, Text::_('COM_WEBGBOOKING_API_ERR_NOTFOUND'));

            return;
        }
        $this->engine();
        $days = $this->filter('days') === '' ? 14 : (int) $this->filter('days');
        $r    = $this->model()->ask('adminMoveSlots', fn(object $e, array $scope): array => $e->adminMoveSlots($id, $from, $days, $scope, max(0, (int) $this->filter('operator'))));
        if (($r['status'] ?? '') !== 'ok') {
            $this->refuse($r);

            return;
        }
        $this->many('slots', array_map(static fn(string $d, array $t): array => ['id' => $d, 'date' => $d, 'times' => array_values($t)], array_keys($r['days']), array_values($r['days'])),
            ['operator' => (int) $r['operator'], 'operators' => array_map(static fn(int $k, string $v): array => ['id' => $k, 'title' => $v], array_keys($r['operators']), array_values($r['operators']))]);
    }

    /** Who did what to this booking, from the log of the actions of Joomla. */
    public function history(): void
    {
        $this->viewScope();
        $id = (int) $this->route('id');
        if (!$this->model()->getItem($id)) {
            $this->fail(404, Text::_('COM_WEBGBOOKING_API_ERR_NOTFOUND'));

            return;
        }
        $out = [];
        foreach (ActivityLog::history($id) as $i => $l) {
            $out[] = ['id' => $i + 1, 'what' => strtolower($l['key']), 'date' => $l['date'], 'text' => html_entity_decode(strip_tags($l['html']), ENT_QUOTES, 'UTF-8')];
        }
        $this->many('history', $out);
    }

    /** Who already booked: filter[search]. The same people the panel suggests while a name is typed. */
    public function people(): void
    {
        $scope = $this->viewScope();
        $db    = $this->db();
        $out   = [];
        $only  = StaffScope::condition($scope, $db->quoteName('operator_id'), $db->quoteName('location_id'));
        foreach (People::search($db, $only, mb_substr($this->filter('search'), 0, 100), ['id', 'booking_date', 'booking_time', 'customer_name', 'customer_email', 'customer_phone'], 20, true) as $p) {
            $r     = $p['rows'][0];
            $out[] = ['id' => (int) $r->id, 'name' => (string) $r->customer_name, 'email' => (string) $r->customer_email, 'phone' => (string) $r->customer_phone,
                'bookings' => \count($p['rows']), 'last' => (string) $r->booking_date, 'similar' => (bool) $p['near']];
        }
        $this->many('people', $out);
    }

    /** The counters at the top of the list of the panel, on what the user may see. */
    public function overview(): void
    {
        $this->viewScope();
        $m = $this->app->bootComponent('com_webgbooking')->getMVCFactory()->createModel('Bookings', 'Administrator', ['ignore_request' => true]);
        $this->one('overview', ['id' => 'now'] + (array) $m->getStats());
    }

    /** One thing at a time: a new day, time or operator; a new state; the data and the notes. */
    public function edit(): void
    {
        $scope = $this->editScope();
        $id    = (int) $this->route('id');
        $b     = $this->body();
        $row   = $this->model()->getItem($id);
        if (!$row) {
            $this->fail(404, Text::_('COM_WEBGBOOKING_API_ERR_NOTFOUND'));

            return;
        }
        if (!StaffScope::allows($scope, (int) ($row->operator_id ?? 0), (int) ($row->location_id ?? 0) ?: null)) {
            throw new NotAllowed(Text::_('JERROR_ALERTNOAUTHOR'), 403);
        }
        $move  = isset($b['date']) || isset($b['time']) || isset($b['operator']);
        $state = isset($b['status']);
        $data  = array_intersect_key($b ?? [], self::DATA);
        $again = ($b['resend'] ?? false) === true;
        if ((int) $move + (int) $state + (int) ($data || $again) !== 1) {
            $this->fail(400, Text::_('COM_WEBGBOOKING_API_ERR_ONE'));

            return;
        }
        if (isset($b['notify']) && !\is_bool($b['notify'])) {
            $this->fail(400, Text::_('COM_WEBGBOOKING_API_ERR_NOTIFY')); // "false" or 0 would be read as yes when cancelling

            return;
        }
        $notify = ($b['notify'] ?? false) === true;
        $meta   = [];
        if ($move) {
            if (!\is_string($b['date'] ?? '') || !\is_string($b['time'] ?? '') || !\is_int($b['operator'] ?? 0) || ($b['operator'] ?? 1) < 1) {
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
            $r    = $engine->adminRescheduleBooking($id, $date, $time, $notify, $scope, (int) ($b['operator'] ?? 0));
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
                $model = $this->model();
                if ($new === 'confirmed' && $notify && $row->status === 'pending') {
                    $r = $model->confirmAndNotify($id);
                    if (($r['status'] ?? '') === 'limit') {
                        $this->refuse($r);

                        return;
                    }
                    $done = ($r['status'] ?? '') === 'ok';
                } else {
                    $done = $model->setStatus([$id], $new, ($b['notify'] ?? true) !== false) > 0;
                }
                if (!$done) {
                    $this->fail(409, Text::_('COM_WEBGBOOKING_API_ERR_NOTDONE'));

                    return;
                }
                if ($new === 'cancelled') {
                    // what the panel says after a cancellation: a paid one has to be given back by hand
                    $meta = ['mail' => $model->cancelReport['mail_ok'] > 0, 'refund' => $model->cancelReport['refund'] > 0];
                }
            }
        } else {
            $in = [];
            foreach ($data as $k => $v) {
                if ($v !== null && !\is_scalar($v)) {
                    $this->fail(400, Text::_('COM_WEBGBOOKING_API_ERR_BODY'));

                    return;
                }
                $in[self::DATA[$k]] = (string) $v;
            }
            $this->engine();
            $r = $this->model()->ask('adminEditBooking', static fn(object $e, array $scope): array => $e->adminEditBooking($id, $in, $scope, '', $again));
            if (!\in_array($r['status'] ?? '', ['ok', 'same'], true)) {
                $this->refuse($r);

                return;
            }
            // mail: did the confirmation asked for go out; told false: the address is new and nothing was sent to it
            $meta = array_intersect_key($r, ['mail' => 1, 'told' => 1]);
        }
        $this->result($id, 200, $meta);
    }

    private function result(int $id, int $status, array $meta = []): void
    {
        $row = $this->model()->getItem($id);
        $row ? $this->one('bookings', $this->show($row, true), $status, $meta) : $this->fail(404, Text::_('COM_WEBGBOOKING_API_ERR_NOTFOUND'));
    }

    /** What the engine answered, as a status of HTTP. */
    private function refuse(array $r): void
    {
        $status = ['invalid' => 400, 'forbidden' => 403, 'missing' => 404, 'taken' => 409, 'changed' => 409, 'limit' => 429][$r['status'] ?? ''] ?? 503;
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
            'updated'        => (string) ($r->updated ?? '') ?: (string) $r->created,
            'attention'      => strtolower((string) (Attention::explain($r)['code'] ?? '')),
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
            $out += ['guest_email' => (string) ($r->guest_email ?? ''), 'notes' => (string) ($r->notes ?? ''), 'internal_notes' => (string) ($r->internal_notes ?? ''), 'cancel_reason' => (string) ($r->cancel_reason ?? ''), 'answers' => $answers];
        }

        return $out;
    }
}
