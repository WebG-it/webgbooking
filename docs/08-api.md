# API di WebG Booking

Si aggiungono alle API di Joomla e ne usano il motore: indirizzi del plugin "Web Services", token dell'utente, risposte JSON:API, permessi (ACL). Per usarle:

1. accendere il plugin "Web Services - WebG Booking" (spento di base) e quelli di Joomla per l'accesso con token;
2. dare al gruppo dell'utente "Usare i servizi web (API)" nei permessi di WebG Booking;
3. creare il token nel profilo dell'utente e mandarlo in ogni richiesta: `Authorization: Bearer <token>`.

Come per il pannello serve anche "Accesso all'interfaccia di amministrazione" di WebG Booking. Ogni utente vede e modifica solo quello che i permessi gli danno nel pannello: chi vede l'agenda di un solo operatore, qui trova solo quella. Indirizzo base: `https://<sito>/api/index.php/v1/webgbooking/`.

## Prenotazioni

| Metodo | Indirizzo | Cosa fa | Permesso |
|---|---|---|---|
| GET | `bookings` | Elenco | Vedere le prenotazioni |
| GET | `bookings/<id>` | Una prenotazione, con note, risposte e motivo dell'annullo (`cancel_reason`) | Vedere le prenotazioni |
| GET | `bookings/<id>/history` | Chi ha fatto cosa, dal registro delle azioni | Vedere le prenotazioni |
| GET | `bookings/<id>/slots` | Dove si puo' spostare: `filter[from]` obbligatorio, `filter[days]` (31 al massimo), `filter[operator]` | Modificare le prenotazioni |
| POST | `bookings` | Nuova: `service`, `operator`, `date`, `time`, `way`, `name`, `email`, `phone`, `notes`, `internal_notes`, `location`, `notify`. `email` puo' mancare se `phone` e' valido: allora non si avvisa nessuno, qualunque sia `notify` | Modificare le prenotazioni e Creare |
| PATCH | `bookings/<id>` | Una cosa alla volta, vedi sotto | Modificare le prenotazioni |
| GET | `people` | Chi ha gia' prenotato, `filter[search]` (almeno due lettere) | Vedere le prenotazioni |
| GET | `overview` | I contatori in cima all'elenco del pannello | Vedere le prenotazioni |
| GET | `slots` | Orari liberi: `filter[service]`, `filter[from]`, `filter[to]` obbligatori, `filter[operator]` e `filter[way]` facoltativi | Vedere le prenotazioni |

