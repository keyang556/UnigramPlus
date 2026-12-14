"""6.1.6beta2: file names with their extension, and Ctrl+C left to Unigram again.

Unigram's SharedFileCell (the files of a chat profile's Files tab), DocumentContent and
AudioContent split a file name at its last dot: "jfw_vlc." in "Title" and "exe" in the
"TitleTrim" text right after it. The Files tab row itself is named by Unigram with the
message summary, "You: jfw_vlc.exe, caption, 132.7 KB". Up to 5.8.7 UnigramPlus kept that
name; 6.0.0 renamed every row of a ScrollingHost "Title: Subtitle", which said
"jfw_vlc.: 132.7 KB — date" without the extension, the sender or the caption.

Unigram's ChatView copies the focused message on Ctrl+C with its formatting (only the
selected part of its text, if any) and the messages picked in selection mode, and says
"Text copied" itself; it does nothing on a link. 5.5.6 to 5.8.7 copied only a focused
link and left the rest to Unigram; 6.0.0 copied the plain text itself again and added
Ctrl+Shift+C, which copied through the context menu.
"""

import ast
import re
import sys
from pathlib import Path
from types import SimpleNamespace


ROOT = Path(__file__).resolve().parents[1]
SOURCE_PATH = ROOT / "addon" / "appModules" / "unigram.py"
DATA = ROOT / "addon" / "appModules" / "data.py"
sys.path.insert(0, str(ROOT / "addon" / "appModules"))

from message_header import move_profile_header_after_content  # noqa: E402


def _module():
	return ast.parse(SOURCE_PATH.read_text(encoding="utf-8-sig"))


def _exec(nodes, namespace):
	for node in nodes:
		if isinstance(node, ast.FunctionDef):
			node.decorator_list = []
	exec(compile(ast.Module(body=nodes, type_ignores=[]), str(SOURCE_PATH), "exec"), namespace)
	return namespace


def _helpers(namespace=None):
	"""_relative, _file_title_text and _is_raw_item_name with the pattern they use."""
	namespace = {} if namespace is None else namespace
	namespace.setdefault("re", re)
	nodes = [
		node for node in _module().body
		if (isinstance(node, ast.FunctionDef) and node.name in ("_relative", "_file_title_text", "_is_raw_item_name"))
		or (isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "_RAW_ITEM_NAME")
	]
	return _exec(nodes, namespace)


def _class_methods(class_name, names):
	cls = next(node for node in _module().body if isinstance(node, ast.ClassDef) and node.name == class_name)
	return [node for node in cls.body if isinstance(node, ast.FunctionDef) and node.name in names]


class _Node:
	"""A UIA element with its siblings linked, as NVDA's tree gives them."""

	def __init__(self, automation_id="", name="", children=(), role="text", class_name=""):
		self.UIAAutomationId = automation_id
		self.UIAClassName = class_name
		self.name = name
		self.role = role
		self.children = list(children)
		self.childCount = len(self.children)
		self.firstChild = self.children[0] if self.children else None
		self.parent = None
		self.next = None
		for index, child in enumerate(self.children):
			child.parent = self
			child.next = self.children[index + 1] if index + 1 < len(self.children) else None


def _find_descendant(root, automation_id, non_empty_name=False):
	for child in root.children:
		if child.UIAAutomationId == automation_id and (child.name or not non_empty_name):
			return child
		found = _find_descendant(child, automation_id, non_empty_name)
		if found:
			return found
	return None


def _file_cell(title="jfw_vlc.", trim="exe", subtitle="132.7 KB — 12/1/2026 at 9:32 AM"):
	"""SharedFileCell's texts: the download button, then the name split at its last dot."""
	return [
		_node_button(),
		_Node("Title", title),
		_Node("TitleTrim", trim),
		_Node("Subtitle", subtitle),
	]


def _node_button():
	return _Node("Download", role="button")


# --- the file name with its extension


def test_a_file_title_keeps_the_extension_unigram_shows_beside_it():
	file_title_text = _helpers()["_file_title_text"]
	row = _Node(children=_file_cell())

	assert file_title_text(row.children[1]) == "jfw_vlc.exe"


def test_a_title_without_a_trimmed_extension_is_said_as_it_is():
	file_title_text = _helpers()["_file_title_text"]
	song = _Node(children=[_Node("Title", "Track 1"), _Node("Subtitle", "3:12")])
	alone = _Node("Title", "report.pdf")

	assert file_title_text(song.children[0]) == "Track 1"
	assert file_title_text(alone) == "report.pdf"


def test_a_title_that_cannot_be_read_gives_no_text():
	file_title_text = _helpers()["_file_title_text"]

	class Gone:
		UIAAutomationId = "Title"

		@property
		def name(self):
			raise RuntimeError("element not available")

	assert file_title_text(Gone()) == ""
	# An empty title is not made of its extension alone
	row = _Node(children=[_Node("Title", ""), _Node("TitleTrim", "exe")])
	assert file_title_text(row.children[0]) == ""


