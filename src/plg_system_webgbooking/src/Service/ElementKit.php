<?php

/**
 * @package     WebG Booking
 * @copyright   (C) 2026 Marco Galassi / WebG
 * @license     GNU General Public License version 2 or later; see LICENSE
 */

namespace WebG\Plugin\System\Webgbooking\Service;

\defined('_JEXEC') or die;

use Joomla\CMS\Factory;
use Joomla\CMS\Language\Text;
use Joomla\Database\DatabaseInterface;
use WebG\Plugin\System\Webgbooking\Booking\EventTypes;
use WebG\Plugin\System\Webgbooking\Booking\Settings;

/**
 * What the elements of the YOOtheme builder have in common, for the core and for the packages: the choices read from the
 * database, the fields that repeat (columns, card, button), the ones every native element has, and the link of a service.
 */
final class ElementKit
{
    /** The language of the plugin, asked by every element.php (the builder may load it before anything else). */
    public static function language(): void
    {
        try {
            Factory::getApplication()->getLanguage()->load('plg_system_webgbooking', JPATH_PLUGINS . '/system/webgbooking');
            Tone::apply(Factory::getApplication()->getLanguage());
        } catch (\Throwable $e) {
        }
    }

    /** "Title (slug)" => id of the published services, after the first line. */
    public static function services(string $first = ''): array
    {
        $out = $first !== '' ? [$first => ''] : [];
        foreach (EventTypes::choices() as $id => $label) {
            $out[$label] = (string) $id;
        }

        return $out;
    }

    /** Name => short address of the active providers, after the first line. */
    public static function providers(string $first): array
    {
        $out = [$first => ''];
        try {
            $db = Factory::getContainer()->get(DatabaseInterface::class);
            foreach ($db->setQuery($db->getQuery(true)->select($db->quoteName(['title', 'slug']))->from($db->quoteName('#__webgbooking_operators'))
                ->where($db->quoteName('state') . ' = 1')->order($db->quoteName('ordering') . ', ' . $db->quoteName('title')))->loadObjectList() ?: [] as $o) {
                $label = (string) $o->title;
                $out[isset($out[$label]) ? $label . ' (' . $o->slug . ')' : $label] = (string) $o->slug;
            }
        } catch (\Throwable $e) {
        }

        return $out;
    }

    /** The address where a service is booked: the page chosen in the element, else its own direct page. */
    public static function url(string $slug, string $provider = ''): string
    {
        $path = (string) Settings::all()->get('direct_path', '');
        $url  = EventTypes::publicUrl($slug, $path);
        if ($provider === '') {
            return $url;
        }

        return $url . (str_contains($url, '?') ? '&operator=' . rawurlencode($provider) : '/' . rawurlencode($provider));
    }

    /** "30 min · 80,00 €", from the parts the element shows. */
    public static function meta(array $parts): string
    {
        return implode(' &middot; ', array_map(static fn($s) => htmlspecialchars((string) $s, ENT_QUOTES, 'UTF-8'), array_filter($parts, static fn($s) => trim((string) $s) !== '')));
    }

    /** The class of the button, from the fields of button(). */
    public static function buttonClass(array $props): string
    {
        $style = \in_array($props['button_style'] ?? '', ['default', 'primary', 'secondary', 'text'], true) ? $props['button_style'] : 'primary';
        $size  = \in_array($props['button_size'] ?? '', ['small', 'large'], true) ? ' uk-button-' . $props['button_size'] : '';

        return 'uk-button uk-button-' . $style . $size . (!empty($props['button_fullwidth']) ? ' uk-width-1-1' : '');
    }

    /** The class of the grid, from the fields of cards(). */
    public static function gridClass(array $props): string
    {
        $n = static fn($v, int $def): int => \in_array((int) $v, [1, 2, 3, 4], true) ? (int) $v : $def;

        return 'uk-grid uk-grid-medium uk-grid-match uk-child-width-1-1 uk-child-width-1-' . min(2, $n($props['columns'] ?? 3, 3)) . '@s uk-child-width-1-' . $n($props['columns'] ?? 3, 3) . '@m';
    }

