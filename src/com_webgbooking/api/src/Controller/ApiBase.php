<?php

/**
 * @package     WebG Booking
 * @copyright   (C) 2026 Marco Galassi / WebG
 * @license     GNU General Public License version 2 or later; see LICENSE
 */

namespace WebG\Component\Webgbooking\Api\Controller;

\defined('_JEXEC') or die;

use Joomla\CMS\Access\Exception\NotAllowed;
use Joomla\CMS\Factory;
use Joomla\CMS\Language\Text;
use Joomla\CMS\MVC\Controller\BaseController;
use Joomla\CMS\Plugin\PluginHelper;
use Joomla\CMS\Serializer\JoomlaSerializer;
use Joomla\Database\DatabaseInterface;
use Tobscure\JsonApi\Collection;
use Tobscure\JsonApi\Resource;
use WebG\Plugin\System\Webgbooking\Service\StaffScope;

/**
 * What the controllers of the web services share. Joomla has already recognised the user (his API token) and checked the permission of the component on the
 * web services (core.api); here the permissions of WebG Booking are the ones of the administration, operator by operator, so a token never sees or changes
 * more than its user would. A refusal is an answer of the JSON:API kind, with the reason in the language of the site.
 */
abstract class ApiBase extends BaseController
{
    protected const MAX = 200;

    protected function db(): DatabaseInterface
    {
        return Factory::getContainer()->get(DatabaseInterface::class);
    }

    protected function viewScope(): array
    {
        return $this->need(StaffScope::forView($this->db(), $this->app->getIdentity()));
    }

    protected function editScope(): array
    {
        return $this->need(StaffScope::forEdit($this->db(), $this->app->getIdentity()));
    }

    private function need(array $scope): array
    {
        if (!StaffScope::any($scope)) {
            throw new NotAllowed(Text::_('JERROR_ALERTNOAUTHOR'), 403);
        }

        return $scope;
    }

    /** The booking engine (the system plugin), or null when it is switched off. */
    protected function engine(): ?object
    {
        if (!PluginHelper::isEnabled('system', 'webgbooking')) {
            return null;
        }
        $this->app->getLanguage()->load('plg_system_webgbooking', JPATH_PLUGINS . '/system/webgbooking');

        return $this->app->bootPlugin('webgbooking', 'system');
    }

    protected function filter(string $name): string
    {
        $f = $this->app->getInput()->get('filter', [], 'array');
        $v = $f[$name] ?? '';

        return \is_scalar($v) ? trim((string) $v) : '';
    }

    /** A day of the calendar, '' when it was not given, null when it is not one. */
    protected static function day(mixed $v): ?string
    {
        if (!\is_scalar($v) || trim((string) $v) === '') {
            return $v === null || $v === '' || \is_string($v) ? '' : null;
        }
        $v = trim((string) $v);

        return preg_match('/^(\d{4})-(\d{2})-(\d{2})$/', $v, $m) && checkdate((int) $m[2], (int) $m[3], (int) $m[1]) ? $v : null;
    }

    /** What was sent in the body: a plain JSON object, or the "attributes" of a JSON:API one. null = not an object. */
    protected function body(): ?array
    {
        $b = json_decode((string) $this->app->getInput()->json->getRaw(), true);
        if (\is_array($b) && \is_array($b['data']['attributes'] ?? null)) {
            $b = $b['data']['attributes'];
        }

        return \is_array($b) && !array_is_list($b) ? $b : null;
    }

    /** @param list<array> $rows each with an id */
    protected function many(string $type, array $rows, array $meta = []): void
    {
        $doc = $this->app->getDocument();
        $doc->setData(new Collection(array_map(static fn(array $r): object => (object) $r, $rows), new JoomlaSerializer($type)));
        foreach ($meta as $k => $v) {
            $doc->addMeta($k, $v);
        }
        $this->private();
    }

    protected function one(string $type, array $row, int $status = 200): void
    {
        $this->app->getDocument()->setData(new Resource((object) $row, new JoomlaSerializer($type)));
        $this->app->setHeader('status', (string) $status, true);
        $this->private();
    }

    protected function fail(int $status, string $message): void
    {
        $this->app->getDocument()->setErrors([['title' => $message, 'code' => (string) $status]]);
        $this->app->setHeader('status', (string) $status, true);
        $this->private();
    }

    private function private(): void
    {
        $this->app->setHeader('Cache-Control', 'private, no-store', true);
    }
}
