<?php

/**
 * @package     plg_system_webgbooking
 * @copyright   (C) 2026 Marco Galassi / WebG
 * @license     GNU General Public License version 2 or later
 */

namespace WebG\Plugin\System\Webgbooking\Service;

\defined('_JEXEC') or die;

use Joomla\Database\DatabaseInterface;
use WebG\Plugin\System\Webgbooking\Availability\Planner;
use WebG\Plugin\System\Webgbooking\Booking\SecretBox;

/**
 * Calendars connected with a link: the person pastes the secret address of the calendar (Google, Outlook, Apple, any .ics address) and the
 * hours that are busy there are not offered. Read only: nothing is ever written in that calendar.
 *
 * The address is a key to the calendar, so it is stored encrypted, never shown again and never written in a log. Of the calendar only the busy
 * intervals are stored (no titles, no names). A calendar is read again every few minutes; when it does not answer the last good reading is
 * used for KEEP seconds, then no time is offered to who uses that calendar (better no booking than one on top of an appointment).
 */
final class IcalFeeds
{
    public const TABLE = '#__webgbooking_icalfeeds';

    /** Seconds a reading is good for: while someone looks at the times, and when a booking is about to be written. */
    private const TTL = 300;
    private const TTL_BOOK = 20;

    /** Seconds the last good reading is used, from when the calendar stops answering, and the oldest a reading can be in any case. */
    public const KEEP = 21600;
    private const OLDEST = 86400;

    /** Seconds before asking again a calendar that did not answer. */
    private const RETRY = 60;

    /** How far the repeated appointments are worked out (days). */
    private const DAYS = 750;

    public const MAX_BYTES = 10485760;

    /** Calendars one site can connect. */
    public const MAX_FEEDS = 60;

    /** @var array<string,list<object>> */
    private array $memo = [];

    /**
     * @param  \Closure  $fetch   fn(string $url): string, throws \UnexpectedValueException with a short code
     * @param  \Closure  $open    fn(string $stored): string, the address in clear
     * @param  \Closure  $own     fn(): callable(string $uid, int $from, int $to): bool, is it a booking of this site?
     */
    public function __construct(private DatabaseInterface $db, private \Closure $fetch, private \Closure $open, private \Closure $own, private \DateTimeZone $tz)
    {
    }

    /** All the connected calendars, without the address. @return list<object> */
    public function all(): array
    {
        if (!Planner::hasTable($this->db, self::TABLE)) {
            return [];
        }

        return $this->db->setQuery(
            $this->db->getQuery(true)->select($this->db->quoteName(['id', 'operator_id', 'title', 'host', 'events', 'skipped', 'busy', 'read_ok', 'tried', 'failing', 'error']))
                ->from($this->db->quoteName(self::TABLE))->order($this->db->quoteName('operator_id') . ', ' . $this->db->quoteName('id'))
        )->loadObjectList() ?: [];
    }

    /**
     * The busy intervals of these operators, by operator id (the calendars of "everybody", operator 0, are in each of them).
     * null for an operator = one of his calendars has not been readable for too long: he is not offered. The ones that do not answer are in $late.
     *
     * @param   int[]         $operators
     * @param   list<object>  $late       calendars that did not answer at the last try
     *
     * @return  array<int,array|null>
     */
    public function busy(array $operators, bool $cache, array &$late = []): array
    {
        $out   = array_fill_keys($operators, []);
        $state = Planner::tableState($this->db, self::TABLE);
        if ($state === 'no') {
            return $out;
        }
        if ($state === 'error') {
            return array_fill_keys($operators, null);
        }
        $feeds = $this->rows($operators, $cache);
        if (!$feeds) {
            return $out;
        }

        // the oldest readings first, within a time budget: thirty calendars must not keep a visitor waiting
        $stop = microtime(true) + ($cache ? 6 : 10);
        $last = $stop + 14;                                  // a reading too old to be used (a site nobody visited for hours) is worth a longer wait
        usort($feeds, static fn($a, $b) => (int) $a->read_ok <=> (int) $b->read_ok);
        foreach ($feeds as $i => $f) {
            $old = time() - (int) $f->read_ok > self::KEEP;
            if ($this->due($f, $cache) && microtime(true) < ($old ? $last : $stop)) {
                $feeds[$i] = $this->refresh($f, $old || !$cache);
            }
        }

        foreach ($feeds as $f) {
            if ((string) $f->error !== '') {
                $late[] = $f;
            }
            $list = self::usable($f) ? json_decode((string) $f->busy, true) : null;
            foreach ((int) $f->operator_id === 0 ? $operators : [(int) $f->operator_id] as $op) {
                if (!\is_array($list)) {
                    $out[$op] = null;
                } elseif (isset($out[$op])) {
                    $out[$op] = $out[$op] ? array_merge($out[$op], $list) : $list;
                }
            }
        }

        return $out;
    }

