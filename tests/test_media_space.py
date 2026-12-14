"""Space on a message: pressed by the add-on before Unigram 13.3, by Unigram since.

Unigram 13.0 turned the content of photo, video, GIF, file, music and voice
messages into the FileButton that opens, plays or downloads it (commits
559a87080, bdbacff06, ed3b7004e, 8aeecd6d3 and 2890366d4), so these messages
lost their "Button" child. 13.0.1 (652d267b0) set AutomationId "Button" on the
content styles again, except that in VoiceNoteContent.xaml it went on the
voice-to-text toggle's style: the voice message's own FileButton has no
AutomationId and the "Button" inside it is that toggle. The same commit named
stickers and link previews "Button", which are hyperlinks. FileButton is a
UIA Button with a Value (the transfer progress) since Unigram 11.5.3.

Up to 13.2 Unigram has no Space action of its own, so the add-on presses the
button. Unigram 13.3 (e52878f8f, MessageSelector.OnKeyDown) clicks the
message's content on Space outside selection mode when that content is an
enabled button (a FileButton or a hyperlink such as a link preview), so Space
goes to Unigram there. It does nothing for content that only holds a button:
an album, a round video message, a call. Such content has no UIA element, so
its texts ("Subtitle", "TitleLabel", "DateLabel") sit beside its button.

An album item (AlbumContent's MessageSelector, a list item) holds just that
content button, so Right and Left Arrow look inside it to name the item.
"""

import ast
import sys
from pathlib import Path
from types import SimpleNamespace


ROOT = Path(__file__).resolve().parents[1]
SOURCE_PATH = ROOT / "addon" / "appModules" / "unigram.py"

SPACE_METHODS = [
	"_unigram_presses_content_on_space",
	"_is_media_button",
	"_is_content_button",
	"_media_button_opens_viewer",
	"_find_media_button_in_message",
	"script_actionMediaInMessage",
]


def _module():
	return ast.parse(SOURCE_PATH.read_text(encoding="utf-8"))


def _exec(nodes, namespace):
	for node in nodes:
		node.decorator_list = []
	exec(compile(ast.Module(body=nodes, type_ignores=[]), str(SOURCE_PATH), "exec"), namespace)
	return namespace


def _load_functions(names, namespace):
	nodes = [node for node in _module().body if isinstance(node, ast.FunctionDef) and node.name in names]
	return _exec(nodes, namespace)


def _load_app_methods(names, namespace):
	cls = next(node for node in _module().body if isinstance(node, ast.ClassDef) and node.name == "AppModule")
	nodes = [node for node in cls.body if isinstance(node, ast.FunctionDef) and node.name in names]
	_exec(nodes, namespace)
	return [namespace[name] for name in names]


def _node(automation_id="", role="button", width=48, children=(), file_button=False, name=""):
	"""A UIA element. ``file_button`` stands for FileButton's Value pattern."""
	node = SimpleNamespace(
		UIAAutomationId=automation_id,
		role=role,
		name=name,
		location=SimpleNamespace(width=width),
		children=list(children),
		is_file_button=file_button,
		pressed=0,
	)
	node.doAction = lambda: setattr(node, "pressed", node.pressed + 1)
	return node


def _message(*children):
	obj = SimpleNamespace(media=None, children=list(children), focused=0)
	obj.firstChild = children[0] if children else None
	for index, child in enumerate(children):
		child.next = children[index + 1] if index + 1 < len(children) else None
	obj.setFocus = lambda: setattr(obj, "focused", obj.focused + 1)
	return obj


def _press_space(message_item, selection_mode=False, unigram_version="13.1.1.0", watched=None):
	sent = []
	tracker = SimpleNamespace(
		_read_fresh_value=lambda obj: getattr(obj, "value", "100%"),
		_parse_percentage=lambda value: int(value.rstrip("%")) if value else None,
		watch=lambda button, message: watched.append((button, message)) if watched is not None else None,
	)
	namespace = {
		"Role": SimpleNamespace(LINK="link", BUTTON="button", LISTITEM="listitem"),
		"api": SimpleNamespace(getFocusObject=lambda: message_item),
		"log": SimpleNamespace(debug=lambda *args, **kwargs: None),
		"_is_file_button": lambda obj: obj.is_file_button,
		"File_transfer_progress_tracking": tracker,
	}
	_load_functions(["is_version_greater"], namespace)
	are_links, by_unigram, is_media_button, is_content_button, opens_viewer, find_button, handler = _load_app_methods(
		["_media_buttons_are_links", *SPACE_METHODS], namespace
	)
	instance = SimpleNamespace(
		productVersion=unigram_version,
		is_message_object=lambda obj: True,
		_is_message_selection_mode=lambda obj: selection_mode,
		_toggle_selection=lambda obj: sent.append("toggle"),
		_MEDIA_BUTTON_AUTOMATION_IDS=("Button", "Download"),
		_UNIGRAM_SPACE_VERSION="13.3.0.0",
		_TEXT_BESIDE_CONTENT_BUTTON_IDS=("Subtitle", "TitleLabel", "DateLabel"),
		is_exit_from_media=False,
	)
	instance._media_buttons_are_links = lambda: are_links(instance)
	instance._unigram_presses_content_on_space = lambda: by_unigram(instance)
	instance._is_media_button = lambda obj: is_media_button(instance, obj)
	instance._is_content_button = lambda obj: is_content_button(instance, obj)
	instance._media_button_opens_viewer = lambda button, album_item=None: opens_viewer(instance, button, album_item)
	instance._find_media_button_in_message = lambda obj: find_button(instance, obj)
	handler(instance, SimpleNamespace(send=lambda: sent.append("space")))
	return instance, sent


