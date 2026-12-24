<?php
// Pure tests of InPerson (meetings in person of an event type).   Run: php tools/tests/in_person.php
define('_JEXEC', 1);
require __DIR__ . '/../../src/plg_system_webgbooking/src/Service/InPerson.php';
use WebG\Plugin\System\Webgbooking\Service\InPerson as P;
$n = 0; $ok = 0;
function t(string $name, bool $c, $x = '') { global $n, $ok; $n++; if ($c) { $ok++; } else { echo "FAIL $name " . json_encode($x) . "\n"; } }

$tor = ['title' => 'Studio Torino', 'address' => 'Via Roma 1', 'info' => 'Suonare', 'days' => ['3', '1', '1'], 'from' => '9:00', 'to' => '12:00'];
$rom = ['title' => 'Studio Roma', 'address' => 'Via Po 2'];
$pl  = P::places([$tor, $rom, ['title' => ' ', 'address' => 'x']]);
t('a row without a name is dropped', count($pl) === 2);
t('days in order, once each; hours normalised', $pl[0]['d'] === [1, 3] && $pl[0]['f'] === '09:00' && $pl[0]['u'] === '12:00');
t('no hours of its own', $pl[1]['f'] === null && $pl[1]['d'] === []);
t('read again from its JSON it is the same', P::places(json_encode([$tor, $rom])) === $pl);
t('changing the directions keeps the key, changing the hours does not', P::places([['info' => 'x'] + $tor])[0]['k'] === $pl[0]['k'] && P::places([['from' => '8:00'] + $tor])[0]['k'] !== $pl[0]['k']);
t('half or reversed hours are no hours', P::places([['to' => ''] + $tor])[0]['f'] === null && P::places([['from' => '13:00'] + $tor])[0]['f'] === null);
t('tags are taken off', P::places([['title' => '<b>A</b><script>x</script>'] + $rom])[0]['t'] === 'Ax');
t('hostile values give nothing', P::places('not json') === [] && P::places(null) === [] && P::places([['title' => ['x']]]) === [] && P::places([['days' => ['9', '-1', ['1'], 'x']] + $rom])[0]['d'] === []);
t('at most ' . P::MAX, count(P::places(array_map(static fn($i) => ['title' => "P$i"] + $rom, range(1, 40)))) === P::MAX);

t('problems', P::problem([], true) === 'none' && P::problem([], false) === '' && P::problem([$tor, $rom], true) === '' && P::problem([['title' => ''] + $rom], true) === 'title'
    && P::problem([['address' => ''] + $rom], true) === 'address' && P::problem([['to' => ''] + $tor], true) === 'hours' && P::problem([['to' => '08:00'] + $tor], true) === 'hours' && P::problem(array_fill(0, 21, $rom), true) === 'many');

$k = array_map(static fn($p) => 'p:' . $p['k'], $pl);
t('ways: switched off = none, the usual flow', P::ways('meet', []) === []);
t('ways by location', P::ways('meet', $pl) === ['meet', ...$k] && P::ways('phone', $pl) === ['phone', ...$k] && P::ways('choice', $pl) === ['meet', 'phone', ...$k] && P::ways('place', $pl) === $k);

$ev = ['loc' => 'meet', 'ws' => '08:00', 'we' => '18:00', 'wd' => [1, 2, 3, 4, 5]];
t('without places nothing is touched, whatever is asked', P::apply($ev, 'p:evil') === $ev && P::apply($ev, '') === $ev);
$ev['pl'] = $pl;
t('a way must be chosen when there is more than one', P::apply($ev, '') === null);
t('a way that is not offered', P::apply($ev, 'phone') === null && P::apply($ev, 'p:0000000000') === null);
$a = P::apply($ev, $k[0]);
t('the place brings its days and hours', $a['loc'] === 'place' && $a['ws'] === '09:00' && $a['we'] === '12:00' && $a['wd'] === [1, 3] && $a['at']['a'] === 'Via Roma 1');
$b = P::apply($ev, $k[1]);
t('a place without hours keeps the ones of the event', $b['ws'] === '08:00' && $b['wd'] === [1, 2, 3, 4, 5]);
t('the usual way keeps everything', P::apply($ev, 'meet') === $ev);
t('one way only is taken by itself', P::apply(['loc' => 'place', 'pl' => [$pl[1]]] + $ev, '')['at']['t'] === 'Studio Roma');
t('of: only a booking in a place', P::of((object) ['location' => 'place', 'avail_cfg' => json_encode(['at' => $a['at']])])['t'] === 'Studio Torino' && P::of((object) ['location' => 'meet', 'avail_cfg' => json_encode(['at' => $a['at']])]) === null && P::of((object) ['location' => 'place', 'avail_cfg' => null]) === null);

// an operator with hours of his own: the days and hours of the place hold for him too, the ones of the service do not (as before)
require __DIR__ . '/../../src/plg_system_webgbooking/src/Availability/Windows.php';
$own = static fn(string $day, array $x, int $wd = 1): array => \WebG\Plugin\System\Webgbooking\Availability\Windows::forDay($x + ['day' => $day, 'operatorId' => 5, 'resourceId' => 0, 'locationId' => 1,
    'defaultLocationId' => 1, 'siteStart' => 540, 'siteEnd' => 720, 'siteDays' => [1], 'own' => true, 'serviceHours' => true, 'serviceDays' => true,
    'shifts' => [['weekday' => 1, 'start_min' => 600, 'end_min' => 1080], ['weekday' => 2, 'start_min' => 840, 'end_min' => 1080]], 'locations' => [], 'exceptions' => []]);
$lim = ['placeHours' => true, 'placeDays' => true];
t('own hours, day of the place: cut to its hours', $own('2027-01-04', $lim) === [[600, 720]], $own('2027-01-04', $lim));
t('own hours, a day the place does not receive', $own('2027-01-05', $lim) === [], $own('2027-01-05', $lim));
t('own hours, place with days only', $own('2027-01-04', ['placeDays' => true]) === [[600, 1080]] && $own('2027-01-05', ['placeDays' => true]) === []);
t('own hours, shift outside the hours of the place', $own('2027-01-05', ['placeHours' => true]) === []);
t('own hours, no place chosen: as before', $own('2027-01-05', []) === [[840, 1080]]);
t('the place says which limits are its own', P::apply(['loc' => 'meet', 'pl' => $pl] + $ev, 'p:' . $pl[0]['k'])['at']['d'] === 1 && !isset(P::apply(['loc' => 'meet', 'pl' => $pl] + $ev, 'p:' . $pl[1]['k'])['at']['d']));

echo $ok === $n ? "IN PERSON OK $ok/$n\n" : "IN PERSON FAIL $ok/$n\n";
exit($ok === $n ? 0 : 1);
