<?php

/**
 * @package     com_webgbooking
 * @copyright   (C) 2026 Marco Galassi / WebG
 * @license     GNU General Public License version 2 or later
 */

namespace WebG\Component\Webgbooking\Administrator\Helper;

\defined('_JEXEC') or die;

use Joomla\CMS\Factory;
use Joomla\CMS\HTML\HTMLHelper;
use Joomla\CMS\Language\Text;
use Joomla\CMS\Router\Route;
use Joomla\CMS\Session\Session;
use Joomla\CMS\User\User;
use Joomla\Database\DatabaseInterface;
use WebG\Plugin\System\Webgbooking\Service\InPerson;
use WebG\Plugin\System\Webgbooking\Service\People;
use WebG\Plugin\System\Webgbooking\Service\Place;
use WebG\Plugin\System\Webgbooking\Service\StaffScope;

/**
 * The files to take away: bookings, customers (who booked, put together from the bookings) and operators, as CSV, Excel or OpenDocument spreadsheet
 * (LibreOffice, Google Sheets). Each holds only what the user may see (StaffScope), like the lists on the screen.
 */
final class Export
{
    public const WHAT  = ['bookings', 'customers', 'operators'];
    public const TYPES = [
        'csv'  => 'text/csv; charset=utf-8',
        'xlsx' => 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        'ods'  => 'application/vnd.oasis.opendocument.spreadsheet',
    ];

    private const NAMES = ['xlsx' => 'Excel', 'csv' => 'CSV', 'ods' => 'ODS'];

    private const BOOKING = ['ID', 'CREATED', 'DATE', 'TIME', 'NAME', 'EMAIL', 'PHONE', 'GUEST', 'NOTES', 'STATUS', 'MEETING', 'CUSTOM', 'LOCATION', 'DURATION', 'EVENT', 'PAYMENT', 'AMOUNT', 'CURRENCY', 'STRIPE_SESSION', 'STRIPE_INTENT'];

    /** One "Export" menu in the toolbar, at the top of the screen, the same wherever there is something to take away. Operators only where there is more than one. */
    public static function toolbar(array $what): void
    {
        $what = self::there($what);
        if (!$what) {
            return;
        }
        $menu = Factory::getApplication()->getDocument()->getToolbar()->dropdownButton('wgb-export', 'COM_WEBGBOOKING_EXPORT')
            ->toggleSplit(false)->icon('icon-download')->buttonClass('btn btn-action')->listCheck(false)->getChildToolbar();
        foreach ($what as $w) {
            foreach (self::NAMES as $as => $name) {
                // the words of the sector may be typed by the site, and the toolbar prints a text as it is
                $menu->linkButton('wgb-export-' . $w . '-' . $as, self::esc(LabelHelper::text('COM_WEBGBOOKING_EXPORT_' . strtoupper($w))) . ' (' . $name . ')')
                    ->url(self::link($w, $as))
                    ->icon('icon-file-alt')->attributes(['title' => Text::_('COM_WEBGBOOKING_EXPORT_AS_' . strtoupper($as))]);
            }
        }
    }

    /** The same menu as one icon, for a screen that has a bar of its own and no other button in the toolbar. Its name appears on the mouse, the formats on the click. */
    public static function menu(array $what): string
    {
        $what = self::there($what);
        if (!$what) {
            return '';
        }
        HTMLHelper::_('bootstrap.dropdown', '.dropdown-toggle');
        $name = self::esc(Text::_('COM_WEBGBOOKING_EXPORT'));
        $h    = '<div class="dropdown wgb-export"><button type="button" class="btn btn-outline-secondary dropdown-toggle" data-bs-toggle="dropdown" aria-expanded="false" title="' . $name . '">'
            . '<span class="icon-download" aria-hidden="true"></span><span class="visually-hidden">' . $name . '</span></button><ul class="dropdown-menu dropdown-menu-end">';
        foreach ($what as $i => $w) {
            $h .= ($i ? '<li><hr class="dropdown-divider"></li>' : '') . '<li><h6 class="dropdown-header">' . self::esc(LabelHelper::text('COM_WEBGBOOKING_EXPORT_' . strtoupper($w))) . '</h6></li>';
            foreach (self::NAMES as $as => $type) {
                $h .= '<li><a class="dropdown-item" href="' . self::esc(self::link($w, $as)) . '" title="' . self::esc(Text::_('COM_WEBGBOOKING_EXPORT_AS_' . strtoupper($as))) . '">' . $type . '</a></li>';
            }
        }

        return $h . '</ul></div>';
    }

