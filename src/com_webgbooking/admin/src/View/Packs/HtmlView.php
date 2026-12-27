<?php

/**
 * @package     com_webgbooking
 * @copyright   (C) 2026 Marco Galassi / WebG
 * @license     GNU General Public License version 2 or later
 */

namespace WebG\Component\Webgbooking\Administrator\View\Packs;

\defined('_JEXEC') or die;

use Joomla\CMS\Language\Text;
use Joomla\CMS\MVC\View\HtmlView as BaseHtmlView;
use Joomla\CMS\Toolbar\ToolbarHelper;
use WebG\Component\Webgbooking\Administrator\Helper\Access;

/**
 * The packages of WebG Booking Advance: the key, the state and Install are a layout of the licence library (pkg_webglicense), that checks for itself who
 * may press what. Without the library the page only says what the packages are. The core keeps no key and calls nobody.
 */
class HtmlView extends BaseHtmlView
{
    /** The product in the catalogue of the licences, and its packages. */
    public const PRODUCT = 'webgbooking';

    public const PACKS = ['studio' => 'Studio', 'clinica' => 'Clinica'];

    /** @var bool */
    protected $library = false;

    public function display($tpl = null)
    {
        Access::admin();
        $this->library = class_exists(\WebG\Library\License\License::class) && is_file(JPATH_LIBRARIES . '/webglicense/layouts/webglicense/packs.php');
        ToolbarHelper::title(Text::_('COM_WEBGBOOKING_PACKS_TITLE'), 'puzzle-piece');

        parent::display($tpl);
    }
}
