<?php
// Pure test of Labels placeholders (no Joomla): php tools/tests/labels_unit.php
namespace Joomla\CMS { if (!defined('_JEXEC')) { define('_JEXEC', 1); } class Factory { public static function getApplication() { throw new \RuntimeException('none'); } } }
namespace Joomla\CMS\Language { class Text { public static array $s = []; public static function _($k) { return self::$s[$k] ?? $k; } } }
namespace WebG\Plugin\System\Webgbooking\Booking { class Settings { public static array $o = []; public static function all() { return new class { public function get($k, $d = null) { return \WebG\Plugin\System\Webgbooking\Booking\Settings::$o[$k] ?? $d; } }; } } }
namespace {
    require __DIR__ . '/../../src/plg_system_webgbooking/src/Service/Labels.php';
    use Joomla\CMS\Language\Text;
    use WebG\Plugin\System\Webgbooking\Booking\Settings;
    use WebG\Plugin\System\Webgbooking\Service\Labels;
    foreach (['GENERIC' => ['Cliente', 'Clienti'], 'CLINIC' => ['Paziente', 'Pazienti']] as $sec => [$c, $cs]) {
        Text::$s["COM_WEBGBOOKING_LABEL_{$sec}_CUSTOMER"] = $c;
        Text::$s["COM_WEBGBOOKING_LABEL_{$sec}_CUSTOMERS"] = $cs;
    }
    $fail = 0;
    $t = static function (string $n, bool $ok) use (&$fail) { echo ($ok ? 'ok   ' : 'FAIL ') . $n . "\n"; $fail += $ok ? 0 : 1; };
    $t('generic upper', Labels::fill('%customer%') === 'Cliente');
    $t('generic lower', Labels::fill('Il %customer_l% e %customers_l%') === 'Il cliente e clienti');
    $t('no placeholder untouched, %s kept', Labels::fill('Fra %s e %d') === 'Fra %s e %d');
    Settings::$o['sector'] = 'clinic'; Labels::reset();
    $t('clinic lower', Labels::fill('Al %customer_l%') === 'Al paziente');
    Settings::$o['sector'] = 'custom'; Settings::$o['label_customer'] = '<b>Ospite</b>'; Labels::reset();
    $t('custom escaped of tags, lower', Labels::fill('%customer_l%|%customer%') === 'ospite|Ospite');
    exit($fail ? 1 : 0);
}