def test_an_album_file_is_named_with_its_extension():
	cls = next(node for node in _module().body if isinstance(node, ast.ClassDef) and node.name == "Message_list_item")
	nodes = [node for node in cls.body if isinstance(node, ast.FunctionDef) and node.name == "_album_item_name"]
	name = _exec(nodes, _helpers({"_": lambda text: f"[{text}]"}))["_album_item_name"]
	button = _Node("Button", role="button", children=_file_cell())
	item = _Node("", role="listItem", children=[button])

	assert name(item) == "jfw_vlc.exe"


def test_list_items_named_after_their_data_object_are_raw():
	is_raw = _helpers()["_is_raw_item_name"]

	for raw in (
		"",
		"   ",
		None,
		"EETypeRva:0x00ABCDEF",
		"Unigram.ViewModels.MessageViewModel",
		"Telegram.Td.Api.PremiumFeatureProfileBadge",
		"forumTopic {\n  info = forumTopicInfo {",
		"premiumFeatureUniqueStickers {\n}",
		"inlineQueryResultArticle {\n  id = \"1\"",
	):
		assert is_raw(raw), raw


def test_names_unigram_gives_its_list_items_are_kept():
	is_raw = _helpers()["_is_raw_item_name"]

	for named in (
		"You: jfw_vlc.exe, Here it's Jaws scrypt for VLC, 132.7 KB",
		"Alice: Track 1.mp3, 4.1 MB",
		# PromoPopup names a Premium feature "title: subtitle" itself since Unigram 12.10.3
		"Unlimited Cloud Storage: 4 GB per each document, unlimited storage for your chats and media overall.",
		"Unigram is great: a caption",
	):
		assert not is_raw(named), named


# --- the Files tab row, through the real focus handler


class _UIA(_Node):
	pass


def _files_tab_row(name, cell=None, in_profile=True):
	"""A row of a chat profile's Files tab: a list item in the tab's ScrollingHost."""
	row = _UIA("", name, children=cell if cell is not None else _file_cell(), role="listItem")
	row.states = set()
	host = _Node("ScrollingHost", children=[row], role="list")
	page = _Node("", children=[host], class_name="Telegram.Views.ProfilePage" if in_profile else "Telegram.Views.SettingsPage")
	host.parent = page
	return row


def _focus(row, header_after_content=False):
	"""Run event_gainFocus on a row and return the name it leaves for NVDA to say."""
	namespace = {
		"UIA": _UIA,
		"re": re,
		"Role": SimpleNamespace(
			LISTITEM="listItem", EDITABLETEXT="editableText", LIST="list", SLIDER="slider",
			BUTTON="button", LINK="link", TOGGLEBUTTON="toggleButton",
		),
		"State": SimpleNamespace(SELECTED="selected", SELECTABLE="selectable"),
		"conf": SimpleNamespace(get=lambda key: header_after_content if key == "messageHeaderAtTheEnd" else False),
		"Chat_update": SimpleNamespace(pouse=False),
		"Title_change_tracking": SimpleNamespace(pouse=False),
		"Typing_sound_tracking": SimpleNamespace(pouse=False),
		"labels_in_buttons": {},
		"labels_for_buttons": {},
		"is_recording_button": lambda obj: False,
		"File_transfer_progress_tracking": SimpleNamespace(active=True),
		"speech": SimpleNamespace(cancelSpeech=lambda: None),
		"_": lambda text: text,
		"_is_chat_list_item": lambda obj: False,
		"find_descendant_by_automation_id": _find_descendant,
		"move_profile_header_after_content": move_profile_header_after_content,
	}
	_helpers(namespace)
	_exec(_class_methods("AppModule", ["event_gainFocus", "find_title_and_subtitle_elements", "_profile_media_content_anchor"]), namespace)
	app = SimpleNamespace(
		_album_return=None,
		_restore_focus_after_record_button=lambda obj: False,
		_mute_record_mode_switch=lambda obj, event: False,
		_classify_window_surface=lambda obj: None,
		isSkipName=0,
		isOpenProfile=False,
		execute_context_menu_option=False,
		isRecord=False,
		isDelete=False,
		is_message_object=lambda obj: False,
		is_date_button=lambda obj: False,
		comments_closed=False,
		last_message_before_comments=None,
		comments_message_index=None,
		skip_slider_announcement=False,
		last_chat_title=None,
	)
	app.find_title_and_subtitle_elements = lambda obj: namespace["find_title_and_subtitle_elements"](app, obj)
	app._profile_media_content_anchor = lambda obj: namespace["_profile_media_content_anchor"](app, obj)
	handled = []
	namespace["event_gainFocus"](app, row, lambda: handled.append(True))
	assert handled == [True]
	return row.name


