# IMAP implementation review summary

## Purpose

This document summarizes the work on branch `feature/imap-account-testing` since it diverged from `master`. It is intended to make the pull request easier to review.

- Base commit: `28d6cc60f3e6224fa3a1d78ba96ca6a06230a874`
- Branch head: `a045b590709cb5de698d832bd61754a345d86629`
- Commits since the base: 60
- Cumulative change: 13,978 additions and 124 deletions across 64 files

The branch adds substantial IMAP account support, background synchronization, sent-mail handling, and optional Inbox IDLE support.

## Reviewer overview

### 1. IMAP account setup and discovery

- Added IMAP account testing, configuration, server IDs, and stable account identities.
- Newly added, enabled, or reconfigured accounts discover their server folders when settings are applied.
- Folder discovery is available on demand and is integrated with the config window and folder tree.
- Discovery creates server-backed folder hierarchy and per-account local directories.
- Standard IMAP mailboxes use YAM's localized names and standard icons.
- Custom folder names, images, and arrangements are preserved.
- Initial mailbox ordering has common mailboxes first and archive mailboxes last.
- Folder and account configuration state is persisted.

Relevant commits include:

- `bd9cd668` Add IMAP account testing support
- `ca744f7b` Discover IMAP folders when accounts are configured
- `170b4a1e` Persist IMAP mailbox identities
- `d4fc3ffc` Assign IDs to discovered IMAP folders
- `f7d859e5` Represent IMAP mailbox hierarchy in folder tree
- `36104cc2` Store IMAP folders in per-account directories with readable names

### 2. Mailbox synchronization and local storage

- Added background synchronization for new and existing IMAP mailbox messages.
- Selecting an IMAP mailbox downloads its new messages in the background.
- Manual synchronization processes all account mailboxes.
- Messages are stored below `Folders/<account>/<mailbox>`.
- Missing local message files are downloaded again when they still exist on the server.
- UID mappings are persisted and rebuilt safely after interrupted or incomplete operations.
- Synchronization avoids duplicate matching based on Message-ID when UID maps must be rebuilt.
- Removed server messages are removed from their corresponding local folders.
- Server read, replied, and flagged statuses are synchronized in both directions.
- Local status takes precedence when local and server state differ.
- Unread moved messages may appear as new.
- YAM-specific status that is not stored by the server may be lost.

Relevant commits include:

- `dea32c15` Add on-demand IMAP mailbox synchronization
- `46ffb61e` Synchronize IMAP message status flags
- `8d29ae2d` Sync server-side IMAP message removals
- `61274df8` Resume interrupted IMAP UID map rebuilds
- `55bf1685` Restore missing IMAP message files
- `90020c17` Track UID mappings for IMAP downloads

### 3. Moves and deletions

- Added manual deletion of regular IMAP messages to a unique server Trash mailbox.
- Deletion waits for server confirmation.
- Added same-account moves between mailboxes.
- Moves and deletions synchronize status first and refresh both folders after uncertain results.
- Status changes and further moves/deletions are blocked until affected synchronization finishes.
- Permanent deletion from Trash and moves involving different accounts or local folders are not claimed to synchronize to the server.

Relevant commits include:

- `39b21de4` Move manually deleted IMAP messages to Trash
- `758421b7` Support same-account IMAP moves
- `d98347a5` Fix IMAP unread counts and account directory cleanup
- `13cd0e4c` Remove IMAP checkpoints when deleting mail folders

### 4. Sent-mail upload and retry

- Added IMAP sent-folder protocol support and sent-upload state persistence.
- Sent uploads are journaled before `APPEND` starts.
- Sent message copies are prepared and protected during SMTP and folder operations.
- SMTP completion is coordinated before uploading sent copies.
- The implementation records uncertain and confirmed server results separately.
- Manual recovery is available for uncertain uploads.
- Confirmed uploads are removed from the journal after the server UID is saved.
- Retry confirmation is required for uncertain results.
- A unique discovered Sent folder is selected automatically when the account context is unambiguous.
- Existing alternative Sent folders remain preserved.

Relevant commits include:

- `7f960c6b` Add IMAP sent upload protocol foundation
- `aa2eb323` Persist IMAP sent upload state
- `b1325176` Journal IMAP sent uploads before APPEND
- `8006200c` Upload sent mail to configured IMAP folder
- `e1d46d8f` Require confirmation before retrying uncertain IMAP uploads
- `90381734` Add manual IMAP sent upload recovery
- `4cdefdd2` Fix IMAP sent upload retry confirmations
- `bf66a8d3` Clean up confirmed IMAP upload records
- `aa4ad8ed` Select IMAP sent folder automatically

### 5. Periodic Inbox checking

- Added optional configurable periodic Inbox polling for 1–240 minutes.
- Polling is disabled by default.
- Existing synchronization is used for periodic checks.
- Polling preferences are persisted and exposed in the TCP/IP config page.
- Polling state and timers are restarted safely after configuration changes and at startup.

Relevant commits:

- `8a7b91a9` Add periodic IMAP inbox checks

### 6. IDLE protocol implementation

- Added exact capability detection for the `IDLE` extension.
- Implemented the IDLE state machine, continuation handling, and tagged command completion.
- Added interruptible transport reads with TLS, signal, timeout, EOF, and partial-line handling.
- Implemented command exchange and renewal within the 27/29-minute limits.
- Added authenticated Inbox connection setup and server capability checks.
- Added `DONE` handling and catch-up synchronization after listener establishment.
- Account settings are snapshotted while the persistent listener owns the connection.
- IDLE connection activity is excluded from the foreground application connection icon.

