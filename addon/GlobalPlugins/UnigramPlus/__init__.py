# -*- coding: utf-8 -*-
import globalPluginHandler
import globalVars
import addonHandler
from scriptHandler import script
import api
import gui
from gui import guiHelper, nvdaControls
from gui.settingsDialogs import SettingsPanel
import wx
import urllib.request
import urllib.parse
import json
import re
import core
import globalVars
import os
addonHandler.initTranslation()
import languageHandler
import queueHandler
# utils.security is not imported: NVDA before 2023.1 has no such module, and the
# add-on did not start there (minimum NVDA version 2021.2, fixed in 5.8.1).
import threading, time, queue, random
from appModules.cnf import conf, listLanguages
from logHandler import log
from appModules.unigram import AppModule, Typing_sound_tracking, baseDir
from ui import message

# Updates are taken from the GitHub releases of this repository over HTTPS.
# A release must have the .nvda-addon file attached; its tag is the version (e.g. "5.4.3")
# and its description is shown to the user as the list of changes.
# This fork's builds update from this fork's releases, as they have since 5.5.8.
UPDATE_REPO = "keyang556/UnigramPlus"
UPDATE_API_URL = "https://api.github.com/repos/%s/releases/latest" % UPDATE_REPO

def _alert_dialog(text, caption, icon=wx.ICON_INFORMATION):
    # NVDA 2025.1 deprecated gui.messageBox in favour of MessageDialog.
    # Older NVDA versions have no MessageDialog, so they keep the message box.
    try:
        from gui.message import DialogType, MessageDialog
        from gui.guiHelper import wxCallOnMain
    except ImportError:
        gui.messageBox(text, caption, wx.OK | icon)
        return
    # MessageDialog.alert always shows a standard dialog. Build the same OK-only
    # dialog here so that a warning keeps its icon and sound.
    dialogType = DialogType.WARNING if icon == wx.ICON_WARNING else DialogType.STANDARD
    wxCallOnMain(lambda: MessageDialog(None, text, caption, dialogType).ShowModal())

def no_updates_dialog():
    # TRANSLATORS: Title for dialog when no updates are available
    _alert_dialog(_("No updates available"), _("UnigramPlus update"))

def _http_get(url, timeout=30):
    request = urllib.request.Request(url, headers={
        "User-Agent": "UnigramPlus-updater",
        "Accept": "application/vnd.github+json",
    })
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()

# A prerelease comes before the release of the same number: alpha, beta, rc, release.
_PRERELEASE_RANKS = (("alpha", 0), ("a", 0), ("beta", 1), ("b", 1), ("rc", 2))
_RELEASE_RANK = 3

def _parse_version(text):
    """"5.4.10" -> (5, 4, 10, 0, 3, 0), so that versions are compared as numbers.
    The old int("5.4.10".replace(".", "")) gave 5410, which is more than 550 for 5.5.0.
    A prerelease such as "6.0.1beta1" sorts before "6.0.1" and after "6.0.0": with only
    the digits it was equal to 6.0.1, so 6.0.1 would never have been offered to it."""
    text = str(text).strip().lstrip("vV")
    match = re.match(r"(\d+(?:\.\d+)*)(.*)", text)
    if not match:
        return (0, 0, 0, 0, _RELEASE_RANK, 0)
    numbers = [int(number) for number in match.group(1).split(".")][:4]
    numbers += [0] * (4 - len(numbers))
    suffix = match.group(2).lower().lstrip("-._ ")
    stage, serial = _RELEASE_RANK, 0
    for name, rank in _PRERELEASE_RANKS:
        if suffix.startswith(name):
            serial_match = re.match(r"\d+", suffix[len(name):].lstrip("-._ "))
            stage, serial = rank, int(serial_match.group()) if serial_match else 0
            break
    return tuple(numbers) + (stage, serial)

def _addon_asset_url(release):
    # Only accept HTTPS download URLs served by GitHub itself, so a compromised
    # or spoofed API response can't redirect the installer to another host.
    for asset in release.get("assets") or ():
        name = str(asset.get("name") or "")
        url = str(asset.get("browser_download_url") or "")
        if not name.lower().endswith(".nvda-addon"):
            continue
        parsed = urllib.parse.urlsplit(url)
        host = (parsed.hostname or "").lower()
        if parsed.scheme == "https" and (host == "github.com" or host.endswith(".githubusercontent.com")):
            return url
    return None

