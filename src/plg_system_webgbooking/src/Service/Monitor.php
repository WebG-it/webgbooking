<?php

/**
 * @package     WebG Booking
 * @copyright   (C) 2026 Marco Galassi / WebG
 * @license     GNU General Public License version 2 or later; see LICENSE
 */

namespace WebG\Plugin\System\Webgbooking\Service;

\defined('_JEXEC') or die;

use Joomla\CMS\Component\ComponentHelper;
use Joomla\CMS\Factory;
use Joomla\CMS\Installer\Installer;
use Joomla\CMS\Plugin\PluginHelper;
use Joomla\Database\DatabaseInterface;
use WebG\Plugin\System\Webgbooking\Booking\Settings;

/**
 * Is everything running? The version, the scheduled task, what is waiting to be sent again, the connections and the packages. States and numbers only:
 * no key, no address, no account, no name. Whoever calls it has already checked that the user administers the component.
 */
final class Monitor
{
    /** The scheduled task may be late by this much before it is a problem, in minutes: a site with few visits runs it when somebody comes. */
    private const LATE = 60;

    private const TASK = 'plg_task_webgbooking_reminders';

    /** @return array<string,mixed> */
    public static function status(DatabaseInterface $db, object $app): array
    {
        $xml    = Installer::parseXMLInstallFile(JPATH_ADMINISTRATOR . '/components/com_webgbooking/com_webgbooking.xml');
        $engine = PluginHelper::isEnabled('system', 'webgbooking') ? $app->bootPlugin('webgbooking', 'system') : null;
        $out    = [
            'version'    => (string) ($xml['version'] ?? ''),
            'engine'     => $engine !== null,
            'reminders'  => (bool) Settings::all()->get('reminders_enabled', 1),
            'action_log' => ActivityLog::on(),
            'task'       => self::task($db),
            'queue'      => self::queue($db),
            'google'     => self::google($app),
            'payments'   => self::payments($engine),
            'packs'      => array_map(static fn(string $p): array => ['pack' => $p, 'licence' => Licence::status($p)['state']], array_map('strval', array_keys(Capabilities::declared()))),
        ];
        $out['problems'] = self::problems($out);
        $out['ok']       = !$out['problems'];

        return $out;
    }

    /** @return array{enabled:bool,last_run:?string,next_run:?string,late:bool,exit_code:?int,failed:int} the times in UTC */
    private static function task(DatabaseInterface $db): array
    {
        $type = self::TASK;
        $t    = $db->setQuery($db->getQuery(true)->select($db->quoteName(['state', 'last_exit_code', 'last_execution', 'next_execution', 'times_failed']))->from($db->quoteName('#__scheduler_tasks'))
            ->where($db->quoteName('type') . ' = :type')->order($db->quoteName('state') . ' DESC, ' . $db->quoteName('id'))->bind(':type', $type), 0, 1)->loadObject();
        $on   = $t && (int) $t->state === 1 && PluginHelper::isEnabled('task', 'webgbookingreminders') && ComponentHelper::isEnabled('com_scheduler');

        return [
            'enabled'   => $on,
            'last_run'  => $t->last_execution ?? null,
            'next_run'  => $t->next_execution ?? null,
            'late'      => $on && (string) $t->next_execution !== '' && (string) $t->next_execution < Factory::getDate('-' . self::LATE . ' minutes')->toSql(),
            'exit_code' => $t ? (int) $t->last_exit_code : null,
            'failed'    => (int) ($t->times_failed ?? 0),
        ];
    }

    /**
     * What is waiting: the steps after a booking (mail, calendar), the calls to other systems, the rows of the Sheet. "failed" = given up, somebody has to look.
     *
     * @return array<string,int>
     */
    public static function queue(DatabaseInterface $db): array
    {
        $n    = $db->quoteName(...);
        $book = static fn(string $where): int => (int) $db->setQuery($db->getQuery(true)->select('COUNT(*)')->from($n('#__webgbooking_bookings'))->where($where))->loadResult();
        $kv   = static fn(string $like): int => (int) $db->setQuery($db->getQuery(true)->select('COUNT(*)')->from($n('#__webgbooking_kv'))->where($n('k') . ' LIKE ' . $db->quote($like)))->loadResult();
        // only the live ones: the engine takes no other (retryEffects)
        $live = $n('status') . ' IN (' . $db->quote('pending') . ', ' . $db->quote('confirmed') . ') AND ' . $n('fx_state') . ' = ';

        return [
            'effects_retry'   => $book($live . $db->quote('retry')),
            'effects_pending' => $book($live . $db->quote('pending')),
            'effects_failed'  => $book($live . $db->quote('failed')),
            'webhooks'        => $kv('hq:%'),
            'sheet'           => $book($n('fx_steps') . ' LIKE ' . $db->quote('%"sheet_sync":"needed"%')) + $kv('sq:%'),
            'sheet_failed'    => $book($n('fx_steps') . ' LIKE ' . $db->quote('%"sheet_sync":"failed"%')),
        ];
    }

    /** @return array{state:string,answers:bool,sheet_error:string} state: none (never connected) | ok | expired | unknown */
    private static function google(object $app): array
    {
        try {
            $s = $app->bootComponent('com_webgbooking')->getMVCFactory()->createModel('Google', 'Administrator', ['ignore_request' => true])->getStatus(false);

            return ['state' => (string) $s->state, 'answers' => $s->state === 'ok' && !$s->apiProblem, 'sheet_error' => (string) $s->sheetErr];
        } catch (\Throwable $e) {
            return ['state' => 'unknown', 'answers' => false, 'sheet_error' => ''];
        }
    }

    /** @return array{configured:bool,live:bool,readable:bool,webhook:bool} */
    private static function payments(?object $engine): array
    {
        $s = $engine !== null && method_exists($engine, 'stripeStatus') ? $engine->stripeStatus() : [];

        return [
            'configured' => !empty($s['configured']),
            'live'       => !empty($s['configured']) && !empty($s['live']),
            'readable'   => ($s['secret_ok'] ?? true) && ($s['whsec_ok'] ?? true),
            'webhook'    => !empty($s['whsec_set']),
        ];
    }

    /** What somebody should look at, as codes. Pure. @return list<string> */
    public static function problems(array $s): array
    {
        return array_keys(array_filter([
            'engine_off'        => !$s['engine'],
            'task_off'          => !$s['task']['enabled'],
            'task_late'         => $s['task']['late'],
            'task_failed'       => (int) $s['task']['exit_code'] !== 0,
            'effects_failed'    => $s['queue']['effects_failed'] > 0,
            'sheet_failed'      => $s['queue']['sheet_failed'] > 0 || $s['google']['sheet_error'] !== '',
            'google_expired'    => $s['google']['state'] === 'expired',
            'google_no_answer'  => $s['google']['state'] === 'unknown' || ($s['google']['state'] === 'ok' && !$s['google']['answers']),
            'payments_key'      => !$s['payments']['readable'],
            'payments_no_hook'  => $s['payments']['configured'] && !$s['payments']['webhook'],
            'pack_off'          => (bool) array_filter($s['packs'], static fn(array $p): bool => $p['licence'] !== Licence::VALID),
        ]));
    }
}
