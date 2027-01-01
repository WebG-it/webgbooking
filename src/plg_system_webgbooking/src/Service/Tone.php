<?php

/**
 * @package     WebG Booking
 * @copyright   (C) 2026 Marco Galassi / WebG
 * @license     GNU General Public License version 2 or later; see LICENSE
 */

namespace WebG\Plugin\System\Webgbooking\Service;

\defined('_JEXEC') or die;

use Joomla\CMS\Language\Language;
use WebG\Plugin\System\Webgbooking\Booking\Settings;

/**
 * 0.40.1: how the Italian texts speak to who books (Marco, 01-01-2027). The plugin strings of it-IT speak with "tu"; the file
 * language/it-IT/plg_system_webgbooking_lei.ini holds the same keys in the formal "Lei" for every text a customer or a guest
 * reads (page, widget, management page, emails). When the formal tone is on it is loaded on top of the plugin strings, so
 * every reader gets it without any change at the place that asks for the string; the site's language overrides still win.
 *
 * Option "it_tone" of the component: "lei", "tu", or empty = formal for the sector Studio medico, informal for the others
 * (a site that never touches it keeps the texts it had). A language other than Italian is never touched.
 */
final class Tone
{
    public const OVERLAY = 'plg_system_webgbooking_lei';

    private static ?bool $formal = null;

    public static function formal(): bool
    {
        if (self::$formal === null) {
            $v = '';
            try {
                $v = (string) Settings::all()->get('it_tone', '');
            } catch (\Throwable $e) {
            }
            self::$formal = $v === 'lei' ? true : ($v === 'tu' ? false : Labels::sector() === 'clinic');
        }

        return self::$formal;
    }

    /** Put the formal strings on top of the plugin strings of this language object, when they apply. Call it after loading plg_system_webgbooking. */
    public static function apply(?Language $lang): void
    {
        try {
            if ($lang === null || strncmp($lang->getTag(), 'it-', 3) !== 0 || !self::formal()) {
                return;
            }
            // no fallback to the default language: en-GB has no such file and must not load anything
            $lang->load(self::OVERLAY, JPATH_PLUGINS . '/system/webgbooking', $lang->getTag(), true, false);
        } catch (\Throwable $e) {
        }
    }

    public static function reset(): void
    {
        self::$formal = null;
    }
}
