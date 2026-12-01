import ast
from pathlib import Path
from types import SimpleNamespace


ROOT = Path(__file__).resolve().parents[1]
SOURCE_PATH = ROOT / "addon" / "appModules" / "unigram.py"
_UNSET = object()


class Node:
	def __init__(
		self,
		*,
		parent=None,
		role="listItem",
		automation_id="",
		class_name="",
		cached_class_name=_UNSET,
		selection_item_pattern=_UNSET,
		toggle_pattern=_UNSET,
		name="",
		focusable=True,
	):
		self.parent = parent
		self.role = role
		self.UIAAutomationId = automation_id
		self.UIAClassName = class_name
		self.UIAElement = SimpleNamespace(
			cachedClassName=class_name if cached_class_name is _UNSET else cached_class_name
		)
		if selection_item_pattern is not _UNSET:
			self.UIASelectionItemPattern = selection_item_pattern
		if toggle_pattern is not _UNSET:
			self.UIATogglePattern = toggle_pattern
		self.name = name
		self.isFocusable = focusable
		self.states = set()


def _source_module():
	return ast.parse(SOURCE_PATH.read_text(encoding="utf-8"))


def _load_members(names, namespace):
	members = [
		node
		for node in _source_module().body
		if isinstance(node, ast.FunctionDef) and node.name in names
	]
	exec(compile(ast.Module(body=members, type_ignores=[]), str(SOURCE_PATH), "exec"), namespace)
	return namespace


def _load_overlay_chooser(namespace):
	app_module = next(
		node for node in _source_module().body if isinstance(node, ast.ClassDef) and node.name == "AppModule"
	)
	chooser = next(
		node
		for node in app_module.body
		if isinstance(node, ast.FunctionDef) and node.name == "chooseNVDAObjectOverlayClasses"
	)
	chooser.decorator_list = []
	exec(compile(ast.Module(body=[chooser], type_ignores=[]), str(SOURCE_PATH), "exec"), namespace)
	return namespace["chooseNVDAObjectOverlayClasses"]


def _message_predicate():
	namespace = {"Role": SimpleNamespace(LISTITEM="listItem")}
	_load_members({"_find_ancestor_by_automation_id", "_is_message_list_item"}, namespace)
	return namespace["_is_message_list_item"]


def _chat_predicate():
	namespace = {"Role": SimpleNamespace(LISTITEM="listItem")}
	_load_members({"_find_ancestor_by_automation_id", "_is_chat_list_item"}, namespace)
	return namespace["_is_chat_list_item"]


def _overlay_classes_for(obj, **extra_namespace):
	message_overlay = type("Message_list_item", (), {})
	chat_overlay = type("ChatListItem", (), {})
	namespace = {
		"Role": SimpleNamespace(LISTITEM="listItem", EDITABLETEXT="editableText", BUTTON="button"),
		"State": SimpleNamespace(SELECTED="selected"),
		"Message_list_item": message_overlay,
		"ChatListItem": chat_overlay,
		"EditableText": type("EditableText", (), {}),
		"Audio_and_video_button": type("Audio_and_video_button", (), {}),
		"keywordsInMessages": {"en": ("seen", "not seen", "Sent at", "Received at")},
		"conf": SimpleNamespace(get=lambda key: "en" if key == "lang" else "normal"),
		"_WINDOW_SURFACE_AUTOMATION_IDS": frozenset(),
		"_is_chat_list_item": _chat_predicate(),
		"_is_message_list_item": _message_predicate(),
		"is_recording_button": lambda candidate: False,
	}
	namespace.update(extra_namespace)
	chooser = _load_overlay_chooser(namespace)
	app = SimpleNamespace(
		isUnigramWindow=True,
		sender_message="unchanged",
		end_text="unchanged",
		_remember_messages_button=lambda candidate: None,
	)
	classes = []
	chooser(app, obj, classes)
	return classes, app, message_overlay, chat_overlay


# 6.0.1beta1: a message is recognized the author's 6.0.0 way, by Unigram's "Sent at" or
# "Received at" in its name and the Messages list above it. 5.8.7 used MessageSelector's class
# and patterns; those tests went with that code.


class _RawElement:
	"""A UIA element chain, the way it is readable before NVDA builds objects."""

	def __init__(self, automation_id="", parent=None):
		self.CurrentAutomationId = automation_id
		self._parent = parent


class _RawWalker:
	def GetParentElement(self, element):
		return element._parent


def test_the_messages_ancestor_is_found_through_raw_uia_before_nvda_objects_exist():
	"""Overlay selection decides once, so it must not depend on NVDA's parents.

	If the parent chain is unreachable at that moment, the message never gets
	its overlay, and Enter, ALT+C and the message arrow keys stay dead on it for
	as long as it lives. The raw element chain is readable right away.
	"""
	import sys
	from types import SimpleNamespace

	namespace = {"Role": SimpleNamespace(LISTITEM="listItem", WINDOW="window")}
	_load_members({"_find_ancestor_by_automation_id"}, namespace)
	find_ancestor = namespace["_find_ancestor_by_automation_id"]

	messages_element = _RawElement("Messages")
	row_element = _RawElement("", messages_element)
	message = Node(class_name="ToggleButton")
	message.parent = None  # NVDA cannot walk up yet
	message.UIAElement = _RawElement("", row_element)

	sys.modules["UIAHandler"] = SimpleNamespace(
		handler=SimpleNamespace(baseTreeWalker=_RawWalker())
	)
	try:
		found = find_ancestor(message, ("Messages",), max_depth=8)
		assert found is not None
		assert found.UIAAutomationId == "Messages"
	finally:
		del sys.modules["UIAHandler"]
