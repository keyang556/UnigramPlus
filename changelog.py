# A fake funct so that Gettext can search this file.
def _(t): return t

value = _(
	"""- Based on Kostya Gladkiy's UnigramPlus 6.1.7. The features of this fork's 6.1.6beta2 are kept; where both changed the same thing, the code of 6.1.7 is used, except that Ctrl+R, Ctrl+D and Ctrl+C stay Unigram's own and Ctrl+Shift+C stays removed, as in 6.1.6beta2.
- New from 6.1.6 and 6.1.7: Alt+1 and Alt+2 work again in Unigram 13.4; in a message with several photos and videos, the arrows again say which is a photo and which is a video; speech starts sooner when you move quickly through messages; and in Telegram Desktop, when its own add-on is not installed, Alt+4 moves to the chat folders, Alt+S changes the speed of a voice message, Alt+E closes the audio player, Enter, Backspace and Left Arrow on a message reply to it, edit it and announce the message it replies to, and messages and chats are announced more briefly.
- While you reply to a message, the message edit field announces the person the reply goes to, such as "Reply to Bob", instead of the name of the chat. This comes with the setting that announces the chat or topic a message will be sent to; when it is unchecked, only "Reply" is said, as in 6.1.7.
- In the chat list, "Pinned" is said where Unigram 13.2.2 and later say it, after the chat name, and a pinned chat with unread messages no longer loses it. The new setting "Announce pinned chats in the chat list" chooses between that, at the end as in 6.1.7, and not at all; it replaces "Pinned chat" in "Announce on chat list". Pinned topics, which Unigram does not call pinned, are announced at the end.
- In the UnigramPlus settings, the group of behavior added after version 6.1.5 is now the group of behavior added after version 6.1.7, where unchecking an item gives the 6.1.7 behavior.
- The focus and the announcement of the voice message record button are now separate settings, so that, for example, the focus can go back where it was while the button still says the elapsed time when you move to it. Unchecking the new "Leave the focus on the voice message record button when Unigram moves it there" returns the focus to where it was, as in 6.1.7, while Ctrl+R stays Unigram's own; this now also works in Unigram 13.4, which moves the focus as soon as Ctrl+R starts a recording. The last way of announcing the button is now the name Unigram gives it, as in 6.1.7.
- The progress of the download you follow in the focused message keeps being announced when another file in the chat finishes first; it used to stop there.
- Updated translations."""
)
