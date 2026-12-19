"""State transitions for Unigram's native voice/video recording UI."""


RECORDING_BUTTON_AUTOMATION_ID = "btnVoiceMessage"
ELAPSED_LABEL_AUTOMATION_ID = "ElapsedLabel"
VOICE_MESSAGE_AUTOMATION_ID = "Recognize"
VIDEO_MESSAGE_AUTOMATION_IDS = frozenset(("Player", "Subtitle"))
EMPTY_MESSAGE_MARKER = ("empty",)


def _is_zero_elapsed_label(value):
	digits = "".join(character for character in str(value or "") if character.isdigit())
	return bool(digits) and not any(character != "0" for character in digits)


def is_recording_button(obj):
	try:
		return obj.UIAAutomationId == RECORDING_BUTTON_AUTOMATION_ID
	except Exception:
		return False


def recording_button_state(button):
	"""Return True while UnigramPlus can see the button's elapsed-time sibling.

	The same relationship is used when UnigramPlus labels the focused record
	button as "Recording ..., elapsed time". None means that the cached button
	is no longer readable and must be rediscovered.
	"""
	if not is_recording_button(button):
		return None
	try:
		next_element = button.next
	except Exception:
		return None
	try:
		return bool(next_element and next_element.UIAAutomationId == ELAPSED_LABEL_AUTOMATION_ID)
	except Exception:
		return None


def button_shows_recording(button):
	"""Whether the record button itself says that a recording is on.

	Unigram 13 clears the button's name as a recording starts
	(ChatRecordButton.OnRecordingStarting) and gives it back when the recording
	stops, so an unnamed record button is recording even before the elapsed-time
	sibling that recording_button_state looks for can be read.
	"""
	if not is_recording_button(button):
		return False
	if recording_button_state(button):
		return True
	try:
		return not (button.name or "").strip()
	except Exception:
		return False


def message_marker(obj):
	"""Build a stable marker for the last item in Unigram's message list."""
	if obj is None:
		return EMPTY_MESSAGE_MARKER
	try:
		position = obj.positionInfo
		index = position.get("indexInGroup")
		total = position.get("similarItemsInGroup")
		if index is not None or total is not None:
			# Unigram virtualizes the message list and can reuse the last item's
			# index while appending an outgoing message. The total still changes,
			# so both values are needed to distinguish the replacement.
			return ("position", index, total)
	except Exception:
		pass
	try:
		return ("runtime", tuple(obj.UIAElement.GetRuntimeId()))
	except Exception:
		return ("object", id(obj))


def is_recorded_message(obj, video=False, max_elements=64):
	"""Identify a voice/video message by controls fixed in Unigram's templates."""
	if obj is None:
		return False
	stack = [obj]
	automation_ids = set()
	for _ in range(max_elements):
		if not stack:
			break
		current = stack.pop()
		try:
			automation_id = current.UIAAutomationId
			automation_ids.add(automation_id)
		except Exception:
			automation_id = ""
		if not video and VOICE_MESSAGE_AUTOMATION_ID in automation_ids:
			return True
		if not video and automation_id == "Subtitle":
			try:
				subtitle = current.name or ""
				if len(subtitle) < 15 and " / " in subtitle:
					return True
			except Exception:
				pass
		try:
			stack.extend(reversed(current.children or ()))
		except Exception:
			continue
	return VIDEO_MESSAGE_AUTOMATION_IDS.issubset(automation_ids) if video else False


def is_received_message(obj, keywords):
	"""Whether the last row of the message list holds a message someone else sent.

	keywords are the phrases of data.keywordsInMessages for Unigram's language:
	[2] ends the name of a sent message ("Sent at"), [3] that of a received one
	("Received at"). The row or the message inside it carries the name. False when
	it cannot be told: no name yet, or a language whose two phrases are the same.
	"""
	if obj is None:
		return False
	try:
		sent, received = keywords[2], keywords[3]
	except Exception:
		return False
	if not received or sent == received:
		return False
	nodes = [obj]
	try:
		child = obj.firstChild
		if child is not None:
			nodes.append(child)
	except Exception:
		pass
	for node in nodes:
		try:
			name = (node.name or "")[-200:]
		except Exception:
			continue
		if sent in name:
			return False
		if received in name:
			return True
	return False


