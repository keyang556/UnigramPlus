# -*- coding:utf-8 -*-
from NVDAObjects.UIA import ListItem
import winUser
import mouseHandler
from keyboardHandler import KeyboardInputGesture
import appModuleHandler
from ui import message, browseableMessage
import api
from controlTypes import Role, State
import scriptHandler
from scriptHandler import script
from NVDAObjects.UIA import UIA
import languageHandler
import addonHandler
import textInfos
import editableText
addonHandler.initTranslation()
import speech
import core
import eventHandler
import globalVars
import threading
import time
import winsound
from nvwave import playWaveFile
import os
from logHandler import log
import queueHandler
import sys
import re
from collections import namedtuple
import UIAHandler
sys.path.insert(0, ".")
from .data import *
from .unigramplus_text_window import TextWindow
from .cnf import conf, lang
from .readme_shortcuts import extractShortcutText  # noqa: E402
from .message_header import message_content_anchor, move_message_header_after_content, move_profile_header_after_content  # noqa: E402
from .voice_recording import (  # noqa: E402
    VoiceRecordingOutcome,
    VoiceRecordingState,
    button_shows_recording,
    is_received_message,
    is_recorded_message,
    is_recording_button,
    message_marker,
    recording_button_state,
)

baseDir = os.path.join(os.path.dirname(__file__), "media\\")

# Ported from this fork's 5.8.7 (6.0.1beta1)
_END_OF_CHAT_SOUND_FILENAME = "EndOfChatDefault.wav"
_END_OF_CHAT_CUSTOM_SOUND_FILENAME = "UnigramEndOfChat.wav"
_APP_MODULE_NAME_IGNORED_CHARS = str.maketrans("", "", "\u200e\u200f\u2066\u2067\u2068\u2069")
_VOICE_RECORDING_POLL_INTERVAL = .2
# Allow Unigram time to insert its outgoing message before a stopped recording
# stops being watched for a send. Telegram adds that message optimistically,
# well before the upload finishes, so this only has to cover the insertion
# itself. A longer window would only give an incoming message more time to be
# mistaken for the recording that was just canceled.
_VOICE_RECORDING_OUTCOME_POLL_LIMIT = 7  # 1.4 seconds at the interval above.
# How long a focus change still counts as Unigram's own move on a recording
# transition, rather than the user navigating to the button.
_RECORD_TRANSITION_FOCUS_WINDOW = 1.5
_AUTO_FOCUS_CHAT_LIST_DELAY_MS = 300
_AUTO_FOCUS_CHAT_LIST_RETRY_LIMIT = 10
_END_OF_CHAT_PROBE_DELAY_MS = 50
# Unigram builds the settings page the first time its tab is selected, so
# Alt+Shift+M waits up to a second for the page before moving the focus there.
_SETTINGS_FOCUS_POLL_DELAY_MS = 100
_SETTINGS_FOCUS_POLL_LIMIT = 10
# Ctrl+Shift+R taps Unigram's record button, which switches between voice and
# video when it is released within 300 ms of being pressed. The poll waits up to
# a second for the switch before the button is announced. Its own focus, name
# and state events stay muted until then and a little after, since Unigram can
# still be raising them when the poll sees the new mode.
_RECORD_MODE_POLL_DELAY_MS = 50
_RECORD_MODE_POLL_LIMIT = 20
_RECORD_MODE_MUTE_SECONDS = 2.0
_RECORD_MODE_MUTE_TAIL_SECONDS = 0.5
# Chat rows are almost always direct children of ChatsList. This bounds the walk
# up to it, as _is_chat_list_item does.
_CHAT_LIST_ANCESTOR_DEPTH = 8
_MAIN_WINDOW_AUTOMATION_IDS = frozenset(("ChatsList", "Messages", "TextField", "Navigation"))
_CALL_WINDOW_AUTOMATION_IDS = frozenset(("ActiveButtons", "BottomRoot"))
_WINDOW_SURFACE_AUTOMATION_IDS = _MAIN_WINDOW_AUTOMATION_IDS | _CALL_WINDOW_AUTOMATION_IDS
# What a file, song, GIF or video message shows under its title while Unigram
# downloads or uploads it, written by FileSizeConverter with invariant numbers
# and units that are never translated: "5.0 / 50.0 MB", "512 / 900 B". A video
# puts its duration on a line before it, and a song shows where it is playing
# the same way, "1:23 / 3:45". The group is the total, which Unigram's own name
# for the message gives too.
_TRANSFER_PROGRESS_RE = re.compile(r"(?<![\d.])\d+(?:\.\d+)?\s*/\s*(\d+(?:\.\d+)?\s*[KMG]?B)(?![A-Za-z])")
_PLAYBACK_POSITION_RE = re.compile(r"(?<![\d:])\d+(?::\d\d){1,2}\s*/\s*(\d+(?::\d\d){1,2})(?![\d:])")
# Since Unigram 13.0 a file, song, photo, video or GIF message's content is
# itself a FileButton named "Button". A song can hold a "Download" FileButton
# and a video an "Overlay" one, which carry the download while the content
# button plays.
_MESSAGE_FILE_BUTTON_IDS = ("Button", "Download")
_INNER_FILE_BUTTON_IDS = ("Overlay", "Download")
# Unigram's icon glyphs come from the Private Use Area.
_PRIVATE_USE_GLYPHS_RE = re.compile(r"[\ue000-\uf8ff]")


# UIA constants; fallback values are taken from UIAutomationClient.h
_UIA_AutomationIdPropertyId = getattr(UIAHandler, "UIA_AutomationIdPropertyId", 30011)
_UIA_NamePropertyId = getattr(UIAHandler, "UIA_NamePropertyId", 30005)
_TreeScope_Descendants = getattr(UIAHandler, "TreeScope_Descendants", 4)
_TreeScope_Subtree = getattr(UIAHandler, "TreeScope_Subtree", 7)
_TreeScope_Children = getattr(UIAHandler, "TreeScope_Children", 2)
_UIA_ControlTypePropertyId = getattr(UIAHandler, "UIA_ControlTypePropertyId", 30003)
_UIA_HyperlinkControlTypeId = getattr(UIAHandler, "UIA_HyperlinkControlTypeId", 50005)
_UIA_ButtonControlTypeId = getattr(UIAHandler, "UIA_ButtonControlTypeId", 50000)


def _version_tuple(version):
    """'11.2.13.0' -> (11, 2, 13, 0), so that versions are compared as numbers, not as strings
    (as strings "11.10" < "11.2"). Returns None if the version is unknown."""
    numbers = re.findall(r"\d+", version or "")
    return tuple(int(number) for number in numbers) if numbers else None


_CONTENT_HOST_CLASSES = ("Microsoft.UI.Content.DesktopChildSiteBridge", "Windows.UI.Core.CoreWindow")


def _get_ui_root():
    """Returns the host of the Unigram content, the root of the app's UIA tree.
    It is found by window class, not by position: the number of the window's other children
    (caption buttons, title bar, popup hosts) changes between Unigram versions, and since 13.4
    the content host is the last child instead of the one before it."""
    try: foreground = api.getForegroundObject()
    except Exception: return None
    try:
        host = next((child for child in foreground.children if child.windowClassName in _CONTENT_HOST_CLASSES), None)
        if host: return host
    except Exception:
        pass
    # Older layouts: the content is the second to last child
    return _relative(foreground, "lastChild", "previous")


def _uia_find_first(root, automation_id, scope=_TreeScope_Subtree, non_empty_name=False):
    """Native UIA search for the first element with the given automation id under root.
    Much faster than walking the tree with NVDA objects: UIA traverses the tree itself
    and no NVDA object is created for the intermediate nodes.
    Returns a raw IUIAutomationElement or None."""
    element = getattr(root, "UIAElement", None)
    if element is None: return None
    try:
        client = UIAHandler.handler.clientObject
        condition = client.CreatePropertyCondition(_UIA_AutomationIdPropertyId, automation_id)
        if non_empty_name:
            empty_name = client.CreatePropertyCondition(_UIA_NamePropertyId, "")
            condition = client.CreateAndCondition(condition, client.CreateNotCondition(empty_name))
        found = element.FindFirstBuildCache(scope, condition, UIAHandler.handler.baseCacheRequest)
    except Exception:
        log.debugWarning("UIA search for %r failed" % automation_id, exc_info=True)
        return None
    return found or None


def find_descendant_by_automation_id(root, automation_id, **kwargs):
    """The same as _uia_find_first, but returns an NVDA object."""
    found = _uia_find_first(root, automation_id, **kwargs)
    if not found: return None
    try: return UIA(UIAElement=found)
    except Exception:
        log.debugWarning("Could not create NVDA object for %r" % automation_id, exc_info=True)
        return None


def find_all_descendants_by_automation_id(root, automation_id):
    """All elements with the given automation id under root (native UIA search), as NVDA objects."""
    element = getattr(root, "UIAElement", None)
    if element is None: return []
    try:
        client = UIAHandler.handler.clientObject
        condition = client.CreatePropertyCondition(_UIA_AutomationIdPropertyId, automation_id)
        found = element.FindAllBuildCache(_TreeScope_Subtree, condition, UIAHandler.handler.baseCacheRequest)
        elements = [found.GetElement(i) for i in range(found.Length)] if found else []
    except Exception:
        log.debugWarning("UIA search for all %r failed" % automation_id, exc_info=True)
        return []
    result = []
    for item in elements:
        try: result.append(UIA(UIAElement=item))
        except Exception: pass
    return result


# Modifier keys that the user may still hold when a script sends a bare key
_MODIFIER_KEYS = ("VK_CONTROL", "VK_MENU", "VK_SHIFT", "VK_LWIN", "VK_RWIN")
# winUser.KEYEVENTF_KEYUP is deprecated in current NVDA, so the value from WinUser.h is used
_KEYEVENTF_KEYUP = 0x0002


def send_key_without_held_modifiers(key_name, press_back=True):
    """Sends a bare key while the user still holds the shortcut's modifiers (from PR #20 / #18).

    NVDA's gesture send() presses only the modifiers the gesture itself names; the ones
    the user is physically holding stay down. Unigram's Seek slider therefore received
    Ctrl+Alt+Left instead of Left and ignored it. The held modifiers are lifted around
    the key and pressed back afterwards, so the shortcut keeps repeating while held."""
    held = []
    for name in _MODIFIER_KEYS:
        code = getattr(winUser, name, None)
        if code is None: continue
        try:
            # The asynchronous state is the physical one. getKeyState answers from this
            # thread's message queue, which never received these keystrokes: they went to Unigram.
            if winUser.getAsyncKeyState(code) & 32768: held.append(code)
        except Exception: pass
    for code in held:
        try: winUser.keybd_event(code, 0, _KEYEVENTF_KEYUP, 0)
        except Exception: pass
    try:
        KeyboardInputGesture.fromName(key_name).send()
    finally:
        # Press back exactly what was lifted, otherwise the next arrow arrives without
        # the modifiers and the shortcut stops repeating until the user presses it again.
        for code in (held if press_back else ()):
            try: winUser.keybd_event(code, 0, 0, 0)
            except Exception: pass


def _get_elements_container():
    """Returns the root container of the Unigram UI."""
    container = _get_ui_root()
    # Newer Unigram versions wrap the UI in an extra unnamed container; descend through it.
    for _i in range(3):
        try:
            if not container or container.childCount != 1: break
            inner = container.firstChild
        except Exception: break
        if not inner: break
        container = inner
    return container


def _is_wrapper(obj):
    """Unnamed container without automation id that newer Unigram versions wrap UI parts in."""
    try:
        return obj.role == Role.UNKNOWN and not obj.UIAAutomationId and not obj.name and obj.childCount > 0
    except Exception:
        return False


def _flatten_wrappers(items, depth=0):
    """Adds the content of wrapper containers to the list (the wrapper itself is kept)."""
    result = []
    for item in items:
        result.append(item)
        if depth < 3 and _is_wrapper(item):
            try: inner = item.children
            except Exception: continue
            result.extend(_flatten_wrappers(inner, depth + 1))
    return result


def _relative(obj, *steps):
    """Follows a chain of relations ("firstChild", "next", "parent", ...), None at the first missing link.
    Since Unigram 13.3 the first control of every page has no previous sibling, and Unigram
    rebuilds templates constantly, so obj.previous.X style chains raise inside scripts."""
    for step in steps:
        if obj is None:
            return None
        try:
            obj = getattr(obj, step)
        except Exception:
            return None
    return obj


def _is_on_screen(obj):
    try:
        location = obj.location if obj is not None else None
        return bool(location and location.width)
    except Exception:
        return False


def _is_selected(obj):
    """Whether UIA reports obj as selected; None when unreadable."""
    try:
        return State.SELECTED in obj.states
    except Exception:
        return None


def _uia_class_name(obj):
    """The UIA class name of obj, "" when unknown. Read from the cache NVDA builds with every object,
    and live only when the cache has none."""
    element = getattr(obj, "UIAElement", None)
    if element is None: return ""
    try:
        return element.cachedClassName or element.CurrentClassName or ""
    except Exception:
        return ""


def _holding_list_automation_id(obj, parent):
    """The automation id of the list that holds obj: its parent, or, when obj is inside a list item
    (Unigram 13 puts each message into a ListViewItem), the list that holds that item.
    None when it cannot be read."""
    try:
        if parent.role != Role.LISTITEM:
            return parent.UIAAutomationId
        element = UIAHandler.handler.baseTreeWalker.GetParentElement(parent.UIAElement)
        return element.CurrentAutomationId if element else None
    except Exception:
        return None


def _is_message_row(obj, parent, list_id=None):
    """Unigram 13: each message is a ToggleButton list item (MessageSelector) directly inside
    a ListViewItem of the Messages list. Other lists, such as the stories list, are built the same
    way, so the list itself must be Messages.
    Unlike the name and the position, this is already there when Unigram creates a message
    outside the screen and names it only a moment later (based on PR #18).
    list_id is the result of _holding_list_automation_id when the caller already has it."""
    return (
        _uia_class_name(obj) == "ToggleButton"
        and getattr(parent, "role", None) == Role.LISTITEM
        and _uia_class_name(parent) == "ListViewItem"
        and (list_id or _holding_list_automation_id(obj, parent)) == "Messages"
    )


_UIA_ListControlTypeId = getattr(UIAHandler, "UIA_ListControlTypeId", 50008)


def _inside_messages(obj, max_depth=8):
    """Whether obj lies in a chat's Messages list. Raw UIA parent walk, no NVDA objects are created
    (usable while NVDA is still building obj).
    None when it cannot be told: the tree could not be read, or no list holds obj at all. Unigram 13.3
    reports some messages on the screen right under its window, without their list item and list
    (reports from users, December 2026)."""
    element = getattr(obj, "UIAElement", None)
    if element is None:
        return None
    in_a_list = False
    try:
        walker = UIAHandler.handler.baseTreeWalker
        for _i in range(max_depth + 1):
            if (element.CurrentAutomationId or "") == "Messages":
                return True
            if element.CurrentControlType == _UIA_ListControlTypeId:
                in_a_list = True
            element = walker.GetParentElement(element)
            if not element:
                break
    except Exception:
        return None
    return False if in_a_list else None


# Running a context menu command (Enter = Reply, Backspace = Edit, Alt+F, ...), from PR #18
_CONTEXT_MENU_STEP_DELAY_MS = 20
_CONTEXT_MENU_NAVIGATION_DELAY_MS = 250
_CONTEXT_MENU_NAVIGATION_LIMIT = 10
_CONTEXT_MENU_OPEN_TIMEOUT_MS = 10000
_CONTEXT_MENU_ACTIVITY_TIMEOUT_MS = 3000


def _walk_bounded_descendants(root, max_nodes=20):
    try: pending = list(root.children or ())
    except Exception: pending = []
    visited = 0
    while pending and visited < max_nodes:
        node = pending.pop(0)
        visited += 1
        yield node
        try: pending.extend(node.children or ())
        except Exception: pass


def _menu_item_has_icon(item, icons):
    """icons is a tuple of glyphs; the glyph can be the item's first child or nested deeper."""
    for node in (item, *_walk_bounded_descendants(item)):
        try: name = str(node.name or "")
        except Exception: continue
        if name and any(icon and icon in name for icon in icons):
            return True
    return False


def _find_context_menu_command(obj, icons):
    """Returns (command item or None, siblings of the focused item)."""
    try:
        parent = obj.parent
        siblings = list(parent.children or ()) if parent is not None else []
    except Exception:
        return None, []
    for item in siblings:  # the 5.4 rule: the glyph is the item's first child
        first_child = _relative(item, "firstChild")
        if first_child is not None and getattr(first_child, "name", None) in icons:
            return item, siblings
    for item in siblings:  # current templates can nest the glyph deeper
        if _menu_item_has_icon(item, icons):
            return item, siblings
    return None, siblings


# The "3 / 10" counter next to the chat's message search field (from PR #18)
_SEARCH_RESULT_COUNTER_RE = re.compile(r"^\s*(\d+)\s*/\s*(\d+)\s*$")
_SEARCH_RESULT_COUNTER_SIBLING_LIMIT = 6


def _parse_search_result_counter(obj):
    """Returns (current, total) for Unigram's search counter UIA object."""
    try:
        text = obj.name or obj.value or ""
    except Exception:
        return None
    match = _SEARCH_RESULT_COUNTER_RE.fullmatch(str(text))
    if not match:
        return None
    return tuple(map(int, match.groups()))


# Selection mode of messages (from PR #18)
_MESSAGE_SELECTION_BAR_AUTOMATION_IDS = ("ButtonForward", "ButtonReport")
_SELECTION_POLL_DELAY_MS = 50
_SELECTION_POLL_LIMIT = 10
# TreeScope_Children from UIAutomationClient.h
_TreeScope_Children = getattr(UIAHandler, "TreeScope_Children", 2)


def _is_message_selection_bar_shown(messages):
    """The chat's selection bar (Forward / Report buttons next to the message list) exists only in
    selection mode: Unigram collapses it otherwise, and a collapsed element has no UIA element."""
    try:
        handler = UIAHandler.handler
        client = handler.clientObject
        parent = handler.baseTreeWalker.GetParentElement(messages.UIAElement)
        if not parent:
            return False
        condition = None
        for automation_id in _MESSAGE_SELECTION_BAR_AUTOMATION_IDS:
            button = client.CreatePropertyCondition(_UIA_AutomationIdPropertyId, automation_id)
            condition = button if condition is None else client.CreateOrCondition(condition, button)
        return bool(parent.FindFirst(_TreeScope_Children, condition))
    except Exception:
        return False


def _album_item_has_title(item):
    """A song or a file in an album has a "Title" (since Unigram 13.0 inside the item's "Button");
    a photo or a video has none."""
    first_child = _relative(item, "firstChild")
    nodes = (item, first_child) if getattr(first_child, "UIAAutomationId", "") == "Button" else (item,)
    for node in nodes:
        try:
            if any(getattr(child, "UIAAutomationId", "") == "Title" for child in node.children or ()):
                return True
        except Exception:
            pass
    return False


def _file_title_text(title):
    """A "Title" text with the file extension Unigram shows beside it.

    SharedFileCell (the files of a chat's profile), DocumentContent and AudioContent split a file
    name at its last dot: "jfw_vlc." in Title and "exe" in a "TitleTrim" text right after it, so
    that a long name is cut before the extension. Title alone loses the extension (6.1.6beta2)."""
    try:
        text = title.name or ""
    except Exception:
        return ""
    trim = _relative(title, "next")
    if text and getattr(trim, "UIAAutomationId", "") == "TitleTrim":
        try:
            text += trim.name or ""
        except Exception:
            pass
    return text


# A list item that Unigram does not name itself is named after its data object: .NET Native's
# "EETypeRva…", a class name, or a TDLib dump such as "forumTopic {" or "premiumFeature… {".
_RAW_ITEM_NAME = re.compile(r"^(?:EETypeRva|(?:Telegram|Unigram)\.[\w.`]+$|[a-z][A-Za-z0-9]* \{)")


def _is_raw_item_name(name):
    """Whether a list item has no name of its own (empty, or the name of its data object)."""
    name = (name or "").strip()
    return not name or bool(_RAW_ITEM_NAME.match(name))


def _is_inside(obj, ancestor, max_depth=4):
    """Whether obj is ancestor or lies in it. Raw UIA parent walk."""
    element = getattr(obj, "UIAElement", None)
    target = getattr(ancestor, "UIAElement", None)
    if element is None or target is None:
        return False
    try:
        client = UIAHandler.handler.clientObject
        walker = UIAHandler.handler.baseTreeWalker
        for _i in range(max_depth + 1):
            if client.CompareElements(element, target):
                return True
            element = walker.GetParentElement(element)
            if not element:
                return False
    except Exception:
        pass
    return False


# Parts of a message that hold its text. Unigram 12.7 renamed the poll question "Question" to "QuestionText";
# "RecognizedText" is a voice message converted to text.
_MESSAGE_TEXT_AUTOMATION_IDS = ("TextBlock", "Message", "Question", "QuestionText", "RecognizedText")


# A child of a message or a chat as the focus handlers read it; element is its UIA element
_ChildPart = namedtuple("_ChildPart", ("automation_id", "is_link", "name", "element"))
# What a request for the children of a row brings (_child_parts)
_child_parts_request = None


def _child_parts(obj):
    """The children of a row of a list (of a message: texts, buttons, the header, a link preview...).
    A row is read every time the focus moves, so all its children are asked of Unigram in one request:
    walking them as NVDA objects (firstChild, next) asked for each in turn and made an object of each,
    6-58 ms a message."""
    global _child_parts_request
    try:
        if _child_parts_request is None:
            request = UIAHandler.handler.clientObject.CreateCacheRequest()
            for property_id in (_UIA_AutomationIdPropertyId, _UIA_ControlTypePropertyId, _UIA_NamePropertyId):
                request.AddProperty(property_id)
            request.TreeScope = _TreeScope_Children
            # The same children as NVDA's firstChild and next give
            request.TreeFilter = UIAHandler.handler.baseTreeWalker.Condition
            _child_parts_request = request
        children = obj.UIAElement.BuildUpdatedCache(_child_parts_request).GetCachedChildren()
        elements = [children.GetElement(index) for index in range(children.Length if children else 0)]
        return [
            _ChildPart(
                element.CachedAutomationId or "",
                element.CachedControlType == _UIA_HyperlinkControlTypeId,
                element.CachedName or "",
                element,
            )
            for element in elements
        ]
    except Exception:
        log.debugWarning("Unigram: children of %r" % obj, exc_info=True)
        return []


def _is_message_file_button_part(part):
    """Tell whether a child read by _child_parts is the FileButton of a message's content
    (see _is_message_file_button)."""
    try:
        return part.automation_id in _MESSAGE_FILE_BUTTON_IDS and part.element.CachedControlType == _UIA_ButtonControlTypeId
    except Exception:
        return False


def _child_part_object(part):
    """The NVDA object of a child read by _child_parts, for the few that are opened further.
    NVDA's objects need the properties of its own cache request, which _child_parts does not ask for."""
    try:
        return UIA(UIAElement=part.element.BuildUpdatedCache(UIAHandler.handler.baseCacheRequest))
    except Exception:
        log.debugWarning("Unigram: object of %r" % (part,), exc_info=True)
        return None


def _first_child_automation_id(element):
    """The automation id of the first child of a UIA element, "" when there is none."""
    try:
        child = UIAHandler.handler.baseTreeWalker.GetFirstChildElement(element)
        return (child.CurrentAutomationId or "") if child else ""
    except Exception:
        return ""


def _message_text(obj):
    """All text parts of a message joined (from PR #18), or "" when the message has no text."""
    texts = []
    try: children = obj.children
    except Exception: children = []
    for item in children:
        try:
            if item.UIAAutomationId not in _MESSAGE_TEXT_AUTOMATION_IDS: continue
            text = (item.name or "").strip().replace("\u200d", "")
        except Exception:
            continue
        if text and text not in texts:
            texts.append(text)
    return "\n\n".join(texts)


def _get_end_of_chat_sound_path():
    """Return the user override when present, otherwise the bundled sound."""
    try:
        custom_sound = os.path.join(
            globalVars.appArgs.configPath,
            _END_OF_CHAT_CUSTOM_SOUND_FILENAME,
        )
        if os.path.isfile(custom_sound):
            return custom_sound
    except Exception:
        # Falling back to the bundled asset keeps this non-essential notification
        # from affecting message navigation if the configuration path is unavailable.
        pass
    return os.path.join(baseDir, _END_OF_CHAT_SOUND_FILENAME)

def play_end_of_chat_sound():
    """Play the optional notification that indicates the last chat message."""
    if not conf.get("play_end_of_chat_sound"):
        log.debug("End-of-chat sound is disabled in UnigramPlus settings")
        return False
    try:
        sound_path = _get_end_of_chat_sound_path()
        log.debug("Playing end-of-chat sound from %r", sound_path)
        # Match RussianMod's proven playback path. NVDA's global file wave player
        # can be preempted by speech-related sounds before this short cue is heard.
        winsound.PlaySound(sound_path, winsound.SND_FILENAME | winsound.SND_ASYNC)
        return True
    except Exception:
        log.debug("Could not play end-of-chat sound", exc_info=True)
        return False

def _normalized_text(text):
    try: text = text or ""
    except Exception: text = ""
    return str(text).translate(_APP_MODULE_NAME_IGNORED_CHARS).strip().casefold()

def is_unigram_app_module(appModule):
    if not appModule:
        return False
    values = (
        getattr(appModule, "productName", ""),
        getattr(appModule, "appName", ""),
        getattr(appModule, "appPath", ""),
    )
    return any("unigram" in _normalized_text(value) for value in values)

def _find_ancestor_by_automation_id(obj, automation_ids, max_depth=6):
    """Find a named UIA ancestor without materializing any sibling subtrees.

    A found ancestor is memoized per object. A miss is never remembered: this
    runs while NVDA is still constructing the object, where the answer can be
    temporarily wrong, and remembering it left a realized message permanently
    unrecognized, which silently disabled every message-only shortcut on it.
    """
    class RawAncestor:
        """A UIA ancestor identified without building an NVDA object for it."""

        def __init__(self, automation_id):
            self.UIAAutomationId = automation_id

    def raw_walk():
        """Walk the UIA element parents directly.

        NVDA's own parent chain is not always usable while it is still
        constructing an object, which is exactly when overlay selection asks
        this question, and an answer of "no ancestor" there permanently decided
        what a message could do. The raw element chain is available
        immediately, and walking it is also cheaper, because no NVDA object is
        created for any ancestor.
        """
        try:
            import UIAHandler
            element = getattr(obj, "UIAElement", None)
            if element is None:
                return None
            walker = UIAHandler.handler.baseTreeWalker
            for _ in range(max_depth + 1):
                try:
                    automation_id = element.CurrentAutomationId or ""
                except Exception:
                    return None
                if automation_id in automation_ids:
                    return RawAncestor(automation_id)
                try:
                    element = walker.GetParentElement(element)
                except Exception:
                    return None
                if not element:
                    return None
        except Exception:
            return None
        return None

    start = obj
    raw = raw_walk()
    if raw is not None:
        return raw
    cache_key = "_upAncestorCache"
    memo = None
    try:
        memo = getattr(start, cache_key, None)
        if memo is None:
            memo = {}
            setattr(start, cache_key, memo)
        key = (tuple(automation_ids), max_depth)
        if key in memo:
            return memo[key]
    except Exception:
        memo = None
    result = None
    seen = set()
    for _ in range(max_depth + 1):
        if not obj or id(obj) in seen:
            break
        seen.add(id(obj))
        try:
            automation_id = obj.UIAAutomationId
        except Exception:
            automation_id = ""
        if automation_id in automation_ids:
            result = obj
            break
        try:
            # ChatsList, Messages and the call surfaces all live below the window,
            # so there is nothing left to find once the walk reaches it.
            if obj.role == Role.WINDOW:
                break
        except Exception:
            pass
        try:
            obj = obj.parent
        except Exception:
            break
    if memo is not None and result is not None:
        try: memo[(tuple(automation_ids), max_depth)] = result
        except Exception: pass
    return result

