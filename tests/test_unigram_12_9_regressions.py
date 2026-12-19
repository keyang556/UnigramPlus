import ast
import sys
import threading
from pathlib import Path
from types import SimpleNamespace


ROOT = Path(__file__).parents[1]
SOURCE_PATH = ROOT / "addon" / "appModules" / "unigram.py"


class Node:
	def __init__(
		self,
		name="",
		children=None,
		role=None,
		parent=None,
		automation_id="",
		class_name="",
		focusable=True,
	):
		self.name = name
		self.children = children or []
		self.role = role
		self.parent = parent
		self.UIAAutomationId = automation_id
		self.UIAClassName = class_name
		self.isFocusable = focusable
		self.states = set()
		self.next = None
		self.previous = None
		self.actions = 0
		for index, child in enumerate(self.children):
			child.parent = self
			child.previous = self.children[index - 1] if index else None
			child.next = self.children[index + 1] if index + 1 < len(self.children) else None

	@property
	def childCount(self):
		return len(self.children)

	@property
	def firstChild(self):
		return self.children[0] if self.children else None

	def doAction(self):
		self.actions += 1

	@property
	def lastChild(self):
		return self.children[-1] if self.children else None


def _load_module_members(names, namespace):
	module = ast.parse(SOURCE_PATH.read_text(encoding="utf-8"))
	members = []
	for node in module.body:
		if isinstance(node, (ast.FunctionDef, ast.ClassDef)) and node.name in names:
			if isinstance(node, ast.FunctionDef):
				node.decorator_list = []
			members.append(node)
	exec(compile(ast.Module(body=members, type_ignores=[]), str(SOURCE_PATH), "exec"), namespace)
	return namespace


def _load_app_method(name, namespace):
	module = ast.parse(SOURCE_PATH.read_text(encoding="utf-8"))
	app_module = next(
		node for node in module.body if isinstance(node, ast.ClassDef) and node.name == "AppModule"
	)
	method = next(node for node in app_module.body if isinstance(node, ast.FunctionDef) and node.name == name)
	method.decorator_list = []
	exec(compile(ast.Module(body=[method], type_ignores=[]), str(SOURCE_PATH), "exec"), namespace)
	return namespace[name]


def test_context_menu_icon_matching_handles_unigram_12_9_wrappers_and_cycles():
	namespace = _load_module_members(
		{"_walk_bounded_descendants", "_menu_item_has_icon"},
		{},
	)
	icon = Node("\ue74d")
	wrapper = Node(children=[Node(children=[icon])])
	icon.children = [wrapper]

	assert namespace["_menu_item_has_icon"](wrapper, "\ue74d")
	assert not namespace["_menu_item_has_icon"](wrapper, "\ue8b2")


# 6.0.1beta1: context-menu commands (Enter, Backspace, Alt+F, Alt+Shift+R, Ctrl+Space), Shift+Delete,
# Alt+End and the recognition of messages use the author's 6.0.0 code (partly from PR #18). The
# tests of 5.8.7's own versions of them, such as its raw UIA menu probe, went with that code.


def test_chat_deletion_does_not_wait_for_a_menu_focus_event():
	source = SOURCE_PATH.read_text(encoding="utf-8")

	assert "if state == 0:" not in source


def test_native_delete_preserves_the_confirmation_dialog_setting():
	sent = []
	focus = Node(parent=Node(role="group"))
	namespace = {
		"api": SimpleNamespace(getFocusObject=lambda: focus),
		"Role": SimpleNamespace(LISTITEM="listItem"),
		"conf": SimpleNamespace(get=lambda key: True),
		"core": SimpleNamespace(
			callLater=lambda *args: (_ for _ in ()).throw(
				AssertionError("confirmed deletion must not schedule automatic activation")
			),
		),
		"_": lambda text: text,
	}
	_load_module_members({"_relative"}, namespace)
	method = _load_app_method("startDeleteMessage", namespace)
	instance = SimpleNamespace(
		is_message_object=lambda obj: True,
		keys={
			"delete": SimpleNamespace(send=lambda: sent.append("delete")),
			"Applications": SimpleNamespace(send=lambda: sent.append("applications")),
		},
		_expire_native_delete=lambda pending: None,
	)

	assert method(instance, True, True)
	assert sent == ["delete"]
	assert instance.isDelete is False


