<?php
// Receiver of the mock's push notifications (php -S 127.0.0.1:9099 -t /tmp/mock /tmp/mock/pushsink.php): writes the headers of every POST to /tmp/gmock/push_received.jsonl.
$h = function_exists('getallheaders') ? getallheaders() : [];
file_put_contents('/tmp/gmock/push_received.jsonl', json_encode(['method' => $_SERVER['REQUEST_METHOD'], 'headers' => $h, 'body' => file_get_contents('php://input')]) . "\n", FILE_APPEND);
http_response_code(200);
