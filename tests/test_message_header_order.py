import ast
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest


ROOT = Path(__file__).resolve().parents[1]
SOURCE_PATH = ROOT / "addon" / "appModules" / "unigram.py"

sys.path.insert(0, str(ROOT / "addon" / "appModules"))

from message_header import (  # noqa: E402
	move_message_header_after_content,
	move_profile_header_after_content,
)


def _app_class_ast():
	module = ast.parse(SOURCE_PATH.read_text(encoding="utf-8"))
	return next(node for node in module.body if isinstance(node, ast.ClassDef) and node.name == "AppModule")


def _fake_child_parts(obj):
	"""The author's _child_parts (6.1.7) on the fake tree: each child's automation id, whether it
	is a link, its name, and the child itself as its UIA element, with the control type it caches."""
	from collections import namedtuple

	part = namedtuple("_ChildPart", ("automation_id", "is_link", "name", "element"))
	children = getattr(obj, "children", None)
	if children is None:
		children, child = [], getattr(obj, "firstChild", None)
		while child is not None:
			children.append(child)
			child = getattr(child, "next", None)
	parts = []
	for child in children:
		role = getattr(child, "role", None)
		control_type = {"button": 50000, "link": 50005}.get(role, 0)
		try:
			child.CachedControlType = control_type
		except AttributeError:
			pass
		parts.append(part(getattr(child, "UIAAutomationId", "") or "", role == "link", getattr(child, "name", "") or "", child))
	return parts


def _child_part_stubs():
	"""What action_message_focus calls on the children read by _child_parts."""
	return {
		"_child_parts": _fake_child_parts,
		"_child_part_object": lambda part: part.element,
		"_first_child_automation_id": lambda element: getattr(getattr(element, "firstChild", None), "UIAAutomationId", ""),
	}


def _load_app_method(name, namespace):
	for key, value in _child_part_stubs().items():
		namespace.setdefault(key, value)
	namespace.setdefault("_is_message_file_button_part", lambda part: False)
	method = next(
		node for node in _app_class_ast().body if isinstance(node, ast.FunctionDef) and node.name == name
	)
	method.decorator_list = []
	exec(
		compile(ast.Module(body=[method], type_ignores=[]), str(SOURCE_PATH), "exec"),
		namespace,
	)
	return namespace[name]


@pytest.mark.parametrize("separator", ["\n", "\r\n"])
def test_ordinary_message_header_moves_after_content(separator):
	name = separator.join(("Sender", "Forwarded from Source", "message body"))

	assert move_message_header_after_content(name, "message body") == separator.join(
		("message body", "Sender", "Forwarded from Source")
	)


@pytest.mark.parametrize(
	"name",
	["message without a separator", "\nbody", "header\n", "\r\nbody", "header\r\n"],
)
def test_ordinary_message_header_edge_cases_are_unchanged(name):
	assert move_message_header_after_content(name, "body") == name


def test_multiline_message_content_is_kept_together_and_transform_is_idempotent():
	name = "Sender\r\nline 1\r\nline 2"
	moved = move_message_header_after_content(name, "line 1\r\nline 2")

	assert moved == "line 1\r\nline 2\r\nSender"
	assert move_message_header_after_content(moved, "line 1\r\nline 2") == moved
	assert move_message_header_after_content("line 1\r\nline 2", "line 1\r\nline 2") == ("line 1\r\nline 2")


def test_message_focus_maps_normalized_multiline_content_back_to_crlf_summary():
	conf = SimpleNamespace(get=lambda key: key == "messageHeaderAtTheEnd")
	namespace = {
		"Role": SimpleNamespace(LINK="link", TOGGLEBUTTON="toggleButton", PROGRESSBAR="progressBar"),
		"State": SimpleNamespace(SELECTED="selected"),
		"conf": conf,
		"_": lambda text: text,
		"phrase_administrator_in_message": {"en": ("administrator", "owner")},
		"re": __import__("re"),
		"move_message_header_after_content": move_message_header_after_content,
		"message_content_anchor": lambda obj: "line 1\nline 2",
	}
	method = _load_app_method("action_message_focus", namespace)
	obj = SimpleNamespace(
		name="Sender\r\nline 1\r\nline 2",
		keywords=("seen", "not seen", "sent", "received"),
		firstChild=None,
		childCount=0,
		children=[],
		index_last_part_in_message=0,
		states=set(),
	)
	instance = SimpleNamespace(
		sender_message="",
		end_text="",
		saved_items=SimpleNamespace(get=lambda key: False),
	)

	assert method(instance, obj) == "line 1\r\nline 2\r\nSender"


def test_profile_file_name_is_announced_before_sender_from_feedback():
	name = "Ken🇹🇼 Chang: unigramPlus-5.6.1.nvda-addon"

	assert move_profile_header_after_content(name, "unigramPlus-5.6.1") == (
		"unigramPlus-5.6.1.nvda-addon, Ken🇹🇼 Chang"
	)


