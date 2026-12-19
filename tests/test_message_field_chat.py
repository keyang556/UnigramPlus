"""The message field says where its message goes, as LINE MR does for LINE.

LINE MR names LINE's message box "Message to <chat>". Unigram 13.3 names its
own after the placeholder only ("Message", "Broadcast", "Message in <topic>":
ChatView.GetPlaceholder), and its native editor gives that as help text, not
as a name. The chat's name is the "Title" text of ChatView's header, the
"Profile" button, which in a forum topic is the topic's name
(ChatView.UpdateChatTitle). The header and the message field are children of
the same container; the stories window has a "TextField" reply box too.
"""

import ast
from pathlib import Path
from types import SimpleNamespace


ROOT = Path(__file__).parents[1]
SOURCE_PATH = ROOT / "addon" / "appModules" / "unigram.py"
CONFIG = ROOT / "addon" / "appModules" / "cnf.py"
SETTINGS_PANEL = ROOT / "addon" / "GlobalPlugins" / "UnigramPlus" / "__init__.py"
LOCK = ""


def _module():
	return ast.parse(SOURCE_PATH.read_text(encoding="utf-8"))


def _exec(nodes, namespace):
	for node in nodes:
		if isinstance(node, ast.FunctionDef):
			node.decorator_list = []
	exec(compile(ast.Module(body=nodes, type_ignores=[]), str(SOURCE_PATH), "exec"), namespace)
	return namespace


def _constant(name):
	return next(
		node for node in _module().body
		if isinstance(node, ast.Assign) and any(getattr(target, "id", "") == name for target in node.targets)
	)


def _helpers(namespace=None):
	namespace = namespace if namespace is not None else {}
	namespace.setdefault("_", lambda text: text)
	namespace["re"] = __import__("re")
	nodes = [_constant("_PRIVATE_USE_GLYPHS_RE")]
	nodes += [
		node for node in _module().body
		if isinstance(node, ast.FunctionDef)
		and node.name in (
			"_relative", "_is_on_screen", "_chat_title_text", "_message_field_name",
			"_reply_field_name", "_composer_reply_title",
		)
	]
	nodes.insert(1, _constant("_REPLY_TITLE_PREFIXES"))
	return _exec(nodes, namespace)


def _app_methods(names):
	app = next(node for node in _module().body if isinstance(node, ast.ClassDef) and node.name == "AppModule")
	return [node for node in app.body if isinstance(node, ast.FunctionDef) and node.name in names]


class _UIA:
	"""Stands in for NVDAObjects.UIA.UIA."""


class Element(_UIA):
	def __init__(self, role="", automation_id="", name="", children=(), description="", on_screen=True):
		self.role = role
		self.UIAAutomationId = automation_id
		self.name = name
		self.description = description
		self.location = SimpleNamespace(width=100 if on_screen else 0)
		self.parent = None
		self.previous = None
		self.next = None
		self.children = []
		self.childCount = 0
		self.firstChild = None
		self.reads = []
		self.set_children(children)

	def set_children(self, children):
		self.children = list(children)
		self.childCount = len(self.children)
		self.firstChild = self.children[0] if self.children else None
		for index, child in enumerate(self.children):
			child.parent = self
			child.previous = self.children[index - 1] if index else None
			child.next = self.children[index + 1] if index + 1 < len(self.children) else None


def _header(title):
	return Element("button", "Profile", title + ", 3 members", children=[
		Element("text", "Title", title),
		Element("text", "Subtitle", "3 members"),
	])


def _chat(title="Alice", field_name="", description="Message", extra=()):
	"""A chat's container: the header, the messages, the composer and the field."""
	field = Element("editableText", "TextField", field_name, description=description)
	header = _header(title) if title is not None else Element("button", "Other")
	container = Element("pane", children=[header, Element("list", "Messages"), *extra, field])
	return container, header, field


def _find_descendant_by_automation_id(root, automation_id, **kwargs):
	"""Stands in for the author's UIA FindFirst over root's subtree (6.0.0)."""
	pending = [root]
	while pending:
		node = pending.pop(0)
		if node.UIAAutomationId == automation_id:
			return node
		pending.extend(node.children)
	return None


def _app(saved=None):
	namespace = _helpers({
		"Role": SimpleNamespace(BUTTON="button"),
		"find_descendant_by_automation_id": _find_descendant_by_automation_id,
	})
	_exec(_app_methods(["_get_message_field_chat"]), namespace)
	saved = {} if saved is None else saved
	app = SimpleNamespace(
		saved_items=SimpleNamespace(get=lambda key: saved.get(key, False), save=saved.__setitem__),
	)
	return app, namespace["_get_message_field_chat"], saved


