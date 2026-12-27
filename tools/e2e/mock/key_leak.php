<?php
// key_leak.php <file> : does the file hold the key of this throwaway Joomla? Prints only "yes" or "no" (t_v400_gwrite.py). Never the key.
require '/var/www/html/configuration.php';
$key  = (string) (new JConfig())->secret;
$text = (string) @file_get_contents($argv[1] ?? '');
echo strlen($key) < 8 || $text === '' ? 'unreadable' : (str_contains($text, $key) ? 'yes' : 'no'), "\n";
