<?php

/**
 * @package     com_webgbooking
 * @copyright   (C) 2026 Marco Galassi / WebG
 * @license     GNU General Public License version 2 or later
 */

namespace WebG\Component\Webgbooking\Administrator\Controller;

\defined('_JEXEC') or die;

use Joomla\CMS\Access\Exception\NotAllowed;
use Joomla\CMS\Factory;
use Joomla\CMS\Language\Text;
use Joomla\CMS\MVC\Controller\BaseController;
use Joomla\Database\DatabaseInterface;

class GoogleController extends BaseController
{
    /** Google integration is a global, account-level setting: restrict to component admins. */
    private function requireAdmin(): void
    {
        if (!Factory::getApplication()->getIdentity()->authorise('core.admin', 'com_webgbooking')) {
            throw new NotAllowed(Text::_('JERROR_ALERTNOAUTHOR'), 403);
        }
    }

    public function disconnect()
    {
        $this->checkToken();
        $this->requireAdmin();

        try {
            $db = Factory::getContainer()->get(DatabaseInterface::class);
            $db->setQuery('DELETE FROM ' . $db->quoteName('#__webgbooking_google'))->execute();
            $this->setMessage(Text::_('COM_WEBGBOOKING_GOOGLE_DISCONNECTED'));
        } catch (\Throwable $e) {
            $this->setMessage($e->getMessage(), 'error');
        }

        $this->setRedirect('index.php?option=com_webgbooking&view=google');
    }

    /** "This is the real site", said on what looked like a copy of it. */
    public function thissite()
    {
        $this->checkToken();
        $this->requireAdmin();
        try {
            $this->getModel('Google')->confirmSite();
            $this->setMessage(Text::_('COM_WEBGBOOKING_GOOGLE_COPY_DONE'));
        } catch (\Throwable $e) {
            $this->setMessage(Text::_('COM_WEBGBOOKING_ICAL_ERR_SAVE'), 'error');
        }
        $this->setRedirect('index.php?option=com_webgbooking&view=google');
    }

    /** The words for what went wrong with a calendar link. */
    public static function feedError(string $code): string
    {
        $known = ['empty', 'nolink', 'gpage', 'twice', 'many', 'nothttps', 'nohost', 'blocked', 'refused', 'notical', 'toobig', 'nocurl', 'key', 'noengine', 'gone'];

        return Text::_('COM_WEBGBOOKING_ICAL_ERR_' . strtoupper(\in_array($code, $known, true) ? $code : 'down'));
    }

    /** Connect a calendar with its link. The link is a key: it is never repeated in a message. */
    public function addfeed()
    {
        $this->checkToken();
        $this->requireAdmin();
        $in = Factory::getApplication()->getInput()->post;
        try {
            $r = $this->getModel('Google')->connectFeed($in->get('ical_url', '', 'raw'), $in->getInt('ical_operator'), $in->getString('ical_title', ''));
            $r['ok']
                ? $this->setMessage(Text::sprintf('COM_WEBGBOOKING_ICAL_ADDED', htmlspecialchars($r['title'], ENT_QUOTES, 'UTF-8')))
                : $this->setMessage(self::feedError($r['code']), 'error');
        } catch (\Throwable $e) {
            $this->setMessage(Text::_('COM_WEBGBOOKING_ICAL_ERR_SAVE'), 'error');
        }
        $this->setRedirect('index.php?option=com_webgbooking&view=google');
    }

    public function readfeed()
    {
        $this->checkToken();
        $this->requireAdmin();
        try {
            $code = $this->getModel('Google')->readFeed(Factory::getApplication()->getInput()->post->getInt('id'));
            $code === '' ? $this->setMessage(Text::_('COM_WEBGBOOKING_ICAL_READ')) : $this->setMessage(self::feedError($code), 'error');
        } catch (\Throwable $e) {
            $this->setMessage(Text::_('COM_WEBGBOOKING_ICAL_ERR_DOWN'), 'error');
        }
        $this->setRedirect('index.php?option=com_webgbooking&view=google');
    }

