# A fake funct so that Gettext can search this file.
def _(t): return t

value = _(
	"""- Based on Kostya Gladkiy's UnigramPlus 6.0.0. The features this fork added in versions 5.5 to 5.8.7 and their settings are kept; where both fixed the same problem, the code of 6.0.0 is used.
- New from 6.0.0: "Announce on chat list" in the UnigramPlus settings, which chooses whether muted and pinned chats, Premium and verified accounts and the online status are announced in the chat list; Alt+Up and Alt+Down Arrow announce the chat they switch to; the focus returns to a channel message after its comments are closed; Space opens or downloads a file in lists of files; and the Bosnian translation.
- Alt+P (play or pause the audio player), Alt+E (close it) and Alt+End (go to the end of the chat) work again, Alt+O presses the More options button, Ctrl+S saves the file of a message and Ctrl+Shift+C copies a message with its formatting.
- Fixed in the code of 6.0.0: Ctrl+R and Ctrl+D are left to Unigram again, as in 5.8.7, since its Ctrl+R started no recording in Unigram 13.3 and its Ctrl+D also canceled a reply or an edit (Escape does that) and, pressed twice, changed the voice message recording notification; Ctrl+Shift+C finds Copy, which Unigram 11.13.2 and later show with a new icon; buttons that show only an icon are named again; and messages are recognized again with "Chinese (Traditional)" as the interface language. A chat whose name contains a word that is also a status, such as "Pinned", keeps it, and Cancel in the UnigramPlus settings now also undoes changes in "Announce on chat list".
- In Telegram Desktop the Telegram Desktop add-on is used when it is installed; otherwise Alt+1, Alt+2 and Alt+D move to the chats, the messages and the message field.
- The unread count of a chat folder is always announced and the call buttons announce their own state, so the two settings for them are gone. Alt+2 no longer presses Unigram's Go to bottom button first, and in Unigram 13.0 to 13.2 Space no longer plays voice messages, which Unigram 13.3 plays itself.
- Updated translations."""
)
