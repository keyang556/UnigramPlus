"""Where "Pinned" is said in the chat list (6.1.8beta1).

Since Unigram 13.2.2 (78f91defc "Pinned chat accessibility") ChatCell names a
pinned chat "type, title, statuses, Pinned, unread, muted, last message" itself
(AccDescrChatPinned), also while unread messages hide its pin icon. UnigramPlus
6.1.7 took that word out and put "Pinned" at the end only when it found the
"PinnedIcon", so a pinned chat with unread messages was not called pinned at all.
Forum topics and Saved Messages topics are never called pinned by Unigram.

The setting: where Unigram says it (the default), at the end (6.1.7), or not at
all, which is the author's own announce_pinned_chats turned off.
"""

import ast
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SOURCE_PATH = ROOT / "addon" / "appModules" / "unigram.py"
CONFIG = ROOT / "addon" / "appModules" / "cnf.py"
SETTINGS_PANEL = ROOT / "addon" / "GlobalPlugins" / "UnigramPlus" / "__init__.py"


def _module():
	return ast.parse(SOURCE_PATH.read_text(encoding="utf-8"))


def _pinned_chat_name():
	module = _module()
	nodes = [
		node for node in module.body
		if (isinstance(node, ast.FunctionDef) and node.name in ("_without_status_field", "_pinned_chat_name"))
		or (isinstance(node, ast.Assign) and any(getattr(target, "id", "") == "_PINNED_STATUS_WORDS" for target in node.targets))
	]
	namespace = {}
	exec(compile(ast.Module(body=nodes, type_ignores=[]), str(SOURCE_PATH), "exec"), namespace)
	return namespace["_pinned_chat_name"]


class Icon:
	"""Stands in for the search for the row's PinnedIcon, counting the searches."""

	def __init__(self, shown):
		self.shown = shown
		self.searches = 0

	def __call__(self):
		self.searches += 1
		return self.shown


# Unigram 13.2.2 and later
PINNED = "Group, Team, Pinned, 2 new messages, Bob: hello, Received at 10:00"
# Before 13.2.2, or a forum topic
UNNAMED = "Group, Team, Bob: hello, Received at 10:00"


def test_where_unigram_says_it_the_name_is_left_alone_and_nothing_is_searched():
	name = _pinned_chat_name()
	icon = Icon(False)

	assert name(PINNED, "Team", "unigram", icon) == PINNED
	assert icon.searches == 0


def test_at_the_end_as_in_6_1_7_also_while_unread_messages_hide_the_icon():
	name = _pinned_chat_name()
	icon = Icon(False)

	assert name(PINNED, "Team", "end", icon) == "Group, Team, 2 new messages, Bob: hello, Received at 10:00, Pinned"
	# Unigram's word is enough
	assert icon.searches == 0


def test_not_at_all():
	name = _pinned_chat_name()

	assert name(PINNED, "Team", "none", Icon(True)) == UNNAMED.replace("Bob", "2 new messages, Bob")
	assert name(UNNAMED, "Team", "none", Icon(True)) == UNNAMED


def test_a_row_unigram_does_not_call_pinned_gets_it_at_the_end_from_its_icon():
	name = _pinned_chat_name()

	for position in ("unigram", "end"):
		assert name(UNNAMED, "Team", position, Icon(True)) == UNNAMED + ", Pinned"
		icon = Icon(False)
		assert name(UNNAMED, "Team", position, icon) == UNNAMED
		assert icon.searches == 1


def test_the_word_in_a_title_or_a_message_is_not_taken_for_the_status():
	name = _pinned_chat_name()
	row = "Group, Pinned, Bob: Pinned, Received at 10:00"

	assert name(row, "Pinned", "none", Icon(False)) == row
	assert name(row, "Pinned", "end", Icon(False)) == row


def test_the_catalogs_word_and_chinese_wordings_are_unigrams_word_too():
	name = _pinned_chat_name()

	row = "群組, 小組, 已置頂, 小明: 你好"
	assert name(row, "小組", "end", Icon(False), "已釘選") == "群組, 小組, 小明: 你好, 已釘選"
	row = "Groupe, Équipe, Épinglé, Bob: salut"
	assert name(row, "Équipe", "none", Icon(False), "Épinglé") == "Groupe, Équipe, Bob: salut"


def test_the_chat_list_uses_the_setting_and_the_authors_on_off():
	source = SOURCE_PATH.read_text(encoding="utf-8")
	assert 'conf.get("pinnedChatPosition") if conf.get("announce_pinned_chats", True) else "none"' in source
	assert '"pinnedChatPosition": ("unigram", "end")' in CONFIG.read_text(encoding="utf-8")


def test_the_settings_offer_the_three_choices_and_keep_the_authors_key():
	source = SETTINGS_PANEL.read_text(encoding="utf-8-sig")
	panel = next(
		node for node in ast.parse(source).body
		if isinstance(node, ast.ClassDef) and node.name == "UnigramPlusSettings"
	)
	choices = next(
		node for node in panel.body
		if isinstance(node, ast.Assign) and any(getattr(target, "id", "") == "listPinnedChats" for target in node.targets)
	)
	assert [key.value for key in choices.value.keys] == ["unigram", "end", "none"]
	assert 'Like version 6.1.7: at the end' in source
	# The checklist no longer has a pinned item, so the choice is the only control
	assert '_("Pinned chat")' not in source
	keys = next(
		node for node in panel.body
		if isinstance(node, ast.Assign) and any(getattr(target, "id", "") == "chatListAnnouncementKeys" for target in node.targets)
	)
	assert "announce_pinned_chats" not in [key.value for key in keys.value.elts]
	assert 'conf.set("announce_pinned_chats", pinned != "none")' in source