    /** Can the last good reading still be used? While the calendar does not answer, KEEP seconds from the first time it did not. */
    public static function usable(object $f): bool
    {
        $now = time();

        return (string) $f->error === ''
            ? $now - (int) $f->read_ok <= self::KEEP
            : $now - (int) $f->failing <= self::KEEP && $now - (int) $f->read_ok <= self::OLDEST;
    }

    /** From the scheduled task: read again the calendars whose reading is getting old, so visitors find it ready. @return array{read:int,failed:int} */
    public function refreshAll(array &$late = [], int $seconds = 40): array
    {
        $r    = ['read' => 0, 'failed' => 0];
        $stop = microtime(true) + $seconds;
        if (!Planner::hasTable($this->db, self::TABLE)) {
            return $r;
        }
        foreach ($this->rows(null, false) as $f) {
            if (microtime(true) >= $stop) {
                break;
            }
            if (time() - (int) $f->read_ok > self::TTL / 2 && time() - (int) $f->tried > self::RETRY) {
                $f = $this->refresh($f, false);
                $r[(string) $f->error === '' ? 'read' : 'failed']++;
            }
            if ((string) $f->error !== '') {
                $late[] = $f;
            }
        }

        return $r;
    }

    /**
     * Connect a calendar: the address is tried first and saved only if it is really a calendar.
     *
     * @return  array{ok:bool,code:string,id:int,title:string,events:int}
     */
    public function connect(#[\SensitiveParameter] string $address, int $operator, string $title): array
    {
        $no  = static fn(string $c): array => ['ok' => false, 'code' => $c, 'id' => 0, 'title' => '', 'events' => 0];
        $url = self::address($address);
        if (!isset($url['url'])) {
            return $no($url['code']);
        }
        $hash = hash_hmac('sha256', $url['url'], $this->salt());
        $q    = $this->db->getQuery(true)->select($this->db->quoteName('id'))->from($this->db->quoteName(self::TABLE))
            ->where($this->db->quoteName('url_hash') . ' = ' . $this->db->quote($hash) . ' AND ' . $this->db->quoteName('operator_id') . ' = ' . $operator);
        if ((int) $this->db->setQuery($q)->loadResult() > 0) {
            return $no('twice');
        }
        if ((int) $this->db->setQuery('SELECT COUNT(*) FROM ' . $this->db->quoteName(self::TABLE))->loadResult() >= self::MAX_FEEDS) {
            return $no('many');
        }
        try {
            $r = $this->load($url['url']);
        } catch (\Throwable $e) {
            return $no($e instanceof \UnexpectedValueException ? $e->getMessage() : 'down');
        }
        $title = mb_substr(trim((string) preg_replace('/[\x00-\x1F\x7F]+/', ' ', $title)), 0, 190);
        $row   = (object) [
            'operator_id' => $operator, 'title' => $title !== '' ? $title : ($r['name'] !== '' ? $r['name'] : $url['host']), 'host' => mb_substr($url['host'], 0, 190),
            'url' => SecretBox::enc($url['url']), 'url_hash' => $hash, 'busy' => json_encode($r['busy']), 'events' => $r['events'], 'skipped' => $r['skipped'],
            'read_ok' => time(), 'tried' => time(), 'error' => '', 'created' => gmdate('Y-m-d H:i:s'),
        ];
        $this->db->insertObject(self::TABLE, $row, 'id');
        $this->memo = [];

        return ['ok' => true, 'code' => '', 'id' => (int) $row->id, 'title' => (string) $row->title, 'events' => $r['events']];
    }

    /** Read one calendar now. '' = done, else the code of what went wrong; 'gone' = it is not connected any more. */
    public function readNow(int $id): string
    {
        foreach ($this->rows(null, false) as $f) {
            if ((int) $f->id === $id) {
                return (string) $this->refresh($f, true)->error;
            }
        }

        return 'gone';
    }

    public function remove(int $id): bool
    {
        $this->db->setQuery($this->db->getQuery(true)->delete($this->db->quoteName(self::TABLE))->where($this->db->quoteName('id') . ' = ' . $id))->execute();
        $this->memo = [];

        return $this->db->getAffectedRows() > 0;
    }

    /**
     * The address as it was pasted, made good (webcal:// is https://), or the code of what is wrong with it.
     *
     * @return  array{url:string,host:string}|array{code:string}
     */
    public static function address(#[\SensitiveParameter] string $text): array
    {
        $t = trim($text, " \t\r\n\0\x0B<>\"'");
        $t = (string) preg_replace('~^webcals?://~i', 'https://', $t);
        if ($t === '') {
            return ['code' => 'empty'];
        }
        if (preg_match('~[\s\x00-\x1F\x7F]~', $t) || \strlen($t) > 2000 || !preg_match('~^https?://~i', $t)) {
            return ['code' => 'nolink'];
        }
        $u    = parse_url($t);
        $host = \is_array($u) ? strtolower((string) ($u['host'] ?? '')) : '';
        if ($host === '' || isset($u['user']) || isset($u['pass'])) {
            return ['code' => 'nolink'];
        }
        // the page of the calendar and the link to share it look right but are not the address to paste
        if (preg_match('/(^|\.)google\.[a-z.]{2,6}$/', $host) && !preg_match('~^/calendar/ical/.+\.ics$~', (string) ($u['path'] ?? ''))) {
            return ['code' => 'gpage'];
        }

        return ['url' => (string) preg_replace('~#.*$~s', '', $t), 'host' => $host];
    }

    private function due(object $f, bool $cache): bool
    {
        $now = time();
        if ($now - (int) $f->read_ok <= ($cache ? self::TTL : self::TTL_BOOK)) {
            return false;
        }

        // a try with no end (it is going on, or the request died) counts as one that failed
        return ((string) $f->error === '' && (int) $f->tried <= (int) $f->read_ok) || $now - (int) $f->tried > self::RETRY;
    }

    /** Read a calendar again and store what it says. One request at a time: who finds it busy uses the reading there is ($wait = waits for the new one). */
    private function refresh(object $f, bool $wait): object
    {
        $lock = 'wgbical:' . substr(md5($this->db->getPrefix() . $this->salt()), 0, 12) . ':' . (int) $f->id;
        if (!Planner::acquire($this->db, [$lock], $wait ? 8 : 0)) {
            return $f;
        }
        try {
            $new = $this->db->setQuery($this->db->getQuery(true)->select('*')->from($this->db->quoteName(self::TABLE))->where($this->db->quoteName('id') . ' = ' . (int) $f->id))->loadObject();
            if (!$new || (int) $new->read_ok > (int) $f->read_ok || (int) $new->tried > (int) $f->tried) {
                return $new ?: $f;                           // someone else has just read it, or tried to
            }
            $f = $new;
            // written before reading: if this calendar is too much for the server and the request dies here, the next visitor does not start it again
            $pre = (object) ['id' => (int) $f->id, 'tried' => time()];
            if ((string) $f->error === '' && (int) $f->tried > (int) $f->read_ok) {
                $pre->error   = $f->error = 'toobig';        // the last try never came to an end
                $pre->failing = $f->failing = (int) $f->tried;
            }
            $this->db->updateObject(self::TABLE, $pre, 'id');
            $upd = (object) ['id' => (int) $f->id, 'tried' => time()];
            try {
                $r = $this->load(($this->open)((string) $f->url));
                $upd->busy    = json_encode($r['busy']);
                $upd->{'events'} = $r['events'];
                $upd->skipped = $r['skipped'];
                $upd->read_ok = time();
                $upd->error   = '';
                $upd->failing = 0;
            } catch (\Throwable $e) {
                $upd->error   = $e instanceof \UnexpectedValueException ? substr($e->getMessage(), 0, 20) : 'down';
                $upd->failing = (int) $f->failing ?: time();
            }
            $this->db->updateObject(self::TABLE, $upd, 'id');
            $this->memo = [];

            return (object) array_merge((array) $f, (array) $upd);
        } finally {
            Planner::release($this->db, [$lock]);
        }
    }

    /** @return array{busy:array,name:string,events:int,skipped:int} */
    private function load(#[\SensitiveParameter] string $url): array
    {
        if ($url === '') {
            throw new \UnexpectedValueException('key');      // the key of the site has changed: the address cannot be read any more
        }

        $text = ($this->fetch)($url);                        // before the reader: its time is for reading, not for the download

        return (new IcalReader($this->tz, time() - 2 * 86400, time() + self::DAYS * 86400))->read($text, ($this->own)());
    }

    /** @return list<object> */
    private function rows(?array $operators, bool $memo): array
    {
        $key = $operators === null ? '*' : implode(',', $operators);
        if ($memo && isset($this->memo[$key])) {
            return $this->memo[$key];
        }
        $q = $this->db->getQuery(true)->select('*')->from($this->db->quoteName(self::TABLE))->order($this->db->quoteName('read_ok'));
        if ($operators !== null) {
            $q->where($this->db->quoteName('operator_id') . ' IN (' . implode(',', array_unique(array_merge([0], array_map('intval', $operators)))) . ')');
        }

        return $this->memo[$key] = $this->db->setQuery($q)->loadObjectList() ?: [];
    }

    private function salt(): string
    {
        return (string) \Joomla\CMS\Factory::getApplication()->get('secret');
    }
}
