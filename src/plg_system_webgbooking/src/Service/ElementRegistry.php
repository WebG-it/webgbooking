<?php

/**
 * @package     WebG Booking
 * @copyright   (C) 2026 Marco Galassi / WebG
 * @license     GNU General Public License version 2 or later; see LICENSE
 */

namespace WebG\Plugin\System\Webgbooking\Service;

\defined('_JEXEC') or die;

use Joomla\CMS\Factory;
use Joomla\CMS\Language\Text;
use WebG\Plugin\System\Webgbooking\Event\BuilderElementsEvent;

/**
 * The elements of the YOOtheme builder (plan 13.2). The core registers its own and asks the packages for theirs with
 * onWebgbookingBuilderElements. A package that is off (licence not valid) does not register its element: a placeholder with
 * the same type name takes its place, so a page that already uses the element does not break; it prints nothing in the
 * front end and says why in the builder.
 */
final class ElementRegistry
{
    /** The elements of the core: type => path of its element.php. */
    public static function core(string $yoothemeDir): array
    {
        return [
            'wgb_booking'  => $yoothemeDir . '/elements/booking/element.php',
            'wgb_first'    => $yoothemeDir . '/elements/first/element.php',
            'wgb_services' => $yoothemeDir . '/elements/services/element.php',
        ];
    }

    /**
     * What to register: a list of [name, path, pack, active]. Core elements come first and are always active.
     *
     * @return  array<int,array{name:string,path:string,pack:string,active:bool}>
     */
    public static function all(string $yoothemeDir): array
    {
        $out = [];
        foreach (self::core($yoothemeDir) as $name => $path) {
            $out[$name] = ['name' => $name, 'path' => $path, 'pack' => '', 'active' => true];
        }
        if (Events::listening(BuilderElementsEvent::NAME)) {
            foreach (Events::dispatch(new BuilderElementsEvent())->getElements() as $el) {
                if (isset($out[$el['name']])) {
                    continue; // a package never takes the place of an element that exists
                }
                $on  = Licence::isActive($el['pack']);
                $out[$el['name']] = [
                    'name'   => $el['name'],
                    'path'   => $on ? $el['path'] : self::placeholderFile($el['name'], $yoothemeDir),
                    'pack'   => $el['pack'],
                    'active' => $on,
                ];
            }
        }

        return array_values(array_filter($out, static fn($e) => $e['path'] !== '' && is_file($e['path'])));
    }

    /**
     * The config of the placeholder element: same type name, no output, a title that says what is wrong.
     */
    public static function placeholderConfig(string $name, string $yoothemeDir): array
    {
        return [
            'name'      => $name,
            'title'     => Text::_('PLG_SYSTEM_WEBGBOOKING_EL_PLACEHOLDER_TITLE'),
            'group'     => 'WebG',
            'icon'      => '${url:images/cal.svg}',
            'iconSmall' => '${url:images/cal-sm.svg}',
            'element'   => true,
            'width'     => 400,
            'templates' => [
                'render'  => $yoothemeDir . '/elements/placeholder/templates/template.php',
                'content' => $yoothemeDir . '/elements/placeholder/templates/content.php',
            ],
            'fields'    => [],
        ];
    }

    /** A tiny file in the Joomla cache that returns the placeholder config for this name; '' when it cannot be written. */
    private static function placeholderFile(string $name, string $yoothemeDir): string
    {
        if (!preg_match('/^wgb_[a-z0-9_]{1,40}$/', $name)) {
            return '';
        }
        $dir  = rtrim((string) (Factory::getApplication()->get('cache_path', JPATH_CACHE)), '/\\') . '/webgbooking';
        $file = $dir . '/placeholder_' . $name . '.php';
        $code = "<?php\n\\defined('_JEXEC') or die;\nreturn \\" . self::class . '::placeholderConfig(' . var_export($name, true) . ', ' . var_export($yoothemeDir, true) . ");\n";
        try {
            if (!is_file($file) || file_get_contents($file) !== $code) {
                if (!is_dir($dir) && !@mkdir($dir, 0755, true) && !is_dir($dir)) {
                    return '';
                }
                if (@file_put_contents($file, $code) === false) {
                    return '';
                }
            }
        } catch (\Throwable $e) {
            return '';
        }

        return $file;
    }
}
