<?php

/**
 * WebG Booking — YOOtheme module bootstrap.
 * Loaded into the YOOtheme Application by plg_system_webgbooking; registers the builder elements via the verified
 * `extend(Builder)` -> `addType()` mechanism (same pattern used by YOOtheme's own builder-joomla package on 5.0.35).
 * Since 0.37.0 it is a registry (ElementRegistry): the element of the core, the elements the packages bring, and a
 * placeholder with the same type name for a package whose licence is not valid.
 *
 * @license GNU General Public License version 2 or later
 */

namespace YOOtheme;

\defined('_JEXEC') or die;

use WebG\Plugin\System\Webgbooking\Service\ElementRegistry;
use YOOtheme\Builder;

return [
    'extend' => [
        Builder::class => function (Builder $builder) {
            $elements = [['name' => 'wgb_booking', 'path' => __DIR__ . '/elements/booking/element.php']];
            try {
                $elements = ElementRegistry::all(__DIR__);
            } catch (\Throwable $e) {
                // the core element is always registered
            }
            foreach ($elements as $el) {
                $builder->addType($el['name'], $el['path']);
            }
        },
    ],
];
