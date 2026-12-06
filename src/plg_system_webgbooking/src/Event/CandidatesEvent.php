<?php

/**
 * @package     WebG Booking
 * @copyright   (C) 2026 Marco Galassi / WebG
 * @license     GNU General Public License version 2 or later; see LICENSE
 */

namespace WebG\Plugin\System\Webgbooking\Event;

\defined('_JEXEC') or die;

use WebG\Plugin\System\Webgbooking\Availability\Candidate;

/** "onWebgbookingCandidates": the candidates of one day are known; a package may remove some or reorder them (never add or change one). */
final class CandidatesEvent extends BookingEvent
{
    public const NAME = 'onWebgbookingCandidates';

    /** @param array<string,Candidate> $candidates */
    public function __construct(private string $day, private array $candidates)
    {
        parent::__construct(self::NAME, []);
    }

    public function getDay(): string
    {
        return $this->day;
    }

    /** @return array<string,Candidate> */
    public function getCandidates(): array
    {
        return $this->candidates;
    }

    /** Keep only keys that were there, each with its own unchanged candidate (remove / reorder only). */
    public function setCandidates(array $candidates): void
    {
        $next = [];
        foreach ($candidates as $key => $cand) {
            if (isset($this->candidates[$key]) && $cand === $this->candidates[$key]) {
                $next[$key] = $cand;
            }
        }
        $this->candidates = $next;
    }
}
