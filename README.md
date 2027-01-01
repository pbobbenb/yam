# &nbsp;![YAM](www/yam.png)
<img src="www/mainabout.png" width=300 align="right" />

[![Release](https://img.shields.io/github/release/jens-maus/yam.svg)](https://github.com/jens-maus/yam/releases/latest)
[![Downloads](https://img.shields.io/github/downloads/jens-maus/yam/latest/total.svg)](https://github.com/jens-maus/yam/releases/latest)
[![Commits since last release](https://img.shields.io/github/commits-since/jens-maus/yam/latest.svg)](https://github.com/jens-maus/yam/releases/latest)
[![Issues](https://img.shields.io/github/issues/jens-maus/yam.svg)](https://github.com/jens-maus/yam/issues)
[![License](http://img.shields.io/:license-gpl2-blue.svg?style=flat)](http://www.gnu.org/licenses/gpl-2.0.html)
[![Build](https://github.com/jens-maus/yam/workflows/CI/badge.svg)](https://github.com/jens-maus/yam/actions)
[![Nightly Build](https://github.com/jens-maus/yam/workflows/nightly/badge.svg)](https://github.com/jens-maus/yam/releases/nightly-builds)
[![Donate](https://img.shields.io/badge/donate-PayPal-green.svg)](https://www.paypal.com/cgi-bin/webscr?cmd=_s-xclick&hosted_button_id=8L52PD9A9WS36)

YAM (short for **Y**et **A**nother **M**ailer) is a MIME-compliant open-source mail user agent (MUA) written for Amiga-based computer
systems (AmigaOS4, AmigaOS3, MorphOS, AROS). It supports POP3, SMTP, TLSv1/SSLv3 connection security, multiple users, multiple identities
, PGPv2/v5 encryption, unlimited hierarchical folders, filters, a configurable user interface based on the Magic User Interface (MUI)
framework and an ARexx interface and many other features which are common for MUAs today.

## Features

As the development of YAM goes back to 1995 it is one of the most feature-rich applications on the Amiga platform. Especially
the MUI-based user interface allowed to implement functionality which are commonly used in graphical mail user client on other platforms today. Furthermore, the focus on support and compliance to recent RFCs is one of the key goals of YAM.

* Straightforward installation and configuration, taking only a few minutes to set everything up.
* Runs "Out-of-the-Box" without any installation or Assign required for expert users.
* Easy operation using toolbar buttons, menus, keyboard and drag&drop functionality.
* Basic e-mail functions: Read, Write, Reply, Forward and Bounce mail
* Six standard folders: Incoming, Draft, Outgoing, Sent, Trash and Spam.
* Any number of user-definable folders, which can be compressed and/or encrypted via own passwords set.
* Hierarchical ordering of folders.
* Folder-list and mail-list column visibility is remembered with column widths when saving the layout, including on normal quit when **Save layout on quit** is enabled.
* New folders default to newest messages first; existing folders retain their saved sorting preferences.
* New AmigaOS 4 configurations use AmiPDF to open PDF attachments by default; existing configurations and other platforms keep their MIME viewer settings.
* Multiuser support. Optionally, address books and other configuration files can be shared.
  A newly created default user's placeholder name is replaced by the first active identity's real name when settings are applied; manually edited user names are preserved.
* New identities default to IMAP. Select a POP3 or IMAP server and an SMTP server for each identity, or create a server from either selector. Incoming server assignments do not change which accounts receive mail. When a configuration has POP3 servers and no IMAP server (as when upgrading from YAM 2.9p1), identities never assigned an incoming server are linked to the first active POP3 server.
  Once settings are applied, an identity's incoming type and server are locked against accidental changes. Use **Change incoming account...** to unlock them after reviewing the warning; this does not move or convert mail.
* Configure IMAP, POP3 and SMTP servers on separate tabs of the **Email servers** page. The selected server's linked identities, port and connection security are shown below its list.
  When creating an incoming server from an identity, a successful connection test offers SMTP setup; a successful SMTP test returns to the identity. Guided IMAP setup highlights the test button. Choose **Continue without testing** to proceed offline. **Use** or **Save** still applies the configuration.
  Guided IMAP setup previews the account and uniquely detected Drafts and Sent mailbox names on the identity page; their folders and selections are created when settings are applied. Select missing or ambiguous folders manually after applying settings.
  The IMAP and POP3 server-list plus buttons offer to create a new identity for the account. Accept, enter the identity details, then select **Create new server** in the incoming server chooser to create and associate the server and run guided incoming/SMTP setup. Declining adds only a receiving server, as before. Existing identities and their server assignments are left unchanged.
  IMAP accounts can enable a requester, AmigaOS 4 notification, sound, or command for newly arrived unread Inbox mail. These notifications are disabled by default. The first synchronization establishes a baseline without notifying; Inbox checks via IDLE, polling, or manual sync use the same settings. Notifications are suppressed while rebuilding an unavailable UID map.
  Enabled server-folder fields show "No server folder selected" when no valid selection or setup preview is available; this message is only a display hint and is not saved as a folder.
  The IMAP **Use server folders** checkbox fills unselected Trash, Junk and Archive choices when they can be identified uniquely; select any missing folders manually. When enabled, normal IMAP deletion, saved-draft discard and post-send draft cleanup use the account's selected Trash, including a custom server mailbox. An invalid saved selection blocks the operation rather than falling back to another folder. When unchecked, or when no Trash is selected, the existing unique detected server Trash is used. Deletion from the selected Trash remains unsupported.
  When **Use server folders** is enabled, **Spam** actions and spam-filter moves use that account's selected Junk mailbox, or its uniquely detected Junk if none is selected. **Not spam** still respects the spam settings: if moving ham to Incoming is enabled, user ham filters run first when requested, and any mail they leave in place moves to the same account's Inbox. With moving ham disabled, only the classification changes. Main-window selections are batched per source mailbox; read-window actions wait for the background move rather than removing the displayed message immediately. These moves require server `MOVE` support and usable UID mappings. Errors are reported without a local-folder fallback; source messages are removed locally only when synchronization confirms their absence on the server. Spam classification may already have changed locally when a move fails. Synchronizing the selected Junk marks previously unclassified messages as spam locally, without training the Bayesian filter or changing explicit ham classifications. Spam/ham keywords are not synchronized to the server, and YAM-specific classification flags may be lost during server moves. With **Use server folders** unchecked, the existing local Spam/Incoming behavior is unchanged. This does not enable automatic filtering during IMAP polling or IDLE synchronization.
  With **Use server folders** enabled, archiving an IMAP message moves it to the selected server Archive mailbox without creating year folders. If none is selected, a unique mailbox named Archive or Archives is used; an invalid, missing or ambiguous choice reports an error without a local fallback. The move uses the same server `MOVE` and synchronization requirements as Spam, and marks messages read before queuing; they may remain marked read if the move fails. With the option unchecked, existing local year-based archiving remains unchanged.
  The Drafts folder selection on the identity's **Write letter** tab is saved per identity and used for draft uploads; enabling uploads fills in the account's detected Drafts folder if none is selected.
  When a new IMAP server matches disconnected folders from a previously removed server, **Use** or **Save** offers to reconnect them. Matching requires the same server name and username; declining leaves the existing folders untouched and creates separate folders.
* Searchable address book supporting groups and distribution lists.
* Full POP3 support allowing to check/download mails on startup, on demand or at regular time intervals.
* Configure an unlimited amount of POP3 accounts.
* IMAP account configuration and connection testing. Newly added, newly enabled or reconfigured accounts discover their server folders automatically when settings are applied, without downloading messages. Selecting a mailbox downloads its full new messages in the background; manual synchronization (Folders menu → "Synchronize IMAP folders") discovers and downloads all mailboxes of every active IMAP account. Missing local message files are downloaded again if they still exist on the server. Existing message read, replied and flagged statuses synchronize in both directions, with local status taking precedence when both sides change. Messages removed from a server mailbox are removed from its local folder on synchronization. Manually deleting a message from a regular IMAP mailbox moves it to that account's server Trash when its UID mapping and a usable Trash mailbox (selected as described above, or uniquely detected) can be identified and the server advertises `MOVE`; local deletion waits for server confirmation. Manual moves between mailboxes in the same IMAP account also require `MOVE` and a unique UID mapping. YAM synchronizes the message's IMAP status before moving, then synchronizes both folders from the server, including after an uncertain result. It blocks status changes and other moves or deletions of the message until that synchronization finishes. An unread moved message may appear as new, and YAM-specific status not stored on the server may be lost. Permanent deletion, deletion from Trash, automatic cleanup, and moves between different accounts or local folders are not synchronized to the server. Server subfolders are represented by groups; selectable parent mailboxes appear inside their corresponding group. Standard mailboxes use YAM's translated names and icons; custom names, images and arrangements are preserved. New folders are initially ordered with common mailboxes first and archives last. On disk, each account gets its own directory below `Folders` with one readable subdirectory per mailbox (e.g. `Folders/<account>/INBOX`); folders of earlier versions are moved there on the next synchronization.
  Standard IMAP folders (Inbox, Drafts, Sent, Trash and Junk) have the same folder-settings restrictions as local POP3 standard folders: their directory, type and mode cannot be changed, mailing-list settings are hidden, and the folders cannot be deleted from the folder tree. Their display names remain editable. Ordinary IMAP folders remain editable and removable. Like local Drafts, IMAP Drafts displays the draft status icon and does not automatically mark a draft as read when opened.
  IMAP accounts can optionally maintain an Inbox IDLE listener and can still check their Inbox at a configurable interval (1-240 minutes); both automatic modes are disabled by default. IDLE uses a server capability check and falls back to periodic polling when polling is enabled. Periodic and IDLE-triggered mailbox synchronization do not yet invoke new-mail notifications or filtering. When sent upload is enabled without an alternative Sent folder, YAM selects the discovered Sent folder belonging to the identity's incoming IMAP account if exactly one matching folder exists; otherwise select it manually. Other configured accounts do not prevent autofill. Existing alternative folders are preserved. Newly downloaded messages retain the server's read/unread status. Confirmed sent uploads are removed from the upload journal after their server UID is saved; unresolved uploads remain for recovery. If a UID map must be rebuilt, YAM avoids matching messages by Message-ID alone, so duplicate local copies may appear.
  Experimental draft uploads are enabled in this testing branch; each identity must still opt in with "Save drafts on server". Uploading requires a selected Drafts folder or a unique detected one for the account. Syncing that folder retries pending uploads and reports failures during manual sync. Discarding or deleting a saved draft cancels pending uploads and moves known server copies to Trash in the background. Server-side discard requires a usable Trash folder (selected as described above, or uniquely detected) and a server that supports `MOVE`. The draft is retained if an upload or move is uncertain or cannot be completed. After a cancelled upload, a later save can upload a new server copy while retaining older known copies; unresolved uploads or moves still block it. Pending uploads are held if the local draft is missing or differs from its latest saved snapshot. If the draft upload journal and its backup are missing, saving a draft starts a new journal; old snapshots remain on disk, but their server copies can no longer be tracked through that journal. An interrupted snapshot transaction still requires recovery. Verifying a previous server draft requires its FETCH response to include the UID before the message literal or immediately after it; other response layouts are held. After a successful send, YAM moves the exact confirmed IMAP Drafts copy referenced by that outgoing message to the account's resolved Trash folder. The matching local draft is deleted only if it still matches that saved revision and is not being edited; otherwise it is retained. Cleanup requires server `MOVE`, a usable confirmed snapshot reference, matching UIDVALIDITY, and a usable Trash folder. A failed or uncertain move keeps recovery data and reports that cleanup did not complete.
  Drafts and Sent selections in identity preferences display the account description and folder name, even with a single account. Local selections use the translated "Local folders" prefix. These labels do not change folder names or saved selections. When server Sent upload is disabled, a selected IMAP Sent folder is retained in preferences but sent copies go to the local Sent folder instead.
  When available, a confirmed IMAP draft snapshot reference is recorded in queued outgoing mail for safe send-time cleanup. If the server accepts a draft without a usable UID, YAM reports that it cannot safely track the upload and holds subsequent revisions rather than uploading the same draft again.
  Once all revisions of a discarded draft are safely cancelled, their snapshot files are removed; failed cleanup is retried during Drafts synchronization. The next Drafts synchronization also removes their journal entries if no server copy is known. A final confirmed snapshot is also cleaned up when its server UID is verified absent and no matching local draft or draft-save recovery file exists. Unresolved uploads and moves keep their snapshots.
  Local draft saves are staged before replacing an existing draft; interrupted replacements are recovered when the folder is opened.

Double-clicking a server draft in an IMAP Drafts folder opens it for editing. If it is the unchanged upload of a local draft, that local draft is edited, so sending removes both copies. Otherwise, after a successful send, YAM moves the server draft to the account's Trash folder. "Save as draft" from such a draft saves a new draft and keeps the original server draft.
* In the new account-folder layout, a single active IMAP account's mailboxes appear at the root, while multiple active accounts are grouped by account. Local standard folders are grouped under **Local folders** when they contain mail; empty local standard folders stay hidden. A saved default English local-group name is translated at startup; custom names are preserved. Existing configurations retain their saved layout.
* Message download pre-selection: browse message headers and select only those mails you want to download.
* Write or Reply to your mails off-line and send them to the mail server using the built in SMTP support
* Extract sender information from message headers and create an address book entry with just a simple mouse click.
* Built-In support for MIME encoding/decoding for sending and receiving binary files.
* Interaction with web browsers: send mail from your browser, pass an URL to the browser.
* Handle message disposition notifications (MDN).
* Direct support for anonymous remailing (remailers) and mailing lists.
* PGP/MIME support: encrypt and/or sign outgoing messages, check signatures, decrypt messages. Direct support for PGP 2.6.x and PGP 5.
* Fast internal text editor with support for common mail styles (bold/italic/underline), glossary and with a spell checking interface.
* Comprehensive search capabilities. For example a full text search through all articles using a single query or a quick search to find/sort mails quickly in a folder.
* Automatic sorting of the post with an unlimited number of filters. Archiving or diversion of specified articles, automatic replies or the deletion of advertising are just a few of the possible applications of the filters.
* Event-sensitive starting of macros and comprehensive ARexx support.
* Freely customisable interface, thanks to MUI.
* Usable on either an own screen or on any public screen configured in MUI.
* Context-sensitive online help system, using help bubbles and online documentation.
* Context sensitive menus for direct operations on each mail.
* Localised to many languages.
* ... and much, much more.

## Downloads/Releases

All releases up to the most current ones can be downloaded from our [central releases management](https://github.com/jens-maus/yam/releases). In addition to the standard releases we are also offering regular development builds of the most recent code taken from this code repository. These nightly builds are available through http://nightly.yam.ch/ and are regularly updated based on the changes applied to this repository.

## Contributing

There are several ways how you can potentially contribute to this project. One important way to contribute to YAM is to actually *report bugs/issues* you might identify. In addition you can also bring up feature/enhancements requests by using our [central issue tracker](https://github.com/jens-maus/yam/issues). Another way is to *help us translating* the user interface to a wide range of different languages by actually contributing your translations at the [transifex project pages](https://www.transifex.com/ato/yam/) we are maintaining to manage all translations.  

## Development

Contributing your own code/modifications to YAM is quite straight forward since you can use the nice resources of GitHub and submit your changes in terms of [pull requests](https://github.com/jens-maus/yam/pulls). If you, however, feel you might be better suited by joining our development team directly and you would like to directly submit your changes to this code repository we could easily provide you direct write access.

## License & Copyright

YAM is distributed and license under the GNU General Public License Version 2. See [COPYING](COPYING) for more detailed information.

## Authors / Contributors

See [contributors list](https://github.com/jens-maus/yam/graphs/contributors) for all contributions over all years.
