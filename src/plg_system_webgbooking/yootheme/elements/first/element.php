<?php

/**
 * @package     WebG Booking
 * @copyright   (C) 2026 Marco Galassi / WebG
 * @license     GNU General Public License version 2 or later; see LICENSE
 */

namespace YOOtheme;

\defined('_JEXEC') or die;

use Joomla\CMS\Language\Text;
use WebG\Plugin\System\Webgbooking\Service\ElementKit;

ElementKit::language();

return [
    'name'      => 'wgb_first',
    'title'     => Text::_('PLG_SYSTEM_WEBGBOOKING_EL_FIRST'),
    'group'     => 'WebG',
    'icon'      => '${url:images/cal.svg}',
    'iconSmall' => '${url:images/cal-sm.svg}',
    'element'   => true,
    'width'     => 400,
    'defaults'  => [
        'button_style' => 'primary',
        'margin_top' => 'default',
        'margin_bottom' => 'default',
    ],
    'templates' => [
        'render'  => __DIR__ . '/templates/template.php',
        'content' => __DIR__ . '/templates/content.php',
    ],
    'fields'    => [
        'event_type'     => ['label' => Text::_('PLG_SYSTEM_WEBGBOOKING_EL_SERVICE_PICK'), 'description' => Text::_('PLG_SYSTEM_WEBGBOOKING_EL_FIRST_DESC'), 'type' => 'select', 'options' => ElementKit::services(Text::_('PLG_SYSTEM_WEBGBOOKING_EL_PICK_ONE'))],
        'event_operator' => ['label' => Text::_('PLG_SYSTEM_WEBGBOOKING_EL_OPERATOR'), 'description' => Text::_('PLG_SYSTEM_WEBGBOOKING_EL_OPERATOR_DESC'), 'type' => 'select', 'options' => ElementKit::providers(Text::_('PLG_SYSTEM_WEBGBOOKING_EL_OPERATOR_NONE'))],
        'event_place'    => ['label' => Text::_('PLG_SYSTEM_WEBGBOOKING_EL_PLACE'), 'description' => Text::_('PLG_SYSTEM_WEBGBOOKING_EL_PLACE_DESC'), 'type' => 'select', 'options' => ElementKit::places(Text::_('PLG_SYSTEM_WEBGBOOKING_EL_OPERATOR_NONE'))],
        'link'           => ['label' => Text::_('PLG_SYSTEM_WEBGBOOKING_EL_FIRST_LINK'), 'description' => Text::_('PLG_SYSTEM_WEBGBOOKING_EL_FIRST_LINK_DESC'), 'type' => 'link', 'source' => true],
        'button_text'    => ['label' => Text::_('PLG_SYSTEM_WEBGBOOKING_EL_FIRST_TEXT'), 'description' => Text::_('PLG_SYSTEM_WEBGBOOKING_EL_FIRST_TEXT_DESC'), 'type' => 'text', 'source' => true],
    ] + ElementKit::button() + ElementKit::general(),
    'fieldset'  => ElementKit::fieldset(['event_type', 'event_operator', 'event_place', 'link', 'button_text'], [
        ['label' => Text::_('PLG_SYSTEM_WEBGBOOKING_EL_BUTTON'), 'fields' => ['button_style', 'button_size', 'button_fullwidth']],
    ]),
];
