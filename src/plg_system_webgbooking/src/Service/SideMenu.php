<?php

/**
 * @package     WebG Booking
 * @copyright   (C) 2026 Marco Galassi / WebG
 * @license     GNU General Public License version 2 or later; see LICENSE
 */

namespace WebG\Plugin\System\Webgbooking\Service;

\defined('_JEXEC') or die;

use Joomla\CMS\Language\Text;
use Joomla\CMS\Menu\AdministratorMenuItem;
use Joomla\Input\Input;

/**
 * The component in the side menu of the administrator. Joomla lights up an entry only when the address of the page begins with the link of the entry:
 * a booking, a form or a screen of a package has an address of its own, and the menu stayed closed with nothing (or the home) selected. Here the
 * screens of the packages become entries, and the entry the page belongs to is marked with the branch it hangs from.
 */
final class SideMenu
{
    private const ROOT = 'index.php?option=com_webgbooking';

    /** The entry of the component a view or a controller belongs to. */
    private const BELONGS = [
        'booking' => 'bookings', 'bookings' => 'bookings', 'eventtype' => 'eventtypes', 'eventtypes' => 'eventtypes',
        'email' => 'emails', 'emails' => 'emails', 'google' => 'google',
    ];

    /** @param iterable<object> $items The entries of one level of the menu. */
    public static function apply(iterable $items, Input $input): void
    {
        $here = $input->getCmd('option', '') === 'com_webgbooking';
        foreach ($items as $item) {
            if (htmlspecialchars_decode((string) $item->link) !== self::ROOT) {
                continue;
            }
            $on   = null;
            $view = $here ? self::entryOf($input) : '';
            foreach ($item->getChildren() as $child) {
                if ($view !== '' && htmlspecialchars_decode((string) $child->link) === self::ROOT . '&view=' . $view) {
                    $on = $child;
                }
            }
            foreach (AdminMenu::items() as $i) {
                $child = new AdministratorMenuItem([
                    'title' => Labels::fill(Text::_($i['label'])), 'type' => 'component', 'link' => $i['link'], 'element' => 'com_webgbooking', 'class' => 'component',
                ]);
                $item->addChild($child);
                if ($here && $input->getCmd('pack', '') !== '' && AdminMenu::isOn($i)) {
                    $on = $child;
                }
            }
            if ($here) {
                // a page nobody claims still belongs to the component: the branch is open all the same
                for ($node = $on ?? $item; $node !== null; $node = $node->getParent()) {
                    $node->active = true;
                }
            }
        }
    }

    private static function entryOf(Input $input): string
    {
        if ($input->getCmd('pack', '') !== '') {
            return '';
        }
        $view = $input->getCmd('view', '');
        if ($view === '') {
            $view = strstr($input->getCmd('task', ''), '.', true) ?: 'bookings';
        }

        return self::BELONGS[$view] ?? 'bookings';
    }
}
