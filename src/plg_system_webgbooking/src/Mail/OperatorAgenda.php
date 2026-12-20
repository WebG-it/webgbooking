<?php

/**
 * @package     plg_system_webgbooking
 * @copyright   (C) 2026 Marco Galassi / WebG
 * @license     GNU General Public License version 2 or later
 *
 * The evening email to each operator with the agenda of the next day (Studio 1.0, S1-10). Pure code, no database and no Joomla:
 * the plugin reads the rows and sends; this class decides the time, groups by operator, and writes the email.
 *
 * What it carries, and nothing else: the hour, the service and the name of the customer. No phone, no email of the customer, no notes,
 * no custom answers, no payment data, no link that opens a booking: an agenda is read on a phone in a corridor, and what the customer
 * wrote in the form (it can be health related) never leaves the booking.
 */

namespace WebG\Plugin\System\Webgbooking\Mail;

\defined('_JEXEC') or die;

final class OperatorAgenda
{
    /** The statuses that are on the agenda: a cancelled (or completed, or anything else) booking is never listed. */
    public const LISTED = ['pending', 'confirmed'];

    /** "20:00" or "8:30" to minutes from midnight; anything else = the default (20:00). */
    public static function parseTime(string $s, int $default = 1200): int
    {
        if (preg_match('/^\s*([01]?\d|2[0-3])[:.]([0-5]\d)\s*$/', $s, $m)) {
            return (int) $m[1] * 60 + (int) $m[2];
        }

        return $default;
    }

    /** Is it time? The local clock of the site has reached the chosen minute (and it is not a new day's early hours: the day is the local one). */
    public static function isDue(int $nowTs, \DateTimeZone $tz, int $minute): bool
    {
        $n = (new \DateTimeImmutable('@' . $nowTs))->setTimezone($tz);

        return (int) $n->format('G') * 60 + (int) $n->format('i') >= $minute;
    }

    /** The local date of the next day, Y-m-d (calendar arithmetic on the date, so the 23 or 25 hour days do not matter). */
    public static function tomorrow(int $nowTs, \DateTimeZone $tz): string
    {
        $n = (new \DateTimeImmutable('@' . $nowTs))->setTimezone($tz);

        return $n->setTime(12, 0)->modify('+1 day')->format('Y-m-d');
    }

    /** The key of the register of the sends: one per operator and day. */
    public static function claimKey(int $operatorId, string $date): string
    {
        return 'agenda:' . $operatorId . ':' . $date;
    }

    /**
     * The rows of one day by operator. A row without operator is the one of the default operator. Cancelled and other statuses are left out,
     * the rows come out by hour. Only the three fields of the agenda are kept.
     *
     * @param   object[]  $rows
     * @return  array<int, array<int, array{time:string, service:string, name:string}>>  operator id => lines
     */
    public static function group(array $rows, int $defaultOperatorId): array
    {
        $out = [];
        foreach ($rows as $r) {
            if (!\in_array((string) ($r->status ?? ''), self::LISTED, true)) {
                continue;
            }
            $op = (int) ($r->operator_id ?? 0);
            if ($op <= 0) {
                $op = $defaultOperatorId;
            }
            if ($op <= 0) {
                continue;
            }
            $out[$op][] = [
                'time'    => self::cleanTime((string) ($r->booking_time ?? '')),
                'service' => self::oneLine((string) ($r->event_name ?? '')),
                'name'    => self::oneLine((string) ($r->customer_name ?? '')),
            ];
        }
        foreach ($out as &$lines) {
            usort($lines, static fn(array $a, array $b): int => strcmp($a['time'], $b['time']) ?: strcmp($a['name'], $b['name']));
        }
        unset($lines);

        return $out;
    }

    /**
     * Subject, HTML and plain text. Every value is escaped for the part it goes into; the subject has no line breaks.
     *
     * @param   array<int, array{time:string, service:string, name:string}>  $lines
     * @param   array<string, string>  $t  texts: subject (with %1$s the date, %2$d the count), intro (%1$s name, %2$s date), service_none, footer
     * @return  array{subject:string, html:string, text:string}
     */
    public static function render(string $operatorName, string $dateLabel, array $lines, array $t): array
    {
        $subject = self::oneLine(sprintf($t['subject'], $dateLabel, \count($lines)));
        $intro   = sprintf($t['intro'], self::oneLine($operatorName), $dateLabel);
        $none    = $t['service_none'] ?? '';

        $html = '<div style="font-family:Arial,Helvetica,sans-serif;font-size:15px;color:#1f2937"><p>' . self::h($intro) . '</p>'
            . '<table role="presentation" cellpadding="6" cellspacing="0" style="border-collapse:collapse">';
        $text = $intro . "\n\n";
        foreach ($lines as $l) {
            $service = $l['service'] !== '' ? $l['service'] : $none;
            $html   .= '<tr><td style="border-top:1px solid #e5e7eb;font-weight:bold;white-space:nowrap">' . self::h($l['time']) . '</td>'
                . '<td style="border-top:1px solid #e5e7eb">' . self::h($service) . '</td>'
                . '<td style="border-top:1px solid #e5e7eb">' . self::h($l['name']) . '</td></tr>';
            $text   .= $l['time'] . '  ' . $service . '  ' . $l['name'] . "\n";
        }
        $html .= '</table>';
        if (($t['footer'] ?? '') !== '') {
            $html .= '<p style="color:#6b7280;font-size:13px">' . self::h($t['footer']) . '</p>';
            $text .= "\n" . $t['footer'] . "\n";
        }
        $html .= '</div>';

        return ['subject' => $subject, 'html' => $html, 'text' => $text];
    }

    private static function cleanTime(string $s): string
    {
        return preg_match('/^\d{1,2}:\d{2}$/', $s) ? $s : '';
    }

    /** One line of plain words: control characters and line breaks become a space. */
    private static function oneLine(string $s): string
    {
        return trim((string) preg_replace('/[\x00-\x1F\x7F]+/u', ' ', $s));
    }

    private static function h(string $s): string
    {
        return htmlspecialchars($s, ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8');
    }
}
