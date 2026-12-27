<?php

/**
 * @package     plg_task_webgbookingreminders
 * @author      Marco Galassi (WebG)
 * @copyright   (C) 2026 Marco Galassi / WebG
 * @license     GNU General Public License version 2 or later
 *
 * Task Scheduler routine that sends the WebG Booking appointment reminders. The logic itself lives in the
 * booking system plugin (runReminders); this plugin only gives it a slot in Joomla's Scheduled Tasks, which
 * run from the lazy scheduler (site traffic) or from a system cron, whichever the site uses.
 * A second routine gives the packages a turn every minute: its row is created only by a package that needs it.
 */

namespace WebG\Plugin\Task\Webgbookingreminders\Extension;

\defined('_JEXEC') or die;

use Joomla\CMS\Factory;
use Joomla\CMS\Language\Text;
use Joomla\CMS\Plugin\CMSPlugin;
use Joomla\CMS\Plugin\PluginHelper;
use Joomla\Component\Scheduler\Administrator\Event\ExecuteTaskEvent;
use Joomla\Component\Scheduler\Administrator\Task\Status as TaskStatus;
use Joomla\Component\Scheduler\Administrator\Traits\TaskPluginTrait;
use Joomla\Event\SubscriberInterface;

final class Webgbookingreminders extends CMSPlugin implements SubscriberInterface
{
    use TaskPluginTrait;

    /** Routine id: it is the `type` of the scheduled task row. */
    public const ROUTINE = 'plg_task_webgbooking_reminders';

    /** The turn of the packages, every minute. The core never creates a task of this type. */
    public const ROUTINE_TICK = 'plg_task_webgbooking_tick';

    /** @var string[] */
    protected const TASKS_MAP = [
        self::ROUTINE => [
            'langConstPrefix' => 'PLG_TASK_WEBGBOOKINGREMINDERS_TASK',
            'method'          => 'sendReminders',
        ],
        self::ROUTINE_TICK => [
            'langConstPrefix' => 'PLG_TASK_WEBGBOOKINGREMINDERS_TICK',
            'method'          => 'giveTurn',
        ],
    ];

    protected $autoloadLanguage = true;

    public static function getSubscribedEvents(): array
    {
        return [
            'onTaskOptionsList' => 'advertiseRoutines',
            'onExecuteTask'     => 'standardRoutineHandler',
        ];
    }

    /** Send the due reminders through the booking system plugin. */
    protected function sendReminders(ExecuteTaskEvent $event): int
    {
        try {
            if (!PluginHelper::isEnabled('system', 'webgbooking')) {
                $this->logTask(Text::_('PLG_TASK_WEBGBOOKINGREMINDERS_LOG_DISABLED'), 'warning');

                return TaskStatus::OK;
            }

            $app    = Factory::getApplication();
            $system = method_exists($app, 'bootPlugin') ? $app->bootPlugin('webgbooking', 'system') : null;

            if (!$system || !method_exists($system, 'runReminders')) {
                $this->logTask(Text::_('PLG_TASK_WEBGBOOKINGREMINDERS_LOG_NOENGINE'), 'error');

                return TaskStatus::NO_RUN;
            }

            $r = $system->runReminders();
            // Paid events: unpaid holds past their time free the slot (0.32.0).
            $expired = method_exists($system, 'expireHolds') ? (int) $system->expireHolds() : 0;
            // Confirmed bookings whose effects (Google event, emails, Sheet, webhook) did not all go through (0.33.0).
            $retried = method_exists($system, 'retryEffects') ? (int) $system->retryEffects() : 0;
            $this->logTask(Text::sprintf('PLG_TASK_WEBGBOOKINGREMINDERS_LOG_DONE', $r['checked'] ?? 0, $r['sent'] ?? 0, $r['failed'] ?? 0, $expired, $retried));
            // Calendars connected with a link: read again here, so who opens the page does not wait for them (0.40.0).
            if (method_exists($system, 'refreshIcal')) {
                $c = $system->refreshIcal();
                if (($c['failed'] ?? 0) > 0) {
                    $this->logTask(Text::sprintf('PLG_TASK_WEBGBOOKINGREMINDERS_LOG_ICAL', $c['read'] ?? 0, $c['failed'] ?? 0), 'warning');
                }
            }
            // The evening agenda of the operators (S1-10): it does its own check of the hour, the option and the register of the sends.
            if (method_exists($system, 'runOperatorAgenda')) {
                $a = $system->runOperatorAgenda();
                if (($a['sent'] ?? 0) > 0 || ($a['failed'] ?? 0) > 0) {
                    $this->logTask(Text::sprintf('PLG_TASK_WEBGBOOKINGREMINDERS_LOG_AGENDA', $a['sent'] ?? 0, $a['failed'] ?? 0));
                }
            }

            return TaskStatus::OK;
        } catch (\Throwable $e) {
            $this->logTask(Text::sprintf('PLG_TASK_WEBGBOOKINGREMINDERS_LOG_FAILED', $e->getMessage()), 'error');

            return TaskStatus::KNOCKOUT;
        }
    }

    /** Give the packages their turn through the booking system plugin. Without a package that listens there is nothing to do, and that is fine. */
    protected function giveTurn(ExecuteTaskEvent $event): int
    {
        try {
            if (!PluginHelper::isEnabled('system', 'webgbooking')) {
                return TaskStatus::OK;
            }

            $system = Factory::getApplication()->bootPlugin('webgbooking', 'system');

            if (!method_exists($system, 'runTick')) {
                $this->logTask(Text::_('PLG_TASK_WEBGBOOKINGREMINDERS_LOG_NOENGINE'), 'error');

                return TaskStatus::NO_RUN;
            }

            $turn = $system->runTick();
            // every minute: only what was done is worth a line
            foreach ($turn['results'] ?? [] as $pack => $r) {
                if ($r['done'] > 0 || $r['failed'] > 0) {
                    $this->logTask(Text::sprintf('PLG_TASK_WEBGBOOKINGREMINDERS_LOG_TICK', $pack, $r['done'], $r['failed']), $r['failed'] > 0 ? 'warning' : 'info');
                }
            }

            if ($turn !== null && !$turn['ok']) {
                $this->logTask(Text::_('PLG_TASK_WEBGBOOKINGREMINDERS_LOG_TICK_FAILED'), 'error');

                return TaskStatus::KNOCKOUT;
            }

            return TaskStatus::OK;
        } catch (\Throwable $e) {
            // the class only: the message of an exception may carry data of a customer
            $this->logTask(Text::sprintf('PLG_TASK_WEBGBOOKINGREMINDERS_LOG_FAILED', \get_class($e)), 'error');

            return TaskStatus::KNOCKOUT;
        }
    }
}
