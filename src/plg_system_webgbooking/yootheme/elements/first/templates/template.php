<?php

/**
 * @package     WebG Booking
 * @copyright   (C) 2026 Marco Galassi / WebG
 * @license     GNU General Public License version 2 or later; see LICENSE
 */

use Joomla\CMS\Factory;
use Joomla\CMS\Language\Text;
use Joomla\CMS\Uri\Uri;
use Joomla\Database\DatabaseInterface;
use WebG\Plugin\System\Webgbooking\Availability\Planner;
use WebG\Plugin\System\Webgbooking\Booking\EventTypes;
use WebG\Plugin\System\Webgbooking\Booking\WidgetConfig;
use WebG\Plugin\System\Webgbooking\Extension\Webgbooking;
use WebG\Plugin\System\Webgbooking\Service\ElementKit;

\defined('_JEXEC') or die;

// A button that says the first opening of a service and goes straight to it. The time is asked by the page once it is open:
// a page kept in a cache never shows a time that is gone. Without an answer the button still books.
$type = EventTypes::get((int) ($props['event_type'] ?? 0));
if (!$type) {
    return;
}
$slug = strtolower(trim((string) ($props['event_operator'] ?? '')));
$oid  = $slug !== '' ? Planner::operatorIdBySlug(Factory::getContainer()->get(DatabaseInterface::class), (int) $type->id, $slug) : 0;
$at   = strtolower(trim((string) ($props['event_place'] ?? '')));
$pid  = WidgetConfig::placeId($type, $at, $oid);
$own  = trim((string) ($props['link'] ?? ''));
$href = $own !== '' && !preg_match('#^\s*(javascript|data|vbscript):#i', $own) ? $own : ElementKit::url((string) $type->slug, $oid > 0 ? $slug : '', $pid > 0 ? $at : '');
$w    = WidgetConfig::build(EventTypes::pageProps($type), ['etype' => (int) $type->id] + ($oid > 0 ? ['operator' => $oid] : []) + ($pid > 0 ? ['place' => $pid] : []));
$text = trim((string) ($props['button_text'] ?? '')) ?: Text::_('PLG_SYSTEM_WEBGBOOKING_DIRECT_BOOK');
$cfg  = [
    'url'    => $w['cfg']['ajaxUrl'] . '&action=next' . ($oid > 0 ? '&operator=' . $oid : '') . ($pid > 0 ? '&place=' . $pid : ''),
    'ev'     => $w['cfg']['ev'],
    'locale' => $w['cfg']['locale'],
    'text'   => Text::_('PLG_SYSTEM_WEBGBOOKING_FIRST_FREE'),
];
$e  = static fn($s) => htmlspecialchars((string) $s, ENT_QUOTES, 'UTF-8');
$el = $this->el('div', ['class' => ['wgb-first-el']]);
$js = Uri::root(true) . '/plugins/system/webgbooking/yootheme/elements/first/assets/first.js?' . Webgbooking::ASSET_VER;

?>
<?= $el($props, $attrs) ?>
    <a class="<?= $e(ElementKit::buttonClass($props)) ?>" href="<?= $e($href) ?>" data-wgb-first="<?= $e(json_encode($cfg, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES)) ?>"><?= $e($text) ?></a>
    <script src="<?= $e($js) ?>" defer></script>
</div>
