"""What 6.0.1beta1 changed in the author's 6.0.0 code while bringing this fork's features back.

The author's UnigramPlus 6.0.0 (upstream/master, e894bc78e) is the base. Where
both had a fix, his stays; these tests cover the places where his code was
changed so that this fork's features work on it, and the fixes found on the way.
"""

import ast
from pathlib import Path
from types import SimpleNamespace


ROOT = Path(__file__).resolve().parents[1]
UNIGRAM = ROOT / "addon" / "appModules" / "unigram.py"
CNF = ROOT / "addon" / "appModules" / "cnf.py"
DATA = ROOT / "addon" / "appModules" / "data.py"
TELEGRAM = ROOT / "addon" / "appModules" / "telegram.py"
GLOBAL_PLUGIN = ROOT / "addon" / "GlobalPlugins" / "UnigramPlus" / "__init__.py"


def _module(path):
	return ast.parse(path.read_text(encoding="utf-8-sig"))


def _app_method(name, namespace):
	app = next(node for node in _module(UNIGRAM).body if isinstance(node, ast.ClassDef) and node.name == "AppModule")
	method = next(node for node in app.body if isinstance(node, ast.FunctionDef) and node.name == name)
	method.decorator_list = []
	exec(compile(ast.Module(body=[method], type_ignores=[]), str(UNIGRAM), "exec"), namespace)
	return namespace[name]


def _app_methods(names, namespace):
	return {name: _app_method(name, namespace) for name in names}


class Element:
	def __init__(self, automation_id="", role="button", value="", width=40, children=()):
		self.UIAAutomationId = automation_id
		self.role = role
		self.value = value
		self.location = SimpleNamespace(width=width)
		self.children = list(children)
		self.log = []

	def doAction(self):
		self.log.append("press")

	def setFocus(self):
		self.log.append("focus")


def _space(message):
	"""Run the author's 13.3 Space on a message, with the download follow-up added in 6.0.1beta1."""
	watched = []
	sent = []
	tracking = SimpleNamespace(
		watch=lambda button, obj: watched.append((button, obj)),
		_read_fresh_value=lambda button: button.value,
		_parse_percentage=lambda value: int(value.rstrip("%")) if value else None,
	)
	namespace = {"Role": SimpleNamespace(BUTTON="button", LINK="link"), "File_transfer_progress_tracking": tracking}
	methods = _app_methods(["_space_on_message", "_media_button_opens_viewer", "_is_not_downloaded"], namespace)
	app = SimpleNamespace(
		is_exit_from_media=False,
		_MEDIA_BUTTON_IDS=("Button", "Download"),
		_TEXT_BESIDE_CONTENT_BUTTON_IDS=("Subtitle", "TitleLabel", "DateLabel"),
		_media_button_opens_viewer=methods["_media_button_opens_viewer"],
		_is_not_downloaded=methods["_is_not_downloaded"],
	)
	methods["_space_on_message"](app, message, SimpleNamespace(send=lambda: sent.append(True)))
	return watched, sent, app


def test_space_follows_the_download_of_a_file_it_starts():
	"""Unigram 13.3 presses the file itself; the focus stays and its progress is read (5.8.7)."""
	button = Element("Button", value="0%", children=[Element("Title", role="staticText")])
	message = Element("", role="listItem", children=[button])
	message.media = None

	watched, sent, app = _space(message)

	assert sent == [True]
	assert watched == [(button, message)]
	assert not app.is_exit_from_media


def test_space_follows_nothing_for_a_file_that_is_there_or_a_photo():
	downloaded = Element("Button", value="100%", children=[Element("Title", role="staticText")])
	message = Element("", role="listItem", children=[downloaded])
	message.media = None
	assert _space(message)[0] == []

	photo = Element("Button", value="0%", width=300)
	message = Element("", role="listItem", children=[photo])
	message.media = None
	watched, sent, app = _space(message)
	assert watched == []
	assert sent == [True]
	# The author's Escape brings the focus back from the viewer.
	assert app.is_exit_from_media


