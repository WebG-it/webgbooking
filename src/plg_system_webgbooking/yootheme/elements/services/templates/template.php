<?php

/**
 * @package     WebG Booking
 * @copyright   (C) 2026 Marco Galassi / WebG
 * @license     GNU General Public License version 2 or later; see LICENSE
 */

use Joomla\CMS\Factory;
use Joomla\CMS\Language\Text;
use WebG\Plugin\System\Webgbooking\Booking\EventTypes;
use WebG\Plugin\System\Webgbooking\Booking\WidgetConfig;
use WebG\Plugin\System\Webgbooking\Extension\Webgbooking;
use WebG\Plugin\System\Webgbooking\Service\ElementKit;

\defined('_JEXEC') or die;

// The services as cards, each with the way to its own booking page. Chosen one by one, or all those of the public list.
$only = array_filter(array_map('intval', (array) ($props['only'] ?? [])));
$rows = $only ? array_filter(array_map(static fn(int $id) => EventTypes::get($id), array_values($only))) : EventTypes::listed();
if (!$rows) {
    return;
}
$e    = static fn($s) => htmlspecialchars((string) $s, ENT_QUOTES, 'UTF-8');
$tag  = ElementKit::headingTag($props);
$lang = Factory::getApplication()->getLanguage()->getTag();
$text = trim((string) ($props['button_text'] ?? '')) ?: Text::_('PLG_SYSTEM_WEBGBOOKING_DIRECT_BOOK');
$el   = $this->el('div', ['class' => ['wgb-services']]);
// 0.40.0: the search field; a service is found also by the names of the people who take it. 0.40.2: also by its keywords and its
// category, and by the name of the person when only one takes it (never the default calendar of a site without people)
$find = ElementKit::search($props, 'svc' . ($attrs['id'] ?? spl_object_id($this)), trim((string) ($props['search_label'] ?? '')) ?: Text::_('PLG_SYSTEM_WEBGBOOKING_EL_SEARCH_SERVICES_LABEL'), Text::_('PLG_SYSTEM_WEBGBOOKING_EL_SEARCH_SERVICES_PH'));
$who  = static function (int $id) use ($find): array {
    if ($find === '') {
        return [];
    }
    try {
        $ops = \WebG\Plugin\System\Webgbooking\Availability\Planner::operators(Factory::getContainer()->get(\Joomla\Database\DatabaseInterface::class), $id);
        if (\count($ops) === 1 && !empty($ops[0]->is_default)) {
            return [];
        }

        return array_map(static fn(object $o): string => (string) ($o->title ?? ''), $ops);
    } catch (\Throwable $e) {
        return [];
    }
};

?>
<?= $el($props, $attrs) ?>
    <?= $find ?>
    <div class="<?= ElementKit::gridClass($props) ?>" uk-grid>
        <?php foreach ($rows as $r) :
            [$price] = WidgetConfig::priceCfg(EventTypes::props($r));
            $min     = (int) ($r->duration ?? 0) ?: (int) WidgetConfig::pluginParams()->get('slot_duration', 30);
            $meta    = ElementKit::meta([
                !empty($props['show_duration']) ? $min . ' ' . Text::_('PLG_SYSTEM_WEBGBOOKING_MINUTES') : '',
                !empty($props['show_price']) && !empty($price['amt']) ? Webgbooking::formatAmount((int) $price['amt'], (string) $price['cur'], $lang) : '',
            ]);
            $about   = trim((string) ($r->description ?? ''));
            ?>
            <div<?= $find !== '' ? ElementKit::findAttr(array_merge([$r->title, (string) ($r->keywords ?? ''), (string) ($r->category ?? '')], $who((int) $r->id), [$about])) : '' ?>>
                <div class="<?= ElementKit::cardClass($props) ?> uk-flex uk-flex-column">
                    <<?= $tag ?> class="el-title uk-card-title uk-margin-remove-bottom"><?= $e($r->title) ?></<?= $tag ?>>
                    <?php if ($meta !== '') : ?><div class="el-meta uk-text-meta uk-margin-small-top"><?= $meta ?></div><?php endif ?>
                    <?php if (!empty($props['show_description']) && $about !== '') : ?><div class="el-content uk-margin-small-top"><?= nl2br($e(strip_tags($about))) ?></div><?php endif ?>
                    <div class="uk-margin-top uk-margin-auto-top uk-padding-small uk-padding-remove-horizontal uk-padding-remove-bottom"><a class="el-link <?= $e(ElementKit::buttonClass($props)) ?>" href="<?= $e(ElementKit::url((string) $r->slug)) ?>" aria-label="<?= $e($text . ': ' . $r->title) ?>"><?= $e($text) ?></a></div>
                </div>
            </div>
        <?php endforeach ?>
    </div>
</div>
