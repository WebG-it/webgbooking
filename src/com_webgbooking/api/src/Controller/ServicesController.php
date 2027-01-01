<?php

/**
 * @package     WebG Booking
 * @copyright   (C) 2026 Marco Galassi / WebG
 * @license     GNU General Public License version 2 or later; see LICENSE
 */

namespace WebG\Component\Webgbooking\Api\Controller;

\defined('_JEXEC') or die;

use Joomla\CMS\Access\Exception\NotAllowed;
use Joomla\CMS\Form\Form;
use Joomla\CMS\Language\Text;
use WebG\Component\Webgbooking\Administrator\Helper\Access;
use WebG\Component\Webgbooking\Administrator\Model\EventtypeModel;
use WebG\Plugin\System\Webgbooking\Service\ActivityLog;
use WebG\Plugin\System\Webgbooking\Service\Labels;

/**
 * One service: read, make, change, delete, with the form, the model and the permissions of its page in the panel. The list, which whoever sees the
 * bookings may read, is in StructureController.
 */
class ServicesController extends ApiBase
{
    /** The names of the web services => the fields of the form. */
    private const TEXT = ['title' => 'title', 'slug' => 'slug', 'description' => 'description', 'keywords' => 'keywords', 'location' => 'location', 'duration' => 'duration', 'buffer_before' => 'buffer_before', 'buffer_after' => 'buffer_after',
        'avail_start' => 'avail_start', 'avail_end' => 'avail_end', 'avail_notice' => 'avail_notice', 'avail_window' => 'avail_window', 'price' => 'price_amount', 'currency' => 'price_currency',
        'price_label' => 'price_label', 'custom_fields' => 'custom_fields', 'staff_to' => 'staff_to', 'redirect_url' => 'redirect_url', 'ordering' => 'ordering'];
    private const FLAG = ['enabled' => 'state', 'listed' => 'listed', 'inperson' => 'inperson', 'confirm_manual' => 'confirm_manual', 'allow_guest' => 'allow_guest', 'show_newsletter' => 'show_newsletter'];
    private const ROWS = ['avail_days' => 'avail_days', 'inperson_places' => 'inperson_places'];

    public function displayItem(): void
    {
        $this->allow(...Access::STRUCTURE);
        $row = $this->row((int) $this->route('id'));
        $row ? $this->one('services', self::show($row)) : $this->missing();
    }

    public function add(): void
    {
        $this->allow('core.create');
        $this->write(0, EventtypeModel::defaults() + ['id' => 0, 'title' => '']);
    }

    public function edit(): void
    {
        $id = (int) $this->route('id');
        // on and off alone is the button of the list, with its own permission
        $this->allow('core.edit', ...(array_keys($this->body() ?? []) === ['enabled'] ? ['core.edit.state'] : []));
        $row = $this->row($id);
        if (!$row) {
            $this->missing();

            return;
        }
        if (\array_key_exists('enabled', $this->body() ?? [])) {
            $this->allow('core.edit.state');
        }
        // what the model would take as "emptied" when it is not named goes back as it was
        $this->write($id, ['id' => $id, 'title' => (string) $row->title, 'inperson' => (int) $row->inperson, 'avail_days' => self::days($row), 'inperson_places' => self::places($row)]);
    }

    public function delete(): void
    {
        $this->allow('core.delete');
        $id  = (int) $this->route('id');
        $row = $this->row($id);
        if (!$row) {
            $this->missing();

            return;
        }
        $pks = [$id];
        if (!$this->model()->delete($pks) || $this->row($id)) {
            $this->fail(409, Text::_('COM_WEBGBOOKING_API_ERR_NOTDONE'));

            return;
        }
        ActivityLog::structure('DELETED', $id, Labels::text('COM_WEBGBOOKING_LOG_S_SERVICE') . ' ' . $row->title);
        $this->none();
    }

