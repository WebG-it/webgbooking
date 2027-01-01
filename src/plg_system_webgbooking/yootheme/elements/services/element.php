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
    'name'      => 'wgb_services',
    'title'     => Text::_('PLG_SYSTEM_WEBGBOOKING_EL_SERVICES'),
    'group'     => 'WebG',
    'icon'      => '${url:images/cal.svg}',
    'iconSmall' => '${url:images/cal-sm.svg}',
    'element'   => true,
    'width'     => 400,
    'defaults'  => [
        'columns' => '3',
        'card_style' => 'card',
        'title_element' => 'h3',
        'show_description' => true,
        'show_duration' => true,
        'show_price' => true,
        'button_style' => 'primary',
        'margin_top' => 'default',
        'margin_bottom' => 'default',
    ],
    'templates' => [
        'render'  => __DIR__ . '/templates/template.php',
        'content' => __DIR__ . '/templates/content.php',
    ],
    'fields'    => [
        'only'             => ['label' => Text::_('PLG_SYSTEM_WEBGBOOKING_EL_SERVICES_ONLY'), 'description' => Text::_('PLG_SYSTEM_WEBGBOOKING_EL_SERVICES_ONLY_DESC'), 'type' => 'select', 'options' => ElementKit::services(), 'attrs' => ['multiple' => true, 'class' => 'uk-height-small']],
        'show_description' => ['label' => Text::_('PLG_SYSTEM_WEBGBOOKING_EL_SHOW'), 'type' => 'checkbox', 'text' => Text::_('PLG_SYSTEM_WEBGBOOKING_EL_SHOW_DESCRIPTION')],
        'show_duration'    => ['type' => 'checkbox', 'text' => Text::_('PLG_SYSTEM_WEBGBOOKING_EL_SHOW_DURATION')],
        'show_price'       => ['type' => 'checkbox', 'text' => Text::_('PLG_SYSTEM_WEBGBOOKING_EL_SHOW_PRICE')],
        'button_text'      => ['label' => Text::_('PLG_SYSTEM_WEBGBOOKING_EL_BUTTON_TEXT'), 'type' => 'text', 'source' => true],
    ] + ElementKit::searchFields() + ElementKit::cards() + ElementKit::button() + ElementKit::general(),
    'fieldset'  => ElementKit::fieldset(['only', 'show_description', 'show_duration', 'show_price', 'button_text', 'show_search', 'search_label', 'search_placeholder'], [
        ['label' => Text::_('PLG_SYSTEM_WEBGBOOKING_EL_CONTAINER'), 'fields' => ['columns', 'card_style', 'title_element']],
        ['label' => Text::_('PLG_SYSTEM_WEBGBOOKING_EL_BUTTON'), 'fields' => ['button_style', 'button_size', 'button_fullwidth']],
    ]),
];
