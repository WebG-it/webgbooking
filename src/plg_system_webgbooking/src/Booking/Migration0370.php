<?php

/**
 * @package     plg_system_webgbooking
 * @copyright   (C) 2026 Marco Galassi / WebG
 * @license     GNU General Public License version 2 or later
 *
 * 0.37.0 data migration, called by the install script (postflight) after the tables exist. Nothing visible changes: one default
 * location and one default operator are born, every existing booking points to them, and its absolute start and end (UTC) are written.
 *
 * Idempotent in every step, with or without the register: a default is created only when none exists, a booking is touched only when its
 * column is still empty, nothing is ever deleted and no old column is ever modified. The register `migr:0370` in the kv store records
 * that the migration ran (when, how many rows); a later run still fills any gap (a booking made by an older release after an upgrade
 * and a rollback), which costs a count.
 *
 * Pure PHP and the database only: the install script loads this file by hand (the plugin autoloader may not exist yet during the install).
 */

namespace WebG\Plugin\System\Webgbooking\Booking;

\defined('_JEXEC') or die;

use Joomla\Database\DatabaseInterface;

final class Migration0370
{
    public const REGISTER = 'migr:0370';

    /** Rows rewritten per block (plan, paragraph 3). */
    private const BLOCK = 500;

    /**
     * @param   string  $siteName  the name of the site (global configuration `sitename`)
     * @param   string  $siteTz    the time zone of the site (global configuration `offset`); an invalid one falls back to UTC
     *
     * @return  array{location_id: int, operator_id: int, filled: int, skipped: int}
     */
    public static function run(DatabaseInterface $db, string $siteName, string $siteTz): array
    {
        $tz = self::validTz($siteTz);
        $siteName = trim($siteName) !== '' ? trim($siteName) : 'Site';

        $opts = self::options($db);

        $locationId = self::defaultLocation($db, $siteName, $tz);
        $hostName   = trim((string) ($opts['host_name'] ?? ''));
        $operatorId = self::defaultOperator($db, $hostName !== '' ? $hostName : $siteName);

        // who and where, only where still empty
        $db->setQuery('UPDATE ' . $db->quoteName('#__webgbooking_bookings') . ' SET ' . $db->quoteName('operator_id') . ' = ' . $operatorId . ' WHERE ' . $db->quoteName('operator_id') . ' IS NULL')->execute();
        $db->setQuery('UPDATE ' . $db->quoteName('#__webgbooking_bookings') . ' SET ' . $db->quoteName('location_id') . ' = ' . $locationId . ' WHERE ' . $db->quoteName('location_id') . ' IS NULL')->execute();

        [$filled, $skipped] = self::fillUtc($db, new \DateTimeZone($tz), max(5, (int) ($opts['slot_duration'] ?? 30)));

        $info = json_encode(['at' => gmdate('Y-m-d H:i:s'), 'location_id' => $locationId, 'operator_id' => $operatorId, 'utc_filled' => $filled, 'utc_skipped' => $skipped]);
        $db->setQuery(
            'INSERT INTO ' . $db->quoteName('#__webgbooking_kv') . ' (' . $db->quoteName('k') . ',' . $db->quoteName('v') . ',' . $db->quoteName('updated') . ') VALUES ('
            . $db->quote(self::REGISTER) . ',' . $db->quote((string) $info) . ',' . $db->quote(gmdate('Y-m-d H:i:s')) . ')'
            . ' ON DUPLICATE KEY UPDATE ' . $db->quoteName('v') . ' = VALUES(' . $db->quoteName('v') . '), ' . $db->quoteName('updated') . ' = VALUES(' . $db->quoteName('updated') . ')'
        )->execute();

        return ['location_id' => $locationId, 'operator_id' => $operatorId, 'filled' => $filled, 'skipped' => $skipped];
    }

    /** The settings that matter here: the plugin's own options under the component's (the same order the plugin reads them in). */
    private static function options(DatabaseInterface $db): array
    {
        $out = [];
        foreach ([['plugin', 'webgbooking', 'system'], ['component', 'com_webgbooking', null]] as [$type, $element, $folder]) {
            $q = $db->getQuery(true)->select($db->quoteName('params'))->from($db->quoteName('#__extensions'))
                ->where($db->quoteName('type') . ' = ' . $db->quote($type))->where($db->quoteName('element') . ' = ' . $db->quote($element));
            if ($folder !== null) {
                $q->where($db->quoteName('folder') . ' = ' . $db->quote($folder));
            }
            $a = json_decode((string) $db->setQuery($q)->loadResult(), true);
            if (\is_array($a)) {
                $out = array_replace($out, $a);
            }
        }

        return $out;
    }

    private static function validTz(string $tz): string
    {
        try {
            return (new \DateTimeZone($tz !== '' ? $tz : 'UTC'))->getName();
        } catch (\Throwable $e) {
            return 'UTC';
        }
    }

    /** A free slug in a table: the wanted one, or with -2, -3 ... */
    private static function freeSlug(DatabaseInterface $db, string $table, string $slug): string
    {
        $try = $slug;
        for ($i = 2; $i < 100; $i++) {
            $n = (int) $db->setQuery('SELECT COUNT(*) FROM ' . $db->quoteName($table) . ' WHERE ' . $db->quoteName('slug') . ' = ' . $db->quote($try))->loadResult();
            if ($n === 0) {
                return $try;
            }
            $try = $slug . '-' . $i;
        }

        return $slug . '-' . bin2hex(random_bytes(3));
    }

