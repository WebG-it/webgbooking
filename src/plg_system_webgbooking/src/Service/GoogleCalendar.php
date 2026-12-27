<?php

/**
 * @package     WebG Booking
 * @copyright   (C) 2026 Marco Galassi / WebG
 * @license     GNU General Public License version 2 or later; see LICENSE
 */

namespace WebG\Plugin\System\Webgbooking\Service;

\defined('_JEXEC') or die;

/**
 * The one client of Google Calendar of WebG Booking (plan 0, step G0): the core keeps the token and the calls, the packages
 * (Studio, Comunicazione) ask this service and never talk to Google themselves.
 *
 * What it does, and nothing else: exchange the (encrypted) refresh token for an access token, insert / get / patch / delete / move one
 * event of a given calendar, read the busy times of several calendars with ONE freeBusy call (cached 90 s), open and close a push
 * channel (watch / channels.stop) and list the changes of a calendar (syncToken or timeMin, page by page).
 *
 * It also says which calendars of the account can be written (cached ten minutes).
 * It does not choose a calendar, does not read the database and does not know a booking: the caller passes the calendar, the access token and the
 * event. The HTTP client is the one of the plugin (Joomla framework client: user agent of Joomla, certificate bundle of Joomla, proxy of
 * the Global Configuration), handed in as a closure; so are the key-value store of the plugin (for the freeBusy cache) and the log.
 *
 * Answers: an event call returns array{ok:bool,code:int,data:array} (code 0 = Google did not answer). freeBusy and listChanges return
 * null when Google cannot be trusted (token, timeout, error, one calendar in error), NEVER an empty list: an empty list means "nothing busy".
 * The log carries only the operation, the class of the error and the code or reason Google gave: never a token, a secret, a body, a
 * name or an address.
 */
final class GoogleCalendar
{
    public const API = 'https://www.googleapis.com/calendar/v3';

    /** Seconds a freeBusy answer is reused (spares the Google quota). */
    public const BUSY_TTL = 90;

    /** Seconds the list of the calendars of the account is reused. */
    public const LIST_TTL = 600;

    private \Closure $http;
    private \Closure $decrypt;
    private \Closure $kvGet;
    private \Closure $kvSet;
    private \Closure $kvDelete;
    private \Closure $log;
    private string $clientId;
    private string $clientSecret;

    /** Why the last token / freeBusy call failed: 'token', 'exception', 'http<code>', 'calendar' ('' = it did not). */
    private string $failure = '';

    /**
     * @param  \Closure  $http          fn(): Joomla\Http\Http, a new client of the framework with the options of the plugin (user agent, certificates, proxy)
     * @param  \Closure  $decrypt       fn(string $stored): string, the clear refresh token ('g:' AES-256-GCM, or the old CBC value)
     * @param  \Closure  $kvGet         fn(string $key): ?string
     * @param  \Closure  $kvSet         fn(string $key, string $value): void
     * @param  \Closure  $kvDelete      fn(string $key, bool $prefix): void
     * @param  \Closure  $log           fn(string $line): void
     */
    public function __construct(\Closure $http, \Closure $decrypt, \Closure $kvGet, \Closure $kvSet, \Closure $kvDelete, \Closure $log, string $clientId, string $clientSecret)
    {
        $this->http         = $http;
        $this->decrypt      = $decrypt;
        $this->kvGet        = $kvGet;
        $this->kvSet        = $kvSet;
        $this->kvDelete     = $kvDelete;
        $this->log          = $log;
        $this->clientId     = trim($clientId);
        $this->clientSecret = trim($clientSecret);
    }

    /** Why the last accessToken() / freeBusy() call failed ('' when it did not). */
    public function lastFailure(): string
    {
        return $this->failure;
    }

    // ------------------------------------------------------------------------------------------------
    // Token
    // ------------------------------------------------------------------------------------------------

    /** Exchange the (encrypted) refresh token for an access token. '' = no token (revoked, Google down, not configured). */
    public function accessToken(string $refreshEnc): string
    {
        $this->failure = '';

        try {
            $resp = ($this->http)()->post(
                'https://oauth2.googleapis.com/token',
                [
                    'client_id'     => $this->clientId,
                    'client_secret' => $this->clientSecret,
                    'refresh_token' => ($this->decrypt)($refreshEnc),
                    'grant_type'    => 'refresh_token',
                ],
                ['Content-Type' => 'application/x-www-form-urlencoded'],
                15
            );
        } catch (\Throwable $e) {
            $this->failure = 'exception';
            $this->note('token', $e);

            return '';
        }

        $token = (string) ((json_decode(self::body($resp), true) ?: [])['access_token'] ?? '');
        if ($token === '') {
            $this->note('token', null, self::code($resp), self::reason($resp));
        }

        return $token;
    }

