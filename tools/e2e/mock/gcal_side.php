<?php
// Google Calendar side of the mock (Studio 1.1, step GM): incremental sync, push channels, move, etag, "Calendar side" edits.
// Loaded by mock.php. Behaviour follows the Calendar API v3 documentation (events.list, events.watch, channels.stop, events.move).
// Own state in /tmp/gmock/gcal.json; the events themselves stay in /tmp/gmock/events.json (shape unchanged for the older tests).
//
// Control commands (host www.googleapis.com, any method), all answer JSON:
//   /__mock/gcal/state                                     dump of the state (meta, tombstones, channels, pushes)
//   /__mock/gcal/side?op=update&id=E[&summary=..][&start=..][&end=..]  (or a JSON body with the fields to patch)
//   /__mock/gcal/side?op=move&id=E&to=CAL                  move to another calendar "from the Calendar side"
//   /__mock/gcal/side?op=delete&id=E                       delete "from the Calendar side"
//   /__mock/gcal/push?channel=ID[&state=exists|sync|not_exists][&to=URL]   send the push notification to the channel address
//   /__mock/gcal/expire_tokens                             every syncToken issued so far answers 410
//   /__mock/gcal/expire_channel?channel=ID                 the channel is past its expiration (no more pushes)
//   /__mock/gcal/reset                                     forget everything of this file (events.json is not touched)

function gcs_dir() { return '/tmp/gmock'; }

function gcs_with(callable $fn)
{
    $lock = fopen(gcs_dir() . '/gcal.lock', 'c');
    flock($lock, LOCK_EX);
    $f = gcs_dir() . '/gcal.json';
    $st = is_file($f) ? json_decode((string) file_get_contents($f), true) : null;
    if (!is_array($st)) { $st = []; }
    $st += ['seq' => 0, 'gen' => 1, 'gen_min' => 1, 'ord' => 0, 'meta' => [], 'tomb' => [], 'channels' => [], 'pushes' => []];
    $out = $fn($st);
    file_put_contents($f, json_encode($st));
    flock($lock, LOCK_UN);
    fclose($lock);
    return $out;
}

function gcs_iso() { $t = microtime(true); return gmdate('Y-m-d\TH:i:s', (int) $t) . sprintf('.%03dZ', (int) (($t - floor($t)) * 1000)); }
function gcs_etag($seq) { return '"' . (1700000000000000 + $seq * 1000) . '"'; }   // quoted, as Google; a new value at every modification
function gcs_hash($ev) { return md5(json_encode($ev)); }

// bump one event: new version, new etag, new updated
function gcs_bump(array &$st, $id, $cal, $ev, $keepOrd = true)
{
    $st['seq']++;
    $old = $st['meta'][$id] ?? null;
    $ord = $old['ord'] ?? ++$st['ord'];
    $st['meta'][$id] = ['cal' => $cal, 'ver' => $st['seq'], 'etag' => gcs_etag($st['seq']), 'updated' => gcs_iso(), 'ord' => $ord, 'h' => gcs_hash($ev)];
    unset($st['tomb'][$cal . '|' . $id]);
}

// make the metadata agree with events.json (tests remove or write events directly; an unknown event lives in "primary")
function gcs_reconcile(array &$st, array $events)
{
    foreach (array_keys($st['meta']) as $id) {
        if (!isset($events[$id])) { unset($st['meta'][$id]); }
    }
    foreach ($events as $id => $ev) {
        if (!isset($st['meta'][$id])) { gcs_bump($st, (string) $id, 'primary', $ev); }
        elseif ($st['meta'][$id]['h'] !== gcs_hash($ev)) { gcs_bump($st, (string) $id, $st['meta'][$id]['cal'], $ev); }
    }
}

// hook for mock.php after create / patch / delete
function gcs_note($op, $id, $cal, $events)
{
    gcs_with(function (&$st) use ($op, $id, $cal, $events) {
        $id = (string) $id;
        if ($op === 'delete') {
            $c = $st['meta'][$id]['cal'] ?? $cal;
            unset($st['meta'][$id]);
            $st['seq']++;
            $st['tomb'][$c . '|' . $id] = ['cal' => $c, 'id' => $id, 'ver' => $st['seq'], 'etag' => gcs_etag($st['seq']), 'updated' => gcs_iso()];
        } else {
            $c = $op === 'create' ? $cal : ($st['meta'][$id]['cal'] ?? $cal);
            gcs_bump($st, $id, $c, $events[$id]);
        }
    });
}

