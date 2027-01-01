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
use WebG\Plugin\System\Webgbooking\Booking\Settings;

/**
 * Words of the business (plan 8). The strings of the language files carry placeholders (%operator%, %operators%, %customer%,
 * %customers%, %location%, %locations%, %resource%, %resources%, %service%, %services%) and Labels::text() fills them with
 * the words of the chosen "sector": generic (operator, customer, location, resource, service), clinic, barber, courses,
 * or custom (the five names, singular and plural, set in the Options). The sector "generic" is the default: nothing changes
 * for a site that never touches it. The presets are in the language files (COM_WEBGBOOKING_LABEL_<SECTOR>_<WORD>[S], in the language files of the component).
 */
final class Labels
{
    public const SECTORS = ['generic', 'clinic', 'barber', 'courses', 'custom'];
    public const WORDS   = ['operator', 'customer', 'location', 'resource', 'service'];

    /** @var array<string,string>|null */
    private static ?array $map = null;

    private static ?string $sector = null;

    /** The sector in use ('generic' when the option is missing or unknown). */
    public static function sector(): string
    {
        if (self::$sector === null) {
            $s = 'generic';
            try {
                $s = (string) Settings::all()->get('sector', 'generic');
            } catch (\Throwable $e) {
            }
            self::$sector = \in_array($s, self::SECTORS, true) ? $s : 'generic';
        }

        return self::$sector;
    }

    /** Inviting another person belongs to meetings: at the doctor's the field is never shown and never read. */
    public static function guests(): bool
    {
        return self::sector() !== 'clinic';
    }

    /** A language string with the placeholders filled. */
    public static function text(string $key): string
    {
        return self::fill(Text::_($key));
    }

    /** Fill the placeholders of any text. */
    public static function fill(string $text): string
    {
        if (strpos($text, '%') === false) {
            return $text;
        }

        return strtr($text, self::map());
    }

    /** @return array<string,string> placeholder => word */
    public static function map(): array
    {
        if (self::$map !== null) {
            return self::$map;
        }
        self::loadLanguage();
        $sector = self::sector();
        $map    = [];
        foreach (self::WORDS as $w) {
            foreach ([$w => '', $w . 's' => 'S'] as $name => $plural) {
                $word = self::word($sector, $w, $plural !== '');
                $map['%' . $name . '%']   = $word;
                // %operator_l%: the same word in lower case, for the middle of a sentence
                $map['%' . $name . '_l%'] = mb_strtolower($word);
            }
        }

        return self::$map = $map;
    }

    public static function reset(): void
    {
        self::$map    = null;
        self::$sector = null;
    }

    private static function word(string $sector, string $word, bool $plural): string
    {
        if ($sector === 'custom') {
            try {
                $v = trim((string) Settings::all()->get('label_' . $word . ($plural ? 's' : ''), ''));
            } catch (\Throwable $e) {
                $v = '';
            }
            if ($v !== '') {
                // no "%": the word goes into strings that sprintf fills afterwards
                return mb_substr(str_replace('%', '', strip_tags($v)), 0, 60);
            }
            $sector = 'generic';
        }

        return Text::_('COM_WEBGBOOKING_LABEL_' . strtoupper($sector) . '_' . strtoupper($word) . ($plural ? 'S' : ''));
    }

    private static function loadLanguage(): void
    {
        try {
            $l = Factory::getApplication()->getLanguage();
            // the presets are in the language files of the component (installed in administrator/components/com_webgbooking/language, found from the site as well)
            $l->load('com_webgbooking', JPATH_ADMINISTRATOR . '/components/com_webgbooking');
            $l->load('plg_system_webgbooking', JPATH_PLUGINS . '/system/webgbooking');
            Tone::apply($l);
        } catch (\Throwable $e) {
        }
    }
}