def test_the_name_says_the_chat_and_a_reply_names_the_person_it_goes_to():
	helpers = _helpers()
	name = helpers["_message_field_name"]

	assert name("Alice") == "Message to Alice"
	# 6.1.8beta1: a reply names who wrote the message it answers, not the chat.
	# zh_TW: "回覆 小明" rather than "回覆, 傳訊息給 小明".
	assert name("Team", "reply", "Reply to Bob") == "Reply to Bob"
	# Without the composer header's title only "Reply", never the chat's name
	assert name("Team", "reply") == "Reply"
	assert name("Alice", "edit") == "Editing, Message to Alice"
	# Without a chat, the composer state alone, as since 5.5.5.
	assert name("", "reply") == "Reply"
	assert name("", "edit") == "Editing"
	assert name("") == ""


def test_the_reply_title_is_said_in_the_add_ons_words_when_unigram_is_in_english():
	"""Unigram titles the header "Reply to {0}" or "Reply to quote from {0}" (MessageReferenceBase)
	and falls back to English for a string its language pack lacks."""
	reply = _helpers({"_": lambda text: "回覆 %s" if text == "Reply to %s" else text})["_reply_field_name"]

	assert reply("Reply to Bob") == "回覆 Bob"
	assert reply("Reply to quote from Bob") == "回覆 Bob"
	assert reply("  Reply to Team: News  ") == "回覆 Team: News"
	# Another language: Unigram's own title, which already names the person
	assert reply("回覆給 小明") == "回覆給 小明"
	assert reply("Reply to ") == "Reply to"
	assert reply("") == ""
	assert reply(None) == ""


def _reply_header(title="Reply to Bob", text="See you", with_title_label=True):
	"""ChatView's composer header while replying: MessageReply, its glyph, the cancel button."""
	children = [Element("text", "TitleLabel", title), Element("text", "Label", text)] if with_title_label else []
	reference = Element("link", "ComposerHeaderReference", "%s: %s" % (title, text), children=children)
	return [reference, Element("text", "", "\uea4a"), Element("button", "ComposerHeaderCancel")]


def test_the_reply_title_comes_from_the_composer_headers_title_label():
	title = _helpers()["_composer_reply_title"]
	header = _reply_header("Reply to Bob: the builder", "Hi")
	Element("pane", children=header)

	# The title text alone, though the name has ": " in the sender too
	assert title(header[1]) == "Reply to Bob: the builder"

	header = _reply_header("Reply to Bob", "Hi", with_title_label=False)
	Element("pane", children=header)
	assert title(header[1]) == "Reply to Bob"

	# An upload ring between them is passed over
	header = _reply_header()
	header.insert(1, Element("progressBar", "ComposerHeaderUpload"))
	Element("pane", children=header)
	assert title(header[2]) == "Reply to Bob"

	assert title(Element("text", "", "\uea4a")) == ""
	assert title(None) == ""


def test_a_secret_chat_title_loses_its_lock_glyph():
	title = _helpers()["_chat_title_text"]

	assert title(LOCK + " Alice") == "Alice"
	assert title("  Team 🚀 ") == "Team 🚀"
	assert title(None) == ""


def test_the_chat_comes_from_the_header_beside_the_field():
	_container, header, field = _chat("Alice")
	app, get_chat, saved = _app()

	assert get_chat(app, field) == "Alice"
	# Found once, then kept, as Alt+T and Alt+Shift+P keep it.
	assert saved["profile name"] is header


def test_a_forum_topic_is_named_by_the_header_as_unigram_shows_it():
	"""In a topic, ChatView's title is the topic and its subtitle "In <group>"."""
	_container, _header_button, field = _chat("Announcements")

	app, get_chat, _saved = _app()

	assert get_chat(app, field) == "Announcements"


def test_a_saved_header_of_another_container_is_not_used():
	"""The stories window's reply box is a "TextField" with no chat header."""
	_container, old_header, _field = _chat("Alice")
	story_field = Element("editableText", "TextField", "Reply privately")
	Element("pane", children=[Element("button", "Close"), story_field])
	app, get_chat, saved = _app({"profile name": old_header})

	assert get_chat(app, story_field) == ""
	assert saved["profile name"] is old_header


def test_a_saved_header_that_left_the_screen_is_looked_up_again():
	_old_container, old_header, _old_field = _chat("Alice")
	old_header.location = SimpleNamespace(width=0)
	_container, header, field = _chat("Bob")
	app, get_chat, saved = _app({"profile name": old_header})

	assert get_chat(app, field) == "Bob"
	assert saved["profile name"] is header


def test_no_header_or_title_leaves_the_field_alone():
	_container, _header_button, field = _chat(None)
	app, get_chat, _saved = _app()
	assert get_chat(app, field) == ""

	_container, header, field = _chat("Alice")
	header.set_children([Element("text", "Subtitle", "online")])
	app, get_chat, _saved = _app()
	assert get_chat(app, field) == ""

	app, get_chat, _saved = _app()
	assert get_chat(app, Element("editableText", "TextField")) == ""


