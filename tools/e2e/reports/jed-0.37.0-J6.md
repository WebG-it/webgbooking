# JED Checker report: WebG Booking 0.37.0

Checker: joomla-extensions/jedchecker develop, commit 3feba61 (14 rules). Joomla 6.2.2, PHP 8.4.28. Package: pkg_webgbooking-0.37.0.zip.

**0 errors, 8 warnings, 18 compatibility notes, 0 rule exceptions.**

- compatibility [Framework] /packages/com_webgbooking/admin/src/Controller/EmailController.php:52 deprecated in Joomla! %s:        $raw = (array) $this-&gt;input-&gt;post-&gt;get('jform', [], 'raw');Instead, use: ->getInput()->
- compatibility [Framework] /packages/com_webgbooking/admin/src/Model/GoogleModel.php:227 deprecated in Joomla! %s:        $resp = (new HttpFactory())-&gt;getHttp()-&gt;get(Instead, use: Joomla\Http\
- compatibility [Framework] /packages/com_webgbooking/admin/src/Model/GoogleModel.php:253 deprecated in Joomla! %s:        $resp = (new HttpFactory())-&gt;getHttp()-&gt;post(Instead, use: Joomla\Http\
- compatibility [Framework] /packages/com_webgbooking/admin/src/Model/GoogleModel.php:282 deprecated in Joomla! %s:        $resp = (new HttpFactory())-&gt;getHttp()-&gt;get(Instead, use: Joomla\Http\
- compatibility [Framework] /packages/com_webgbooking/admin/src/View/Email/HtmlView.php:31 deprecated in Joomla! %s:        $key    = preg_replace('/[^a-z_]/', '', (string) $app-&gt;input-&gt;getString('key', ''));Instead, use: ->getInput()->
- compatibility [Framework] /packages/com_webgbooking/admin/src/View/Email/HtmlView.php:32 deprecated in Joomla! %s:        $tag    = preg_replace('/[^A-Za-z-]/', '', (string) $app-&gt;input-&gt;getString('lang', ''));Instead, use: ->getInput()->
- compatibility [Framework] /packages/com_webgbooking/admin/src/View/Emails/HtmlView.php:35 deprecated in Joomla! %s:        $want            = preg_replace('/[^A-Za-z-]/', '', (string) $app-&gt;input-&gt;getString('lang', ''));Instead, use: ->getInput()->
- compatibility [Framework] /packages/com_webgbooking/site/src/Dispatcher/Dispatcher.php:30 deprecated in Joomla! %s:                $engine-&gt;renderDirectPage((string) $this-&gt;input-&gt;getString('event', ''));Instead, use: ->getInput()->
- compatibility [Framework] /packages/plg_system_webgbooking/src/Extension/Webgbooking.php:1422 deprecated in Joomla! %s:            $http    = (new HttpFactory())-&gt;getHttp();Instead, use: Joomla\Http\
- compatibility [Framework] /packages/plg_system_webgbooking/src/Extension/Webgbooking.php:3020 deprecated in Joomla! %s:        return (new HttpFactory())-&gt;getHttp([Instead, use: Joomla\Http\
- compatibility [Framework] /packages/plg_system_webgbooking/src/Extension/Webgbooking.php:3289 deprecated in Joomla! %s:        $http = (new HttpFactory())-&gt;getHttp();Instead, use: Joomla\Http\
- compatibility [Framework] /packages/plg_system_webgbooking/src/Extension/Webgbooking.php:3444 deprecated in Joomla! %s:            $http = (new HttpFactory())-&gt;getHttp();Instead, use: Joomla\Http\
- compatibility [Framework] /packages/plg_system_webgbooking/src/Extension/Webgbooking.php:5457 deprecated in Joomla! %s:            $resp = (new HttpFactory())-&gt;getHttp()-&gt;post(Instead, use: Joomla\Http\
- compatibility [Framework] /packages/plg_system_webgbooking/src/Extension/Webgbooking.php:5536 deprecated in Joomla! %s:        $resp = (new HttpFactory())-&gt;getHttp()-&gt;post(Instead, use: Joomla\Http\
- compatibility [Framework] /packages/plg_system_webgbooking/src/Extension/Webgbooking.php:5693 deprecated in Joomla! %s:            $http = (new HttpFactory())-&gt;getHttp();Instead, use: Joomla\Http\
- compatibility [Framework] /packages/plg_system_webgbooking/src/Extension/Webgbooking.php:6256 deprecated in Joomla! %s:            $resp = (new HttpFactory())-&gt;getHttp()-&gt;post(Instead, use: Joomla\Http\
- compatibility [Framework] /packages/plg_system_webgbooking/src/Extension/Webgbooking.php:6602 deprecated in Joomla! %s:            $resp = (new HttpFactory())-&gt;getHttp()-&gt;delete(Instead, use: Joomla\Http\
- compatibility [Framework] /packages/plg_system_webgbooking/src/Extension/Webgbooking.php:6813 deprecated in Joomla! %s:            (new HttpFactory())-&gt;getHttp()-&gt;patch(Instead, use: Joomla\Http\
- warning [encoding] /packages/com_webgbooking/admin/src/Model/GoogleModel.php:304 You've used encoding in this file. This is not an error, but a JED editor will have to review this file.
- warning [encoding] /packages/plg_system_webgbooking/src/Booking/SecretBox.php:38 You've used encoding in this file. This is not an error, but a JED editor will have to review this file.
- warning [encoding] /packages/plg_system_webgbooking/src/Extension/Webgbooking.php:2749 You've used encoding in this file. This is not an error, but a JED editor will have to review this file.
- warning [encoding] /packages/plg_system_webgbooking/src/Extension/Webgbooking.php:2754 You've used encoding in this file. This is not an error, but a JED editor will have to review this file.
- warning [Jamss] /packages/com_webgbooking/admin/tmpl/email/default.php:108 ? COM_JEDCHECKER_ERROR_JAMSS_PATTERN#18 - IFRAME element
- warning [Jamss] /packages/plg_system_webgbooking/src/Booking/FooterText.php:92 ? COM_JEDCHECKER_ERROR_JAMSS_PATTERN#21 - At least two characters in hexadecimal or octal notation
- warning [Jamss] /packages/plg_system_webgbooking/src/Extension/Webgbooking.php:5555 ? COM_JEDCHECKER_ERROR_JAMSS_PATTERN#21 - At least two characters in hexadecimal or octal notation
- warning [Jamss] /packages/plg_system_webgbooking/yootheme/elements/booking/templates/template.php:73 String found$GLOBALS
