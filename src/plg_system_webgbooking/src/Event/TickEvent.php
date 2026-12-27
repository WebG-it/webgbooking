<?php

/**
 * @package     WebG Booking
 * @copyright   (C) 2026 Marco Galassi / WebG
 * @license     GNU General Public License version 2 or later; see LICENSE
 */

namespace WebG\Plugin\System\Webgbooking\Event;

\defined('_JEXEC') or die;

/**
 * "onWebgbookingTick": the every-minute routine of the Task Scheduler gives the packages a turn (Google channels, message queues).
 * It carries no data of a booking. A listener does a small piece of work, looks at isOver() between two pieces, and says how it went.
 */
final class TickEvent extends BookingEvent
{
    public const NAME = 'onWebgbookingTick';

    /** Seconds all the packages together should stay within: the next turn is a minute later. */
    public const BUDGET = 40;

    /** @var array<string,array{done:int,failed:int}> */
    private array $results = [];

    private float $started;

    public function __construct(private int $budget = self::BUDGET)
    {
        parent::__construct(self::NAME, []);
        $this->started = microtime(true);
    }

    /** When the turn started, as a UTC timestamp. */
    public function getStartedAt(): int
    {
        return (int) $this->started;
    }

    /** The time of this turn is used up: leave the rest to the next one. */
    public function isOver(): bool
    {
        return microtime(true) - $this->started >= $this->budget;
    }

    /** What a package did in this turn; called more than once, the numbers add up. A name that is not one of a package is ignored. */
    public function report(string $pack, int $done, int $failed = 0): void
    {
        if (!self::packOk($pack)) {
            return;
        }
        $was                  = $this->results[$pack] ?? ['done' => 0, 'failed' => 0];
        $this->results[$pack] = ['done' => $was['done'] + max(0, $done), 'failed' => $was['failed'] + max(0, $failed)];
    }

    /** @return array<string,array{done:int,failed:int}> */
    public function getResults(): array
    {
        return $this->results;
    }
}