def _is_chat_list_item(obj):
    """Recognize a chat row through Unigram's stable ChatsList boundary."""
    def probe():
        try:
            if obj.role != Role.LISTITEM:
                return False
            # Almost every chat row is a direct child of the list; check that before
            # paying for a walk that would otherwise run to its full depth on a miss.
            if str(getattr(obj.parent, "UIAAutomationId", "") or "") == "ChatsList":
                return True
            return _find_ancestor_by_automation_id(obj, ("ChatsList",), max_depth=8) is not None
        except Exception:
            return False

    try:
        if getattr(obj, "_upIsChatItem", False):
            return True
    except Exception:
        return probe()
    result = probe()
    if result:
        try: obj._upIsChatItem = True
        except Exception: pass
    return result

def _is_video_record_mode(button):
    """Tell whether Unigram's record button records video, or None if unreadable.

    ChatRecordButton is a toggle button that is on in video mode
    (ChatRecordButton.Mode), which NVDA reports as pressed.
    """
    try:
        return State.PRESSED in button.states
    except Exception:
        return None

def _raw_uia_property(element, property_id):
    """Read one raw UIA property without assuming the element has a cache."""
    if property_id is None:
        return None
    for method_name, arguments in (
        ("GetCachedPropertyValueEx", (property_id, True)),
        ("GetCurrentPropertyValueEx", (property_id, True)),
        ("GetCurrentPropertyValue", (property_id,)),
    ):
        try:
            return getattr(element, method_name)(*arguments)
        except Exception:
            continue
    return None

def _is_file_button(obj):
    """Tell whether a button is Unigram's FileButton.

    In a message it is the only button with a UIA Value, the file's download or
    upload progress, so the Value pattern tells it apart when it has no
    AutomationId.
    """
    try:
        import UIAHandler
        available = _raw_uia_property(
            obj.UIAElement,
            UIAHandler.UIA.UIA_IsValuePatternAvailablePropertyId,
        )
    except Exception:
        return False
    return available is True

def _is_message_file_button(obj):
    """Tell whether a child of a message is the FileButton of its content."""
    try:
        return obj.role == Role.BUTTON and (obj.UIAAutomationId or "") in _MESSAGE_FILE_BUTTON_IDS
    except Exception:
        return False

def _subtitle_progress(text):
    """Read a transfer or playback position from a media message's Subtitle.

    Returns the progress as Unigram shows it and its total, or None. Runs of
    spaces are collapsed, since Unigram pads the done part of a KB transfer.
    """
    if not text:
        return None
    text = str(text)
    match = _TRANSFER_PROGRESS_RE.search(text) or _PLAYBACK_POSITION_RE.search(text)
    if not match:
        return None
    return " ".join(match.group(0).split()), " ".join(match.group(1).split())

def _transfer_percentage(button):
    """Return how far a FileButton's transfer is, or None when none is running.

    Its UIA Value is 0% before a download and 100% once the file is there.
    While a transfer runs Unigram keeps it at 5% or more.
    """
    percentage = File_transfer_progress_tracking._parse_percentage(
        File_transfer_progress_tracking._read_fresh_value(button)
    )
    if percentage is None or not 0 < percentage < 100:
        return None
    return percentage

def _file_button_progress(buttons):
    """Find what a message's FileButtons show about a transfer.

    Unigram 12.x put a file's Subtitle beside its button, so it was a child of
    the message. Since 13.0 it is inside the content's FileButton, and inside
    the "Overlay" FileButton for a video, so only those buttons are opened,
    never the rest of the message. Returns the progress, its total and the
    button that is transferring. Where Unigram shows no sizes, as for a photo
    or a video it streams, the progress is that button's percentage. A song's
    playback position comes with no button.
    """
    progress = None
    inner_buttons = []
    for button in buttons:
        try: children = tuple(button.children or ())
        except Exception: children = ()
        for child in children:
            automation_id = _relative(child, "UIAAutomationId")
            if automation_id == "Subtitle":
                progress = progress or _subtitle_progress(_relative(child, "name"))
            elif automation_id in _INNER_FILE_BUTTON_IDS and _relative(child, "role") == Role.BUTTON:
                inner_buttons.append(child)
    for button in inner_buttons:
        if progress:
            break
        try: children = tuple(button.children or ())
        except Exception: children = ()
        for child in children:
            if _relative(child, "UIAAutomationId") == "Subtitle":
                progress = _subtitle_progress(_relative(child, "name"))
                if progress:
                    break
    # An inner button carries the download of a video or of a streamed song.
    for button in inner_buttons + list(buttons):
        percentage = _transfer_percentage(button)
        if percentage is not None:
            if not progress:
                progress = (_("%d percent") % percentage, None)
            return progress[0], progress[1], button
    if not progress:
        return None, None, None
    return progress[0], progress[1], None

def _drop_transfer_total(name, total, end=0):
    """Remove Unigram's own copy of a transfer's total from a message's name.

    Unigram names a file, song or video message "file name, caption, size, "
    (Automation.GetSummary), a song's duration coming before its size, and then
    adds when it was sent. The total is the last field of its own before that
    (``end``, where the add-on found "Sent at" or "Received at"), so the same
    text in a file name, a title or a caption stays. Returns the name and how
    many characters went, to move ``end`` by.
    """
    if not name or not total:
        return name, 0
    limit = end if 0 < end <= len(name) else len(name)
    matches = list(re.finditer(r"(?:^|(?<=, ))" + re.escape(total) + r"(?=, |$)", name[:limit]))
    if not matches:
        return name, 0
    begin, stop = matches[-1].span()
    if name.startswith(", ", stop): stop += 2
    elif name[:begin].endswith(", "): begin -= 2
    return name[:begin] + name[stop:], stop - begin

def _put_transfer_progress_first(name, progress, after=""):
    """Say a file's transfer progress before the rest of a message.

    The sender's name the add-on can put first (``after``) stays first, as
    before. Calling it again on the result changes nothing.
    """
    if not name or not progress:
        return name
    start = len(after) if after and name.startswith(after) else 0
    if name.startswith(progress, start):
        return name
    return name[:start] + progress + ", " + name[start:]

def _is_chat_list_selection_mode(chat):
    """Tell whether the chat list that holds this chat is in selection mode.

    Select in a chat's context menu (ChatListViewModel.SelectChat) switches
    ChatsList to ListViewSelectionMode.Multiple, and WinUI's list then reports
    CanSelectMultiple through its UIA Selection pattern. Outside selection mode
    the list is Single, or None in a narrow window, and the open chat is the
    selected one, so the chat's own state cannot tell.
    """
    try:
        import UIAHandler
        element = chat.UIAElement
        walker = UIAHandler.handler.baseTreeWalker
        for _ in range(_CHAT_LIST_ANCESTOR_DEPTH):
            element = walker.GetParentElement(element)
            if not element:
                return False
            if element.CurrentAutomationId == "ChatsList":
                can_select_multiple = element.GetCurrentPropertyValue(
                    UIAHandler.UIA.UIA_SelectionCanSelectMultiplePropertyId
                )
                return can_select_multiple is True
    except Exception:
        pass
    return False

def _is_chat_selected(chat):
    """Tell whether a chat is picked in the chat list's selection mode.

    Unselecting the last chat ends selection mode, and WinUI then keeps that
    chat as the list's single selection, so its own state still says selected.
    Returns None when the state is unreadable, as _is_selected does.
    """
    selected = _is_selected(chat)
    if not selected:
        return selected
    return _is_chat_list_selection_mode(chat)

def _chat_title_text(text):
    """Return a chat header's title as it is said, without Unigram's glyphs.

    A secret chat's title starts with a lock glyph and a no-break space
    (ChatView.UpdateChatTitle, Icons.LockClosedFilled14).
    """
    try: text = text or ""
    except Exception: text = ""
    return _PRIVATE_USE_GLYPHS_RE.sub("", str(text)).strip()

def _without_status_field(name, texts, title=""):
    """Remove a status such as "Pinned" or "Muted" from a chat row's name.

    Unigram builds the name from comma-separated fields: the chat type, the
    title, then each status (ChatCell: AccDescrPremium, AccDescrVerified,
    Online, AccDescrChatPinned, AccDescrNotificationsMuted), then the last
    message. So only a whole field after the title is removed, and only the
    first one: the same word inside the title or the last message stays.
    """
    if not name:
        return name
    wanted = {str(text).strip().casefold() for text in texts if text}
    head, tail = "", name
    position = name.find(title) if title else -1
    if position >= 0:
        head, tail = name[:position + len(title)], name[position + len(title):]
    fields = tail.split(", ")
    for index, field in enumerate(fields):
        if index == 0 and head:
            # What follows the title before its first comma is not a field of its own
            continue
        if field.strip().casefold() in wanted:
            del fields[index]
            return head + ", ".join(fields)
    return name


# How Unigram titles the composer header of a reply in English, the language it falls back to:
# Strings.ReplyToQuote "Reply to quote from {0}" and Strings.ReplyTo "Reply to {0}" (MessageReferenceBase)
_REPLY_TITLE_PREFIXES = ("Reply to quote from ", "Reply to ")


def _reply_field_name(title):
    """Name the message field after the person a reply goes to (6.1.8beta1).

    ``title`` is the title of the composer header, Unigram's "Reply to <sender>"
    with the sender of the message replied to (GetFromLabel: a user's full name,
    a chat's title). In English, the language Unigram falls back to, the add-on
    says it in its own words; in another language Unigram's own title is used.
    Returns "" when there is no title.
    """
    title = (title or "").strip()
    if not title:
        return ""
    for prefix in _REPLY_TITLE_PREFIXES:
        person = title[len(prefix):].strip() if title.startswith(prefix) else ""
        if person:
            # Translators: the name of the message edit field while replying to a message. %s is who wrote the message being replied to.
            return _("Reply to %s") % person
    return title


def _composer_reply_title(glyph):
    """The title of the composer header's reply ("Reply to <sender>"), or "".

    The header's MessageReply, "ComposerHeaderReference", is a hyperlink just
    before the header's glyph; Unigram names it "<title>: <text>", and its
    "TitleLabel" child holds the title alone, which is used first because a
    sender's name may hold ": " too.
    """
    reference = _relative(glyph, "previous")
    for step in range(3):
        if reference is None or _relative(reference, "UIAAutomationId") == "ComposerHeaderReference": break
        reference = _relative(reference, "previous")
    if reference is None:
        return ""
    try: children = tuple(reference.children or ())
    except Exception: children = ()
    title = next((child for child in children if _relative(child, "UIAAutomationId") == "TitleLabel"), None)
    text = _relative(title, "name") or ""
    if not text:
        name = _relative(reference, "name") or ""
        text = name.split(": ", 1)[0] if ": " in name else ""
    return text.strip()


# Other words for "Pinned" that Unigram may say: its AccDescrChatPinned comes from Telegram's language
# packs, and the Chinese catalogs keep this fork's wording, which Telegram's may not share
_PINNED_STATUS_WORDS = ("Pinned", "已置頂", "已釘選", "置頂", "已置顶", "置顶")


def _pinned_chat_name(name, title, position, find_pinned_icon, label="Pinned"):
    """A chat row's name with "Pinned" where the settings put it.

    Since Unigram 13.2.2 (78f91defc) a pinned chat's name says "Pinned" itself,
    after the title and its statuses (ChatCell: AccDescrChatPinned), also while
    unread messages hide the pin icon. ``position`` "unigram" keeps it there;
    "end" puts it at the end of the name, as UnigramPlus 6.1.7 does; "none"
    leaves it out. A pinned row that Unigram does not call pinned (a forum
    topic, a Saved Messages topic, Unigram before 13.2.2) is told by its
    "PinnedIcon" and gets "Pinned" at the end in both positions.
    ``find_pinned_icon`` is only called then, since it searches the row.
    """
    without = _without_status_field(name, (label,) + _PINNED_STATUS_WORDS, title)
    said_by_unigram = without != name
    if position == "none":
        return without
    if position == "unigram" and said_by_unigram:
        return name
    if not (said_by_unigram or find_pinned_icon()):
        return without
    without = (without or "").strip(", ")
    return without + ", " + label if without else label


def _message_field_name(chat, state="", reply_title=""):
    """Name the message field after where its message goes, as LINE MR does.

    ``state`` is "reply" or "edit" while the composer replies to or edits a
    message. A reply names the person it goes to, from the composer header's
    ``reply_title``, not the chat (6.1.8beta1); "Editing" comes first.
    """
    if state == "reply":
        return _reply_field_name(reply_title) or _("Reply")
    parts = [_("Editing")] if state == "edit" else []
    if chat:
        # Translators: the name of the message edit field. %s is the open chat's name, or the topic's name in a forum topic.
        parts.append(_("Message to %s") % chat)
    return ", ".join(parts)


class File_transfer_progress_tracking:
    # Unigram 12.7 exposes file transfer progress on FileButton's UIA Value
    # pattern while the control type is Button, not ProgressBar. Handle value
    # changes directly and poll only a directly focused transfer control when
    # Unigram does not raise a fresh event. Never search the focused message tree
    # from this recurring callback: some XAML controls block for seconds while
    # exposing their parent or children. Sampling runs on the shared background
    # poller, so a slow provider cannot stall NVDA's event loop, and the
    # announcement itself is queued back onto the main thread.
    active = False
    interval = .35
    app = None
    _scheduled = False
    _generation = 0
    _step = 10
    _last_value = {}  # key -> (percentage, fresh_val_str)
    _last_logged_id = None
    # A transfer button inside the focused message, with that message.
    _watched = None
    _candidate_automation_ids = ("Button", "Download", "Overlay")
    _candidate_roles = (Role.LINK, Role.BUTTON)

    @classmethod
    def _read_fresh_value(cls, obj):
        # Force a fresh value lookup. NVDAObjects.UIA caches Value property and
        # only invalidates it when the focused element raises ValueProperty changes.
        # Unigram's FileButton does not always raise those events, so we ask UIA
        # for the current value directly to avoid getting a stale percentage.
        try:
            import UIAHandler  # local import: UIAHandler may be unavailable at module load time
            elem = getattr(obj, "UIAElement", None)
            if elem is not None:
                try:
                    v = elem.GetCurrentPropertyValueEx(UIAHandler.UIA.UIA_ValueValuePropertyId, True)
                    if v is not None: return str(v)
                except Exception: pass
        except Exception: pass
        try: return obj.value or ""
        except Exception: return ""

    @classmethod
    def _parse_percentage(cls, val):
        if val is None: return None
        text = str(val).strip().replace("\0", "")
        if not text: return None
        match = re.search(r"[-+]?\d+(?:[\.,]\d+)?", text)
        if not match: return None
        try: percentage = int(float(match.group(0).replace(",", ".")))
        except (TypeError, ValueError): return None
        if percentage < 0 or percentage > 100: return None
        return percentage

    @classmethod
    def _get_automation_id(cls, obj):
        try: return getattr(obj, "UIAAutomationId", "") or ""
        except Exception: return ""

    @classmethod
    def _is_transfer_button(cls, obj):
        try: role = obj.role
        except Exception: return False
        return (
            role in cls._candidate_roles
            and cls._get_automation_id(obj) in cls._candidate_automation_ids
            and cls._is_inside_messages(obj)
        )

    @classmethod
    def _is_inside_messages(cls, obj):
        # Memoized and window-bounded: this predicate is reached for every button
        # and link NVDA materializes, including outside the message history.
        return _find_ancestor_by_automation_id(obj, ("Messages",), max_depth=10) is not None

    @classmethod
    def _is_unigram_object(cls, obj):
        try: return is_unigram_app_module(getattr(obj, "appModule", None))
        except Exception: return False

    @classmethod
    def _is_visible(cls, obj):
        try:
            location = obj.location
            return bool(location and location.width and location.height)
        except Exception:
            return True

    @classmethod
    def _is_in_foreground(cls, obj):
        try:
            if not obj or not obj.isInForeground:
                return False
        except Exception:
            try:
                foreground = api.getForegroundObject()
                return bool(
                    foreground
                    and getattr(foreground, "windowHandle", None)
                    and getattr(foreground, "windowHandle", None) == getattr(obj, "windowHandle", None)
                )
            except Exception:
                return False
        return True

    @classmethod
    def _get_key(cls, obj):
        aid = cls._get_automation_id(obj)
        elem = getattr(obj, "UIAElement", None)
        if elem is not None:
            try: return ("runtime", tuple(elem.GetRuntimeId()), aid)
            except Exception: pass
        try:
            location = obj.location
            if location:
                return ("location", getattr(obj, "windowHandle", 0), aid, location.left, location.top, location.width, location.height)
        except Exception: pass
        return ("object", getattr(obj, "windowHandle", 0), aid, id(obj))

    @classmethod
    def _format_percentage(cls, percentage):
        return _("%d percent") % percentage

    @classmethod
    def _get_step(cls):
        try: step = int(conf.get("fileTransferProgressInterval"))
        except (TypeError, ValueError): step = cls._step
        return max(1, min(100, step))

    @classmethod
    def handle_progress(cls, obj, speak_first=False, known_transfer_button=False):
        if conf.get("voicingPerformanceIndicators") == "none": return False
        if not cls._is_unigram_object(obj): return False
        if not cls._is_in_foreground(obj): return False
        # A watched button was checked once in watch(): the check walks UIA
        # parents on every call, which a recurring poll must not repeat.
        if not known_transfer_button and not cls._is_transfer_button(obj): return False
        val = cls._read_fresh_value(obj)
        percentage = cls._parse_percentage(val)
        if percentage is None: return False
        key = cls._get_key(obj)
        prev = cls._last_value.get(key)
        last_pct = prev[0] if prev else None
        should_speak = False
        if last_pct is None:
            should_speak = speak_first and percentage > 0
        elif percentage != last_pct and percentage > 0:
            # Back to 0% is a canceled transfer, which Unigram says itself by
            # renaming the button to Download.
            if percentage == 100 or last_pct == 0 or abs(percentage - last_pct) >= cls._get_step():
                should_speak = True
        if last_pct is None or should_speak or percentage == 0:
            # The step counts from the last percentage said, not the last one
            # read, or a transfer read every 0.35 s would never get a full step.
            cls._last_value[key] = (percentage, val)
        if len(cls._last_value) > 128:
            cls._last_value.pop(next(iter(cls._last_value)), None)
        if should_speak:
            try: log.debug("File_transfer_progress_tracking: announcing %d%%" % percentage)
            except: pass
            queueHandler.queueFunction(queueHandler.eventQueue, speech.speakMessage, cls._format_percentage(percentage))
        if percentage == 100 and not cls._following_another(key):
            # A completed transfer is terminal for this polling session. A future
            # transfer starts a new session from its value-change or focus event.
            # Another file finishing does not end the one still followed (6.1.8beta1).
            cls.stop()
        return True

    @classmethod
    def _following_another(cls, key):
        """Whether a transfer other than the one with this key is still followed.

        Any FileButton's value change reaches handle_progress, so a file that
        finishes elsewhere in the chat must not stop the poll that follows the
        focused message's file or a focused transfer button, which may raise no
        value change of its own.
        """
        try:
            focus = api.getFocusObject()
            if focus is None:
                return False
            focus_key = cls._get_key(focus)
            if focus_key == key:
                return False
            watched = cls._watched
            if watched is not None:
                button, message = watched
                if cls._get_key(button) != key and cls._get_key(message) == focus_key:
                    return True
            return cls._is_transfer_button(focus) and cls._is_visible(focus)
        except Exception:
            return False

    @classmethod
    def tick(cls):
        if not cls.active: return
        try:
            obj = api.getFocusObject()
            if obj is None: return
            if not cls._is_unigram_object(obj):
                cls._last_logged_id = None
                return
            if not cls._is_in_foreground(obj):
                cls._last_logged_id = None
                return
            if conf.get("voicingPerformanceIndicators") == "none": return
            # The old fallback searched every descendant of the focused message on
            # every tick. Reply-markup and rich-message XAML providers can take
            # several seconds to answer those tree requests. A transfer control is
            # focusable, so polling the focus itself preserves the user-facing path
            # without touching unrelated UIA objects.
            if not cls._is_transfer_button(obj) or not cls._is_visible(obj):
                cls._poll_watched(obj)
                return
            # Log once per focused object so we can verify detection without spam.
            obj_id = id(obj)
            if cls._last_logged_id != obj_id:
                cls._last_logged_id = obj_id
                try:
                    log.debug(
                        "File_transfer_progress_tracking: tracking aid=%r role=%r value=%r"
                        % (cls._get_automation_id(obj), obj.role, cls._read_fresh_value(obj))
                    )
                except: pass
            cls.handle_progress(obj, speak_first=True)
        except Exception as e:
            try: log.debug("File_transfer_progress_tracking error: %r" % e)
            except: pass
        finally:
            cls._schedule_next()

    @classmethod
    def watch(cls, button, message):
        """Follow a transfer shown in a message while the focus stays on it.

        Since Unigram 13.0 a message's content is its FileButton, and Space
        downloads a file while the focus stays on the message, so the tick never
        sees a focused transfer button. It reads this one known button instead,
        and still never searches a message's tree.
        """
        if button is None or message is None:
            return
        if conf.get("voicingPerformanceIndicators") == "none":
            return
        # Checked here once, so that the poll only reads the button's value.
        if not cls._is_transfer_button(button):
            return
        cls._watched = (button, message)
        cls.start()

    @classmethod
    def _poll_watched(cls, focus):
        watched = cls._watched
        if watched is None:
            return
        button, message = watched
        if cls._get_key(focus) != cls._get_key(message):
            # The focus moved on. Coming back to the message watches it again.
            cls._watched = None
            return
        # The first reading is kept quiet: the message already said its progress.
        cls.handle_progress(button, known_transfer_button=True)

    @classmethod
    def _scheduled_tick(cls, generation):
        if generation != cls._generation:
            return
        cls._scheduled = False
        cls.tick()

    @classmethod
    def _schedule_next(cls):
        if not cls.active or cls._scheduled:
            return
        try:
            generation = cls._generation
            cls._scheduled = True
            _BackgroundPoller.schedule(
                "File_transfer_progress_tracking",
                cls.interval,
                lambda: cls._scheduled_tick(generation),
            )
        except Exception as e:
            cls._scheduled = False
            cls.active = False
            try: log.debug("Could not schedule file-transfer progress tracking: %r" % e)
            except Exception: pass

    @classmethod
    def start(cls):
        if cls.active: return
        cls._generation += 1
        cls.active = True
        cls._last_value = {}
        cls._last_logged_id = None
        try: log.debug("File_transfer_progress_tracking started (mode=%s)" % conf.get("voicingPerformanceIndicators"))
        except Exception: pass
        cls._schedule_next()

    @classmethod
    def stop(cls):
        cls.active = False
        cls._generation += 1
        cls._scheduled = False
        _BackgroundPoller.cancel("File_transfer_progress_tracking")
        cls._last_value = {}
        cls._last_logged_id = None
        cls._watched = None

class File_transfer_progress_button:
    def event_valueChange(self):
        if conf.get("voicingPerformanceIndicators") == "none":
            return
        percentage = File_transfer_progress_tracking._parse_percentage(
            File_transfer_progress_tracking._read_fresh_value(self)
        )
        if percentage is not None and percentage < 100 and not File_transfer_progress_tracking.active:
            File_transfer_progress_tracking.start()
        if File_transfer_progress_tracking.handle_progress(self, speak_first=True):
            return
        return super().event_valueChange()


class Audio_and_video_button:
    def script_enter(self, gesture):
        gesture.send()
        if self.UIAAutomationId == "Audio": new_name = self.next.name if self.next else self.name
        elif self.UIAAutomationId == "Video": 
            # TRANSLATORS: Status message when camera is turned on
            glyph = getattr(_relative(self, "firstChild"), "name", "")
            new_name = _("Camera on") if glyph == "\ue964" else _("Camera off") if glyph == "\ue963" else self.name
        def spechState(): message(new_name)
        core.callLater(100, spechState)
    
    def initOverlayClass(self):
        self.bindGesture("kb:Enter", "enter")


