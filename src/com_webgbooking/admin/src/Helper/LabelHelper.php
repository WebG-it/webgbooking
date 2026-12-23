<?php

/**
 * @package     com_webgbooking
 * @copyright   (C) 2026 Marco Galassi / WebG
 * @license     GNU General Public License version 2 or later
 */

namespace WebG\Component\Webgbooking\Administrator\Helper;

\defined('_JEXEC') or die;

use Joomla\CMS\Language\Text;

/**
 * The words of the business in the panel (plan 8). The strings carry placeholders (%customer%, %customer_l%, %operator%...):
 * the plugin's Labels service fills them with the words of the chosen sector. When the plugin is not there the generic
 * words are used, so a placeholder is never shown.
 */
final class LabelHelper
{
    private const LABELS = '\WebG\Plugin\System\Webgbooking\Service\Labels';

    /** A language string with the words of the sector. */
    public static function text(string $key, ...$args): string
    {
        // placeholders first: sprintf would read "%customer_l%" as the conversion "%c"
        $t = self::fill(Text::_($key));

        return $args ? sprintf($t, ...$args) : $t;
    }

    public static function fill(string $text): string
    {
        if (strpos($text, '%') === false) {
            return $text;
        }
        if (class_exists(self::LABELS)) {
            return (self::LABELS)::fill($text);
        }
        $map = [];
        foreach (['operator', 'customer', 'location', 'resource', 'service'] as $w) {
            foreach ([$w => '', $w . 's' => 'S'] as $name => $pl) {
                $word = Text::_('COM_WEBGBOOKING_LABEL_GENERIC_' . strtoupper($w) . $pl);
                $map['%' . $name . '%']   = $word;
                $map['%' . $name . '_l%'] = mb_strtolower($word);
            }
        }

        return strtr($text, $map);
    }
}