    // ------------------------------------------------------------------------------------------------
    // One event
    // ------------------------------------------------------------------------------------------------

    /**
     * Insert an event. $query: the query parameters in the order they are sent (sendUpdates, conferenceDataVersion...).
     * With an id of the caller inside $event, inserting twice answers 409 (the caller then asks getEvent()).
     *
     * @return  array{ok:bool,code:int,data:array}
     */
    public function insertEvent(string $token, string $calendar, array $event, array $query = []): array
    {
        return $this->call('insert', 'post', $this->events($calendar) . $this->qs($query), $token, $event);
    }

    /** @return  array{ok:bool,code:int,data:array} */
    public function getEvent(string $token, string $calendar, string $eventId): array
    {
        return $this->call('get', 'get', $this->events($calendar) . '/' . rawurlencode($eventId), $token);
    }

    /**
     * Change some fields of an event (PATCH).
     *
     * @return  array{ok:bool,code:int,data:array}
     */
    public function patchEvent(string $token, string $calendar, string $eventId, array $fields, string $sendUpdates = 'all'): array
    {
        return $this->call('patch', 'patch', $this->events($calendar) . '/' . rawurlencode($eventId) . $this->qs(['sendUpdates' => $sendUpdates]), $token, $fields);
    }

    /**
     * Delete an event. ok = the calendar no longer holds it: 2xx, or 404 / 410 (already gone).
     *
     * @return  array{ok:bool,code:int,data:array}
     */
    public function deleteEvent(string $token, string $calendar, string $eventId, string $sendUpdates = 'all'): array
    {
        $r       = $this->call('delete', 'delete', $this->events($calendar) . '/' . rawurlencode($eventId) . $this->qs(['sendUpdates' => $sendUpdates]), $token);
        $r['ok'] = $r['ok'] || $r['code'] === 404 || $r['code'] === 410;

        return $r;
    }

    /**
     * Move an event to another calendar of the same account (events.move). The answer is the event as it is in the new calendar.
     *
     * @return  array{ok:bool,code:int,data:array}
     */
    public function moveEvent(string $token, string $calendar, string $eventId, string $destination, string $sendUpdates = 'none'): array
    {
        return $this->call('move', 'post', $this->events($calendar) . '/' . rawurlencode($eventId) . '/move' . $this->qs(['destination' => $destination, 'sendUpdates' => $sendUpdates]), $token, null);
    }

    // ------------------------------------------------------------------------------------------------
    // Busy times
    // ------------------------------------------------------------------------------------------------

    /**
     * One freeBusy call for any number of calendars: the busy intervals ([startTs, endTs] pairs) by calendar, in the order Google answers.
     * null = Google could not be read (token, answer, one of the calendars in error): the caller offers nothing (fail closed). Cached
     * 90 s per set of calendars; $cache = false forces a fresh read (used to confirm a booking). lastFailure() says why.
     *
     * @param   string[]  $calendars
     * @return  array<string,array>|null
     */
    public function freeBusy(string $refreshEnc, string $from, string $toExclusive, \DateTimeZone $tz, bool $cache, array $calendars): ?array
    {
        $this->failure = '';

        try {
            $ckey = 'fb:' . md5($from . '|' . $toExclusive . '|' . $tz->getName() . '|' . implode(',', $calendars));

            if ($cache) {
                $hit = json_decode((string) ($this->kvGet)($ckey), true);
                if (\is_array($hit) && isset($hit['t'], $hit['map']) && time() - (int) $hit['t'] < self::BUSY_TTL) {
                    return (array) $hit['map'];
                }
            }

            $token = $this->accessToken($refreshEnc);
            if ($token === '') {
                $this->failure = $this->failure ?: 'token';

                return null;
            }

            $min = (new \DateTime($from . ' 00:00:00', $tz))->format(\DateTime::RFC3339);
            $max = (new \DateTime($toExclusive . ' 00:00:00', $tz))->format(\DateTime::RFC3339);

            $resp = ($this->http)()->post(
                self::API . '/freeBusy',
                json_encode([
                    'timeMin' => $min,
                    'timeMax' => $max,
                    'items'   => array_map(static fn($id) => ['id' => $id], $calendars),
                ]),
                ['Authorization' => 'Bearer ' . $token, 'Content-Type' => 'application/json'],
                15
            );

            $code = self::code($resp);
            $data = (array) json_decode(self::body($resp), true);
            if ($code < 200 || $code >= 300 || isset($data['error']) || !isset($data['calendars'])) {
                $this->failure = 'http' . $code;
                $this->note('freeBusy', null, $code, self::reason($resp));

                return null;
            }

            $map = [];
            foreach ($data['calendars'] as $id => $c) {
                if (!empty($c['errors'])) {
                    $this->failure = 'calendar';
                    $this->note('freeBusy', null, $code, (string) ($c['errors'][0]['reason'] ?? 'calendar'));

                    return null;
                }
                $list = [];
                foreach (($c['busy'] ?? []) as $b) {
                    if (isset($b['start'], $b['end'])) {
                        $list[] = [strtotime($b['start']), strtotime($b['end'])];
                    }
                }
                $map[(string) $id] = $list;
            }

            ($this->kvSet)($ckey, (string) json_encode(['t' => time(), 'map' => $map]));

            return $map;
        } catch (\Throwable $e) {
            $this->failure = 'exception';
            $this->note('freeBusy', $e);

            return null;
        }
    }

