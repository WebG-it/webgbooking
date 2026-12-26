<?php

/**
 * @package     com_webgbooking
 * @copyright   (C) 2026 Marco Galassi / WebG
 * @license     GNU General Public License version 2 or later
 */

namespace WebG\Component\Webgbooking\Administrator\Controller;

\defined('_JEXEC') or die;

use Joomla\CMS\Access\Exception\NotAllowed;
use Joomla\CMS\Factory;
use Joomla\CMS\Language\Text;
use WebG\Component\Webgbooking\Administrator\Helper\LabelHelper;
use Joomla\CMS\MVC\Controller\BaseController;
use Joomla\CMS\Router\Route;
use WebG\Plugin\System\Webgbooking\Service\People;
use WebG\Plugin\System\Webgbooking\Service\StaffScope;

/**
 * Admin actions on individual bookings: change status (confirm/cancel/complete/no-show) and delete.
 */
class BookingController extends BaseController
{
    /** Map of task name → target status. */
    private const STATUS_TASKS = [
        'confirm'  => 'confirmed',
        'cancel'   => 'cancelled',
        'complete' => 'completed',
        'noshow'   => 'no-show',
        'pending'  => 'pending',
    ];

    public function confirm()
    {
        $this->changeStatus('confirm');
    }

    /** Manual-confirmation flow: confirm AND email the customer (the plain "confirm" only changes the status). */
    public function confirmnotify()
    {
        $this->checkToken();
        $this->requireEdit();

        $ids = $this->cid();
        $id  = $ids[0] ?? 0;
        try {
            $r = $id > 0 ? $this->getModel('Booking')->confirmAndNotify($id) : ['status' => 'missing', 'mail' => false];
            if (($r['status'] ?? '') === 'ok' && ($r['mail'] ?? null) === 'off') {
                $this->setMessage(LabelHelper::text('COM_WEBGBOOKING_CONFIRMNOTIFY_OFF'), 'message');
            } elseif (($r['status'] ?? '') === 'ok' && ($r['mail'] ?? null) === 'none') {
                $this->setMessage(LabelHelper::text('COM_WEBGBOOKING_CONFIRMNOTIFY_NONE'), 'warning');
            } elseif (($r['status'] ?? '') === 'ok') {
                $this->setMessage(LabelHelper::text(!empty($r['mail']) ? 'COM_WEBGBOOKING_CONFIRMNOTIFY_OK' : 'COM_WEBGBOOKING_CONFIRMNOTIFY_MAILFAIL'), !empty($r['mail']) ? 'message' : 'warning');
            } elseif (($r['status'] ?? '') === 'already' || ($r['status'] ?? '') === 'missing') {
                $this->setMessage(Text::_('COM_WEBGBOOKING_CONFIRMNOTIFY_ALREADY'), 'warning');
            } elseif (($r['message'] ?? '') !== '') {
                $this->setMessage($r['message'], 'error');
            } else {
                $this->setMessage(Text::_('COM_WEBGBOOKING_CONFIRMNOTIFY_ERROR'), 'error');
            }
        } catch (\Throwable $e) {
            $this->setMessage(Text::_('COM_WEBGBOOKING_CONFIRMNOTIFY_ERROR'), 'error');
        }

        $this->setRedirect(Route::_('index.php?option=com_webgbooking&view=booking&id=' . (int) $id, false));
    }