class VoiceRecordingOutcome:
	"""Tell when a stopped recording has been sent, without observing keys.

	A recording that produces no new message before the window closes simply
	stops being watched. A canceled one is Unigram's to announce: Unigram 13.0
	and later say "Recording canceled" themselves (see canceled), so UnigramPlus
	says nothing then, and never takes someone else's message for the recording.
	"""

	_UNRECOGNIZED_MESSAGE_POLLS = 2

	def __init__(self, poll_limit=8):
		self.poll_limit = poll_limit
		self.pending = False
		self.baseline = None
		self.video = False
		self._pollsRemaining = 0
		self._changedMessagePolls = 0
		self._canceled = False

	def started(self, baseline, video=False):
		self.pending = False
		self.baseline = baseline
		self.video = video
		self._pollsRemaining = 0
		self._changedMessagePolls = 0
		self._canceled = False

	def stopped(self):
		if self._canceled:
			# Unigram said the recording was canceled just before its bar went away
			self._finish(None)
			return
		self.pending = True
		self._pollsRemaining = self.poll_limit
		self._changedMessagePolls = 0

	def canceled(self):
		"""Unigram 13.0 and later raise the UIA notification "RecordingCanceled"
		(ChatRecordButton.Cancel, for Ctrl+D, the cancel button and sliding away)
		just before the recording bar goes away: nothing is sent, so the stop that
		follows is not watched for a send, and one being watched stops."""
		self._canceled = True
		self._finish(None)

	def observe(self, marker, is_recorded, is_received=False):
		if not self.pending:
			return None
		marker_changed = self.baseline is not None and marker is not None and marker != self.baseline
		if marker_changed and is_received:
			# Someone else's message came in while recording: it is not the
			# recording. The recording, if it was sent, comes after it.
			self.baseline = marker
			self._changedMessagePolls = 0
		elif marker_changed:
			if is_recorded:
				return self._finish("sent")
			# During encoding/upload Unigram can append the outgoing item before
			# its Recognize/Subtitle controls enter the UIA tree. A persistent new
			# last item is therefore sufficient evidence of sending; requiring the
			# finished voice-note template missed sends.
			self._changedMessagePolls += 1
			if self._changedMessagePolls >= self._UNRECOGNIZED_MESSAGE_POLLS:
				return self._finish("sent")
		else:
			self._changedMessagePolls = 0
		self._pollsRemaining -= 1
		if self._pollsRemaining <= 0:
			return self._finish(None)
		return None

	def _finish(self, transition):
		self.pending = False
		self._pollsRemaining = 0
		self._changedMessagePolls = 0
		return transition


class VoiceRecordingState:
	"""Convert native recording UI visibility into stable transitions."""

	def __init__(self):
		self.active = False
		self._seenProgress = False

	def shown(self):
		if self.active:
			return None
		self.active = True
		self._seenProgress = False
		return "start"

	def elapsedChanged(self, value):
		if not self.active:
			# Unigram resets the label after collapsing ChatRecord. That terminal
			# zero must not be mistaken for a new recording.
			if _is_zero_elapsed_label(value):
				return None
			self.active = True
			self._seenProgress = True
			return "start"
		if _is_zero_elapsed_label(value):
			# Unigram can emit the initial zero value just after showing the bar.
			# It is an end transition only after the timer has actually advanced.
			return self._finish() if self._seenProgress else None
		self._seenProgress = True
		return None

	def hidden(self):
		if not self.active:
			return None
		self.active = False
		self._seenProgress = False
		return "stopped"

	def visibilityChanged(self, visible):
		return self.shown() if visible else self.hidden()

	def _finish(self):
		self.active = False
		self._seenProgress = False
		return "stopped"