// the event as Google returns it: stored fields + kind/etag/status/updated
function gcs_decorate($id, array $ev)
{
    $m = gcs_with(function (&$st) use ($id) { return $st['meta'][(string) $id] ?? null; });
    $ev += ['kind' => 'calendar#event', 'status' => 'confirmed'];
    if ($m) { $ev['etag'] = $m['etag']; $ev['updated'] = $m['updated']; $ev['created'] = $ev['created'] ?? $m['updated']; }
    return $ev;
}

function gcs_etag_of($id)
{
    $m = gcs_with(function (&$st) use ($id) { return $st['meta'][(string) $id] ?? null; });
    return $m['etag'] ?? '';
}

function gcs_err($code, $reason, $msg)
{
    http_response_code($code);
    echo json_encode(['error' => ['code' => $code, 'message' => $msg, 'errors' => [['domain' => 'calendar', 'reason' => $reason, 'message' => $msg]]]]);
    return true;
}

function gcs_b64($s) { return rtrim(strtr(base64_encode($s), '+/', '-_'), '='); }
function gcs_unb64($s) { return base64_decode(strtr($s, '-_', '+/')); }

function gcs_list($cal, array $q, array $events)
{
    return gcs_with(function (&$st) use ($cal, $q, $events) {
        gcs_reconcile($st, $events);
        $sync = $q['syncToken'] ?? '';
        $pt   = $q['pageToken'] ?? '';
        $max  = (int) ($q['maxResults'] ?? 250);
        if (is_file(gcs_dir() . '/page_max')) { $max = min($max, (int) file_get_contents(gcs_dir() . '/page_max')); }   // Google may give fewer than asked
        if ($max < 1 || $max > 2500) { return gcs_err(400, 'invalid', 'Invalid value for: maxResults'); }
        if ($sync !== '') {
            foreach (['timeMin', 'timeMax', 'updatedMin', 'q', 'orderBy', 'privateExtendedProperty', 'sharedExtendedProperty', 'iCalUID'] as $bad) {
                if (isset($q[$bad]) && $q[$bad] !== '') { return gcs_err(400, 'invalid', 'Sync token is incompatible with the parameters: ' . $bad); }
            }
        }
        if (($q['orderBy'] ?? '') === 'startTime' && !in_array(strtolower($q['singleEvents'] ?? ''), ['true', '1'], true)) {
            return gcs_err(400, 'invalid', 'The requested ordering is not available for the particular query.');
        }
        if (isset($q['orderBy']) && !in_array($q['orderBy'], ['startTime', 'updated'], true)) { return gcs_err(400, 'invalid', 'Invalid value for: orderBy'); }
        $since = 0; $snap = $st['seq']; $offset = 0; $incr = false; $showDel = in_array(strtolower($q['showDeleted'] ?? ''), ['true', '1'], true);
        if ($pt !== '') {
            $p = explode('|', (string) gcs_unb64($pt));
            if (count($p) !== 6 || $p[0] !== 'P' || $p[1] !== $cal) { return gcs_err(400, 'invalid', 'Invalid page token.'); }
            $offset = (int) $p[2]; $snap = (int) $p[3]; $since = (int) $p[4]; $incr = $p[5] === '1';
        }
        if ($sync !== '' ) {
            $s = explode('|', (string) gcs_unb64($sync));
            if (count($s) !== 4 || $s[0] !== 'S') { return gcs_err(400, 'invalid', 'Invalid sync token value.'); }
            if ($s[1] !== $cal) { return gcs_err(400, 'invalid', 'Invalid sync token value.'); }
            if ((int) $s[3] < $st['gen_min']) { return gcs_err(410, 'fullSyncRequired', 'Sync token is no longer valid, a full sync is required.'); }
            if ($pt === '') { $incr = true; $since = (int) $s[2]; $snap = $st['seq']; }
        }
        $items = [];
        foreach ($st['meta'] as $id => $m) {
            if ($m['cal'] !== $cal || $m['ver'] > $snap) { continue; }
            if ($incr && $m['ver'] <= $since) { continue; }
            $ev = $events[$id] ?? null;
            if (!is_array($ev)) { continue; }
            $items[] = ['ver' => $m['ver'], 'ord' => $m['ord'], 'ev' => $ev + ['kind' => 'calendar#event', 'id' => (string) $id, 'status' => 'confirmed', 'etag' => $m['etag'], 'updated' => $m['updated'], 'created' => $m['updated']]];
        }
        if ($incr || $showDel) {                      // an incremental list always carries the deleted events
            foreach ($st['tomb'] as $t) {
                if ($t['cal'] !== $cal || $t['ver'] > $snap) { continue; }
                if ($incr && $t['ver'] <= $since) { continue; }
                $items[] = ['ver' => $t['ver'], 'ord' => 0, 'ev' => ['kind' => 'calendar#event', 'etag' => $t['etag'], 'id' => $t['id'], 'status' => 'cancelled']];
            }
        }
        // full-list filters (never together with syncToken, checked above)
        $f = [];
        foreach ($items as $it) {
            $ev = $it['ev'];
            if ($ev['status'] !== 'cancelled') {
                $st0 = $ev['start']['dateTime'] ?? ($ev['start']['date'] ?? '');
                $en0 = $ev['end']['dateTime'] ?? ($ev['end']['date'] ?? '');
                if (!empty($q['timeMin']) && $en0 !== '' && strtotime($en0) <= strtotime($q['timeMin'])) { continue; }
                if (!empty($q['timeMax']) && $st0 !== '' && strtotime($st0) >= strtotime($q['timeMax'])) { continue; }
                if (!empty($q['updatedMin']) && strtotime($ev['updated']) < strtotime($q['updatedMin'])) { continue; }
                if (!empty($q['q']) && stripos(($ev['summary'] ?? '') . ' ' . ($ev['description'] ?? '') . ' ' . ($ev['location'] ?? ''), $q['q']) === false) { continue; }
                if (!empty($q['iCalUID']) && ($ev['iCalUID'] ?? '') !== $q['iCalUID']) { continue; }
                foreach (['privateExtendedProperty' => 'private', 'sharedExtendedProperty' => 'shared'] as $k => $sec) {
                    foreach ((array) ($q[$k] ?? []) as $kv) {
                        [$pk, $pv] = array_pad(explode('=', (string) $kv, 2), 2, '');
                        if (($ev['extendedProperties'][$sec][$pk] ?? null) !== $pv) { continue 3; }
                    }
                }
            }
            $f[] = $it;
        }
        $ob = $q['orderBy'] ?? '';
        usort($f, function ($a, $b) use ($ob) {
            if ($ob === 'startTime') { return strcmp($a['ev']['start']['dateTime'] ?? ($a['ev']['start']['date'] ?? ''), $b['ev']['start']['dateTime'] ?? ($b['ev']['start']['date'] ?? '')) ?: $a['ver'] <=> $b['ver']; }
            if ($ob === 'updated' || $a['ord'] === 0 || $b['ord'] === 0) { return $a['ver'] <=> $b['ver']; }
            return $a['ord'] <=> $b['ord'];
        });
        $page = array_slice($f, $offset, $max);
        $res = ['kind' => 'calendar#events', 'summary' => $cal, 'updated' => gcs_iso(), 'timeZone' => 'UTC', 'accessRole' => 'owner', 'defaultReminders' => [], 'items' => array_map(function ($i) { return $i['ev']; }, $page)];
        if ($offset + $max < count($f)) {
            $res['nextPageToken'] = gcs_b64(implode('|', ['P', $cal, $offset + $max, $snap, $since, $incr ? '1' : '0']));
        } else {
            $res['nextSyncToken'] = gcs_b64(implode('|', ['S', $cal, $snap, $st['gen']]));   // only on the last page
        }
        echo json_encode($res);
        return true;
    });
}

