#ifndef IMAP_H
#define IMAP_H

#include <stddef.h>
#include <stdio.h>

#include "YAM_stringsizes.h"

/***************************************************************************

 YAM - Yet Another Mailer
 Copyright (C) 2000-2025 YAM Open Source Team

 This program is free software; you can redistribute it and/or modify
 it under the terms of the GNU General Public License as published by
 the Free Software Foundation; either version 2 of the License, or
 (at your option) any later version.

***************************************************************************/

struct MailServerNode;
struct Folder;
struct Mail;
struct IMAPSyncRequest;
struct Connection;
struct timeval;

enum IMAPAppendStatus
{
  IMAP_APPEND_NOT_ATTEMPTED,
  IMAP_APPEND_REJECTED,
  IMAP_APPEND_UNKNOWN,
  IMAP_APPEND_CONFIRMED
};

struct IMAPAppendResult
{
  enum IMAPAppendStatus status;
  unsigned long uidValidity;
  unsigned long uid;
};

enum IMAPUploadPhase
{
  IMAP_UPLOAD_PENDING,
  IMAP_UPLOAD_UNCERTAIN,
  IMAP_UPLOAD_CONFIRMED,
  IMAP_UPLOAD_CANCELLED,
  IMAP_UPLOAD_MOVE_UNCERTAIN
};

enum IMAPUploadQueueKind
{
  IMAP_UPLOAD_QUEUE_SENT,
  IMAP_UPLOAD_QUEUE_DRAFT
};

enum IMAPDraftUploadReadiness
{
  IMAP_DRAFT_UPLOAD_INVALID,
  IMAP_DRAFT_UPLOAD_READY,
  IMAP_DRAFT_UPLOAD_WAIT_PREDECESSOR,
  IMAP_DRAFT_UPLOAD_UNCERTAIN,
  IMAP_DRAFT_UPLOAD_UNRESOLVED_PREDECESSOR,
  IMAP_DRAFT_UPLOAD_UIDVALIDITY_CHANGED,
  IMAP_DRAFT_UPLOAD_ALREADY_CONFIRMED
};

struct IMAPDraftDiscardTarget
{
  int folderID, trashFolderID;
  char mailbox[SIZE_PATHFILE], trashMailbox[SIZE_PATHFILE], accountKey[SIZE_PATHFILE];
};

enum LocalDraftDiscardResult
{
  LOCAL_DRAFT_DISCARD_ERROR,
  LOCAL_DRAFT_DISCARD_READY,
  LOCAL_DRAFT_DISCARD_REMOTE
};

struct IMAPUploadRecord
{
  struct IMAPUploadRecord *next;
  char filenameKey[18];
  enum IMAPUploadPhase phase;
  unsigned long uidValidity;
  unsigned long uid;
  char draftKey[18];
  unsigned long revision;
  unsigned long previousRevision;
  unsigned long previousUidValidity;
  unsigned long previousUid;
};

struct IMAPUploadQueue
{
  enum IMAPUploadQueueKind kind;
  unsigned int serverID;
  char hostname[SIZE_HOST];
  char username[SIZE_USERID];
  char mailbox[SIZE_PATHFILE];
  struct IMAPUploadRecord *records;
};

enum IMAPUploadExecutionStatus
{
  IMAP_UPLOAD_EXECUTION_ERROR,
  IMAP_UPLOAD_ALREADY_RECORDED,
  IMAP_UPLOAD_CONNECTION_ERROR,
  IMAP_UPLOAD_EXECUTION_FINISHED,
  IMAP_UPLOAD_FINAL_STATE_ERROR,
  IMAP_UPLOAD_FOLDER_BUSY,
  IMAP_UPLOAD_PREPARATION_ERROR,
  IMAP_UPLOAD_EXECUTION_CANCELLED
};

