<?php

/**
 * @package     WebG Booking
 * @copyright   (C) 2026 Marco Galassi / WebG
 * @license     GNU General Public License version 2 or later; see LICENSE
 */

namespace WebG\Plugin\System\Webgbooking\Service;

\defined('_JEXEC') or die;

use Joomla\CMS\Factory;
use Joomla\CMS\Language\Text;
use Joomla\Database\DatabaseInterface;
use WebG\Plugin\System\Webgbooking\Booking\Settings;

/**
 * Until when the customer can move or cancel an appointment without help, and the number to call afterwards. The option
 * "cancel_hours" is for everybody (0 = no limit, as it always was); a paid booking also has its own ("paid_cancel_hours"),
 * and the longer of the two wins.
 */
final class ChangePolicy
{
    public static function hours(bool $paid): int
    {
        $p = Settings::all();
        $h = max(0, (int) $p->get('cancel_hours', 0));

        return $paid ? max($h, max(0, (int) $p->get('paid_cancel_hours', 24))) : $h;
    }

    /** True when the customer can no longer move or cancel this booking from the page. */
    public static function locked(object $row, string $siteTz): bool
    {
        $paid  = ($row->payment_status ?? '') === 'paid';
        $hours = self::hours($paid);
        if (!$paid && $hours === 0) {
            return false;
        }
        try {
            $start = (new \DateTime($row->booking_date . ' ' . $row->booking_time . ':00', new \DateTimeZone($siteTz)))->getTimestamp();

            return $start - time() < $hours * 3600;
        } catch (\Throwable $e) {
            return false;
        }
    }

    /** The rule in one line, before booking and after; '' when there is no limit to tell. */
    public static function text(bool $paid): string
    {
        $h = self::hours($paid);

        return $h > 0 ? Text::plural('PLG_SYSTEM_WEBGBOOKING_CHG_POLICY', $h) : '';
    }

    /** What the page says once the time has passed: the rule, and the number to call when there is one. */
    public static function lockedText(object $row): string
    {
        $phone = self::phone($row);

        return Text::plural('PLG_SYSTEM_WEBGBOOKING_CHG_LOCKED', self::hours(($row->payment_status ?? '') === 'paid')) . ' '
            . ($phone !== '' ? Text::sprintf('PLG_SYSTEM_WEBGBOOKING_CHG_CALL', $phone) : Text::_('PLG_SYSTEM_WEBGBOOKING_CHG_WRITE'));
    }

    /** The number to call: the one of the place of the booking, else the option, else the one of the main place. */
    public static function phone(?object $row = null): string
    {
        $clean = static fn($s): string => preg_match('/^[0-9+()\/. \-]{5,40}$/', trim((string) $s)) ? trim((string) $s) : '';
        $of    = static function (int $id) use ($clean): string {
            try {
                $db = Factory::getContainer()->get(DatabaseInterface::class);
                $q  = $db->getQuery(true)->select($db->quoteName('phone'))->from($db->quoteName('#__webgbooking_locations'))->where($db->quoteName('state') . ' = 1');
                $q->where($db->quoteName($id > 0 ? 'id' : 'is_default') . ' = ' . ($id > 0 ? $id : 1));

                return $clean($db->setQuery($q, 0, 1)->loadResult());
            } catch (\Throwable $e) {
                return '';
            }
        };
        $id = (int) ($row->location_id ?? 0);

        return ($id > 0 ? $of($id) : '') ?: ($clean(Settings::all()->get('contact_phone', '')) ?: $of(0));
    }
}
