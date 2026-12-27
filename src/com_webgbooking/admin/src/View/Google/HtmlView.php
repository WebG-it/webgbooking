<?php

/**
 * @package     com_webgbooking
 * @copyright   (C) 2026 Marco Galassi / WebG
 * @license     GNU General Public License version 2 or later
 */

namespace WebG\Component\Webgbooking\Administrator\View\Google;

\defined('_JEXEC') or die;

use Joomla\CMS\Factory;
use Joomla\CMS\Language\Text;
use Joomla\CMS\MVC\View\HtmlView as BaseHtmlView;
use Joomla\CMS\Toolbar\ToolbarHelper;

class HtmlView extends BaseHtmlView
{
    protected $status;

    /** @var list<object> calendars connected with a link */
    protected array $feeds = [];

    /** @var array<int,string> */
    protected array $operators = [];

    public function display($tpl = null)
    {
        \WebG\Component\Webgbooking\Administrator\Helper\Access::admin();
        $model = $this->getModel();
        $this->status = $model ? $model->getStatus() : (object) [
            'connected' => false, 'email' => '', 'hasClientId' => false,
            'redirect' => '', 'connectUrl' => '', 'error' => Text::_('COM_WEBGBOOKING_GOOGLE_MODEL_MISSING'),
        ];

        if ($model) {
            $this->feeds     = $model->getFeeds();
            $this->operators = $model->getOperatorNames();
        }

        $app = Factory::getApplication();
        if ($app->getInput()->getInt('wgbconnected')) {
            $app->enqueueMessage(Text::_('COM_WEBGBOOKING_GOOGLE_OK'), 'success');
        }
        if ($err = $app->getInput()->getString('wgberror', '')) {
            // The plugin passes a short code (state / token / exchange): show one clear line, never raw text.
            $key = 'COM_WEBGBOOKING_GOOGLE_ERR_' . strtoupper(preg_replace('/[^a-z]/', '', strtolower($err)));
            $app->enqueueMessage(Text::_(\in_array($err, ['state', 'token', 'exchange'], true) ? $key : 'COM_WEBGBOOKING_GOOGLE_ERR_OTHER'), 'error');
        }

        ToolbarHelper::title(Text::_('COM_WEBGBOOKING_SUBMENU_GOOGLE'), 'users');

        parent::display($tpl);
    }
}