enum IMAPDraftCancellationResult
{
  IMAP_DRAFT_CANCEL_ERROR,
  IMAP_DRAFT_CANCEL_NOT_FOUND,
  IMAP_DRAFT_CANCEL_NO_KNOWN_REMOTE,
  IMAP_DRAFT_CANCEL_REMOTE_REMAINS
};

enum IMAPDraftDiscardStatus
{
  IMAP_DRAFT_DISCARD_BLOCKED,
  IMAP_DRAFT_DISCARD_NOT_FOUND,
  IMAP_DRAFT_DISCARD_NO_REMOTE,
  IMAP_DRAFT_DISCARD_CANDIDATE
};

struct IMAPDeleteItem
{
  unsigned long uid;
  char mailFile[SIZE_MFILE];
};

struct IMAPDeleteBatch
{
  struct IMAPDeleteBatch *nextActive;
  int serverID;
  int sourceFolderID;
  int trashFolderID;
  BOOL manualMove;
  char sourceDelimiter;
  char destinationDelimiter;
  size_t count;
  char accountKey[40];
  char sourceMailbox[SIZE_PATHFILE];
  char trashMailbox[SIZE_PATHFILE];
  struct IMAPDeleteItem items[1];
};

enum IMAPMailboxKind
{
  IMAP_MAILBOX_INBOX,
  IMAP_MAILBOX_DRAFTS,
  IMAP_MAILBOX_SENT,
  IMAP_MAILBOX_TRASH,
  IMAP_MAILBOX_JUNK,
  IMAP_MAILBOX_OTHER,
  IMAP_MAILBOX_ARCHIVE
};

struct IMAPMailbox
{
  struct IMAPMailbox *next;
  char *name;
  char delimiter;
  int sortOrder;
};

enum IMAPIdlePhase
{
  IMAP_IDLE_WAIT_CONTINUATION,
  IMAP_IDLE_ACTIVE,
  IMAP_IDLE_SEND_DONE,
  IMAP_IDLE_WAIT_COMPLETION,
  IMAP_IDLE_COMPLETE,
  IMAP_IDLE_REJECTED,
  IMAP_IDLE_FAILED
};

struct IMAPIdleState
{
  char tag[16];
  enum IMAPIdlePhase phase;
  BOOL stopRequested;
  BOOL syncNeeded;
};

// Feed complete CRLF-terminated response lines after sending the tagged IDLE.
// Send DONE only in IMAP_IDLE_SEND_DONE and acknowledge the write with IMAPIdleDoneSent.
BOOL InitIMAPIdle(struct IMAPIdleState *state, const char *tag);
enum IMAPIdlePhase HandleIMAPIdleResponse(struct IMAPIdleState *state, const char *line);
enum IMAPIdlePhase StopIMAPIdle(struct IMAPIdleState *state);
BOOL IMAPIdleDoneSent(struct IMAPIdleState *state);

#define IMAP_IDLE_LINE_SIZE 8192

struct IMAPIdleExchange
{
  struct IMAPIdleState state;
  char line[IMAP_IDLE_LINE_SIZE];
  size_t lineLength;
};

enum IMAPIdleExchangeResult
{
  IMAP_IDLE_EXCHANGE_PROGRESS,
  IMAP_IDLE_EXCHANGE_ESTABLISHED,
  IMAP_IDLE_EXCHANGE_COMPLETE,
  IMAP_IDLE_EXCHANGE_REJECTED,
  IMAP_IDLE_EXCHANGE_TIMEOUT,
  IMAP_IDLE_EXCHANGE_SIGNAL,
  IMAP_IDLE_EXCHANGE_ABORTED,
  IMAP_IDLE_EXCHANGE_CLOSED,
  IMAP_IDLE_EXCHANGE_ERROR
};