    public static function cardClass(array $props): string
    {
        return ['card' => 'uk-card uk-card-default uk-card-body', 'primary' => 'uk-card uk-card-primary uk-card-body', 'secondary' => 'uk-card uk-card-secondary uk-card-body', 'plain' => 'uk-panel'][$props['card_style'] ?? 'card'] ?? 'uk-card uk-card-default uk-card-body';
    }

    /** The heading tag of the cards. */
    public static function headingTag(array $props): string
    {
        return \in_array($props['title_element'] ?? '', ['h2', 'h3', 'h4', 'div'], true) ? $props['title_element'] : 'h3';
    }

    public static function cards(): array
    {
        $t = static fn(string $k): string => Text::_('PLG_SYSTEM_WEBGBOOKING_EL_' . $k);

        return [
            'columns'       => ['label' => $t('COLUMNS'), 'type' => 'select', 'options' => ['1' => '1', '2' => '2', '3' => '3', '4' => '4']],
            'card_style'    => ['label' => $t('CONTAINER_STYLE'), 'type' => 'select', 'options' => [$t('CARD_DEFAULT') => 'card', $t('CARD_PRIMARY') => 'primary', $t('CARD_SECONDARY') => 'secondary', $t('PLAIN_NO_CARD') => 'plain']],
            'title_element' => ['label' => $t('TITLE_TAG'), 'type' => 'select', 'options' => ['h2' => 'h2', 'h3' => 'h3', 'h4' => 'h4', 'div' => 'div']],
        ];
    }

    public static function button(): array
    {
        $t = static fn(string $k): string => Text::_('PLG_SYSTEM_WEBGBOOKING_EL_' . $k);

        return [
            'button_style'     => ['label' => $t('BUTTON_STYLE'), 'type' => 'select', 'options' => [$t('DEFAULT') => 'default', $t('PRIMARY') => 'primary', $t('SECONDARY') => 'secondary', $t('BUTTON_TEXT_STYLE') => 'text']],
            'button_size'      => ['label' => $t('BUTTON_SIZE'), 'type' => 'select', 'options' => [$t('SMALL') => 'small', $t('DEFAULT') => '', $t('LARGE') => 'large']],
            'button_fullwidth' => ['type' => 'checkbox', 'text' => $t('FULL_WIDTH_BUTTON')],
        ];
    }

    /** The fields every native element has (margins, width, alignment, animation, visibility, id, class, css). */
    public static function general(): array
    {
        $out = [];
        foreach (['margin_top', 'margin_bottom', 'maxwidth', 'maxwidth_breakpoint', 'block_align', 'block_align_breakpoint', 'block_align_fallback', 'text_align', 'text_align_breakpoint', 'text_align_fallback', 'animation', '_parallax_button', 'visibility', 'name', 'status', 'source', 'id'] as $k) {
            $out[$k] = '${builder.' . $k . '}';
        }

        return $out + [
            'class'      => '${builder.cls}',
            'attributes' => '${builder.attrs}',
            'css'        => [
                'label'  => Text::_('PLG_SYSTEM_WEBGBOOKING_EL_CSS'), 'description' => Text::_('PLG_SYSTEM_WEBGBOOKING_EL_CUSTOM_CSS_SELECTOR_PREFIXED'),
                'type'   => 'editor', 'editor' => 'code', 'mode' => 'css', 'attrs' => ['debounce' => 500, 'hints' => ['.el-element']], 'source' => true,
            ],
            'transform'  => '${builder.transform}',
        ];
    }

    /**
     * The three tabs of the panel, as the native elements have them.
     *
     * @param   list<string>                                 $content  the fields of the first tab
     * @param   list<array{label:string,fields:list<string>}> $groups   the groups of the second one, before "General"
     */
    public static function fieldset(array $content, array $groups): array
    {
        $settings = [];
        foreach ($groups as $g) {
            $settings[] = ['label' => $g['label'], 'type' => 'group', 'divider' => true, 'fields' => $g['fields']];
        }
        $settings[] = [
            'label'  => Text::_('PLG_SYSTEM_WEBGBOOKING_EL_GENERAL'), 'type' => 'group',
            'fields' => ['margin_top', 'margin_bottom', 'maxwidth', 'maxwidth_breakpoint', 'block_align', 'block_align_breakpoint', 'block_align_fallback', 'text_align', 'text_align_breakpoint', 'text_align_fallback', 'animation', '_parallax_button', 'visibility'],
        ];

        return ['default' => ['type' => 'tabs', 'fields' => [
            ['title' => Text::_('PLG_SYSTEM_WEBGBOOKING_EL_CONTENT'), 'fields' => $content],
            ['title' => Text::_('PLG_SYSTEM_WEBGBOOKING_EL_SETTINGS'), 'fields' => $settings],
            '${builder.advanced}',
        ]]];
    }

