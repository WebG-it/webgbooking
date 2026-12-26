<?php

/**
 * @package     WebG Booking
 * @copyright   (C) 2026 Marco Galassi / WebG
 * @license     GNU General Public License version 2 or later; see LICENSE
 */

namespace WebG\Component\Webgbooking\Api\Controller;

\defined('_JEXEC') or die;

use Joomla\CMS\Access\Exception\NotAllowed;
use Joomla\CMS\Language\Text;
use WebG\Plugin\System\Webgbooking\Event\PackApiEvent;
use WebG\Plugin\System\Webgbooking\Service\ActivityLog;
use WebG\Plugin\System\Webgbooking\Service\Capabilities;
use WebG\Plugin\System\Webgbooking\Service\Events;
use WebG\Plugin\System\Webgbooking\Service\Licence;
use WebG\Plugin\System\Webgbooking\Service\PackAccess;

/**
 * The web services of the packages, as PackController does for their screens: the component checks who asks and hands the request to the package, which owns
 * the resource. A package that is not installed has no address here; one whose licence is not valid is read and not written.
 */
class PacksController extends ApiBase
{
    public function handle(): void
    {
        $this->allow('core.manage');
        $method = $this->app->getInput()->getMethod();
        [$pack, $resource] = [$this->route('pack'), $this->route('resource')];
        // something new has no number in its address: one sent among the data would make a change pass for a creation
        [$part, $id] = $method === 'POST' ? ['', 0] : [$this->route('part'), (int) $this->route('id')];
        if (!\array_key_exists($pack, Capabilities::declared())) {
            $this->fail(404, Text::_('COM_WEBGBOOKING_PACK_NOTFOUND'));

            return;
        }
        $action = ['POST' => 'create', 'PATCH' => 'update', 'DELETE' => 'delete'][$method] ?? ($id > 0 ? 'read' : 'list');
        $access = PackAccess::of($this->db(), $this->app->getIdentity());
        $can    = ['create' => false, 'edit' => false, 'state' => false];
        $body   = [];
        if (!\in_array($action, ['read', 'list'], true)) {
            $can = $access['can'];
            if (!array_filter($can)) {
                throw new NotAllowed(Text::_('JERROR_ALERTNOAUTHOR'), 403);
            }
            if (Licence::readOnly($pack)) {
                throw new NotAllowed(Text::_('COM_WEBGBOOKING_PACK_READONLY'), 403);
            }
            $body = $this->body() ?? []; // with nothing in it the package refuses, after its own permissions
        }
        $filter = array_map(static fn($v): string => trim((string) $v), array_filter($this->app->getInput()->get('filter', [], 'array'), 'is_scalar'));
        $a      = Events::apiPack(new PackApiEvent($pack, $resource, $action, $id, $part, $filter, $body, Licence::readOnly($pack), Capabilities::all(), $can, $access['scopes']))->getAnswer();
        if ($a === null) {
            $this->fail(404, Text::_('COM_WEBGBOOKING_PACK_NOTFOUND'));

            return;
        }
        if (isset($a['message'])) {
            $this->fail($a['status'], $a['message']);

            return;
        }
        if (($a['what'] ?? '') !== '') {
            ActivityLog::structure(['create' => 'CREATED', 'delete' => 'DELETED'][$action] ?? 'CHANGED', (int) ($a['row']['id'] ?? $id), $a['what']);
        }
        if (isset($a['rows'])) {
            [$offset, $limit] = $this->page();
            $this->many($a['type'], \array_slice($a['rows'], $offset, $limit), $a['meta'] + $this->paged(\count($a['rows']), $offset, $limit));
        } elseif (isset($a['row'])) {
            $this->one($a['type'], $a['row'], $a['status'], $a['meta']);
        } else {
            $this->none();
        }
    }
}
