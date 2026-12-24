<?php

/**
 * @package     WebG Booking
 * @copyright   (C) 2026 Marco Galassi / WebG
 * @license     GNU General Public License version 2 or later; see LICENSE
 */

namespace WebG\Plugin\System\Webgbooking\Event;

\defined('_JEXEC') or die;

/** "onWebgbookingAdminMenu": the packages add their entries to the component's navigation (Agenda, Operators, Locations ...). */
final class AdminMenuEvent extends BookingEvent
{
    public const NAME = 'onWebgbookingAdminMenu';

    /** @var array<int,array{pack:string,label:string,link:string,current:?bool}> */
    private array $items = [];

    public function __construct()
    {
        parent::__construct(self::NAME, []);
    }

    /** $label is a language key or a plain text; $link an admin address of the component ("index.php?option=com_webgbooking&task=pack.display&pack=studio&view=agenda"). $current: is it the screen on display? null = the component compares the view. */
    public function add(string $pack, string $label, string $link, ?bool $current = null): void
    {
        if (self::packOk($pack) && $label !== '' && ($link === 'index.php?option=com_webgbooking' || str_starts_with($link, 'index.php?option=com_webgbooking&'))) {
            $this->items[] = ['pack' => $pack, 'label' => mb_substr($label, 0, 120), 'link' => $link, 'current' => $current];
        }
    }

    /** @return array<int,array{pack:string,label:string,link:string,current:?bool}> */
    public function getItems(): array
    {
        return $this->items;
    }
}