class Message_list_item(ListItem):
    selected_media = -1
    media = None
    list_media = []
    UIAAutomationId = "Message_item"
    scriptCategory = "UnigramPlus"
    last_part_in_message = None
    index_last_part_in_message = 0
    # The FileButton downloading or uploading this message's file, found on focus.
    transfer_button = None

    @script(
        # TRANSLATORS: Input help message for announcing the original message that was replied to
        description=_("Announce the original message, the message that was replied to"),
        gesture="kb:leftArrow"
    )
    def script_voice_answer(self, gesture):
        if self.selected_media > 0:
            self.script_next_media(gesture, True)
            return
        answer = next((item for item in self.children if item.UIAAutomationId == "Reply"), None)
        if answer and answer.name == "":
            answer = answer.firstChild
        if scriptHandler.getLastScriptRepeatCount() == 0 and answer: message(answer.name)
        elif scriptHandler.getLastScriptRepeatCount() == 1 and answer: answer.doAction()

    @script(
        # TRANSLATORS: Input help message for showing message text in a popup window
        description=_("Show message text in popup window"),
        gesture="kb:ALT+C"
    )
    def script_show_text_message(self, gesture):
        text = _message_text(self)
        if not text:
            # TRANSLATORS: Message spoken when a message doesn't contain text
            message(_("This message does not contain text"))
            return
        # TRANSLATORS: Title for popup window showing message text
        TextWindow(text, _("message text"), readOnly=False)

    @script(
        # TRANSLATORS: Input help message for opening comments
        description=_("Open comments"),
        gesture="kb:control+ALT+C"
    )
    def script_openComentars(self, gesture):
        targetButton = next((item for item in reversed(self.children) if item.role == Role.LINK and item.UIAAutomationId == "Thread"), False)
        if targetButton:
            # Save the current message to return focus later
            self.appModule.last_message_before_comments = self
            self.appModule.comments_message_index = self.positionInfo["indexInGroup"] if hasattr(self, "positionInfo") and "indexInGroup" in self.positionInfo else None
            self.appModule.comments_message_text = self.name.split('\n')[0][:100] if self.name else None
            self.appModule.comments_message_caret_position = self.appModule.get_caret_position() if hasattr(self.appModule, 'get_caret_position') else None
            targetButton.doAction()
        else: 
            # TRANSLATORS: Message spoken when button to open comments is not found
            message(_("Button to open comments not found"))

    @script(
        # TRANSLATORS: Input help message for editing a message
        description=_("Edit message"),
        gesture="kb:backspace"
    )
    def script_edit_message(self, gesture):
        if self.appModule._is_message_selection_mode(self):
            # In selection mode the menu has no Edit command
            gesture.send()
            return
        self.appModule.activate_option_for_menu((icons_from_context_menu["edit"]), "Messages")
    
    @script(
        # TRANSLATORS: Input help message for replying to a message
        description=_("Reply to message"),
        gesture="kb:enter"
    )
    def script_reply_to_message(self, gesture):
        if self.appModule._is_message_selection_mode(self):
            # In selection mode Enter selects or unselects the message, as Space does in Unigram
            self.appModule._toggle_selection(self)
            return
        self.appModule.activate_option_for_menu((icons_from_context_menu["reply"]), "Messages")

    def event_stateChange(self):
        pending = self.appModule._selection_toggle
        if pending and pending["object"] == self:
            # The new state is announced by _report_selection
            return
        super().event_stateChange()

    def script_next_message(self, gesture):
        # Deliver Down immediately. Reading self.parent.next here could stall NVDA's
        # main thread while Unigram updates its virtualized history, so whether this
        # was the last message is checked afterwards on the background poller, which
        # also plays the end-of-chat sound (5.6.3).
        move_focus_to_text = conf.get("action_when_pressing_up_arrow_in_text_field") == "to_messages"
        app = self.appModule
        gesture.send()
        if conf.get("play_end_of_chat_sound") or move_focus_to_text:
            # The check is tied to this message: moving to another one cancels it.
            app._schedule_end_of_chat_confirmation(self, move_focus_to_text)

    @staticmethod
    def _album_item_name(obj):
        """Photo, video, or a file's/song's title (from PR #18). A file or song shows its "Title".
        Since Unigram 13.4 a photo or video item is named by Unigram itself ("Photo, <caption>",
        "Video, 00:11, 3.6 MB,"), already in the app's language: its type is the part before the first comma.
        Older versions leave the item unnamed and the type is guessed from its children: before 13.0
        a "Subtitle" or "Texture", since 13.0 a "Button" that holds an "Overlay" for a video."""
        first_child = _relative(obj, "firstChild")
        first_child_id = getattr(first_child, "UIAAutomationId", "")
        # TRANSLATORS: Label for photo media type
        if first_child_id == "Subtitle": return _("Photo")
        # TRANSLATORS: Label for video media type
        if first_child_id == "Texture": return _("Video")
        parts = []
        for node in ((obj, first_child) if first_child_id == "Button" else (obj,)):
            try: parts.extend(node.children or ())
            except Exception: pass
        for item in parts:
            try:
                if item.UIAAutomationId == "Title" and item.name: return _file_title_text(item)
            except Exception: pass
        media_type = (getattr(obj, "name", "") or "").split(",", 1)[0].strip()
        if media_type: return media_type
        if first_child_id == "Button":
            ids = {getattr(item, "UIAAutomationId", "") for item in parts}
            return _("Video") if "Overlay" in ids else _("Photo")
        # TRANSLATORS: Generic label for media without specific type
        return _("Media")

    def script_next_media(self, gesture, revers=False):
        self.list_media = self.list_media or [item for item in self.children if item.role == Role.LISTITEM]
        obj = None
        if revers:
            self.selected_media -= 1
            obj = self.list_media[self.selected_media]
        elif self.selected_media < len(self.list_media)-1:
            self.selected_media += 1
            obj = self.list_media[self.selected_media]
        if not obj: return
        self.media = obj
        name = self._album_item_name(obj)
        message(name)
        navigator = _relative(obj, "simpleFirstChild")
        if navigator: api.setNavigatorObject(navigator)

    @script(
        # TRANSLATORS: Input help message for announcing message time and reactions
        description=_("Announces the time a message was sent or received, as well as a list of reactions. Double-clicking toggles the announcement mode for this information."),
        gesture="kb:ALT+W"
    )
    def script_toggle_sounding_message_information(self, gesture):
        if scriptHandler.getLastScriptRepeatCount() == 0:
            message(self.last_part_in_message)
        elif scriptHandler.getLastScriptRepeatCount() == 1:
            conf.set("announce_endthe_message", not conf.get("announce_endthe_message"))
            if conf.get("announce_endthe_message"): 
                # TRANSLATORS: Message spoken when announcement of message time and reactions is enabled
                message(_("Announcement of message time and reactions is enabled."))
            else: 
                # TRANSLATORS: Message spoken when announcement of message time and reactions is disabled
                message(_("Announcement of message time and reactions is disabled."))

    def parse_name(self):
        """Reads from the name the parts the add-on works with: who sent the message and where its
        time and read state begin. Read again on focus when the message had no name yet when NVDA met it."""
        keywords = self.keywords
        name = self.name or ""
        index = name.find(keywords[2])
        index = index if index != -1 else name.find(keywords[3])
        # Without the time marker find() gives -1, which used to cut the last character off the message
        if index < 0: index = 0
        self.index_last_part_in_message = index
        self.last_part_in_message = name[index:] if index else ""
        end_text = name[-200:]
        self.sender_message = "received" if keywords[3] in end_text else "send" if keywords[2] in end_text else ""
        self.end_text = end_text

    def initOverlayClass(self):
        try:
            self.positionInfo = self.parent.positionInfo
        except Exception:
            # A recycled container can briefly have no parent; an exception here would lose the object
            pass
        self.states.discard(State.SELECTABLE)
        self.keywords = keywordsInMessages.get(conf.get("lang"), keywordsInMessages["en"])
        self.parse_name()
        # Bound whatever the setting, so that the end-of-chat sound plays as well and
        # a change of the setting applies to a message that is already shown.
        self.bindGesture("kb:downArrow", "next_message")

    __gestures = {
        "kb:ALT+C": "show_text_message",
        "kb:rightArrow": "next_media",
        "kb:leftArrow": "voice_answer",
        "kb:backspace": "edit_message",
        "kb:enter": "reply_to_message",
    }


class Saved_items:
    # store frequently used window elements in cache for faster access
    _items = {}

    @staticmethod
    def _get_current_window_handle():
        """Return the active window handle when focus represents a normal window.
        On a secure desktop (e.g. a UAC prompt) the focus has no usable window handle,
        which used to raise in the background checks."""
        try:
            window_handle = getattr(api.getFocusObject(), "windowHandle", None)
        except Exception:
            return None
        if isinstance(window_handle, bool) or not isinstance(window_handle, int) or window_handle <= 0:
            return None
        return window_handle

    def get(self, key):
        window_handle = self._get_current_window_handle()
        if window_handle is None:
            return False
        try: return self._items[window_handle][key]
        except: return False

    def save(self, key, obj):
        window_handle = self._get_current_window_handle()
        if window_handle is None:
            return
        if window_handle not in self._items: self._items[window_handle] = {}
        self._items[window_handle][key] = obj


class _BackgroundPoller:
    """Runs the add-on's recurring UIA sampling off NVDA's main loop (taken from PR #18).

    NVDA's main loop also drives speech, braille and keyboard handling, so a UIA
    read issued from core.callLater blocks all of them until Unigram answers.
    Sampling therefore happens on one shared daemon thread, while every
    announcement is handed back to the main thread through queueHandler.

    One shared worker replaces the old "a fresh threading.Timer per sample"
    approach, so a 0.3 second poll no longer creates three threads a second.
    """
    _lock = threading.RLock()
    _wakeup = threading.Event()
    _thread = None
    _jobs = {}  # key -> [due monotonic time, callback]

    @classmethod
    def schedule(cls, key, delay, callback):
        """Runs callback on the poller thread after delay seconds.
        A job with the same key that has not run yet is replaced."""
        with cls._lock:
            cls._jobs[key] = [time.monotonic() + max(0.0, delay), callback]
            if cls._thread is None or not cls._thread.is_alive():
                cls._thread = threading.Thread(
                    target=cls._run,
                    name="UnigramPlusPoller",
                    daemon=True,
                )
                cls._thread.start()
        cls._wakeup.set()

    @classmethod
    def cancel(cls, key):
        with cls._lock:
            cls._jobs.pop(key, None)
        cls._wakeup.set()

    @classmethod
    def _run(cls):
        while True:
            # Clear before reading the queue: a job added from now on always
            # either shows up below or sets the event again before the wait.
            cls._wakeup.clear()
            with cls._lock:
                if not cls._jobs:
                    cls._thread = None
                    return
                now = time.monotonic()
                due = [
                    (key, job[1])
                    for key, job in cls._jobs.items()
                    if job[0] <= now
                ]
                for key, _callback in due:
                    cls._jobs.pop(key, None)
                if due:
                    timeout = 0
                else:
                    timeout = max(0.01, min(job[0] for job in cls._jobs.values()) - now)
            for key, callback in due:
                try:
                    callback()
                except Exception:
                    try: log.debugWarning("UnigramPlus background poll %r failed" % (key,), exc_info=True)
                    except Exception: pass
            if not due:
                cls._wakeup.wait(timeout)


class Periodic_check:
    """Base for periodic checks of Unigram's state.
    tick() runs on the shared background thread (_BackgroundPoller), so a slow answer
    from Unigram does not hold up NVDA's main loop. Anything spoken from tick() must be
    handed to the main thread with queueHandler.queueFunction.
    Each start cancels the previous chain of checks, so two chains never run in parallel."""
    active = False
    pouse = False
    interval = .5
    _generation = 0

    @classmethod
    def tick(cls):
        """Performs one check. Returns True to schedule the next check."""
        raise NotImplementedError

    @classmethod
    def start_ticking(cls):
        cls.stop_ticking()
        cls._schedule(cls._generation)

    @classmethod
    def stop_ticking(cls):
        _BackgroundPoller.cancel(cls._job_key(cls._generation))
        cls._generation += 1

    @classmethod
    def _job_key(cls, generation):
        # Each chain has its own key, so a check of an old chain that is still running
        # cannot replace the scheduled job of a new chain
        return "%s:%d" % (cls.__name__, generation)

    @classmethod
    def _schedule(cls, generation):
        _BackgroundPoller.schedule(cls._job_key(generation), cls.interval, lambda: cls._run_tick(generation))

    @classmethod
    def _run_tick(cls, generation):
        if generation != cls._generation or not cls.active or cls.pouse: return
        try:
            keep_going = cls.tick()
        except Exception:
            log.debugWarning("Error in %s.tick, pausing until the next focus change" % cls.__name__, exc_info=True)
            # event_gainFocus resumes the check when the focus moves in the Unigram window
            cls.pouse = True
            return
        if keep_going and generation == cls._generation: cls._schedule(generation)


class Title_change_tracking(Periodic_check):
    interval = .5
    saved_items = False
    @classmethod
    def tick(cls):
        title = cls.saved_items.get("profile name")
        if not title or not title.isInForeground:
            cls.pouse = True
            return False
        last_profile_name = cls.saved_items.get("last profile name") or ("",)
        if title.childCount > 1 and title.lastChild.name != last_profile_name[-1]:
            if title.firstChild.name == last_profile_name[0]:
                # Announce changes only if these changes are not related to switching to another chat
                text = title.lastChild.name
                queueHandler.queueFunction(queueHandler.eventQueue, message, text)
            new_title = [item.name for item in title.children]
            cls.saved_items.save("last profile name", new_title)
        return True

    @classmethod
    def toggle(cls, saved_items=False):
        if not conf.get("automatically announce activity in chats") or not saved_items:
            cls.saved_items = saved_items
            cls.active = True
            cls.pouse = False
            conf.set("automatically announce activity in chats", True)
            cls.start_ticking()
            return True
        else:
            cls.active = False
            cls.stop_ticking()
            conf.set("automatically announce activity in chats", False)
            return False
    @classmethod
    def restore(cls, saved_items=False):
        cls.pouse = False
        cls.active = True
        cls.saved_items = saved_items
        cls.saved_items.save("last profile name", None)
        cls.start_ticking()


class Chat_update(Periodic_check):
    interval = .3
    app = False
    @classmethod
    def tick(cls):
        try : last_message = cls.app.getMessagesElement().lastChild
        except: last_message = False
        if not last_message or not last_message.isInForeground:
            cls.pouse = True
            return False
        # The first item is the name of the chat in which the last message was recorded
        # The second item is the message index
        last_saved_message = cls.app.saved_items.get("last message") or ("", "")
        # If there is a problem getting the message index, skip this check and wait for the next one.
        # positionInfo is a live UIA read, so it is sampled once per check instead of five times.
        try:
            position_info = last_message.positionInfo
            index_in_group = position_info["indexInGroup"]
            similar_items_in_group = position_info["similarItemsInGroup"]
        except:
            return True
        if index_in_group != last_saved_message[1] and index_in_group == similar_items_in_group:
            try:
                title = cls.app.saved_items.get("profile name").firstChild.name
            except:
                title = False
            keywords = keywordsInMessages.get(conf.get("lang"), keywordsInMessages["en"])
            if ((title == last_saved_message[0]) or not title) and keywords[3] in last_message.name[-60:]:
                text = cls.app.action_message_focus(last_message.firstChild)
                queueHandler.queueFunction(queueHandler.eventQueue, message, text)
            try:
                cls.app.saved_items.save("last message", (title, index_in_group))
            except: pass
        return True

    @classmethod
    def toggle(cls, app=False):
        if not conf.get("automatically announce new messages") or not app:
            cls.active = True
            cls.pouse = False
            conf.set("automatically announce new messages", True)
            cls.app = app
            cls.start_ticking()
            return True
        else:
            cls.active = False
            cls.stop_ticking()
            conf.set("automatically announce new messages", False)
            return False
    @classmethod
    def restore(cls, app=False):
        cls.pouse = False
        cls.active = True
        cls.app = app
        cls.app.saved_items.save("last message", None)
        cls.start_ticking()


class Typing_sound_tracking(Periodic_check):
    """Plays Typing.wav in a loop while the other side is typing, recording or sending something
    in the open chat (taken from PR #18). Unigram shows this in the status line under the chat name.
    The sound stops when the status line changes back, when Unigram leaves the foreground
    and when the setting is turned off."""
    interval = .3
    app = False
    is_playing = False
    # The chat title is looked up again at most this often while it is not on screen,
    # for example while no chat is open
    _TITLE_SEARCH_INTERVAL = 2.0
    _last_title_search = 0.0

    @classmethod
    def _is_typing(cls, status_text):
        text = (status_text or "").lower()
        return any(keyword in text for keyword in typing_keywords)

    @classmethod
    def start_sound(cls):
        # active is checked because stop() may run on the main thread while a check is running
        if cls.is_playing or not cls.active: return
        cls.is_playing = True
        try: winsound.PlaySound(baseDir + "Typing.wav", winsound.SND_ASYNC | winsound.SND_LOOP)
        except Exception: cls.is_playing = False

    @classmethod
    def stop_sound(cls):
        if not cls.is_playing: return
        cls.is_playing = False
        try: winsound.PlaySound(None, 0)
        except Exception: pass

    @classmethod
    def _chat_title(cls):
        title = cls.app.saved_items.get("profile name")
        if _is_on_screen(title): return title
        # The title is cached when NVDA meets it, which does not happen when the chat is
        # opened from the chat list with Enter, so it is also searched for here
        now = time.monotonic()
        if now - cls._last_title_search < cls._TITLE_SEARCH_INTERVAL: return None
        cls._last_title_search = now
        return cls.app.find_chat_title()

    @classmethod
    def tick(cls):
        try:
            if getattr(api.getFocusObject(), "appModule", None) is not cls.app:
                # Unigram is no longer in the foreground; event_gainFocus resumes the check
                cls.stop_sound()
                cls.pouse = True
                return False
            title = cls._chat_title()
            status_text = title.lastChild.name if title and title.childCount > 1 else ""
            if cls._is_typing(status_text): cls.start_sound()
            else: cls.stop_sound()
        except Exception:
            # _run_tick pauses the check, so the sound must not keep looping
            cls.stop_sound()
            raise
        return True

    @classmethod
    def restore(cls, app):
        """Starts the check, or resumes it after a pause."""
        cls.pouse = False
        cls.active = True
        cls.app = app
        cls.start_ticking()

    @classmethod
    def stop(cls):
        cls.active = False
        cls.stop_ticking()
        cls.stop_sound()


class EditableText(editableText.EditableText):

    def script_caret_moveByLine(self, gesture):
        if gesture.mainKeyName != "upArrow":
            return super().script_caret_moveByLine(gesture)
        info = None
        try:
            info = self.makeTextInfo(textInfos.POSITION_ALL)
        except Exception:
            pass
        if info and info.text == "":
            if conf.get("action_when_pressing_up_arrow_in_text_field") == "to_messages":
                self.appModule.script_toLastMessage(None)
            elif conf.get("action_when_pressing_up_arrow_in_text_field") == "to_last_focused_message":
                # Back to the message the focus was on before (5.5.4)
                self.appModule.script_toLastFocusedMessage(None)
            else: message("")
            return
        return super().script_caret_moveByLine(gesture)


class ChatListItem(ListItem):
    # Current Unigram uses EB00 for a chat mention. E986 is retained for older
    # ChatCell templates whose default XAML glyph is still exposed through UIA.
    _MENTION_GLYPHS = {"\ueb00", "\ue986"}
    _MAX_BADGE_SEARCH_DEPTH = 6

    @classmethod
    def _has_unread_mentions(cls, obj):
        queue = [(obj, 0)]
        seen = set()
        while queue:
            node, depth = queue.pop(0)
            node_id = id(node)
            if node_id in seen:
                continue
            seen.add(node_id)
            try: automation_id = node.UIAAutomationId
            except Exception: automation_id = ""
            if automation_id == "UnreadMentionsLabel":
                try: glyph = (node.name or node.value or "").strip()
                except Exception: glyph = ""
                if glyph in cls._MENTION_GLYPHS:
                    return True
            if depth >= cls._MAX_BADGE_SEARCH_DEPTH:
                continue
            try: children = node.children
            except Exception: children = ()
            for child in children:
                queue.append((child, depth + 1))
        return False

    def _move_to_chat_with_unread_mentions(self, forward):
        try: candidate = self.next if forward else self.previous
        except Exception: candidate = None
        visited = set()
        while candidate and id(candidate) not in visited:
            visited.add(id(candidate))
            if self._has_unread_mentions(candidate):
                candidate.setFocus()
                return True
            try: candidate = candidate.next if forward else candidate.previous
            except Exception: candidate = None
        message(_("No more chats with unread mentions in this direction"))
        return False

    # Translators: Input gesture description for Ctrl+Alt+Up/Down in the chat list.
    @script(
        description=_("Move to the next or previous chat with unread mentions"),
        gestures=["kb:control+alt+downArrow", "kb:control+alt+upArrow"],
    )
    def script_moveToChatWithUnreadMentions(self, gesture):
        try: identifier = gesture.identifiers[0].casefold()
        except Exception: identifier = ""
        self._move_to_chat_with_unread_mentions("downarrow" in identifier)

    def event_stateChange(self):
        # A selection the add-on toggled is announced once Unigram has applied it.
        # NVDA can build a new object for the event, so compare the UIA elements.
        pending = self.appModule._selection_toggle
        if pending and self.appModule._same_uia_element(self, pending["object"]):
            return
        super().event_stateChange()