function gcs_watch($cal, $json)
{
    return gcs_with(function (&$st) use ($cal, $json) {
        $json = (array) $json;
        $id = (string) ($json['id'] ?? '');
        if ($id === '') { return gcs_err(400, 'required', 'Missing required parameter: id'); }
        if (($json['type'] ?? '') !== 'web_hook') { return gcs_err(400, 'invalid', "Invalid value for: type (only 'web_hook' is supported)"); }
        $addr = (string) ($json['address'] ?? '');
        if (!preg_match('#^https://[^/\s]+#i', $addr)) { return gcs_err(400, 'invalid', 'WebHook callback channel must be https'); }
        if (isset($st['channels'][$id])) { return gcs_err(400, 'channelIdNotUnique', "Channel id '$id' is not unique."); }
        $ttl = (int) (($json['params']['ttl'] ?? 0)) ?: 604800;
        $exp = (int) round(microtime(true) * 1000) + $ttl * 1000;
        $rid = 'rid' . bin2hex(random_bytes(8));
        $st['channels'][$id] = ['id' => $id, 'resourceId' => $rid, 'cal' => $cal, 'token' => $json['token'] ?? null, 'address' => $addr, 'expiration' => $exp, 'msg' => 0, 'stopped' => false];
        $out = ['kind' => 'api#channel', 'id' => $id, 'resourceId' => $rid, 'resourceUri' => 'https://www.googleapis.com/calendar/v3/calendars/' . rawurlencode($cal) . '/events?alt=json', 'expiration' => (string) $exp];
        if (isset($json['token'])) { $out['token'] = $json['token']; }
        echo json_encode($out);
        return true;
    });
}