Relevant commits include:

- `41e56fd9` Add IMAP IDLE protocol state handling
- `f56e5850` Add interruptible IMAP IDLE reads
- `03425c85` Add IMAP IDLE command exchange
- `4a5271b2` Prepare IMAP Inbox connections for IDLE
- `42d05a08` Snapshot account settings for IMAP IDLE
- `d697eb2d` Add IMAP IDLE listener loop
- `c872f580` Exclude IMAP IDLE connections from activity icon

### 7. IDLE synchronization and supervision

- Added generation-checked sync notifications from worker threads to the main thread.
- Coalesced IDLE notifications while synchronization is active.
- Retained pending changes for busy or failed sync retries.
- Added bounded reconnect backoff and one-worker-per-account supervision.
- Stale generations are ignored, while active generations trigger catch-up synchronization.
- Configuration swaps stop listeners and invalidate their generations.
- Worker completion is handled on the main thread.
- Unsupported or unreachable IDLE servers do not silently acquire a listener.
- A dedicated retry timer avoids unnecessary retry activity when no listener is pending.

Relevant commits include:

- `7b758d769` Coalesce automatic IMAP IDLE sync requests
- `1ced1951` Connect IMAP IDLE worker to sync queue
- `396898662` Add IMAP IDLE listener supervision
- `a045b590` Add per-account IMAP IDLE preference

## Configuration behavior

The TCP/IP account page now exposes:

- IMAP account enable/disable
- Periodic Inbox checking
- Periodic check interval
- **Use IMAP IDLE**

For each account:

- IDLE is disabled by default.
- Periodic polling is independent and remains available.
- IDLE is started from `RestartIMAPTimers()` for active enabled accounts.
- Config changes stop existing listeners before the live configuration is swapped.
- If a server does not support IDLE, listener setup falls back to existing behavior rather than retaining a failed listener.
- Periodic polling can remain active as a fallback if enabled.

The implementation adds an `IMAPxx.IMAPIdle` configuration entry with `Y`/`N` persistence.

## Threading and lifetime safety

The branch includes several lifetime and concurrency fixes:

- Main-task handling for MUI-related synchronization operations.
- Account snapshots owned by active IMAP connections.
- Live server/certificate updates during authentication.
- Config semaphore protection around account setup and worker launch.
- Runtime listener generations that are invalidated instead of retaining freed account pointers.
- Background connection accounting separate from normal active connection accounting.
- Worker-to-main-thread notification via the existing method stack.
- Argument-copy failure handling in pushed methods.
- Worker cleanup and thread-pool return after completion.
- Termination and configuration-swap paths stop listeners before state is freed.

## Test coverage

The host-side suite compiles extracted production sections with strict compiler flags and mocks. It currently covers:

- IMAP folder discovery and hierarchy
- Stable account/folder IDs
- Per-account directories and cleanup
- UID map persistence and rebuild
- Download and status synchronization
- Server-side removals
- Manual deletion and same-account moves
- Sent upload journal, protocol, uncertainty, retry, and cleanup
- Periodic polling preferences and timers
- IDLE capability parsing and protocol state
- Interruptible IDLE transport reads
- `IDLE` command exchange and renewal
- Authenticated Inbox setup
- Listener loop behavior
- Background connection accounting
- Worker generation and notifications
- Listener supervision, stale completion, retries, config replacement, and shutdown

Test command:

```sh
PYTHONDONTWRITEBYTECODE=1 python -m unittest discover -s tests -p 'test_imap*.py'
```

Current result: 57 host tests pass.

Additional patch checks:

```sh
git -c core.whitespace=cr-at-eol diff --check
```

## Known limitations and remaining review items

- No native AmigaOS, AROS, or MorphOS build was available in the test environment.
- No real IMAP server integration test was available.
- The hardcoded `"Use IMAP IDLE"` checkbox text should be localized before final release.
- Real-server testing should cover servers with unusual capability formatting and `IDLE` rejection behavior.
- Real-server testing should verify 27/29-minute renewal, socket wakeups, TLS, DNS cancellation, and network loss.
- Thread scheduling, shutdown, and config swaps should be exercised on an actual Amiga build.
- IDLE-triggered mailbox synchronization should be tested alongside active manual synchronization and periodic polling.
- Periodic polling and IDLE-triggered sync do not yet produce new-mail notifications or run new-mail filtering.
- The branch should be reviewed for any existing-maintainer coding conventions and localization workflow before merge.

## Documentation and generated assets

The branch updates:

- `README.md` with the implemented IMAP and IDLE behavior
- `locale/YAM.pot` with the corresponding account, mailbox, status, and recovery strings
- Class and method declarations required by YAM's generated MUI method infrastructure
- Host-side test files for regression coverage

## Commit history cleanup

Two commits document an intermediate reversal and restore of UID/status work:

- `811a574c` Reverse commit for the last two commits
- `ded2b790` Restore IMAP code to `d98347a`

The final tree should be reviewed as the cumulative result rather than as 60 isolated incremental steps. The chronological commit list is useful for understanding development, but the final source diff and host tests are the authoritative review state.