    /** The data of who booked, or the notes (only what is sent is touched). */
    public function save()
    {
        $this->checkToken();
        $this->requireEdit();
        $post = $this->app->getInput()->post;
        $id   = $post->getInt('id', 0);
        $in   = array_filter((array) $post->get('booking', [], 'raw'), 'is_string');
        $r    = $this->getModel('Booking')->ask('adminEditBooking', static fn($e, $scope) => $e->adminEditBooking($id, $in, $scope, $post->getAlnum('mark', ''), $post->getInt('resend', 0) === 1));
        if (\in_array($r['status'] ?? '', ['invalid', 'limit'], true)) {
            Factory::getApplication()->setUserState('com_webgbooking.typed.' . $id, $in); // what was typed comes back with the message
        } elseif (($r['status'] ?? '') === 'changed' && trim((string) ($in['internal_notes'] ?? '')) !== '') {
            $r['message'] .= ' ' . Text::sprintf('COM_WEBGBOOKING_BK_TYPED', htmlspecialchars(mb_substr($in['internal_notes'], 0, 2000), ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8'));
        }
        $this->answer($r, 'SAVED', $id);
    }

    /** Another day, time or operator. */
    public function move()
    {
        $this->checkToken();
        $this->requireEdit();
        $post   = $this->app->getInput()->post;
        $id     = $post->getInt('id', 0);
        $notify = $post->getInt('notify', 0) === 1;
        $r      = $this->getModel('Booking')->ask('adminRescheduleBooking', static fn($e, $scope) => $e->adminRescheduleBooking($id, $post->getString('date', ''), $post->getString('time', ''), $notify, $scope, $post->getInt('operator', 0)));
        $this->answer($r, 'MOVED', $id);
    }

    /** JSON: the free times to move a booking to, or (with "service" instead of "id") for a new one. */
    public function slots()
    {
        $this->checkToken();
        $this->requireEdit();
        $post = $this->app->getInput()->post;
        if ($post->getInt('id', 0) === 0 && ($svc = $post->getString('service', '')) !== '') {
            $this->requireRight('core.create');
            [$svc, $way] = explode('|', mb_substr($svc, 0, 40), 2) + [1 => ''];   // "20" or "20|p:key of a place"
            $r = $this->getModel('Booking')->ask('adminNewSlots', static fn($e, $scope) => $e->adminNewSlots((int) $svc, $post->getString('from', ''), $post->getInt('days', 7), $scope, max(0, $post->getInt('operator', 0)), $way));
        } else {
            $r = $this->getModel('Booking')->ask('adminMoveSlots', static fn($e, $scope) => $e->adminMoveSlots($post->getInt('id', 0), $post->getString('from', ''), $post->getInt('days', 7), $scope, $post->getInt('operator', 0)));
        }
        $ok   = ($r['status'] ?? '') === 'ok';
        $this->json($ok ? ['ok' => true, 'days' => (object) $r['days']] : ['ok' => false, 'message' => ($r['message'] ?? '') ?: Text::_('COM_WEBGBOOKING_BK_ERR')]);
    }

    /** JSON: who is already known among the bookings the user may see, while a name, an email or a phone is typed. */
    public function people()
    {
        $this->checkToken();
        $db    = Factory::getContainer()->get(\Joomla\Database\DatabaseInterface::class);
        $scope = StaffScope::forView($db, Factory::getApplication()->getIdentity());
        $out   = [];
        if (StaffScope::any($scope)) {
            $limit = StaffScope::condition($scope, $db->quoteName('operator_id'), $db->quoteName('location_id'));
            foreach (People::search($db, $limit, mb_substr($this->app->getInput()->post->getString('q', ''), 0, 100), ['id', 'booking_date', 'booking_time', 'customer_name', 'customer_email', 'customer_phone'], 6, true) as $p) {
                $r     = $p['rows'][0];
                $out[] = [
                    'name' => (string) $r->customer_name, 'email' => (string) $r->customer_email, 'phone' => (string) $r->customer_phone, 'near' => $p['near'], 'born' => People::bornOf($db, $p['rows']),
                    'info' => Text::plural('COM_WEBGBOOKING_P_BOOKINGS', \count($p['rows'])) . ', ' . Text::sprintf('COM_WEBGBOOKING_P_LAST', preg_replace('/^(\d{4})-(\d\d)-(\d\d)$/', '$3-$2-$1', (string) $r->booking_date)),
                ];
            }
        }
        $this->json(['ok' => true, 'people' => $out]);
    }

    private function json(array $data): void
    {
        $app = Factory::getApplication();
        $app->setHeader('Content-Type', 'application/json; charset=utf-8', true);
        $app->setHeader('Cache-Control', 'no-store', true);
        $app->sendHeaders();
        echo json_encode($data, JSON_UNESCAPED_UNICODE | JSON_INVALID_UTF8_SUBSTITUTE);
        $app->close();
    }

    /** Back to the booking with what the engine answered; $done = SAVED or MOVED, and what became of the email if one was asked for. */
    private function answer(array $r, string $done, int $id): void
    {
        $s = (string) ($r['status'] ?? 'error');
        if ($s === 'forbidden') {
            throw new NotAllowed(Text::_('JERROR_ALERTNOAUTHOR'), 403);
        }
        match ($s) {
            'ok'    => $this->setMessage(LabelHelper::text('COM_WEBGBOOKING_BK_' . $done . (isset($r['mail']) ? ($r['mail'] ? '_MAIL' : '_MAILFAIL') : (isset($r['told']) ? '_NOTTOLD' : ''))), ($r['mail'] ?? $r['told'] ?? true) ? 'message' : 'warning'),
            'same'  => $this->setMessage(Text::_('COM_WEBGBOOKING_BK_SAME'), 'notice'),
            default => $this->setMessage(($r['message'] ?? '') ?: Text::_('COM_WEBGBOOKING_BK_ERR'), 'error'),
        };
        $this->setRedirect(Route::_('index.php?option=com_webgbooking&view=' . ($id > 0 && $s !== 'missing' ? 'booking&id=' . $id : 'bookings'), false));
    }

    public function cancel()
    {
        $this->changeStatus('cancel');
    }

    public function complete()
    {
        $this->changeStatus('complete');
    }

    public function noshow()
    {
        $this->changeStatus('noshow');
    }

    public function setpending()
    {
        $this->changeStatus('pending');
    }

    private function changeStatus(string $task): void
    {
        $this->checkToken();
        $this->requireEdit();

        $ids    = $this->cid();
        $status = self::STATUS_TASKS[$task] ?? '';

        try {
            $model = $this->getModel('Booking');
            $n     = $ids ? $model->setStatus($ids, $status, $this->app->getInput()->post->getInt('tell', 1) === 1) : 0;
            if ($n > 0) {
                $this->setMessage(Text::plural('COM_WEBGBOOKING_N_BOOKINGS_STATUS', $n, Text::_('COM_WEBGBOOKING_STATUS_' . strtoupper(str_replace('-', '', $status)))));
                if ($status === 'cancelled') {
                    $this->reportCancel($model->cancelReport);
                }
            } elseif ($status === 'cancelled' && $ids && ($model->cancelReport['already'] ?? 0) > 0) {
                $this->setMessage(Text::_('COM_WEBGBOOKING_ALREADY_CANCELLED'), 'notice');
            } else {
                $this->setMessage(Text::_('COM_WEBGBOOKING_NO_ROWS_SELECTED'), 'warning');
            }
        } catch (\Throwable $e) {
            $this->setMessage($e->getMessage(), 'error');
        }

        // from the page of the booking the user stays there
        $stay = \count($ids) === 1 && $this->app->getInput()->getInt('stay', 0) === 1;
        $this->setRedirect(Route::_('index.php?option=com_webgbooking&view=' . ($stay ? 'booking&id=' . $ids[0] : 'bookings'), false));
    }

    /** Tell the admin what the cancellation did besides changing the status. */
    private function reportCancel(array $r): void
    {
        $app = Factory::getApplication();

        if (empty($r['engine'])) {
            $app->enqueueMessage(Text::_('COM_WEBGBOOKING_CANCEL_NO_ENGINE'), 'warning');

            return;
        }
        if (($r['mail_ok'] ?? 0) > 0) {
            $app->enqueueMessage(Text::plural('COM_WEBGBOOKING_CANCEL_MAIL_SENT', (int) $r['mail_ok']), 'message');
        }
        if (($r['nomail'] ?? 0) > 0) {
            $app->enqueueMessage(LabelHelper::text('COM_WEBGBOOKING_CANCEL_NOMAIL'), 'warning');
        }
        if (($r['quiet'] ?? 0) > 0) {
            $app->enqueueMessage(LabelHelper::text('COM_WEBGBOOKING_CANCEL_QUIET'), 'message');
        }
        if (($r['google_ok'] ?? 0) > 0) {
            $app->enqueueMessage(Text::plural('COM_WEBGBOOKING_CANCEL_GOOGLE_DELETED', (int) $r['google_ok']), 'message');
        }
        if (($r['refund'] ?? 0) > 0) {
            $app->enqueueMessage(Text::plural('COM_WEBGBOOKING_CANCEL_REFUND_DUE', (int) $r['refund']), 'warning');
        }
        if (($r['mail_fail'] ?? 0) > 0) {
            $app->enqueueMessage(Text::plural('COM_WEBGBOOKING_CANCEL_MAIL_FAILED', (int) $r['mail_fail']), 'warning');
        }
        if (($r['google_fail'] ?? 0) > 0) {
            $app->enqueueMessage(Text::plural('COM_WEBGBOOKING_CANCEL_GOOGLE_FAILED', (int) $r['google_fail']), 'warning');
        }
    }

    public function delete()
    {
        $this->checkToken();
        $this->requireRight('core.delete');

        $ids = $this->cid();

        try {
            $model = $this->getModel('Booking');
            $n     = $ids ? $model->deleteItems($ids) : 0;
            if ($n > 0) {
                $this->setMessage(Text::plural('COM_WEBGBOOKING_N_BOOKINGS_DELETED', $n));
                $app = Factory::getApplication();
                if (($model->deleteReport['google_ok'] ?? 0) > 0) {
                    $app->enqueueMessage(Text::plural('COM_WEBGBOOKING_CANCEL_GOOGLE_DELETED', (int) $model->deleteReport['google_ok']), 'message');
                }
                if (($model->deleteReport['sheet'] ?? '') === 'queued') {
                    $app->enqueueMessage(Text::_('COM_WEBGBOOKING_DELETE_SHEET_QUEUED'), 'warning');
                }
                if (!($model->deleteReport['engine'] ?? true)) {
                    $app->enqueueMessage(Text::_('COM_WEBGBOOKING_DELETE_SHEET_MANUAL'), 'warning');
                }
                if (($model->deleteReport['google_fail'] ?? 0) > 0) {
                    $app->enqueueMessage(Text::plural('COM_WEBGBOOKING_CANCEL_GOOGLE_FAILED', (int) $model->deleteReport['google_fail']), 'warning');
                }
            } else {
                $this->setMessage(Text::_('COM_WEBGBOOKING_NO_ROWS_SELECTED'), 'warning');
            }
        } catch (\Throwable $e) {
            $this->setMessage($e->getMessage(), 'error');
        }

        $this->setRedirect(Route::_('index.php?option=com_webgbooking&view=bookings', false));
    }

    /** Selected row ids from the list checkboxes (cid[]) or a single id. */
    private function cid(): array
    {
        $input = $this->app->getInput();
        $cid   = (array) $input->get('cid', [], 'array');

        if (!$cid && $input->getInt('id', 0) > 0) {
            $cid = [$input->getInt('id', 0)];
        }

        return array_values(array_filter(array_map('intval', $cid), static fn($i) => $i > 0));
    }

    /** To confirm, cancel or change the state of a booking: the permission on the bookings of at least one operator (the model then acts on those only). */
    private function requireEdit(): void
    {
        $db = Factory::getContainer()->get(\Joomla\Database\DatabaseInterface::class);
        if (!StaffScope::any(StaffScope::forEdit($db, Factory::getApplication()->getIdentity()))) {
            throw new NotAllowed(Text::_('JERROR_ALERTNOAUTHOR'), 403);
        }
    }

    /** Enforce the admin permission for the action. */
    private function requireRight(string $action): void
    {
        if (!Factory::getApplication()->getIdentity()->authorise($action, 'com_webgbooking')) {
            throw new NotAllowed(Text::_('JERROR_ALERTNOAUTHOR'), 403);
        }
    }
}
