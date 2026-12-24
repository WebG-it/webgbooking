<?php

/**
 * @package     com_webgbooking
 * @copyright   (C) 2026 Marco Galassi / WebG
 * @license     GNU General Public License version 2 or later
 */

namespace WebG\Component\Webgbooking\Administrator\View\Bookings;

\defined('_JEXEC') or die;

use Joomla\CMS\Factory;
use Joomla\CMS\Language\Text;
use Joomla\CMS\MVC\View\HtmlView as BaseHtmlView;
use Joomla\CMS\Toolbar\ToolbarHelper;
use WebG\Component\Webgbooking\Administrator\Helper\Export;

class HtmlView extends BaseHtmlView
{
    protected $items;
    protected $pagination;
    public $filterForm;
    public $activeFilters;
    protected $state;
    public $stats;
    public $canEditState = false;
    public $canDelete = false;
    /** @var array<int, array{0:string,1:string}> banners shown above the list: [bootstrap class, text] */
    public $alerts = [];
    /** @var object[] the first bookings that need somebody (Attention says why) */
    public $attention = [];
    /** @var array<int,string> who takes the booking and where, by id: only when there is more than one (with one the line would say nothing) */
    public $operators = [];
    public $places = [];
    public $ipDiag = '';
    /** The address of the visitors is not read well: said openly, not among the technical data. */
    public $ipBad = false;

    public function display($tpl = null)
    {
        $model               = $this->getModel();
        $this->items         = $model->getItems();
        $this->pagination    = $model->getPagination();
        $this->state         = $model->getState();
        $this->filterForm    = $model->getFilterForm();
        $this->activeFilters = $model->getActiveFilters();
        $this->stats         = $this->getModel()->getStats();

        $user               = Factory::getApplication()->getIdentity();
        $this->canEditState = \WebG\Plugin\System\Webgbooking\Service\StaffScope::any(\WebG\Plugin\System\Webgbooking\Service\StaffScope::forEdit(Factory::getContainer()->get(\Joomla\Database\DatabaseInterface::class), $user));
        $this->canDelete    = $user->authorise('core.delete', 'com_webgbooking');

        $this->attention = $model->getAttention();
        $this->operators = $this->names('operators');
        $this->places    = $this->names('locations');
        $this->alerts    = $this->collectAlerts();
        $this->ipDiag = $this->ipDiagnostic($user);

        $this->addToolbar();

        parent::display($tpl);
    }

    /** @return array<int,string> */
    private function names(string $table): array
    {
        try {
            $db   = Factory::getContainer()->get(\Joomla\Database\DatabaseInterface::class);
            $rows = $db->setQuery($db->getQuery(true)->select($db->quoteName(['id', 'title']))->from($db->quoteName('#__webgbooking_' . $table)))->loadAssocList('id', 'title') ?: [];

            return \count($rows) > 1 ? array_map('strval', $rows) : [];
        } catch (\Throwable $e) {
            return [];
        }
    }

    /**
     * One diagnostic line for the current request of a component administrator: how the visitor address is detected
     * (Cloudflare header accepted or not), the format of REMOTE_ADDR and the last three characters of the detected address.
     */
    private function ipDiagnostic($user): string
    {
        try {
            if (!$user->authorise('core.admin', 'com_webgbooking') || !\Joomla\CMS\Plugin\PluginHelper::isEnabled('system', 'webgbooking')) {
                return '';
            }
            $engine = Factory::getApplication()->bootPlugin('webgbooking', 'system');
            if (!method_exists($engine, 'ipDiagnosis')) {
                return '';
            }
            $in = Factory::getApplication()->getInput()->server;
            $d  = $engine->ipDiagnosis((string) $in->getString('REMOTE_ADDR', ''), (string) $in->getString('HTTP_CF_CONNECTING_IP', ''));

            $this->ipBad = \in_array($d['mode'], ['unrecognized', 'noheader'], true);

            return Text::sprintf('COM_WEBGBOOKING_IPDIAG_LINE', Text::_('COM_WEBGBOOKING_IPDIAG_MODE_' . strtoupper($d['mode'])), Text::_('COM_WEBGBOOKING_IPDIAG_FMT_' . strtoupper($d['fmt'])), $d['tail'] === '' ? '-' : '...' . $d['tail']);
        } catch (\Throwable $e) {
            return '';
        }
    }

    /** Things the admin must not miss: test-mode Stripe, undecryptable keys (the bookings that need somebody have their own panel). */
    private function collectAlerts(): array
    {
        $out = [];

        try {
            if (\Joomla\CMS\Plugin\PluginHelper::isEnabled('system', 'webgbooking')) {
                $engine = Factory::getApplication()->bootPlugin('webgbooking', 'system');
                if (method_exists($engine, 'stripeStatus')) {
                    $st = $engine->stripeStatus();
                    if (!empty($st['configured']) && empty($st['live'])) {
                        $out[] = ['warning', Text::_('COM_WEBGBOOKING_BANNER_TEST_MODE')];
                    }
                    if (empty($st['secret_ok'])) {
                        $out[] = ['danger', Text::_('COM_WEBGBOOKING_BANNER_SECRET_BROKEN')];
                    }
                    if (empty($st['whsec_ok'])) {
                        $out[] = ['danger', Text::_('COM_WEBGBOOKING_BANNER_WHSEC_BROKEN')];
                    }
                }
            }
        } catch (\Throwable $e) {
        }

        return $out;
    }

    private function addToolbar(): void
    {
        ToolbarHelper::title(Text::_('COM_WEBGBOOKING'), 'calendar');

        if ($this->canEditState) {
            $toolbar = $this->getDocument()->getToolbar();
            $toolbar->standardButton('check', 'COM_WEBGBOOKING_TB_CONFIRM', 'booking.confirm')->listCheck(true);
            $toolbar->standardButton('checkin', 'COM_WEBGBOOKING_TB_COMPLETE', 'booking.complete')->listCheck(true);
            $toolbar->standardButton('minus', 'COM_WEBGBOOKING_TB_NOSHOW', 'booking.noshow')->listCheck(true);
            $toolbar->standardButton('cancel', 'COM_WEBGBOOKING_TB_CANCEL', 'booking.cancel')->listCheck(true);
            ToolbarHelper::divider();
        }

        if ($this->canDelete) {
            ToolbarHelper::deleteList(Text::_('COM_WEBGBOOKING_CONFIRM_DELETE'), 'booking.delete', 'JTOOLBAR_DELETE');
            ToolbarHelper::divider();
        }
        Export::toolbar(Export::WHAT);
        if (Factory::getApplication()->getIdentity()->authorise('core.admin', 'com_webgbooking')) {
            ToolbarHelper::preferences('com_webgbooking');
        }
    }
}
