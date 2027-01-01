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
use Joomla\CMS\Uri\Uri;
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

    /** One of these permissions on the component, or 403. The structure and the settings belong to who may enter the administration of the component. */
    protected function allow(string ...$actions): void
    {
        $user = $this->app->getIdentity();
        if (!$user->authorise('core.manage', 'com_webgbooking') || !array_filter($actions, static fn(string $a): bool => (bool) $user->authorise($a, 'com_webgbooking'))) {
            throw new NotAllowed(Text::_('JERROR_ALERTNOAUTHOR'), 403);
        }
    }

    /** As in the panel: who may not enter the administration of the component sees nothing, whatever his operators are. */
    private function need(array $scope): array
    {
        if (!$this->app->getIdentity()->authorise('core.manage', 'com_webgbooking') || !StaffScope::any($scope)) {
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
        \WebG\Plugin\System\Webgbooking\Service\Tone::apply($this->app->getLanguage());

        return $this->app->bootPlugin('webgbooking', 'system');
    }

    protected function filter(string $name): string
    {
        $f = $this->app->getInput()->get('filter', [], 'array');
        $v = $f[$name] ?? '';

        return \is_scalar($v) ? trim((string) $v) : '';
    }

    /** Several values separated by commas. @return list<string> */
    protected function filters(string $name): array
    {
        return array_values(array_filter(array_map('trim', explode(',', $this->filter($name))), static fn(string $v): bool => $v !== ''));
    }

    /** What is in the address (":id"): Joomla writes it among the data of the body when the request is a POST. */
    protected function route(string $name): string
    {
        return (string) ($this->app->getInput()->getMethod() === 'POST' ? $this->app->getInput()->post : $this->app->getInput())->get($name, '', 'string');
    }

    /** page[offset] and page[limit], as in the web services of Joomla. @return array{0:int,1:int} */
    protected function page(): array
    {
        $page = $this->app->getInput()->get('page', [], 'array');
        $int  = static fn(string $k, int $d): int => \is_scalar($page[$k] ?? null) ? (int) $page[$k] : $d;

        return [max(0, $int('offset', 0)), max(1, min(self::MAX, $int('limit', 50)))];
    }

    /** The numbers of the pages and the links to the others, as in the lists of Joomla. */
    protected function paged(int $total, int $offset, int $limit): array
    {
        $doc  = $this->app->getDocument();
        $url  = Uri::getInstance();
        $last = max(0, (int) ceil($total / $limit) - 1) * $limit;
        $link = static function (int $to) use ($url, $limit): string {
            $u = clone $url;
            $u->setVar('page', ['offset' => $to, 'limit' => $limit]);

            return str_replace(['[', ']'], ['%5B', '%5D'], (string) $u);
        };
        $doc->addLink('self', $link($offset));
        if ($offset > 0) {
            $doc->addLink('first', $link(0));
            $doc->addLink('previous', $link(max(0, $offset - $limit)));
        }
        if ($offset + $limit < $total) {
            $doc->addLink('next', $link($offset + $limit));
            $doc->addLink('last', $link($last));
        }

        return ['total' => $total, 'offset' => $offset, 'limit' => $limit, 'total-pages' => (int) ceil($total / $limit)];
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

    protected function one(string $type, array $row, int $status = 200, array $meta = []): void
    {
        $doc = $this->app->getDocument();
        $doc->setData(new Resource((object) $row, new JoomlaSerializer($type)));
        foreach ($meta as $k => $v) {
            $doc->addMeta($k, $v);
        }
        $this->app->setHeader('status', (string) $status, true);
        $this->private();
    }

    /** Gone: nothing to show. */
    protected function none(): void
    {
        $this->app->setHeader('status', '204', true);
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
