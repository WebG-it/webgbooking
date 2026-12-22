# JED Checker report: WebG Booking 0.38.0

Checker: joomla-extensions/jedchecker develop, commit 3feba61 (14 rules). Joomla 6.2.2, PHP 8.4.29. Package: pkg_webgbooking-0.38.0.zip.

**0 errors, 8 warnings, 23 compatibility notes, 0 rule exceptions.**

- compatibility [Framework] /packages/com_webgbooking/admin/src/Controller/EmailController.php:39 deprecated in Joomla! %s:            if (strtoupper($this-&gt;input-&gt;getMethod()) !== 'POST' || !Session::checkToken('post')) {Instead, use: ->getInput()->
- compatibility [Framework] /packages/com_webgbooking/admin/src/Controller/EmailController.php:63 deprecated in Joomla! %s:        $raw = (array) $this-&gt;input-&gt;post-&gt;get('jform', [], 'raw');Instead, use: ->getInput()->
- compatibility [Framework] /packages/com_webgbooking/admin/src/Controller/PackController.php:72 deprecated in Joomla! %s:        $pack  = (string) $this-&gt;input-&gt;get('pack', '', 'string');Instead, use: ->getInput()->
- compatibility [Framework] /packages/com_webgbooking/admin/src/Controller/PackController.php:102 deprecated in Joomla! %s:            if (strtoupper($this-&gt;input-&gt;getMethod()) !== 'POST') {Instead, use: ->getInput()->
- compatibility [Framework] /packages/com_webgbooking/admin/src/Controller/PackController.php:114 deprecated in Joomla! %s:        $pack = (string) $this-&gt;input-&gt;get('pack', '', 'string');Instead, use: ->getInput()->
- compatibility [Framework] /packages/com_webgbooking/admin/src/Controller/PackController.php:115 deprecated in Joomla! %s:        $view = (string) $this-&gt;input-&gt;get('view', '', 'string');Instead, use: ->getInput()->
- compatibility [Framework] /packages/com_webgbooking/admin/src/Model/GoogleModel.php:227 deprecated in Joomla! %s:        $resp = (new HttpFactory())-&gt;getHttp()-&gt;get(Instead, use: Joomla\Http\
- compatibility [Framework] /packages/com_webgbooking/admin/src/Model/GoogleModel.php:253 deprecated in Joomla! %s:        $resp = (new HttpFactory())-&gt;getHttp()-&gt;post(Instead, use: Joomla\Http\
- compatibility [Framework] /packages/com_webgbooking/admin/src/Model/GoogleModel.php:282 deprecated in Joomla! %s:        $resp = (new HttpFactory())-&gt;getHttp()-&gt;get(Instead, use: Joomla\Http\
- compatibility [Framework] /packages/com_webgbooking/admin/src/View/Email/HtmlView.php:31 deprecated in Joomla! %s:        $key    = preg_replace('/[^a-z_]/', '', (string) $app-&gt;input-&gt;getString('key', ''));Instead, use: ->getInput()->
- compatibility [Framework] /packages/com_webgbooking/admin/src/View/Email/HtmlView.php:32 deprecated in Joomla! %s:        $tag    = preg_replace('/[^A-Za-z-]/', '', (string) $app-&gt;input-&gt;getString('lang', ''));Instead, use: ->getInput()->
- compatibility [Framework] /packages/com_webgbooking/admin/src/View/Emails/HtmlView.php:35 deprecated in Joomla! %s:        $want            = preg_replace('/[^A-Za-z-]/', '', (string) $app-&gt;input-&gt;getString('lang', ''));Instead, use: ->getInput()->
- compatibility [Framework] /packages/com_webgbooking/site/src/Dispatcher/Dispatcher.php:30 deprecated in Joomla! %s:                $engine-&gt;renderDirectPage((string) $this-&gt;input-&gt;getString('event', ''));Instead, use: ->getInput()->
- compatibility [Framework] /packages/plg_system_webgbooking/src/Extension/Webgbooking.php:1493 deprecated in Joomla! %s:            $http    = (new HttpFactory())-&gt;getHttp();Instead, use: Joomla\Http\
- compatibility [Framework] /packages/plg_system_webgbooking/src/Extension/Webgbooking.php:3091 deprecated in Joomla! %s:        return (new HttpFactory())-&gt;getHttp([Instead, use: Joomla\Http\
- compatibility [Framework] /packages/plg_system_webgbooking/src/Extension/Webgbooking.php:3360 deprecated in Joomla! %s:        $http = (new HttpFactory())-&gt;getHttp();Instead, use: Joomla\Http\
- compatibility [Framework] /packages/plg_system_webgbooking/src/Extension/Webgbooking.php:3515 deprecated in Joomla! %s:            $http = (new HttpFactory())-&gt;getHttp();Instead, use: Joomla\Http\
- compatibility [Framework] /packages/plg_system_webgbooking/src/Extension/Webgbooking.php:5528 deprecated in Joomla! %s:            $resp = (new HttpFactory())-&gt;getHttp()-&gt;post(Instead, use: Joomla\Http\
- compatibility [Framework] /packages/plg_system_webgbooking/src/Extension/Webgbooking.php:5607 deprecated in Joomla! %s:        $resp = (new HttpFactory())-&gt;getHttp()-&gt;post(Instead, use: Joomla\Http\
- compatibility [Framework] /packages/plg_system_webgbooking/src/Extension/Webgbooking.php:5764 deprecated in Joomla! %s:            $http = (new HttpFactory())-&gt;getHttp();Instead, use: Joomla\Http\
- compatibility [Framework] /packages/plg_system_webgbooking/src/Extension/Webgbooking.php:6489 deprecated in Joomla! %s:            $resp = (new HttpFactory())-&gt;getHttp()-&gt;post(Instead, use: Joomla\Http\
- compatibility [Framework] /packages/plg_system_webgbooking/src/Extension/Webgbooking.php:6842 deprecated in Joomla! %s:            $resp = (new HttpFactory())-&gt;getHttp()-&gt;delete(Instead, use: Joomla\Http\
- compatibility [Framework] /packages/plg_system_webgbooking/src/Extension/Webgbooking.php:7053 deprecated in Joomla! %s:            (new HttpFactory())-&gt;getHttp()-&gt;patch(Instead, use: Joomla\Http\
- warning [encoding] /packages/com_webgbooking/admin/src/Model/GoogleModel.php:304 You've used encoding in this file. This is not an error, but a JED editor will have to review this file.
- warning [encoding] /packages/plg_system_webgbooking/src/Booking/SecretBox.php:38 You've used encoding in this file. This is not an error, but a JED editor will have to review this file.
- warning [encoding] /packages/plg_system_webgbooking/src/Extension/Webgbooking.php:2820 You've used encoding in this file. This is not an error, but a JED editor will have to review this file.
- warning [encoding] /packages/plg_system_webgbooking/src/Extension/Webgbooking.php:2825 You've used encoding in this file. This is not an error, but a JED editor will have to review this file.
- warning [Jamss] /packages/com_webgbooking/admin/tmpl/email/default.php:108 ? COM_JEDCHECKER_ERROR_JAMSS_PATTERN#18 - IFRAME element
- warning [Jamss] /packages/plg_system_webgbooking/src/Booking/FooterText.php:92 ? COM_JEDCHECKER_ERROR_JAMSS_PATTERN#21 - At least two characters in hexadecimal or octal notation
- warning [Jamss] /packages/plg_system_webgbooking/src/Extension/Webgbooking.php:5626 ? COM_JEDCHECKER_ERROR_JAMSS_PATTERN#21 - At least two characters in hexadecimal or octal notation
- warning [Jamss] /packages/plg_system_webgbooking/yootheme/elements/booking/templates/template.php:82 String found$GLOBALS