function gcs_stop($json)
{
    return gcs_with(function (&$st) use ($json) {
        $json = (array) $json;
        $id = (string) ($json['id'] ?? '');
        $c = $st['channels'][$id] ?? null;
        if ($id === '' || !$c || $c['stopped'] || ($json['resourceId'] ?? '') !== $c['resourceId']) {
            return gcs_err(404, 'notFound', "Channel '$id' not found for project");
        }
        $st['channels'][$id]['stopped'] = true;
        http_response_code(204);
        return true;
    });
}

function gcs_move($src, $id, $dest, $events)
{
    if ($dest === '') { return gcs_err(400, 'required', 'Missing required parameter: destination'); }
    $r = gcs_with(function (&$st) use ($src, $id, $dest, $events) {
        gcs_reconcile($st, $events);
        $m = $st['meta'][$id] ?? null;
        if (!$m || $m['cal'] !== $src) { return 'nf'; }
        if ($src === $dest) { return 'same'; }
        $st['seq']++;
        $st['tomb'][$src . '|' . $id] = ['cal' => $src, 'id' => $id, 'ver' => $st['seq'], 'etag' => gcs_etag($st['seq']), 'updated' => gcs_iso()];
        gcs_bump($st, $id, $dest, $events[$id]);
        return 'ok';
    });
    if ($r === 'nf') { return gcs_err(404, 'notFound', 'Not Found'); }
    if ($r === 'same') { return gcs_err(400, 'cannotChangeOrganizer', 'The source and destination calendars are the same.'); }
    echo json_encode(gcs_decorate($id, $events[$id]));
    return true;
}

function gcs_push($q, $events)
{
    $cid = (string) ($q['channel'] ?? '');
    $c = gcs_with(function (&$st) use ($cid) { return $st['channels'][$cid] ?? null; });
    if (!$c) { return gcs_err(404, 'notFound', "Channel '$cid' not found"); }
    $nowms = (int) round(microtime(true) * 1000);
    if ($c['stopped'] || $c['expiration'] <= $nowms) { return gcs_err(410, 'channelGone', 'Channel stopped or expired: Google sends nothing any more'); }
    $state = $q['state'] ?? ($c['msg'] === 0 ? 'sync' : 'exists');
    if (!in_array($state, ['sync', 'exists', 'not_exists'], true)) { return gcs_err(400, 'invalid', 'state must be sync, exists or not_exists'); }
    $msg = gcs_with(function (&$st) use ($cid) { return ++$st['channels'][$cid]['msg']; });
    $to = $q['to'] ?? $c['address'];
    $h = ['Content-Length: 0', 'User-Agent: APIs-Google; (+https://developers.google.com/webmasters/APIs-Google.html)',
        'X-Goog-Channel-ID: ' . $c['id'], 'X-Goog-Message-Number: ' . $msg, 'X-Goog-Resource-ID: ' . $c['resourceId'], 'X-Goog-Resource-State: ' . $state,
        'X-Goog-Resource-URI: https://www.googleapis.com/calendar/v3/calendars/' . rawurlencode($c['cal']) . '/events?alt=json',
        'X-Goog-Channel-Expiration: ' . gmdate('D, d M Y H:i:s', (int) ($c['expiration'] / 1000)) . ' GMT'];
    if ($c['token'] !== null && $c['token'] !== '') { $h[] = 'X-Goog-Channel-Token: ' . $c['token']; }
    $ctx = stream_context_create(['http' => ['method' => 'POST', 'header' => implode("\r\n", $h), 'timeout' => 15, 'ignore_errors' => true, 'follow_location' => 0],
        'ssl' => ['verify_peer' => false, 'verify_peer_name' => false]]);
    $body = @file_get_contents($to, false, $ctx);
    $code = 0;
    foreach ((array) ($http_response_header ?? []) as $line) { if (preg_match('#^HTTP/\S+\s+(\d+)#', $line, $mm)) { $code = (int) $mm[1]; } }
    $rec = ['channel' => $cid, 'state' => $state, 'message' => $msg, 'to' => $to, 'http' => $code, 'headers' => $h];
    gcs_with(function (&$st) use ($rec) { $st['pushes'][] = $rec; });
    echo json_encode($rec);
    return true;
}

