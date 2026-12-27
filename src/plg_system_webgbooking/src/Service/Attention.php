<?php

/**
 * @package     WebG Booking
 * @copyright   (C) 2026 Marco Galassi / WebG
 * @license     GNU General Public License version 2 or later; see LICENSE
 */

namespace WebG\Plugin\System\Webgbooking\Service;

\defined('_JEXEC') or die;

use Joomla\CMS\Factory;
use Joomla\CMS\HTML\HTMLHelper;
use Joomla\CMS\Language\Text;
use Joomla\Database\DatabaseInterface;

/**
 * Why a booking needs somebody, in whole sentences: what happened and what to do. One place for the list, the page of a booking and the agenda of
 * the packages, so the same booking is never explained in two ways. The texts are in the language of the component (administration only).
 */
final class Attention
{
    /** The steps of a booking that did not complete, in the order they are told. */
    private const STEPS = ['google', 'mail_customer', 'mail_guest', 'mail_staff', 'linkmail', 'newsletter', 'brevo', 'webhook', 'sheet'];

    /** A cancelled and paid booking stays among the things to do this long (nothing here can know that the refund was made). */
    private const REFUND_DAYS = 30;

    /**
     * The code of the reason, '' when there is nothing to say. Pure: the clock of the site comes from outside.
     *
     * @param   string  $nowSite  "Y-m-d H:i" on the clock of the site
     * @param   string  $nowUtc   "Y-m-d H:i:s" UTC
     */
    public static function code(object $b, string $nowSite, string $nowUtc): string
    {
        $status = (string) ($b->status ?? '');
        $fx     = (string) ($b->fx_state ?? '');
        if ($status === 'pending') {
            return (string) $b->booking_date . ' ' . (string) $b->booking_time < $nowSite ? 'PENDING_PAST' : 'PENDING';
        }
        if ($status === 'awaiting_payment') {
            return (string) ($b->hold_until ?? '') !== '' && (string) $b->hold_until < $nowUtc ? 'UNPAID_LAPSED' : 'UNPAID';
        }
        if ($status === 'needs_review') {
            $why = strtoupper((string) ($b->review_why ?? ''));

            return 'REVIEW_' . (\in_array($why, ['SLOT', 'PAST', 'AMOUNT'], true) ? $why : 'UNKNOWN');
        }
        if ($status === 'confirmed' && \in_array($fx, ['retry', 'failed'], true)) {
            return $fx === 'failed' ? 'FX_FAILED' : 'FX_RETRY';
        }
        if ($status === 'confirmed' && (string) ($b->sync_state ?? '') === 'review') {
            $why = strtoupper((string) ($b->review_why ?? ''));

            return 'SYNC' . (\in_array($why, ['SLOT', 'PAST', 'SERVICE', 'SHAPE', 'GONE'], true) ? '_' . $why : '');
        }
        if ($status === 'cancelled' && (string) ($b->payment_status ?? '') === 'paid') {
            return 'REFUND';
        }

        return '';
    }

    /** What happened and what to do, or null. @return array{code:string,level:string,what:string,todo:string}|null */
    public static function explain(object $b): ?array
    {
        $tz   = self::zone();
        $code = self::code($b, (new \DateTimeImmutable('now', $tz))->format('Y-m-d H:i'), gmdate('Y-m-d H:i:s'));
        if ($code === '') {
            return null;
        }
        $when = static function ($sql) use ($tz): string {
            try {
                return (string) $sql === '' ? '-' : HTMLHelper::_('date', (string) $sql, Text::_('DATE_FORMAT_LC5'), $tz->getName());
            } catch (\Throwable $e) {
                return '-';
            }
        };
        $money = number_format(((int) ($b->amount_cents ?? 0)) / 100, 2, ',', '.') . ' ' . strtoupper((string) ($b->currency ?? ''));
        $args  = match ($code) {
            'PENDING', 'PENDING_PAST'  => [$when($b->created ?? '')],
            'UNPAID', 'UNPAID_LAPSED'  => [$when($b->hold_until ?? '')],
            'FX_RETRY', 'FX_FAILED'    => [self::missing($b->fx_steps ?? ''), (int) ($b->fx_tries ?? 0)],
            'REFUND'                   => [$money],
            default                    => str_starts_with($code, 'REVIEW_') ? [$money] : [],
        };
        $text = static function (string $key) use ($args): string {
            // not vsprintf(): the texts also hold %customer_l% and the like, and "%c" is a conversion of printf
            return Labels::fill(strtr(Text::_($key), ['%1$s' => (string) ($args[0] ?? ''), '%2$d' => (string) (int) ($args[1] ?? 0)]));
        };

        return [
            'code'  => $code,
            'level' => match (true) {
                $code === 'UNPAID', $code === 'UNPAID_LAPSED'                               => 'info',
                $code === 'FX_FAILED', $code === 'REFUND', str_starts_with($code, 'REVIEW_') => 'danger',
                default                                                                     => 'warning',
            },
            'what'  => $text('COM_WEBGBOOKING_WHY_' . $code),
            'todo'  => $text('COM_WEBGBOOKING_DO_' . $code),
        ];
    }

    /** The bookings somebody has to look at, as a condition on the table of the bookings (no payment that is still open: nothing to do there). */
    public static function condition(DatabaseInterface $db): string
    {
        $n = static fn(string $c): string => $db->quoteName($c);
        $q = static fn(string $v): string => $db->quote($v);

        return '(' . $n('status') . ' IN (' . $q('pending') . ',' . $q('needs_review') . ')'
            . ' OR (' . $n('status') . ' = ' . $q('confirmed') . ' AND (' . $n('fx_state') . ' IN (' . $q('retry') . ',' . $q('failed') . ') OR ' . $n('sync_state') . ' = ' . $q('review') . '))'
            . ' OR (' . $n('status') . ' = ' . $q('cancelled') . ' AND ' . $n('payment_status') . ' = ' . $q('paid') . ' AND ' . $n('updated') . ' >= ' . $q(gmdate('Y-m-d H:i:s', time() - self::REFUND_DAYS * 86400)) . '))';
    }

    /** The steps that did not go through, in words. */
    private static function missing($json): string
    {
        $steps = json_decode((string) $json, true);
        $out   = [];
        foreach (self::STEPS as $s) {
            if (\is_array($steps) && \in_array($steps[$s] ?? '', ['error', 'needed'], true)) {
                $out[] = Labels::text('COM_WEBGBOOKING_FXSTEP_' . strtoupper($s));
            }
        }

        return $out ? implode(', ', $out) : Text::_('COM_WEBGBOOKING_FXSTEP_ANY');
    }

    private static function zone(): \DateTimeZone
    {
        try {
            return new \DateTimeZone((string) (Factory::getApplication()->get('offset') ?: 'UTC'));
        } catch (\Throwable $e) {
            return new \DateTimeZone('UTC');
        }
    }
}