def openSoundFolder(event=False):
    try:
        os.startfile(os.path.normpath(baseDir))
    except Exception:
        message(_("Unable to open UnigramPlus sounds folder"))

def onCheckForUpdates(event = False, is_start = False):
    # Runs the network check on a background thread so a slow/unreachable
    # GitHub API doesn't freeze the NVDA UI, whether triggered at startup or
    # from the settings button.
    threading.Thread(target=_checkForUpdates, args=(is_start,), daemon=True).start()

def _checkForUpdates(is_start):
    addon_version = addonHandler.getCodeAddon().manifest["version"]
    try:
        release = json.loads(_http_get(UPDATE_API_URL).decode("utf-8"))
        str_last_version = str(release.get("tag_name") or "").lstrip("vV")
        url = _addon_asset_url(release)
    except Exception:
        log.debugWarning("UnigramPlus update check failed", exc_info=True)
        if not is_start: wx.CallAfter(no_updates_dialog)
        return
    if url and _parse_version(str_last_version) > _parse_version(addon_version):
        changelog = str(release.get("body") or "")
        wx.CallAfter(window_for_update, None, str_last_version, url, changelog)
    elif not is_start: wx.CallAfter(no_updates_dialog)

class window_for_update(wx.Frame):
    def __init__(self, parent, str_last_version, url, changelog=""):
        # TRANSLATORS: Title for update dialog
        title = _("UnigramPlus update")
        # TRANSLATORS: Text in update dialog asking if user wants to update
        text = _("A new version of the add-on is available. Do you want to update UnigramPlus to version %version?").replace("%version", str_last_version)
        if changelog:
            # TRANSLATORS: Label for changes section in update dialog
            text += "\n"+_("Changes in this version:")+"\n"+changelog
        else:
            # TRANSLATORS: Message when no update information is available
            text += "\n"+_("No update information")
        no_resize = wx.DEFAULT_FRAME_STYLE & ~ (wx.RESIZE_BORDER | wx.MAXIMIZE_BOX)
        wx.Frame.__init__(self, parent, title = title, size = (640, 360), style=no_resize)
        self.url = str(url)
        self.str_last_version = str_last_version
        self.Centre()
        panel = wx.Panel(self, wx.ID_ANY)
        self.text = wx.TextCtrl(panel, -1, text, style = wx.TE_MULTILINE | wx.TE_READONLY)
        self.text.SetValue(text)
        self.text.SetFocus()
        # TRANSLATORS: Button label for confirming update
        self.button_ok = wx.Button(panel, label=_("Yes, update"), id=-1)
        # TRANSLATORS: Button label for declining update
        self.button_close= wx.Button(panel, label=_("No, not now"), id=-1)
        self.button_ok.Bind(wx.EVT_BUTTON,self.download_update)
        self.button_close.Bind(wx.EVT_BUTTON,self.window_close)
        sizer = wx.BoxSizer(wx.VERTICAL)
        buttons_sizer = wx.BoxSizer(wx.HORIZONTAL)
        buttons_sizer.Add(self.button_ok)
        buttons_sizer.Add(self.button_close)
        sizer.Add(self.text, 1, wx.EXPAND)
        sizer.Add(buttons_sizer, flag = wx.ALL | wx.ALIGN_RIGHT, border=5)
        panel.SetSizer(sizer)
        self.Raise()
        self.Show(True)

    def download_update(self, event):
        # TRANSLATORS: Download progress message
        self.text.SetValue(_("Download in progress"))
        self.text.SetFocus()
        self.button_ok.Disable()
        self.button_close.Disable()
        # Download on a background thread, so that NVDA does not freeze while it lasts
        threading.Thread(target=self._download, daemon=True).start()

    def _download(self):
        try:
            response_addon = _http_get(self.url, timeout=120)
        except Exception:
            log.error("UnigramPlus update download failed", exc_info=True)
            wx.CallAfter(self._download_failed)
            return
        fp = os.path.join(globalVars.appArgs.configPath, "unigramplus.nvda-addon")
        try:
            with open(fp, 'wb') as addon:
                addon.write(response_addon)
        except Exception:
            log.error("Could not save the UnigramPlus update bundle", exc_info=True)
            wx.CallAfter(self._download_failed)
            return
        wx.CallAfter(self.setup_update, fp)

    def _download_failed(self):
        no_updates_dialog()
        self.Close()

    def window_close(self, event):
        self.Close()

    def setup_update(self, fp):
        try:
            bundle = addonHandler.AddonBundle(fp)
            bundleName = bundle.manifest['name']
            # Refuse bundles that aren't this add-on or that target a newer NVDA.
            if bundleName != addonHandler.getCodeAddon().manifest['name']:
                raise ValueError("Downloaded bundle %r does not match this add-on" % bundleName)
            try:
                from addonHandler import addonVersionCheck
                compatible = addonVersionCheck.isAddonCompatible(bundle)
            except ImportError:
                compatible = True
            if not compatible:
                _alert_dialog(
                    # TRANSLATORS: Message when the new version of the add-on requires a newer NVDA
                    _("The new version of UnigramPlus is not compatible with this version of NVDA. Please update NVDA first."),
                    _("UnigramPlus update"),
                    wx.ICON_WARNING)
                self.Close()
                return
        except Exception:
            log.error("The downloaded UnigramPlus update bundle failed validation", exc_info=True)
            try: os.remove(fp)
            except OSError: pass
            self._download_failed()
            return
        curAddons = addonHandler.getAvailableAddons()
        prevAddon = next((addon for addon in curAddons if not addon.isPendingRemove and bundleName == addon.manifest['name']), None)
        if prevAddon: prevAddon.requestRemove()
        addonHandler.installAddonBundle(bundle)
        core.restart()


