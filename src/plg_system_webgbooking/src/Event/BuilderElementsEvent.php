<?php

/**
 * @package     WebG Booking
 * @copyright   (C) 2026 Marco Galassi / WebG
 * @license     GNU General Public License version 2 or later; see LICENSE
 */

namespace WebG\Plugin\System\Webgbooking\Event;

\defined('_JEXEC') or die;

/** "onWebgbookingBuilderElements": the packages say which YOOtheme builder elements they bring (type name and path of the element.php). */
final class BuilderElementsEvent extends BookingEvent
{
    public const NAME = 'onWebgbookingBuilderElements';

    /** @var array<int,array{pack:string,name:string,path:string}> */
    private array $elements = [];

    public function __construct()
    {
        parent::__construct(self::NAME, []);
    }

    /** $name is the builder type ("wgb_" + lower case letters, digits, underscore); $path the absolute path of its element.php. */
    public function add(string $pack, string $name, string $path): void
    {
        if (self::packOk($pack) && preg_match('/^wgb_[a-z0-9_]{1,40}$/', $name) && $name !== 'wgb_booking' && $path !== '') {
            $this->elements[$name] = ['pack' => $pack, 'name' => $name, 'path' => $path];
        }
    }

    /** @return array<int,array{pack:string,name:string,path:string}> */
    public function getElements(): array
    {
        return array_values($this->elements);
    }
}
