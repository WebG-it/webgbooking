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
        $n = ['id' => '\d+']; // no brackets: the router adds its own, and with more than one variable a second pair would shift them
        $p = ['pack' => '[a-z][a-z0-9]*', 'resource' => '[a-z]+'];
        $event->getRouter()->addRoutes([
            new Route(['GET'], $b . 'bookings', 'bookings.displayList', [], $d),
            new Route(['GET'], $b . 'bookings/:id', 'bookings.displayItem', ['id' => '(\d+)'], $d),
            new Route(['POST'], $b . 'bookings', 'bookings.add', [], $d),
            new Route(['PATCH'], $b . 'bookings/:id', 'bookings.edit', ['id' => '(\d+)'], $d),
            new Route(['GET'], $b . 'bookings/:id/slots', 'bookings.slots', $n, $d),
            new Route(['GET'], $b . 'bookings/:id/history', 'bookings.history', $n, $d),
            new Route(['GET'], $b . 'people', 'bookings.people', [], $d),
            new Route(['GET'], $b . 'overview', 'bookings.overview', [], $d),
            new Route(['GET'], $b . 'services', 'structure.services', [], $d),
            new Route(['GET'], $b . 'services/:id', 'services.displayItem', $n, $d),
            new Route(['POST'], $b . 'services', 'services.add', [], $d),
            new Route(['PATCH'], $b . 'services/:id', 'services.edit', $n, $d),
            new Route(['DELETE'], $b . 'services/:id', 'services.delete', $n, $d),
            new Route(['GET'], $b . 'operators', 'structure.operators', [], $d),
            new Route(['GET'], $b . 'places', 'structure.places', [], $d),
            new Route(['GET'], $b . 'slots', 'structure.slots', [], $d),
            new Route(['GET'], $b . 'report', 'report.display', [], $d),
            new Route(['GET'], $b . 'status', 'monitor.status', [], $d),
            new Route(['POST'], $b . 'status/retry', 'monitor.retry', [], $d),
            new Route(['GET'], $b . 'activity', 'monitor.activity', [], $d),
            // what belongs to a package is answered by the package: without it these addresses are not there
            new Route(['GET', 'POST'], $b . 'packs/:pack/:resource', 'packs.handle', $p, $d),
            new Route(['GET', 'PATCH', 'DELETE'], $b . 'packs/:pack/:resource/:id', 'packs.handle', $p + $n, $d),
            new Route(['GET', 'PATCH'], $b . 'packs/:pack/:resource/:id/:part', 'packs.handle', $p + $n + ['part' => '[a-z]+'], $d),
        ]);
    }
}