def test_native_delete_activates_the_focused_primary_button_from_the_popup():
	class UnexpectedAdjacentTarget:
		@property
		def location(self):
			raise AssertionError("native deletion must not inspect cached adjacent rows")

	role = SimpleNamespace(MENUITEM="menuItem", CHECKBOX="checkBox", BUTTON="button")
	state = SimpleNamespace(CHECKED="checked")
	primary = Node(role=role.BUTTON, automation_id="PrimaryButton")
	namespace = {
		"Role": role,
		"State": state,
		"conf": SimpleNamespace(get=lambda key: False),
		"speech": SimpleNamespace(cancelSpeech=lambda: None),
	}
	method = _load_app_method("deleteMessageAndChat", namespace)
	instance = SimpleNamespace(
		isDelete={
			"state": 1,
			"isCompleteDeletion": True,
			"elements": [UnexpectedAdjacentTarget()],
			"list": "other",
			"nativeDelete": True,
		},
		_find_deletion_primary_button=lambda obj: False,
	)

	assert method(instance, primary)

	assert primary.actions == 1
	assert instance.isDelete["state"] == 2
	assert "def _find_deletion_primary_button" in SOURCE_PATH.read_text(encoding="utf-8")


def test_native_delete_ignores_unrelated_buttons_while_the_popup_is_loading():
	role = SimpleNamespace(MENUITEM="menuItem", CHECKBOX="checkBox", BUTTON="button")
	cancelled = []
	namespace = {
		"Role": role,
		"State": SimpleNamespace(CHECKED="checked"),
		"conf": SimpleNamespace(get=lambda key: False),
		"speech": SimpleNamespace(cancelSpeech=lambda: cancelled.append(True)),
	}
	method = _load_app_method("deleteMessageAndChat", namespace)
	pending = {
		"state": 1,
		"isCompleteDeletion": True,
		"elements": [],
		"list": "messages",
		"nativeDelete": True,
	}
	instance = SimpleNamespace(isDelete=pending)

	for automation_id in ("CalendarButton", "Attach", "SecondaryButton", ""):
		button = Node(role=role.BUTTON, automation_id=automation_id)
		assert not method(instance, button)
		assert button.actions == 0

	assert instance.isDelete is pending
	assert pending["state"] == 1
	assert cancelled == []


def test_context_menu_delete_finds_the_popup_primary_button_by_automation_id():
	role = SimpleNamespace(MENUITEM="menuItem", CHECKBOX="checkBox", BUTTON="button")
	state = SimpleNamespace(CHECKED="checked")
	checkbox = Node(role=role.CHECKBOX, automation_id="CheckBox")
	primary = Node(role=role.BUTTON, automation_id="PrimaryButton")
	popup = Node(children=[checkbox, primary])
	namespace = {
		"Role": role,
		"State": state,
		"conf": SimpleNamespace(get=lambda key: False),
		"speech": SimpleNamespace(cancelSpeech=lambda: None),
	}
	method = _load_app_method("deleteMessageAndChat", namespace)
	instance = SimpleNamespace(
		isDelete={
			"state": 1,
			"isCompleteDeletion": True,
			"elements": [],
			"list": "other",
			"nativeDelete": False,
		},
		_find_deletion_primary_button=lambda obj: primary if obj is checkbox else False,
	)

	method(instance, checkbox)

	assert checkbox.actions == 1
	assert primary.actions == 1
	assert instance.isDelete["state"] == 2


def test_chat_delete_popup_without_checkbox_uses_its_primary_button():
	role = SimpleNamespace(MENUITEM="menuItem", CHECKBOX="checkBox", BUTTON="button")
	primary = Node(role=role.BUTTON, automation_id="PrimaryButton")
	namespace = {
		"Role": role,
		"State": SimpleNamespace(CHECKED="checked"),
		"conf": SimpleNamespace(get=lambda key: False),
		"speech": SimpleNamespace(cancelSpeech=lambda: None),
	}
	method = _load_app_method("deleteMessageAndChat", namespace)
	instance = SimpleNamespace(
		isDelete={
			"state": 1,
			"isCompleteDeletion": True,
			"elements": [],
			"list": "chats",
			"nativeDelete": False,
		},
		script_toChatList=lambda gesture: None,
	)

	assert method(instance, primary)
	assert primary.actions == 1
	assert instance.isDelete["state"] == 2


