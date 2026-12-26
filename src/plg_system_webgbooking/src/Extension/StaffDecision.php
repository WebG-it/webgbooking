<?php

/**
 * @package     plg_system_webgbooking
 * @author      Marco Galassi (WebG)
 * @copyright   (C) 2026 Marco Galassi / WebG
 * @license     GNU General Public License version 2 or later
 */

namespace WebG\Plugin\System\Webgbooking\Extension;

\defined('_JEXEC') or die;

use Joomla\CMS\Factory;
use Joomla\CMS\Language\Text;
use Joomla\CMS\Uri\Uri;
use Joomla\Database\DatabaseInterface;
use WebG\Plugin\System\Webgbooking\Service\ActivityLog;

/**
 * A request that waits for a yes can be confirmed or declined from the email of the staff, without signing in (option "mail_decide", off
 * until someone turns it on). Used by the class Webgbooking.
 *
 * What the link is worth, and what it is not:
 *  - it is not the link of the customer: its key is made from the secret of the site, it is only written in the emails of the staff;
 *  - it is good for one booking, for one decision, on that day and hour, while the booking waits, for 7 days and never after the
 *    appointment starts. A booking that is moved, decided or cancelled leaves the old link with nothing to do, also if it comes back;
 *  - opening it changes nothing: mail scanners open links on their own. Only the button (a POST) decides;
 *  - its address is never taken from the Host of a visitor's request: a forged one would send the key elsewhere;
 *  - whoever holds the email holds the link: the decision is written in the actions log and told to the staff by email.
 */
trait StaffDecision
{
    private const DECIDE_DAYS = 7;

    /** A decision taken from the email is on its way: the log and the emails say so. */
    private bool $deciding = false;

    private function decideOn(): bool
    {
        return (int) $this->params->get('mail_decide', 0) === 1;
    }

    /** The link for the email of the staff, '' when there is nothing to decide or no address to trust. */
    private function decideUrl(object $row): string
    {
        if (!$this->decideOn() || (int) ($row->id ?? 0) <= 0 || ($row->status ?? '') !== 'pending' || empty($row->manage_token)) {
            return '';
        }
        $root = $this->kvGet('decide_since') === null ? '' : $this->trustedRoot();
        $now  = time();
        $sig  = $root === '' ? '' : $this->decideSig($row, $now);

        return $sig === '' ? '' : $root . 'index.php?option=com_ajax&group=system&plugin=webgbooking&format=html&action=decide&key='
            . (int) $row->id . '.' . $now . '.' . $sig;
    }

    /** '' without a secret of the site: no link is better than one that can be guessed. */
    private function decideSig(object $row, int $issued): string
    {
        $secret = (string) $this->getApplication()->get('secret');
        if (\strlen($secret) < 8) {
            return '';
        }
        $what = json_encode(['decide', (int) $row->id, $issued, (int) ($row->seq ?? 0), (string) $row->booking_date, substr((string) $row->booking_time, 0, 5), (string) $row->manage_token]);

        return rtrim(strtr(base64_encode(hash_hmac('sha256', (string) $what, hash_hmac('sha256', 'webgbooking/staff-decide/v1', $secret, true), true)), '+/', '-_'), '=');
    }

    /** The booking this key can still decide, null in every other case: the page never says which. */
    private function bookingToDecide(string $key): ?object
    {
        if (!$this->decideOn() || !preg_match('/^(\d{1,10})\.(\d{10})\.([A-Za-z0-9_-]{43})$/D', $key, $m)) {
            return null;
        }
        $issued = (int) $m[2];
        if ($issued > time() + 60 || $issued < time() - self::DECIDE_DAYS * 86400) {
            return null;
        }
        try {
            $db  = Factory::getContainer()->get(DatabaseInterface::class);
            $row = $db->setQuery($db->getQuery(true)->select('*')->from($db->quoteName('#__webgbooking_bookings'))->where($db->quoteName('id') . ' = ' . (int) $m[1]))->loadObject();
            if (!$row || empty($row->manage_token)) {
                return null;
            }
            $sig = $this->decideSig($row, $issued);
            if ($sig === '' || !hash_equals($sig, $m[3]) || $row->status !== 'pending') {
                return null;
            }
            // one decision per link: a booking put back on hold from the panel does not bring the old emails back to life, and neither does the option
            $since = $this->kvGet('decide_since');
            if ($since === null || $issued < (int) $since || $issued <= (int) $this->kvGet('decided:' . (int) $row->id)) {
                return null;
            }
            $start = new \DateTime($row->booking_date . ' ' . substr((string) $row->booking_time, 0, 5), new \DateTimeZone($this->siteTz()));

            return $start->getTimestamp() > time() ? $row : null;
        } catch (\Throwable $e) {
            return null;
        }
    }