    private static function defaultLocation(DatabaseInterface $db, string $title, string $tz): int
    {
        $t  = '#__webgbooking_locations';
        $id = (int) $db->setQuery('SELECT ' . $db->quoteName('id') . ' FROM ' . $db->quoteName($t) . ' WHERE ' . $db->quoteName('is_default') . ' = 1 ORDER BY ' . $db->quoteName('id') . ' LIMIT 1')->loadResult();
        if ($id > 0) {
            return $id;
        }
        // hours NULL = the opening hours are the Options of the site; timezone NULL = the zone of the site, read live (a zone written here would be
        // frozen to the day of the migration and shift the shifts of the operators when the admin corrects the offset of Joomla afterwards; $tz is
        // kept in the signature for the callers, the window of the site is never converted anyway, see Availability\Windows)
        $db->setQuery(
            'INSERT INTO ' . $db->quoteName($t) . ' (' . implode(',', array_map([$db, 'quoteName'], ['title', 'slug', 'timezone', 'hours', 'state', 'ordering', 'is_default'])) . ') VALUES ('
            . $db->quote(mb_substr($title, 0, 190)) . ',' . $db->quote(self::freeSlug($db, $t, 'default')) . ',NULL,NULL,1,0,1)'
        )->execute();

        return (int) $db->insertid();
    }

    private static function defaultOperator(DatabaseInterface $db, string $title): int
    {
        $t  = '#__webgbooking_operators';
        $id = (int) $db->setQuery('SELECT ' . $db->quoteName('id') . ' FROM ' . $db->quoteName($t) . ' WHERE ' . $db->quoteName('is_default') . ' = 1 ORDER BY ' . $db->quoteName('id') . ' LIMIT 1')->loadResult();
        if ($id > 0) {
            return $id;
        }
        // use_site_hours = 1: the operator follows the hours of the site; the Google calendars stay NULL = those of the single Google row
        $db->setQuery(
            'INSERT INTO ' . $db->quoteName($t) . ' (' . implode(',', array_map([$db, 'quoteName'], ['title', 'slug', 'google_write_calendar', 'google_read_calendars', 'use_site_hours', 'state', 'ordering', 'is_default'])) . ') VALUES ('
            . $db->quote(mb_substr($title, 0, 190)) . ',' . $db->quote(self::freeSlug($db, $t, 'default')) . ',NULL,NULL,1,1,0,1)'
        )->execute();

        return (int) $db->insertid();
    }

    /**
     * start_utc / end_utc from the local date and time of the booking in the site zone (right summer / winter offset, in PHP, never in SQL),
     * in blocks of BLOCK rows. The length is the stored one (duration_min), else the Options' slot duration, as the engine reads it; no buffer.
     * A row with a date or time that does not parse is left empty (skipped) and counted, never guessed.
     *
     * @return  array{0: int, 1: int}  [rows filled, rows skipped]
     */
    private static function fillUtc(DatabaseInterface $db, \DateTimeZone $tz, int $defaultMin): array
    {
        $t       = $db->quoteName('#__webgbooking_bookings');
        $utc     = new \DateTimeZone('UTC');
        $last    = 0;
        $filled  = 0;
        $skipped = 0;
        while (true) {
            $rows = $db->setQuery(
                'SELECT ' . $db->quoteName('id') . ',' . $db->quoteName('booking_date') . ',' . $db->quoteName('booking_time') . ',' . $db->quoteName('duration_min')
                . ' FROM ' . $t . ' WHERE ' . $db->quoteName('start_utc') . ' IS NULL AND ' . $db->quoteName('id') . ' > ' . $last . ' ORDER BY ' . $db->quoteName('id'),
                0,
                self::BLOCK
            )->loadObjectList();
            if (!$rows) {
                break;
            }
            foreach ($rows as $r) {
                $last = (int) $r->id;
                $min  = (int) $r->duration_min > 0 ? (int) $r->duration_min : $defaultMin;
                try {
                    if (!preg_match('/^\d{4}-\d{2}-\d{2}$/', (string) $r->booking_date) || !preg_match('/^\d{1,2}:\d{2}$/', (string) $r->booking_time)) {
                        throw new \RuntimeException('format');
                    }
                    $start = new \DateTimeImmutable($r->booking_date . ' ' . $r->booking_time . ':00', $tz);
                    $end   = $start->setTimestamp($start->getTimestamp() + $min * 60);   // elapsed minutes, whatever the clock does in between
                    $db->setQuery(
                        'UPDATE ' . $t . ' SET ' . $db->quoteName('start_utc') . ' = ' . $db->quote($start->setTimezone($utc)->format('Y-m-d H:i:s'))
                        . ', ' . $db->quoteName('end_utc') . ' = ' . $db->quote($end->setTimezone($utc)->format('Y-m-d H:i:s'))
                        . ' WHERE ' . $db->quoteName('id') . ' = ' . (int) $r->id . ' AND ' . $db->quoteName('start_utc') . ' IS NULL'
                    )->execute();
                    $filled++;
                } catch (\Throwable $e) {
                    $skipped++;
                }
            }
        }

        return [$filled, $skipped];
    }
}