class GlobalPlugin(globalPluginHandler.GlobalPlugin):
    scriptCategory = "UnigramPlus"
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        gui.settingsDialogs.NVDASettingsDialog.categoryClasses.append(UnigramPlusSettings)
        # Check if the user folder contains a temporary add-on file, if so, then delete it
        fp = os.path.join(globalVars.appArgs.configPath, "unigramplus.nvda-addon")
        if os.path.exists(fp): os.remove(fp)
        # Checking for updates
        if conf.get("is_automatically_check_for_updates") and not globalVars.appArgs.secure:
            onCheckForUpdates(False, True)

    @script(
        # TRANSLATORS: Input help message for opening settings window
        description=_("Open UnigramPlus settings window"),
        gesture="kb:NVDA+ALT+U"
    )
    def script_open_settings_dialog(self, gesture, arg = False):
        # popupSettingsDialog is public since NVDA 2023.2; the underscore name is
        # deprecated, so it is only the fallback for older versions (5.8.5).
        popup = getattr(gui.mainFrame, "popupSettingsDialog", None) or gui.mainFrame._popupSettingsDialog
        wx.CallAfter(popup, gui.settingsDialogs.NVDASettingsDialog, UnigramPlusSettings)

    # Call answer
    @script(
        # TRANSLATORS: Input help message for accepting calls
        description=_("Accept call"),
        gesture="kb:ALT+Y"
    )
    def script_answeringCall(self, gesture):
        gesture.send()
        desctop = api.getDesktopObject()
        notification = next((item.firstChild.firstChild for item in desctop.children if item.firstChild and hasattr(item.firstChild, "UIAAutomationId") and item.firstChild.UIAAutomationId == "ToastCenterScrollViewer"), False)
        if not notification:
            return
        button = next((item for item in notification.children if item.UIAAutomationId == "VerbButton"), None)
        if button: button.doAction()

    # End a call, decline call, or leave a voice chat
    @script(
        # TRANSLATORS: Input help message for declining/ending calls
        description=_("Press \"Decline call\" button if there is an incoming call, \"End call\" button if a call is in progress or leave voice chat if it is active."),
        gesture="kb:ALT+N"
    )
    def script_callCancellation(self, gesture):
        gesture.send()
        desctop = api.getDesktopObject()
        notification = next((item.firstChild.firstChild for item in desctop.children if item.firstChild and hasattr(item.firstChild, "UIAAutomationId") and item.firstChild.UIAAutomationId == "ToastCenterScrollViewer"), False)
        if not notification:
            # The live Unigram app module: calling the method on the AppModule class failed with TypeError
            appMod = getattr(api.getFocusObject(), "appModule", None)
            if isinstance(appMod, AppModule):
                appMod.script_callCancellation(gesture)
            return
        button = next((item.next for item in notification.children if item.UIAAutomationId == "VerbButton"), None)
        if button:
            button.doAction()
            return