**Elenco.** Filtri: `filter[from]`, `filter[to]` (AAAA-MM-GG), `filter[operator]`, `filter[service]`, `filter[place]`, `filter[status]`, `filter[origin]`, `filter[payment]` (piu' valori separati da virgola), `filter[search]`, `filter[updated]` (cambiate da quel momento, UTC: `2027-01-10` o `2027-01-10T08:30:00Z`). `filter[status]=attention` da' quelle che qualcuno deve guardare; il motivo e' nel campo `attention`. Ordine: `list[ordering]` fra `date`, `created`, `id`, `name`, `status` e `list[direction]` fra `asc` e `desc`. Pagine: `page[limit]` (50 di base, 200 al massimo) e `page[offset]`; nella risposta `meta` ha `total` e `total-pages`, `links` ha la pagina prima e quella dopo.

**Modifica.** In una richiesta va uno solo di questi gruppi:

- spostare: `date`, `time`, `operator`. Vale la regola della pagina pubblica: se l'orario non e' libero la risposta e' 409;
- cambiare stato: `status` fra `pending`, `confirmed`, `completed`, `no-show`, `cancelled`;
- correggere: `name`, `email`, `phone`, `guest_email`, `notes`, `internal_notes`, e `resend: true` per mandare di nuovo la conferma (al massimo tre invii in 24 ore per prenotazione, contando anche `status: confirmed` con `notify: true`; poi 429 e non si salva niente).

`notify: true` avvisa il cliente; vale solo `true` o `false`, ogni altro valore (`"false"`, `0`) da' 400. **`cancelled` avvisa il cliente**, come nel pannello, salvo `notify: false`: allora non parte niente (nemmeno da Google Calendar) e il registro delle azioni riporta la scelta. Dopo un annullo `meta.refund` e' vero se c'e' un pagamento da restituire a mano. Con `personal=0` nome, email, telefono e note non vengono mandati. Non c'e' nessuna eliminazione di prenotazioni.

```
curl -g -H "Authorization: Bearer $TOKEN" \
  "https://esempio.it/api/index.php/v1/webgbooking/bookings?filter[from]=2027-01-10&filter[status]=confirmed&page[limit]=20"

curl -X PATCH -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"date":"2027-01-12","time":"10:30","operator":2,"notify":true}' \
  "https://esempio.it/api/index.php/v1/webgbooking/bookings/120"
```

## Struttura

| Metodo | Indirizzo | Cosa fa | Permesso |
|---|---|---|---|
| GET | `services`, `operators`, `places` | Elenchi essenziali, per chi prenota | Vedere le prenotazioni |
| GET | `services/<id>` | Un servizio, con tutti i campi del modulo | Aprire i tipi di evento nel pannello |
| POST | `services` | Nuovo servizio (basta `title`) | Creare |
| PATCH | `services/<id>` | Cambia solo i campi mandati | Modificare; per `enabled` Modificare lo stato |
| DELETE | `services/<id>` | Elimina | Eliminare |

Campi di un servizio: `title`, `slug`, `description`, `enabled`, `listed`, `duration`, `buffer_before`, `buffer_after`, `location`, `avail_start`, `avail_end`, `avail_days`, `avail_notice`, `avail_window`, `inperson`, `inperson_places`, `price`, `currency`, `price_label`, `custom_fields`, `staff_to`, `redirect_url`, `confirm_manual`, `allow_guest`, `show_newsletter`, `ordering`. Le regole sono quelle del modulo.

### Con un pacchetto installato

Un pacchetto risponde sotto `packs/<pacchetto>/`. Senza il pacchetto quegli indirizzi non esistono (404); con la licenza non valida si legge e non si scrive (403). Con WebG Booking Studio:

| Metodo | Indirizzo | Cosa fa | Permesso |
|---|---|---|---|
| GET, POST | `packs/studio/operators` | Elenco completo, nuovo operatore | Modificare la struttura |
| GET, PATCH | `packs/studio/operators/<id>` | Scheda: `title`, `email`, `phone`, `color`, `bio`, `image`, `agenda_mail`, `place_id`, `enabled` | Modificare la struttura |
| GET, PATCH | `packs/studio/operators/<id>/schedule` | Orari della settimana: `own` e `hours`. `hours` e' la settimana intera, non un'aggiunta | Modificare gli orari, su quell'operatore |
| GET, PATCH | `packs/studio/operators/<id>/services` | Servizi che svolge, con durata e prezzo suoi; si mandano solo quelli da cambiare | Leggere: Modificare gli orari. Cambiare: anche Modificare la struttura |
| GET, POST | `packs/studio/places` | Sedi | Modificare la struttura |
| GET, PATCH | `packs/studio/places/<id>` | Sede: `title`, `address`, `phone`, `email`, `enabled`, `hours` (`null` = orari del sito) | Modificare la struttura |
| GET, POST | `packs/studio/exceptions` | Giorni speciali da ieri in avanti; `filter[show]=all`, `filter[operator]`, `filter[place]` | Modificare gli orari; sito e sedi solo a chi li gestisce per tutti |
| GET, PATCH, DELETE | `packs/studio/exceptions/<id>` | Un giorno speciale | come sopra |

Con WebG Booking Clinica, che richiede Studio:

| Metodo | Indirizzo | Cosa fa | Permesso |
|---|---|---|---|
| GET | `packs/clinica/rooms` | Stanze e apparecchi: sono i numeri da usare in `room_id` (solo `kind: room`) | Modificare la struttura |
| GET | `packs/clinica/rooms/<id>` | `title`, `kind` (`room` o `device`), `group`, `place_id`, `capacity`, `enabled`, `hours` (`null` = sempre) | Modificare la struttura |

Le chiusure di una stanza non sono fra i giorni speciali di Studio.

I giorni della settimana vanno da 0 (domenica) a 6. Operatori e sedi non si eliminano, si spengono con `enabled: false`. In una fascia degli orari e in un'apertura in piu' di un operatore `room_id` e' la stanza (`null` = nessuna): se la stanza appartiene a una sede, la fascia e' in quella sede (`place_id` negli orari, `only_place` nelle aperture in piu'); una sede diversa e' un errore. Se stanza o sede non prendono prenotazioni in quelle ore, la risposta lo dice in `meta.warnings`. I calendari Google e l'indirizzo iCal di un operatore non sono mai nelle risposte.

```
curl -X PATCH -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"own":true,"hours":[{"weekday":1,"start":"09:00","end":"13:00","place_id":1},{"weekday":3,"start":"14:00","end":"18:00"}]}' \
  "https://esempio.it/api/index.php/v1/webgbooking/packs/studio/operators/2/schedule"

curl -X POST -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"scope":"operator","operator_id":2,"date_from":"2027-08-09","date_to":"2027-08-20","kind":"closed","note":"Ferie"}' \
  "https://esempio.it/api/index.php/v1/webgbooking/packs/studio/exceptions"
```

## Analisi

| Metodo | Indirizzo | Cosa fa | Permesso |
|---|---|---|---|
| GET | `report` | Numeri del periodo | Vedere le prenotazioni |

`filter[from]` e `filter[to]` sono obbligatori (tre anni al massimo). `filter[by]`: `month` (di base), `day`, `weekday` (0 = domenica), `hour`, `service`, `operator`, `place`, `status`, `origin`, `way`. Si restringe con `filter[service]`, `filter[operator]`, `filter[place]`, `filter[status]`, `filter[origin]`. Ogni riga ha il totale, il numero per stato, i minuti, gli incassi per valuta (`paid`), `absence_rate` (assenti sugli appuntamenti con esito noto) e `cancel_rate` (annullate sul totale), da 0 a 1.

```
curl -g -H "Authorization: Bearer $TOKEN" \
  "https://esempio.it/api/index.php/v1/webgbooking/report?filter[from]=2027-01-01&filter[to]=2027-03-31&filter[by]=operator"
```

## Monitoraggio

| Metodo | Indirizzo | Cosa fa | Permesso |
|---|---|---|---|
| GET | `status` | Versione, motore, attivita' pianificata, promemoria, code, Google, pagamenti, pacchetti e licenze | Configurare il componente |
| POST | `status/retry` | Rimanda adesso quello che e' in attesa (email, calendario, webhook, foglio), come fa l'attivita' pianificata | Configurare il componente |
| GET | `activity` | Il registro delle azioni di Joomla, solo le righe di WebG Booking: `filter[range]` (`today`, `past_week`, `past_1month`, `past_3month`, `past_6month`, `past_year`), `filter[user]`, pagine | Super utente, come la pagina di Joomla |

`status` ha `ok` e `problems`, l'elenco di cio' che va guardato: `engine_off`, `task_off`, `task_late`, `task_failed`, `effects_failed`, `sheet_failed`, `google_expired`, `google_no_answer`, `payments_key`, `payments_no_hook`, `pack_off`. Un controllo esterno puo' limitarsi a leggere `ok`. Nessuna chiave, nessun account e nessun indirizzo compaiono nella risposta.

## Risposte

| Codice | Quando |
|---|---|
| 400 | Un dato manca, non e' valido o non esiste con quel nome |
| 401 | Token assente o sbagliato |
| 403 | Il permesso non c'e', oppure la licenza del pacchetto non e' valida |
| 404 | Non esiste, oppure e' una prenotazione che l'utente non puo' vedere |
| 409 | L'orario non e' libero, un altro invio e' in corso, oppure la prenotazione non e' in uno stato che lo permette |
| 503 | Il motore delle prenotazioni e' spento |

Quello che si scrive dalle API finisce nel registro delle azioni di Joomla con "tramite API" e il nome dell'utente, mai con i dati di chi ha prenotato. I testi delle risposte sono testo semplice: chi li mostra in una pagina deve fare l'escape.
