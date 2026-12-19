from configobj import ConfigObj
from configobj.validate import Validator
import os
import globalVars
import languageHandler
import addonHandler
addonHandler.initTranslation()

# The language Unigram's interface is in, which picks the phrases in data.py that
# UnigramPlus looks for in Unigram's text. In alphabetical order of the English names.
listLanguages = {
    "ar": _("Arabic"),
    "be": _("Belarusian"),
    "my": _("Burmese"),
    "zh_CN": _("Chinese (Simplified)"),
    "zh_TW": _("Chinese (Traditional)"),
    "hr": _("Croatian"),
    "cs": _("Czech"),
    "en": _("English"),
    "fi": _("Finnish"),
    "fr": _("French"),
    "de": _("German"),
    "it": _("Italian"),
    "ne": _("Nepali"),
    "nb": _("Norwegian"),
    "fa": _("Persian"),
    "pl": _("Polish"),
    "pt_BR": _("Portuguese (Brazil)"),
    "pt_PT": _("Portuguese (Portugal)"),
    "ro": _("Romanian"),
    "ru": _("Russian"),
    "sr": _("Serbian"),
    "sk": _("Slovak"),
    "es": _("Spanish"),
    "tr": _("Turkish"),
    "uk": _("Ukrainian"),
    "vi": _("Vietnamese"),
}

# Keys that older versions saved and the list no longer has: Slovak was stored
# under "sl", which is Slovenian's code, before 5.8.7 and in Kostya Gladkiy's
# UnigramPlus 6.0.0 to 6.1.7.
_RENAMED_LANGUAGES = {
    "sl": "sk",
}


def getDefaultLang():
    lang = languageHandler.getLanguage()
    if lang in listLanguages:
        return lang
    baseLang = lang.split("_")[0]
    if baseLang == "zh":
        # Chinese has no entry of its own, only the two scripts.
        return "zh_CN" if lang in ("zh_CN", "zh_SG") else "zh_TW"
    if baseLang == "pt":
        return "pt_BR"
    return baseLang if baseLang in listLanguages else "en"


def migrateLanguage(saved, default):
    """Map a saved interface language onto the current list.

    Portuguese is a single "pt" and Chinese a single "zh" before 5.8.7 and in
    Kostya Gladkiy's UnigramPlus 6.0.0 to 6.1.7, whose 6.1.1 also turned the
    pt_BR, pt_PT, zh_CN and zh_TW saved by this fork into "pt" and "zh". So a saved
    "pt" or "zh" becomes the variant NVDA itself uses, else Brazil's and
    Traditional (the phrases "zh" had). Anything else the list does not have falls
    back to the default, so the settings panel can always show the saved choice.
    """
    if saved in listLanguages:
        return saved
    if saved == "pt":
        return default if default in ("pt_BR", "pt_PT") else "pt_BR"
    if saved == "zh":
        return default if default in ("zh_CN", "zh_TW") else "zh_TW"
    renamed = _RENAMED_LANGUAGES.get(saved)
    if renamed in listLanguages:
        return renamed
    return default if default in listLanguages else "en"


lang = getDefaultLang()

spec = (
    f"lang = string(default='{lang}')",
    "voiceTypeAfterChatName = string(default='beforeName')",
    "autoFocusChatList = boolean(default=True)",
    "unreadBeforeMessageContent = boolean(default=True)",
    "voiceFolderNames = boolean(default=True)",
    "voiceMessageRecordingIndicator = string(default='audio')",
    "voicingPerformanceIndicators = string(default='upload_download')",
    "fileTransferProgressInterval = integer(default=1, min=1, max=100)",
    "audioPlaybackWhenDeleted = boolean(default=False)",
    "confirmation_at_deletion = boolean(default=False)",
    "actionDescriptionForLinks = boolean(default=True)",
    "voiceFullDescriptionOfLinkToYoutube = boolean(default=True)",
    "isAnnouncesAnswers = boolean(default=True)",
    "is_automatically_check_for_updates = boolean(default=True)",
    "isFixedToggleButton = boolean(default=False)",
    "saySenderName = string(default='none')",
    "messageHeaderAtTheEnd = boolean(default=False)",
    "voice_the_presence_of_a_reaction = boolean(default=True)",
    "report premium accounts = boolean(default=True)",
    "automatically announce new messages = boolean(default=False)",
    "automatically announce activity in chats = boolean(default=False)",
    "notify administrators in messages = boolean(default=True)",
    "action_when_pressing_up_arrow_in_text_field = string(default='normal')",
    "announce_endthe_message = boolean(default=True)",
    # Play Typing.wav in a loop while the other side is typing in the open chat
    "play_typing_sound = boolean(default=True)",
    # Dodane postavke za najavu na popisu razgovora
    "announce_premium_accounts = boolean(default=True)",
    "announce_verified_accounts = boolean(default=True)",
    "announce_muted_chats = boolean(default=True)",
    "announce_pinned_chats = boolean(default=True)",
    # TRANSLATORS: Setting for announcing online status in chat list
    "announce_online_status = boolean(default=True)",
    # The label of the reply part of a message in Telegram Desktop, in its language, learned from the chats
    "telegram_desktop_reply_label = string(default='')",
    # The sender of one's own messages in Telegram Desktop ("Me"), in its language, learned from the chats
    "telegram_desktop_from_me = string(default='')",
    # Further words of Telegram Desktop's language learned from the chats: the read state of a read
    # message, and the labels of the name and of the delivery status of a chat in the chat list
    "telegram_desktop_seen = string(default='')",
    "telegram_desktop_chat_name_label = string(default='')",
    "telegram_desktop_chat_delivery_label = string(default='')",
    "telegram_desktop_chat_muted_label = string(default='')",
    "play_end_of_chat_sound = boolean(default=True)",
    # Behavior that this fork has and Kostya Gladkiy's UnigramPlus 6.1.7 does not.
    # Each is on by default and can be turned off to get the 6.1.7 behavior back.
    # How the voice/video record button is announced (5.5.7): with the elapsed time, without it,
    # or "none" for the name Unigram gives it, as 6.1.7 does.
    "voiceRecordingButtonLabel = string(default='withElapsedTime')",
    # Leave the focus on the record button when Unigram moves it there as a recording starts.
    # Off, it goes back where it was, as 6.1.7 does, and Ctrl+R stays Unigram's. Until 6.1.8beta1
    # the "none" above did this as well; _migrate_record_focus keeps that for whoever chose it.
    "keepFocusOnRecordButton = boolean(default=True)",
    # Name the profile identity button after the chat instead of "Identity root" (5.5.6).
    "labelProfileIdentityButton = boolean(default=True)",
    # Suppress the transient "list" announcement before a message (5.6.3).
    "suppressMessagesListAnnouncement = boolean(default=True)",
    # Name the message field after the chat it sends to, as LINE MR does (5.8.7), and a reply
    # after the person it goes to (6.1.8beta1).
    "announceMessageFieldChat = boolean(default=True)",
    # Where "Pinned" is said in the chat list: "unigram" where Unigram 13.2.2 and later say it,
    # "end" at the end, as 6.1.7 does. Not saying it at all is announce_pinned_chats (6.1.8beta1).
    "pinnedChatPosition = string(default='unigram')",
)

