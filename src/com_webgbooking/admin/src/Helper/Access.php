<?php

/**
 * @package     com_webgbooking
 * @copyright   (C) 2026 Marco Galassi / WebG
 * @license     GNU General Public License version 2 or later
 */

namespace WebG\Component\Webgbooking\Administrator\Helper;

\defined('_JEXEC') or die;

use Joomla\CMS\Access\Exception\NotAllowed;
use Joomla\CMS\Factory;
use Joomla\CMS\Language\Text;

/**
 * Who may open the screens that are not about bookings. Asked by the views themselves, so no task of any controller goes around it: a user who only has
 * the agenda of one operator (core.manage and a permission on that operator) has nothing to do there.
 */
final class Access
{
    public const STRUCTURE = ['core.admin', 'core.create', 'core.edit', 'core.edit.state', 'core.delete', 'webgbooking.structure'];

    /** Event types and emails: whoever may change something in the component. */
    public static function structure(): void
    {
        self::any(self::STRUCTURE);
    }

    /** The Google account every booking is written to: only who administers the component, as in GoogleController. */
    public static function admin(): void
    {
        self::any(['core.admin']);
    }

    private static function any(array $actions): void
    {
        $user = Factory::getApplication()->getIdentity();
        foreach ($actions as $a) {
            if ($user !== null && $user->authorise($a, 'com_webgbooking')) {
                return;
            }
        }
        throw new NotAllowed(Text::_('JERROR_ALERTNOAUTHOR'), 403);
    }
}
