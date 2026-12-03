# A fake funct so that Gettext can search this file.
def _(t): return t

value = _(
	"""- Based on Kostya Gladkiy's UnigramPlus 6.1.5. The features of this fork's 6.0.1beta1 are kept; where both changed the same thing, the code of 6.1.5 is used, except that Ctrl+R and Ctrl+D stay Unigram's own, as in 6.0.1beta1.
- New from 6.1.0 to 6.1.5: messages that Unigram shows before naming them, or outside the message list, are recognized, so the message shortcuts such as Alt+W work on them; in a message with several songs or files, Space on the one chosen with the arrows keeps the focus on the message; and the UnigramPlus settings open properly whatever was saved. The typing sound is now that of 6.1.0, which also plays in a chat opened from the chat list with Enter and stops when Unigram is closed.
- In the UnigramPlus settings, the group of behavior added after version 5.4 is now the group of behavior added after version 6.1.5: what this fork adds to 6.1.5, where unchecking an item gives the 6.1.5 behavior. Moving the focus to the chat list at startup, the end-of-chat sound and message headers after the content are in it too; the typing sound, which 6.1.5 also has, stays with the other settings.
- "Reply" and "Editing" are always announced in the message edit field, as in 6.1.5, so their setting is gone.
- Alt+C no longer looks for the text of rich messages, which Unigram already reads on the message itself; it shows the message text as in 6.1.5, and its setting is gone.
- If UnigramPlus 6.1.1 to 6.1.5 changed a saved Chinese, Portuguese or Slovak in "Interface language in Unigram", it is set back: to the Chinese or Portuguese that NVDA uses, else Chinese (Traditional) or Portuguese (Brazil), and to Slovak. Those versions also changed the progress bar notification level and the up arrow action in the message edit field if they were set to choices only this fork has, so check them.
- A canceled voice message recording is left to Unigram, which says so itself: UnigramPlus no longer says "Record sent" or plays its sound when a message from someone else arrived during the recording.
- Updated translations."""
)
