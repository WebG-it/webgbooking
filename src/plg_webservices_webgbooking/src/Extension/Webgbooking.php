<?php

/**
 * @package     WebG Booking
 * @copyright   (C) 2026 Marco Galassi / WebG
 * @license     GNU General Public License version 2 or later; see LICENSE
 */

namespace WebG\Plugin\WebServices\Webgbooking\Extension;

\defined('_JEXEC') or die;

use Joomla\CMS\Event\Application\BeforeApiRouteEvent;
use Joomla\CMS\Plugin\CMSPlugin;
use Joomla\Event\SubscriberInterface;
use Joomla\Router\Route;

/** Adds the addresses of WebG Booking to the web services of Joomla (api/index.php/v1/webgbooking/...). Switched off, they do not exist. */
final class Webgbooking extends CMSPlugin implements SubscriberInterface
{
    public static function getSubscribedEvents(): array
    {
        return ['onBeforeApiRoute' => 'onBeforeApiRoute'];
    }

    public function onBeforeApiRoute(BeforeApiRouteEvent $event): void
    {
        $d = ['component' => 'com_webgbooking', 'public' => false];
        $b = 'v1/webgbooking/';
        $event->getRouter()->addRoutes([
            new Route(['GET'], $b . 'bookings', 'bookings.displayList', [], $d),
            new Route(['GET'], $b . 'bookings/:id', 'bookings.displayItem', ['id' => '(\d+)'], $d),
            new Route(['POST'], $b . 'bookings', 'bookings.add', [], $d),
            new Route(['PATCH'], $b . 'bookings/:id', 'bookings.edit', ['id' => '(\d+)'], $d),
            new Route(['GET'], $b . 'services', 'structure.services', [], $d),
            new Route(['GET'], $b . 'operators', 'structure.operators', [], $d),
            new Route(['GET'], $b . 'places', 'structure.places', [], $d),
            new Route(['GET'], $b . 'slots', 'structure.slots', [], $d),
            new Route(['GET'], $b . 'report', 'report.display', [], $d),
        ]);
    }
}
