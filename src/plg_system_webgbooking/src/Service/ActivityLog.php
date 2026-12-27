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
use Joomla\CMS\Language\Text;
use Joomla\CMS\User\User;
use Joomla\CMS\User\UserFactoryInterface;
use Joomla\Component\Actionlogs\Administrator\Helper\ActionlogsHelper;
use Joomla\Database\DatabaseInterface;
use Joomla\Database\ParameterType;

/**
 * Who created, moved, cancelled, marked or deleted a booking, written in the User Actions Log of Joomla (com_actionlogs).
 * It carries the number of the booking, the service, the operator and the time: NEVER the name or the contacts of the customer, nor notes.
 * Writing the log never breaks a booking: every failure is swallowed.
 */
final class ActivityLog
{
    public const CONTEXT = 'com_webgbooking.booking';

    /** Services, operators, places, hours: what is changed through the web services, which nobody sees being done. */
    public const STRUCTURE = 'com_webgbooking.structure';

    /** The staff is deciding from the email, without signing in: the line says so and carries no name. */
    public static bool $byMail = false;

    public static function on(): bool
    {
        return (int) ComponentHelper::getParams('com_webgbooking')->get('activity_log', 1) === 1 && ComponentHelper::isEnabled('com_actionlogs');
    }

    public static function created(object $row, string $origin): void
    {
        self::write('CREATED', $row, $origin === 'staff' ? 'STAFF' : 'CUSTOMER');
    }

    public static function moved(object $row, string $date, string $time, string $origin): void
    {
        self::write('MOVED', $row, self::actor($origin), ['before' => self::when($date, $time) . (($o = (int) ($row->_prevOperator ?? 0)) > 0 ? ', ' . (self::operators()[$o] ?? '') : '')]);
    }

    /** The data of who booked were corrected: which fields, never what they say. @param list<string> $fields */
    public static function edited(object $row, array $fields): void
    {
        self::write('EDITED', $row, 'STAFF', ['fields' => implode(', ', array_map(static fn(string $f): string => Text::_('COM_WEBGBOOKING_LOG_F_' . strtoupper($f)), $fields))]);
    }

    /** The confirmation was sent again to who booked: that it was, never to which address. */
    public static function resent(object $row): void
    {
        self::write('RESENT', $row, 'STAFF');
    }

    public static function cancelled(object $row, string $origin): void
    {
        // who cancels may choose not to tell the customer: the line says so
        self::write($origin === 'staff' && !empty($row->_quiet) ? 'CANCELLED_QUIET' : 'CANCELLED', $row, self::actor($origin));
    }

    /** Who did it: the staff in the panel, somebody in Google Calendar (who, Google does not say), or who booked. */
    private static function actor(string $origin): string
    {
        return match ($origin) {
            'staff'  => 'STAFF',
            'google' => 'GOOGLE',
            default  => 'CUSTOMER',
        };
    }

    /** A status that changes without the staff comes from a payment received or run out: nobody pressed anything. */
    public static function status(object $row, string $origin): void
    {
        self::write('STATUS', $row, $origin === 'staff' ? 'STAFF' : 'AUTO', ['type' => 'COM_WEBGBOOKING_STATUS_' . strtoupper(str_replace('-', '', (string) $row->status))]);
    }

    /** The internal note was changed: that it was, never what it says. */
    public static function noted(object $row): void
    {
        self::write('NOTE', $row, 'STAFF');
    }

    /** A doubt that came from the calendar was looked at and closed. */
    public static function checked(object $row): void
    {
        self::write('CHECKED', $row, 'STAFF');
    }

    /** $row as it was before the deletion. */
    public static function deleted(object $row): void
    {
        self::write('DELETED', $row, 'STAFF');
    }

    /**
     * Something of the structure written through the web services, or the queue sent again.
     *
     * @param   string  $action  CREATED | CHANGED | DELETED | RETRIED
     * @param   string  $what    in words ("Service Cardiology"): never a note, never a contact
     */
    public static function structure(string $action, int $id, string $what): void
    {
        try {
            $app = Factory::getApplication();
            if (!self::on() || !$app->isClient('api')) {
                return;
            }
            self::send($app->getIdentity(), 'COM_WEBGBOOKING_LOG_S_' . $action, self::STRUCTURE,
                ['id' => $id, 'app' => 'COM_WEBGBOOKING_LOG_VIA_API', 'username' => (string) $app->getIdentity()->username, 'what' => mb_substr($what, 0, 300)]);
        } catch (\Throwable $e) {
            Events::log('activity log: ' . \get_class($e));
        }
    }

    /** One line in the log of Joomla. The user is always said, so that an automatic change is never signed by whoever was browsing at that moment. */
    private static function send(User $user, string $key, string $context, array $msg): void
    {
        $model = Factory::getApplication()->bootComponent('com_actionlogs')->getMVCFactory()->createModel('Actionlog', 'Administrator', ['ignore_request' => true]);
        $model->setCurrentUser($user);
        $model->addLog([$msg], $key, $context);
    }

