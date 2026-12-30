<?php

/**
 * @package     com_webgbooking
 * @copyright   (C) 2026 Marco Galassi / WebG
 * @license     GNU General Public License version 2 or later
 */

\defined('_JEXEC') or die;

use Joomla\CMS\Language\Text;
use Joomla\CMS\Layout\LayoutHelper;
use WebG\Plugin\System\Webgbooking\Service\AdminMenu;

echo class_exists(AdminMenu::class) ? AdminMenu::render() : ''; // entries the packages add
?>
<div class="p-3" id="wgbPacks" style="max-width:820px">
    <p><?php echo Text::_('COM_WEBGBOOKING_PACKS_INTRO'); ?></p>
    <dl>
        <?php foreach ($this::PACKS as $name => $title) : ?>
            <dt><?php echo $this->escape($title); ?></dt>
            <dd><?php echo Text::_('COM_WEBGBOOKING_PACKS_WHAT_' . strtoupper($name)); ?><?php if ($name === 'clinica' && $this->studioFirst) : ?> <strong id="wgbStudioFirst"><?php echo Text::_('COM_WEBGBOOKING_PACKS_STUDIO_FIRST'); ?></strong><?php endif; ?></dd>
        <?php endforeach; ?>
    </dl>
    <?php if ($this->library) : ?>
        <?php echo LayoutHelper::render('webglicense.packs', ['product' => $this::PRODUCT, 'packs' => $this::PACKS], JPATH_LIBRARIES . '/webglicense/layouts'); ?>
    <?php else : ?>
        <div class="alert alert-info"><?php echo Text::_('COM_WEBGBOOKING_PACKS_NO_LIBRARY'); ?></div>
    <?php endif; ?>
    <p class="text-muted"><?php echo Text::_('COM_WEBGBOOKING_PACKS_HOW'); ?> <a href="https://www.webg.it" target="_blank" rel="noopener">WebG</a></p>
</div>