    /** The freeBusy cache must not outlive a change we made to the calendar. */
    public function purgeBusyCache(): void
    {
        ($this->kvDelete)('fb:', true);
    }

    // ------------------------------------------------------------------------------------------------
    // Calendars of the account
    // ------------------------------------------------------------------------------------------------

    /**
     * The calendars of the connected account this site may write to (owner or writer). null = Google did not say: nothing is known, the caller
     * must not take it for "none". Cached per connection; $cache = false asks Google again.
     *
     * @return  string[]|null
     */
    public function writableCalendars(string $token, string $connection, bool $cache = true): ?array
    {
        $ckey = 'gcals:' . md5($connection);
        if ($cache) {
            $hit = json_decode((string) ($this->kvGet)($ckey), true);
            if (\is_array($hit) && isset($hit['t'], $hit['ids']) && time() - (int) $hit['t'] < self::LIST_TTL) {
                return array_map('strval', (array) $hit['ids']);
            }
        }

        $ids  = [];
        $page = '';
        for ($i = 0; $i < 8; $i++) {
            $r = $this->call('calendars', 'get', self::API . '/users/me/calendarList' . $this->qs(['maxResults' => 250] + ($page !== '' ? ['pageToken' => $page] : [])), $token);
            if (!$r['ok'] || !\is_array($r['data']['items'] ?? null)) {
                return null;
            }
            foreach ($r['data']['items'] as $c) {
                if (!empty($c['id']) && \in_array($c['accessRole'] ?? 'owner', ['owner', 'writer'], true)) {
                    $ids[] = (string) $c['id'];
                }
            }
            $page = (string) ($r['data']['nextPageToken'] ?? '');
            if ($page === '') {
                break;
            }
        }
        ($this->kvSet)($ckey, (string) json_encode(['t' => time(), 'ids' => $ids]));

        return $ids;
    }

    // ------------------------------------------------------------------------------------------------
    // Push channels and changes (steps G1 and after)
    // ------------------------------------------------------------------------------------------------

    /**
     * Open a push channel on a calendar (events.watch). $address: the https address Google calls; $channelToken: the secret Google sends back
     * in X-Goog-Channel-Token (never logged); $ttlSeconds: the life of the channel (Google caps it).
     *
     * @return  array{ok:bool,code:int,data:array}  data: id, resourceId, expiration (ms) when ok
     */
    public function watch(string $token, string $calendar, string $channelId, string $address, string $channelToken, int $ttlSeconds = 0): array
    {
        $body = ['id' => $channelId, 'type' => 'web_hook', 'address' => $address, 'token' => $channelToken];
        if ($ttlSeconds > 0) {
            $body['params'] = ['ttl' => (string) $ttlSeconds];
        }

        return $this->call('watch', 'post', $this->events($calendar) . '/watch', $token, $body);
    }

    /**
     * Close a push channel (channels.stop). ok = the channel is gone: 2xx or 404 (it did not exist, or has expired).
     *
     * @return  array{ok:bool,code:int,data:array}
     */
    public function stopChannel(string $token, string $channelId, string $resourceId): array
    {
        $r       = $this->call('stop', 'post', self::API . '/channels/stop', $token, ['id' => $channelId, 'resourceId' => $resourceId]);
        $r['ok'] = $r['ok'] || $r['code'] === 404;

        return $r;
    }