    /** What there is to take away among what was asked: the operators only where there is more than one. */
    private static function there(array $what): array
    {
        return \in_array('operators', $what, true) && \count(self::table(Factory::getContainer()->get(DatabaseInterface::class), '#__webgbooking_operators')) < 2
            ? array_values(array_diff($what, ['operators'])) : $what;
    }

    private static function link(string $what, string $as): string
    {
        return Route::_('index.php?option=com_webgbooking&task=export&what=' . $what . '&as=' . $as . '&' . Session::getFormToken() . '=1', false);
    }

    /** @return list<list<string>> the titles of the columns, then the rows */
    public static function rows(string $what, DatabaseInterface $db, ?User $user): array
    {
        $scope = StaffScope::forView($db, $user);
        if ($what === 'operators') {
            return self::operators($db, $scope);
        }
        $q = $db->getQuery(true)->select('*')->from($db->quoteName('#__webgbooking_bookings'))
            ->where(StaffScope::condition($scope, $db->quoteName('operator_id'), $db->quoteName('location_id')) ?? '1 = 1')
            ->order($db->quoteName('booking_date') . ' DESC')->order($db->quoteName('booking_time') . ' DESC');
        if ($what === 'customers') {
            $q->where($db->quoteName('status') . " NOT IN ('expired', 'awaiting_payment')");

            return self::customers($db->setQuery($q)->loadObjectList() ?: [], Factory::getDate('now', Factory::getApplication()->get('offset', 'UTC'))->format('Y-m-d', true));
        }

        return self::bookings($db, $db->setQuery($q)->loadObjectList() ?: []);
    }

    /** The columns are the ones of always; the operator and the place come after them, only on a site that has more than one operator. */
    private static function bookings(DatabaseInterface $db, array $rows): array
    {
        $ops   = self::table($db, '#__webgbooking_operators');
        $many  = \count($ops) > 1;
        $sites = $many ? self::table($db, '#__webgbooking_locations') : [];
        $out   = [array_map(static fn(string $k): string => Text::_('COM_WEBGBOOKING_CSV_' . $k), self::BOOKING)];
        if ($many) {
            array_push($out[0], LabelHelper::text('COM_WEBGBOOKING_CSV_OPERATOR'), LabelHelper::text('COM_WEBGBOOKING_CSV_PLACE'));
        }
        foreach ($rows as $r) {
            $x = [
                $r->id, $r->created, $r->booking_date, $r->booking_time, $r->customer_name, $r->customer_email, $r->customer_phone, $r->guest_email, $r->notes, $r->status, $r->meeting_url,
                self::answers($r->custom_data ?? ''), self::where($r), $r->duration_min, $r->event_name, $r->payment_status,
                ($r->amount_cents ?? null) !== null ? number_format(((int) $r->amount_cents) / 100, 2, '.', '') : '', $r->currency, $r->stripe_session_id, $r->stripe_payment_intent,
            ];
            if ($many) {
                array_push($x, $ops[(int) ($r->operator_id ?? 0)]->title ?? '', Place::kind($r) === 'place' ? (InPerson::of($r)['t'] ?? $sites[(int) ($r->location_id ?? 0)]->title ?? '') : '');
            }
            $out[] = array_map('strval', $x);
        }

        return $out;
    }

    /**
     * Who booked, once each (People says who is the same person). The contacts are the ones of the latest booking. Pure, but for the titles.
     *
     * @param  list<object>  $rows  from the latest to the oldest
     */
    public static function customers(array $rows, string $today): array
    {
        $all = [];
        foreach (People::group($rows) as $group) {
            $c = ['name' => trim((string) preg_replace('/\s+/u', ' ', (string) $group[0]->customer_name)), 'email' => trim((string) $group[0]->customer_email), 'phone' => '', 'n' => \count($group), 'done' => 0, 'missed' => 0, 'cancelled' => 0, 'first' => '', 'last' => '', 'next' => ''];
            foreach ($group as $r) {
                if ($c['phone'] === '') {
                    $c['phone'] = trim((string) $r->customer_phone);
                }
                $day = (string) $r->booking_date;
                $c['done']      += (int) ($r->status === 'completed');
                $c['missed']    += (int) ($r->status === 'no-show');
                $c['cancelled'] += (int) ($r->status === 'cancelled');
                if ($r->status !== 'cancelled') {
                    $c['first'] = $c['first'] === '' ? $day : min($c['first'], $day);
                    if ($day >= $today) {
                        $c['next'] = $c['next'] === '' ? $day : min($c['next'], $day);
                    } else {
                        $c['last'] = max($c['last'], $day);
                    }
                }
            }
            $all[] = $c;
        }
        usort($all, static fn(array $a, array $b): int => strcmp(mb_strtolower($a['name']), mb_strtolower($b['name'])) ?: strcmp($a['email'], $b['email']));

        return [
            array_map(static fn(string $k): string => Text::_('COM_WEBGBOOKING_CSV_' . $k), ['NAME', 'EMAIL', 'PHONE', 'C_BOOKINGS', 'C_DONE', 'C_MISSED', 'C_CANCELLED', 'C_FIRST', 'C_LAST', 'C_NEXT']),
            ...array_map(static fn(array $c): array => array_map('strval', array_values($c)), $all),
        ];
    }

