<?php

/**
 * @package     WebG Booking
 * @copyright   (C) 2026 Marco Galassi / WebG
 * @license     GNU General Public License version 2 or later; see LICENSE
 */

namespace WebG\Plugin\System\Webgbooking\Event;

\defined('_JEXEC') or die;

/** "onWebgbookingStepList": the steps of the booking flow are known; a package may add, remove or reorder them. */
final class StepListEvent extends BookingEvent
{
    public const NAME = 'onWebgbookingStepList';

    /** @param array<int,array{id:string,label:string}> $steps */
    public function __construct(private array $steps)
    {
        parent::__construct(self::NAME, []);
    }

    /** @return array<int,array{id:string,label:string}> */
    public function getSteps(): array
    {
        return $this->steps;
    }

    /** Replace the list: every step needs a lower case id and a label; anything else is dropped, duplicate ids too. */
    public function setSteps(array $steps): void
    {
        $next = [];
        foreach ($steps as $s) {
            if (\is_array($s) && isset($s['id'], $s['label']) && \is_string($s['id']) && \is_string($s['label']) && preg_match('/^[a-z][a-z0-9_]{0,23}$/', $s['id']) && !isset($next[$s['id']])) {
                $next[$s['id']] = ['id' => $s['id'], 'label' => mb_substr($s['label'], 0, 80)];
            }
        }
        if ($next) {
            $this->steps = array_values($next);
        }
    }
}