class UnigramPlusSettings(SettingsPanel):
    title = "UnigramPlus"
    listVoiceTypeAfterChatName = {
        "beforeName": _("Before chat name"),
        "afterName": _("After chat name"),
        "don'tVoice": _("Do not speak chat type")
    }
    listVoiceMessageRecordingIndicator = {
        "none": _("Revert to standard voice message recording behavior"),
        "text": _("Text notification"),
        "audio": _("sound notification")
    }
    listVoicingPerformanceIndicators = {
        "upload_download": _("Only announce progress bars during file uploads and downloads"),
        "all": _("Announce all progress bars"),
        "none": _("Do not announce any progress bars"),
    }
    listSaySenderName = {
        "none": _("Do not say at all"),
        "sent": _("Only in sent messages"),
        "received": _("Only in received messages"),
        "all": _("In all messages")
    }
    list_actions_when_pressing_up_arrow_in_text_field = {
        "block": _("Do nothing"),
        "normal": _("Activate editing of last sent message"),
        "to_messages": _("Move focus to the last message in a chat"),
        "to_last_focused_message": _("Move focus to the last focused message in a chat"),
    }
    listVoiceRecordingButtonLabel = {
        "withElapsedTime": _("Say \"Recording a voice message\" and the elapsed time"),
        "labelOnly": _("Say \"Recording a voice message\" without the elapsed time"),
        # Not renamed, as 6.1.7 does; where the focus goes is keepFocusOnRecordButton (6.1.8beta1)
        "none": _("Like version 6.1.7: the name Unigram gives it"),
    }
    # Where "Pinned" is said in the chat list (6.1.8beta1). "none" is the author's announce_pinned_chats
    # turned off; the other two are pinnedChatPosition.
    listPinnedChats = {
        "unigram": _("Where Unigram says it, after the chat name"),
        "end": _("Like version 6.1.7: at the end"),
        "none": _("Do not announce"),
    }
    
    @staticmethod
    def _select(control, labels, value):
        """Selects the label of value, or the first item when value has no label.
        A missing label used to stop makeSettings halfway, and NVDA then showed the half-built
        panel over another settings panel (the ini of the fork builds has values this version lacks)."""
        if value in labels:
            control.SetStringSelection(labels[value])
        else:
            control.SetSelection(0)

    def makeSettings(self, settingsSizer):
        settingsSizerHelper = gui.guiHelper.BoxSizerHelper(self, sizer=settingsSizer)
        # TRANSLATORS: Label for language selection combo box in settings
        self.lang = settingsSizerHelper.addLabeledControl(_("Interface language in Unigram:"), wx.Choice, choices=list(listLanguages.values()))
        self._select(self.lang, listLanguages, conf.get("lang"))
        # TRANSLATORS: Label for chat type announcement combo box in settings
        self.voiceTypeAfterChatName = settingsSizerHelper.addLabeledControl(_("Speak the type of chat in the chat list:"), wx.Choice, choices=[self.listVoiceTypeAfterChatName[item] for item in self.listVoiceTypeAfterChatName])
        self._select(self.voiceTypeAfterChatName, self.listVoiceTypeAfterChatName, conf.get("voiceTypeAfterChatName"))
        
        # TRANSLATORS: Label for the list of chat list announcements in settings
        chat_list_announcements_label = _("Announce on chat list:")
        self.chatListAnnouncementsLabel = wx.StaticText(self, label=chat_list_announcements_label)
        settingsSizerHelper.addItem(self.chatListAnnouncementsLabel)
        
        # TRANSLATORS: List of items to announce in chat list
        self.chatListAnnouncementsList = settingsSizerHelper.addItem(nvdaControls.CustomCheckListBox(
            self, 
            choices=[
                _("Muted chat"),
                _("Premium account"),
                _("Verified account"),
                _("Online status")
            ]
        ))
        self.chatListAnnouncementsList.Bind(wx.EVT_CHECKLISTBOX, self.onChatListAnnouncementsChange)
        
        # Set initial check states based on configuration
        self.updateChatListAnnouncementsCheckStates()
        
        # Select first item by default for better keyboard navigation
        if self.chatListAnnouncementsList.GetCount() > 0:
            self.chatListAnnouncementsList.Select(0)
        
        # TRANSLATORS: Label for message sender announcement combo box in settings
        self.saySenderName = settingsSizerHelper.addLabeledControl(_("Say the sender's name in:"), wx.Choice, choices=[self.listSaySenderName[item] for item in self.listSaySenderName])
        self._select(self.saySenderName, self.listSaySenderName, conf.get("saySenderName"))
        # TRANSLATORS: Label for action when pressing up arrow in edit field combo box
        self.action_when_pressing_up_arrow_in_text_field = settingsSizerHelper.addLabeledControl(
            _("Action when pressing the up arrow in the message edit field"), wx.Choice, choices=list(self.list_actions_when_pressing_up_arrow_in_text_field.values()))
        self._select(self.action_when_pressing_up_arrow_in_text_field, self.list_actions_when_pressing_up_arrow_in_text_field, conf.get("action_when_pressing_up_arrow_in_text_field"))
        # TRANSLATORS: Checkbox for announcing "Not seen" before message content
        self.unreadBeforeMessageContent = settingsSizerHelper.addItem(wx.CheckBox(self, label=_("Speak \"Not Seen\" before reading contents of a message")))
        self.unreadBeforeMessageContent.SetValue(conf.get("unreadBeforeMessageContent"))
        # TRANSLATORS: Checkbox for announcing roles such as administrator/owner in communities
        self.notify_administrators_in_messages = settingsSizerHelper.addItem(wx.CheckBox(
            self, label=_('Announce the roles such as "Administrator" and "Owner" on messages in communities')))
        self.notify_administrators_in_messages.SetValue(
            conf.get("notify administrators in messages"))
        # TRANSLATORS: Checkbox for announcing folder names when switching
        self.voiceFolderNames = settingsSizerHelper.addItem(wx.CheckBox(self, label=_("Speak folder names when switching between them")))
        self.voiceFolderNames.SetValue(conf.get("voiceFolderNames"))
        # TRANSLATORS: Checkbox for sound notification when deleting
        self.audioPlaybackWhenDeleted = settingsSizerHelper.addItem(wx.CheckBox(self, label=_("Notify about deleting a message and chat with a sound")))
        self.audioPlaybackWhenDeleted.SetValue(conf.get("audioPlaybackWhenDeleted"))
        # TRANSLATORS: Checkbox for confirmation dialog when deleting
        self.confirmation_at_deletion = settingsSizerHelper.addItem(wx.CheckBox(self, label=_("Display confirmation dialog when deleting messages and chats")))
        self.confirmation_at_deletion.SetValue(conf.get("confirmation_at_deletion"))
        # TRANSLATORS: Label for voice message recording notification combo box.
        # Unigram announces a canceled recording itself, so only the start and the sending are left.
        self.voiceMessageRecordingIndicator = settingsSizerHelper.addLabeledControl(
            _("Notification when a voice message recording starts or is sent:"),
            wx.Choice,
            choices=[self.listVoiceMessageRecordingIndicator[item] for item in self.listVoiceMessageRecordingIndicator],
        )
        self._select(self.voiceMessageRecordingIndicator, self.listVoiceMessageRecordingIndicator, conf.get("voiceMessageRecordingIndicator"))
        # TRANSLATORS: Label for progress bar announcement combo box
        self.voicingPerformanceIndicators = settingsSizerHelper.addLabeledControl(_("Select the progress bar notification level:"), wx.Choice, choices=[self.listVoicingPerformanceIndicators[item] for item in self.listVoicingPerformanceIndicators])
        self._select(self.voicingPerformanceIndicators, self.listVoicingPerformanceIndicators, conf.get("voicingPerformanceIndicators"))
        self.fileTransferProgressInterval = settingsSizerHelper.addLabeledControl(
            _("File transfer progress announcement interval (percent):"), wx.SpinCtrl, min=1, max=100)
        self.fileTransferProgressInterval.SetValue(conf.get("fileTransferProgressInterval"))
        # TRANSLATORS: Checkbox for reading URL descriptions
        self.actionDescriptionForLinks = settingsSizerHelper.addItem(wx.CheckBox(self, label=_("Read description of URLs attached to messages")))
        self.actionDescriptionForLinks.SetValue(conf.get("actionDescriptionForLinks"))
        # TRANSLATORS: Checkbox for reading full YouTube descriptions
        self.voiceFullDescriptionOfLinkToYoutube = settingsSizerHelper.addItem(wx.CheckBox(self, label=_("Read full video description in YouTube URLs")))
        self.voiceFullDescriptionOfLinkToYoutube.SetValue(conf.get("voiceFullDescriptionOfLinkToYoutube"))
        # TRANSLATORS: Checkbox for announcing message reactions
        self.voice_the_presence_of_a_reaction = settingsSizerHelper.addItem(wx.CheckBox(self, label=_("Announce if the message contains a reaction")))
        self.voice_the_presence_of_a_reaction.SetValue(conf.get("voice_the_presence_of_a_reaction"))
        
        # TRANSLATORS: Checkbox for fixing toggle button issues
        self.isFixedToggleButton = settingsSizerHelper.addItem(wx.CheckBox(self, label=_("Check this box if the voice message recording function or the voice message playback speed change function does not work properly")))
        self.isFixedToggleButton.SetValue(conf.get("isFixedToggleButton"))
        # TRANSLATORS: Checkbox for playing a sound while the other side is typing in the open chat
        self.play_typing_sound = settingsSizerHelper.addItem(wx.CheckBox(self, label=_("Play a sound while the other side is typing in the open chat")))
        self.play_typing_sound.SetValue(conf.get("play_typing_sound"))
        # Behavior this fork adds to Kostya Gladkiy's UnigramPlus 6.1.7. It is grouped under one
        # heading so it is easy to find, and each item can be turned off to get 6.1.7 back.
        # What 6.1.7 has as well, such as the typing sound, stays among the other settings.
        newFeaturesSizer = wx.StaticBoxSizer(
            wx.VERTICAL, self,
            # TRANSLATORS: Heading of the group of settings this fork adds to UnigramPlus 6.1.7
            label=_("Behavior added after version 6.1.7 (uncheck an item to use the version 6.1.7 behavior)"))
        newFeaturesBox = newFeaturesSizer.GetStaticBox()
        newFeaturesHelper = settingsSizerHelper.addItem(
            gui.guiHelper.BoxSizerHelper(self, sizer=newFeaturesSizer))
        # Move focus to the chat list after Unigram's main UI finishes loading (5.6.1)
        self.autoFocusChatList = newFeaturesHelper.addItem(wx.CheckBox(
            newFeaturesBox, label=_("Automatically move focus to the chat list when Unigram starts")))
        self.autoFocusChatList.SetValue(conf.get("autoFocusChatList"))
        # Play an audible notification when navigating past the final message in a chat (5.6.3)
        self.play_end_of_chat_sound = newFeaturesHelper.addItem(wx.CheckBox(
            newFeaturesBox, label=_("Play a sound when reaching the end of a chat")))
        self.play_end_of_chat_sound.SetValue(conf.get("play_end_of_chat_sound"))
        # Alt+[ toggles this setting directly; it is off by default (5.6.3)
        self.messageHeaderAtTheEnd = newFeaturesHelper.addItem(wx.CheckBox(
            newFeaturesBox, label=_("Announce message headers after the message content")))
        self.messageHeaderAtTheEnd.SetValue(conf.get("messageHeaderAtTheEnd"))
        # How the record button itself is announced (5.5.7)
        self.voiceRecordingButtonLabel = newFeaturesHelper.addLabeledControl(
            _("When the focus is on the voice message record button, announce it as:"), wx.Choice,
            choices=list(self.listVoiceRecordingButtonLabel.values()))
        self._select(self.voiceRecordingButtonLabel, self.listVoiceRecordingButtonLabel, conf.get("voiceRecordingButtonLabel"))
        # Whether the focus stays on the record button when Unigram moves it there, whatever the
        # button is announced as (6.1.8beta1)
        self.keepFocusOnRecordButton = newFeaturesHelper.addItem(wx.CheckBox(
            newFeaturesBox, label=_(
                "Leave the focus on the voice message record button when Unigram moves it there. "
                "When unchecked, version 6.1.7 behavior is used and the focus goes back where it was, "
                "while Ctrl+R stays Unigram's own")))
        self.keepFocusOnRecordButton.SetValue(conf.get("keepFocusOnRecordButton"))
        # Name the profile identity button after the chat (5.5.6)
        self.labelProfileIdentityButton = newFeaturesHelper.addItem(wx.CheckBox(
            newFeaturesBox, label=_(
                "In a group or channel profile, announce the chat name and member count instead of "
                "\"Identity root\" when tabbing past the name. When unchecked, version 6.1.7 behavior is used "
                "and the button is announced as \"Identity root\"")))
        self.labelProfileIdentityButton.SetValue(conf.get("labelProfileIdentityButton"))
        # Name the message field after the chat it sends to (5.8.7), and a reply after the
        # person it goes to (6.1.8beta1)
        self.announceMessageFieldChat = newFeaturesHelper.addItem(wx.CheckBox(
            newFeaturesBox, label=_(
                "Announce the chat or topic a message will be sent to in the message edit field, "
                "and the person a reply goes to. "
                "When unchecked, version 6.1.7 behavior is used and the field is announced without them")))
        self.announceMessageFieldChat.SetValue(conf.get("announceMessageFieldChat"))
        # Suppress the transient "list" announcement before a message (5.6.3)
        self.suppressMessagesListAnnouncement = newFeaturesHelper.addItem(wx.CheckBox(
            newFeaturesBox, label=_(
                'Do not announce "list" before a message when moving through a chat with the arrow keys. '
                'When unchecked, version 6.1.7 behavior is used and NVDA announces the message list as usual')))
        self.suppressMessagesListAnnouncement.SetValue(conf.get("suppressMessagesListAnnouncement"))
        # Where "Pinned" is said in the chat list (6.1.8beta1)
        self.pinnedChatPosition = newFeaturesHelper.addLabeledControl(
            _("Announce pinned chats in the chat list:"), wx.Choice,
            choices=list(self.listPinnedChats.values()))
        self._select(
            self.pinnedChatPosition, self.listPinnedChats,
            conf.get("pinnedChatPosition") if conf.get("announce_pinned_chats", True) else "none")
        # Button to open the bundled sounds folder (5.5.4)
        self.openSoundsFolder = settingsSizerHelper.addItem(wx.Button(self, label=_("Open UnigramPlus sounds folder")))
        self.openSoundsFolder.Bind(wx.EVT_BUTTON, openSoundFolder)
        # TRANSLATORS: Checkbox for automatic update checking
        self.is_automatically_check_for_updates = settingsSizerHelper.addItem(wx.CheckBox(self, label=_("Check for UnigramPlus updates on NVDA startup")))
        self.is_automatically_check_for_updates.SetValue(conf.get("is_automatically_check_for_updates"))
        # TRANSLATORS: Button to manually check for updates
        self.checkForUpdates = settingsSizerHelper.addItem(wx.Button(self, label=_("Check for &updates")))
        self.checkForUpdates.Bind(wx.EVT_BUTTON, onCheckForUpdates)
    
    # The settings behind the "Announce on chat list" checklist, in its order. Pinned chats have
    # their own choice among the behavior added after 6.1.7 (6.1.8beta1).
    chatListAnnouncementKeys = (
        "announce_muted_chats",
        "announce_premium_accounts",
        "announce_verified_accounts",
        "announce_online_status",
    )

    def updateChatListAnnouncementsCheckStates(self):
        """Update the check states of the chat list announcements list based on configuration."""
        for i, key in enumerate(self.chatListAnnouncementKeys):
            self.chatListAnnouncementsList.Check(i, conf.get(key, True))
    
    def onChatListAnnouncementsChange(self, event):
        """Handle changes to the chat list announcements checklist."""
        # Get the index of the changed item
        index = event.GetSelection()
        # The choices are saved in onSave with the other settings, so Cancel undoes them (6.0.1beta1)

        # Notify NVDA of the state change
        import winUser
        winUser.NotifyWinEvent(
            winUser.EVENT_OBJECT_STATECHANGE,
            self.chatListAnnouncementsList.GetHandle(),
            winUser.OBJID_CLIENT,
            index + 1,
        )

    def get_key(self, d, value):
        for k, v in d.items():
            if v == value: return k

    def onSave(self):
        conf.set("voiceTypeAfterChatName", self.get_key(self.listVoiceTypeAfterChatName, self.voiceTypeAfterChatName.GetStringSelection()))
        conf.set("saySenderName", self.get_key(self.listSaySenderName, self.saySenderName.GetStringSelection()))
        conf.set("unreadBeforeMessageContent", self.unreadBeforeMessageContent.IsChecked())
        conf.set("notify administrators in messages",
                 self.notify_administrators_in_messages.IsChecked())
        conf.set("voiceFolderNames", self.voiceFolderNames.IsChecked())
        conf.set("confirmation_at_deletion", self.confirmation_at_deletion.IsChecked())
        conf.set("audioPlaybackWhenDeleted", self.audioPlaybackWhenDeleted.IsChecked())
        conf.set("voiceMessageRecordingIndicator", self.get_key(self.listVoiceMessageRecordingIndicator, self.voiceMessageRecordingIndicator.GetStringSelection()))
        conf.set("voicingPerformanceIndicators", self.get_key(self.listVoicingPerformanceIndicators, self.voicingPerformanceIndicators.GetStringSelection()))
        conf.set("lang", self.get_key(listLanguages, self.lang.GetStringSelection()))
        conf.set("action_when_pressing_up_arrow_in_text_field", self.get_key(self.list_actions_when_pressing_up_arrow_in_text_field, self.action_when_pressing_up_arrow_in_text_field.GetStringSelection()))
        conf.set("actionDescriptionForLinks", self.actionDescriptionForLinks.IsChecked())
        conf.set("voiceFullDescriptionOfLinkToYoutube", self.voiceFullDescriptionOfLinkToYoutube.IsChecked())
        conf.set("voice_the_presence_of_a_reaction", self.voice_the_presence_of_a_reaction.IsChecked())
        
        # The chat list announcements, in the order of the checklist
        for index, key in enumerate(self.chatListAnnouncementKeys):
            conf.set(key, self.chatListAnnouncementsList.IsChecked(index))
        
        conf.set("isFixedToggleButton", self.isFixedToggleButton.IsChecked())
        conf.set("play_typing_sound", self.play_typing_sound.IsChecked())
        if not conf.get("play_typing_sound"):
            # When the setting is turned on, the check starts on the next focus change in Unigram
            Typing_sound_tracking.stop()
        conf.set("is_automatically_check_for_updates", self.is_automatically_check_for_updates.IsChecked())
        conf.set("autoFocusChatList", self.autoFocusChatList.IsChecked())
        conf.set("messageHeaderAtTheEnd", self.messageHeaderAtTheEnd.IsChecked())
        conf.set("fileTransferProgressInterval", self.fileTransferProgressInterval.GetValue())
        conf.set("play_end_of_chat_sound", self.play_end_of_chat_sound.IsChecked())
        conf.set("voiceRecordingButtonLabel", self.get_key(self.listVoiceRecordingButtonLabel, self.voiceRecordingButtonLabel.GetStringSelection()))
        conf.set("keepFocusOnRecordButton", self.keepFocusOnRecordButton.GetValue())
        conf.set("labelProfileIdentityButton", self.labelProfileIdentityButton.IsChecked())
        conf.set("announceMessageFieldChat", self.announceMessageFieldChat.IsChecked())
        conf.set("suppressMessagesListAnnouncement", self.suppressMessagesListAnnouncement.IsChecked())
        pinned = self.get_key(self.listPinnedChats, self.pinnedChatPosition.GetStringSelection())
        # The author's own on/off stays the one that silences it, so his builds read the same file
        conf.set("announce_pinned_chats", pinned != "none")
        if pinned in ("unigram", "end"): conf.set("pinnedChatPosition", pinned)
        # Sync the file-transfer progress tracker with the new progress-bar setting
        try:
            from appModules.unigram import File_transfer_progress_tracking
            if conf.get("voicingPerformanceIndicators") == "none":
                File_transfer_progress_tracking.stop()
            elif not File_transfer_progress_tracking.active:
                File_transfer_progress_tracking.start()
        except Exception: pass
