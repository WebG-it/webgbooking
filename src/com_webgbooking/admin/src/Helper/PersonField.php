<?php

/**
 * @package     com_webgbooking
 * @copyright   (C) 2026 Marco Galassi / WebG
 * @license     GNU General Public License version 2 or later
 */

namespace WebG\Component\Webgbooking\Administrator\Helper;

\defined('_JEXEC') or die;

use Joomla\CMS\Factory;
use Joomla\CMS\Language\Text;
use Joomla\CMS\Router\Route;

/**
 * Who is already known, while the name, the email or the phone is typed: the attributes for the form (or the part of it) that holds the three fields,
 * each marked data-wgb-p="name|email|phone". It loads the script; without the script the form works as any other.
 */
final class PersonField
{
    public static function attributes(): string
    {
        $wa = Factory::getApplication()->getDocument()->getWebAssetManager();
        $wa->getRegistry()->addExtensionRegistryFile('com_webgbooking');
        $wa->useStyle('com_webgbooking.people')->useScript('com_webgbooking.people');
        $h = 'data-wgb-person="' . self::esc(Route::_('index.php?option=com_webgbooking&task=booking.people', false)) . '"';
        foreach (['near', 'same', 'use', 'linked', 'list'] as $k) {
            $h .= ' data-t-' . $k . '="' . self::esc(LabelHelper::text('COM_WEBGBOOKING_P_' . strtoupper($k))) . '"';
        }

        return $h;
    }

    private static function esc(string $s): string
    {
        return htmlspecialchars($s, ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8');
    }
}
