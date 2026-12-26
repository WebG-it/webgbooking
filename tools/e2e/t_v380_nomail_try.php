<?php
// for t_nomail.py: the engine in a process of its own, with the mail on and sent to the pretend server of the test. "<id>:<what>"
$argv0 = array_slice($argv, 1); $argv = [$argv[0]];
require __DIR__ . '/t_v380_mail_try.php';
$get = static fn(int $id) => $db->setQuery('SELECT * FROM #__webgbooking_bookings WHERE id=' . $id)->loadObject();
$call = static function (string $m, ...$a) use ($e) { $r = new ReflectionMethod($e, $m); $r->setAccessible(true); return $r->invoke($e, ...$a); };
foreach ($argv0 as $a) {
    [$id, $what] = explode(':', $a); $id = (int) $id;
    $r = match ($what) {
        'confirm'   => $e->adminConfirmBooking($id),
        'cancel'    => $e->adminCancelBooking($id, $g, true),
        'move'      => $e->adminRescheduleBooking($id, $get($id)->booking_date, '15:00', true, $g),
        'attendees' => $call('gcalAttendees', $get($id)),
        'mails'     => array_map(static fn($k) => json_encode($call('composeEmail', $k, $get($id), ['manageUrl' => '']), JSON_UNESCAPED_UNICODE | JSON_PARTIAL_OUTPUT_ON_ERROR), ['staff_new', 'staff_cancelled', 'staff_cancelled_quiet', 'staff_confirmed_admin']),
        'resend'    => $e->adminEditBooking($id, [], $g, '', true),
        'remind'    => $e->runReminders(),
    };
    echo json_encode($r, JSON_UNESCAPED_UNICODE), "\n";
}
