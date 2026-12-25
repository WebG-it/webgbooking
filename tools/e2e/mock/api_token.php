<?php
/**
 * Test kit only: turns on the API token of a user of the throwaway site and prints it, as the profile page of Joomla would show it.
 *   php api_token.php <user id>
 */
const _JEXEC = 1;
define('JPATH_BASE', '/var/www/html');
require_once JPATH_BASE . '/includes/defines.php';
require_once JPATH_BASE . '/includes/framework.php';

$c  = \Joomla\CMS\Factory::getContainer();
$db = $c->get(\Joomla\Database\DatabaseInterface::class);
$id = (int) ($argv[1] ?? 0);
$seed = random_bytes(32);
$db->setQuery("DELETE FROM #__user_profiles WHERE user_id=$id AND profile_key LIKE 'joomlatoken.%'")->execute();
$db->setQuery("INSERT INTO #__user_profiles (user_id,profile_key,profile_value,ordering) VALUES ($id,'joomlatoken.token'," . $db->quote(base64_encode($seed)) . ",1),($id,'joomlatoken.enabled','1',2)")->execute();
echo base64_encode('sha256:' . $id . ':' . hash_hmac('sha256', $seed, (string) $c->get('config')->get('secret')));