def test_profile_header_supports_colons_in_sender_and_split_file_titles():
	name = "ACME: Support: release.archive.tar.gz, 3 MB"

	assert move_profile_header_after_content(name, "release.archive.tar") == (
		"release.archive.tar.gz, 3 MB, ACME: Support"
	)


def test_profile_header_ignores_the_file_name_repeated_in_the_caption():
	"""Unigram joins sender and summary with ": "; the caption may name the file again."""
	assert move_profile_header_after_content("You: report.pdf, Please read report.pdf, 10 KB", "report.pdf") == (
		"report.pdf, Please read report.pdf, 10 KB, You"
	)
	assert move_profile_header_after_content("ACME: Support: a.zip, Note: a.zip, 1 MB", "a.zip") == (
		"a.zip, Note: a.zip, 1 MB, ACME: Support"
	)
	# A row without a sender stays as it is, even when its caption repeats the name
	assert move_profile_header_after_content("report.pdf, Please read report.pdf, 10 KB", "report.pdf") == (
		"report.pdf, Please read report.pdf, 10 KB"
	)


def test_profile_header_fallback_uses_the_first_sender_separator():
	assert move_profile_header_after_content("Sender: Photo") == "Photo, Sender"
	assert move_profile_header_after_content("Not a profile row") == "Not a profile row"


def test_message_focus_keeps_selected_first_and_respects_disabled_mode():
	state = {"messageHeaderAtTheEnd": True}
	conf = SimpleNamespace(get=lambda key: state.get(key, False))
	namespace = {
		"Role": SimpleNamespace(LINK="link", TOGGLEBUTTON="toggleButton", PROGRESSBAR="progressBar"),
		"State": SimpleNamespace(SELECTED="selected"),
		"conf": conf,
		"_": lambda text: text,
		"phrase_administrator_in_message": {"en": ("administrator", "owner")},
		"re": __import__("re"),
		"move_message_header_after_content": move_message_header_after_content,
		"message_content_anchor": lambda obj: obj.content_anchor,
	}
	method = _load_app_method("action_message_focus", namespace)
	obj = SimpleNamespace(
		name="Sender\r\nmessage body",
		keywords=("seen", "not seen", "sent", "received"),
		firstChild=None,
		childCount=0,
		children=[],
		index_last_part_in_message=0,
		states={"selected"},
		content_anchor="message body",
	)
	instance = SimpleNamespace(
		sender_message="",
		end_text="",
		saved_items=SimpleNamespace(get=lambda key: False),
	)

	assert method(instance, obj) == "Selected. message body\r\nSender"
	assert method(instance, obj) == "Selected. message body\r\nSender"
	state["messageHeaderAtTheEnd"] = False
	obj.name = "Sender\r\nmessage body"
	obj.states = set()
	assert method(instance, obj) == "Sender\r\nmessage body"


# 6.0.1beta1: the author's 6.0.0 names a profile's file and song rows "Title: Subtitle",
# so the file name already comes first there and Alt+[ only moves message headers.


def test_header_toggle_persists_and_announces_both_states():
	state = {"messageHeaderAtTheEnd": False}
	messages = []
	conf = SimpleNamespace(
		get=lambda key: state[key],
		set=lambda key, value: state.__setitem__(key, value),
	)
	method = _load_app_method(
		"script_toggleMessageHeaderAtTheEnd",
		{"conf": conf, "message": messages.append, "_": lambda text: text},
	)

	assert method(SimpleNamespace(), None) is True
	assert state["messageHeaderAtTheEnd"] is True
	assert messages.pop() == "Message headers will be announced after the message content"
	assert method(SimpleNamespace(), None) is False
	assert state["messageHeaderAtTheEnd"] is False
	assert messages.pop() == "Message headers will be announced before the message content"


def test_header_toggle_binds_latin_and_russian_keyboard_layouts():
	method = next(
		node
		for node in _app_class_ast().body
		if isinstance(node, ast.FunctionDef) and node.name == "script_toggleMessageHeaderAtTheEnd"
	)
	gestures = next(
		keyword.value
		for decorator in method.decorator_list
		for keyword in decorator.keywords
		if keyword.arg == "gestures"
	)

	assert [item.value for item in gestures.elts] == ["kb:ALT+[", "kb:ALT+Х"]


def test_header_order_setting_is_exposed_and_defaults_to_headers_first():
	config_source = (ROOT / "addon" / "appModules" / "cnf.py").read_text(encoding="utf-8")
	settings_source = (
		ROOT / "addon" / "GlobalPlugins" / "UnigramPlus" / "__init__.py"
	).read_text(encoding="utf-8-sig")

	assert '"messageHeaderAtTheEnd = boolean(default=False)"' in config_source
	assert '_("Announce message headers after the message content")' in settings_source
	assert 'conf.set("messageHeaderAtTheEnd", self.messageHeaderAtTheEnd.IsChecked())' in settings_source
