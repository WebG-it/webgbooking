<?php

/**
 * @package     WebG Booking
 * @copyright   (C) 2026 Marco Galassi / WebG
 * @license     GNU General Public License version 2 or later; see LICENSE
 */

namespace WebG\Plugin\System\Webgbooking\Event;

\defined('_JEXEC') or die;

use Joomla\Input\Input;

/**
 * "onWebgbookingAdminPack": the screens of a package inside the component (plan 5, "controller delegato":
 * index.php?option=com_webgbooking&task=pack.display&pack=studio&view=operators). The component asks, the package of the
 * matching name answers. Everything that protects a request is done BEFORE the question, by the component, and cannot be
 * skipped by a package: the user may manage the component, a write comes by POST with a valid form token, the user has at
 * least one of create / edit / edit.state, and a package that is off (licence not valid) never receives a write.
 * The package still checks what is its own (a limit, a field, who owns a row), and reads the rights from here, not from itself.
 *
 * A listener answers with handle() (HTML for a display, in the title it wants) or with redirectTo() (after a write);
 * a listener that does neither leaves the request unanswered (the component says "not found").
 */
final class PackAdminEvent extends BookingEvent
{
    public const NAME = 'onWebgbookingAdminPack';

    public const MODE_DISPLAY = 'display';
    public const MODE_SUBMIT  = 'submit';

    private bool $handled = false;
    private string $output = '';
    private string $title = '';
    private ?array $redirect = null;

    /**
     * @param   string    $pack          The package code ("studio").
     * @param   string    $mode          MODE_DISPLAY (GET) or MODE_SUBMIT (POST, token already checked).
     * @param   string    $view          The screen asked for (lower case letters, digits, underscore), '' = the package's first one.
     * @param   Input     $input         The request.
     * @param   bool      $readOnly      The licence of the package is not valid: nothing may be written (a MODE_SUBMIT never arrives).
     * @param   string[]  $capabilities  What is on now (Capabilities::all()).
     * @param   array{create:bool,edit:bool,state:bool}  $can  The rights the package may ACT on: the rights of the user on the component (core.create, core.edit,
     *                                                       core.edit.state) in a write, none at all in a display (a GET has no token, so a screen can never write).
     * @param   array{create:bool,edit:bool,state:bool}|null  $show  The rights of the user, for DRAWING only (which buttons to show): in a display they are the real
     *                                                       rights while `can` is empty; null = the same as `can`.
     * @param   array<string,array>|null  $scopes  Permissions of Joomla (S1-7): where the user may act, as StaffScope gives it, for each of view, edit, schedule, structure.
     *                                                       null = no limit (a user with no role, and the tests).
     */
    public function __construct(
        private string $pack,
        private string $mode,
        private string $view,
        private Input $input,
        private bool $readOnly,
        private array $capabilities,
        private array $can,
        private ?array $show = null,
        private ?array $scopes = null
    ) {
        parent::__construct(self::NAME, []);
    }

    public function getPack(): string
    {
        return $this->pack;
    }

    public function getMode(): string
    {
        return $this->mode;
    }

    public function getView(): string
    {
        return $this->view;
    }

    public function getInput(): Input
    {
        return $this->input;
    }

    public function isReadOnly(): bool
    {
        return $this->readOnly;
    }

    /** @return string[] */
    public function getCapabilities(): array
    {
        return $this->capabilities;
    }

    public function hasCapability(string $capability): bool
    {
        return \in_array($capability, $this->capabilities, true);
    }

    /** @param string $right create | edit | state */
    public function can(string $right): bool
    {
        return !empty($this->can[$right]);
    }

    /**
     * Where may the user act? The scope of his roles for this kind of work (view | edit | schedule | structure), as StaffScope gives it:
     * restricted, all, operators, locations. A user with no role, and a request that came without scopes, get no limit. A kind that is not
     * one of the four gets nothing (never "all" by mistake).
     *
     * @return array{restricted:bool,all:bool,operators:int[],locations:int[]}
     */
    public function scope(string $kind): array
    {
        if ($this->scopes === null) {
            return \WebG\Plugin\System\Webgbooking\Service\StaffScope::unrestricted();
        }

        return isset($this->scopes[$kind]) && \is_array($this->scopes[$kind]) ? $this->scopes[$kind] : \WebG\Plugin\System\Webgbooking\Service\StaffScope::denied();
    }

    /**
     * Does the user have this right? For drawing a screen only (show a button or not). It never allows a write: a write is done by pack.submit,
     * where can() holds the real rights and the token has been checked.
     *
     * @param string $right create | edit | state
     */
    public function mayShow(string $right): bool
    {
        return !empty(($this->show ?? $this->can)[$right]);
    }

    /** Answer a display: the HTML (the package escapes everything it writes) and the title of the page (a plain text or a language key). */
    public function handle(string $html, string $title = ''): void
    {
        $this->handled = true;
        $this->output  = $html;
        $this->title   = mb_substr($title, 0, 190);
    }

    /** Answer a write: where to go and what to say. Only an address of this component's administration is accepted. */
    public function redirectTo(string $link, string $message = '', string $type = 'message'): void
    {
        if ($link !== 'index.php?option=com_webgbooking' && !str_starts_with($link, 'index.php?option=com_webgbooking&')) {
            return;
        }
        $this->handled  = true;
        $this->redirect = ['link' => $link, 'message' => mb_substr($message, 0, 500), 'type' => \in_array($type, ['message', 'notice', 'warning', 'error'], true) ? $type : 'message'];
    }

    public function isHandled(): bool
    {
        return $this->handled;
    }

    public function getOutput(): string
    {
        return $this->output;
    }

    public function getTitle(): string
    {
        return $this->title;
    }

    /** @return array{link:string,message:string,type:string}|null */
    public function getRedirect(): ?array
    {
        return $this->redirect;
    }
}