function gcs_side($q, $json, &$events, $dir)
{
    $op = $q['op'] ?? '';
    $id = (string) ($q['id'] ?? '');
    if (!isset($events[$id])) { return gcs_err(404, 'notFound', 'Not Found'); }
    if ($op === 'update') {
        $patch = is_array($json) ? $json : [];
        foreach (['summary', 'description', 'location'] as $k) { if (isset($q[$k])) { $patch[$k] = $q[$k]; } }
        if (isset($q['start'])) { $patch['start'] = ['dateTime' => $q['start']]; }
        if (isset($q['end'])) { $patch['end'] = ['dateTime' => $q['end']]; }
        $events[$id] = array_merge($events[$id], $patch);
        file_put_contents("$dir/events.json", json_encode($events));
        gcs_note('patch', $id, 'primary', $events);
    } elseif ($op === 'move') {
        $to = (string) ($q['to'] ?? '');
        $src = gcs_with(function (&$st) use ($id) { return $st['meta'][$id]['cal'] ?? 'primary'; });
        ob_start(); gcs_move($src, $id, $to, $events); $o = ob_get_clean();
        echo $o;
        return true;
    } elseif ($op === 'delete') {
        unset($events[$id]);
        file_put_contents("$dir/events.json", json_encode($events));
        gcs_note('delete', $id, 'primary', $events);
        echo json_encode(['ok' => true, 'deleted' => $id]);
        return true;
    } else {
        return gcs_err(400, 'invalid', 'op must be update, move or delete');
    }
    echo json_encode(gcs_decorate($id, $events[$id]));
    return true;
}

// dispatcher: returns true when the request was answered here
function gcs_handle($host, $method, $path, $q, $json, $reqh, &$events, $dir)
{
    if ($host !== 'www.googleapis.com') { return false; }
    if (strpos($path, '/__mock/gcal/') === 0) {
        $cmd = substr($path, 13);
        if ($cmd === 'state') { echo json_encode(gcs_with(function (&$st) use ($events) { gcs_reconcile($st, $events); return $st; })); return true; }
        if ($cmd === 'push') { return gcs_push($q, $events); }
        if ($cmd === 'side') { return gcs_side($q, $json, $events, $dir); }
        if ($cmd === 'expire_tokens') { gcs_with(function (&$st) { $st['gen_min'] = ++$st['gen']; }); echo json_encode(['ok' => true]); return true; }
        if ($cmd === 'expire_channel') {
            $cid = (string) ($q['channel'] ?? '');
            $ok = gcs_with(function (&$st) use ($cid) { if (!isset($st['channels'][$cid])) { return false; } $st['channels'][$cid]['expiration'] = (int) round(microtime(true) * 1000) - 1000; return true; });
            echo json_encode(['ok' => $ok]); return true;
        }
        if ($cmd === 'reset') { @unlink($dir . '/gcal.json'); echo json_encode(['ok' => true]); return true; }
        return gcs_err(404, 'notFound', 'unknown gcal control command');
    }
    if ($path === '/calendar/v3/channels/stop' && $method === 'POST') { return gcs_stop($json); }
    if (preg_match('#^/calendar/v3/calendars/([^/]+)/events/watch$#', $path, $m) && $method === 'POST') { return gcs_watch(rawurldecode($m[1]), $json); }
    if (preg_match('#^/calendar/v3/calendars/([^/]+)/events/([^/]+)/move$#', $path, $m) && $method === 'POST') { return gcs_move(rawurldecode($m[1]), rawurldecode($m[2]), (string) ($q['destination'] ?? ''), $events); }
    if (preg_match('#^/calendar/v3/calendars/([^/]+)/events$#', $path, $m) && $method === 'GET') { return gcs_list(rawurldecode($m[1]), $q, $events); }
    return false;
}
