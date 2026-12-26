<?php

/**
 * @package     com_webgbooking
 * @copyright   (C) 2026 Marco Galassi / WebG
 * @license     GNU General Public License version 2 or later
 */

namespace WebG\Component\Webgbooking\Administrator\Controller;

\defined('_JEXEC') or die;

use Joomla\CMS\Access\Exception\NotAllowed;
use Joomla\CMS\Factory;
use Joomla\CMS\Language\Text;
use Joomla\CMS\MVC\Controller\BaseController;
use Joomla\CMS\Router\Route;
use Joomla\CMS\Session\Session;
use Joomla\Database\DatabaseInterface;
use WebG\Component\Webgbooking\Administrator\Helper\Export;

class DisplayController extends BaseController
{
    protected $default_view = 'bookings';

    /** The bookings export streams customer PII — require component management rights. */
    private function requireManage(): void
    {
        if (!Factory::getApplication()->getIdentity()->authorise('core.manage', 'com_webgbooking')) {
            throw new NotAllowed(Text::_('JERROR_ALERTNOAUTHOR'), 403);
        }
    }

    /** The addresses of the exports that existed before: they stay. */
    public function exportcsv(): void
    {
        $this->send('bookings', 'csv');
    }

    public function exportxlsx(): void
    {
        $this->send('bookings', 'xlsx');
    }

    /** what = bookings | customers | operators, as = csv | xlsx | ods */
    public function export(): void
    {
        $this->send($this->app->getInput()->getCmd('what', ''), $this->app->getInput()->getCmd('as', ''));
    }

    private function send(string $what, string $as): void
    {
        if (!Session::checkToken('get')) {
            throw new NotAllowed(Text::_('JINVALID_TOKEN'), 403);
        }
        $this->requireManage();
        if (!\in_array($what, Export::WHAT, true) || !isset(Export::TYPES[$as])) {
            throw new \RuntimeException(Text::_('JERROR_PAGE_NOT_FOUND'), 404);
        }
        $app  = Factory::getApplication();
        $file = Export::file(Export::rows($what, Factory::getContainer()->get(DatabaseInterface::class), $app->getIdentity()), $as);
        if ($file === '') {
            $app->enqueueMessage(Text::_('COM_WEBGBOOKING_XLSX_NOZIP'), 'warning');
            $app->redirect(Route::_('index.php?option=com_webgbooking&view=bookings', false));

            return;
        }
        $app->setHeader('Content-Type', Export::TYPES[$as], true);
        $app->setHeader('Content-Disposition', 'attachment; filename="webgbooking-' . ($what === 'bookings' ? '' : $what . '-') . date('Ymd-His') . '.' . $as . '"', true);
        $app->setHeader('Cache-Control', 'private, no-store', true);
        $app->sendHeaders();
        echo $file;
        $app->close();
    }
}
