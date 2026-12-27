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
use Joomla\CMS\Router\Route;
use WebG\Plugin\System\Webgbooking\Event\AdminMenuEvent;

/** The entries the packages add to the component's navigation. Nothing is drawn when no package adds one. */
final class AdminMenu
{
    /** @return array<int,array{pack:string,label:string,link:string,current:?bool}> */
    public static function items(): array
    {
        if (!Events::listening(AdminMenuEvent::NAME)) {
            return [];
        }

        $items = Events::dispatch(new AdminMenuEvent())->getItems();
        // the page of the packages: only where there is one, so that a site without packages sees nothing new
        if (Capabilities::declared() && Factory::getApplication()->getIdentity()?->authorise('core.admin', 'com_webgbooking')) {
            $items[] = ['pack' => '', 'label' => 'COM_WEBGBOOKING_PACKS_MENU', 'link' => 'index.php?option=com_webgbooking&view=packs', 'current' => null];
        }

        return $items;
    }

    /** A small navigation strip for the top of the admin lists; '' without entries. */
    public static function render(): string
    {
        $items = self::items();
        if (!$items) {
            return '';
        }
        $h = '<nav class="mb-3" aria-label="WebG Booking"><ul class="nav nav-tabs">';
        foreach ($items as $i) {
            $on = self::isOn($i);
            $h .= '<li class="nav-item"><a class="nav-link' . ($on ? ' active fw-bold" aria-current="page' : '') . '" href="' . htmlspecialchars(Route::_($i['link'], false), ENT_QUOTES, 'UTF-8') . '">'
                . htmlspecialchars(Labels::fill(Text::_($i['label'])), ENT_QUOTES, 'UTF-8') . '</a></li>';
        }

        return $h . '</ul></nav>';
    }

    /** Is this entry the screen on display? The package may say it; else the view is compared. @param array{link:string,current?:?bool} $item */
    public static function isOn(array $item): bool
    {
        return $item['current'] ?? self::isCurrent($item['link']);
    }

    /** Is this entry the screen on display? The form of one item ("operator") belongs to the entry of its list ("operators"). */
    private static function isCurrent(string $link): bool
    {
        parse_str((string) parse_url($link, PHP_URL_QUERY), $q);
        $view = \is_string($q['view'] ?? null) ? $q['view'] : '';
        if ($view === '') {
            return false;
        }
        $input = Factory::getApplication()->getInput();
        $now   = $input->getCmd('view', '');

        return $input->getCmd('pack', '') === ($q['pack'] ?? '') && ($now === $view || $now . 's' === $view);
    }
}