def test_inline_button_workaround_was_removed_after_unigram_fixed_its_automation_peer():
	source = SOURCE_PATH.read_text(encoding="utf-8")

	# Unigram 12.9.1 now exposes reply-markup labels through GetNameCore. Keeping
	# any raw TextPattern probing here would reintroduce multi-second UIA stalls
	# while NVDA materializes messages, bot lists, chat rows, or reaction popups.
	for removed_symbol in (
		"_clean_inline_button_text",
		"_is_inline_button_list_item",
		"_inline_button_descendant_text",
		"_queue_inline_button_text_read",
		"ReplyMarkupInlineButtonListItem",
		"_unigramPlusInlineButtonName",
	):
		assert removed_symbol not in source


def test_saved_messages_topic_workaround_is_absent_after_unigram_native_fix():
	source = SOURCE_PATH.read_text(encoding="utf-8")

	assert "_SAVED_MESSAGES_TOPIC_TYPE_NAME" not in source
	assert "_repair_saved_messages_topic_name" not in source
	assert "Telegram.Td.Api.SavedMessagesTopic" not in source


def test_saved_items_uses_only_a_valid_focused_window_handle():
	focus = SimpleNamespace(windowHandle=200)
	namespace = _load_module_members(
		{"Saved_items"},
		{"api": SimpleNamespace(getFocusObject=lambda: focus)},
	)
	saved_items = namespace["Saved_items"]()
	saved_items._items = {}

	saved_items.save("last message", "message in first window")
	assert saved_items.get("last message") == "message in first window"

	focus.windowHandle = 201
	assert saved_items.get("last message") is False
	saved_items.save("last message", "message in second window")
	assert saved_items._items == {
		200: {"last message": "message in first window"},
		201: {"last message": "message in second window"},
	}

	for invalid_window_handle in (None, 0, -1, True, "201"):
		focus = SimpleNamespace(windowHandle=invalid_window_handle)
		assert saved_items.get("last message") is False
		saved_items.save("last message", "must not be cached")

	focus = SimpleNamespace()
	assert saved_items.get("last message") is False
	saved_items.save("last message", "must not be cached")
	assert saved_items._items == {
		200: {"last message": "message in first window"},
		201: {"last message": "message in second window"},
	}


def test_wrapped_chat_row_is_accepted_for_alt_shift_r_context_menu():
	role = SimpleNamespace(LISTITEM="listItem")
	namespace = _load_module_members(
		{"_find_ancestor_by_automation_id", "_is_chat_list_item"},
		{"Role": role},
	)
	chat_list = Node(role="list", automation_id="ChatsList")
	wrapper = Node(parent=chat_list)
	chat = Node(role=role.LISTITEM, parent=wrapper, class_name="ChatListListViewItem")

	assert namespace["_is_chat_list_item"](chat)
	assert not namespace["_is_chat_list_item"](
		Node(role=role.LISTITEM, parent=Node(automation_id="SettingsList"))
	)


def _load_context_menu_claim():
	return _load_module_members(
		{"_claim_context_menu_option"},
		{"_CONTEXT_MENU_CLAIM_LOCK": threading.Lock()},
	)["_claim_context_menu_option"]


def test_context_menu_timeout_arming_invalidates_the_previous_timer():
	scheduled = []
	method = _load_app_method(
		"_arm_context_menu_timeout",
		{"core": SimpleNamespace(callLater=lambda *args: scheduled.append(args))},
	)
	pending = {"icons": "reply", "moves": 0, "timeoutToken": 0}
	instance = SimpleNamespace(_expire_context_menu_option=lambda pending, token: None)

	method(instance, pending, 10000)
	method(instance, pending, 3000)

	assert pending["timeoutToken"] == 2
	assert scheduled == [
		(10000, instance._expire_context_menu_option, pending, 1),
		(3000, instance._expire_context_menu_option, pending, 2),
	]