    /** The page behind the link. GET shows the request and two buttons, POST decides. */
    private function decidePage(): void
    {
        $input = $this->getApplication()->getInput();
        $post  = strtoupper((string) $input->getMethod()) === 'POST';
        $e     = static fn($s) => htmlspecialchars((string) $s, ENT_QUOTES, 'UTF-8');
        $P     = 'PLG_SYSTEM_WEBGBOOKING_DECIDE_';
        $say   = function (string $title, string $text, bool $ok = false) use ($e): void {
            $this->htmlPage($title, '<h1' . ($ok ? ' class="ok"' : '') . '>' . $e($title) . '</h1><p class="muted">' . $e($text) . '</p>');
        };
        if (!headers_sent()) {
            header('X-Frame-Options: DENY');
            header("Content-Security-Policy: frame-ancestors 'none'");
        }
        // the key that decides comes only from the form, never from the address
        $key = $post ? (string) $input->post->getString('key', '') : (string) $input->get->getString('key', '');
        $row = $this->bookingToDecide($key);
        if (!$row) {
            $say(Text::_($P . 'GONE_TITLE'), Text::_($P . 'GONE'));
        }
        if ($post) {
            $do = $input->post->getCmd('do', '');
            if ($do === 'confirm' || $do === 'decline') {
                $warn = $this->decide($row, $do === 'confirm');
                $paid = $do === 'decline' && ($row->payment_status ?? '') === 'paid' && (int) ($row->amount_cents ?? 0) > 0;
                $warn !== null ? $say(
                    Text::_($P . ($do === 'confirm' ? 'CONFIRMED_TITLE' : 'DECLINED_TITLE')),
                    Text::_($P . ($do === 'confirm' ? 'CONFIRMED' : 'DECLINED'))
                        . ($paid ? ' ' . Text::sprintf($P . 'REFUND', self::formatAmount((int) $row->amount_cents, (string) $row->currency, $this->langTag())) : '')
                        . implode('', array_map(static fn(string $w): string => ' ' . Text::_($P . 'WARN_' . $w), $warn)),
                    true
                ) : $say(Text::_($P . 'GONE_TITLE'), Text::_($P . 'GONE'));
            }
        }

        $cust = json_decode((string) ($row->cust_cfg ?? ''), true);
        $tell = !\is_array($cust) || !isset($cust['on']) || (bool) $cust['on'];
        // the least that lets one decide: the contacts, the notes and the answers stay in the email
        $line = static fn(string $k, string $v): string => $v === '' ? '' : '<tr><td>' . $e(Text::_('PLG_SYSTEM_WEBGBOOKING_' . $k)) . '</td><td>' . $e($v) . '</td></tr>';
        $form = static fn(string $do, string $class, string $label): string => '<form method="post" action="'
            . $e(Uri::root(true) . '/index.php?option=com_ajax&group=system&plugin=webgbooking&format=html&action=decide') . '"><input type="hidden" name="key" value="' . $e($key) . '">'
            . '<button type="submit" name="do" value="' . $do . '" class="btn ' . $class . '">' . $e(Text::_('PLG_SYSTEM_WEBGBOOKING_DECIDE_' . $label)) . '</button></form>';
        $this->htmlPage(
            Text::_($P . 'TITLE'),
            '<h1>' . $e(Text::_($P . 'TITLE')) . '</h1><p class="muted">' . $e(Text::_($P . (!self::hasMail($row) ? 'INTRO_NOMAIL' : ($tell ? 'INTRO' : 'INTRO_QUIET')))) . '</p><table>'
            . $line('FIELD_NAME', (string) $row->customer_name) . $line('DECIDE_SERVICE', $this->eventLabel($row))
            . $line('EMAIL_LABEL_DATE', $this->mailDay((string) $row->booking_date)) . $line('EMAIL_LABEL_TIME', substr((string) $row->booking_time, 0, 5)) . '</table>'
            . $form('confirm', 'btn-go', 'YES') . '<hr><details id="cancel"><summary class="btn btn-ghost">' . $e(Text::_($P . 'NO')) . '</summary><p><strong>'
            . $e(Text::_($P . (self::hasMail($row) ? 'NO_SURE' : 'NO_SURE_NOMAIL'))) . '</strong></p>' . $form('decline', 'btn-danger', 'NO_YES') . '</details>',
            '<style>.btn-go{background:#1d6b3f;color:#fff}</style>'
        );
    }

