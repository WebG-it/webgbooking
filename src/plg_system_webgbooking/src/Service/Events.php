<?php

/**
 * @package     WebG Booking
 * @copyright   (C) 2026 Marco Galassi / WebG
 * @license     GNU General Public License version 2 or later; see LICENSE
 */

namespace WebG\Plugin\System\Webgbooking\Service;

\defined('_JEXEC') or die;

use Joomla\CMS\Event\AbstractEvent;
use Joomla\CMS\Factory;
use Joomla\CMS\Language\Text;
use Joomla\CMS\Log\Log;
use Joomla\CMS\Plugin\PluginHelper;
use Joomla\Database\DatabaseInterface;
use WebG\Plugin\System\Webgbooking\Availability\Candidate;
use WebG\Plugin\System\Webgbooking\Event\AfterBookEvent;
use WebG\Plugin\System\Webgbooking\Event\AfterCancelEvent;
use WebG\Plugin\System\Webgbooking\Event\AfterRescheduleEvent;
use WebG\Plugin\System\Webgbooking\Event\AfterStatusChangeEvent;
use WebG\Plugin\System\Webgbooking\Event\BeforeBookEvent;
use WebG\Plugin\System\Webgbooking\Event\CandidatesEvent;
use WebG\Plugin\System\Webgbooking\Event\PackAdminEvent;
use WebG\Plugin\System\Webgbooking\Event\PackApiEvent;
use WebG\Plugin\System\Webgbooking\Event\SlotsFilterEvent;
use WebG\Plugin\System\Webgbooking\Event\StepListEvent;
use WebG\Plugin\System\Webgbooking\Event\TickEvent;

/**
 * The one place that sends the typed events of the core to the plugins of the group "webgbooking" (the packages).
 * Without a package installed nobody listens: every method returns its input untouched and nothing visible changes.
 * A package that throws never breaks a booking (the exception is swallowed), except by refusing in BeforeBook on purpose.
 */
final class Events
{
    public const GROUP = 'webgbooking';

    private static bool $imported = false;

    /** Is anybody listening to this event? (imports the packages the first time) */
    public static function listening(string $name): bool
    {
        try {
            $dispatcher = Factory::getApplication()->getDispatcher();
            if (!self::$imported) {
                self::$imported = true;
                PluginHelper::importPlugin(self::GROUP, null, true, $dispatcher);
            }

            return \count($dispatcher->getListeners($name)) > 0;
        } catch (\Throwable $e) {
            return false;
        }
    }

    /** One line in the log of the component (logs/webgbooking.php), same file as the rest of the plugin. */
    public static function log(string $message): void
    {
        static $ready = false;
        try {
            if (!$ready) {
                Log::addLogger(['text_file' => 'webgbooking.php'], Log::ALL, ['webgbooking']);
                $ready = true;
            }
            Log::add('listener of a package failed in ' . $message, Log::WARNING, 'webgbooking');
        } catch (\Throwable $e) {
        }
    }

    /** Send an event; the event comes back (changed or not). Failures of a listener are swallowed. */
    public static function dispatch(AbstractEvent $event): AbstractEvent
    {
        if (!self::listening($event->getName())) {
            return $event;
        }
        try {
            Factory::getApplication()->getDispatcher()->dispatch($event->getName(), $event);
        } catch (\Throwable $e) {
            // never the data of a booking: only which event and the class of the exception (its message may carry values of the customer)
            self::log($event->getName() . ': ' . \get_class($e));
        }

        return $event;
    }

    /**
     * The screens of a package inside the component. Unlike every other event the refusals of the package are NOT swallowed:
     * a package that says "not allowed" (Joomla's NotAllowed, an HTTP code) reaches the user as it is. Any other failure is logged by
     * class and the event comes back unanswered (the component then shows "not found"), never the text of the exception.
     */
    public static function adminPack(PackAdminEvent $event): PackAdminEvent
    {
        if (!self::listening(PackAdminEvent::NAME)) {
            return $event;
        }
        try {
            Factory::getApplication()->getDispatcher()->dispatch($event->getName(), $event);
        } catch (\Joomla\CMS\Access\Exception\NotAllowed $e) {
            throw $e;
        } catch (\Throwable $e) {
            self::log($event->getName() . ': ' . \get_class($e));
        }

        return $event;
    }

