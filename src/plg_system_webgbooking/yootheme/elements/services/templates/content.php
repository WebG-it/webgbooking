<?php

/**
 * @package     WebG Booking
 * @copyright   (C) 2026 Marco Galassi / WebG
 * @license     GNU General Public License version 2 or later; see LICENSE
 */

use WebG\Plugin\System\Webgbooking\Booking\EventTypes;

\defined('_JEXEC') or die;

$only = array_filter(array_map('intval', (array) ($props['only'] ?? [])));
$rows = $only ? array_filter(array_map(static fn(int $id) => EventTypes::get($id), array_values($only))) : EventTypes::listed();

?>
<?php if ($rows) : ?>
<ul>
    <?php foreach ($rows as $r) : ?><li><?= htmlspecialchars((string) $r->title, ENT_QUOTES, 'UTF-8') ?></li><?php endforeach ?>
</ul>
<?php endif ?>