// The connection must already be authenticated and have a mailbox selected.
// On ESTABLISHED schedule a catch-up sync, even if syncNeeded is FALSE.
// Request a graceful stop with StopIMAPIdle(&exchange->state), then continue
// advancing until COMPLETE. Close the connection on abort, closure or error.
// The caller owns absolute renewal/response deadlines, recomputes the timeout
// for each call and includes the thread's abort signal in signalMask. No other
// command may be sent on this connection before COMPLETE or REJECTED.
BOOL StartIMAPIdleExchange(struct IMAPIdleExchange *exchange, struct Connection *conn,
                           int *commandNumber);
enum IMAPIdleExchangeResult AdvanceIMAPIdleExchange(struct IMAPIdleExchange *exchange,
    struct Connection *conn, const struct timeval *timeout, ULONG signalMask,
    ULONG *receivedSignals);

enum IMAPIdleConnectResult
{
  IMAP_IDLE_CONNECT_READY,
  IMAP_IDLE_CONNECT_UNSUPPORTED,
  IMAP_IDLE_CONNECT_ERROR
};

// Keep server and configuration stable during setup. Certificate decisions
// update that live server before the connection takes a private server copy.
enum IMAPIdleConnectResult ConnectIMAPIdleInbox(struct MailServerNode *server,
    struct Connection **connection, int *commandNumber);

enum IMAPIdleListenerResult
{
  IMAP_IDLE_LISTENER_STOPPED,
  IMAP_IDLE_LISTENER_REJECTED,
  IMAP_IDLE_LISTENER_ABORTED,
  IMAP_IDLE_LISTENER_DISCONNECTED,
  IMAP_IDLE_LISTENER_ERROR
};

// Run on a worker with no existing thread timer. Wakeup requests a graceful
// stop; abort closes immediately. notify must enqueue a coalesced Inbox sync
// without blocking and return FALSE if the request could not be retained.
// The connection remains backgrounded after return and must be deleted.
enum IMAPIdleListenerResult RunIMAPIdleListener(struct Connection *conn,
    int *commandNumber, BOOL (*notify)(void *), void *context);

enum IMAPIdleWorkerResult
{
  IMAP_IDLE_WORKER_STOPPED,
  IMAP_IDLE_WORKER_UNSUPPORTED,
  IMAP_IDLE_WORKER_REJECTED,
  IMAP_IDLE_WORKER_ABORTED,
  IMAP_IDLE_WORKER_DISCONNECTED,
  IMAP_IDLE_WORKER_STALE,
  IMAP_IDLE_WORKER_ERROR,
  IMAP_IDLE_WORKER_CONNECT_ERROR,
  IMAP_IDLE_WORKER_LISTENER_ABORTED
};

#define IMAP_STATE_FILE ".imap-sync"
#define IMAP_STATE_BACKUP ".imap-sync.bak"
#define IMAP_STATE_TEMP ".imap-sync.tmp"
#define IMAP_UID_MAP_FILE ".imap-uid-map"
#define IMAP_UID_MAP_BACKUP ".imap-uid-map.bak"
#define IMAP_UID_MAP_TEMP ".imap-uid-map.tmp"
#define IMAP_UPLOAD_FILE ".imap-upload"
#define IMAP_UPLOAD_BACKUP ".imap-upload.bak"
#define IMAP_UPLOAD_TEMP ".imap-upload.tmp"
#define IMAP_DRAFT_UPLOAD_FILE ".imap-draft-upload"
#define IMAP_DRAFT_UPLOAD_BACKUP ".imap-draft-upload.bak"
#define IMAP_DRAFT_UPLOAD_TEMP ".imap-draft-upload.tmp"
#define IMAP_DRAFT_SNAPSHOT_PREFIX ".imd-"
#define IMAP_DRAFT_SNAPSHOT_TEMP ".imd.tmp"
#define IMAP_DRAFT_SNAPSHOT_MARKER ".imd-present"
#define IMAP_DRAFT_SNAPSHOT_INTENT ".imd-pending"
#define IMAP_DRAFT_UPLOADS_ENABLED TRUE
#define IMAP_SYNC_BUSY 2
#define IMAP_SYNC_DRAFT_CANCELLED 3
#define IMAP_SYNC_DRAFT_DISCARD_NO_REMOTE 4

