<?php

/**
 * @package     WebG Booking
 * @copyright   (C) 2026 Marco Galassi / WebG
 * @license     GNU General Public License version 2 or later; see LICENSE
 */

namespace WebG\Plugin\System\Webgbooking\Event;

\defined('_JEXEC') or die;

/**
 * onWebgbookingApiPack: a request of the web services (api/index.php/v1/webgbooking/packs/<pack>/<resource>...) for a package. The component has already
 * recognised the user by his API token and checked core.api and core.manage, that the package is declared, and that its licence is valid for a write.
 * The package checks what is its own (scope, limits, fields) and answers with rows (many) or a row (one), or refuses with a status of HTTP.
 * With no answer the address does not exist.
 */
final class PackApiEvent extends BookingEvent
{
    use PackRights;

    public const NAME = 'onWebgbookingApiPack';

    private ?array $answer = null;

    /**
     * @param   string                 $resource  "operators", "places"...
     * @param   string                 $action    list | read | create | update | delete
     * @param   int                    $id        0 = none in the address
     * @param   string                 $part      what of that row ("schedule"), '' = the row itself
     * @param   array<string,string>   $filter    the filter[...] of the address
     * @param   array<string,mixed>    $body      the JSON object of the request
     * @param   array{create:bool,edit:bool,state:bool}  $can     all false when it is a read
     * @param   array<string,array>    $scopes    view, edit, schedule, structure, as StaffScope gives them
     */
    public function __construct(
        private string $pack,
        private string $resource,
        private string $action,
        private int $id,
        private string $part,
        private array $filter,
        private array $body,
        private bool $readOnly,
        private array $capabilities,
        private array $can,
        private ?array $scopes
    ) {
        parent::__construct(self::NAME, []);
    }

    /** "operators.list", "operators.schedule.update"... */
    public function getCall(): string
    {
        return $this->resource . ($this->part === '' ? '' : '.' . $this->part) . '.' . $this->action;
    }

    public function getId(): int
    {
        return $this->id;
    }

    public function getFilter(string $name): string
    {
        return $this->filter[$name] ?? '';
    }

    public function getBody(): array
    {
        return $this->body;
    }

    /** @param list<array<string,mixed>> $rows each with an id */
    public function many(string $type, array $rows, array $meta = []): void
    {
        $this->answer = ['type' => $type, 'rows' => $rows, 'meta' => $meta, 'status' => 200];
    }

    /**
     * @param   array<string,mixed>  $row   with an id
     * @param   string               $what  for a write: what was written, as the log of the actions says it (never a note, never a contact)
     */
    public function one(string $type, array $row, array $meta = [], string $what = ''): void
    {
        $this->answer = ['type' => $type, 'row' => $row, 'meta' => $meta, 'what' => $what, 'status' => $this->action === 'create' ? 201 : 200];
    }

    /** A row that is gone. */
    public function gone(string $what): void
    {
        $this->answer = ['what' => $what, 'status' => 204];
    }

    public function refuse(int $status, string $message): void
    {
        $this->answer = ['status' => max(400, min(599, $status)), 'message' => mb_substr($message, 0, 1000)];
    }

    public function getAnswer(): ?array
    {
        return $this->answer;
    }
}