def test_space_follows_a_round_video_message_it_downloads():
	button = Element("Button", value="0%")
	message = Element("", role="listItem", children=[button, Element("Subtitle", role="staticText")])
	message.media = None

	watched, sent, _app = _space(message)

	assert sent == []
	assert button.log == ["press"]
	assert watched == [(button, message)]


def test_ctrl_r_is_left_to_unigram():
	"""The record button has no Toggle or Invoke pattern in Unigram 13.3, so pressing it raised."""
	names = {
		node.name
		for node in ast.walk(_module(UNIGRAM))
		if isinstance(node, ast.FunctionDef)
	}
	assert "script_recordingVoiceMessage" not in names
	assert "control+R" not in UNIGRAM.read_text(encoding="utf-8")


def test_unlabeled_icon_buttons_are_named_again():
	"""The base version named icon-only buttons from data.py; the author's 6.0.0 lost that."""
	app = next(node for node in _module(UNIGRAM).body if isinstance(node, ast.ClassDef) and node.name == "AppModule")
	focus = ast.unparse(next(node for node in app.body if isinstance(node, ast.FunctionDef) and node.name == "event_gainFocus"))
	assert "labels_in_buttons[obj.firstChild.name]" in focus
	assert "labels_for_buttons[obj.UIAAutomationId]" in focus