BOOL HasIMAPDraftUploadData(const struct Folder *folder, BOOL *hasData);
void BuildIMAPFolderNames(const struct MailServerNode *msn, const char *mailbox,
                          char *path, size_t pathSize, char *name, size_t nameSize);
void BuildIMAPAccountDirName(const struct MailServerNode *msn, char *dir, size_t dirSize);
void BuildIMAPMailboxPath(const char *accountDir, const char *mailbox, char delimiter,
                          char *path, size_t pathSize);
void BuildIMAPNewMailboxPath(const char *accountDir, const char *mailbox, char delimiter,
                             char *path, size_t pathSize);
BOOL TestIMAPConnection(struct MailServerNode *msn);
BOOL ListIMAPMailboxes(struct MailServerNode *msn, struct IMAPMailbox **mailboxes);
void FreeIMAPMailboxes(struct IMAPMailbox *mailboxes);
const struct IMAPMailbox *FindUniqueIMAPMailbox(const struct IMAPMailbox *mailboxes, enum IMAPMailboxKind kind);
BOOL PrepareIMAPSentMessage(FILE *source, FILE *destination);
struct IMAPAppendResult AppendIMAPMessageLiteral(struct Connection *conn, int *commandNumber,
                                                 const char *mailbox, FILE *message);
struct IMAPAppendResult AppendIMAPDraftLiteral(struct Connection *conn, int *commandNumber,
                                               const char *mailbox, FILE *message);
BOOL LoadIMAPUploadQueue(const struct Folder *folder, const struct MailServerNode *server,
                         const char *mailbox, struct IMAPUploadQueue *queue);
// Draft keys must identify immutable snapshots, not files that can be edited in place.
BOOL LoadIMAPDraftUploadQueue(const struct Folder *folder, const struct MailServerNode *server,
                              const char *mailbox, struct IMAPUploadQueue *queue);
BOOL SaveIMAPUploadQueue(const struct Folder *folder, const struct MailServerNode *server,
                         const struct IMAPUploadQueue *queue);
// Main thread only. The caller must establish the draft's identity and check
// every relevant journal. A busy folder is refused. Uncertain and confirmed
// uploads, predecessor UIDs and all snapshots are retained; ERROR can still persist cancellation.
// NOT_FOUND and NO_KNOWN_REMOTE apply only to this journal; neither proves
// that no unrecorded server copy exists.
enum IMAPDraftCancellationResult CancelPendingIMAPDraftUploads(
    const struct Folder *folder, const struct MailServerNode *server,
    const char *mailbox, const char *draftKey);
// Both records remain owned by the queue. Before moving a candidate the worker
// must verify UIDVALIDITY, draft flag, server content, and the local draft
// against the latest snapshot while holding locks.
enum IMAPDraftDiscardStatus InspectIMAPDraftDiscard(
    const struct IMAPUploadQueue *queue, const char *draftKey,
    const struct IMAPUploadRecord **candidate,
    const struct IMAPUploadRecord **latest);
enum LocalDraftDiscardResult PrepareLocalDraftDiscard(
    const struct Mail *draftMail, struct IMAPDraftDiscardTarget *target);
// The reference must be revalidated against local and server state before any cleanup.
BOOL FindIMAPDraftSnapshotReference(const struct Folder *folder,
                                    const struct MailServerNode *server,
                                    const struct Mail *draftMail, char snapshotKey[18]);
struct Mail *FindIMAPServerDraftLocalMail(const struct Folder *folder,
                                          const struct MailServerNode *server,
                                          const struct Mail *serverMail);
