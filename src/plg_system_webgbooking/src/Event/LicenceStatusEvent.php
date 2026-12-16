<?php

/**
 * @package     WebG Booking
 * @copyright   (C) 2026 Marco Galassi / WebG
 * @license     GNU General Public License version 2 or later; see LICENSE
 */

namespace WebG\Plugin\System\Webgbooking\Event;

\defined('_JEXEC') or die;

/**
 * "onWebgbookingLicenceStatus": answered by the licence plugin (plan 7). The question is read-only (getPack); the answer is
 * one array: {state: valid|grace|expired|unknown, pack, domain, expires, checked_at, grace_until}, where expires and
 * checked_at are Unix seconds (integer above zero) or null. The core validates it
 * (Service\Licence) and ignores grace_until. No network call is made while answering.
 */
final class LicenceStatusEvent extends BookingEvent
{
    public const NAME = 'onWebgbookingLicenceStatus';

    private ?array $status = null;

    public function __construct(private string $pack)
    {
        parent::__construct(self::NAME, []);
    }

    public function getPack(): string
    {
        return $this->pack;
    }

    public function setStatus(array $status): void
    {
        $this->status = $status;
    }

    public function getStatus(): ?array
    {
        return $this->status;
    }
}
