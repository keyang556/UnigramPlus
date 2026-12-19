"""Every behavior this fork adds to Kostya Gladkiy's UnigramPlus 6.1.7 is in one group.

The group "Behavior added after version 6.1.7" of the UnigramPlus settings holds each
of them. Each defaults to this fork's behavior, so an upgrade changes nothing, and
turning one off gives what 6.1.7 does. What 6.1.7 has as well, such as the typing
sound, stays among the other settings (6.1.8beta1; in 6.1.6beta1 and beta2 the group was
"Behavior added after version 6.1.5", until 6.0.1beta1 "after version 5.4").
"""

import ast
import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
APP_MODULE = ROOT / "addon" / "appModules" / "unigram.py"
CONFIG = ROOT / "addon" / "appModules" / "cnf.py"
SETTINGS_PANEL = ROOT / "addon" / "GlobalPlugins" / "UnigramPlus" / "__init__.py"

# setting name -> default it must ship with. The panel's control has the same name.
NEW_FEATURE_SETTINGS = {
	"autoFocusChatList": "True",
	"play_end_of_chat_sound": "True",
	# Alt+[ turns it on; off, the headers come first as in 6.1.5
	"messageHeaderAtTheEnd": "False",
	"voiceRecordingButtonLabel": "withElapsedTime",
	# Apart from how the button is announced (6.1.8beta1); off, the focus goes back as in 6.1.7
	"keepFocusOnRecordButton": "True",
	"labelProfileIdentityButton": "True",
	"announceMessageFieldChat": "True",
	"suppressMessagesListAnnouncement": "True",
	# Where "Pinned" is said in the chat list (6.1.8beta1); "end" is what 6.1.7 does
	"pinnedChatPosition": "unigram",
}

# Settings that UnigramPlus 6.1.7 has too: they are not in the group
SETTINGS_OF_6_1_7 = ("play_typing_sound",)

# Settings this fork had and 6.1.6beta1 removed: Alt+C no longer reads rich messages,
# and "Reply"/"Editing" in the message field is always announced, as 6.1.5 does
REMOVED_SETTINGS = ("richMessageSupport", "announceComposerState")


def _config_spec():
	tree = ast.parse(CONFIG.read_text(encoding="utf-8"))
	assignment = next(
		node
		for node in tree.body
		if isinstance(node, ast.Assign)
		and any(getattr(target, "id", "") == "spec" for target in node.targets)
	)
	return [item.value for item in assignment.value.elts if isinstance(item, ast.Constant)]


def test_every_new_setting_has_a_default_that_keeps_todays_behavior():
	spec = " ".join(_config_spec())
	for name, default in NEW_FEATURE_SETTINGS.items():
		match = re.search(r"%s = \w+\(default=([^),]+)" % re.escape(name), spec)
		assert match, "%s is missing from the config spec" % name
		# The author's 6.0.0 quotes string defaults
		assert match.group(1).strip("'") == default, name


def test_no_setting_is_in_the_config_spec_twice():
	"""configobj refuses a spec with a key twice; the ini would then be thrown away."""
	names = [entry.split("=", 1)[0].strip() for entry in _config_spec()]
	assert len(names) == len(set(names))


def test_every_new_setting_actually_gates_its_feature():
	source = APP_MODULE.read_text(encoding="utf-8")
	for name in NEW_FEATURE_SETTINGS:
		assert 'conf.get("%s")' % name in source, "%s is never read by the app module" % name


def test_every_new_setting_is_shown_and_saved_in_the_settings_panel():
	source = SETTINGS_PANEL.read_text(encoding="utf-8-sig")
	for name in NEW_FEATURE_SETTINGS:
		assert 'conf.get("%s")' % name in source, "%s has no control in settings" % name
		assert 'conf.set("%s"' % name in source, "%s is never saved" % name


def test_the_new_settings_are_grouped_after_6_1_7():
	source = SETTINGS_PANEL.read_text(encoding="utf-8-sig")
	assert 'label=_("Behavior added after version 6.1.7 (uncheck an item to use the version 6.1.7 behavior)")' in source
	assert "version 5.4" not in source
	assert "version 6.1.5" not in source
	for name in NEW_FEATURE_SETTINGS:
		assert re.search(r"self\.%s = newFeaturesHelper\.add" % name, source), "%s is not in the group" % name
	for name in SETTINGS_OF_6_1_7:
		assert re.search(r"self\.%s = settingsSizerHelper\.add" % name, source), "%s should stay outside the group" % name


def test_removed_settings_are_gone():
	sources = (
		" ".join(_config_spec()),
		APP_MODULE.read_text(encoding="utf-8"),
		SETTINGS_PANEL.read_text(encoding="utf-8-sig"),
	)
	for name in REMOVED_SETTINGS:
		for source in sources:
			assert name not in source, name


def test_the_rich_message_module_is_not_shipped():
	assert not (ROOT / "addon" / "appModules" / "rich_message.py").exists()
	assert "rich_message" not in APP_MODULE.read_text(encoding="utf-8")


def test_the_record_button_setting_offers_the_6_1_7_behavior():
	source = SETTINGS_PANEL.read_text(encoding="utf-8-sig")
	tree = ast.parse(source)
	panel = next(
		node
		for node in tree.body
		if isinstance(node, ast.ClassDef) and node.name == "UnigramPlusSettings"
	)
	choices = next(
		node
		for node in panel.body
		if isinstance(node, ast.Assign)
		and any(getattr(target, "id", "") == "listVoiceRecordingButtonLabel" for target in node.targets)
	)
	keys = {key.value for key in choices.value.keys}
	assert keys == {"withElapsedTime", "labelOnly", "none"}
	assert "Like version 6.1.7: the name Unigram gives it" in source
	for gone in (
		"Like version 6.1.7: put the focus back where it was, but leave Ctrl+R to Unigram",
		"Like version 6.1.7: keep the focus in the message field and never announce the button",
	):
		assert gone not in source


def test_the_record_buttons_focus_and_label_are_separate_settings():
	"""Any announcement goes with either focus behavior: the focus can go back where it was
	while the button still says the elapsed time when you move to it (6.1.8beta1)."""
	source = APP_MODULE.read_text(encoding="utf-8")
	restore = source[source.index("def _restore_focus_after_record_button"):source.index("def _received_sender_name")]
	assert 'conf.get("keepFocusOnRecordButton")' in restore
	assert "voiceRecordingButtonLabel" not in restore
	label = source[source.index('obj.UIAAutomationId == "btnVoiceMessage" and conf.get("voiceRecordingButtonLabel")'):]
	assert "keepFocusOnRecordButton" not in label[:label.index("else:")]