# The values each choice of the settings panel can have. The panel shows the label of the saved
# value, so an unknown one stopped the panel halfway, and NVDA showed what it had built over
# another settings panel. Any other value is replaced with the default from spec.
# Every value that Kostya Gladkiy's UnigramPlus 6.0.0 to 6.1.7 (the same add-on id) saves is
# one of these, except the language, which migrateLanguage maps onto listLanguages.
_CHOICES = {
    "lang": tuple(listLanguages),
    "voiceTypeAfterChatName": ("beforeName", "afterName", "don'tVoice"),
    "voiceMessageRecordingIndicator": ("none", "text", "audio"),
    "voicingPerformanceIndicators": ("upload_download", "all", "none"),
    "saySenderName": ("none", "sent", "received", "all"),
    "action_when_pressing_up_arrow_in_text_field": ("block", "normal", "to_messages", "to_last_focused_message"),
    "voiceRecordingButtonLabel": ("withElapsedTime", "labelOnly", "none"),
    "pinnedChatPosition": ("unigram", "end"),
}


class cnf:
    def __init__(self):
        self.path = os.path.join(globalVars.appArgs.configPath, "UnigramPlus.ini")
        self.conf = ConfigObj(self.path, configspec=spec, encoding="utf-8")
        validator = Validator()
        self._migrate_record_focus()
        # A saved progress level is kept, "none" from UnigramPlus 6.0.0 too: it may have
        # been chosen. The default "upload_download" only applies where none was saved.
        self.conf.validate(validator, copy=True)
        if self._fix_unknown_choices():
            # Puts the defaults in place of the removed values
            self.conf.validate(validator, copy=True)
        # validate(copy=True) gives the file the encoding of the spec, which has none, and the file
        # was then written as ASCII, failing on any other letter
        self.conf.encoding = "utf-8"
        self.conf.write()

    def _migrate_record_focus(self):
        """The record button's "none" also put the focus back until 6.1.8beta1, when the focus got
        a setting of its own. Whoever chose it keeps the focus going back."""
        if "keepFocusOnRecordButton" not in self.conf and self.conf.get("voiceRecordingButtonLabel") == "none":
            self.conf["keepFocusOnRecordButton"] = False

    def _fix_unknown_choices(self):
        """Maps the saved language and removes the other unknown values. True if any was removed."""
        self.conf["lang"] = migrateLanguage(self.conf.get("lang"), getDefaultLang())
        removed = False
        for key, allowed in _CHOICES.items():
            if self.conf.get(key) not in allowed:
                self.conf.pop(key, None)
                removed = True
        return removed

    def get(self, key, default=None):
        try:
            return self.conf[key]
        except KeyError:
            return default

    def set(self, key, value):
        self.conf[key] = value
        self.conf.write()

try:
    conf = cnf()
except OSError:
    # Environmental failure (e.g. permissions, locked file, full disk): the
    # ini itself may still be valid, so don't destroy it - just propagate.
    raise
except Exception:
    # Anything else (parse/validation errors, unexpected values, etc.) means
    # the ini content itself is the problem: drop it and rebuild from defaults.
    from logHandler import log
    log.error("UnigramPlus.ini could not be loaded, recreating it with defaults", exc_info=True)
    path = os.path.join(globalVars.appArgs.configPath, "UnigramPlus.ini")
    if os.path.exists(path):
        os.remove(path)
    conf = cnf()