class AppModule(appModuleHandler.AppModule):
    
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # telegram.py hands Telegram.exe to this class only when it is Unigram
        self.isUnigramWindow = True
        self._voiceRecordingState = VoiceRecordingState()
        self._voiceRecordingOutcome = VoiceRecordingOutcome(_VOICE_RECORDING_OUTCOME_POLL_LIMIT)
        self._voiceRecordingMonitorRunning = False
        self._voiceRecordingButton = None
        self._voiceRecordingDiscoveryFocus = None
        self._autoFocusChatListDone = False
        self._autoFocusChatListScheduled = False
        self._autoFocusChatListAttempts = 0
        self._autoFocusChatListGeneration = 0
        self._endOfChatProbeGeneration = 0
        self._focusBeforeRecordButton = None
        self._recordTransitionTime = None
        self._recordFocusRestoredTime = None
        self._record_mode_switch = None
        self._mainWindowHandle = None
        self._callWindowHandles = set()
        self.saved_items = Saved_items()
        if conf.get("automatically announce new messages") and not Chat_update.active: Chat_update.restore(self)
        if conf.get("automatically announce activity in chats") and not Title_change_tracking.active: Title_change_tracking.restore(self.saved_items)
        if conf.get("play_typing_sound"): Typing_sound_tracking.restore(self)
        if conf.get("voicingPerformanceIndicators") != "none" and not File_transfer_progress_tracking.active:
            File_transfer_progress_tracking.start()
        self.app_version = self.productVersion
        # assign hotkeys for the function of reading messages by numbering
        for i in range(10): self.bindGesture("kb:NVDA+control+%d" % i, "reviewRecentMessage")
        self.last_message_before_comments = None
        self.comments_message_index = None
        self.comments_message_text = None
        self.comments_message_caret_position = None
        self.last_chat_title = None
        self.comments_closed = False
        # Posljednji izgovoreni naslov razgovora
        self.last_spoken_chat_title = None
        # Flag za preskakanje izgovora prilikom premotavanja
        self.skip_slider_announcement = False
        # Ctrl+R is Unigram's own (ChatView): the recording is followed here to announce it (5.6.0)
        self._voiceRecordingMonitorRunning = True
        self._scheduleVoiceRecordingPoll()

    scriptCategory = "UnigramPlus"
    profile_panel_element = False
    isDelete = False
    isOpenProfile = False
    isSkipName = 0
    isRecord = False
    execute_context_menu_option = False
    is_exit_from_media = False
    _settings_focus_request = None
    keys = {
        "upArrow": KeyboardInputGesture.fromName("upArrow"),
        "downArrow": KeyboardInputGesture.fromName("downArrow"),
        "fixed_downArrow": KeyboardInputGesture.fromName("shift+downArrow"),
        "Applications": KeyboardInputGesture.fromName("Applications"),
        "escape": KeyboardInputGesture.fromName("escape"),
        "space": KeyboardInputGesture.fromName("space"),
        "delete": KeyboardInputGesture.fromName("delete"),
    }


    def getMessagesElement(self):
        obj = self.saved_items.get("messages")
        if not obj or not obj.location or not obj.location.width:
            obj = next((item for item in self.getElements() if item.UIAAutomationId == "Messages"), None)
            if obj: self.saved_items.save("messages", obj)
        return obj

    def terminate(self):
        self._voiceRecordingMonitorRunning = False
        _BackgroundPoller.cancel("voiceRecording:%d" % id(self))
        self._autoFocusChatListGeneration += 1
        self._autoFocusChatListScheduled = False
        self._endOfChatProbeGeneration = getattr(self, "_endOfChatProbeGeneration", 0) + 1
        _BackgroundPoller.cancel("endOfChat:%d" % id(self))
        if getattr(self, "isUnigramWindow", False):
            File_transfer_progress_tracking.stop()
        # Unigram was closed or NVDA is exiting: the typing sound must not keep looping
        if Typing_sound_tracking.app is self: Typing_sound_tracking.stop()
        super().terminate()

    def event_appModule_gainFocus(self):
        if not getattr(self, "isUnigramWindow", False):
            return
        self._autoFocusChatListAttempts = 0
        self._scheduleAutoFocusChatList()

    def _scheduleAutoFocusChatList(self):
        if (
            self._autoFocusChatListDone
            or self._autoFocusChatListScheduled
            or not conf.get("autoFocusChatList")
        ):
            return
        try:
            import core
            generation = self._autoFocusChatListGeneration
            self._autoFocusChatListScheduled = True
            core.callLater(
                _AUTO_FOCUS_CHAT_LIST_DELAY_MS,
                self._autoFocusChatListTick,
                generation,
            )
        except Exception as e:
            self._autoFocusChatListScheduled = False
            try: log.debug("Could not schedule automatic chat-list focus: %r" % e)
            except Exception: pass
    def _autoFocusChatListTick(self, generation):
        if generation != self._autoFocusChatListGeneration:
            return
        self._autoFocusChatListScheduled = False
        if self._autoFocusChatListDone or not conf.get("autoFocusChatList"):
            return
        try:
            focus = api.getFocusObject()
            focus_is_ready = (
                focus is not None
                and getattr(focus, "appModule", None) is self
                and focus.isInForeground
            )
            if not focus_is_ready:
                focus = None
            surface = None
            if focus is not None:
                surface = self._classify_window_surface(focus)
            # VoIP pages are separate WindowEx instances and expose ActiveButtons or
            # BottomRoot close to their focusable controls. Unknown handles must remain
            # retryable: XAML often raises startup focus before ChatsList materializes,
            # and Unigram also supports multiple chat windows with different handles.
            if surface == "call":
                self._autoFocusChatListDone = True
                return
            # Unigram can open a popup as it starts or comes to the foreground, such
            # as the request to join a group opened from an invite link. Leave the
            # focus in it: focusing the chat list behind it skipped the popup.
            if focus is not None and self._is_focus_in_popup(focus):
                self._autoFocusChatListDone = True
                return
            if focus is not None and (
                focus.role == Role.LISTITEM
                and getattr(getattr(focus, "parent", None), "UIAAutomationId", "") == "ChatsList"
            ):
                self._autoFocusChatListDone = True
                return
            if focus is not None:
                # Mark first to prevent the focus event raised by setFocus() from
                # scheduling a duplicate callback. Restore it if the list is not ready.
                self._autoFocusChatListDone = True
                if self.script_toChatList(None, arg=True):
                    return
                self._autoFocusChatListDone = False
        except Exception as e:
            self._autoFocusChatListDone = False
            try: log.debug("Could not focus the chat list automatically: %r" % e)
            except Exception: pass
        self._autoFocusChatListAttempts += 1
        if self._autoFocusChatListAttempts < _AUTO_FOCUS_CHAT_LIST_RETRY_LIMIT:
            self._scheduleAutoFocusChatList()
    def _classify_window_surface(self, obj):
        """Return ``main``, ``call``, or ``None`` from a nearby stable UIA marker."""
        try:
            handle = obj.windowHandle
        except Exception:
            return None
        if not handle:
            return None
        try:
            automation_id = getattr(obj, "UIAAutomationId", "")
        except Exception:
            automation_id = ""
        call_handles = getattr(self, "_callWindowHandles", set())
        # Direct markers are authoritative if Windows reused a recently closed
        # WindowEx handle for a different Unigram surface.
        if automation_id in _MAIN_WINDOW_AUTOMATION_IDS:
            call_handles.discard(handle)
            self._callWindowHandles = call_handles
            self._mainWindowHandle = handle
            return "main"
        if automation_id in _CALL_WINDOW_AUTOMATION_IDS:
            call_handles.add(handle)
            self._callWindowHandles = call_handles
            if self._mainWindowHandle == handle:
                self._mainWindowHandle = None
            return "call"
        # This method is reached by every focus event. Once identified, comparing
        # NVDA's cached native handle avoids repeated synchronous UIA parent calls.
        if handle == self._mainWindowHandle:
            return "main"
        if handle in call_handles:
            return "call"
        marker = _find_ancestor_by_automation_id(obj, _WINDOW_SURFACE_AUTOMATION_IDS, max_depth=5)
        if not marker:
            return None
        try:
            marker_id = getattr(marker, "UIAAutomationId", "")
        except Exception:
            return None
        if marker_id in _CALL_WINDOW_AUTOMATION_IDS:
            call_handles.add(handle)
            self._callWindowHandles = call_handles
            if self._mainWindowHandle == handle:
                self._mainWindowHandle = None
            return "call"
        call_handles.discard(handle)
        self._callWindowHandles = call_handles
        self._mainWindowHandle = handle
        return "main"

    def _is_main_window_object(self, obj):
        try:
            return bool(self._mainWindowHandle and obj.windowHandle == self._mainWindowHandle)
        except Exception:
            return False
    def _is_focus_in_popup(self, focus):
        """Return True when the focus is in one of Unigram's popups.

        Unigram's popups are ContentDialogs, which UIA marks with IsDialog, so
        NVDA gives them the dialog role. NVDA already holds the ancestors of the
        focus, so checking them makes no UIA call.
        """
        try:
            ancestors = api.getFocusAncestors()
        except Exception:
            ancestors = []
        for obj in (focus, *ancestors):
            try:
                if obj.role == Role.DIALOG:
                    return True
            except Exception:
                pass
        return False

    def _get_last_focused_message(self):
        obj = self.saved_items.get("last focus object")
        try:
            if obj and self.is_message_object(obj) and obj.location and obj.location.width:
                return obj
        except Exception:
            pass
        return None

    def _same_uia_element(self, first, second):
        """Compare UIA elements even when NVDA assigned different overlays."""
        if first is None or second is None:
            return False
        try:
            if first == second:
                return True
        except Exception:
            pass
        try:
            first_id = tuple(first.UIAElement.GetRuntimeId())
            second_id = tuple(second.UIAElement.GetRuntimeId())
            return bool(first_id) and first_id == second_id
        except Exception:
            return False
    def _get_current_message_row_and_list(self, obj):
        """Return the current row and its Messages list using only parent links.

        Some Unigram message templates insert extra UIA wrappers between
        ``Message_item`` and the list row. The cached Messages object is scoped to
        the window, not the open chat, so resolving upward from the source avoids
        both template variance and a stale list from the previously opened chat.
        """
        candidate = obj
        for _ in range(12):
            if candidate is None:
                return None
            try:
                parent = candidate.parent
            except Exception:
                return None
            if parent is None or parent is candidate:
                return None
            try:
                if parent.UIAAutomationId == "Messages":
                    return candidate, parent
            except Exception:
                pass
            candidate = parent
        return None

    def _get_end_of_chat_candidate(self, obj, messages=None):
        """Return ``(messages, row)`` when the focused row is ``lastChild``.

        This matches RussianMod's working endpoint rule while using UIA runtime
        identity first. When Unigram temporarily breaks the message ancestry,
        fall back to RussianMod's message-text strategy rather than walking the
        foreground UIA tree.
        """
        source = obj
        resolved = self._get_current_message_row_and_list(obj)
        if resolved is not None:
            row, messages = resolved
        else:
            if messages is None:
                try:
                    messages = self.getMessagesElement()
                except Exception:
                    return None
            try:
                row = obj.parent
            except Exception:
                return None
        if not messages or row is None:
            return None
        try:
            last_row = messages.lastChild
        except Exception:
            return None
        if not last_row:
            return None
        if not self._same_uia_element(row, last_row):
            # RussianMod compares these raw row names. Keep that fallback for
            # recycled XAML objects whose runtime ID changes at the endpoint.
            try:
                row_name = row.name
                last_row_name = last_row.name
                if not row_name or row_name != last_row_name:
                    # Unigram occasionally exposes the focused Message_item outside its
                    # real row (logs may even report positions such as "39 of 38"). In
                    # that state RussianMod compares the message text with the realized
                    # last row. Require a substantial exact/containment match to avoid
                    # mistaking short, repeated service labels for the endpoint.
                    source_name = _normalized_text(source.name)
                    last_row_name = _normalized_text(last_row_name)
                    if not source_name or not last_row_name:
                        return None
                    shorter, longer = sorted(
                        (source_name, last_row_name),
                        key=len,
                    )
                    if len(shorter) < 32 or (shorter != longer and shorter not in longer):
                        return None
            except Exception:
                return None
        return messages, row

    def _get_end_of_chat_state(self, obj, messages=None):
        """Return the RussianMod-compatible realized-last-message state."""
        return self._get_end_of_chat_candidate(obj, messages) is not None

    def _is_last_message_in_chat(self, obj):
        return self._get_end_of_chat_state(obj) is True

    def _schedule_end_of_chat_confirmation(
        self,
        source,
        move_focus_to_text=False,
    ):
        """Schedule a source-bound endpoint check without reading UIA immediately."""
        self._endOfChatProbeGeneration = getattr(self, "_endOfChatProbeGeneration", 0) + 1
        generation = self._endOfChatProbeGeneration
        try:
            # Arrowing through a chat schedules this on every keystroke, and the
            # check walks the message ancestry, so keep it off NVDA's main loop.
            _BackgroundPoller.schedule(
                "endOfChat:%d" % id(self),
                _END_OF_CHAT_PROBE_DELAY_MS / 1000.0,
                lambda: self._confirm_end_of_chat(generation, source, move_focus_to_text),
            )
            return True
        except Exception:
            log.debug("Could not schedule end-of-chat confirmation", exc_info=True)
            return False
    def _confirm_end_of_chat(
        self,
        generation,
        source,
        move_focus_to_text=False,
    ):
        if generation != getattr(self, "_endOfChatProbeGeneration", 0):
            return
        try:
            candidate = self._get_end_of_chat_candidate(source)
            if candidate is None:
                log.debug("End-of-chat probe did not match Messages.lastChild")
                return
        except Exception:
            log.debug("Could not confirm end-of-chat state", exc_info=True)
            return
        log.debug("End-of-chat probe matched Messages.lastChild")
        # The probe runs on the background poller; the sound and the focus move
        # belong to NVDA's main thread.
        queueHandler.queueFunction(
            queueHandler.eventQueue,
            self._apply_end_of_chat_result,
            move_focus_to_text,
            generation,
            source,
        )

    def _apply_end_of_chat_result(self, move_focus_to_text=False, generation=None, source=None):
        # By the time this runs on the main thread the user may have moved on, to
        # another message or to the chat list: then nothing is played and the focus
        # is not pulled back to the message field.
        if generation is not None and generation != getattr(self, "_endOfChatProbeGeneration", 0):
            return
        if source is not None and not self._same_uia_element(api.getFocusObject(), source):
            return
        if conf.get("play_end_of_chat_sound"):
            play_end_of_chat_sound()
        if (
            move_focus_to_text
            and conf.get("action_when_pressing_up_arrow_in_text_field") == "to_messages"
        ):
            self.script_moveFocusToTextMessage(None)

    def getChatsListElement(self):
        targetList = self.saved_items.get("chats")
        if targetList and targetList.location and targetList.location.width: return targetList
        version = _version_tuple(self.productVersion)
        # An unknown version is treated as a new one
        if version is None or version >= (11, 2, 13, 0):
            targetList = next((item for item in self.getElements() if item.role == Role.LIST and item.UIAAutomationId == "ChatsList"), False)
        else:
            targetList = next((item for item in reversed(self.getElements()) if item.role == Role.TABCONTROL and item.UIAAutomationId == "rpMasterTitlebar"), False)
            if not targetList: return False
            targetList = next((item for item in targetList.firstChild.children if item.role == Role.LIST and item.UIAAutomationId == "ChatsList"), False)
        if targetList: self.saved_items.save("chats", targetList)
        return targetList

    def getElements(self):
        container = _get_elements_container()
        if not container: return []
        try: return _flatten_wrappers(container.children)
        except Exception: return []

    def find_chat_title(self):
        """Returns the title of the open chat (the chat name and its status line) or None, and caches it."""
        title = next((item for item in self.getElements() if item.role == Role.BUTTON and item.UIAAutomationId == "Profile"), None)
        if title: self.saved_items.save("profile name", title)
        return title


    def get_settings_panel(self):
        settings_panel = next((item for item in self.getElements() if item.role in (Role.PANE, Role.LIST) and item.UIAAutomationId in ("ScrollingHost", "List", "") and (_relative(item, "previous", "UIAAutomationId") == "DetailHeaderPresenter" or (_is_on_screen(item) and item.location.width > 320))), None)
        if not settings_panel: return False
        return next(( item for item in settings_panel.children if State.FOCUSABLE in item.states), settings_panel.firstChild)

    def get_contacts_list(self):
        try:
            dialog = next((item for item in self.getElements() if item.role == Role.DIALOG and item.firstChild.next.UIAAutomationId == "SearchField" and item.firstChild.next.next.role == Role.LIST and item.firstChild.next.next.UIAAutomationId == "ScrollingHost"), None)
            first_item = next((item for item in dialog.children if item.role == Role.LISTITEM), None)
            return first_item
        except Exception as e:
            return False

    def find_element_by_automation_id(self, automation_id, root=None):
        if root is None:
            root = _get_ui_root()
        return find_descendant_by_automation_id(root, automation_id)

    def _get_message_field_chat(self, field):
        """Return the name the chat header shows above this message field, or "".

        ChatView's header is its "Profile" button, whose "Title" text is the
        chat's name, or the topic's name while a forum topic is open
        (ChatView.UpdateChatTitle). The header and the message field are both
        children of the chat's container, so a header elsewhere, such as that of
        the chat behind the stories window's reply field, is not used.
        """
        container = _relative(field, "parent")
        if container is None:
            return ""
        profile = self.saved_items.get("profile name")
        if not _is_on_screen(profile) or _relative(profile, "parent") != container:
            try:
                profile = next(
                    (item for item in container.children if item.role == Role.BUTTON and item.UIAAutomationId == "Profile"),
                    None,
                )
            except Exception:
                return ""
            if profile is None:
                return ""
            self.saved_items.save("profile name", profile)
        title = find_descendant_by_automation_id(profile, "Title")
        return _chat_title_text(getattr(title, "name", "")) if title else ""

    def _label_profile_identity(self, obj):
        # Build "<chat name>, <members/status>" for the profile-header identity button by
        # reading the neighbouring Title and Subtitle. Walk up from the button until we reach
        # a container that also holds the Subtitle (member count / status), grabbing the Title
        # on the way, so it works regardless of how the header is nested in the UIA tree.
        container = obj
        title_name = ""
        for _ in range(6):
            container = getattr(container, "parent", None)
            if not container: break
            if not title_name:
                title = find_descendant_by_automation_id(container, "Title", non_empty_name=True)
                if title and title.name: title_name = title.name.strip()
            subtitle = find_descendant_by_automation_id(container, "Subtitle")
            if subtitle:
                parts = [part for part in (title_name, (subtitle.name or "").strip()) if part]
                if parts: return ", ".join(parts)
        return title_name

    def _get_settings_page(self):
        """The settings page: the ScrollingHost pane that starts with the profile header (photo, Title, Identity)."""
        for item in self.getElements():
            try:
                if item.role != Role.PANE or item.UIAAutomationId != "ScrollingHost":
                    continue
            except Exception:
                continue
            if (_relative(item, "firstChild", "next", "UIAAutomationId") == "Title"
                    and _relative(item, "firstChild", "next", "next", "UIAAutomationId") == "Identity"):
                return item
        return None

    def get_settings_list(self):
        """Alt+1 in settings: the button inside the open category, or the first one (from PR #18).
        Unigram 13.0 focuses that button; the row itself cannot take the focus. "Navigation" is not
        searched from the window root: since 13.1 the Chats/Settings bar has the same id."""
        settings_page = self._get_settings_page()
        if not settings_page:
            return False
        try:
            categories = next((item for item in settings_page.children if item.UIAAutomationId == "Navigation"), None)
            if categories is None:
                categories = find_descendant_by_automation_id(settings_page, "Navigation")
            items = list(categories.children) if categories else []
            category = next((item for item in items if State.SELECTED in item.states), items[0] if items else None)
        except Exception:
            return False  # Unigram can rebuild the list while it is read
        return _relative(category, "firstChild") or False

    def _get_settings_tab(self):
        """Return the Settings tab of the bar below the chat list, or None.

        Unigram 13.1 (commit 8db8d29de, "Add bottom navigation bar") moved
        Settings from the side pane to a "Navigation" list below the chat list,
        with Chats as its first item and Settings as its last. The open chat
        comes before that bar in UIA order, so search from the end. The settings
        page's own "Navigation" list of categories sits inside its pane and is
        not among these elements.
        """
        try:
            bar = next(
                (
                    item for item in reversed(self.getElements())
                    if item.role == Role.LIST and item.UIAAutomationId == "Navigation"
                ),
                None,
            )
        except Exception:
            return None
        return _relative(bar, "lastChild")

    def _get_settings_start(self):
        """Return where Alt+Shift+M puts the focus on the settings page, or None.

        That is the first of the other accounts Unigram 13.1 lists at the top of
        the settings, else its Add account button, which Unigram hides once the
        account limit is reached, else the open settings category. A UIA read
        fails when Unigram rebuilds the page while it is read; the caller retries.
        """
        settings_page = self._get_settings_page()
        if not settings_page:
            return None
        for item in settings_page.children:
            if item.UIAAutomationId == "Accounts" and item.firstChild:
                return item.firstChild
            if item.UIAAutomationId == "AddAccount":
                return item
        return self.get_settings_list() or None


    def is_message_object(self, obj):
        try:
            if obj.UIAAutomationId == "Message_item": return True
            else: return False
        except: return False

    @script(
        # TRANSLATORS: Input help message for changing voice message playback speed
        description=_("Increase/decrease the playback speed of voice messages"),
        gesture="kb:ALT+S"
    )
    def script_voiceMessageAcceleration(self, gesture):
        # Find the speed button
        elements = self.getElements()
        targetButton = next((item for item in elements if item.role == Role.BUTTON and item.UIAAutomationId == "SpeedButton"), False)
        if not targetButton and elements and elements[0].role == Role.WINDOW:
            targetButton = next((item for item in elements[0].children if item.role == Role.BUTTON and item.UIAAutomationId == "SpeedButton"), False)
        
        if not targetButton:
            # TRANSLATORS: Message spoken when nothing is playing
            message(_("Nothing is playing right now"))
            return
        
        # Focus and click the button
        targetButton.setFocus()
        targetButton.doAction()

    def get_audio_player_close_button(self):
        """The close button of the audio player (from PR #20).
        Current Unigram has no ShuffleButton to anchor on, and the close button has no
        automation id and a localized name, so it is found by its icon among the controls
        next to the player's PlaybackButton. Without a PlaybackButton no player is open."""
        for playback_button in find_all_descendants_by_automation_id(_get_ui_root(), "PlaybackButton"):
            try: siblings = playback_button.parent.children
            except Exception: continue
            for item in siblings:
                try:
                    if item.role == Role.BUTTON and not item.UIAAutomationId and item.firstChild and item.firstChild.name == icons_in_audio_player["close"]:
                        return item
                except Exception: pass
        return False

    @script(
        # TRANSLATORS: Input help message for closing audio player
        description=_("Close audio player"),
        gesture="kb:ALT+E"
    )
    def script_closingVoiceMessage(self, gesture, isMessage = True):
        targetButton = self.get_audio_player_close_button()
        if targetButton:
            lastFocus = api.getFocusObject()
            targetButton.doAction()
            lastFocus.setFocus()
            # TRANSLATORS: Message spoken when audio player is closed
            message(_("The audio player has been closed"))
        else: 
            # TRANSLATORS: Message spoken when nothing is playing
            message(_("Nothing is playing right now"))

    @script(
        # TRANSLATORS: Input help message for pausing voice messages
        description=_("Play/pause the voice message currently playing"),
        gesture="kb:ALT+P"
    )
    def script_pauseVoiceMessage(self, gesture):
        targetButton = next((item for item in self.getElements() if item.role == Role.BUTTON and item.UIAAutomationId == "PlaybackButton"), False)
        if targetButton:
            lastFocus = api.getFocusObject()
            targetButton.doAction()
            lastFocus.setFocus()
        else: 
            # TRANSLATORS: Message spoken when nothing is playing
            message(_("Nothing is playing right now"))

    # Playing and opening media with the space bar - AŽURIRANO
    # Selection mode of messages (from PR #18)
    _selection_toggle = None

    def _messages_list_of(self, obj):
        candidate = obj
        for _i in range(12):
            parent = _relative(candidate, "parent")
            if parent is None or parent is candidate:
                return None
            if getattr(parent, "UIAAutomationId", "") == "Messages":
                return parent
            candidate = parent
        return None

    def _is_message_selection_mode(self, obj):
        if _is_selected(obj):
            return True  # Unigram clears every selection when the mode ends
        messages = self._messages_list_of(obj)
        return bool(messages) and _is_message_selection_bar_shown(messages)

    def _toggle_selection(self, obj, is_selected=None):
        """Select or unselect a message or chat the way Unigram does in selection mode.

        There a message is a toggle button: Space selects or unselects it, and
        unselecting the last one ends selection mode. Its context menu has no
        Select command for a message that is already selected, which is where
        the menu-based shortcut used to get lost. On a chat Space is a click,
        which Unigram turns into the same toggle (MainPage.ListView_ItemClick).
        ``is_selected`` reads the state to announce; it defaults to the item's own.
        """
        is_selected = is_selected or _is_selected
        pending = {"object": obj, "isSelected": is_selected, "selected": is_selected(obj), "polls": 0}
        self._selection_toggle = pending
        self.keys["space"].send()
        core.callLater(_SELECTION_POLL_DELAY_MS, self._report_selection, pending)

    def _report_selection(self, pending):
        """Announce the selection Unigram set, in NVDA's own words for it."""
        if self._selection_toggle is not pending:
            return
        obj = pending["object"]
        if not self._same_uia_element(api.getFocusObject(), obj):
            self._selection_toggle = None
            return
        selected = pending["isSelected"](obj)
        if selected is not None and selected != pending["selected"]:
            self._selection_toggle = None
            message(State.SELECTED.displayString if selected else State.SELECTED.negativeDisplayString)
            return
        pending["polls"] += 1
        if pending["polls"] < _SELECTION_POLL_LIMIT:
            core.callLater(_SELECTION_POLL_DELAY_MS, self._report_selection, pending)
        else:
            self._selection_toggle = None

    # Unigram 13.3 presses a message's content itself on Space (from PR #18)
    _UNIGRAM_SPACE_VERSION = (13, 3)
    _MEDIA_BUTTON_IDS = ("Button", "Download")
    # Content that only holds a button has no UIA element of its own, so its texts sit beside the button
    # in the message: a round video's "Subtitle" (duration), a call's "TitleLabel"/"DateLabel".
    _TEXT_BESIDE_CONTENT_BUTTON_IDS = ("Subtitle", "TitleLabel", "DateLabel")

    def _unigram_presses_content_on_space(self):
        version = _version_tuple(self.productVersion)
        # An unknown version counts as a current one
        return version is None or version >= self._UNIGRAM_SPACE_VERSION

    @staticmethod
    def _media_button_opens_viewer(button):
        """A photo/video/GIF button is wide and holds no "Title" (a file or song does)."""
        try:
            if not button.UIAAutomationId or not (button.location and button.location.width > 150):
                return False
            return not any(child.UIAAutomationId == "Title" for child in button.children)
        except Exception:
            return False

    # After Space on a song or a file of an album (_space_on_message), the focus goes back to the message
    # and the navigator back to the item, so that Right/Left Arrow and Space go on through the album
    _album_return = None
    # How long a focus that Unigram moves into the item is still sent back
    _ALBUM_RETURN_TIMEOUT = 3.0

    def _handle_album_return(self, obj):
        """event_gainFocus while _album_return is pending. True when the focus event was consumed:
        the message gets back what its arrows went through and is not announced again."""
        pending = self._album_return
        if time.monotonic() > pending["deadline"]:
            self._album_return = None
            return False
        message_obj = pending["message"]
        if obj == message_obj:
            self._album_return = None
            # NVDA made a new object for the message
            obj.selected_media = pending["selected"]
            obj.list_media = pending["list"]
            obj.media = pending["media"]
            self.saved_items.save("last focus object", obj)
            # The name NVDA+Tab reads, as on any focus of a message
            try: obj.name = self.action_message_focus(obj)
            except Exception: log.debugWarning("Could not prepare the message name", exc_info=True)
            if pending["navigator"] is not None:
                api.setNavigatorObject(pending["navigator"])
            return True
        if _is_inside(obj, pending["media"]):
            message_obj.setFocus()
            return True
        # Something else, such as a dialog, got the focus: it stays there
        self._album_return = None
        return False

    def _space_on_message(self, obj, gesture):
        """Unigram 13.3+: Space goes to Unigram except where Unigram's Space does nothing."""
        media = getattr(obj, "media", None)  # album item chosen with Right/Left Arrow
        if media is not None:
            try: children = list(media.children)
            except Exception: children = []
            button = next((c for c in children if c.role in (Role.BUTTON, Role.LINK) and c.UIAAutomationId in self._MEDIA_BUTTON_IDS), None)
            if button is not None:
                # Unigram's Space does nothing on an album, so the chosen item is pressed
                if _album_item_has_title(media):
                    # A song or a file: Unigram moves the focus into it, where the arrows no longer go through the album
                    self._album_return = {
                        "message": obj, "media": media, "selected": obj.selected_media, "list": obj.list_media,
                        "navigator": api.getNavigatorObject(), "deadline": time.monotonic() + self._ALBUM_RETURN_TIMEOUT}
                    button.doAction()
                    obj.setFocus()
                else:
                    # A photo or a video opens the viewer
                    button.doAction()
                    self.is_exit_from_media = True
                return
        try: children = list(obj.children)
        except Exception: children = []
        ids = {getattr(child, "UIAAutomationId", "") for child in children}
        if ids.intersection(self._TEXT_BESIDE_CONTENT_BUTTON_IDS):
            # Round video message or call: Unigram 13.3's Space ignores these, press the button as before
            button = next((c for c in children if c.role == Role.BUTTON and c.UIAAutomationId in self._MEDIA_BUTTON_IDS), None)
            if button is not None:
                starts_download = self._is_not_downloaded(button)
                button.doAction()
                obj.setFocus()
                if starts_download: File_transfer_progress_tracking.watch(button, obj)
                return
        content = next((c for c in children if c.role == Role.BUTTON and c.UIAAutomationId in self._MEDIA_BUTTON_IDS), None)
        starts_download = False
        if content is not None and self._media_button_opens_viewer(content):
            # Unigram does not restore the focus when the viewer closes, Escape does it (script_action_escape_key)
            self.is_exit_from_media = True
        elif content is not None:
            # A file or song stays where it is, and so does the focus: its download is followed there (5.8.7)
            starts_download = self._is_not_downloaded(content)
        gesture.send()
        if starts_download: File_transfer_progress_tracking.watch(content, obj)

    @staticmethod
    def _is_not_downloaded(button):
        """A FileButton reports 0% before its file is downloaded, so pressing it starts the download."""
        return File_transfer_progress_tracking._parse_percentage(
            File_transfer_progress_tracking._read_fresh_value(button)
        ) == 0

    def script_actionMediaInMessage(self, gesture):
        obj = api.getFocusObject()

        # Prekini govor prije izvršenja akcije da se spriječi ponovno čitanje
        speech.cancelSpeech()

        if self.is_message_object(obj):
            if self._is_message_selection_mode(obj):
                # Selection mode: Space selects or unselects the message instead of playing its media
                self._toggle_selection(obj)
                return
            if self._unigram_presses_content_on_space():
                self._space_on_message(obj, gesture)
                return

        # Check if we're in a list item that has a download button (in any list, not just profile)
        if obj.role == Role.LISTITEM:
            # Look for a download button in this list item
            download_button = next((child for child in obj.children if child.UIAAutomationId == "Button" and child.role == Role.BUTTON), None)
            if download_button:
                download_button.doAction()
                # Vrati fokus na originalni objekt bez kašnjenja
                obj.setFocus()
                return
        
        # Prilikom aktiviranja medija pritisakom na razmak, samo pošalji razmak
        # bez dodatnog vraćanja fokusa ili pokretanja timera
        gesture.send()

    @script(
        # TRANSLATORS: Input help message for moving focus to chat list
        description=_("Move focus to chat list"),
        gesture="kb:ALT+1"
    )
    def script_toChatList(self, gesture, arg = False):
        obj = api.getFocusObject()
        lastFocusChatElement = self.saved_items.get("last focused chat")
        if lastFocusChatElement and lastFocusChatElement.location and lastFocusChatElement.location.width:
            if obj == lastFocusChatElement: message(obj.name)
            else: lastFocusChatElement.setFocus()
            # True tells the automatic focus at startup that the chat list has the focus
            return True
        try: targetList = self.getChatsListElement()
        except Exception: targetList = None
        if not targetList:
            settings_list = self.get_settings_list()
            if settings_list:
                settings_list.setFocus()
                return True
            if not arg:
                # TRANSLATORS: Message spoken when chat list is not found
                message(_("Chat list not found"))
            return
        if targetList.firstChild:
            targetList = targetList.firstChild
            if targetList.role == Role.BUTTON and targetList.next: targetList =  targetList.next
            if targetList.role and targetList.role == Role.LISTITEM:
                targetList.setFocus()
                return True
        if not arg:
            # TRANSLATORS: Message spoken when chat list is empty
            message(_("Chat list is empty"))
        return False

    @script(
        # TRANSLATORS: Input help message for moving focus to last message
        description=_("Move focus to the last message in an open chat"),
        gesture="kb:ALT+2"
    )
    def script_toLastMessage(self, gesture):
        focusObj = api.getFocusObject()
        if self.is_message_object(focusObj):
            if focusObj.parent.next: KeyboardInputGesture.fromName("end").send()
            else:
                # Already on the last message: the end-of-chat sound, as Down Arrow plays it (5.6.3)
                play_end_of_chat_sound()
                message(focusObj.name)
            return True
        obj = self.getMessagesElement()
        try:
            obj.lastChild.setFocus()
            KeyboardInputGesture.fromName("end").send()
        except Exception:
            if obj and not obj.lastChild:
                # TRANSLATORS: Message spoken when chat is empty
                message(_("This chat is empty"))
                return True
            first_thread = _relative(self.get_branch_list(), "firstChild")
            if first_thread:
                first_thread.setFocus()
                return
            profile_panel = self.get_profile_panel()
            if profile_panel:
                profile_panel.setFocus()
                return
            settings_panel = self.get_settings_panel()
            if settings_panel:
                settings_panel.setFocus()
                return
            # TRANSLATORS: Message spoken when no open chat is found
            message(_("No open chat"))

    def script_toLastFocusedMessage(self, gesture):
        obj = self._get_last_focused_message()
        if obj:
            obj.setFocus()
            return True
        return self.script_toLastMessage(gesture)

    @script(
        # TRANSLATORS: Input help message for moving focus to chat folders list
        description=_("Move focus to list of chat folders"),
        gesture="kb:ALT+4"
    )
    def script_to_tabs_folder(self, gesture):
        obj = self.saved_items.get("tabs folder")
        # tabs_folder_element is set only once NVDA has created a folder tab
        folders = getattr(self, "tabs_folder_element", None)
        if folders and _is_on_screen(obj):
            el = next((item for item in folders.children if State.SELECTED in item.states), None)
            if el: el.setFocus()
            else: 
                # TRANSLATORS: Message spoken when chat folder list is not found
                message(_("Chat folder list not found"))
        else:
            list = self.getChatsListElement()
            obj = _relative(list, "previous") if list else None
            if obj:
                self.saved_items.save("tabs folder", obj)
                el = next((item for item in obj.children if State.SELECTED in item.states), None)
                if el: el.setFocus()
                else: 
                    # TRANSLATORS: Message spoken when chat folder list is not found
                    message(_("Chat folder list not found"))
            else: 
                # TRANSLATORS: Message spoken when chat folder list is not found
                message(_("Chat folder list not found"))


    @staticmethod
    def _looks_like_topic_item(obj):
        """A ForumTopicCell has TitleLabel and TimeLabel children (and BriefText, UnreadBadge)."""
        ids = set()
        child = _relative(obj, "firstChild")
        for _i in range(30):
            if child is None: break
            ids.add(getattr(child, "UIAAutomationId", ""))
            child = _relative(child, "next")
        return "TitleLabel" in ids and "TimeLabel" in ids

    def get_branch_list(self):
        """The forum topic list (from PR #18)."""
        elements = self.getElements()
        # Older Unigram exposed the forum topic list directly as "TopicList"
        branch_list = next((item for item in elements if item.role == Role.LIST and item.UIAAutomationId == "TopicList"), False)
        if branch_list: return branch_list
        # Unigram 12.x: the ForumView is "TopicListPresenter" and the inner ListView is "ScrollingHost"
        presenter = next((item for item in elements if item.UIAAutomationId == "TopicListPresenter"), False)
        if presenter:
            branch_list = find_descendant_by_automation_id(presenter, "ScrollingHost")
            if branch_list is not None and branch_list.role == Role.LIST and _relative(branch_list, "firstChild"): return branch_list
        # A forum group opened from the chat list shows topic cells in a plain list
        for item in elements:
            try:
                if item.role != Role.LIST or item.UIAAutomationId == "ChatsList": continue
                first = item.firstChild
                if not first: continue
                if first.name and first.name.startswith("forumTopic {"): return item
                if first.role == Role.LISTITEM and self._looks_like_topic_item(first): return item
            except Exception: pass
        return False

    @script(
        # TRANSLATORS: Input help message for moving focus to threads list
        description=_("Move focus to the list of group threads"),
        gesture="kb:ALT+6"
    )
    def script_move_focus_to_list_threads(self, gesture):
        first_thread = _relative(self.get_branch_list(), "firstChild")
        if first_thread: first_thread.setFocus()
        else: 
            # TRANSLATORS: Message spoken when no list with threads is found
            message(_("No list with threads was found"))

    def get_profile_panel(self):
        list = self.profile_panel_element
        if not _is_on_screen(list):
            list = next((item for item in self.getElements() if (item.role == Role.LIST and item.UIAAutomationId == "ScrollingHost" and _relative(item, "firstChild", "UIAAutomationId") in ("Photo", "Segments")) or (item.role == Role.LINK and item.UIAAutomationId == "Photo" and _relative(item, "next", "UIAAutomationId") == "Title")), None)
        if not list:
            return False
        if list.UIAAutomationId == "Photo":
            # If the profile does not contain any tabs, then the focus is set to the profile photo
            return list
        self.profile_panel_element = list
        list2 = list.firstChild
        for i in range(15):
            if list2 is None: break
            if list2.role == Role.LIST:
                # Now we find the selected element to set focus on it
                return next((item for item in list2.children if State.SELECTED in item.states), list2.firstChild)
            else: list2 = _relative(list2, "next")
        return list.firstChild

    @script(
        # TRANSLATORS: Input help message for moving focus to open profile
        description=_("Move focus to open profile"),
        gesture="kb:ALT+5"
    )
    def script_to_open_prifile(self, gesture):
        profile_panel = self.get_profile_panel()
        if profile_panel: profile_panel.setFocus()
        else: 
            # TRANSLATORS: Message spoken when there is no open profile
            message(_("There is no open profile"))

    @script(
        # TRANSLATORS: Input help message for announcing profile name and status
        description=_("Announce the name and status of an open chat"),
        gesture="kb:ALT+T"
    )
    def script_read_prifile_name(self, gesture):
        if scriptHandler.getLastScriptRepeatCount() == 1:
            if Title_change_tracking.toggle(self.saved_items): 
                # TRANSLATORS: Message spoken when chat activity tracking is enabled
                message(_("Chat activity tracking is enabled"))
            else: 
                # TRANSLATORS: Message spoken when chat activity tracking is disabled
                message(_("Chat activity tracking is disabled"))
            return
        isGroupCall = False
        title = False
        obj = self.saved_items.get("profile name")
        if _is_on_screen(obj):
            title = obj
            message(obj.name)
        for item in self.getElements():
            if not title and item.role == Role.BUTTON and item.UIAAutomationId == "Profile":
                message(item.name)
                title = item
            elif item.role == Role.LINK and item.UIAAutomationId == "GroupCall": isGroupCall = getattr(_relative(item, "firstChild"), "name", "")
        if title:
            self.saved_items.save("profile name", title)
            if isGroupCall: message(isGroupCall)
        else: 
            # TRANSLATORS: Message spoken when no open chat is found
            message(_("No open chat"))

    @script(
        # TRANSLATORS: Input help message for moving focus to unread messages label
        description=_("Move focus to 'unread messages' label"),
        gesture="kb:ALT+3"
    )
    def script_goToTheLastUnreadMessage(self, gesture):
        messages = self.getMessagesElement()
        try: lastObj = messages.lastChild
        except:
            if not messages: 
                # TRANSLATORS: Message spoken when no open chat is found
                message(_("No open chat"))
            elif not messages.lastChild: 
                # TRANSLATORS: Message spoken when chat is empty
                message(_("This chat is empty"))
            return False
        targetButton = False
        for _step in range(500):
            if not lastObj: break
            if _relative(lastObj, "firstChild", "role") == Role.BUTTON and _relative(lastObj, "firstChild", "firstChild", "next", "name") == "\ue0e5":
                targetButton = lastObj
                break
            else: lastObj = _relative(lastObj, "previous")
        if targetButton: targetButton.setFocus()
        else: 
            # TRANSLATORS: Message spoken when there are no unread messages in chat
            message(_("There are no unread messages in this chat"))

    @script(
        # TRANSLATORS: Input help message for making calls
        description=_("Call if it's a contact, or enter a voice chat if it's a group"),
        gesture="kb:shift+alt+C"
    )
    def script_call(self, gesture):
        try: targetButton = next((item for item in self.getElements() if (item.role == Role.BUTTON and item.UIAAutomationId == "Call") or (item.role == Role.LINK and item.UIAAutomationId == "GroupCall") or (item.next and item.next.UIAAutomationId == "Audio" and item.firstChild and item.firstChild.UIAAutomationId == "TitleInfo") ), False)
        except: targetButton =False
        if targetButton: targetButton.doAction()
        else: 
            # TRANSLATORS: Message spoken when call is unavailable
            message(_("Call unavailable"))

    @script(
        # TRANSLATORS: Input help message for making video calls
        description=_("Press the video call button"),
        gesture="kb:shift+alt+V"
    )
    def script_videoCall(self, gesture):
        targetButton = next((item for item in self.getElements() if item.role == Role.BUTTON and item.UIAAutomationId == "VideoCall"), False)
        if targetButton: targetButton.doAction()
        else: 
            # TRANSLATORS: Message spoken when video call is not available
            message(_("Video call not available"))

    @script(
        # TRANSLATORS: Input help message for opening instant view
        description=_("Press \"Instant view\" button, if it is included in the current message"),
        gesture="kb:ALT+Q"
    )
    def script_instantIew(self, gesture):
        obj = api.getFocusObject()
        if not self.is_message_object(obj): return
        targetButton = next((item.next for item in obj.children if item.UIAAutomationId == "TextBlock" and _relative(item, "next", "lastChild", "UIAAutomationId") == "Button"), False)
        if targetButton:
            targetButton.doAction()
            targetList = next((item for item in self.getElements() if item.role == Role.LIST and item.UIAAutomationId == "ScrollingHost"), False)
            if targetList:
                item = next((item for item in targetList.children if item.name != ""), None)
                if item: item.setFocus()
        else: 
            # TRANSLATORS: Message spoken when button is not found
            message(_("Button not found"))

    def _get_call_button_grid(self):
        """1:1 call (Unigram 12.7+): the grid with Mute, Camera, Screen and the unnamed hang-up button.
        Scoped to ActiveButtons because the story viewer has its own unrelated "Mute" (from PR #18)."""
        mute = find_descendant_by_automation_id(_get_ui_root(), "Mute")
        if mute is None:
            return None
        node = mute
        for _i in range(4):
            node = _relative(node, "parent")
            if node is None:
                break
            if getattr(node, "UIAAutomationId", "") == "ActiveButtons":
                return node
        parent = _relative(mute, "parent")  # Unigram 12.7: Mute's parent also holds Camera
        try:
            if parent is not None and any(c.UIAAutomationId == "Camera" for c in parent.children):
                return parent
        except Exception:
            pass
        return None

    def _find_call_toggle(self, automation_id):
        grid = self._get_call_button_grid()
        if grid is None:
            return None
        try: return next((c for c in grid.children if c.UIAAutomationId == automation_id), None)
        except Exception: return None

    def _find_end_call_button(self, grid):
        """The hang-up button has no automation id since Unigram 12.7; it shows the \ue711 icon."""
        fallback = None
        queue = [grid]
        while queue:
            node = queue.pop(0)
            child = _relative(node, "firstChild")
            while child is not None:
                try:
                    if child.role == Role.BUTTON and child.UIAAutomationId not in ("Screen", "Camera", "Mute"):
                        if _relative(child, "firstChild", "name") == "\ue711":
                            return child
                        if not child.UIAAutomationId and fallback is None:
                            fallback = child
                except Exception:
                    pass
                queue.append(child)
                child = _relative(child, "next")
        return fallback

    def _announce_toggle_state_later(self, button):
        """Announces the button's name (translated by Unigram) and its new state (translated by NVDA)."""
        def announce():
            try:
                pressed = State.PRESSED in button.states or State.CHECKED in button.states
                message("%s, %s" % (button.name, State.PRESSED.displayString if pressed else State.PRESSED.negativeDisplayString))
            except Exception:
                pass
        core.callLater(150, announce)

    # End a call, decline call, or leave a voice chat (called by the global plugin's Alt+N)
    def script_callCancellation(self, gesture):
        grid = self._get_call_button_grid()
        target = self._find_end_call_button(grid) if grid else None
        if target is None:
            # Group voice chat
            target = find_descendant_by_automation_id(_get_ui_root(), "Leave")
        if target is None:
            return
        lastFocus = api.getFocusObject()
        if target.name: message(target.name)
        if not self.fixedDoAction(target):
            target.doAction()
        try: lastFocus.setFocus()
        except Exception: pass

    @script(
        # TRANSLATORS: Input help message for muting/unmuting microphone
        description=_("Press \"Mute/unmute microphone\" button"),
        gesture="kb:ALT+A"
    )
    def script_microphone(self, gesture):
        obj = api.getFocusObject()
        # 1:1 call (Unigram 12.7+): the "Mute" toggle in the call's button grid (from PR #18)
        mute = self._find_call_toggle("Mute")
        if mute is not None:
            if not self.fixedDoAction(mute): mute.doAction()
            obj.setFocus()
            self._announce_toggle_state_later(mute)
            return True
        # Group voice chat: "Audio" with its "AudioInfo" label
        root = _get_ui_root()
        audio = find_descendant_by_automation_id(root, "Audio")
        info = find_descendant_by_automation_id(root, "AudioInfo")
        if audio is not None and info is not None:
            audio.doAction()
            obj.setFocus()
            def spechState():
                try: message(info.name)
                except Exception: pass
            core.callLater(100, spechState)
            return True
        # TRANSLATORS: Message spoken when button is not found
        message(_("Button not found"))

    @script(
        # TRANSLATORS: Input help message for enabling/disabling camera
        description=_("Press \"Enable/disable camera\" button"),
        gesture="kb:ALT+V"
    )
    def script_video(self, gesture):
        obj = api.getFocusObject()
        # 1:1 call (Unigram 12.7+): the "Camera" toggle in the call's button grid (from PR #18)
        camera = self._find_call_toggle("Camera")
        if camera is not None:
            if not self.fixedDoAction(camera): camera.doAction()
            obj.setFocus()
            self._announce_toggle_state_later(camera)
            return
        # Group voice chat: "Video" with its "VideoInfo" label
        root = _get_ui_root()
        video = find_descendant_by_automation_id(root, "Video")
        info = find_descendant_by_automation_id(root, "VideoInfo")
        if video is not None and info is not None:
            video.doAction()
            obj.setFocus()
            def spechState():
                icon = _relative(video, "firstChild", "name")
                if icon == "\ue964":
                    # TRANSLATORS: Status message when camera is turned on
                    message(_("Camera on"))
                elif icon == "\ue963":
                    # TRANSLATORS: Status message when camera is turned off
                    message(_("Camera off"))
            core.callLater(100, spechState)
            return
        # TRANSLATORS: Message spoken when button is not found
        message(_("Button not found"))

    # Copy the focused link to the clipboard. For anything else Unigram's own Ctrl+C is used, as
    # in 5.5.6 to 5.8.7, so the shortcut is never handled twice. Unigram's ChatView copies the
    # focused message with its formatting (only the selected part of its text, if any), the
    # messages picked in selection mode, a rich message or a contact's number, and says "Text
    # copied" itself; it does nothing while the focus is on a link. 6.0.0 brought back the add-on's
    # own plain-text copy of the whole message and Ctrl+Shift+C, which copied through the
    # message's context menu; both are gone again (6.1.6beta2).
    @script(
        # TRANSLATORS: Input help message for copying messages or links
        description=_("Copy the message if it contains text. If the focus is on a link, the link will be copied"),
        gesture="kb:control+C"
    )
    def script_copyMessage(self, gesture):
        obj = api.getFocusObject()
        if getattr(_relative(obj, "parent"), "UIAAutomationId", "") not in ("Message", "TextBlock"):
            # Not on a link: Unigram copies, so it is not done twice
            gesture.send()
            return
        textMessage = obj.name
        if textMessage:
            api.copyToClip(textMessage.strip())
            # TRANSLATORS: Message spoken when link is copied
            message(_("Link copied"))
        else:
            # TRANSLATORS: Message spoken when message doesn't contain text
            message(_("This message does not contain text"))

    # Press the "More options" button in an open chat
    @script(
        # TRANSLATORS: Input help message for opening more options
        description=_("Press \"More Options\" button in an open chat, voice chat, or call window"),
        gesture="kb:ALT+O"
    )
    def script_showMoreOptions(self, gesture):
        labels_for_button = labels_for_button_more_options.get(conf.get("lang"), labels_for_button_more_options["en"])
        targetButton = next((item for item in self.getElements() if item.role == Role.BUTTON and (item.UIAAutomationId in ("Options", "Menu", "Settings") or item.name in labels_for_button) ), False)
        if targetButton: targetButton.doAction()
        else: 
            # TRANSLATORS: Message spoken when button is not found
            message(_("Button not found"))

    @script(
        # TRANSLATORS: Input help message for moving focus to message input field
        description=_("Move the focus to the edit field. If the focus is already in the edit field, then after pressing the hotkey, it will move to where it was before"),
        gesture="kb:ALT+D"
    )
    def script_moveFocusToTextMessage(self, gesture):
        obj = api.getFocusObject()
        lastFocusObject = self.saved_items.get("last focus object")
        if (obj.role == Role.EDITABLETEXT and obj.UIAAutomationId == "TextField") or (obj.role == Role.BUTTON and obj.UIAAutomationId == "ButtonAction"):
            if lastFocusObject and lastFocusObject.location: lastFocusObject.setFocus()
            return
        targetButton = self.saved_items.get("message box")
        if not targetButton or not targetButton.location or not targetButton.location.width:
            targetButton = False
            for item in reversed(self.getElements()):
                if item.role == Role.EDITABLETEXT and item.UIAAutomationId == "TextField":
                    targetButton = item
                    self.saved_items.save("message box", item)
                    break
        if targetButton: targetButton.setFocus()
        elif lastFocusObject and lastFocusObject.location : lastFocusObject.setFocus()
        else: 
            # TRANSLATORS: Message spoken when message input field is not found
            message(_("Message input field not found"))

    @script(
        # TRANSLATORS: Input help message for attaching files
        description=_("Press \"Attach file\" button"),
        gesture="kb:alt+shift+A"
    )
    def script_add_files(self, gesture):
        button = next((item for item in self.getElements() if item.UIAAutomationId and item.UIAAutomationId == "ButtonAttach"), None)
        if button: button.doAction()
        else: 
            # TRANSLATORS: Message spoken when button is not found
            message(_("Button not found"))

    @script(
        # TRANSLATORS: Input help message for starting new conversation
        description=_("Press \"New conversation\" button"),
        gesture="kb:control+N"
    )
    def script_new_conversation(self, gesture):
        button = next((item for item in self.getElements() if item.UIAAutomationId and item.UIAAutomationId == "ComposeButton"), None)
        if button: button.doAction()
        else: 
            # TRANSLATORS: Message spoken when button is not found
            message(_("Button not found"))

    @script(
        # TRANSLATORS: Input help message for opening navigation menu
        description=_("Open navigation menu"),
        gesture="kb:ALT+M"
    )
    def script_showMenu(self, gesture):
        try:
            # Since Unigram 13.1 the menu button is a plain button that opens a menu, before it was a toggle button
            targetButton = next((item for item in self.getElements() if item.UIAAutomationId == "Photo" and item.role in (Role.BUTTON, Role.TOGGLEBUTTON)), False)
        except: targetButton = False
        if targetButton: targetButton.doAction()
        else: 
            # TRANSLATORS: Message spoken when navigation menu is not available
            message(_("Navigation menu not available"))

    # Open Unigram settings
    @script(description=_("Open Unigram settings"), gesture="kb:shift+alt+M")
    def script_openSettings(self, gesture):
        """Select the Settings tab below the chat list and move the focus into the settings.

        Doing the default action of the tab selects it, which is how Unigram
        switches the list above it to the settings. The focus stays where it was,
        so once the page is there, move it to the top of the settings, as
        UnigramPlusRussianMod does.
        """
        # There is no such bar before Unigram 13.1, nor while a narrow window shows only the chat.
        settings_tab = self._get_settings_tab()
        if settings_tab:
            try: settings_tab.doAction()
            except Exception: settings_tab = None
        if not settings_tab:
            message(_("Settings not available"))
            return
        request = {"polls": 0}
        self._settings_focus_request = request
        core.callLater(_SETTINGS_FOCUS_POLL_DELAY_MS, self._focus_settings_start, request)

    def _focus_settings_start(self, request):
        if self._settings_focus_request is not request:
            return
        try:
            target = self._get_settings_start()
            if target:
                target.setFocus()
                self._settings_focus_request = None
                return
        except Exception:
            # Unigram can rebuild the page while it is read or focused; try again on the next poll.
            log.debug("Could not move the focus to the Unigram settings yet", exc_info=True)
        request["polls"] += 1
        if request["polls"] < _SETTINGS_FOCUS_POLL_LIMIT:
            core.callLater(_SETTINGS_FOCUS_POLL_DELAY_MS, self._focus_settings_start, request)
        else:
            self._settings_focus_request = None

    @script(
        # TRANSLATORS: Input help message for opening current chat profile
        description=_("Open current chat profile"),
        gesture="kb:alt+shift+P"
    )
    def script_openProfile(self, gesture):
        profile = self.saved_items.get("profile name")
        if not _is_on_screen(profile):
            # If the element was not cached, then we will try to find it in the window
            profile = next((item for item in self.getElements() if item.role ==Role.BUTTON and item.UIAAutomationId == "Profile"), None)
            if profile:
                # If we managed to find the element, then we cache it
                self.saved_items.save("profile name", profile)
        if _is_on_screen(profile):
            self.isOpenProfile = api.getFocusObject()
            profile.doAction()
        else:
            # TRANSLATORS: Message spoken when no open chat is found
            message(_("No open chat"))

    # Ctrl+R is not handled here: Unigram's ChatView starts and sends a recording on
    # Ctrl+R itself (btnVoiceMessage.ToggleRecording), while the record button has no
    # Toggle or Invoke pattern, so pressing it from here raised NotImplementedError and
    # nothing was recorded. The recording is followed in the background instead (5.6.0).
    # Ctrl+D (btnVoiceMessage.Cancel) and Ctrl+P (pause a locked recording) are left to
    # ChatView as well, as in 5.8.7: 6.0.0's Ctrl+D also canceled a reply or an edit,
    # which Unigram's Escape does, and a quick second press changed a setting instead.
    # Switch the record button between voice and video messages
    @script(description=_("Switch between recording voice and video messages"), gesture="kb:control+shift+R")
    def script_switchRecordingMode(self, gesture):
        """Tap Unigram's record button, which switches it between voice and video.

        Unigram has no command for this. The button's toggle pattern does
        nothing, and only a press released within 300 ms switches the mode
        (ChatRecordButton.OnRelease); a longer press records. So, as
        UnigramPlusRussianMod does, the focus goes to the button for a Space
        tap and stays there. A tap during a recording would send it, so then
        the recording is only announced.
        """
        button = self._get_record_mode_button()
        is_video = _is_video_record_mode(button) if button is not None else None
        if is_video is None:
            # No open chat, or the message field has text and Unigram shows Send instead.
            message(_("Button not found"))
            return
        if recording_button_state(button):
            message(_("Recording a video message") if is_video else _("Recording a voice message"))
            return
        pending = {
            "button": button,
            "video": is_video,
            "polls": 0,
            "announcing": None,
            "until": time.monotonic() + _RECORD_MODE_MUTE_SECONDS,
        }
        self._record_mode_switch = pending
        try:
            button.setFocus()
            # The user still holds Ctrl+Shift, and Ctrl+Shift+Space is Unigram's
            # play/pause. They stay lifted afterwards, as in UnigramPlusRussianMod.
            # Pressed back, they were released with no other key in between when
            # the user let go, which Windows can take as its Ctrl+Shift keyboard
            # layout switch, and NVDA read the injected Shift as "pause speech".
            send_key_without_held_modifiers("space", press_back=False)
        except Exception:
            log.debug("Could not tap Unigram's record button", exc_info=True)
            self._record_mode_switch = None
            message(_("Button not found"))
            return
        core.callLater(_RECORD_MODE_POLL_DELAY_MS, self._finish_record_mode_switch, pending)

    def _get_record_mode_button(self):
        """Return the open chat's record button, which Unigram hides while there is text to send."""
        for item in self.getElements():
            if is_recording_button(item) and _is_on_screen(item):
                return item
        return None

    def _finish_record_mode_switch(self, pending):
        """Announce the record button, where the focus stays, once Unigram has switched it.

        The switch happens when Unigram handles the release of Space. The
        button's focus was muted until then, since it would have named the old
        mode, so NVDA gets the focus again from a fresh object, which carries
        the new mode in its label and pressed state; that also brings braille
        up to date. If the user has moved the focus in the meantime, the mute
        has already ended and nothing is announced here.
        """
        if getattr(self, "_record_mode_switch", None) is not pending:
            return
        button = pending["button"]
        is_video = _is_video_record_mode(button)
        switched = is_video is not None and is_video != pending["video"]
        if not switched:
            pending["polls"] += 1
            if pending["polls"] < _RECORD_MODE_POLL_LIMIT:
                core.callLater(_RECORD_MODE_POLL_DELAY_MS, self._finish_record_mode_switch, pending)
                return
        pending["until"] = min(pending["until"], time.monotonic() + _RECORD_MODE_MUTE_TAIL_SECONDS)
        if not self._same_uia_element(api.getFocusObject(), button):
            return
        fresh = self._get_record_mode_button()
        if fresh is None:
            return
        pending["announcing"] = fresh
        eventHandler.queueEvent("gainFocus", fresh)

    def _mute_record_mode_switch(self, obj, event):
        """Keep the record button quiet while Ctrl+Shift+R taps it.

        Its focus, its new name and its pressed state would otherwise be
        announced on the way, the focus with the old mode. The focus that
        _finish_record_mode_switch hands NVDA afterwards goes through. Unigram
        12.10 and later also announce the new mode in their own words. A focus
        anywhere else ends the mute.
        """
        pending = getattr(self, "_record_mode_switch", None)
        if pending is None:
            return False
        if time.monotonic() > pending["until"]:
            self._record_mode_switch = None
            return False
        if event == "gainFocus" and obj is pending["announcing"]:
            return False
        if is_recording_button(obj):
            return True
        if event == "gainFocus":
            # The user moved on, so what they reach is announced as usual.
            self._record_mode_switch = None
        return False

    def _announceVoiceRecordingTransition(self, transition):
        # The recording monitor samples on the background poller, so hand the
        # announcement back to NVDA's main thread before touching its UI.
        if not transition:
            return
        try:
            queueHandler.queueFunction(
                queueHandler.eventQueue,
                self._doAnnounceVoiceRecordingTransition,
                transition,
            )
        except Exception:
            self._doAnnounceVoiceRecordingTransition(transition)

    def _doAnnounceVoiceRecordingTransition(self, transition):
        indicator = conf.get("voiceMessageRecordingIndicator")
        if not transition or indicator == "none":
            return
        if transition == "sent":
            if indicator == "audio":
                winsound.PlaySound(baseDir+"send_voice_message.wav", winsound.SND_ASYNC | winsound.SND_NOSTOP)
            else:
                message(_("Record sent"))
            return
        # A canceled recording is not announced here: Unigram 13.0 raises its own
        # "Recording canceled" notification from ChatRecordButton.Cancel, which
        # Ctrl+D, the cancel button and sliding away all go through.
        if transition != "start":
            return

        # The monitor already holds the record button. Do not rescan Unigram's UIA
        # tree here, because doing so blocks NVDA while recording begins.
        try:
            button = self._voiceRecordingButton
            isVideo = bool(button and State.PRESSED in button.states)
        except Exception as error:
            log.debug("Could not inspect Unigram voice-message recording mode: %r" % error)
            isVideo = False
        if indicator == "audio":
            filename = "start_recording_video_message.wav" if isVideo else "start_recording_voice_message.wav"
            winsound.PlaySound(baseDir+filename, winsound.SND_ASYNC)
        else:
            message(_("Video") if isVideo else _("Audio"))

    def _scheduleVoiceRecordingPoll(self):
        if not self._voiceRecordingMonitorRunning:
            return
        _BackgroundPoller.schedule(
            "voiceRecording:%d" % id(self),
            _VOICE_RECORDING_POLL_INTERVAL,
            self._pollVoiceRecordingState,
        )

    def _getVoiceRecordingButton(self, focus):
        button = self._voiceRecordingButton
        if is_recording_button(button):
            return button
        if is_recording_button(focus):
            self._voiceRecordingButton = focus
            return focus
        # getElements is comparatively cheap but can fail while a packaged app is
        # starting. Try it only once per focused object, never on every poll.
        if focus is self._voiceRecordingDiscoveryFocus:
            return None
        self._voiceRecordingDiscoveryFocus = focus
        button = next((item for item in self.getElements() if is_recording_button(item)), None)
        if button:
            self._voiceRecordingButton = button
        return button

    def _getVoiceRecordingLastMessage(self):
        try:
            messages = self.getMessagesElement()
            if not messages:
                return None, None
            lastMessage = messages.lastChild
            return message_marker(lastMessage), lastMessage
        except Exception:
            return None, None

    def _handleVoiceRecordingTransition(self, transition):
        if transition in ("start", "stopped"):
            # Unigram moves the focus to the record button around these moments
            # (Unigram 13.4: as the recording locks, often before the start is seen here).
            restored = getattr(self, "_recordFocusRestoredTime", None)
            if (
                transition == "start"
                and restored is not None
                and (time.monotonic() - restored) <= _RECORD_TRANSITION_FOCUS_WINDOW
            ):
                # That move was already undone before this start was seen: tabbing to
                # the button now is the user's (6.1.8beta1).
                self._recordFocusRestoredTime = None
            else:
                self._recordTransitionTime = time.monotonic()
        if transition == "start":
            try:
                button = self._voiceRecordingButton
                isVideo = bool(button and State.PRESSED in button.states)
            except Exception:
                isVideo = False
            baseline, _lastMessage = self._getVoiceRecordingLastMessage()
            self._voiceRecordingOutcome.started(baseline, isVideo)
            self._announceVoiceRecordingTransition("start")
        elif transition == "stopped":
            self._voiceRecordingOutcome.stopped()

    def _pollVoiceRecordingOutcome(self):
        if not self._voiceRecordingOutcome.pending:
            return
        marker, lastMessage = self._getVoiceRecordingLastMessage()
        markerChanged = (
            self._voiceRecordingOutcome.baseline is not None
            and marker != self._voiceRecordingOutcome.baseline
        )
        # A message from someone else is checked first: an incoming voice message
        # also has the controls of a recorded one
        received = markerChanged and is_received_message(
            lastMessage, keywordsInMessages.get(conf.get("lang"), keywordsInMessages["en"]))
        transition = self._voiceRecordingOutcome.observe(
            marker,
            markerChanged and not received and is_recorded_message(lastMessage, self._voiceRecordingOutcome.video),
            received,
        )
        if transition:
            log.debug("Unigram voice-message recording outcome: %s" % transition)
            self._announceVoiceRecordingTransition(transition)

    def event_UIA_notification(self, obj, nextHandler, activityId=None, **kwargs):
        # Unigram 13.0 and later say "Recording canceled" themselves (ChatRecordButton.Cancel,
        # activity "RecordingCanceled"), and NVDA speaks it. UnigramPlus adds nothing to it
        # and stops watching that recording for a send.
        if activityId == "RecordingCanceled" and getattr(self, "_voiceRecordingOutcome", None):
            self._voiceRecordingOutcome.canceled()
        nextHandler()

    def _pollVoiceRecordingState(self):
        if not self._voiceRecordingMonitorRunning:
            return
        try:
            focus = api.getFocusObject()
            if getattr(focus, "appModule", None) is not self:
                return
            # Calls run in separate WindowEx instances. A cached chat control can
            # become an expensive disconnected UIA object there, and getElements()
            # would scan the call surface every 200 ms. Voice-message monitoring is
            # meaningful only in the window that owns ChatsList/Messages/TextField.
            if not self._is_main_window_object(focus):
                self._voiceRecordingDiscoveryFocus = None
                return
            self._pollVoiceRecordingOutcome()
            button = self._getVoiceRecordingButton(focus)
            active = recording_button_state(button)
            if button is not None and active is None:
                # A chat change can detach the cached UIA object. Rediscover once for
                # this focus; a second failure is not retried on every poll.
                self._voiceRecordingButton = None
                self._voiceRecordingDiscoveryFocus = None
                button = self._getVoiceRecordingButton(focus)
                active = recording_button_state(button)
            if active is None:
                self._voiceRecordingButton = None
                return
            transition = self._voiceRecordingState.visibilityChanged(active)
            if transition:
                log.debug("Unigram voice-message recording transition: %s" % transition)
            self._handleVoiceRecordingTransition(transition)
        except Exception as error:
            log.debug("Could not monitor Unigram voice-message recording UI: %r" % error)
        finally:
            self._scheduleVoiceRecordingPoll()

    def event_show(self, obj, nextHandler):
        try:
            if getattr(self, "isUnigramWindow", False):
                # 5.8.7 also cached Unigram's Go to bottom button here for its Alt+2;
                # 6.0.0's Alt+2 does without it.
                if is_recording_button(obj):
                    self._voiceRecordingButton = obj
                    self._voiceRecordingDiscoveryFocus = None
                elif getattr(obj, "UIAAutomationId", "") == "ElapsedLabel":
                    transition = self._voiceRecordingState.elapsedChanged(obj.name)
                    self._handleVoiceRecordingTransition(transition)
        finally:
            nextHandler()

    def event_nameChange(self, obj, nextHandler):
        if getattr(self, "isUnigramWindow", False) and self._mute_record_mode_switch(obj, "nameChange"):
            return
        try:
            if getattr(self, "isUnigramWindow", False) and getattr(obj, "UIAAutomationId", "") == "ElapsedLabel":
                transition = self._voiceRecordingState.elapsedChanged(obj.name)
                self._handleVoiceRecordingTransition(transition)
        finally:
            nextHandler()

    def event_stateChange(self, obj, nextHandler):
        if getattr(self, "isUnigramWindow", False) and self._mute_record_mode_switch(obj, "stateChange"):
            return
        nextHandler()

    def event_hide(self, obj, nextHandler):
        try:
            if (
                getattr(self, "isUnigramWindow", False)
                and is_recording_button(obj)
                and obj is self._voiceRecordingButton
            ):
                self._voiceRecordingButton = None
                self._voiceRecordingDiscoveryFocus = None
            elif getattr(self, "isUnigramWindow", False) and getattr(obj, "UIAAutomationId", "") == "ElapsedLabel":
                self._handleVoiceRecordingTransition(self._voiceRecordingState.hidden())
        finally:
            nextHandler()

    def event_focusEntered(self, obj, nextHandler):
        """Suppress the transient Messages-list ancestor announcement.

        Unigram recycles the virtualized message containers while navigating.  On
        the affected transitions NVDA sees ``Messages`` as a newly entered list
        ancestor and would announce "list" before the focused message.  Handle
        that exact ancestor before NVDA's object-level event queues speech.
        """
        try:
            if (
                conf.get("suppressMessagesListAnnouncement")
                and obj.role == Role.LIST
                and getattr(obj, "UIAAutomationId", "") == "Messages"
            ):
                return
        except Exception:
            pass
        nextHandler()

    # Focus change tracking
    def _restore_focus_after_record_button(self, obj):
        """Put the focus back where it was when Unigram moves it to the record button.

        5.4 and the author's 6.1.7 take Ctrl+R over, press the record button
        themselves and put the focus straight back, so the recording is announced
        but the button is not. Here Ctrl+R stays Unigram's own (5.8.7), so only the
        focus is put back: Unigram 13.4 moves it to the button as soon as Ctrl+R's
        recording locks (ChatRecordBar.OnRecordingLocked), and only that move is
        undone. Tabbing to the button reaches it as always, during a recording as
        well: the user moving there is never overridden.
        """
        if not is_recording_button(obj):
            return False
        # Its own setting, apart from how the button is announced (6.1.8beta1)
        if conf.get("keepFocusOnRecordButton"):
            return False
        moved = getattr(self, "_recordTransitionTime", None)
        recent = moved is not None and (time.monotonic() - moved) <= _RECORD_TRANSITION_FOCUS_WINDOW
        if not recent:
            # Unigram shows the record bar and moves the focus in one go, while the
            # start is only seen here on the next poll or once the elapsed time moves,
            # which waits for the microphone. A recording that the button already shows
            # and that has not been seen yet is the one this focus move belongs to (6.1.8beta1).
            state = getattr(self, "_voiceRecordingState", None)
            if state is None or state.active or not button_shows_recording(obj):
                return False
        previous = getattr(self, "_focusBeforeRecordButton", None)
        if previous is None:
            return False
        try:
            location = previous.location
            if not location or not location.width:
                self._focusBeforeRecordButton = None
                return False
            speech.cancelSpeech()
            previous.setFocus()
            # One move per transition is Unigram's: tabbing back to the button right
            # after is the user's and reaches it (6.1.8beta1).
            self._recordTransitionTime = None
            self._recordFocusRestoredTime = time.monotonic()
            return True
        except Exception:
            self._focusBeforeRecordButton = None
            return False

    @staticmethod
    def _received_sender_name(obj, profile_name):
        """The chat title to say before a received message, or None when it should not be said
        (a message with its own sender photo or header, or anything missing in the tree)."""
        if not profile_name: return None
        bubble = _relative(obj, "simpleFirstChild")
        title = _relative(profile_name, "firstChild", "name")
        if not title or not (_is_on_screen(bubble) and _is_on_screen(obj)): return None
        if getattr(bubble, "UIAAutomationId", "") in ("Photo", "1HeaderLabel", "PhotoRoot"): return None
        if bubble.location.left - obj.location.left >= 35: return None
        return title

    # Processing the message that got into focus
    def action_message_focus(self, obj):
        if not getattr(obj, "end_text", "") and hasattr(obj, "parse_name"):
            # The message had no name yet when NVDA met it (see _is_message_row)
            obj.parse_name()
        keywords = obj.keywords
        sender = ""
        header = False
        admin_label = ""
        reactions = []
        sender_message = getattr(obj, "sender_message", "") or ""
        end_text = getattr(obj, "end_text", "") or ""
        transfer = None
        file_buttons = []
        for item in _child_parts(obj):
            if item.automation_id in ("Question", "QuestionText"):
                # Processing messages containing a poll (Unigram 12.7 renamed Question to QuestionText)
                options, votes = "", ""
                for el in obj.children:
                    if el.UIAAutomationId == "Votes": votes = ". "+el.name+". "
                    elif el.role == Role.TOGGLEBUTTON and _relative(el, "firstChild", "role") == Role.PROGRESSBAR:
                        if el.childCount == 3: options += self.processing_of_answer_options_in_surveys(el)
                        elif el.childCount == 2: options+=el.children[1].name+", "
                if options: 
                    # TRANSLATORS: Label for answer options in surveys
                    options = _("Answer options")+": "+options
                obj.name = obj.name.replace(item.name+", ", item.name+votes+options)
            elif conf.get("actionDescriptionForLinks") and item.is_link and len(item.name) > 30 and not item.automation_id and _first_child_automation_id(item.element) == "Label":
                # Processing the description of the link contained in the message
                description = item.name.strip()
                if not conf.get("voiceFullDescriptionOfLinkToYoutube") and description.startswith("YouTube "):
                    description = description.split("\n")
                    description = "\n".join(description[:2])
                # We escape all symbols \
                description = description.replace("\\", "").replace("http:\\", "\\\\")
                obj.name =re.sub(r"[.,]?{}|{}".format(keywords[3], keywords[2]), r". \n{}\g<0>".format(description), obj.name)
                obj.name =re.sub(r"(https?://\S+)\?[^\s,]+", r"\g<1>", obj.name)
            elif item.automation_id == "Subtitle":
                # Before Unigram 13.0 a file's Subtitle, which shows "5.0 / 50.0 MB" while it
                # downloads or a song's "1:23 / 3:45", was a child of the message
                transfer = transfer or _subtitle_progress(item.name)
            elif item.automation_id == "HeaderLabel": header = item
            elif _is_message_file_button_part(item):
                # Only the FileButtons are opened further, so only they become NVDA objects
                button = _child_part_object(item)
                if button is not None: file_buttons.append(button)
        # Since Unigram 13.0 the Subtitle is inside the content's FileButton (5.8.7).
        # The transfer button is watched while this message keeps the focus.
        obj.transfer_button = None
        if file_buttons:
            progress, total, obj.transfer_button = _file_button_progress(file_buttons)
            if not transfer and progress: transfer = (progress, total)
        if transfer and transfer[0] not in (obj.name or ""):
            # The progress says the total, so Unigram's own copy goes. Done before anything
            # else changes the name, while the index of the time it was sent still marks
            # where the content ends.
            obj.name, removed = _drop_transfer_total(obj.name, transfer[1], obj.index_last_part_in_message)
            if obj.index_last_part_in_message: obj.index_last_part_in_message -= removed

        # Checking Whether to Add a Message Sender Name
        profile_name = self.saved_items.get("profile name")
        if conf.get("saySenderName") in ("sent", "all") and sender_message == "send" and not header: 
            # TRANSLATORS: Label for sender when message is sent by user
            sender = _("You")+".\n"
        elif conf.get("saySenderName") in ("received", "all") and not header:
            # No ":=" here: NVDA before 2024.1 runs Python 3.7
            received_sender = self._received_sender_name(obj, profile_name) 
            if received_sender: sender = received_sender+".\n"
        
        # Check the status of the message, whether it is read and sent
        # Checking only sent messages
        if keywords[0] in end_text:
            # If the message is read, delete information about it
            obj.name = obj.name.replace(keywords[0], ".", -1)
        elif keywords[1] in end_text:
            # If the message is not read, check whether it is necessary to display information about it
            if (sender_message == "received") or (profile_name and profile_name.childCount == 1):
                obj.name = obj.name.replace(keywords[1], ".", -1)
            elif conf.get("unreadBeforeMessageContent"):
                obj.name = obj.name.replace(keywords[1], ".", -1)
                obj.name = keywords[1][2:]+". "+obj.name
        if not conf.get("announce_endthe_message") and obj.index_last_part_in_message:
            obj.name = obj.name[:obj.index_last_part_in_message]
        
        # Check for administrator/owner phrases removal
        if not conf.get("notify administrators in messages"):
            # Pattern to match ", Admin. \n" or ", Owner. \n" or similar patterns with any word
            # This matches lines that start with ", " followed by any word, then ". " and a newline
            pattern = r', \w+\. \n'
            # Remove the admin/owner line if found
            obj.name = re.sub(pattern, '\n', obj.name, count=1)
            
            # Also try to remove patterns like ", Admin. \r" if they exist
            pattern_cr = r', \w+\. \r'
            obj.name = re.sub(pattern_cr, '\r', obj.name, count=1)

        obj.name = sender+obj.name
        if conf.get("messageHeaderAtTheEnd"):
            # Alt+[: the sender and the other headers after the content (5.6.2)
            # The text exactly as the name has it (no zero-width joiners removed)
            content_anchor = message_content_anchor(obj)
            if content_anchor:
                obj.name = move_message_header_after_content(obj.name, content_anchor)
        if transfer:
            # How far a download or upload is goes in front, after the header has moved,
            # so that the progress does not move along with it (5.8.7)
            obj.name = _put_transfer_progress_first(obj.name, transfer[0], sender)
        # Check if a message is selected
        selected = getattr(obj, "selected_on_focus", None)
        if selected is None: selected = State.SELECTED in obj.states
        # Not twice when the same message is announced again (5.6.3)
        if selected and not obj.name.startswith(_("Selected")+". "):
            # TRANSLATORS: Label for selected message
            obj.name = _("Selected")+". "+obj.name
        return obj.name

    # Processing the focused element from the list of chats
    def actionChatElementInFocus(self, obj):
        # Get original chat name
        chat_name = obj.name
        
        # Handle chat type ordering based on voiceTypeAfterChatName setting
        # This part remains the same as before
        title = ""
        for item in _child_parts(obj):
            if item.automation_id == "TitleLabel":
                title = item.name
                type = obj.name.split(", ")[0] if not obj.name.startswith(title) else ""
                if not type: break
                elif type and conf.get("voiceTypeAfterChatName") == "afterName":
                    obj.name = obj.name.replace(type+", "+title, title+", "+type, 1)
                elif type and conf.get("voiceTypeAfterChatName") == "don'tVoice":
                    obj.name = obj.name.replace(type+", ", "", 1)
                break
        
        # Now process Premium, Verified, Muted, Pinned, and Online based on settings
        # These are added at the end of the chat name.
        # Unigram names a chat row "type, title, status, status, ..., last message" (ChatCell),
        # so each status is removed as a field of its own: the same word in the title or in
        # the last message stays (6.0.1beta1; 6.0.0 replaced it anywhere in the name).

        # Check for premium account - remove if disabled
        if not conf.get("announce_premium_accounts", True):
            # Remove premium text from chat name
            obj.name = _without_status_field(obj.name, (_("Premium account"), "Premium account"), title)

        # Check for verified account - remove if disabled
        if not conf.get("announce_verified_accounts", True):
            # Remove verified text from chat name
            obj.name = _without_status_field(obj.name, (_("Verified account"), "Verified"), title)

        # Check for muted chat - remove if disabled
        if not conf.get("announce_muted_chats", True):
            # Remove muted text from chat name
            obj.name = _without_status_field(obj.name, (_("Muted"), "Muted"), title)

        # Pinned chats: where Unigram says it, at the end as in 6.1.7, or not at all (6.1.8beta1).
        # announce_pinned_chats is the author's own on/off, so his builds read the same file.
        position = conf.get("pinnedChatPosition") if conf.get("announce_pinned_chats", True) else "none"
        obj.name = _pinned_chat_name(
            obj.name, title, position, lambda: _uia_find_first(obj, "PinnedIcon") is not None, _("Pinned"))

        # Check for online status - remove if disabled
        if not conf.get("announce_online_status", True):
            # Remove online text from chat name
            obj.name = _without_status_field(obj.name, (online_status_label, "Online"), title)
        
        # Clean up any double commas or trailing commas
        while ", ," in obj.name:
            obj.name = obj.name.replace(", ,", ",")
        obj.name = obj.name.strip(", ")
        
        return obj.name

    @script(
        # TRANSLATORS: Input help message for toggling progress bar announcements
        description=_("Toggle progress bar announcements"),
        gesture="kb:ALT+U"
    )
    def script_toggleVoicingPerformanceIndicators(self, gesture):
        # Off, then only file uploads and downloads (5.5.3), then all progress bars
        current = conf.get("voicingPerformanceIndicators")
        if current == "none":
            conf.set("voicingPerformanceIndicators", "upload_download")
            if not File_transfer_progress_tracking.active: File_transfer_progress_tracking.start()
            # TRANSLATORS: Message spoken when only file transfer progress is announced
            message(_("Announce progress bars only during upload and download"))
        elif current == "upload_download":
            conf.set("voicingPerformanceIndicators", "all")
            if not File_transfer_progress_tracking.active: File_transfer_progress_tracking.start()
            # TRANSLATORS: Message spoken when all progress bars are announced
            message(_("Announce all progress bars"))
        else:
            conf.set("voicingPerformanceIndicators", "none")
            File_transfer_progress_tracking.stop()
            # TRANSLATORS: Message spoken when no progress bars are announced
            message(_("Do not announce any progress bars"))

    def script_reviewRecentMessage(self, gesture):
        try: index = int(gesture.mainKeyName[-1])
        except (AttributeError, ValueError): return
        if index == 0: index = 10
        obj = self.getMessagesElement()
        if not obj:
            # TRANSLATORS: Message spoken when no open chat is found
            message(_("No open chat"))
            return
        target = obj.lastChild
        if not target:
            # TRANSLATORS: Message spoken when chat is empty
            message(_("This chat is empty"))
            return
        i = 0
        while target:
            child = target.firstChild
            if child.role not in (Role.BUTTON, Role.GROUPING):
                i += 1
                if i == index:
                    message(self.action_message_focus(target))
                    api.setNavigatorObject(target)
                    break
            target = target.previous
        if i < index:
            # TRANSLATORS: Message spoken when chat is empty
            message(_("This chat is empty"))
            return

    def find_title_and_subtitle_elements(self, obj):
        """Pronađi Title i Subtitle elemente unutar objekta (slično kao u whatsapp.py za vrijeme)"""
        title = None
        subtitle = None
        
        # Prvo pokušaj pronaći direktne child elemente
        for child in obj.children:
            if child.UIAAutomationId == "Title":
                # With the file extension, which Unigram puts in a TitleTrim beside it
                title = _file_title_text(child)
            elif child.UIAAutomationId == "Subtitle":
                subtitle = child.name

        # If not found among direct children, search the whole subtree (the first element with a non-empty name)
        if not title:
            element = find_descendant_by_automation_id(obj, "Title", non_empty_name=True)
            if element: title = _file_title_text(element)
        if not subtitle:
            element = find_descendant_by_automation_id(obj, "Subtitle", non_empty_name=True)
            if element: subtitle = element.name

        return title, subtitle

    def _profile_media_content_anchor(self, obj):
        """The file or song title in a row of a chat profile's Files or Music tab, for Alt+[ to move
        the sender after it (5.6.2, lost in the 6.1.6beta1 merge); "" or None for other rows."""
        try:
            if obj.parent.UIAAutomationId != "ScrollingHost":
                return None
        except Exception:
            return None
        inside_profile_context = False
        ancestor = obj.parent
        for _depth in range(10):
            if not ancestor:
                break
            try:
                class_name = str(getattr(ancestor, "UIAClassName", "") or "").casefold()
                automation_id = str(getattr(ancestor, "UIAAutomationId", "") or "").casefold()
                if "profile" in class_name or automation_id in ("profile", "profilepage"):
                    inside_profile_context = True
                    break
                parent = ancestor.parent
            except Exception:
                break
            if not parent or parent is ancestor:
                break
            ancestor = parent
        if not inside_profile_context:
            # UnigramPlusRussianMod's profile-media signature: a Title in the surrounding profile
            # tab and a VerticalScrollBar right after its ScrollingHost. XAML page class names are
            # not UIA ancestors in every Unigram and NVDA version.
            try:
                tab_title = obj.parent.parent.firstChild.next.next
                scrollbar = obj.parent.next
                inside_profile_context = (
                    tab_title.UIAAutomationId == "Title"
                    and scrollbar.UIAAutomationId == "VerticalScrollBar"
                )
            except Exception:
                pass
        if not inside_profile_context:
            return None
        # The shared file/song cell's signature, since search and settings lists are ScrollingHosts too
        title = find_descendant_by_automation_id(obj, "Title", non_empty_name=True)
        subtitle = find_descendant_by_automation_id(obj, "Subtitle")
        file_button = find_descendant_by_automation_id(obj, "Download") or find_descendant_by_automation_id(obj, "Button")
        if not title or not subtitle or not file_button:
            return None
        return _file_title_text(title)

    def get_caret_position(self):
        """Dohvati trenutnu poziciju kursora u tekstualnom objektu"""
        try:
            obj = api.getFocusObject()
            if hasattr(obj, 'makeTextInfo'):
                info = obj.makeTextInfo(textInfos.POSITION_CARET)
                return info.bookmark
        except:
            pass
        return None

    def restore_caret_position(self, obj, bookmark):
        """Vrati kursor na prethodnu poziciju"""
        try:
            if obj and hasattr(obj, 'makeTextInfo') and bookmark:
                info = obj.makeTextInfo(textInfos.POSITION_ALL)
                info.bookmark = bookmark
                info.updateCaret()
        except:
            pass

    # Focus change tracking - AŽURIRANO prema WhatsApp pristupu
    def event_gainFocus(self, obj, nextHandler):
        if is_recording_button(obj):
            self._voiceRecordingButton = obj
        if self._restore_focus_after_record_button(obj):
            return True
        # Važno: Preskoči obradu za objekte s rolom LIST da se ne izgovara "popis"
        if obj.role == Role.LIST:
            nextHandler()
            return
        # Tells the main window from call windows, for the recording monitor and the
        # automatic focus at startup (also for objects that are not UIA)
        is_main_window = self._classify_window_surface(obj) == "main"
        if conf.get("automatically announce new messages") and Chat_update.pouse:
            # Since the timer is suspended when the program window is minimized, it needs to be restored as soon as the focus is set on some element in the window
            Chat_update.restore(self)
        if conf.get("automatically announce activity in chats") and Title_change_tracking.pouse:
            # Since the timer is suspended when the program window is minimized, it needs to be restored as soon as the focus is set on some element in the window
            Title_change_tracking.restore(self.saved_items)
        if conf.get("play_typing_sound") and (Typing_sound_tracking.pouse or not Typing_sound_tracking.active or Typing_sound_tracking.app is not self):
            # Also starts the check after the setting is turned on and after Unigram is restarted
            Typing_sound_tracking.restore(self)
        if not isinstance(obj, UIA):
            # An input method's composition/candidate objects have no UIAAutomationId, which the code
            # below relies on: the focus was not announced and an error was logged (from PR #18)
            nextHandler()
            return
        if self._album_return and self._handle_album_return(obj):
            return
        if not is_recording_button(obj):
            # Where Ctrl+R was pressed: the message field or a message, since Unigram
            # takes it anywhere in the chat (ChatView.OnPreviewKeyDown). The focus goes
            # back there, as 5.4 and 6.1.7 put it back where it was (6.1.8beta1).
            self._focusBeforeRecordButton = obj
        if self._mute_record_mode_switch(obj, "gainFocus"):
            return True
        if not File_transfer_progress_tracking.active:
            try:
                percentage = None
                if File_transfer_progress_tracking._is_transfer_button(obj):
                    percentage = File_transfer_progress_tracking._parse_percentage(
                        File_transfer_progress_tracking._read_fresh_value(obj)
                    )
                if percentage is not None and percentage < 100:
                    File_transfer_progress_tracking.start()
            except Exception:
                pass

        # Check if we need to return focus to message after closing comments
        if self.comments_closed and (self.last_message_before_comments or self.comments_message_index is not None):
            # Wait a moment for the focus to settle
            def return_focus():
                try:
                    # Prvo pokušaj pronaći originalnu poruku po objektu
                    if self.last_message_before_comments and self.last_message_before_comments.location and self.last_message_before_comments.location.width:
                        try:
                            self.last_message_before_comments.setFocus()
                            # Restore caret position if available
                            if self.comments_message_caret_position:
                                self.restore_caret_position(self.last_message_before_comments, self.comments_message_caret_position)
                            # Announce the message
                            if hasattr(self.last_message_before_comments, 'name'):
                                message(self.last_message_before_comments.name)
                        except:
                            # Ako ne uspije, pokušaj po indeksu
                            self.return_focus_by_index()
                    else:
                        # Pokušaj pronaći poruku po indeksu
                        self.return_focus_by_index()
                finally:
                    self.last_message_before_comments = None
                    self.comments_message_index = None
                    self.comments_message_text = None
                    self.comments_message_caret_position = None
                    self.comments_closed = False
            
            core.callLater(100, return_focus)
        
        # Provjera da li treba preskočiti izgovor za slider (premotavanje)
        if self.skip_slider_announcement and obj.role == Role.SLIDER:
            self.skip_slider_announcement = False
            # Ništa ne izgovaraj - samo vrati
            nextHandler()
            return
        
        # Preskoči izgovor "popis" za datum ske gumbe
        if obj.role == Role.LISTITEM and self.is_date_button(obj):
            # Samo izgovori datum bez "popis"
            message(obj.name)
            return
        
        # Preskoči izgovor "list item" za sve LISTITEM objekte - KAO U WHATSAPP
        if obj.role == Role.LISTITEM:
            # Prekini izgovor "list item" kao u WhatsApp
            speech.cancelSpeech()
            if self.is_message_object(obj):
                # action_message_focus says "Selected" for a selected message (selection mode),
                # so the state is remembered before it is discarded below
                obj.selected_on_focus = State.SELECTED in obj.states
            elif _is_chat_list_item(obj):
                # So is a picked chat in the chat list's selection mode (5.8.6). Outside it the
                # open chat is the selected one, so it is not marked.
                obj.selected_on_focus = _is_chat_selected(obj)
            obj.states.discard(State.SELECTABLE)
            obj.states.discard(State.SELECTED)
        
        # Dodaj label za dugme Repeat u dijalogu za zakazivanje poruka
        if obj.UIAAutomationId == "RepeatButton":
            # TRANSLATORS: Button label for repeat in scheduled messages dialog
            obj.name = _("Repeat")
        
        if self.isSkipName:
            self.isSkipName -= 1
            return True
        elif self.isOpenProfile:
            self.isOpenProfile = False
            panel = next((item for item in self.getElements() if item.UIAAutomationId == "ScrollingHost"), None)
            if panel and panel.firstChild:
                self.profile_panel_element = panel
                panel.firstChild.setFocus()
        elif self.execute_context_menu_option:
            self._handle_pending_context_menu_focus(obj, nextHandler)
            return
        elif self.isRecord:
            self.isRecord.setFocus()
            self.isRecord = False
            self.isSkipName = 1
            return True
        elif self.isDelete and self.deleteMessageAndChat(obj):
            return
        
        # Track chat title changes with Alt+Up/Down arrows
        if (hasattr(self, 'last_chat_title') and 
            obj.role == Role.BUTTON and 
            obj.UIAAutomationId == "Profile" and
            obj.name != self.last_chat_title):
            # If chat title changed, announce it
            self.last_chat_title = obj.name
            queueHandler.queueFunction(queueHandler.eventQueue, message, obj.name)
        elif obj.role == Role.BUTTON and obj.UIAAutomationId == "Profile":
            # Initially set chat title
            self.last_chat_title = obj.name
        
        if obj.role == Role.LISTITEM:
            if self.is_message_object(obj):
                self.saved_items.save("last focus object", obj)
                obj.name = self.action_message_focus(obj)
                # A transfer still running in this message is announced while the focus stays (5.8.7)
                transfer_button = getattr(obj, "transfer_button", None)
                if transfer_button is not None:
                    File_transfer_progress_tracking.watch(transfer_button, obj)
            elif obj.parent.UIAAutomationId == "ChatsList":
                # Remove SELECTED and SELECTABLE states to prevent "selected" and "not selected" announcements
                obj.states.discard(State.SELECTED)
                obj.states.discard(State.SELECTABLE)
                self.saved_items.save("last focused chat", obj)
                obj.name = self.actionChatElementInFocus(obj)
                if getattr(obj, "selected_on_focus", False) and not obj.name.startswith(_("Selected")+". "):
                    # TRANSLATORS: Label for selected message
                    obj.name = _("Selected")+". "+obj.name
            elif obj.parent.UIAAutomationId == "TopicList":
                # Remove SELECTED and SELECTABLE states to prevent "selected" and "not selected" announcements
                obj.states.discard(State.SELECTED)
                obj.states.discard(State.SELECTABLE)
                self.saved_items.save("last focused chat", obj)
                obj.name = self.actionChatElementInFocus(obj)
            elif obj.name.startswith("forumTopic {\n  info = forumTopicInfo {"):
                # A raw TDLib dump of a forum topic, also in the 12.x topic list, which is a ScrollingHost (from PR #18)
                obj.name = self._format_forum_topic_name(obj)
            elif obj.parent.UIAAutomationId == "ScrollingHost":
                if not _is_raw_item_name(obj.name):
                    # Unigram named the item itself, so its name is kept, as up to 5.8.7: a file in
                    # a chat profile's Files tab says "You: jfw_vlc.exe, caption, 132.7 KB", and a
                    # Premium feature "title: subtitle" (Unigram 12.10.3). 6.0.0 replaced every name
                    # here with "Title: Subtitle", which lost the file's extension, sender and caption.
                    if conf.get("messageHeaderAtTheEnd"):
                        # Alt+[ also puts the sender of a shared file or song after it (5.6.2)
                        content_anchor = self._profile_media_content_anchor(obj)
                        if content_anchor:
                            obj.name = move_profile_header_after_content(obj.name, content_anchor)
                else:
                    # Ovo su stavke u postavkama, uključujući Telegram Premium
                    # Pronađi Title i Subtitle elemente (slično kao u whatsapp.py za vrijeme)
                    title, subtitle = self.find_title_and_subtitle_elements(obj)

                    if title and subtitle:
                        # Ako imamo oba, spojimo ih
                        obj.name = f"{title}: {subtitle}"
                    elif title:
                        obj.name = title
                    elif subtitle:
                        obj.name = subtitle
                    elif obj.name == "" and obj.childCount != 0:
                        for item in obj.children: obj.name+=item.name
                    elif obj.name.startswith("inlineQueryResult"):
                        # Processing inline results
                        name = [item.name for item in obj.children if item.name != ""]
                        obj.name = ". ".join(name)
            elif obj.name == "Unigram.ViewModels.MessageViewModel": obj.name = obj.firstChild.name
            elif obj.name.startswith("EETypeRva"): 
                # Ovo su također Premium stavke, ali možda nemaju Title/Subtitle strukturu
                # Pokušajmo pronaći Title i Subtitle
                title, subtitle = self.find_title_and_subtitle_elements(obj)
                if title and subtitle:
                    obj.name = f"{title}: {subtitle}"
                elif title:
                    obj.name = title
                elif subtitle:
                    obj.name = subtitle
                else:
                    # Ako nema Title/Subtitle, koristimo originalni pristup
                    obj.name = ", ".join([item.name for item in obj.children[1:]])
            elif obj.name == "Unigram.Entities.StoragePhoto": 
                # TRANSLATORS: Label for image media type
                obj.name = _("Image")
            elif obj.name == "Unigram.ViewModels.Folders.FilterFlag": obj.name = obj.children[1].name
            elif obj.name.startswith("chatTheme {"): obj.name = obj.firstChild.name
        elif obj.role == Role.EDITABLETEXT:
            try:
                state = ""
                reply_title = ""
                # If this message input field has a composer header attached (reply or edit),
                # announce "Reply"/"Editing" instead of the usual "type a message" prompt, as
                # UnigramPlus 6.1.5 does. It always does so; the setting that turned it off (5.5.5)
                # is gone, and this search also finds the header past an extra button.
                if obj.UIAAutomationId == "TextField":
                    # The composer header's cancel button sits a few siblings before the field
                    # (an extra ButtonMore/upload ring may come between), so scan back for it.
                    cancel = obj.previous
                    for step in range(5):
                        if not cancel or cancel.UIAAutomationId == "ComposerHeaderCancel": break
                        cancel = cancel.previous
                    if cancel and cancel.UIAAutomationId == "ComposerHeaderCancel":
                        # The reply/edit glyph sits just before the cancel button.
                        glyph = cancel.previous
                        for step in range(3):
                            if not glyph or glyph.name in ("\uea4a", "\uea4b"): break
                            glyph = glyph.previous
                        if glyph and glyph.name == "\uea4b": state = "edit"
                        elif glyph and glyph.name == "\uea4a": state = "reply"
                        if state == "reply" and conf.get("announceMessageFieldChat"):
                            # A reply names who wrote the message it answers, as the header shows it (6.1.8beta1)
                            reply_title = _composer_reply_title(glyph)
                # Say where the message goes, "Message to <chat>", as LINE MR does (5.8.7).
                chat = ""
                if obj.UIAAutomationId == "TextField" and conf.get("announceMessageFieldChat"):
                    chat = self._get_message_field_chat(obj)
                if chat:
                    # Unigram's own prompt, such as "Broadcast" in a channel, is then said after
                    # the field. Unigram 13.3's own editor already gives it as the description.
                    prompt = obj.name
                    if prompt and not obj.description: obj.description = prompt
                if state or chat: obj.name = _message_field_name(chat, state, reply_title)
            except: pass
        elif obj.role == Role.LINK:
            try:
                if obj.UIAAutomationId in ("Button", "Download") and obj.parent.parent.parent.UIAAutomationId == "Messages":
                    # Announcing the name and size of the file when the focus is on the button to open or download this file
                    def action(title, subtitle):
                        arr = subtitle.split(" - ")
                        for index, value in enumerate(arr):
                            if ":" in value: 
                                # TRANSLATORS: Label for duration of media file
                                arr[index] = _("Duration")+": "+arr[index]
                            else: 
                                # TRANSLATORS: Label for size of media file
                                arr[index] = _("Size")+": "+arr[index]
                        subtitle = ". ".join(arr)
                        return ": "+title+". "+subtitle
                    if obj.next.UIAAutomationId == "Title" and obj.next.next.UIAAutomationId == "Subtitle": obj.name += action(obj.next.name, obj.next.next.name)
                    elif obj.next.next.UIAAutomationId == "Title" and obj.next.next.next.UIAAutomationId == "Subtitle": obj.name += action(obj.next.next.name, obj.next.next.next.name)
                elif obj.parent.UIAAutomationId in ("TextBlock", "Message"): pass
            except: pass
        elif obj.role == Role.BUTTON:
            try:
                # Add a label to unmute the microphone on a voice call
                # Add a label to turn on the camera on a voice call
                if obj.UIAAutomationId == "Audio" and obj.firstChild.name == "\ue720" and obj.next.UIAAutomationId == "AudioInfo": obj.name = obj.next.name
                elif obj.UIAAutomationId == "Video" and obj.firstChild.name == "\ue963": 
                    # TRANSLATORS: Button label for enabling video
                    obj.name = _("Enable video")
                elif obj.UIAAutomationId == "Video" and obj.firstChild.name == "\ue964": 
                    # TRANSLATORS: Button label for disabling video
                    obj.name = _("Disable video")
            except: pass
        elif obj.role == Role.TOGGLEBUTTON:
            try:
                # The voice/video message record button carries no text of its own, so NVDA
                # would otherwise announce its automation id as "Tn voice message". Give it a
                # clear label; while recording is in progress also read the elapsed time shown
                # next to it (a pressed toggle means video-note mode, otherwise a voice message) (5.5.7).
                # "none" leaves the name Unigram gives it, as 6.1.7 does; where the focus goes is
                # keepFocusOnRecordButton, so any label goes with either (6.1.8beta1).
                if obj.UIAAutomationId == "btnVoiceMessage" and conf.get("voiceRecordingButtonLabel") != "none":
                    isVideo = State.PRESSED in obj.states
                    withElapsed = conf.get("voiceRecordingButtonLabel") == "withElapsedTime"
                    if withElapsed and obj.next and obj.next.UIAAutomationId == "ElapsedLabel":
                        label = _("Recording a video message, elapsed time") if isVideo else _("Recording a voice message, elapsed time")
                        obj.name = label+" "+re.split(r"[.,]", obj.next.name)[0]
                    elif obj.next and obj.next.UIAAutomationId == "ElapsedLabel":
                        obj.name = _("Recording a video message") if isVideo else _("Recording a voice message")
                    else:
                        obj.name = _("Record a video message") if isVideo else _("Record a voice message")
                else:
                    # Checking if a toggle button is an answer option in a vote
                    if "reactionTypeEmoji {" in obj.name:
                        obj.name = re.sub(r"^(.+)reactionTypeEmoji.+\"(.)\".+", r"\g<1>\g<2>", obj.name, flags=re.S)
                    if obj.firstChild.UIAAutomationId == "Loading"  and obj.lastChild.UIAAutomationId == "Votes" and obj.childCount == 3: obj.name = self.processing_of_answer_options_in_surveys(obj)
            except: pass
        # In the profile-page header, the verified-badge button (IdentityRoot) is the next
        # focusable element after the chat name but carries no text of its own, so NVDA would
        # otherwise announce its automation id ("Identity root"). Replace that with the chat
        # name and member count read from the neighbouring Title and Subtitle (5.5.6).
        if obj.UIAAutomationId == "IdentityRoot" and not obj.name and conf.get("labelProfileIdentityButton"):
            obj.name = self._label_profile_identity(obj)
        if obj.name == "":
            # A button with only an icon, as the base version named it (labels in data.py)
            try:
                if obj.firstChild and obj.firstChild.name in labels_in_buttons:
                    obj.name = labels_in_buttons[obj.firstChild.name]
                elif obj.UIAAutomationId in labels_for_buttons:
                    obj.name = labels_for_buttons[obj.UIAAutomationId]
                elif obj.UIAAutomationId:
                    # "ButtonAttach" -> "Button attach"
                    obj.name = ''.join(' ' + char.lower() if char.isupper() else char for char in obj.UIAAutomationId)
                    obj.name = "".join(obj.name[1:]).capitalize()
                elif obj.childCount > 1:
                    name = [item.name for item in obj.children if item.name != ""]
                    obj.name = "/. ".join(name)
            except Exception: pass

        # Replace "38833FF26BA1D.UnigramPreview" with "Unigram" wherever it appears
        if obj.name and "38833FF26BA1D.UnigramPreview" in obj.name:
            obj.name = obj.name.replace("38833FF26BA1D.UnigramPreview", "Unigram")
        
        # Also handle the product name in the app module properties
        if hasattr(obj, 'appModule') and hasattr(obj.appModule, 'productName'):
            if obj.appModule.productName and "38833FF26BA1D.UnigramPreview" in obj.appModule.productName:
                obj.appModule.productName = obj.appModule.productName.replace("38833FF26BA1D.UnigramPreview", "Unigram")
        
        nextHandler()

    def _format_forum_topic_name(self, obj):
        """A forum topic cell as "title. time. preview" (from PR #18).
        Unigram 12.7 renamed the preview BriefInfo to BriefText; with only two labels the old
        code raised IndexError inside event_gainFocus, and the topic was not announced at all."""
        try:
            labels = [label.name for label in obj.children if label.UIAAutomationId in ("TitleLabel", "BriefInfo", "BriefText", "TimeLabel")]
        except Exception:
            return obj.name
        if len(labels) >= 3: return ". ".join((labels[0], labels[2], labels[1]))
        if labels: return ". ".join(labels)
        return obj.name

    def is_date_button(self, obj):
        """Provjeri da li je objekt datumski gumb (button unutar listitem-a)"""
        if obj.role != Role.LISTITEM:
            return False
        
        # The name is checked first: it is at hand, while counting the children asks Unigram for all of
        # them, and every message, which is focused far more often than a date, fails here
        # Provjeri da li se naziv podudara (datum)
        # Datumi su obično kratki nazivi bez novog reda
        if '\n' in obj.name:
            return False
        
        # Provjeri da li je naziv kratak (manje od 30 znakova)
        if len(obj.name) > 30:
            return False
        
        # Provjeri da li ima samo jedno dijete koje je BUTTON
        if obj.childCount != 1:
            return False
        
        child = obj.firstChild
        if child.role != Role.BUTTON:
            return False
        
        # Datumi često sadrže naziv mjeseca i broj
        # Ovo je jednostavna heuristika koja radi za većinu jezika
        month_keywords = [
            'january', 'february', 'march', 'april', 'may', 'june',
            'july', 'august', 'september', 'october', 'november', 'december',
            'januar', 'februar', 'mart', 'april', 'maj', 'jun',
            'jul', 'avgust', 'septembar', 'oktobar', 'novembar', 'decembar',
            'siječanj', 'veljača', 'ožujak', 'travanj', 'svibanj', 'lipanj',
            'srpanj', 'kolovoz', 'rujan', 'listopad', 'studeni', 'prosinac'
        ]
        
        name_lower = obj.name.lower()
        for month in month_keywords:
            if month in name_lower:
                return True
        
        # Ako nema mjeseca, možda je samo broj (npr. "1" za prvi u mjesecu)
        # Ali to bi mogao biti i neki drugi element
        return False

    def return_focus_by_index(self):
        """Vrati fokus na poruku po indeksu nakon zatvaranja komentara"""
        if self.comments_message_index is None:
            return
        
        try:
            messages_element = self.getMessagesElement()
            if not messages_element:
                return
            
            # Pronađi poruku po indeksu
            current = messages_element.firstChild
            index = 1
            
            while current:
                if self.is_message_object(current):
                    if index == self.comments_message_index:
                        current.setFocus()
                        # Restore caret position if available
                        if self.comments_message_caret_position:
                            self.restore_caret_position(current, self.comments_message_caret_position)
                        # Announce the message
                        if hasattr(current, 'name'):
                            message(current.name)
                        break
                    index += 1
                current = current.next
        except:
            pass

    # Processing item initialization - AŽURIRANO prema WhatsApp pristupu
    def chooseNVDAObjectOverlayClasses(self, obj, clsList):
        try:
            # This hook runs for every materialized UIA object, so read the automation id once.
            # Only stable marker objects identify the chat window without a parent walk;
            # focused descendants are handled once in event_gainFocus.
            automation_id = str(getattr(obj, "UIAAutomationId", "") or "")
            if automation_id in _WINDOW_SURFACE_AUTOMATION_IDS:
                self._classify_window_surface(obj)
            elif is_recording_button(obj):
                self._voiceRecordingButton = obj
            # A message can still be nameless when NVDA meets it, so a nameless one is checked by its structure
            if obj.role == Role.LISTITEM and obj.isFocusable and (obj.name or _is_message_row(obj, obj.parent)):
                parent = obj.parent
                if parent.UIAAutomationId == "ChatFolders":
                    self.tabs_folder_element = parent
                    if conf.get("voiceFolderNames") and State.SELECTED in obj.states: self.change_chats_folder(obj, parent.UIAAutomationId)
                    return True
                elif parent.UIAAutomationId == "Navigation":
                    # Tab lists (settings categories, Emoji/GIFs/Stickers tabs, since Unigram 13.1 the
                    # Chats/Settings bar) are not messages. Their Enter and Space are no longer replaced:
                    # since Unigram 13.0 the focused button opens by itself (from PR #18)
                    return
                elif parent.UIAAutomationId in ("ChatsList", "TopicList"):
                    # Remove SELECTABLE state to prevent "not selected" announcement - KAO U WHATSAPP
                    obj.states.discard(State.SELECTABLE)
                    if parent.UIAAutomationId == "ChatsList":
                        # Ctrl+Alt+Up/Down to chats with unread mentions (5.6.1) and the
                        # selection state Ctrl+Space announces (5.8.6)
                        clsList.insert(0, ChatListItem)
                    return
                elif (obj.name or "").startswith("forumTopic {"):
                    # A forum topic cell (Unigram 12.x topic list) is not a message (from PR #18)
                    return
                list_id = _holding_list_automation_id(obj, parent)
                if list_id == "ScrollingHost":
                    # The forum topic list, the settings and the stories look like the messages list,
                    # but only the Messages list holds messages
                    return
                # We check whether the element contains phrases that will help us identify it as a message.
                # Message_list_item.parse_name stores who sent it on the object itself.
                keywords = keywordsInMessages.get(conf.get("lang"), keywordsInMessages["en"])
                name = (obj.name or "")[-200:]
                is_sent_or_received = keywords[3] in name or keywords[2] in name
                if (
                    is_sent_or_received
                    or _is_message_row(obj, parent, list_id)
                    # Older Unigram versions; a message outside the screen has no width here
                    or (parent.role == Role.LISTITEM and _is_on_screen(parent) and parent.location.width > 800)
                ):
                    # Unigram 12.10.1+: Saved Messages topic rows also contain "Sent at"; only rows inside
                    # a chat's "Messages" list are messages (from PR #18). None (cannot be told, see _inside_messages) keeps the old behavior.
                    # A row whose list is already known to be Messages needs no walk up the tree.
                    if list_id == "Messages" or _inside_messages(obj) is not False:
                        clsList.insert(0, Message_list_item)
            elif conf.get("action_when_pressing_up_arrow_in_text_field") != "normal" and obj.role == Role.EDITABLETEXT and obj.UIAAutomationId == "TextField":
                # Add processing for pressing the up arrow key to the message input field
                clsList.insert(0, EditableText)
            elif obj.role == Role.BUTTON and obj.UIAAutomationId == "Profile":
                self.saved_items.save("profile name", obj)
            elif obj.UIAAutomationId in ("Audio", "Video"):
                clsList.insert(0, Audio_and_video_button)
            elif obj.UIAAutomationId == "Slider" and self._is_playback_slider(obj):
                self.saved_items.save("slider", obj)
            elif (
                File_transfer_progress_tracking._is_transfer_button(obj)
                and File_transfer_progress_tracking._parse_percentage(
                    File_transfer_progress_tracking._read_fresh_value(obj)
                ) is not None
            ):
                # A file's download or upload, announced as it progresses (5.5.3)
                clsList.insert(0, File_transfer_progress_button)
            elif conf.get("voicingPerformanceIndicators") in ("none", "upload_download") and obj.role == Role.PROGRESSBAR:
                clsList.pop(0)
        except Exception as e: 
            log.debug(f"Error in chooseNVDAObjectOverlayClasses: {e}")

    # How long a started deletion waits for Unigram's delete popup
    _DELETE_TIMEOUT_MS = 20000

    def _find_deletion_primary_button(self, obj):
        """The delete popup's confirmation button, searched from the focused popup control upwards (from PR #18)."""
        for _i in range(5):
            if obj is None:
                return None
            button = find_descendant_by_automation_id(obj, "PrimaryButton")
            if button is not None and button.role == Role.BUTTON:
                return button
            obj = _relative(obj, "parent")
        return None

    def _expire_delete(self, pending):
        # Without this a deletion that never reached the popup (e.g. the message cannot be deleted)
        # stayed pending, and Alt+Delete / Shift+Delete then only passed the key to Unigram
        if self.isDelete is pending:
            self.isDelete = False

    def deleteMessageAndChat(self, obj):
        """Handles the focus while a deletion is pending. Returns True if the focus event was consumed."""
        pending = self.isDelete
        if not pending:
            return False
        automation_id = getattr(obj, "UIAAutomationId", "") or ""
        if pending["state"] == 1:
            is_checkbox = obj.role == Role.CHECKBOX and automation_id in ("CheckBox", "RevokeCheck")
            is_primary = obj.role == Role.BUTTON and automation_id == "PrimaryButton"
            if not (is_checkbox or is_primary):
                # The popup can take seconds; other focus changes (e.g. the context menu) go through
                return False
            speech.cancelSpeech()
            if is_checkbox:
                # Checking if a checkbox needs to be checked to delete on both sides
                if pending["isCompleteDeletion"] != (State.CHECKED in obj.states):
                    obj.doAction()
                button = self._find_deletion_primary_button(obj)
                if button is None:
                    self.isDelete = False
                    return True
                button.doAction()
            else:
                obj.doAction()
            if not pending["nativeDelete"]:
                target = next((x for x in pending["elements"] if _is_on_screen(x)), None)
                if target is not None: target.setFocus()
                elif pending["list"] == "messages": self.script_toLastMessage(False)
                elif pending["list"] == "chats": self.script_toChatList(False)
            pending["state"] = 2
            return True
        # state 2: the deletion is done, announce it on the next focus
        if pending["message"] == "audio": winsound.PlaySound(baseDir+"delete.wav", winsound.SND_ASYNC)
        else: message(pending["message"])
        if pending["list"] == "messages": message(obj.name)
        elif pending["list"] == "chats": message(self.actionChatElementInFocus(obj))
        self.isDelete = False
        return True

    @script(
        # TRANSLATORS: Input help message for deleting messages or chats
        description=_("Delete a message or chat"),
        gesture="kb:ALT+delete"
    )
    def script_deletion(self, gesture):
        if not self.isDelete and not self.startDeleteMessage(False): gesture.send()
    
    @script(
        # TRANSLATORS: Input help message for deleting messages from both sides
        description=_("Delete message or chat from both sides"),
        gesture="kb:shift+delete"
    )
    def script_completeDeletion(self, gesture):
        # Messages are deleted with Unigram's own Delete key, which opens its delete popup
        if not self.isDelete and not self.startDeleteMessage(True, useNativeDelete=True): gesture.send()
    
    @script(
        # TRANSLATORS: Input help message for switching to selection mode
        description=_("Switch to selection mode"),
        gesture="kb:control+space"
    )
    def script_selectMessage(self, gesture):
        obj = api.getFocusObject()
        if self.is_message_object(obj):
            if self._is_message_selection_mode(obj):
                self._toggle_selection(obj)
                return
            list_name = "Messages"
        elif _is_chat_list_item(obj):
            if _is_chat_list_selection_mode(obj):
                self._toggle_selection(obj, _is_chat_selected)
                return
            list_name = "ChatsList"
        else:
            return
        # Outside selection mode, Select in the context menu starts it with this
        # message or chat.
        self.activate_option_for_menu((icons_from_context_menu["select"]), list_name)
    
    @script(
        # TRANSLATORS: Input help message for forwarding messages
        description=_("Forward message"),
        gesture="kb:ALT+F"
    )
    def script_forwardMessage(self, gesture):
        self.activate_option_for_menu((icons_from_context_menu["forward"]), "Messages")
    
    @script(
        # TRANSLATORS: Input help message for marking chats as read
        description=_("Mark a chat as read"),
        gesture="kb:ALT+shift+R"
    )
    def script_readMessage(self, gesture):
        self.activate_option_for_menu((icons_from_context_menu["read"], icons_from_context_menu["unread"]), "ChatsList")
    
    @script(
        # TRANSLATORS: Input help message for saving files
        description=_("Saves file"),
        gesture="kb:control+S"
    )
    def script_save_file(self, gesture):
        # Prekinuti govor na početku
        speech.cancelSpeech()
        
        # Sačuvaj trenutni fokusirani objekt
        original_focus = api.getFocusObject()
        
        # Otvori kontekstni izbornik
        KeyboardInputGesture.fromName("Applications").send()
        
        def find_and_activate_save_as():
            try:
                # Pronađi osnovni UIA element za izbornik (MenuFlyout)
                foreground = api.getForegroundObject()
                
                # Brza pretraga - koristi UIA pattern za direktan pristup djeci
                # Pronađi sve MENUITEM elemente u trenutnom fokusu
                import UIAHandler
                from comtypes import COMError
                
                try:
                    # Kreiraj UIA element za trenutni fokus
                    focus_obj = api.getFocusObject()
                    
                    # Pronađi roditeljski MenuFlyout (POPUPMENU)
                    parent_menu = None
                    current = focus_obj
                    for _ in range(5):  # Ograniči na 5 nivoa
                        if hasattr(current, 'role') and current.role == Role.POPUPMENU:
                            parent_menu = current
                            break
                        if hasattr(current, 'parent'):
                            current = current.parent
                        else:
                            break
                    
                    # Ako imamo roditeljski meni, traži stavke u njemu
                    if parent_menu and hasattr(parent_menu, 'children'):
                        # Traži stavke koje završavaju s "..." (tri tačke)
                        for item in parent_menu.children:
                            if (hasattr(item, 'role') and item.role == Role.MENUITEM and 
                                hasattr(item, 'name') and item.name and 
                                item.name.strip().endswith('...')):
                                # Pronađena stavka koja završava s "..."
                                item.setFocus()
                                KeyboardInputGesture.fromName("enter").send()
                                # Vrati fokus na originalni objekt
                                core.callLater(100, original_focus.setFocus)
                                return
                    
                    # Ako nismo pronašli po "...", pokušaj direktnom pretragom svih MENUITEM-a
                    # Kreiraj UIA uslove za pretragu
                    condition = UIAHandler.handler.clientObject.createPropertyCondition(
                        UIAHandler.UIA_ControlTypePropertyId,
                        UIAHandler.UIA_MenuItemControlTypeId
                    )
                    
                    # Pronađi sve MenuItem elemente
                    element = focus_obj.UIAElement if hasattr(focus_obj, 'UIAElement') else None
                    if element:
                        # Koristi FindAll za brzo pronalaženje svih stavki
                        items_array = element.FindAll(UIAHandler.TreeScope_Descendants, condition)
                        
                        if items_array and items_array.Length > 0:
                            # Prođi kroz sve stavke i traži "Save As..."
                            for i in range(items_array.Length):
                                item = items_array.GetElement(i)
                                name = item.CurrentName
                                if name and name.strip().endswith('...'):
                                    # Pronađena stavka koja završava s "..."
                                    # Fokusiraj se na nju i pritisni Enter
                                    from NVDAObjects.UIA import UIA
                                    ui_obj = UIA(UIAElement=item)
                                    ui_obj.setFocus()
                                    KeyboardInputGesture.fromName("enter").send()
                                    # Vrati fokus na originalni objekt
                                    core.callLater(100, original_focus.setFocus)
                                    return
                
                except (COMError, AttributeError, Exception) as e:
                    log.debug(f"UIA search error: {e}")
                
                # Ako nije pronađen, zatvori meni
                KeyboardInputGesture.fromName("escape").send()
                core.callLater(100, original_focus.setFocus)
                
            except Exception as e:
                log.error(f"Error in find_and_activate_save_as: {e}")
                # Pokušaj zatvoriti meni i vratiti fokus
                try:
                    KeyboardInputGesture.fromName("escape").send()
                    core.callLater(100, original_focus.setFocus)
                except:
                    pass
        
        # Run the search after a short pause, when the context menu has opened
        core.callLater(200, find_and_activate_save_as)

    @script(
        # TRANSLATORS: Input help message for pinning messages or chats
        description=_("Pin a message or chat")
    )
    def script_attach(self, gesture):
        self.activate_option_for_menu((icons_from_context_menu["attach"], icons_from_context_menu["unpin"]))

    def activate_option_for_menu(self, option, list_name=False):
        """Opens the context menu and runs the command with the given icon(s) when the menu gets the focus
        (event_gainFocus -> _handle_pending_context_menu_focus)."""
        if self.execute_context_menu_option: return False
        obj = api.getFocusObject()
        parent_id = getattr(_relative(obj, "parent"), "UIAAutomationId", "")
        if list_name == "Messages" and not self.is_message_object(obj): return False
        elif list_name == "ChatsList" and parent_id and parent_id != list_name: return False
        elif not list_name and (not self.is_message_object(obj) and parent_id and parent_id != "ChatsList"): return False
        # A single icon was passed as a string, where "in" would be a substring test that "" always passes
        icons = (option,) if isinstance(option, str) else tuple(option)
        pending = {"icons": icons, "moves": 0, "navigationScheduled": False, "timeoutToken": 0}
        self.execute_context_menu_option = pending
        self._arm_context_menu_timeout(pending, _CONTEXT_MENU_OPEN_TIMEOUT_MS)
        self.keys["Applications"].send()
        return True

    def _handle_pending_context_menu_focus(self, obj, nextHandler):
        pending = self.execute_context_menu_option
        role = getattr(obj, "role", None)
        target, siblings = _find_context_menu_command(obj, pending["icons"])
        if target is None and role == Role.MENUITEM and _menu_item_has_icon(obj, pending["icons"]):
            target = obj
        if target is not None:
            self.execute_context_menu_option = False
            core.callLater(_CONTEXT_MENU_STEP_DELAY_MS, self._invoke_context_menu_item, target)
            return
        if role == Role.MENUITEM and sum(1 for s in siblings if getattr(s, "role", None) == Role.MENUITEM) >= 2:
            # The command list is shown and the command is not in it (e.g. Edit on someone else's message),
            # so the menu is closed now instead of arrowing through it
            self.execute_context_menu_option = False
            self.keys["escape"].send()
            return
        if role not in (Role.MENUITEM, Role.LINK, Role.BUTTON):
            # The popup itself (or something else) got the focus first: let NVDA announce it and keep waiting
            nextHandler()
            return
        # Since Unigram 12.9 the menu of a message focuses a reaction first; Down moves to the first menu item
        self._arm_context_menu_timeout(pending, _CONTEXT_MENU_ACTIVITY_TIMEOUT_MS)
        if pending["navigationScheduled"]:
            return
        pending["moves"] += 1
        if pending["moves"] <= _CONTEXT_MENU_NAVIGATION_LIMIT:
            pending["navigationScheduled"] = True
            core.callLater(_CONTEXT_MENU_NAVIGATION_DELAY_MS, self._send_pending_context_menu_navigation_key, pending)
        else:
            self.execute_context_menu_option = False
            self.keys["escape"].send()

    def _send_pending_context_menu_navigation_key(self, pending):
        if self.execute_context_menu_option is not pending:
            return
        pending["navigationScheduled"] = False
        self.keys["downArrow"].send()

    def _invoke_context_menu_item(self, item):
        try:
            item.doAction()
        except Exception:
            log.debugWarning("Could not invoke the Unigram context-menu item", exc_info=True)
            self.keys["escape"].send()

    def _arm_context_menu_timeout(self, pending, delay_ms):
        pending["timeoutToken"] += 1
        core.callLater(delay_ms, self._expire_context_menu_option, pending, pending["timeoutToken"])

    def _expire_context_menu_option(self, pending, token):
        """Without a timeout a menu whose focus never arrived kept the command pending until some
        unrelated focus change, which then got Escape or ran a random item."""
        if self.execute_context_menu_option is not pending or pending["timeoutToken"] != token:
            return
        self.execute_context_menu_option = False
        # Only close what is still a menu: a plain Escape in the chat would navigate back
        if getattr(api.getFocusObject(), "role", None) in (Role.MENUITEM, Role.POPUPMENU):
            self.keys["escape"].send()

    def script_action_escape_key(self, gesture):
        # Check if we're in comments and mark that they're being closed
        focus_obj = api.getFocusObject()
        if focus_obj and hasattr(focus_obj, 'parent') and focus_obj.parent and focus_obj.parent.UIAAutomationId == "TopicList":
            # We're in comments, mark that they're being closed
            self.comments_closed = True

        gesture.send()
        if self.is_exit_from_media:
            # Returning from the media viewer: Unigram does not put the focus back on the message
            self.is_exit_from_media = False
            last = self.saved_items.get("last focus object")
            if _is_on_screen(last):
                last.setFocus()

    __gestures = {
        "kb:escape": "action_escape_key",
        "kb:space": "actionMediaInMessage",
        "kb:alt+downArrow": "navigateToNextChat",
        "kb:alt+upArrow": "navigateToPreviousChat",
        "kb:alt+control+leftArrow": "rewindVoiceMessageBackAltControl",
        "kb:alt+control+rightArrow": "rewindVoiceMessageForwardAltControl",
    }

    def startDeleteMessage(self, isCompleteDeletion = False, useNativeDelete = False):
        obj = api.getFocusObject()
        isMessage = self.is_message_object(obj)
        if isMessage or getattr(_relative(obj, "parent"), "UIAAutomationId", "") == "ChatsList":
            # Chats have no native Delete handler in Unigram
            useNativeDelete = useNativeDelete and isMessage
            self.isDelete = {"isCompleteDeletion": isCompleteDeletion, "elements": [], "message": "", "list": "", "state": 1, "nativeDelete": useNativeDelete}
            if isMessage:
                self.isDelete["list"] = "messages"
                if self.isDelete["isCompleteDeletion"]: 
                    # TRANSLATORS: Message spoken when message is deleted on both sides
                    self.isDelete["message"] = _("Message deleted on both sides")
                else: 
                    # TRANSLATORS: Message spoken when message is deleted
                    self.isDelete["message"] = _("Message deleted")
            elif obj.parent.UIAAutomationId == "ChatsList":
                self.isDelete["list"] = "chats"
                if obj.children[1].name == "": 
                    # TRANSLATORS: Message spoken when user leaves a group
                    self.isDelete["message"] = _("You left the group")
                elif obj.children[1].name == "": 
                    # TRANSLATORS: Message spoken when user leaves a channel
                    self.isDelete["message"] = _("You left the channel")
                elif obj.children[1].name == "" and self.isDelete["isCompleteDeletion"]: 
                    # TRANSLATORS: Message spoken when bot is removed and blocked
                    self.isDelete["message"] = _("Bot removed and blocked")
                elif obj.children[1].name == "": 
                    # TRANSLATORS: Message spoken when bot is removed
                    self.isDelete["message"] = _("Bot removed")
                elif self.isDelete["isCompleteDeletion"]: 
                    # TRANSLATORS: Message spoken when chat is deleted on both sides
                    self.isDelete["message"] = _("Chat deleted on both sides")
                else: 
                    # TRANSLATORS: Message spoken when chat is deleted
                    self.isDelete["message"] = _("Chat deleted")
            if conf.get("audioPlaybackWhenDeleted"): self.isDelete["message"] = "audio"
            pending = self.isDelete
            if useNativeDelete:
                # Unigram deletes the focused message on Delete itself and asks in its own popup (from PR #18)
                self.keys["delete"].send()
            else:
                if obj.parent.role == Role.LISTITEM: obj = obj.parent
                if obj.next and obj.next.role == Role.LISTITEM and obj.next.childCount > 1: self.isDelete["elements"].append(obj.next.firstChild)
                if obj.previous and obj.previous.role == Role.LISTITEM and obj.previous.childCount > 1: self.isDelete["elements"].append(obj.previous.firstChild)
                if obj.previous and obj.previous.previous and obj.previous.previous.role == Role.LISTITEM and obj.previous.previous.childCount > 1: self.isDelete["elements"].append(obj.previous.previous.firstChild)
                if obj.next and obj.next.next and obj.next.next.role == Role.LISTITEM and obj.next.next.childCount > 1: self.isDelete["elements"].append(obj.next.next.firstChild)
                # The delete command is run through the context menu, as Enter runs Reply
                if not self.activate_option_for_menu((icons_from_context_menu["delete"],), "Messages" if isMessage else "ChatsList"):
                    self.isDelete = False
                    return False
            if conf.get("confirmation_at_deletion"):
                # The user confirms in Unigram's popup
                self.isDelete = False
            else:
                core.callLater(self._DELETE_TIMEOUT_MS, self._expire_delete, pending)
            return True
        else: return False


    def fixedDoAction(self, obj):
        """Clicks the middle of obj with the mouse. Returns False if obj is not on screen."""
        if not _is_on_screen(obj): return False
        p = obj.location.center
        oldX, oldY = winUser.getCursorPos()
        winUser.setCursorPos(p.x, p.y)
        mouseHandler.executeMouseEvent(winUser.MOUSEEVENTF_LEFTDOWN, 0, 0)
        mouseHandler.executeMouseEvent(winUser.MOUSEEVENTF_LEFTUP, 0, 0)
        winUser.setCursorPos(oldX, oldY)
        return True

    def change_chats_folder(self, obj, parent):
        tab_items = obj.name.split(", ")
        count_chats = None
        last_selected_folder = self.saved_items.get("last selected folder")
        if last_selected_folder != tab_items[0]:
            self.saved_items.save("last selected folder", tab_items[0])
            if len(tab_items) > 1 and tab_items[1] != "0": count_chats = tab_items[1]
        else: return False
        text = self.saved_items.get("last selected folder")
        if count_chats: text+= ", "+count_chats
        queueHandler.queueFunction(queueHandler.eventQueue, message, text)

    @script(
        # TRANSLATORS: Input help message for copying broadcast data
        description=_("Copy data for broadcasting to the clipboard"),
        gesture="kb:ALT+shift+L"
    )
    def script_copy_data_for_broadcast(self, gesture):
        dialog = next((item for item in self.getElements() if item.role == Role.DIALOG), False)
        if not dialog:
            # TRANSLATORS: Message spoken when broadcast window is not found
            message(_("Broadcast window not found"))
            return False
        data_area = next((item for item in dialog.children if item.role == Role.PANE and item.UIAAutomationId == "ContentScrollViewer"), False)
        if not data_area:
            # TRANSLATORS: Message spoken when broadcast window is not found
            message(_("Broadcast window not found"))
            return False
        url = next((item for item in data_area.children if item.UIAAutomationId == "Presenter"), None)
        key = _relative(url, "next", "next")
        if not (url and key and _relative(url, "previous") and _relative(key, "previous")):
            # TRANSLATORS: Message spoken when broadcast window is not found
            message(_("Broadcast window not found"))
            return False
        result_message = f"{url.previous.name}: {url.name}\n{key.previous.name}: {key.name}"
        api.copyToClip(result_message.strip())
        # TRANSLATORS: Message template for copying URL and key to clipboard
        text_message = _("%url and %key copied to clipboard")
        text_message = text_message.replace("%url", url.previous.name)
        text_message = text_message.replace("%key", key.previous.name)
        message(text_message)

    # Function for rewinding voice messages with Alt+Control+arrow keys
    @staticmethod
    def _is_visible_slider(obj):
        try:
            location = obj.location
            return bool(obj.UIAAutomationId == "Slider" and location and location.width > 0)
        except Exception:
            # UIA objects become stale whenever Unigram rebuilds the player header
            return False

    @staticmethod
    def _is_playback_slider(obj):
        # Current Unigram exposes the Seek slider as a custom control, not a slider (PR #20)
        try: return obj.role == Role.SLIDER or obj.name == "Seek"
        except Exception: return False

    def get_playback_slider(self):
        slider = self.saved_items.get("slider")
        if self._is_visible_slider(slider): return slider
        # The slider is only saved when NVDA has created it, which may never happen, so it is searched for directly
        candidates = [item for item in find_all_descendants_by_automation_id(_get_ui_root(), "Slider") if self._is_visible_slider(item)]
        # The name "Seek" may be translated in a localized Unigram, so any visible "Slider" is the fallback
        slider = next((item for item in candidates if self._is_playback_slider(item)), None) or (candidates[0] if candidates else None)
        if slider: self.saved_items.save("slider", slider)
        return slider

    def rewind_voice_message_alt_control(self, direction):
        slider = self.get_playback_slider()
        if not slider:
            # TRANSLATORS: Message spoken when nothing is playing
            message(_("Nothing is playing right now"))
            return
        # Move focus to slider; NVDA then announces the playback position
        slider.setFocus()
        # The user still holds Ctrl+Alt: without lifting them Unigram gets Ctrl+Alt+Arrow and ignores it
        send_key_without_held_modifiers("rightArrow" if direction == "rightArrow" else "leftArrow")

    @script(
        # TRANSLATORS: Input help message for fast forwarding voice messages
        description=_("Fast forward a voice message"),
        gesture="kb:control+ALT+rightArrow"
    )    
    def script_rewindVoiceMessageForward(self, gesture):
        self.rewind_voice_message_alt_control("rightArrow")

    @script(
        # TRANSLATORS: Input help message for rewinding voice messages
        description=_("Rewind voice message"),
        gesture="kb:control+ALT+leftArrow"
    )
    def script_rewindVoiceMessageBack(self, gesture):
        self.rewind_voice_message_alt_control("leftArrow")

    @script(
        # TRANSLATORS: Input help message for rewinding voice messages
        description=_("Rewinds voice message"),
        gesture="kb:alt+control+leftArrow"
    )
    def script_rewindVoiceMessageBackAltControl(self, gesture):
        self.rewind_voice_message_alt_control("leftArrow")

    @script(
        # TRANSLATORS: Input help message for fast forwarding voice messages
        description=_("Fast forwards voice message"),
        gesture="kb:alt+control+rightArrow"
    )
    def script_rewindVoiceMessageForwardAltControl(self, gesture):
        self.rewind_voice_message_alt_control("rightArrow")

    def processing_of_answer_options_in_surveys(self, obj):
        tmp_el = obj.firstChild
        processing_of_answer_options_in_surveys = False # Checking the correctness of the answer in the vote
        while tmp_el.next: # Going through the elements, checking if this option is the correct answer in the vote
            tmp_el = tmp_el.next
            if tmp_el.name == "\uf13e": processing_of_answer_options_in_surveys = True
        # TRANSLATORS: Label for correct answer in surveys
        _("Right answer") # This is necessary for this phrase to appear in the translation dictionary
        return f'{_("Right answer")+": " if processing_of_answer_options_in_surveys else ""}{obj.name}, '


    # A timer that checks if the voice message has been converted to text
    def waiting_for_recognition(self, obj):
        # Runs on the shared background poller (as in PR #18) and gives up
        # rather than polling for ever when the transcription never arrives.
        interval = .5  # seconds
        limit = 120  # one minute
        key = "recognition:%d" % id(obj)
        state = {"polls": 0}
        def tick():
            state["polls"] += 1
            if state["polls"] > limit: return
            try:
                if not obj or not obj.next: return
                is_recognized = obj.next.UIAAutomationId == "RecognizedText" and obj.next.name
            except Exception:
                # The element no longer exists (for example, the chat was switched), stop waiting
                return
            if is_recognized:
                def speak_result():
                    try: text = obj.next.name if obj and obj.next else ""
                    except Exception: text = ""
                    message(text)
                # core.callLater runs speak_result on NVDA's main thread
                core.callLater(400, speak_result)
                try: playWaveFile(baseDir+"RecognitionFinish.wav")
                except: pass
                return
            _BackgroundPoller.schedule(key, interval, tick)
        _BackgroundPoller.schedule(key, interval, tick)

    @script(
        # TRANSLATORS: Input help message for converting voice messages to text
        description=_("Convert voice message to text"),
        gesture="kb:NVDA+ALT+R"
    )
    def script_Recognize_voice_message(self, gesture):
        obj = api.getFocusObject()
        button = next((item for item in obj.children if item.UIAAutomationId == "Recognize"), None)
        if button:
            if State.PRESSED in button.states or button.next and button.next.UIAAutomationId == "RecognizedText":
                if button.next.UIAAutomationId == "RecognizedText" and button.next.name: 
                    # TRANSLATORS: Message spoken when voice message is already converted to text
                    message(_("This voice message is already converted to text"))
                elif button.next.UIAAutomationId == "RecognizedText" and button.next.name == "": 
                    # TRANSLATORS: Message spoken when voice message conversion is in process
                    message(_("Converting this voice message is already in process"))
                return
            button.doAction()
            obj.setFocus()
            try: playWaveFile(baseDir+"RecognitionStart.wav")
            except: message("Conversion started")
            self.waiting_for_recognition(button)
        else: 
            # TRANSLATORS: Message spoken when button is not found
            message(_("Button not found"))


    @script(
        # TRANSLATORS: Input help message for toggling automatic message reading
        description=_("Enable automatic reading of new messages in the current chat"),
        gesture="kb:ALT+L"
    )
    def script_toggle_live_chat(self, gesture):
        if Chat_update.toggle(self): 
            # TRANSLATORS: Message spoken when automatic reading of messages is enabled
            message(_("Automatic reading of messages is enabled"))
        else: 
            # TRANSLATORS: Message spoken when automatic reading of new messages is disabled
            message(_("Automatic reading of new messages is disabled"))

    # Translators: Input gesture description for Alt+[ (or Alt+Х on a Russian layout).
    @script(
        description=_("Toggle whether message headers are announced before or after the message content"),
        gestures=["kb:ALT+[", "kb:ALT+Х"],
    )
    def script_toggleMessageHeaderAtTheEnd(self, gesture):
        enabled = not conf.get("messageHeaderAtTheEnd")
        conf.set("messageHeaderAtTheEnd", enabled)
        if enabled:
            message(_("Message headers will be announced after the message content"))
        else:
            message(_("Message headers will be announced before the message content"))
        return enabled

    # Translators: Input gesture description for NVDA+Alt+V in Unigram.
    @script(
        description=_("Open Unigram and UnigramPlus version information in a read-only window"),
        gesture="kb:NVDA+alt+V",
    )
    def script_announceVersions(self, gesture):
        try:
            cached_version = getattr(self, "app_version", None)
            unigram_version = str(cached_version).strip() if cached_version is not None else ""
        except Exception:
            unigram_version = ""
        if not unigram_version:
            try:
                product_version = self.productVersion
                unigram_version = str(product_version).strip() if product_version is not None else ""
            except Exception:
                unigram_version = ""
        try:
            manifest_version = addonHandler.getCodeAddon().manifest["version"]
            addon_version = str(manifest_version).strip() if manifest_version is not None else ""
        except Exception:
            addon_version = ""
        # Translators: Shown when NVDA+Alt+V is pressed in Unigram. Keep the
        # content inside braces unchanged; it is replaced with each installed version.
        version_text = _(
            "Unigram version: {unigramVersion}.\nUnigramPlus version: {addonVersion}."
        ).format(
            unigramVersion=unigram_version or "-",
            addonVersion=addon_version or "-",
        )
        TextWindow(version_text, _("UnigramPlus"), readOnly=True)
    
    @script(
        # TRANSLATORS: Input help message for showing help with shortcuts
        description=_("Show a list of all UnigramPlus shortcuts"),
        gesture="kb:ALT+H"
    )
    def script_help(self, gesture):
        a = next((item for item in list(addonHandler.getAvailableAddons()) if item.name == "unigramPlus"), None)
        a = a.getDocFilePath()
        # We replace the file extension, because we need an md file
        a = a[:-4]+"md"
        with open(a, "r", encoding="utf-8") as file:
            text = extractShortcutText(file.read())
        TextWindow(text.strip(), _("List of shortcuts"), readOnly=True)


    @script(
        # TRANSLATORS: Input help message for going to the end of chat
        description=_("Go to the end"),
        gesture="kb:ALT+end"
    )
    def script_to_down(self, gesture):
        # Since Unigram 12.7 the "Go to bottom" button is nested in the arrows overlay, so it is
        # searched in the whole window; it is hidden while the chat is already at the bottom (from PR #18)
        button = find_descendant_by_automation_id(_get_ui_root(), "MessagesButton")
        if _is_on_screen(button): button.doAction()
        else: self.script_toLastMessage(gesture)

    @script(
        # TRANSLATORS: Input help message for going to search results list
        description=_("Go to the list with search results"),
        gesture="kb:ALT+I"
    )
    def script_go_to_list_search_results(self, gesture):
        # From PR #18. Older Unigram versions exposed the result counter as a button. Current
        # versions expose a ListAutocomplete through the search field's UIA ControllerFor
        # relation. The list is collapsed until the field receives focus, so its location
        # and sibling position cannot be used to find it.
        elements = tuple(self.getElements())
        found_search_field = False
        for field in elements:
            try:
                if field.UIAAutomationId != "Field":
                    continue
                location = field.location
                if location and (location.width <= 0 or location.height <= 0):
                    continue
            except Exception:
                continue
            found_search_field = True
            try:
                controlled = tuple(field.controllerFor or ())
            except Exception:
                controlled = ()
            results_list = next((item for item in controlled
                if getattr(item, "UIAAutomationId", "") == "ListAutocomplete"), None)
            if results_list is None:
                # Some older UIA providers omit ControllerFor
                results_list = next((item for item in elements
                    if getattr(item, "UIAAutomationId", "") == "ListAutocomplete"), None)
            counter = field
            count = None
            for _step in range(_SEARCH_RESULT_COUNTER_SIBLING_LIMIT):
                counter = _relative(counter, "next")
                if not counter:
                    break
                count = _parse_search_result_counter(counter)
                if count is None:
                    continue
                if getattr(counter, "role", None) == Role.BUTTON:
                    # Older Unigram: the counter is the button that opens the list
                    try:
                        counter.doAction()
                        return True
                    except Exception:
                        break
                if count[1] <= 0:
                    # TRANSLATORS: Message spoken when the message search found nothing
                    message(_("No search results"))
                    return False
                break
            if results_list is not None or count is not None:
                try:
                    field.setFocus()
                except Exception:
                    continue
                # Down in the focused search field moves into the list of results
                queueHandler.queueFunction(queueHandler.eventQueue, self.keys["downArrow"].send)
                return True
        if found_search_field:
            # TRANSLATORS: Message spoken when the message search found nothing
            message(_("No search results"))
        else:
            # TRANSLATORS: Message spoken when button is not found
            message(_("Button not found"))
        return False

    @script(
        # TRANSLATORS: Input help message for going to next search result
        description=_("Go to the next search result"),
        gesture="kb:F3"
    )
    def script_go_to_previous_search_result(self, gesture):
        btn = next((element for element in self.getElements()
            if element.UIAAutomationId == "SearchPrevious"and element.role == Role.BUTTON), None)
        if btn and State.FOCUSABLE in btn.states: btn.doAction()
        elif btn: 
            # TRANSLATORS: Message spoken when there is no next search result
            message(_("No next search result"))
        else: 
            # TRANSLATORS: Message spoken when button is not found
            message(_("Button not found"))
    
    @script(
        # TRANSLATORS: Input help message for going to previous search result
        description=_("Go to the previous search result"),
        gesture="kb:shift+F3"
    )
    def script_go_to_next_search_result(self, gesture):
        btn = next((element for element in self.getElements()
            if element.UIAAutomationId == "SearchNext"and element.role == Role.BUTTON), None)
        if btn and State.FOCUSABLE in btn.states: btn.doAction()
        elif btn: 
            # TRANSLATORS: Message spoken when there is no previous search result
            message(_("No previous search result"))
        else: 
            # TRANSLATORS: Message spoken when button is not found
            message(_("Button not found"))

    @script(
        # TRANSLATORS: Input help message for navigating to next chat
        description=_("Navigate to next chat in the list"),
        gesture="kb:alt+downArrow"
    )
    def script_navigateToNextChat(self, gesture):
        # 1. Pošalji komandu za promjenu razgovora
        gesture.send()
        
        # 2. Prekini govor
        speech.cancelSpeech()
        
        # 3. Funkcija koja će se izvršiti nakon kratkog kašnjenja
        def after_switch():
            # 4. Ponovno prekini govor, za svaki slučaj
            speech.cancelSpeech()
            
            # 5. Pokušaj prebaciti fokus na polje za unos poruke
            targetButton = self.saved_items.get("message box")
            if not targetButton or not targetButton.location or not targetButton.location.width:
                # Ako nije u cache-u, potraži ga
                for item in reversed(self.getElements()):
                    if item.role == Role.EDITABLETEXT and item.UIAAutomationId == "TextField":
                        targetButton = item
                        self.saved_items.save("message box", item)
                        break
            
            if targetButton:
                targetButton.setFocus()
            
            # 6. Ponovno prekini govor nakon postavljanja fokusa
            speech.cancelSpeech()
            
            # 7. Sada pročitaj naslov razgovora
            self.read_chat_title_after_switch()
        
        # Pokreni nakon 0.1 sekunde
        core.callLater(100, after_switch)

    @script(
        # TRANSLATORS: Input help message for navigating to previous chat
        description=_("Navigate to previous chat in the list"),
        gesture="kb:alt+upArrow"
    )
    def script_navigateToPreviousChat(self, gesture):
        # 1. Pošalji komandu za promjenu razgovora
        gesture.send()
        
        # 2. Prekini govor
        speech.cancelSpeech()
        
        # 3. Funkcija koja će se izvršiti nakon kratkog kašnjenja
        def after_switch():
            # 4. Ponovno prekini govor, za svaki slučaj
            speech.cancelSpeech()
            
            # 5. Pokušaj prebaciti fokus na polje za unos poruke
            targetButton = self.saved_items.get("message box")
            if not targetButton or not targetButton.location or not targetButton.location.width:
                # Ako nije u cache-u, potraži ga
                for item in reversed(self.getElements()):
                    if item.role == Role.EDITABLETEXT and item.UIAAutomationId == "TextField":
                        targetButton = item
                        self.saved_items.save("message box", item)
                        break
            
            if targetButton:
                targetButton.setFocus()
            
            # 6. Ponovno prekini govor nakon postavljanja fokusa
            speech.cancelSpeech()
            
            # 7. Sada pročitaj naslov razgovora
            self.read_chat_title_after_switch()
        
        # Pokreni nakon 0.1 sekunde
        core.callLater(100, after_switch)

    def read_chat_title_after_switch(self):
        """Pročitaj naslov razgovora nakon prebacivanja"""
        # Pronađi profile button
        profile_button = self.saved_items.get("profile name")
        if not profile_button or not profile_button.location or not profile_button.location.width:
            # Pokušaj pronaći profile button ako nije u cache-u
            profile_button = next((item for item in self.getElements() if item.role == Role.BUTTON and item.UIAAutomationId == "Profile"), None)
            if profile_button:
                self.saved_items.save("profile name", profile_button)
        
        if profile_button:
            # Dohvati trenutni naslov razgovora
            current_title = profile_button.name
            
            # Provjeri da li se naslov promijenio od zadnjeg izgovorenog
            if current_title != self.last_spoken_chat_title:
                # Izgovori naslov razgovora
                message(current_title)
                # Sačuvaj zadnji izgovoreni naslov
                self.last_spoken_chat_title = current_title