def _focus(field, settings, chat="Alice"):
	"""Run the real focus handler on the message field and return it."""
	namespace = _helpers({
		"UIA": _UIA,
		"Role": SimpleNamespace(
			LISTITEM="listItem", EDITABLETEXT="editableText", LINK="link", BUTTON="button",
			TOGGLEBUTTON="toggleButton", LIST="list", SLIDER="slider",
		),
		"conf": SimpleNamespace(get=lambda key: settings.get(key, False)),
		"is_recording_button": lambda obj: False,
		"File_transfer_progress_tracking": SimpleNamespace(active=True),
		"labels_in_buttons": {},
		"labels_for_buttons": {},
		# The author's 6.0.0 focus handler also restores these trackers
		"Chat_update": SimpleNamespace(pouse=False),
		"Title_change_tracking": SimpleNamespace(pouse=False),
		"Typing_sound_tracking": SimpleNamespace(pouse=False),
	})
	_exec(_app_methods(["event_gainFocus"]), namespace)
	looked_up = []
	app = SimpleNamespace(
		isUnigramWindow=True,
		# UnigramPlus 6.1.4: Space on an album song or file sends the focus back to the message
		_album_return=None,
		_restore_focus_after_record_button=lambda obj: False,
		_mute_record_mode_switch=lambda obj, event: False,
		_remember_messages_button=lambda obj: None,
		_classify_window_surface=lambda obj: None,
		isSkipName=0,
		isOpenProfile=False,
		execute_context_menu_option=False,
		isRecord=False,
		isDelete=False,
		_get_message_field_chat=lambda obj: looked_up.append(obj) or chat,
		comments_closed=False,
		last_message_before_comments=None,
		comments_message_index=None,
		skip_slider_announcement=False,
		last_chat_title=None,
	)
	handled = []
	namespace["event_gainFocus"](app, field, lambda: handled.append(True))
	assert handled == [True]
	return field, looked_up


def _composer(glyph=None, field_name="", description="Message"):
	extra = []
	if glyph:
		extra = [Element("text", "", glyph), Element("button", "ComposerHeaderCancel")]
	return _chat("Alice", field_name, description, extra)[2]


def test_the_focused_field_is_named_after_the_chat():
	field, looked_up = _focus(_composer(), {"announceMessageFieldChat": True})

	assert field.name == "Message to Alice"
	# Unigram 13.3's own editor gives its prompt as the description, which stays.
	assert field.description == "Message"
	assert looked_up == [field]


def test_the_old_editors_prompt_is_kept_as_the_description():
	"""Before 13.3, and with the native editor off, the prompt was the field's name."""
	field, _looked_up = _focus(_composer(field_name="Broadcast", description=""), {"announceMessageFieldChat": True})

	assert field.name == "Message to Alice"
	assert field.description == "Broadcast"


def test_a_reply_names_the_person_and_editing_comes_before_the_chat():
	settings = {"announceMessageFieldChat": True}

	field = _chat("Team", "", "Message", _reply_header("Reply to Bob"))[2]
	field, _looked_up = _focus(field, settings, chat="Team")
	assert field.name == "Reply to Bob"

	# No title to read: "Reply" alone, not the chat (6.1.8beta1)
	field, _looked_up = _focus(_composer("\uea4a"), settings)
	assert field.name == "Reply"

	field, _looked_up = _focus(_composer("\uea4b"), settings)
	assert field.name == "Editing, Message to Alice"


def test_reply_and_editing_are_always_announced_as_in_6_1_7():
	"""UnigramPlus 6.1.5 to 6.1.7 name the field "Reply" or "Editing" without a setting, so the
	setting that turned it off (5.5.5) is gone (6.1.6beta1). Turned off, the person a reply
	goes to is not said either."""
	field, looked_up = _focus(_composer("\uea4a"), {})
	assert field.name == "Reply"
	assert looked_up == []

	field = _chat("Team", "", "Message", _reply_header("Reply to Bob"))[2]
	field, _looked_up = _focus(field, {})
	assert field.name == "Reply"

	field, _looked_up = _focus(_composer("\uea4b"), {})
	assert field.name == "Editing"

	# An extra button between the header and the field, which 6.1.5's check misses
	extra = [Element("text", "", "\uea4a"), Element("button", "ComposerHeaderCancel"), Element("button", "ButtonMore"), Element("button", "Upload")]
	field = _chat("Alice", "", "Message", extra)[2]
	field, _looked_up = _focus(field, {})
	assert field.name == "Reply"


def test_turned_off_the_field_is_left_as_before():
	field, looked_up = _focus(_composer(field_name="Message", description=""), {})
	assert field.name == "Message"
	assert field.description == ""
	assert looked_up == []

	assert "announceComposerState" not in SOURCE_PATH.read_text(encoding="utf-8")


def test_without_a_chat_the_field_keeps_unigrams_name():
	field, _looked_up = _focus(_composer(field_name="Reply privately", description=""), {"announceMessageFieldChat": True}, chat="")

	assert field.name == "Reply privately"
	assert field.description == ""


def test_the_setting_is_on_by_default_and_in_the_settings_panel():
	assert '"announceMessageFieldChat = boolean(default=True)"' in CONFIG.read_text(encoding="utf-8")
	panel = SETTINGS_PANEL.read_text(encoding="utf-8-sig")
	assert 'conf.get("announceMessageFieldChat")' in panel
	assert 'conf.set("announceMessageFieldChat"' in panel
