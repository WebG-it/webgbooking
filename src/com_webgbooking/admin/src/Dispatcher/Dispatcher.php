<?php

/**
 * @package     WebG Booking
 * @copyright   (C) 2026 Marco Galassi / WebG
 * @license     GNU General Public License version 2 or later; see LICENSE
 */

namespace WebG\Component\Webgbooking\Administrator\Dispatcher;

\defined('_JEXEC') or die;

use Joomla\CMS\Dispatcher\ComponentDispatcher;

/** One style for every screen of the component, those of the packages included. */
class Dispatcher extends ComponentDispatcher
{
    public function dispatch()
    {
        $doc = $this->app->getDocument();
        if ($doc->getType() === 'html') {
            $wa = $doc->getWebAssetManager();
            $wa->getRegistry()->addExtensionRegistryFile('com_webgbooking');
            $wa->useStyle('com_webgbooking.admin');
        }

        parent::dispatch();
    }
}
