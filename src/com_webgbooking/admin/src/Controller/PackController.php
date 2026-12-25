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
use Joomla\CMS\Toolbar\ToolbarHelper;
use WebG\Plugin\System\Webgbooking\Event\BookingEvent;
use WebG\Plugin\System\Webgbooking\Event\PackAdminEvent;
use WebG\Plugin\System\Webgbooking\Service\AdminMenu;
use WebG\Plugin\System\Webgbooking\Service\Capabilities;
use WebG\Plugin\System\Webgbooking\Service\Events;
use WebG\Plugin\System\Webgbooking\Service\Licence;
use WebG\Plugin\System\Webgbooking\Service\StaffScope;

/**
 * The controller that delegates (plan 5): the screens of the packages (Studio, Clinica ...) live in their plugins and are served
 * by this component, so no second component is needed. Two tasks only:
 *
 *   task=pack.display&pack=studio&view=operators   a screen (GET)
 *   task=pack.submit&pack=studio                   a write (POST, form token), the package answers with a redirect
 *
 * What protects the request is here and a package cannot skip it: the user must manage the component; a write must be a POST with
 * a valid token and the user must have core.create, core.edit or core.edit.state; a package that is not licensed (read only) never gets a write;
 * the package must be installed, enabled and declared. The package then checks what is its own (limits, fields, ownership).
 */
class PackController extends BaseController
{
    protected $default_view = 'bookings';

    /** A screen of a package (GET). Reading needs the right to manage the component, nothing else. */
    public function display($cachable = false, $urlparams = [])
    {
        $event = $this->ask(PackAdminEvent::MODE_DISPLAY);

        // a screen that cannot be shown (a form for what does not exist, one that is not allowed) sends the user back with a message
        if ($event->getOutput() === '' && ($red = $event->getRedirect()) !== null) {
            $this->setRedirect(Route::_($red['link'], false), $red['message'], $red['type']);

            return $this;
        }
        if (!$event->isHandled() || $event->getOutput() === '') {
            throw new \RuntimeException(Text::_('COM_WEBGBOOKING_PACK_NOTFOUND'), 404);
        }

        $title = $event->getTitle();
        // the toolbar prints the title as it is: what comes from a package (the words of the sector may be typed by the site) is escaped here
        ToolbarHelper::title(htmlspecialchars($title !== '' ? Text::_($title) : Text::_('COM_WEBGBOOKING'), ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8'), 'users');
        echo AdminMenu::render();
        echo $event->getOutput();
        // no button = no empty bar at the top
        if (!$this->app->getDocument()->getToolbar()->getItems()) {
            $this->app->getDocument()->getWebAssetManager()->addInlineStyle('.toggler-toolbar { display: none; } #subhead-container { position: static; height: 1rem; min-height: 0; margin: 0 !important; padding: 0; border: 0; background: none; box-shadow: none; }');
        }

        return $this;
    }

    /** A write (POST). The package answers with where to go; with no answer the user goes back to the package's first screen. */
    public function submit()
    {
        $event = $this->ask(PackAdminEvent::MODE_SUBMIT);
        $red   = $event->getRedirect();
        $pack  = (string) $this->app->getInput()->get('pack', '', 'string');

        if ($red === null) {
            // a package that did not answer a write did nothing: say so, never "saved"
            $this->setRedirect(Route::_('index.php?option=com_webgbooking&task=pack.display&pack=' . (BookingEvent::packOk($pack) ? $pack : ''), false), Text::_('COM_WEBGBOOKING_PACK_NOTFOUND'), 'error');

            return $this;
        }
        $this->setRedirect(Route::_($red['link'], false), $red['message'], $red['type']);

        return $this;
    }

    /** Every check of the request, then the question to the package. */
    private function ask(string $mode): PackAdminEvent
    {
        $app  = Factory::getApplication();
        $user = $app->getIdentity();

        if ($user === null || !$user->authorise('core.manage', 'com_webgbooking')) {
            throw new NotAllowed(Text::_('JERROR_ALERTNOAUTHOR'), 403);
        }

        // where this user may act, from the permissions of Joomla on the component and on each operator; a package limits its screens and its writes to it
        $db     = \Joomla\CMS\Factory::getContainer()->get(\Joomla\Database\DatabaseInterface::class);
        $scopes = [
            'view'      => StaffScope::forView($db, $user),
            'edit'      => StaffScope::forEdit($db, $user),
            'schedule'  => StaffScope::forSchedule($db, $user),
            'structure' => StaffScope::forStructure($db, $user),
        ];

        // who may change the bookings or the hours of one operator needs no core.edit on the component (that would open the event types and the emails
        // too): his own permission is enough to write, and every screen of a package checks the scope of what is written
        $books = StaffScope::any($scopes['edit']);
        $works = $books || StaffScope::any($scopes['schedule']) || StaffScope::any($scopes['structure']);
        $can   = [
            'create' => $works || (bool) $user->authorise('core.create', 'com_webgbooking'),
            'edit'   => $works || (bool) $user->authorise('core.edit', 'com_webgbooking'),
            'state'  => $books || StaffScope::any($scopes['structure']) || (bool) $user->authorise('core.edit.state', 'com_webgbooking'),
        ];

        if ($mode === PackAdminEvent::MODE_SUBMIT) {
            if (strtoupper($this->app->getInput()->getMethod()) !== 'POST') {
                throw new NotAllowed(Text::_('JERROR_ALERTNOAUTHOR'), 403);
            }
            if (!Session::checkToken('post')) {
                throw new NotAllowed(Text::_('JINVALID_TOKEN'), 403);
            }
            if (!$can['create'] && !$can['edit'] && !$can['state']) {
                throw new NotAllowed(Text::_('JERROR_ALERTNOAUTHOR'), 403);
            }
        }

        // the names are read as typed and judged as typed: a name that is cleaned into a valid one ("../studio" into "studio") is not served
        $pack = (string) $this->app->getInput()->get('pack', '', 'string');
        $view = (string) $this->app->getInput()->get('view', '', 'string');
        if (!BookingEvent::packOk($pack) || ($view !== '' && !preg_match('/^[a-z][a-z0-9_]{0,31}$/', $view))
            || !\array_key_exists($pack, Capabilities::declared())) {
            throw new \RuntimeException(Text::_('COM_WEBGBOOKING_PACK_NOTFOUND'), 404);
        }

        $readOnly = Licence::readOnly($pack);
        if ($mode === PackAdminEvent::MODE_SUBMIT && $readOnly) {
            throw new NotAllowed(Text::_('COM_WEBGBOOKING_PACK_READONLY'), 403);
        }
        $show = $can;
        if ($mode !== PackAdminEvent::MODE_SUBMIT) {
            // a screen is read: Joomla has no token on a GET, so a package gets no right to write while it displays
            // (a link in a mail cannot make it act); every write goes through pack.submit. The real rights go to the package as `show`, to draw the buttons.
            $can = ['create' => false, 'edit' => false, 'state' => false];
        }


        return Events::adminPack(new PackAdminEvent($pack, $mode, $view, $this->app->getInput(), $readOnly, Capabilities::all(), $can, $show, $scopes));
    }
}
