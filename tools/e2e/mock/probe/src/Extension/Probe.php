<?php

namespace WebG\Plugin\Webgbooking\Probe\Extension;

\defined('_JEXEC') or die;

use Joomla\CMS\Plugin\CMSPlugin;
use Joomla\Event\SubscriberInterface;
use WebG\Plugin\System\Webgbooking\Event as E;

/** Test kit: logs each event of the core to /tmp/wgb_probe.log and acts as /tmp/wgb_probe.cfg says (JSON). */
final class Probe extends CMSPlugin implements SubscriberInterface
{
    public static function getSubscribedEvents(): array
    {
        return [
            E\CapabilitiesEvent::NAME => 'caps',
            E\CandidatesEvent::NAME => 'cands',
            E\SlotsFilterEvent::NAME => 'slots',
            E\BeforeBookEvent::NAME => 'before',
            E\AfterBookEvent::NAME => 'after',
            E\AfterRescheduleEvent::NAME => 'after',
            E\AfterCancelEvent::NAME => 'after',
            E\AfterStatusChangeEvent::NAME => 'after',
            E\StepListEvent::NAME => 'steps',
            E\AdminMenuEvent::NAME => 'menu',
            E\BuilderElementsEvent::NAME => 'elements',
            E\LicenceStatusEvent::NAME => ['licence', \Joomla\Event\Priority::MIN],   // after the licence library, that is installed with the core
            E\PackAdminEvent::NAME => 'adminPack',
        ] + (class_exists(E\TickEvent::class) ? [E\TickEvent::NAME => 'tick'] : []);
    }

    private function cfg(): array
    {
        $c = @json_decode((string) @file_get_contents('/tmp/wgb_probe.cfg'), true);

        return \is_array($c) ? $c : [];
    }

    private function log(string $name, array $data = []): void
    {
        @file_put_contents('/tmp/wgb_probe.log', json_encode(['e' => $name] + $data) . "\n", FILE_APPEND);
    }

    public function caps(E\CapabilitiesEvent $e): void
    {
        $this->log($e->getName());
        $c = $this->cfg();
        if (!empty($c['caps'])) {
            foreach ($c['caps'] as $pack => $list) {
                $e->declare($pack, $list);
            }
        }
    }

    public function cands(E\CandidatesEvent $e): void
    {
        $this->log($e->getName(), ['day' => $e->getDay(), 'keys' => array_keys($e->getCandidates())]);
        if (!empty($this->cfg()['drop_candidates'])) {
            $e->setCandidates([]);
        }
    }

    public function slots(E\SlotsFilterEvent $e): void
    {
        $s = $e->getSlots();
        $this->log($e->getName(), ['day' => $e->getDay(), 'n' => \count($s['site'] ?? [])]);
        $c = $this->cfg();
        if (!empty($c['remove_slots'])) {
            $e->setSlots(['site' => array_values(array_diff($s['site'] ?? [], $c['remove_slots']))]);
        }
        if (!empty($c['invent_slot'])) {
            $e->setSlots(['site' => array_merge($s['site'] ?? [], ['03:33'])]);
        }
    }

    public function before(E\BeforeBookEvent $e): void
    {
        $b = $e->getBooking();
        $this->log($e->getName(), ['date' => $e->getDate(), 'time' => $e->getTime(), 'email' => $b->customer_email ?? '']);
        $c = $this->cfg();
        if (!empty($c['refuse'])) {
            $e->refuse((string) $c['refuse']);
        }
        if (!empty($c['set_operator'])) {
            $e->set('operator_id', (int) $c['set_operator']);
        }
        if (!empty($c['set_money'])) {
            // a hostile or buggy package tries to write what is the server's: price, duration, time taken
            $e->set('amount_cents', 1);
            $e->set('duration_min', 5);
            $e->set('status', 'confirmed');
        }
        if (!empty($c['set_resource'])) {
            $e->set('resource_id', (int) $c['set_resource']);
        }
        if (!empty($c['set_sync_state'])) {
            $e->set('sync_state', $c['set_sync_state']);
            $e->set('evil', 'x');
        }
    }