    public function removefeed()
    {
        $this->checkToken();
        $this->requireAdmin();
        try {
            $ok = $this->getModel('Google')->removeFeed(Factory::getApplication()->getInput()->post->getInt('id'));
            $this->setMessage(Text::_($ok ? 'COM_WEBGBOOKING_ICAL_REMOVED' : 'COM_WEBGBOOKING_ICAL_ERR_GONE'), $ok ? 'message' : 'warning');
        } catch (\Throwable $e) {
            $this->setMessage(Text::_('COM_WEBGBOOKING_ICAL_ERR_SAVE'), 'error');
        }
        $this->setRedirect('index.php?option=com_webgbooking&view=google');
    }

    public function savecalendars()
    {
        $this->checkToken();
        $this->requireAdmin();

        $input   = Factory::getApplication()->getInput();
        $clean   = fn($v) => preg_replace('/[^A-Za-z0-9@._#+\-]/', '', (string) $v);
        $readRaw = (array) $input->get('read', [], 'array');
        $read    = array_values(array_filter(array_map($clean, $readRaw)));
        $write   = $clean($input->getString('write', 'primary'));

        try {
            $this->getModel('Google')->saveCalendars($read, $write !== '' ? $write : 'primary');
            $this->setMessage(Text::_('COM_WEBGBOOKING_GOOGLE_CAL_SAVED'));
        } catch (\Throwable $e) {
            $this->setMessage($e->getMessage(), 'error');
        }

        $this->setRedirect('index.php?option=com_webgbooking&view=google');
    }

    public function savesheet()
    {
        $this->checkToken();
        $this->requireAdmin();

        $input  = Factory::getApplication()->getInput();
        // Only a pasted URL / ID (Sheets scope alone: no Drive picker). Empty = the copy to Sheets is off.
        $manual  = trim($input->getString('sheet_id_manual', ''));
        $sheetId = $manual !== '' ? $this->extractSheetId($manual) : '';
        $tab     = mb_substr(trim($input->getString('sheet_tab', '')), 0, 190);

        if ($manual !== '' && $sheetId === '') {
            $this->setMessage(Text::_('COM_WEBGBOOKING_GOOGLE_SHEET_BADID'), 'warning');
            $this->setRedirect('index.php?option=com_webgbooking&view=google');

            return;
        }

        try {
            $this->getModel('Google')->saveSheet($sheetId, $tab);
            $this->setMessage(Text::_($sheetId === '' ? 'COM_WEBGBOOKING_GOOGLE_SHEET_OFF' : 'COM_WEBGBOOKING_GOOGLE_SHEET_SAVED'));
            if ($sheetId !== '') {
                // the saved sheet is kept whatever Google says; the header is a second, separate message
                $h = $this->getModel('Google')->ensureSheetHeader();
                if (\in_array($h, ['written', 'inserted', 'present', 'foreign', 'error'], true)) {
                    Factory::getApplication()->enqueueMessage(Text::_('COM_WEBGBOOKING_GOOGLE_SHEET_HDR_' . strtoupper($h)), \in_array($h, ['foreign', 'error'], true) ? 'warning' : 'message');
                }
            }
        } catch (\Throwable $e) {
            $this->setMessage(Text::_('COM_WEBGBOOKING_GOOGLE_SHEET_SAVEFAIL'), 'error');
        }

        $this->setRedirect('index.php?option=com_webgbooking&view=google');
    }

    /** Accept a full spreadsheet URL or a raw ID and return the bare spreadsheet ID. */
    private function extractSheetId(string $value): string
    {
        if (preg_match('~/spreadsheets/d/([A-Za-z0-9_-]+)~', $value, $m)) {
            return $m[1];
        }
        if (preg_match('~^[A-Za-z0-9_-]{20,}$~', $value)) {
            return $value;
        }

        return '';
    }
}