    /**
     * 0.40.0. The search field of a list of cards (services, providers): the visitor writes what he needs ("cardiologica", a surname) and the
     * cards that do not match hide. Only on the page: no request to the server, the cards are already there. $label is the visible label.
     * Each card to filter carries data-wgb-find="<words>" (see findAttr). Empty string when the element has the search switched off.
     */
    public static function search(array $props, string $id, string $label, string $placeholder): string
    {
        if (empty($props['show_search'])) {
            return '';
        }
        $e   = static fn($s) => htmlspecialchars((string) $s, ENT_QUOTES, 'UTF-8');
        static $n = 0;
        $id  = 'wgbf-' . preg_replace('/[^a-z0-9]/', '', strtolower($id)) . '-' . (++$n);   // two lists in one page: two fields, two ids
        $ph  = trim((string) ($props['search_placeholder'] ?? '')) ?: $placeholder;
        $out = '<div class="uk-margin wgb-find" data-wgb-find-box>'
            . '<label class="uk-form-label" for="' . $e($id) . '">' . $e($label) . '</label>'
            . '<div class="uk-inline uk-width-1-1 uk-margin-small-top"><span class="uk-form-icon" uk-icon="icon: search" aria-hidden="true"></span>'
            . '<input class="uk-input uk-form-large" type="search" id="' . $e($id) . '" placeholder="' . $e($ph) . '" autocomplete="off" data-wgb-find-input></div>'
            . '<p class="uk-text-meta uk-margin-small-top" role="status" aria-live="polite" data-wgb-find-none hidden>' . $e(Text::_('PLG_SYSTEM_WEBGBOOKING_EL_SEARCH_NONE')) . '</p>'
            . '</div>';
        if (empty($GLOBALS['__wgbFind'])) {
            $GLOBALS['__wgbFind'] = true;
            $src  = \Joomla\CMS\Uri\Uri::root(true) . '/plugins/system/webgbooking/yootheme/elements/booking/assets/find.js?' . \WebG\Plugin\System\Webgbooking\Extension\Webgbooking::ASSET_VER;
            $out .= '<script src="' . $e($src) . '" defer></script>';
        }

        return $out;
    }

    /** The words a card is found by: written once, lower case and without accents in the browser. */
    public static function findAttr(array $words): string
    {
        $txt = trim((string) preg_replace('/\s+/u', ' ', strip_tags(implode(' ', array_map('strval', $words)))));

        return ' data-wgb-find="' . htmlspecialchars(mb_substr($txt, 0, 6000), ENT_QUOTES, 'UTF-8') . '"';
    }

    /**
     * 0.40.3. Marks a second list of cards of the same page (the providers of a package) that follows the search field of the services:
     * its cards carry findAttr() and have no field of their own. The script is the one of the services search: without that field on the
     * page the cards simply stay all there. A package also reads the presence of this method to know that the nucleus can do it.
     */
    public static function followAttr(): string
    {
        return ' data-wgb-find-follow';
    }

    /** The two fields of the search, for the element panels. */
    public static function searchFields(): array
    {
        $t = static fn(string $k): string => Text::_('PLG_SYSTEM_WEBGBOOKING_EL_' . $k);

        return [
            'show_search'        => ['label' => $t('SEARCH'), 'description' => $t('SEARCH_DESC'), 'type' => 'checkbox', 'text' => $t('SEARCH_SHOW')],
            'search_label'       => ['label' => $t('SEARCH_LABEL'), 'type' => 'text', 'show' => 'show_search'],
            'search_placeholder' => ['label' => $t('SEARCH_PLACEHOLDER'), 'type' => 'text', 'show' => 'show_search'],
        ];
    }
}
