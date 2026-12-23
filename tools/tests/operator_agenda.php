<?php

/**
 * Test of Mail\OperatorAgenda (S1-10): hour, day, grouping, cancelled left out, escape, nothing sensitive in the email.
 * Run:  php tools/tests/operator_agenda.php   (prints "AGENDA OK n/n")
 */

\define('_JEXEC', 1);
require \dirname(__DIR__, 2) . '/src/plg_system_webgbooking/src/Mail/OperatorAgenda.php';

use WebG\Plugin\System\Webgbooking\Mail\OperatorAgenda as A;

$n = 0;
$ok = 0;
function t(string $name, bool $cond): void
{
    global $n, $ok;
    $n++;
    if ($cond) {
        $ok++;
    } else {
        echo "FAIL: $name\n";
    }
}

$tz = new DateTimeZone('Europe/Rome');
t('parse 20:00', A::parseTime('20:00') === 1200);
t('parse 8:30', A::parseTime('8:30') === 510);
t('parse 19.15', A::parseTime('19.15') === 1155);
t('parse junk = default', A::parseTime('25:99') === 1200 && A::parseTime('') === 1200 && A::parseTime('sera') === 1200);

$at = static fn(string $s): int => (new DateTimeImmutable($s, $tz))->getTimestamp();
t('not due 19:59', !A::isDue($at('2026-12-20 19:59'), $tz, 1200));
t('due 20:00', A::isDue($at('2026-12-20 20:00'), $tz, 1200));
t('due 23:50', A::isDue($at('2026-12-20 23:50'), $tz, 1200));
t('tomorrow', A::tomorrow($at('2026-12-20 21:00'), $tz) === '2026-12-21');
t('tomorrow year end', A::tomorrow($at('2026-12-31 22:00'), $tz) === '2027-01-01');
t('tomorrow DST (26-10-2026 is 25h)', A::tomorrow($at('2026-10-24 23:30'), $tz) === '2026-10-25' && A::tomorrow($at('2026-10-25 23:30'), $tz) === '2026-10-26');
t('tomorrow of a UTC clock is the local day plus one', A::tomorrow((new DateTimeImmutable('2026-12-20 23:30', new DateTimeZone('UTC')))->getTimestamp(), $tz) === '2026-12-22');
t('key', A::claimKey(3, '2026-12-21') === 'agenda:3:2026-12-21');

$row = static fn(?int $op, string $time, string $svc, string $name, string $st = 'confirmed'): object => (object) ['operator_id' => $op, 'booking_time' => $time, 'event_name' => $svc, 'customer_name' => $name, 'status' => $st, 'notes' => 'dolore al petto', 'customer_phone' => '333', 'customer_email' => 'x@y.it'];
$rows = [
    $row(2, '15:00', 'Visita', 'Zeta'),
    $row(2, '09:30', 'Controllo', 'Alfa'),
    $row(2, '11:00', 'Visita', 'Annullato', 'cancelled'),
    $row(null, '10:00', 'Visita', 'Senza operatore'),
    $row(5, '10:00', 'Visita', 'Altro operatore', 'pending'),
    $row(2, '12:00', 'Visita', 'Fatto', 'completed'),
];
$g = A::group($rows, 1);
t('three operators', array_keys($g) === [2, 1, 5] || (count($g) === 3 && isset($g[1], $g[2], $g[5])));
t('cancelled and completed out', count($g[2]) === 2);
t('sorted by time', $g[2][0]['time'] === '09:30' && $g[2][1]['time'] === '15:00');
t('no operator = default', $g[1][0]['name'] === 'Senza operatore');
t('no default and no operator = dropped', A::group([$row(null, '10:00', 'V', 'N')], 0) === []);
t('only three fields', array_keys($g[2][0]) === ['time', 'service', 'name']);

$texts = ['subject' => 'Agenda di domani, %1$s: %2$d appuntamenti', 'intro' => 'Buonasera %1$s, ecco domani, %2$s.', 'service_none' => 'Appuntamento', 'footer' => 'Piede'];
$g2 = A::group([$row(2, '09:00', '<b>Visita</b>', "Mario <script>alert(1)</script>\r\nBcc: a@b.it")], 1);
$m = A::render("Dott. <i>Rossi</i>", '21/12/2026', $g2[2], $texts);
t('html escaped', !str_contains($m['html'], '<script') && !str_contains($m['html'], '<b>Visita') && str_contains($m['html'], '&lt;script&gt;'));
t('operator name escaped', !str_contains($m['html'], '<i>Rossi') && str_contains($m['html'], '&lt;i&gt;Rossi'));
t('subject one line', !preg_match('/[\r\n]/', $m['subject']) && $m['subject'] === 'Agenda di domani, 21/12/2026: 1 appuntamenti');
t('line break in name is a space', !str_contains($m['text'], "\r") && str_contains($m['text'], 'Mario <script>alert(1)</script> Bcc: a@b.it'));
t('nothing sensitive', !str_contains($m['html'] . $m['text'], 'dolore') && !str_contains($m['html'] . $m['text'], '333') && !str_contains($m['html'] . $m['text'], 'x@y.it'));
$m2 = A::render('Rossi', '21/12/2026', A::group([$row(2, '09:00', '', 'Ugo')], 1)[2], $texts);
t('empty service uses the label', str_contains($m2['text'], '09:00  Appuntamento  Ugo'));
t('bad time cleaned', A::group([$row(2, 'xx', 'V', 'N')], 1)[2][0]['time'] === '');

echo ($ok === $n ? "AGENDA OK $ok/$n" : "AGENDA FAIL $ok/$n") . "\n";
exit($ok === $n ? 0 : 1);
