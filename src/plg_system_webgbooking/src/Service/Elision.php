<?php

/**
 * @package     WebG Booking
 * @copyright   (C) 2026 Marco Galassi / WebG
 * @license     GNU General Public License version 2 or later; see LICENSE
 */

namespace WebG\Plugin\System\Webgbooking\Service;

\defined('_JEXEC') or die;

/**
 * 0.40.1: the article in front of an Italian date. Since 0.40.0 the date is written out ("8 gennaio 2027"), so a text with
 * "del {date}" or "il {date}" read "del 8 gennaio": with 1, 8 and 11 (un, otto, undici) Italian wants "dell'8", "l'11", "all'1".
 * Only an article followed by one of those days AND an Italian month name is touched: an English text, a phone number or a
 * price never matches. It works on the texts of the product and on the ones a site wrote itself.
 */
final class Elision
{
    private const ART = ['il' => "l'", 'del' => "dell'", 'al' => "all'", 'dal' => "dall'", 'nel' => "nell'", 'sul' => "sull'"];

    private const RE = '/(?<![\p{L}\'’])(il|del|al|dal|nel|sul)\s+(1|8|11)(?=\s+(?:gennaio|febbraio|marzo|aprile|maggio|giugno|luglio|agosto|settembre|ottobre|novembre|dicembre)\b)/iu';

    public static function it(string $text): string
    {
        if ($text === '' || !preg_match('/\b(?:1|8|11)\b/', $text)) {
            return $text;
        }

        $r = preg_replace_callback(self::RE, static function (array $m): string {
            $a = self::ART[mb_strtolower($m[1])];
            // keep the capital of a sentence that starts with it: "Il 8" -> "L'8", "Del 1" -> "Dell'1"
            if (mb_substr($m[1], 0, 1) !== mb_strtolower(mb_substr($m[1], 0, 1))) {
                $a = mb_strtoupper(mb_substr($a, 0, 1)) . mb_substr($a, 1);
            }

            return $a . $m[2];
        }, $text);

        // a failure of PCRE (limits on a huge text) leaves the text as it was, never an empty email
        return \is_string($r) ? $r : $text;
    }
}