    public function after($e): void
    {
        $b = $e->getBooking();
        $d = ['id' => (int) ($b->id ?? 0), 'status' => (string) ($b->status ?? ''), 'origin' => $e->getOrigin()];
        if ($e instanceof E\AfterRescheduleEvent) {
            $d += ['prev' => $e->getPreviousDate() . ' ' . $e->getPreviousTime(), 'date' => $b->booking_date . ' ' . $b->booking_time];
        }
        if ($e instanceof E\AfterCancelEvent || $e instanceof E\AfterStatusChangeEvent) {
            $d += ['prev' => $e->getPreviousStatus()];
        }
        $this->log($e->getName(), $d);
        if (!empty($this->cfg()['throw_after'])) {
            throw new \RuntimeException('probe misbehaves');
        }
    }

    public function steps(E\StepListEvent $e): void
    {
        $this->log($e->getName(), ['ids' => array_column($e->getSteps(), 'id')]);
        if (!empty($this->cfg()['steps'])) {
            $e->setSteps(array_merge($e->getSteps(), [['id' => 'operator', 'label' => 'Operator']]));
        }
        if (!empty($this->cfg()['drop_step'])) {
            $drop = (array) $this->cfg()['drop_step'];
            $e->setSteps(array_values(array_filter($e->getSteps(), static fn($x) => !\in_array($x['id'], $drop, true))));
        }
    }

    public function menu(E\AdminMenuEvent $e): void
    {
        $this->log($e->getName());
        if (!empty($this->cfg()['menu'])) {
            $e->add('studio', 'Agenda %operators%', 'index.php?option=com_webgbooking&task=pack.display&pack=studio&view=agenda');
            $e->add('studio', 'Bad', 'https://evil.invalid/');
        }
    }

    public function elements(E\BuilderElementsEvent $e): void
    {
        $this->log($e->getName());
        foreach ($this->cfg()['elements'] ?? [] as $pack => $list) {
            foreach ($list as $name => $path) {
                $e->add($pack, $name, $path);
            }
        }
    }

    /** S1-12a: what a package is given when the component asks it for a screen (GET) and for a write (POST): the rights it may act on and the ones to draw with. */
    public function adminPack(E\PackAdminEvent $e): void
    {
        if ($e->getPack() !== 'probe') {
            return;
        }
        $this->log($e->getName(), [
            'mode' => $e->getMode(), 'can' => [$e->can('create'), $e->can('edit'), $e->can('state')],
            'show' => [$e->mayShow('create'), $e->mayShow('edit'), $e->mayShow('state')],
        ]);
        if ($e->getMode() === E\PackAdminEvent::MODE_SUBMIT) {
            $e->redirectTo('index.php?option=com_webgbooking', 'probe-saved');
        } else {
            $e->handle('<p id="probe-screen">probe</p>', 'Probe');
        }
    }

    /** Studio 1.1, G1: the turn of the every-minute routine. */
    public function tick(E\TickEvent $e): void
    {
        $this->log($e->getName(), ['at' => $e->getStartedAt(), 'over' => $e->isOver()]);
        $c = $this->cfg();
        if (!empty($c['tick'])) {
            $e->report('probe', (int) $c['tick'][0], (int) $c['tick'][1]);
            $e->report('probe', 1);
            $e->report('Bad name!', 9, 9);
        }
        if (!empty($c['throw_tick'])) {
            throw new \RuntimeException('probe tick misbehaves');
        }
    }

    public function licence(E\LicenceStatusEvent $e): void
    {
        $this->log($e->getName(), ['pack' => $e->getPack()]);
        $l = $this->cfg()['licence'] ?? null;
        if (\is_array($l) && array_key_exists($e->getPack(), $l)) {
            $e->setStatus($l[$e->getPack()]);
        }
    }
}