    /**
     * One page of the changes of a calendar (events.list with deleted events). With $syncToken only what changed since; else from $timeMin
     * (RFC 3339; Google does not accept both). $pageToken continues a listing.
     *
     * Three answers, never mixed up:
     *   - ['status' => 'ok', 'items' => [...], 'nextPageToken' => ?string, 'nextSyncToken' => ?string]  the page (items may be empty: nothing changed)
     *   - ['status' => 'gone']  410: the sync token is no longer valid, list again from a date
     *   - null  Google did not answer or answered an error: nothing is known, the caller must NOT take it for "no changes"
     *
     * @return  array{status:string,items?:array,nextPageToken?:?string,nextSyncToken?:?string}|null
     */
    public function listChanges(string $token, string $calendar, ?string $syncToken = null, ?string $timeMin = null, ?string $pageToken = null): ?array
    {
        $q = ['showDeleted' => 'true', 'singleEvents' => 'true', 'maxResults' => 250];
        if ($syncToken !== null && $syncToken !== '') {
            $q['syncToken'] = $syncToken;
        } elseif ($timeMin !== null && $timeMin !== '') {
            $q['timeMin'] = $timeMin;
        }
        if ($pageToken !== null && $pageToken !== '') {
            $q['pageToken'] = $pageToken;
        }

        $r = $this->call('list', 'get', $this->events($calendar) . $this->qs($q), $token);
        if ($r['code'] === 410) {
            return ['status' => 'gone'];
        }
        if (!$r['ok'] || !isset($r['data']['items']) || !\is_array($r['data']['items'])) {
            return null;
        }

        return [
            'status'        => 'ok',
            'items'         => $r['data']['items'],
            'nextPageToken' => isset($r['data']['nextPageToken']) ? (string) $r['data']['nextPageToken'] : null,
            'nextSyncToken' => isset($r['data']['nextSyncToken']) ? (string) $r['data']['nextSyncToken'] : null,
        ];
    }

    // ------------------------------------------------------------------------------------------------
    // Inside
    // ------------------------------------------------------------------------------------------------

    private function events(string $calendar): string
    {
        return self::API . '/calendars/' . rawurlencode($calendar) . '/events';
    }

    private function qs(array $query): string
    {
        return $query ? '?' . http_build_query($query, '', '&', PHP_QUERY_RFC3986) : '';
    }

    /**
     * One call to Google. A thrown error is the class only; an answer that is not 2xx is the code and the reason Google gives.
     *
     * @param   mixed  $body  array = JSON body; null = no body (get, delete, and move: Google wants none)
     * @return  array{ok:bool,code:int,data:array}
     */
    private function call(string $op, string $method, string $url, string $token, $body = null): array
    {
        $hdr = ['Authorization' => 'Bearer ' . $token];

        try {
            $http = ($this->http)();

            switch ($method) {
                case 'get':
                    $resp = $http->get($url, $hdr, 15);
                    break;
                case 'delete':
                    $resp = $http->delete($url, $hdr, 15);
                    break;
                case 'patch':
                    $resp = $http->patch($url, json_encode($body), $hdr + ['Content-Type' => 'application/json'], 15);
                    break;
                default:
                    $resp = $body === null && $op === 'move'
                        ? $http->post($url, '', $hdr + ['Content-Length' => '0'], 15)
                        : $http->post($url, json_encode($body), $hdr + ['Content-Type' => 'application/json'], 15);
            }
        } catch (\Throwable $e) {
            $this->note($op, $e);

            return ['ok' => false, 'code' => 0, 'data' => []];
        }

        $code = self::code($resp);
        $ok   = $code >= 200 && $code < 300;
        if (!$ok && $code !== 404 && $code !== 409 && $code !== 410) {
            $this->note($op, null, $code, self::reason($resp));
        }

        return ['ok' => $ok, 'code' => $code, 'data' => (array) (json_decode(self::body($resp), true) ?: [])];
    }

    /** One log line: operation, class of the error and the code or reason of Google. Nothing else. */
    private function note(string $op, ?\Throwable $e = null, int $code = 0, string $reason = ''): void
    {
        $line = 'Google ' . $op . ':' . ($e !== null ? ' ' . \get_class($e) : '') . ($code ? ' http ' . $code : '') . ($reason !== '' ? ' ' . $reason : '');

        try {
            ($this->log)($line);
        } catch (\Throwable $x) {
        }
    }

    /** The reason Google gives (error.errors[0].reason, or error.status, or the OAuth "error" code): a short fixed word, never the message. */
    private static function reason($resp): string
    {
        $d = json_decode(self::body($resp), true);
        if (!\is_array($d)) {
            return '';
        }
        $r = $d['error']['errors'][0]['reason'] ?? ($d['error']['status'] ?? (\is_string($d['error'] ?? null) ? $d['error'] : ''));

        return preg_match('/^[A-Za-z0-9_.-]{1,60}$/', (string) $r) ? (string) $r : '';
    }

    /** HTTP status of a Joomla HTTP response (PSR-7 getStatusCode, or the legacy ->code property). */
    private static function code($resp): int
    {
        if (\is_object($resp) && method_exists($resp, 'getStatusCode')) {
            return (int) $resp->getStatusCode();
        }

        return (int) ($resp->code ?? 0);
    }

    /** Body of a Joomla HTTP response (PSR-7 getBody, or the legacy ->body property). */
    private static function body($resp): string
    {
        if (\is_object($resp) && method_exists($resp, 'getBody')) {
            return (string) $resp->getBody();
        }

        return (string) ($resp->body ?? '');
    }
}
