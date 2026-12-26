<?php

/**
 * @package     WebG Booking
 * @copyright   (C) 2026 Marco Galassi / WebG
 * @license     GNU General Public License version 2 or later; see LICENSE
 */

\defined('_JEXEC') or die;

echo htmlspecialchars((string) ($props['button_text'] ?? ''), ENT_QUOTES, 'UTF-8');
