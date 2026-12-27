<?php

/**
 * @package     plg_system_webgbooking
 * @copyright   (C) 2026 Marco Galassi / WebG
 * @license     GNU General Public License version 2 or later
 *
 * Install script: creates the bookings table (install + update, idempotent) and
 * enables the plugin on first install only (updates leave the state untouched).
 */

\defined('_JEXEC') or die;

use Joomla\CMS\Factory;
use Joomla\CMS\Installer\InstallerAdapter;
use Joomla\CMS\Installer\InstallerScriptInterface;
use Joomla\Database\DatabaseInterface;

return new class () implements InstallerScriptInterface {
    public function install(InstallerAdapter $adapter): bool
    {
        return true;
    }

    public function update(InstallerAdapter $adapter): bool
    {
        return true;
    }

    public function uninstall(InstallerAdapter $adapter): bool
    {
        return true;
    }

    public function preflight(string $type, InstallerAdapter $adapter): bool
    {
        return true;
    }

    public function postflight(string $type, InstallerAdapter $adapter): bool
    {
        if ($type !== 'install' && $type !== 'update') {
            return true;
        }

        $problems = [];

        try {
            $db = Factory::getContainer()->get(DatabaseInterface::class);

            $db->setQuery(
                'CREATE TABLE IF NOT EXISTS ' . $db->quoteName('#__webgbooking_bookings') . ' ('
                . $db->quoteName('id') . ' INT UNSIGNED NOT NULL AUTO_INCREMENT,'
                . $db->quoteName('created') . ' DATETIME NOT NULL,'
                . $db->quoteName('booking_date') . ' DATE NOT NULL,'
                . $db->quoteName('booking_time') . ' VARCHAR(5) NOT NULL,'
                . $db->quoteName('customer_name') . ' VARCHAR(190) NOT NULL,'
                . $db->quoteName('customer_email') . ' VARCHAR(190) NOT NULL,'
                . $db->quoteName('customer_phone') . ' VARCHAR(60) NULL,'
                . $db->quoteName('notes') . ' TEXT NULL,'
                . $db->quoteName('status') . " VARCHAR(20) NOT NULL DEFAULT 'pending',"
                . $db->quoteName('source_url') . ' VARCHAR(255) NULL,'
                . $db->quoteName('meeting_url') . ' VARCHAR(255) NULL,'
                . $db->quoteName('guest_email') . ' VARCHAR(190) NULL,'
                . $db->quoteName('manage_token') . ' VARCHAR(64) NULL,'
                . $db->quoteName('google_event_id') . ' VARCHAR(255) NULL,'
                . $db->quoteName('updated') . ' DATETIME NULL,'
                . $db->quoteName('seq') . ' INT NOT NULL DEFAULT 0,'
                . $db->quoteName('custom_data') . ' TEXT NULL,'
                . $db->quoteName('duration_min') . ' INT NULL,'
                . $db->quoteName('buffer_before') . ' INT NULL,'
                . $db->quoteName('buffer_after') . ' INT NULL,'
                . $db->quoteName('location') . ' VARCHAR(20) NULL,'
                . $db->quoteName('event_name') . ' VARCHAR(190) NULL,'
                . $db->quoteName('reminder_cfg') . ' TEXT NULL,'
                . $db->quoteName('reminders_sent') . ' TEXT NULL,'
                . $db->quoteName('payment_status') . ' VARCHAR(20) NULL,'
                . $db->quoteName('amount_cents') . ' INT NULL,'
                . $db->quoteName('currency') . ' VARCHAR(3) NULL,'
                . $db->quoteName('stripe_session_id') . ' VARCHAR(255) NULL,'
                . $db->quoteName('stripe_payment_intent') . ' VARCHAR(255) NULL,'
                . $db->quoteName('hold_until') . ' DATETIME NULL,'
                . $db->quoteName('paid_at') . ' DATETIME NULL,'
                . $db->quoteName('pending_ctx') . ' MEDIUMTEXT NULL,'
                . $db->quoteName('fx_state') . ' VARCHAR(10) NULL,'
                . $db->quoteName('fx_steps') . ' TEXT NULL,'
                . $db->quoteName('fx_tries') . ' INT NULL,'
                . $db->quoteName('fx_last') . ' DATETIME NULL,'
                . $db->quoteName('avail_cfg') . ' TEXT NULL,'
                . $db->quoteName('ip_hash') . ' VARCHAR(32) NULL,'
                . $db->quoteName('customer_tz') . ' VARCHAR(64) NULL,'
                . $db->quoteName('staff_to') . ' VARCHAR(500) NULL,'
                . $db->quoteName('hook_cfg') . ' TEXT NULL,'
                . $db->quoteName('cust_cfg') . ' MEDIUMTEXT NULL,'
                . $db->quoteName('review_why') . ' VARCHAR(16) NULL,'
                . 'PRIMARY KEY (' . $db->quoteName('id') . '),'
                . 'KEY ' . $db->quoteName('idx_date') . ' (' . $db->quoteName('booking_date') . ',' . $db->quoteName('booking_time') . '),'
                . 'KEY ' . $db->quoteName('idx_token') . ' (' . $db->quoteName('manage_token') . ')'
                . ') DEFAULT CHARSET=utf8mb4'
            )->execute();

            // Upgrade path: add any columns missing from a pre-existing table.
            $newCols = [
                'meeting_url'     => 'VARCHAR(255) NULL',
                'guest_email'     => 'VARCHAR(190) NULL',
                'manage_token'    => 'VARCHAR(64) NULL',
                'google_event_id' => 'VARCHAR(255) NULL',
                'updated'         => 'DATETIME NULL',
                'seq'             => 'INT NOT NULL DEFAULT 0',
                'custom_data'     => 'TEXT NULL',
                // 0.31.0: event type per element, where the meeting happens, reminders (idempotent ALTER)
                'duration_min'    => 'INT NULL',
                'buffer_before'   => 'INT NULL',
                'buffer_after'    => 'INT NULL',
                'location'        => 'VARCHAR(20) NULL',
                'event_name'      => 'VARCHAR(190) NULL',
                'reminder_cfg'    => 'TEXT NULL',
                'reminders_sent'  => 'TEXT NULL',
                // 0.32.0: paid events (Stripe Checkout)
                'payment_status'        => 'VARCHAR(20) NULL',
                'amount_cents'          => 'INT NULL',
                'currency'              => 'VARCHAR(3) NULL',
                'stripe_session_id'     => 'VARCHAR(255) NULL',
                'stripe_payment_intent' => 'VARCHAR(255) NULL',
                'hold_until'            => 'DATETIME NULL',
                'paid_at'               => 'DATETIME NULL',
                'pending_ctx'           => 'MEDIUMTEXT NULL',
                // 0.33.0: resumable effects, per-element availability, anti-abuse
                'fx_state'              => 'VARCHAR(10) NULL',
                'fx_steps'              => 'TEXT NULL',
                'fx_tries'              => 'INT NULL',
                'fx_last'               => 'DATETIME NULL',
                'avail_cfg'             => 'TEXT NULL',
                'ip_hash'               => 'VARCHAR(32) NULL',
                // 0.35.2: the time zone the customer chose on the booking page (names the time in their emails, reminders and .ics)
                'customer_tz'           => 'VARCHAR(64) NULL',
                // 0.33.2: the element's staff recipient(s), so reschedule / cancel / alerts reach the same people as the booking
                'staff_to'              => 'VARCHAR(500) NULL',
                // 0.34.0: where the element's webhook points (name of the header profile, no secret), for the later events
                'hook_cfg'              => 'TEXT NULL',
                // 0.34.1: the element's customer-email settings, for the admin "confirm and tell the customer"
                'cust_cfg'              => 'MEDIUMTEXT NULL',
                // 0.34.3: why a paid booking needs review (slot / past / unknown / amount): the customer pages and emails say it
                'review_why'            => 'VARCHAR(16) NULL',
                // 0.37.0: who, where, with what, and the absolute instants (UTC, without buffers) for the overlap queries; all NULL for old rows until the migration fills them
                'operator_id'           => 'INT UNSIGNED NULL',
                'location_id'           => 'INT UNSIGNED NULL',
                'resource_id'           => 'INT UNSIGNED NULL',
                'service_id'            => 'INT UNSIGNED NULL',
                'start_utc'             => 'DATETIME NULL',
                'end_utc'               => 'DATETIME NULL',
                'origin'                => 'VARCHAR(10) NULL',
                'internal_notes'        => 'TEXT NULL',
                'attendance'            => 'VARCHAR(12) NULL',
                'sync_state'            => 'VARCHAR(10) NULL',
                'resource_event_id'     => 'VARCHAR(255) NULL',
                'session_id'            => 'INT UNSIGNED NULL',
                'seats'                 => 'SMALLINT NOT NULL DEFAULT 1',
                // 0.38.0: why the customer cancelled, in their own words (optional)
                'cancel_reason'         => 'VARCHAR(500) NULL',
                // 0.39.0: when the staff sent the confirmation again (at most three instants of the last day): the limit needs them
                'resends'               => 'VARCHAR(40) NULL',
                // Studio 1.1: the version of the Google event after OUR last write (its etag), to tell our own changes from the ones made in the calendar
                'gcal_etag'             => 'VARCHAR(190) NULL',
                // and the calendar the event is in (NULL = the one of the Google connection, as for every booking of before): the operator may change calendar later
                'gcal_calendar'         => 'VARCHAR(190) NULL',
            ];
            foreach ($newCols as $name => $def) {
                try {
                    $has = $db->setQuery('SHOW COLUMNS FROM ' . $db->quoteName('#__webgbooking_bookings') . ' LIKE ' . $db->quote($name))->loadResult();
                    if (!$has) {
                        $db->setQuery('ALTER TABLE ' . $db->quoteName('#__webgbooking_bookings') . ' ADD COLUMN ' . $db->quoteName($name) . ' ' . $def)->execute();
                    }
                } catch (\Throwable $e) {
                    $problems[] = 'column ' . $name . ': ' . $e->getMessage();
                }
            }

            // Index to find a booking from a Stripe session id (webhook / return page) and the unpaid holds.
            foreach (['idx_stripe_session' => ['stripe_session_id(100)'], 'idx_status_hold' => ['status', 'hold_until'], 'idx_fx' => ['fx_state', 'fx_last'], 'idx_ip' => ['ip_hash', 'created'],
                'idx_operator_start' => ['operator_id', 'start_utc'], 'idx_resource_start' => ['resource_id', 'start_utc'], 'idx_location_start' => ['location_id', 'start_utc'], 'idx_session' => ['session_id']] as $ix => $cols) {
                try {
                    $has = $db->setQuery('SHOW INDEX FROM ' . $db->quoteName('#__webgbooking_bookings') . ' WHERE Key_name = ' . $db->quote($ix))->loadResult();
                    if (!$has) {
                        $db->setQuery('ALTER TABLE ' . $db->quoteName('#__webgbooking_bookings') . ' ADD INDEX ' . $db->quoteName($ix) . ' (' . implode(',', array_map(fn($c) => strpos($c, '(') === false ? $db->quoteName($c) : $c, $cols)) . ')')->execute();
                    }
                } catch (\Throwable $e) {
                    $problems[] = 'index ' . $ix . ': ' . $e->getMessage();
                }
            }

            // Processed Stripe webhook events (idempotency: the same event delivered twice has one effect).
            $db->setQuery(
                'CREATE TABLE IF NOT EXISTS ' . $db->quoteName('#__webgbooking_stripe_events') . ' ('
                . $db->quoteName('event_id') . ' VARCHAR(100) NOT NULL,'
                . $db->quoteName('type') . ' VARCHAR(80) NULL,'
                . $db->quoteName('created') . ' DATETIME NOT NULL,'
                . $db->quoteName('result') . ' VARCHAR(40) NULL,'
                . 'PRIMARY KEY (' . $db->quoteName('event_id') . ')'
                . ') DEFAULT CHARSET=utf8mb4'
            )->execute();

            // 0.35.0: saved event types (the direct booking address /prenota/<slug> and the element's "saved event type" choice).
            // Edited in the component, read by the plugin. Text fields keep the element's own format (price "49" or "29,00",
            // questions one per line) so the same code reads both.
            $db->setQuery(
                'CREATE TABLE IF NOT EXISTS ' . $db->quoteName('#__webgbooking_eventtypes') . ' ('
                . $db->quoteName('id') . ' INT UNSIGNED NOT NULL AUTO_INCREMENT,'
                . $db->quoteName('slug') . ' VARCHAR(80) NOT NULL,'
                . $db->quoteName('title') . ' VARCHAR(190) NOT NULL,'
                . $db->quoteName('description') . ' TEXT NULL,'
                . $db->quoteName('state') . ' TINYINT NOT NULL DEFAULT 1,'
                . $db->quoteName('listed') . ' TINYINT NOT NULL DEFAULT 1,'
                . $db->quoteName('duration') . ' VARCHAR(6) NULL,'
                . $db->quoteName('buffer_before') . ' VARCHAR(6) NULL,'
                . $db->quoteName('buffer_after') . ' VARCHAR(6) NULL,'
                . $db->quoteName('location') . " VARCHAR(10) NOT NULL DEFAULT 'meet',"
                . $db->quoteName('avail_start') . ' VARCHAR(5) NULL,'
                . $db->quoteName('avail_end') . ' VARCHAR(5) NULL,'
                . $db->quoteName('avail_days') . ' VARCHAR(40) NULL,'
                . $db->quoteName('avail_notice') . ' VARCHAR(6) NULL,'
                . $db->quoteName('avail_window') . ' VARCHAR(6) NULL,'
                . $db->quoteName('price_amount') . ' VARCHAR(30) NULL,'
                . $db->quoteName('price_currency') . ' VARCHAR(3) NULL,'
                . $db->quoteName('price_label') . ' VARCHAR(120) NULL,'
                . $db->quoteName('custom_fields') . ' TEXT NULL,'
                . $db->quoteName('staff_to') . ' VARCHAR(500) NULL,'
                . $db->quoteName('redirect_url') . ' VARCHAR(500) NULL,'
                . $db->quoteName('confirm_manual') . ' TINYINT NOT NULL DEFAULT 0,'
                . $db->quoteName('allow_guest') . ' TINYINT NOT NULL DEFAULT 1,'
                . $db->quoteName('show_newsletter') . ' TINYINT NOT NULL DEFAULT 0,'
                . $db->quoteName('ordering') . ' INT NOT NULL DEFAULT 0,'
                . $db->quoteName('created') . ' DATETIME NULL,'
                . $db->quoteName('modified') . ' DATETIME NULL,'
                . $db->quoteName('created_by') . ' INT UNSIGNED NOT NULL DEFAULT 0,'
                . 'PRIMARY KEY (' . $db->quoteName('id') . '),'
                . 'UNIQUE KEY ' . $db->quoteName('uq_slug') . ' (' . $db->quoteName('slug') . '),'
                . 'KEY ' . $db->quoteName('idx_state') . ' (' . $db->quoteName('state') . ',' . $db->quoteName('listed') . ',' . $db->quoteName('ordering') . ')'
                . ') DEFAULT CHARSET=utf8mb4'
            )->execute();

            // 0.35.3: what the site changed in the texts of the emails, per email and language (ONLY what differs from the ready-made text;
            // no line = the product's text, which then follows the new versions).
            $db->setQuery(
                'CREATE TABLE IF NOT EXISTS ' . $db->quoteName('#__webgbooking_emailtexts') . ' ('
                . $db->quoteName('id') . ' INT UNSIGNED NOT NULL AUTO_INCREMENT,'
                . $db->quoteName('email_key') . ' VARCHAR(40) NOT NULL,'
                . $db->quoteName('lang') . ' VARCHAR(10) NOT NULL,'
                . $db->quoteName('data') . ' MEDIUMTEXT NULL,'
                . $db->quoteName('modified') . ' DATETIME NULL,'
                . $db->quoteName('modified_by') . ' INT UNSIGNED NOT NULL DEFAULT 0,'
                . 'PRIMARY KEY (' . $db->quoteName('id') . '),'
                . 'UNIQUE KEY ' . $db->quoteName('uq_email_lang') . ' (' . $db->quoteName('email_key') . ',' . $db->quoteName('lang') . ')'
                . ') DEFAULT CHARSET=utf8mb4'
            )->execute();

            // Key/value store: alert throttles, freeBusy cache, one-time outcome tokens.
            $db->setQuery(
                'CREATE TABLE IF NOT EXISTS ' . $db->quoteName('#__webgbooking_kv') . ' ('
                . $db->quoteName('k') . ' VARCHAR(120) NOT NULL,'
                . $db->quoteName('v') . ' MEDIUMTEXT NULL,'
                . $db->quoteName('updated') . ' DATETIME NOT NULL,'
                . 'PRIMARY KEY (' . $db->quoteName('k') . ')'
                . ') DEFAULT CHARSET=utf8mb4'
            )->execute();

            // 0.40.0: calendars connected with a link (encrypted address, and only the busy intervals of what is in them).
            $db->setQuery(
                'CREATE TABLE IF NOT EXISTS ' . $db->quoteName('#__webgbooking_icalfeeds') . ' ('
                . $db->quoteName('id') . ' INT UNSIGNED NOT NULL AUTO_INCREMENT,'
                . $db->quoteName('operator_id') . ' INT UNSIGNED NOT NULL DEFAULT 0,'
                . $db->quoteName('title') . ' VARCHAR(190) NOT NULL DEFAULT ' . $db->quote('') . ','
                . $db->quoteName('host') . ' VARCHAR(190) NOT NULL DEFAULT ' . $db->quote('') . ','
                . $db->quoteName('url') . ' TEXT NOT NULL,'
                . $db->quoteName('url_hash') . ' CHAR(64) NOT NULL,'
                . $db->quoteName('busy') . ' MEDIUMTEXT NULL,'
                . $db->quoteName('events') . ' INT UNSIGNED NOT NULL DEFAULT 0,'
                . $db->quoteName('skipped') . ' INT UNSIGNED NOT NULL DEFAULT 0,'
                . $db->quoteName('read_ok') . ' INT UNSIGNED NOT NULL DEFAULT 0,'
                . $db->quoteName('tried') . ' INT UNSIGNED NOT NULL DEFAULT 0,'
                . $db->quoteName('failing') . ' INT UNSIGNED NOT NULL DEFAULT 0,'
                . $db->quoteName('error') . ' VARCHAR(20) NOT NULL DEFAULT ' . $db->quote('') . ','
                . $db->quoteName('created') . ' DATETIME NULL,'
                . 'PRIMARY KEY (' . $db->quoteName('id') . '),'
                . 'UNIQUE KEY ' . $db->quoteName('uq_feed') . ' (' . $db->quoteName('url_hash') . ',' . $db->quoteName('operator_id') . ')'
                . ') DEFAULT CHARSET=utf8mb4'
            )->execute();

            // Google connection store (single row): encrypted refresh token + account.
            $db->setQuery(
                'CREATE TABLE IF NOT EXISTS ' . $db->quoteName('#__webgbooking_google') . ' ('
                . $db->quoteName('id') . ' INT UNSIGNED NOT NULL AUTO_INCREMENT,'
                . $db->quoteName('refresh_token') . ' TEXT NULL,'
                . $db->quoteName('account_email') . ' VARCHAR(190) NULL,'
                . $db->quoteName('calendar_id') . ' VARCHAR(190) NULL,'
                . $db->quoteName('read_calendars') . ' TEXT NULL,'
                . $db->quoteName('sheet_id') . ' VARCHAR(190) NULL,'
                . $db->quoteName('sheet_tab') . ' VARCHAR(190) NULL,'
                . $db->quoteName('oauth_state') . ' VARCHAR(64) NULL,'
                . $db->quoteName('created') . ' DATETIME NULL,'
                . $db->quoteName('updated') . ' DATETIME NULL,'
                . 'PRIMARY KEY (' . $db->quoteName('id') . ')'
                . ') DEFAULT CHARSET=utf8mb4'
            )->execute();

            // Upgrade path for the Google table (older installs predate these columns).
            foreach (['read_calendars' => 'TEXT', 'sheet_id' => 'VARCHAR(190)', 'sheet_tab' => 'VARCHAR(190)'] as $name => $colType) {
                try {
                    $has = $db->setQuery('SHOW COLUMNS FROM ' . $db->quoteName('#__webgbooking_google') . ' LIKE ' . $db->quote($name))->loadResult();
                    if (!$has) {
                        $db->setQuery('ALTER TABLE ' . $db->quoteName('#__webgbooking_google') . ' ADD COLUMN ' . $db->quoteName($name) . ' ' . $colType . ' NULL')->execute();
                    }
                } catch (\Throwable $e) {
                    $problems[] = 'google column ' . $name . ': ' . $e->getMessage();
                }
            }

            // 0.37.0: structure (locations, resources, operators), schedules, exceptions, scoped staff, and the service columns of the event types
            $this->createStructure($db, $problems);

            if ($type === 'install') {
                $db->setQuery(
                    $db->getQuery(true)
                        ->update($db->quoteName('#__extensions'))
                        ->set($db->quoteName('enabled') . ' = 1')
                        ->where($db->quoteName('type') . ' = ' . $db->quote('plugin'))
                        ->where($db->quoteName('element') . ' = ' . $db->quote('webgbooking'))
                        ->where($db->quoteName('folder') . ' = ' . $db->quote('system'))
                )->execute();
            }

        } catch (\Throwable $e) {
            $problems[] = 'tables: ' . $e->getMessage();
        }

        // 0.35.3: the texts written in the old plugin options move to the new email texts, so nothing written by hand is lost
        try {
            $this->migrateEmailTexts(Factory::getContainer()->get(DatabaseInterface::class));
        } catch (\Throwable $e) {
            $problems[] = 'email texts: ' . $e->getMessage();
        }

        // 0.36.0: the settings become the Options of the component (after the email texts above, which empty their old options first)
        try {
            $this->migrateOptionsToComponent(Factory::getContainer()->get(DatabaseInterface::class));
        } catch (\Throwable $e) {
            $problems[] = 'options: ' . $e->getMessage();
        }

        // 0.37.0: the default location and operator, who and where on every existing booking, the absolute start and end (nothing visible changes)
        try {
            $mig = JPATH_PLUGINS . '/system/webgbooking/src/Booking/Migration0370.php';
            if (!is_file($mig)) {
                throw new \RuntimeException('Migration0370.php');
            }
            require_once $mig;
            $app = Factory::getApplication();
            \WebG\Plugin\System\Webgbooking\Booking\Migration0370::run(
                Factory::getContainer()->get(DatabaseInterface::class),
                (string) $app->get('sitename', ''),
                (string) ($app->get('offset') ?: 'UTC')
            );
        } catch (\Throwable $e) {
            $problems[] = 'migration 0.37.0: ' . $e->getMessage();
        }

        // Not silent any more: a failed ALTER means the plugin would run against a table that lacks columns.
        if ($problems) {
            try {
                \Joomla\CMS\Log\Log::addLogger(['text_file' => 'webgbooking.php'], \Joomla\CMS\Log\Log::ALL, ['webgbooking']);
                // The plugin language files are copied before this runs: load them so the text is translated.
                Factory::getApplication()->getLanguage()->load('plg_system_webgbooking', JPATH_PLUGINS . '/system/webgbooking');
                \Joomla\CMS\Log\Log::add(\Joomla\CMS\Language\Text::sprintf('PLG_SYSTEM_WEBGBOOKING_INSTALL_DB_LOG', implode(' | ', $problems)), \Joomla\CMS\Log\Log::ERROR, 'webgbooking');
                Factory::getApplication()->enqueueMessage(\Joomla\CMS\Language\Text::sprintf('PLG_SYSTEM_WEBGBOOKING_INSTALL_DB_MESSAGE', \count($problems), implode('; ', array_slice($problems, 0, 3))), 'error');
            } catch (\Throwable $e) {
            }
        }

        return true;
    }

    /**
     * 0.37.0 schema (plan, paragraphs 2.1 to 2.3). Every statement stands alone: one that fails is reported and the others still run.
     * `#__webgbooking_sessions` is NOT created here: it belongs to a later release.
     *
     * @param   string[]  $problems  collected errors
     */
    private function createStructure(DatabaseInterface $db, array &$problems): void
    {
        $n   = static fn(string $c): string => $db->quoteName($c);
        $std = ') DEFAULT CHARSET=utf8mb4';
        $tables = [
            'locations' => $n('id') . ' INT UNSIGNED NOT NULL AUTO_INCREMENT,' . $n('title') . ' VARCHAR(190) NOT NULL,' . $n('slug') . ' VARCHAR(120) NOT NULL,'
                . $n('address') . ' VARCHAR(255) NULL,' . $n('phone') . ' VARCHAR(60) NULL,' . $n('email') . ' VARCHAR(190) NULL,' . $n('timezone') . ' VARCHAR(64) NULL,'
                . $n('hours') . ' TEXT NULL,' . $n('state') . ' TINYINT NOT NULL DEFAULT 1,' . $n('ordering') . ' INT NOT NULL DEFAULT 0,' . $n('is_default') . ' TINYINT NOT NULL DEFAULT 0,'
                . 'PRIMARY KEY (' . $n('id') . '),UNIQUE KEY ' . $n('uq_slug') . ' (' . $n('slug') . '),KEY ' . $n('idx_state') . ' (' . $n('state') . ',' . $n('ordering') . ')',
            'resources' => $n('id') . ' INT UNSIGNED NOT NULL AUTO_INCREMENT,' . $n('location_id') . ' INT UNSIGNED NULL,' . $n('title') . ' VARCHAR(190) NOT NULL,' . $n('slug') . ' VARCHAR(120) NOT NULL,'
                . $n('type') . ' VARCHAR(20) NULL,' . $n('capacity') . ' SMALLINT UNSIGNED NOT NULL DEFAULT 1,' . $n('google_calendar_id') . ' VARCHAR(190) NULL,' . $n('color') . ' VARCHAR(20) NULL,' . $n('hours') . ' TEXT NULL,'
                . $n('state') . ' TINYINT NOT NULL DEFAULT 1,' . $n('ordering') . ' INT NOT NULL DEFAULT 0,'
                . 'PRIMARY KEY (' . $n('id') . '),KEY ' . $n('idx_location') . ' (' . $n('location_id') . ',' . $n('state') . '),KEY ' . $n('idx_slug') . ' (' . $n('slug') . ')',
            'operators' => $n('id') . ' INT UNSIGNED NOT NULL AUTO_INCREMENT,' . $n('title') . ' VARCHAR(190) NOT NULL,' . $n('slug') . ' VARCHAR(120) NOT NULL,' . $n('user_id') . ' INT UNSIGNED NULL,'
                . $n('email') . ' VARCHAR(190) NULL,' . $n('phone') . ' VARCHAR(60) NULL,' . $n('color') . ' VARCHAR(20) NULL,' . $n('bio') . ' TEXT NULL,' . $n('image') . ' VARCHAR(255) NULL,'
                . $n('google_write_calendar') . ' VARCHAR(190) NULL,' . $n('google_read_calendars') . ' TEXT NULL,' . $n('use_site_hours') . ' TINYINT NOT NULL DEFAULT 1,'
                . $n('state') . ' TINYINT NOT NULL DEFAULT 1,' . $n('ordering') . ' INT NOT NULL DEFAULT 0,' . $n('is_default') . ' TINYINT NOT NULL DEFAULT 0,'
                . 'PRIMARY KEY (' . $n('id') . '),UNIQUE KEY ' . $n('uq_slug') . ' (' . $n('slug') . '),KEY ' . $n('idx_state') . ' (' . $n('state') . ',' . $n('ordering') . '),KEY ' . $n('idx_user') . ' (' . $n('user_id') . ')',
            // the values are text in the same format as the event type (null = the service's own value), so one reader serves both
            'service_operator' => $n('service_id') . ' INT UNSIGNED NOT NULL,' . $n('operator_id') . ' INT UNSIGNED NOT NULL,' . $n('duration') . ' VARCHAR(6) NULL,'
                . $n('buffer_before') . ' VARCHAR(6) NULL,' . $n('buffer_after') . ' VARCHAR(6) NULL,' . $n('price_amount') . ' VARCHAR(30) NULL,' . $n('price_currency') . ' VARCHAR(3) NULL,'
                . $n('visible') . ' TINYINT NOT NULL DEFAULT 1,' . $n('ordering') . ' INT NOT NULL DEFAULT 0,'
                . 'PRIMARY KEY (' . $n('service_id') . ',' . $n('operator_id') . '),KEY ' . $n('idx_operator') . ' (' . $n('operator_id') . ')',
            'service_resource' => $n('id') . ' INT UNSIGNED NOT NULL AUTO_INCREMENT,' . $n('service_id') . ' INT UNSIGNED NOT NULL,' . $n('resource_type') . ' VARCHAR(20) NULL,'
                . $n('resource_id') . ' INT UNSIGNED NULL,' . $n('qty') . ' SMALLINT UNSIGNED NOT NULL DEFAULT 1,'
                . 'PRIMARY KEY (' . $n('id') . '),KEY ' . $n('idx_service') . ' (' . $n('service_id') . ')',
            // 0.38.0: every resource a booking uses (a service can ask for several: bookings.resource_id keeps the first); created the same way
            // on a new install and on every update, from any older version
            'booking_resource' => $n('booking_id') . ' INT UNSIGNED NOT NULL,' . $n('resource_id') . ' INT UNSIGNED NOT NULL,'
                . 'PRIMARY KEY (' . $n('booking_id') . ',' . $n('resource_id') . '),KEY ' . $n('idx_resource') . ' (' . $n('resource_id') . ')',
            // minutes are minutes from midnight in the time zone of the location
            'schedules' => $n('id') . ' INT UNSIGNED NOT NULL AUTO_INCREMENT,' . $n('operator_id') . ' INT UNSIGNED NOT NULL,' . $n('weekday') . ' TINYINT UNSIGNED NOT NULL,'
                . $n('start_min') . ' SMALLINT UNSIGNED NOT NULL,' . $n('end_min') . ' SMALLINT UNSIGNED NOT NULL,' . $n('location_id') . ' INT UNSIGNED NULL,' . $n('resource_id') . ' INT UNSIGNED NULL,'
                . $n('valid_from') . ' DATE NULL,' . $n('valid_to') . ' DATE NULL,'
                . 'PRIMARY KEY (' . $n('id') . '),KEY ' . $n('idx_operator_day') . ' (' . $n('operator_id') . ',' . $n('weekday') . ')',
            'exceptions' => $n('id') . ' INT UNSIGNED NOT NULL AUTO_INCREMENT,' . $n('scope') . " VARCHAR(10) NOT NULL DEFAULT 'site'," . $n('scope_id') . ' INT UNSIGNED NULL,'
                . $n('date_from') . ' DATE NOT NULL,' . $n('date_to') . ' DATE NOT NULL,' . $n('start_min') . ' SMALLINT UNSIGNED NULL,' . $n('end_min') . ' SMALLINT UNSIGNED NULL,'
                . $n('kind') . " VARCHAR(8) NOT NULL DEFAULT 'closed'," . $n('location_id') . ' INT UNSIGNED NULL,' . $n('resource_id') . ' INT UNSIGNED NULL,' . $n('note') . ' VARCHAR(255) NULL,'
                . 'PRIMARY KEY (' . $n('id') . '),KEY ' . $n('idx_scope') . ' (' . $n('scope') . ',' . $n('scope_id') . ',' . $n('date_from') . ',' . $n('date_to') . ')',
            'staff' => $n('id') . ' INT UNSIGNED NOT NULL AUTO_INCREMENT,' . $n('user_id') . ' INT UNSIGNED NOT NULL,' . $n('scope') . " VARCHAR(10) NOT NULL DEFAULT 'all',"
                . $n('scope_id') . ' INT UNSIGNED NULL,' . $n('level') . " VARCHAR(8) NOT NULL DEFAULT 'view',"
                . 'PRIMARY KEY (' . $n('id') . '),KEY ' . $n('idx_user') . ' (' . $n('user_id') . ')',
            // Studio 1.1: the channels Google notifies the site through, one row each. The core only holds the table, a package fills it. Of the token only
            // the hash is kept; every date is UTC; sync_token = where the last reading of the calendar stopped; last_sync = the last reading that
            // went through, last_try = the last one tried, dirty_at = the last notification
            'gcal_channels' => $n('id') . ' INT UNSIGNED NOT NULL AUTO_INCREMENT,' . $n('calendar_id') . ' VARCHAR(190) NOT NULL,'
                . $n('owner_type') . " VARCHAR(10) NOT NULL DEFAULT 'operator'," . $n('owner_id') . ' INT UNSIGNED NULL,'
                . $n('channel_id') . ' VARCHAR(64) NOT NULL,' . $n('resource_id') . ' VARCHAR(190) NULL,' . $n('token_hash') . ' CHAR(64) NOT NULL,'
                . $n('expiration') . ' DATETIME NULL,' . $n('sync_token') . ' TEXT NULL,' . $n('dirty') . ' TINYINT NOT NULL DEFAULT 0,' . $n('dirty_at') . ' DATETIME NULL,'
                . $n('last_sync') . ' DATETIME NULL,' . $n('last_try') . ' DATETIME NULL,' . $n('last_error') . ' VARCHAR(190) NULL,' . $n('errors') . ' INT UNSIGNED NOT NULL DEFAULT 0,'
                . $n('state') . ' TINYINT NOT NULL DEFAULT 1,'
                . 'PRIMARY KEY (' . $n('id') . '),UNIQUE KEY ' . $n('uq_channel') . ' (' . $n('channel_id') . '),KEY ' . $n('idx_calendar') . ' (' . $n('calendar_id') . ',' . $n('state') . '),'
                . 'KEY ' . $n('idx_dirty') . ' (' . $n('state') . ',' . $n('dirty') . '),KEY ' . $n('idx_expiration') . ' (' . $n('state') . ',' . $n('expiration') . ')',
        ];
        foreach ($tables as $name => $body) {
            try {
                $db->setQuery('CREATE TABLE IF NOT EXISTS ' . $n('#__webgbooking_' . $name) . ' (' . $body . $std)->execute();
            } catch (\Throwable $e) {
                $problems[] = 'table ' . $name . ': ' . $e->getMessage();
            }
        }

        // 0.40.0: the table of the channels came with 0.39.0 without the time of the last try
        try {
            if (!$db->setQuery('SHOW COLUMNS FROM ' . $n('#__webgbooking_gcal_channels') . ' LIKE ' . $db->quote('last_try'))->loadResult()) {
                $db->setQuery('ALTER TABLE ' . $n('#__webgbooking_gcal_channels') . ' ADD COLUMN ' . $n('last_try') . ' DATETIME NULL')->execute();
            }
        } catch (\Throwable $e) {
            $problems[] = 'gcal_channels column last_try: ' . $e->getMessage();
        }

        // 0.41.0: a room can have hours of its own (NULL = whenever somebody works there)
        try {
            if (!$db->setQuery('SHOW COLUMNS FROM ' . $n('#__webgbooking_resources') . ' LIKE ' . $db->quote('hours'))->loadResult()) {
                $db->setQuery('ALTER TABLE ' . $n('#__webgbooking_resources') . ' ADD COLUMN ' . $n('hours') . ' TEXT NULL')->execute();
            }
        } catch (\Throwable $e) {
            $problems[] = 'resources column hours: ' . $e->getMessage();
        }

        // 0.38.0: the keys the planner reads schedules and exceptions with; a table that exists without them (made by hand, or by a partial run) gets them,
        // a table that has them is left alone, and no row is touched
        $keys = [
            ['schedules', 'idx_operator_day', ['operator_id', 'weekday']],
            ['exceptions', 'idx_scope', ['scope', 'scope_id', 'date_from', 'date_to']],
        ];
        foreach ($keys as [$table, $key, $cols]) {
            try {
                $has = $db->setQuery('SHOW INDEX FROM ' . $n('#__webgbooking_' . $table) . ' WHERE ' . $n('Key_name') . ' = ' . $db->quote($key))->loadResult();
                if (!$has) {
                    $db->setQuery('ALTER TABLE ' . $n('#__webgbooking_' . $table) . ' ADD KEY ' . $n($key) . ' (' . implode(',', array_map($n, $cols)) . ')')->execute();
                }
            } catch (\Throwable $e) {
                $problems[] = 'index ' . $table . '.' . $key . ': ' . $e->getMessage();
            }
        }

        // 0.38.0: the place an operator belongs to (null = the default place): he follows its hours and its special days until he has hours of his own
        try {
            // the evening email can be switched off for one operator: on for who updates (the option of the component is what switches it on at all)
            if (!$db->setQuery('SHOW COLUMNS FROM ' . $n('#__webgbooking_operators') . ' LIKE ' . $db->quote('agenda_mail'))->loadResult()) {
                $db->setQuery('ALTER TABLE ' . $n('#__webgbooking_operators') . ' ADD COLUMN ' . $n('agenda_mail') . ' TINYINT NOT NULL DEFAULT 1')->execute();
            }
            if (!$db->setQuery('SHOW COLUMNS FROM ' . $n('#__webgbooking_operators') . ' LIKE ' . $db->quote('location_id'))->loadResult()) {
                $db->setQuery('ALTER TABLE ' . $n('#__webgbooking_operators') . ' ADD COLUMN ' . $n('location_id') . ' INT UNSIGNED NULL')->execute();
            }
        } catch (\Throwable $e) {
            $problems[] = 'operators column location_id: ' . $e->getMessage();
        }

        // the event type is the service: same table, same name, four new columns
        $svcCols = [
            'kind'     => "VARCHAR(12) NOT NULL DEFAULT 'appointment'",
            'grid_step' => 'VARCHAR(6) NULL',
            'any_mode' => 'VARCHAR(8) NULL',
            'category' => 'VARCHAR(120) NULL',
            // meetings in person beside the usual way: off for who updates
            'inperson' => 'TINYINT NOT NULL DEFAULT 0',
            'inperson_places' => 'TEXT NULL',
        ];
        foreach ($svcCols as $name => $def) {
            try {
                $has = $db->setQuery('SHOW COLUMNS FROM ' . $n('#__webgbooking_eventtypes') . ' LIKE ' . $db->quote($name))->loadResult();
                if (!$has) {
                    $db->setQuery('ALTER TABLE ' . $n('#__webgbooking_eventtypes') . ' ADD COLUMN ' . $n($name) . ' ' . $def)->execute();
                }
            } catch (\Throwable $e) {
                $problems[] = 'eventtypes column ' . $name . ': ' . $e->getMessage();
            }
        }
    }

    /**
     * Until 0.35.2 the plugin options had a subject and a body for the confirmation and for the reminder (raw HTML). They become the text of the same
     * emails in the new "Email texts" (in the site language), the body inside the usual blocks (appointment box, buttons) so the email keeps its shape;
     * then the old options are emptied. A line that already exists is never overwritten. Runs once: afterwards there is nothing left to move.
     */
    private function migrateEmailTexts(DatabaseInterface $db): void
    {
        $q   = $db->getQuery(true)->select([$db->quoteName('extension_id'), $db->quoteName('params')])->from($db->quoteName('#__extensions'))
            ->where($db->quoteName('element') . ' = ' . $db->quote('webgbooking'))->where($db->quoteName('folder') . ' = ' . $db->quote('system'));
        $row = $db->setQuery($q)->loadObject();
        if (!$row) {
            return;
        }
        $params = json_decode((string) $row->params, true);
        if (!\is_array($params)) {
            return;
        }
        $tag = (string) \Joomla\CMS\Component\ComponentHelper::getParams('com_languages')->get('site', 'en-GB');
        $map = [
            'customer_confirmed' => ['subject' => 'email_subject', 'body' => 'email_body', 'blocks' => '{payment_block}{notices}{appointment_box}{answers_block}{meet_button}{calendar_link}{change_links}'],
            'customer_reminder'  => ['subject' => 'reminder_subject', 'body' => 'reminder_body', 'blocks' => '{notices}{appointment_box}{meet_button}{change_links}'],
        ];
        $moved = false;
        foreach ($map as $key => $m) {
            $subject = trim((string) ($params[$m['subject']] ?? ''));
            $body    = trim((string) ($params[$m['body']] ?? ''));
            if ($subject === '' && $body === '') {
                continue;
            }
            $data = [];
            if ($subject !== '') {
                $data['subject'] = $subject;
            }
            if ($body !== '') {
                // the old text sat between the appointment box and the buttons: the new body keeps the blocks around it
                $blocks = $m['blocks'];
                if (preg_match('/\{(meet_block|location_block|meet_url)\}/', $body)) {
                    $blocks = str_replace('{meet_button}', '', $blocks);       // the old text placed the link itself
                }
                if (preg_match('/\{(cancel_block|cancel_url)\}/', $body)) {
                    $blocks = str_replace('{change_links}', '', $blocks);
                }
                $data['text'] = $body . $blocks;
            }
            $exists = (int) $db->setQuery('SELECT COUNT(*) FROM ' . $db->quoteName('#__webgbooking_emailtexts') . ' WHERE ' . $db->quoteName('email_key') . ' = ' . $db->quote($key) . ' AND ' . $db->quoteName('lang') . ' = ' . $db->quote($tag))->loadResult();
            if (!$exists) {
                $db->setQuery(
                    'INSERT INTO ' . $db->quoteName('#__webgbooking_emailtexts') . ' (' . $db->quoteName('email_key') . ',' . $db->quoteName('lang') . ',' . $db->quoteName('data') . ',' . $db->quoteName('modified') . ') VALUES ('
                    . $db->quote($key) . ',' . $db->quote($tag) . ',' . $db->quote((string) json_encode($data, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES)) . ',' . $db->quote(Factory::getDate()->toSql()) . ')'
                )->execute();
            }
            // emptied only after the copy is safe in the table
            $params[$m['subject']] = '';
            $params[$m['body']]    = '';
            $moved = true;
        }
        if ($moved) {
            $db->setQuery('UPDATE ' . $db->quoteName('#__extensions') . ' SET ' . $db->quoteName('params') . ' = ' . $db->quote((string) json_encode($params)) . ' WHERE ' . $db->quoteName('extension_id') . ' = ' . (int) $row->extension_id)->execute();
        }
    }

    /**
     * Until 0.35.3 the settings (about 80: availability, emails, look, integrations, payments) were the options of this plugin; from
     * 0.36.0 they are the Options of the component. Once, and again harmlessly on every update: every key the plugin holds that the
     * component does not have yet is COPIED into the component (a key the component already has is never overwritten, so a later
     * edit is never undone). The secrets travel as they are: they are encrypted with the Joomla secret, which is the same for both.
     * Nothing is removed from the plugin: its old values stay as they were, read only if the component lacks a key, so a failed
     * or interrupted copy loses nothing and going back to an older release finds its options where it left them.
     */
    private function migrateOptionsToComponent(DatabaseInterface $db): void
    {
        $plug = $db->setQuery(
            $db->getQuery(true)->select($db->quoteName('params'))->from($db->quoteName('#__extensions'))
                ->where($db->quoteName('type') . ' = ' . $db->quote('plugin'))->where($db->quoteName('element') . ' = ' . $db->quote('webgbooking'))->where($db->quoteName('folder') . ' = ' . $db->quote('system'))
        )->loadResult();
        $comp = $db->setQuery(
            $db->getQuery(true)->select([$db->quoteName('extension_id'), $db->quoteName('params')])->from($db->quoteName('#__extensions'))
                ->where($db->quoteName('type') . ' = ' . $db->quote('component'))->where($db->quoteName('element') . ' = ' . $db->quote('com_webgbooking'))
        )->loadObject();
        $pp = json_decode((string) $plug, true);
        if (!$comp || !\is_array($pp) || !$pp) {
            return;
        }
        // a secret found in clear in the plugin's options (typed in the database, or never saved from the form) is encrypted FIRST, in the plugin's
        // own copy too: nothing is copied to the component in clear, and nothing stays in clear in either place
        $box = JPATH_PLUGINS . '/system/webgbooking/src/Booking/SecretBox.php';
        if (!is_file($box)) {
            throw new \RuntimeException('secretbox');
        }
        require_once $box;
        [$pp, $nClear] = \WebG\Plugin\System\Webgbooking\Booking\SecretBox::protect($pp);
        if ($nClear > 0) {
            $db->setQuery(
                $db->getQuery(true)->update($db->quoteName('#__extensions'))->set($db->quoteName('params') . ' = ' . $db->quote((string) json_encode($pp)))
                    ->where($db->quoteName('type') . ' = ' . $db->quote('plugin'))->where($db->quoteName('element') . ' = ' . $db->quote('webgbooking'))->where($db->quoteName('folder') . ' = ' . $db->quote('system'))
            )->execute();
        }
        $cp = json_decode((string) $comp->params, true);
        if (!\is_array($cp)) {
            $cp = [];
        }
        [$cp] = \WebG\Plugin\System\Webgbooking\Booking\SecretBox::protect($cp);      // (and a clear secret already in the component)
        // the old email texts: the step before has moved them to the email texts and emptied them in the plugin; an old copy of them must not live on in the component
        foreach (['email_subject', 'email_body', 'reminder_subject', 'reminder_body'] as $legacy) {
            if (\array_key_exists($legacy, $pp) && trim((string) $pp[$legacy]) === '') {
                $cp[$legacy] = '';
            }
        }
        $copied = 0;
        foreach ($pp as $k => $v) {
            if (!\array_key_exists($k, $cp)) {
                $cp[$k] = $v;
                $copied++;
            }
        }
        if ($copied > 0 || $nClear > 0 || json_encode($cp) !== (string) $comp->params) {
            $db->setQuery(
                $db->getQuery(true)->update($db->quoteName('#__extensions'))->set($db->quoteName('params') . ' = ' . $db->quote((string) json_encode($cp)))
                    ->where($db->quoteName('extension_id') . ' = ' . (int) $comp->extension_id)
            )->execute();
        }
    }
};
