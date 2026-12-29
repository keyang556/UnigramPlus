# A fake funct so that Gettext can search this file.
def _(t): return t

value = _(
	"""- Removed Alt+E in Unigram again, as in 5.8.7: use Unigram's own Ctrl+Shift+W to close the audio player in Unigram 11.14.1 and later. Since Unigram 13.3.1, Alt+E no longer found the close button of the player while a chat was open. In Telegram Desktop, Alt+E still closes the audio player."""
)
