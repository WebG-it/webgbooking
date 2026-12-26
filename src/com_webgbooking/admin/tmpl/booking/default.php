<?php

/**
 * @package     com_webgbooking
 * @copyright   (C) 2026 Marco Galassi / WebG
 * @license     GNU General Public License version 2 or later
 */

\defined('_JEXEC') or die;



use Joomla\CMS\Date\Date;
use Joomla\CMS\Factory;
use Joomla\CMS\HTML\HTMLHelper;
use Joomla\CMS\Language\Text;
use WebG\Component\Webgbooking\Administrator\Helper\LabelHelper;
use Joomla\CMS\Router\Route;
use Joomla\CMS\Uri\Uri;
// Italian writes days and months in lower case ("lunedì 26 ottobre 2026"); the core language file gives them capitalised
$lcIt = static fn(string $t): string => strncmp((string) Factory::getApplication()->getLanguage()->getTag(), 'it', 2) === 0 ? mb_strtolower($t) : $t;

/** @var \WebG\Component\Webgbooking\Administrator\View\Booking\HtmlView $this */
$i = $this->item;

$this->getDocument()->getWebAssetManager()->useStyle('com_webgbooking.booking-detail')->useScript('com_webgbooking.booking-detail');
$can = $this->can;
$t   = static fn(string $k): string => htmlspecialchars(LabelHelper::text('COM_WEBGBOOKING_BK_' . $k), ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8');

$e = static fn($v) => htmlspecialchars((string) $v, ENT_QUOTES, 'UTF-8');

// ---------------------------------------------------------------- status
$badgeCls = [
    'pending'          => 'text-bg-warning',
    'confirmed'        => 'text-bg-success',
    'cancelled'        => 'text-bg-danger',
    'completed'        => 'text-bg-info',
    'no-show'          => 'text-bg-secondary',
    'awaiting_payment' => 'text-bg-info',
    'expired'          => 'text-bg-secondary',
    'needs_review'     => 'text-bg-danger',
][$i->status] ?? 'text-bg-secondary';
$stKey  = 'COM_WEBGBOOKING_STATUS_' . strtoupper(str_replace('-', '', (string) $i->status));
$stText = Text::_($stKey) !== $stKey ? Text::_($stKey) : (string) $i->status;
$status = (string) $i->status;

// ---------------------------------------------------------------- time helpers (DB booking times are site time; created/paid/updated are UTC)
$siteTz = new \DateTimeZone('UTC');
try {
    $siteTz = new \DateTimeZone((string) (Factory::getApplication()->get('offset') ?: 'UTC'));
} catch (\Throwable $ex) {
}
$utc = new \DateTimeZone('UTC');

$fromUtc = static function ($sql) use ($utc, $siteTz): ?Date {
    $sql = trim((string) $sql);
    if ($sql === '' || strpos($sql, '0000') === 0) {
        return null;
    }
    try {
        return (new Date($sql, $utc))->setTimezone($siteTz);
    } catch (\Throwable $ex) {
        return null;
    }
};

$start = null;
try {
    $start = new Date(trim((string) $i->booking_date) . ' ' . trim((string) $i->booking_time), $siteTz);
} catch (\Throwable $ex) {
}
$dur   = (int) ($i->duration_min ?? 0);
$end   = $start && $dur > 0 ? (clone $start)->modify('+' . $dur . ' minutes') : null;
$now   = time();
$short = static fn(Date $d): string => $d->format('j M Y, H:i', true, true);
$timeTag = static fn(Date $d, string $text): string => '<time datetime="' . htmlspecialchars($d->format('Y-m-d\TH:i:sP', true), ENT_QUOTES, 'UTF-8') . '">' . htmlspecialchars($text, ENT_QUOTES, 'UTF-8') . '</time>';

// human reminder offsets: never "1440 minutes"
$human = static function (int $m): string {
    if ($m >= 1440 && $m % 1440 === 0) {
        return Text::plural('COM_WEBGBOOKING_DUR_DAYS', intdiv($m, 1440));
    }
    if ($m >= 60 && $m % 60 === 0) {
        return Text::plural('COM_WEBGBOOKING_DUR_HOURS', intdiv($m, 60));
    }

    return Text::plural('COM_WEBGBOOKING_DUR_MINUTES', $m);
};

// ---------------------------------------------------------------- data
$isPhone  = ($i->location ?? '') === 'phone';
$isPlace  = ($i->location ?? '') === 'place';
$phoneRaw = trim((string) ($i->customer_phone ?? ''));
$telHref  = preg_replace('/[^0-9+]/', '', $phoneRaw);
$meetUrl  = trim((string) ($i->meeting_url ?? ''));
$meetOk   = (bool) preg_match('#^https://#i', $meetUrl);
$active   = !\in_array($status, ['cancelled', 'expired', 'no-show'], true);
$custom   = json_decode((string) ($i->custom_data ?? ''), true);
$answers  = [];
if (\is_array($custom)) {
    foreach ($custom as $it) {
        if (\is_array($it) && isset($it['l']) && trim((string) ($it['v'] ?? '')) !== '') {
            $answers[] = [(string) $it['l'], (string) $it['v']];
        }
    }
}
$notes = trim((string) ($i->notes ?? ''));

$custTz = null;
$custTzName = trim((string) ($i->customer_tz ?? ''));
if ($custTzName !== '') {
    try {
        $custTz = new \DateTimeZone($custTzName);
    } catch (\Throwable $ex) {
        $custTz = null;
        $custTzName = '';
    }
}
$custLocal = '';
if ($custTz && $start) {
    $probe = new \DateTime('@' . $start->getTimestamp());
    if ($custTz->getOffset($probe) !== $siteTz->getOffset($probe)) {
        $loc = (new \DateTime('@' . $start->getTimestamp()))->setTimezone($custTz);
        $sameDay   = $loc->format('Y-m-d') === $start->format('Y-m-d', true);
        $custLocal = $sameDay ? $loc->format('H:i') : (new Date($loc->format('Y-m-d H:i:s'), $custTz))->format('j M, H:i', true, true);
    }
}

$hasPay = !empty($i->payment_status) && (int) ($i->amount_cents ?? 0) > 0;
$amount = $hasPay ? number_format(((int) $i->amount_cents) / 100, 2, ',', '.') . ' ' . strtoupper((string) $i->currency) : '';

// ---------------------------------------------------------------- history
$events = [];
$add = static function (?Date $when, string $label, bool $future = false, bool $html = false) use (&$events): void {
    if ($when) {
        $events[] = ['ts' => $when->getTimestamp(), 'd' => $when, 'label' => $html ? $label : htmlspecialchars($label, ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8'), 'future' => $future];
    }
};
$log    = \WebG\Plugin\System\Webgbooking\Service\ActivityLog::history((int) $i->id);
$logged = [];
foreach ($log as $l) {
    $logged[strtok($l['key'], '_')] = true;
    $add($fromUtc($l['date']), $l['html'], false, true); // escaped by ActionlogsHelper
}
$created = $fromUtc($i->created);
$add(isset($logged['CREATED']) ? null : $created, Text::_('COM_WEBGBOOKING_HIST_CREATED'));
if ($hasPay && !empty($i->paid_at)) {
    $add($fromUtc($i->paid_at), Text::sprintf('COM_WEBGBOOKING_HIST_PAID', $amount));
}
$steps = json_decode((string) ($i->fx_steps ?? ''), true);
$steps = \is_array($steps) ? $steps : [];
$fxAt  = $fromUtc($i->fx_last ?? '') ?: $created;
$okStep = static fn($k): bool => !empty($steps[$k]) && !\in_array($steps[$k], ['error', 'skip', 'needed'], true);
if ($okStep('google') && !empty($i->google_event_id)) {
    $add($fxAt, Text::_('COM_WEBGBOOKING_HIST_GOOGLE'));
}
if ($okStep('mail_customer') && trim((string) $i->customer_email) !== '') {
    $add($fxAt, LabelHelper::text('COM_WEBGBOOKING_HIST_MAIL_CUSTOMER'));
}
if ($okStep('mail_guest')) {
    $add($fxAt, Text::_('COM_WEBGBOOKING_HIST_MAIL_GUEST'));
}
if (($steps['linkmail'] ?? '') === 'sent') {
    $add($fxAt, LabelHelper::text('COM_WEBGBOOKING_HIST_LINKMAIL'));
}
if ($okStep('mail_staff')) {
    $add($fxAt, Text::_('COM_WEBGBOOKING_HIST_MAIL_STAFF'));
}

$rc = json_decode((string) ($i->reminder_cfg ?? ''), true);
$rs = json_decode((string) ($i->reminders_sent ?? ''), true);
$rs = \is_array($rs) ? array_map('intval', $rs) : [];
if ($start && trim((string) $i->customer_email) !== '' && \is_array($rc) && !empty($rc['on']) && !empty($rc['times']) && \is_array($rc['times'])) {
    $times = array_values(array_unique(array_filter(array_map('intval', $rc['times']), static fn($m) => $m > 0)));
    rsort($times);
    foreach ($times as $m) {
        $at = (clone $start)->modify('-' . $m . ' minutes');
        if (\in_array($m, $rs, true)) {
            // offsets already behind us when the booking was made were never sent
            if ($created && $at->getTimestamp() > $created->getTimestamp() && $at->getTimestamp() <= $now) {
                $add($at, LabelHelper::text('COM_WEBGBOOKING_HIST_REM_SENT', $human($m)));
            }
        } elseif ($at->getTimestamp() > $now && \in_array($status, ['pending', 'confirmed'], true)) {
            $add($at, Text::sprintf('COM_WEBGBOOKING_HIST_REM_NEXT', $human($m)), true);
        }
    }
}

$updated = $fromUtc($i->updated ?? '');
if ($updated && (string) $i->updated !== (string) $i->created) {
    if ($status === 'cancelled') {
        $add(isset($logged['CANCELLED']) ? null : $updated, Text::_('COM_WEBGBOOKING_HIST_CANCELLED'));
    } elseif (\in_array($status, ['completed', 'no-show', 'expired'], true)) {
        $add(isset($logged['STATUS']) ? null : $updated, Text::sprintf('COM_WEBGBOOKING_HIST_STATUS', $stText));
    } elseif ((int) ($i->seq ?? 0) > 0) {
        $add(isset($logged['MOVED']) ? null : $updated, Text::_('COM_WEBGBOOKING_HIST_MOVED'));
    }
}
usort($events, static fn($a, $b) => $a['ts'] <=> $b['ts']);

// ---------------------------------------------------------------- technical
$manageLink = Uri::root() . 'index.php?option=com_ajax&group=system&plugin=webgbooking&format=html&action=manage&token=' . rawurlencode((string) ($i->manage_token ?? ''));
$fxOrder    = ['google', 'mail_customer', 'mail_guest', 'mail_staff', 'linkmail', 'newsletter', 'brevo', 'webhook', 'sheet'];
$fxStateOf  = static function ($v): string {
    if ($v === 'error') {
        return 'ERROR';
    }
    if ($v === 'skip') {
        return 'SKIP';
    }
    if ($v === 'needed') {
        return 'PENDING';
    }

    return 'OK';
};
$url = trim((string) ($i->source_url ?? ''));

$dl = static function (string $label, string $valueHtml): string {
    return $valueHtml === '' ? '' : '<div class="wgb-bk-row"><dt>' . htmlspecialchars($label, ENT_QUOTES, 'UTF-8') . '</dt><dd>' . $valueHtml . '</dd></div>';
};
?>
<?php
$post = Route::_('index.php?option=com_webgbooking&view=booking&id=' . (int) $i->id);
// the hidden fields of every form of this page
$hidden = static fn(string $task): string => '<input type="hidden" name="task" value="booking.' . $task . '"><input type="hidden" name="id" value="' . (int) $i->id . '"><input type="hidden" name="stay" value="1">' . HTMLHelper::_('form.token');
$act    = static fn(string $task, string $label, string $look, string $icon): string => '<form action="' . $post . '" method="post">' . $hidden($task) . '<button type="submit" class="btn ' . $look . '"><span class="icon-' . $icon . '" aria-hidden="true"></span> ' . $label . '</button></form>';
$mark   = \WebG\Plugin\System\Webgbooking\Extension\Webgbooking::bookingMark($i);
$whenTx = $start ? $lcIt($start->format('l j F Y', true, true)) . ', ' . $start->format('H:i', true) : trim($i->booking_date . ' ' . $i->booking_time);
?>
<?php $why = \WebG\Plugin\System\Webgbooking\Service\Attention::explain($i); ?>
<?php if ($why !== null) : ?>
    <div class="alert alert-<?php echo $e($why['level']); ?>" role="status" id="wgb-why"><p class="mb-1"><?php echo $e($why['what']); ?></p><p class="mb-0"><strong><?php echo $e(Text::_('COM_WEBGBOOKING_ATTENTION_DO')); ?></strong> <?php echo $e($why['todo']); ?></p></div>
<?php endif; ?>
<div class="wgb-bk">
    <header class="wgb-bk-hero">
        <?php if (!empty($i->event_name)) : ?>
            <p class="wgb-bk-eyebrow"><?php echo $e($i->event_name); ?></p>
        <?php endif; ?>
        <h2 class="wgb-bk-name">
            <span class="wgb-bk-name-text"><?php echo $e($i->customer_name); ?></span>
            <span class="badge <?php echo $badgeCls; ?> wgb-bk-status"><?php echo $e($stText); ?></span>
        </h2>
        <p class="wgb-bk-when">
            <?php if ($start) : ?>
                <?php echo $timeTag($start, $lcIt($start->format('l j F Y', true, true))) . ', <span class="wgb-bk-nowrap">' . $e($start->format('H:i', true) . ($end ? '-' . $end->format('H:i', true) : '')) . '</span>'; ?>
            <?php else : ?>
                <?php echo $e(trim($i->booking_date . ' ' . $i->booking_time)); ?>
            <?php endif; ?>
        </p>
        <p class="wgb-bk-meta">
            <?php
            $meta = [];
            if ($dur > 0) {
                $meta[] = Text::sprintf('COM_WEBGBOOKING_DETAIL_MIN', $dur);
            }
            $meta[] = $isPlace ? \WebG\Plugin\System\Webgbooking\Service\Place::labelFor($i) : Text::_($isPhone ? 'COM_WEBGBOOKING_LOC_PHONE' : 'COM_WEBGBOOKING_LOC_MEET');
            if ($this->operator !== '') {
                $meta[] = $this->operator;
            }
            echo $e(implode(', ', $meta));
            ?>
        </p>

        <?php if ($active && !$isPlace) : ?>
            <div class="wgb-bk-cta">
                <?php if ($isPhone) : ?>
                    <?php if ($telHref !== '') : ?>
                        <a class="btn btn-primary btn-lg wgb-bk-btn" href="tel:<?php echo $e($telHref); ?>">
                            <span class="icon-phone" aria-hidden="true"></span>
                            <?php echo $e(Text::_('COM_WEBGBOOKING_DETAIL_CALL')); ?>
                            <span class="wgb-bk-btn-sub"><?php echo $e($phoneRaw); ?></span>
                        </a>
                    <?php else : ?>
                        <p class="wgb-bk-note"><?php echo $e(LabelHelper::text('COM_WEBGBOOKING_DETAIL_CALL_NOPHONE')); ?></p>
                    <?php endif; ?>
                <?php elseif ($meetOk) : ?>
                    <a class="btn btn-primary btn-lg wgb-bk-btn" href="<?php echo $e($meetUrl); ?>" target="_blank" rel="noopener noreferrer">
                        <?php echo $e(Text::_('COM_WEBGBOOKING_DETAIL_JOIN_MEET')); ?>
                    </a>
                <?php else : ?>
                    <p class="wgb-bk-note"><?php echo $e(Text::_('COM_WEBGBOOKING_DETAIL_MEET_PENDING')); ?></p>
                <?php endif; ?>
            </div>
        <?php endif; ?>

        <?php if ($can) : ?>
            <div class="wgb-bk-acts" data-wgb-lose="<?php echo $t('LOSE'); ?>" role="group" aria-label="<?php echo $t('ACTIONS'); ?>">
                <?php
                echo isset($can['confirmnotify']) ? $act('confirmnotify', $e(LabelHelper::text('COM_WEBGBOOKING_TB_CONFIRMNOTIFY')), 'btn-success', 'check') : '';
                echo isset($can['confirm']) ? $act('confirm', $t($status === 'needs_review' ? 'CONFIRM' : 'REOPEN'), 'btn-outline-success', 'check') : '';
                echo isset($can['complete']) ? $act('complete', $e(Text::_('COM_WEBGBOOKING_TB_COMPLETE')), 'btn-success', 'check') : '';
                echo isset($can['noshow']) ? $act('noshow', $e(Text::_('COM_WEBGBOOKING_TB_NOSHOW')), 'btn-outline-secondary', 'minus') : '';
                ?>
                <?php if (isset($can['move'])) : ?><button type="button" class="btn btn-primary" data-wgb-dialog="wgbMove"><span class="icon-calendar" aria-hidden="true"></span> <?php echo $t('MOVE'); ?></button><?php endif; ?>
                <?php if (isset($can['edit'])) : ?><button type="button" class="btn btn-outline-primary" data-wgb-dialog="wgbEdit"><span class="icon-pencil-alt" aria-hidden="true"></span> <?php echo $t('EDIT'); ?></button><?php endif; ?>
                <?php if (isset($can['cancel'])) : ?><button type="button" class="btn btn-outline-danger wgb-bk-last" data-wgb-dialog="wgbCancel"><span class="icon-times" aria-hidden="true"></span> <?php echo $t('CANCEL'); ?></button><?php endif; ?>
            </div>
            <?php if ($status === 'cancelled' && trim((string) ($i->cancel_reason ?? '')) !== '') : ?>
                <p class="wgb-bk-meta wgb-bk-why"><strong><?php echo $t('WHY'); ?></strong> <?php echo $e((string) $i->cancel_reason); ?></p>
            <?php endif; ?>
            <?php if (!isset($can['move']) && ($no = ['cancelled' => 'NOMOVE_CANCELLED', 'completed' => 'NOMOVE_DONE', 'no-show' => 'NOMOVE_DONE', 'expired' => 'NOMOVE_CANCELLED', 'awaiting_payment' => 'NOMOVE_PAY', 'needs_review' => 'NOMOVE_REVIEW'][$status] ?? '') !== '') : ?>
                <p class="wgb-bk-meta"><?php echo $t($no); ?></p>
            <?php endif; ?>
        <?php endif; ?>
    </header>

    <div class="wgb-bk-col wgb-bk-col-main">
        <?php $inner = trim((string) ($i->internal_notes ?? '')); ?>
        <?php if (isset($can['edit']) || $inner !== '') : ?>
            <section class="wgb-bk-card wgb-bk-inner" aria-labelledby="wgb-bk-h-inner">
                <h3 id="wgb-bk-h-inner"><?php echo $t('INNER'); ?></h3>
                <?php if (isset($can['edit'])) : ?>
                    <form action="<?php echo $post; ?>" method="post" data-wgb-guard>
                        <textarea class="form-control" name="booking[internal_notes]" rows="3" maxlength="2000" aria-labelledby="wgb-bk-h-inner" aria-describedby="wgb-bk-inner-help"><?php echo $e($inner); ?></textarea>
                        <p class="wgb-bk-help" id="wgb-bk-inner-help"><?php echo $t('INNER_HELP'); ?></p>
                        <input type="hidden" name="mark" value="<?php echo $mark; ?>"><?php echo $hidden('save'); ?>
                        <button type="submit" class="btn btn-primary btn-sm" data-wgb-when-changed><?php echo $t('SAVE_NOTE'); ?></button>
                    </form>
                <?php else : ?>
                    <p class="m-0"><?php echo nl2br($e($inner)); ?></p>
                <?php endif; ?>
            </section>
        <?php endif; ?>
        <?php if ($answers || $notes !== '') : ?>
            <section class="wgb-bk-card wgb-bk-answers" aria-labelledby="wgb-bk-h-answers">
                <h3 id="wgb-bk-h-answers"><?php echo $e(Text::_('COM_WEBGBOOKING_DETAIL_SEC_ANSWERS')); ?></h3>
                <dl class="wgb-bk-qa">
                    <?php foreach ($answers as [$q, $a]) : ?>
                        <div class="wgb-bk-qa-item">
                            <dt><?php echo $e($q); ?></dt>
                            <dd><?php echo nl2br($e($a)); ?></dd>
                        </div>
                    <?php endforeach; ?>
                    <?php if ($notes !== '') : ?>
                        <div class="wgb-bk-qa-item">
                            <dt><?php echo $e(Text::_('COM_WEBGBOOKING_FIELD_NOTES')); ?></dt>
                            <dd><?php echo nl2br($e($notes)); ?></dd>
                        </div>
                    <?php endif; ?>
                </dl>
            </section>
        <?php endif; ?>

        <section class="wgb-bk-card wgb-bk-history" id="wgb-bk-log" aria-labelledby="wgb-bk-h-history">
            <h3 id="wgb-bk-h-history"><?php echo $e(Text::_('COM_WEBGBOOKING_BK_ACTIVITY')); ?></h3>
            <ol class="wgb-bk-timeline">
                <?php foreach ($events as $ev) : ?>
                    <li class="wgb-bk-tl-item<?php echo $ev['future'] ? ' is-future' : ''; ?>">
                        <span class="wgb-bk-tl-what"><?php echo $ev['label']; // escaped by $add ?></span>
                        <span class="wgb-bk-tl-when"><?php echo $timeTag($ev['d'], $short($ev['d'])); ?><?php if ($ev['future']) : ?> <span class="wgb-bk-tag"><?php echo $e(Text::_('COM_WEBGBOOKING_DETAIL_UPCOMING')); ?></span><?php endif; ?></span>
                    </li>
                <?php endforeach; ?>
            </ol>
        </section>
    </div>

    <div class="wgb-bk-col wgb-bk-col-side">
        <section class="wgb-bk-card wgb-bk-customer" aria-labelledby="wgb-bk-h-customer">
            <h3 id="wgb-bk-h-customer"><?php echo $e(LabelHelper::text('COM_WEBGBOOKING_DETAIL_SEC_CUSTOMER')); ?></h3>
            <dl class="wgb-bk-dl">
                <?php
                echo $dl(Text::_('COM_WEBGBOOKING_COL_EMAIL'), trim((string) $i->customer_email) !== '' ? '<a href="mailto:' . $e($i->customer_email) . '">' . $e($i->customer_email) . '</a>' : '');
                echo $dl(Text::_('COM_WEBGBOOKING_COL_PHONE'), $phoneRaw !== '' ? '<a href="tel:' . $e($telHref) . '">' . $e($phoneRaw) . '</a>' : '');
                $guest = trim((string) ($i->guest_email ?? ''));
                echo $dl(Text::_('COM_WEBGBOOKING_FIELD_GUEST'), $guest !== '' ? '<a href="mailto:' . $e($guest) . '">' . $e($guest) . '</a>' : '');
                echo $dl(LabelHelper::text('COM_WEBGBOOKING_DETAIL_CUSTOMER_TZ'), $custTzName !== '' ? $e($custTzName) : '');
                echo $dl(LabelHelper::text('COM_WEBGBOOKING_DETAIL_CUSTOMER_LOCAL'), $custLocal !== '' ? $e($custLocal) : '');
                ?>
            </dl>
        </section>

        <?php if ($this->others) : ?>
            <section class="wgb-bk-card wgb-bk-others" aria-labelledby="wgb-bk-h-others">
                <h3 id="wgb-bk-h-others"><?php echo $e(LabelHelper::text('COM_WEBGBOOKING_BK_OTHERS')); ?> <span class="wgb-bk-tag"><?php echo \count($this->others); ?></span></h3>
                <ul class="wgb-bk-list">
                    <?php foreach (\array_slice($this->others, 0, 8) as $o) : ?>
                        <?php $k = 'COM_WEBGBOOKING_STATUS_' . strtoupper(str_replace('-', '', (string) $o->status)); ?>
                        <li><a href="<?php echo Route::_('index.php?option=com_webgbooking&view=booking&id=' . (int) $o->id); ?>"><?php echo $e(HTMLHelper::_('date', $o->booking_date . ' 12:00:00', 'j M Y', 'UTC') . ', ' . $o->booking_time); ?></a>
                            <span class="wgb-bk-help"><?php echo $e(implode(', ', array_filter([(string) $o->event_name, Text::_($k)], 'strlen'))); ?></span></li>
                    <?php endforeach; ?>
                </ul>
                <?php if (\count($this->others) > 8) : ?><p class="wgb-bk-help mb-0"><?php echo $e(LabelHelper::text('COM_WEBGBOOKING_BK_OTHERS_MORE', \count($this->others) - 8)); ?></p><?php endif; ?>
            </section>
        <?php endif; ?>

        <?php if ($hasPay) : ?>
            <section class="wgb-bk-card wgb-bk-pay" aria-labelledby="wgb-bk-h-pay">
                <h3 id="wgb-bk-h-pay"><?php echo $e(Text::_('COM_WEBGBOOKING_COL_PAYMENT')); ?></h3>
                <dl class="wgb-bk-dl">
                    <?php
                    echo $dl(Text::_('COM_WEBGBOOKING_DETAIL_AMOUNT'), $e($amount));
                    $payKey = 'COM_WEBGBOOKING_PAY_' . strtoupper((string) $i->payment_status);
                    $payTxt = Text::_($payKey) !== $payKey ? Text::_($payKey) : (string) $i->payment_status;
                    echo $dl(Text::_('COM_WEBGBOOKING_COL_STATUS'), $e($payTxt . (($i->payment_status === 'paid' && $status === 'cancelled') ? ', ' . Text::_('COM_WEBGBOOKING_PAY_REFUND_DUE') : '')));
                    $paidAt = !empty($i->paid_at) ? $fromUtc($i->paid_at) : null;
                    echo $dl(Text::_('COM_WEBGBOOKING_DETAIL_PAID_AT'), $paidAt ? $timeTag($paidAt, $short($paidAt)) : '');
                    $hold = (!empty($i->hold_until) && $status === 'awaiting_payment') ? $fromUtc($i->hold_until) : null;
                    echo $dl(Text::_('COM_WEBGBOOKING_DETAIL_HOLD_UNTIL'), $hold ? $timeTag($hold, $short($hold)) : '');
                    ?>
                </dl>
            </section>
        <?php endif; ?>
    </div>

    <details class="wgb-bk-card wgb-bk-tech">
        <summary><?php echo $e(Text::_('COM_WEBGBOOKING_DETAIL_SEC_TECH')); ?></summary>
        <dl class="wgb-bk-dl wgb-bk-dl-tech">
            <?php
            echo $dl(Text::_('COM_WEBGBOOKING_DETAIL_TECH_ID'), '#' . (int) $i->id);
            if (!empty($i->fx_state)) {
                $fxl = '<ul class="wgb-bk-fx">';
                foreach ($fxOrder as $k) {
                    if (isset($steps[$k]) && $steps[$k] !== false && $steps[$k] !== '') {
                        $fxl .= '<li>' . $e(LabelHelper::text('COM_WEBGBOOKING_FXSTEP_' . strtoupper($k))) . ': ' . $e(Text::_('COM_WEBGBOOKING_FXSTATE_' . $fxStateOf($steps[$k]))) . '</li>';
                    }
                }
                $fxl .= '</ul>';
                $tries = (int) ($i->fx_tries ?? 0);
                echo $dl(Text::_('COM_WEBGBOOKING_DETAIL_FX'), $e(Text::_('COM_WEBGBOOKING_FX_' . strtoupper((string) $i->fx_state))) . ($tries > 0 ? ', ' . $e(Text::sprintf('COM_WEBGBOOKING_DETAIL_TRIES', $tries)) : '') . ($fxl !== '<ul class="wgb-bk-fx"></ul>' ? $fxl : ''));
            }
            if ($url !== '') {
                echo $dl(Text::_('COM_WEBGBOOKING_DETAIL_SOURCE'), preg_match('#^https?://#i', $url) ? '<a href="' . $e($url) . '" target="_blank" rel="noopener noreferrer">' . $e($url) . '</a>' : $e($url));
            }
            echo $dl(Text::_('COM_WEBGBOOKING_DETAIL_GOOGLE_ID'), !empty($i->google_event_id) ? '<code>' . $e($i->google_event_id) . '</code>' : '');
            echo $dl(Text::_('COM_WEBGBOOKING_DETAIL_STRIPE_PI'), !empty($i->stripe_payment_intent) ? '<code>' . $e($i->stripe_payment_intent) . '</code>' : '');
            echo $dl(Text::_('COM_WEBGBOOKING_DETAIL_STRIPE_SESSION'), !empty($i->stripe_session_id) ? '<code>' . $e($i->stripe_session_id) . '</code>' : '');
            echo $dl(Text::_('COM_WEBGBOOKING_DETAIL_MANAGE'), !empty($i->manage_token) ? '<a href="' . $e($manageLink) . '" target="_blank" rel="noopener noreferrer">' . $e(Text::_('COM_WEBGBOOKING_DETAIL_MANAGE_OPEN')) . '</a>' : '');
            ?>
        </dl>
    </details>
</div>

<?php if (isset($can['move'])) : ?>
<dialog class="wgb-bk-dialog wgb-bk-wide" id="wgbMove" aria-labelledby="wgbMoveH" data-slots="<?php echo Route::_('index.php?option=com_webgbooking&task=booking.slots'); ?>" data-id="<?php echo (int) $i->id; ?>"
    data-date="<?php echo $e($i->booking_date); ?>" data-time="<?php echo $e($i->booking_time); ?>" data-operator="<?php echo (int) ($i->operator_id ?? 0); ?>" data-today="<?php echo $e(Factory::getDate('now', $siteTz->getName())->format('Y-m-d', true)); ?>"
    data-t-none="<?php echo $t('M_NONE'); ?>" data-t-free="<?php echo $t('M_FREE'); ?>" data-t-am="<?php echo $t('M_AM'); ?>" data-t-pm="<?php echo $t('M_PM'); ?>" data-t-error="<?php echo $t('ERR'); ?>" data-t-notfound="<?php echo $t('M_NOTFOUND'); ?>" data-t-loading="<?php echo $t('M_LOADING'); ?>">
    <form action="<?php echo $post; ?>" method="post">
        <header><h2 id="wgbMoveH"><?php echo $t('MOVE_TITLE'); ?></h2><button type="button" class="btn-close" data-wgb-close aria-label="<?php echo $t('CLOSE'); ?>"></button></header>
        <p><?php echo $e($i->customer_name); ?>, <?php echo $t('M_NOW'); ?> <strong><?php echo $e($whenTx . ($this->operator !== '' ? ', ' . $this->operator : '')); ?></strong></p>
        <?php if (\count($this->operators) > 1) : ?>
            <p class="wgb-bk-field"><label for="wgbMoveOp"><?php echo $e(LabelHelper::text('COM_WEBGBOOKING_BK_WITH')); ?></label>
                <select class="form-select" id="wgbMoveOp" name="operator">
                    <?php foreach ($this->operators as $oid => $name) : ?><option value="<?php echo $oid; ?>"<?php echo $oid === (int) ($i->operator_id ?? 0) ? ' selected' : ''; ?>><?php echo $e($name); ?></option><?php endforeach; ?>
                </select></p>
        <?php endif; ?>
        <div class="wgb-mv-bar">
            <div class="btn-group"><button type="button" class="btn btn-outline-secondary" data-go="-7" aria-label="<?php echo $t('M_PREV'); ?>"><span class="icon-chevron-left" aria-hidden="true"></span></button><button type="button" class="btn btn-outline-secondary" data-go="7" aria-label="<?php echo $t('M_NEXT'); ?>"><span class="icon-chevron-right" aria-hidden="true"></span></button></div>
            <label class="visually-hidden" for="wgbMoveDay"><?php echo $t('M_GOTO'); ?></label><input class="form-control" type="date" id="wgbMoveDay" title="<?php echo $t('M_GOTO'); ?>">
            <button type="button" class="btn btn-outline-secondary" data-first><?php echo $t('M_FIRST'); ?></button>
        </div>
        <div class="wgb-mv-days" role="group" aria-label="<?php echo $t('M_DAY'); ?>"></div>
        <div class="wgb-mv-times" aria-live="polite"></div>
        <input type="hidden" name="date"><input type="hidden" name="time"><?php echo $hidden('move'); ?>
        <footer>
            <p class="wgb-mv-to" role="status" data-empty="<?php echo $t('M_CHOOSE'); ?>" data-to="<?php echo $t('M_TO'); ?>"><?php echo $t('M_CHOOSE'); ?></p>
            <?php if (trim((string) $i->customer_email) !== '') : ?><button type="submit" class="btn btn-primary" name="notify" value="1" disabled><?php echo $e(LabelHelper::text('COM_WEBGBOOKING_BK_MOVE_TELL')); ?></button>
            <button type="submit" class="btn btn-outline-secondary" name="notify" value="0" disabled><?php echo $t('MOVE_QUIET'); ?></button>
            <?php else : ?><button type="submit" class="btn btn-primary" name="notify" value="0" disabled><?php echo $t('MOVE_TITLE'); ?></button><?php endif; ?>
        </footer>
    </form>
</dialog>
<?php endif; ?>
<?php if (isset($can['edit'])) : ?>
<dialog class="wgb-bk-dialog" id="wgbEdit" aria-labelledby="wgbEditH"<?php echo $this->typed ? ' data-wgb-now' : ''; ?>>
    <form action="<?php echo $post; ?>" method="post" autocomplete="off" data-wgb-guard <?php echo \WebG\Component\Webgbooking\Administrator\Helper\PersonField::attributes(); ?>>
        <header><h2 id="wgbEditH"><?php echo $t('EDIT_TITLE'); ?></h2><button type="button" class="btn-close" data-wgb-close aria-label="<?php echo $t('CLOSE'); ?>"></button></header>
        <?php
        // the guest: only where the service invites one, or when there is one already
        $svcRow  = (int) ($i->service_id ?? 0) > 0 ? \WebG\Plugin\System\Webgbooking\Booking\EventTypes::get((int) $i->service_id, false) : null;
        $noGuest = trim((string) ($this->typed['guest_email'] ?? $i->guest_email ?? '')) === '' && (!\WebG\Plugin\System\Webgbooking\Service\Labels::guests() || ($svcRow && empty($svcRow->allow_guest)));
        ?>
        <?php foreach ([['customer_name', LabelHelper::text('COM_WEBGBOOKING_DETAIL_SEC_CUSTOMER'), 'text', 190, 'name'], ['customer_email', Text::_('COM_WEBGBOOKING_COL_EMAIL'), 'email', 190, 'email'], ['customer_phone', Text::_('COM_WEBGBOOKING_COL_PHONE'), 'tel', 60, 'phone'], ['guest_email', Text::_('COM_WEBGBOOKING_BK_GUEST'), 'email', 190, '']] as [$k, $l, $type, $max, $p]) : ?>
            <?php if ($k === 'guest_email' && $noGuest) { continue; } ?>
            <p class="wgb-bk-field"><label for="wgbE_<?php echo $k; ?>"><?php echo $e($l); ?></label>
                <input class="form-control" type="<?php echo $type; ?>" id="wgbE_<?php echo $k; ?>" name="booking[<?php echo $k; ?>]" maxlength="<?php echo $max; ?>" value="<?php echo $e($this->typed[$k] ?? $i->$k ?? ''); ?>"<?php echo $k === 'customer_name' || ($k === 'customer_phone' && $isPhone) ? ' required' : ''; ?><?php echo $p !== '' ? ' data-wgb-p="' . $p . '"' : ''; ?>></p>
        <?php endforeach; ?>
        <p class="wgb-bk-field"><label for="wgbE_notes"><?php echo $e(LabelHelper::text('COM_WEBGBOOKING_BK_NOTES')); ?></label><textarea class="form-control" id="wgbE_notes" name="booking[notes]" rows="3" maxlength="2000"><?php echo $e($this->typed['notes'] ?? $notes); ?></textarea></p>
        <?php if (\in_array($status, ['pending', 'confirmed'], true)) : ?>
            <div class="form-check"><input class="form-check-input" type="checkbox" id="wgbEResend" name="resend" value="1"><label class="form-check-label" for="wgbEResend"><?php echo $e(LabelHelper::text('COM_WEBGBOOKING_BK_RESEND')); ?></label></div>
            <p class="wgb-bk-help"><?php echo $e(LabelHelper::text('COM_WEBGBOOKING_BK_RESEND_HELP')); ?></p>
        <?php endif; ?>
        <input type="hidden" name="mark" value="<?php echo $mark; ?>"><?php echo $hidden('save'); ?>
        <footer><button type="submit" class="btn btn-primary"><?php echo $t('SAVE'); ?></button> <button type="reset" class="btn btn-outline-secondary" data-wgb-close><?php echo $t('BACK'); ?></button></footer>
    </form>
</dialog>
<?php endif; ?>
<?php if (isset($can['cancel'])) : ?>
<dialog class="wgb-bk-dialog" id="wgbCancel" aria-labelledby="wgbCancelH">
    <form action="<?php echo $post; ?>" method="post">
        <header><h2 id="wgbCancelH"><?php echo $t('CANCEL_TITLE'); ?></h2><button type="button" class="btn-close" data-wgb-close aria-label="<?php echo $t('CLOSE'); ?>"></button></header>
        <p><strong><?php echo $e($i->customer_name . ', ' . $whenTx); ?></strong></p>
        <p><?php echo $e(LabelHelper::text($status === 'awaiting_payment' ? 'COM_WEBGBOOKING_BK_CANCEL_HELP_PAY' : (trim((string) $i->customer_email) === '' ? 'COM_WEBGBOOKING_BK_CANCEL_HELP_NOMAIL' : 'COM_WEBGBOOKING_BK_CANCEL_HELP'))); ?></p>
        <?php if (($i->payment_status ?? '') === 'paid') : ?><p class="alert alert-warning"><?php echo $e(str_replace('{amount}', $amount, Text::_('COM_WEBGBOOKING_BK_CANCEL_PAID'))); ?></p><?php endif; ?>
        <?php echo $hidden('cancel'); ?>
        <footer><?php if ($status === 'awaiting_payment' || trim((string) $i->customer_email) === '') : ?><button type="submit" class="btn btn-danger"><?php echo $t('CANCEL'); ?></button><?php else : ?><button type="submit" class="btn btn-danger" name="tell" value="1"><?php echo $e(LabelHelper::text('COM_WEBGBOOKING_BK_CANCEL_TELL')); ?></button> <button type="submit" class="btn btn-outline-danger" name="tell" value="0"><?php echo $t('CANCEL_QUIET'); ?></button><?php endif; ?> <button type="button" class="btn btn-outline-secondary" data-wgb-close><?php echo $t('KEEP'); ?></button></footer>
    </form>
</dialog>
<?php endif; ?>
