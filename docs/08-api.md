# API di WebG Booking

Si aggiungono alle API di Joomla. Per usarle:

1. accendere il plugin "Web Services - WebG Booking" (spento di base) e quelli di Joomla per l'accesso con token;
2. dare al gruppo dell'utente "Accesso ai Web Services" nei permessi di WebG Booking;
3. creare il token nel profilo dell'utente e mandarlo in ogni richiesta: `Authorization: Bearer <token>`.

Ogni utente vede e modifica solo quello che i permessi gli danno nel pannello. Indirizzo base: `https://<sito>/api/index.php/v1/webgbooking/`.

| Metodo | Indirizzo | Cosa fa |
|---|---|---|
| GET | `bookings` | Elenco. Filtri `filter[from]`, `filter[to]` (AAAA-MM-GG), `filter[operator]`, `filter[service]`, `filter[place]`, `filter[status]` (piu' stati separati da virgola), `filter[search]`; pagine `page[limit]`, `page[offset]` |
| GET | `bookings/<id>` | Una prenotazione, con note e risposte |
| POST | `bookings` | Nuova: `service`, `operator`, `date`, `time`, `way`, `name`, `email`, `phone`, `notes`, `internal_notes`, `location`, `notify` |
| PATCH | `bookings/<id>` | Una cosa alla volta: `date` e `time`, oppure `status` (`pending`, `confirmed`, `completed`, `no-show`, `cancelled`), oppure `internal_notes`; `notify: true` avvisa il cliente. **`cancelled` avvisa il cliente**, come nel pannello, salvo `notify: false`: allora non parte niente (nemmeno da Google Calendar) e il registro delle azioni riporta la scelta. `notify` e' solo `true` o `false`: ogni altro valore (`"false"`, `0`) da' 400 |
| GET | `services`, `operators`, `places` | Servizi, operatori, sedi |
| GET | `slots` | Orari liberi: `filter[service]`, `filter[from]`, `filter[to]` obbligatori, `filter[operator]` e `filter[way]` facoltativi |
| GET | `report` | Numeri del periodo: `filter[from]`, `filter[to]`, `filter[by]` (di base per mese) |

Con `personal=0` nome, email e telefono non vengono mandati. Non c'e' nessuna eliminazione. Una prenotazione nuova o spostata segue le regole della pagina pubblica: se l'orario non e' libero la risposta e' 409.
