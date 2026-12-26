<?php

/**
 * @package     com_webgbooking
 * @copyright   (C) 2026 Marco Galassi / WebG
 * @license     GNU General Public License version 2 or later
 */

namespace WebG\Component\Webgbooking\Administrator\Model;

\defined('_JEXEC') or die;

use Joomla\CMS\Factory;
use Joomla\CMS\Language\Text;
use Joomla\CMS\MVC\Model\AdminModel;

/** One saved event type: the edit form, save, publish and delete (rights checked against the component). */
class EventtypeModel extends AdminModel
{
    public function getTable($name = 'Eventtype', $prefix = 'Administrator', $options = [])
    {
        return parent::getTable($name, $prefix, $options);
    }

    public function getForm($data = [], $loadData = true)
    {
        $form = $this->loadForm('com_webgbooking.eventtype', 'eventtype', ['control' => 'jform', 'load_data' => $loadData]);

        if ($form && !\WebG\Plugin\System\Webgbooking\Service\Labels::guests()) {
            $form->removeField('allow_guest');
        }

        return $form ?: false;
    }

    protected function loadFormData()
    {
        $data = Factory::getApplication()->getUserState('com_webgbooking.edit.eventtype.data', []);
        if (empty($data)) {
            $data = $this->getItem();
            if (!(int) ($data->id ?? 0)) {
                // a new one starts with the common choices already made
                foreach (self::defaults() as $k => $v) {
                    $data->$k = $v;
                }
            }
        }
        // the days are stored as a string ("1,2,3,4,5", empty = the plugin's days); the check boxes want a list
        $days = \is_array($data) ? ($data['avail_days'] ?? '') : ($data->avail_days ?? '');
        if (!\is_array($days)) {
            $days = preg_split('/[,\s;]+/', trim((string) $days), -1, PREG_SPLIT_NO_EMPTY) ?: [];
        }
        $days = array_values(array_unique(array_map('strval', $days)));
        if (\is_array($data)) {
            $data['avail_days'] = $days;
        } else {
            $data->avail_days = $days;
        }
        // the places are stored as JSON, the form wants the rows
        $places = \is_array($data) ? ($data['inperson_places'] ?? '') : ($data->inperson_places ?? '');
        if (!\is_array($places)) {
            $places = json_decode((string) $places, true) ?: [];
        }
        if (\is_array($data)) {
            $data['inperson_places'] = $places;
        } else {
            $data->inperson_places = $places;
        }

        return $data;
    }

    /** The choices a new service starts with, in the form and in the web services. */
    public static function defaults(): array
    {
        return [
            'state'          => 1,
            'listed'         => 1,
            // who works by appointment in a shop or a clinic receives in person; for everybody else nothing changes
            'location'       => \in_array(\WebG\Plugin\System\Webgbooking\Service\Labels::sector(), ['clinic', 'barber', 'courses'], true) ? 'place' : 'meet',
            'allow_guest'    => \in_array(\WebG\Plugin\System\Webgbooking\Service\Labels::sector(), ['clinic', 'barber', 'courses'], true) ? 0 : 1,
            'price_currency' => 'EUR',
        ];
    }

    // These tables have no asset and "state" is 0/1: the component's own rights decide (the base class would only delete trashed items with a "published" column).
    protected function canDelete($record)
    {
        return !empty($record->id) && $this->getCurrentUser()->authorise('core.delete', 'com_webgbooking');
    }

    protected function canEditState($record)
    {
        return $this->getCurrentUser()->authorise('core.edit.state', 'com_webgbooking');
    }

    /**
     * Save for who has no form to send back: what is wrong is an exception with its reason in words. Returns the id.
     *
     * @throws  \UnexpectedValueException
     */
    public function store(array $data): int
    {
        $table = $this->getTable();
        if ((int) ($data['id'] ?? 0) > 0) {
            $table->load((int) $data['id']);
        }
        $table->bind($this->prepare($data));
        $table->check();
        if (!$this->save($data)) {
            throw new \RuntimeException(Text::_('COM_WEBGBOOKING_API_ERR_NOTDONE'), 500);
        }

        return (int) $this->getState($this->getName() . '.id');
    }

    public function save($data)
    {
        return parent::save($this->prepare($data));
    }

    /** What comes from the form, as the table keeps it. */
    private function prepare(array $data): array
    {
        // a new one goes to the end of the list unless the administrator chose a position
        if (empty($data['id']) && (int) ($data['ordering'] ?? 0) === 0) {
            $db = $this->getDatabase();
            $data['ordering'] = 1 + (int) $db->setQuery($db->getQuery(true)->select('MAX(' . $db->quoteName('ordering') . ')')->from($db->quoteName('#__webgbooking_eventtypes')))->loadResult();
        }

        // no box ticked posts nothing: that is "inherit the plugin's days", and must clear what was stored
        $days = $data['avail_days'] ?? [];
        if (\is_array($days)) {
            // the table check refuses anything outside 0-6 (a hand-made post), the form only ever sends the seven values
            $days = array_values(array_unique(array_map(static fn($d) => trim((string) $d), $days)));
            sort($days);
            $data['avail_days'] = implode(',', array_filter($days, static fn($d) => $d !== ''));
        }

        // the rows of the places: a save that does not speak of them leaves them as they are
        if (\array_key_exists('inperson_places', $data) || \array_key_exists('inperson', $data)) {
            $rows = $data['inperson_places'] ?? [];
            $data['inperson_places'] = \is_array($rows) ? (string) json_encode(array_values($rows), JSON_UNESCAPED_UNICODE) : (string) $rows;
        }

        return $data;
    }
}