    /** A request of the web services for a package: as above, but a failure is an error of the server, not an address that does not exist. */
    public static function apiPack(PackApiEvent $event): PackApiEvent
    {
        if (!self::listening(PackApiEvent::NAME)) {
            return $event;
        }
        try {
            Factory::getApplication()->getDispatcher()->dispatch($event->getName(), $event);
        } catch (\Joomla\CMS\Access\Exception\NotAllowed $e) {
            throw $e;
        } catch (\Throwable $e) {
            self::log($event->getName() . ': ' . \get_class($e));
            $event->refuse(500, Text::_('COM_WEBGBOOKING_API_ERR_NOTDONE'));
        }

        return $event;
    }

    /**
     * @param   array<string,Candidate>  $candidates
     * @return  array<string,Candidate>
     */
    public static function candidates(string $day, array $candidates): array
    {
        if (!self::listening(CandidatesEvent::NAME)) {
            return $candidates;
        }

        return self::dispatch(new CandidatesEvent($day, $candidates))->getCandidates();
    }

    /**
     * @param   array<string,string[]>  $slots
     * @return  array<string,string[]>
     */
    public static function slotsFilter(string $day, array $slots): array
    {
        if (!self::listening(SlotsFilterEvent::NAME)) {
            return $slots;
        }

        return self::dispatch(new SlotsFilterEvent($day, $slots))->getSlots();
    }

    /**
     * Before the INSERT, inside the lock. Returns the refusal message, or null; the columns a package filled are written on $row.
     */
    public static function beforeBook(object $row, string $date, string $time): ?string
    {
        if (!self::listening(BeforeBookEvent::NAME)) {
            return null;
        }
        $e = self::dispatch(new BeforeBookEvent($row, $date, $time));
        if ($e->isRefused()) {
            return $e->getMessage();
        }
        $changes = $e->getChanges();
        if ($changes) {
            // only columns the table really has (a package written for the new schema never breaks the INSERT of an older one)
            try {
                $have    = array_keys(Factory::getContainer()->get(DatabaseInterface::class)->getTableColumns('#__webgbooking_bookings'));
                $changes = array_intersect_key($changes, array_flip($have));
            } catch (\Throwable $x) {
                $changes = [];
            }
            foreach ($changes as $col => $val) {
                $row->$col = $val;
            }
        }

        return null;
    }

    public static function afterBook(object $row, string $origin = 'web'): void
    {
        ActivityLog::created($row, $origin);
        if (self::listening(AfterBookEvent::NAME)) {
            self::dispatch(new AfterBookEvent($row, $origin));
        }
    }

    public static function afterReschedule(object $row, string $previousDate, string $previousTime, string $origin = 'web'): void
    {
        ActivityLog::moved($row, $previousDate, $previousTime, $origin);
        if (self::listening(AfterRescheduleEvent::NAME)) {
            self::dispatch(new AfterRescheduleEvent($row, $origin, $previousDate, $previousTime));
        }
    }

    public static function afterCancel(object $row, string $previousStatus, string $origin): void
    {
        ActivityLog::cancelled($row, $origin);
        if (self::listening(AfterCancelEvent::NAME)) {
            self::dispatch(new AfterCancelEvent($row, $origin, $previousStatus));
        }
    }

    public static function afterStatusChange(object $row, string $previousStatus, string $origin = 'web'): void
    {
        ActivityLog::status($row, $origin);
        if (self::listening(AfterStatusChangeEvent::NAME)) {
            self::dispatch(new AfterStatusChangeEvent($row, $origin, $previousStatus));
        }
    }

    /**
     * One turn of the every-minute routine. null = no package listens, nothing was sent. Unlike the events of a booking a failure is not only logged:
     * "ok" is false, so the Task Scheduler shows that the turn did not go through.
     *
     * @return  ?array{ok:bool,results:array<string,array{done:int,failed:int}>}
     */
    public static function tick(): ?array
    {
        if (!self::listening(TickEvent::NAME)) {
            return null;
        }
        $event = new TickEvent();
        $ok    = true;
        // one by one, not with dispatch(): a package that fails at every turn must not take the turn away from the others
        foreach (Factory::getApplication()->getDispatcher()->getListeners(TickEvent::NAME) as $listener) {
            try {
                $listener($event);
            } catch (\Throwable $e) {
                $ok = false;
                self::log($event->getName() . ': ' . \get_class($e));
            }
        }

        return ['ok' => $ok, 'results' => $event->getResults()];
    }

    /**
     * The steps of the flow. Returns null while nobody changes them (the page then stays exactly as it always was).
     *
     * @param   array<int,array{id:string,label:string}>  $steps
     */
    public static function stepList(array $steps): ?array
    {
        if (!self::listening(StepListEvent::NAME)) {
            return null;
        }
        $out = self::dispatch(new StepListEvent($steps))->getSteps();

        return $out === $steps ? null : $out;
    }
}