    private static function operators(DatabaseInterface $db, array $scope): array
    {
        $sites    = self::table($db, '#__webgbooking_locations');
        $services = self::table($db, '#__webgbooking_eventtypes');
        $n        = $db->quoteName(...);
        $takes    = $hours = [];
        foreach ($db->setQuery($db->getQuery(true)->select($n(['service_id', 'operator_id']))->from($n('#__webgbooking_service_operator'))->order($n('service_id')))->loadObjectList() ?: [] as $r) {
            $takes[(int) $r->operator_id][] = $services[(int) $r->service_id]->title ?? '';
        }
        $today = $db->quote(Factory::getDate()->format('Y-m-d'));
        foreach ($db->setQuery(
            $db->getQuery(true)->select($n(['operator_id', 'weekday', 'start_min', 'end_min']))->from($n('#__webgbooking_schedules'))
                ->where('(' . $n('valid_from') . ' IS NULL OR ' . $n('valid_from') . ' <= ' . $today . ')')->where('(' . $n('valid_to') . ' IS NULL OR ' . $n('valid_to') . ' >= ' . $today . ')')
                ->order('(' . $n('weekday') . ' + 6) % 7, ' . $n('start_min'))
        )->loadObjectList() ?: [] as $r) {
            $day = Text::_(['SUN', 'MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT'][(int) $r->weekday % 7]);
            $hours[(int) $r->operator_id][$day][] = sprintf('%02d:%02d-%02d:%02d', intdiv((int) $r->start_min, 60), $r->start_min % 60, intdiv((int) $r->end_min, 60), $r->end_min % 60);
        }
        $base = (int) (array_key_first(array_filter($sites, static fn(object $l): bool => (int) $l->is_default === 1)) ?? 0); // who has no place belongs to the default one
        $out = [array_map(static fn(string $k): string => LabelHelper::text('COM_WEBGBOOKING_CSV_' . $k), ['ID', 'NAME', 'EMAIL', 'PHONE', 'PLACE', 'O_ACTIVE', 'O_SERVICES', 'O_HOURS'])];
        foreach (self::table($db, '#__webgbooking_operators') as $id => $o) {
            if (!StaffScope::allowsOperator($scope, $id)) {
                continue;
            }
            $own = (int) $o->use_site_hours === 0 ? ($hours[$id] ?? []) : [];
            $out[] = [
                (string) $id, (string) $o->title, (string) $o->email, (string) $o->phone, (string) ($sites[(int) ($o->location_id ?? 0) ?: $base]->title ?? ''), Text::_((int) $o->state === 1 ? 'JYES' : 'JNO'),
                implode(', ', array_filter($takes[$id] ?? [])),
                $own ? implode('; ', array_map(static fn(string $d, array $h): string => $d . ' ' . implode(' ', $h), array_keys($own), $own)) : LabelHelper::text('COM_WEBGBOOKING_CSV_O_INHERIT'),
            ];
        }

        return $out;
    }

    /** @return array<int,object> the rows of a small table by id; empty when it is not there */
    private static function table(DatabaseInterface $db, string $table): array
    {
        try {
            return $db->setQuery($db->getQuery(true)->select('*')->from($db->quoteName($table))->order($db->quoteName('ordering') . ', ' . $db->quoteName('id')))->loadObjectList('id') ?: [];
        } catch (\Throwable $e) {
            return [];
        }
    }

    /** meet, phone or place, as always; a meeting in person says where. */
    private static function where(object $r): string
    {
        $a = Place::kind($r) === 'place' ? Place::addressFor($r) : '';

        return $a !== '' ? 'place: ' . $a : Place::kind($r);
    }

    /** The answers of the form (JSON) as "Question: answer | ...". */
    private static function answers($json): string
    {
        $parts = [];
        foreach (json_decode((string) $json, true) ?: [] as $it) {
            if (\is_array($it) && isset($it['l'])) {
                $parts[] = $it['l'] . ': ' . ($it['v'] ?? '');
            }
        }

        return implode(' | ', $parts);
    }

    // ------------------------------------------------------------------ the files

