# JED Checker report: WebG Booking 0.36.4

Checker: joomla-extensions/jedchecker develop, commit aa65fb9 (14 rules). Joomla 5.4.12, PHP 8.3.37. Package: pkg_webgbooking-0.36.4.zip.

**0 errors, 20 warnings, 18 compatibility notes, 0 rule exceptions.**

- compatibility [Framework] /packages/com_webgbooking/admin/src/Controller/EmailController.php:52 deprecated in Joomla! %s:        $raw = (array) $this-&gt;input-&gt;post-&gt;get('jform', [], 'raw');Instead, use: ->getInput()->
- compatibility [Framework] /packages/com_webgbooking/admin/src/Model/GoogleModel.php:227 deprecated in Joomla! %s:        $resp = (new HttpFactory())-&gt;getHttp()-&gt;get(Instead, use: Joomla\Http\
- compatibility [Framework] /packages/com_webgbooking/admin/src/Model/GoogleModel.php:253 deprecated in Joomla! %s:        $resp = (new HttpFactory())-&gt;getHttp()-&gt;post(Instead, use: Joomla\Http\
- compatibility [Framework] /packages/com_webgbooking/admin/src/Model/GoogleModel.php:282 deprecated in Joomla! %s:        $resp = (new HttpFactory())-&gt;getHttp()-&gt;get(Instead, use: Joomla\Http\
- compatibility [Framework] /packages/com_webgbooking/admin/src/View/Email/HtmlView.php:31 deprecated in Joomla! %s:        $key    = preg_replace('/[^a-z_]/', '', (string) $app-&gt;input-&gt;getString('key', ''));Instead, use: ->getInput()->
- compatibility [Framework] /packages/com_webgbooking/admin/src/View/Email/HtmlView.php:32 deprecated in Joomla! %s:        $tag    = preg_replace('/[^A-Za-z-]/', '', (string) $app-&gt;input-&gt;getString('lang', ''));Instead, use: ->getInput()->
- compatibility [Framework] /packages/com_webgbooking/admin/src/View/Emails/HtmlView.php:35 deprecated in Joomla! %s:        $want            = preg_replace('/[^A-Za-z-]/', '', (string) $app-&gt;input-&gt;getString('lang', ''));Instead, use: ->getInput()->
- compatibility [Framework] /packages/com_webgbooking/site/src/Dispatcher/Dispatcher.php:30 deprecated in Joomla! %s:                $engine-&gt;renderDirectPage((string) $this-&gt;input-&gt;getString('event', ''));Instead, use: ->getInput()->
- compatibility [Framework] /packages/plg_system_webgbooking/src/Extension/Webgbooking.php:1257 deprecated in Joomla! %s:            $http    = (new HttpFactory())-&gt;getHttp();Instead, use: Joomla\Http\
- compatibility [Framework] /packages/plg_system_webgbooking/src/Extension/Webgbooking.php:2851 deprecated in Joomla! %s:        return (new HttpFactory())-&gt;getHttp([Instead, use: Joomla\Http\
- compatibility [Framework] /packages/plg_system_webgbooking/src/Extension/Webgbooking.php:3120 deprecated in Joomla! %s:        $http = (new HttpFactory())-&gt;getHttp();Instead, use: Joomla\Http\
- compatibility [Framework] /packages/plg_system_webgbooking/src/Extension/Webgbooking.php:3275 deprecated in Joomla! %s:            $http = (new HttpFactory())-&gt;getHttp();Instead, use: Joomla\Http\
- compatibility [Framework] /packages/plg_system_webgbooking/src/Extension/Webgbooking.php:5288 deprecated in Joomla! %s:            $resp = (new HttpFactory())-&gt;getHttp()-&gt;post(Instead, use: Joomla\Http\
- compatibility [Framework] /packages/plg_system_webgbooking/src/Extension/Webgbooking.php:5367 deprecated in Joomla! %s:        $resp = (new HttpFactory())-&gt;getHttp()-&gt;post(Instead, use: Joomla\Http\
- compatibility [Framework] /packages/plg_system_webgbooking/src/Extension/Webgbooking.php:5524 deprecated in Joomla! %s:            $http = (new HttpFactory())-&gt;getHttp();Instead, use: Joomla\Http\
- compatibility [Framework] /packages/plg_system_webgbooking/src/Extension/Webgbooking.php:5860 deprecated in Joomla! %s:            $resp = (new HttpFactory())-&gt;getHttp()-&gt;post(Instead, use: Joomla\Http\
- compatibility [Framework] /packages/plg_system_webgbooking/src/Extension/Webgbooking.php:6204 deprecated in Joomla! %s:            $resp = (new HttpFactory())-&gt;getHttp()-&gt;delete(Instead, use: Joomla\Http\
- compatibility [Framework] /packages/plg_system_webgbooking/src/Extension/Webgbooking.php:6410 deprecated in Joomla! %s:            (new HttpFactory())-&gt;getHttp()-&gt;patch(Instead, use: Joomla\Http\
- warning [PHP] /packages/plg_system_webgbooking/src/Extension/Webgbooking.php:1943 Deprecated in PHP %s:                $SID = (string) ($row-&gt;stripe_session_id ?? '');
- warning [PHP] /packages/plg_system_webgbooking/src/Extension/Webgbooking.php:1944 Deprecated in PHP %s:                if ($SID !== '' &amp;&amp; $sk !== '') {
- warning [PHP] /packages/plg_system_webgbooking/src/Extension/Webgbooking.php:1945 Deprecated in PHP %s:                    $s = $this-&gt;stripeRetrieveSession($SID, $sk);
- warning [PHP] /packages/plg_system_webgbooking/src/Extension/Webgbooking.php:1950 Deprecated in PHP %s:                    $this-&gt;stripeExpireSession($SID, $sk);
- warning [PHP] /packages/plg_system_webgbooking/src/Extension/Webgbooking.php:2140 Deprecated in PHP %s:            $SID = (string) ($row-&gt;stripe_session_id ?? '');
- warning [PHP] /packages/plg_system_webgbooking/src/Extension/Webgbooking.php:2141 Deprecated in PHP %s:            $s   = $SID !== '' ? $this-&gt;stripeRetrieveSession($SID, $sk) : null;
- warning [PHP] /packages/plg_system_webgbooking/src/Extension/Webgbooking.php:2145 Deprecated in PHP %s:                $this-&gt;payReturn($token, $SID);
- warning [PHP] /packages/plg_system_webgbooking/src/Extension/Webgbooking.php:2148 Deprecated in PHP %s:            if ($SID !== '') {
- warning [PHP] /packages/plg_system_webgbooking/src/Extension/Webgbooking.php:2149 Deprecated in PHP %s:                $this-&gt;stripeExpireSession($SID, $sk);
- warning [PHP] /script.php:71 Deprecated in PHP %s:            foreach ($siteIds as $SID) {
- warning [PHP] /script.php:72 Deprecated in PHP %s:                $db-&gt;setQuery($db-&gt;getQuery(true)-&gt;delete($db-&gt;quoteName('#__update_sites'))-&gt;where($db-&gt;quoteName('update_site_id') . ' = ' . (int) $SID))-&gt;execute();
- warning [PHP] /script.php:73 Deprecated in PHP %s:                $db-&gt;setQuery($db-&gt;getQuery(true)-&gt;delete($db-&gt;quoteName('#__update_sites_extensions'))-&gt;where($db-&gt;quoteName('update_site_id') . ' = ' . (int) $SID))-&gt;execute();
- warning [encoding] /packages/com_webgbooking/admin/src/Model/GoogleModel.php:304 You've used encoding in this file. This is not an error, but a JED editor will have to review this file.
- warning [encoding] /packages/plg_system_webgbooking/src/Booking/SecretBox.php:38 You've used encoding in this file. This is not an error, but a JED editor will have to review this file.
- warning [encoding] /packages/plg_system_webgbooking/src/Extension/Webgbooking.php:2580 You've used encoding in this file. This is not an error, but a JED editor will have to review this file.
- warning [encoding] /packages/plg_system_webgbooking/src/Extension/Webgbooking.php:2585 You've used encoding in this file. This is not an error, but a JED editor will have to review this file.
- warning [Jamss] /packages/com_webgbooking/admin/tmpl/email/default.php:108 ? COM_JEDCHECKER_ERROR_JAMSS_PATTERN#18 - IFRAME element
- warning [Jamss] /packages/plg_system_webgbooking/src/Booking/FooterText.php:92 ? COM_JEDCHECKER_ERROR_JAMSS_PATTERN#21 - At least two characters in hexadecimal or octal notation
- warning [Jamss] /packages/plg_system_webgbooking/src/Extension/Webgbooking.php:5386 ? COM_JEDCHECKER_ERROR_JAMSS_PATTERN#21 - At least two characters in hexadecimal or octal notation
- warning [Jamss] /packages/plg_system_webgbooking/yootheme/elements/booking/templates/template.php:73 String found$GLOBALS
