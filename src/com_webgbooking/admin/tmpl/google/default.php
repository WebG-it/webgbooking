<?php

/**
 * @package     com_webgbooking
 * @copyright   (C) 2026 Marco Galassi / WebG
 * @license     GNU General Public License version 2 or later
 */

\defined('_JEXEC') or die;

use Joomla\CMS\HTML\HTMLHelper;
use Joomla\CMS\Language\Text;
use Joomla\CMS\Router\Route;
use WebG\Component\Webgbooking\Administrator\Controller\GoogleController;
use WebG\Component\Webgbooking\Administrator\Helper\LabelHelper;
use WebG\Plugin\System\Webgbooking\Service\Capabilities;

$s = $this->status;
$e = static fn($v) => htmlspecialchars((string) $v, ENT_QUOTES, 'UTF-8');
?>
<div class="p-3" style="max-width:820px">

    <?php if (!empty($s->error)) : ?>
        <div class="alert alert-danger"><strong><?php echo Text::_('COM_WEBGBOOKING_ERROR'); ?></strong> <?php echo $e($s->error); ?></div>
    <?php endif; ?>

    <?php if ($s->copy) : ?>
        <div class="alert alert-warning" id="wgb-copy">
            <h2 class="h4 alert-heading"><span class="icon-warning" aria-hidden="true"></span> <?php echo Text::_('COM_WEBGBOOKING_GOOGLE_COPY_TITLE'); ?></h2>
            <p><?php echo Text::_('COM_WEBGBOOKING_GOOGLE_COPY_TEXT'); ?></p>
            <p><?php echo Text::_('COM_WEBGBOOKING_GOOGLE_COPY_HOW'); ?></p>
            <form action="<?php echo Route::_('index.php?option=com_webgbooking&task=google.thissite'); ?>" method="post">
                <button type="submit" class="btn btn-warning"><?php echo Text::_('COM_WEBGBOOKING_GOOGLE_COPY_BTN'); ?></button>
                <?php echo HTMLHelper::_('form.token'); ?>
            </form>
        </div>
    <?php endif; ?>

    <?php ob_start(); // the simple way: a link. It comes first, unless a Google account is already connected ?>
    <div class="card mb-4" id="wgb-ical">
        <div class="card-body">
            <h2 class="card-title h4"><?php echo Text::_('COM_WEBGBOOKING_ICAL_HEADING'); ?></h2>
            <p class="text-muted"><?php echo Text::_('COM_WEBGBOOKING_ICAL_WHAT'); ?></p>
            <p class="small text-muted"><?php echo Text::_('COM_WEBGBOOKING_ICAL_SLOW'); ?></p>

            <?php if ($this->feeds) : ?>
                <ul class="list-group mb-4">
                <?php foreach ($this->feeds as $f) : ?>
                    <li class="list-group-item d-flex flex-wrap gap-2 align-items-start justify-content-between">
                        <div style="min-width:0;flex:1 1 20rem">
                            <strong style="overflow-wrap:anywhere"><?php echo $e($f->title); ?></strong>
                            <span class="small text-muted"><?php echo $e($f->host); ?></span>
                            <?php if (\count($this->operators) > 1 || $f->operator) : ?>
                                <span class="badge bg-secondary"><?php echo $f->operator === 0 ? Text::_('COM_WEBGBOOKING_ICAL_FOR_ALL') : $e($f->who !== '' ? $f->who : Text::_('COM_WEBGBOOKING_ICAL_FOR_GONE')); ?></span>
                            <?php endif; ?>
                            <?php $when = HTMLHelper::_('date', '@' . $f->read, Text::_('DATE_FORMAT_LC5')); ?>
                            <?php if ($f->error !== '') : ?>
                                <div class="small text-danger mt-1"><span class="icon-warning" aria-hidden="true"></span> <?php echo GoogleController::feedError($f->error); ?></div>
                                <div class="small mt-1"><?php echo Text::sprintf($f->stopped ? 'COM_WEBGBOOKING_ICAL_STOPPED' : 'COM_WEBGBOOKING_ICAL_LASTGOOD', $when); ?></div>
                            <?php else : ?>
                                <div class="small text-success mt-1"><span class="icon-check" aria-hidden="true"></span> <?php echo Text::sprintf('COM_WEBGBOOKING_ICAL_STATE', $when, $f->next); ?></div>
                            <?php endif; ?>
                            <?php if ($f->skipped > 0) : ?>
                                <div class="alert alert-warning py-2 px-3 mt-2 mb-0"><span class="icon-warning" aria-hidden="true"></span> <?php echo Text::sprintf('COM_WEBGBOOKING_ICAL_SKIPPED', $f->skipped); ?></div>
                            <?php endif; ?>
                        </div>
                        <div class="d-flex gap-2">
                            <form action="<?php echo Route::_('index.php?option=com_webgbooking&task=google.readfeed'); ?>" method="post">
                                <input type="hidden" name="id" value="<?php echo $f->id; ?>">
                                <button type="submit" class="btn btn-sm btn-outline-secondary" aria-label="<?php echo $e(Text::_('COM_WEBGBOOKING_ICAL_BTN_READ') . ': ' . $f->title); ?>"><?php echo Text::_('COM_WEBGBOOKING_ICAL_BTN_READ'); ?></button>
                                <?php echo HTMLHelper::_('form.token'); ?>
                            </form>
                            <form action="<?php echo Route::_('index.php?option=com_webgbooking&task=google.removefeed'); ?>" method="post">
                                <input type="hidden" name="id" value="<?php echo $f->id; ?>">
                                <button type="submit" class="btn btn-sm btn-outline-danger" aria-label="<?php echo $e(Text::_('COM_WEBGBOOKING_ICAL_BTN_REMOVE') . ': ' . $f->title); ?>"><?php echo Text::_('COM_WEBGBOOKING_ICAL_BTN_REMOVE'); ?></button>
                                <?php echo HTMLHelper::_('form.token'); ?>
                            </form>
                        </div>
                    </li>
                <?php endforeach; ?>
                </ul>
            <?php endif; ?>

            <form action="<?php echo Route::_('index.php?option=com_webgbooking&task=google.addfeed'); ?>" method="post" autocomplete="off">
                <?php if ($this->feeds) : ?><h3 class="h5"><?php echo Text::_('COM_WEBGBOOKING_ICAL_ANOTHER'); ?></h3><?php endif; ?>
                <div class="mb-3">
                    <label class="form-label" for="wgb_ical_url"><?php echo Text::_('COM_WEBGBOOKING_ICAL_URL'); ?></label>
                    <input type="text" inputmode="url" id="wgb_ical_url" name="ical_url" class="form-control" required maxlength="2000" spellcheck="false" autocomplete="off"
                           placeholder="https://calendar.google.com/calendar/ical/.../basic.ics" aria-describedby="wgb_ical_url_hint">
                    <small class="form-text text-muted" id="wgb_ical_url_hint"><?php echo Text::_('COM_WEBGBOOKING_ICAL_URL_HINT'); ?></small>
                </div>
                <div class="row g-3 mb-3">
                    <div class="col-md-6">
                        <label class="form-label" for="wgb_ical_title"><?php echo Text::_('COM_WEBGBOOKING_ICAL_TITLE'); ?></label>
                        <input type="text" id="wgb_ical_title" name="ical_title" class="form-control" maxlength="190" placeholder="<?php echo $e(Text::_('COM_WEBGBOOKING_ICAL_TITLE_PH')); ?>">
                    </div>
                    <?php if (\count($this->operators) > 1) : ?>
                    <div class="col-md-6">
                        <label class="form-label" for="wgb_ical_operator"><?php echo Text::_('COM_WEBGBOOKING_ICAL_FOR'); ?></label>
                        <select id="wgb_ical_operator" name="ical_operator" class="form-select">
                            <option value="0"><?php echo Text::_('COM_WEBGBOOKING_ICAL_FOR_ALL'); ?></option>
                            <?php foreach ($this->operators as $id => $name) : ?>
                                <option value="<?php echo (int) $id; ?>"><?php echo $e($name); ?></option>
                            <?php endforeach; ?>
                        </select>
                        <small class="form-text text-muted"><?php echo LabelHelper::text('COM_WEBGBOOKING_ICAL_FOR_HINT'); ?></small>
                    </div>
                    <?php endif; ?>
                </div>
                <button type="submit" class="btn btn-primary"><?php echo Text::_('COM_WEBGBOOKING_ICAL_BTN_ADD'); ?></button>
                <?php echo HTMLHelper::_('form.token'); ?>
            </form>

            <details class="mt-4 border rounded p-3"<?php echo $this->feeds ? '' : ' open'; ?>>
                <summary class="fw-semibold"><?php echo Text::_('COM_WEBGBOOKING_ICAL_HOW'); ?></summary>
                <ol class="mt-3 mb-3">
                    <?php for ($i = 1; $i <= 4; $i++) : ?><li><?php echo Text::_('COM_WEBGBOOKING_ICAL_HOW_' . $i); ?></li><?php endfor; ?>
                </ol>
                <p class="small mb-2"><?php echo Text::_('COM_WEBGBOOKING_ICAL_HOW_OTHER'); ?></p>
                <p class="small mb-0"><?php echo Text::_('COM_WEBGBOOKING_ICAL_HOW_SECRET'); ?></p>
            </details>
        </div>
    </div>
    <?php $linkCard = ob_get_clean(); echo $s->connected ? '' : $linkCard; ?>

    <div class="card mb-4">
        <div class="card-body">
            <h2 class="card-title h4"><?php echo Text::_('COM_WEBGBOOKING_GOOGLE_HEADING'); ?></h2>
            <p class="text-muted"><?php echo Text::_('COM_WEBGBOOKING_GOOGLE_WHAT'); ?></p>

            <?php if (!$s->hasClientId) : ?>
                <div class="alert alert-warning"><?php echo Text::_('COM_WEBGBOOKING_GOOGLE_NO_CREDS'); ?></div>

            <?php elseif (!$s->connected) : ?>
                <?php // Never connected: one explanation line and ONE primary action. ?>
                <p><?php echo Text::_('COM_WEBGBOOKING_GOOGLE_INTRO'); ?></p>
                <a class="btn btn-primary btn-lg" href="<?php echo $e($s->connectUrl); ?>">
                    <span class="icon-google" aria-hidden="true"></span>
                    <?php echo Text::_('COM_WEBGBOOKING_GOOGLE_CONNECT'); ?>
                </a>

            <?php elseif ($s->expired) : ?>
                <?php // Google refused the saved token: not "connected", and the only way out is to reconnect (no Disconnect step). ?>
                <div class="alert alert-warning">
                    <h3 class="h5 alert-heading"><span class="icon-warning" aria-hidden="true"></span> <?php echo Text::_('COM_WEBGBOOKING_GOOGLE_EXPIRED_TITLE'); ?></h3>
                    <p class="mb-3"><?php echo Text::_('COM_WEBGBOOKING_GOOGLE_EXPIRED_TEXT'); ?></p>
                    <a class="btn btn-primary btn-lg" href="<?php echo $e($s->connectUrl); ?>">
                        <span class="icon-google" aria-hidden="true"></span>
                        <?php echo Text::_('COM_WEBGBOOKING_GOOGLE_RECONNECT'); ?>
                    </a>
                </div>

            <?php else : ?>
                <div class="alert alert-success">
                    <span class="icon-check" aria-hidden="true"></span>
                    <?php echo Text::sprintf('COM_WEBGBOOKING_GOOGLE_CONNECTED_AS', $e($s->email)); ?>
                </div>

                <?php if (!empty($s->calendars)) : ?>
                    <h3 class="h5 mt-4"><?php echo Text::_('COM_WEBGBOOKING_GOOGLE_CAL_HEADING'); ?></h3>
                    <p class="text-muted"><?php echo Text::_('COM_WEBGBOOKING_GOOGLE_CAL_INTRO'); ?></p>
                    <form action="<?php echo Route::_('index.php?option=com_webgbooking&task=google.savecalendars'); ?>" method="post">
                        <div class="table-responsive">
                        <table class="table table-sm align-middle">
                            <thead>
                                <tr>
                                    <th><?php echo Text::_('COM_WEBGBOOKING_GOOGLE_CAL_NAME'); ?></th>
                                    <th class="text-center"><?php echo Text::_('COM_WEBGBOOKING_GOOGLE_CAL_BUSY'); ?></th>
                                    <th class="text-center"><?php echo Text::_('COM_WEBGBOOKING_GOOGLE_CAL_WRITE'); ?></th>
                                </tr>
                            </thead>
                            <tbody>
                            <?php foreach ($s->calendars as $c) : ?>
                                <tr>
                                    <td>
                                        <?php echo $e($c->summary); ?>
                                        <?php if ($c->primary) : ?> <span class="badge bg-secondary"><?php echo Text::_('COM_WEBGBOOKING_GOOGLE_CAL_PRIMARY'); ?></span><?php endif; ?>
                                    </td>
                                    <td class="text-center"><input type="checkbox" name="read[]" value="<?php echo $e($c->id); ?>"<?php echo $c->read ? ' checked' : ''; ?>></td>
                                    <td class="text-center"><input type="radio" name="write" value="<?php echo $e($c->id); ?>"<?php echo $c->write ? ' checked' : ''; ?>></td>
                                </tr>
                            <?php endforeach; ?>
                            </tbody>
                        </table>
                        </div>
                        <button type="submit" class="btn btn-primary"><?php echo Text::_('COM_WEBGBOOKING_GOOGLE_CAL_SAVE'); ?></button>
                        <?php echo HTMLHelper::_('form.token'); ?>
                    </form>
                <?php elseif (!empty($s->apiProblem)) : ?>
                    <?php // One clear line; what Google actually said is in administrator/logs/webgbooking.php. ?>
                    <div class="alert alert-warning"><?php echo Text::_('COM_WEBGBOOKING_GOOGLE_CAL_ERROR'); ?></div>
                <?php endif; ?>

                <?php // Optional: a copy of every booking in a Google Sheet. Closed by default; nothing is written unless filled in. ?>
                <details class="mt-4 border rounded p-3"<?php echo !empty($s->sheetErr) ? ' open' : ''; ?>>
                    <summary class="fw-semibold"><?php echo Text::_('COM_WEBGBOOKING_GOOGLE_SHEET_HEADING'); ?></summary>
                    <?php if (!empty($s->sheetErr)) : ?>
                        <?php // One clear line per kind of problem; what Google actually said is never shown. ?>
                        <div class="alert alert-warning mt-3"><?php echo Text::_('COM_WEBGBOOKING_GOOGLE_SHEET_ERR_' . strtoupper($s->sheetErr)); ?></div>
                    <?php endif; ?>
                    <p class="text-muted mt-3"><?php echo Text::_('COM_WEBGBOOKING_GOOGLE_SHEET_INTRO'); ?></p>

                    <form action="<?php echo Route::_('index.php?option=com_webgbooking&task=google.savesheet'); ?>" method="post">
                        <div class="mb-3">
                            <label class="form-label" for="wgb_sheet_manual"><?php echo Text::_('COM_WEBGBOOKING_GOOGLE_SHEET_MANUAL'); ?></label>
                            <input type="text" id="wgb_sheet_manual" name="sheet_id_manual" class="form-control"
                                   value="<?php echo $e($s->sheetId); ?>"
                                   placeholder="https://docs.google.com/spreadsheets/d/...  /  1AbC...xyz">
                            <small class="form-text text-muted"><?php echo Text::_('COM_WEBGBOOKING_GOOGLE_SHEET_MANUAL_HINT'); ?></small>
                        </div>

                        <div class="row g-2 align-items-end">
                            <div class="col-md-8">
                                <label class="form-label" for="wgb_sheet_tab"><?php echo Text::_('COM_WEBGBOOKING_GOOGLE_SHEET_TAB'); ?></label>
                                <input type="text" id="wgb_sheet_tab" name="sheet_tab" class="form-control" list="wgb_sheet_tabs"
                                       value="<?php echo $e($s->sheetTab); ?>"
                                       placeholder="<?php echo $e(Text::_('COM_WEBGBOOKING_GOOGLE_SHEET_FIRSTTAB')); ?>">
                                <datalist id="wgb_sheet_tabs">
                                    <?php foreach ($s->tabs as $t) : ?>
                                        <option value="<?php echo $e($t); ?>"></option>
                                    <?php endforeach; ?>
                                </datalist>
                            </div>
                            <div class="col-md-4">
                                <button type="submit" class="btn btn-secondary w-100"><?php echo Text::_('COM_WEBGBOOKING_GOOGLE_SHEET_SAVE'); ?></button>
                            </div>
                        </div>
                        <?php echo HTMLHelper::_('form.token'); ?>
                    </form>
                </details>

                <hr>
                <form action="<?php echo Route::_('index.php?option=com_webgbooking&task=google.disconnect'); ?>" method="post">
                    <button type="submit" class="btn btn-outline-danger"><?php echo Text::_('COM_WEBGBOOKING_GOOGLE_DISCONNECT'); ?></button>
                    <?php echo HTMLHelper::_('form.token'); ?>
                </form>
            <?php endif; ?>

            <hr>
            <p class="small text-muted mb-1"><?php echo Text::_('COM_WEBGBOOKING_GOOGLE_REDIRECT_HINT'); ?></p>
            <code style="word-break:break-all"><?php echo $e($s->redirect); ?></code>
        </div>
    </div>
    <?php echo $s->connected ? $linkCard : ''; ?>
    <?php if (!Capabilities::has('operators.multi')) : ?>
        <p class="small text-muted"><a href="<?php echo Route::_('index.php?option=com_webgbooking&view=packs'); ?>"><?php echo Text::_('COM_WEBGBOOKING_GOOGLE_PACKS'); ?></a></p>
    <?php endif; ?>
</div>
