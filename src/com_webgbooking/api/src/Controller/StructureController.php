<?php

/**
 * @package     WebG Booking
 * @copyright   (C) 2026 Marco Galassi / WebG
 * @license     GNU General Public License version 2 or later; see LICENSE
 */

namespace WebG\Component\Webgbooking\Api\Controller;

\defined('_JEXEC') or die;

use Joomla\CMS\Language\Text;
use WebG\Component\Webgbooking\Administrator\Helper\Access;
use WebG\Plugin\System\Webgbooking\Booking\EventTypes;
use WebG\Plugin\System\Webgbooking\Booking\WidgetConfig;
use WebG\Plugin\System\Webgbooking\Service\InPerson;
use WebG\Plugin\System\Webgbooking\Service\StaffScope;

/** What a booking is made of (services, operators, places) and when there is room. Only to read. */
class StructureController extends ApiBase
{
    public function services(): void
    {
        $this->viewScope();
        $out  = [];
        $user = $this->app->getIdentity();
        $all  = (bool) array_filter(Access::STRUCTURE, static fn(string $a): bool => (bool) $user->authorise($a, 'com_webgbooking'));
        foreach ($this->rows('#__webgbooking_eventtypes') as $r) {
            $ev    = WidgetConfig::eventCfg(EventTypes::props($r));
            $names = array_column((array) ($ev['pl'] ?? []), null, 'k');
            $ways  = array_map(static function (string $w) use ($names): array {
                $p = $names[substr($w, 2)] ?? null;

                return ['way' => $w, 'title' => (string) ($p['t'] ?? $w), 'address' => (string) ($p['a'] ?? '')];
            }, InPerson::ways((string) $ev['loc'], (array) ($ev['pl'] ?? [])));
            $out[] = ['id' => (int) $r->id, 'title' => (string) $r->title,
                // the address of a service kept out of the list is its only protection: for who may open its page
                'slug' => $all || (int) $r->listed === 1 ? (string) $r->slug : '', 'enabled' => (int) $r->state === 1, 'listed' => (int) $r->listed === 1,
                'duration' => (int) $ev['dur'] ?: null, 'location' => (string) $r->location, 'ways' => $ways, 'price' => (string) $r->price_amount, 'currency' => (string) $r->price_currency];
        }
        $this->many('services', $out);
    }

    public function operators(): void
    {
        $scope = $this->viewScope();
        $out   = [];
        foreach ($this->rows('#__webgbooking_operators') as $r) {
            if (StaffScope::allowsOperator($scope, (int) $r->id)) {
                $out[] = ['id' => (int) $r->id, 'title' => (string) $r->title, 'slug' => (string) $r->slug, 'enabled' => (int) $r->state === 1, 'place_id' => (int) ($r->location_id ?? 0)];
            }
        }
        $this->many('operators', $out);
    }

    public function places(): void
    {
        $this->viewScope();
        $this->many('places', array_map(static fn(object $r): array => ['id' => (int) $r->id, 'title' => (string) $r->title, 'address' => (string) $r->address, 'enabled' => (int) $r->state === 1], $this->rows('#__webgbooking_locations')));
    }

    /** Free times: filter[service], filter[from], filter[to] (62 days at most) and, if wanted, filter[operator] and filter[way]. */
    public function slots(): void
    {
        $this->viewScope();
        [$from, $to] = [self::day($this->filter('from')), self::day($this->filter('to'))];
        if (!$from || !$to || $from > $to || (int) $this->filter('service') < 1) {
            $this->fail(400, Text::_('COM_WEBGBOOKING_API_ERR_SLOTS'));

            return;
        }
        $days = $this->engine()?->adminFreeSlots((int) $this->filter('service'), $from, $to, (int) $this->filter('operator'), $this->filter('way'));
        if ($days === null) {
            $this->fail(503, Text::_('COM_WEBGBOOKING_API_ERR_SLOTS_OFF'));

            return;
        }
        $this->many('slots', array_map(static fn(string $d, array $t): array => ['id' => $d, 'date' => $d, 'times' => array_values($t)], array_keys($days), array_values($days)));
    }

    /** @return list<object> */
    private function rows(string $table): array
    {
        $db = $this->db();

        return $db->setQuery($db->getQuery(true)->select('*')->from($db->quoteName($table))->order($db->quoteName('ordering') . ', ' . $db->quoteName('id')))->loadObjectList() ?: [];
    }
}
