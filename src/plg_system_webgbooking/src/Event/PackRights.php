<?php

/**
 * @package     WebG Booking
 * @copyright   (C) 2026 Marco Galassi / WebG
 * @license     GNU General Public License version 2 or later; see LICENSE
 */

namespace WebG\Plugin\System\Webgbooking\Event;

\defined('_JEXEC') or die;

use WebG\Plugin\System\Webgbooking\Service\StaffScope;

/**
 * Who asks and what he may do, as the component worked it out (PackAccess): the same words for a screen (PackAdminEvent) and for the web services
 * (PackApiEvent), so a package checks one thing only. The class that uses it has the properties pack, readOnly, capabilities, can and scopes.
 */
trait PackRights
{
    public function getPack(): string
    {
        return $this->pack;
    }

    public function isReadOnly(): bool
    {
        return $this->readOnly;
    }

    /** @return string[] */
    public function getCapabilities(): array
    {
        return $this->capabilities;
    }

    public function hasCapability(string $capability): bool
    {
        return \in_array($capability, $this->capabilities, true);
    }

    /** @param string $right create | edit | state */
    public function can(string $right): bool
    {
        return !empty($this->can[$right]);
    }

    /**
     * Where may the user act? The scope of his roles for this kind of work (view | edit | schedule | structure), as StaffScope gives it:
     * restricted, all, operators, locations. A user with no role, and a request that came without scopes, get no limit. A kind that is not
     * one of the four gets nothing (never "all" by mistake).
     *
     * @return array{restricted:bool,all:bool,operators:int[],locations:int[]}
     */
    public function scope(string $kind): array
    {
        if ($this->scopes === null) {
            return StaffScope::unrestricted();
        }

        return isset($this->scopes[$kind]) && \is_array($this->scopes[$kind]) ? $this->scopes[$kind] : StaffScope::denied();
    }
}