def test_a_file_in_the_files_tab_keeps_the_name_unigram_gives_it():
	"""The user's report: "You: jfw_vlc.exe, ..." without UnigramPlus, "jfw_vlc.: 132.7 KB — ..." with it."""
	name = "You: jfw_vlc.exe, Here it's Jaws scrypt for VLC, 132.7 KB"

	assert _focus(_files_tab_row(name)) == name


def test_message_headers_after_the_content_put_the_sender_after_the_file():
	name = "You: jfw_vlc.exe, Here it's Jaws scrypt for VLC, 132.7 KB"

	assert _focus(_files_tab_row(name), header_after_content=True) == (
		"jfw_vlc.exe, Here it's Jaws scrypt for VLC, 132.7 KB, You"
	)


def test_a_caption_that_names_the_file_again_stays_whole():
	"""Greptile on PR #51: the last copy of the name split the caption."""
	name = "You: report.pdf, Please read report.pdf, 10 KB"
	cell = [_node_button(), _Node("Title", "report."), _Node("TitleTrim", "pdf"), _Node("Subtitle", "10 KB")]

	assert _focus(_files_tab_row(name, cell=cell), header_after_content=True) == (
		"report.pdf, Please read report.pdf, 10 KB, You"
	)


def test_only_profile_media_rows_have_their_sender_moved():
	"""Search and settings lists are ScrollingHosts too."""
	name = "Alice: jfw_vlc.exe, 132.7 KB"

	assert _focus(_files_tab_row(name, in_profile=False), header_after_content=True) == name
	# A profile row that is not a shared file or song (no file button)
	cell = [_Node("Title", "Alice"), _Node("Subtitle", "online")]
	assert _focus(_files_tab_row(name, cell=cell), header_after_content=True) == name


def test_a_row_unigram_does_not_name_is_named_after_its_title_and_subtitle():
	"""Settings and Premium rows named after their data object, as in 6.0.0, now with the extension."""
	assert _focus(_files_tab_row("EETypeRva:0x00ABCDEF")) == "jfw_vlc.exe: 132.7 KB — 12/1/2026 at 9:32 AM"
	premium = [_Node("Title", "Unlimited Cloud Storage"), _Node("Subtitle", "4 GB per each document")]
	assert _focus(_files_tab_row("premiumFeatureImprovedDownloadSpeed {\n}", cell=premium)) == (
		"Unlimited Cloud Storage: 4 GB per each document"
	)
	texts = [_Node("", "Reaction"), _Node("", "👍")]
	assert _focus(_files_tab_row("", cell=texts)) == "Reaction👍"


# --- Ctrl+C


def _copy_message(focus):
	spoken, copied, sent = [], [], []
	namespace = {
		"api": SimpleNamespace(getFocusObject=lambda: focus, copyToClip=copied.append),
		"message": spoken.append,
		"_": lambda text: text,
	}
	_helpers(namespace)
	_exec(_class_methods("AppModule", ["script_copyMessage"]), namespace)
	namespace["script_copyMessage"](SimpleNamespace(), SimpleNamespace(send=lambda: sent.append(True)))
	return copied, spoken, sent


def test_ctrl_c_on_a_message_is_left_to_unigram():
	message = _Node("", "Alice: Hello", role="listItem")
	_Node("Messages", children=[message])

	assert _copy_message(message) == ([], [], [True])


def test_ctrl_c_on_anything_else_is_left_to_unigram():
	field = _Node("TextField", "draft", role="editableText")
	orphan = _Node("", "no parent")

	assert _copy_message(field) == ([], [], [True])
	assert _copy_message(orphan) == ([], [], [True])


def test_ctrl_c_on_a_link_in_a_message_copies_the_link():
	"""Unigram does nothing on a link, so UnigramPlus copies it, as since 5.5.6."""
	for parent in ("TextBlock", "Message"):
		link = _Node("", " https://example.com/file \n", role="link")
		_Node(parent, children=[link])

		assert _copy_message(link) == (["https://example.com/file"], ["Link copied"], [])


def test_ctrl_c_on_a_link_without_text_says_so():
	link = _Node("", "", role="link")
	_Node("TextBlock", children=[link])

	assert _copy_message(link) == ([], ["This message does not contain text"], [])


def test_ctrl_shift_c_and_its_context_menu_icons_are_gone():
	names = {node.name for node in ast.walk(_module()) if isinstance(node, ast.FunctionDef)}
	assert "script_copy" not in names
	assert "control+shift+c" not in SOURCE_PATH.read_text(encoding="utf-8-sig").casefold()

	data = {"_": lambda text: text}
	exec(compile(DATA.read_text(encoding="utf-8-sig"), str(DATA), "exec"), data)
	assert "copy" not in data["icons_from_context_menu"]
	assert "copy_before_11_13_2" not in data["icons_from_context_menu"]