def _voice_message(with_transcription=True):
	children = [_node("Subtitle", role="text")]
	toggle = _node("Button", role="togglebutton", width=28, name="Open transcription")
	if with_transcription:
		children.append(toggle)
	voice = _node("", width=320, children=children, file_button=True)
	return voice, toggle


# 6.0.1beta1: Space on a message is the author's 6.0.0 handling, which leaves it to Unigram 13.3
# and presses album items, round video messages and calls itself. 5.8.7 also pressed the media
# of Unigram 13.0 to 13.2, which had no Space of their own; those tests went with that code.
# Following the download Space starts is tested in test_6_0_1_port.py.


def _album_item_name():
	"""Message_list_item._album_item_name, which Left and Right announce."""
	cls = next(
		node for node in _module().body
		if isinstance(node, ast.ClassDef) and node.name == "Message_list_item"
	)
	nodes = [node for node in cls.body if isinstance(node, ast.FunctionDef) and node.name == "_album_item_name"]
	namespace = _load_functions(["_relative", "_file_title_text"], {"_": lambda text: f"[{text}]"})
	return _exec(nodes, namespace)["_album_item_name"]


def _album_item(*children):
	"""An album item: a MessageSelector list item around one content control."""
	item = _node("", role="listitem", children=children)
	item.firstChild = children[0] if children else None
	return item


def test_an_album_photo_is_announced_as_a_photo_in_unigram_13():
	name = _album_item_name()

	# Without a download in progress, a photo exposes nothing inside its button.
	assert name(_album_item(_node("Button", file_button=True))) == "[Photo]"
	# The size it shows while downloading is a Subtitle inside the button.
	assert name(_album_item(_node("Button", file_button=True, children=[_node("Subtitle", role="text")]))) == "[Photo]"


def test_an_album_video_is_announced_as_a_video_in_unigram_13():
	video = _node("Button", file_button=True, children=[
		_node("Overlay", file_button=True, children=[_node("Subtitle", role="text")]),
	])

	assert _album_item_name()(_album_item(video)) == "[Video]"


def test_an_album_file_or_song_is_announced_by_its_title_in_unigram_13():
	song = _node("Button", file_button=True, children=[
		_node("Download", file_button=True),
		_node("Title", role="text", name="Track 1"),
		_node("Subtitle", role="text"),
	])

	assert _album_item_name()(_album_item(song)) == "Track 1"


def test_album_items_of_older_unigram_versions_keep_their_names():
	name = _album_item_name()

	assert name(_album_item(_node("Subtitle", role="text"), _node("Button"))) == "[Photo]"
	assert name(_album_item(_node("Texture", role="graphic"), _node("Button"))) == "[Video]"
	assert name(_album_item(_node("Button"), _node("Title", role="text", name="report.pdf"))) == "report.pdf"


def test_a_file_button_is_told_apart_by_its_value_pattern(monkeypatch):
	monkeypatch.setitem(
		sys.modules,
		"UIAHandler",
		SimpleNamespace(UIA=SimpleNamespace(UIA_IsValuePatternAvailablePropertyId="valueAvailable")),
	)
	namespace = _load_functions(["_raw_uia_property", "_is_file_button"], {})
	is_file_button = namespace["_is_file_button"]

	class Element:
		def __init__(self, available):
			self.available = available

		def GetCurrentPropertyValueEx(self, property_id, ignore_default):
			assert property_id == "valueAvailable"
			return self.available

	assert is_file_button(SimpleNamespace(UIAElement=Element(True)))
	assert not is_file_button(SimpleNamespace(UIAElement=Element(False)))
	# Not a UIA object, such as a fake or an IAccessible window.
	assert not is_file_button(SimpleNamespace())


# Unigram 13.3 and later

UNIGRAM_13_3 = "13.3.0.0"

