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
use Joomla\Component\Actionlogs\Administrator\Helper\ActionlogsHelper;
use WebG\Plugin\System\Webgbooking\Availability\Planner;
use WebG\Plugin\System\Webgbooking\Service\ActivityLog;
use WebG\Plugin\System\Webgbooking\Service\Monitor;

/** Is it all running? For who administers the component; the log of the actions for who may read it in Joomla. */
class MonitorController extends ApiBase
{
    private const LOCK = 'webgbooking_retry';

    private const RANGES = ['today', 'past_week', 'past_1month', 'past_3month', 'past_6month', 'past_year'];

    public function status(): void
    {
        $this->allow('core.admin');
        $this->engine();
        $this->one('status', ['id' => 'now'] + Monitor::status($this->db(), $this->app));
    }

    /** What is waiting is sent again now, as the scheduled task does: same function, same waits between a try and the next. */
    public function retry(): void
    {
        $this->allow('core.admin');
        $engine = $this->engine();
        if ($engine === null) {
            $this->fail(503, Text::_('COM_WEBGBOOKING_API_ERR_ENGINE'));

            return;
        }
        // two requests together must not send the same thing twice
        if (!Planner::acquire($this->db(), [self::LOCK], 0)) {
            $this->fail(409, Text::_('COM_WEBGBOOKING_API_ERR_BUSY'));

            return;
        }
        try {
            $done = $engine->retryEffects(10);
        } finally {
            Planner::release($this->db(), [self::LOCK]);
        }
        ActivityLog::structure('RETRIED', 0, (string) $done);
        $this->one('queue', ['id' => 'now', 'done' => $done] + Monitor::queue($this->db()));
    }

    /** The log of the actions of Joomla, only the lines of WebG Booking. The permission is the one of its page: super users. */
    public function activity(): void
    {
        if (!$this->app->getIdentity()->authorise('core.admin')) {
            throw new NotAllowed(Text::_('JERROR_ALERTNOAUTHOR'), 403);
        }
        $range = $this->filter('range');
        if ($range !== '' && !\in_array($range, self::RANGES, true)) {
            $this->fail(400, Text::sprintf('COM_WEBGBOOKING_API_ERR_VALUE', 'filter[range]'));

            return;
        }
        [$offset, $limit] = $this->page();
        $m = $this->app->bootComponent('com_actionlogs')->getMVCFactory()->createModel('Actionlogs', 'Administrator', ['ignore_request' => true]);
        $m->setState('filter.extension', 'com_webgbooking');
        $m->setState('filter.dateRange', $range);
        $m->setState('filter.user', (int) $this->filter('user'));
        $m->setState('list.limit', $limit);
        $m->setState('list.start', $offset);
        $total = (int) $m->getTotal();
        $this->app->getLanguage()->load('com_webgbooking', JPATH_ADMINISTRATOR);
        $this->many('activity', array_map(static fn(object $r): array => [
            'id'         => (int) $r->id,
            'date'       => (string) $r->log_date,
            'user_id'    => (int) $r->user_id,
            'user'       => (string) ($r->name ?? ''),
            'what'       => strtolower((string) preg_replace('/^COM_WEBGBOOKING_LOG_/', '', (string) $r->message_language_key)),
            'booking_id' => $r->extension === ActivityLog::CONTEXT ? (int) $r->item_id : null,
            'via'        => str_contains((string) $r->message, 'LOG_VIA_API') ? 'api' : 'site',
            'text'       => html_entity_decode(strip_tags(ActionlogsHelper::getHumanReadableLogMessage($r, false)), ENT_QUOTES, 'UTF-8'),
        ], $offset < $total ? ($m->getItems() ?: []) : []), $this->paged($total, $offset, $limit));
    }
}
