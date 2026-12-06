<?php

/**
 * @package     WebG Booking
 * @copyright   (C) 2026 Marco Galassi / WebG
 * @license     GNU General Public License version 2 or later; see LICENSE
 */

namespace WebG\Plugin\System\Webgbooking\Event;

\defined('_JEXEC') or die;

/**
 * "onWebgbookingBeforeBook": validation passed, inside the lock, before the INSERT. A package may refuse with a message, or
 * fill a few columns of the new booking (the allowed ones below). It receives a copy of the row: the core applies only
 * what was asked through set().
 */
final class BeforeBookEvent extends BookingEvent
{
    public const NAME = 'onWebgbookingBeforeBook';

    /** Columns a package may fill (plan 2.4). */
    public const SETTABLE = ['operator_id', 'location_id', 'resource_id', 'service_id', 'sync_state'];

    private ?string $refusal = null;

    /** @var array<string,mixed> */
    private array $changes = [];

    public function __construct(private object $booking, private string $date, private string $time)
    {
        parent::__construct(self::NAME, []);
    }

    public function getBooking(): object
    {
        return clone $this->booking;
    }

    public function getDate(): string
    {
        return $this->date;
    }

    public function getTime(): string
    {
        return $this->time;
    }

    /** Refuse the booking; the message is shown to the visitor. The first refusal stays. */
    public function refuse(string $message): void
    {
        if ($this->refusal === null) {
            $this->refusal = mb_substr(trim($message), 0, 300);
        }
        $this->stopPropagation();
    }

    public function isRefused(): bool
    {
        return $this->refusal !== null;
    }

    public function getMessage(): string
    {
        return (string) $this->refusal;
    }

    /** Fill one of the SETTABLE columns (a number, or text for sync_state). Anything else is ignored. */
    public function set(string $column, $value): void
    {
        if (!\in_array($column, self::SETTABLE, true)) {
            return;
        }
        if ($column === 'sync_state') {
            if (\in_array($value, ['ok', 'review'], true)) {
                $this->changes[$column] = $value;
            }

            return;
        }
        if ((\is_int($value) || (\is_string($value) && ctype_digit($value))) && (int) $value > 0) {
            $this->changes[$column] = (int) $value;
        }
    }

    /** @return array<string,mixed> */
    public function getChanges(): array
    {
        return $this->changes;
    }
}
