<?php

/**
 * @package     WebG Booking
 * @copyright   (C) 2026 Marco Galassi / WebG
 * @license     GNU General Public License version 2 or later; see LICENSE
 */

namespace WebG\Component\Webgbooking\Api\Controller;

\defined('_JEXEC') or die;

use Joomla\CMS\Language\Text;
use Joomla\Database\ParameterType;
use WebG\Plugin\System\Webgbooking\Service\StaffScope;

/** The numbers of a period, by day, weekday (0 = Sunday), hour, month, service, operator, place, state, origin or way of meeting. Never a name. */
class ReportController extends ApiBase
{
    public function display($cachable = false, $urlparams = [])
    {
        $scope = $this->viewScope();
        $db    = $this->db();
        $n     = $db->quoteName(...);
        $by    = $this->filter('by') ?: 'month';
        $keys  = [
            'day'      => $n('booking_date'),
            'weekday'  => 'DAYOFWEEK(' . $n('booking_date') . ') - 1',
            'hour'     => 'LEFT(' . $n('booking_time') . ', 2)',
            'month'    => 'DATE_FORMAT(' . $n('booking_date') . ", '%Y-%m')",
            'service'  => 'COALESCE(' . $n('service_id') . ', 0)',
            'operator' => 'COALESCE(' . $n('operator_id') . ', 0)',
            'place'    => 'COALESCE(' . $n('location_id') . ', 0)',
            'status'   => $n('status'),
            'origin'   => 'COALESCE(' . $n('origin') . ", '')",
            'way'      => 'CASE WHEN ' . $n('location') . " IN ('phone', 'place') THEN " . $n('location') . " ELSE 'meet' END",
        ];
        [$from, $to] = [self::day($this->filter('from')), self::day($this->filter('to'))];
        if (!isset($keys[$by]) || !$from || !$to || $from > $to || (new \DateTimeImmutable($from))->diff(new \DateTimeImmutable($to))->days > 1100) {
            $this->fail(400, Text::_('COM_WEBGBOOKING_API_ERR_REPORT'));

            return $this;
        }
        $q = $db->getQuery(true)
            ->select([$keys[$by] . ' AS k', $n('status'), 'COUNT(*) AS n', 'SUM(COALESCE(' . $n('duration_min') . ', 0)) AS minutes',
                'CASE WHEN ' . $n('payment_status') . " = 'paid' THEN COALESCE(" . $n('currency') . ", '') ELSE '' END AS cur",
                'SUM(CASE WHEN ' . $n('payment_status') . " = 'paid' THEN COALESCE(" . $n('amount_cents') . ', 0) ELSE 0 END) AS cents'])
            ->from($n('#__webgbooking_bookings'))
            ->where($n('booking_date') . ' >= ' . $db->quote($from))->where($n('booking_date') . ' <= ' . $db->quote($to))
            ->where($n('status') . " NOT IN ('expired', 'awaiting_payment')")
            ->group(['k', $n('status'), 'cur'])->order('k');
        foreach (['service' => 'service_id', 'operator' => 'operator_id', 'place' => 'location_id'] as $f => $col) {
            if ($this->filter($f) !== '') {
                $q->where($n($col) . ' = ' . (int) $this->filter($f));
            }
        }
        foreach (['status' => 'status', 'origin' => 'origin'] as $f => $col) {
            if ($values = $this->filters($f)) {
                $q->whereIn($n($col), $values, ParameterType::STRING);
            }
        }
        $only = StaffScope::condition($scope, $n('operator_id'), $n('location_id'));
        if ($only !== null) {
            $q->where($only);
        }
        $out = [];
        foreach ($db->setQuery($q)->loadObjectList() ?: [] as $r) {
            $k = (string) $r->k;
            $out[$k] ??= ['id' => $k === '' ? '-' : $k, 'title' => $k, 'total' => 0, 'pending' => 0, 'confirmed' => 0, 'completed' => 0, 'no_show' => 0, 'cancelled' => 0, 'needs_review' => 0, 'minutes' => 0, 'paid' => []];
            $out[$k]['total'] += (int) $r->n;
            $st = str_replace('-', '_', (string) $r->status);
            if (isset($out[$k][$st])) {
                $out[$k][$st] += (int) $r->n;
            }
            if ($st !== 'cancelled') {
                $out[$k]['minutes'] += (int) $r->minutes;
            }
            if ($r->cur !== '' && (int) $r->cents > 0) {
                $out[$k]['paid'][$r->cur] = round(($out[$k]['paid'][$r->cur] ?? 0) + (int) $r->cents / 100, 2);
            }
        }
        foreach ($out as $k => $r) {
            // absences on the appointments whose outcome is known, cancellations on all; null = nothing to divide by
            $met                     = $r['completed'] + $r['no_show'];
            $out[$k]['absence_rate'] = $met > 0 ? round($r['no_show'] / $met, 4) : null;
            $out[$k]['cancel_rate']  = round($r['cancelled'] / $r['total'], 4);
        }
        $table = ['service' => '#__webgbooking_eventtypes', 'operator' => '#__webgbooking_operators', 'place' => '#__webgbooking_locations'][$by] ?? null;
        if ($table !== null && $out) {
            $titles = $db->setQuery($db->getQuery(true)->select($n(['id', 'title']))->from($n($table)))->loadAssocList('id', 'title');
            foreach ($out as $k => $_) {
                $out[$k]['title'] = (string) ($titles[(int) $k] ?? '');
            }
        }
        $this->many('report', array_values($out), ['by' => $by, 'from' => $from, 'to' => $to, 'total' => array_sum(array_column($out, 'total'))]);

        return $this;
    }
}