    /**
     * Null when somebody else was faster. Two clicks, or two people, at the same time: one wins, the other is told that it is done.
     * @return ?list<string> what did not work after the decision (the endings of the texts DECIDE_WARN_*)
     */
    private function decide(object $row, bool $yes): ?array
    {
        $lang = $this->keepLanguage(); // the emails are in the language of the site, the page in the one of who reads it
        $id   = (int) $row->id;
        $this->deciding = ActivityLog::$byMail = true;
        try {
            if ($yes) {
                $r = $this->adminConfirmBooking($id, $row);
                if ($r['status'] !== 'ok' && ($r['status'] !== 'error' || $this->statusOf($id) !== 'confirmed')) {
                    return null;
                }
                $this->closeLinks($id);

                return $r['status'] === 'error' ? ['CHECK'] : (\in_array($r['mail'], [false, 'none'], true) ? ['MAIL'] : []);
            }
            $db = Factory::getContainer()->get(DatabaseInterface::class);
            $db->setQuery(
                $db->getQuery(true)->update($db->quoteName('#__webgbooking_bookings'))->set($db->quoteName('status') . ' = ' . $db->quote('cancelled'))
                    ->where($db->quoteName('id') . ' = ' . $id)->where($this->stillAsSeen($row))
            )->execute();
            if ((int) $db->getAffectedRows() !== 1) {
                return null;
            }
            $this->closeLinks($id);
            try {
                $this->useSiteLanguage();
                $r = $this->cancelRow($row, true);

                return array_merge($r['mail'] === false ? ['MAIL'] : [], $r['google'] === false ? ['GOOGLE'] : []);
            } catch (\Throwable $e) {
                return ['CHECK'];
            }
        } catch (\Throwable $e) {
            return null;
        } finally {
            $this->deciding = ActivityLog::$byMail = false;
            unset($lang);
        }
    }

    /** The links written until now for this booking stop working. */
    private function closeLinks(int $id): void
    {
        $this->kvSet('decided:' . $id, (string) time());
    }

    private function statusOf(int $id): string
    {
        $db = Factory::getContainer()->get(DatabaseInterface::class);

        return (string) $db->setQuery($db->getQuery(true)->select($db->quoteName('status'))->from($db->quoteName('#__webgbooking_bookings'))->where($db->quoteName('id') . ' = ' . $id))->loadResult();
    }

    /** @return list<string> the booking still waits, on the day and hour that were on the page */
    private function stillAsSeen(object $row): array
    {
        $db = Factory::getContainer()->get(DatabaseInterface::class);

        return [
            $db->quoteName('status') . ' = ' . $db->quote('pending'),
            $db->quoteName('booking_date') . ' = ' . $db->quote((string) $row->booking_date),
            $db->quoteName('booking_time') . ' = ' . $db->quote((string) $row->booking_time),
        ];
    }

    /** The address of the site as the configuration says it, or as a person who manages the bookings last opened the administration. */
    private function trustedRoot(): string
    {
        $live = trim((string) $this->getApplication()->get('live_site', ''));
        $root = $live !== '' ? $live : (string) $this->kvGet('staff_root');

        return preg_match('#^https?://[^/?\#\s@]+(/[^?\#\s]*)?$#i', $root) ? rtrim($root, '/') . '/' : '';
    }

    /**
     * Called in the administration for who administers the component (the page after saving the options is enough): nobody else can tell
     * the site its own address. With the option off everything is forgotten, so turning it on again does not revive the old links.
     */
    private function rememberRoot(): void
    {
        $since = $this->kvGet('decide_since');
        if (!$this->decideOn()) {
            if ($since !== null) {
                $this->kvDelete('decide_since');
                $this->kvDelete('staff_root');
            }

            return;
        }
        if (!($this->getApplication()->getIdentity()?->authorise('core.admin', 'com_webgbooking') ?? false)) {
            return;
        }
        if ($since === null) {
            $this->kvSet('decide_since', (string) time());
        }
        // some servers leave the folder of the administration in it
        $root = (string) preg_replace('#/' . preg_quote(basename(JPATH_ADMINISTRATOR), '#') . '/$#', '/', Uri::root());
        $old  = (string) $this->kvGet('staff_root');
        // never from https back to http
        if ($root !== $old && !(str_starts_with($old, 'https:') && str_starts_with($root, 'http:'))) {
            $this->kvSet('staff_root', $root);
        }
    }

    /** The emails that tell the staff what was done say "from the email" and not "from the panel". @return ?array<string,string> */
    private function decidedTexts(string $key): ?array
    {
        $k = ['staff_confirmed_admin' => 'EM_DECIDED_YES_', 'staff_cancelled_admin' => 'EM_DECIDED_NO_'][$key] ?? '';
        if (!$this->deciding || $k === '') {
            return null;
        }
        $T = static fn(string $f): string => Text::_('PLG_SYSTEM_WEBGBOOKING_' . $k . $f);

        return ['subject' => $T('SUBJECT'), 'title' => $T('TITLE'), 'text' => $T('TEXT')];
    }
}