def _parse_version():
	module = _module(GLOBAL_PLUGIN)
	body = [
		node for node in module.body
		if (isinstance(node, ast.FunctionDef) and node.name == "_parse_version")
		or (isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") in ("_PRERELEASE_RANKS", "_RELEASE_RANK"))
	]
	namespace = {"re": __import__("re")}
	exec(compile(ast.Module(body=body, type_ignores=[]), str(GLOBAL_PLUGIN), "exec"), namespace)
	return namespace["_parse_version"]


def test_a_beta_comes_between_the_releases_around_it():
	parse = _parse_version()

	assert parse("6.0.0") < parse("6.0.1beta1") < parse("6.0.1beta2") < parse("6.0.1rc1") < parse("6.0.1")
	assert parse("v6.0.1") == parse("6.0.1") == parse("6.0.1.0")
	assert parse("5.4.10") > parse("5.4.9")
	assert parse("5.4.10-rc1") < parse("5.4.10")
	assert parse("6.0") == parse("6.0.0")


def test_this_fork_updates_from_its_own_releases():
	source = GLOBAL_PLUGIN.read_text(encoding="utf-8-sig")
	assert 'UPDATE_REPO = "keyang556/UnigramPlus"' in source
	# NVDA before 2023.1 has no utils.security (5.8.1).
	assert "from utils.security import" not in source
	assert 'getattr(gui.mainFrame, "popupSettingsDialog", None) or gui.mainFrame._popupSettingsDialog' in source


class _ConfigObj(dict):
	"""A saved UnigramPlus.ini, without configobj."""

	def __init__(self, saved, spec):
		super().__init__(saved)
		self.spec = spec
		self.written = False

	def validate(self, validator, copy=False):
		for line in self.spec:
			key, rule = (part.strip() for part in line.split("=", 1))
			default = rule.split("default=", 1)[1].split(")")[0].split(",")[0].strip("'")
			self.setdefault(key, {"True": True, "False": False}.get(default, default))

	def write(self):
		self.written = True


def _load_settings(saved, default_lang="en"):
	module = _module(CNF)
	body = [
		node for node in module.body
		if (isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") in ("listLanguages", "_RENAMED_LANGUAGES", "spec", "_CHOICES"))
		or (isinstance(node, ast.FunctionDef) and node.name == "migrateLanguage")
		or (isinstance(node, ast.ClassDef) and node.name == "cnf")
	]
	namespace = {
		"_": lambda text: text,
		"lang": "en",
		"getDefaultLang": lambda: default_lang,
		"os": SimpleNamespace(path=SimpleNamespace(join=lambda *parts: "UnigramPlus.ini")),
		"globalVars": SimpleNamespace(appArgs=SimpleNamespace(configPath="")),
		"Validator": lambda: None,
	}
	# The author's 6.1.7 saves the settings in UTF-8 (encoding)
	namespace["ConfigObj"] = lambda path, configspec, encoding=None: _ConfigObj(saved, configspec)
	exec(compile(ast.Module(body=body, type_ignores=[]), str(CNF), "exec"), namespace)
	return namespace["cnf"]()


def test_settings_saved_by_the_authors_6_0_0_carry_over():
	# A saved "none" may have been chosen, so it stays; the new default is for a fresh ini.
	settings = _load_settings({"voicingPerformanceIndicators": "none", "lang": "zh"})
	assert settings.get("voicingPerformanceIndicators") == "none"
	assert settings.get("missing setting", "fallback") == "fallback"
	assert _load_settings({}).get("voicingPerformanceIndicators") == "upload_download"


def test_a_saved_chinese_becomes_nvdas_chinese_else_traditional():
	"""The author's "zh" had Traditional phrases, but his 6.1.1 also turned this fork's zh_CN
	into "zh", so a saved "zh" follows NVDA's own Chinese (6.1.6beta1)."""
	assert _load_settings({"lang": "zh"}, "en").get("lang") == "zh_TW"
	assert _load_settings({"lang": "zh"}, "zh_TW").get("lang") == "zh_TW"
	assert _load_settings({"lang": "zh"}, "zh_CN").get("lang") == "zh_CN"
	assert _load_settings({"lang": "zh_CN"}, "zh_TW").get("lang") == "zh_CN"


def test_settings_saved_by_the_authors_6_1_x_carry_over():
	"""His 6.1.1 maps this fork's values onto his own lists: "sl", "pt" and "zh" for the
	languages, "all" and "to_messages" for the fork-only choices. Those are kept or mapped
	back, and a value no list has gets the default, so the settings panel can show it."""
	assert _load_settings({"lang": "sl"}).get("lang") == "sk"
	assert _load_settings({"lang": "pt"}, "pt_PT").get("lang") == "pt_PT"
	assert _load_settings({"lang": "pt"}, "en").get("lang") == "pt_BR"
	settings = _load_settings({
		"voicingPerformanceIndicators": "all",
		"action_when_pressing_up_arrow_in_text_field": "to_last_focused_message",
		"voiceRecordingButtonLabel": "labelOnly",
	})
	assert settings.get("voicingPerformanceIndicators") == "all"
	assert settings.get("action_when_pressing_up_arrow_in_text_field") == "to_last_focused_message"
	assert settings.get("voiceRecordingButtonLabel") == "labelOnly"
	settings = _load_settings({
		"voicingPerformanceIndicators": "sometimes",
		"saySenderName": "nobody",
		"voiceRecordingButtonLabel": "loud",
	})
	assert settings.get("voicingPerformanceIndicators") == "upload_download"
	assert settings.get("saySenderName") == "none"
	assert settings.get("voiceRecordingButtonLabel") == "withElapsedTime"


def test_a_saved_none_for_the_record_button_keeps_the_focus_going_back():
	"""Until 6.1.8beta1 the record button's "none" also put the focus back. The focus has a setting
	of its own now, and whoever chose "none" keeps both the name Unigram gives the button and the
	focus going back; everyone else keeps the focus on the button, as before."""
	settings = _load_settings({"voiceRecordingButtonLabel": "none"})
	assert settings.get("voiceRecordingButtonLabel") == "none"
	assert settings.get("keepFocusOnRecordButton") is False
	assert _load_settings({"voiceRecordingButtonLabel": "labelOnly"}).get("keepFocusOnRecordButton") is True
	assert _load_settings({}).get("keepFocusOnRecordButton") is True
	# Once the new setting is saved, it is what counts.
	saved = {"voiceRecordingButtonLabel": "none", "keepFocusOnRecordButton": True}
	assert _load_settings(saved).get("keepFocusOnRecordButton") is True


def test_telegram_desktop_gets_its_own_add_on_before_the_basic_module():
	source = TELEGRAM.read_text(encoding="utf-8")
	addon = source.index("telegram_desktop_addon = _load_telegram_desktop_addon_class()")
	basic = source.index("from .telegramDesctop import AppModule as TelegramDesktopAppModule")
	assert addon < basic
	assert 'if "Unigram" in product_name:' in source


def _without_status_field():
	node = next(
		node for node in _module(UNIGRAM).body
		if isinstance(node, ast.FunctionDef) and node.name == "_without_status_field"
	)
	namespace = {}
	exec(compile(ast.Module(body=[node], type_ignores=[]), str(UNIGRAM), "exec"), namespace)
	return namespace["_without_status_field"]


def test_a_status_is_removed_as_a_field_of_the_chat_name():
	"""Unigram's ChatCell joins type, title, statuses and the last message with ", "."""
	remove = _without_status_field()
	name = "Group, Pinned notes, Pinned, 2 new messages, Muted, Alice: Pinned, see above"

	assert remove(name, ("Pinned",), "Pinned notes") == "Group, Pinned notes, 2 new messages, Muted, Alice: Pinned, see above"
	assert remove(name, ("Muted", "muted"), "Pinned notes") == "Group, Pinned notes, Pinned, 2 new messages, Alice: Pinned, see above"
	# 6.0.0 replaced the word anywhere: an unpinned "Pinned notes" was read as "notes".
	assert remove("Group, Pinned notes, Alice: hi", ("Pinned",), "Pinned notes") == "Group, Pinned notes, Alice: hi"
	assert remove("Ken, online, Hello", ("online",), "Ken") == "Ken, Hello"
	assert remove("", ("Pinned",), "") == ""


def test_cancel_undoes_the_chat_list_announcement_choices():
	"""6.0.0 saved each check right away, so Cancel kept it; now OK saves them with the rest."""
	panel = next(
		node for node in _module(GLOBAL_PLUGIN).body
		if isinstance(node, ast.ClassDef) and node.name == "UnigramPlusSettings"
	)
	methods = {node.name: ast.unparse(node) for node in panel.body if isinstance(node, ast.FunctionDef)}
	assert "conf.set" not in methods["onChatListAnnouncementsChange"]
	assert "for index, key in enumerate(self.chatListAnnouncementKeys)" in methods["onSave"]
	assert "conf.set(key, self.chatListAnnouncementsList.IsChecked(index))" in methods["onSave"]


def test_every_method_the_add_on_calls_on_itself_exists():
	"""Tests build stub app modules, which can hide a call to a method nobody defines.

	event_show called 5.8.7's _remember_messages_button, which was not ported, and
	raised on every show event. NVDA, Periodic_check and the overlays' NVDA bases
	provide the few methods allowed below.
	"""
	inherited = {"bindGesture", "start_ticking", "stop_ticking", "makeTextInfo"}
	module = _module(UNIGRAM)
	classes = {node.name: node for node in module.body if isinstance(node, ast.ClassDef)}

	def defined(cls):
		names = {node.name for node in cls.body if isinstance(node, ast.FunctionDef)}
		names |= {
			target.id for node in cls.body if isinstance(node, ast.Assign)
			for target in node.targets if isinstance(target, ast.Name)
		}
		names |= {
			node.attr for node in ast.walk(cls)
			if isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Store)
			and isinstance(node.value, ast.Name) and node.value.id == "self"
		}
		return names

	app = defined(classes["AppModule"])
	for name, cls in classes.items():
		known = defined(cls) | inherited
		for node in ast.walk(cls):
			if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
				continue
			owner = node.func.value
			if isinstance(owner, ast.Name) and owner.id in ("self", "cls"):
				assert node.func.attr in known, (name, node.func.attr)
			elif isinstance(owner, ast.Attribute) and owner.attr == "appModule":
				assert node.func.attr in app, (name, "appModule." + node.func.attr)


def test_every_interface_language_has_message_phrases():
	"""Messages are recognized by Unigram's phrases in the chosen language (data.py)."""
	data = {"_": lambda text: text}
	exec(compile(DATA.read_text(encoding="utf-8-sig"), str(DATA), "exec"), data)
	keywords = data["keywordsInMessages"]
	cnf = _module(CNF)
	(languages,) = [
		node.value for node in cnf.body
		if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "listLanguages"
	]
	for key in (key.value for key in languages.keys):
		assert key in keywords, key
	# No phrases are known for these yet: they use English's, as in 5.8.7.
	for key in ("my", "ne", "vi"):
		assert keywords[key] == keywords["en"], key
