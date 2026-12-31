<?php

/**
 * @package     plg_system_webgbooking
 * @author      Marco Galassi (WebG)
 * @copyright   (C) 2026 Marco Galassi / WebG
 * @license     GNU General Public License version 2 or later
 *
 * - Registers the WebG Booking element into the YOOtheme Pro builder (singleton hook).
 * - Handles the booking submission via com_ajax (group=system, plugin=webgbooking):
 *   action=token returns a fresh CSRF token (cache-safe), action=book validates, stores
 *   and notifies. Verified against YOOtheme Pro 5.0.35 / Joomla 6.
 */

namespace WebG\Plugin\System\Webgbooking\Extension;

\defined('_JEXEC') or die;

use Joomla\CMS\Component\ComponentHelper;
use Joomla\CMS\Event\Menu\PreprocessMenuItemsEvent;
use Joomla\CMS\Factory;
use Joomla\CMS\Layout\FileLayout;
use Composer\CaBundle\CaBundle;
use Joomla\CMS\Version;
use Joomla\Http\Http as FrameworkHttp;
use Joomla\Http\HttpFactory;
use Joomla\CMS\Language\LanguageFactoryInterface;
use Joomla\CMS\Language\Text;
use Joomla\CMS\Mail\MailerFactoryInterface;
use Joomla\CMS\Plugin\CMSPlugin;
use Joomla\CMS\Session\Session;
use Joomla\CMS\Uri\Uri;
use Joomla\Database\DatabaseInterface;
use Joomla\Event\DispatcherInterface;
use Joomla\Event\Event;
use Joomla\Event\Priority;
use Joomla\Event\SubscriberInterface;
use WebG\Plugin\System\Webgbooking\Availability\Candidate;
use WebG\Plugin\System\Webgbooking\Availability\Planner;
use WebG\Plugin\System\Webgbooking\Booking\DirectPage;
use WebG\Plugin\System\Webgbooking\Booking\EventTypes;
use WebG\Plugin\System\Webgbooking\Booking\FooterText;
use WebG\Plugin\System\Webgbooking\Booking\SecretBox;
use WebG\Plugin\System\Webgbooking\Booking\Settings;
use WebG\Plugin\System\Webgbooking\Booking\WidgetConfig;
use WebG\Plugin\System\Webgbooking\Mail\EmailLayout;
use WebG\Plugin\System\Webgbooking\Mail\EmailTemplates;
use WebG\Plugin\System\Webgbooking\Mail\OperatorAgenda;
use WebG\Plugin\System\Webgbooking\Service\ActivityLog;
use WebG\Plugin\System\Webgbooking\Service\ChangePolicy;
use WebG\Plugin\System\Webgbooking\Service\SideMenu;
use WebG\Plugin\System\Webgbooking\Service\ElementKit;
use WebG\Plugin\System\Webgbooking\Service\Events;
use WebG\Plugin\System\Webgbooking\Service\GoogleCalendar;
use WebG\Plugin\System\Webgbooking\Service\IcalFeeds;
use WebG\Plugin\System\Webgbooking\Service\InPerson;
use WebG\Plugin\System\Webgbooking\Service\Labels;
use WebG\Plugin\System\Webgbooking\Service\Place;
use WebG\Plugin\System\Webgbooking\Service\StaffScope;

final class Webgbooking extends CMSPlugin implements SubscriberInterface
{
    use StaffBooking;
    use StaffDecision;
    use ExternalBooking;

    /** Cache-buster for the bundled front-end assets (wgb.css/js, UIkit). Bump when those change. */
    public const ASSET_VER = '0.40.0';

    protected $autoloadLanguage = true;

    /**
     * Since 0.36.0 the settings are the Options of the component. The plugin reads them through ONE place (Settings::merged):
     * the component's options on top of the plugin's own, so a key that was not copied yet is still found where it always was.
     */
    public function __construct(DispatcherInterface $dispatcher, array $config = [])
    {
        parent::__construct($dispatcher, $config);
        try {
            // keys the plugin still holds and the component lacks (a copy that did not happen) are copied now, once: the Options form then shows the real value
            Settings::heal(Factory::getContainer()->get(DatabaseInterface::class), $this->params);
            $this->params = Settings::merged($this->params);
        } catch (\Throwable $e) {
        }
    }

    public static function getSubscribedEvents(): array
    {
        return [
            'onAfterInitialise' => ['onAfterInitialise', Priority::LOW],
            'onAjaxWebgbooking' => 'onAjax',
            'onExtensionBeforeSave' => 'onExtensionBeforeSave',
            'onBeforeCompileHead' => 'onBeforeCompileHead',
            'onPreprocessMenuItems' => 'onMenuItems',
        ];
    }

    /** The side menu of the administrator: the screens of the packages, and the entry of the page on display. */
    public function onMenuItems(PreprocessMenuItemsEvent $event): void
    {
        $app = $this->getApplication();
        if (!$app->isClient('administrator') || $event->getArgument('context') !== 'com_menus.administrator.module'
            || !($app->getIdentity()?->authorise('core.manage', 'com_webgbooking') ?? false)) {
            return;
        }
        try {
            $this->rememberRoot();
            SideMenu::apply($event->getArgument('subject'), $app->getInput());
        } catch (\Throwable $e) {
            // the menu of the whole administration never breaks because of us
        }
    }

    public function onAfterInitialise(): void
    {
        // Direct booking address (/prenota/<slug>): answered here, before Joomla routes the request.
        $this->directRoute();

        if (!class_exists(\YOOtheme\Application::class)) {
            return;
        }

        $app = $this->getApplication();
        $option = $app->getInput()->getCmd('option', '');
        $editing = $app->isClient('administrator')
            && \in_array($option, ['com_ajax', 'com_templates', 'com_modules', 'com_content'], true);

        if (!$app->isClient('site') && !$editing) {
            return;
        }

        try {
            \YOOtheme\Application::getInstance()->load(__DIR__ . '/../../yootheme/bootstrap.php');
        } catch (\Throwable $e) {
            // best-effort
        }
    }

    /**
     * com_ajax endpoint. Outputs JSON and stops, so we control the response exactly.
     */
    public function onAjax(Event $event): void
    {
        $app    = $this->getApplication();
        $input  = $app->getInput();
        $action = $input->getCmd('action', 'book');

        // OAuth callback from Google (redirects to admin, not JSON).
        if ($action === 'oauth') {
            $this->oauthCallback($input->getString('code', ''), $input->getString('state', ''));
            return;
        }

        // Self-service management page + cancellation (HTML, authorised by the per-booking token).
        if ($action === 'manage') {
            $this->managePage($input->getString('token', ''));
            return;
        }
        if ($action === 'cancel') {
            $this->cancelBooking($input->getString('token', ''));
            return;
        }

        // A request confirmed or declined from the email of the staff (its own key: see StaffDecision).
        if ($action === 'decide') {
            $this->decidePage();
            return;
        }

        // The appointment as a calendar file, for who holds the link of the booking.
        if ($action === 'ics') {
            $this->icsFile($input->getString('token', ''));
            return;
        }

        // Stripe Checkout: return and cancel pages (HTML). The return page re-reads the session from Stripe.
        if ($action === 'payreturn') {
            $this->payReturn($input->getString('token', ''), $input->getString('session_id', ''));
            return;
        }
        if ($action === 'paycancel') {
            $this->payCancel($input->getString('token', ''));
            return;
        }

        $app->setHeader('Content-Type', 'application/json; charset=utf-8', true);
        $this->privacyHeaders($app);
        $app->sendHeaders();

        // Stripe webhook: signed by Stripe, no Joomla session/CSRF.
        if ($action === 'stripewebhook') {
            $this->stripeWebhook();
        }

        // Cache-safe CSRF: the widget fetches a fresh token right before submitting.
        if ($action === 'token') {
            $this->respond(['token' => Session::getFormToken()]);
        }

        // Event config of the element (duration / buffers), signed at render time. Missing or tampered
        // tokens (old cached pages) fall back to the plugin-wide defaults.
        $ev = $this->evFromToken((string) $input->getString('ev', ''));
        // how the customer wants to meet, when the event type also offers places: the days and hours are the ones of that place
        if (($way = $this->wayAsked($input)) !== '' && $action !== 'book') {
            $ev = InPerson::apply($ev, $way) ?? ['dead' => true] + $ev;
        }
        // A chosen operator only narrows the candidates of the service (planCands): a number that is not one of them gives no slot and no booking.
        $this->onlyOperator = max(0, (int) $input->getInt('operator', 0));
        // So does a chosen place: one that is not there, or is off, has no hours. The one signed with the event wins over the one asked for.
        $this->onlyLocation = (int) ($ev['lc'] ?? 0) ?: max(0, (int) $input->getInt('place', 0));

        // The page that moves an appointment asks for the times THAT appointment can go to: the key of the booking comes in the body, never in the address.
        if ($action === 'month' && ($token = (string) $input->post->getString('token', '')) !== '') {
            $this->monthOfBooking($token, $input->getCmd('from', ''), $input->getCmd('to', ''));
        }

        // Whole-month availability: the single source for selectable days + their slots.
        if ($action === 'month') {
            $this->monthSlots($input->getCmd('from', ''), $input->getCmd('to', ''), $ev);
        }

        // The first opening of the service, for the button that says it.
        if ($action === 'next') {
            $this->nextFree($ev);
        }

        // Single-day slots (widget fallback), computed server-side in the site timezone.
        if ($action === 'slots') {
            $this->availableSlots($input->getCmd('date', ''), $ev);
        }

        // Self-service reschedule: authorised by the booking's manage token (not the Joomla CSRF).
        if ($action === 'reschedule') {
            $this->rescheduleBooking($input);
        }

        if (!Session::checkToken('request')) {
            $this->respond(['ok' => false, 'message' => Text::_('PLG_SYSTEM_WEBGBOOKING_INVALID_TOKEN')]);
        }

        $this->handleBook($input);
    }

    /** The question of the form whose answer is missing (set by collectCustomFields). */
    private string $wrongAnswer = '';

    /** The operator the visitor chose (0 = "any operator"): read from the request once per call, checked by planCands() against the ones of the service. */
    private int $onlyOperator = 0;

    /** The place the visitor chose (0 = every place): only the hours that fall there are offered. The staff is never held to it. */
    private int $onlyLocation = 0;

    private function wayAsked($input): string
    {
        $way = (string) $input->getString('way', '');

        return preg_match('/^(meet|phone|p:[0-9a-f]{10})$/', $way) ? $way : '';
    }

    /** The Google Calendar client of the site, built on first use (googleCalendar()). */
    private ?GoogleCalendar $gcal = null;

    /** Create a booking (POST, CSRF-protected). Always answers with JSON and stops. */
    private function handleBook($input): void
    {
        $date    = $input->post->getString('date', '');
        $time    = $input->post->getString('time', '');
        $name    = mb_substr(trim($input->post->getString('name', '')), 0, 190);
        $email   = mb_substr(trim($input->post->getString('email', '')), 0, 190);
        $phone   = mb_substr(trim($input->post->getString('phone', '')), 0, 60);
        $notes   = mb_substr(trim((string) $input->post->get('notes', '', 'STRING')), 0, 2000);
        $privacy = (int) $input->post->getInt('privacy', 0);
        $guest   = trim($input->post->getString('guest', ''));
        $guest   = ($guest !== '' && Labels::guests() && filter_var($guest, FILTER_VALIDATE_EMAIL)) ? $guest : '';
        $custTz  = $this->cleanTz($input->post->getString('tz', ''));
        $shownTs = (int) $input->post->getInt('ts', 0);

        // Honeypot: bots fill the hidden field. Pretend success and drop the submission.
        if (trim((string) $input->post->getString('website', '')) !== '') {
            $this->respond(['ok' => true, 'message' => Text::_('PLG_SYSTEM_WEBGBOOKING_BOOK_OK')]);
        }

        // the page says which answer is wrong, next to it
        foreach (['name' => [$name === '', 'ERR_NAME'], 'email' => [!filter_var($email, FILTER_VALIDATE_EMAIL), $email === '' ? 'ERR_EMAIL' : 'ERR_EMAIL_BAD'], 'privacy' => [$privacy !== 1, 'ERR_PRIVACY']] as $field => [$wrong, $why]) {
            if ($wrong) {
                $this->respond(['ok' => false, 'field' => $field, 'message' => Text::_('PLG_SYSTEM_WEBGBOOKING_' . $why)]);
            }
        }
        if (
            !preg_match('/^\d{4}-\d{2}-\d{2}$/', $date) || !preg_match('/^\d{2}:\d{2}$/', $time)
        ) {
            $this->respond(['ok' => false, 'message' => Text::_('PLG_SYSTEM_WEBGBOOKING_BOOK_ERR')]);
        }

        if (!$this->instantMatches($date, $time, $shownTs)) {
            $this->respond(['ok' => false, 'message' => Text::_('PLG_SYSTEM_WEBGBOOKING_TIME_MISMATCH')]);
        }

        // Per-element ACTIONS + custom-field DEFINITIONS + EVENT TYPE (HMAC-verified: signed by the server
        // at render time, so the client cannot inject fields, turn "required" off or pick another duration).
        $actions = $this->verifyForm($input->post->getString('form', ''));
        if (!$actions) {
            // No valid signed config = not our widget (or a forged price/duration): refuse. Without this a
            // hand-made request could book a paid event as a free default one.
            $this->respond(['ok' => false, 'message' => Text::_('PLG_SYSTEM_WEBGBOOKING_INVALID_TOKEN')]);
        }
        // A SAVED EVENT TYPE (direct page, or an element that picked one): its questions, price, duration and place are read from
        // the database now, not taken from the page. A page rendered before the type was edited is told to reload; a type that
        // was unpublished or deleted books nothing.
        $actions = $this->applyEventType($actions);
        if ($actions === null) {
            $this->respond(['ok' => false, 'message' => Text::_('PLG_SYSTEM_WEBGBOOKING_ETYPE_GONE')]);
        }
        if (!empty($actions['_stale'])) {
            $this->respond(['ok' => false, 'message' => Text::_('PLG_SYSTEM_WEBGBOOKING_ETYPE_STALE')]);
        }
        $ev      = $this->resolveEvent((array) ($actions['event'] ?? []));
        // The newsletter tick counts only when the element really shows the box (signed in the config): the visitor
        // controls the POST field, never the consent rule. Tokens from before 0.34.1 carry no flag: tick ignored.
        $newsletter = !empty($actions['showNewsletter']) && $input->post->getInt('newsletter', 0) === 1;

        // Where the meeting happens: fixed by the element, or chosen by the customer.
        $ev  = InPerson::apply($ev, $this->wayAsked($input->post));
        $loc = $ev === null ? '' : $this->resolveLocation($ev['loc'], $input->post->getCmd('location', ''));
        if ($loc === '') {
            $this->respond(['ok' => false, 'message' => Text::_('PLG_SYSTEM_WEBGBOOKING_BOOK_ERR')]);
        }
        if ($loc === 'phone' && !self::phoneOk($phone)) {
            $this->respond(['ok' => false, 'field' => 'phone', 'message' => Text::_('PLG_SYSTEM_WEBGBOOKING_PHONE_REQUIRED')]);
        }

        try {
            $db = Factory::getContainer()->get(DatabaseInterface::class);

            $nowSql = Factory::getDate()->toSql();
            $hourAgo = Factory::getDate('-1 hour')->toSql();
            $ipHash = $this->clientIpHash($input);
            // Rows that never counted: unpaid holds that lapsed and expired ones (a visitor who abandoned Stripe
            // twice must not be locked out of booking).
            $live = '(' . $db->quoteName('status') . ' != ' . $db->quote('expired')
                . ' AND NOT (' . $db->quoteName('status') . ' = ' . $db->quote('awaiting_payment') . ' AND ' . $db->quoteName('hold_until') . ' < ' . $db->quote($nowSql) . '))';

            // Rate limit per email: at most 3 live bookings per hour.
            $recent = (int) $db->setQuery(
                $db->getQuery(true)->select('COUNT(*)')->from($db->quoteName('#__webgbooking_bookings'))
                    ->where($db->quoteName('customer_email') . ' = ' . $db->quote($email))
                    ->where($db->quoteName('created') . ' > ' . $db->quote($hourAgo))
                    ->where($live)
            )->loadResult();
            if ($recent >= 3) {
                $this->respond(['ok' => false, 'message' => Text::_('PLG_SYSTEM_WEBGBOOKING_TOO_MANY')]);
            }

            // Per IP (hashed with the site secret, the address itself is not stored): bookings per hour and open holds.
            if ($ipHash !== '') {
                $perIp = (int) $db->setQuery(
                    $db->getQuery(true)->select('COUNT(*)')->from($db->quoteName('#__webgbooking_bookings'))
                        ->where($db->quoteName('ip_hash') . ' = ' . $db->quote($ipHash))
                        ->where($db->quoteName('created') . ' > ' . $db->quote($hourAgo))
                        ->where($live)
                )->loadResult();
                if ($perIp >= max(1, (int) $this->params->get('limit_ip_hour', 15))) {
                    $this->respond(['ok' => false, 'message' => Text::_('PLG_SYSTEM_WEBGBOOKING_TOO_MANY')]);
                }
            }

            $customData = $this->collectCustomFields($actions['fields'] ?? [], $input);
            if ($customData === false) {
                $this->respond(['ok' => false, 'field' => $this->wrongAnswer, 'message' => Text::_('PLG_SYSTEM_WEBGBOOKING_ERR_ANSWER')]);
            }

            $vtz   = new \DateTimeZone($this->siteTz());
            $vnow  = (new \DateTime('now', $vtz))->getTimestamp();
            $vnext = (new \DateTime($date . ' 00:00:00', $vtz))->modify('+1 day')->format('Y-m-d');
            $cfg   = $this->slotConfig($ev);
            // who can take it (one operator = the single calendar of always), and what each of them has busy, fresh, BEFORE taking the lock
            $serviceId = (int) ($actions['etype'] ?? 0);
            $plan      = $this->planData($serviceId, $date, $vnext, $vtz, false);
            if ($plan === null) {
                $this->respond(['ok' => false, 'message' => Text::_('PLG_SYSTEM_WEBGBOOKING_CAL_UNAVAILABLE')]);
            }
            $cands = $plan['ops'];
            // "any operator": the ones that look free at this time, in the order of the service (first / round / least), at most three of them
            // are tried under their locks. One candidate is tried as it is (the single calendar of always).
            $tryList = $cands;
            if (\count($cands) > 1) {
                $tryList = array_values(array_filter($cands, fn($cand) => $this->candLooksFree($plan, $date, $time, $vtz, $vnow, $this->cfgFor($cfg, $cand), $cand)));
                $tryList = \array_slice($tryList, 0, 3);
            }

            $price  = (array) ($actions['price'] ?? []);
            if (!empty($price['invalid'])) {
                // The price field of this element could not be read (ambiguous amount, unsupported currency):
                // refuse instead of selling it for free.
                $this->alertStaff('price-invalid', Text::_('PLG_SYSTEM_WEBGBOOKING_ALERT_PRICE_SUBJECT'), Text::_('PLG_SYSTEM_WEBGBOOKING_ALERT_PRICE_BODY'), 24);
                $this->respond(['ok' => false, 'message' => Text::_('PLG_SYSTEM_WEBGBOOKING_PAY_UNAVAILABLE')]);
            }
            // The price is the one of the service (read from the database for a saved type, from the signed token for a hand-made element) unless the
            // operator who takes the booking has his own for this service: that one is applied below, once the operator is chosen. The key and the
            // limits are checked if ANY of them could be charged. Nothing about money ever comes from the request.
            $priced = (int) ($price['amt'] ?? 0) > 0 && \in_array(strtoupper((string) ($price['cur'] ?? 'EUR')), self::CURRENCIES, true);
            foreach ($tryList as $tc) {
                if ((int) ($tc['ov']['price']['amt'] ?? 0) > 0) {
                    $priced = true;
                }
            }
            $sk     = '';
            if ($priced) {
                $sk = $this->stripeSecretOpt('stripe_sk');
                if ($sk === '') {
                    // Paid event but Stripe is not configured: never take a booking we cannot charge for.
                    $this->respond(['ok' => false, 'message' => Text::_('PLG_SYSTEM_WEBGBOOKING_PAY_UNAVAILABLE')]);
                }
                // The key must belong to the configured mode (a live key with "test" selected, or the opposite, is a misconfiguration).
                $keyMode = preg_match('/^(sk|rk)_live_/', $sk) ? 'live' : (preg_match('/^(sk|rk)_test_/', $sk) ? 'test' : '');
                if ($keyMode === '' || $keyMode !== ($this->stripeLive() ? 'live' : 'test')) {
                    $this->wlog(Text::sprintf('PLG_SYSTEM_WEBGBOOKING_LOG_PAY_KEYMODE', $keyMode, ($this->stripeLive() ? 'live' : 'test')));
                    $this->alertStaff('key-mode', Text::_('PLG_SYSTEM_WEBGBOOKING_ALERT_KEYMODE_SUBJECT'), Text::_('PLG_SYSTEM_WEBGBOOKING_ALERT_KEYMODE_BODY'), 12);
                    $this->respond(['ok' => false, 'message' => Text::_('PLG_SYSTEM_WEBGBOOKING_PAY_UNAVAILABLE')]);
                }

                // Open holds are a scarce resource: per IP and globally.
                if ($ipHash !== '') {
                    $ipHolds = (int) $db->setQuery(
                        $db->getQuery(true)->select('COUNT(*)')->from($db->quoteName('#__webgbooking_bookings'))
                            ->where($db->quoteName('ip_hash') . ' = ' . $db->quote($ipHash))
                            ->where($db->quoteName('status') . ' = ' . $db->quote('awaiting_payment'))
                            ->where($db->quoteName('hold_until') . ' >= ' . $db->quote($nowSql))
                    )->loadResult();
                    if ($ipHolds >= max(1, (int) $this->params->get('max_holds_ip', 2))) {
                        $this->respond(['ok' => false, 'message' => Text::_('PLG_SYSTEM_WEBGBOOKING_TOO_MANY')]);
                    }
                }
                $allHolds = (int) $db->setQuery(
                    $db->getQuery(true)->select('COUNT(*)')->from($db->quoteName('#__webgbooking_bookings'))
                        ->where($db->quoteName('status') . ' = ' . $db->quote('awaiting_payment'))
                        ->where($db->quoteName('hold_until') . ' >= ' . $db->quote($nowSql))
                )->loadResult();
                if ($allHolds >= max(1, (int) $this->params->get('max_open_holds', 60))) {
                    $this->alertStaff('holds-cap', Text::_('PLG_SYSTEM_WEBGBOOKING_ALERT_HOLDS_SUBJECT'), Text::sprintf('PLG_SYSTEM_WEBGBOOKING_ALERT_HOLDS_BODY', $allHolds), 6);
                    $this->respond(['ok' => false, 'message' => Text::_('PLG_SYSTEM_WEBGBOOKING_TOO_MANY')]);
                }
            }

            $rem         = $this->reminderPlan((array) ($actions['reminder'] ?? []));
            // The scheduler can run from a CLI cron where Joomla does not know the public URL: keep the site
            // root with the plan so the "manage / cancel" link in a reminder is always the real one.
            $rem['root'] = Uri::root();
            $startTs = (new \DateTime($date . ' ' . $time . ':00', $vtz))->getTimestamp();

            // Re-validate the slot server-side and insert it under a lock per operator and day: working rules + Google busy
            // + every existing booking of that operator (with ITS duration and buffers) + insert are one atomic step, so two
            // visitors can never get the same (or an overlapping) slot (TOCTOU / double booking). Two operators do not wait for each other.
            // With several candidates ("any") the first one that is still free at that time is taken, at most three are tried.
            // A service that asks for a resource (a room, a chair) needs the operator AND a free resource: the locks of both are taken together,
            // sorted, so two bookings that want the same room (even with different operators) wait for each other and never for a ring of locks.
            $chosen    = null;
            $chosenRes = [];   // every resource of the booking, as candidates (the first one is written in bookings.resource_id)
            $locks     = [];
            foreach ($tryList as $ci => $cand) {
                $cfgC = $this->cfgFor($cfg, $cand);   // the duration and buffers of THIS operator for the service
                foreach ($this->resourceOptions($plan, $date, $time, $vtz, $vnow, $cfgC, $cand) as $resIds) {
                    $resList = [];
                    foreach ($resIds as $rid) {
                        if (isset($plan['res']['res:' . $rid])) {
                            $resList[] = $plan['res']['res:' . $rid];
                        }
                    }
                    if (\count($resList) !== \count($resIds)) {
                        continue;
                    }
                    // the locks of the operator and of ALL the resources, sorted
                    $names = $this->candLocks($db, $date, (int) $cand['id'], $resIds);
                    // the last (or only) candidate is waited for as long as always; one that is not the last only briefly, the next may be free
                    if (!Planner::acquire($db, $names, $ci === \count($tryList) - 1 ? Planner::LOCK_WAIT : 1)) {
                        continue;
                    }
                    try {
                        $free = $this->freeFor($date, $time, $vtz, $vnow, $cfgC, $cand, $resList, $plan['busy']);
                    } catch (\Throwable $e) {
                        Planner::release($db, $names);
                        throw $e;
                    }
                    if ($free) {
                        $chosen    = $cand;
                        $chosenRes = $resList;
                        $locks     = $names;
                        break 2;
                    }
                    Planner::release($db, $names);
                }
            }

            $row     = null;
            $taken   = false;
            $refusal = null;
            try {
                // what the chosen operator changes for the service: duration, buffers and price (the service's own values where he changes nothing)
                [$evC, $priceC, $priced, $refusal] = $this->pricingFor($ev, $price, $chosen, $sk);
                if ($chosen === null) {
                    $taken = true;
                } elseif ($refusal !== null) {
                    $row = null;
                } else {
                    $row = (object) [
                        'created'         => Factory::getDate()->toSql(),
                        'booking_date'    => $date,
                        'booking_time'    => $time,
                        'customer_name'   => $name,
                        'customer_email'  => $email,
                        'customer_phone'  => $phone,
                        'notes'           => $notes,
                        // Free bookings are confirmed at once; the element can keep the old "I confirm each one" flow.
                        'status'          => !empty($actions['manual']) ? 'pending' : 'confirmed',
                        'staff_to'        => $this->cleanRecipients((string) (($actions['staff'] ?? [])['to'] ?? '')),
                        // Where the element's webhook points (no secrets: the header profile is only a NAME), for the later events.
                        'hook_cfg'        => $this->hookCfgJson($actions),
                        // The element's customer-email settings, for what happens after creation (admin "confirm and tell the customer").
                        'cust_cfg'        => (string) json_encode([
                            'on'      => !isset(($actions['customer'] ?? [])['on']) || (bool) $actions['customer']['on'],
                            'subject' => (string) (($actions['customer'] ?? [])['subject'] ?? ''),
                            'body'    => (string) (($actions['customer'] ?? [])['body'] ?? ''),
                        ]),
                        'source_url'      => $this->sourceUrl($actions, $input),
                        'meeting_url'     => $loc !== 'meet' ? '' : trim((string) $this->params->get('meeting_url', '')),
                        'guest_email'     => $guest,
                        'customer_tz'     => $custTz !== '' ? $custTz : null,
                        'manage_token'    => bin2hex(random_bytes(16)),
                        'google_event_id' => '',
                        'custom_data'     => $customData,
                        'location'        => $loc,
                        'event_name'      => $ev['name'],
                        'reminder_cfg'    => (string) json_encode($rem),
                        'reminders_sent'  => (string) json_encode($this->pastOffsets($rem, $startTs, $vnow)),
                        'ip_hash'         => $ipHash,
                        'avail_cfg'       => (string) json_encode(array_filter(['ws' => $ev['ws'], 'we' => $ev['we'], 'wd' => $ev['wd'], 'nt' => $ev['nt'], 'wn' => $ev['wn'], 'at' => $ev['at'] ?? null, 'lc' => $this->onlyLocation ?: null], static fn($v) => $v !== null)),
                        // Kept until the effects are done (or the hold dies): lets a retry resume. Cleared after.
                        'pending_ctx'     => (string) json_encode([
                            'actions'    => $actions,
                            'newsletter' => $newsletter ? 1 : 0,
                            'redirect'   => (string) ($actions['redirect'] ?? ''),
                            'analytics'  => (string) ($actions['analytics'] ?? ''),
                        ]),
                    ];
                    $this->applyPricing($row, $evC, $priceC, $priced);
                    // who, where and when in absolute time (the columns of 0.37.0), always written together with the local date and time
                    if ((int) $chosen['id'] > 0 && Planner::hasColumn($db, 'operator_id')) {
                        $row->operator_id = (int) $chosen['id'];
                    }
                    $locId = $this->placeOf($db, $plan, $this->cfgFor($cfg, $chosen), (int) $chosen['id'], $chosenRes[0]['obj'] ?? null, $date, $time, $vtz);
                    if ($locId > 0 && Planner::hasColumn($db, 'location_id')) {
                        $row->location_id = $locId;
                    }
                    if ($chosenRes && Planner::hasColumn($db, 'resource_id')) {
                        $row->resource_id = (int) $chosenRes[0]['id'];
                    }
                    if ($serviceId > 0 && Planner::hasColumn($db, 'service_id')) {
                        $row->service_id = $serviceId;
                    }
                    if (Planner::hasColumn($db, 'origin')) {
                        $row->origin = 'web';
                    }
                    foreach (Planner::utcRange($db, $date, $time, $vtz, (int) $evC['dur']) as $col => $val) {
                        $row->$col = $val;
                    }
                    // what a package may not touch: the status, the money and the time taken are the server's (recomputed below for the operator it names)
                    $frozen = ['status', 'amount_cents', 'currency', 'payment_status', 'hold_until', 'duration_min', 'buffer_before', 'buffer_after', 'start_utc', 'end_utc', 'fx_state', 'fx_steps', 'fx_tries', 'base_status'];
                    $keep   = [];
                    foreach ($frozen as $k) {
                        $keep[$k] = $row->$k ?? null;
                    }
                    // the packages may refuse (message) or fill operator / location / resource of the new row
                    $refusal = Events::beforeBook($row, $date, $time);
                    foreach ($keep as $k => $v) {
                        if ($v === null) {
                            unset($row->$k);
                        } else {
                            $row->$k = $v;
                        }
                    }
                    if ($refusal !== null) {
                        $row = null;
                    } else {
                        // a package may have given the booking another operator or a resource: their locks too, before the INSERT
                        $opNew  = (int) ($row->operator_id ?? 0);
                        $resNew = (int) ($row->resource_id ?? 0);
                        $moved  = $opNew !== (int) $chosen['id'] || $resNew !== ($chosenRes ? (int) $chosenRes[0]['id'] : 0);
                        // the new operator must be one of the candidates of this service (their Google busy is read) and the resource one of the plan
                        $newCand = $chosen;
                        $newRes  = $chosenRes;
                        if ($moved) {
                            $newCand = null;
                            foreach ($cands as $c2) {
                                if ((int) $c2['id'] === $opNew) {
                                    $newCand = $c2;
                                    break;
                                }
                            }
                            // a package named another resource: it becomes the only one (it must be a resource of this service's plan)
                            $newRes = $resNew > 0 ? (isset($plan['res']['res:' . $resNew]) ? [$plan['res']['res:' . $resNew]] : null) : [];
                            if ($newCand !== null && $newRes !== null && $plan['spotted']) {
                                // with rooms on the shifts the room is the one of WHOEVER takes it: all that he needs is picked again, with the resource the package named in it
                                $named  = $resNew !== ($chosenRes ? (int) $chosenRes[0]['id'] : 0) ? $resNew : 0;
                                $cfgN   = $this->cfgFor($cfg, $newCand);
                                $newRes = null;
                                foreach ($this->resourceOptions($plan, $date, $time, $vtz, $vnow, $cfgN, $newCand, $named > 0 ? [$named] : []) as $set) {
                                    if ($named <= 0 || \in_array($named, $set, true)) {
                                        $newRes = array_map(static fn($i) => $plan['res']['res:' . $i], $set);
                                        break;
                                    }
                                }
                                if ($newRes !== null) {
                                    $row->resource_id = $newRes ? (int) $newRes[0]['id'] : null;
                                    if ((int) ($row->location_id ?? 0) === $locId && $locId > 0) {
                                        $row->location_id = $this->placeOf($db, $plan, $cfgN, $opNew, $newRes[0]['obj'] ?? null, $date, $time, $vtz);
                                    }
                                }
                            }
                        }
                        // the resources the booking really ends with: all the chosen ones, unless a package replaced the first
                        $newIds = $newRes ? array_map(static fn($r) => (int) $r['id'], $newRes) : [];
                        $more   = array_values(array_diff($this->candLocks($db, $date, $opNew, $newIds), $locks));
                        if ($newCand !== null && $newRes !== null && $moved) {
                            // the operator named by the package has his own duration, buffers and price for this service: the row is
                            // priced and timed again on HIM (an override that cannot be read refuses, never sells for free; a paid
                            // operator with no Stripe key refuses), and the time it takes is recomputed before his locks are checked
                            [$evC, $priceC, $priced, $refusal] = $this->pricingFor($ev, $price, $newCand, $sk);
                            if ($refusal === null) {
                                $this->applyPricing($row, $evC, $priceC, $priced);
                                foreach (Planner::utcRange($db, $date, $time, $vtz, (int) $evC['dur']) as $col => $val) {
                                    $row->$col = $val;
                                }
                            }
                        }
                        if ($refusal !== null) {
                            $row = null;
                        } elseif ($newCand === null || $newRes === null) {
                            $row   = null;
                            $taken = true;
                        } elseif ($more && !Planner::acquire($db, $more)) {
                            $row   = null;
                            $taken = true;
                        } else {
                            $locks = array_merge($locks, $more);
                            // under the locks of the new operator / resource: the time must still be free for them
                            if ($moved && !$this->freeFor($date, $time, $vtz, $vnow, $this->cfgOfRow($cfg, $row), $newCand, $newRes, $plan['busy'])) {
                                $row   = null;
                                $taken = true;
                            } else {
                                unset($row->base_status);
                                $db->insertObject('#__webgbooking_bookings', $row, 'id');
                                // every resource of the booking, written under the same locks (the link table; bookings.resource_id keeps the first)
                                Planner::linkResources($db, (int) $row->id, $newIds);
                            }
                        }
                    }
                }
            } finally {
                Planner::release($db, $locks);
            }

            if ($refusal !== null) {
                $this->respond(['ok' => false, 'message' => $refusal]);
            }

            if ($taken || $row === null) {
                $this->respond(['ok' => false, 'slot' => true, 'message' => Text::_('PLG_SYSTEM_WEBGBOOKING_SLOT_TAKEN')]);
            }

            if ($priced) {
                $session = $this->stripeCreateSession($row, $priceC, $sk);
                if ($session === null) {
                    // Could not open a payment: release the held slot at once.
                    $db->setQuery(
                        $db->getQuery(true)->update($db->quoteName('#__webgbooking_bookings'))
                            ->set($db->quoteName('pending_ctx') . ' = NULL')
                            ->set($db->quoteName('status') . ' = ' . $db->quote('expired'))
                            ->set($db->quoteName('payment_status') . ' = ' . $db->quote('expired'))
                            ->where($db->quoteName('id') . ' = ' . (int) $row->id)
                    )->execute();
                    // it never was a booking for the packages, but its row stays in the list: the log says why
                    ActivityLog::created($row, 'web');
                    $row->status = 'expired';
                    ActivityLog::status($row, 'web');
                    $this->respond(['ok' => false, 'message' => Text::_('PLG_SYSTEM_WEBGBOOKING_PAY_UNAVAILABLE')]);
                }
                // The slot stays held for exactly as long as Stripe accepts the payment (never a window where Stripe takes money for a freed slot).
                $upd = (object) ['id' => $row->id, 'stripe_session_id' => (string) $session['id']];
                if (!empty($session['expires_at']) && (int) $session['expires_at'] > time()) {
                    $upd->hold_until = Factory::getDate('@' . (int) $session['expires_at'])->toSql();
                }
                $db->updateObject('#__webgbooking_bookings', $upd, 'id');
                // What the return page needs after the stored config has been cleared (no personal data).
                $this->kvSet('ret:' . $session['id'], (string) json_encode(['redirect' => (string) ($actions['redirect'] ?? ''), 'analytics' => (string) ($actions['analytics'] ?? '')]));
                Events::afterBook($row, 'web');

                $this->respond(['ok' => true, 'redirect' => (string) $session['url'], 'message' => Text::_('PLG_SYSTEM_WEBGBOOKING_PAY_REDIRECTING')]);
            }

            // Free event: Google event (+ Meet link unless phone), emails, newsletter, webhook, Sheet.
            try {
                $this->completeBooking($row, $actions, $newsletter);
            } catch (\Throwable $e) {
                // Stored and flagged: the scheduled task retries the missing steps.
                $this->wlog(Text::sprintf('PLG_SYSTEM_WEBGBOOKING_LOG_FX_THREW', (int) $row->id));
                $db->setQuery($db->getQuery(true)->update($db->quoteName('#__webgbooking_bookings'))->set($db->quoteName('fx_state') . ' = ' . $db->quote('retry'))->where($db->quoteName('id') . ' = ' . (int) $row->id)->where($db->quoteName('fx_state') . ' != ' . $db->quote('done')))->execute();
            }
            Events::afterBook($row, 'web');

            $this->respond([
                'ok'      => true,
                'pending' => !empty($actions['manual']),
                'message' => Text::_('PLG_SYSTEM_WEBGBOOKING_BOOK_OK' . (['phone' => '_PHONE', 'place' => '_PLACE'][$loc] ?? '') . (empty($actions['manual']) ? '_CONFIRMED' : '')),
                'links'   => $this->afterLinks($this->bookingByTokenAny((string) $row->manage_token) ?: $row),
            ]);
        } catch (\Throwable $e) {
            $this->respond(['ok' => false, 'message' => Text::_('PLG_SYSTEM_WEBGBOOKING_BOOK_ERR')]);
        }
    }

    // ------------------------------------------------------------------------------------------------
    // Event type (duration / buffers / location), per element
    // ------------------------------------------------------------------------------------------------

    /** Sign the (small) event config so GET endpoints (month/slots) can trust it without the full form token. */
    public static function signEv(array $ev, string $secret, int $epoch = 1): string
    {
        $ev['v']   = $epoch;
        $ev['iat'] = time();
        $payload   = self::b64e((string) json_encode($ev));

        return $payload . '.' . hash_hmac('sha256', 'ev.' . $payload, $secret);
    }

    /** Verify a token made by signEv(). Returns the resolved event config (plugin defaults when invalid/missing). */
    private function evFromToken(string $token): array
    {
        try {
            if ($token !== '' && preg_match('/^[A-Za-z0-9+\/=]+\.[a-f0-9]{64}$/', $token)) {
                [$payload, $sig] = explode('.', $token, 2);
                $calc = hash_hmac('sha256', 'ev.' . $payload, (string) $this->getApplication()->get('secret'));
                if (hash_equals($calc, $sig)) {
                    $cfg = json_decode((string) self::b64d($payload), true);
                    if (\is_array($cfg) && $this->tokenFresh($cfg)) {
                        if (!empty($cfg['et'])) {
                            // A saved event type: availability follows its CURRENT definition (an edit applies at once);
                            // one that was unpublished or deleted offers nothing.
                            $row = EventTypes::get((int) $cfg['et']);
                            if (!$row) {
                                return ['dead' => true] + $this->resolveEvent([]);
                            }
                            $cfg = WidgetConfig::eventCfg(EventTypes::props($row)) + $cfg;
                        }

                        $ev = $this->resolveEvent($cfg);
                        if (!empty($cfg['et'])) {
                            $ev['svc'] = (int) $cfg['et']; // the service, for the operators who can take it (not part of the signed token)
                        }

                        return $ev;
                    }
                }
            }
        } catch (\Throwable $e) {
        }

        return $this->resolveEvent([]);
    }

    /**
     * Normalise an event config: element values win, empty/missing values fall back to the Options of the component.
     * Returns ['dur' => minutes, 'bb' => buffer before, 'ba' => buffer after, 'loc' => meet|phone|choice|place, 'name' => string].
     */
    private function resolveEvent(array $e): array
    {
        $has = static fn($k) => isset($e[$k]) && $e[$k] !== '' && $e[$k] !== null && is_numeric($e[$k]);

        $dur = $has('dur') && (int) $e['dur'] > 0 ? (int) $e['dur'] : (int) $this->params->get('slot_duration', 30);
        $bb  = $has('bb') ? (int) $e['bb'] : (int) $this->params->get('buffer_before', 0);
        $ba  = $has('ba') ? (int) $e['ba'] : (int) $this->params->get('buffer_after', 0);
        $loc = (string) ($e['loc'] ?? 'meet');

        // Availability overrides for this element (empty = the plugin-wide values)
        $ws = isset($e['ws']) && preg_match('/^\d{1,2}:\d{2}$/', (string) $e['ws']) ? (string) $e['ws'] : null;
        $we = isset($e['we']) && preg_match('/^\d{1,2}:\d{2}$/', (string) $e['we']) ? (string) $e['we'] : null;
        if ($ws !== null && $we !== null) {
            $m1 = array_map('intval', explode(':', $ws));
            $m2 = array_map('intval', explode(':', $we));
            if ($m1[0] * 60 + $m1[1] >= $m2[0] * 60 + $m2[1] || $m1[0] > 23 || $m2[0] > 24) {
                $ws = $we = null;
            }
        } else {
            $ws = $we = null;
        }
        $wd = null;
        if (isset($e['wd']) && \is_array($e['wd'])) {
            $wd = array_values(array_unique(array_filter(array_map('intval', $e['wd']), static fn($d) => $d >= 0 && $d <= 6)));
            $wd = $wd ?: null;
        }
        $nt = isset($e['nt']) && is_numeric($e['nt']) ? max(0, min(720, (int) $e['nt'])) : null;
        $wn = isset($e['wn']) && is_numeric($e['wn']) && (int) $e['wn'] > 0 ? max(1, min(365, (int) $e['wn'])) : null;

        return [
            'dur'  => max(5, min(480, $dur)),
            'bb'   => max(0, min(240, $bb)),
            'ba'   => max(0, min(240, $ba)),
            'loc'  => \in_array($loc, ['meet', 'phone', 'choice', 'place'], true) ? $loc : 'meet',
            'name' => mb_substr(trim(strip_tags((string) ($e['name'] ?? ''))), 0, 120),
            'ws'   => $ws,
            'we'   => $we,
            'wd'   => $wd,
            'nt'   => $nt,
            'wn'   => $wn,
            'pl'   => \is_array($e['pl'] ?? null) ? $e['pl'] : [],
        ] + (\is_array($e['at'] ?? null) ? ['at' => $e['at']] : []) // only a booking in person has it: its days and hours hold when it is moved too
          + ($has('lc') && (int) $e['lc'] > 0 ? ['lc' => (int) $e['lc']] : []); // the place the visitor chose, if he was asked: he moves the booking inside it
    }

    /** The concrete location of a booking: 'meet' | 'phone' | 'place' ('' when the customer choice is invalid). */
    private function resolveLocation(string $cfgLoc, string $posted): string
    {
        if ($cfgLoc === 'phone' || $cfgLoc === 'place') {
            return $cfgLoc;
        }
        if ($cfgLoc === 'choice') {
            $posted = strtolower($posted);

            return \in_array($posted, ['meet', 'phone'], true) ? $posted : 'meet';
        }

        return 'meet';
    }

    // ------------------------------------------------------------------------------------------------
    // Saved event types and the direct booking address (/prenota/<slug>)
    // ------------------------------------------------------------------------------------------------

    /**
     * A booking that names a saved event type: questions, price, duration, place and availability are the type's CURRENT
     * ones from the database. Returns null when the type is gone or unpublished; the array carries '_stale' when the page the
     * visitor is on was rendered with another definition (the price, a question or the duration changed in the meantime).
     * Tokens that name no type (a hand-configured element) come back untouched.
     */
    private function applyEventType(array $actions): ?array
    {
        $id = (int) ($actions['etype'] ?? 0);
        if ($id <= 0) {
            return $actions;
        }
        $row = EventTypes::get($id);
        if (!$row) {
            return null;
        }
        $p      = EventTypes::props($row);
        $fields = WidgetConfig::customDefs((string) $p['custom_fields']);
        $event  = WidgetConfig::eventCfg($p);
        [$price] = WidgetConfig::priceCfg($p);
        // what the visitor saw: the questions, the price, how long and where, the days and hours (the title alone is not a reason to reload)
        $wasEv = (array) ($actions['event'] ?? []);
        $nowEv = $event;
        unset($wasEv['name'], $nowEv['name']);
        $now    = json_decode((string) json_encode(['f' => $fields, 'e' => $nowEv, 'p' => $price]), true);
        $was    = json_decode((string) json_encode(['f' => $actions['fields'] ?? [], 'e' => $wasEv, 'p' => $actions['price'] ?? []]), true);
        if ($now !== $was) {
            $actions['_stale'] = true;
        }
        $actions['fields'] = $fields;
        $actions['event']  = $event;
        $actions['price']  = $price;
        if (($actions['src'] ?? '') === 'page') {
            // the direct page also takes the page settings of the type (who is told, where the visitor goes next, confirmation by hand, the boxes shown)
            $actions['manual']         = !empty($row->confirm_manual);
            $actions['redirect']       = WidgetConfig::redirectUrl((string) ($row->redirect_url ?? ''));
            $actions['showNewsletter'] = !empty($row->show_newsletter);
            $actions['staff']['to']    = (string) ($row->staff_to ?? '');
        }

        return $actions;
    }

    /** Where a booking came from: the direct page of the type (the "choose again" buttons of the payment pages lead back to it), else the page the visitor was on. */
    private function sourceUrl(array $actions, $input): string
    {
        if (($actions['src'] ?? '') === 'page' && !empty($actions['etype'])) {
            $row = EventTypes::get((int) $actions['etype']);
            if ($row) {
                return substr(EventTypes::publicUrl((string) $row->slug, (string) $this->params->get('direct_path', '')), 0, 255);
            }
        }

        return substr((string) $input->server->getString('HTTP_REFERER', ''), 0, 255);
    }

    /** Is there a Joomla menu item on this path? Then the site's own page wins over the direct booking address. */
    private function menuTaken(string $path): bool
    {
        try {
            $db = Factory::getContainer()->get(DatabaseInterface::class);

            return (int) $db->setQuery(
                $db->getQuery(true)->select('COUNT(*)')->from($db->quoteName('#__menu'))
                    ->where($db->quoteName('path') . ' = ' . $db->quote($path))
                    ->where($db->quoteName('published') . ' = 1')->where($db->quoteName('client_id') . ' = 0')
            )->loadResult() > 0;
        } catch (\Throwable $e) {
            return true; // when in doubt, do not take over a page of the site
        }
    }

    /**
     * Answers /prenota/<slug> (and /prenota, the index) before Joomla routes the request: no menu item, no router rule, works
     * with or without URL rewriting and with a language prefix. Only a GET on a slug that exists is answered here; anything else
     * (an unknown slug, a menu item of the site on that path, a POST) is left to Joomla.
     */
    private function directRoute(): void
    {
        try {
            $app = $this->getApplication();
            if (!$app->isClient('site')) {
                return;
            }
            $server = $app->getInput()->server;
            if (!\in_array(strtoupper((string) $server->getString('REQUEST_METHOD', 'GET')), ['GET', 'HEAD'], true)) {
                return;
            }
            $uri  = (string) $server->getString('REQUEST_URI', '');
            $path = (string) parse_url($uri, PHP_URL_PATH); // a slug is letters, digits and hyphens: nothing to decode
            $base = Uri::base(true);
            if ($base !== '' && strncmp($path, $base, \strlen($base)) === 0) {
                $path = substr($path, \strlen($base));
            }
            $path = trim($path, '/');
            if (strncmp($path, 'index.php', 9) === 0) {
                $path = trim(substr($path, 9), '/');
            }
            $seg = EventTypes::pathBase((string) $this->params->get('direct_path', ''));
            if (!preg_match('#^((?:[a-z]{2}(?:-[a-z]{2})?/)?' . preg_quote($seg, '#') . ')(?:/([A-Za-z0-9-]{2,120}))?(?:/([A-Za-z0-9-]{2,120}))?(?:/([A-Za-z0-9-]{2,120}))?/?$#i', $path, $m)) {
                return;
            }
            $slug = strtolower((string) ($m[2] ?? ''));
            if ($slug === '') {
                if ((int) $this->params->get('direct_index', 1) !== 1 || $this->menuTaken(strtolower($m[1])) || $this->menuTaken($seg)) {
                    return;
                }
                $this->directIndex();

                return;
            }
            if ($this->menuTaken(strtolower($m[1] . '/' . $slug))) {
                return;
            }
            $second = strtolower((string) ($m[3] ?? ''));
            $third  = strtolower((string) ($m[4] ?? ''));
            $row    = EventTypes::bySlug($slug);
            if ($row) {
                // the links of always: a service wins over a place with the same address
                if ($third === '') {
                    $this->directEvent($row, $second);
                }

                return;
            }
            // /prenota/<place>, /prenota/<place>/<service>, /prenota/<place>/<service>/<operator>: a site with one place has no such pages
            if (!Planner::severalPlaces(Factory::getContainer()->get(DatabaseInterface::class))) {
                return;
            }
            if ($second === '') {
                if ((int) $this->params->get('direct_index', 1) === 1 && ($items = $this->placeServices($slug))) {
                    $this->directIndex($slug, $items);
                }

                return;
            }
            $row = EventTypes::bySlug($second);
            if ($row && WidgetConfig::placeId($row, $slug) > 0 && !$this->menuTaken(strtolower($m[1] . '/' . $slug . '/' . $second))) {
                $this->directEvent($row, $third, $slug);
            }
        } catch (\Throwable $e) {
            // never break the site for this
        }
    }

    /** Entry point of the component's site view (index.php?option=com_webgbooking&view=book&event=<slug>), the address that works even without friendly URLs. */
    public function renderDirectPage(string $slug): void
    {
        $slug  = strtolower(trim($slug));
        $place = strtolower(trim((string) $this->getApplication()->getInput()->getString('place', '')));
        if ($slug === '' && $place !== '') {
            if ((int) $this->params->get('direct_index', 1) === 1 && ($items = $this->placeServices($place))) {
                $this->directIndex($place, $items);
            }
            $this->directNotFound();
        }
        if ($slug === '') {
            if ((int) $this->params->get('direct_index', 1) === 1) {
                $this->directIndex();
            }
            $this->directNotFound();
        }
        $row = EventTypes::bySlug($slug);
        if (!$row) {
            $this->directNotFound();
        }
        $this->directEvent($row, strtolower(trim((string) $this->getApplication()->getInput()->getString('operator', ''))), $place);
    }

    /** The public services held at the place with this slug (none = there is no page of that place). @return list<object> */
    private function placeServices(string $place): array
    {
        return array_values(array_filter(EventTypes::listed(), static fn(object $r): bool => WidgetConfig::placeId($r, $place) > 0));
    }

    private function directBase(): array
    {
        return [
            'brand' => $this->mailBrand(),
            'lang'  => $this->getApplication()->getLanguage()->getTag(),
            'asset' => Uri::root(true) . '/plugins/system/webgbooking/yootheme/elements/booking/assets',
            'ver'   => self::ASSET_VER,
        ];
    }

    private function directLabels(): array
    {
        // the words of the sector (Labels) fill the placeholders, if any: with the generic preset nothing changes
        return array_map([Labels::class, 'fill'], [
            'minutes'     => Text::_('PLG_SYSTEM_WEBGBOOKING_MINUTES'),
            'meet'        => Text::_('PLG_SYSTEM_WEBGBOOKING_LOC_MEET'),
            'phone'       => Text::_('PLG_SYSTEM_WEBGBOOKING_LOC_PHONE'),
            'place'       => Place::label(),
            'choice'      => Text::_('PLG_SYSTEM_WEBGBOOKING_DIRECT_CHOICE'),
            'intro'       => Text::_('PLG_SYSTEM_WEBGBOOKING_DIRECT_WIDGET'),
            'book'        => Text::_('PLG_SYSTEM_WEBGBOOKING_DIRECT_BOOK'),
            'index_title' => Text::_('PLG_SYSTEM_WEBGBOOKING_DIRECT_INDEX_TITLE'),
            'index_intro' => Text::_('PLG_SYSTEM_WEBGBOOKING_DIRECT_INDEX_INTRO'),
            'index_empty' => Text::_('PLG_SYSTEM_WEBGBOOKING_DIRECT_INDEX_EMPTY'),
            'nf_title'    => Text::_('PLG_SYSTEM_WEBGBOOKING_DIRECT_NF_TITLE'),
            'nf_text'     => Text::_('PLG_SYSTEM_WEBGBOOKING_DIRECT_NF_TEXT'),
        ]);
    }

    /** $operatorSlug: the link /prenota/<service>/<operator>; an operator who does not take this service is a page not found, never another operator. The same for a place. */
    private function directEvent(object $row, string $operatorSlug = '', string $placeSlug = ''): void
    {
        $opts = ['etype' => (int) $row->id, 'page' => true];
        if ($operatorSlug !== '') {
            $oid = Planner::operatorIdBySlug(Factory::getContainer()->get(DatabaseInterface::class), (int) $row->id, $operatorSlug);
            if ($oid <= 0) {
                $this->directNotFound();
            }
            $opts['operator'] = $oid;
        }
        $labels = $this->directLabels();
        if ($placeSlug !== '') {
            $opts['place'] = WidgetConfig::placeId($row, $placeSlug, (int) ($opts['operator'] ?? 0));
            if ($opts['place'] <= 0) {
                $this->directNotFound();
            }
            $labels['place'] = Place::label($opts['place']);
        }
        $w = WidgetConfig::build(EventTypes::pageProps($row), $opts);
        $this->sendDirect(DirectPage::event($this->directBase() + [
            'title'       => (string) $row->title,
            'description' => (string) ($row->description ?? ''),
            'duration'    => (int) $w['cfg']['duration'],
            'location'    => (string) $w['cfg']['location'],
            'ways'        => (array) ($w['cfg']['ways'] ?? []),
            'price'       => !empty($w['cfg']['price']) ? (string) $w['cfg']['price']['text'] : '',
            'w'           => $w,
            'labels'      => $labels,
        ]));
    }

    /** The list of the public services; with a place, the ones held there ($rows), whose links keep it. */
    private function directIndex(string $place = '', ?array $rows = null): void
    {
        $items = [];
        $title = '';
        foreach ($rows ?? EventTypes::listed() as $row) {
            $pid = $place !== '' ? WidgetConfig::placeId($row, $place) : 0;
            $w   = WidgetConfig::build(EventTypes::pageProps($row), ['etype' => (int) $row->id, 'page' => true] + ($pid > 0 ? ['place' => $pid] : []));
            $title = $pid > 0 ? (string) ($w['cfg']['places'][0]['title'] ?? '') : '';
            $items[] = [
                'title'       => (string) $row->title,
                'description' => (string) ($row->description ?? ''),
                'duration'    => (int) $w['cfg']['duration'],
                'price'       => !empty($w['cfg']['price']) ? (string) $w['cfg']['price']['text'] : '',
                'url'         => ElementKit::url((string) $row->slug, '', $place),
            ];
        }
        $labels = $this->directLabels();
        if ($title !== '') {
            $labels['index_title'] .= ' - ' . $title;
        }
        $this->sendDirect(DirectPage::index($this->directBase() + ['items' => $items, 'labels' => $labels]));
    }

    private function directNotFound(): void
    {
        $index = (int) $this->params->get('direct_index', 1) === 1 ? EventTypes::publicUrl('', (string) $this->params->get('direct_path', '')) : '';
        $this->sendDirect(DirectPage::notFound($this->directBase() + ['labels' => $this->directLabels(), 'index_url' => $index]), 404);
    }

    /** Send a direct page: never cached (the form token inside is fresh), never indexed, no referrer (a secret address must not travel to Stripe). */
    private function sendDirect(string $html, int $status = 200): void
    {
        $app = $this->getApplication();
        $app->setHeader('Content-Type', 'text/html; charset=utf-8', true);
        $this->privacyHeaders($app);
        $app->setHeader('status', (string) $status, true);
        $app->sendHeaders();
        echo $html;
        $app->close();
    }

    /** A usable phone number to be called: only phone characters, at least 6 digits. */
    public static function phoneOk(string $phone): bool
    {
        return (bool) preg_match('/^[+()\d\s.\-\/]{6,60}$/', $phone) && preg_match_all('/\d/', $phone) >= 6;
    }

    /**
     * Parse "24h, 1h, 30m, 2d" (bare number = hours) into a sorted list of minutes, largest first.
     * At most 6 entries, each between 5 minutes and 14 days.
     */
    public static function parseTimes(string $text): array
    {
        $out = [];
        foreach (preg_split('/[,;\s]+/', strtolower(trim($text))) ?: [] as $tok) {
            if (!preg_match('/^(\d{1,4})\s*(d|h|m|min|g|o)?$/', $tok, $m)) {
                continue;
            }
            $n    = (int) $m[1];
            $unit = $m[2] ?? 'h';
            $min  = $n * ($unit === 'd' || $unit === 'g' ? 1440 : ($unit === 'm' || $unit === 'min' ? 1 : 60));
            if ($min >= 5 && $min <= 20160) {
                $out[$min] = $min;
            }
        }
        rsort($out);

        return \array_slice(array_values($out), 0, 6);
    }

    /**
     * Reminder plan stored with the booking (element override > Options of the component > defaults).
     * ['on' => bool, 'times' => [minutes...], 'subject' => string, 'body' => string]
     */
    private function reminderPlan(array $r): array
    {
        // The plugin master switch is checked when the reminders are SENT, so re-enabling it later also covers
        // bookings made while it was off; here only the element's own on/off is stored.
        $on     = !isset($r['on']) || (bool) $r['on'];
        $times  = [];
        foreach ((array) ($r['times'] ?? []) as $x) {
            if (is_numeric($x) && (int) $x >= 5 && (int) $x <= 20160) {
                $times[] = (int) $x;
            }
        }
        if (!$times) {
            $times = self::parseTimes((string) $this->params->get('reminder_times', '24h, 1h')) ?: [1440, 60];
        }
        $times = array_values(array_unique($times));
        rsort($times);

        return [
            'on'      => $on,
            'times'   => \array_slice(array_values($times), 0, 6),
            'subject' => (string) ($r['subject'] ?? ''),
            'body'    => (string) ($r['body'] ?? ''),
        ];
    }

    /** Reminder offsets (minutes) whose send time is already behind us when the booking is made or moved. */
    private function pastOffsets(array $plan, int $startTs, int $now): array
    {
        $out = [];
        foreach ((array) ($plan['times'] ?? []) as $m) {
            if ($startTs - ((int) $m) * 60 <= $now) {
                $out[] = (int) $m;
            }
        }

        return $out;
    }

    // ------------------------------------------------------------------------------------------------
    // Per-day booking lock (closes the check-then-insert race) + existing-booking availability
    // ------------------------------------------------------------------------------------------------

    private function lockName($db, string $date): string
    {
        return 'wgb:' . substr(md5((string) $this->getApplication()->get('db') . '|' . $db->getPrefix() . '|' . $date), 0, 24);
    }

    /**
     * Who can take a booking of this service, in the order they are tried: the candidates of the planner. One operator (every site
     * that has not configured more) gives the single candidate "site", exactly the calendar of before.
     *
     * @return  list<array{id:int,key:string,cal:?array}>
     */
    private function planCands(int $serviceId, string $date = ''): array
    {
        try {
            $db    = Factory::getContainer()->get(DatabaseInterface::class);
            $cands = Planner::candidates(Planner::operators($db, $serviceId));
            if (\count($cands) > 1 && $serviceId > 0) {
                $row   = EventTypes::get($serviceId);
                $cands = Planner::order($db, $cands, (string) ($row->any_mode ?? 'first'), $date);
            }
            if ($this->onlyOperator > 0) {
                // the operator of the request must be one who takes this service: otherwise nobody (never the first free one instead)
                $cands = array_values(array_filter($cands, fn($c) => (int) $c['id'] === $this->onlyOperator));
            }

            return $cands;
        } catch (\Throwable $e) {
            return [['id' => 0, 'key' => 'site', 'cal' => null]];
        }
    }

    /** The candidate of a stored booking (its operator, a booking from before the migration is the default operator's). */
    private function candOfRow($db, object $row): array
    {
        $id = Planner::operatorOfRow($db, $row);
        foreach (Planner::candidates(Planner::operators($db, (int) ($row->service_id ?? 0))) as $c) {
            if ((int) $c['id'] === $id) {
                return $c;
            }
        }

        return Planner::candidateOfId($db, $id);
    }

    /** Names of the locks a booking of this operator (and resource) needs on this day, sorted. */
    private function candLocks($db, string $date, int $operatorId, int|array $resourceId = 0): array
    {
        return Planner::lockNames((string) $this->getApplication()->get('db') . '|' . $db->getPrefix(), $date, $operatorId, $resourceId);
    }

    /**
     * What each candidate (operator or resource) has busy in Google, by candidate key: ONE freeBusy call with the calendars of all of them
     * (a candidate with no calendar of its own reads those of the Google row; a resource with no calendar reads none), then split by
     * calendar. null = a calendar could not be read: nobody is offered (fail closed).
     *
     * @return  array<string,array>|null
     */
    private function candBusy(array $cands, string $from, string $toExclusive, \DateTimeZone $tz, bool $cache): ?array
    {
        $by = $this->googleCandBusy($cands, $from, $toExclusive, $tz, $cache);
        if ($by === null) {
            return null;
        }
        // the calendars connected with a link (0.40.0): the ones of everybody and the ones of each operator, never of a resource
        $ops = [];
        foreach ($cands as $c) {
            if (strncmp((string) $c['key'], 'res:', 4) !== 0) {
                $ops[(string) $c['key']] = (int) $c['id'];
            }
        }
        if (!$ops) {
            return $by;
        }
        $late  = [];
        $links = $this->icalFeeds()->busy(array_values(array_unique($ops)), $cache, $late);
        $this->icalLate($late);
        if (!array_filter($links, '\is_array')) {
            return null;                                     // nobody whose calendar can be read
        }
        $a = (new \DateTime($from . ' 00:00:00', $tz))->getTimestamp() - 86400;
        $b = (new \DateTime($toExclusive . ' 00:00:00', $tz))->getTimestamp() + 86400;
        foreach ($ops as $key => $id) {
            foreach ($links[$id] ?? [[0, PHP_INT_MAX]] as $x) {    // not readable for too long: always busy, the others go on
                if ($x[1] > $a && $x[0] < $b) {
                    $by[$key][] = [(int) $x[0], (int) $x[1]];
                }
            }
        }

        return $by;
    }

    private ?IcalFeeds $icalFeeds = null;

    /** The calendars connected with a link. Public: the panel connects, reads and removes them through here. */
    public function icalFeeds(): IcalFeeds
    {
        return $this->icalFeeds ??= new IcalFeeds(
            Factory::getContainer()->get(DatabaseInterface::class),
            fn(#[\SensitiveParameter] string $url): string => $this->icalFetch($url),
            fn(string $stored): string => $this->dec($stored),
            fn(): callable => $this->ownUid(),
            new \DateTimeZone($this->siteTz())
        );
    }

    /**
     * Download a calendar. Same guard as the webhooks: every address of the host must be public, the connection goes to the address that was
     * checked, and each redirect (three at most) is checked again from the start. Only https. Never the address in an error: it is a key.
     */
    private function icalFetch(#[\SensitiveParameter] string $url): string
    {
        $test = (string) $this->params->get('webhook_allow_private', '') === '1';      // test kit only
        for ($hop = 0; $hop < 4; $hop++) {
            if (!preg_match($test ? '~^https?://~i' : '~^https://~i', $url)) {
                throw new \UnexpectedValueException('nothttps');
            }
            $pin = $this->safeTarget($url);
            if ($pin === null) {
                $host = trim((string) parse_url($url, PHP_URL_HOST), '[]');
                throw new \UnexpectedValueException(!filter_var($host, FILTER_VALIDATE_IP) && @gethostbynamel($host) === false ? 'nohost' : 'blocked');
            }
            $big  = false;
            $http = $this->pinnedHttp($pin, [
                CURLOPT_NOPROGRESS       => false,
                CURLOPT_PROGRESSFUNCTION => static function ($ch, $total, $now) use (&$big) {
                    return ($big = $big || $total > IcalFeeds::MAX_BYTES || $now > IcalFeeds::MAX_BYTES) ? 1 : 0;
                },
            ]);
            if ($http === null) {
                throw new \UnexpectedValueException('nocurl');
            }
            try {
                $r = $http->get($url, ['Accept' => 'text/calendar, */*;q=0.5'], 8);
            } catch (\Throwable $e) {
                throw new \UnexpectedValueException($big ? 'toobig' : 'down');
            }
            $code = (int) $r->getStatusCode();
            if (\in_array($code, [301, 302, 303, 307, 308], true)) {
                $to = trim((string) $r->getHeaderLine('Location'));
                if ($to !== '' && $to[0] === '/' && strncmp($to, '//', 2) !== 0) {
                    $to = preg_replace('~^(https?://[^/?#]+).*$~is', '$1', $url) . $to;
                }
                $url = $to;
                continue;
            }
            if ($code === 200) {
                return (string) $r->getBody();
            }
            throw new \UnexpectedValueException(\in_array($code, [401, 403, 404, 410], true) ? 'refused' : 'down');
        }
        throw new \UnexpectedValueException('down');
    }

    /**
     * Is an appointment found in a connected calendar one of the bookings of this site (the .ics of the emails, or the Google event of the
     * booking)? Those already block their time here; read back from the calendar they would keep blocking it after a cancellation.
     * Only at the very time of the booking: one that was moved by hand in the calendar blocks the time where it is now.
     */
    private function ownUid(): callable
    {
        $db     = Factory::getContainer()->get(DatabaseInterface::class);
        $secret = (string) $this->getApplication()->get('secret');
        $tz     = new \DateTimeZone($this->siteTz());
        $cols   = $db->quoteName(['id', 'booking_date', 'booking_time', 'duration_min', 'manage_token', 'google_event_id']);
        $table  = $db->quoteName('#__webgbooking_bookings');
        $same   = static function (?object $r, int $from, int $to) use ($tz): bool {
            try {
                $at = $r ? (new \DateTime($r->booking_date . ' ' . substr((string) $r->booking_time, 0, 5), $tz))->getTimestamp() : 0;
            } catch (\Throwable $e) {
                return false;
            }

            return $at === $from && $r !== null && $to <= $at + 60 * max(1, (int) $r->duration_min);
        };
        $google = $db->setQuery(
            $db->getQuery(true)->select($cols)->from($table)->where($db->quoteName('google_event_id') . ' <> ' . $db->quote(''))
                ->where($db->quoteName('booking_date') . ' >= ' . $db->quote(gmdate('Y-m-d', time() - 3 * 86400)))
        )->loadObjectList('google_event_id') ?: [];

        return static function (string $uid, int $from, int $to) use ($db, $secret, $google, $cols, $table, $same): bool {
            if (preg_match('/^wgb-(\d{1,10})-([0-9A-Za-z]{16,128})@/', $uid, $m)) {
                $r = $db->setQuery($db->getQuery(true)->select($cols)->from($table)->where($db->quoteName('id') . ' = ' . (int) $m[1]))->loadObject();

                return $r && $same($r, $from, $to) && (hash_equals(substr(hash_hmac('sha256', 'uid|' . $m[1], $secret), 0, 20), $m[2])
                    || ((string) $r->manage_token !== '' && hash_equals((string) $r->manage_token, $m[2])));        // a booking made before 0.33.0
            }

            return $same($google[(string) preg_replace('/@google\.com$/', '', $uid)] ?? null, $from, $to);
        };
    }

    /** Calendars that did not answer: one line in the log, and one email to the staff when it lasts (at most one a day; every six hours when the bookings stop). */
    private function icalLate(array $late): void
    {
        foreach ($late as $f) {
            $why = (string) $f->error;
            $log = 'alert:icallog:' . (int) $f->id;
            $say = time() - (int) $this->kvGet($log) > 3600;   // one line an hour, not one for each visitor
            if ($say && (!IcalFeeds::usable($f) || time() - (int) $f->failing > 3600)) {
                $this->kvSet($log, (string) time());
                $this->wlog(Text::sprintf('PLG_SYSTEM_WEBGBOOKING_LOG_ICAL', (int) $f->id, $why));
            }
            if (!IcalFeeds::usable($f)) {
                $this->alertStaff('icalstop:' . (int) $f->id, Text::_('PLG_SYSTEM_WEBGBOOKING_ALERT_ICALSTOP_SUBJECT'), Text::sprintf('PLG_SYSTEM_WEBGBOOKING_ALERT_ICALSTOP_BODY', (string) $f->title), 6);
            } elseif (time() - (int) $f->failing > 3600) {
                $this->alertStaff('ical:' . (int) $f->id, Text::_('PLG_SYSTEM_WEBGBOOKING_ALERT_ICAL_SUBJECT'), Text::sprintf('PLG_SYSTEM_WEBGBOOKING_ALERT_ICAL_BODY', (string) $f->title), 24);
            }
        }
    }

    /** From the scheduled task: keep the readings of the connected calendars fresh. */
    public function refreshIcal(): array
    {
        $late = [];
        $r    = $this->icalFeeds()->refreshAll($late);
        $this->icalLate($late);

        return $r;
    }

    /** What the candidates have busy in the connected Google account (see candBusy). @return array<string,array>|null */
    private function googleCandBusy(array $cands, string $from, string $toExclusive, \DateTimeZone $tz, bool $cache): ?array
    {
        $by = [];
        $g  = $this->googleConn();
        if ($g === null) {
            foreach ($cands as $c) {
                $by[$c['key']] = [];
            }

            return $by;
        }
        $default = $this->googleReads($g);
        $reads   = [];
        $want    = [];
        foreach ($cands as $c) {
            $r = $c['cal'] === [] ? [] : ($c['cal'] ?: $default);
            $want[$c['key']] = $r;
            foreach ($r as $id) {
                $reads[$id] = true;
            }
        }
        $map = $reads ? $this->googleBusyMap($g, $from, $toExclusive, $tz, $cache, array_keys($reads)) : [];
        if ($map === null) {
            return null;
        }
        foreach ($want as $key => $r) {
            if (\count($reads) === 1) {
                $by[$key] = $r && $map ? array_merge(...array_values($map)) : []; // one calendar: whatever Google calls it, exactly as before
                continue;
            }
            $by[$key] = [];
            foreach ($r as $id) {
                $mail = trim((string) ($g->account_email ?? ''));   // the main calendar has two names
                $busy = $map[$id] ?? (self::calendarKey((string) $id, $g) === 'primary' ? ($map['primary'] ?? $map[$mail] ?? null) : null);
                if ($busy === null) {
                    return $this->googleBusyFailed('calendar');   // asked for and not in the answer: not known, so not free
                }
                $by[$key] = array_merge($by[$key], $busy);
            }
        }

        return $by;
    }

    /** Named lock (MySQL/MariaDB GET_LOCK). On other drivers there is no lock and we proceed (best effort). */
    private function acquireLock($db, string $name): bool
    {
        try {
            if (stripos((string) $db->getServerType(), 'mysql') === false) {
                return true;
            }

            return (int) $db->setQuery('SELECT GET_LOCK(' . $db->quote($name) . ', 8)')->loadResult() === 1;
        } catch (\Throwable $e) {
            return true;
        }
    }

    private function releaseLock($db, string $name): void
    {
        try {
            if (stripos((string) $db->getServerType(), 'mysql') !== false) {
                $db->setQuery('SELECT RELEASE_LOCK(' . $db->quote($name) . ')')->loadResult();
            }
        } catch (\Throwable $e) {
        }
    }

    /** Cloudflare proxy ranges (https://www.cloudflare.com/ips/). The option `cf_ranges_extra` adds to them without a new release. */
    private const CF_RANGES = [
        '173.245.48.0/20', '103.21.244.0/22', '103.22.200.0/22', '103.31.4.0/22', '141.101.64.0/18', '108.162.192.0/18',
        '190.93.240.0/20', '188.114.96.0/20', '197.234.240.0/22', '198.41.128.0/17', '162.158.0.0/15', '104.16.0.0/13',
        '104.24.0.0/14', '172.64.0.0/13', '131.0.72.0/22',
        '2400:cb00::/32', '2606:4700::/32', '2803:f800::/32', '2405:b500::/32', '2405:8100::/32', '2a06:98c0::/29', '2c0f:f248::/32',
    ];

    /**
     * How the visitor address of a request is detected, for the admin diagnostics line: which rule applied, the format of
     * REMOTE_ADDR and only the LAST THREE characters of the detected address (never the address, never its hash).
     * mode: cloudflare (header accepted: the connection comes from a Cloudflare range) | restored (REMOTE_ADDR already equals the
     *       header: the server restored the real IP) | direct (no Cloudflare header, real IP) | unrecognized (header present, REMOTE_ADDR
     *       is another address outside the ranges: looks like a proxy not in the list) | noheader (REMOTE_ADDR in a Cloudflare
     *       range but the header is missing: every visitor shows the edge address).
     */
    public function ipDiagnosis(string $remote, string $cfHeader): array
    {
        $remote = trim($remote);
        $cf     = trim($cfHeader);
        if (stripos($remote, '::ffff:') === 0 && filter_var(substr($remote, 7), FILTER_VALIDATE_IP, FILTER_FLAG_IPV4)) {
            $fmt = 'v4mapped';
        } elseif (filter_var($remote, FILTER_VALIDATE_IP, FILTER_FLAG_IPV4)) {
            $fmt = 'v4';
        } elseif (filter_var($remote, FILTER_VALIDATE_IP, FILTER_FLAG_IPV6)) {
            $fmt = 'v6';
        } else {
            $fmt = 'unknown';
        }
        $norm     = self::normalizeIp($remote);
        $edge     = $fmt !== 'unknown' && $this->fromCloudflare($norm);
        $cfValid  = $cf !== '' && filter_var($cf, FILTER_VALIDATE_IP);
        $detected = $fmt === 'unknown' ? '' : $norm;
        if ($cfValid && $edge) {
            $mode     = 'cloudflare';
            $detected = $cf;
        } elseif ($cfValid && self::normalizeIp($cf) === $norm) {
            $mode = 'restored';          // the server already put the visitor address in REMOTE_ADDR (e.g. mod_remoteip): the real IP
        } elseif ($cfValid) {
            $mode = 'unrecognized';      // header present, REMOTE_ADDR is some other address that is not a listed Cloudflare range: looks like a proxy not in the list
        } elseif ($edge) {
            $mode = 'noheader';
        } else {
            $mode = 'direct';
        }

        return ['mode' => $mode, 'fmt' => $fmt, 'tail' => $detected === '' ? '' : substr($detected, -3)];
    }

    /** An IPv4 address written inside IPv6 (::ffff:a.b.c.d) is the same address as a.b.c.d: compare and hash it as IPv4. */
    public static function normalizeIp(string $ip): string
    {
        $ip = trim($ip);
        if (stripos($ip, '::ffff:') === 0 && filter_var(substr($ip, 7), FILTER_VALIDATE_IP, FILTER_FLAG_IPV4)) {
            return substr($ip, 7);
        }

        return $ip;
    }

    private function fromCloudflare(string $ip): bool
    {
        $ip    = self::normalizeIp($ip);
        $extra = preg_split('/[\s,;]+/', (string) $this->params->get('cf_ranges_extra', '')) ?: [];
        foreach (array_merge(self::CF_RANGES, array_filter($extra)) as $cidr) {
            if (self::ipInCidr($ip, (string) $cidr)) {
                return true;
            }
        }

        return false;
    }

    /** Is $ip inside $cidr (IPv4 or IPv6)? A malformed range never matches. */
    public static function ipInCidr(string $ip, string $cidr): bool
    {
        if (strpos($cidr, '/') === false) {
            return false;
        }
        [$net, $bits] = explode('/', $cidr, 2);
        $a = @inet_pton($ip);
        $b = @inet_pton($net);
        if ($a === false || $b === false || \strlen($a) !== \strlen($b) || !ctype_digit($bits) || (int) $bits > \strlen($a) * 8) {
            return false;
        }
        $bits  = (int) $bits;
        $bytes = intdiv($bits, 8);
        if ($bytes > 0 && substr($a, 0, $bytes) !== substr($b, 0, $bytes)) {
            return false;
        }
        $rest = $bits % 8;
        if ($rest === 0) {
            return true;
        }
        $mask = (0xFF << (8 - $rest)) & 0xFF;

        return (\ord($a[$bytes]) & $mask) === (\ord($b[$bytes]) & $mask);
    }

    /** Hash of the visitor's address (site-secret HMAC): enough to rate-limit, nothing personal stored. */
    private function clientIpHash($input): string
    {
        // CF-Connecting-IP is a plain request header anyone can send: it counts only when the connection itself
        // comes from a Cloudflare address (built-in list + the "extra ranges" option for a changed list).
        $ip     = self::normalizeIp((string) $input->server->getString('REMOTE_ADDR', ''));
        $cfHead = trim((string) $input->server->getString('HTTP_CF_CONNECTING_IP', ''));
        if ($cfHead !== '' && filter_var($cfHead, FILTER_VALIDATE_IP) && filter_var($ip, FILTER_VALIDATE_IP) && $this->fromCloudflare($ip)) {
            $ip = $cfHead;
        }

        return filter_var($ip, FILTER_VALIDATE_IP) ? substr(hash_hmac('sha256', 'ip|' . $ip, (string) $this->getApplication()->get('secret')), 0, 24) : '';
    }

    /** Duration (minutes) of a stored booking; older rows without the column use the plugin default. */
    private function rowDuration(object $row): int
    {
        $d = (int) ($row->duration_min ?? 0);

        return $d > 0 ? $d : max(5, (int) $this->params->get('slot_duration', 30));
    }

    /** 'meet' | 'phone' | 'place' for a stored booking (older rows are Meet). */
    private function rowLocation(object $row): string
    {
        return Place::kind($row);
    }

    /** Event config (resolved) rebuilt from a stored booking, used for the reschedule widget. */
    private function eventFromRow(object $row): array
    {
        return $this->resolveEvent([
            'dur'  => $this->rowDuration($row),
            'bb'   => (int) ($row->buffer_before ?? 0),
            'ba'   => (int) ($row->buffer_after ?? 0),
            'loc'  => $this->rowLocation($row),
            'name' => (string) ($row->event_name ?? ''),
        ] + (array) json_decode((string) ($row->avail_cfg ?? ''), true));
    }

    /**
     * Existing, non-cancelled bookings around [from, toExclusive) as [startTs, endTs, bufferBeforeSec, bufferAfterSec].
     * Each one blocks overlapping slots using ITS OWN duration and buffers, so events of different length coexist.
     * $operatorId > 0: only the bookings of that operator (and the ones with no operator at all); 0: every booking.
     */
    private function localBookings(string $from, string $toExclusive, \DateTimeZone $tz, int $excludeId = 0, int $operatorId = 0, int $resourceId = 0): array
    {
        try {
            $db   = Factory::getContainer()->get(DatabaseInterface::class);
            $rows = Planner::bookingRows($db, $from, $toExclusive, $tz, Factory::getDate()->toSql(), $operatorId, $resourceId);

            $out = [];
            foreach ($rows as $r) {
                if ($excludeId > 0 && (int) $r->id === $excludeId) {
                    continue;
                }
                $s = (new \DateTime($r->booking_date . ' ' . $r->booking_time . ':00', $tz))->getTimestamp();
                $out[] = [$s, $s + $this->rowDuration($r) * 60, max(0, (int) ($r->buffer_before ?? 0)) * 60, max(0, (int) ($r->buffer_after ?? 0)) * 60];
            }

            return $out;
        } catch (\Throwable $e) {
            return [];
        }
    }

    // ------------------------------------------------------------------------------------------------
    // Paid events (Stripe Checkout, REST over Joomla HTTP, no SDK)
    // ------------------------------------------------------------------------------------------------

    // ------------------------------------------------------------------------------------------------
    // Amounts and currencies
    // ------------------------------------------------------------------------------------------------

    /** Currencies the plugin charges in. All have 2 decimals (zero/three-decimal currencies are NOT supported on purpose). */
    public const CURRENCIES = ['EUR', 'USD', 'GBP', 'CHF'];

    /**
     * Strict amount parser: "49", "49,00", "49.5", "1.234,50", "1,234.50" -> cents.
     * Returns 0 for empty/zero (free event) and NULL for anything ambiguous or malformed ("49.999", "1,234", "4,9,9",
     * "49abc", above 999999.99): an unreadable price must never silently turn a paid event into a free one.
     */
    public static function parseAmountStrict(string $text): ?int
    {
        $t = trim($text);
        if ($t === '') {
            return 0;
        }
        if (!preg_match('/^[\s€$£]*([\d.,\s]+?)[\s€$£]*$/u', $t, $m) && !preg_match('/^(?:EUR|USD|GBP|CHF)?\s*([\d.,]+)\s*(?:EUR|USD|GBP|CHF)?$/i', $t, $m)) {
            return null;
        }
        $n = preg_replace('/\s+/', '', $m[1]);
        if ($n === '' || !preg_match('/\d/', $n)) {
            return null;
        }
        $hasC = strpos($n, ',') !== false;
        $hasD = strpos($n, '.') !== false;

        if (!$hasC && !$hasD) {
            $int = $n;
            $dec = '';
        } elseif ($hasC && $hasD) {
            $dpos = max(strrpos($n, ','), strrpos($n, '.'));
            $dsep = $n[$dpos];
            $tsep = $dsep === ',' ? '.' : ',';
            $dec  = substr($n, $dpos + 1);
            $ip   = substr($n, 0, $dpos);
            if (!preg_match('/^\d{1,2}$/', $dec) || !preg_match('/^\d{1,3}(?:' . preg_quote($tsep, '/') . '\d{3})+$/', $ip)) {
                return null;
            }
            $int = str_replace($tsep, '', $ip);
        } else {
            $sep = $hasC ? ',' : '.';
            $parts = explode($sep, $n);
            if (\count($parts) === 2) {
                if (!preg_match('/^\d+$/', $parts[0]) || !preg_match('/^\d{1,2}$/', $parts[1])) {
                    return null;     // 3 digits after a single separator ("49.999", "1,234") is ambiguous: refuse
                }
                $int = $parts[0];
                $dec = $parts[1];
            } else {
                // repeated separator: only valid as thousands grouping "1.234.567"
                if (!preg_match('/^\d{1,3}(?:' . preg_quote($sep, '/') . '\d{3})+$/', $n)) {
                    return null;
                }
                $int = str_replace($sep, '', $n);
                $dec = '';
            }
        }
        if (\strlen(ltrim($int, '0')) > 6) {
            return null;
        }
        $cents = ((int) $int) * 100 + (int) str_pad($dec, 2, '0');

        return $cents <= 99999999 ? $cents : null;
    }

    /** Lenient wrapper kept for callers that only need "cents or 0". */
    public static function parseAmount(string $text): int
    {
        return (int) self::parseAmountStrict($text);
    }

    /** Human amount, e.g. "49,00 €" (it/de/fr/es style) or "€49.00". */
    public static function formatAmount(int $cents, string $cur, string $langTag = 'en-GB'): string
    {
        $sym   = ['EUR' => '€', 'USD' => '$', 'GBP' => '£', 'CHF' => 'CHF'][strtoupper($cur)] ?? strtoupper($cur);
        $comma = \in_array(strtolower(substr($langTag, 0, 2)), ['it', 'de', 'fr', 'es', 'pt', 'nl'], true);
        $num   = number_format($cents / 100, 2, $comma ? ',' : '.', $comma ? '.' : ',');

        return $comma ? $num . ' ' . $sym : (mb_strlen($sym) > 1 ? $sym . ' ' : $sym) . $num;
    }

    /** The language of the text being previewed in the panel (null = the language of the request). */
    private ?string $forcedTag = null;

    private function langTag(): string
    {
        if ($this->forcedTag !== null) {
            return $this->forcedTag;
        }
        try {
            $app = $this->getApplication();
            // The command line (cron) has no way to change the language of the application: useSiteLanguage() leaves it in Factory, where Text reads it.
            $lang = method_exists($app, 'loadLanguage') || method_exists($app, 'setLanguage') ? null : Factory::$language;

            return (string) ($lang ?? $app->getLanguage())->getTag();
        } catch (\Throwable $e) {
            return 'en-GB';
        }
    }

    /** Names of Stripe secrets stored encrypted that could NOT be decrypted (Joomla secret rotated?). */
    private array $secretFail = [];

    /**
     * Stripe secret of the Options of the component, decrypted, or ''.
     * - Found in clear (set by hand in the database / imported options): it is encrypted and written back on this
     *   first read, and keeps working.
     * - Stored encrypted but undecryptable (the Joomla "secret" changed): '' + a log line WITHOUT values + the admin
     *   screens show a warning ("re-enter the key"); this is not the same as "not configured".
     */
    private function stripeSecretOpt(string $name): string
    {
        $v = trim((string) $this->params->get($name, ''));
        if ($v === '') {
            return '';
        }
        if (strncmp($v, 'g:', 2) === 0) {
            $plain = $this->dec($v);
            if ($plain === '') {
                $this->secretFail[$name] = true;
                $this->wlog(Text::sprintf('PLG_SYSTEM_WEBGBOOKING_LOG_SECRET_UNREADABLE', $name));
            }

            return $plain;
        }

        // in clear: encrypt now (in the options of the component, where the settings live since 0.36.0)
        try {
            $db = Factory::getContainer()->get(DatabaseInterface::class);
            $p  = Settings::componentRow($db);
            if (isset($p[$name]) && strncmp((string) $p[$name], 'g:', 2) !== 0 && trim((string) $p[$name]) === $v) {
                Settings::setComponent($db, [$name => $this->enc($v)]);
                $this->wlog(Text::sprintf('PLG_SYSTEM_WEBGBOOKING_LOG_SECRET_ENCRYPTED', $name));
            }
        } catch (\Throwable $e) {
        }

        return $v;
    }

    private function stripeLive(): bool
    {
        return (string) $this->params->get('stripe_mode', 'test') === 'live';
    }

    private function holdMinutes(): int
    {
        return max(30, min(1440, (int) $this->params->get('stripe_hold_minutes', 30)));
    }

    /** Flatten nested arrays to Stripe's form encoding keys (a[b][0][c]). */
    private static function stripeFlatten(array $a, string $prefix = ''): array
    {
        $out = [];
        foreach ($a as $k => $v) {
            $key = $prefix === '' ? (string) $k : $prefix . '[' . $k . ']';
            if (\is_array($v)) {
                $out += self::stripeFlatten($v, $key);
            } elseif ($v !== null && $v !== '') {
                $out[$key] = \is_bool($v) ? ($v ? 'true' : 'false') : (string) $v;
            }
        }

        return $out;
    }

    /** One Stripe REST call. Returns [httpCode, decodedBody]. The secret key only travels to api.stripe.com. */
    private function stripeCall(string $method, string $path, array $form, string $sk): array
    {
        try {
            $http    = $this->httpClient();
            $url     = 'https://api.stripe.com' . $path;
            $headers = ['Authorization' => 'Bearer ' . $sk];

            if ($method === 'GET') {
                $resp = $http->get($url, $headers, 20);
            } else {
                $headers['Content-Type'] = 'application/x-www-form-urlencoded';
                $resp = $http->post($url, http_build_query(self::stripeFlatten($form)), $headers, 20);
            }

            return [self::httpCode($resp), (array) json_decode(self::httpBody($resp), true)];
        } catch (\Throwable $e) {
            return [0, []];
        }
    }

    /** Create the Checkout Session for an awaiting_payment booking. Returns the session array or null. */
    private function stripeCreateSession(object $row, array $price, string $sk): ?array
    {
        $root    = Uri::root();
        $base    = $root . 'index.php?option=com_ajax&group=system&plugin=webgbooking&format=html&token=' . rawurlencode((string) $row->manage_token);
        $label   = trim((string) ($price['label'] ?? ''));
        $name    = $label !== '' ? $label : (trim((string) ($row->event_name ?? '')) ?: 'WebG Booking');
        $cv      = $this->custView($row);
        $when    = $this->rowDateFmt($cv) . ' ' . $cv->booking_time . (!empty($cv->_tz) ? ' (' . $cv->_tz . ')' : '');   // the customer's zone, named
        $holdEnd = (new \DateTime((string) $row->hold_until, new \DateTimeZone('UTC')))->getTimestamp();

        // The session ends exactly when the hold ends. Stripe only accepts 30 minutes to 24 hours from now, so a 30 minute
        // hold gets a few seconds more: the hold is then moved to the session's real end (see handleBook), never the other way.
        $expires = max($holdEnd, time() + 30 * 60 + 30);
        $deadline = (new \DateTime('@' . $expires))->setTimezone(new \DateTimeZone($this->siteTz()))->format('d/m/Y H:i');

        [$code, $s] = $this->stripeCall('POST', '/v1/checkout/sessions', [
            'mode'                => 'payment',
            'client_reference_id' => (string) $row->id,
            'customer_email'      => (string) $row->customer_email,
            'success_url'         => $base . '&action=payreturn&session_id={CHECKOUT_SESSION_ID}',
            'cancel_url'          => $base . '&action=paycancel',
            'expires_at'          => $expires,
            // Said on the payment page itself, so a customer who leaves the tab open knows what happens after the deadline.
            'custom_text'         => ['submit' => ['message' => Text::sprintf('PLG_SYSTEM_WEBGBOOKING_PAY_STRIPE_DEADLINE', $when, $deadline)]],
            'line_items'          => [[
                'quantity'   => 1,
                'price_data' => [
                    'currency'     => strtolower((string) $row->currency),
                    'unit_amount'  => (int) $row->amount_cents,
                    'product_data' => ['name' => $name, 'description' => $when . ' - ' . (int) $this->rowDuration($row) . ' min'],
                ],
            ]],
            'payment_intent_data' => ['receipt_email' => (string) $row->customer_email, 'description' => $name . ' ' . $when],
            'metadata'            => ['booking_id' => (string) $row->id, 'site' => $this->siteKey()],
        ], $sk);

        return ($code >= 200 && $code < 300 && !empty($s['id']) && !empty($s['url'])) ? $s : null;
    }

    private function stripeRetrieveSession(string $id, string $sk): ?array
    {
        if (!preg_match('/^cs_[A-Za-z0-9_]+$/', $id)) {
            return null;
        }
        [$code, $s] = $this->stripeCall('GET', '/v1/checkout/sessions/' . $id, [], $sk);

        return ($code === 200 && ($s['id'] ?? '') === $id) ? $s : null;
    }

    /** Ask Stripe to close an open session (best effort). True when it is closed/gone. */
    private function stripeExpireSession(string $id, string $sk): bool
    {
        if (!preg_match('/^cs_[A-Za-z0-9_]+$/', $id) || $sk === '') {
            return false;
        }
        [$code] = $this->stripeCall('POST', '/v1/checkout/sessions/' . $id . '/expire', [], $sk);

        return $code >= 200 && $code < 300;
    }

    /**
     * Check a key against Stripe. A normal secret key can read the account. A restricted key (rk_) often cannot
     * (403): then a Checkout Sessions list is tried, which is exactly the permission the plugin needs. If that is
     * refused too the key is "unverifiable" (not rejected). 401 = Stripe does not know the key.
     *
     * @return array{ok:bool, account:string, code:int, restricted?:bool, unverifiable?:bool}
     */
    public function checkStripeKey(string $sk): array
    {
        [$code, $s] = $this->stripeCall('GET', '/v1/account', [], $sk);
        if ($code === 200) {
            return ['ok' => true, 'account' => (string) ($s['id'] ?? ''), 'code' => 200];
        }
        if ($code === 403) {
            [$c2] = $this->stripeCall('GET', '/v1/checkout/sessions?limit=1', [], $sk);
            if ($c2 === 200) {
                return ['ok' => true, 'account' => '', 'code' => 200, 'restricted' => true];
            }
            if ($c2 === 403) {
                return ['ok' => false, 'account' => '', 'code' => 403, 'unverifiable' => true];
            }

            return ['ok' => false, 'account' => '', 'code' => $c2];
        }

        return ['ok' => false, 'account' => '', 'code' => $code];
    }

    /**
     * Verify a Stripe-Signature header: "t=timestamp,v1=hex[,v1=hex...]", HMAC-SHA256 of "t.payload" with the
     * endpoint signing secret, constant-time comparison, timestamp within the tolerance (replay protection).
     */
    public static function verifyStripeSignature(string $payload, string $header, string $secret, int $tolerance = 300, ?int $now = null): bool
    {
        if ($secret === '' || $header === '') {
            return false;
        }
        $t    = 0;
        $sigs = [];
        foreach (explode(',', $header) as $part) {
            $kv = explode('=', trim($part), 2);
            if (\count($kv) === 2) {
                if ($kv[0] === 't') {
                    $t = (int) $kv[1];
                } elseif ($kv[0] === 'v1') {
                    $sigs[] = $kv[1];
                }
            }
        }
        if ($t <= 0 || !$sigs || abs(($now ?? time()) - $t) > $tolerance) {
            return false;
        }
        $calc = hash_hmac('sha256', $t . '.' . $payload, $secret);
        foreach ($sigs as $s) {
            if (hash_equals($calc, $s)) {
                return true;
            }
        }

        return false;
    }

    /**
     * Every side effect of a confirmed booking, STEP BY STEP and resumable: Google event/Meet, customer email, staff
     * email, newsletter, webhook, Sheet. What is done is recorded in `fx_steps`, so a failure in one step never blocks
     * the others and a retry (task scheduler) redoes only what is missing, never an email that already went out.
     * "Paid" and "effects done" are separate facts: a paid booking whose effects failed stays flagged (`fx_state`)
     * and the staff is told.
     *
     * Meet bookings with Google connected but the event not created yet: the customer gets the confirmation at once
     * with "I will send you the video link shortly" (no empty link), and a "here is your link" email as soon as a
     * retry creates the event.
     */
    private function completeBooking(object $row, array $actions, bool $newsletter): void
    {
        $db    = Factory::getContainer()->get(DatabaseInterface::class);
        $steps = json_decode((string) ($row->fx_steps ?? ''), true);
        $steps = \is_array($steps) ? $steps : [];
        $tries = (int) ($row->fx_tries ?? 0) + 1;
        $failed = [];

        $cust  = $actions['customer'] ?? [];
        $staff = $actions['staff'] ?? [];
        $row->_custOn         = !isset($cust['on']) || (bool) $cust['on'];
        $row->emailSubjectTpl = (string) ($cust['subject'] ?? '');
        $row->emailBodyTpl    = (string) ($cust['body'] ?? '');
        $row->_staffOn        = !isset($staff['on']) || (bool) $staff['on'];
        $row->_staffTo        = (string) ($staff['to'] ?? '');
        $row->_staffSubject   = (string) ($staff['subject'] ?? '');
        $row->_staffBody      = (string) ($staff['body'] ?? '');

        $connected = $this->googleConnected();
        $copy      = $connected && $this->googleCopy();
        $unsure    = $copy && $this->copyUnsure;

        // 1. Google event (+ Meet link unless it is a phone call)
        if (empty($steps['google'])) {
            try {
                if ($unsure) {
                    $failed[] = 'google';
                } elseif ($copy) {
                    $steps['google'] = 'copy';   // not written: googleConfirmSite() takes it up again
                } elseif (!$connected) {
                    $steps['google'] = true;
                } else {
                    $meet = $this->createGoogleEvent($row);
                    if (!empty($row->google_event_id)) {
                        $steps['google'] = true;
                        if ($meet !== '') {
                            $row->meeting_url = $meet;
                        }
                        $upd = (object) ['id' => $row->id, 'meeting_url' => (string) $row->meeting_url, 'google_event_id' => (string) $row->google_event_id];
                        $db->updateObject('#__webgbooking_bookings', $upd, 'id');
                        $this->purgeBusyCache();
                    } else {
                        $failed[] = 'google';
                    }
                }
            } catch (\Throwable $e) {
                $failed[] = 'google';
            }
        }

        $row->_meetPending = $connected && $this->rowLocation($row) === 'meet' && \in_array($steps['google'] ?? '', ['', 'copy'], true);

        // 2. customer (+ guest) email
        if (empty($steps['mail_customer'])) {
            if ($this->notify($row, false, 'customer')) {
                $steps['mail_customer'] = true;
                if ($row->_meetPending) {
                    $steps['linkmail'] = 'needed';
                }
            } else {
                $failed[] = 'mail_customer';
            }
        }

        // 2b. invited guest (its own step: a refused guest address never re-sends the customer's mail)
        if (!empty($row->guest_email) && empty($steps['mail_guest'])) {
            if ($this->notify($row, false, 'guest')) {
                $steps['mail_guest'] = true;
            } else {
                $failed[] = 'mail_guest';
            }
        }

        // 3. staff email
        if (empty($steps['mail_staff'])) {
            if ($this->notify($row, false, 'staff')) {
                $steps['mail_staff'] = true;
            } else {
                $failed[] = 'mail_staff';
            }
        }

        // 4. newsletter opt-in
        if ($newsletter && empty($steps['newsletter'])) {
            if ($this->newsletterSignup($row)) {
                $steps['newsletter'] = true;
            } else {
                $failed[] = 'newsletter';
            }
        }

        // 5. webhook
        if (empty($steps['webhook'])) {
            // The same rule as for the later events (see hookCfgJson): a paid booking is announced as booking.paid.
            $cfg   = json_decode($this->hookCfgJson($actions), true);
            $event = ($row->payment_status ?? '') === 'paid' ? 'booking.paid' : 'booking.created';
            $res = $this->hookSend($row, $event, (array) $cfg);
            if ($res === true) {
                $steps['webhook'] = true;
            } elseif ($res === 'refused') {
                $steps['webhook'] = 'error';      // a configuration problem: logged, staff told, no retry loop
            } else {
                $failed[] = 'webhook';
            }
        }

        // 5b. Brevo contact (own step: a Brevo outage never re-sends emails or re-creates events)
        if (empty($steps['brevo']) && !empty(($actions['brevo'] ?? [])['on'])) {
            $r = $this->brevoSync($row, (array) $actions['brevo'], $newsletter);
            if ($r === 'retry') {
                $failed[] = 'brevo';
            } else {
                $steps['brevo'] = $r;   // ok | skip | error (an error that a retry cannot fix: logged and mailed to the staff once)
            }
        }

        // 6. Google Sheet row
        if (empty($steps['sheet'])) {
            if ($unsure) {
                $failed[] = 'sheet';
            } elseif ($copy) {
                $steps['sheet'] = 'copy';
            } elseif ($this->appendToSheet($row)) {
                $steps['sheet'] = true;
            } else {
                $failed[] = 'sheet';
            }
        }

        // 7. the promised video link, once the event exists
        if (($steps['linkmail'] ?? '') === 'needed' && !empty($steps['google']) && $steps['google'] !== 'copy') {
            if ($this->sendLinkMail($row)) {
                $steps['linkmail'] = 'sent';
            } else {
                $failed[] = 'linkmail';
            }
        }

        // a Sheet rewrite marked meanwhile by a cancel or a move must survive this final write of the steps
        try {
            $cur = json_decode((string) $db->setQuery($db->getQuery(true)->select($db->quoteName('fx_steps'))->from($db->quoteName('#__webgbooking_bookings'))->where($db->quoteName('id') . ' = ' . (int) $row->id))->loadResult(), true);
            $cur = \is_array($cur) ? $cur : [];
            foreach (['sheet_sync', 'sheet_tries', 'sheet_at'] as $k) {
                if (isset($cur[$k])) {
                    $steps[$k] = $cur[$k];
                } else {
                    unset($steps[$k]);
                }
            }
        } catch (\Throwable $e) {
        }
        $done  = !$failed && ($steps['linkmail'] ?? '') !== 'needed';
        $state = $done ? 'done' : ($tries >= 10 ? 'failed' : 'retry');
        $set   = [
            $db->quoteName('fx_state') . ' = ' . $db->quote($state),
            $db->quoteName('fx_steps') . ' = ' . $db->quote((string) json_encode($steps)),
            $db->quoteName('fx_tries') . ' = ' . (int) $tries,
            $db->quoteName('fx_last') . ' = ' . $db->quote(Factory::getDate()->toSql()),
        ];
        if ($done) {
            $set[] = $db->quoteName('pending_ctx') . ' = NULL';   // nothing left to resume: drop the stored config
        }
        try {
            $db->setQuery($db->getQuery(true)->update($db->quoteName('#__webgbooking_bookings'))->set($set)->where($db->quoteName('id') . ' = ' . (int) $row->id))->execute();
        } catch (\Throwable $e) {
        }
        $row->fx_state = $state;

        if ($failed) {
            $this->wlog(Text::sprintf('PLG_SYSTEM_WEBGBOOKING_LOG_FX_INCOMPLETE', (int) $row->id, implode(',', $failed), $tries));
            $this->alertStaff(
                'fx' . (int) $row->id,
                Text::sprintf('PLG_SYSTEM_WEBGBOOKING_ALERT_FX_SUBJECT', $this->shortDate((string) $row->booking_date), $row->booking_time),
                Text::sprintf('PLG_SYSTEM_WEBGBOOKING_ALERT_FX_BODY', (int) $row->id, $row->customer_name, self::contactOf($row), implode(', ', $failed), $state === 'failed' ? Text::_('PLG_SYSTEM_WEBGBOOKING_ALERT_FX_GAVEUP') : Text::_('PLG_SYSTEM_WEBGBOOKING_ALERT_FX_WILLRETRY')),
                12,
                $row
            );
        }
    }

    /** "Here is your video link" email, sent once a delayed Google event finally exists. */
    private function sendLinkMail(object $row): bool
    {
        try {
            if (empty($row->meeting_url) || !self::hasMail($row)) {
                return true; // nothing to send (Google gave no Meet link)
            }
            $this->useSiteLanguage();
            $mf      = Factory::getContainer()->get(MailerFactoryInterface::class);
            $dateFmt = (new \DateTime($row->booking_date))->format('d/m/Y');
            $this->sendComposed($mf, $row->customer_email, $this->composeEmail('customer_link', $row, ['manageUrl' => $this->manageUrl($row)]));

            return true;
        } catch (\Throwable $ex) {
            return false;
        }
    }

    /**
     * Retry the effects of confirmed bookings that did not complete (Google down, SMTP hiccup, an exception).
     * Resumes from `fx_steps`; claims the row with a compare-and-set on `fx_last` so two runs never overlap.
     * Returns how many bookings were retried.
     */
    public function retryEffects(int $limit = 30): int
    {
        $n = 0;
        $this->googleCopy();   // the installation is written down soon after the update, not at the first booking
        try {
            $db   = Factory::getContainer()->get(DatabaseInterface::class);
            $cut  = Factory::getDate('-2 minutes')->toSql();
            $cut5 = Factory::getDate('-5 minutes')->toSql();
            // 'retry' = a step failed and was recorded. 'pending' older than a few minutes = the PHP process died (or
            // was killed) between the confirmation and the final UPDATE: nobody will ever finish it unless we do.
            // Young 'pending' rows are left alone: their own request may still be running.
            $rows = $db->setQuery(
                $db->getQuery(true)->select('*')->from($db->quoteName('#__webgbooking_bookings'))
                    ->where('(('
                        . $db->quoteName('fx_state') . ' = ' . $db->quote('retry') . ' AND (' . $db->quoteName('fx_last') . ' IS NULL OR ' . $db->quoteName('fx_last') . ' < ' . $db->quote($cut) . '))'
                        . ' OR ('
                        . $db->quoteName('fx_state') . ' = ' . $db->quote('pending') . ' AND COALESCE(' . $db->quoteName('fx_last') . ', ' . $db->quoteName('paid_at') . ', ' . $db->quoteName('created') . ') < ' . $db->quote($cut5) . '))')
                    ->where($db->quoteName('status') . ' IN (' . $db->quote('pending') . ',' . $db->quote('confirmed') . ')')
                    ->order($db->quoteName('id') . ' ASC'),
                0,
                $limit
            )->loadObjectList();

            $n += $this->retryHooks();
            $n += $this->retrySheet();

            foreach ($rows ?: [] as $row) {
                $old = (string) ($row->fx_last ?? '');
                $now = Factory::getDate()->toSql();
                $db->setQuery(
                    $db->getQuery(true)->update($db->quoteName('#__webgbooking_bookings'))
                        ->set($db->quoteName('fx_last') . ' = ' . $db->quote($now))
                        ->where($db->quoteName('id') . ' = ' . (int) $row->id)
                        ->where($db->quoteName('fx_state') . ' IN (' . $db->quote('retry') . ',' . $db->quote('pending') . ')')
                        ->where('COALESCE(' . $db->quoteName('fx_last') . ", '') = " . $db->quote($old))
                )->execute();
                if ((int) $db->getAffectedRows() !== 1) {
                    continue;
                }
                $ctx = json_decode((string) ($row->pending_ctx ?? ''), true);
                $ctx = \is_array($ctx) ? $ctx : [];
                $this->useSiteLanguage();
                try {
                    $this->completeBooking($row, (array) ($ctx['actions'] ?? []), !empty($ctx['newsletter']));
                } catch (\Throwable $e) {
                    $this->wlog(Text::sprintf('PLG_SYSTEM_WEBGBOOKING_LOG_FX_RETRY_THREW', (int) $row->id));
                }
                $n++;
            }
        } catch (\Throwable $e) {
        }

        return $n;
    }

    private function bookingBySession(string $sessionId): ?object
    {
        try {
            $db = Factory::getContainer()->get(DatabaseInterface::class);

            return $db->setQuery(
                $db->getQuery(true)->select('*')->from($db->quoteName('#__webgbooking_bookings'))
                    ->where($db->quoteName('stripe_session_id') . ' = ' . $db->quote($sessionId))
            )->loadObject() ?: null;
        } catch (\Throwable $e) {
            return null;
        }
    }

    private function bookingByTokenAny(string $token): ?object
    {
        if (strlen($token) < 16) {
            return null;
        }
        try {
            $db = Factory::getContainer()->get(DatabaseInterface::class);

            return $db->setQuery(
                $db->getQuery(true)->select('*')->from($db->quoteName('#__webgbooking_bookings'))
                    ->where($db->quoteName('manage_token') . ' = ' . $db->quote($token))
            )->loadObject() ?: null;
        } catch (\Throwable $e) {
            return null;
        }
    }

    /** Short stable id of THIS site, put in Stripe metadata so a Stripe account shared by several sites is not mixed up. */
    private function siteKey(): string
    {
        $host = (string) (parse_url(Uri::root(), PHP_URL_HOST) ?: 'site');

        return substr(md5(strtolower($host)), 0, 10);
    }

    /**
     * A paid Checkout Session reached us (webhook or return page). Idempotent: only the transition from
     * awaiting_payment/expired to paid has effects, a second call returns 'already'.
     * - session.livemode must match the plugin mode, else nothing is confirmed ('mismatch' + staff alert).
     * - If the hold had lapsed the slot is re-checked: still free -> confirmed anyway, taken -> needs_review + alert.
     * - A session paid for a booking that is no longer waiting (admin cancelled the hold meanwhile) is recorded as
     *   an orphan payment and the staff is told to refund ('orphan').
     * - 'busy' = the day lock could not be taken: nothing was changed, the caller must let Stripe retry.
     *
     * @return string confirmed | review | already | mismatch | orphan | busy
     */
    private function finalizePaid(object $row, array $session): string
    {
        $db   = Factory::getContainer()->get(DatabaseInterface::class);
        $pi   = (string) ($session['payment_intent'] ?? '');
        $now  = Factory::getDate()->toSql();
        $tz   = new \DateTimeZone($this->siteTz());
        $nowT = (new \DateTime('now', $tz))->getTimestamp();

        // Test money must not confirm a live booking (and the opposite).
        // A session that does not even say which mode it belongs to is treated as a mismatch, not skipped.
        if (!isset($session['livemode']) || (bool) $session['livemode'] !== $this->stripeLive()) {
            $this->wlog(Text::sprintf('PLG_SYSTEM_WEBGBOOKING_LOG_PAY_LIVEMODE', (int) $row->id));
            $this->notifyPaymentReview($row, 'mode');

            return 'mismatch';
        }

        if (($row->payment_status ?? '') === 'paid') {
            return 'already';
        }

        if (!\in_array($row->status, ['awaiting_payment', 'expired'], true)) {
            return $this->recordOrphanPayment($row, $session);
        }

        $amountOk = (int) ($session['amount_total'] ?? -1) === (int) $row->amount_cents
            && strtolower((string) ($session['currency'] ?? '')) === strtolower((string) $row->currency);

        $startTs    = (new \DateTime($row->booking_date . ' ' . $row->booking_time . ':00', $tz))->getTimestamp();
        $holdLapsed = $row->status === 'expired' || (!empty($row->hold_until) && Factory::getDate($row->hold_until)->toUnix() < time());
        $outcome    = 'confirmed';
        $why        = '';

        $cand  = $this->candOfRow($db, $row);
        $locks = $this->candLocks($db, (string) $row->booking_date, (int) $cand['id'], Planner::bookingResources($db, $row));
        if (!Planner::acquire($db, $locks)) {
            return 'busy';
        }
        try {
            if (!$amountOk || $startTs <= $nowT) {
                $outcome = 'review';
                $why     = !$amountOk ? 'amount' : 'past';
            } elseif ($holdLapsed) {
                $next = (new \DateTime($row->booking_date . ' 00:00:00', $tz))->modify('+1 day')->format('Y-m-d');
                $cfg  = $this->slotConfig($this->eventFromRow($row));
                $cfg['notice'] = 0; // only conflicts matter here, the customer already paid for this slot
                $cfg['window'] = 3650;
                $cfg['days']   = [0, 1, 2, 3, 4, 5, 6];
                $rb = $this->rowBusy($row, (string) $row->booking_date, $next, $tz);
                if ($rb === null) {
                    $outcome = 'review'; // cannot prove the slot is free: a person decides
                    $why     = 'unknown';
                } elseif (array_filter($rb['res'], static fn($r) => (int) $r['obj']->state !== 1)  // switched off meanwhile
                    || !$this->freeFor((string) $row->booking_date, (string) $row->booking_time, $tz, 0, $cfg, $rb['cand'], $rb['res'], $rb['busy'], (int) $row->id)) {
                    $outcome = 'review';
                    $why     = 'slot';
                }
            }

            $plan = json_decode((string) ($row->reminder_cfg ?? ''), true);
            $set  = [
                $db->quoteName('status') . ' = ' . $db->quote($outcome === 'confirmed' ? 'confirmed' : 'needs_review'),
                $db->quoteName('payment_status') . ' = ' . $db->quote('paid'),
                $db->quoteName('paid_at') . ' = ' . $db->quote($now),
                $db->quoteName('updated') . ' = ' . $db->quote($now),
                $db->quoteName('stripe_payment_intent') . ' = ' . $db->quote($pi),
            ];
            if ($outcome === 'confirmed') {
                $set[] = $db->quoteName('fx_state') . ' = ' . $db->quote('pending');
                $set[] = $db->quoteName('fx_steps') . ' = ' . $db->quote('{}');
                $set[] = $db->quoteName('fx_tries') . ' = 0';
            } else {
                $set[] = $db->quoteName('pending_ctx') . ' = NULL';
                $set[] = $db->quoteName('review_why') . ' = ' . $db->quote($why);
            }
            if (\is_array($plan)) {
                $set[] = $db->quoteName('reminders_sent') . ' = ' . $db->quote((string) json_encode($this->pastOffsets($plan, $startTs, $nowT)));
            }
            // a hold made before the upgrade has no absolute start yet: written now, with the same arithmetic as the migration
            if (empty($row->start_utc)) {
                foreach (Planner::utcRange($db, (string) $row->booking_date, (string) $row->booking_time, $tz, $this->rowDuration($row)) as $col => $val) {
                    $set[] = $db->quoteName($col) . ' = ' . $db->quote($val);
                }
            }
            $db->setQuery(
                $db->getQuery(true)
                    ->update($db->quoteName('#__webgbooking_bookings'))
                    ->set($set)
                    ->where($db->quoteName('id') . ' = ' . (int) $row->id)
                    ->where($db->quoteName('status') . ' IN (' . $db->quote('awaiting_payment') . ',' . $db->quote('expired') . ')')
                    ->where('COALESCE(' . $db->quoteName('payment_status') . ", '') != " . $db->quote('paid'))
            )->execute();
            $claimed = (int) $db->getAffectedRows() === 1;
        } finally {
            Planner::release($db, $locks);
        }

        if (!$claimed) {
            return 'already';
        }

        $prevStatus          = (string) $row->status;
        $row->status         = $outcome === 'confirmed' ? 'confirmed' : 'needs_review';
        $row->payment_status = 'paid';
        $row->paid_at        = $now;
        $row->stripe_payment_intent = $pi;

        if ($outcome === 'review') {
            $row->review_why = $why;
            $this->notifyPaymentReview($row, $amountOk ? 'slot' : 'amount');
            $this->notifyLatePayment($row, $why);        // the customer hears it at once, not only the staff
            Events::afterStatusChange($row, $prevStatus, 'web');

            return $amountOk ? 'review' : 'mismatch';
        }

        // The money is in and recorded above. The effects run now; if anything fails they stay flagged for retry.
        $ctx = json_decode((string) ($row->pending_ctx ?? ''), true);
        $ctx = \is_array($ctx) ? $ctx : [];
        $this->useSiteLanguage();
        $row->fx_state = 'pending';
        try {
            $this->completeBooking($row, (array) ($ctx['actions'] ?? []), !empty($ctx['newsletter']));
        } catch (\Throwable $e) {
            $this->wlog(Text::sprintf('PLG_SYSTEM_WEBGBOOKING_LOG_FX_PAID_THREW', (int) $row->id));
            try {
                $db->setQuery($db->getQuery(true)->update($db->quoteName('#__webgbooking_bookings'))->set($db->quoteName('fx_state') . ' = ' . $db->quote('retry'))->where($db->quoteName('id') . ' = ' . (int) $row->id)->where($db->quoteName('fx_state') . ' != ' . $db->quote('done')))->execute();
            } catch (\Throwable $e2) {
            }
        }

        Events::afterStatusChange($row, $prevStatus, 'web');

        return 'confirmed';
    }

    /** Money arrived for a booking that is no longer waiting (cancelled or otherwise closed): record it, tell the staff. */
    private function recordOrphanPayment(object $row, array $session): string
    {
        $db = Factory::getContainer()->get(DatabaseInterface::class);
        $db->setQuery(
            $db->getQuery(true)->update($db->quoteName('#__webgbooking_bookings'))
                ->set($db->quoteName('payment_status') . ' = ' . $db->quote('paid'))
                ->set($db->quoteName('paid_at') . ' = ' . $db->quote(Factory::getDate()->toSql()))
                ->set($db->quoteName('stripe_payment_intent') . ' = ' . $db->quote((string) ($session['payment_intent'] ?? '')))
                ->set($db->quoteName('pending_ctx') . ' = NULL')
                ->where($db->quoteName('id') . ' = ' . (int) $row->id)
                ->where('COALESCE(' . $db->quoteName('payment_status') . ", '') != " . $db->quote('paid'))
        )->execute();

        if ((int) $db->getAffectedRows() === 1) {
            $row->payment_status = 'paid';
            $row->stripe_payment_intent = (string) ($session['payment_intent'] ?? '');
            $this->notifyPaymentReview($row, 'orphan');
        }

        return 'orphan';
    }

    /** A button back to the page the customer booked from (or the site home). */
    private function backButton(object $row, string $labelKey): string
    {
        $url = !empty($row->source_url) && preg_match('#^https?://#i', (string) $row->source_url) ? (string) $row->source_url : '';

        return $url !== '' ? '<p><a class="btn btn-ghost" href="' . htmlspecialchars($url, ENT_QUOTES, 'UTF-8') . '">' . htmlspecialchars(Text::_($labelKey), ENT_QUOTES, 'UTF-8') . '</a></p>' : '';
    }

    /**
     * Money arrived for a booking that cannot be confirmed (the slot was taken after the hold ended, or it cannot be
     * checked): the CUSTOMER is told at once what happened and what to do, besides the staff alert.
     * $why: slot | past (the time is no longer available) | unknown | amount (we are checking).
     */
    private function notifyLatePayment(object $row, string $why): void
    {
        if (!self::hasMail($row)) {
            return;
        }
        try {
            $this->useSiteLanguage();
            $P    = 'PLG_SYSTEM_WEBGBOOKING_';
            $mf   = Factory::getContainer()->get(MailerFactoryInterface::class);
            $gone = \in_array($why, ['slot', 'past'], true);
            $this->sendComposed($mf, $row->customer_email, $this->composeEmail($gone ? 'customer_late_gone' : 'customer_late_check', $row, ['manageUrl' => '']));
        } catch (\Throwable $x) {
            $this->wlog(Text::sprintf('PLG_SYSTEM_WEBGBOOKING_LOG_MAIL_FAILED', 'late payment', (int) $row->id));
        }
    }

    /** Staff alert: money received but the booking cannot stand (slot taken / amount differs / mode / orphan). Refund by hand. */
    private function notifyPaymentReview(object $row, string $why): void
    {
        $keys = ['amount' => 'PLG_SYSTEM_WEBGBOOKING_PAY_REVIEW_BODY_AMOUNT', 'mode' => 'PLG_SYSTEM_WEBGBOOKING_PAY_REVIEW_BODY_MODE', 'orphan' => 'PLG_SYSTEM_WEBGBOOKING_PAY_REVIEW_BODY_ORPHAN'];
        $this->alertStaff(
            'pay-' . $why . '-' . (int) $row->id,
            Text::sprintf('PLG_SYSTEM_WEBGBOOKING_PAY_REVIEW_SUBJECT', $this->shortDate((string) $row->booking_date), $row->booking_time),
            Text::sprintf(
                $keys[$why] ?? 'PLG_SYSTEM_WEBGBOOKING_PAY_REVIEW_BODY_SLOT',
                $this->shortDate((string) $row->booking_date),
                $row->booking_time,
                $row->customer_name,
                self::contactOf($row),
                self::formatAmount((int) $row->amount_cents, (string) $row->currency, $this->langTag()),
                (string) ($row->stripe_payment_intent ?: $row->stripe_session_id),
                (int) $row->id
            ),
            24,
            $row
        );
    }

    /** Drop one-time tokens and cache rows nobody will read again. */
    private function purgeKv(): void
    {
        try {
            $db = Factory::getContainer()->get(DatabaseInterface::class);
            $db->setQuery(
                $db->getQuery(true)->delete($db->quoteName('#__webgbooking_kv'))
                    ->where('(' . $db->quoteName('k') . ' LIKE ' . $db->quote('ret:%') . ' AND ' . $db->quoteName('updated') . ' < ' . $db->quote(Factory::getDate('-3 days')->toSql()) . ')'
                        . ' OR (' . $db->quoteName('k') . ' LIKE ' . $db->quote('decided:%') . ' AND ' . $db->quoteName('updated') . ' < ' . $db->quote(Factory::getDate('-' . (self::DECIDE_DAYS + 1) . ' days')->toSql()) . ')'
                        . ' OR (' . $db->quoteName('k') . ' LIKE ' . $db->quote('done:%') . ' AND ' . $db->quoteName('updated') . ' < ' . $db->quote(Factory::getDate('-2 days')->toSql()) . ')'
                        . ' OR (' . $db->quoteName('k') . ' LIKE ' . $db->quote('fb:%') . ' AND ' . $db->quoteName('updated') . ' < ' . $db->quote(Factory::getDate('-1 hour')->toSql()) . ')'
                        . ' OR (' . $db->quoteName('k') . ' LIKE ' . $db->quote('alert:%') . ' AND ' . $db->quoteName('updated') . ' < ' . $db->quote(Factory::getDate('-30 days')->toSql()) . ')')
            )->execute();
        } catch (\Throwable $e) {
        }
    }

    /** Hold lapsed without payment: free the slot and close the Stripe session. Returns how many were expired. */
    public function expireHolds(int $limit = 200): int
    {
        $n = 0;
        $this->purgeKv();
        try {
            $db   = Factory::getContainer()->get(DatabaseInterface::class);
            $now  = Factory::getDate()->toSql();
            $rows = $db->setQuery(
                $db->getQuery(true)->select('*')->from($db->quoteName('#__webgbooking_bookings'))
                    ->where($db->quoteName('status') . ' = ' . $db->quote('awaiting_payment'))
                    ->where($db->quoteName('hold_until') . ' < ' . $db->quote($now))
                    ->order($db->quoteName('id') . ' ASC'),
                0,
                $limit
            )->loadObjectList();
            $sk = $this->stripeSecretOpt('stripe_sk');

            foreach ($rows ?: [] as $row) {
                // The customer may have paid in the last seconds: ask Stripe before giving the slot up.
                $sid = (string) ($row->stripe_session_id ?? '');
                if ($sid !== '' && $sk !== '') {
                    $s = $this->stripeRetrieveSession($sid, $sk);
                    if ($s && ($s['payment_status'] ?? '') === 'paid') {
                        $this->finalizePaid($row, $s);
                        continue;
                    }
                    $this->stripeExpireSession($sid, $sk);
                }
                $db->setQuery(
                    $db->getQuery(true)->update($db->quoteName('#__webgbooking_bookings'))
                        ->set($db->quoteName('pending_ctx') . ' = NULL')
                        ->set($db->quoteName('status') . ' = ' . $db->quote('expired'))
                        ->set($db->quoteName('payment_status') . ' = ' . $db->quote('expired'))
                        ->set($db->quoteName('updated') . ' = ' . $db->quote($now))
                        ->where($db->quoteName('id') . ' = ' . (int) $row->id)
                        ->where($db->quoteName('status') . ' = ' . $db->quote('awaiting_payment'))
                )->execute();
                if ((int) $db->getAffectedRows() === 1) {
                    $row->status = 'expired';
                    $row->payment_status = 'expired';
                    $this->fireHook($row, 'booking.expired');
                    Events::afterStatusChange($row, 'awaiting_payment', 'web');
                }
                $n += (int) $db->getAffectedRows();
            }
        } catch (\Throwable $e) {
        }

        return $n;
    }

    /** Stripe webhook (POST, signed). Always answers JSON: 200 handled/ignored, 400 bad signature, 500 retry. */
    private function stripeWebhook(): void
    {
        $app     = $this->getApplication();
        $payload = (string) file_get_contents('php://input');
        $header  = (string) ($_SERVER['HTTP_STRIPE_SIGNATURE'] ?? '');
        $secret  = $this->stripeSecretOpt('stripe_whsec');

        if (strtoupper((string) $app->getInput()->getMethod()) !== 'POST') {
            http_response_code(405);
            $this->respond(['error' => 'method']);
        }
        if (!self::verifyStripeSignature($payload, $header, $secret)) {
            http_response_code(400);
            $this->respond(['error' => 'signature']);
        }

        $ev = json_decode($payload, true);
        if (!\is_array($ev) || empty($ev['id']) || empty($ev['type'])) {
            http_response_code(400);
            $this->respond(['error' => 'payload']);
        }

        // A test-mode event sent to a live endpoint (or the opposite) is acknowledged and ignored.
        if (!isset($ev['livemode']) || (bool) $ev['livemode'] !== $this->stripeLive()) {
            $this->respond(['received' => true, 'ignored' => 'mode']);
        }

        try {
            $db  = Factory::getContainer()->get(DatabaseInterface::class);
            $eid = (string) $ev['id'];

            $seen = (int) $db->setQuery(
                $db->getQuery(true)->select('COUNT(*)')->from($db->quoteName('#__webgbooking_stripe_events'))
                    ->where($db->quoteName('event_id') . ' = ' . $db->quote($eid))
            )->loadResult();
            if ($seen > 0) {
                $this->respond(['received' => true, 'duplicate' => true]);
            }

            $obj    = (array) ($ev['data']['object'] ?? []);
            $result = 'ignored';

            if (\in_array($ev['type'], ['checkout.session.completed', 'checkout.session.async_payment_succeeded'], true)) {
                $row = !empty($obj['id']) ? $this->bookingBySession((string) $obj['id']) : null;
                if ($row && ($obj['payment_status'] ?? '') === 'paid') {
                    $this->useSiteLanguage();
                    $result = $this->finalizePaid($row, $obj);
                    if ($result === 'busy') {
                        http_response_code(503); // nothing changed: Stripe will deliver it again
                        $this->respond(['error' => 'busy']);
                    }
                } elseif ($row) {
                    $result = 'unpaid';
                } elseif (!empty($obj['id']) && ($obj['payment_status'] ?? '') === 'paid' && (string) ($obj['metadata']['site'] ?? '') === $this->siteKey()) {
                    // Paid session of THIS site with no booking row at all (hold deleted from the admin while the customer paid).
                    $this->alertStaff(
                        'orphan-' . $obj['id'],
                        Text::_('PLG_SYSTEM_WEBGBOOKING_ALERT_ORPHAN_SUBJECT'),
                        Text::sprintf('PLG_SYSTEM_WEBGBOOKING_ALERT_ORPHAN_BODY', (string) ($obj['id']), (string) ($obj['payment_intent'] ?? ''), self::formatAmount((int) ($obj['amount_total'] ?? 0), (string) ($obj['currency'] ?? 'eur'), $this->langTag()), (string) ($obj['customer_email'] ?? $obj['customer_details']['email'] ?? '')),
                        24
                    );
                    $result = 'orphan';
                }
            } elseif (\in_array($ev['type'], ['checkout.session.expired', 'checkout.session.async_payment_failed'], true)) {
                $row = !empty($obj['id']) ? $this->bookingBySession((string) $obj['id']) : null;
                if ($row && $row->status === 'awaiting_payment') {
                    $now = Factory::getDate()->toSql();
                    $db->setQuery(
                        $db->getQuery(true)->update($db->quoteName('#__webgbooking_bookings'))
                            ->set($db->quoteName('pending_ctx') . ' = NULL')
                            ->set($db->quoteName('status') . ' = ' . $db->quote('expired'))
                            ->set($db->quoteName('payment_status') . ' = ' . $db->quote('expired'))
                            ->set($db->quoteName('updated') . ' = ' . $db->quote($now))
                            ->where($db->quoteName('id') . ' = ' . (int) $row->id)
                            ->where($db->quoteName('status') . ' = ' . $db->quote('awaiting_payment'))
                    )->execute();
                    if ((int) $db->getAffectedRows() === 1) {
                        $row->status = 'expired';
                        $row->payment_status = 'expired';
                        $this->fireHook($row, 'booking.expired');
                        Events::afterStatusChange($row, 'awaiting_payment', 'web');
                    }
                    $result = 'expired';
                }
            }

            // Recorded only after the handling went through: a crash above means Stripe retries.
            $rec = (object) ['event_id' => $eid, 'type' => mb_substr((string) $ev['type'], 0, 80), 'created' => Factory::getDate()->toSql(), 'result' => mb_substr($result, 0, 40)];
            try {
                $db->insertObject('#__webgbooking_stripe_events', $rec);
            } catch (\Throwable $e) {
                // a parallel delivery of the same event recorded it first: fine
            }

            $this->respond(['received' => true, 'result' => $result]);
        } catch (\Throwable $e) {
            http_response_code(500);
            $this->respond(['error' => 'internal']);
        }
    }

    /** Success URL: never trust the URL, re-read the session from Stripe, confirm if paid, then redirect/thank. */
    private function payReturn(string $token, string $sessionId): void
    {
        $row = $this->bookingByTokenAny($token);
        $e   = fn($s) => htmlspecialchars((string) $s, ENT_QUOTES, 'UTF-8');
        $sk  = $this->stripeSecretOpt('stripe_sk');

        if (!$row || $sessionId === '' || ($row->stripe_session_id ?? '') !== $sessionId || $sk === '') {
            $this->htmlPage(Text::_('PLG_SYSTEM_WEBGBOOKING_MANAGE_NOT_FOUND_TITLE'), '<h1>' . $e(Text::_('PLG_SYSTEM_WEBGBOOKING_MANAGE_NOT_FOUND_TITLE')) . '</h1><p class="muted">' . $e(Text::_('PLG_SYSTEM_WEBGBOOKING_MANAGE_NOT_FOUND')) . '</p>');
        }

        $s = $this->stripeRetrieveSession($sessionId, $sk);
        if ($s && ($s['payment_status'] ?? '') === 'paid' && (string) ($s['metadata']['booking_id'] ?? '') === (string) $row->id) {
            $this->useSiteLanguage();
            $this->finalizePaid($row, $s);
            $row = $this->bookingByTokenAny($token) ?: $row;
        }

        $ctx = json_decode((string) $this->kvGet('ret:' . $sessionId), true);
        $ctx = \is_array($ctx) ? $ctx : (array) json_decode((string) ($row->pending_ctx ?? ''), true);
        if (($row->payment_status ?? '') === 'paid' && !\in_array($row->status, ['needs_review', 'cancelled', 'expired', 'awaiting_payment'], true)) {
            $url = (string) ($ctx['redirect'] ?? '');
            $ga  = $this->gaPayload($row, $ctx);
            if ($url !== '' && preg_match('#^(https?://[^\s\\\\]+|/(?![/\\\\])[^\s\\\\]*)$#i', $url)) {
                if ($ga !== null) {
                    $tok = bin2hex(random_bytes(12));
                    $this->kvSet('done:' . $tok, (string) json_encode($ga));
                    $frag = '';
                    if (($h = strpos($url, '#')) !== false) {
                        $frag = substr($url, $h);
                        $url  = substr($url, 0, $h);
                    }
                    $url .= (strpos($url, '?') === false ? '?' : '&') . 'wgb_done=' . $tok . $frag;
                }
                $this->getApplication()->redirect($url);
                return;
            }
            $this->htmlPage(Text::_('PLG_SYSTEM_WEBGBOOKING_PAY_OK_TITLE'), '<h1 class="ok">' . $e(Text::_('PLG_SYSTEM_WEBGBOOKING_PAY_OK_TITLE')) . '</h1><p class="muted">' . $e(Text::_('PLG_SYSTEM_WEBGBOOKING_PAY_OK_MSG')) . '</p>' . $this->afterLinksHtml($row), $ga !== null ? $this->gaHead($ga) : '');
        }
        if (($row->payment_status ?? '') === 'paid') {
            if (\in_array((string) ($row->review_why ?? ''), ['slot', 'past'], true)) {
                // Paid after the time to pay, and the slot is gone: say so plainly, with a way to choose again.
                $this->htmlPage(Text::_('PLG_SYSTEM_WEBGBOOKING_PAY_LATE_TITLE'), '<h1>' . $e(Text::_('PLG_SYSTEM_WEBGBOOKING_PAY_LATE_TITLE')) . '</h1><p class="muted">' . $e(Text::_('PLG_SYSTEM_WEBGBOOKING_PAY_LATE_MSG')) . '</p>' . $this->backButton($row, 'PLG_SYSTEM_WEBGBOOKING_PAY_LATE_CTA'));
            }
            $this->htmlPage(Text::_('PLG_SYSTEM_WEBGBOOKING_PAY_REVIEW_TITLE'), '<h1>' . $e(Text::_('PLG_SYSTEM_WEBGBOOKING_PAY_REVIEW_TITLE')) . '</h1><p class="muted">' . $e(Text::_('PLG_SYSTEM_WEBGBOOKING_PAY_REVIEW_MSG')) . '</p>');
        }
        if ($row->status === 'expired') {
            $this->htmlPage(Text::_('PLG_SYSTEM_WEBGBOOKING_PAY_EXPIRED_TITLE'), '<h1>' . $e(Text::_('PLG_SYSTEM_WEBGBOOKING_PAY_EXPIRED_TITLE')) . '</h1><p class="muted">' . $e(Text::_('PLG_SYSTEM_WEBGBOOKING_PAY_EXPIRED_MSG')) . '</p>' . $this->backButton($row, 'PLG_SYSTEM_WEBGBOOKING_PAY_CHOOSE_AGAIN'));
        }

        $this->htmlPage(Text::_('PLG_SYSTEM_WEBGBOOKING_PAY_PENDING_TITLE'), '<h1>' . $e(Text::_('PLG_SYSTEM_WEBGBOOKING_PAY_PENDING_TITLE')) . '</h1><p class="muted">' . $e(Text::_('PLG_SYSTEM_WEBGBOOKING_PAY_PENDING_MSG')) . '</p>');
    }

    /** Cancel URL: the customer backed out of Stripe. Frees the slot (unless Stripe says it was paid meanwhile). */
    private function payCancel(string $token): void
    {
        $row = $this->bookingByTokenAny($token);
        $e   = fn($s) => htmlspecialchars((string) $s, ENT_QUOTES, 'UTF-8');
        $sk  = $this->stripeSecretOpt('stripe_sk');
        // Already past its time to pay (not the customer pressing "back" just now): the page says the time ran out.
        $wasExpired = $row && $row->status === 'expired' && ($row->payment_status ?? '') !== 'paid';

        if ($row && $row->status === 'awaiting_payment' && $sk !== '') {
            $sid = (string) ($row->stripe_session_id ?? '');
            $s   = $sid !== '' ? $this->stripeRetrieveSession($sid, $sk) : null;
            if ($s && ($s['payment_status'] ?? '') === 'paid') {
                $this->useSiteLanguage();
                $this->finalizePaid($row, $s);
                $this->payReturn($token, $sid);
                return;
            }
            if ($sid !== '') {
                $this->stripeExpireSession($sid, $sk);
            }
            $db  = Factory::getContainer()->get(DatabaseInterface::class);
            $now = Factory::getDate()->toSql();
            $db->setQuery(
                $db->getQuery(true)->update($db->quoteName('#__webgbooking_bookings'))
                    ->set($db->quoteName('pending_ctx') . ' = NULL')
                    ->set($db->quoteName('status') . ' = ' . $db->quote('expired'))
                    ->set($db->quoteName('payment_status') . ' = ' . $db->quote('expired'))
                    ->set($db->quoteName('updated') . ' = ' . $db->quote($now))
                    ->where($db->quoteName('id') . ' = ' . (int) $row->id)
                    ->where($db->quoteName('status') . ' = ' . $db->quote('awaiting_payment'))
            )->execute();
            if ((int) $db->getAffectedRows() === 1) {
                $row->status         = 'expired';
                $row->payment_status = 'expired';
                Events::afterStatusChange($row, 'awaiting_payment', 'web');
            }
        }

        if ($wasExpired) {
            $this->htmlPage(Text::_('PLG_SYSTEM_WEBGBOOKING_PAY_EXPIRED_TITLE'), '<h1>' . $e(Text::_('PLG_SYSTEM_WEBGBOOKING_PAY_EXPIRED_TITLE')) . '</h1><p class="muted">' . $e(Text::_('PLG_SYSTEM_WEBGBOOKING_PAY_EXPIRED_MSG')) . '</p>' . $this->backButton($row, 'PLG_SYSTEM_WEBGBOOKING_PAY_CHOOSE_AGAIN'));
        }
        $back = $row && !empty($row->source_url) && preg_match('#^https?://#i', (string) $row->source_url)
            ? '<p><a class="btn btn-ghost" href="' . $e($row->source_url) . '">' . $e(Text::_('PLG_SYSTEM_WEBGBOOKING_PAY_BACK')) . '</a></p>' : '';
        $this->htmlPage(Text::_('PLG_SYSTEM_WEBGBOOKING_PAY_CANCELLED_TITLE'), '<h1>' . $e(Text::_('PLG_SYSTEM_WEBGBOOKING_PAY_CANCELLED_TITLE')) . '</h1><p class="muted">' . $e(Text::_('PLG_SYSTEM_WEBGBOOKING_PAY_CANCELLED_MSG')) . '</p>' . $back);
    }

    /** True when the booking is inside the no-change window (the customer must call instead). */
    private function changeLocked(object $row): bool
    {
        return ChangePolicy::locked($row, $this->siteTz());
    }

    /**
     * What helps right after booking: the appointment in one's own calendar and the page to move it or cancel it. A
     * request still to be confirmed has no calendar links: the time is not certain yet.
     *
     * @return array<string,string>
     */
    private function afterLinks(object $row, bool $manage = true): array
    {
        $out = [];
        if ((string) $row->status === 'confirmed') {
            $out['google'] = $this->mailCalendarUrl($row);
            $out['ics']    = Uri::root() . 'index.php?option=com_ajax&group=system&plugin=webgbooking&format=raw&action=ics&token=' . rawurlencode((string) $row->manage_token);
        }
        if ($manage && !$this->changeLocked($row)) {
            $out['manage'] = $this->manageUrl($row, Uri::root());
            $out['policy'] = ChangePolicy::text(($row->payment_status ?? '') === 'paid');
        }

        return array_filter($out, 'strlen');
    }

    /** The same links on the pages this plugin prints by itself (back from the payment). */
    private function afterLinksHtml(object $row): string
    {
        $l   = $this->afterLinks($row);
        $e   = static fn($s) => htmlspecialchars((string) $s, ENT_QUOTES, 'UTF-8');
        $btn = static fn(string $url, string $key, string $x = '') => ' <a class="btn btn-ghost" href="' . $e($url) . '"' . $x . '>' . $e(Text::_('PLG_SYSTEM_WEBGBOOKING_' . $key)) . '</a>';

        return (isset($l['google']) ? '<h2>' . $e(Text::_('PLG_SYSTEM_WEBGBOOKING_AFTER_CAL')) . '</h2><p>' . $btn($l['google'], 'AFTER_GOOGLE', ' target="_blank" rel="noopener noreferrer"') . $btn($l['ics'], 'AFTER_ICS') . '</p>' : '')
            . (isset($l['manage']) ? '<h2>' . $e(Text::_('PLG_SYSTEM_WEBGBOOKING_AFTER_CHANGE')) . '</h2><p>' . $btn($l['manage'] . '#reschedule', 'AFTER_MOVE') . $btn($l['manage'] . '#cancel', 'AFTER_CANCEL') . '</p>' : '')
            . (isset($l['policy']) ? '<p class="muted">' . $e($l['policy']) . '</p>' : '');
    }

    private function icsFile(string $token): void
    {
        $row = $this->bookingByToken($token);
        $app = $this->getApplication();
        $ics = $row && (string) $row->status === 'confirmed' ? $this->buildIcs($row) : '';
        if ($ics === '') {
            $this->managePage($ics === '' && $row ? $token : '');
            return;
        }
        $app->setHeader('Content-Type', 'text/calendar; charset=utf-8', true);
        $app->setHeader('Content-Disposition', 'attachment; filename="' . Text::_('PLG_SYSTEM_WEBGBOOKING_AFTER_FILE') . '.ics"', true);
        $this->privacyHeaders($app);
        $app->sendHeaders();
        echo $ics;
        $app->close();
    }

    /**
     * Admin is deleting a booking: take its Google event away (and close an open Stripe session) first.
     *
     * @return array{google:?bool, stripe:?bool}
     */
    public function adminBeforeDelete(int $id): array
    {
        $r = ['google' => null, 'stripe' => null];
        try {
            $db  = Factory::getContainer()->get(DatabaseInterface::class);
            $row = $db->setQuery(
                $db->getQuery(true)->select('*')->from($db->quoteName('#__webgbooking_bookings'))->where($db->quoteName('id') . ' = ' . (int) $id)
            )->loadObject();
            if (!$row) {
                return $r;
            }
            if (!empty($row->google_event_id) && $row->status !== 'cancelled') {
                $r['google'] = $this->deleteGoogleEvent($row);
            }
            if ($row->status === 'awaiting_payment' && !empty($row->stripe_session_id)) {
                $r['stripe'] = $this->stripeExpireSession((string) $row->stripe_session_id, $this->stripeSecretOpt('stripe_sk'));
            }
        } catch (\Throwable $e) {
        }

        return $r;
    }

    /**
     * Save of the Options of the component (and of the plugin form, which has no options of its own any more).
     * - Stripe secrets are encrypted at rest (same AES-256-GCM scheme as the Google token). Empty box = keep the
     *   stored value, "-" = clear it.
     * - A key that does not belong to the chosen mode (live key + "test", or the opposite) is an ERROR: the key and
     *   the mode are not saved (the previous ones stay) and the admin is told.
     * - A new secret key is checked with Stripe. Restricted keys (rk_) that cannot read the account are checked with
     *   a Checkout Sessions read; if even that is refused the key is reported as "not verifiable", not rejected.
     * - "Invalidate cached configurations" raises the config epoch (see tokenFresh()).
     */
    public function onExtensionBeforeSave(Event $event): void
    {
        try {
            $a       = $event->getArguments();
            $context = (string) ($a['context'] ?? $a[0] ?? '');
            $table   = $a['subject'] ?? $a[1] ?? null;

            $isComp = $context === 'com_config.component' && \is_object($table) && ($table->element ?? '') === Settings::COMPONENT;
            $isPlg  = $context === 'com_plugins.plugin' && \is_object($table) && ($table->element ?? '') === 'webgbooking' && ($table->folder ?? '') === 'system';
            if (!$isComp && !$isPlg) {
                return;
            }

            if ($isPlg) {
                // since 0.36.0 the plugin has no options of its own: what it still holds (the old values, kept as a fallback) is never wiped by a save of its empty form
                $dbp = Factory::getContainer()->get(DatabaseInterface::class);
                $was = (string) $dbp->setQuery(
                    $dbp->getQuery(true)->select($dbp->quoteName('params'))->from($dbp->quoteName('#__extensions'))->where($dbp->quoteName('extension_id') . ' = ' . (int) ($table->extension_id ?? 0))
                )->loadResult();
                if ($was !== '') {
                    $table->params = $was;
                }

                return;
            }

            $new = json_decode((string) $table->params, true);
            if (!\is_array($new)) {
                return;
            }

            $app = $this->getApplication();
            $db  = Factory::getContainer()->get(DatabaseInterface::class);
            $old = (array) json_decode((string) $db->setQuery(
                $db->getQuery(true)->select($db->quoteName('params'))->from($db->quoteName('#__extensions'))->where($db->quoteName('extension_id') . ' = ' . (int) ($table->extension_id ?? 0))
            )->loadResult(), true);

            // the form posts what is on the screen: a box with nothing ticked posts nothing, and the options not on the screen (the
            // old email texts, a hidden switch) are not posted at all. A key that is simply missing would let the plugin's old value
            // come back, so: every field of the form has a key, and every other stored key is kept as it was.
            $fields = Settings::formFields();
            if ($fields) {
                $types = Settings::formTypes();
                foreach ($fields as $f) {
                    if (!\array_key_exists($f, $new)) {
                        // a box with nothing ticked posts nothing (a real choice: empty); any other field that did not arrive keeps the value in force (component, else the plugin's)
                        $new[$f] = ($types[$f] ?? '') === 'checkboxes' ? '' : $this->params->get($f, '');
                    }
                }
                foreach ($old as $k => $v) {
                    if (!\array_key_exists($k, $new) && !\in_array($k, $fields, true)) {
                        $new[$k] = $v;
                    }
                }
            }
            // the footer is written in an editor: only the small closed set of tags and links is stored
            if (isset($new['mail_footer']) && \is_string($new['mail_footer'])) {
                $new['mail_footer'] = FooterText::sanitize($new['mail_footer']);
            }

            // config epoch: bump on request, never lower
            // (the plugin's own value counts too: a site whose options were not copied yet must not start again from 1)
            $memo  = [];
            $prev  = function (string $k, string $def = '') use ($old, &$memo): string {
                // once per key: a clear secret is encrypted with a random IV, and two calls must give the SAME text (or an untouched secret would look changed)
                if (isset($memo[$k . '|' . $def])) {
                    return $memo[$k . '|' . $def];
                }
                $val = \array_key_exists($k, $old) ? (string) $old[$k] : (string) $this->params->get($k, $def);

                // a secret found in clear (an old copy) is never carried on in clear
                return $memo[$k . '|' . $def] = \in_array($k, SecretBox::KEYS, true) && SecretBox::isClear($val) ? SecretBox::enc(trim($val)) : $val;
            };

            // Who may change the secrets: com_config also lets in people with "core.options" only. They can change the other settings, not the secrets.
            if (!$app->getIdentity()->authorise('core.admin', Settings::COMPONENT)) {
                $touched = false;
                foreach (SecretBox::KEYS as $k) {
                    if (trim((string) ($new[$k] ?? '')) !== '') {
                        $touched = true;
                    }
                    $new[$k] = '';                                     // empty = keep what is stored (below)
                }
                if (trim((string) ($new['google_client_secret'] ?? '')) !== $prev('google_client_secret')) {
                    $touched = true;
                }
                $new['google_client_secret'] = $prev('google_client_secret');
                if ($touched) {
                    $app->enqueueMessage(Text::_('PLG_SYSTEM_WEBGBOOKING_SECRETS_ADMIN_ONLY'), 'warning');
                }
            }
            $before = [];
            foreach (SecretBox::KEYS as $k) {
                $before[$k] = $prev($k);
            }
            $epoch = max(1, (int) ($old['config_epoch'] ?? 0), (int) $this->params->get('config_epoch', 1));
            if (!empty($new['config_bump']) && (string) $new['config_bump'] === '1') {
                $epoch++;
                $app->enqueueMessage(Text::sprintf('PLG_SYSTEM_WEBGBOOKING_EPOCH_BUMPED', $epoch), 'message');
            }
            $new['config_epoch'] = $epoch;
            $new['config_bump']  = '0';

            $freshSk = '';
            $fresh   = [];
            foreach (['stripe_sk', 'stripe_whsec', 'brevo_key', 'whp1_headers', 'whp2_headers', 'whp3_headers', 'whp4_headers'] as $k) {
                $v = trim((string) ($new[$k] ?? ''));
                if ($v === '') {
                    $new[$k] = $prev($k);
                } elseif ($v === '-') {
                    $new[$k] = '';
                } elseif (strncmp($v, 'g:', 2) !== 0) {
                    $new[$k] = $this->enc($v);
                    $fresh[$k] = $v;
                    if ($k === 'stripe_sk') {
                        $freshSk = $v;
                    }
                }
            }

            // Key vs mode (the key actually in force after this save)
            $mode = (string) ($new['stripe_mode'] ?? 'test') === 'live' ? 'live' : 'test';
            $eff  = $freshSk !== '' ? $freshSk : (strncmp((string) ($new['stripe_sk'] ?? ''), 'g:', 2) === 0 ? $this->dec((string) $new['stripe_sk']) : '');
            $keyMode = preg_match('/^(sk|rk)_live_/', $eff) ? 'live' : (preg_match('/^(sk|rk)_test_/', $eff) ? 'test' : '');
            if ($freshSk !== '' && $keyMode === '') {
                $app->enqueueMessage(Text::_('PLG_SYSTEM_WEBGBOOKING_PAY_KEY_PREFIX_ERROR'), 'error');
                $new['stripe_sk'] = $prev('stripe_sk');
                $freshSk = '';
            } elseif ($keyMode !== '' && $keyMode !== $mode) {
                $app->enqueueMessage(Text::sprintf('PLG_SYSTEM_WEBGBOOKING_PAY_KEY_MODE_ERROR', $keyMode, $mode), 'error');
                $new['stripe_sk']   = $prev('stripe_sk');
                $new['stripe_mode'] = $prev('stripe_mode', 'test');
                $freshSk = '';
            }
            $table->params = (string) json_encode($new);

            // a secret that was changed or cleared here is emptied in the plugin's old copy too (only these: the others stay as a fallback)
            $rot = [];
            foreach (SecretBox::KEYS as $k) {
                if ((string) ($new[$k] ?? '') !== $before[$k]) {
                    $rot[] = $k;
                }
            }
            if ($rot) {
                Settings::clearInPlugin($db, $rot);
            }

            if ($freshSk !== '') {
                $chk = $this->checkStripeKey($freshSk);
                if ($chk['ok'] && !empty($chk['restricted'])) {
                    $app->enqueueMessage(Text::_('PLG_SYSTEM_WEBGBOOKING_PAY_KEY_OK_RESTRICTED'), 'message');
                } elseif ($chk['ok']) {
                    $app->enqueueMessage(Text::sprintf('PLG_SYSTEM_WEBGBOOKING_PAY_KEY_OK', $chk['account']), 'message');
                } elseif (!empty($chk['unverifiable'])) {
                    $app->enqueueMessage(Text::_('PLG_SYSTEM_WEBGBOOKING_PAY_KEY_UNVERIFIABLE'), 'warning');
                } else {
                    $app->enqueueMessage(Text::sprintf('PLG_SYSTEM_WEBGBOOKING_PAY_KEY_BAD', (int) $chk['code']), 'warning');
                }
            }

            // Brevo: a newly entered key is checked at once (GET /v3/account). Header profiles: only counts are shown.
            if (isset($fresh['brevo_key'])) {
                $chk = $this->checkBrevoKey($fresh['brevo_key']);
                if ($chk['ok']) {
                    $app->enqueueMessage(Text::sprintf('PLG_SYSTEM_WEBGBOOKING_BREVO_KEY_OK', $chk['account']), 'message');
                } elseif (!empty($chk['unverifiable'])) {
                    $app->enqueueMessage(Text::_('PLG_SYSTEM_WEBGBOOKING_BREVO_KEY_UNVERIFIABLE'), 'warning');
                } else {
                    $app->enqueueMessage(Text::sprintf('PLG_SYSTEM_WEBGBOOKING_BREVO_KEY_BAD', (int) $chk['code']), 'warning');
                }
            }
            foreach ([1, 2, 3, 4] as $i) {
                if (isset($fresh['whp' . $i . '_headers'])) {
                    $u = '';
                    $hs = [];
                    $app->enqueueMessage(Text::sprintf('PLG_SYSTEM_WEBGBOOKING_WHP_SAVED', (string) ($new['whp' . $i . '_name'] ?? ('#' . $i)), \count(self::parseHeaderLines($fresh['whp' . $i . '_headers'], $u, $hs))), 'message');
                }
            }
        } catch (\Throwable $e) {
        }
    }

    /**
     * Thank-you page of a PAID booking (the element's redirect URL carries ?wgb_done=<token>): the token is a
     * random, single-use, 24 h handle to {event, value, currency, transaction id}, never personal data. On the first
     * view the booking-completed event is pushed to dataLayer (+ gtag when the site defines it), then the token is gone.
     */
    public function onBeforeCompileHead(): void
    {
        try {
            $app = $this->getApplication();
            if (!$app->isClient('site')) {
                return;
            }
            $t = (string) $app->getInput()->getCmd('wgb_done', '');
            if (!preg_match('/^[a-f0-9]{24}$/', $t)) {
                return;
            }
            $raw = $this->kvGet('done:' . $t);
            if ($raw === null) {
                return;
            }
            $this->kvDelete('done:' . $t);
            $d = json_decode($raw, true);
            if (!\is_array($d) || time() - (int) ($d['t'] ?? 0) > 86400) {
                return;
            }
            $doc = $app->getDocument();
            if ($doc && method_exists($doc, 'getWebAssetManager')) {
                $doc->getWebAssetManager()->addInlineScript($this->gaScript($d));
            }
        } catch (\Throwable $e) {
        }
    }

    /** Head tags for the standalone return page: the site's GTM container or GA4 tag (if set in the options) + the event. */
    private function gaHead(array $ga): string
    {
        $gtm = trim((string) $this->params->get('gtm_id', ''));
        $g4  = trim((string) $this->params->get('ga4_id', ''));
        $h   = '';
        if (preg_match('/^GTM-[A-Z0-9]{4,12}$/', $gtm)) {
            $h .= "<script>(function(w,d,s,l,i){w[l]=w[l]||[];w[l].push({'gtm.start':new Date().getTime(),event:'gtm.js'});var f=d.getElementsByTagName(s)[0],j=d.createElement(s),dl=l!='dataLayer'?'&l='+l:'';j.async=true;j.src='https://www.googletagmanager.com/gtm.js?id='+i+dl;f.parentNode.insertBefore(j,f);})(window,document,'script','dataLayer','" . $gtm . "');</script>";
        } elseif (preg_match('/^G-[A-Z0-9]{6,14}$/', $g4)) {
            $h .= '<script async src="https://www.googletagmanager.com/gtag/js?id=' . $g4 . '"></script><script>window.dataLayer=window.dataLayer||[];function gtag(){dataLayer.push(arguments);}gtag(\'js\',new Date());gtag(\'config\',\'' . $g4 . '\');</script>';
        }

        return $h . '<script>' . $this->gaScript($ga) . '</script>';
    }

    /** The JS that reports a completed paid booking. */
    private function gaScript(array $d): string
    {
        $flags = JSON_HEX_TAG | JSON_HEX_AMP | JSON_HEX_APOS | JSON_HEX_QUOT;
        $name  = json_encode((string) $d['ev'], $flags);
        $p     = json_encode(['value' => (float) $d['value'], 'currency' => (string) $d['cur'], 'transaction_id' => (string) $d['tid']], $flags);

        return 'window.dataLayer=window.dataLayer||[];(function(){var n=' . $name . ',p=' . $p . ';var o={event:n};for(var k in p){o[k]=p[k];}window.dataLayer.push(o);if(typeof window.gtag===\'function\'){window.gtag(\'event\',n,p);}})();';
    }

    /** Event data for a confirmed paid booking, or null when it was already reported (fires once per booking). */
    private function gaPayload(object $row, array $ctx): ?array
    {
        if ($this->kvGet('ga:' . (int) $row->id) !== null) {
            return null;
        }
        $this->kvSet('ga:' . (int) $row->id, '1');
        $name = (string) ($ctx['analytics'] ?? '');
        if (!preg_match('/^[A-Za-z0-9_\-]{1,40}$/', $name)) {
            $name = 'wgb_booking_completed';
        }

        return ['ev' => $name, 'value' => round(((int) $row->amount_cents) / 100, 2), 'cur' => strtoupper((string) $row->currency), 'tid' => (string) $row->stripe_session_id, 't' => time()];
    }

    /** What the admin screens need to know about the Stripe setup (no secret ever leaves this class). */
    public function stripeStatus(): array
    {
        $sk    = $this->stripeSecretOpt('stripe_sk');
        $whsec = $this->stripeSecretOpt('stripe_whsec');

        return [
            'configured' => $sk !== '',
            'live'       => $this->stripeLive(),
            'secret_ok'  => empty($this->secretFail['stripe_sk']),
            'whsec_ok'   => empty($this->secretFail['stripe_whsec']),
            'whsec_set'  => trim((string) $this->params->get('stripe_whsec', '')) !== '',
        ];
    }

    /**
     * A signed config is honoured only for the CURRENT epoch and while younger than the plugin's lifetime.
     * Epoch: bump it (Options of the component, "Invalidate cached configurations") and every page rendered before - including
     * copies cached by Cloudflare - stops booking until it is re-rendered; use it whenever an element changes price.
     * Lifetime (default 30 days, 0 = unlimited) is the backstop: long enough to survive even a monthly Cloudflare
     * "cache everything" rule, short enough that a stale paid/free configuration cannot live forever.
     * Tokens made before 0.33.0 carry no epoch and count as epoch 1.
     */
    private function tokenFresh(array $cfg): bool
    {
        if ((int) ($cfg['v'] ?? 1) !== $this->configEpoch()) {
            return false;
        }
        $ttl = (int) $this->params->get('config_ttl_days', 30);
        if ($ttl > 0 && isset($cfg['iat']) && time() - (int) $cfg['iat'] > $ttl * 86400) {
            return false;
        }

        return true;
    }

    public function configEpoch(): int
    {
        return max(1, (int) $this->params->get('config_epoch', 1));
    }

    /**
     * The per-element config travels in the page as a form token. Since 0.34.1 it is SEALED: AES-256-GCM (key derived
     * from the site secret for this purpose only) plus an HMAC over the sealed text, format `v2.<base64>.<hmac>`.
     * The page source therefore no longer shows the webhook address, the staff recipients or the Brevo settings.
     * Cost: 28 bytes of GCM overhead on top of the same base64 growth (a typical token stays under 3 KB).
     * Tokens made before 0.34.1 (`<base64 json>.<hmac>`, readable) are still accepted, with the same epoch and
     * lifetime rules, so pages cached before the update keep booking until they expire or the epoch is bumped.
     */
    public static function sealFormToken(array $cfg, string $secret): string
    {
        $iv  = random_bytes(12);
        $tag = '';
        $ct  = openssl_encrypt((string) json_encode($cfg), 'aes-256-gcm', hash_hmac('sha256', 'webgbooking/form-token/enc/v2', $secret, true), OPENSSL_RAW_DATA, $iv, $tag);
        $b   = self::b64e($iv . $tag . $ct);

        return 'v2.' . $b . '.' . hash_hmac('sha256', 'v2.' . $b, hash_hmac('sha256', 'webgbooking/form-token/sig/v2', $secret, true));
    }

    /** Check the signature of a form token (sealed or old) and return its content, or [] when it is not ours / was altered. No freshness rule here. */
    public static function openFormToken(string $token, string $secret): array
    {
        try {
            if (strncmp($token, 'v2.', 3) === 0) {
                $parts = explode('.', substr($token, 3), 2);
                if (\count($parts) !== 2) {
                    return [];
                }
                [$b, $sig] = $parts;
                if (!hash_equals(hash_hmac('sha256', 'v2.' . $b, hash_hmac('sha256', 'webgbooking/form-token/sig/v2', $secret, true)), $sig)) {
                    return [];
                }
                $raw = self::b64d($b, true);
                if ($raw === false || \strlen($raw) < 29) {
                    return [];
                }
                $plain = openssl_decrypt(substr($raw, 28), 'aes-256-gcm', hash_hmac('sha256', 'webgbooking/form-token/enc/v2', $secret, true), OPENSSL_RAW_DATA, substr($raw, 0, 12), substr($raw, 12, 16));
                $cfg   = $plain === false ? null : json_decode($plain, true);

                return \is_array($cfg) ? $cfg : [];
            }
            if ($token === '' || strpos($token, '.') === false) {
                return [];
            }
            [$payload, $sig] = explode('.', $token, 2);
            if (!hash_equals(hash_hmac('sha256', $payload, $secret), $sig)) {
                return [];
            }
            $cfg = json_decode((string) self::b64d($payload), true);

            return \is_array($cfg) ? $cfg : [];
        } catch (\Throwable $e) {
            return [];
        }
    }

    /** Base64 helpers: the only two places of this file that encode or decode (signed tokens, encrypted secrets, Google id token). */
    private static function b64e(string $raw): string
    {
        return base64_encode($raw);
    }

    private static function b64d(string $text, bool $strict = false)
    {
        return base64_decode($text, $strict);
    }

    /** One-pass {placeholder} replacement: a value that itself contains "{cancel_url}" is NOT expanded again. */
    private static function fillTpl(string $tpl, array $map): string
    {
        return (string) preg_replace_callback('/\{[a-z_]+\}/', static fn(array $m): string => (string) ($map[$m[0]] ?? $m[0]), $tpl);
    }

    /** Verify the signed per-element actions config from the form token. Returns the array or []. */
    private function verifyForm(string $token): array
    {
        $cfg = self::openFormToken($token, (string) $this->getApplication()->get('secret'));

        return ($cfg && $this->tokenFresh($cfg)) ? $cfg : [];
    }

    /**
     * Validate and collect custom-field answers against the HMAC-signed definitions.
     * Returns a JSON string of [['l'=>label,'v'=>value], …] (or '' when there are none),
     * or boolean false if a required answer is missing/invalid (so the booking is rejected).
     *
     * @return string|false
     */
    private function collectCustomFields(array $defs, $input)
    {
        $this->wrongAnswer = '';
        if (!$defs) {
            return '';
        }

        $raw = (array) $input->post->get('custom', [], 'array');
        $out = [];

        foreach ($defs as $def) {
            if (!\is_array($def) || empty($def['name'])) {
                continue;
            }
            $name  = (string) $def['name'];
            $label = (string) ($def['label'] ?? $name);
            $type  = (string) ($def['type'] ?? 'text');
            $req   = !empty($def['required']);
            $val   = isset($raw[$name]) ? trim(strip_tags((string) $raw[$name])) : '';
            if (mb_strlen($val) > 2000) {
                $val = mb_substr($val, 0, 2000);
            }

            if ($type === 'checkbox') {
                $checked = \in_array(strtolower($val), ['1', 'on', 'true', 'yes'], true);
                if ($req && !$checked) {
                    $this->wrongAnswer = $name;

                    return false;
                }
                if ($checked) {
                    $out[] = ['l' => $label, 'v' => Text::_('JYES')];
                }
                continue;
            }

            // For a select, only accept a value that is in the signed option list.
            if ($type === 'select' && !empty($def['options']) && \is_array($def['options']) && $val !== '' && !\in_array($val, $def['options'], true)) {
                $val = '';
            }

            if ($req && $val === '') {
                $this->wrongAnswer = $name;

                return false;
            }
            if ($val !== '') {
                $out[] = ['l' => $label, 'v' => $val];
            }
        }

        return $out ? (string) json_encode($out) : '';
    }

    /** http(s) URLs only (FILTER_VALIDATE_URL alone also lets ftp:, file:, gopher: through). */
    public static function httpUrlOk(string $url): bool
    {
        // No backslash, "@" or "#": PHP and curl read them differently, which is how an address gets made to point elsewhere.
        return strpbrk($url, chr(92) . '@#') === false && (bool) preg_match('#^https?://[^\s]+$#i', $url) && filter_var($url, FILTER_VALIDATE_URL) !== false;
    }

    /** Where the element's webhook points, kept on the booking for the later events. No secrets: the profile is a name. */
    private function hookCfgJson(array $actions): string
    {
        $wh = (array) ($actions['webhook'] ?? []);
        $on = !empty($wh['on']);

        return (string) json_encode([
            'url'     => ($on && !empty($wh['url'])) ? (string) $wh['url'] : '',
            'method'  => $on ? (string) ($wh['method'] ?? '') : '',
            'profile' => $on ? (string) ($wh['profile'] ?? '') : '',
        ]);
    }

    /**
     * A header profile saved in the Options of the component (Integrations tab): a NAME the element refers to, and behind it
     * the headers with their secrets (encrypted, never sent back to any form, never put in the page markup).
     * One "Header: value" per line. Optional lines: "URL: https://..." (the only address the headers go to) and
     * "HOSTS: a.example.com, b.example.com" (further hosts an element may point at while using this profile).
     * Returns ['url', 'headers', 'hosts', 'found', 'ok']: `ok` is false when the name is unknown or the stored
     * secret cannot be decrypted (a rotated Joomla secret): the caller must then send NOTHING.
     */
    private function webhookProfile(string $name): array
    {
        $out  = ['url' => '', 'headers' => [], 'hosts' => [], 'found' => false, 'ok' => false];
        $name = trim($name);
        if ($name === '') {
            return $out;
        }
        for ($i = 1; $i <= 4; $i++) {
            if (strcasecmp(trim((string) $this->params->get('whp' . $i . '_name', '')), $name) !== 0) {
                continue;
            }
            $out['found']   = true;
            $raw            = $this->stripeSecretOpt('whp' . $i . '_headers');
            $out['ok']      = empty($this->secretFail['whp' . $i . '_headers']);
            $out['headers'] = self::parseHeaderLines($raw, $out['url'], $out['hosts']);
            break;
        }

        return $out;
    }

    /** Parse the profile lines. Invalid or forbidden header lines are skipped. $url and $hosts receive the URL: and HOSTS: lines. */
    public static function parseHeaderLines(string $raw, string &$url = '', array &$hosts = []): array
    {
        $out = [];
        foreach (preg_split('/\r\n|\r|\n/', $raw) ?: [] as $line) {
            $line = trim($line);
            if ($line === '' || strpos($line, ':') === false) {
                continue;
            }
            [$h, $v] = array_map('trim', explode(':', $line, 2));
            if (strcasecmp($h, 'url') === 0) {
                if (self::httpUrlOk($v)) {
                    $url = $v;
                }
                continue;
            }
            if (strcasecmp($h, 'hosts') === 0) {
                foreach (preg_split('/[\s,;]+/', strtolower($v)) ?: [] as $host) {
                    if ($host !== '' && preg_match('/^[a-z0-9.-]{1,253}$/', $host)) {
                        $hosts[] = $host;
                    }
                }
                continue;
            }
            if (
                !preg_match('/^[A-Za-z0-9-]{1,60}$/', $h) || $v === '' || \strlen($v) > 1000 || preg_match('/[[:cntrl:]]/', $v)
                || \in_array(strtolower($h), ['host', 'content-length', 'content-type', 'transfer-encoding', 'connection', 'accept-encoding'], true)
            ) {
                continue;
            }
            if (\count($out) >= 6) {
                break;
            }
            $out[$h] = $v;
        }

        return $out;
    }

    /** The JSON a webhook receives (the same keys for every event; `event` says which one it is). */
    private function hookPayload(object $row, string $event, array $extra = []): array
    {
        return $extra + [
            'event'       => $event,
            'id'          => (int) $row->id,
            'date'        => $row->booking_date,
            'time'        => $row->booking_time,
            'name'        => $row->customer_name,
            'email'       => $row->customer_email,
            'phone'       => $row->customer_phone,
            'guest'       => $row->guest_email,
            'notes'       => $row->notes,
            'meeting_url' => $row->meeting_url,
            'status'      => $row->status,
            'location'    => $this->rowLocation($row),
            'duration'    => $this->rowDuration($row),
            'event_name'  => (string) ($row->event_name ?? ''),
            'payment_status' => (string) ($row->payment_status ?? ''),
            'amount'      => isset($row->amount_cents) && $row->amount_cents !== null ? round(((int) $row->amount_cents) / 100, 2) : null,
            'currency'    => (string) ($row->currency ?? ''),
            'custom'      => $this->customMap($row),
        ];
    }

    /** Is this IP a public, routable address? Loopback, private, link-local, CGNAT, documentation and multicast ranges are not. */
    public static function ipIsPublic(string $ip): bool
    {
        if (!filter_var($ip, FILTER_VALIDATE_IP)) {
            return false;
        }
        if (stripos($ip, '::ffff:') === 0) {                       // IPv4 written inside IPv6
            $v4 = substr($ip, 7);
            if (!filter_var($v4, FILTER_VALIDATE_IP, FILTER_FLAG_IPV4)) {
                return false;
            }
            $ip = $v4;
        }
        if (!filter_var($ip, FILTER_VALIDATE_IP, FILTER_FLAG_NO_PRIV_RANGE | FILTER_FLAG_NO_RES_RANGE)) {
            return false;
        }
        foreach (['0.0.0.0/8', '100.64.0.0/10', '127.0.0.0/8', '169.254.0.0/16', '192.0.0.0/24', '192.0.2.0/24', '198.18.0.0/15', '198.51.100.0/24', '203.0.113.0/24', '224.0.0.0/3',
            '::/96', '64:ff9b::/96', '64:ff9b:1::/48', '2002::/16', 'fec0::/10', '100::/64', '2001:db8::/32', 'fc00::/7', 'fe80::/10', 'ff00::/8'] as $cidr) {
            if (self::ipInCidr($ip, $cidr)) {
                return false;
            }
        }

        return true;
    }

    /**
     * Where a customer-chosen URL really points, checked at the moment of the call: the host is resolved HERE, every
     * address must be public, and the caller connects to that very address (so a DNS answer that changes between
     * the check and the connection, "DNS rebinding", gets nothing). Credentials in the URL are refused.
     * Returns ['host', 'port', 'ip'] or null when the target is not allowed.
     * The hidden option `webhook_allow_private` = 1 exists only for the test kit (its mock receiver lives on 127.0.0.1).
     */
    private function safeTarget(string $url): ?array
    {
        $u = parse_url($url);
        if (!\is_array($u) || empty($u['host']) || isset($u['user']) || isset($u['pass'])) {
            return null;
        }
        $scheme = strtolower((string) ($u['scheme'] ?? ''));
        if (!\in_array($scheme, ['http', 'https'], true)) {
            return null;
        }
        $host = strtolower(trim((string) $u['host'], '[]'));
        $port = (int) ($u['port'] ?? ($scheme === 'https' ? 443 : 80));
        $ips  = [];
        if (filter_var($host, FILTER_VALIDATE_IP)) {
            $ips = [$host];
        } else {
            // IPv4 through the system resolver (the same one curl uses, so /etc/hosts and local DNS rules count), IPv6 through DNS.
            $ips = (array) @gethostbynamel($host);
            foreach ((array) @dns_get_record($host, DNS_AAAA) as $r) {
                $ips[] = (string) ($r['ipv6'] ?? '');
            }
            $ips = array_values(array_unique(array_filter($ips)));
        }
        if (!$ips) {
            return null;
        }
        if ((string) $this->params->get('webhook_allow_private', '') !== '1') {
            foreach ($ips as $ip) {
                if (!self::ipIsPublic($ip)) {
                    return null;
                }
            }
        }
        usort($ips, static fn($x, $y) => (strpos($x, ':') !== false) <=> (strpos($y, ':') !== false));   // IPv4 first

        return ['host' => $host, 'port' => $port, 'ip' => $ips[0]];
    }

    /**
     * HTTP client of the Joomla framework (Joomla\Http), with what the CMS client added on top: the user agent of Joomla, the certificate bundle shipped with
     * Joomla (never the one of the host) and the proxy of the Global Configuration. Same timeouts, headers and errors as before: the callers did not change.
     *
     * @param   array<string,mixed>      $options   transport options
     * @param   string|string[]|null     $adapters  transports to try, null = the available ones
     * @param   bool                     $proxy     false = never the proxy of the Global Configuration (the client of the webhooks: it connects to the address that was checked, a proxy would resolve the name again)
     */
    private function httpClient(array $options = [], $adapters = null, bool $proxy = true): FrameworkHttp
    {
        $options += [
            'userAgent'     => (new Version())->getUserAgent('Joomla', true, false),
            'curl.certpath' => CaBundle::getBundledCaBundlePath(),
        ];
        $app = Factory::getApplication();
        if ($proxy && $app->get('proxy_enable') && \function_exists('curl_init')) {
            $curl = (array) ($options['transport.curl'] ?? []);
            $curl[CURLOPT_PROXY] = $app->get('proxy_host') . ':' . $app->get('proxy_port');
            if ($user = $app->get('proxy_user')) {
                $curl[CURLOPT_PROXYUSERPWD] = $user . ':' . $app->get('proxy_pass');
            }
            $options['transport.curl'] = $curl;
        }

        return (new HttpFactory())->getHttp($options, $adapters);
    }

    /** An HTTP client that connects to the address safeTarget() approved, and never follows a redirect. */
    private function pinnedHttp(array $pin, array $curl = [])
    {
        // The address pin (CURLOPT_RESOLVE) only exists in the curl transport: never fall back to the stream one.
        if (!function_exists('curl_init')) {
            return null;
        }
        $ip = strpos($pin['ip'], ':') !== false ? '[' . $pin['ip'] . ']' : $pin['ip'];

        return $this->httpClient([
            'follow_location' => false,
            'transport.curl'  => [
                CURLOPT_RESOLVE        => [$pin['host'] . ':' . $pin['port'] . ':' . $ip],
                CURLOPT_PROXY          => '',   // no proxy, not even the one of the environment: a proxy would resolve the name again and the pinned address would be ignored
                CURLOPT_PROTOCOLS      => CURLPROTO_HTTP | CURLPROTO_HTTPS,
                CURLOPT_REDIR_PROTOCOLS => CURLPROTO_HTTPS,
            ] + $curl,
        ], ['curl'], false);
    }

    /** A webhook that must not be sent: say why in the log (Italian, no values), tell the staff once, and answer 'refused' (not worth a retry). */
    private function hookRefuse(object $row, string $event, string $why): string
    {
        $this->wlog(Text::sprintf('PLG_SYSTEM_WEBGBOOKING_LOG_HOOK_REFUSED', $event, (int) $row->id, $why));
        $this->alertStaff(
            'hookcfg' . (int) $row->id,
            Text::_('PLG_SYSTEM_WEBGBOOKING_ALERT_HOOKCFG_SUBJECT'),
            Text::sprintf('PLG_SYSTEM_WEBGBOOKING_ALERT_HOOKCFG_BODY', (int) $row->id, $event, $why),
            24,
            $row
        );

        return 'refused';
    }

    /**
     * Deliver one webhook call. $cfg = ['url', 'method', 'profile'] as stored on the booking (url may be empty).
     * The header-profile rule (a profile's secrets never go to an address its owner did not name):
     *  - the headers of a profile go ONLY to the profile's own address (its "URL:" line), to a host listed in its
     *    "HOSTS:" line, or, for the plugin-wide profile, to the plugin-wide webhook address;
     *  - an element with its own address and a profile that does not allow it sends nothing (refused, staff told);
     *  - a profile that is named but missing or undecryptable sends nothing (no fall back to another address);
     *  - with headers the address must be https.
     * Every address must also pass safeTarget() (no internal networks) and redirects are never followed.
     * Returns true (delivered, or nothing to deliver), false (transport error, 429 or 5xx: worth a retry) or
     * 'refused' (a configuration problem a retry cannot fix, already logged and mailed to the staff).
     */
    private function hookSend(object $row, string $event, array $cfg, array $extra = [])
    {
        try {
            $profName = trim((string) ($cfg['profile'] ?? ''));
            $elUrl    = trim((string) ($cfg['url'] ?? ''));
            $gUrl     = trim((string) $this->params->get('booking_webhook', ''));
            $gName    = trim((string) $this->params->get('booking_webhook_profile', ''));
            $headers  = [];
            $url      = '';

            if ($profName !== '') {
                $prof = $this->webhookProfile($profName);
                if (!$prof['ok']) {
                    return $this->hookRefuse($row, $event, Text::sprintf('PLG_SYSTEM_WEBGBOOKING_WHY_PROFILE_MISSING', mb_substr($profName, 0, 40)));
                }
                $isGlobal = $gName !== '' && strcasecmp($profName, $gName) === 0;
                $url      = $elUrl !== '' ? $elUrl : ($prof['url'] !== '' ? $prof['url'] : ($isGlobal ? $gUrl : ''));
                if ($url === '') {
                    return $this->hookRefuse($row, $event, Text::sprintf('PLG_SYSTEM_WEBGBOOKING_WHY_PROFILE_NOURL', mb_substr($profName, 0, 40)));
                }
                $host = strtolower((string) parse_url($url, PHP_URL_HOST));
                if (!($url === $prof['url'] || ($host !== '' && \in_array($host, $prof['hosts'], true)) || ($isGlobal && $url === $gUrl))) {
                    return $this->hookRefuse($row, $event, Text::sprintf('PLG_SYSTEM_WEBGBOOKING_WHY_PROFILE_OTHER', mb_substr($profName, 0, 40)));
                }
                $headers = $prof['headers'];
            } elseif ($elUrl !== '') {
                $url = $elUrl;                                   // the element's own address: no profile, no secret headers
            } else {
                $url = $gUrl;                                    // the plugin-wide webhook and its profile
                if ($gName !== '') {
                    $g = $this->webhookProfile($gName);
                    if (!$g['ok']) {
                        return $this->hookRefuse($row, $event, Text::sprintf('PLG_SYSTEM_WEBGBOOKING_WHY_GLOBAL_MISSING', mb_substr($gName, 0, 40)));
                    }
                    if ($url === '') {
                        $url = $g['url'];
                    }
                    $headers = $g['headers'];
                }
            }
            if ($url === '') {
                return true;                                     // nothing configured: nothing to deliver
            }
            if (!self::httpUrlOk($url)) {
                return $this->hookRefuse($row, $event, Text::_('PLG_SYSTEM_WEBGBOOKING_WHY_BADURL'));
            }
            if ($headers && stripos($url, 'https://') !== 0) {
                return $this->hookRefuse($row, $event, Text::_('PLG_SYSTEM_WEBGBOOKING_WHY_HTTPS'));
            }
            $pin = $this->safeTarget($url);
            if ($pin === null) {
                return $this->hookRefuse($row, $event, Text::_('PLG_SYSTEM_WEBGBOOKING_WHY_INTERNAL'));
            }

            $method = strtoupper(trim((string) ($cfg['method'] ?? '')) !== '' ? (string) $cfg['method'] : (string) $this->params->get('booking_webhook_method', 'POST'));
            $data   = $this->hookPayload($row, $event, $extra);
            $http   = $this->pinnedHttp($pin);
            if ($http === null) {
                return $this->hookRefuse($row, $event, Text::_('PLG_SYSTEM_WEBGBOOKING_WHY_NOCURL'));
            }
            if ($method === 'GET') {
                $sep  = strpos($url, '?') === false ? '?' : '&';
                $resp = $http->get($url . $sep . http_build_query($data), $headers, 8);
            } else {
                $resp = $http->post($url, json_encode($data), $headers + ['Content-Type' => 'application/json'], 8);
            }
            $code = self::httpCode($resp);
            if ($code >= 300 && $code < 400) {
                $this->wlog(Text::sprintf('PLG_SYSTEM_WEBGBOOKING_LOG_HOOK_REDIRECT', $code, $event, (int) $row->id));
            } elseif ($code >= 400 && $code < 500 && $code !== 429) {
                $this->wlog(Text::sprintf('PLG_SYSTEM_WEBGBOOKING_LOG_HOOK_4XX', $code, $event, (int) $row->id));
            }

            return $code < 500 && $code !== 429;
        } catch (\Throwable $e) {
            return false;
        }
    }

    /**
     * Tell the webhook about something that happened to a booking AFTER it was created (moved, cancelled,
     * confirmed, expired). A failed delivery goes to a small outbox (kv `hq:`, at most 200 entries) that the scheduled
     * task retries.
     */
    private function fireHook(object $row, string $event, array $extra = []): void
    {
        try {
            $cfg = json_decode((string) ($row->hook_cfg ?? ''), true);
            if ($this->hookSend($row, $event, \is_array($cfg) ? $cfg : [], $extra) === false) {
                $db = Factory::getContainer()->get(DatabaseInterface::class);
                if ((int) $db->setQuery($db->getQuery(true)->select('COUNT(*)')->from($db->quoteName('#__webgbooking_kv'))->where($db->quoteName('k') . ' LIKE ' . $db->quote('hq:%')))->loadResult() >= 200) {
                    $this->wlog(Text::sprintf('PLG_SYSTEM_WEBGBOOKING_LOG_HOOK_QUEUE_FULL', $event, (int) $row->id));

                    return;
                }
                $this->kvSet('hq:' . (int) $row->id . ':' . preg_replace('/[^a-z.]/', '', $event) . ':' . bin2hex(random_bytes(3)), (string) json_encode(['id' => (int) $row->id, 'event' => $event, 'extra' => $extra, 'tries' => 1, 'at' => time()]));
            }
        } catch (\Throwable $e) {
        }
    }

    /** Redeliver the webhook calls that failed (backoff 2, 4, 6 ... minutes, at most 8 tries, at most 40 s of work per run). Returns how many were sent. */
    private function retryHooks(int $limit = 20): int
    {
        $n  = 0;
        $t0 = microtime(true);
        try {
            $db   = Factory::getContainer()->get(DatabaseInterface::class);
            $rows = $db->setQuery(
                $db->getQuery(true)->select($db->quoteName(['k', 'v']))->from($db->quoteName('#__webgbooking_kv'))
                    ->where($db->quoteName('k') . ' LIKE ' . $db->quote('hq:%'))->order($db->quoteName('updated') . ' ASC'),
                0,
                $limit
            )->loadObjectList();

            foreach ($rows ?: [] as $r) {
                if (microtime(true) - $t0 > 40) {
                    break;                                   // the rest waits for the next run: the task never hangs on a slow receiver
                }
                $q = json_decode((string) $r->v, true);
                if (!\is_array($q) || empty($q['id'])) {
                    $this->kvDelete((string) $r->k);
                    continue;
                }
                $tries = (int) ($q['tries'] ?? 1);
                if (time() - (int) ($q['at'] ?? 0) < $tries * 120) {
                    continue;
                }
                $row = $db->setQuery($db->getQuery(true)->select('*')->from($db->quoteName('#__webgbooking_bookings'))->where($db->quoteName('id') . ' = ' . (int) $q['id']))->loadObject();
                if (!$row) {
                    $this->kvDelete((string) $r->k);
                    continue;
                }
                $cfg = json_decode((string) ($row->hook_cfg ?? ''), true);
                $res = $this->hookSend($row, (string) $q['event'], \is_array($cfg) ? $cfg : [], (array) ($q['extra'] ?? []));
                if ($res === true) {
                    $this->kvDelete((string) $r->k);
                    $n++;
                } elseif ($res === 'refused') {
                    $this->kvDelete((string) $r->k);         // a configuration problem: already logged and mailed
                } elseif ($tries >= 8) {
                    $this->kvDelete((string) $r->k);
                    $this->wlog(Text::sprintf('PLG_SYSTEM_WEBGBOOKING_LOG_HOOK_GAVEUP', (string) $q['event'], (int) $q['id']));
                    $this->alertStaff('hookfail' . (int) $q['id'] . $q['event'], Text::_('PLG_SYSTEM_WEBGBOOKING_ALERT_HOOK_SUBJECT'), Text::sprintf('PLG_SYSTEM_WEBGBOOKING_ALERT_HOOK_BODY', (int) $q['id'], (string) $q['event']), 24, $row);
                } else {
                    $q['tries'] = $tries + 1;
                    $q['at']    = time();
                    $this->kvSet((string) $r->k, (string) json_encode($q));
                }
            }
        } catch (\Throwable $e) {
        }

        return $n;
    }

    // ------------------------------------------------------------------------------------------------
    // Brevo (native): the booker as a contact, optionally on a list, with double opt-in when they ticked the newsletter
    // ------------------------------------------------------------------------------------------------

    /** A phone number in E.164 (+39...), or '' when it cannot be made into one with confidence. */
    public static function e164(string $phone, string $defaultCc = '39'): string
    {
        $d = preg_replace('/[^\d+]/', '', trim($phone));
        if ($d === '' || strpos((string) $d, '+', 1) !== false) {
            return '';
        }
        if (strncmp($d, '00', 2) === 0) {
            $d = '+' . substr($d, 2);
        }
        if ($d[0] !== '+') {
            $cc = preg_replace('/\D/', '', $defaultCc);
            if ($cc === '') {
                return '';
            }
            // Italian numbers keep their leading 0 (landlines); elsewhere a single trunk 0 is dropped.
            $d = '+' . $cc . ($cc === '39' ? $d : preg_replace('/^0/', '', $d));
        }

        return preg_match('/^\+[1-9]\d{7,14}$/', $d) ? $d : '';
    }

    /** Brevo attributes for a booking: first name / surname / SMS + "ATTRIBUTE=Question label" mappings. Visitor input is cleaned first. */
    private function brevoAttributes(object $row, string $mapping): array
    {
        $attr = static fn(string $v, string $def): string => strtoupper(preg_replace('/[^A-Za-z0-9_]/', '', trim($v) !== '' ? $v : $def));
        $aFirst = $attr((string) $this->params->get('brevo_attr_first', ''), 'NOME');
        $aLast  = $attr((string) $this->params->get('brevo_attr_last', ''), 'COGNOME');
        $aSms   = $attr((string) $this->params->get('brevo_attr_sms', ''), 'SMS');

        // What the visitor typed is stored by Brevo and may reach mailing templates: no markup, a short length, and no
        // links or addresses in the name fields (the usual way of smuggling a message into someone else's inbox).
        $clean = static fn(string $v, int $max): string => mb_substr(trim((string) preg_replace('/\s+/u', ' ', strip_tags($v))), 0, $max);
        $nameOk = static fn(string $v): bool => $v !== '' && !preg_match('/@|:\/\/|www\.|\b[a-z0-9-]+\.(com|net|org|it|io|ru|xyz|info|biz|me|co|eu|dev|app|top|site|online|link|click|cn|tk)\b/iu', $v);

        $out   = [];
        $parts = explode(' ', $clean((string) $row->customer_name, 190), 2);
        $first = $clean($parts[0], 60);
        $last  = $clean((string) ($parts[1] ?? ''), 60);
        if ($aFirst !== '' && $nameOk($first)) {
            $out[$aFirst] = $first;
        }
        if ($aLast !== '' && $nameOk($last)) {
            $out[$aLast] = $last;     // the first word is the name, the rest the surname (De Luca, Dalla Chiesa ...)
        }
        $sms = self::e164((string) $row->customer_phone, (string) $this->params->get('brevo_default_cc', '39'));
        if ($aSms !== '' && $sms !== '') {
            $out[$aSms] = $sms;
        }

        $answers = [];
        foreach ($this->customMap($row) as $label => $value) {
            $answers[mb_strtolower(trim((string) $label))] = (string) $value;
        }
        foreach (preg_split('/\r\n|\r|\n/', $mapping) ?: [] as $line) {
            if (strpos($line, '=') === false) {
                continue;
            }
            [$name, $label] = array_map('trim', explode('=', $line, 2));
            $name = strtoupper($name);
            $v    = $clean($answers[mb_strtolower($label)] ?? '', 200);
            if (preg_match('/^[A-Z][A-Z0-9_]{0,49}$/', $name) && $v !== '') {
                $out[$name] = $v;
            }
        }

        return $out;
    }

    /** One Brevo API call. Returns [http code, decoded body]. Throws on a transport error (the caller retries). */
    private function brevoCall(string $method, string $path, ?array $body, string $key): array
    {
        $http = $this->httpClient();
        $h    = ['api-key' => $key, 'accept' => 'application/json', 'Content-Type' => 'application/json'];
        $url  = 'https://api.brevo.com' . $path;
        $resp = $method === 'GET' ? $http->get($url, $h, 15) : $http->post($url, (string) json_encode($body), $h, 15);
        $data = json_decode(self::httpBody($resp), true);

        return [self::httpCode($resp), \is_array($data) ? $data : []];
    }

    /** Check a Brevo API key (GET /v3/account). ['ok' => bool, 'account' => string, 'code' => int, 'unverifiable' => bool]. */
    public function checkBrevoKey(string $key): array
    {
        try {
            [$code, $data] = $this->brevoCall('GET', '/v3/account', null, $key);
            if ($code === 200) {
                return ['ok' => true, 'account' => mb_substr((string) ($data['companyName'] ?? $data['email'] ?? ''), 0, 80), 'code' => 200];
            }

            return ['ok' => false, 'code' => $code, 'unverifiable' => $code >= 500 || $code === 429];
        } catch (\Throwable $e) {
            return ['ok' => false, 'code' => 0, 'unverifiable' => true];
        }
    }

    private function brevoFail(object $row, string $why): void
    {
        $this->wlog(Text::sprintf('PLG_SYSTEM_WEBGBOOKING_LOG_BREVO_FAIL', (int) $row->id, $why));
        $this->alertStaff(
            'brevo' . (int) $row->id,
            Text::_('PLG_SYSTEM_WEBGBOOKING_ALERT_BREVO_SUBJECT'),
            Text::sprintf('PLG_SYSTEM_WEBGBOOKING_ALERT_BREVO_BODY', (int) $row->id, $row->customer_name, $row->customer_email, $why),
            12,
            $row
        );
    }

    /**
     * The booker in Brevo, under these rules (the visitor chose nothing but the tick, and the tick only counts when the
     * element really shows the newsletter box):
     *  - ticked AND the element has lists: subscribe THROUGH Brevo's double opt-in (doubleOptinConfirmation). Without the
     *    DOI template there is no subscription at all: error in the log and an email to the staff;
     *  - otherwise, when the element says "every booking" (or the box was ticked but there are no lists): the contact is
     *    created WITHOUT any list and an existing contact is left untouched (no overwrite: anyone can type anyone's email);
     *  - otherwise nothing.
     * Returns ok | skip | error (permanent, already logged and mailed to the staff) | retry (Brevo or the network is down).
     */
    private function brevoSync(object $row, array $bv, bool $newsletter): string
    {
        try {
            $lists     = array_values(array_unique(array_filter(array_map('intval', (array) ($bv['lists'] ?? [])), static fn($i) => $i > 0)));
            $subscribe = $newsletter && $lists;
            if (!$subscribe && !(($bv['when'] ?? 'newsletter') === 'always' || $newsletter)) {
                return 'skip';
            }
            if (!self::hasMail($row)) {
                return 'skip';   // a contact of Brevo is an email
            }
            $key = $this->stripeSecretOpt('brevo_key');
            if ($key === '') {
                $this->brevoFail($row, Text::_('PLG_SYSTEM_WEBGBOOKING_WHY_BREVO_NOKEY'));

                return 'error';
            }
            $attrs = $this->brevoAttributes($row, (string) ($bv['attrs'] ?? ''));

            if ($subscribe) {
                $doi = (array) ($bv['doi'] ?? []);
                if ((int) ($doi['template'] ?? 0) < 1) {
                    $this->brevoFail($row, Text::_('PLG_SYSTEM_WEBGBOOKING_WHY_BREVO_NODOI'));

                    return 'error';
                }
                [$code, $data] = $this->brevoCall('POST', '/v3/contacts/doubleOptinConfirmation', [
                    'email'          => $row->customer_email,
                    'attributes'     => (object) $attrs,
                    'includeListIds' => $lists,
                    'templateId'     => (int) $doi['template'],
                    'redirectionUrl' => (string) (($doi['redirect'] ?? '') !== '' ? $doi['redirect'] : $this->siteRoot()),
                ], $key);
            } else {
                [$code, $data] = $this->brevoCall('POST', '/v3/contacts', ['email' => $row->customer_email, 'attributes' => (object) $attrs], $key);
                if ($code === 400 && ($data['code'] ?? '') === 'duplicate_parameter') {
                    return 'ok';                           // already a contact: left exactly as it is
                }
            }

            if ($code >= 200 && $code < 300) {
                return 'ok';
            }
            if ($code === 429 || $code >= 500) {
                $this->wlog(Text::sprintf('PLG_SYSTEM_WEBGBOOKING_LOG_BREVO_RETRY', $code, (int) $row->id));

                return 'retry';
            }
            $msg = mb_substr((string) preg_replace('/[^\p{L}\p{N} .,:;()\/\'_-]/u', '', (string) ($data['message'] ?? '')), 0, 200);
            if ($code === 401 || $code === 403) {
                $this->brevoFail($row, Text::sprintf('PLG_SYSTEM_WEBGBOOKING_WHY_BREVO_KEYREFUSED', $code));
            } else {
                $this->brevoFail($row, Text::sprintf('PLG_SYSTEM_WEBGBOOKING_WHY_BREVO_HTTP', $code, ($msg !== '' ? ' (' . $msg . ')' : '')));
            }

            return 'error';
        } catch (\Throwable $e) {
            $this->wlog(Text::sprintf('PLG_SYSTEM_WEBGBOOKING_LOG_BREVO_DOWN', (int) $row->id));

            return 'retry';
        }
    }

    // ------------------------------------------------------------------------------------------------
    // Google Sheet copy (0.36.1): header, id column O, update on every change, removal on delete.
    // One scope (spreadsheets) as before; no Drive. Every write finds the row by the booking id in column O at that very
    // moment (a remembered row number would be wrong as soon as another row is removed) and runs under a named lock, so two
    // changes of the same row never cross. Rows written before 0.36.1 have no id: they are left as they are.
    // ------------------------------------------------------------------------------------------------

    /** The 15 cells of a booking: A..N as before, O = booking id. */
    private function sheetValues(object $row): array
    {
        $customCol = [];
        foreach ($this->customAnswers($row) as $it) {
            $customCol[] = $it['l'] . ': ' . $it['v'];
        }

        // Neutralise spreadsheet formula injection: any visitor value starting with = + - @ (or a
        // control char) is treated by Sheets as a live formula. Prefix such cells with an apostrophe.
        $safe = static function ($v): string {
            $v = (string) $v;

            return ($v !== '' && \in_array($v[0], ['=', '+', '-', '@', "\t", "\r", "\n"], true)) ? "'" . $v : $v;
        };

        return array_map($safe, [
            $row->created, $row->booking_date, $row->booking_time,
            $row->customer_name, $row->customer_email, (string) $row->customer_phone,
            (string) $row->guest_email, (string) $row->notes, $row->status, (string) $row->meeting_url,
            implode(' | ', $customCol),
            $this->rowLocation($row), (string) $this->rowDuration($row), (string) ($row->event_name ?? ''),
            (string) (int) $row->id,
        ]);
    }

    /** Header row, in the language of the site. */
    private function sheetHeader(): array
    {
        $out = [];
        foreach (['CREATED', 'DATE', 'TIME', 'NAME', 'EMAIL', 'PHONE', 'GUEST', 'NOTES', 'STATUS', 'MEETING', 'ANSWERS', 'PLACE', 'DURATION', 'EVENT', 'ID'] as $k) {
            $out[] = Text::_('PLG_SYSTEM_WEBGBOOKING_SHEET_H_' . $k);
        }

        return $out;
    }

    /** One Sheets API call. @return array{0:int,1:array,2:string} status (0 = transport error), decoded body, raw body */
    private function sheetReq(string $method, string $url, string $token, ?array $body = null): array
    {
        try {
            $h    = ['Authorization' => 'Bearer ' . $token, 'Content-Type' => 'application/json'];
            $http = $this->httpClient();
            if ($method === 'GET') {
                $resp = $http->get($url, $h, 10);
            } elseif ($method === 'PUT') {
                $resp = $http->put($url, json_encode($body), $h, 10);
            } else {
                $resp = $http->post($url, json_encode($body ?? new \stdClass()), $h, 10);
            }
            $raw = self::httpBody($resp);

            return [self::httpCode($resp), json_decode($raw, true) ?: [], $raw];
        } catch (\Throwable $e) {
            return [0, [], ''];
        }
    }

    /** Remember why Google refused (a kind, never Google's own text) for the Google page; log without values. */
    private function sheetFail(int $code, string $raw): string
    {
        $kind = 'other';
        if (stripos($raw, 'SERVICE_DISABLED') !== false || stripos($raw, 'accessNotConfigured') !== false || stripos($raw, 'has not been used in project') !== false) {
            $kind = 'api_disabled';
        } elseif ($code === 403) {
            $kind = 'denied';
        } elseif ($code === 404) {
            $kind = 'notfound';
        } elseif ($code === 400) {
            $kind = 'badrange';
        } elseif ($code === 0 || $code === 429 || $code >= 500) {
            $kind = 'down';
        }
        $this->kvSet('sheet_err', (string) json_encode(['kind' => $kind, 'at' => time()]));
        $this->wlog(Text::sprintf('PLG_SYSTEM_WEBGBOOKING_LOG_SHEET_FAIL', $code, $kind));

        return 'retry';
    }

    /** A Sheets call worked: a warning left by an earlier failure is no longer true. */
    private function sheetOk(): string
    {
        if ($this->kvGet('sheet_err') !== null) {
            $this->kvDelete('sheet_err');
        }

        return 'ok';
    }

    /**
     * Do one thing on the Sheet under a named lock.
     * $mode: 'upsert' (creation: update the row if the id is already there, else append, with a header on an empty tab),
     *        'update' (a change: rewrite the row of that id, nothing if it is not there), 'delete' (remove the row of that id).
     * Returns ok | skip (nothing configured, or no such row/booking: nothing to do) | retry.
     */
    private function sheetRun(string $mode, int $id, array $ids = []): string
    {
        try {
            $db   = Factory::getContainer()->get(DatabaseInterface::class);
            $lock = $this->lockName($db, 'sheet');
            if (!$this->acquireLock($db, $lock)) {
                return 'retry';
            }
            try {
                return $this->sheetRunLocked($db, $mode, $id, $ids);
            } finally {
                $this->releaseLock($db, $lock);
            }
        } catch (\Throwable $e) {
            return 'retry';
        }
    }

    private function sheetRunLocked($db, string $mode, int $id, array $ids = []): string
    {
        $g = $db->setQuery($db->getQuery(true)->select('*')->from($db->quoteName('#__webgbooking_google')))->loadObject();
        // Sheet chosen in the component (Google page) → fallback to the plugin param.
        $sheetId = $g ? (trim((string) ($g->sheet_id ?? '')) ?: trim((string) $this->params->get('google_sheet_id', ''))) : '';
        if ($sheetId === '') {
            return 'skip';
        }
        if (empty($g->refresh_token)) {
            // a Sheet is set but Google is disconnected: a removal must not be forgotten (it waits, then the staff is told), a rewrite has nobody to write to
            return $mode === 'delete' ? $this->sheetFail(0, '') : 'skip';
        }
        if ($this->googleCopy()) {
            return 'skip';
        }

        $row = null;
        if ($mode !== 'delete' && $mode !== 'header') {
            // always the booking as it is NOW, never the copy a slow request carried around
            $row = $db->setQuery($db->getQuery(true)->select('*')->from($db->quoteName('#__webgbooking_bookings'))->where($db->quoteName('id') . ' = ' . (int) $id))->loadObject();
            if (!$row) {
                return 'skip';
            }
        }

        $token = '';
        try {
            $token = $this->googleAccessToken((string) $g->refresh_token);
        } catch (\Throwable $e) {
        }
        if ($token === '') {
            return $this->sheetFail(0, '');
        }

        $tab  = trim((string) ($g->sheet_tab ?? ''));
        $base = 'https://sheets.googleapis.com/v4/spreadsheets/' . rawurlencode($sheetId);
        $rng  = static fn(string $a1): string => rawurlencode(($tab !== '' ? "'" . str_replace("'", "''", $tab) . "'!" : '') . $a1);

        if ($mode === 'header') {
            return $this->sheetHeaderEnsure($base, $rng, $token, $tab);
        }

        // where is this booking? (column O, now). Raw values: a column the admin formatted (thousands separator ...) still compares as the number it is
        [$c, $d, $raw] = $this->sheetReq('GET', $base . '/values/' . $rng('O:O') . '?valueRenderOption=UNFORMATTED_VALUE', $token);
        if ($c < 200 || $c >= 300) {
            return $this->sheetFail($c, $raw);
        }
        $want  = array_map('strval', $mode === 'delete' ? $ids : [$id]);
        $found = [];
        foreach ((array) ($d['values'] ?? []) as $i => $cells) {
            $v = ((array) $cells)[0] ?? '';
            $v = (\is_int($v) || \is_float($v)) && (float) (int) $v === (float) $v ? (string) (int) $v : (string) $v;
            if ($v !== '' && \in_array($v, $want, true)) {
                $found[] = $i + 1;
            }
        }

        if ($mode === 'delete') {
            if (!$found) {
                return $this->sheetOk();
            }
            [$c, $d, $raw] = $this->sheetReq('GET', $base . '?fields=' . rawurlencode('sheets.properties(sheetId,title,index)'), $token);
            if ($c < 200 || $c >= 300) {
                return $this->sheetFail($c, $raw);
            }
            $gid = null;
            foreach ((array) ($d['sheets'] ?? []) as $s) {
                $p = (array) ($s['properties'] ?? []);
                if (($tab === '' && (int) ($p['index'] ?? 0) === 0) || ($tab !== '' && (string) ($p['title'] ?? '') === $tab)) {
                    $gid = (int) ($p['sheetId'] ?? 0);
                    break;
                }
            }
            if ($gid === null) {
                return $this->sheetFail(400, '');
            }
            $reqs = [];
            foreach (array_reverse($found) as $n) {      // from the bottom: the rows above do not move
                $reqs[] = ['deleteDimension' => ['range' => ['sheetId' => $gid, 'dimension' => 'ROWS', 'startIndex' => $n - 1, 'endIndex' => $n]]];
            }
            [$c, , $raw] = $this->sheetReq('POST', $base . ':batchUpdate', $token, ['requests' => $reqs]);

            return ($c >= 200 && $c < 300) ? $this->sheetOk() : $this->sheetFail($c, $raw);
        }

        $vals = $this->sheetValues($row);
        if ($found) {
            foreach ($found as $n) {       // normally one row; a duplicate (never meant to exist) is brought up to date too
                [$c, , $raw] = $this->sheetReq('PUT', $base . '/values/' . $rng('A' . $n . ':O' . $n) . '?valueInputOption=USER_ENTERED', $token, ['majorDimension' => 'ROWS', 'values' => [$vals]]);
                if ($c < 200 || $c >= 300) {
                    return $this->sheetFail($c, $raw);
                }
            }

            return $this->sheetOk();
        }
        if ($mode === 'update') {
            return 'skip';       // an older row without id, or one never written: left alone, no error
        }

        // append; on a completely empty tab (first three rows empty) the header goes first, in the same call
        [$c, $d, $raw] = $this->sheetReq('GET', $base . '/values/' . $rng('A1:O3'), $token);
        if ($c < 200 || $c >= 300) {
            return $this->sheetFail($c, $raw);
        }
        $empty = true;
        foreach ((array) ($d['values'] ?? []) as $r) {
            foreach ((array) $r as $cell) {
                if (trim((string) $cell) !== '') {
                    $empty = false;
                }
            }
        }
        $rows = $empty ? [$this->sheetHeader(), $vals] : [$vals];
        [$c, , $raw] = $this->sheetReq('POST', $base . '/values/' . $rng('A1') . ':append?valueInputOption=USER_ENTERED&insertDataOption=INSERT_ROWS', $token, ['values' => $rows]);

        return ($c >= 200 && $c < 300) ? $this->sheetOk() : $this->sheetFail($c, $raw);
    }

    /** What the last header check found (read by adminSheetHeader): written | inserted | present | foreign | '' */
    private string $sheetHdr = '';

    /**
     * The header, when the Sheet is chosen in the component (0.36.2). Looks at row 1 of the tab:
     *  - empty                          -> write the header there (written)
     *  - already OUR header (A1 is one of our labels, any language) -> nothing (present)
     *  - a booking row (A1 a date-time, or an id in O1 and no label) -> ONE row is inserted on top and the header written in it; the data
     *    below is not touched (inserted). Rows are found by id in column O, so the shift is harmless
     *  - anything else (a header written by the user)               -> nothing (foreign)
     * Saving twice never adds a second row: after the first time A1 is our label.
     */
    private function sheetHeaderEnsure(string $base, callable $rng, string $token, string $tab): string
    {
        $this->sheetHdr = '';
        [$c, $d, $raw] = $this->sheetReq('GET', $base . '/values/' . $rng('A1:O1') . '?valueRenderOption=UNFORMATTED_VALUE', $token);
        if ($c < 200 || $c >= 300) {
            return $this->sheetFail($c, $raw);
        }
        $cells = array_values((array) (((array) ($d['values'] ?? []))[0] ?? []));
        $a1    = $cells[0] ?? '';
        $o1    = $cells[14] ?? '';
        $any   = false;
        foreach ($cells as $x) {
            if (trim((string) $x) !== '') {
                $any = true;
            }
        }
        $hdr = $this->sheetHeader();
        $put = function () use ($base, $rng, $token, $hdr): string {
            [$c2, , $raw2] = $this->sheetReq('PUT', $base . '/values/' . $rng('A1:O1') . '?valueInputOption=USER_ENTERED', $token, ['majorDimension' => 'ROWS', 'values' => [$hdr]]);

            return ($c2 >= 200 && $c2 < 300) ? '' : $this->sheetFail($c2, $raw2);
        };

        if (!$any) {
            if ($put() !== '') {
                return 'retry';
            }
            $this->sheetHdr = 'written';

            return $this->sheetOk();
        }

        // our first label in every language we ship (the sheet may have been written while the site spoke the other one)
        $labels = [Text::_('PLG_SYSTEM_WEBGBOOKING_SHEET_H_CREATED')];
        foreach (['it-IT', 'en-GB'] as $l) {
            $f = JPATH_PLUGINS . '/system/webgbooking/language/' . $l . '/plg_system_webgbooking.ini';
            $v = is_file($f) ? (@parse_ini_file($f, false, INI_SCANNER_RAW)['PLG_SYSTEM_WEBGBOOKING_SHEET_H_CREATED'] ?? '') : '';
            if ($v !== '') {
                $labels[] = trim((string) $v, '"');
            }
        }
        if (\is_string($a1) && \in_array(trim($a1), $labels, true)) {
            $this->sheetHdr = 'present';

            return $this->sheetOk();
        }

        $isDate = (\is_int($a1) || \is_float($a1) || (\is_string($a1) && is_numeric($a1))) ? ((float) $a1 >= 36526) : (\is_string($a1) && preg_match('/^\d{1,4}[-\/.]\d{1,2}[-\/.]\d{1,4}/', trim($a1)) === 1);
        $isId   = (\is_int($o1) || \is_float($o1)) ? ((float) (int) $o1 === (float) $o1 && (float) $o1 > 0) : (\is_string($o1) && ctype_digit(trim($o1)) && trim($o1) !== '');
        if (!$isDate && !($isId && trim((string) $a1) !== '' && $a1 !== null)) {
            $this->sheetHdr = 'foreign';

            return $this->sheetOk();
        }

        // a booking is in row 1: one row on top, then the header in it
        [$c, $d, $raw] = $this->sheetReq('GET', $base . '?fields=' . rawurlencode('sheets.properties(sheetId,title,index)'), $token);
        if ($c < 200 || $c >= 300) {
            return $this->sheetFail($c, $raw);
        }
        $gid = null;
        foreach ((array) ($d['sheets'] ?? []) as $s) {
            $p = (array) ($s['properties'] ?? []);
            if (($tab === '' && (int) ($p['index'] ?? 0) === 0) || ($tab !== '' && (string) ($p['title'] ?? '') === $tab)) {
                $gid = (int) ($p['sheetId'] ?? 0);
                break;
            }
        }
        if ($gid === null) {
            return $this->sheetFail(400, '');
        }
        [$c, , $raw] = $this->sheetReq('POST', $base . ':batchUpdate', $token, ['requests' => [['insertDimension' => ['range' => ['sheetId' => $gid, 'dimension' => 'ROWS', 'startIndex' => 0, 'endIndex' => 1], 'inheritFromBefore' => false]]]]);
        if ($c < 200 || $c >= 300) {
            return $this->sheetFail($c, $raw);
        }
        if ($put() !== '') {
            return 'retry';        // the empty row on top is there: saving again finds it empty and writes the header in it
        }
        $this->sheetHdr = 'inserted';

        return $this->sheetOk();
    }

    /**
     * Called when the Sheet is saved in the component: make sure the tab has the header. Never throws.
     * Returns written | inserted | present | foreign | nosheet | error. A Google error is recorded as a kind (Google page), never as text.
     */
    public function adminSheetHeader(): string
    {
        try {
            $this->sheetHdr = '';
            $res = $this->sheetRun('header', 0);
            if ($res === 'retry') {
                return 'error';
            }
            if ($res === 'skip') {
                return 'nosheet';
            }

            return $this->sheetHdr !== '' ? $this->sheetHdr : 'error';
        } catch (\Throwable $e) {
            return 'error';
        }
    }

    /** Append the booking as a row to a configured Google Sheet. True when written or when no Sheet is configured. */
    private function appendToSheet(object $row): bool
    {
        return \in_array($this->sheetRun('upsert', (int) $row->id), ['ok', 'skip'], true);
    }

    /** Mark (or clear) "this booking's Sheet row must be rewritten" in `fx_steps`; the scheduled task redoes it with a backoff. */
    private function sheetMark(int $id, bool $needed, int $tries = 0, string $state = 'needed'): void
    {
        try {
            $db  = Factory::getContainer()->get(DatabaseInterface::class);
            $cur = $db->setQuery($db->getQuery(true)->select($db->quoteName('fx_steps'))->from($db->quoteName('#__webgbooking_bookings'))->where($db->quoteName('id') . ' = ' . (int) $id))->loadResult();
            if ($cur === null) {
                return;
            }
            $steps = json_decode((string) $cur, true);
            $steps = \is_array($steps) ? $steps : [];
            $before = json_encode($steps);
            if ($needed) {
                $steps['sheet_sync']  = $state;
                $steps['sheet_tries'] = $tries;
                $steps['sheet_at']    = time();
            } else {
                unset($steps['sheet_sync'], $steps['sheet_tries'], $steps['sheet_at']);
            }
            if (json_encode($steps) !== $before) {
                $db->setQuery($db->getQuery(true)->update($db->quoteName('#__webgbooking_bookings'))->set($db->quoteName('fx_steps') . ' = ' . $db->quote((string) json_encode($steps ?: new \stdClass())))->where($db->quoteName('id') . ' = ' . (int) $id))->execute();
            }
        } catch (\Throwable $e) {
        }
    }

    /** The booking changed: rewrite its Sheet row now; if Google says no, remember it and let the task retry. Never throws, never blocks the change. */
    private function sheetSync(int $id): void
    {
        try {
            $this->sheetMark($id, $this->sheetRun('update', $id) === 'retry');
        } catch (\Throwable $e) {
        }
    }

    /** Admin changed the status of these bookings without going through the engine (completed, no-show, pending...). */
    public function adminSheetSync(array $ids): void
    {
        // a long list never holds the request: the first few are rewritten now, the others are marked and the task does them
        foreach (array_values($ids) as $i => $id) {
            if ($i < 5) {
                $this->sheetSync((int) $id);
            } else {
                $this->sheetMark((int) $id, true);
            }
        }
    }

    /**
     * These bookings are being deleted: their Sheet rows go too (personal data), in ONE pass (one read, one batch of removals, however
     * many bookings). If Google fails the removals are queued (kv `sq:`, only the id) and redone by the task.
     * Returns ok | queued (Google said no: it will be redone) | nosheet (no Sheet set: nothing to remove here).
     */
    public function adminSheetRemove(array $ids): string
    {
        $ids = array_values(array_filter(array_map('intval', $ids), static fn($i) => $i > 0));
        if (!$ids) {
            return 'nosheet';
        }
        try {
            $res = $this->sheetRun('delete', 0, $ids);
            if ($res === 'retry') {
                foreach ($ids as $id) {
                    $this->kvSet('sq:' . $id . ':' . bin2hex(random_bytes(3)), (string) json_encode(['id' => $id, 'tries' => 1, 'at' => time()]));
                }

                return 'queued';
            }

            return $res === 'skip' ? 'nosheet' : 'ok';
        } catch (\Throwable $e) {
            return 'queued';
        }
    }

    /** Redo the Sheet writes that failed: rewrites marked in `fx_steps` and queued removals. Backoff 2, 4, 6 ... minutes, 10 tries, then the staff is told. */
    private function retrySheet(int $limit = 20): int
    {
        $n  = 0;
        $t0 = microtime(true);
        try {
            $db   = Factory::getContainer()->get(DatabaseInterface::class);
            $rows = $db->setQuery(
                $db->getQuery(true)->select($db->quoteName(['id', 'fx_steps']))->from($db->quoteName('#__webgbooking_bookings'))
                    ->where($db->quoteName('fx_steps') . ' LIKE ' . $db->quote('%"sheet_sync"%'))
                    ->where($db->quoteName('fx_steps') . ' NOT LIKE ' . $db->quote('%"sheet_sync"%failed%')),
                0,
                $limit
            )->loadObjectList();
            foreach ($rows ?: [] as $r) {
                if (microtime(true) - $t0 > 40) {
                    break;
                }
                $st    = json_decode((string) $r->fx_steps, true);
                if (($st['sheet_sync'] ?? '') !== 'needed') {
                    continue;
                }
                $tries = (int) ($st['sheet_tries'] ?? 0) + 1;
                if (time() - (int) ($st['sheet_at'] ?? 0) < $tries * 120) {
                    continue;
                }
                if ($this->sheetRun('update', (int) $r->id) !== 'retry') {
                    $this->sheetMark((int) $r->id, false);
                    $n++;
                } elseif ($tries >= 10) {
                    $this->sheetMark((int) $r->id, true, $tries, 'failed');
                    $this->wlog(Text::sprintf('PLG_SYSTEM_WEBGBOOKING_LOG_SHEET_GAVEUP', (int) $r->id));
                    $this->alertStaff('sheetsync' . (int) $r->id, Text::_('PLG_SYSTEM_WEBGBOOKING_ALERT_SHEET_SUBJECT'), Text::sprintf('PLG_SYSTEM_WEBGBOOKING_ALERT_SHEET_BODY', (int) $r->id), 24);
                } else {
                    $this->sheetMark((int) $r->id, true, $tries);
                }
            }

            $q = $db->setQuery(
                $db->getQuery(true)->select($db->quoteName(['k', 'v']))->from($db->quoteName('#__webgbooking_kv'))->where($db->quoteName('k') . ' LIKE ' . $db->quote('sq:%')),
                0,
                $limit
            )->loadObjectList();
            foreach ($q ?: [] as $r) {
                if (microtime(true) - $t0 > 40) {
                    break;
                }
                $j = json_decode((string) $r->v, true);
                if (!\is_array($j) || empty($j['id'])) {
                    $this->kvDelete((string) $r->k);
                    continue;
                }
                $tries = (int) ($j['tries'] ?? 1);
                if (time() - (int) ($j['at'] ?? 0) < $tries * 120) {
                    continue;
                }
                if ($this->sheetRun('delete', 0, [(int) $j['id']]) !== 'retry') {
                    $this->kvDelete((string) $r->k);
                    $n++;
                } elseif ($tries >= 10) {
                    $this->kvDelete((string) $r->k);
                    $this->wlog(Text::sprintf('PLG_SYSTEM_WEBGBOOKING_LOG_SHEET_GAVEUP', (int) $j['id']));
                    $this->alertStaff('sheetdel' . (int) $j['id'], Text::_('PLG_SYSTEM_WEBGBOOKING_ALERT_SHEETDEL_SUBJECT'), Text::sprintf('PLG_SYSTEM_WEBGBOOKING_ALERT_SHEETDEL_BODY', (int) $j['id']), 24);
                } else {
                    $j['tries'] = $tries + 1;
                    $j['at']    = time();
                    $this->kvSet((string) $r->k, (string) json_encode($j));
                }
            }
        } catch (\Throwable $e) {
        }

        return $n;
    }

    /** Forward a consented subscriber to the configured newsletter webhook (admin-set URL). True when sent or not configured. */
    private function newsletterSignup(object $row): bool
    {
        try {
            $url = trim((string) $this->params->get('newsletter_webhook', ''));
            if ($url === '' || !self::httpUrlOk($url)) {
                return true;
            }

            $pin = $this->safeTarget($url);
            if ($pin === null) {
                $this->wlog(Text::_('PLG_SYSTEM_WEBGBOOKING_LOG_NL_INTERNAL'));

                return true;
            }
            $http = $this->pinnedHttp($pin);
            if ($http === null) {
                $this->wlog(Text::_('PLG_SYSTEM_WEBGBOOKING_LOG_NL_NOCURL'));

                return true;
            }
            $resp = $http->post(
                $url,
                json_encode([
                    'email'  => $row->customer_email,
                    'name'   => $row->customer_name,
                    'phone'  => $row->customer_phone,
                    'source' => 'webgbooking',
                    'date'   => $row->booking_date,
                ]),
                ['Content-Type' => 'application/json'],
                8
            );

            return self::httpCode($resp) < 500;
        } catch (\Throwable $e) {
            return false;
        }
    }

    /**
     * Confirmation emails. $parts: all | customer | staff. Each part is independent so a retry can redo only the
     * one that failed. Returns true when every requested part went out (or had nothing to send).
     */
    private function notify(object $row, bool $reschedule = false, string $parts = 'all'): bool
    {
        $ok = true;

        try {
            $config = $this->getApplication()->getConfig();
            $admin  = trim((string) $this->params->get('notify_email', '')) ?: (string) $config->get('mailfrom');
            $mf     = Factory::getContainer()->get(MailerFactoryInterface::class);
            $this->rootFrom($row);
            $manageUrl = $this->manageUrl($row);

            $dateFmt = $row->booking_date;
            try {
                $dateFmt = (new \DateTime($row->booking_date))->format('d/m/Y');
            } catch (\Throwable $e) {
            }

            if ($parts === 'all' || $parts === 'customer') {
                try {
                    $this->notifyCustomer($row, $reschedule, $mf, $manageUrl, $dateFmt);
                } catch (\Throwable $e) {
                    $ok = false;
                    $this->wlog(Text::sprintf('PLG_SYSTEM_WEBGBOOKING_LOG_MAIL_FAILED', 'customer', (int) $row->id));
                }
            }
            if ($parts === 'all' || $parts === 'guest') {
                try {
                    $this->notifyGuest($row, $reschedule, $mf, $dateFmt);
                } catch (\Throwable $e) {
                    $ok = false;
                    $this->wlog(Text::sprintf('PLG_SYSTEM_WEBGBOOKING_LOG_MAIL_FAILED', 'guest', (int) $row->id));
                }
            }
            if ($parts === 'all' || $parts === 'staff') {
                try {
                    $this->notifyStaff($row, $mf, $manageUrl, $dateFmt, $admin, $reschedule);
                } catch (\Throwable $e) {
                    $ok = false;
                    $this->wlog(Text::sprintf('PLG_SYSTEM_WEBGBOOKING_LOG_MAIL_FAILED', 'staff', (int) $row->id));
                }
            }
        } catch (\Throwable $e) {
            return false;
        }

        return $ok;
    }

    /**
     * Until 0.34.1 the builder showed an Italian email text as the default of the customer and staff body fields, and saved it
     * when the element was stored. That text is the OLD default: it is fixed Italian, says "confirmed" even for a booking waiting
     * for confirmation and has no payment line. A body that is exactly that text (whitespace, quote style and entities forgiven)
     * is treated as empty, so the element takes the current translated default. Any edited text is left alone.
     */
    private static function isLegacyDefaultBody(string $body): bool
    {
        if (trim($body) === '') {
            return false;
        }
        $b = html_entity_decode($body, ENT_QUOTES | ENT_HTML5, 'UTF-8');
        $b = str_replace('"', "'", $b);
        $b = (string) preg_replace('/<br\s*\/?>/i', '<br>', $b);
        $b = (string) preg_replace('/\s+/u', ' ', $b);
        $b = (string) preg_replace('/>\s+</', '><', $b);

        return \in_array(md5(trim($b)), ['dcc4ea0bdf679aff87a7dea35287626d', 'f406d3e589bc3a2f0123a0a21097ad3e'], true);
    }

    /** Customer email. */
    private function notifyCustomer(object $row, bool $reschedule, $mf, string $manageUrl, string $dateFmt): void
    {
        if (!self::hasMail($row)) {
            return;
        }
        $ics      = $this->buildIcs($row, $reschedule ? 'REQUEST' : 'PUBLISH');
        $cv       = $this->custView($row);                 // date and time as the customer sees them (their zone)
        $dateFmt  = $this->rowDateFmt($cv);

        // ---- Customer email action (and invited guest). Skipped if the action is off. ----
        if ($reschedule || ($row->_custOn ?? true)) {
            $isRequest = false;
            if ($reschedule) {
                $subject = $this->custSubject($cv, 'rescheduled');
                $bodyTpl = '';
            } else {
                $elSub      = (string) ($row->emailSubjectTpl ?? '');
                $elBody     = (string) ($row->emailBodyTpl ?? '');
                if (self::isLegacyDefaultBody($elBody)) {
                    $elBody = '';
                }
                $isRequest  = (string) ($row->status ?? '') === 'pending';
                $subjectTpl = $elSub !== '' ? $elSub : (trim((string) $this->params->get('email_subject', '')) ?: Text::_($isRequest ? 'PLG_SYSTEM_WEBGBOOKING_EMAIL_CUSTOMER_SUBJECT_REQUEST' : 'PLG_SYSTEM_WEBGBOOKING_EMAIL_CUSTOMER_SUBJECT'));
                $ownSubject = $elSub !== '' || trim((string) $this->params->get('email_subject', '')) !== '';
                $subject    = ($ownSubject || $isRequest)
                    ? self::fillTpl($subjectTpl, ['{name}' => $row->customer_name, '{date}' => $dateFmt, '{time}' => $cv->booking_time])
                    : $this->custSubject($cv, 'confirmed');
                $bodyTpl    = $elBody !== '' ? $elBody : trim((string) $this->params->get('email_body', ''));
            }
            if ($bodyTpl !== '') {
                // a text written in the old per-element or plugin field: shown as before, inside the default layout
                $this->sendLayout($mf, $row->customer_email, $subject, $this->customerMail($row, $reschedule ? 'rescheduled' : ($isRequest ? 'request' : 'confirmed'), $manageUrl, $dateFmt, $bodyTpl), $ics);
            } else {
                $key = $reschedule ? 'customer_rescheduled' : ($isRequest ? 'customer_request' : 'customer_confirmed');
                $x   = ['manageUrl' => $manageUrl];
                if (!$reschedule && !empty($ownSubject)) {
                    $x['subject'] = $subject;             // a subject written in the old fields still wins
                }
                $this->sendComposed($mf, $row->customer_email, $this->composeEmail($key, $row, $x), $ics);
            }

        }
    }

    /** Invited guest: a distinct email WITHOUT the cancel link/token and without the customer's phone. */
    private function notifyGuest(object $row, bool $reschedule, $mf, string $dateFmt): void
    {
        if (empty($row->guest_email) || !($reschedule || ($row->_custOn ?? true))) {
            return;
        }
        $icsGuest = $this->buildIcs($row, $reschedule ? 'REQUEST' : 'PUBLISH', true);
        $this->sendComposed($mf, $row->guest_email, $this->composeEmail('guest_invite', $row, ['manageUrl' => '']), $icsGuest);
    }

    /** Keep only valid addresses of a comma separated list (max 500 chars). */
    private function cleanRecipients(string $list): string
    {
        $ok = [];
        foreach (explode(',', $list) as $a) {
            $a = trim($a);
            if ($a !== '' && filter_var($a, FILTER_VALIDATE_EMAIL)) {
                $ok[] = $a;
            }
        }

        return mb_substr(implode(', ', $ok), 0, 500);
    }

    /**
     * Who the staff emails of this booking go to: the recipient(s) of the element it was made from (stored on the
     * booking, so reschedule, cancellation and alerts reach the same people as the "new booking" email), else the
     * plugin Notify e-mail, else the site sender.
     */
    private function staffRecipients(?object $row = null): array
    {
        $own = $this->cleanRecipients((string) ($row->staff_to ?? ($row->_staffTo ?? '')));
        if ($own !== '') {
            return array_map('trim', explode(',', $own));
        }
        $admin = trim((string) $this->params->get('notify_email', '')) ?: (string) $this->getApplication()->getConfig()->get('mailfrom');

        return $admin !== '' ? [$admin] : [];
    }

    /** Staff email: per-element HTML template, or the plain default. */
    private function notifyStaff(object $row, $mf, string $manageUrl, string $dateFmt, string $admin, bool $moved = false): void
    {
        if (!($row->_staffOn ?? true)) {
            return;
        }
        $tos = $this->staffRecipients($row);
        if (!$tos) {
            return;
        }
        $sSubTpl = (string) ($row->_staffSubject ?? '');
        $sSub    = $moved
            ? $this->staffSubject($row, 'moved')
            : ($sSubTpl !== '' ? self::fillTpl($sSubTpl, ['{name}' => $row->customer_name, '{date}' => $dateFmt, '{time}' => $row->booking_time]) : $this->staffSubject($row, 'new'));
        $sBody = $moved ? '' : (string) ($row->_staffBody ?? '');
        if (self::isLegacyDefaultBody($sBody)) {
            $sBody = '';
        }
        if ($sBody !== '') {
            $this->sendLayout($mf, $tos, $sSub, $this->staffMail($row, $moved ? 'moved' : 'new', $manageUrl, $dateFmt, $sBody));

            return;
        }
        $x = ['manageUrl' => $manageUrl];
        if (!$moved && $sSubTpl !== '') {
            $x['subject'] = $sSub;
        }
        $this->sendComposed($mf, $tos, $this->composeEmail($moved ? 'staff_moved' : 'staff_new', $row, $x));
    }

    /** Self-service management URL (cancel / future reschedule), authorised by the per-booking token. */
    private function manageUrl(object $row, string $root = ''): string
    {
        if ($root === '') {
            $root = $this->siteRoot();
        }

        return $root . 'index.php?option=com_ajax&group=system&plugin=webgbooking&format=html&action=manage&token=' . rawurlencode((string) $row->manage_token);
    }

    // ------------------------------------------------------------------------------------------------
    // Emails: ONE layout for all of them (Mail/EmailLayout.php). The functions below only say WHAT goes in.
    // ------------------------------------------------------------------------------------------------

    /** Address of the site; from the scheduler or the command line there is no web request, so the address stored with the booking is used. */
    private string $rootHint = '';

    private function siteRoot(): string
    {
        // who decides from the email is not signed in: the emails that follow do not take the address from that request
        if ($this->deciding && ($root = $this->trustedRoot()) !== '') {
            return $root;
        }
        try {
            return Uri::root();
        } catch (\Throwable $e) {
            return $this->rootHint;
        }
    }

    /** Remember the site address saved on a booking (reminder_cfg.root) for emails sent outside a web request. */
    private function rootFrom(object $row): void
    {
        $cfg = json_decode((string) ($row->reminder_cfg ?? ''), true);
        if (\is_array($cfg) && !empty($cfg['root'])) {
            $this->rootHint = (string) $cfg['root'];
        }
    }

    /** Branding from the Options of the component. Neutral by default: no logo, blue accent, the site name. */
    private function mailBrand(): array
    {
        $accent = EmailLayout::hex((string) $this->params->get('mail_color', ''), '#2b59c3');

        return [
            'name'      => trim((string) $this->params->get('mail_business_name', '')) ?: (trim((string) $this->getApplication()->get('sitename', '')) ?: 'WebG Booking'),
            'logo'      => $this->mediaUrl((string) $this->params->get('mail_logo', '')),
            'logo_dark' => $this->mediaUrl((string) $this->params->get('mail_logo_dark', '')),
            'color'     => $accent,
            'button'    => EmailLayout::hex((string) $this->params->get('mail_button_color', ''), $accent),
            'footer'    => FooterText::sanitize((string) $this->params->get('mail_footer', '')),
            'logo_pos'     => $this->params->get('mail_logo_pos', 'left') === 'center' ? 'center' : 'left',
            'header_style' => $this->params->get('mail_header_style', 'band') === 'rule' ? 'rule' : 'band',
            'footer_out'   => (int) $this->params->get('mail_footer_out', 0) === 1,
            'line'         => EmailLayout::hex((string) $this->params->get('mail_line_color', ''), ''),
            'link'         => EmailLayout::hex((string) $this->params->get('mail_link_color', ''), ''),
            'text'         => EmailLayout::hex((string) $this->params->get('mail_text_color', ''), ''),
            'footer_color' => EmailLayout::hex((string) $this->params->get('mail_footer_color', ''), ''),
            'site_url'  => $this->siteRoot(),
        ];
    }

    /** Address of an image chosen with the media field ("images/logo.png#joomlaImage://..."): https/http as is, a path under the site root. */
    private function mediaUrl(string $v): string
    {
        $v = trim(explode('#', $v, 2)[0]);
        if ($v === '') {
            return '';
        }
        if (preg_match('#^https?://[^\s"<>]+$#i', $v)) {
            return $v;
        }
        if (preg_match('#^[A-Za-z0-9_./ %()-]+$#', $v) && strpos($v, '..') === false) {
            return $this->siteRoot() . str_replace(' ', '%20', ltrim($v, '/'));
        }

        return '';
    }

    /** Date for subjects and alerts in the order of the site language (28/10/2026; 10/28/2026 only for US English), instead of the stored 2026-10-28. */
    // ------------------------------------------------------------------------------------------------
    // The editable emails (0.35.3): ready-made text per email and language, differences stored in #__webgbooking_emailtexts
    // ------------------------------------------------------------------------------------------------

    /** What this site changed in one email, in one language: field => text (empty when nothing was changed). */
    public function emailOverride(string $key, string $tag): array
    {
        static $cache = [];
        $ck = $key . '|' . $tag;
        if (!isset($cache[$ck])) {
            $cache[$ck] = [];
            try {
                $db  = Factory::getContainer()->get(DatabaseInterface::class);
                $raw = $db->setQuery(
                    $db->getQuery(true)->select($db->quoteName('data'))->from($db->quoteName('#__webgbooking_emailtexts'))
                        ->where($db->quoteName('email_key') . ' = ' . $db->quote($key))->where($db->quoteName('lang') . ' = ' . $db->quote($tag))
                )->loadResult();
                $arr = json_decode((string) $raw, true);
                if (\is_array($arr)) {
                    foreach (EmailTemplates::fields($key) as $f) {
                        if (isset($arr[$f]) && \is_string($arr[$f])) {
                            $cache[$ck][$f] = $arr[$f];
                        }
                    }
                }
            } catch (\Throwable $e) {
                // no table yet (a site that has not run the update): the ready-made texts are used
            }
        }

        return $cache[$ck];
    }

    /** The texts an email is written with: the ready-made ones of the language, with what the site changed on top. $override replaces the stored ones (preview). */
    private function emailFields(string $key, ?array $override = null): array
    {
        $tag = $this->langTag();
        $f   = EmailTemplates::defaults($key);
        foreach (($override ?? $this->emailOverride($key, $tag)) as $k => $v) {
            if (isset($f[$k]) && trim((string) $v) !== '') {
                $f[$k] = (string) $v;
            }
        }

        return $f;
    }

    /** Placeholder values (plain text) of an email. $v is the row as the reader sees it (custView for the customer), $orig the stored row. */
    private function emailVars(string $key, object $v, object $orig, array $x): array
    {
        $P      = 'PLG_SYSTEM_WEBGBOOKING_';
        $who    = EmailTemplates::group($key);
        $day    = $this->mailDay((string) $v->booking_date);
        $tzId   = !empty($v->_tz) ? (string) $v->_tz : $this->siteTz();
        $event  = $this->eventLabel($v);
        $host   = $this->hostName();
        $manage = (string) ($x['manageUrl'] ?? '');
        $amount = (($orig->payment_status ?? '') === 'paid' && (int) ($orig->amount_cents ?? 0) > 0) ? self::formatAmount((int) $orig->amount_cents, (string) $orig->currency, $this->langTag()) : '';
        $answers = [];
        foreach ($this->answerRows($orig) as $r) {
            $answers[] = $r[0] . ': ' . $r[1];
        }
        $kind = $this->rowLocation($orig);
        $loc  = match ($kind) {
            'phone' => Text::sprintf($P . 'LOC_PHONE_AT', (string) $orig->customer_phone),
            'place' => Place::labelFor($orig),
            default => Text::_($P . 'LOC_MEET'),
        };

        return [
            'name'           => (string) $orig->customer_name,
            'email'          => (string) $orig->customer_email,
            'phone'          => (string) $orig->customer_phone,
            'event'          => $event,
            'duration'       => (string) $this->rowDuration($orig),
            'date'           => $this->rowDateFmt($v),
            'day'            => $day,
            'time'           => (string) $v->booking_time,
            'when'           => $day . ', ' . $this->mailTime($v),
            'timezone'       => $this->tzName($tzId, $v),
            'short_when'     => $this->shortWhen($v),
            'host'           => $host,
            'with_host'      => ($host === '' || mb_stripos($event, $host) !== false) ? '' : Text::sprintf($P . 'EM_WITH_HOST', $host),
            'location'       => $loc,
            'meet_url'       => $kind !== 'meet' ? '' : (string) ($orig->meeting_url ?? ''),
            'manage_url'     => $who === 'customer' ? $manage : '',
            'reschedule_url' => $who === 'customer' && $manage !== '' ? $manage . '#reschedule' : '',
            'cancel_url'     => $who === 'customer' && $manage !== '' ? $manage . '#cancel' : '',
            'notes'          => (string) $orig->notes,
            'answers'        => implode("\n", $answers),
            'guest'          => (string) ($orig->guest_email ?? ''),
            'amount'         => $amount,
            'business'       => (string) ($this->mailBrand()['name'] ?? ''),
            'booking_id'     => (string) (int) ($orig->id ?? 0),
            'backend_url'    => $who === 'staff' ? $this->mailBackendUrl($orig) : '',
            'prev_date'      => $this->shortDate((string) ($orig->_prevDate ?? '')),
            'prev_time'      => (string) ($orig->_prevTime ?? ''),
        ];
    }

    /** Fill {placeholders}: $html = true for the rich body (values escaped, line breaks kept), false for subject and title (plain text). */
    private function fillEmail(string $s, array $vars, bool $html): string
    {
        // names of the old per-element texts still work in the new ones
        $alias = ['custom' => 'answers', 'meet_block' => 'meet_button', 'cancel_block' => 'change_links'];
        $s = (string) preg_replace_callback('/\{([a-z_]+)\}/', function ($m) use ($vars, $html, $alias) {
            $k = $alias[$m[1]] ?? $m[1];
            if (!\array_key_exists($k, $vars)) {
                return $m[0];                    // a block token (or an unknown word): left for the layout
            }
            $val = (string) $vars[$k];

            return $html ? nl2br(htmlspecialchars($val, ENT_QUOTES, 'UTF-8'), false) : $val;
        }, $s);

        return $html ? $s : trim((string) preg_replace('/\s{2,}/u', ' ', $s));
    }

    /** The blocks an email can have: token => spec for the layout. Missing data = no block. */
    private function emailBlocks(string $key, object $v, object $orig, array $f, array $x): array
    {
        $P      = 'PLG_SYSTEM_WEBGBOOKING_';
        $who    = EmailTemplates::group($key);
        $manage = (string) ($x['manageUrl'] ?? '');
        $isMeet  = $this->rowLocation($orig) === 'meet';
        $url     = (string) ($orig->meeting_url ?? '');
        $b       = [];

        $b['appointment_box'] = ['type' => 'summary', 'rows' => $who === 'staff' ? $this->staffRows($orig) : $this->mailRows($v, $who === 'guest' ? 'guest' : 'customer')];

        if ($who === 'staff') {
            $ans = $this->answerRows($orig);
            $b['answers_block'] = ['type' => 'sections', 'sections' => $ans ? [['title' => Text::_($P . 'MAIL_S_QUESTIONS'), 'stacked' => true, 'rows' => $ans]] : []];
        } elseif ($who === 'customer') {
            // the customer's own words back to them: plain text, notes cut, the phone only once
            $ans = $this->answerRows($orig, 300, true);
            $b['answers_block'] = ['type' => 'sections', 'sections' => $ans ? [['title' => Text::_($P . 'MAIL_S_YOUR_ANSWERS'), 'stacked' => true, 'plain' => true, 'rows' => $ans]] : []];
        }

        if ($isMeet && $url !== '' && isset($f['lbl_meet'])) {
            $b['meet_button'] = ['type' => 'primary', 'label' => $f['lbl_meet'], 'url' => $url];
        }
        if (isset($f['lbl_calendar'])) {
            $cal = $this->mailCalendarUrl($orig);
            if ($cal !== '') {
                $b['calendar_link'] = ['type' => 'links', 'links' => [['label' => $f['lbl_calendar'], 'url' => $cal]]];
            }
        }
        if ($who === 'customer' && $manage !== '' && isset($f['lbl_reschedule'], $f['lbl_cancel'])) {
            $b['change_links'] = ['type' => 'links', 'label' => $f['lbl_change'] ?? '', 'links' => [['label' => $f['lbl_reschedule'], 'url' => $manage . '#reschedule'], ['label' => $f['lbl_cancel'], 'url' => $manage . '#cancel']]];
        }

        $paid = ($orig->payment_status ?? '') === 'paid' && (int) ($orig->amount_cents ?? 0) > 0;
        $amt  = $paid ? self::formatAmount((int) $orig->amount_cents, (string) $orig->currency, $this->langTag()) : '';
        if ($paid && $who !== 'guest' && $who !== 'staff') {
            $b['payment_block'] = ['type' => 'notices', 'notices' => [['tone' => \in_array($key, ['customer_late_gone', 'customer_late_check'], true) ? 'warn' : 'ok', 'text' => Text::sprintf($P . 'EMAIL_PAID', $amt)]]];
        }

        $notices = [];
        if ($who === 'customer' && \in_array($key, ['customer_confirmed', 'customer_request', 'customer_rescheduled', 'customer_reminder'], true)) {
            if ($this->rowLocation($orig) === 'phone') {
                $notices[] = ['tone' => 'info', 'text' => Text::sprintf($P . 'EMAIL_PHONE_CALL', (string) $orig->customer_phone)];
            } elseif ($isMeet && $url === '' && !empty($orig->_meetPending)) {
                $notices[] = ['tone' => 'info', 'text' => Text::_($P . 'EMAIL_MEET_PENDING')];
            }
        }
        if ($paid && \in_array($key, ['customer_cancelled'], true)) {
            $notices[] = ['tone' => 'ok', 'text' => Text::sprintf($P . 'CANCEL_REFUND_CUSTOMER', $amt)];
        }
        if ($paid && \in_array($key, ['staff_cancelled', 'staff_cancelled_admin', 'staff_cancelled_quiet'], true)) {
            $notices[] = ['tone' => 'warn', 'text' => Text::sprintf($P . 'CANCEL_REFUND_STAFF', $amt, (string) ($orig->stripe_payment_intent ?? ''))];
        }
        if ($key === 'staff_cancelled' && trim((string) ($orig->cancel_reason ?? '')) !== '') {
            $notices[] = ['tone' => 'info', 'text' => Text::sprintf($P . 'CANCEL_WHY_STAFF', (string) $orig->cancel_reason)];
        }
        $b['notices'] = ['type' => 'notices', 'notices' => $notices];

        if ($who === 'staff' && isset($f['lbl_backend'])) {
            $b['backend_button'] = ['type' => 'primary', 'label' => $f['lbl_backend'], 'url' => $this->mailBackendUrl($orig)];
            if (\in_array($key, ['staff_new', 'staff_moved'], true) && ($url = $this->decideUrl($orig)) !== '') {
                $b['decide_button']  = ['type' => 'primary', 'label' => Text::_($P . 'DECIDE_BTN'), 'url' => $url];
                $b['backend_button'] = ['type' => 'links', 'links' => [['label' => $f['lbl_backend'], 'url' => $this->mailBackendUrl($orig)]]];
            }
        }
        if (isset($f['lbl_rebook'])) {
            $back = !empty($orig->source_url) && preg_match('#^https?://#i', (string) $orig->source_url) ? (string) $orig->source_url : ($key === 'customer_late_gone' ? $this->siteRoot() : '');
            if ($back !== '') {
                $b['rebook_button'] = ['type' => 'primary', 'label' => $f['lbl_rebook'], 'url' => $back];
            }
        }

        return $b;
    }

    /**
     * Compose one email from its (ready-made or changed) text: ['subject' => string, 'layout' => array for EmailLayout]. $x: manageUrl, subject (a
     * subject written in the old per-element or plugin fields, which still wins), override (preview: the texts of the form), sample (no real booking).
     */
    public function composeEmail(string $key, object $orig, array $x = []): array
    {
        $P    = 'PLG_SYSTEM_WEBGBOOKING_';
        $who  = EmailTemplates::group($key);
        $v    = $who === 'staff' ? $orig : $this->custView($orig);
        $f    = $this->emailFields($key, $x['override'] ?? $this->decidedTexts($key) ?? self::noMailTexts($key, $orig));
        if (!self::hasMail($orig)) {
            $f = array_map(static fn($t) => \is_string($t) ? str_replace(' ({email})', '', $t) : $t, $f);
        }
        $vars = $this->emailVars($key, $v, $orig, $x);

        $subject = isset($x['subject']) && trim((string) $x['subject']) !== '' ? (string) $x['subject'] : $this->fillEmail($f['subject'], $vars, false);
        $title   = $this->fillEmail($f['title'], $vars, false);
        $text    = $this->fillEmail($f['text'], $vars, true);
        $blocks  = $this->emailBlocks($key, $v, $orig, $f, $x);
        if (isset($blocks['decide_button'])) {
            // no text of the site has to change to get the button: it goes before the one of the panel, or at the end
            $n    = 0;
            $text = preg_replace('/\{backend_button\}/', '{decide_button}{backend_button}', $text, 1, $n);
            $text = $n ? $text : $text . '{decide_button}';
        }

        $day  = $vars['day'];
        $layout = [
            'title'       => $title,
            'preheader'   => $who === 'staff'
                ? Text::sprintf($P . 'MAIL_PRE_STAFF', $orig->customer_name, $day, $v->booking_time)
                : Text::sprintf($P . 'MAIL_PRE_APPT', $day, $v->booking_time),
            'template'    => $text,
            'blocks'      => $blocks,
            'signoff'     => $f['signoff'] ?? '',
            'footer_note' => $who === 'staff' ? Text::sprintf($P . 'MAIL_STAFF_FOOTER', (string) ($this->mailBrand()['name'])) : Text::_($P . 'EMAIL_FOOTER'),
        ];

        return ['subject' => $subject, 'layout' => $layout];
    }

    /** Send one composed email (HTML + plain text) through the layout, which a template can override. */
    private function sendComposed($mf, $to, array $composed, string $ics = '', string $icsMethod = 'PUBLISH'): void
    {
        $this->sendLayout($mf, $to, $composed['subject'], $composed['layout'], $ics, $icsMethod);
    }

    /** A readable name of a zone ("Eastern Daylight Time" / "Ora legale orientale USA"), the same the zone menu of the booking page shows; the abbreviation and the identifier when this PHP has no intl. */
    private function tzName(string $tzId, ?object $v = null): string
    {
        try {
            $tz = new \DateTimeZone($tzId);
            $at = new \DateTime($v ? ($v->booking_date . ' ' . $v->booking_time . ':00') : 'now', $tz);
            if (class_exists('\\IntlDateFormatter')) {
                $f = new \IntlDateFormatter(str_replace('-', '_', $this->langTag()), \IntlDateFormatter::NONE, \IntlDateFormatter::NONE, $tz, null, 'zzzz');
                $n = $f->format($at);
                if (\is_string($n) && $n !== '') {
                    return $n;
                }
            }

            return $at->format('T') . ', ' . $tz->getName();
        } catch (\Throwable $e) {
            return $tzId;
        }
    }

    // ------------------------------------------------------------------------------------------------
    // The panel's side of the editable emails (called by the component): edit data, save, restore, preview, test
    // ------------------------------------------------------------------------------------------------

    /** Run something with the strings of another language (the text being edited), then put the language back. */
    private function inLanguage(string $tag, callable $fn)
    {
        $app  = $this->getApplication();
        $prev = $app->getLanguage();
        $same = $prev->getTag() === $tag;
        $oldForced = $this->forcedTag;
        $this->forcedTag = $tag;
        try {
            if (!$same) {
                $lang = EmailTemplates::language($tag);
                if (method_exists($app, 'loadLanguage')) {
                    $app->loadLanguage($lang);
                }
                Factory::$language = $lang;
            }

            return $fn();
        } finally {
            $this->forcedTag = $oldForced;
            if (!$same) {
                if (method_exists($app, 'loadLanguage')) {
                    $app->loadLanguage($prev);
                }
                Factory::$language = $prev;
            }
        }
    }

    /** Languages the texts can be written in: the ones the product speaks. */
    public function emailLanguages(): array
    {
        return ['it-IT', 'en-GB'];
    }

    /** One line per email for the list: key, name, group, help, and whether this site changed it (in that language). */
    public function emailList(string $tag): array
    {
        $out = [];
        foreach (EmailTemplates::keys() as $k) {
            $legacy = $this->legacyTextOf($k);
            $out[] = [
                'key'      => $k,
                'group'    => EmailTemplates::group($k),
                'name'     => EmailTemplates::name($k, $tag),
                'help'     => EmailTemplates::help($k, $tag),
                'changed'  => $this->emailOverride($k, $tag) !== [],
                'legacy'   => $legacy !== '',
            ];
        }

        return $out;
    }

    /** A text written in the old plugin options (before 0.35.3), which still wins for that email: the editor says so and can bring it in. */
    private function legacyTextOf(string $key): string
    {
        if ($key === 'customer_confirmed') {
            return trim((string) $this->params->get('email_body', ''));
        }
        if ($key === 'customer_reminder') {
            return trim((string) $this->params->get('reminder_body', ''));
        }

        return '';
    }

    /** What the editor needs for one email in one language: the ready-made texts, what is stored, the fields, the placeholders. */
    public function emailEditorData(string $key, string $tag): array
    {
        if (!EmailTemplates::exists($key)) {
            return [];
        }
        $defaults = EmailTemplates::defaults($key, $tag);
        $stored   = $this->emailOverride($key, $tag);

        return [
            'key'          => $key,
            'lang'         => $tag,
            'name'         => EmailTemplates::name($key, $tag),
            'help'         => EmailTemplates::help($key, $tag),
            'group'        => EmailTemplates::group($key),
            'fields'       => EmailTemplates::fields($key),
            'defaults'     => $defaults,
            'stored'       => $stored,
            'values'       => $stored + $defaults,
            'blocks'       => EmailTemplates::blocks($key),
            'placeholders' => EmailTemplates::placeholderDocs($tag),
            'legacy'       => $this->legacyTextOf($key),
        ];
    }

    /** Save what the form says, but only where it differs from the ready-made text; nothing different = no stored line. Returns what was stored. */
    public function saveEmailTexts(string $key, string $tag, array $fields, int $userId = 0): array
    {
        if (!EmailTemplates::exists($key) || !\in_array($tag, $this->emailLanguages(), true)) {
            return [];
        }
        $defaults = EmailTemplates::defaults($key, $tag);
        $clean    = [];
        foreach (EmailTemplates::fields($key) as $f) {
            if (isset($fields[$f])) {
                $v = (string) $fields[$f];
                // the body is rich text from the editor: reduced to simple tags; the one-line texts carry no markup
                $clean[$f] = EmailTemplates::isRich($f) ? $this->cleanRichText($v) : trim(strip_tags($v));
            }
        }
        $keep = EmailTemplates::onlyDifferences($key, $clean, $defaults);
        $db   = Factory::getContainer()->get(DatabaseInterface::class);
        $q    = static fn($v) => $db->quote($v);
        $db->setQuery('DELETE FROM ' . $db->quoteName('#__webgbooking_emailtexts') . ' WHERE ' . $db->quoteName('email_key') . ' = ' . $q($key) . ' AND ' . $db->quoteName('lang') . ' = ' . $q($tag))->execute();
        if ($keep) {
            $db->setQuery(
                'INSERT INTO ' . $db->quoteName('#__webgbooking_emailtexts') . ' (' . $db->quoteName('email_key') . ',' . $db->quoteName('lang') . ',' . $db->quoteName('data') . ',' . $db->quoteName('modified') . ',' . $db->quoteName('modified_by') . ') VALUES ('
                . $q($key) . ',' . $q($tag) . ',' . $q((string) json_encode($keep, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES)) . ',' . $q(Factory::getDate()->toSql()) . ',' . (int) $userId . ')'
            )->execute();
        }

        return $keep;
    }

    /** "Restore the default text": the stored line goes away, the ready-made text applies (and follows the next versions). */
    public function restoreEmailTexts(string $key, string $tag): void
    {
        $db = Factory::getContainer()->get(DatabaseInterface::class);
        $db->setQuery('DELETE FROM ' . $db->quoteName('#__webgbooking_emailtexts') . ' WHERE ' . $db->quoteName('email_key') . ' = ' . $db->quote($key) . ' AND ' . $db->quoteName('lang') . ' = ' . $db->quote($tag))->execute();
    }

    /** Bring a text from the old plugin option into the new editor ("convert"): the text becomes the body, the old option is emptied. */
    public function convertLegacyText(string $key, string $tag, int $userId = 0): bool
    {
        $old = $this->legacyTextOf($key);
        if ($old === '') {
            return false;
        }
        $pname = $key === 'customer_confirmed' ? 'email_body' : 'reminder_body';
        $data  = $this->emailEditorData($key, $tag);
        // the old text sat between the appointment box and the buttons of the standard layout: the new body keeps that shape
        $tpl = '<p>' . '{name}</p>' . $this->cleanRichText($old) . ($key === 'customer_reminder'
            ? '{notices}{appointment_box}{meet_button}{change_links}' : '{payment_block}{notices}{appointment_box}{answers_block}{meet_button}{calendar_link}{change_links}');
        $this->saveEmailTexts($key, $tag, ['text' => $tpl] + $data['values'], $userId);
        // the old text is now in the editor: emptied in the options of the component, and in the plugin's old row where it was written
        $db = Factory::getContainer()->get(DatabaseInterface::class);
        Settings::setComponent($db, [$pname => '']);
        $row = (string) $db->setQuery(
            $db->getQuery(true)->select($db->quoteName('params'))->from($db->quoteName('#__extensions'))
                ->where($db->quoteName('element') . ' = ' . $db->quote('webgbooking'))->where($db->quoteName('folder') . ' = ' . $db->quote('system'))
        )->loadResult();
        $pp = json_decode($row, true);
        if (\is_array($pp) && ($pp[$pname] ?? '') !== '') {
            $pp[$pname] = '';
            $db->setQuery('UPDATE ' . $db->quoteName('#__extensions') . ' SET ' . $db->quoteName('params') . ' = ' . $db->quote((string) json_encode($pp))
                . ' WHERE ' . $db->quoteName('element') . ' = ' . $db->quote('webgbooking') . ' AND ' . $db->quoteName('folder') . ' = ' . $db->quote('system'))->execute();
        }
        $this->params->set($pname, '');

        return true;
    }

    /** Simple HTML only (what the editor's toolbar makes), nothing that runs or restyles. */
    private function cleanRichText(string $html): string
    {
        $html = (string) preg_replace('#<(script|style|iframe|object|embed|noscript|template|svg|math|form|textarea|select|button)\b[^>]*>.*?</\1\s*>#is', '', $html);
        $html = strip_tags($html, '<p><br><strong><b><em><i><u><ul><ol><li><a><h2><h3><blockquote>');
        $html = (string) preg_replace('/<(p|br|strong|b|em|i|u|ul|ol|li|h2|h3|blockquote)\s+[^>]*>/i', '<$1>', $html);
        $html = (string) preg_replace_callback('/<a\s+[^>]*>/i', static function ($m) {
            return preg_match('/href\s*=\s*(["\'])([^"\']*)\1/i', $m[0], $h) && preg_match('#^(https?://|mailto:|tel:)#i', trim($h[2])) ? '<a href="' . htmlspecialchars(trim($h[2]), ENT_QUOTES, 'UTF-8') . '">' : '<a>';
        }, $html);

        return trim($html);
    }

    /** A booking that exists nowhere: the data the preview and the test email are written with. */
    private function sampleBooking(string $key): object
    {
        $tz  = new \DateTimeZone($this->siteTz());
        $day = (new \DateTime('now', $tz))->modify('+3 days');
        $prev = (clone $day)->modify('-1 day');

        return (object) [
            'id'                     => 0,
            'booking_date'           => $day->format('Y-m-d'),
            'booking_time'           => '10:30',
            'customer_name'          => Text::_('PLG_SYSTEM_WEBGBOOKING_SAMPLE_NAME'),
            'customer_email'         => 'mario.rossi@example.com',
            'customer_phone'         => '+1 212 555 0100',
            'notes'                  => Text::_('PLG_SYSTEM_WEBGBOOKING_SAMPLE_NOTES'),
            'status'                 => 'confirmed',
            'meeting_url'            => 'https://meet.google.com/abc-defg-hij',
            'guest_email'            => in_array($key, ['guest_invite', 'guest_reminder'], true) ? 'ospite@example.com' : '',
            'manage_token'           => 'sample',
            'source_url'             => 'https://www.example.com/prenota',
            'custom_data'            => (string) json_encode([['l' => Text::_('PLG_SYSTEM_WEBGBOOKING_SAMPLE_Q1'), 'v' => Text::_('PLG_SYSTEM_WEBGBOOKING_SAMPLE_A1')], ['l' => Text::_('PLG_SYSTEM_WEBGBOOKING_SAMPLE_Q2'), 'v' => Text::_('PLG_SYSTEM_WEBGBOOKING_SAMPLE_A2')]], JSON_UNESCAPED_UNICODE),
            'duration_min'           => 60,
            'location'               => 'meet',
            'event_name'             => Text::_('PLG_SYSTEM_WEBGBOOKING_SAMPLE_EVENT'),
            'payment_status'         => 'paid',
            'amount_cents'           => 2900,
            'currency'               => 'EUR',
            'stripe_payment_intent'  => 'pi_sample',
            'customer_tz'            => 'America/New_York',
            'seq'                    => 0,
            '_prevDate'              => $prev->format('Y-m-d'),
            '_prevTime'              => '09:00',
            '_byAdmin'               => \in_array($key, ['staff_cancelled_admin', 'staff_cancelled_quiet'], true),
        ];
    }

    /** The email as it will look, with sample data, for the texts in the form (not saved). No booking is made, nothing is sent. */
    public function previewEmail(string $key, string $tag, array $fields): array
    {
        if (!EmailTemplates::exists($key) || !\in_array($tag, $this->emailLanguages(), true)) {
            return ['subject' => '', 'html' => '', 'text' => ''];
        }

        return $this->inLanguage($tag, function () use ($key, $tag, $fields) {
            $row = $this->sampleBooking($key);
            $ov  = [];
            foreach (EmailTemplates::fields($key) as $f) {
                if (isset($fields[$f])) {
                    $ov[$f] = EmailTemplates::isRich($f) ? $this->cleanRichText((string) $fields[$f]) : trim(strip_tags((string) $fields[$f]));
                }
            }
            $c = $this->composeEmail($key, $row, ['manageUrl' => $this->manageUrl($row), 'override' => $ov]);
            $r = $this->renderEmail($c['layout']);

            return ['subject' => $c['subject'], 'html' => $r['html'], 'text' => $r['text']];
        });
    }

    /** "Send me a test": the same preview, by email, to the address given (the administrator's own). */
    public function sendTestEmail(string $key, string $tag, array $fields, string $to): bool
    {
        if (!filter_var($to, FILTER_VALIDATE_EMAIL)) {
            return false;
        }
        try {
            $p  = $this->previewEmail($key, $tag, $fields);
            if ($p['html'] === '') {
                return false;
            }
            $mf = Factory::getContainer()->get(MailerFactoryInterface::class);
            $this->sendHtmlMail($mf, $to, '[' . Text::_('PLG_SYSTEM_WEBGBOOKING_TEST_TAG') . '] ' . $p['subject'], $p['html'], '', 'PUBLISH', $p['text']);

            return true;
        } catch (\Throwable $e) {
            return false;
        }
    }

    /** What the appointment is called in the subjects: the event's name, else "Appointment". */
    private function eventLabel(object $row): string
    {
        $n = trim((string) ($row->event_name ?? ''));

        return $n !== '' ? $n : Text::_('PLG_SYSTEM_WEBGBOOKING_ICS_SUMMARY');
    }

    /** Who the customer meets: the option "organiser name", else the sender name of the emails, else the business name. */
    private function hostName(): string
    {
        $h = trim((string) $this->params->get('host_name', ''));
        if ($h === '') {
            // the sender name often carries the business after a comma ("Marco Galassi, WebG"): the person is what comes first
            $h = trim((string) preg_split('/\s*[,|]\s*|\s+-\s+/', trim((string) $this->params->get('mail_from_name', '')))[0]);
        }

        return $h !== '' ? $h : (string) ($this->mailBrand()['name'] ?? '');
    }

    /** "10:30 Tue, 20 Oct 2026" (it-IT: "10:30 mar, 20 ott 2026"): date and time of the row as written in a subject. */
    private function shortWhen(object $row): string
    {
        try {
            $dt  = new \DateTime($row->booking_date . ' ' . $row->booking_time . ':00');
            $dow = mb_substr(Text::_('PLG_SYSTEM_WEBGBOOKING_MAIL_DAY_' . $dt->format('w')), 0, 3);
            $dow = $this->langTag() === 'it-IT' ? mb_strtolower($dow) : $dow;

            return $dt->format('H:i') . ' ' . $dow . ', ' . $dt->format('j') . ' ' . Text::_('PLG_SYSTEM_WEBGBOOKING_MAIL_MONTH_' . $dt->format('n')) . ' ' . $dt->format('Y');
        } catch (\Throwable $e) {
            return (string) $row->booking_date . ' ' . (string) $row->booking_time;
        }
    }

    /** Subject of a notice to the staff: "New Event: <name> - <when> - <event>". $kind: new | moved | cancelled | cancelled_admin | confirmed_admin. */
    private function staffSubject(object $row, string $kind): string
    {
        $keys = ['new' => 'SUBJ_STAFF_NEW', 'moved' => 'SUBJ_STAFF_MOVED', 'cancelled' => 'SUBJ_STAFF_CANCELLED', 'cancelled_admin' => 'SUBJ_STAFF_CANCELLED_ADMIN', 'confirmed_admin' => 'SUBJ_STAFF_CONFIRMED_ADMIN'];

        return Text::sprintf('PLG_SYSTEM_WEBGBOOKING_' . ($keys[$kind] ?? 'SUBJ_STAFF_NEW'), (string) $row->customer_name, $this->shortWhen($row), $this->eventLabel($row));
    }

    /** Subject of the default customer emails: "Confirmed: <event> with <host> on <day> at <time>". $v is the row as the customer sees it (custView). */
    private function custSubject(object $v, string $kind): string
    {
        $keys = ['confirmed' => 'SUBJ_CUST_CONFIRMED', 'rescheduled' => 'SUBJ_CUST_RESCHEDULED', 'cancelled' => 'SUBJ_CUST_CANCELLED'];
        $day  = $this->mailDay((string) $v->booking_date);
        $day  = $this->langTag() === 'it-IT' ? mb_strtolower($day) : $day;

        return Text::sprintf('PLG_SYSTEM_WEBGBOOKING_' . ($keys[$kind] ?? 'SUBJ_CUST_CONFIRMED'), $this->eventLabel($v), $this->hostName(), $day, (string) $v->booking_time);
    }

    /** The appointment's place for the staff: a Meet link, or the number to call. */
    private function staffWhere(object $row): array
    {
        if ($this->rowLocation($row) === 'phone') {
            return [Text::_('PLG_SYSTEM_WEBGBOOKING_MAIL_L_WHERE'), Text::sprintf('PLG_SYSTEM_WEBGBOOKING_MAIL_WHERE_PHONE_STAFF', (string) $row->customer_phone)];
        }
        if ($this->rowLocation($row) === 'place') {
            return [Text::_('PLG_SYSTEM_WEBGBOOKING_MAIL_L_WHERE'), Place::labelFor($row)];
        }
        $url = (string) ($row->meeting_url ?? '');

        return [Text::_('PLG_SYSTEM_WEBGBOOKING_MAIL_L_WHERE'), $url !== '' ? [Text::_('PLG_SYSTEM_WEBGBOOKING_MAIL_WHERE_MEET_STAFF'), $url] : Text::_('PLG_SYSTEM_WEBGBOOKING_LOC_MEET')];
    }

    /** Rows of the staff notice, in the order of the Calendly one: event, invitee, email, guests, when, zone, place. */
    private function staffRows(object $row): array
    {
        $P    = 'PLG_SYSTEM_WEBGBOOKING_';
        $rows = [[Text::_($P . 'MAIL_L_EVENT_TYPE'), $this->eventLabel($row)], [Text::_($P . 'MAIL_L_INVITEE'), (string) $row->customer_name]];
        if (self::hasMail($row)) {
            $rows[] = [Text::_($P . 'MAIL_L_INVITEE_EMAIL'), [(string) $row->customer_email, 'mailto:' . $row->customer_email]];
        }
        if (!empty($row->guest_email)) {
            $rows[] = [Text::_($P . 'MAIL_L_EXTRA_GUESTS'), (string) $row->guest_email];
        }
        $rows[] = [Text::_($P . 'MAIL_L_WHEN'), $this->mailDay((string) $row->booking_date) . ', ' . $this->mailTime($row)];
        $rows[] = [Text::_($P . 'MAIL_L_DURATION'), Text::sprintf($P . 'MAIL_DURATION_VALUE', $this->rowDuration($row))];
        $rows[] = $this->staffWhere($row);
        if (($tzl = $this->customerTzLine($row)) !== '') {
            $rows[] = [Text::_($P . 'MAIL_L_CUSTOMER_TZ'), $tzl];
        }
        if (($row->payment_status ?? '') === 'paid' && (int) ($row->amount_cents ?? 0) > 0) {
            $amt    = self::formatAmount((int) $row->amount_cents, (string) $row->currency, $this->langTag());
            $rows[] = [Text::_($P . 'MAIL_L_PAYMENT'), Text::sprintf($P . 'STAFF_PAID_LINE', $amt, (string) ($row->stripe_payment_intent ?? ''))];
        }
        $rows[] = [Text::_($P . 'MAIL_L_BOOKING'), '#' . (int) $row->id];

        return $rows;
    }

    /** The questions the customer answered, as bold question + answer: phone, the form's questions, the notes. */
    private function answerRows(object $row, int $notesMax = 0, bool $forCustomer = false): array
    {
        $P  = 'PLG_SYSTEM_WEBGBOOKING_';
        $ar = [];
        $phoneDigits = preg_replace('/\D/', '', (string) $row->customer_phone);
        // for the customer the phone is shown once: with a phone appointment it is already in "Location", and a question that asks for a phone
        // number and got the same number is not repeated
        $showPhone = trim((string) $row->customer_phone) !== '' && !($forCustomer && $this->rowLocation($row) === 'phone');
        if ($showPhone) {
            $ar[] = [Text::_($P . 'MAIL_L_PHONE_NUMBER'), (string) $row->customer_phone];
        }
        foreach ($this->customAnswers($row) as $it) {
            if ($forCustomer && \strlen((string) $phoneDigits) >= 6 && preg_replace('/\D/', '', $it['v']) === $phoneDigits) {
                continue;
            }
            $ar[] = [$it['l'], $it['v']];
        }
        if (trim((string) $row->notes) !== '') {
            $n = (string) $row->notes;
            if ($notesMax > 0 && mb_strlen($n) > $notesMax) {
                $n = rtrim(mb_substr($n, 0, $notesMax)) . "\u{2026}";
            }
            $ar[] = [Text::_($P . 'MAIL_L_NOTES'), $n];
        }

        return $ar;
    }

    /** Send the staff a trace of something done from the panel (the mailbox keeps a record of everything). */
    private function sendStaffTrace(object $row, string $kind): void
    {
        try {
            $mf  = Factory::getContainer()->get(MailerFactoryInterface::class);
            $this->rootFrom($row);
            $tos = $this->staffRecipients($row);
            if (!$tos) {
                return;
            }
            $this->sendComposed($mf, $tos, $this->composeEmail('staff_' . $kind, $row, ['manageUrl' => $this->manageUrl($row)]));
        } catch (\Throwable $e) {
        }
    }

    private function shortDate(string $date): string
    {
        try {
            return (new \DateTime($date))->format($this->langTag() === 'en-US' ? 'm/d/Y' : 'd/m/Y');
        } catch (\Throwable $e) {
            return $date;
        }
    }

    /** A time zone identifier from the browser, accepted only when PHP knows it ('' otherwise). */
    private function cleanTz(string $tz): string
    {
        $tz = trim($tz);
        if ($tz === '' || \strlen($tz) > 64 || !preg_match('#^[A-Za-z0-9_+\-/]+$#', $tz)) {
            return '';
        }
        // Only real zone identifiers ("Europe/Rome", "UTC", and the old "Region/City" aliases some browsers still report, like
        // "Asia/Calcutta"). Abbreviations such as EST or CEST are not zones: they fall back to the site zone.
        static $ids = null;
        if ($ids === null) {
            $ids = array_flip(array_merge(
                \DateTimeZone::listIdentifiers(\DateTimeZone::ALL),
                array_filter(\DateTimeZone::listIdentifiers(\DateTimeZone::ALL_WITH_BC), static fn($z) => strpos($z, '/') !== false),
                ['UTC']
            ));
        }

        return isset($ids[$tz]) ? $tz : '';
    }

    /**
     * The booking page sends the exact instant it showed ("ts", unix seconds) next to the date and time in the SITE zone that the server
     * works with. They must be the same instant: a mismatch means the browser and the server disagree on the zone rules (or the request
     * was altered), and the customer would see a different time than the one that is booked.
     */
    private function instantMatches(string $date, string $time, int $ts): bool
    {
        if ($ts <= 0) {
            return true;
        }
        try {
            $at = (new \DateTime($date . ' ' . $time . ':00', new \DateTimeZone($this->siteTz())))->getTimestamp();
        } catch (\Throwable $e) {
            return false;
        }

        return abs($at - $ts) <= 60;
    }

    /** The customer's zone when they chose one that differs from the site zone, else ''. */
    private function customerTz(object $row): string
    {
        $c = $this->cleanTz((string) ($row->customer_tz ?? ''));

        return ($c !== '' && $c !== $this->siteTz()) ? $c : '';
    }

    /**
     * What the customer (or the guest) sees: the same booking with date and time written in THEIR zone (when they chose one), and `_tz` naming it.
     * Only for what is shown. Instants (.ics, Google, calendar link, reminders due) always come from the original row, in the site zone.
     */
    private function custView(object $row): object
    {
        $c = $this->customerTz($row);
        if ($c === '') {
            return $row;
        }
        try {
            $dt = (new \DateTime($row->booking_date . ' ' . $row->booking_time . ':00', new \DateTimeZone($this->siteTz())))->setTimezone(new \DateTimeZone($c));
        } catch (\Throwable $e) {
            return $row;
        }
        $v               = clone $row;
        $v->booking_date = $dt->format('Y-m-d');
        $v->booking_time = $dt->format('H:i');
        $v->_tz          = $c;

        return $v;
    }

    /** "dd/mm/YYYY" of a row as shown (site zone, or the customer's for a view made by custView). */
    private function rowDateFmt(object $row): string
    {
        try {
            return (new \DateTime((string) $row->booking_date))->format('d/m/Y');
        } catch (\Throwable $e) {
            return (string) $row->booking_date;
        }
    }

    /** For the staff: where the customer is and what time it is there ("America/New_York: 04:30 (EDT)"), '' when the customer is in the site zone. */
    private function customerTzLine(object $row): string
    {
        $c = $this->customerTz($row);
        if ($c === '') {
            return '';
        }
        try {
            $dt = (new \DateTime($row->booking_date . ' ' . $row->booking_time . ':00', new \DateTimeZone($this->siteTz())))->setTimezone(new \DateTimeZone($c));

            return Text::sprintf('PLG_SYSTEM_WEBGBOOKING_MAIL_TZ_LINE', $c, $dt->format('H:i'), $dt->format('T'), $this->mailDay($dt->format('Y-m-d')));
        } catch (\Throwable $e) {
            return $c;
        }
    }

    /** "Wednesday 21/10/2026" in the language of the site (weekday names are plugin strings: no dependency on a core language pack). */
    private function mailDay(string $date): string
    {
        try {
            $dt = new \DateTime($date);

            return Text::_('PLG_SYSTEM_WEBGBOOKING_MAIL_DAY_' . $dt->format('w')) . ' ' . $dt->format('d/m/Y');
        } catch (\Throwable $e) {
            return $date;
        }
    }

    /** "15:00 (Central European Summer Time)": the time with the readable name of its zone (the abbreviation and identifier when this PHP has no intl). */
    private function mailTime(object $row): string
    {
        try {
            $id = (string) ($row->_tz ?? '') !== '' ? (string) $row->_tz : $this->siteTz();

            return $row->booking_time . ' (' . $this->tzName($id, $row) . ')';
        } catch (\Throwable $e) {
            return (string) $row->booking_time;
        }
    }

    /** Rows of the appointment box. $who: customer | guest | staff. A value may be [text, url]. */
    private function mailRows(object $row, string $who = 'customer'): array
    {
        $rows = [];
        $svc  = trim((string) ($row->event_name ?? ''));
        if ($svc !== '') {
            $rows[] = [Text::_('PLG_SYSTEM_WEBGBOOKING_MAIL_L_SERVICE'), $svc];
        }
        $rows[] = [Text::_('PLG_SYSTEM_WEBGBOOKING_MAIL_L_DATE'), $this->mailDay((string) $row->booking_date)];
        $rows[] = [Text::_('PLG_SYSTEM_WEBGBOOKING_MAIL_L_TIME'), $this->mailTime($row)];
        if ($who === 'staff' && ($tzl = $this->customerTzLine($row)) !== '') {
            $rows[] = [Text::_('PLG_SYSTEM_WEBGBOOKING_MAIL_L_CUSTOMER_TZ'), $tzl];
        }
        $rows[] = [Text::_('PLG_SYSTEM_WEBGBOOKING_MAIL_L_DURATION'), Text::sprintf('PLG_SYSTEM_WEBGBOOKING_MAIL_DURATION_VALUE', $this->rowDuration($row))];
        if ($this->rowLocation($row) === 'phone') {
            $rows[] = [Text::_('PLG_SYSTEM_WEBGBOOKING_MAIL_L_WHERE'), $who === 'guest' ? Text::_('PLG_SYSTEM_WEBGBOOKING_MAIL_WHERE_PHONE') : Text::sprintf('PLG_SYSTEM_WEBGBOOKING_LOC_PHONE_AT', (string) $row->customer_phone)];
        } elseif ($this->rowLocation($row) === 'place') {
            $rows[] = [Text::_('PLG_SYSTEM_WEBGBOOKING_MAIL_L_WHERE'), Place::labelFor($row)];
        } else {
            $url    = (string) ($row->meeting_url ?? '');
            $rows[] = [Text::_('PLG_SYSTEM_WEBGBOOKING_MAIL_L_WHERE'), $url !== '' ? [Text::_('PLG_SYSTEM_WEBGBOOKING_LOC_MEET'), $url] : Text::_('PLG_SYSTEM_WEBGBOOKING_LOC_MEET')];
        }
        if ($who !== 'guest' && ($row->payment_status ?? '') === 'paid' && (int) ($row->amount_cents ?? 0) > 0) {
            $amt    = self::formatAmount((int) $row->amount_cents, (string) $row->currency, $this->langTag());
            $rows[] = [Text::_('PLG_SYSTEM_WEBGBOOKING_MAIL_L_PAYMENT'), $who === 'staff' ? Text::sprintf('PLG_SYSTEM_WEBGBOOKING_STAFF_PAID_LINE', $amt, (string) ($row->stripe_payment_intent ?? '')) : $amt];
        }

        return $rows;
    }

    /** "Add to Google Calendar" link built from the booking (no secret in it). */
    private function mailCalendarUrl(object $row): string
    {
        try {
            $tz = new \DateTimeZone($this->siteTz());
            $s  = (new \DateTime($row->booking_date . ' ' . $row->booking_time . ':00', $tz))->setTimezone(new \DateTimeZone('UTC'));
            $e  = (clone $s)->modify('+' . $this->rowDuration($row) . ' minutes');

            return 'https://calendar.google.com/calendar/render?' . http_build_query([
                'action'  => 'TEMPLATE',
                'text'    => trim((string) ($row->event_name ?? '')) ?: (string) $this->getApplication()->get('sitename', 'WebG Booking'),
                'dates'   => $s->format('Ymd\THis\Z') . '/' . $e->format('Ymd\THis\Z'),
                'details' => $this->rowLocation($row) === 'meet' ? (string) ($row->meeting_url ?? '') : '',
            ] + ($this->rowLocation($row) === 'place' ? ['location' => Place::addressFor($row)] : []));
        } catch (\Throwable $x) {
            return '';
        }
    }

    private function mailBackendUrl(object $row): string
    {
        return $this->siteRoot() . 'administrator/index.php?option=com_webgbooking&view=booking&id=' . (int) $row->id;
    }

    /** The data of the customer and the answers of the form, as sections of a staff email. */
    private function mailStaffSections(object $row): array
    {
        $cust = [[Text::_('PLG_SYSTEM_WEBGBOOKING_MAIL_L_NAME'), (string) $row->customer_name]];
        if (self::hasMail($row)) {
            $cust[] = [Text::_('PLG_SYSTEM_WEBGBOOKING_MAIL_L_EMAIL'), (string) $row->customer_email];
        }
        if (trim((string) $row->customer_phone) !== '') {
            $cust[] = [Text::_('PLG_SYSTEM_WEBGBOOKING_MAIL_L_PHONE'), (string) $row->customer_phone];
        }
        if (!empty($row->guest_email)) {
            $cust[] = [Text::_('PLG_SYSTEM_WEBGBOOKING_MAIL_L_GUEST'), (string) $row->guest_email];
        }
        if (trim((string) $row->notes) !== '') {
            $cust[] = [Text::_('PLG_SYSTEM_WEBGBOOKING_MAIL_L_NOTES'), (string) $row->notes];
        }
        $cust[] = [Text::_('PLG_SYSTEM_WEBGBOOKING_MAIL_L_BOOKING'), '#' . (int) $row->id];
        $secs = [['title' => Text::_('PLG_SYSTEM_WEBGBOOKING_MAIL_S_CUSTOMER'), 'rows' => $cust]];
        $ans  = [];
        foreach ($this->customAnswers($row) as $it) {
            $ans[] = [$it['l'], $it['v']];
        }
        if ($ans) {
            $secs[] = ['title' => Text::_('PLG_SYSTEM_WEBGBOOKING_MAIL_S_ANSWERS'), 'rows' => $ans];
        }

        return $secs;
    }

    private static function hasPlaceholder(string $tpl, array $names): bool
    {
        foreach ($names as $n) {
            if (strpos($tpl, $n) !== false) {
                return true;
            }
        }

        return false;
    }

    /**
     * What goes into a customer or guest email. $kind: confirmed | request | rescheduled | reminder | link | guest | guest_reminder.
     * $bodyTpl is the element's (or the plugin's) own text: it goes INTO the body of the layout, it does not replace the layout
     * (header, title, appointment box, buttons and footer stay).
     */
    private function customerMail(object $row, string $kind, string $manageUrl, string $dateFmt, string $bodyTpl = ''): array
    {
        $P      = 'PLG_SYSTEM_WEBGBOOKING_';
        $calUrl = $this->mailCalendarUrl($row);            // instants: from the original row
        $orig   = $row;
        $row    = $this->custView($row);                   // what is written: date and time in the customer's zone
        $dateFmt = $this->rowDateFmt($row);
        $guest  = \in_array($kind, ['guest', 'guest_reminder'], true);
        $custom = trim($bodyTpl) !== '';
        $hello  = Text::_($P . 'EMAIL_HELLO') . ($guest ? ',' : ' ' . $row->customer_name . ',');
        $titles = ['confirmed' => 'MAIL_TITLE_CONFIRMED', 'request' => 'MAIL_TITLE_REQUEST', 'rescheduled' => 'MAIL_TITLE_RESCHEDULED', 'reminder' => 'MAIL_TITLE_REMINDER', 'link' => 'MAIL_TITLE_LINK', 'guest' => 'MAIL_TITLE_GUEST', 'guest_reminder' => 'MAIL_TITLE_GUEST_REMINDER'];
        $lead   = [];
        if (!$custom) {
            switch ($kind) {
                case 'request':
                    $lead[] = $hello . ' ' . Text::_($P . 'EMAIL_REQUEST');
                    break;
                case 'rescheduled':
                    $lead[] = $hello . ' ' . Text::_($P . 'EMAIL_RESCHEDULED');
                    break;
                case 'reminder':
                    $lead[] = $hello . ' ' . Text::_($P . 'EMAIL_REMINDER');
                    break;
                case 'link':
                    $lead[] = $hello . ' ' . Text::sprintf($P . 'LINKMAIL_INTRO', $dateFmt, $row->booking_time);
                    break;
                case 'guest':
                    $lead[] = $hello;
                    $lead[] = Text::sprintf($P . 'EMAIL_GUEST_INTRO', $row->customer_name);
                    break;
                case 'guest_reminder':
                    $lead[] = $hello;
                    $lead[] = Text::sprintf($P . 'EMAIL_GUEST_REMINDER_INTRO', $row->customer_name);
                    break;
                default:
                    $lead[] = $hello . ' ' . Text::sprintf($P . 'EMAIL_CONFIRMED_HOST', $this->hostName());
            }
        }
        if (\in_array($kind, ['confirmed', 'request', 'rescheduled', 'guest'], true)) {
            $lead[] = Text::_($P . 'EMAIL_ICS_HINT');
        }

        $loc      = $this->rowLocation($row);
        $notices  = [];
        if (!$guest && \in_array($kind, ['confirmed', 'rescheduled'], true) && ($row->payment_status ?? '') === 'paid' && (int) ($row->amount_cents ?? 0) > 0) {
            $notices[] = ['tone' => 'ok', 'text' => Text::sprintf($P . 'EMAIL_PAID', self::formatAmount((int) $row->amount_cents, (string) $row->currency, $this->langTag()))];
        }
        if (!$guest && $loc === 'meet' && empty($row->meeting_url) && !empty($row->_meetPending) && !self::hasPlaceholder($bodyTpl, ['{meet_block}', '{location_block}'])) {
            $notices[] = ['tone' => 'info', 'text' => Text::_($P . 'EMAIL_MEET_PENDING')];
        }
        if (!$guest && $loc === 'phone' && \in_array($kind, ['confirmed', 'request', 'rescheduled', 'reminder'], true)) {
            $notices[] = ['tone' => 'info', 'text' => Text::sprintf($P . 'EMAIL_PHONE_CALL', (string) $row->customer_phone)];
        }

        $buttons = [];
        if ($loc === 'meet' && !empty($row->meeting_url) && !self::hasPlaceholder($bodyTpl, ['{meet_block}', '{location_block}', '{meet_url}'])) {
            $buttons[] = ['label' => Text::_($P . 'EMAIL_MEET_BTN'), 'url' => (string) $row->meeting_url, 'primary' => true];
        }
        if (\in_array($kind, ['confirmed', 'request', 'rescheduled', 'guest'], true)) {
            $buttons[] = ['label' => Text::_($P . 'MAIL_BTN_CALENDAR'), 'url' => $calUrl];
        }
        $change = false;
        if (!$guest && $kind !== 'link' && !self::hasPlaceholder($bodyTpl, ['{cancel_block}', '{cancel_url}'])) {
            $buttons[] = ['label' => Text::_($P . 'BTN_RESCHEDULE'), 'url' => $manageUrl . '#reschedule'];
            $buttons[] = ['label' => Text::_($P . 'BTN_CANCEL'), 'url' => $manageUrl . '#cancel'];
            $change    = true;
        }
        $secs = [];
        if (!$guest && \in_array($kind, ['confirmed', 'request', 'rescheduled'], true) && ($ans = $this->answerRows($row, 300))) {
            // the customer's own words, back to them: plain text (no addresses turned into links), notes cut at 300 characters
            $secs[] = ['title' => Text::_($P . 'MAIL_S_YOUR_ANSWERS'), 'stacked' => true, 'plain' => true, 'rows' => $ans];
        }

        return [
            'title'       => Text::_($P . $titles[$kind]),
            'preheader'   => Text::sprintf($P . 'MAIL_PRE_APPT', $this->mailDay((string) $row->booking_date), $row->booking_time),
            'lead'        => $lead,
            'notices'     => $notices,
            'summary'     => ['rows' => $this->mailRows($row, $guest ? 'guest' : 'customer')],
            'sections'    => $secs,
            'others_label' => $change ? Text::_($P . 'CHANGE_Q') : '',
            'body_html'   => $custom ? $this->renderTpl($bodyTpl, $row, $manageUrl, $dateFmt) : '',
            'buttons'     => $buttons,
            'signoff'     => Text::_($P . 'EMAIL_SIGNOFF'),
            'footer_note' => Text::_($P . 'EMAIL_FOOTER'),
        ];
    }

    /** What goes into a staff email about a booking. $kind: new | moved | cancelled. */
    private function staffMail(object $row, string $kind, string $manageUrl, string $dateFmt, string $bodyTpl = ''): array
    {
        $P       = 'PLG_SYSTEM_WEBGBOOKING_';
        $paid    = ($row->payment_status ?? '') === 'paid' && (int) ($row->amount_cents ?? 0) > 0;
        $url     = '';
        $notices = [];
        if ($kind === 'moved') {
            $title = Text::_($P . 'MAIL_TITLE_STAFF_MOVED');
            $lead  = [Text::sprintf($P . 'EMAIL_ADMIN_MOVED_INTRO', $this->shortDate((string) ($row->_prevDate ?? '')), (string) ($row->_prevTime ?? ''))];
        } elseif ($kind === 'cancelled') {
            $byAdmin = !empty($row->_byAdmin);
            $title   = Text::_($P . ($byAdmin ? 'MAIL_TITLE_STAFF_CANCELLED_ADMIN' : 'MAIL_TITLE_STAFF_CANCELLED'));
            $lead    = [Text::sprintf($P . ($byAdmin ? 'CANCEL_ADMIN_BODY_BY_ADMIN' : 'CANCEL_ADMIN_BODY'), $this->shortDate((string) $row->booking_date), $row->booking_time, $row->customer_name, self::contactOf($row))];
            if ($paid) {
                $notices[] = ['tone' => 'warn', 'text' => Text::sprintf($P . 'CANCEL_REFUND_STAFF', self::formatAmount((int) $row->amount_cents, (string) $row->currency, $this->langTag()), (string) ($row->stripe_payment_intent ?? ''))];
            }
        } elseif ($kind === 'confirmed_admin') {
            $title = Text::_($P . 'MAIL_TITLE_STAFF_CONFIRMED_ADMIN');
            $lead  = [Text::_($P . 'MAIL_STAFF_LEAD_CONFIRMED_ADMIN')];
        } else {
            $title = Text::_($P . 'MAIL_TITLE_STAFF_NEW');
            $lead  = [Text::_($P . ($paid ? 'MAIL_STAFF_LEAD_NEW_PAID' : 'MAIL_STAFF_LEAD_NEW'))];
        }

        return [
            'title'       => $title,
            'preheader'   => Text::sprintf($P . 'MAIL_PRE_STAFF', $row->customer_name, $this->mailDay((string) $row->booking_date), $row->booking_time),
            'lead'        => $lead,
            'notices'     => $notices,
            'summary'     => ['rows' => $this->staffRows($row)],
            'body_html'   => trim($bodyTpl) !== '' ? $this->renderTpl($bodyTpl, $row, $manageUrl, $dateFmt) : '',
            'sections'    => ($ans = $this->answerRows($row)) ? [['title' => Text::_($P . 'MAIL_S_QUESTIONS'), 'stacked' => true, 'rows' => $ans]] : [],
            'buttons'     => array_merge(
                \in_array($kind, ['new', 'moved'], true) && ($url = $this->decideUrl($row)) !== '' ? [['label' => Text::_($P . 'DECIDE_BTN'), 'url' => $url, 'primary' => true]] : [],
                [['label' => Text::_($P . 'MAIL_BTN_BACKEND'), 'url' => $this->mailBackendUrl($row), 'primary' => $url === '']]
            ),
            'footer_note' => Text::sprintf($P . 'MAIL_STAFF_FOOTER', (string) ($this->mailBrand()['name'])),
        ];
    }

    /** Render with the layout and send (HTML + plain text alternative). */
    private function sendLayout($mf, $to, string $subject, array $m, string $ics = '', string $icsMethod = 'PUBLISH'): void
    {
        $r = $this->renderEmail($m);
        $this->sendHtmlMail($mf, $to, $subject, $r['html'], $ics, $icsMethod, $r['text']);
    }

    /**
     * HTML and plain text of an email, through the Joomla layouts webgbooking.email.default and webgbooking.email.text: a template can override
     * them (templates/<template>/html/layouts/webgbooking/email/...). Any failure of an override falls back to the standard layout: an email is never lost.
     */
    public function renderEmail(array $m): array
    {
        $data = $m + ['lang' => $this->langTag(), 'brand' => $this->mailBrand()];
        try {
            $paths = [JPATH_PLUGINS . '/system/webgbooking/layouts'];
            $tpl   = $this->siteTemplateName();
            if ($tpl !== '') {
                $paths[] = JPATH_ROOT . '/templates/' . $tpl . '/html/layouts';         // added last = looked in first
            }
            $make = static function (string $id) use ($paths): FileLayout {
                $l = new FileLayout($id);
                foreach ($paths as $p) {
                    $l->addIncludePath($p);
                }

                return $l;
            };
            $html = trim((string) $make('webgbooking.email.default')->render($data));
            $text = (string) $make('webgbooking.email.text')->render($data);
            if ($html !== '') {
                return ['html' => $html, 'text' => $text !== '' ? $text : strip_tags($html)];
            }
        } catch (\Throwable $e) {
            $this->wlog('email layout override failed, standard layout used');
        }

        return EmailLayout::render($data);
    }

    /** The default site template (the one whose folder may hold layout overrides), also from the scheduler where no template is loaded. */
    private function siteTemplateName(): string
    {
        static $name = null;
        if ($name === null) {
            $name = '';
            try {
                $db   = Factory::getContainer()->get(DatabaseInterface::class);
                $name = (string) $db->setQuery(
                    $db->getQuery(true)->select($db->quoteName('template'))->from($db->quoteName('#__template_styles'))
                        ->where($db->quoteName('client_id') . ' = 0')->where($db->quoteName('home') . ' = ' . $db->quote('1'))
                )->loadResult();
                $name = preg_match('/^[A-Za-z0-9_.-]+$/', $name) ? $name : '';
            } catch (\Throwable $e) {
                $name = '';
            }
        }

        return $name;
    }

    /** A button for the blocks inside a custom text ({meet_block}), in the brand colours. */
    private function inlineButton(string $label, string $url): string
    {
        $b   = $this->mailBrand();
        $bg  = (string) $b['button'];
        $txt = EmailLayout::contrast('#ffffff', $bg) >= 4.5 ? '#ffffff' : '#111827';

        return '<table role="presentation" cellpadding="0" cellspacing="0" border="0" style="margin:16px 0;"><tr><td class="btn-td" bgcolor="' . $bg . '" style="background-color:' . $bg . ';border-radius:8px;"><a class="btn-a" href="' . htmlspecialchars($url, ENT_QUOTES, 'UTF-8') . '" style="display:inline-block;padding:13px 26px;font-family:Roboto,\'Segoe UI\',Helvetica,Arial,sans-serif;font-size:16px;line-height:20px;font-weight:700;color:' . $txt . ';text-decoration:none;border-radius:8px;">'
            . htmlspecialchars($label, ENT_QUOTES, 'UTF-8') . '</a></td></tr></table>';
    }

    /** Replace placeholders in a (default or admin-edited) HTML email template. */
    private function renderTpl(string $tpl, object $row, string $manageUrl, string $dateFmt): string
    {
        $e = fn($s) => htmlspecialchars((string) $s, ENT_QUOTES, 'UTF-8');

        // The "Payment received" line is part of the layout for every paid booking, so {payment_block} is empty here;
        // {amount} gives the amount for a text that wants to write it itself.
        $amount   = '';
        $payBlock = '';
        if (($row->payment_status ?? '') === 'paid' && (int) ($row->amount_cents ?? 0) > 0) {
            $amount = self::formatAmount((int) $row->amount_cents, (string) $row->currency, $this->langTag());
        }

        $kindLoc   = $this->rowLocation($row);
        $isPhone   = $kindLoc === 'phone';
        $meetBlock = '';
        if ($kindLoc === 'meet' && empty($row->meeting_url) && !empty($row->_meetPending)) {
            // The Google event is still being created: promise the link instead of showing an empty one.
            $meetBlock = '<p class="note-box t-head" style="margin:16px 0;padding:12px 16px;background-color:#f4f6fb;border:1px solid #d9deea;border-radius:8px;font-weight:600;">'
                . $e(Text::_('PLG_SYSTEM_WEBGBOOKING_EMAIL_MEET_PENDING')) . '</p>';
        } elseif ($isPhone) {
            // Phone appointment: no link, we say we will call the customer at the number they gave.
            $meetBlock = '<p class="note-box t-head" style="margin:16px 0;padding:12px 16px;background-color:#f4f6fb;border:1px solid #d9deea;border-radius:8px;font-weight:600;">'
                . $e(Text::sprintf('PLG_SYSTEM_WEBGBOOKING_EMAIL_PHONE_CALL', (string) $row->customer_phone)) . '</p>';
        } elseif ($kindLoc === 'place') {
            $meetBlock = '<p class="note-box t-head" style="margin:16px 0;padding:12px 16px;background-color:#f4f6fb;border:1px solid #d9deea;border-radius:8px;font-weight:600;">'
                . $e(Place::labelFor($row)) . '</p>';
        } elseif (!empty($row->meeting_url)) {
            $meetBlock = $this->inlineButton(Text::_('PLG_SYSTEM_WEBGBOOKING_EMAIL_MEET_BTN'), (string) $row->meeting_url);
        }
        $locLabel = $isPhone
            ? Text::sprintf('PLG_SYSTEM_WEBGBOOKING_LOC_PHONE_AT', (string) $row->customer_phone)
            : ($kindLoc === 'place' ? Place::labelFor($row) : Text::_('PLG_SYSTEM_WEBGBOOKING_LOC_MEET'));
        $cancelBlock = '<p class="t-muted" style="margin:18px 0 0;font-size:14px;color:#5b6074;"><a class="t-link" href="' . $e($manageUrl) . '" style="color:#1f3f9a;text-decoration:underline;">'
            . $e(Text::_('PLG_SYSTEM_WEBGBOOKING_EMAIL_MANAGE_LINK')) . '</a></p>';

        // Custom questions block (answers to the per-element custom form fields).
        $customBlock = '';
        $rows = '';
        foreach ($this->customAnswers($row) as $it) {
            $rows .= '<tr><td style="padding:4px 14px 4px 0;color:#6a6a6a;">' . $e($it['l']) . '</td><td style="padding:4px 0;font-weight:600;">' . $e($it['v']) . '</td></tr>';
        }
        if ($rows !== '') {
            $customBlock = '<table role="presentation" cellpadding="0" cellspacing="0" style="width:100%;border-collapse:collapse;margin-top:14px;">' . $rows . '</table>';
        }

        $out = self::fillTpl($tpl, [
            '{name}'         => $e($row->customer_name),
            '{email}'        => $e($row->customer_email),
            '{date}'         => $e($dateFmt),
            '{time}'         => $e($row->booking_time),
            '{phone}'        => $e($row->customer_phone ?: ''),
            '{notes}'        => $e($row->notes ?: ''),
            '{meet_url}'     => $e($row->meeting_url),
            '{cancel_url}'   => $e($manageUrl),
            '{meet_block}'   => $meetBlock,
            '{location_block}' => $meetBlock,
            '{cancel_block}' => $cancelBlock,
            '{custom}'       => $customBlock,
            '{location}'     => $e($locLabel),
            '{duration}'     => $e((string) $this->rowDuration($row)),
            '{event}'        => $e((string) ($row->event_name ?? '')),
            '{amount}'       => $e($amount),
            '{payment_block}' => $payBlock,
        ]);

        return $out;
    }

    /** Decode the stored custom-field answers as a list of ['l' => label, 'v' => value]. */
    private function customAnswers(object $row): array
    {
        $data = json_decode((string) ($row->custom_data ?? ''), true);
        if (!\is_array($data)) {
            return [];
        }
        $out = [];
        foreach ($data as $it) {
            if (\is_array($it) && isset($it['l'])) {
                $out[] = ['l' => (string) $it['l'], 'v' => (string) ($it['v'] ?? '')];
            }
        }

        return $out;
    }

    /** Custom answers as a flat label => value map (for webhook / sheet payloads). */
    private function customMap(object $row): array
    {
        $map = [];
        foreach ($this->customAnswers($row) as $it) {
            $map[$it['l']] = $it['v'];
        }

        return $map;
    }

    /** Send one HTML email with the optional .ics attachment. $to may be a string or an array. */
    private function sendHtmlMail($mf, $to, string $subject, string $html, string $ics, string $icsMethod = 'PUBLISH', ?string $text = null): void
    {
        $m = $mf->createMailer();
        $m->isHtml(true);
        $m->addRecipient($to);
        $m->setSubject($subject);
        $m->setBody($html);
        if ($text !== null) {
            $m->AltBody = $text;                       // the plain-text alternative of the same email
        }
        $fromName = trim((string) $this->params->get('mail_from_name', ''));
        $fromAddr = (string) $this->getApplication()->get('mailfrom', '');
        if ($fromName !== '' && $fromAddr !== '') {
            $m->setSender([$fromAddr, $fromName]);
        }
        if ($ics !== '') {
            $m->addStringAttachment($ics, 'appuntamento.ics', 'base64', 'text/calendar; charset=utf-8; method=' . $icsMethod);
        }
        if ($m->Send() !== true) {
            throw new \RuntimeException('mail not sent');
        }
    }

    /**
     * Calendar UID of the appointment. 0.33.0+: an HMAC of the booking id (the .ics travels by email and into other
     * people's calendars: the UID must not contain the manage_token, which is a credential). Note the link to move or cancel IS written,
     * on purpose and by option, in the description of the Google event of a booking WITHOUT a guest (see gcalDescription): that calendar
     * must be private. Bookings made before 0.33.0
     * (no fx_state) keep their old UID so their moved/cancelled updates still match the entry already in the calendar.
     */
    private function icsUid(object $row, string $host): string
    {
        if (($row->fx_state ?? null) === null && ($row->payment_status ?? null) === null) {
            return 'wgb-' . $row->id . '-' . $row->manage_token . '@' . $host;
        }

        return 'wgb-' . $row->id . '-' . substr(hash_hmac('sha256', 'uid|' . $row->id, (string) $this->getApplication()->get('secret')), 0, 20) . '@' . $host;
    }

    /**
     * Build an .ics (iCalendar) for the appointment. $method: PUBLISH (new), REQUEST (moved), CANCEL (cancelled).
     * Uses the booking's own duration; a phone appointment says "we call you at X" instead of a link.
     */
    private function buildIcs(object $row, string $method = 'PUBLISH', bool $forGuest = false): string
    {
        try {
            $tz     = new \DateTimeZone($this->siteTz());
            $utc    = new \DateTimeZone('UTC');
            $dur    = $this->rowDuration($row);
            $start  = new \DateTime($row->booking_date . ' ' . $row->booking_time . ':00', $tz);
            $end    = (clone $start)->modify('+' . $dur . ' minutes');
            $fmt    = fn(\DateTime $d) => (clone $d)->setTimezone($utc)->format('Ymd\THis\Z');
            $host   = parse_url(Uri::root(), PHP_URL_HOST) ?: 'webg';
            $esc    = fn($s) => str_replace(["\\", "\r", "\n", ',', ';'], ['\\\\', '', '\\n', '\\,', '\\;'], (string) $s);
            $evName = trim((string) ($row->event_name ?? ''));
            // for a customer in another zone the description says the time in their zone (the calendar app already shows it in the device's zone)
            $cvv     = $this->custView($row);
            $icsWhen = (!empty($cvv->_tz) && $method !== 'CANCEL') ? "\n" . $this->mailDay((string) $cvv->booking_date) . ' ' . $this->mailTime($cvv) : '';

            $lines = [
                'BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//WebG Booking//IT', 'CALSCALE:GREGORIAN', 'METHOD:' . $method,
                'BEGIN:VEVENT',
                'UID:' . $this->icsUid($row, (string) $host),
                'DTSTAMP:' . $fmt(new \DateTime('now', $utc)),
                'DTSTART:' . $fmt($start),
                'DTEND:' . $fmt($end),
                'SUMMARY:' . $esc($evName !== '' ? $evName : Text::_('PLG_SYSTEM_WEBGBOOKING_ICS_SUMMARY')),
            ];

            if ($this->rowLocation($row) === 'phone') {
                $call = $forGuest ? Text::_('PLG_SYSTEM_WEBGBOOKING_ICS_PHONE_GUEST') : Text::sprintf('PLG_SYSTEM_WEBGBOOKING_ICS_PHONE', (string) ($row->customer_phone ?? ''));
                $lines[] = 'DESCRIPTION:' . $esc($call . $icsWhen);
                $lines[] = 'LOCATION:' . $esc($call);
            } elseif ($this->rowLocation($row) === 'place') {
                $lines[] = 'DESCRIPTION:' . $esc(Place::labelFor($row) . $icsWhen);
                $lines[] = 'LOCATION:' . $esc(Place::addressFor($row) ?: Text::_('PLG_SYSTEM_WEBGBOOKING_LOC_PLACE'));
            } elseif (!empty($row->meeting_url)) {
                $lines[] = 'DESCRIPTION:' . $esc((string) $row->meeting_url . $icsWhen);
                $lines[] = 'LOCATION:' . $esc($row->meeting_url);
                $lines[] = 'URL:' . $esc($row->meeting_url);
            }
            $lines[] = 'STATUS:' . ($method === 'CANCEL' ? 'CANCELLED' : 'CONFIRMED');
            $lines[] = 'SEQUENCE:' . (int) ($row->seq ?? 0);
            $lines[] = 'END:VEVENT';
            $lines[] = 'END:VCALENDAR';

            return implode("\r\n", $lines) . "\r\n";
        } catch (\Throwable $e) {
            return '';
        }
    }

    /**
     * Google OAuth callback: exchange the code for tokens, store the encrypted
     * refresh token, then redirect back to the component admin.
     */
    private function oauthCallback(string $code, string $state): void
    {
        $app   = $this->getApplication();
        $admin = Uri::root() . 'administrator/index.php?option=com_webgbooking&view=google';

        try {
            $db  = Factory::getContainer()->get(DatabaseInterface::class);
            $row = $db->setQuery(
                $db->getQuery(true)->select('*')->from($db->quoteName('#__webgbooking_google'))
            )->loadObject();

            if (!$row || $state === '' || !hash_equals((string) $row->oauth_state, $state)) {
                $app->redirect($admin . '&wgberror=state');
                return;
            }

            $cid      = trim((string) $this->params->get('google_client_id', ''));
            $csec     = trim((string) $this->params->get('google_client_secret', ''));
            $redirect = Uri::root() . 'index.php?option=com_ajax&group=system&plugin=webgbooking&format=raw&action=oauth';

            $resp = $this->httpClient()->post(
                'https://oauth2.googleapis.com/token',
                [
                    'code'          => $code,
                    'client_id'     => $cid,
                    'client_secret' => $csec,
                    'redirect_uri'  => $redirect,
                    'grant_type'    => 'authorization_code',
                ],
                ['Content-Type' => 'application/x-www-form-urlencoded']
            );

            $data    = json_decode(self::httpBody($resp), true) ?: [];
            $refresh = $data['refresh_token'] ?? '';
            $email   = '';

            if (!empty($data['id_token'])) {
                $parts = explode('.', $data['id_token']);
                if (isset($parts[1])) {
                    $payload = json_decode(self::b64d(str_replace(['-', '_'], ['+', '/'], $parts[1])) ?: '', true) ?: [];
                    $email   = $payload['email'] ?? '';
                }
            }

            if ($refresh === '') {
                $app->redirect($admin . '&wgberror=token');
                return;
            }

            $upd = (object) [
                'id'            => $row->id,
                'refresh_token' => $this->enc($refresh),
                'account_email' => $email,
                'oauth_state'   => '',
                'updated'       => Factory::getDate()->toSql(),
            ];
            $db->updateObject('#__webgbooking_google', $upd, 'id');
            // another account is a choice made here; the same one again does not say which of two sites is the real one
            if (strcasecmp((string) ($row->account_email ?? ''), (string) $email) !== 0) {
                $this->googleConfirmSite();
            }

            $app->redirect($admin . '&wgbconnected=1');
        } catch (\Throwable $e) {
            $this->wlog(Text::_('PLG_SYSTEM_WEBGBOOKING_LOG_GOOGLE_OAUTH_FAILED'));
            $app->redirect($admin . '&wgberror=exchange');
        }
    }

    private function encKey(): string
    {
        return hash('sha256', (string) $this->getApplication()->get('secret'), true);
    }

    /** Authenticated encryption (AES-256-GCM), prefixed 'g:'. */
    private function enc(string $plain): string
    {
        $iv  = random_bytes(12);
        $tag = '';
        $ct  = openssl_encrypt($plain, 'aes-256-gcm', $this->encKey(), OPENSSL_RAW_DATA, $iv, $tag);

        return 'g:' . self::b64e($iv . $tag . $ct);
    }

    /** Decrypts GCM ('g:' prefix) or legacy CBC values. */
    private function dec(string $stored): string
    {
        $key = $this->encKey();

        if (strncmp($stored, 'g:', 2) === 0) {
            $raw = self::b64d(substr($stored, 2));

            return (string) openssl_decrypt(substr($raw, 28), 'aes-256-gcm', $key, OPENSSL_RAW_DATA, substr($raw, 0, 12), substr($raw, 12, 16));
        }

        $raw = self::b64d($stored);

        return (string) openssl_decrypt(substr($raw, 16), 'aes-256-cbc', $key, OPENSSL_RAW_DATA, substr($raw, 0, 16));
    }

    /**
     * The Google Calendar client of the site (service of the core, the only place that talks to Google Calendar): one per request. It uses the
     * HTTP client of this plugin (httpClient()), the key-value store and the log of this plugin, and the client id and secret of the Options.
     * Public so that a package asks the core instead of calling Google by itself.
     */
    public function googleCalendar(): GoogleCalendar
    {
        return $this->gcal ??= new GoogleCalendar(
            fn() => $this->httpClient(),
            fn(string $stored): string => $this->dec($stored),
            fn(string $k): ?string => $this->kvGet($k),
            function (string $k, string $v): void {
                $this->kvSet($k, $v);
            },
            function (string $k, bool $prefix): void {
                $this->kvDelete($k, $prefix);
            },
            function (string $line): void {
                $this->wlog($line);
            },
            (string) $this->params->get('google_client_id', ''),
            (string) $this->params->get('google_client_secret', '')
        );
    }

    /** Exchange the (encrypted) refresh token for a Google access token ('' = none). */
    private function googleAccessToken(string $refreshEnc): string
    {
        return $this->googleCalendar()->accessToken($refreshEnc);
    }

    /** Text for a Google event: no markup, no angle brackets (Google would show them as HTML), no control characters, bounded. */
    private function gcalText(string $s, int $max = 1000): string
    {
        $s = str_replace(['<', '>'], ' ', strip_tags($s));
        $s = (string) preg_replace('/[\x00-\x08\x0B\x0C\x0E-\x1F]/', '', $s);

        return trim(mb_substr($s, 0, $max));
    }

    /**
     * Description of the Google event, plain text, in the site language. What Marco needs to read in his calendar and what the
     * customer sees in theirs: kind of appointment and length, how it takes place (Meet link, or "I call you on <number>"), phone,
     * notes, answers to the questions, the guest, and the link to move or cancel.
     * The link to move or cancel is NOT written when the booking has a guest: the guest sees the whole description in the invite and
     * must not be able to cancel or move somebody else's appointment (the guest's own email never carries the link either).
     * $meetUrl: the Meet link when it is known (at insert it is not: Google makes it, and a second call adds it).
     */
    private function gcalDescription(object $row, string $meetUrl = ''): string
    {
        $P     = 'PLG_SYSTEM_WEBGBOOKING_';
        $name  = $this->gcalText((string) ($row->event_name ?? ''), 120);
        $name  = $name !== '' ? $name : Text::_($P . 'ICS_SUMMARY');
        $guest = trim((string) ($row->guest_email ?? ''));
        $L     = [Text::sprintf($P . 'GCAL_D_TYPE', $name, $this->rowDuration($row))];
        $ph    = $this->gcalText((string) ($row->customer_phone ?? ''), 40);

        // With a guest the description (which the guest reads in the invite) carries nothing personal of the customer: no phone number,
        // notes or answers, and no link to move or cancel. What the guest needs is what the appointment is and how to join.
        if ($this->rowLocation($row) === 'phone') {
            $L[] = $guest !== '' ? Text::_($P . 'GCAL_D_PHONE_CALL') : Text::sprintf($P . 'LOC_PHONE_AT', $ph);
        } else {
            $url = $meetUrl !== '' ? $meetUrl : (string) ($row->meeting_url ?? '');
            if ($this->rowLocation($row) === 'place') {
                $L[] = $this->gcalText(Place::labelFor($row), 300);
                $url = '';
            }
            if ($url !== '' && self::httpUrlOk($url)) {
                $L[] = Text::sprintf($P . 'GCAL_D_MEET', $url);
            }
            if ($ph !== '' && $guest === '') {
                $L[] = Text::sprintf($P . 'GCAL_D_PHONE', $ph);
            }
        }

        if ($guest === '') {
            $notes = $this->gcalText((string) ($row->notes ?? ''));
            if ($notes !== '') {
                $L[] = Text::sprintf($P . 'GCAL_D_NOTES', $notes);
            }
            foreach ($this->customAnswers($row) as $a) {
                $v = $this->gcalText($a['v'], 500);
                if ($v !== '') {
                    $L[] = $this->gcalText($a['l'], 120) . ': ' . $v;
                }
            }
            // the link to move or cancel: option of the plugin (default yes). Whoever can read the calendar can use it, so the
            // calendar that receives the appointments must stay private; it is never written when there is a guest.
            if (!empty($row->manage_token) && (int) $this->params->get('gcal_manage_link', 1) === 1) {
                $this->rootFrom($row);
                $L[] = '';
                $L[] = Text::sprintf($P . 'GCAL_D_MANAGE', $this->manageUrl($row));
            }
        } else {
            $L[] = Text::sprintf($P . 'GCAL_D_GUEST', $this->gcalText($guest, 200));
        }

        return implode("\n", $L);
    }

    /** "Google Meet: <link>" (just "Google Meet" while the link is not known) or "Telefonata: ti chiamo io al <numero>". */
    private function gcalLocation(object $row, string $meetUrl = ''): string
    {
        $P = 'PLG_SYSTEM_WEBGBOOKING_';
        if ($this->rowLocation($row) === 'phone') {
            return trim((string) ($row->guest_email ?? '')) !== '' ? Text::_($P . 'GCAL_LOC_PHONE_NONUM') : Text::sprintf($P . 'GCAL_LOC_PHONE', $this->gcalText((string) ($row->customer_phone ?? ''), 40));
        }
        if ($this->rowLocation($row) === 'place') {
            return $this->gcalText(Place::addressFor($row), 300) ?: Text::_($P . 'LOC_PLACE');
        }
        $url = $meetUrl !== '' ? $meetUrl : (string) ($row->meeting_url ?? '');

        return ($url !== '' && self::httpUrlOk($url)) ? Text::sprintf($P . 'GCAL_LOC_MEET_URL', $url) : Text::_($P . 'GCAL_LOC_MEET');
    }

    /** Title of the Google event: the service, the customer, and the number to call (never with a guest, who would read it). */
    private function gcalSummary(object $row): string
    {
        $evName  = trim((string) ($row->event_name ?? ''));
        $summary = ($evName !== '' ? $evName : 'WebG Booking') . ' - ' . $row->customer_name;

        return $summary . ($this->rowLocation($row) === 'phone' && empty($row->guest_email) ? ' (' . Text::sprintf('PLG_SYSTEM_WEBGBOOKING_GCAL_PHONE_TITLE', $row->customer_phone) . ')' : '');
    }

    private static function gcalAttendees(object $row): array
    {
        return array_merge(self::hasMail($row) ? [['email' => $row->customer_email]] : [], empty($row->guest_email) ? [] : [['email' => $row->guest_email]]);
    }

    /**
     * Create a Google Calendar event. For a Meet appointment it carries an auto-generated Google Meet link;
     * for a phone appointment it has NO conference, the number is in the title and the description.
     * Returns the Meet URL, or '' if Google is not connected / phone / on any failure.
     */
    private function createGoogleEvent(object $row): string
    {
        try {
            $db = Factory::getContainer()->get(DatabaseInterface::class);
            $g  = $db->setQuery(
                $db->getQuery(true)->select('*')->from($db->quoteName('#__webgbooking_google'))
            )->loadObject();

            if (!$g || empty($g->refresh_token) || $this->googleCopy()) {
                return '';
            }

            $token = $this->googleAccessToken((string) $g->refresh_token);

            if ($token === '') {
                return '';
            }

            $cal = $this->writeCalendar($g, $token, $row);
            if ($cal === null) {
                return ''; // Google did not say which calendars there are: no event for now, the retry of the task makes it
            }
            $tz    = $this->siteTz();
            $dur   = $this->rowDuration($row);
            $video = $this->rowLocation($row) === 'meet';   // only a video call asks Google for a Meet room
            $start = $row->booking_date . 'T' . $row->booking_time . ':00';
            $end   = (new \DateTime($start))->modify('+' . $dur . ' minutes')->format('Y-m-d\TH:i:s');

            $payload = [
                'summary'      => $this->gcalSummary($row),
                'description'  => $this->gcalDescription($row),
                'location'     => $this->gcalLocation($row),
                'start'        => ['dateTime' => $start, 'timeZone' => $tz],
                'end'          => ['dateTime' => $end, 'timeZone' => $tz],
                'attendees'    => self::gcalAttendees($row),
                // said out loud instead of trusting the defaults: the appointment is confirmed and blocks the time (free/busy)
                'transparency' => 'opaque',
                'status'       => 'confirmed',
                // for the site only (nobody sees them in the calendar): which booking of which site this event is
                'extendedProperties' => ['private' => ['wgb_id' => (string) $row->id, 'wgb_site' => $this->googleSiteMark()]],
            ];

            if ($video) {
                $payload['conferenceData'] = ['createRequest' => [
                    'requestId'             => 'wgb-' . substr(hash_hmac('sha256', 'meet|' . $row->id, (string) $this->getApplication()->get('secret')), 0, 16),
                    'conferenceSolutionKey' => ['type' => 'hangoutsMeet'],
                ]];
            }

            // The event id is chosen by us (base32hex: only 0-9 and a-v, so no "w"; derived from the booking id): inserting it twice answers 409
            // instead of creating a second event, so a retry after a lost answer finds the event that already exists.
            $gid = 'bk' . substr(hash_hmac('sha256', 'gevt|' . $row->id, (string) $this->getApplication()->get('secret')), 0, 40);
            $payload['id'] = $gid;
            $gc = $this->googleCalendar();

            // sendUpdates=all => Google emails the calendar invite to the customer and the guest (only on the real insert).
            $q    = ($video ? ['conferenceDataVersion' => 1] : []) + ['sendUpdates' => 'all'];
            // An earlier attempt went to another calendar and its answer never came back: the event may be there. Made again here it would be a second
            // one, with a second invitation (the id is unique in one calendar only): look for it first, and bring it along.
            $tried = trim((string) ($row->gcal_calendar ?? ''));
            $r     = null;
            $moved = false;
            if ($tried !== '' && self::calendarKey($tried, $g) !== self::calendarKey($cal, $g)) {
                $r = $gc->getEvent($token, $tried, $gid);
                if ($r['ok'] && ($r['data']['status'] ?? '') !== 'cancelled') {
                    $row->google_event_id = $gid;
                    $cal                  = $this->followOperator($g, $token, $row);
                    $moved                = $cal !== $tried;
                } elseif ($r['ok'] || \in_array($r['code'], [404, 410], true)
                    || ($r['code'] === 403 && !preg_match('/limit|quota/i', (string) ($r['data']['error']['errors'][0]['reason'] ?? '')))) {
                    $r = null; // not there, or no longer ours to look at (a 403 for too many calls says nothing: below)
                } else {
                    return ''; // not known: the next attempt asks again
                }
            }
            if ($r === null) {
                $this->keepGoogleCalendar($row, $cal);
                $r = $gc->insertEvent($token, $cal, $payload, $q);
            }
            $code = $r['code'];

            if ($code === 409) {
                // already created by an earlier attempt whose answer we never saw: fetch it
                $r    = $gc->getEvent($token, $cal, $gid);
                $code = $r['code'];
            }

            $data = $r['data'];

            if ($code >= 200 && $code < 300 && !empty($data['id']) && ($data['status'] ?? '') !== 'cancelled') {
                $row->google_event_id = (string) $data['id'];
                if (!$moved) {   // moved: followOperator() has just written down the calendar and the version
                    $this->keepGoogleState($row, $cal, $r);
                }
            } else {
                return '';
            }

            if (!$video) {
                return '';
            }

            $meetUrl = '';
            if (!empty($data['hangoutLink'])) {
                $meetUrl = (string) $data['hangoutLink'];
            } else {
                foreach (($data['conferenceData']['entryPoints'] ?? []) as $ep) {
                    if (($ep['entryPointType'] ?? '') === 'video' && !empty($ep['uri'])) {
                        $meetUrl = (string) $ep['uri'];
                        break;
                    }
                }
            }

            if ($meetUrl !== '') {
                // Google makes the Meet link, so it is only known now: add it to the description and to the place. sendUpdates=none:
                // the invite already went out with the Meet block, a second email for a text change would only confuse.
                $this->keepGoogleState($row, $cal, $gc->patchEvent($token, $cal, (string) $row->google_event_id, ['description' => $this->gcalDescription($row, $meetUrl), 'location' => $this->gcalLocation($row, $meetUrl)], 'none'));
            }

            return $meetUrl;
        } catch (\Throwable $e) {
            return '';
        }
    }

    /** A valid timezone identifier for the site (authoritative for slot times). */
    private function siteTz(): string
    {
        $tz = (string) ($this->getApplication()->get('offset') ?: date_default_timezone_get());

        try {
            new \DateTimeZone($tz);
        } catch (\Throwable $e) {
            $tz = 'UTC';
        }

        return $tz;
    }

    /**
     * Authoritative slot computation for a day, in the SITE timezone:
     * working hours / interval / duration, minus min-notice and Google busy times.
     */
    /** Availability rules read once from the settings (Options of the component). */
    private function slotConfig(array $ev = []): array
    {
        $ws = explode(':', (string) $this->params->get('work_start', '09:00'));
        $we = explode(':', (string) $this->params->get('work_end', '18:00'));
        $wd = Settings::workDays($this->params->get('work_days', null));

        return [
            'start'  => !empty($ev['ws']) ? ((int) explode(':', $ev['ws'])[0]) * 60 + (int) explode(':', $ev['ws'])[1] : ((int) ($ws[0] ?? 9)) * 60 + (int) ($ws[1] ?? 0),
            'end'    => !empty($ev['we']) ? ((int) explode(':', $ev['we'])[0]) * 60 + (int) explode(':', $ev['we'])[1] : ((int) ($we[0] ?? 18)) * 60 + (int) ($we[1] ?? 0),
            'iv'     => max(5, (int) $this->params->get('slot_interval', 30)),
            'dur'    => isset($ev['dur']) ? max(5, (int) $ev['dur']) : max(5, (int) $this->params->get('slot_duration', 30)),
            'notice' => (isset($ev['nt']) && $ev['nt'] !== null ? (int) $ev['nt'] : (int) $this->params->get('min_notice', 2)) * 3600,
            'window' => isset($ev['wn']) && $ev['wn'] !== null ? (int) $ev['wn'] : max(1, (int) $this->params->get('window_days', 30)),
            'days'   => !empty($ev['wd']) ? array_values($ev['wd']) : ($wd ?: [1, 2, 3, 4, 5]),
            // the hours and the weekdays are the service's own (they limit the opening hours of a place too) or the ones of the site
            'ownHours' => !empty($ev['ws']) || !empty($ev['we']),
            'ownDays'  => !empty($ev['wd']),
            // they come from the place of a meeting in person: they limit the shifts of an operator with hours of his own as well
            'atHours'  => !empty($ev['at']['h']),
            'atDays'   => !empty($ev['at']['d']),
            'bufBefore' => (isset($ev['bb']) ? max(0, (int) $ev['bb']) : max(0, (int) $this->params->get('buffer_before', 0))) * 60,
            'bufAfter'  => (isset($ev['ba']) ? max(0, (int) $ev['ba']) : max(0, (int) $this->params->get('buffer_after', 0))) * 60,
        ];
    }

    /**
     * One candidate for one day: its working windows (the hours of the site, the shifts of an operator, the exceptions), its busy times,
     * its bookings. With no schedules or exceptions that is the one window of the site on a working day, as the plugin always had.
     */
    private function dayCandidate(string $dayStr, \DateTimeZone $tz, array $c, array $busy, array $local, int $operatorId = 0): Candidate
    {
        $db   = Factory::getContainer()->get(DatabaseInterface::class);
        $wins = [];
        foreach (Planner::windows($db, $operatorId, 0, Planner::defaultLocationId($db), $dayStr, (int) $c['start'], (int) $c['end'], (array) $c['days'], $tz, !empty($c['ownHours']), !empty($c['ownDays']), !empty($c['atHours']), !empty($c['atDays']), $this->onlyLocation) as [$a, $b]) {
            $wins[] = self::window($dayStr, $tz, (int) $a, (int) $b);
        }

        return new Candidate($wins, $busy, $local, 1);
    }

    /** A stretch of wall-clock minutes of a day, as the engine wants it. @return array{0:int,1:int,2:int,3:int} */
    private static function window(string $dayStr, \DateTimeZone $tz, int $a, int $b): array
    {
        return [(new \DateTime(sprintf('%s %02d:%02d:00', $dayStr, intdiv($a, 60), $a % 60), $tz))->getTimestamp(),
                (new \DateTime($dayStr . ' 00:00:00', $tz))->modify('+' . $b . ' minutes')->getTimestamp(), $a, $b];
    }

    /**
     * The operators of one day, and the resources with them. A resource is looked at only at the times the operators offer, one window for each: with a
     * window of its own its times would start from another minute (a shift from 9:15, a room open from midnight) and the two would never meet.
     *
     * @param   list<array>                 $ops    operators as candidates
     * @param   array<array>                $res    resources as candidates
     * @param   array<string,array>         $busy   by candidate key
     * @param   callable(array,bool):array  $local  the bookings of a candidate (true = it is a resource)
     * @return  array<string,Candidate>
     */
    private function dayMap(string $dayStr, \DateTimeZone $tz, array $c, array $ops, array $res, array $busy, callable $local): array
    {
        $cmap = [];
        foreach ($ops as $o) {
            $cmap[$o['key']] = $this->dayCandidate($dayStr, $tz, $c, $busy[$o['key']] ?? [], $local($o, false), (int) $o['id']);
        }
        if (!$res) {
            return $cmap;
        }
        $at = [];
        foreach ($cmap as $cand) {
            foreach ($cand->windows as $w) {
                for ($m = (int) $w[2]; $m + (int) $c['dur'] <= (int) $w[3]; $m += (int) $c['iv']) {
                    $at[$m] ??= self::window($dayStr, $tz, $m, $m + (int) $c['dur']);
                }
            }
        }
        ksort($at);
        $db = Factory::getContainer()->get(DatabaseInterface::class);
        foreach ($res as $r) {
            $open = Planner::windows($db, 0, (int) $r['id'], (int) $r['loc'] > 0 ? (int) $r['loc'] : Planner::defaultLocationId($db), $dayStr, (int) $c['start'], (int) $c['end'], (array) $c['days'], $tz);
            $wins = array_filter($at, static function (array $w) use ($open): bool {
                foreach ($open as [$a, $b]) {
                    if ($w[2] >= $a && $w[3] <= $b) {
                        return true;
                    }
                }

                return false;
            });
            $cmap[$r['key']] = new Candidate(array_values($wins), $busy[$r['key']] ?? [], $local($r, true), max(1, (int) $r['cap']));
        }

        return $cmap;
    }

    /**
     * The pure engine for the candidates of one day: slots by candidate key, after the packages had their say.
     *
     * @param   array<string,Candidate>  $cmap
     * @return  array<string,string[]>
     */
    private function engineDay(string $dayStr, \DateTimeZone $tz, int $now, array $c, array $cmap): array
    {
        $in = new \WebG\Plugin\System\Webgbooking\Availability\DayInput(
            $dayStr,
            $tz,
            $now,
            (int) $c['dur'],
            (int) $c['iv'],
            (int) $c['bufBefore'],
            (int) $c['bufAfter'],
            (int) $c['notice'],
            (int) $c['window'],
            [0, 1, 2, 3, 4, 5, 6], // the working weekdays are decided by the windows of each candidate (Planner::windows)
            // the packages may remove or reorder candidates (no listener: the list stays as it is)
            Events::candidates($dayStr, $cmap)
        );

        return Events::slotsFilter($dayStr, \WebG\Plugin\System\Webgbooking\Availability\Engine::slots($in));
    }

    /** What the visitor is offered when several candidates can take the booking: any time at which at least one is free. One candidate: its list as it is. */
    private function unionSlots(array $by): array
    {
        if (\count($by) === 1) {
            return array_values((array) reset($by));
        }
        $all = [];
        foreach ($by as $slots) {
            foreach ((array) $slots as $t) {
                $all[$t] = true;
            }
        }
        $times = array_map('strval', array_keys($all));
        sort($times, SORT_STRING);

        return $times;
    }

    /**
     * What the plan of a service reads for a stretch of days (before any lock): the operators who can take it (at most $maxOps), the
     * resources it asks for, what each has busy in Google (ONE call) and its bookings. null = a calendar could not be read.
     *
     * "spotted": what a time asks for depends on where it falls (a room on the shifts, or several places and a service that asks for resources);
     * false on every site that has none of this, and nothing changes there.
     *
     * @return  array{ops:list<array>,res:array<string,array>,reqs:array,busy:array,local:array,spotted:bool}|null
     */
    private function planData(int $serviceId, string $from, string $toExclusive, \DateTimeZone $tz, bool $cache, int $maxOps = 0): ?array
    {
        $db   = Factory::getContainer()->get(DatabaseInterface::class);
        $ops  = $this->planCands($serviceId, $from);
        $ops  = $maxOps > 0 ? array_slice($ops, 0, $maxOps) : $ops;
        if (!$ops) {
            return null; // the operator asked for does not take this service
        }
        $reqs  = Planner::requirements($db, $serviceId);
        $rooms = Planner::rooms($db, array_map(static fn($o) => (int) $o['id'], $ops), $from, $toExclusive);
        $res   = $this->resCands(array_merge($reqs, [['qty' => 1, 'resources' => array_filter($rooms, static fn($r) => (int) $r->state === 1)]]));
        $busy  = $this->candBusy(array_merge($ops, array_values($res)), $from, $toExclusive, $tz, $cache);
        if ($busy === null) {
            return null;
        }
        $local = [];
        foreach ($ops as $o) {
            $local[$o['key']] = $this->localBookings($from, $toExclusive, $tz, 0, (int) $o['id']);
        }
        foreach ($res as $r) {
            $local[$r['key']] = $this->localBookings($from, $toExclusive, $tz, 0, 0, (int) $r['id']);
        }

        return ['ops' => $ops, 'res' => $res, 'reqs' => $reqs, 'busy' => $busy, 'local' => $local, 'spotted' => $rooms || ($reqs && Planner::placesOpen($db) > 1)];
    }

    /** The resources of the requirements as candidates, by key: their own calendar (none = no busy), their capacity. @return array<string,array> */
    private function resCands(array $reqs): array
    {
        $out = [];
        foreach ($reqs as $rq) {
            foreach ($rq['resources'] as $r) {
                $out['res:' . (int) $r->id] ??= $this->resCand($r);
            }
        }

        return $out;
    }

    private function resCand(object $r): array
    {
        $cal = trim((string) ($r->google_calendar_id ?? ''));

        return ['id' => (int) $r->id, 'key' => 'res:' . (int) $r->id, 'cal' => $cal !== '' ? [$cal] : [], 'cap' => max(1, (int) ($r->capacity ?? 1)), 'loc' => (int) ($r->location_id ?? 0), 'obj' => $r];
    }

    /** The candidates of a plan, for one day: operators, and the resources the service asks for. */
    private function planDay(string $dayStr, \DateTimeZone $tz, array $c, array $plan): array
    {
        return $this->dayMap($dayStr, $tz, $c, $plan['ops'], $plan['res'], $plan['busy'], static fn(array $x, bool $res): array => $plan['local'][$x['key']] ?? []);
    }

    /** Where an operator is during one day (the stretches of Windows::spots). */
    private function spotsOf(int $operatorId, string $dayStr, \DateTimeZone $tz, array $c): array
    {
        return Planner::spots(Factory::getContainer()->get(DatabaseInterface::class), $operatorId, $dayStr, (int) $c['start'], (int) $c['end'], (array) $c['days'], $tz, !empty($c['ownHours']), !empty($c['ownDays']), !empty($c['atHours']), !empty($c['atDays']), $this->onlyLocation);
    }

    private static function minuteOf(string $time): int
    {
        return (int) substr($time, 0, 2) * 60 + (int) substr($time, 3, 2);
    }

    /**
     * What the plan asks for at a time, given where the operator is then. null = the visit cannot be held.
     *
     * @param   array|null  $spots  the day of the operator (spotsOf), null when the plan is not "spotted"
     */
    private function reqsAt(array $plan, ?array $spots, string $time, array $c): ?array
    {
        return $spots === null ? $plan['reqs'] : Planner::requirementsAt(Factory::getContainer()->get(DatabaseInterface::class), $plan['reqs'], \WebG\Plugin\System\Webgbooking\Availability\Windows::spotAt($spots, self::minuteOf($time), (int) $c['dur']));
    }

    /** The place written on a booking: the one the visitor chose, else where the operator is at that time, else the one of the resource, of the shift, of the operator. */
    private function placeOf(DatabaseInterface $db, array $plan, array $c, int $operatorId, ?object $resource, string $date, string $time, \DateTimeZone $tz): int
    {
        if ($this->onlyLocation > 0) {
            return $this->onlyLocation;
        }
        $spot = empty($plan['spotted']) ? null : \WebG\Plugin\System\Webgbooking\Availability\Windows::spotAt($this->spotsOf($operatorId, $date, $tz, $c), self::minuteOf($time), (int) $c['dur']);

        return $spot !== null && $spot['loc'] > 0 ? $spot['loc'] : Planner::locationFor($db, $operatorId, $resource, $date, self::minuteOf($time));
    }

    /**
     * Slots of one day for a plan. Without resources: any time at which at least one operator is free. With resources: the operator must be
     * free AND the resources the service asks for must be free at the same time.
     */
    private function candSlots(string $dayStr, \DateTimeZone $tz, int $now, array $c, array $plan): array
    {
        // Operators who change the duration or the buffers of the service (service_operator) are worked out with their own values: the ones that
        // share the same values go together. Nobody changes anything (every site that has not configured it) = one group, the code of always.
        $groups = [];
        foreach ($plan['ops'] as $o) {
            $cc = $this->cfgFor($c, $o);
            $groups[$cc['dur'] . '|' . $cc['bufBefore'] . '|' . $cc['bufAfter']]['c'] = $cc;
            $groups[$cc['dur'] . '|' . $cc['bufBefore'] . '|' . $cc['bufAfter']]['ops'][] = $o;
        }
        if (\count($groups) > 1) {
            $all = [];
            foreach ($groups as $g) {
                foreach ($this->candSlotsOne($dayStr, $tz, $now, $g['c'], ['ops' => $g['ops']] + $plan) as $t) {
                    $all[$t] = true;
                }
            }
            $times = array_map('strval', array_keys($all));
            sort($times, SORT_STRING);

            return $times;
        }

        return $this->candSlotsOne($dayStr, $tz, $now, $groups ? reset($groups)['c'] : $c, $plan);
    }

    /** The availability rules of one candidate: those of the service, with the duration and buffers the operator changes for it (nothing changed = the same array). */
    private function cfgFor(array $c, array $cand): array
    {
        $ov = (array) ($cand['ov'] ?? []);
        if (isset($ov['dur'])) {
            $c['dur'] = (int) $ov['dur'];
        }
        if (isset($ov['bb'])) {
            $c['bufBefore'] = (int) $ov['bb'] * 60;
        }
        if (isset($ov['ba'])) {
            $c['bufAfter'] = (int) $ov['ba'] * 60;
        }

        return $c;
    }

    /** The resolved event (duration, buffers in minutes) of a booking taken by this candidate: the service's values with the operator's changes. */
    private function evFor(array $ev, array $cand): array
    {
        $ov = (array) ($cand['ov'] ?? []);
        foreach (['dur' => 'dur', 'bb' => 'bb', 'ba' => 'ba'] as $k => $to) {
            if (isset($ov[$k])) {
                $ev[$to] = (int) $ov[$k];
            }
        }

        return $ev;
    }

    /**
     * Duration, buffers and price of a booking taken by this candidate: the service's own values where he changes nothing.
     * Returns [event rules, price, is it paid, refusal message or null]. An override that cannot be read is refused (never sold for
     * free); a paid booking with no Stripe key is refused. Called for the operator the server chose and again for the one a package names.
     */
    private function pricingFor(array $ev, array $price, ?array $cand, string $sk): array
    {
        $evC     = $cand !== null ? $this->evFor($ev, $cand) : $ev;
        $priceC  = $price;
        $refusal = null;
        if ($cand !== null && isset($cand['ov']['price'])) {
            $op = (array) $cand['ov']['price'];
            if (!empty($op['invalid'])) {
                $this->alertStaff('price-invalid', Text::_('PLG_SYSTEM_WEBGBOOKING_ALERT_PRICE_SUBJECT'), Text::_('PLG_SYSTEM_WEBGBOOKING_ALERT_PRICE_BODY'), 24);
                $refusal = Text::_('PLG_SYSTEM_WEBGBOOKING_PAY_UNAVAILABLE');
            } else {
                $priceC = (int) $op['amt'] > 0 ? ['amt' => (int) $op['amt'], 'cur' => (string) ($op['cur'] ?? ($price['cur'] ?? 'EUR')), 'label' => (string) ($price['label'] ?? '')] : [];
            }
        }
        $priced = (int) ($priceC['amt'] ?? 0) > 0 && \in_array(strtoupper((string) ($priceC['cur'] ?? 'EUR')), self::CURRENCIES, true);
        if ($priced && $sk === '') {
            $refusal = Text::_('PLG_SYSTEM_WEBGBOOKING_PAY_UNAVAILABLE');
        }

        return [$evC, $priceC, $priced, $refusal];
    }

    /**
     * Writes on the row (not yet inserted) what depends on who takes it: duration, buffers, and the money. A paid booking is HELD
     * (awaiting_payment, amount, hold) until Stripe says paid; a free one is confirmed (or pending, when the element confirms by hand)
     * and its effects start at once. Called again when a package moves the booking to another operator, so the previous state is undone.
     */
    private function applyPricing(object $row, array $evC, array $priceC, bool $priced): void
    {
        $row->duration_min  = (int) $evC['dur'];
        $row->buffer_before = (int) $evC['bb'];
        $row->buffer_after  = (int) $evC['ba'];
        if (!isset($row->base_status)) {
            // the status a free booking gets (set once, before any package runs: it is not a column, see the INSERT)
            $row->base_status = (string) $row->status;
        }
        foreach (['fx_state', 'fx_steps', 'fx_tries', 'payment_status', 'amount_cents', 'currency', 'hold_until'] as $k) {
            unset($row->$k);
        }
        if ($priced) {
            $row->status         = 'awaiting_payment';
            $row->payment_status = 'pending';
            $row->amount_cents   = (int) $priceC['amt'];
            $row->currency       = strtoupper(substr((string) ($priceC['cur'] ?? 'EUR'), 0, 3));
            $row->hold_until     = Factory::getDate('+' . $this->holdMinutes() . ' minutes')->toSql();
        } else {
            $row->status   = $row->base_status;
            $row->fx_state = 'pending';
            $row->fx_steps = '{}';
            $row->fx_tries = 0;
        }
    }

    /** The availability rules with the duration and buffers a booking row (about to be written) really has: it is checked as it will be stored. */
    private function cfgOfRow(array $c, object $row): array
    {
        $c['dur']       = max(5, (int) ($row->duration_min ?? 0) ?: (int) $c['dur']);
        $c['bufBefore'] = max(0, (int) ($row->buffer_before ?? 0)) * 60;
        $c['bufAfter']  = max(0, (int) ($row->buffer_after ?? 0)) * 60;

        return $c;
    }

    /** Does this candidate look free at this time (before any lock, from the plan)? Only used to pick who to try under the locks. */
    private function candLooksFree(array $plan, string $date, string $time, \DateTimeZone $tz, int $now, array $c, array $cand): bool
    {
        try {
            if ($plan['reqs'] || $plan['spotted']) {
                return $this->resourceOptions($plan, $date, $time, $tz, $now, $c, $cand) !== []; // he may be free and his room not
            }
            $by = $this->engineDay($date, $tz, $now, $c, $this->planDay($date, $tz, $c, $plan));

            return \in_array($time, $by[$cand['key']] ?? [], true);
        } catch (\Throwable $e) {
            return true;
        }
    }

    private function candSlotsOne(string $dayStr, \DateTimeZone $tz, int $now, array $c, array $plan): array
    {
        $by = $this->engineDay($dayStr, $tz, $now, $c, $this->planDay($dayStr, $tz, $c, $plan));
        if (!$plan['reqs'] && !$plan['spotted']) {
            $opBy = [];
            foreach ($plan['ops'] as $o) {
                $opBy[$o['key']] = $by[$o['key']] ?? [];
            }

            return $this->unionSlots($opBy);
        }
        $all = [];
        foreach ($plan['ops'] as $o) {
            $spots = $plan['spotted'] ? $this->spotsOf((int) $o['id'], $dayStr, $tz, $c) : null;
            foreach ($by[$o['key']] ?? [] as $t) {
                $reqs = $this->reqsAt($plan, $spots, (string) $t, $c);
                if ($reqs === null) {
                    continue;
                }
                $free = [];
                foreach ($plan['res'] as $r) {
                    $free[(int) $r['id']] = \in_array($t, $by[$r['key']] ?? [], true);
                }
                if (Planner::pickResources($reqs, $free) !== null) {
                    $all[$t] = true;
                }
            }
        }
        $times = array_map('strval', array_keys($all));
        sort($times, SORT_STRING);

        return $times;
    }

    /**
     * Is this time free for this operator and, if given, this resource, with fresh bookings (call it inside the lock)? The busy times come from
     * before the lock. $excludeId leaves one booking out (the one being moved or paid). $res is the list of ALL the resources the booking uses
     * (one resource as a candidate, or null, are still accepted): each of them must be free at that time.
     *
     * @param  array|null  $res  list of resource candidates, a single one (it has a "key"), or null / empty = no resource
     */
    private function freeFor(string $date, string $time, \DateTimeZone $tz, int $now, array $c, array $cand, ?array $res, array $busy, int $excludeId = 0): bool
    {
        return \in_array($time, $this->freeTimes($date, $tz, $now, $c, $cand, $res, $busy, $excludeId), true);
    }

    /** The times of a day free for this operator and for every resource given. @return list<string> */
    private function freeTimes(string $date, \DateTimeZone $tz, int $now, array $c, array $cand, ?array $res, array $busy, int $excludeId = 0): array
    {
        $resList = $res === null ? [] : (isset($res['key']) ? [$res] : array_values($res));
        $next = (new \DateTime($date . ' 00:00:00', $tz))->modify('+1 day')->format('Y-m-d');
        $cmap = $this->dayMap($date, $tz, $c, [$cand], $resList, $busy, fn(array $x, bool $isRes): array => $this->localBookings($date, $next, $tz, $excludeId, $isRes ? 0 : (int) $x['id'], $isRes ? (int) $x['id'] : 0));
        $by = $this->engineDay($date, $tz, $now, $c, $cmap);
        $free = $by[$cand['key']] ?? [];
        foreach ($resList as $r) {
            $free = array_intersect($free, $by[$r['key']] ?? []);
        }

        return array_values($free);
    }

    /**
     * The complete sets of resources that look free for this operator at this time, best first, at most three: each set is what
     * pickResources() gives for ALL the requirements of the service (every resource of it is written and locked), tried with a different
     * resource first so a busy room does not stop the others. [[]] (one set with nothing in it) when the service asks for no resource.
     *
     * @param   int[]  $prefer  resources to be tried before the others (the ones a booking that moves already has)
     * @return  list<list<int>>
     */
    private function resourceOptions(array $plan, string $date, string $time, \DateTimeZone $tz, int $now, array $c, array $cand, array $prefer = []): array
    {
        if (!$plan['reqs'] && !$plan['spotted']) {
            return [[]];
        }
        $by   = $this->engineDay($date, $tz, $now, $c, $this->planDay($date, $tz, $c, $plan));
        if (!\in_array($time, $by[$cand['key']] ?? [], true)) {
            return [];
        }
        $asked = $this->reqsAt($plan, $plan['spotted'] ? $this->spotsOf((int) $cand['id'], $date, $tz, $c) : null, $time, $c);
        if (!$asked) {
            return $asked === null ? [] : [[]];
        }
        if ($prefer) {
            foreach ($asked as $i => $rq) {
                usort($asked[$i]['resources'], static fn($x, $y) => \in_array((int) $y->id, $prefer, true) <=> \in_array((int) $x->id, $prefer, true));
            }
        }
        $free = [];
        foreach ($plan['res'] as $r) {
            $free[(int) $r['id']] = \in_array($time, $by[$r['key']] ?? [], true);
        }
        // the room of the shift leaves nothing to choose: the first requirement after it is the one that is tried with each of its resources
        $k    = !empty($asked[0]['room']) && isset($asked[1]) ? 1 : 0;
        $opts = [];
        foreach ($asked[$k]['resources'] as $r0) {
            $reqs = $asked;
            $reqs[$k]['resources'] = array_merge([$r0], array_values(array_filter($reqs[$k]['resources'], static fn($x) => (int) $x->id !== (int) $r0->id)));
            $pick = Planner::pickResources($reqs, $free);
            if ($pick !== null && (int) ($pick[$k] ?? 0) === (int) $r0->id) {
                $set = array_map('intval', $pick);
                $key = $set;
                sort($key);
                $opts[implode(',', $key)] ??= $set;   // the same resources in another order are the same set
            }
        }

        return \array_slice(array_values($opts), 0, 3);
    }

    /**
     * What a stored booking needs read before its lock: its operator and resource as candidates, and what they have busy. null = Google cannot be read.
     * "plan" is there when the resources it needs depend on the time it goes to (see planData): the move picks them again. null = it keeps the ones it has.
     */
    private function rowBusy(object $row, string $date, string $next, \DateTimeZone $tz, ?array $dropOwn = null, bool $cache = false): ?array
    {
        $db   = Factory::getContainer()->get(DatabaseInterface::class);
        $cand = $this->candOfRow($db, $row);
        $res  = [];   // every resource of the booking (the first and the ones of the link table)
        foreach (Planner::bookingResources($db, $row) as $rid) {
            try {
                $o = $db->setQuery('SELECT * FROM ' . $db->quoteName('#__webgbooking_resources') . ' WHERE ' . $db->quoteName('id') . ' = ' . (int) $rid)->loadObject();
                if ($o) {
                    $res[] = $this->resCand($o);
                }
            } catch (\Throwable $e) {
            }
        }
        $sid   = (int) ($row->service_id ?? 0);
        $reqs  = Planner::requirements($db, $sid);
        $rooms = Planner::rooms($db, [(int) $cand['id']], $date, $next);
        $asked = $this->resCands($reqs);
        // what it has and its service does not ask for: the room of a shift is left with the shift, anything else stays with the booking
        $stray = false;
        $keep  = [];
        foreach (array_filter($res, static fn($r) => !isset($asked[$r['key']])) as $r) {
            if (Planner::isShiftRoom($db, (int) $r['id'])) {
                $stray = true;
            } elseif ((int) $r['obj']->state === 1) {
                $keep[] = ['qty' => 1, 'resources' => [$r['obj']]];
            }
        }
        // a package that is off picks nothing: the booking keeps what it has until it is on again
        // nor does one stay with something that has been switched off meanwhile: what the service asks for is picked again, or the time is refused
        $off    = array_filter($res, static fn($r) => (int) $r['obj']->state !== 1) !== [];
        $always = $stray || $off || ($reqs && Planner::placesOpen($db) > 1);
        $again  = Planner::structureOn() && ($rooms || $always);
        $reqs  = array_merge($reqs, $keep);
        $pool  = $this->resCands(array_merge($reqs, [['qty' => 1, 'resources' => array_filter($rooms, static fn($r) => (int) $r->state === 1)]]));
        $by = $this->candBusy(array_merge([$cand], $again ? array_values($pool + array_column($res, null, 'key')) : $res), $date, $next, $tz, $cache);
        if ($by === null) {
            return null;
        }
        if ($dropOwn) {
            // the booking's own event must not block its new slot
            $by[$cand['key']] = array_values(array_filter($by[$cand['key']], static fn($b) => !($b[0] === $dropOwn[0] && $b[1] === $dropOwn[1])));
        }

        $plan = null;
        if ($again) {
            $local = [$cand['key'] => $this->localBookings($date, $next, $tz, (int) $row->id, (int) $cand['id'])];
            foreach ($pool as $r) {
                $local[$r['key']] = $this->localBookings($date, $next, $tz, (int) $row->id, 0, (int) $r['id']);
            }
            $plan = ['ops' => [$cand], 'res' => $pool, 'reqs' => $reqs, 'busy' => $by, 'local' => $local, 'spotted' => true, 'always' => $always];
        }

        return ['cand' => $cand, 'res' => $res, 'busy' => $by, 'plan' => $plan];
    }

    /**
     * Take the locks for a booking that moves to a time, and make sure it is free there: with the resources it has, or with the ones it needs there
     * (rowBusy: "plan"), at most three sets of them. The locks are held only when "res" is not null: the caller releases them.
     *
     * @param   array  $rb  what rowBusy() read
     * @return  array{locks:list<string>,res:?list<array>,busy:bool}  busy = a lock could not be had and nothing says that the time is taken
     */
    private function takeFor(DatabaseInterface $db, array $rb, string $date, string $time, \DateTimeZone $tz, int $now, array $c, int $excludeId): array
    {
        $sets = [$rb['res']];
        if (!empty($rb['plan'])) {
            $plan = ['busy' => $rb['busy']] + $rb['plan'];
            $sets = array_map(static fn(array $ids): array => array_map(static fn(int $i): array => $plan['res']['res:' . $i], $ids),
                $this->resourceOptions($plan, $date, $time, $tz, $now, $c, $rb['cand'], array_map(static fn($r) => (int) $r['id'], $rb['res'])));
        }
        $busy = $taken = false;
        foreach ($sets as $i => $set) {
            $names = $this->candLocks($db, $date, (int) $rb['cand']['id'], array_map(static fn($r) => (int) $r['id'], $set));
            if (!Planner::acquire($db, $names, $i === \count($sets) - 1 ? Planner::LOCK_WAIT : 1)) {
                $busy = true;
                continue;
            }
            try {
                $free = $this->freeFor($date, $time, $tz, $now, $c, $rb['cand'], $set, $rb['busy'], $excludeId);
            } catch (\Throwable $e) {
                Planner::release($db, $names);
                throw $e;
            }
            if ($free) {
                return ['locks' => $names, 'res' => $set, 'busy' => false];
            }
            Planner::release($db, $names);
            $taken = true;
        }

        return ['locks' => [], 'res' => null, 'busy' => $busy && !$taken];
    }

    /**
     * Write a move, under the locks of takeFor(): what changes on the booking and, if they were picked again, its resources, in one statement with the
     * new time, so a booking is never at one time with the room of another. The locks are those of the new day: of two moves of the same booking to two
     * days each has its own, so the first thing written is its version, and who finds another one writes nothing.
     *
     * @param   ?array  $res  the resources it has now (null = the ones it had)
     * @return  bool  false = somebody else moved or cancelled it meanwhile
     */
    private function writeMove(DatabaseInterface $db, object $row, object $changes, array $rb, ?array $res): bool
    {
        $n = $db->quoteName(...);
        $db->setQuery($db->getQuery(true)->update($n('#__webgbooking_bookings'))->set($n('seq') . ' = ' . (int) $changes->seq)
            ->where($n('id') . ' = ' . (int) $row->id)->where('COALESCE(' . $n('seq') . ', 0) = ' . (int) ($row->seq ?? 0))->where($n('status') . ' = ' . $db->quote((string) $row->status)))->execute();
        if ($db->getAffectedRows() < 1) {
            return false;
        }
        $ids   = array_map(static fn($r) => (int) $r['id'], $res ?? []);
        $again = $res !== null && !empty($rb['plan']) && $ids !== array_map(static fn($r) => (int) $r['id'], $rb['res']);
        if ($again && Planner::hasColumn($db, 'resource_id')) {
            $changes->resource_id = $row->resource_id = $ids[0] ?? null;
        }
        $db->updateObject('#__webgbooking_bookings', $changes, 'id', true);
        if ($again) {
            Planner::relinkResources($db, (int) $row->id, $ids);
        }

        return true;
    }

    /** The place of a booking after a move to this time: where the operator is then, but one that keeps its resource stays where that is. */
    private function placeAfter(DatabaseInterface $db, object $row, array $rb, array $c, string $date, string $time, \DateTimeZone $tz): int
    {
        $op = (int) ($row->operator_id ?? 0);
        if (!Planner::hasColumn($db, 'location_id') || (empty($rb['plan']) && ((int) ($row->resource_id ?? 0) > 0 || $op <= 0))) {
            return (int) ($row->location_id ?? 0);
        }

        return $this->placeOf($db, $rb['plan'] ?? [], $c, (int) $rb['cand']['id'], null, $date, $time, $tz);
    }

    /** Slots for a single day (used as a fallback by the widget). */
    private function availableSlots(string $date, array $ev = []): void
    {
        if (!empty($ev['dead']) || !preg_match('/^\d{4}-\d{2}-\d{2}$/', $date)) {
            $this->respond(['slots' => []]);
        }

        try {
            $tz   = new \DateTimeZone($this->siteTz());
            $now  = (new \DateTime('now', $tz))->getTimestamp();
            $next = (new \DateTime($date . ' 00:00:00', $tz))->modify('+1 day')->format('Y-m-d');
            $plan = $this->planData((int) ($ev['svc'] ?? 0), $date, $next, $tz, true);
            if ($plan === null) {
                $this->respond(['slots' => [], 'unavailable' => true, 'message' => Text::_('PLG_SYSTEM_WEBGBOOKING_CAL_UNAVAILABLE')]);
            }

            $this->respond(['slots' => $this->candSlots($date, $tz, $now, $this->slotConfig($ev), $plan)]);
        } catch (\Throwable $e) {
            $this->respond(['slots' => []]);
        }
    }

    /**
     * Authoritative month availability: the SINGLE source the calendar uses to
     * decide which days are selectable AND which slots each day offers.
     * Returns { days: { "Y-m-d": ["HH:MM", ...] } } only for days with >=1 slot.
     */
    private function monthSlots(string $from, string $to, array $ev = []): void
    {
        $days = $this->freeDays($from, $to, $ev);
        if ($days === null) {
            $this->respond(['days' => (object) [], 'unavailable' => true, 'message' => Text::_('PLG_SYSTEM_WEBGBOOKING_CAL_UNAVAILABLE')]);
        }
        $this->respond(['days' => $days ?: (object) []]);
    }

    /** The month of the page that moves an appointment: the times its own check would accept, with its operator, its place and the resources it needs. */
    private function monthOfBooking(string $token, string $from, string $to): void
    {
        $row = $this->bookingByToken($token);
        if (!$row || $this->changeLocked($row)) {
            $this->respond(['days' => (object) []]);
        }
        $days = $this->moveDays($row, $from, $to);
        if ($days === null) {
            $this->respond(['days' => (object) [], 'unavailable' => true, 'message' => Text::_('PLG_SYSTEM_WEBGBOOKING_CAL_UNAVAILABLE')]);
        }
        $this->respond(['days' => $days ?: (object) []]);
    }

    /** Where the customer can move his booking, day by day (at most 62 days). null = the calendars could not be read. */
    private function moveDays(object $row, string $from, string $to): ?array
    {
        if (!preg_match('/^\d{4}-\d{2}-\d{2}$/', $from) || !preg_match('/^\d{4}-\d{2}-\d{2}$/', $to)) {
            return [];
        }
        try {
            $db    = Factory::getContainer()->get(DatabaseInterface::class);
            $tz    = new \DateTimeZone($this->siteTz());
            $now   = (new \DateTime('now', $tz))->getTimestamp();
            $ev    = $this->eventFromRow($row);
            $cfg   = $this->slotConfig($ev);
            $this->onlyLocation = (int) ($ev['lc'] ?? 0);
            $first = new \DateTimeImmutable(max($from, (new \DateTime('now', $tz))->format('Y-m-d')) . ' 00:00:00', $tz);
            $last  = min(new \DateTimeImmutable($to . ' 00:00:00', $tz), $first->modify('+62 days'), (new \DateTimeImmutable('today', $tz))->modify('+' . $cfg['window'] . ' days'));
            if ($first > $last) {
                return [];
            }
            $cand = $this->candOfRow($db, $row);
            $rb   = $this->rowBusy($row, $first->format('Y-m-d'), $last->modify('+1 day')->format('Y-m-d'), $tz, $this->ownBusy($row, $cand, $cand, $tz), true);
            if ($rb === null) {
                return null;
            }
            $out = [];
            for ($d = $first; $d <= $last; $d = $d->modify('+1 day')) {
                $day   = $d->format('Y-m-d');
                $times = $this->rowTimes($row, $rb, $day, $tz, $now, $cfg);
                if ($day === (string) $row->booking_date) {
                    $times = array_diff($times, [(string) $row->booking_time]);
                }
                if ($times) {
                    $out[$day] = array_values($times);
                }
            }

            return $out;
        } catch (\Throwable $e) {
            return [];
        }
    }

    /**
     * The times of a day a stored booking could go to: with the resources it has, or with the ones it would need there (rowBusy: "plan"). What was read
     * may cover many days, the move looks at one: on a day without rooms of the operator, a booking that keeps its resources keeps them here too.
     */
    private function rowTimes(object $row, array $rb, string $day, \DateTimeZone $tz, int $now, array $c): array
    {
        $plan = $rb['plan'];
        if ($plan && !$plan['always'] && !Planner::rooms(Factory::getContainer()->get(DatabaseInterface::class), [(int) $rb['cand']['id']], $day, (new \DateTimeImmutable($day))->modify('+1 day')->format('Y-m-d'))) {
            $plan = null;
        }

        return !$plan ? $this->freeTimes($day, $tz, $now, $c, $rb['cand'], $rb['res'], $rb['busy'], (int) $row->id) : $this->candSlotsOne($day, $tz, $now, $c, $plan);
    }

    /** The first free day and time from now on (site zone), looked for two months at a time and no further than about six months. */
    private function nextFree(array $ev): void
    {
        $day = new \DateTime('today', new \DateTimeZone($this->siteTz()));
        $end = (clone $day)->modify('+' . min(186, (int) $this->slotConfig($ev)['window']) . ' days');
        while ($day <= $end) {
            $to   = min((clone $day)->modify('+61 days'), $end);
            $days = $this->freeDays($day->format('Y-m-d'), $to->format('Y-m-d'), $ev);
            if ($days === null) {
                break;
            }
            if ($days) {
                $first = (string) array_key_first($days);
                $this->respond(['ok' => true, 'date' => $first, 'time' => (string) $days[$first][0]]);
            }
            $day = (clone $to)->modify('+1 day');
        }
        $this->respond(['ok' => false]);
    }

    /** The free times of every day of the range (at most 62 days): 'Y-m-d' => ['09:00', ...]. null = the calendars could not be read. */
    private function freeDays(string $from, string $to, array $ev): ?array
    {
        if (!empty($ev['dead']) || !preg_match('/^\d{4}-\d{2}-\d{2}$/', $from) || !preg_match('/^\d{4}-\d{2}-\d{2}$/', $to)) {
            return [];
        }

        try {
            $tz    = new \DateTimeZone($this->siteTz());
            $now   = (new \DateTime('now', $tz))->getTimestamp();
            $c     = $this->slotConfig($ev);
            $maxTs = (new \DateTime('today', $tz))->modify('+' . $c['window'] . ' days')->getTimestamp();

            $cur  = new \DateTime($from . ' 00:00:00', $tz);
            $last = new \DateTime($to . ' 00:00:00', $tz);

            // Cap the scanned range to a sane bound regardless of the requested window.
            if ($last->getTimestamp() - $cur->getTimestamp() > 86400 * 62) {
                $last = (clone $cur)->modify('+62 days');
            }

            $busyTo = (clone $last)->modify('+1 day')->format('Y-m-d');
            $plan = $this->planData((int) ($ev['svc'] ?? 0), $cur->format('Y-m-d'), $busyTo, $tz, true);
            if ($plan === null) {
                return null;
            }

            $days = [];

            while ($cur <= $last) {
                $dts    = $cur->getTimestamp();
                $dayStr = $cur->format('Y-m-d');

                if ($dts + 86400 > $now && $dts <= $maxTs) {
                    // the working weekdays are in the windows of each candidate, not here: an operator may work a day the site does not
                    $slots = $this->candSlots($dayStr, $tz, $now, $c, $plan);
                    if ($slots) {
                        $days[$dayStr] = $slots;
                    }
                }

                $cur->modify('+1 day');
            }

            return $days;
        } catch (\Throwable $e) {
            return [];
        }
    }

    // ------------------------------------------------------------------------------------------------
    // Small key/value store (throttles, freeBusy cache, one-time outcome tokens)
    // ------------------------------------------------------------------------------------------------

    private function kvGet(string $k): ?string
    {
        try {
            $db = Factory::getContainer()->get(DatabaseInterface::class);
            $v  = $db->setQuery(
                $db->getQuery(true)->select($db->quoteName('v'))->from($db->quoteName('#__webgbooking_kv'))->where($db->quoteName('k') . ' = ' . $db->quote($k))
            )->loadResult();

            return $v === null ? null : (string) $v;
        } catch (\Throwable $e) {
            return null;
        }
    }

    private function kvSet(string $k, string $v): void
    {
        try {
            $db = Factory::getContainer()->get(DatabaseInterface::class);
            $db->setQuery(
                'INSERT INTO ' . $db->quoteName('#__webgbooking_kv') . ' (' . $db->quoteName('k') . ',' . $db->quoteName('v') . ',' . $db->quoteName('updated') . ') VALUES ('
                . $db->quote($k) . ',' . $db->quote($v) . ',' . $db->quote(Factory::getDate()->toSql()) . ') ON DUPLICATE KEY UPDATE '
                . $db->quoteName('v') . ' = VALUES(' . $db->quoteName('v') . '), ' . $db->quoteName('updated') . ' = VALUES(' . $db->quoteName('updated') . ')'
            )->execute();
        } catch (\Throwable $e) {
        }
    }

    private function kvDelete(string $k, bool $prefix = false): void
    {
        try {
            $db = Factory::getContainer()->get(DatabaseInterface::class);
            $db->setQuery(
                $db->getQuery(true)->delete($db->quoteName('#__webgbooking_kv'))
                    ->where($prefix ? $db->quoteName('k') . ' LIKE ' . $db->quote($db->escape($k, true) . '%', false) : $db->quoteName('k') . ' = ' . $db->quote($k))
            )->execute();
        } catch (\Throwable $e) {
        }
    }

    /** Log without values: category webgbooking (administrator/logs when Joomla logging is on). */
    private function wlog(string $msg): void
    {
        static $ready = false;
        try {
            if (!$ready) {
                \Joomla\CMS\Log\Log::addLogger(['text_file' => 'webgbooking.php'], \Joomla\CMS\Log\Log::ALL, ['webgbooking']);
                $ready = true;
            }
            \Joomla\CMS\Log\Log::add($msg, \Joomla\CMS\Log\Log::WARNING, 'webgbooking');
        } catch (\Throwable $e) {
        }
    }

    /** Plain email to the staff, at most once every $hours for the same $key (so a failing calendar is one mail, not one per visitor). */
    private function alertStaff(string $key, string $subject, string $body, int $hours = 6, ?object $row = null): void
    {
        try {
            $last = (int) $this->kvGet('alert:' . $key);
            if ($last > 0 && time() - $last < $hours * 3600) {
                return;
            }
            $this->kvSet('alert:' . $key, (string) time());
            $tos = $this->staffRecipients($row);
            if (!$tos) {
                return;
            }
            $P   = 'PLG_SYSTEM_WEBGBOOKING_';
            $mf  = Factory::getContainer()->get(MailerFactoryInterface::class);
            if ($row !== null) {
                $this->rootFrom($row);
            }
            $lay = [
                'title'       => Text::_($P . 'MAIL_TITLE_ALERT'),
                'preheader'   => mb_substr($subject, 0, 120),
                'lead'        => array_values(array_filter(array_map('trim', preg_split('/\n+/', $body) ?: []), static fn($l) => $l !== '')),
                'footer_note' => Text::sprintf($P . 'MAIL_STAFF_FOOTER', (string) ($this->mailBrand()['name'])),
            ];
            if ($row !== null && isset($row->booking_date, $row->booking_time)) {
                $lay['summary']  = ['rows' => $this->mailRows($row, 'staff')];
                $lay['sections'] = $this->mailStaffSections($row);
                $lay['buttons']  = [['label' => Text::_($P . 'MAIL_BTN_BACKEND'), 'url' => $this->mailBackendUrl($row), 'primary' => true]];
            }
            $this->sendLayout($mf, $tos, $subject, $lay);
        } catch (\Throwable $e) {
        }
    }

    private function googleConnected(): bool
    {
        try {
            $db = Factory::getContainer()->get(DatabaseInterface::class);
            $g  = $db->setQuery($db->getQuery(true)->select('*')->from($db->quoteName('#__webgbooking_google')))->loadObject();

            return $g && !empty($g->refresh_token);
        } catch (\Throwable $e) {
            return false;
        }
    }

    /**
     * Google busy intervals over [from, toExclusive) as [startTs, endTs] pairs.
     * [] when Google is not connected. NULL when it IS connected but the answer cannot be trusted (revoked token,
     * timeout, API error): callers must then fail CLOSED (offer nothing) instead of treating the calendar as empty.
     * A short cache (90 s per range) spares the Google quota; $cache=false forces a fresh read (used to confirm a booking).
     */
    /** The Google connection (the single row of the site), or null when none is made. */
    private function googleConn(): ?object
    {
        try {
            $db = Factory::getContainer()->get(DatabaseInterface::class);
            $g  = $db->setQuery($db->getQuery(true)->select('*')->from($db->quoteName('#__webgbooking_google')))->loadObject();

            return ($g && !empty($g->refresh_token)) ? $g : null;
        } catch (\Throwable $e) {
            return null;
        }
    }

    /** The mark of this site on its Google events: a keyed hash of the secret of the site, never the secret. Public: the sync of a package compares it. */
    public function googleSiteMark(): string
    {
        return substr(hash_hmac('sha256', 'gsite', (string) $this->getApplication()->get('secret')), 0, 16);
    }

    /** Is this installation a copy (staging, a restored backup) of the one that was connected to Google? null = not looked at yet in this request. */
    private ?bool $isCopy = null;

    /** The last look at it failed: nothing is written now, but it is tried again as any other step that did not go through. */
    private bool $copyUnsure = false;

    /** Where this installation lives: its database and, when a browser asks (the command line may see another path), its folder. */
    private function installation(): array
    {
        $app  = $this->getApplication();
        $host = strtolower((string) $app->get('host'));
        $host = \in_array($host, ['127.0.0.1', '::1'], true) ? 'localhost' : $host;

        return [
            'db'   => hash('sha256', $host . '|' . $app->get('db') . '|' . Factory::getContainer()->get(DatabaseInterface::class)->getPrefix()),
            'path' => $app->isClient('cli') ? '' : hash('sha256', JPATH_ROOT),
        ];
    }

    /**
     * A copy of the site has the same Google access and the same bookings as the real one: whatever it wrote there would fall on the real appointments.
     * So a copy goes on reading the busy times and writes nothing, until somebody says in the panel that it is the real site (googleConfirmSite).
     * Public: the sync of a package stops too. A site where nothing was written down yet (an update) is taken for the real one.
     */
    public function googleCopy(): bool
    {
        if ($this->isCopy !== null) {
            return $this->isCopy;
        }
        if ($this->googleConn() === null) {
            return false;
        }
        $this->copyUnsure = false;
        try {
            $db   = Factory::getContainer()->get(DatabaseInterface::class);
            $n    = $db->quoteName(...);
            $rows = $db->setQuery($db->getQuery(true)->select($n(['k', 'v']))->from($n('#__webgbooking_kv'))->whereIn($n('k'), ['ginst', 'ginst:copy'], \Joomla\Database\ParameterType::STRING))->loadAssocList('k', 'v');
            $here = $this->installation();
            $was  = json_decode((string) ($rows['ginst'] ?? ''), true);
            if (!\is_array($was) || !isset($was['db'])) {
                $this->kvSet('ginst', (string) json_encode($here));

                return $this->isCopy = false;
            }
            $path = (string) ($was['path'] ?? '');
            $copy = !hash_equals((string) $was['db'], $here['db']) || ($here['path'] !== '' && $path !== '' && !hash_equals($path, $here['path']));
            if (!$copy && $here['path'] === '') {
                $copy = isset($rows['ginst:copy']);   // seen from a browser: the command line cannot tell
            } elseif (!$copy) {
                if ($path === '') {
                    $this->kvSet('ginst', (string) json_encode($here));
                }
                if (isset($rows['ginst:copy'])) {
                    $this->kvDelete('ginst:copy');
                }
            }
            $this->isCopy = $copy;
            if ($copy && !isset($rows['ginst:copy'])) {
                $this->kvSet('ginst:copy', '1');
                $lang = $this->keepLanguage();
                $this->useSiteLanguage();
                $this->alertStaff('gcopy', Text::_('PLG_SYSTEM_WEBGBOOKING_ALERT_GCOPY_SUBJECT'), Text::sprintf('PLG_SYSTEM_WEBGBOOKING_ALERT_GCOPY_BODY', $this->siteRoot()), 1);
            }

            return $copy;
        } catch (\Throwable $e) {
            $this->copyUnsure = $this->isCopy === null;

            return $this->isCopy ?? true;   // not known: better one write late than one on the appointments of another site
        }
    }

    /** "This is the real site": from here on it writes to Google, beginning with what it had left behind. */
    public function googleConfirmSite(): void
    {
        $this->kvSet('ginst', (string) json_encode($this->installation()));
        $this->kvDelete('ginst:copy');
        $was          = $this->isCopy;
        $this->isCopy = null;
        if ($was === false || $this->googleCopy()) {
            return;
        }
        $db   = Factory::getContainer()->get(DatabaseInterface::class);
        $n    = $db->quoteName(...);
        $rows = $db->setQuery($db->getQuery(true)->select($n(['id', 'fx_steps', 'gcal_etag']))->from($n('#__webgbooking_bookings'))
            ->where($n('booking_date') . ' >= ' . $db->quote(gmdate('Y-m-d', time() - 86400)))->where($n('status') . " IN ('pending', 'confirmed')")
            ->where('(' . $n('fx_steps') . " LIKE '%\"copy\"%' OR " . $n('gcal_etag') . ' = ' . $db->quote(self::GCAL_BEHIND) . ')')->order($n('booking_date') . ', ' . $n('id')))->loadObjectList() ?: [];
        $time = time();
        foreach ($rows as $r) {
            $steps = json_decode((string) $r->fx_steps, true) ?: [];
            if (\in_array('copy', $steps, true)) {
                // the retry of the task does the steps that were left out, and only those
                $upd = (object) ['id' => (int) $r->id, 'fx_steps' => (string) json_encode(array_filter($steps, static fn($s): bool => $s !== 'copy')), 'fx_state' => 'retry', 'fx_tries' => 0, 'fx_last' => null];
                $db->updateObject('#__webgbooking_bookings', $upd, 'id', true);
            } elseif (time() - $time < 15) {
                $this->syncGoogleEvent((int) $r->id);
            }
        }
    }

    /** One name for one calendar: the main one is "primary" and also the address of the account. */
    private static function calendarKey(string $cal, object $g): string
    {
        return $cal === 'primary' || strcasecmp($cal, trim((string) ($g->account_email ?? ''))) === 0 ? 'primary' : $cal;
    }

    /** The calendar the event of a booking is in: the one it was written to, or the one of the connection for a booking of before. */
    private function eventCalendar(object $g, object $row): string
    {
        return trim((string) ($row->gcal_calendar ?? '')) ?: ($g->calendar_id ?: 'primary');
    }

    /**
     * The calendar a new event goes to: the one of the operator if the connected account may write to it, else the one of the connection (and the
     * staff is told, once a day). null = Google did not say which calendars there are. An operator without a calendar of his own asks nothing to Google.
     */
    private function writeCalendar(object $g, string $token, object $row): ?string
    {
        $main = $g->calendar_id ?: 'primary';
        $db   = Factory::getContainer()->get(DatabaseInterface::class);
        $op   = Planner::operatorById($db, Planner::operatorOfRow($db, $row));
        $want = trim((string) ($op->google_write_calendar ?? ''));
        if ($want === '' || self::calendarKey($want, $g) === self::calendarKey($main, $g)) {
            return $main;
        }
        if (self::calendarKey($want, $g) === 'primary') {
            return $want;
        }
        $gc   = $this->googleCalendar();
        $list = $gc->writableCalendars($token, (string) $g->refresh_token);
        if ($list !== null && !\in_array($want, $list, true)) {
            $list = $gc->writableCalendars($token, (string) $g->refresh_token, false); // perhaps shared a minute ago
        }
        if ($list === null) {
            return null;
        }
        if (\in_array($want, $list, true)) {
            return $want;
        }
        $this->wlog('Google: the calendar of operator ' . (int) $op->id . ' is not one the connected account can write to, the calendar of the connection is used');
        $this->alertStaff('gcal:' . (int) $op->id, Text::_('PLG_SYSTEM_WEBGBOOKING_GCAL_REFUSED_SUBJECT'), Text::sprintf('PLG_SYSTEM_WEBGBOOKING_GCAL_REFUSED_BODY', (string) $op->title), 24);

        return $main;
    }

    /** The event is not in the calendar it was thought to be in: the one of its operator, if it is another (the answer to a move may have been lost). */
    private function otherCalendar(object $g, string $token, object $row, string $cal): ?string
    {
        $to = $this->writeCalendar($g, $token, $row);

        return $to !== null && self::calendarKey($to, $g) !== self::calendarKey($cal, $g) ? $to : null;
    }

    /**
     * The event goes where its operator writes now: when the booking passes to another operator, when he has changed calendar, or when an earlier move did
     * not go through. It is MOVED, never deleted and made again (the customer would get a second invitation). Returns the calendar the event is
     * in now; when Google does not move it, it stays where it was and the next change tries again. Nothing is asked to Google when it is already there.
     */
    private function followOperator(object $g, string $token, object $row): string
    {
        $from = $this->eventCalendar($g, $row);
        $to   = $this->writeCalendar($g, $token, $row);
        if ($to === null || self::calendarKey($to, $g) === self::calendarKey($from, $g)) {
            return $from;
        }
        $gc = $this->googleCalendar();
        $id = (string) $row->google_event_id;
        $r  = $gc->moveEvent($token, $from, $id, $to, 'none');
        if (!$r['ok']) {
            // the answer may have been lost after the move was done: look for it there
            $r = $gc->getEvent($token, $to, $id);
            if (!$r['ok'] || ($r['data']['status'] ?? '') === 'cancelled') {
                $this->wlog('Google: the event of booking ' . (int) $row->id . ' could not be moved to the calendar in use now, it stays where it is');

                return $from;
            }
        }
        $this->keepGoogleState($row, $to, $r);

        return $to;
    }

    /** Where the event is about to be made, written BEFORE asking Google: if the answer is lost, the next attempt knows where to look. */
    private function keepGoogleCalendar(object $row, string $cal): void
    {
        $db = Factory::getContainer()->get(DatabaseInterface::class);
        if ((string) ($row->gcal_calendar ?? '') !== $cal && (int) ($row->id ?? 0) > 0 && Planner::hasColumn($db, 'gcal_calendar')) {
            $upd = (object) ['id' => (int) $row->id, 'gcal_calendar' => $cal];
            $db->updateObject('#__webgbooking_bookings', $upd, 'id');
        }
        $row->gcal_calendar = $cal;
    }

    /** After a write of ours that went through: in which calendar the event is and its version (etag), on the row and in the table. */
    private function keepGoogleState(object $row, string $cal, array $answer): void
    {
        if (!$answer['ok'] || ($answer['data']['status'] ?? '') === 'cancelled') {
            return;   // Google also accepts a write on an event somebody deleted, which stays deleted: that version is not ours
        }
        $row->gcal_calendar = $cal;
        $row->gcal_etag     = mb_substr((string) ($answer['data']['etag'] ?? ''), 0, 190) ?: null;
        $db                 = Factory::getContainer()->get(DatabaseInterface::class);
        if ((int) ($row->id ?? 0) > 0 && Planner::hasColumn($db, 'gcal_calendar') && Planner::hasColumn($db, 'gcal_etag')) {
            $upd = (object) ['id' => (int) $row->id, 'gcal_calendar' => $row->gcal_calendar, 'gcal_etag' => $row->gcal_etag];
            $db->updateObject('#__webgbooking_bookings', $upd, 'id', true);
        }
    }

    /** The calendars read for busy times by the Google row (all the operators who have none of their own read these). */
    private function googleReads(object $g): array
    {
        $reads = json_decode((string) ($g->read_calendars ?? ''), true);

        return \is_array($reads) && $reads ? $reads : [$g->calendar_id ?: 'primary'];
    }

    private function googleBusy(string $from, string $toExclusive, \DateTimeZone $tz, bool $cache = true, ?array $calendars = null): ?array
    {
        $g = $this->googleConn();
        if ($g === null) {
            return [];
        }
        $map = $this->googleBusyMap($g, $from, $toExclusive, $tz, $cache, $calendars ? array_values($calendars) : $this->googleReads($g)); // the operator's own calendars (null = those of the Google row, as always)

        return $map === null ? null : ($map ? array_merge(...array_values($map)) : []);
    }

    /**
     * One freeBusy call for any number of calendars: the busy intervals by calendar, in the order Google answers. null = Google could not be
     * read (token, answer, one of the calendars): the caller offers nothing (fail closed). Cached 90 s per set of calendars.
     *
     * @param   string[]  $reads
     * @return  array<string,array>|null
     */
    private function googleBusyMap(object $g, string $from, string $toExclusive, \DateTimeZone $tz, bool $cache, array $reads): ?array
    {
        $gc  = $this->googleCalendar();
        $map = $gc->freeBusy((string) $g->refresh_token, $from, $toExclusive, $tz, $cache, $reads);

        return $map ?? $this->googleBusyFailed($gc->lastFailure() ?: 'exception');
    }

    private function googleBusyFailed(string $why): ?array
    {
        $this->wlog(Text::sprintf('PLG_SYSTEM_WEBGBOOKING_LOG_GOOGLE_BUSY', $why));
        $this->alertStaff('gcal-busy', Text::_('PLG_SYSTEM_WEBGBOOKING_ALERT_GCAL_SUBJECT'), Text::sprintf('PLG_SYSTEM_WEBGBOOKING_ALERT_GCAL_BODY', $why), 6);

        return null;
    }

    /** The freeBusy cache must not outlive a change we made to the calendar. */
    private function purgeBusyCache(): void
    {
        $this->googleCalendar()->purgeBusyCache();
    }

    /** Load a non-cancelled booking by its management token. */
    private function bookingByToken(string $token): ?object
    {
        if (strlen($token) < 16) {
            return null;
        }

        try {
            $db  = Factory::getContainer()->get(DatabaseInterface::class);
            $row = $db->setQuery(
                $db->getQuery(true)
                    ->select('*')
                    ->from($db->quoteName('#__webgbooking_bookings'))
                    ->where($db->quoteName('manage_token') . ' = ' . $db->quote($token))
                    ->where($db->quoteName('status') . ' NOT IN (' . $db->quote('cancelled') . ',' . $db->quote('awaiting_payment') . ',' . $db->quote('expired') . ',' . $db->quote('needs_review') . ')')
            )->loadObject();

            return $row ?: null;
        } catch (\Throwable $e) {
            return null;
        }
    }

    /** Self-service page: shows the appointment and a cancel button (POST). */
    private function managePage(string $token): void
    {
        $row = $this->bookingByToken($token);
        $e   = fn($s) => htmlspecialchars((string) $s, ENT_QUOTES, 'UTF-8');

        if (!$row) {
            $this->htmlPage(
                Text::_('PLG_SYSTEM_WEBGBOOKING_MANAGE_NOT_FOUND_TITLE'),
                '<h1>' . $e(Text::_('PLG_SYSTEM_WEBGBOOKING_MANAGE_NOT_FOUND_TITLE')) . '</h1>'
                . '<p class="muted">' . $e(Text::_('PLG_SYSTEM_WEBGBOOKING_MANAGE_NOT_FOUND')) . '</p>'
            );
        }

        $mv      = $this->custView($row);               // the date and time as this customer sees them (their zone)
        $dateFmt = $this->rowDateFmt($mv);
        $timeTxt = !empty($mv->_tz) ? $this->mailTime($mv) : (string) $mv->booking_time;

        if ($this->rowLocation($row) === 'phone') {
            $meet = '<tr><td>' . $e(Text::_('PLG_SYSTEM_WEBGBOOKING_LOCATION')) . '</td><td>' . $e(Text::sprintf('PLG_SYSTEM_WEBGBOOKING_LOC_PHONE_AT', (string) $row->customer_phone)) . '</td></tr>';
        } elseif ($this->rowLocation($row) === 'place') {
            $meet = '<tr><td>' . $e(Text::_('PLG_SYSTEM_WEBGBOOKING_LOCATION')) . '</td><td id="wgb-m-where">' . $e(Place::labelFor($row)) . '</td></tr>';
        } else {
            $meet = $row->meeting_url
                ? '<tr><td>' . $e(Text::_('PLG_SYSTEM_WEBGBOOKING_EMAIL_MEET_BTN')) . '</td><td><a href="' . $e($row->meeting_url) . '">' . $e($row->meeting_url) . '</a></td></tr>'
                : '';
        }

        // Reschedule widget: the booking calendar in calendar-only mode, authorised by the token.
        $asset = Uri::root(true) . '/plugins/system/webgbooking/yootheme/elements/booking/assets';
        $ver   = self::ASSET_VER;
        // The manage page is standalone (outside the YOOtheme template), so UIkit isn't present.
        // UIkit is bundled locally (no third-party CDN — privacy + JED compliant + works offline).
        $head  = '<link rel="stylesheet" href="' . $e($asset . '/uikit/css/uikit.min.css?' . $ver) . '">'
            . '<link rel="stylesheet" href="' . $e($asset . '/wgb.css?' . $ver) . '">'
            . '<script src="' . $e($asset . '/uikit/js/uikit.min.js?' . $ver) . '"></script>'
            . '<script src="' . $e($asset . '/uikit/js/uikit-icons.min.js?' . $ver) . '"></script>'
            . '<script src="' . $e($asset . '/wgb.js?' . $ver) . '" defer></script>';

        $cfg = [
            'locale'  => $this->getApplication()->getLanguage()->getTag(),
            'cols'    => 3,
            'mode'    => 'reschedule',
            'token'   => $row->manage_token,
            'ev'      => self::signEv($this->eventFromRow($row), (string) $this->getApplication()->get('secret')),
            'duration' => $this->rowDuration($row),
            'openFirst' => (int) $this->params->get('open_first', 1) === 1,
            'window'   => (int) $this->slotConfig($this->eventFromRow($row))['window'],
            'phone'    => ChangePolicy::phone($row),
            'ajaxUrl' => Uri::root(true) . '/index.php?option=com_ajax&group=system&plugin=webgbooking&format=json',
            'siteTz'  => $this->siteTz(),
            // what the appointment is now (the customer's own zone): the confirmation shows it next to the new one
            'rsFromTxt' => trim($dateFmt . ', ' . $timeTxt, ' ,'),
            'labels'  => [
                'rsFrom'    => Text::_('PLG_SYSTEM_WEBGBOOKING_RS_FROM'),
                'rsTo'      => Text::_('PLG_SYSTEM_WEBGBOOKING_RS_TO'),
                'calUnavailable' => Text::_('PLG_SYSTEM_WEBGBOOKING_CAL_UNAVAILABLE'),
                'tzLabel'   => Text::_('PLG_SYSTEM_WEBGBOOKING_TZ_LABEL'),
                'stepTime'  => Text::_('PLG_SYSTEM_WEBGBOOKING_STEP_TIME'),
                'noSlots'   => Text::_('PLG_SYSTEM_WEBGBOOKING_NO_SLOTS'),
                'back'      => Text::_('PLG_SYSTEM_WEBGBOOKING_BACK'),
                'loading'   => Text::_('PLG_SYSTEM_WEBGBOOKING_LOADING'),
                'prevMonth' => Text::_('PLG_SYSTEM_WEBGBOOKING_PREV_MONTH'),
                'nextMonth' => Text::_('PLG_SYSTEM_WEBGBOOKING_NEXT_MONTH'),
                'rsIntro'   => Text::_('PLG_SYSTEM_WEBGBOOKING_RESCHEDULE_INTRO'),
                'rsConfirm' => Text::_('PLG_SYSTEM_WEBGBOOKING_RESCHEDULE_CONFIRM'),
                'rsOk'      => Text::_('PLG_SYSTEM_WEBGBOOKING_RESCHEDULE_OK'),
                'bookErr'   => Text::_('PLG_SYSTEM_WEBGBOOKING_BOOK_ERR'),
            ] + WidgetConfig::extraLabels(),
        ];
        $cfgAttr = htmlspecialchars(json_encode($cfg, JSON_UNESCAPED_UNICODE), ENT_QUOTES, 'UTF-8');

        $cancelAction = Uri::root() . 'index.php?option=com_ajax&group=system&plugin=webgbooking&format=html&action=cancel';

        $locked = $this->changeLocked($row);
        $rule   = $locked ? '' : ChangePolicy::text(($row->payment_status ?? '') === 'paid');
        $body   = '<h1>' . $e(Text::_('PLG_SYSTEM_WEBGBOOKING_MANAGE_TITLE')) . '</h1>'
            . ($locked ? '' : '<p class="muted">' . $e(Text::_('PLG_SYSTEM_WEBGBOOKING_MANAGE_INTRO') . ($rule !== '' ? ' ' . $rule : '')) . '</p>')
            . '<table>'
            . '<tr><td>' . $e(Text::_('PLG_SYSTEM_WEBGBOOKING_EMAIL_LABEL_DATE')) . '</td><td id="wgb-m-date">' . $e($dateFmt) . '</td></tr>'
            . '<tr><td>' . $e(Text::_('PLG_SYSTEM_WEBGBOOKING_EMAIL_LABEL_TIME')) . '</td><td id="wgb-m-time">' . $e($timeTxt) . '</td></tr>'
            . '<tr><td>' . $e(Text::_('PLG_SYSTEM_WEBGBOOKING_FIELD_NAME')) . '</td><td>' . $e($row->customer_name) . '</td></tr>'
            . $meet
            . '</table>'
            . ($locked
                ? '<hr><p class="muted">' . $e(ChangePolicy::lockedText($row)) . '</p>' . $this->callButton($row)
                : '<h2 id="reschedule">' . $e(Text::_('PLG_SYSTEM_WEBGBOOKING_MANAGE_RESCHEDULE_TITLE')) . '</h2>'
                . '<p class="muted">' . $e(Text::_('PLG_SYSTEM_WEBGBOOKING_RS_STEPS')) . '</p>'
                . '<div class="wgb-booking" data-wgb="' . $cfgAttr . '"></div>'
                . '<hr>'
                . '<details id="cancel"><summary class="btn btn-ghost">' . $e(Text::_('PLG_SYSTEM_WEBGBOOKING_MANAGE_CANCEL_BTN')) . '</summary>'
                . '<form method="post" action="' . $e($cancelAction) . '">'
                . '<p><strong>' . $e(Text::_('PLG_SYSTEM_WEBGBOOKING_CANCEL_SURE')) . '</strong></p>'
                . '<label for="wgb-why">' . $e(Text::_('PLG_SYSTEM_WEBGBOOKING_CANCEL_WHY')) . '</label><textarea id="wgb-why" name="reason" rows="3" maxlength="500"></textarea>'
                . '<input type="hidden" name="token" value="' . $e($row->manage_token) . '">'
                . '<button type="submit" class="btn btn-danger">' . $e(Text::_('PLG_SYSTEM_WEBGBOOKING_CANCEL_YES')) . '</button>'
                . '</form></details>'
                // the link "cancel" of the emails opens the question
                . '<script>(function(){var d=document.getElementById("cancel");function o(){if(location.hash==="#cancel"){d.open=true;d.scrollIntoView();}}o();addEventListener("hashchange",o);})();</script>');

        $this->htmlPage(Text::_('PLG_SYSTEM_WEBGBOOKING_MANAGE_TITLE'), $body, $head);
    }

    private function callButton(object $row): string
    {
        $n = ChangePolicy::phone($row);
        $e = static fn($s) => htmlspecialchars((string) $s, ENT_QUOTES, 'UTF-8');

        return $n !== '' ? '<p><a class="btn btn-ghost" href="tel:' . $e(preg_replace('/[^0-9+]/', '', $n)) . '">' . $e(Text::sprintf('PLG_SYSTEM_WEBGBOOKING_CHG_CALL_BTN', $n)) . '</a></p>' : '';
    }

    /** Cancel a booking (POST only): delete the calendar event, notify, confirm. */
    private function cancelBooking(string $token): void
    {
        if (strtoupper((string) $this->getApplication()->getInput()->getMethod()) !== 'POST') {
            $this->managePage($token); // A GET just shows the page (prevents prefetch cancellation).
            return;
        }

        $row = $this->bookingByToken($token);
        $e   = fn($s) => htmlspecialchars((string) $s, ENT_QUOTES, 'UTF-8');

        if (!$row) {
            $this->htmlPage(
                Text::_('PLG_SYSTEM_WEBGBOOKING_MANAGE_NOT_FOUND_TITLE'),
                '<h1>' . $e(Text::_('PLG_SYSTEM_WEBGBOOKING_MANAGE_NOT_FOUND_TITLE')) . '</h1>'
                . '<p class="muted">' . $e(Text::_('PLG_SYSTEM_WEBGBOOKING_MANAGE_NOT_FOUND')) . '</p>'
            );
        }

        if ($this->changeLocked($row)) {
            $this->htmlPage(
                Text::_('PLG_SYSTEM_WEBGBOOKING_MANAGE_TITLE'),
                '<h1>' . $e(Text::_('PLG_SYSTEM_WEBGBOOKING_MANAGE_TITLE')) . '</h1><p class="muted">'
                . $e(ChangePolicy::lockedText($row)) . '</p>' . $this->callButton($row)
            );
        }

        $paid = ($row->payment_status ?? '') === 'paid' && (int) ($row->amount_cents ?? 0) > 0;
        try {
            // why, in the customer's own words, if they wrote it: for the staff only
            $this->cancelRow($row, false, true, mb_substr(trim(strip_tags((string) $this->getApplication()->getInput()->post->getString('reason', ''))), 0, 500));
        } catch (\Throwable $ex) {
        }

        $this->htmlPage(
            Text::_('PLG_SYSTEM_WEBGBOOKING_MANAGE_CANCELLED_TITLE'),
            '<h1 class="ok">' . $e(Text::_('PLG_SYSTEM_WEBGBOOKING_MANAGE_CANCELLED_TITLE')) . '</h1>'
            . '<p class="muted">' . $e(Text::_('PLG_SYSTEM_WEBGBOOKING_MANAGE_CANCELLED_MSG')) . '</p>'
            . ($paid ? '<p class="muted"><strong>' . $e(Text::sprintf('PLG_SYSTEM_WEBGBOOKING_CANCEL_REFUND_CUSTOMER', self::formatAmount((int) $row->amount_cents, (string) $row->currency, $this->langTag()))) . '</strong></p>' : '')
        );
    }

    /**
     * Cancel one booking from the admin (component list/detail, single or bulk). Does the same thing the
     * customer's own "cancel" does: status, Google event removal, cancellation email to the customer (with an
     * .ics CANCEL so it leaves their calendar). The staff notification is skipped: staff is the one cancelling.
     *
     * $tell false: nobody writes to the customer, neither this site nor Google Calendar; the actions log says that it was a choice.
     *
     * @return array{status:string, google:?bool, mail:bool, refund?:bool, quiet?:bool}  status: ok | already | missing | error
     */
    public function adminCancelBooking(int $id, ?array $scope = null, bool $tell = true): array
    {
        $lang = $this->keepLanguage();
        // S1-12: the scope of the roles (level edit) is mandatory; without it, or with a booking out of it, nothing is cancelled
        if ($scope === null) {
            return ['status' => 'forbidden', 'google' => null, 'mail' => false];
        }
        try {
            $db  = Factory::getContainer()->get(DatabaseInterface::class);
            $row = $db->setQuery(
                $db->getQuery(true)
                    ->select('*')
                    ->from($db->quoteName('#__webgbooking_bookings'))
                    ->where($db->quoteName('id') . ' = ' . (int) $id)
            )->loadObject();

            if (!$row) {
                return ['status' => 'missing', 'google' => null, 'mail' => false];
            }
            if (!StaffScope::allows($scope, (int) ($row->operator_id ?? 0), (int) ($row->location_id ?? 0) > 0 ? (int) $row->location_id : null)) {
                return ['status' => 'forbidden', 'google' => null, 'mail' => false];
            }
            if ($row->status === 'cancelled') {
                return ['status' => 'already', 'google' => null, 'mail' => false];
            }

            return $this->cancelRow($row, true, $tell);
        } catch (\Throwable $e) {
            return ['status' => 'error', 'google' => null, 'mail' => false];
        }
    }

    /**
     * "Confirm and tell the customer" (admin, manual-confirmation flow): pending -> confirmed, the confirmation email
     * (with the .ics) goes to the customer and the webhook hears booking.confirmed. Idempotent: a second click does nothing.
     * $seen: only if the booking is still on the day and hour of this row.
     * Returns ['status' => ok|already|missing|limit|changed|error, 'mail' => bool, or 'off' (the service does not write), or 'none' (who booked has no email)].
     */
    public function adminConfirmBooking(int $id, ?object $seen = null): array
    {
        $lang = $this->keepLanguage();
        try {
            $db  = Factory::getContainer()->get(DatabaseInterface::class);
            $row = $db->setQuery($db->getQuery(true)->select('*')->from($db->quoteName('#__webgbooking_bookings'))->where($db->quoteName('id') . ' = ' . (int) $id))->loadObject();
            if (!$row) {
                return ['status' => 'missing', 'mail' => false];
            }
            // back to pending and confirmed again is one more way to send the same email: it counts with the ones sent again (the link of an email decides only once)
            $cc     = json_decode((string) ($row->cust_cfg ?? ''), true);
            $cc     = \is_array($cc) ? $cc : [];
            $counts = $seen === null && $row->status === 'pending' && self::hasMail($row) && (!isset($cc['on']) || (bool) $cc['on']);
            $before = (string) ($row->resends ?? '');
            if ($counts && ($refused = $this->claimResend($db, $row, 'CONFIRM_LIMIT')) !== null) {
                return $refused + ['mail' => false];
            }
            $db->setQuery(
                $db->getQuery(true)->update($db->quoteName('#__webgbooking_bookings'))
                    ->set($db->quoteName('status') . ' = ' . $db->quote('confirmed'))
                    ->set($db->quoteName('updated') . ' = ' . $db->quote(Factory::getDate()->toSql()))
                    ->where($db->quoteName('id') . ' = ' . (int) $id)
                    ->where($seen ? $this->stillAsSeen($seen) : $db->quoteName('status') . ' = ' . $db->quote('pending'))
            )->execute();
            if ((int) $db->getAffectedRows() !== 1) {
                if ($counts) {
                    $this->releaseResend($db, $row, $before);
                }

                return ['status' => 'already', 'mail' => false];
            }
            $row->status = 'confirmed';
            $this->useSiteLanguage();
            // The element's own customer-email settings, kept on the booking at creation: off stays off, its subject/body apply.
            $row->_custOn         = !isset($cc['on']) || (bool) $cc['on'];
            $row->emailSubjectTpl = (string) ($cc['subject'] ?? '');
            $row->emailBodyTpl    = (string) ($cc['body'] ?? '');
            $mail = !self::hasMail($row) ? 'none' : ($row->_custOn ? $this->notify($row, false, 'customer') : 'off');
            if ($counts && $mail !== true) {
                $this->releaseResend($db, $row, $before);
            }
            $this->sendStaffTrace($row, 'confirmed_admin');
            $this->fireHook($row, 'booking.confirmed', ['confirmed_by' => 'staff']);
            $this->sheetSync((int) $row->id);
            Events::afterStatusChange($row, 'pending', 'staff');

            return ['status' => 'ok', 'mail' => $mail];
        } catch (\Throwable $e) {
            return ['status' => 'error', 'mail' => false];
        }
    }

    /** Shared cancellation: DB status, Google event, email. $byAdmin: done by the staff; $tell false: the customer is not written to. */
    private function cancelRow(object $row, bool $byAdmin, bool $tell = true, string $reason = '', string $origin = ''): array
    {
        $db   = Factory::getContainer()->get(DatabaseInterface::class);
        $seq  = (int) ($row->seq ?? 0) + 1;
        $none = $tell && !self::hasMail($row);
        $tell = $tell && !$none;

        // updateObject() takes the object BY REFERENCE: it must be a variable, not an inline (object) cast.
        $changes = (object) [
            'id'          => $row->id,
            'status'      => 'cancelled',
            'updated'     => Factory::getDate()->toSql(),
            'seq'         => $seq,
            'pending_ctx' => null,
        ];
        if ($reason !== '' && Planner::hasColumn($db, 'cancel_reason')) {
            $changes->cancel_reason = $row->cancel_reason = $reason;
        }
        $db->updateObject('#__webgbooking_bookings', $changes, 'id', true); // true: pending_ctx NULL is written
        $row->prev_status = $row->status;
        $row->status      = 'cancelled';
        $row->seq         = $seq;
        $row->_quiet      = !$tell && !$none;   // the log says "chose not to tell" only of who chose it
        Events::afterCancel($row, (string) $row->prev_status, $origin ?: ($byAdmin ? 'staff' : 'web'));

        // A booking that never got paid was never confirmed to the customer: just release the hold.
        if (\in_array($row->prev_status ?? '', ['awaiting_payment', 'expired', 'needs_review'], true) && ($row->payment_status ?? '') !== 'paid') {
            if (($row->prev_status ?? '') === 'awaiting_payment' && !empty($row->stripe_session_id)) {
                $this->stripeExpireSession((string) $row->stripe_session_id, $this->stripeSecretOpt('stripe_sk'));
            }

            return ['status' => 'ok', 'google' => null, 'mail' => false, 'refund' => false, 'quiet' => !$tell && !$none];
        }

        $google = null;
        if (!empty($row->google_event_id) && $origin !== 'google') {   // cancelled in the calendar: it is already gone from there
            $google = $this->deleteGoogleEvent($row, $tell);
        }

        $mail = $this->notifyCancellation($row, $byAdmin, $tell, $origin !== 'google');
        $this->fireHook($row, 'booking.cancelled', ['cancelled_by' => $byAdmin ? 'staff' : 'customer'] + ($origin === 'google' ? ['via' => 'google_calendar'] : []) + ($tell ? [] : ['customer_notified' => false]));
        $this->sheetSync((int) $row->id);

        return ['status' => 'ok', 'google' => $google, 'mail' => $mail, 'refund' => ($row->payment_status ?? '') === 'paid', 'quiet' => !$tell && !$none, 'nomail' => !self::hasMail($row)];
    }

    /** Delete the Google Calendar event on cancellation, telling its attendees unless $tell is false. True when it is gone. */
    private function deleteGoogleEvent(object $row, bool $tell = true): bool
    {
        try {
            $eventId = (string) $row->google_event_id;
            if ($eventId === '') {
                return false;
            }

            $db = Factory::getContainer()->get(DatabaseInterface::class);
            $g  = $db->setQuery(
                $db->getQuery(true)->select('*')->from($db->quoteName('#__webgbooking_google'))
            )->loadObject();

            if (!$g || empty($g->refresh_token) || $this->googleCopy()) {
                return false;
            }

            $token = $this->googleAccessToken((string) $g->refresh_token);
            if ($token === '') {
                return false;
            }

            $cal = $this->eventCalendar($g, $row);

            // 204/200 = deleted, 404/410 = already gone: both mean the calendar no longer holds it.
            $r = $this->googleCalendar()->deleteEvent($token, $cal, $eventId, $tell ? 'all' : 'none');
            if (\in_array($r['code'], [404, 410], true) && ($other = $this->otherCalendar($g, $token, $row, $cal)) !== null) {
                $r = $this->googleCalendar()->deleteEvent($token, $other, $eventId, $tell ? 'all' : 'none');
            }

            return $r['ok'];
        } catch (\Throwable $e) {
            return false;
        }
    }

    /** HTTP status of a Joomla HTTP response (PSR-7 getStatusCode, or the legacy ->code property). */
    private static function httpCode($resp): int
    {
        if (\is_object($resp) && method_exists($resp, 'getStatusCode')) {
            return (int) $resp->getStatusCode();
        }

        return (int) ($resp->code ?? 0);
    }

    /** Body of a Joomla HTTP response (PSR-7 getBody, or the legacy ->body property). */
    private static function httpBody($resp): string
    {
        if (\is_object($resp) && method_exists($resp, 'getBody')) {
            return (string) $resp->getBody();
        }

        return (string) ($resp->body ?? '');
    }

    /** Self-service reschedule (JSON): validate the new slot, move the booking + the Google event. */
    private function rescheduleBooking($input): void
    {
        $token = $input->post->getString('token', '');
        $date  = $input->post->getString('date', '');
        $time  = $input->post->getString('time', '');
        $custTz  = $this->cleanTz($input->post->getString('tz', ''));
        $shownTs = (int) $input->post->getInt('ts', 0);

        if (!preg_match('/^\d{4}-\d{2}-\d{2}$/', $date) || !preg_match('/^\d{2}:\d{2}$/', $time)) {
            $this->respond(['ok' => false, 'message' => Text::_('PLG_SYSTEM_WEBGBOOKING_BOOK_ERR')]);
        }
        if (!$this->instantMatches($date, $time, $shownTs)) {
            $this->respond(['ok' => false, 'message' => Text::_('PLG_SYSTEM_WEBGBOOKING_TIME_MISMATCH')]);
        }

        $row = $this->bookingByToken($token);
        if (!$row) {
            $this->respond(['ok' => false, 'message' => Text::_('PLG_SYSTEM_WEBGBOOKING_MANAGE_NOT_FOUND')]);
        }

        if ($this->changeLocked($row)) {
            $this->respond(['ok' => false, 'message' => ChangePolicy::lockedText($row)]);
        }

        if ($row->booking_date === $date && $row->booking_time === $time) {
            $this->respond(['ok' => true, 'message' => Text::_('PLG_SYSTEM_WEBGBOOKING_RESCHEDULE_OK')]);
        }

        // Debounce repeated reschedules (email-bomb / Google-quota protection).
        if (!empty($row->updated) && Factory::getDate($row->updated)->toUnix() > (Factory::getDate()->toUnix() - 60)) {
            $this->respond(['ok' => false, 'message' => Text::_('PLG_SYSTEM_WEBGBOOKING_RESCHEDULE_TOO_SOON')]);
        }

        $db       = Factory::getContainer()->get(DatabaseInterface::class);
        $cand     = $this->candOfRow($db, $row);
        $slotOk   = false;
        $prevDate = (string) $row->booking_date;
        $prevTime = (string) $row->booking_time;

        try {
            $tz   = new \DateTimeZone($this->siteTz());
            $now  = (new \DateTime('now', $tz))->getTimestamp();
            $next = (new \DateTime($date . ' 00:00:00', $tz))->modify('+1 day')->format('Y-m-d');
            $ev   = $this->eventFromRow($row);

            // The booking's own existing event must not block its new slot.
            $rb = $this->rowBusy($row, $date, $next, $tz, $this->ownBusy($row, $cand, $cand, $tz));
            if ($rb === null) {
                $this->respond(['ok' => false, 'message' => Text::_('PLG_SYSTEM_WEBGBOOKING_CAL_UNAVAILABLE')]);
            }

            // who chose the place when he booked moves the visit inside it; whatever the request says
            $this->onlyLocation = (int) ($ev['lc'] ?? 0);
            $cfg = $this->slotConfig($ev);
            $got = $this->takeFor($db, $rb, $date, $time, $tz, $now, $cfg, (int) $row->id);
            if ($got['busy']) {
                $this->respond(['ok' => false, 'message' => Text::_('PLG_SYSTEM_WEBGBOOKING_RESCHEDULE_TAKEN')]);
            }

            try {
                $slotOk = $got['res'] !== null;

                if ($slotOk) {
                    $seq     = (int) ($row->seq ?? 0) + 1;
                    $newTs   = (new \DateTime($date . ' ' . $time . ':00', $tz))->getTimestamp();
                    $plan    = json_decode((string) ($row->reminder_cfg ?? ''), true);
                    $changes = (object) [
                        'id'           => $row->id,
                        'booking_date' => $date,
                        'booking_time' => $time,
                        'updated'      => Factory::getDate()->toSql(),
                        'seq'          => $seq,
                    ];
                    // the absolute start and end move with the local date and time
                    foreach (Planner::utcRange($db, $date, $time, $tz, $this->rowDuration($row)) as $col => $val) {
                        $changes->$col = $val;
                    }
                    if ($custTz !== '') {
                        $changes->customer_tz = $custTz;
                        $row->customer_tz     = $custTz;
                    }
                    if (\is_array($plan)) {
                        // The appointment moved: reminders start over for the new time.
                        $changes->reminders_sent = (string) json_encode($this->pastOffsets($plan, $newTs, $now));
                    }
                    // the operator may be somewhere else at the new time: the address in the emails is the one of that place. A place that was not his
                    // at the old time was given by somebody (a package): it stays
                    $newLoc = $this->placeAfter($db, $row, $rb, $cfg, $date, $time, $tz);
                    if ($newLoc > 0 && $newLoc !== (int) ($row->location_id ?? 0) && (!empty($rb['plan']) || $this->placeAfter($db, $row, $rb, $cfg, $prevDate, $prevTime, $tz) === (int) ($row->location_id ?? 0))) {
                        $changes->location_id = $row->location_id = $newLoc;
                    }
                    if ($slotOk = $this->writeMove($db, $row, $changes, $rb, $got['res'])) {
                        $row->booking_date = $date;
                        $row->booking_time = $time;
                        $row->seq          = $seq;
                    }
                }
            } finally {
                Planner::release($db, $got['locks']);
            }

            if (!$slotOk) {
                $this->respond(['ok' => false, 'slot' => true, 'message' => Text::_('PLG_SYSTEM_WEBGBOOKING_RESCHEDULE_TAKEN')]);
            }

            if (!empty($row->google_event_id)) {
                $this->patchGoogleEvent($row);
            }

            $row->_prevDate = $prevDate;
            $row->_prevTime = $prevTime;
            $this->notify($row, true);
            $this->fireHook($row, 'booking.rescheduled', ['previous_date' => $prevDate, 'previous_time' => $prevTime]);
            $this->sheetSync((int) $row->id);
            Events::afterReschedule($row, (string) $prevDate, (string) $prevTime, 'web');

            $rv = $this->custView($row);
            $this->respond([
                'ok'      => true,
                'message' => Text::_('PLG_SYSTEM_WEBGBOOKING_RESCHEDULE_OK'),
                // the page header follows the move at once (it used to show the old date and time until a reload)
                'date'    => $this->rowDateFmt($rv),
                'time'    => !empty($rv->_tz) ? $this->mailTime($rv) : (string) $rv->booking_time,
                'links'   => $this->afterLinks($row, false),
            ] + ($this->rowLocation($row) === 'place' ? ['where' => Place::labelFor($row)] : []));
        } catch (\Throwable $e) {
            $this->respond(['ok' => false, 'message' => Text::_('PLG_SYSTEM_WEBGBOOKING_BOOK_ERR')]);
        }
    }

    /**
     * The admin changed the status of some bookings in plain mode (completed, no-show ...): tell the packages.
     *
     * @param   array<int,string>  $previous  booking id => status before the change
     */
    public function adminStatusChanged(array $previous): void
    {
        try {
            $ids = array_values(array_filter(array_map('intval', array_keys($previous)), static fn($i) => $i > 0));
            if (!$ids) {
                return;
            }
            $db   = Factory::getContainer()->get(DatabaseInterface::class);
            $rows = $db->setQuery($db->getQuery(true)->select('*')->from($db->quoteName('#__webgbooking_bookings'))->whereIn($db->quoteName('id'), $ids))->loadObjectList();
            foreach ($rows as $r) {
                if ((string) $previous[(int) $r->id] !== (string) $r->status) {
                    if ((string) $r->status === 'pending') {
                        $this->closeLinks((int) $r->id);
                    }
                    Events::afterStatusChange($r, (string) $previous[(int) $r->id], 'staff');
                }
            }
        } catch (\Throwable $e) {
        }
    }

    /** Move an existing Google Calendar event to the booking's new start/end. */
    /** $more = other fields of the event to write; $updates = all: Google writes to who was invited, none: it does not. */
    private function patchGoogleEvent(object $row, array $more = [], string $updates = 'all'): void
    {
        try {
            $db = Factory::getContainer()->get(DatabaseInterface::class);
            $g  = $db->setQuery(
                $db->getQuery(true)->select('*')->from($db->quoteName('#__webgbooking_google'))
            )->loadObject();

            if (!$g || empty($g->refresh_token)) {
                return;
            }

            $token = $this->googleCopy() ? '' : $this->googleAccessToken((string) $g->refresh_token);
            if ($token === '') {
                $this->googleBehind($row);
                return;
            }

            $cal   = $this->followOperator($g, $token, $row);
            $tz    = $this->siteTz();
            $dur   = $this->rowDuration($row);
            $start = $row->booking_date . 'T' . $row->booking_time . ':00';
            $end   = (new \DateTime($start))->modify('+' . $dur . ' minutes')->format('Y-m-d\TH:i:s');

            $body  = $more + [
                'start'       => ['dateTime' => $start, 'timeZone' => $tz],
                'end'         => ['dateTime' => $end, 'timeZone' => $tz],
                'description' => $this->gcalDescription($row),
                'location'    => $this->gcalLocation($row),
            ];
            if (($row->gcal_etag ?? '') === self::GCAL_GONE) {
                $body['status'] = 'confirmed';   // deleted there, kept here: it goes back into the calendar
            }
            if (!empty($row->_whole) || ($row->review_why ?? '') === 'shape') {
                $body['start']['date'] = $body['end']['date'] = null;   // the hours are refused while the event is one of whole days
            }
            $r = $this->googleCalendar()->patchEvent($token, $cal, (string) $row->google_event_id, $body, $updates);
            if ($r['code'] === 404 && ($other = $this->otherCalendar($g, $token, $row, $cal)) !== null) {
                $cal = $other;
                $r   = $this->googleCalendar()->patchEvent($token, $cal, (string) $row->google_event_id, $body, $updates);
            }
            $this->keepGoogleState($row, $cal, $r);
            // an event that is no longer there (404, 410) was deleted by somebody: that is news, not a write to do again
            if (!$r['ok'] && !\in_array($r['code'], [404, 410], true)) {
                $this->googleBehind($row);
            }
        } catch (\Throwable $e) {
        }
    }

    /** A write to the event did not go through: Google still has the old time. Said on the booking, or the sync of a package would take it for a change of the staff. */
    private function googleBehind(object $row): void
    {
        $db = Factory::getContainer()->get(DatabaseInterface::class);
        if (($row->gcal_etag ?? '') === self::GCAL_GONE) {
            return;   // still deleted there: forgetting it would mean never putting it back
        }
        if ((int) ($row->id ?? 0) > 0 && !empty($row->google_event_id) && Planner::hasColumn($db, 'gcal_etag')) {
            $row->gcal_etag = self::GCAL_BEHIND;
            $upd            = (object) ['id' => (int) $row->id, 'gcal_etag' => self::GCAL_BEHIND];
            $db->updateObject('#__webgbooking_bookings', $upd, 'id');
        }
    }

    /**
     * Cancellation emails. The customer gets an HTML email with an .ics CANCEL (so it disappears from
     * their calendar), unless $tell is false; staff gets a plain notice only when the customer cancelled by themselves.
     * Returns true when the customer email was sent. $staff false: the caller tells the staff in its own words.
     */
    private function notifyCancellation(object $row, bool $byAdmin = false, bool $tell = true, bool $staff = true): bool
    {
        $sent = false;

        try {
            $P   = 'PLG_SYSTEM_WEBGBOOKING_';
            $mf  = Factory::getContainer()->get(MailerFactoryInterface::class);
            $this->rootFrom($row);
            $tos = $this->staffRecipients($row);

            $dateFmt = $row->booking_date;
            try {
                $dateFmt = (new \DateTime($row->booking_date))->format('d/m/Y');
            } catch (\Throwable $e) {
            }

            // The staff gets the notice also when the cancellation was done from the panel: the mailbox keeps a trace of everything.
            if ($tos && $staff) {
                try {
                    $row->_byAdmin = $byAdmin;
                    $this->sendComposed($mf, $tos, $this->composeEmail($byAdmin ? ($tell ? 'staff_cancelled_admin' : 'staff_cancelled_quiet') : 'staff_cancelled', $row, ['manageUrl' => $this->manageUrl($row)]));
                } catch (\Throwable $e) {
                }
            }

            if (!$tell) {
                return false;
            }
            $this->sendComposed($mf, $row->customer_email, $this->composeEmail($byAdmin ? 'customer_cancelled_staff' : 'customer_cancelled', $row, ['manageUrl' => '']), $this->buildIcs($row, 'CANCEL'), 'CANCEL');
            $sent = true;
        } catch (\Throwable $e) {
        }

        return $sent;
    }

    // ------------------------------------------------------------------------------------------------
    // Reminders (called by the Task Scheduler plugin plg_task_webgbookingreminders)
    // ------------------------------------------------------------------------------------------------

    /**
     * The emails and the events are written in the language of the site; whoever works in the panel goes on in his own. Hold what this gives back:
     * when it goes away (at the end of the method, however it ends) the language is again the one there was.
     */
    private function keepLanguage(): object
    {
        $app  = $this->getApplication();
        $lang = $app->getLanguage();

        return new class ($app, $lang) {
            public function __construct(private object $app, private object $lang)
            {
            }

            public function __destruct()
            {
                if ($this->app->getLanguage() === $this->lang) {
                    return;
                }
                if (method_exists($this->app, 'loadLanguage')) {
                    $this->app->loadLanguage($this->lang);
                } elseif (method_exists($this->app, 'setLanguage')) {
                    $this->app->setLanguage($this->lang);
                }
                Factory::$language = $this->lang;
            }
        };
    }

    /** Make the plugin strings follow the SITE default language (the scheduler may run in a CLI/other context). */
    private function useSiteLanguage(): void
    {
        try {
            $app = $this->getApplication();
            $tag = (string) ComponentHelper::getParams('com_languages')->get('site', 'en-GB');
            $cur = $app->getLanguage();

            if ($cur->getTag() !== $tag) {
                $cur = Factory::getContainer()->get(LanguageFactoryInterface::class)->createLanguage($tag, false);
                if (method_exists($app, 'loadLanguage')) {
                    $app->loadLanguage($cur);
                } elseif (method_exists($app, 'setLanguage')) {
                    $app->setLanguage($cur);
                }
                Factory::$language = $cur;
            }

            $cur->load('plg_system_webgbooking', JPATH_ADMINISTRATOR, null, true);
            $cur->load('plg_system_webgbooking', JPATH_PLUGINS . '/system/webgbooking', null, true);
        } catch (\Throwable $e) {
        }
    }

    /**
     * One turn of the every-minute routine, for the packages (Studio, Comunicazione). null = no package listens and nothing was done.
     *
     * @return ?array{ok:bool, results:array<string,array{done:int,failed:int}>}
     */
    public function runTick(): ?array
    {
        return Events::tick();
    }

    /**
     * Send the due reminder emails. Idempotent and safe to call from several processes at once:
     * each reminder is claimed with an atomic compare-and-set on `reminders_sent` BEFORE sending, so one
     * booking never gets the same reminder twice; if sending fails the claim is released for the next run.
     * Cancelled/completed/past bookings are never reminded.
     *
     * @return array{checked:int, sent:int, failed:int}
     */
    public function runReminders(int $limit = 300): array
    {
        $res = ['checked' => 0, 'sent' => 0, 'failed' => 0];

        try {
            if (!(bool) $this->params->get('reminders_enabled', 1)) {
                return $res;
            }

            $this->useSiteLanguage();

            $db  = Factory::getContainer()->get(DatabaseInterface::class);
            $tz  = new \DateTimeZone($this->siteTz());
            $now = (new \DateTime('now', $tz))->getTimestamp();
            $lo  = (new \DateTime('today', $tz))->format('Y-m-d');
            $hi  = (new \DateTime('today', $tz))->modify('+15 days')->format('Y-m-d');

            $rows = $db->setQuery(
                $db->getQuery(true)
                    ->select('*')
                    ->from($db->quoteName('#__webgbooking_bookings'))
                    ->where($db->quoteName('status') . ' IN (' . $db->quote('pending') . ',' . $db->quote('confirmed') . ')')
                    ->where($db->quoteName('booking_date') . ' >= ' . $db->quote($lo))
                    ->where($db->quoteName('booking_date') . ' <= ' . $db->quote($hi))
                    ->where($db->quoteName('reminder_cfg') . ' IS NOT NULL')
                    ->where($db->quoteName('reminder_cfg') . ' != ' . $db->quote(''))
                    ->order($db->quoteName('booking_date') . ' ASC')
                    ->order($db->quoteName('booking_time') . ' ASC'),
                0,
                $limit
            )->loadObjectList();

            foreach ($rows ?: [] as $row) {
                $res['checked']++;
                $plan = json_decode((string) $row->reminder_cfg, true);
                if (!\is_array($plan) || empty($plan['on']) || empty($plan['times'])) {
                    continue;
                }

                $start = (new \DateTime($row->booking_date . ' ' . $row->booking_time . ':00', $tz))->getTimestamp();
                if ($start <= $now) {
                    continue; // already started or past
                }

                if (!self::hasMail($row)) {
                    continue;   // not marked as sent: an email added later gets the ones still to come
                }
                $sent = json_decode((string) ($row->reminders_sent ?? ''), true);
                $sent = \is_array($sent) ? array_map('intval', $sent) : [];
                $due  = [];
                foreach ($plan['times'] as $m) {
                    $m = (int) $m;
                    if ($m > 0 && !\in_array($m, $sent, true) && $start - $m * 60 <= $now) {
                        $due[] = $m;
                    }
                }
                if (!$due) {
                    continue;
                }

                // Several due at once (scheduler was off): one email, all of them are marked as done.
                $oldJson = (string) ($row->reminders_sent ?? '');
                $newJson = (string) json_encode(array_values(array_unique(array_merge($sent, $due))));

                $db->setQuery(
                    $db->getQuery(true)
                        ->update($db->quoteName('#__webgbooking_bookings'))
                        ->set($db->quoteName('reminders_sent') . ' = ' . $db->quote($newJson))
                        ->where($db->quoteName('id') . ' = ' . (int) $row->id)
                        ->where('COALESCE(' . $db->quoteName('reminders_sent') . ", '') = " . $db->quote($oldJson))
                        ->where($db->quoteName('status') . ' IN (' . $db->quote('pending') . ',' . $db->quote('confirmed') . ')')
                )->execute();

                if ((int) $db->getAffectedRows() !== 1) {
                    continue; // another process claimed it, or it was cancelled meanwhile
                }

                if ($this->sendReminder($row, $plan, min($due))) {
                    $res['sent']++;
                } else {
                    $res['failed']++;
                    // Release the claim so the next run retries (only while the appointment is still ahead).
                    $db->setQuery(
                        $db->getQuery(true)
                            ->update($db->quoteName('#__webgbooking_bookings'))
                            ->set($db->quoteName('reminders_sent') . ' = ' . $db->quote($oldJson))
                            ->where($db->quoteName('id') . ' = ' . (int) $row->id)
                            ->where($db->quoteName('reminders_sent') . ' = ' . $db->quote($newJson))
                    )->execute();
                }
            }
        } catch (\Throwable $e) {
        }

        return $res;
    }

    /**
     * The evening agenda (S1-10): at the hour chosen in the options, each operator with an email gets ONE email with the bookings of the
     * next day (hour, service, name of the customer; nothing else, see OperatorAgenda). No booking = no email. One send per operator and day:
     * the register is a row of the key/value table, taken with a plain INSERT (the primary key lets one process in) BEFORE sending and given
     * back if the send fails, so two processes at once, or a task run every five minutes, never write twice and a failure is retried.
     *
     * @return array{operators:int, sent:int, failed:int, skipped:int}  skipped = operators with nothing on the agenda, no email address, or who do not want it
     */
    public function runOperatorAgenda(?int $nowTs = null): array
    {
        $res = ['operators' => 0, 'sent' => 0, 'failed' => 0, 'skipped' => 0];

        try {
            if (!(bool) $this->params->get('agenda_enabled', 0)) {
                return $res;
            }

            $this->useSiteLanguage();

            $tz     = new \DateTimeZone($this->siteTz());
            $nowTs  = $nowTs ?? time();
            $minute = OperatorAgenda::parseTime((string) $this->params->get('agenda_time', '20:00'));
            if (!OperatorAgenda::isDue($nowTs, $tz, $minute)) {
                return $res;
            }

            $db   = Factory::getContainer()->get(DatabaseInterface::class);
            $date = OperatorAgenda::tomorrow($nowTs, $tz);

            $ops = $db->setQuery(
                $db->getQuery(true)
                    ->select('*')
                    ->from($db->quoteName('#__webgbooking_operators'))
                    ->where($db->quoteName('state') . ' = 1')
                    ->order($db->quoteName('id'))
            )->loadObjectList();
            if (!$ops) {
                return $res;
            }
            $defaultId = 0;
            foreach ($ops as $o) {
                if ((int) $o->is_default === 1) {
                    $defaultId = (int) $o->id;
                    break;
                }
            }

            $rows = $db->setQuery(
                $db->getQuery(true)
                    ->select([$db->quoteName('operator_id'), $db->quoteName('booking_time'), $db->quoteName('event_name'), $db->quoteName('customer_name'), $db->quoteName('status')])
                    ->from($db->quoteName('#__webgbooking_bookings'))
                    ->where($db->quoteName('booking_date') . ' = :d')
                    ->whereIn($db->quoteName('status'), OperatorAgenda::LISTED, \Joomla\Database\ParameterType::STRING)
                    ->bind(':d', $date)
            )->loadObjectList();
            $byOp = OperatorAgenda::group($rows ?: [], $defaultId);

            $mf        = Factory::getContainer()->get(MailerFactoryInterface::class);
            $dateLabel = (new \DateTimeImmutable($date, $tz))->format('d/m/Y');
            $texts     = [
                'subject'      => Text::_('PLG_SYSTEM_WEBGBOOKING_AGENDA_SUBJECT'),
                'intro'        => Text::_('PLG_SYSTEM_WEBGBOOKING_AGENDA_INTRO'),
                'service_none' => Text::_('PLG_SYSTEM_WEBGBOOKING_AGENDA_SERVICE_NONE'),
                'footer'       => Text::_('PLG_SYSTEM_WEBGBOOKING_AGENDA_FOOTER'),
            ];

            foreach ($ops as $o) {
                $res['operators']++;
                $opId  = (int) $o->id;
                $email = trim((string) $o->email);
                $lines = $byOp[$opId] ?? [];
                if (!$lines || (int) ($o->agenda_mail ?? 1) === 0 || $email === '' || !filter_var($email, FILTER_VALIDATE_EMAIL)) {
                    $res['skipped']++;
                    continue;
                }

                $key = OperatorAgenda::claimKey($opId, $date);
                try {
                    $db->setQuery(
                        'INSERT INTO ' . $db->quoteName('#__webgbooking_kv') . ' (' . $db->quoteName('k') . ',' . $db->quoteName('v') . ',' . $db->quoteName('updated') . ') VALUES ('
                        . $db->quote($key) . ',' . $db->quote((string) \count($lines)) . ',' . $db->quote(Factory::getDate()->toSql()) . ')'
                    )->execute();
                } catch (\Throwable $e) {
                    continue; // already sent (or being sent) for this operator and day
                }

                try {
                    $m = OperatorAgenda::render((string) $o->title, $dateLabel, $lines, $texts);
                    $this->sendHtmlMail($mf, $email, $m['subject'], $m['html'], '', 'PUBLISH', $m['text']);
                    $res['sent']++;
                } catch (\Throwable $e) {
                    $res['failed']++;
                    $this->kvDelete($key);
                }
            }

            // the register of the sends: a few days are enough
            $db->setQuery(
                $db->getQuery(true)->delete($db->quoteName('#__webgbooking_kv'))
                    ->where($db->quoteName('k') . ' LIKE ' . $db->quote('agenda:%'))
                    ->where($db->quoteName('updated') . ' < ' . $db->quote(Factory::getDate('-10 days')->toSql()))
            )->execute();
        } catch (\Throwable $e) {
        }

        return $res;
    }

    /** Build and send one reminder email to the customer. */
    private function sendReminder(object $row, array $plan, int $offsetMin): bool
    {
        try {
            $mf        = Factory::getContainer()->get(MailerFactoryInterface::class);
            $this->rootFrom($row);
            if (!empty($plan['root'])) {
                $this->rootHint = (string) $plan['root'];
            }
            $manageUrl = $this->manageUrl($row, (string) ($plan['root'] ?? ''));
            $rv        = $this->custView($row);
            $dateFmt   = $this->rowDateFmt($rv);
            $tags      = ['{name}' => $row->customer_name, '{date}' => $dateFmt, '{time}' => $rv->booking_time];

            $subjectTpl = (string) ($plan['subject'] ?? '');
            if ($subjectTpl === '') {
                $subjectTpl = trim((string) $this->params->get('reminder_subject', ''));
            }
            $bodyTpl = (string) ($plan['body'] ?? '');
            if ($bodyTpl === '') {
                $bodyTpl = trim((string) $this->params->get('reminder_body', ''));
            }

            // No .ics on a reminder: the appointment is already in their calendar from the confirmation.
            $x = ['manageUrl' => $manageUrl];
            if ($subjectTpl !== '') {
                $x['subject'] = self::fillTpl($subjectTpl, $tags);         // a subject written in the old fields still wins
            }
            if ($bodyTpl !== '') {
                $this->sendLayout($mf, $row->customer_email, $x['subject'] ?? $this->composeEmail('customer_reminder', $row, ['manageUrl' => $manageUrl])['subject'], $this->customerMail($row, 'reminder', $manageUrl, $dateFmt, $bodyTpl));
            } else {
                $this->sendComposed($mf, $row->customer_email, $this->composeEmail('customer_reminder', $row, $x));
            }

            // The invited guest gets a reminder too: no management link, no phone of the customer.
            if (!empty($row->guest_email)) {
                try {
                    $gx = $subjectTpl !== '' ? ['subject' => self::fillTpl($subjectTpl, $tags)] : [];
                    $this->sendComposed($mf, $row->guest_email, $this->composeEmail('guest_reminder', $row, $gx));
                } catch (\Throwable $e) {
                }
            }

            return true;
        } catch (\Throwable $e) {
            return false;
        }
    }

    /** Output a small, self-contained styled HTML page and stop. $head adds extra <head> tags. */
    private function htmlPage(string $title, string $body, string $head = ''): void
    {
        $css = 'body{margin:0;background:#f2f4f7;font-family:-apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif;color:#1f2937}'
            . '.wrap{max-width:560px;margin:48px auto;padding:0 16px}'
            . '.card{background:#fff;border:1px solid #e6e9ee;border-radius:12px;padding:26px 28px}'
            . 'h1{font-size:20px;margin:0 0 10px}h2{font-size:15px;margin:26px 0 6px}.muted{color:#6a6a6a;font-size:14px;line-height:1.5}'
            . 'table{width:100%;border-collapse:collapse;margin:18px 0}td{padding:9px 0;font-size:14px;border-top:1px solid #eef1f4;overflow-wrap:anywhere}'
            . 'tr:first-child td{border-top:0}td:first-child{color:#6a6a6a;width:130px}'
            . '.btn{display:inline-block;border:0;border-radius:8px;padding:11px 22px;font-weight:600;font-size:14px;cursor:pointer;text-decoration:none}'
            . '.btn-danger{background:#c0392b;color:#fff}.btn-ghost{background:#eef1f4;color:#1f2937}.ok{color:#1d6b3f}a{color:#1f2937}'
            . 'details[id=cancel]>summary{list-style:none}details[id=cancel]>summary::-webkit-details-marker{display:none}details[id=cancel] label{display:block;font-size:14px;margin:0 0 4px}'
            . 'details[id=cancel] form{margin-top:18px}details[id=cancel] textarea{box-sizing:border-box;width:100%;border:1px solid #9aa5b1;border-radius:8px;padding:8px 10px;font:inherit;font-size:14px;margin:0 0 12px}'
            . 'hr{border:0;border-top:1px solid #eef1f4;margin:22px 0}'
            // UIkit comes after this style: a white page around the card, and a blue too light for the white text on it
            . 'html:root{background:#f2f4f7}.card td a{color:#1a5fb4}.card .uk-button-primary{background-color:#1a5fb4;color:#fff}.card .uk-button-primary:hover,.card .uk-button-primary:focus{background-color:#164f96}';

        if (!headers_sent()) {
            header('Cache-Control: no-store, no-cache, must-revalidate, max-age=0');
            header('Pragma: no-cache');
            header('Referrer-Policy: no-referrer');
            header('X-Robots-Tag: noindex, nofollow');
            header('X-Content-Type-Options: nosniff');
        }

        echo '<!DOCTYPE html><html lang="' . htmlspecialchars($this->getApplication()->getLanguage()->getTag(), ENT_QUOTES, 'UTF-8') . '"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex,nofollow"><meta name="referrer" content="no-referrer">'
            . '<title>' . htmlspecialchars($title, ENT_QUOTES, 'UTF-8') . '</title><style>' . $css . '</style>' . $head . '</head>'
            . '<body><div class="wrap"><div class="card">' . $body . '</div></div></body></html>';

        $this->getApplication()->close();
    }

    /** No caching, no referrer leak, no indexing: for answers and pages that carry booking tokens. */
    private function privacyHeaders($app = null): void
    {
        $app = $app ?: $this->getApplication();
        $app->setHeader('Cache-Control', 'no-store, no-cache, must-revalidate, max-age=0', true);
        $app->setHeader('Pragma', 'no-cache', true);
        $app->setHeader('Referrer-Policy', 'no-referrer', true);
        $app->setHeader('X-Robots-Tag', 'noindex, nofollow', true);
        $app->setHeader('X-Content-Type-Options', 'nosniff', true);
    }

    private function respond(array $data): void
    {
        echo json_encode($data);
        $this->getApplication()->close();
    }
}
