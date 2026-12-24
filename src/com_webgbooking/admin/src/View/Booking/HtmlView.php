<?php

/**
 * @package     com_webgbooking
 * @copyright   (C) 2026 Marco Galassi / WebG
 * @license     GNU General Public License version 2 or later
 */

namespace WebG\Component\Webgbooking\Administrator\View\Booking;

\defined('_JEXEC') or die;

use Joomla\CMS\Factory;
use Joomla\CMS\Language\Text;
use Joomla\CMS\MVC\View\HtmlView as BaseHtmlView;
use Joomla\CMS\Toolbar\ToolbarHelper;
use Joomla\Database\DatabaseInterface;
use WebG\Plugin\System\Webgbooking\Availability\Planner;
use WebG\Plugin\System\Webgbooking\Service\People;
use WebG\Plugin\System\Webgbooking\Service\StaffScope;

class HtmlView extends BaseHtmlView
{
    protected $item;
    /** What the user may do with this booking: edit, move, and the tasks of its state. */
    protected $can = [];
    /** @var array<int,string> who may take it, the one who has it included: only when there is a choice */
    protected $operators = [];
    /** @var list<object> the other bookings of the same person, the latest first */
    protected $others = [];
    protected $operator = '';
    /** @var array<string,string> what was typed and refused */
    protected $typed = [];

    public function display($tpl = null)
    {
        $id = (int) Factory::getApplication()->getInput()->getInt('id', 0);

        /** @var \WebG\Component\Webgbooking\Administrator\Model\BookingModel $model */
        $model       = $this->getModel();
        $this->item  = $model->getItem($id);

        if (!$this->item) {
            Factory::getApplication()->enqueueMessage(Text::_('COM_WEBGBOOKING_BOOKING_NOT_FOUND'), 'error');
            Factory::getApplication()->redirect('index.php?option=com_webgbooking&view=bookings');

            return;
        }

        ToolbarHelper::title(Text::_('COM_WEBGBOOKING_BOOKING_DETAIL'), 'calendar');

        $db   = Factory::getContainer()->get(DatabaseInterface::class);
        $user = Factory::getApplication()->getIdentity();
        $edit = StaffScope::forEdit($db, $user);
        $st   = (string) $this->item->status;
        $begun = trim($this->item->booking_date . ' ' . $this->item->booking_time) <= Factory::getDate('now', Factory::getApplication()->get('offset', 'UTC'))->format('Y-m-d H:i', true);
        if (StaffScope::allows($edit, (int) ($this->item->operator_id ?? 0), (int) ($this->item->location_id ?? 0))) {
            $live      = \in_array($st, ['pending', 'confirmed'], true);
            $this->can = array_filter([
                'edit'          => $model->engine('adminEditBooking') !== null,
                'move'          => $live && $model->engine('adminMoveSlots') !== null,
                'confirmnotify' => $st === 'pending',
                'confirm'       => \in_array($st, ['completed', 'no-show', 'needs_review'], true),
                'complete'      => ($begun && $live) || $st === 'no-show',
                'noshow'        => ($begun && $live) || $st === 'completed',
                'cancel'        => !\in_array($st, ['cancelled', 'expired'], true),
            ]);
        }
        $names          = $db->setQuery($db->getQuery(true)->select($db->quoteName(['id', 'title']))->from($db->quoteName('#__webgbooking_operators')))->loadAssocList('id', 'title') ?: [];
        $own            = (int) ($this->item->operator_id ?? 0);
        $this->operator = \count($names) > 1 ? (string) ($names[$own] ?? '') : '';
        if (isset($this->can['move']) && (int) ($this->item->service_id ?? 0) > 0) {
            foreach (Planner::operators($db, (int) $this->item->service_id) as $o) {
                if ((int) $o->id === $own || StaffScope::allowsOperator($edit, (int) $o->id) || !empty($edit['locations'])) {
                    $this->operators[(int) $o->id] = (string) $o->title;
                }
            }
        }
        if ($this->operators && $own > 0 && !isset($this->operators[$own]) && isset($names[$own])) {
            $this->operators = [$own => (string) $names[$own]] + $this->operators; // he no longer takes this service, but this one is his
        }
        $app         = Factory::getApplication();
        $this->typed = (array) $app->getUserState('com_webgbooking.typed.' . $id, []);
        $app->setUserState('com_webgbooking.typed.' . $id, null);
        $see          = StaffScope::condition(StaffScope::forView($db, $user), $db->quoteName('operator_id'), $db->quoteName('location_id'));
        $this->others = array_values(array_filter(People::bookingsOf($db, $see, $this->item, ['id', 'booking_date', 'booking_time', 'event_name', 'status', 'operator_id', 'customer_name', 'customer_email', 'customer_phone']), static fn(object $r): bool => (int) $r->id !== $id));

        ToolbarHelper::back('JTOOLBAR_BACK', 'index.php?option=com_webgbooking&view=bookings');

        parent::display($tpl);
    }
}