    /**
     * The last 200 lines of one booking, oldest first. The caller has already checked that the user may see the booking.
     *
     * @return  array<int,array{key:string,date:string,html:string}>  key = what happened (CREATED_STAFF, MOVED_CUSTOMER...); date in UTC; html already escaped by Joomla, without links
     */
    public static function history(int $id): array
    {
        try {
            $db      = Factory::getContainer()->get(DatabaseInterface::class);
            $context = self::CONTEXT;
            $query   = $db->getQuery(true)
                ->select($db->quoteName(['message_language_key', 'message', 'log_date']))
                ->from($db->quoteName('#__action_logs'))
                ->where($db->quoteName('extension') . ' = :ext')
                ->where($db->quoteName('item_id') . ' = :id')
                ->order($db->quoteName('id') . ' DESC')
                ->bind(':ext', $context)
                ->bind(':id', $id, ParameterType::INTEGER);
            $out = [];
            foreach ($db->setQuery($query, 0, 200)->loadObjectList() as $r) {
                $out[] = ['key' => substr((string) $r->message_language_key, 20), 'date' => (string) $r->log_date, 'html' => ActionlogsHelper::getHumanReadableLogMessage($r, false)];
            }

            return array_reverse($out);
        } catch (\Throwable $e) {
            return [];
        }
    }

    private static function write(string $action, object $row, string $actor, array $extra = []): void
    {
        try {
            if (!self::on()) {
                return;
            }
            $app  = Factory::getApplication();
            $actor = self::$byMail && $actor === 'STAFF' ? 'MAIL' : $actor;
            $user = \in_array($actor, ['AUTO', 'MAIL', 'GOOGLE'], true) ? null : $app->getIdentity();
            // a customer signed in to the site stays without a name; who works on the bookings keeps it wherever they act from
            if ($actor === 'CUSTOMER' && $user instanceof User && !$user->authorise('core.manage', 'com_webgbooking')) {
                $user = null;
            }
            $user = $user instanceof User ? $user : Factory::getContainer()->get(UserFactoryInterface::class)->loadUserById(0);
            $msg  = $extra + [
                'id'       => (int) $row->id,
                'app'      => $app->isClient('api') ? 'COM_WEBGBOOKING_LOG_VIA_API' : 'COM_WEBGBOOKING_LOG_VIA_PANEL',
                'username' => (string) $user->username,
                'what'     => self::what($row),
            ];
            if ($action !== 'DELETED') {
                $msg['link'] = 'index.php?option=com_webgbooking&view=booking&id=' . (int) $row->id;
            }
            try {
                self::send($user, 'COM_WEBGBOOKING_LOG_' . $action . '_' . $actor, self::CONTEXT, $msg);
            } finally {
                // a decision from the email has no name: the address stays, if the log keeps them, to tell who had the link
                if ((int) $user->id === 0 && $actor !== 'MAIL') {
                    self::dropAddress((int) $row->id);
                }
            }
        } catch (\Throwable $e) {
            // only the class: the message of an exception may carry values
            Events::log('activity log: ' . \get_class($e));
        }
    }

    /** The rows without an author keep no address: it would be the one of the customer, or of whoever was browsing when a hold ran out. */
    private static function dropAddress(int $id): void
    {
        $db      = Factory::getContainer()->get(DatabaseInterface::class);
        $context = self::CONTEXT;
        $none    = 'COM_ACTIONLOGS_DISABLED';
        $query   = $db->getQuery(true)
            ->update($db->quoteName('#__action_logs'))
            ->set($db->quoteName('ip_address') . ' = :none')
            ->where($db->quoteName('extension') . ' = :ext')
            ->where($db->quoteName('item_id') . ' = :id')
            ->where($db->quoteName('user_id') . ' = 0')
            ->where($db->quoteName('message_language_key') . ' NOT LIKE ' . $db->quote('%_MAIL'))
            ->bind(':none', $none)
            ->bind(':ext', $context)
            ->bind(':id', $id, ParameterType::INTEGER);
        $db->setQuery($query)->execute();
    }

    /** "Service, operator, 28-12-2026 10:00"; the operator only when there is more than one. */
    private static function what(object $row): string
    {
        $parts = [trim((string) ($row->event_name ?? ''))];
        $op    = (int) ($row->operator_id ?? 0);
        if ($op > 0) {
            $names = self::operators();
            if (\count($names) > 1) {
                $parts[] = trim((string) ($names[$op] ?? ''));
            }
        }
        $parts[] = self::when((string) ($row->booking_date ?? ''), (string) ($row->booking_time ?? ''));

        return implode(', ', array_filter($parts, static fn($p) => $p !== ''));
    }

    /** @return array<int,string> */
    private static function operators(): array
    {
        $db = Factory::getContainer()->get(DatabaseInterface::class);

        return $db->setQuery($db->getQuery(true)->select($db->quoteName(['id', 'title']))->from($db->quoteName('#__webgbooking_operators')))->loadAssocList('id', 'title') ?: [];
    }

    private static function when(string $date, string $time): string
    {
        return trim(preg_replace('/^(\d{4})-(\d\d)-(\d\d)$/', '$3-$2-$1', $date) . ' ' . substr($time, 0, 5));
    }
}