    /** The file, '' when it cannot be made (Excel and ODS are zip files: the server needs ZipArchive). */
    public static function file(array $rows, string $as): string
    {
        return match ($as) {
            'csv'   => self::csv($rows),
            'xlsx'  => self::zip(self::xlsx($rows)),
            'ods'   => self::zip(self::ods($rows)),
            default => '',
        };
    }

    private static function csv(array $rows): string
    {
        $f = fopen('php://temp', 'r+');
        fwrite($f, "\xEF\xBB\xBF"); // so Excel reads the accents
        foreach ($rows as $i => $row) {
            fputcsv($f, $i ? array_map([self::class, 'cell'], $row) : $row, ',', '"', ''); // no escape character: with one, a backslash before a quote would open a new cell
        }
        rewind($f);

        return (string) stream_get_contents($f);
    }

    /** What a spreadsheet would run as a formula is written as text, also after a ";" or a new line (an Excel that splits the columns there would see a new cell). */
    private static function cell(string $v): string
    {
        $v = (string) preg_replace('/([;\t\r\n]\s*"?)(?=[=+\-@])/', "$1'", $v);

        return $v !== '' && \in_array($v[0], ['=', '+', '-', '@', "\t", "\r"], true) ? "'" . $v : $v;
    }

    /** @return array<string,string> name => content, every cell a text (nothing is ever a formula) */
    private static function xlsx(array $rows): array
    {
        $col = static function (int $n): string {
            $s = '';
            for ($n++; $n > 0; $n = intdiv($n - 1, 26)) {
                $s = \chr(65 + ($n - 1) % 26) . $s;
            }

            return $s;
        };
        $x = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>';
        foreach ($rows as $i => $row) {
            $x .= '<row r="' . ($i + 1) . '">';
            foreach (array_values($row) as $c => $v) {
                $x .= '<c r="' . $col($c) . ($i + 1) . '" t="inlineStr"><is><t xml:space="preserve">' . self::esc($v) . '</t></is></c>';
            }
            $x .= '</row>';
        }

        return [
            '[Content_Types].xml'        => '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>',
            '_rels/.rels'                => '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>',
            'xl/workbook.xml'            => '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Bookings" sheetId="1" r:id="rId1"/></sheets></workbook>',
            'xl/_rels/workbook.xml.rels' => '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/></Relationships>',
            'xl/worksheets/sheet1.xml'   => $x . '</sheetData></worksheet>',
        ];
    }

    /** @return array<string,string> */
    private static function ods(array $rows): array
    {
        $x = '<?xml version="1.0" encoding="UTF-8"?><office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0"'
            . ' xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" office:version="1.2"><office:body><office:spreadsheet><table:table table:name="WebG Booking"><table:table-column table:number-columns-repeated="' . max(1, \count($rows[0] ?? [])) . '"/>';
        foreach ($rows as $row) {
            $x .= '<table:table-row>';
            foreach ($row as $v) {
                $x .= '<table:table-cell office:value-type="string"><text:p>' . str_replace("\n", '</text:p><text:p>', self::esc(str_replace(["\r\n", "\r"], "\n", $v))) . '</text:p></table:table-cell>';
            }
            $x .= '</table:table-row>';
        }

        return [
            'mimetype'              => self::TYPES['ods'],
            'META-INF/manifest.xml' => '<?xml version="1.0" encoding="UTF-8"?><manifest:manifest xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0" manifest:version="1.2"><manifest:file-entry manifest:full-path="/" manifest:media-type="' . self::TYPES['ods'] . '"/><manifest:file-entry manifest:full-path="content.xml" manifest:media-type="text/xml"/></manifest:manifest>',
            'content.xml'           => $x . '</table:table></office:spreadsheet></office:body></office:document-content>',
        ];
    }

    private static function zip(array $files): string
    {
        $tmp = class_exists('ZipArchive') ? tempnam(sys_get_temp_dir(), 'wgbx') : false;
        if ($tmp === false) {
            return '';
        }
        $zip = new \ZipArchive();
        $out = '';
        if ($zip->open($tmp, \ZipArchive::OVERWRITE) === true) {
            foreach ($files as $name => $content) {
                $zip->addFromString($name, $content);
                if ($name === 'mimetype') {
                    $zip->setCompressionName($name, \ZipArchive::CM_STORE); // the rule of OpenDocument: first and not compressed
                }
            }
            $out = $zip->close() ? (string) file_get_contents($tmp) : '';
        }
        @unlink($tmp);

        return $out;
    }

    /** For HTML and XML: escaped, without the control characters XML refuses. */
    private static function esc($v): string
    {
        return htmlspecialchars((string) preg_replace('/[\x00-\x08\x0B\x0C\x0E-\x1F]/', '', (string) $v), ENT_QUOTES | ENT_XML1 | ENT_SUBSTITUTE, 'UTF-8');
    }
}