BOOL IsIMAPDraftSnapshotName(const char *filename);
// Worker-side discard: verifies the local snapshot and candidate server copy,
// then moves only the server copy to Trash and reports success.
BOOL DiscardIMAPDraftMail(struct MailServerNode *server,
                          const char *draftMailbox, const char *trashMailbox,
                          int draftFolderID, int trashFolderID,
                          const char *draftKey);
BOOL CleanupSentIMAPDraft(struct MailServerNode *server, const char *draftMailbox,
                          const char *draftKey, const char *snapshotKey);
// Call on the main thread; a busy destination is rejected. Keep the source stable.
// The source is copied verbatim, including any XPK compression or encryption.
// Supply a previous UID only when its link to this draft is known and no revision is queued.
BOOL QueueIMAPDraftSnapshot(const struct Folder *folder, const struct MailServerNode *server,
                            const char *mailbox, const char *draftKey,
                            unsigned long previousUidValidity, unsigned long previousUid,
                            FILE *source, char snapshotKey[18]);
BOOL GetIMAPDraftSnapshotPath(const struct Folder *folder, const struct MailServerNode *server,
                              const struct IMAPUploadQueue *queue, const char *snapshotKey,
                              char *path, size_t pathSize);
void FreeIMAPUploadQueue(struct IMAPUploadQueue *queue);
BOOL SetIMAPUploadRecord(struct IMAPUploadQueue *queue, const char *filenameKey,
                         enum IMAPUploadPhase phase, unsigned long uidValidity, unsigned long uid);
BOOL SetIMAPDraftUploadRecord(struct IMAPUploadQueue *queue, const char *snapshotKey,
                              const char *draftKey, unsigned long revision,
                              unsigned long previousRevision,
                              unsigned long previousUidValidity, unsigned long previousUid,
                              enum IMAPUploadPhase phase, unsigned long uidValidity,
                              unsigned long uid);
// READY only identifies the previous UID; the caller must still check it on the server.
enum IMAPDraftUploadReadiness GetIMAPDraftUploadReadiness(const struct IMAPUploadQueue *queue,
    const char *snapshotKey, unsigned long selectedUidValidity, unsigned long *previousUid);
BOOL RemoveIMAPUploadRecord(struct IMAPUploadQueue *queue, const char *filenameKey);
// Retain the mail and server configuration for this call. Check both the
// execution and APPEND result; retry unknown results only after explicit confirmation.
enum IMAPUploadExecutionStatus UploadIMAPSentMail(
    struct MailServerNode *server, const char *mailbox, int folderID,
    const struct Mail *mail, struct IMAPAppendResult *result, BOOL *cleanupSucceeded);
// Call only after the user confirms that no server copy is present.
enum IMAPUploadExecutionStatus RetryIMAPSentMail(
    struct MailServerNode *server, const char *mailbox, int folderID,
    const struct Mail *mail, struct IMAPAppendResult *result, BOOL *cleanupSucceeded);
enum IMAPUploadExecutionStatus UploadIMAPDraftMail(
    struct MailServerNode *server, const char *mailbox, int folderID,
    const char *snapshotKey, struct IMAPAppendResult *result, BOOL *cleanupSucceeded);
enum IMAPUploadExecutionStatus ProcessPendingIMAPDraftUploads(
    struct MailServerNode *server, const char *mailbox, int folderID);
BOOL DiscoverIMAPMailboxes(struct MailServerNode *msn);
BOOL SyncIMAPMailboxes(struct MailServerNode *msn);
int SyncIMAPFolder(struct MailServerNode *msn, const char *mailbox, char delimiter, int folderID);
int ProcessIMAPSyncRequest(struct IMAPSyncRequest *request);
int MoveIMAPMessagesToTrash(struct MailServerNode *msn, struct IMAPDeleteBatch *batch);
BOOL IsIMAPFolderSyncing(const struct Folder *folder);
BOOL IsIMAPMailMoveInProgress(const struct Mail *mail);
BOOL IsIMAPMailUploadInProgress(const struct Mail *mail);

#endif /* IMAP_H */
