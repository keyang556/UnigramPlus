# A fake funct so that Gettext can search this file.
def _(t): return t

value = _(
	"""- In the Files tab of a chat profile, files are announced again as Unigram names them, with the file extension, the sender and the caption, as in 5.8.7; since 6.0.0 UnigramPlus said only the name up to the extension, the size and the date. In a message with several files, the file chosen with the Left and Right Arrow keys also includes its extension, and with message headers after the content (Alt+[) the sender of a shared file or song is said after it again.
- Ctrl+C on a message is left to Unigram again, as in 5.5.6 to 5.8.7: Unigram copies the message with its formatting, only the selected part of its text, or all the messages picked in selection mode, and says so itself. On a link in a message, Ctrl+C still copies the link. 6.0.0 had brought back UnigramPlus's own copy, which copied only the plain text of the focused message.
- Removed Ctrl+Shift+C, which copied a message through its context menu, because Unigram's Ctrl+C already keeps the formatting.
- Updated translations, including Kostya Gladkiy's updates after 6.1.5; Chinese keeps this fork's translations. In several languages the chat statuses in the chat list, such as muted and pinned, now match Unigram's own words, so that the UnigramPlus settings can leave them out."""
)