    private function write(int $id, array $data): void
    {
        $b = $this->body();
        if (!$b) {
            $this->fail(400, Text::_('COM_WEBGBOOKING_API_ERR_BODY'));

            return;
        }
        $unknown = array_diff(array_keys($b), array_keys(self::TEXT + self::FLAG + self::ROWS));
        if ($unknown) {
            $this->fail(400, Text::sprintf('COM_WEBGBOOKING_API_ERR_FIELDS', mb_substr(implode(', ', $unknown), 0, 200)));

            return;
        }
        foreach ($b as $k => $v) {
            if (isset(self::ROWS[$k]) ? !\is_array($v) : (isset(self::FLAG[$k]) ? !\is_bool($v) : ($v !== null && !\is_string($v) && !\is_int($v) && !\is_float($v)))) {
                $this->fail(400, Text::sprintf('COM_WEBGBOOKING_API_ERR_VALUE', $k));

                return;
            }
            if ($k === 'inperson_places' && array_filter($v, static fn($p): bool => !\is_array($p))) {
                $this->fail(400, Text::sprintf('COM_WEBGBOOKING_API_ERR_VALUE', $k));

                return;
            }
            $data[(self::TEXT + self::FLAG + self::ROWS)[$k]] = isset(self::ROWS[$k]) ? $v : (isset(self::FLAG[$k]) ? (int) $v : (string) $v);
        }
        $this->engine();
        try {
            Form::addFormPath(JPATH_ADMINISTRATOR . '/components/com_webgbooking/forms');
            $model = $this->model();
            $form  = $model->getForm($data, false);
            foreach (['location', 'price_currency'] as $list) {
                $form->setFieldAttribute($list, 'validate', 'options'); // a form can only send one of the choices, a JSON can send anything
            }
            $clean = $form->filter($data);
            if (!$form->validate($clean)) {
                $this->fail(400, implode(' ', array_map(static fn($e): string => $e instanceof \Throwable ? $e->getMessage() : (string) $e, $form->getErrors())));

                return;
            }
            $id = $model->store($clean);
        } catch (\UnexpectedValueException $e) {
            $this->fail(400, $e->getMessage());

            return;
        } catch (NotAllowed $e) {
            throw $e;
        } catch (\Throwable $e) {
            $this->fail(500, Text::_('COM_WEBGBOOKING_API_ERR_NOTDONE'));

            return;
        }
        $row = $this->row($id);
        ActivityLog::structure($data['id'] ? 'CHANGED' : 'CREATED', $id, Labels::text('COM_WEBGBOOKING_LOG_S_SERVICE') . ' ' . $row->title);
        $this->one('services', self::show($row), $data['id'] ? 200 : 201);
    }

    private function model(): EventtypeModel
    {
        return $this->app->bootComponent('com_webgbooking')->getMVCFactory()->createModel('Eventtype', 'Administrator', ['ignore_request' => true]);
    }

    private function row(int $id): ?object
    {
        $row = $id > 0 ? $this->model()->getItem($id) : null;

        return $row && (int) ($row->id ?? 0) === $id ? $row : null;
    }

    private function missing(): void
    {
        $this->fail(404, Text::_('COM_WEBGBOOKING_API_ERR_NOTTHERE'));
    }

    /** @return list<string> */
    private static function days(object $r): array
    {
        return preg_split('/[,\s;]+/', trim((string) $r->avail_days), -1, PREG_SPLIT_NO_EMPTY) ?: [];
    }

    private static function places(object $r): array
    {
        return \is_array($r->inperson_places) ? $r->inperson_places : (json_decode((string) $r->inperson_places, true) ?: []);
    }

    private static function show(object $r): array
    {
        $out = ['id' => (int) $r->id];
        foreach (self::TEXT as $k => $col) {
            $out[$k] = (string) ($r->$col ?? '');
        }
        foreach (self::FLAG as $k => $col) {
            $out[$k] = (int) ($r->$col ?? 0) === 1;
        }
        $out['ordering'] = (int) $r->ordering;

        return $out + ['avail_days' => array_map('intval', self::days($r)), 'inperson_places' => self::places($r)];
    }
}
