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

/**
 * Where an appointment takes place, for the events that are held in person: a video call (meet), a phone call (phone) and a meeting in
 * person (place) live side by side, one choice per event type. Here is only the third: its name and address, in plain text.
 */
final class Place
{
    /** @var array<int,object>|null id => place */
    private static ?array $all = null;

    /** The concrete way of a stored booking: 'meet' | 'phone' | 'place' (older rows are Meet). */
    public static function kind(object $row): string
    {
        $l = (string) ($row->location ?? '');

        return \in_array($l, ['phone', 'place'], true) ? $l : 'meet';
    }

    /**
     * "Name, address" of the place of a booking, or '' when nothing is known. Without an id: the only place there is, and
     * nothing when there are several (it would be a guess).
     */
    public static function address(int $id = 0): string
    {
        $all = self::all();
        $p   = $all[$id] ?? null;
        if ($p === null && $id < 1) {
            $on = array_values(array_filter($all, static fn($x): bool => (int) $x->state === 1));
            $p  = \count($on) === 1 ? $on[0] : null;
        }
        $clean   = static fn($s): string => trim((string) preg_replace('/\s+/u', ' ', strip_tags((string) $s)));
        $address = $p !== null ? $clean($p->address) : '';
        if ($address !== '') {
            return implode(', ', array_filter([$clean($p->title), $address], 'strlen'));
        }
        // the site that has no places of its own writes the address once, in the options
        $option = '';
        try {
            $option = $clean(Settings::all()->get('place_address', ''));
        } catch (\Throwable $e) {
        }
        if ($option !== '' && \count($all) < 2) {
            return $option;
        }

        return \count($all) > 1 && $p !== null ? $clean($p->title) : '';
    }

    /** "In person: name, address", or just "In person". */
    public static function label(int $id = 0): string
    {
        $a = self::address($id);

        return $a !== '' ? Text::sprintf('PLG_SYSTEM_WEBGBOOKING_LOC_PLACE_AT', $a) : Text::_('PLG_SYSTEM_WEBGBOOKING_LOC_PLACE');
    }

    /** The same for a booking: the place it was made for, as it was written then, else the one of its number. */
    public static function addressFor(object $row): string
    {
        $at = InPerson::of($row);

        return $at !== null ? implode(', ', array_filter([$at['t'], $at['a']], 'strlen')) : self::address((int) ($row->location_id ?? 0));
    }

    /** Where a booking is held, in a few words, for the staff: the place, the phone or Google Meet. */
    public static function whereFor(object $row): string
    {
        return match (self::kind($row)) {
            'place' => self::addressFor($row) ?: Text::_('PLG_SYSTEM_WEBGBOOKING_LOC_PLACE'),
            'phone' => Text::_('PLG_SYSTEM_WEBGBOOKING_GCAL_LOC_PHONE_NONUM'),
            default => Text::_('PLG_SYSTEM_WEBGBOOKING_LOC_MEET'),
        };
    }

    public static function labelFor(object $row): string
    {
        $at = InPerson::of($row);

        return $at !== null ? Text::sprintf('PLG_SYSTEM_WEBGBOOKING_LOC_PLACE_AT', self::addressFor($row) . ($at['i'] !== '' ? ' (' . $at['i'] . ')' : '')) : self::label((int) ($row->location_id ?? 0));
    }

    /** @return array<int,object> */
    private static function all(): array
    {
        if (self::$all === null) {
            self::$all = [];
            try {
                $db        = Factory::getContainer()->get(DatabaseInterface::class);
                self::$all = $db->setQuery($db->getQuery(true)->select($db->quoteName(['id', 'title', 'address', 'state']))->from($db->quoteName('#__webgbooking_locations')))->loadObjectList('id') ?: [];
            } catch (\Throwable $e) {
            }
        }

        return self::$all;
    }
}
