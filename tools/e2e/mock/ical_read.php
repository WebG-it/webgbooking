<?php
// t_v400_ical.py: IcalReader on its own. Input: JSON lines {"ics","from","to","tz","own"}; output: one JSON line each.
define('_JEXEC', 1);
require dirname(__DIR__, 3) . '/src/plg_system_webgbooking/src/Service/IcalReader.php';
use WebG\Plugin\System\Webgbooking\Service\IcalReader;
while (($l = fgets(STDIN)) !== false) {
    $x = json_decode($l, true);
    $t = microtime(true);
    memory_reset_peak_usage();
    $m = memory_get_usage();
    try {
        $r = (new IcalReader(new DateTimeZone($x['tz'] ?? 'Europe/Rome'), (int) $x['from'], (int) $x['to'], (float) ($x['sec'] ?? 8)))->read($x['ics'], isset($x['own']) ? fn($u) => $u === $x['own'] : null);
    } catch (UnexpectedValueException $e) {
        $r = ['err' => $e->getMessage()];
    }
    echo json_encode($r + ['mb' => (int) ((memory_get_peak_usage() - $m) / 1048576), 'ms' => (int) ((microtime(true) - $t) * 1000)]), "\n";
}
