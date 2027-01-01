/***************************************************************************

 YAM - Yet Another Mailer
 Copyright (C) 2000-2025 YAM Open Source Team

 This program is free software; you can redistribute it and/or modify
 it under the terms of the GNU General Public License as published by
 the Free Software Foundation; either version 2 of the License, or
 (at your option) any later version.

***************************************************************************/

#include <ctype.h>
#include <errno.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include <clib/alib_protos.h>
#include <mui/NList_mcc.h>
#include <proto/dos.h>
#include <proto/exec.h>
#include <proto/intuition.h>
#include <proto/muimaster.h>
#include <proto/utility.h>

#include "extrasrc.h"
#include "YAM.h"
#include "YAM_main.h"
#include "YAM_mainFolder.h"
#include "YAM_folderconfig.h"
#include "YAM_read.h"
#include "YAM_stringsizes.h"
#include "YAM_utilities.h"
#include "YAM_write.h"

#include "mui/ClassesExtra.h"
#include "mui/ReadMailGroup.h"
#include "mui/YAMApplication.h"

#include "Config.h"
#include "FileInfo.h"
#include "FolderList.h"
#include "Locale.h"
#include "MailList.h"
#include "MailServers.h"
#include "MethodStack.h"
#include "Requesters.h"
#include "Threads.h"
#include "tcp/Connection.h"
#include "tcp/imap.h"
#include "tcp/ssl.h"

#include "Debug.h"

#define IMAP_RESPONSE_LINE_SIZE 8192
#define IMAP_UID_BATCH_SIZE 100

struct IMAPUIDMapping
{
  struct IMAPUIDMapping *next;
  unsigned long uid;
  unsigned int flags;
  char filenameKey[18];
  BOOL serverPresent;
};

struct IMAPSyncState
{
  unsigned long uidValidity;
  unsigned long lastUID;
  char mailbox[SIZE_PATHFILE];
  char hostname[SIZE_HOST];
  char username[SIZE_USERID];
  struct IMAPUIDMapping *uidMappings;
  BOOL uidMapAvailable;
  BOOL uidMapDirty;
  BOOL uidMapRebuilding;
};

struct IMAPSelection
{
  unsigned long uidValidity;
  unsigned long uidNext;
};

struct IMAPSearchResult
{
  unsigned long uids[IMAP_UID_BATCH_SIZE];
  size_t count;
};

struct IMAPStatusFetchResult
{
  unsigned long uid;
  unsigned int statusFlags;
  BOOL isDraft;
};

struct IMAPStatusFetchBatch
{
  struct IMAPStatusFetchResult results[IMAP_UID_BATCH_SIZE];
  struct IMAPUIDMapping *const *requested;
  size_t requestedCount;
  size_t count;
};

static BOOL FetchIMAPStatusBatch(struct Connection *conn, int *commandNumber,
                                 struct IMAPUIDMapping *const mappings[],
                                 const size_t count, struct IMAPStatusFetchBatch *batch);
static const struct IMAPStatusFetchResult *FindIMAPStatusFetchResult(
    const struct IMAPStatusFetchBatch *batch, const unsigned long uid);
static BOOL VerifyIMAPDraftServerCopy(struct Connection *conn, int *commandNumber,
                                      unsigned long uid, struct TempFile *expected);
static BOOL IMAPFilesMatch(FILE *first, FILE *second);
static BOOL IMAPLocalDraftMatchesSnapshot(const struct Folder *folder,
                                           const struct MailServerNode *server,
                                           const struct IMAPUploadQueue *queue,
                                           const struct IMAPUploadRecord *record);

enum IMAPSyncOperation
{
  IMAP_SYNC_BEGIN,
  IMAP_SYNC_DELETE_BEGIN,
  IMAP_SYNC_SAVE,
  IMAP_SYNC_DELIVER,
  IMAP_SYNC_RECONCILE,
  IMAP_SYNC_REMOVE_LOCAL,
  IMAP_SYNC_SAVE_UID_MAP,
  IMAP_SYNC_PREPARE_SENT,
  IMAP_SYNC_PREPARE_DRAFT,
  IMAP_SYNC_DELETE_COMPLETE,
  IMAP_SYNC_MOVE_END,
  IMAP_SYNC_UPLOAD_SELECTED,
  IMAP_SYNC_UPLOAD_MAP,
  IMAP_SYNC_UPLOAD_DRAFT_MAP,
  IMAP_SYNC_PREPARE_DRAFT_COMPARE,
  IMAP_SYNC_PREPARE_DRAFT_DISCARD,
  IMAP_SYNC_LOCK_DISCARD_TRASH,
  IMAP_SYNC_MARK_DRAFT_MOVE,
  IMAP_SYNC_FINISH_DRAFT_MOVE,
  IMAP_SYNC_CLEAN_LOCAL_DRAFT_SNAPSHOT,
  IMAP_SYNC_CLEAN_CANCELLED_DRAFT_SNAPSHOTS,
  IMAP_SYNC_UPLOAD_CONFIRM_RETRY,
  IMAP_SYNC_END
};

struct IMAPSyncLock
{
  struct IMAPSyncLock *next;
  int folderID;
  unsigned long generation;
  char uploadKey[18];
  BOOL draftUpload;
};

struct IMAPSyncRequest
{
  enum IMAPSyncOperation operation;
  const struct MailServerNode *server;
  const char *mailbox;
  int kind;
  char delimiter;
  int folderID;
  int trashFolderID;
  struct Folder *lockedFolder;
  size_t deleteItemIndex;
  unsigned long folderGeneration;
  struct IMAPSyncLock *lock;
  struct IMAPSyncLock *trashLock;
  struct IMAPDeleteBatch *deleteBatch;
  struct IMAPDeleteBatch *activeMove;
  struct IMAPSyncState state;
  struct TempFile *comparisonFile;
  unsigned long uid;
  unsigned long uidValidity;
  unsigned long selectedUidValidity;
  unsigned int baselineFlags;
  unsigned int serverFlags;
  unsigned int localFlags;
  BOOL foundMail;
  char filenameKey[18];
  const char *tempPath;
  const struct Mail *sentMail;
  struct TempFile *sentFile;
  char draftSnapshotKey[18];
  char draftDiscardKey[18];
  const char *discardTrashMailbox;
  char discardTrashDelimiter;
  unsigned int statusFlags;
  BOOL markAsNew;
  BOOL restoreMissing;
  BOOL delivered;
  BOOL newlyImported;
  BOOL sentDraftCleanup;
  BOOL allowRecordedRetry;
  char resolvedTrashMailbox[SIZE_PATHFILE];
};

static struct IMAPSyncLock *imapSyncLocks;
static unsigned long imapSyncGeneration;
static struct IMAPDeleteBatch *imapActiveMoves;

BOOL IsIMAPMailMoveInProgress(const struct Mail *mail)
{
  struct IMAPDeleteBatch *batch;
  size_t i;

  if(mail == NULL || mail->Folder == NULL)
    return FALSE;
  for(batch = imapActiveMoves; batch != NULL; batch = batch->nextActive)
    if(mail->Folder->ID == batch->sourceFolderID &&
       strcmp(mail->Folder->imapAccountKey, batch->accountKey) == 0 &&
       strcmp(mail->Folder->imapMailbox, batch->sourceMailbox) == 0)
      for(i = 0; i < batch->count; i++)
        if(strncmp(mail->MailFile, batch->items[i].mailFile, 17) == 0)
          return TRUE;
  return FALSE;
}

BOOL IsIMAPMailUploadInProgress(const struct Mail *mail)
{
  struct IMAPSyncLock *lock;

  if(mail == NULL || mail->Folder == NULL)
    return FALSE;
  for(lock = imapSyncLocks; lock != NULL; lock = lock->next)
    // Draft snapshots are uploaded under the server folder's lock, not the local drafts folder.
    if(lock->uploadKey[0] != '\0' &&
       ((lock->folderID == mail->Folder->ID &&
         lock->generation == mail->Folder->imapSyncGeneration) ||
        (lock->draftUpload && isDraftsFolder(mail->Folder))) &&
       strncmp(lock->uploadKey, mail->MailFile, 17) == 0)
      return TRUE;
  return FALSE;
}

BOOL IsIMAPFolderSyncing(const struct Folder *folder)
{
  struct IMAPSyncLock *lock;
  for(lock = imapSyncLocks; lock != NULL; lock = lock->next)
    if(lock->folderID == folder->ID && lock->generation == folder->imapSyncGeneration)
      return TRUE;
  return FALSE;
}

typedef BOOL (*IMAPResponseHandler)(const char *line, void *data);

/// AppendQuotedString
// append a safely quoted IMAP string to a command
static BOOL AppendQuotedString(char **buffer, size_t *remaining, const char *value, const BOOL appendSpace)
{
  const unsigned char *p;
  size_t endLength = appendSpace ? 3 : 2;

  if(*remaining < 2)
    return FALSE;

  *(*buffer)++ = '"';
  (*remaining)--;

  for(p = (const unsigned char *)value; *p != '\0'; p++)
  {
    if(*p < 0x20 || *p == 0x7f)
      return FALSE;

    if(*p == '"' || *p == '\\')
    {
      if(*remaining < 3)
        return FALSE;
      *(*buffer)++ = '\\';
      (*remaining)--;
    }
    else if(*remaining < 2)
      return FALSE;

    *(*buffer)++ = (char)*p;
    (*remaining)--;
  }

  if(*remaining < endLength)
    return FALSE;

  *(*buffer)++ = '"';
  (*remaining)--;
  if(appendSpace == TRUE)
  {
    *(*buffer)++ = ' ';
    (*remaining)--;
  }
  **buffer = '\0';

  return TRUE;
}

///
// read through an IMAP response, optionally processing untagged lines
static BOOL ReadIMAPResponse(struct Connection *conn, const char *tag, IMAPResponseHandler handler, void *data)
{
  char line[IMAP_RESPONSE_LINE_SIZE];
  size_t tagLength = strlen(tag);
  BOOL success = FALSE;
  BOOL handlerSuccess = TRUE;
  int read;

  while((read = ReceiveLineFromHost(conn, line, sizeof(line))) > 0)
  {
    size_t lineLength = strlen(line);

    if(lineLength > tagLength && strncmp(line, tag, tagLength) == 0 && line[tagLength] == ' ')
    {
      const char *status = line + tagLength + 1;
      size_t statusLength = strlen(status);

      success = statusLength >= 2 && strnicmp(status, "OK", 2) == 0 &&
                (status[2] == ' ' || status[2] == '\r' || status[2] == '\n' || status[2] == '\0');
      if(success == FALSE)
        W(DBF_NET, "IMAP command %s refused: '%.200s'", tag, status);
      break;
    }

    // an untagged BYE tells why the server is about to close the connection
    if(strnicmp(line, "* BYE", 5) == 0)
      W(DBF_NET, "IMAP server said: '%.200s'", line);

    if(handler != NULL && handler(line, data) == FALSE)
    {
      W(DBF_NET, "could not process reply to IMAP command %s: '%.200s'", tag, line);
      handlerSuccess = FALSE;
    }
  }

  // 'read' is only <= 0 if the tagged reply never arrived
  if(read <= 0)
    W(DBF_NET, "no reply to IMAP command %s, read %ld, connection error %ld", tag, (long)read, (long)conn->error);

  return success && handlerSuccess;
}

///
// read through untagged responses until the tagged command result arrives
static BOOL ReadTaggedResponse(struct Connection *conn, const char *tag)
{
  return ReadIMAPResponse(conn, tag, NULL, NULL);
}

///
// send a tagged IMAP command and read its response
static BOOL SendIMAPCommand(struct Connection *conn, int *commandNumber, const char *command,
                            const BOOL sensitive, IMAPResponseHandler handler, void *data)
{
  char line[SIZE_PATHFILE + 32];
  char tag[16];
  int length;
  int result;

  snprintf(tag, sizeof(tag), "A%03d", *commandNumber);
  (*commandNumber)++;

  length = snprintf(line, sizeof(line), "%s %s\r\n", tag, command);
  if(length < 0 || (size_t)length >= sizeof(line))
    return FALSE;

  result = sensitive == TRUE ? SendSensitiveLineToHost(conn, line) : SendLineToHost(conn, line);
  if(result <= 0)
    W(DBF_NET, "could not send IMAP command %s, connection error %ld", tag, (long)conn->error);
  else if(ReadIMAPResponse(conn, tag, handler, data) == TRUE)
    return TRUE;

  // name the command, but leave out its arguments
  W(DBF_NET, "IMAP command %s (%.*s) failed", tag, (int)strcspn(command, " \r\n"), command);
  return FALSE;
}

///
// establish an IMAP session and authenticate if the server did not PREAUTH
static struct Connection *ConnectToIMAPServer(struct MailServerNode *msn, int *commandNumber)
{
  struct Connection *conn = NULL;
  char line[SIZE_LINE];
  char command[SIZE_LINE];
  char tag[16];
  char *cursor;
  size_t remaining;
  size_t lineLength;
  int length;

  if(msn == NULL || isIMAPServer(msn) == FALSE || IsStrEmpty(msn->hostname))
    return NULL;

  if((conn = CreateConnection(TRUE)) == NULL)
    return NULL;

  if(ConnectToHost(conn, msn) != CONNECTERR_SUCCESS)
    goto failure;

  if(hasServerSSL(msn) == TRUE && MakeSecureConnection(conn) == FALSE)
    goto failure;

  if(ReceiveLineFromHost(conn, line, sizeof(line)) <= 0)
    goto failure;

  lineLength = strlen(line);
  if((lineLength < 5 || strnicmp(line, "* OK ", 5) != 0) &&
     (lineLength < 10 || strnicmp(line, "* PREAUTH ", 10) != 0))
    goto failure;

  if(hasServerTLS(msn) == TRUE)
  {
    if(SendIMAPCommand(conn, commandNumber, "STARTTLS", FALSE, NULL, NULL) == FALSE ||
       MakeSecureConnection(conn) == FALSE)
      goto failure;
  }

  if(lineLength < 10 || strnicmp(line, "* PREAUTH ", 10) != 0)
  {
    if(IsStrEmpty(msn->username) || IsStrEmpty(msn->password))
      goto failure;

    length = snprintf(command, sizeof(command), "A%03d LOGIN ", *commandNumber);
    if(length < 0 || (size_t)length >= sizeof(command))
      goto failure;

    cursor = command + length;
    remaining = sizeof(command) - (size_t)length;
    if(AppendQuotedString(&cursor, &remaining, msn->username, TRUE) == FALSE ||
       AppendQuotedString(&cursor, &remaining, msn->password, FALSE) == FALSE ||
       remaining < 3)
      goto failure;

    *cursor++ = '\r';
    *cursor++ = '\n';
    *cursor = '\0';

    snprintf(tag, sizeof(tag), "A%03d", *commandNumber);
    (*commandNumber)++;
    if(SendSensitiveLineToHost(conn, command) <= 0 || ReadTaggedResponse(conn, tag) == FALSE)
      goto failure;
  }

  return conn;

failure:
  DeleteConnection(conn);
  return NULL;
}

static BOOL ValidIMAPUploadRecord(const char *key, enum IMAPUploadPhase phase,
                                  unsigned long validity, unsigned long uid)
{
  const unsigned char *p;

  if(key == NULL || strlen(key) != 17 || key[12] != '.' || key[16] != ',' ||
     !isdigit((unsigned char)key[13]) ||
     (phase != IMAP_UPLOAD_PENDING && phase != IMAP_UPLOAD_UNCERTAIN &&
      phase != IMAP_UPLOAD_CONFIRMED && phase != IMAP_UPLOAD_CANCELLED &&
      phase != IMAP_UPLOAD_MOVE_UNCERTAIN) ||
     validity > 0xffffffffUL || uid > 0xffffffffUL ||
     ((validity == 0) != (uid == 0)) ||
     (phase == IMAP_UPLOAD_MOVE_UNCERTAIN && uid == 0) ||
     (phase != IMAP_UPLOAD_CONFIRMED && phase != IMAP_UPLOAD_MOVE_UNCERTAIN &&
      (validity != 0 || uid != 0)))
    return FALSE;
  for(p = (const unsigned char *)key; *p != '\0'; p++)
    if(*p < 0x20 || *p == 0x7f || *p == '/' || *p == ':' || *p == '\\')
      return FALSE;
  return TRUE;
}

void FreeIMAPUploadQueue(struct IMAPUploadQueue *queue)
{
  struct IMAPUploadRecord *record;
  if(queue == NULL)
    return;
  record = queue->records;
  while(record != NULL)
  {
    struct IMAPUploadRecord *next = record->next;
    free(record);
    record = next;
  }
  memset(queue, 0, sizeof(*queue));
}

BOOL SetIMAPUploadRecord(struct IMAPUploadQueue *queue, const char *filenameKey,
                         enum IMAPUploadPhase phase, unsigned long uidValidity, unsigned long uid)
{
  struct IMAPUploadRecord *record;

  if(queue == NULL || queue->kind != IMAP_UPLOAD_QUEUE_SENT ||
     phase == IMAP_UPLOAD_CANCELLED || phase == IMAP_UPLOAD_MOVE_UNCERTAIN ||
     ValidIMAPUploadRecord(filenameKey, phase, uidValidity, uid) == FALSE)
    return FALSE;
  for(record = queue->records; record != NULL; record = record->next)
    if(strcmp(record->filenameKey, filenameKey) == 0)
      break;
  if(record == NULL)
  {
    if((record = calloc(1, sizeof(*record))) == NULL)
      return FALSE;
    strlcpy(record->filenameKey, filenameKey, sizeof(record->filenameKey));
    record->next = queue->records;
    queue->records = record;
  }
  record->phase = phase;
  record->uidValidity = uidValidity;
  record->uid = uid;
  return TRUE;
}

static BOOL ValidIMAPDraftUploadDetails(const char *draftKey, unsigned long revision,
                                        unsigned long previousRevision,
                                        unsigned long previousUidValidity, unsigned long previousUid)
{
  return ValidIMAPUploadRecord(draftKey, IMAP_UPLOAD_CONFIRMED, previousUidValidity, previousUid) &&
         revision != 0 && (revision & ~0xffffffffUL) == 0 &&
         previousRevision < revision &&
         (previousRevision == 0 || previousUid == 0);
}

BOOL SetIMAPDraftUploadRecord(struct IMAPUploadQueue *queue, const char *snapshotKey,
                              const char *draftKey, unsigned long revision,
                              unsigned long previousRevision,
                              unsigned long previousUidValidity, unsigned long previousUid,
                              enum IMAPUploadPhase phase, unsigned long uidValidity,
                              unsigned long uid)
{
  struct IMAPUploadRecord *record;
  struct IMAPUploadRecord *existing = NULL;

  if(queue == NULL || queue->kind != IMAP_UPLOAD_QUEUE_DRAFT ||
     ValidIMAPUploadRecord(snapshotKey, phase, uidValidity, uid) == FALSE ||
     ValidIMAPDraftUploadDetails(draftKey, revision, previousRevision,
                                 previousUidValidity, previousUid) == FALSE)
    return FALSE;
  for(record = queue->records; record != NULL; record = record->next)
  {
    if(strcmp(record->filenameKey, snapshotKey) == 0)
      existing = record;
    else if(strcmp(record->draftKey, draftKey) == 0 && record->revision == revision)
      return FALSE;
  }
  if(existing != NULL)
  {
    if(strcmp(existing->draftKey, draftKey) != 0 || existing->revision != revision ||
       existing->previousRevision != previousRevision ||
       existing->previousUidValidity != previousUidValidity || existing->previousUid != previousUid ||
       (existing->phase == IMAP_UPLOAD_CONFIRMED &&
        ((phase != IMAP_UPLOAD_CONFIRMED && phase != IMAP_UPLOAD_MOVE_UNCERTAIN) ||
         existing->uidValidity != uidValidity || existing->uid != uid)) ||
       (existing->phase == IMAP_UPLOAD_UNCERTAIN &&
        (phase == IMAP_UPLOAD_PENDING || phase == IMAP_UPLOAD_CANCELLED ||
         phase == IMAP_UPLOAD_MOVE_UNCERTAIN)) ||
       (existing->phase == IMAP_UPLOAD_CANCELLED && phase != IMAP_UPLOAD_CANCELLED) ||
       (existing->phase == IMAP_UPLOAD_PENDING && phase == IMAP_UPLOAD_MOVE_UNCERTAIN) ||
       (existing->phase == IMAP_UPLOAD_MOVE_UNCERTAIN &&
        (phase != IMAP_UPLOAD_MOVE_UNCERTAIN ||
         existing->uidValidity != uidValidity || existing->uid != uid)))
      return FALSE;
  }
  else
  {
    if((existing = calloc(1, sizeof(*existing))) == NULL)
      return FALSE;
    strlcpy(existing->filenameKey, snapshotKey, sizeof(existing->filenameKey));
    strlcpy(existing->draftKey, draftKey, sizeof(existing->draftKey));
    existing->revision = revision;
    existing->previousRevision = previousRevision;
    existing->previousUidValidity = previousUidValidity;
    existing->previousUid = previousUid;
    existing->next = queue->records;
    queue->records = existing;
  }
  existing->phase = phase;
  existing->uidValidity = uidValidity;
  existing->uid = uid;
  return TRUE;
}

enum IMAPDraftUploadReadiness GetIMAPDraftUploadReadiness(const struct IMAPUploadQueue *queue,
    const char *snapshotKey, unsigned long selectedUidValidity, unsigned long *previousUid)
{
  const struct IMAPUploadRecord *record;
  const struct IMAPUploadRecord *predecessor = NULL;
  const struct IMAPUploadRecord *candidate;
  unsigned long validity, uid;

  if(previousUid == NULL)
    return IMAP_DRAFT_UPLOAD_INVALID;
  *previousUid = 0;
  if(queue == NULL || queue->kind != IMAP_UPLOAD_QUEUE_DRAFT || snapshotKey == NULL ||
     selectedUidValidity == 0 || (selectedUidValidity & ~0xffffffffUL) != 0)
    return IMAP_DRAFT_UPLOAD_INVALID;
  for(record = queue->records; record != NULL; record = record->next)
    if(strcmp(record->filenameKey, snapshotKey) == 0)
      break;
  if(record == NULL ||
     ValidIMAPUploadRecord(record->filenameKey, record->phase, record->uidValidity, record->uid) == FALSE ||
     ValidIMAPDraftUploadDetails(record->draftKey, record->revision, record->previousRevision,
                                 record->previousUidValidity, record->previousUid) == FALSE)
    return IMAP_DRAFT_UPLOAD_INVALID;
  if(record->phase == IMAP_UPLOAD_UNCERTAIN)
    return IMAP_DRAFT_UPLOAD_UNCERTAIN;
  if(record->phase == IMAP_UPLOAD_CONFIRMED)
    return IMAP_DRAFT_UPLOAD_ALREADY_CONFIRMED;
  if(record->phase == IMAP_UPLOAD_CANCELLED)
    return IMAP_DRAFT_UPLOAD_INVALID;
  if(record->phase == IMAP_UPLOAD_MOVE_UNCERTAIN)
    return IMAP_DRAFT_UPLOAD_INVALID;

  for(candidate = queue->records; candidate != NULL; candidate = candidate->next)
  {
    if(candidate == record || strcmp(candidate->draftKey, record->draftKey) != 0)
      continue;
    if(candidate->phase == IMAP_UPLOAD_MOVE_UNCERTAIN ||
       (candidate->phase == IMAP_UPLOAD_CANCELLED && candidate->previousUid != 0))
      return IMAP_DRAFT_UPLOAD_INVALID;
    if(candidate->phase == IMAP_UPLOAD_UNCERTAIN && candidate->revision < record->revision)
      return IMAP_DRAFT_UPLOAD_UNRESOLVED_PREDECESSOR;
    if(candidate->revision == record->revision)
      return IMAP_DRAFT_UPLOAD_INVALID;
    if(candidate->revision > record->revision && candidate->phase != IMAP_UPLOAD_PENDING)
      return IMAP_DRAFT_UPLOAD_INVALID;
    if(candidate->revision < record->revision &&
       (predecessor == NULL || candidate->revision > predecessor->revision))
      predecessor = candidate;
  }
  if(predecessor != NULL && predecessor->revision != record->previousRevision)
    return IMAP_DRAFT_UPLOAD_INVALID;

  validity = record->previousUidValidity;
  uid = record->previousUid;
  if(record->previousRevision != 0)
  {
    if(predecessor == NULL)
      return IMAP_DRAFT_UPLOAD_UNRESOLVED_PREDECESSOR;
    if(predecessor->phase == IMAP_UPLOAD_PENDING)
      return IMAP_DRAFT_UPLOAD_WAIT_PREDECESSOR;
    if(predecessor->phase == IMAP_UPLOAD_CANCELLED)
      return IMAP_DRAFT_UPLOAD_READY;
    if(predecessor->phase != IMAP_UPLOAD_CONFIRMED || predecessor->uid == 0 ||
       ValidIMAPUploadRecord(predecessor->filenameKey, predecessor->phase,
                             predecessor->uidValidity, predecessor->uid) == FALSE)
      return IMAP_DRAFT_UPLOAD_UNRESOLVED_PREDECESSOR;
    validity = predecessor->uidValidity;
    uid = predecessor->uid;
  }
  if(validity != 0 && validity != selectedUidValidity)
    return IMAP_DRAFT_UPLOAD_UIDVALIDITY_CHANGED;
  *previousUid = uid;
  return IMAP_DRAFT_UPLOAD_READY;
}

BOOL RemoveIMAPUploadRecord(struct IMAPUploadQueue *queue, const char *filenameKey)
{
  struct IMAPUploadRecord **link;
  if(queue == NULL || filenameKey == NULL)
    return FALSE;
  for(link = &queue->records; *link != NULL; link = &(*link)->next)
  {
    if(strcmp((*link)->filenameKey, filenameKey) == 0)
    {
      struct IMAPUploadRecord *record = *link;
      struct IMAPUploadRecord *dependent;

      if(queue->kind == IMAP_UPLOAD_QUEUE_DRAFT &&
         record->phase == IMAP_UPLOAD_MOVE_UNCERTAIN)
        return FALSE;
      if(queue->kind == IMAP_UPLOAD_QUEUE_DRAFT)
        for(dependent = queue->records; dependent != NULL; dependent = dependent->next)
          if(dependent != record && strcmp(dependent->draftKey, record->draftKey) == 0 &&
             dependent->previousRevision == record->revision)
            return FALSE;
      *link = record->next;
      free(record);
      return TRUE;
    }
  }
  return FALSE;
}

static struct IMAPUIDMapping *FindIMAPFilenameMapping(const struct IMAPSyncState *state,
                                                       const char *filenameKey)
{
  struct IMAPUIDMapping *mapping;

  for(mapping = state->uidMappings; mapping != NULL; mapping = mapping->next)
    if(strncmp(mapping->filenameKey, filenameKey, 17) == 0)
      return mapping;
  return NULL;
}

static void WriteIMAPUploadHex(FILE *fh, const char *value)
{
  const unsigned char *p;
  for(p = (const unsigned char *)value; *p != '\0'; p++)
    fprintf(fh, "%02X", (unsigned int)*p);
}

static BOOL ReadIMAPUploadHex(const char *encoded, char *value, size_t size)
{
  size_t length = strlen(encoded);
  size_t i;
  if((length & 1) != 0 || length / 2 >= size)
    return FALSE;
  for(i = 0; i < length; i += 2)
  {
    unsigned int high, low;
    unsigned char a = (unsigned char)encoded[i], b = (unsigned char)encoded[i + 1];
    if(!isxdigit(a) || !isxdigit(b))
      return FALSE;
    high = isdigit(a) ? a - '0' : toupper(a) - 'A' + 10;
    low = isdigit(b) ? b - '0' : toupper(b) - 'A' + 10;
    if((high | low) == 0)
      return FALSE;
    value[i / 2] = (char)((high << 4) | low);
  }
  value[length / 2] = '\0';
  return TRUE;
}

static BOOL ReadIMAPUploadLine(FILE *fh, char *line, size_t size)
{
  size_t length;
  if(fgets(line, size, fh) == NULL)
    return FALSE;
  length = strlen(line);
  if(length == 0 || line[length - 1] != '\n')
    return FALSE;
  line[--length] = '\0';
  if(length > 0 && line[length - 1] == '\r')
    line[length - 1] = '\0';
  return TRUE;
}

static BOOL ParseIMAPUploadNumber(const char **cursor, unsigned long *value)
{
  char *end;
  if(!isdigit((unsigned char)**cursor))
    return FALSE;
  errno = 0;
  *value = strtoul(*cursor, &end, 10);
  if(errno == ERANGE || *value > 0xffffffffUL)
    return FALSE;
  *cursor = end;
  return TRUE;
}

struct IMAPUploadJournal
{
  const char *filename;
  const char *backup;
  const char *temporary;
  const char *header;
};

static const struct IMAPUploadJournal *GetIMAPUploadJournal(enum IMAPUploadQueueKind kind)
{
  static const struct IMAPUploadJournal sent = {
    IMAP_UPLOAD_FILE, IMAP_UPLOAD_BACKUP, IMAP_UPLOAD_TEMP, "YAM-IMAP-UPLOAD 1"
  };
  static const struct IMAPUploadJournal draft = {
    IMAP_DRAFT_UPLOAD_FILE, IMAP_DRAFT_UPLOAD_BACKUP, IMAP_DRAFT_UPLOAD_TEMP,
    "YAM-IMAP-DRAFT-UPLOAD 2"
  };

  if(kind == IMAP_UPLOAD_QUEUE_SENT)
    return &sent;
  if(kind == IMAP_UPLOAD_QUEUE_DRAFT)
    return &draft;
  return NULL;
}

static BOOL RestoreIMAPUploadQueue(const struct Folder *folder,
                                   const struct IMAPUploadJournal *journal)
{
  char filename[SIZE_PATHFILE], backup[SIZE_PATHFILE];
  if(AddPath(filename, folder->Fullpath, journal->filename, sizeof(filename)) == NULL ||
     AddPath(backup, folder->Fullpath, journal->backup, sizeof(backup)) == NULL)
    return FALSE;
  if(FileExists(filename) == FALSE && FileExists(backup) == TRUE)
    return Rename(backup, filename) != DOSFALSE;
  return TRUE;
}

static BOOL IMAPUploadDestinationMatches(const struct Folder *folder,
                                         const struct MailServerNode *server, const char *mailbox)
{
  char key[SIZE_PATHFILE], name[SIZE_NAME];

  if(folder == NULL || server == NULL || mailbox == NULL || mailbox[0] == '\0')
    return FALSE;
  BuildIMAPFolderNames(server, "", key, sizeof(key), name, sizeof(name));
  return strcmp(folder->imapAccountKey, key) == 0 &&
         strcmp(folder->imapMailbox, mailbox) == 0;
}

static BOOL
IMAPLocalFileExists(const char *path, BOOL *exists);

BOOL HasIMAPDraftUploadData(const struct Folder *folder, BOOL *hasData)
{
  static const char *names[] = {
    IMAP_DRAFT_UPLOAD_FILE, IMAP_DRAFT_UPLOAD_BACKUP, IMAP_DRAFT_UPLOAD_TEMP,
    IMAP_DRAFT_SNAPSHOT_MARKER, IMAP_DRAFT_SNAPSHOT_INTENT, IMAP_DRAFT_SNAPSHOT_TEMP
  };
  char path[SIZE_PATHFILE];
  size_t i;
  BOOL exists;

  if(folder == NULL || hasData == NULL)
    return FALSE;
  *hasData = FALSE;
  for(i = 0; i < sizeof(names) / sizeof(names[0]); i++)
  {
    if(AddPath(path, folder->Fullpath, names[i], sizeof(path)) == NULL ||
       IMAPLocalFileExists(path, &exists) == FALSE)
      return FALSE;
    if(exists)
    {
      *hasData = TRUE;
      return TRUE;
    }
  }
  return TRUE;
}

// The caller must pass an empty queue and serialize access to the folder.
static BOOL LoadIMAPUploadQueueKind(const struct Folder *folder, const struct MailServerNode *server,
                                    const char *mailbox, struct IMAPUploadQueue *queue,
                                    enum IMAPUploadQueueKind kind, BOOL allowFreshDraft)
{
  const struct IMAPUploadJournal *journal = GetIMAPUploadJournal(kind);
  char filename[SIZE_PATHFILE];
  char line[2 * SIZE_PATHFILE + 128];
  char decoded[SIZE_PATHFILE];
  const char *cursor;
  unsigned long serverID;
  FILE *fh;
  BOOL valid = TRUE;

  if(queue == NULL || journal == NULL)
    return FALSE;
  memset(queue, 0, sizeof(*queue));
  if(IMAPUploadDestinationMatches(folder, server, mailbox) == FALSE ||
     server->hostname[0] == '\0')
    return FALSE;
  queue->kind = kind;
  queue->serverID = (unsigned int)server->id;
  if(strlcpy(queue->hostname, server->hostname, sizeof(queue->hostname)) >= sizeof(queue->hostname) ||
     strlcpy(queue->username, server->username, sizeof(queue->username)) >= sizeof(queue->username) ||
     strlcpy(queue->mailbox, mailbox, sizeof(queue->mailbox)) >= sizeof(queue->mailbox) ||
     RestoreIMAPUploadQueue(folder, journal) == FALSE)
    return FALSE;
  if(AddPath(filename, folder->Fullpath, journal->filename, sizeof(filename)) == NULL)
    return FALSE;
  if((fh = fopen(filename, "r")) == NULL)
  {
    char marker[SIZE_PATHFILE];
    BOOL markerExists;

    if(errno != ENOENT)
      return FALSE;
    if(kind == IMAP_UPLOAD_QUEUE_DRAFT)
    {
      if(AddPath(marker, folder->Fullpath, IMAP_DRAFT_SNAPSHOT_MARKER, sizeof(marker)) == NULL ||
         IMAPLocalFileExists(marker, &markerExists) == FALSE)
        return FALSE;
      if(markerExists && allowFreshDraft == FALSE)
      {
        W(DBF_NET, "IMAP draft snapshot marker exists without a recoverable journal in '%s'", folder->Fullpath);
        return FALSE;
      }
      if(markerExists)
        W(DBF_NET, "starting a new IMAP draft journal in '%s'; existing snapshots remain untracked", folder->Fullpath);
    }
    return TRUE;
  }

  if(ReadIMAPUploadLine(fh, line, sizeof(line)) == FALSE || strcmp(line, journal->header) != 0 ||
     ReadIMAPUploadLine(fh, line, sizeof(line)) == FALSE || strncmp(line, "ServerID=", 9) != 0)
    valid = FALSE;
  else
  {
    cursor = line + 9;
    if(ParseIMAPUploadNumber(&cursor, &serverID) == FALSE || *cursor != '\0' ||
       serverID != queue->serverID)
      valid = FALSE;
  }
  if(valid && (ReadIMAPUploadLine(fh, line, sizeof(line)) == FALSE ||
               strncmp(line, "Hostname=", 9) != 0 ||
               ReadIMAPUploadHex(line + 9, decoded, sizeof(decoded)) == FALSE ||
               strcmp(decoded, queue->hostname) != 0))
    valid = FALSE;
  if(valid && (ReadIMAPUploadLine(fh, line, sizeof(line)) == FALSE ||
               strncmp(line, "Username=", 9) != 0 ||
               ReadIMAPUploadHex(line + 9, decoded, sizeof(decoded)) == FALSE ||
               strcmp(decoded, queue->username) != 0))
    valid = FALSE;
  if(valid && (ReadIMAPUploadLine(fh, line, sizeof(line)) == FALSE ||
               strncmp(line, "Mailbox=", 8) != 0 ||
               ReadIMAPUploadHex(line + 8, decoded, sizeof(decoded)) == FALSE ||
               strcmp(decoded, queue->mailbox) != 0))
    valid = FALSE;

  while(valid && fgets(line, sizeof(line), fh) != NULL)
  {
    struct IMAPUploadRecord *record;
    char *separator;
    char key[18];
    char draftKey[18];
    enum IMAPUploadPhase phase;
    unsigned long validity, uid, revision = 0, previousRevision = 0, previousValidity = 0, previousUid = 0;
    size_t length = strlen(line);

    if(length == 0 || line[length - 1] != '\n' || strncmp(line, "File=", 5) != 0 ||
       (separator = strstr(line + 5, ",State=")) == NULL)
    {
      valid = FALSE;
      break;
    }
    line[--length] = '\0';
    if(length > 0 && line[length - 1] == '\r')
      line[length - 1] = '\0';
    *separator = '\0';
    if(ReadIMAPUploadHex(line + 5, key, sizeof(key)) == FALSE)
    {
      valid = FALSE;
      break;
    }
    cursor = separator + 7;
    if(*cursor == 'P') phase = IMAP_UPLOAD_PENDING;
    else if(*cursor == 'U') phase = IMAP_UPLOAD_UNCERTAIN;
    else if(*cursor == 'C') phase = IMAP_UPLOAD_CONFIRMED;
    else if(*cursor == 'X' && kind == IMAP_UPLOAD_QUEUE_DRAFT) phase = IMAP_UPLOAD_CANCELLED;
    else if(*cursor == 'M' && kind == IMAP_UPLOAD_QUEUE_DRAFT) phase = IMAP_UPLOAD_MOVE_UNCERTAIN;
    else { valid = FALSE; break; }
    cursor++;
    if(strncmp(cursor, ",UIDValidity=", 13) != 0)
    {
      valid = FALSE;
      break;
    }
    cursor += 13;
    if(ParseIMAPUploadNumber(&cursor, &validity) == FALSE ||
       strncmp(cursor, ",UID=", 5) != 0)
    {
      valid = FALSE;
      break;
    }
    cursor += 5;
    if(ParseIMAPUploadNumber(&cursor, &uid) == FALSE)
    {
      valid = FALSE;
      break;
    }
    if(kind == IMAP_UPLOAD_QUEUE_DRAFT)
    {
      char *draftEnd;

      if(strncmp(cursor, ",Draft=", 7) != 0 ||
         (draftEnd = strstr(cursor + 7, ",Revision=")) == NULL)
      {
        valid = FALSE;
        break;
      }
      *draftEnd = '\0';
      if(ReadIMAPUploadHex(cursor + 7, draftKey, sizeof(draftKey)) == FALSE)
      {
        valid = FALSE;
        break;
      }
      cursor = draftEnd + 10;
      if(ParseIMAPUploadNumber(&cursor, &revision) == FALSE ||
         strncmp(cursor, ",PreviousRevision=", 18) != 0)
      {
        valid = FALSE;
        break;
      }
      cursor += 18;
      if(ParseIMAPUploadNumber(&cursor, &previousRevision) == FALSE ||
         strncmp(cursor, ",PreviousUIDValidity=", 21) != 0)
      {
        valid = FALSE;
        break;
      }
      cursor += 21;
      if(ParseIMAPUploadNumber(&cursor, &previousValidity) == FALSE ||
         strncmp(cursor, ",PreviousUID=", 13) != 0)
      {
        valid = FALSE;
        break;
      }
      cursor += 13;
      if(ParseIMAPUploadNumber(&cursor, &previousUid) == FALSE)
      {
        valid = FALSE;
        break;
      }
    }
    if(*cursor != '\0')
    {
      valid = FALSE;
      break;
    }
    for(record = queue->records; record != NULL; record = record->next)
      if(strcmp(record->filenameKey, key) == 0)
        break;
    if(record != NULL ||
       (kind == IMAP_UPLOAD_QUEUE_SENT ?
        SetIMAPUploadRecord(queue, key, phase, validity, uid) :
        SetIMAPDraftUploadRecord(queue, key, draftKey, revision, previousRevision, previousValidity,
                                 previousUid, phase, validity, uid)) == FALSE)
      valid = FALSE;
  }
  if(ferror(fh) != 0)
    valid = FALSE;
  if(fclose(fh) != 0)
    valid = FALSE;
  if(valid == FALSE)
    FreeIMAPUploadQueue(queue);
  return valid;
}

BOOL LoadIMAPUploadQueue(const struct Folder *folder, const struct MailServerNode *server,
                         const char *mailbox, struct IMAPUploadQueue *queue)
{
  return LoadIMAPUploadQueueKind(folder, server, mailbox, queue, IMAP_UPLOAD_QUEUE_SENT, FALSE);
}

static BOOL RecoverIMAPDraftSnapshotIntent(const struct Folder *folder,
                                           const struct MailServerNode *server,
                                           const struct IMAPUploadQueue *queue)
{
  char intentPath[SIZE_PATHFILE], snapshotPath[SIZE_PATHFILE];
  char key[19];
  FILE *fh;
  BOOL valid;

  if(AddPath(intentPath, folder->Fullpath, IMAP_DRAFT_SNAPSHOT_INTENT, sizeof(intentPath)) == NULL)
    return FALSE;
  if((fh = fopen(intentPath, "rb")) == NULL)
    return errno == ENOENT;

  valid = fread(key, 1, 18, fh) == 18 && key[17] == '\n' &&
          fgetc(fh) == EOF && ferror(fh) == 0;
  if(fclose(fh) != 0)
    valid = FALSE;
  key[17] = '\0';
  if(valid == FALSE ||
     GetIMAPDraftSnapshotPath(folder, server, queue, key, snapshotPath, sizeof(snapshotPath)) == FALSE)
  {
    W(DBF_NET, "unresolved IMAP draft snapshot transaction in '%s'", folder->Fullpath);
    return FALSE;
  }
  if(DeleteFile(intentPath) == DOSFALSE)
  {
    W(DBF_NET, "could not clear IMAP draft snapshot transaction '%s'", intentPath);
    return FALSE;
  }
  return TRUE;
}

static BOOL LoadIMAPDraftUploadQueueForSnapshot(const struct Folder *folder,
                                                 const struct MailServerNode *server,
                                                 const char *mailbox, struct IMAPUploadQueue *queue,
                                                 BOOL allowFreshDraft)
{
  if(LoadIMAPUploadQueueKind(folder, server, mailbox, queue, IMAP_UPLOAD_QUEUE_DRAFT,
                             allowFreshDraft) == FALSE)
    return FALSE;
  if(RecoverIMAPDraftSnapshotIntent(folder, server, queue) == FALSE)
  {
    FreeIMAPUploadQueue(queue);
    return FALSE;
  }
  return TRUE;
}

BOOL LoadIMAPDraftUploadQueue(const struct Folder *folder, const struct MailServerNode *server,
                              const char *mailbox, struct IMAPUploadQueue *queue)
{
  return LoadIMAPDraftUploadQueueForSnapshot(folder, server, mailbox, queue, FALSE);
}

// Save the UNCERTAIN state before starting APPEND; never retry it blindly.
BOOL SaveIMAPUploadQueue(const struct Folder *folder, const struct MailServerNode *server,
                         const struct IMAPUploadQueue *queue)
{
  const struct IMAPUploadJournal *journal;
  char filename[SIZE_PATHFILE], temporary[SIZE_PATHFILE], backup[SIZE_PATHFILE];
  const struct IMAPUploadRecord *record;
  FILE *fh;
  BOOL success;

  if(queue == NULL || (journal = GetIMAPUploadJournal(queue->kind)) == NULL ||
     IMAPUploadDestinationMatches(folder, server, queue->mailbox) == FALSE ||
     queue->serverID != (unsigned int)server->id ||
     strcmp(queue->hostname, server->hostname) != 0 ||
     strcmp(queue->username, server->username) != 0 || queue->hostname[0] == '\0' ||
     queue->username[0] == '\0' || queue->mailbox[0] == '\0' ||
     RestoreIMAPUploadQueue(folder, journal) == FALSE)
    return FALSE;
  for(record = queue->records; record != NULL; record = record->next)
  {
    const struct IMAPUploadRecord *other;

    if(ValidIMAPUploadRecord(record->filenameKey, record->phase, record->uidValidity, record->uid) == FALSE ||
       (queue->kind == IMAP_UPLOAD_QUEUE_SENT &&
        (record->phase == IMAP_UPLOAD_CANCELLED || record->phase == IMAP_UPLOAD_MOVE_UNCERTAIN)) ||
       (queue->kind == IMAP_UPLOAD_QUEUE_DRAFT &&
        ValidIMAPDraftUploadDetails(record->draftKey, record->revision, record->previousRevision, record->previousUidValidity,
                                    record->previousUid) == FALSE))
      return FALSE;
    for(other = record->next; other != NULL; other = other->next)
      if(strcmp(record->filenameKey, other->filenameKey) == 0 ||
         (queue->kind == IMAP_UPLOAD_QUEUE_DRAFT &&
          strcmp(record->draftKey, other->draftKey) == 0 && record->revision == other->revision))
        return FALSE;
  }
  if(AddPath(filename, folder->Fullpath, journal->filename, sizeof(filename)) == NULL ||
     AddPath(temporary, folder->Fullpath, journal->temporary, sizeof(temporary)) == NULL ||
     AddPath(backup, folder->Fullpath, journal->backup, sizeof(backup)) == NULL)
    return FALSE;
  if((fh = fopen(temporary, "w")) == NULL)
    return FALSE;
  fprintf(fh, "%s\nServerID=%u\nHostname=", journal->header, queue->serverID);
  WriteIMAPUploadHex(fh, queue->hostname);
  fputs("\nUsername=", fh);
  WriteIMAPUploadHex(fh, queue->username);
  fputs("\nMailbox=", fh);
  WriteIMAPUploadHex(fh, queue->mailbox);
  fputc('\n', fh);
  for(record = queue->records; record != NULL; record = record->next)
  {
    fputs("File=", fh);
    WriteIMAPUploadHex(fh, record->filenameKey);
    fprintf(fh, ",State=%c,UIDValidity=%lu,UID=%lu",
            record->phase == IMAP_UPLOAD_PENDING ? 'P' :
            record->phase == IMAP_UPLOAD_UNCERTAIN ? 'U' :
            record->phase == IMAP_UPLOAD_CANCELLED ? 'X' :
            record->phase == IMAP_UPLOAD_MOVE_UNCERTAIN ? 'M' : 'C',
            record->uidValidity, record->uid);
    if(queue->kind == IMAP_UPLOAD_QUEUE_DRAFT)
    {
      fputs(",Draft=", fh);
      WriteIMAPUploadHex(fh, record->draftKey);
      fprintf(fh, ",Revision=%lu,PreviousRevision=%lu,PreviousUIDValidity=%lu,PreviousUID=%lu",
              record->revision, record->previousRevision, record->previousUidValidity, record->previousUid);
    }
    fputc('\n', fh);
  }
  success = ferror(fh) == 0;
  if(fclose(fh) != 0)
    success = FALSE;
  if(success)
  {
    if(FileExists(filename) &&
       ((FileExists(backup) && DeleteFile(backup) == DOSFALSE) ||
        Rename(filename, backup) == DOSFALSE))
      success = FALSE;
    if(success && Rename(temporary, filename) != DOSFALSE)
      return TRUE;
    RestoreIMAPUploadQueue(folder, journal);
  }
  remove(temporary);
  return FALSE;
}

enum IMAPDraftDiscardStatus InspectIMAPDraftDiscard(
    const struct IMAPUploadQueue *queue, const char *draftKey,
    const struct IMAPUploadRecord **candidate,
    const struct IMAPUploadRecord **latest)
{
  const struct IMAPUploadRecord *record;
  const struct IMAPUploadRecord *confirmed = NULL;
  const struct IMAPUploadRecord *newest = NULL;
  BOOL matched = FALSE;

  if(candidate != NULL)
    *candidate = NULL;
  if(latest != NULL)
    *latest = NULL;
  if(candidate == NULL || latest == NULL || candidate == latest)
    return IMAP_DRAFT_DISCARD_BLOCKED;
  if(queue == NULL || queue->kind != IMAP_UPLOAD_QUEUE_DRAFT ||
     ValidIMAPDraftUploadDetails(draftKey, 1, 0, 0, 0) == FALSE)
    return IMAP_DRAFT_DISCARD_BLOCKED;

  for(record = queue->records; record != NULL; record = record->next)
  {
    const struct IMAPUploadRecord *predecessor = NULL;
    const struct IMAPUploadRecord *other;

    if(strcmp(record->draftKey, draftKey) != 0)
      continue;
    matched = TRUE;
    if(newest == NULL || record->revision > newest->revision)
      newest = record;
    if(ValidIMAPUploadRecord(record->filenameKey, record->phase,
                             record->uidValidity, record->uid) == FALSE ||
       ValidIMAPDraftUploadDetails(record->draftKey, record->revision,
                                   record->previousRevision, record->previousUidValidity,
                                   record->previousUid) == FALSE ||
       record->previousUid != 0 || record->phase == IMAP_UPLOAD_PENDING ||
       record->phase == IMAP_UPLOAD_UNCERTAIN || record->phase == IMAP_UPLOAD_MOVE_UNCERTAIN)
      return IMAP_DRAFT_DISCARD_BLOCKED;

    for(other = queue->records; other != NULL; other = other->next)
    {
      if(other == record || strcmp(other->draftKey, draftKey) != 0)
        continue;
      if(other->revision == record->revision)
        return IMAP_DRAFT_DISCARD_BLOCKED;
      if(other->revision < record->revision &&
         (predecessor == NULL || other->revision > predecessor->revision))
        predecessor = other;
    }
    if((predecessor == NULL && record->previousRevision != 0) ||
       (predecessor != NULL && predecessor->revision != record->previousRevision))
      return IMAP_DRAFT_DISCARD_BLOCKED;

    if(record->phase == IMAP_UPLOAD_CONFIRMED)
    {
      if(record->uid == 0)
        return IMAP_DRAFT_DISCARD_BLOCKED;
      if(confirmed == NULL || record->revision < confirmed->revision)
        confirmed = record;
    }
  }
  if(matched == FALSE)
    return IMAP_DRAFT_DISCARD_NOT_FOUND;
  *latest = newest;
  if(confirmed == NULL)
    return IMAP_DRAFT_DISCARD_NO_REMOTE;
  *candidate = confirmed;
  return IMAP_DRAFT_DISCARD_CANDIDATE;
}

static BOOL IsUniqueConfirmedSentIMAPDraftSnapshot(
    const struct IMAPUploadQueue *queue, const char *draftKey,
    const char *snapshotKey, const struct IMAPUploadRecord *record)
{
  const struct IMAPUploadRecord *item;
  unsigned int matches = 0;

  if(queue == NULL || queue->kind != IMAP_UPLOAD_QUEUE_DRAFT ||
     draftKey == NULL || snapshotKey == NULL || record == NULL ||
     ValidIMAPDraftUploadDetails(draftKey, 1, 0, 0, 0) == FALSE ||
     ValidIMAPUploadRecord(record->filenameKey, record->phase,
                           record->uidValidity, record->uid) == FALSE ||
     ValidIMAPDraftUploadDetails(record->draftKey, record->revision,
                                 record->previousRevision, record->previousUidValidity,
                                 record->previousUid) == FALSE ||
     strcmp(record->draftKey, draftKey) != 0 ||
     strcmp(record->filenameKey, snapshotKey) != 0 ||
     record->phase != IMAP_UPLOAD_CONFIRMED || record->uid == 0 ||
     record->uidValidity == 0)
    return FALSE;

  for(item = queue->records; item != NULL; item = item->next)
  {
    if(strcmp(item->filenameKey, snapshotKey) == 0)
      matches++;
    if(item != record && strcmp(item->draftKey, draftKey) == 0 &&
       item->revision == record->revision)
      return FALSE;
  }
  return matches == 1;
}

static BOOL CleanCancelledIMAPDraftSnapshots(const struct Folder *folder,
                                             const struct IMAPUploadQueue *queue,
                                             const char *draftKey)
{
  const struct IMAPUploadRecord *record;
  const struct IMAPUploadRecord *candidate, *latest;
  char backup[SIZE_PATHFILE], name[sizeof(IMAP_DRAFT_SNAPSHOT_PREFIX) + 17];
  char path[SIZE_PATHFILE];
  BOOL exists, haveSnapshots = FALSE;

  if(InspectIMAPDraftDiscard(queue, draftKey, &candidate, &latest) !=
     IMAP_DRAFT_DISCARD_NO_REMOTE)
    return TRUE;

  for(record = queue->records; record != NULL; record = record->next)
    if(strcmp(record->draftKey, draftKey) == 0)
    {
      snprintf(name, sizeof(name), "%s%s", IMAP_DRAFT_SNAPSHOT_PREFIX, record->filenameKey);
      if(IsIMAPDraftSnapshotName(name) == FALSE ||
         AddPath(path, folder->Fullpath, name, sizeof(path)) == NULL ||
         IMAPLocalFileExists(path, &exists) == FALSE)
        return FALSE;
      if(exists)
        haveSnapshots = TRUE;
    }

  if(haveSnapshots == FALSE)
    return TRUE;
  // An older journal must not revive records whose snapshots are removed.
  if(AddPath(backup, folder->Fullpath, IMAP_DRAFT_UPLOAD_BACKUP, sizeof(backup)) == NULL ||
     IMAPLocalFileExists(backup, &exists) == FALSE ||
     (exists && DeleteFile(backup) == DOSFALSE))
    return FALSE;

  for(record = queue->records; record != NULL; record = record->next)
    if(strcmp(record->draftKey, draftKey) == 0)
    {
      snprintf(name, sizeof(name), "%s%s", IMAP_DRAFT_SNAPSHOT_PREFIX, record->filenameKey);
      if(AddPath(path, folder->Fullpath, name, sizeof(path)) == NULL ||
         IMAPLocalFileExists(path, &exists) == FALSE ||
         (exists && DeleteFile(path) == DOSFALSE))
        return FALSE;
    }
  return TRUE;
}

static BOOL CleanAllCancelledIMAPDraftSnapshots(const struct Folder *folder,
                                                const struct IMAPUploadQueue *queue)
{
  const struct IMAPUploadRecord *record;
  BOOL success = TRUE;

  for(record = queue->records; record != NULL; record = record->next)
  {
    const struct IMAPUploadRecord *other;

    if(record->phase != IMAP_UPLOAD_CANCELLED)
      continue;
    for(other = queue->records; other != NULL; other = other->next)
      if(strcmp(other->draftKey, record->draftKey) == 0 &&
         other->revision > record->revision)
        break;
    if(other == NULL &&
       CleanCancelledIMAPDraftSnapshots(folder, queue, record->draftKey) == FALSE)
      success = FALSE;
  }
  return success;
}

// Forget cancelled drafts which have neither a server copy nor a snapshot left.
static BOOL PruneCancelledIMAPDraftRecords(const struct Folder *folder,
                                           const struct MailServerNode *server,
                                           struct IMAPUploadQueue *queue)
{
  struct IMAPUploadRecord **link = &queue->records;
  BOOL changed = FALSE;

  while(*link != NULL)
  {
    const struct IMAPUploadRecord *candidate, *latest, *record;
    char draftKey[18];
    BOOL removable;

    strlcpy(draftKey, (*link)->draftKey, sizeof(draftKey));
    removable = (*link)->phase == IMAP_UPLOAD_CANCELLED &&
      InspectIMAPDraftDiscard(queue, draftKey, &candidate, &latest) == IMAP_DRAFT_DISCARD_NO_REMOTE;

    for(record = queue->records; removable && record != NULL; record = record->next)
      if(strcmp(record->draftKey, draftKey) == 0)
      {
        char name[sizeof(IMAP_DRAFT_SNAPSHOT_PREFIX) + 17], path[SIZE_PATHFILE];
        BOOL exists;

        snprintf(name, sizeof(name), "%s%s", IMAP_DRAFT_SNAPSHOT_PREFIX, record->filenameKey);
        removable = AddPath(path, folder->Fullpath, name, sizeof(path)) != NULL &&
                    IMAPLocalFileExists(path, &exists) == TRUE && exists == FALSE;
      }

    if(removable)
    {
      struct IMAPUploadRecord **match = link;
      // earlier records of this draft would have been removed already
      while(*match != NULL)
      {
        struct IMAPUploadRecord *entry = *match;
        if(strcmp(entry->draftKey, draftKey) == 0)
        {
          *match = entry->next;
          free(entry);
        }
        else
          match = &entry->next;
      }
      changed = TRUE;
    }
    else
      link = &(*link)->next;
  }

  return changed == FALSE || SaveIMAPUploadQueue(folder, server, queue);
}

enum LocalDraftDiscardResult PrepareLocalDraftDiscard(
    const struct Mail *draftMail, struct IMAPDraftDiscardTarget *target)
{
  struct FolderNode *node;
  char draftKey[18];
  BOOL safe = TRUE;
  BOOL remote = FALSE;
  int pass;

  if(draftMail == NULL || target == NULL || strlen(draftMail->MailFile) < 17)
    return LOCAL_DRAFT_DISCARD_ERROR;
  strlcpy(draftKey, draftMail->MailFile, sizeof(draftKey));
  memset(target, 0, sizeof(*target));

  LockFolderListShared(G->folders);
  for(pass = 0; pass < 2 && safe == TRUE; pass++)
  {
    ForEachFolderNode(G->folders, node)
    {
      struct Folder *folder = node->folder;
      struct MailServerNode *server;
      struct MailServerNode *matched = NULL;
      BOOL hasData;

      if(folder == NULL || isGroupFolder(folder) || folder->imapAccountKey[0] == '\0')
        continue;
      if(HasIMAPDraftUploadData(folder, &hasData) == FALSE)
      {
        safe = FALSE;
        continue;
      }
      if(hasData == FALSE)
        continue;
      IterateList(&C->imapServerList, struct MailServerNode *, server)
      {
        char accountKey[SIZE_PATHFILE], name[SIZE_NAME];

        BuildIMAPFolderNames(server, "", accountKey, sizeof(accountKey), name, sizeof(name));
        if(strcmp(accountKey, folder->imapAccountKey) == 0)
        {
          matched = server;
          break;
        }
      }
      if(matched == NULL || folder->imapMailbox[0] == '\0')
      {
        safe = FALSE;
        continue;
      }
      if(pass == 0)
      {
        struct IMAPUploadQueue queue;
        struct IMAPUploadRecord *record;
        BOOL confirmed = FALSE;

        if(folder->imapEditing || IsIMAPFolderSyncing(folder) ||
           LoadIMAPDraftUploadQueue(folder, matched, folder->imapMailbox, &queue) == FALSE)
        {
          safe = FALSE;
          continue;
        }
        for(record = queue.records; record != NULL; record = record->next)
          if(strcmp(record->draftKey, draftKey) == 0)
          {
            if((record->phase != IMAP_UPLOAD_PENDING && record->phase != IMAP_UPLOAD_CANCELLED &&
                record->phase != IMAP_UPLOAD_CONFIRMED) ||
               record->previousUid != 0 ||
               (record->phase == IMAP_UPLOAD_CONFIRMED && record->uid == 0))
              safe = FALSE;
            if(record->phase == IMAP_UPLOAD_CONFIRMED)
              confirmed = TRUE;
          }
        FreeIMAPUploadQueue(&queue);
        if(confirmed)
        {
          struct Folder *trashFolder = ResolveIMAPTrashFolder(matched);

          if(folder->imapIconType != FT_DRAFTS || trashFolder == NULL || trashFolder == folder ||
             isServerActive(matched) == FALSE)
            safe = FALSE;
          else if(remote == FALSE)
          {
            target->folderID = folder->ID;
            target->trashFolderID = trashFolder->ID;
            strlcpy(target->mailbox, folder->imapMailbox, sizeof(target->mailbox));
            strlcpy(target->trashMailbox, trashFolder->imapMailbox, sizeof(target->trashMailbox));
            strlcpy(target->accountKey, folder->imapAccountKey, sizeof(target->accountKey));
            remote = TRUE;
          }
        }
      }
      else
      {
        struct IMAPUploadQueue queue;
        const struct IMAPUploadRecord *candidate, *latest;
        enum IMAPDraftCancellationResult result;

        result = CancelPendingIMAPDraftUploads(folder, matched, folder->imapMailbox, draftKey);
        if(result == IMAP_DRAFT_CANCEL_ERROR ||
           LoadIMAPDraftUploadQueue(folder, matched, folder->imapMailbox, &queue) == FALSE)
        {
          safe = FALSE;
          continue;
        }
        if(InspectIMAPDraftDiscard(&queue, draftKey, &candidate, &latest) ==
           IMAP_DRAFT_DISCARD_BLOCKED)
          safe = FALSE;
        FreeIMAPUploadQueue(&queue);
      }
    }
  }
  UnlockFolderList(G->folders);
  return safe == FALSE ? LOCAL_DRAFT_DISCARD_ERROR :
         remote ? LOCAL_DRAFT_DISCARD_REMOTE : LOCAL_DRAFT_DISCARD_READY;
}

static BOOL SaveUncertainIMAPDraftMove(const struct Folder *folder,
                                       const struct MailServerNode *server,
                                       struct IMAPUploadQueue *queue,
                                       struct IMAPUploadRecord *record,
                                       const struct IMAPSyncRequest *request)
{
  char backup[SIZE_PATHFILE];
  char marker[SIZE_PATHFILE];
  const struct IMAPUploadRecord *candidate;
  const struct IMAPUploadRecord *latest;
  enum IMAPDraftDiscardStatus inspection;
  BOOL validRecord;
  BOOL exists;

  if(folder == NULL || server == NULL || queue == NULL ||
     queue->kind != IMAP_UPLOAD_QUEUE_DRAFT || record == NULL ||
     record->phase != IMAP_UPLOAD_CONFIRMED || record->uid == 0 ||
     record->uidValidity == 0)
    return FALSE;
  inspection = InspectIMAPDraftDiscard(queue, record->draftKey, &candidate, &latest);
  validRecord = request != NULL && request->sentDraftCleanup == TRUE ?
      IsUniqueConfirmedSentIMAPDraftSnapshot(queue, record->draftKey,
                                             request->draftSnapshotKey, record) :
      inspection == IMAP_DRAFT_DISCARD_CANDIDATE && candidate == record;
  if(validRecord == FALSE)
    return FALSE;
  if(AddPath(marker, folder->Fullpath, IMAP_DRAFT_SNAPSHOT_MARKER, sizeof(marker)) == NULL ||
     IMAPLocalFileExists(marker, &exists) == FALSE || exists == FALSE)
  {
    W(DBF_NET, "cannot record an IMAP draft move without its snapshot marker");
    return FALSE;
  }
  record->phase = IMAP_UPLOAD_MOVE_UNCERTAIN;
  if(SaveIMAPUploadQueue(folder, server, queue) == FALSE)
  {
    W(DBF_NET, "could not save the uncertain IMAP draft move");
    return FALSE;
  }
  // An older backup must not resurrect the confirmed state after a move attempt.
  if(AddPath(backup, folder->Fullpath, IMAP_DRAFT_UPLOAD_BACKUP, sizeof(backup)) == NULL ||
     IMAPLocalFileExists(backup, &exists) == FALSE ||
     (exists && DeleteFile(backup) == DOSFALSE))
  {
    W(DBF_NET, "could not remove the previous IMAP draft upload journal backup");
    return FALSE;
  }
  return TRUE;
}

static BOOL FinishIMAPDraftMove(const struct Folder *folder,
                                const struct MailServerNode *server,
                                struct IMAPUploadQueue *queue,
                                struct IMAPUploadRecord *record,
                                struct IMAPSyncRequest *request);

static BOOL RemoveSentLocalDraft(const struct Folder *folder,
                                const struct MailServerNode *server,
                                const struct IMAPUploadQueue *queue,
                                const struct IMAPUploadRecord *record,
                                struct IMAPSyncRequest *request)
{
  struct Folder *localFolder;
  struct MailNode *node;
  struct Mail *mail = NULL;
  struct WriteMailData *wmData;
  char path[SIZE_PATHFILE];
  BOOL exists, editing = FALSE;
  unsigned int matches = 0;

  if(record == NULL ||
     (localFolder = FO_GetFolderByType(FT_DRAFTS, NULL)) == NULL ||
     localFolder == folder || MA_GetIndex(localFolder) == FALSE ||
     IMAPLocalDraftMatchesSnapshot(folder, server, queue, record) == FALSE)
    return TRUE;

  LockMailListShared(localFolder->messages);
  ForEachMailNode(localFolder->messages, node)
    if(strncmp(node->mail->MailFile, record->draftKey, 17) == 0)
    {
      mail = node->mail;
      matches++;
    }
  if(matches == 1 && mail->Folder == localFolder)
    ReferenceMail(mail);
  else
    mail = NULL;
  UnlockMailList(localFolder->messages);
  if(mail == NULL)
    return TRUE;

  IterateList(&G->writeMailDataList, struct WriteMailData *, wmData)
    if(wmData->draftMail == mail && wmData->window != NULL)
    {
      editing = TRUE;
      break;
    }
  if(editing == TRUE)
  {
    DereferenceMail(mail);
    return TRUE;
  }

  GetMailFile(path, sizeof(path), localFolder, mail);
  if(request->lock == NULL)
  {
    DereferenceMail(mail);
    return FALSE;
  }
  request->lock->uploadKey[0] = '\0';
  if(IsIMAPMailUploadInProgress(mail) == TRUE || IsIMAPMailMoveInProgress(mail) == TRUE)
  {
    strlcpy(request->lock->uploadKey, record->draftKey, sizeof(request->lock->uploadKey));
    DereferenceMail(mail);
    return TRUE;
  }
  if(DeleteFile(path) == DOSFALSE &&
     (IMAPLocalFileExists(path, &exists) == FALSE || exists == TRUE))
  {
    strlcpy(request->lock->uploadKey, record->draftKey, sizeof(request->lock->uploadKey));
    DereferenceMail(mail);
    return FALSE;
  }

  MA_DeleteSingle(mail, DELF_AT_ONCE);
  strlcpy(request->lock->uploadKey, record->draftKey, sizeof(request->lock->uploadKey));
  editing = MailExists(mail, localFolder) == TRUE;
  DereferenceMail(mail);
  return editing == FALSE;
}

static BOOL FinishIMAPDraftMove(const struct Folder *folder,
                                const struct MailServerNode *server,
                                struct IMAPUploadQueue *queue,
                                struct IMAPUploadRecord *record,
                                struct IMAPSyncRequest *request)
{
  unsigned long uid, validity;

  if(folder == NULL || server == NULL || queue == NULL ||
     queue->kind != IMAP_UPLOAD_QUEUE_DRAFT || record == NULL ||
     record->phase != IMAP_UPLOAD_MOVE_UNCERTAIN || record->uid == 0 ||
     record->uidValidity == 0)
    return FALSE;
  uid = record->uid;
  validity = record->uidValidity;
  record->phase = IMAP_UPLOAD_CANCELLED;
  record->uid = 0;
  record->uidValidity = 0;
  if(SaveIMAPUploadQueue(folder, server, queue) == FALSE)
  {
    record->phase = IMAP_UPLOAD_MOVE_UNCERTAIN;
    record->uid = uid;
    record->uidValidity = validity;
    W(DBF_NET, "could not save the confirmed IMAP draft move");
    return FALSE;
  }
  if(request != NULL && request->sentDraftCleanup == TRUE &&
     RemoveSentLocalDraft(folder, server, queue, record, request) == FALSE)
  {
    W(DBF_NET, "could not remove the unchanged local draft after its server copy was moved");
    return FALSE;
  }
  if(CleanCancelledIMAPDraftSnapshots(folder, queue, record->draftKey) == FALSE)
    W(DBF_NET, "could not clean up cancelled IMAP draft snapshots");
  return TRUE;
}

enum IMAPDraftCancellationResult CancelPendingIMAPDraftUploads(
    const struct Folder *folder, const struct MailServerNode *server,
    const char *mailbox, const char *draftKey)
{
  struct IMAPUploadQueue queue;
  struct IMAPUploadRecord *record;
  const struct IMAPUploadRecord *candidate;
  const struct IMAPUploadRecord *latest;
  enum IMAPDraftDiscardStatus inspection;
  char backup[SIZE_PATHFILE];
  BOOL changed = FALSE;
  BOOL cancelled = FALSE;
  BOOL backupExists;
  BOOL result = FALSE;

  if(IsMainThread() == FALSE || folder == NULL || folder->imapEditing ||
     IsIMAPFolderSyncing(folder) ||
     ValidIMAPDraftUploadDetails(draftKey, 1, 0, 0, 0) == FALSE ||
     LoadIMAPDraftUploadQueue(folder, server, mailbox, &queue) == FALSE)
    return IMAP_DRAFT_CANCEL_ERROR;

  for(record = queue.records; record != NULL; record = record->next)
    if(strcmp(record->draftKey, draftKey) == 0)
    {
      if(record->phase == IMAP_UPLOAD_PENDING)
      {
        record->phase = IMAP_UPLOAD_CANCELLED;
        changed = TRUE;
      }
      if(record->phase == IMAP_UPLOAD_CANCELLED)
        cancelled = TRUE;
    }

  inspection = InspectIMAPDraftDiscard(&queue, draftKey, &candidate, &latest);
  result = changed == FALSE || SaveIMAPUploadQueue(folder, server, &queue);
  if(result && cancelled)
  {
    // A previous backup must not resurrect pending records after a successful discard.
    if(AddPath(backup, folder->Fullpath, IMAP_DRAFT_UPLOAD_BACKUP, sizeof(backup)) == NULL ||
       IMAPLocalFileExists(backup, &backupExists) == FALSE ||
       (backupExists && DeleteFile(backup) == DOSFALSE))
    {
      W(DBF_NET, "could not remove the previous IMAP draft upload journal backup");
      result = FALSE;
    }
  }
  if(result && inspection == IMAP_DRAFT_DISCARD_NO_REMOTE &&
     CleanCancelledIMAPDraftSnapshots(folder, &queue, draftKey) == FALSE)
    W(DBF_NET, "could not clean up cancelled IMAP draft snapshots");
  FreeIMAPUploadQueue(&queue);
  if(result == FALSE)
    return IMAP_DRAFT_CANCEL_ERROR;
  if(inspection == IMAP_DRAFT_DISCARD_NOT_FOUND)
    return IMAP_DRAFT_CANCEL_NOT_FOUND;
  return inspection == IMAP_DRAFT_DISCARD_NO_REMOTE ?
         IMAP_DRAFT_CANCEL_NO_KNOWN_REMOTE : IMAP_DRAFT_CANCEL_REMOTE_REMAINS;
}

BOOL IsIMAPDraftSnapshotName(const char *filename)
{
  size_t i;
  const size_t prefixLength = sizeof(IMAP_DRAFT_SNAPSHOT_PREFIX) - 1;

  if(filename == NULL || strlen(filename) != prefixLength + 17 ||
     strncmp(filename, IMAP_DRAFT_SNAPSHOT_PREFIX, prefixLength) != 0)
    return FALSE;
  filename += prefixLength;
  for(i = 0; i < 12; i++)
    if(!isdigit((unsigned char)filename[i]) &&
       (filename[i] < 'a' || filename[i] > 'f'))
      return FALSE;
  return filename[12] == '.' && isdigit((unsigned char)filename[13]) &&
         isdigit((unsigned char)filename[14]) && isdigit((unsigned char)filename[15]) &&
         filename[16] == ',';
}

BOOL QueueIMAPDraftSnapshot(const struct Folder *folder, const struct MailServerNode *server,
                            const char *mailbox, const char *draftKey,
                            unsigned long previousUidValidity, unsigned long previousUid,
                            FILE *source, char snapshotKey[18])
{
  struct IMAPUploadQueue queue;
  struct IMAPUploadRecord *record;
  char temporary[SIZE_PATHFILE], marker[SIZE_PATHFILE], intent[SIZE_PATHFILE], path[SIZE_PATHFILE];
  char name[sizeof(IMAP_DRAFT_SNAPSHOT_PREFIX) + 17];
  char key[18];
  char buffer[4096];
  unsigned long revision = 0;
  unsigned long id;
  unsigned int attempt;
  size_t count;
  FILE *destination = NULL;
  BOOL copied = FALSE;
  BOOL writeError = FALSE;
  BOOL markerCreated = FALSE;
  BOOL intentCreated = FALSE;
  BOOL snapshotInstalled = FALSE;
  BOOL exists;
  BOOL existingRecords;
  BOOL success = FALSE;

  if(snapshotKey == NULL)
    return FALSE;
  snapshotKey[0] = '\0';
  if(IsMainThread() == FALSE)
  {
    W(DBF_NET, "IMAP draft snapshots must be queued on the main thread");
    return FALSE;
  }
  if(folder == NULL || source == NULL ||
     ValidIMAPDraftUploadDetails(draftKey, 1, 0, previousUidValidity, previousUid) == FALSE ||
     IMAPUploadDestinationMatches(folder, server, mailbox) == FALSE)
    return FALSE;
  if(folder->imapEditing || IsIMAPFolderSyncing(folder))
  {
    W(DBF_NET, "cannot queue an IMAP draft while its destination folder is in use");
    return FALSE;
  }
  if(LoadIMAPDraftUploadQueueForSnapshot(folder, server, mailbox, &queue, TRUE) == FALSE)
    return FALSE;

  existingRecords = queue.records != NULL;
  for(record = queue.records; record != NULL; record = record->next)
    if(strcmp(record->draftKey, draftKey) == 0)
    {
      if(record->phase == IMAP_UPLOAD_UNCERTAIN || record->phase == IMAP_UPLOAD_MOVE_UNCERTAIN ||
         (record->phase == IMAP_UPLOAD_CANCELLED && record->previousUid != 0))
      {
        W(DBF_NET, "cannot queue an IMAP draft with an unresolved predecessor or move");
        goto out;
      }
      if(record->revision > revision)
        revision = record->revision;
    }

  if(revision == 0xffffffffUL || (revision != 0 && previousUid != 0) ||
     AddPath(temporary, folder->Fullpath, IMAP_DRAFT_SNAPSHOT_TEMP, sizeof(temporary)) == NULL ||
     AddPath(marker, folder->Fullpath, IMAP_DRAFT_SNAPSHOT_MARKER, sizeof(marker)) == NULL ||
     AddPath(intent, folder->Fullpath, IMAP_DRAFT_SNAPSHOT_INTENT, sizeof(intent)) == NULL)
    goto out;
  if(IMAPLocalFileExists(temporary, &exists) == FALSE || exists == TRUE)
  {
    W(DBF_NET, "cannot overwrite an existing IMAP draft snapshot temporary file");
    goto out;
  }

  id = (unsigned long)GetUniqueID() & 0xffffffffUL;
  for(attempt = 1; attempt <= 999; attempt++)
  {
    snprintf(key, sizeof(key), "%08lx%04x.%03u,", id, (unsigned int)(id & 0xffffUL), attempt);
    snprintf(name, sizeof(name), "%s%s", IMAP_DRAFT_SNAPSHOT_PREFIX, key);
    if(AddPath(path, folder->Fullpath, name, sizeof(path)) == NULL)
      goto out;
    for(record = queue.records; record != NULL; record = record->next)
      if(strcmp(record->filenameKey, key) == 0)
        break;
    if(IMAPLocalFileExists(path, &exists) == FALSE)
      goto out;
    if(record == NULL && exists == FALSE)
      break;
  }
  if(attempt > 999 ||
     SetIMAPDraftUploadRecord(&queue, key, draftKey, revision + 1, revision,
                              previousUidValidity, previousUid, IMAP_UPLOAD_PENDING, 0, 0) == FALSE ||
     ferror(source) != 0 || fseek(source, 0, SEEK_SET) != 0)
    goto out;

  if(IMAPLocalFileExists(marker, &exists) == FALSE)
    goto out;
  markerCreated = exists == FALSE;
  if((destination = fopen(marker, "ab")) == NULL)
  {
    markerCreated = FALSE;
    goto out;
  }
  if(fclose(destination) != 0)
  {
    destination = NULL;
    goto out;
  }
  destination = NULL;

  if((destination = fopen(intent, "wb")) == NULL)
    goto out;
  intentCreated = TRUE;
  writeError = fwrite(key, 1, 17, destination) != 17 || fputc('\n', destination) == EOF;
  if(fclose(destination) != 0)
    writeError = TRUE;
  destination = NULL;
  if(writeError)
    goto out;

  if((destination = fopen(temporary, "wb")) == NULL)
    goto out;
  while((count = fread(buffer, 1, sizeof(buffer), source)) > 0)
    if(fwrite(buffer, 1, count, destination) != count)
    {
      writeError = TRUE;
      break;
    }
  copied = writeError == FALSE && feof(source) != 0 &&
           ferror(source) == 0 && ferror(destination) == 0;
  if(fclose(destination) != 0)
    copied = FALSE;
  destination = NULL;
  if(copied == FALSE || Rename(temporary, path) == DOSFALSE)
  {
    if(DeleteFile(temporary) == DOSFALSE && FileExists(temporary))
      W(DBF_NET, "could not remove incomplete IMAP draft snapshot '%s'", temporary);
    goto out;
  }
  snapshotInstalled = TRUE;
  if(SaveIMAPUploadQueue(folder, server, &queue) == FALSE)
  {
    W(DBF_NET, "could not journal IMAP draft snapshot '%s'", path);
    goto out;
  }
  strlcpy(snapshotKey, key, 18);
  success = TRUE;
  if(DeleteFile(intent) == DOSFALSE)
    W(DBF_NET, "could not clear IMAP draft snapshot transaction '%s'", intent);
  else
    intentCreated = FALSE;

out:
  if(destination != NULL)
    fclose(destination);
  if(intentCreated && snapshotInstalled == FALSE &&
     IMAPLocalFileExists(temporary, &exists) == TRUE && exists == FALSE)
  {
    if(DeleteFile(intent) == DOSFALSE)
      W(DBF_NET, "could not clear incomplete IMAP draft transaction '%s'", intent);
    else
      intentCreated = FALSE;
  }
  if(markerCreated && existingRecords == FALSE && snapshotInstalled == FALSE && intentCreated == FALSE &&
     IMAPLocalFileExists(temporary, &exists) == TRUE && exists == FALSE &&
     DeleteFile(marker) == DOSFALSE)
    W(DBF_NET, "could not remove IMAP draft snapshot marker '%s'", marker);
  FreeIMAPUploadQueue(&queue);
  return success;
}

BOOL GetIMAPDraftSnapshotPath(const struct Folder *folder, const struct MailServerNode *server,
                              const struct IMAPUploadQueue *queue, const char *snapshotKey,
                              char *path, size_t pathSize)
{
  const struct IMAPUploadRecord *record;
  char name[sizeof(IMAP_DRAFT_SNAPSHOT_PREFIX) + 17];
  int length;

  if(path == NULL || pathSize == 0)
    return FALSE;
  path[0] = '\0';
  if(queue == NULL || queue->kind != IMAP_UPLOAD_QUEUE_DRAFT || snapshotKey == NULL ||
     IMAPUploadDestinationMatches(folder, server, queue->mailbox) == FALSE ||
     queue->serverID != (unsigned int)server->id ||
     strcmp(queue->hostname, server->hostname) != 0 ||
     strcmp(queue->username, server->username) != 0)
    return FALSE;
  length = snprintf(name, sizeof(name), "%s%s", IMAP_DRAFT_SNAPSHOT_PREFIX, snapshotKey);
  if(length < 0 || (size_t)length >= sizeof(name) || IsIMAPDraftSnapshotName(name) == FALSE)
    return FALSE;
  for(record = queue->records; record != NULL; record = record->next)
    if(strcmp(record->filenameKey, snapshotKey) == 0)
      break;
  if(record == NULL || AddPath(path, folder->Fullpath, name, pathSize) == NULL ||
     FileExists(path) == FALSE)
  {
    path[0] = '\0';
    return FALSE;
  }
  return TRUE;
}

static BOOL PruneMappedIMAPUploads(struct IMAPSyncRequest *request,
                                   struct IMAPUploadQueue *queue)
{
  struct IMAPUploadRecord *record;
  BOOL changed = FALSE;

  if(request->state.uidMapAvailable == FALSE || request->state.uidMapDirty == TRUE ||
     request->state.uidValidity == 0)
    return TRUE;

  record = queue->records;
  while(record != NULL)
  {
    struct IMAPUploadRecord *next = record->next;
    struct IMAPUIDMapping *mapping = FindIMAPFilenameMapping(&request->state, record->filenameKey);

    if(record->phase == IMAP_UPLOAD_CONFIRMED && record->uid != 0 &&
       record->uidValidity == request->state.uidValidity &&
       mapping != NULL && mapping->uid == record->uid)
    {
      RemoveIMAPUploadRecord(queue, record->filenameKey);
      changed = TRUE;
    }
    record = next;
  }

  return changed == FALSE ||
         SaveIMAPUploadQueue(request->lockedFolder, request->server, queue);
}

// Copy an unpacked message to an empty binary stream, retaining Bcc but excluding local-only headers.
BOOL PrepareIMAPSentMessage(FILE *source, FILE *destination)
{
  char *line = NULL;
  size_t capacity = 0;
  ssize_t length;
  BOOL inHeaders = TRUE;
  BOOL skipHeader = FALSE;
  BOOL success = TRUE;

  if(source == NULL || destination == NULL || source == destination)
    return FALSE;

  while((length = getline(&line, &capacity, source)) >= 0)
  {
    size_t count = (size_t)length;
    BOOL hasNewline = count > 0 && line[count - 1] == '\n';

    if(hasNewline)
    {
      count--;
      if(count > 0 && line[count - 1] == '\r')
        count--;
    }

    if(inHeaders)
    {
      if(count == 0 && hasNewline)
      {
        inHeaders = FALSE;
        skipHeader = FALSE;
      }
      else if(count > 0 && line[0] != ' ' && line[0] != '\t')
        skipHeader = count >= 6 && strnicmp(line, "X-YAM-", 6) == 0;
    }

    if(skipHeader == FALSE &&
       ((count > 0 && fwrite(line, 1, count, destination) != count) ||
        (hasNewline && fwrite("\r\n", 1, 2, destination) != 2)))
    {
      success = FALSE;
      break;
    }
  }

  if(ferror(source) || feof(source) == 0 || fflush(destination) != 0)
    success = FALSE;
  free(line);
  return success;
}

static BOOL IMAPSentMailIsPresent(const struct Mail *mail, struct Folder *folder)
{
  struct MailNode *node;

  if(mail->Folder != folder || MA_GetIndex(folder) == FALSE || mail->Folder != folder)
    return FALSE;
  LockMailListShared(folder->messages);
  node = FindMailByAddress(folder->messages, mail);
  UnlockMailList(folder->messages);
  return node != NULL;
}

// Call on the main thread while the mail and its folder are still valid.
static struct TempFile *PrepareIMAPSentMailFile(const struct Mail *mail)
{
  struct TempFile *temp = NULL;
  struct Folder *folder;
  FILE *source = NULL;
  char path[SIZE_PATHFILE];
  char unpacked[SIZE_PATHFILE];
  char mailFile[SIZE_MFILE];
  BOOL unpackedFile = FALSE;
  BOOL success = FALSE;

  if(mail == NULL || (folder = mail->Folder) == NULL ||
     IMAPSentMailIsPresent(mail, folder) == FALSE)
    return NULL;
  strlcpy(mailFile, mail->MailFile, sizeof(mailFile));
  GetMailFile(path, sizeof(path), NULL, mail);
  if(StartUnpack(path, unpacked, folder) == NULL)
    return NULL;
  unpackedFile = strcmp(path, unpacked) != 0;
  if(IMAPSentMailIsPresent(mail, folder) == TRUE && strcmp(mailFile, mail->MailFile) == 0 &&
     (source = fopen(unpacked, "rb")) != NULL &&
     (temp = OpenTempFile("w+b")) != NULL)
    success = PrepareIMAPSentMessage(source, temp->FP);
  if(source != NULL && fclose(source) != 0)
    success = FALSE;
  if(unpackedFile)
    FinishUnpack(unpacked);
  if(success == FALSE)
  {
    CloseTempFile(temp);
    temp = NULL;
  }
  return temp;
}

static BOOL ParseIMAPAppendUID(const char *status, unsigned long *validity, unsigned long *uid)
{
  const char *p = status;
  char *end;
  unsigned long first, second;

  while(*p == ' ' || *p == '\t')
    p++;
  if(strnicmp(p, "[APPENDUID ", 11) != 0)
    return FALSE;
  p += 11;
  if(!isdigit((unsigned char)*p))
    return FALSE;
  errno = 0;
  first = strtoul(p, &end, 10);
  if(errno == ERANGE || first == 0 || first > 0xffffffffUL || *end != ' ')
    return FALSE;
  p = end + 1;
  if(!isdigit((unsigned char)*p))
    return FALSE;
  errno = 0;
  second = strtoul(p, &end, 10);
  if(errno == ERANGE || second == 0 || second > 0xffffffffUL || *end != ']' ||
     (end[1] != ' ' && end[1] != '\r' && end[1] != '\n' && end[1] != '\0'))
    return FALSE;
  *validity = first;
  *uid = second;
  return TRUE;
}

static BOOL IMAPAppendTaggedStatus(const char *line, const char *tag, const char **status)
{
  size_t length = strlen(tag);

  if(strncmp(line, tag, length) != 0 || line[length] != ' ')
    return FALSE;
  *status = line + length + 1;
  return TRUE;
}

static BOOL IMAPAppendStatusIs(const char *status, const char *wanted)
{
  size_t length = strlen(wanted);
  return strnicmp(status, wanted, length) == 0 &&
         (status[length] == ' ' || status[length] == '\r' ||
          status[length] == '\n' || status[length] == '\0');
}

static BOOL IMAPAppendCompleteLine(const char *line)
{
  size_t length = strlen(line);
  return length >= 2 && line[length - 2] == '\r' && line[length - 1] == '\n';
}

// The message stream must already contain the exact CRLF-normalized IMAP literal.
static struct IMAPAppendResult AppendIMAPMessageWithFlags(struct Connection *conn, int *commandNumber,
                                                         const char *mailbox, FILE *message,
                                                         const char *flags)
{
  struct IMAPAppendResult result = { IMAP_APPEND_NOT_ATTEMPTED, 0, 0 };
  char command[SIZE_PATHFILE + 64];
  char tag[16];
  char line[IMAP_RESPONSE_LINE_SIZE];
  char buffer[4096];
  char *cursor;
  const char *status;
  size_t remaining;
  long size;
  unsigned long left;
  int length;
  BOOL continuation = FALSE;

  if(conn == NULL || commandNumber == NULL || *commandNumber < 0 || *commandNumber == INT_MAX ||
     mailbox == NULL || mailbox[0] == '\0' ||
     message == NULL || fseek(message, 0, SEEK_END) != 0 ||
     (size = ftell(message)) < 0 || (unsigned long)size > 0xffffffffUL ||
     fseek(message, 0, SEEK_SET) != 0)
    return result;

  length = snprintf(tag, sizeof(tag), "A%03d", *commandNumber);
  if(length < 0 || (size_t)length >= sizeof(tag))
    return result;
  length = snprintf(command, sizeof(command), "%s APPEND ", tag);
  if(length < 0 || (size_t)length >= sizeof(command))
    return result;
  cursor = command + length;
  remaining = sizeof(command) - (size_t)length;
  if(AppendQuotedString(&cursor, &remaining, mailbox, TRUE) == FALSE)
    return result;
  length = snprintf(cursor, remaining, "(%s) {%lu}\r\n", flags, (unsigned long)size);
  if(length < 0 || (size_t)length >= remaining)
    return result;

  (*commandNumber)++;
  if(SendLineToHost(conn, command) != (int)strlen(command))
    return result;

  while(ReceiveLineFromHost(conn, line, sizeof(line)) > 0)
  {
    if(IMAPAppendCompleteLine(line) == FALSE)
      return result;
    if(line[0] == '+' && (line[1] == ' ' || line[1] == '\r' ||
                          line[1] == '\n' || line[1] == '\0'))
    {
      continuation = TRUE;
      break;
    }
    if(IMAPAppendTaggedStatus(line, tag, &status))
    {
      if(IMAPAppendStatusIs(status, "NO") || IMAPAppendStatusIs(status, "BAD"))
        result.status = IMAP_APPEND_REJECTED;
      return result;
    }
  }
  if(continuation == FALSE)
    return result;

  result.status = IMAP_APPEND_UNKNOWN;
  left = (unsigned long)size;
  while(left > 0)
  {
    size_t count = left < sizeof(buffer) ? (size_t)left : sizeof(buffer);
    if(fread(buffer, 1, count, message) != count ||
       SendToHost(conn, buffer, (int)count, TCPF_SENSITIVE) != (int)count)
      return result;
    left -= count;
  }
  if(SendToHost(conn, "\r\n", 2, TCPF_FLUSH | TCPF_SENSITIVE) != 2)
    return result;

  while(ReceiveLineFromHost(conn, line, sizeof(line)) > 0)
  {
    if(IMAPAppendCompleteLine(line) == FALSE)
      return result;
    if(IMAPAppendTaggedStatus(line, tag, &status))
    {
      if(IMAPAppendStatusIs(status, "OK"))
      {
        result.status = IMAP_APPEND_CONFIRMED;
        ParseIMAPAppendUID(status + 2, &result.uidValidity, &result.uid);
      }
      else if(IMAPAppendStatusIs(status, "NO") || IMAPAppendStatusIs(status, "BAD"))
        result.status = IMAP_APPEND_REJECTED;
      return result;
    }
  }
  return result;
}

struct IMAPAppendResult AppendIMAPMessageLiteral(struct Connection *conn, int *commandNumber,
                                                 const char *mailbox, FILE *message)
{
  return AppendIMAPMessageWithFlags(conn, commandNumber, mailbox, message, "\\Seen");
}

struct IMAPAppendResult AppendIMAPDraftLiteral(struct Connection *conn, int *commandNumber,
                                               const char *mailbox, FILE *message)
{
  return AppendIMAPMessageWithFlags(conn, commandNumber, mailbox, message, "\\Draft");
}

// The caller must hold the destination folder's IMAP lock for this entire operation.
static BOOL ReadSelectionInfo(const char *line, void *data);
static IPTR
SendIMAPSyncRequest(struct IMAPSyncRequest *request, enum IMAPSyncOperation operation);

static BOOL PruneConfirmedIMAPDraftHistory(struct IMAPSyncRequest *request,
                                          struct IMAPUploadQueue *queue,
                                          struct IMAPUploadRecord *current,
                                          BOOL previousAbsent);

static BOOL VerifyIMAPDraftCandidate(struct Connection *conn, int *commandNumber,
                                     unsigned long selectedValidity,
                                     const struct IMAPUploadRecord *candidate,
                                     const struct IMAPStatusFetchResult *status,
                                     struct TempFile *expected)
{
  if(conn == NULL || commandNumber == NULL || candidate == NULL || status == NULL ||
     expected == NULL || candidate->phase != IMAP_UPLOAD_CONFIRMED ||
     candidate->uid == 0 || candidate->uidValidity == 0 ||
     candidate->uidValidity != selectedValidity || status->uid != candidate->uid ||
     status->isDraft == FALSE)
    return FALSE;
  return VerifyIMAPDraftServerCopy(conn, commandNumber, candidate->uid, expected);
}

static enum IMAPUploadExecutionStatus ExecuteIMAPDraftUpload(
    struct IMAPSyncRequest *request, struct MailServerNode *server,
    const char *mailbox, struct IMAPAppendResult *result)
{
  struct IMAPUploadQueue queue;
  struct IMAPUploadRecord *record;
  struct Connection *conn = NULL;
  struct IMAPSelection selection = { 0, 0 };
  char command[SIZE_PATHFILE + 64];
  char *cursor;
  size_t remaining;
  int length;
  int commandNumber = 1;
  unsigned long previousUID = 0;
  BOOL previousAbsent = FALSE;
  enum IMAPDraftUploadReadiness readiness;
  enum IMAPUploadExecutionStatus execution = IMAP_UPLOAD_EXECUTION_ERROR;

  if(result == NULL)
    return execution;
  result->status = IMAP_APPEND_NOT_ATTEMPTED;
  result->uidValidity = 0;
  result->uid = 0;
  if(request == NULL || request->lockedFolder == NULL || request->sentFile == NULL ||
     request->draftSnapshotKey[0] == '\0' ||
     LoadIMAPDraftUploadQueue(request->lockedFolder, server, mailbox, &queue) == FALSE)
    return execution;

  record = queue.records;
  while(record != NULL && strcmp(record->filenameKey, request->draftSnapshotKey) != 0)
    record = record->next;
  if(record == NULL)
  {
    execution = IMAP_UPLOAD_ALREADY_RECORDED;
    goto out;
  }

  if(record->phase == IMAP_UPLOAD_CONFIRMED)
  {
    execution = IMAP_UPLOAD_ALREADY_RECORDED;
    goto out;
  }
  if(record->phase == IMAP_UPLOAD_UNCERTAIN)
  {
    execution = IMAP_UPLOAD_EXECUTION_FINISHED;
    goto out;
  }

  if(SetIMAPDraftUploadRecord(&queue, request->draftSnapshotKey, record->draftKey,
                              record->revision, record->previousRevision,
                              record->previousUidValidity, record->previousUid,
                              IMAP_UPLOAD_PENDING, 0, 0) == FALSE ||
     SaveIMAPUploadQueue(request->lockedFolder, server, &queue) == FALSE)
    goto out;

  if((conn = ConnectToIMAPServer(server, &commandNumber)) == NULL)
  {
    execution = IMAP_UPLOAD_CONNECTION_ERROR;
    goto out;
  }

  length = snprintf(command, sizeof(command), "SELECT ");
  if(length < 0 || (size_t)length >= sizeof(command))
    goto out;
  cursor = command + length;
  remaining = sizeof(command) - (size_t)length;
  if(AppendQuotedString(&cursor, &remaining, mailbox, FALSE) == FALSE ||
     SendIMAPCommand(conn, &commandNumber, command, FALSE, ReadSelectionInfo, &selection) == FALSE ||
     selection.uidValidity == 0)
    goto out;

  request->selectedUidValidity = selection.uidValidity;
  if(SendIMAPSyncRequest(request, IMAP_SYNC_UPLOAD_SELECTED) != TRUE)
    goto out;

  readiness = GetIMAPDraftUploadReadiness(&queue, request->draftSnapshotKey,
                                          selection.uidValidity, &previousUID);
  if(readiness != IMAP_DRAFT_UPLOAD_READY)
  {
    if(readiness == IMAP_DRAFT_UPLOAD_WAIT_PREDECESSOR)
      execution = IMAP_UPLOAD_EXECUTION_FINISHED;
    else
      W(DBF_NET, "IMAP draft upload blocked by unresolved revision or UID validity");
    goto out;
  }

  if(previousUID != 0)
  {
    struct IMAPUIDMapping previousMapping;
    struct IMAPStatusFetchBatch previousBatch;
    const struct IMAPStatusFetchResult *previousStatus;
    struct IMAPUIDMapping *previousMappings[] = { &previousMapping };
    memset(&previousMapping, 0, sizeof(previousMapping));
    previousMapping.uid = previousUID;
    strlcpy(previousMapping.filenameKey, record->draftKey, sizeof(previousMapping.filenameKey));
    if(FetchIMAPStatusBatch(conn, &commandNumber, previousMappings, 1, &previousBatch) == FALSE)
    {
      W(DBF_NET, "could not verify the previous IMAP draft UID");
      goto out;
    }
    previousStatus = FindIMAPStatusFetchResult(&previousBatch, previousUID);
    if(previousStatus == NULL)
    {
      W(DBF_NET, "previous IMAP draft UID no longer exists; uploading the queued revision as a new copy");
      previousAbsent = TRUE;
    }
    else if(previousStatus->isDraft == FALSE)
    {
      W(DBF_NET, "previous IMAP draft is no longer marked as a draft");
      goto out;
    }
    if(previousStatus != NULL && record->previousRevision != 0)
    {
      struct IMAPUploadRecord *predecessor;

      for(predecessor = queue.records; predecessor != NULL; predecessor = predecessor->next)
        if(strcmp(predecessor->draftKey, record->draftKey) == 0 &&
           predecessor->revision == record->previousRevision)
          break;
      if(predecessor == NULL)
        goto out;
      strlcpy(request->filenameKey, predecessor->filenameKey, sizeof(request->filenameKey));
      if(SendIMAPSyncRequest(request, IMAP_SYNC_PREPARE_DRAFT_COMPARE) != TRUE ||
         VerifyIMAPDraftCandidate(conn, &commandNumber, selection.uidValidity,
                                  predecessor, previousStatus,
                                  request->comparisonFile) == FALSE)
      {
        W(DBF_NET, "previous IMAP draft differs from its saved revision or could not be verified");
        goto out;
      }
    }
  }

  if(SetIMAPDraftUploadRecord(&queue, request->draftSnapshotKey, record->draftKey,
                              record->revision, record->previousRevision,
                              record->previousUidValidity, record->previousUid,
                              IMAP_UPLOAD_UNCERTAIN, 0, 0) == FALSE ||
     SaveIMAPUploadQueue(request->lockedFolder, server, &queue) == FALSE)
    goto out;

  *result = AppendIMAPDraftLiteral(conn, &commandNumber, mailbox, request->sentFile->FP);
  if(result->status == IMAP_APPEND_CONFIRMED)
  {
    if(SetIMAPDraftUploadRecord(&queue, request->draftSnapshotKey, record->draftKey,
                                record->revision, record->previousRevision,
                                record->previousUidValidity, record->previousUid,
                                IMAP_UPLOAD_CONFIRMED, result->uidValidity, result->uid) == FALSE ||
       SaveIMAPUploadQueue(request->lockedFolder, server, &queue) == FALSE)
    {
      execution = IMAP_UPLOAD_FINAL_STATE_ERROR;
      goto out;
    }
    if(result->uid == 0 || result->uidValidity != request->selectedUidValidity)
    {
      W(DBF_NET, "IMAP draft was accepted but its UID could not be tracked");
      execution = IMAP_UPLOAD_FINAL_STATE_ERROR;
      goto out;
    }
    request->uid = result->uid;
    request->uidValidity = result->uidValidity;
    if(SendIMAPSyncRequest(request, IMAP_SYNC_UPLOAD_DRAFT_MAP) != TRUE)
    {
      execution = IMAP_UPLOAD_FINAL_STATE_ERROR;
      goto out;
    }
    if(PruneConfirmedIMAPDraftHistory(request, &queue, record, previousAbsent) == FALSE)
      W(DBF_NET, "could not fully clean up confirmed IMAP draft history");
  }
  else if(result->status == IMAP_APPEND_UNKNOWN)
  {
    execution = IMAP_UPLOAD_EXECUTION_FINISHED;
  }
  else if(result->status == IMAP_APPEND_NOT_ATTEMPTED ||
          result->status == IMAP_APPEND_REJECTED)
  {
    // Only this APPEND's definite failure permits undoing its uncertain state.
    record->phase = IMAP_UPLOAD_PENDING;
    if(SaveIMAPUploadQueue(request->lockedFolder, server, &queue) == FALSE)
    {
      execution = IMAP_UPLOAD_FINAL_STATE_ERROR;
      goto out;
    }
    if(result->status == IMAP_APPEND_NOT_ATTEMPTED)
      goto out;
  }
  if(execution == IMAP_UPLOAD_EXECUTION_ERROR)
    execution = IMAP_UPLOAD_EXECUTION_FINISHED;

out:
  if(conn != NULL)
    DeleteConnection(conn);
  FreeIMAPUploadQueue(&queue);
  return execution;
}

static enum IMAPUploadExecutionStatus ExecuteIMAPSentUpload(
    struct IMAPSyncRequest *request, struct MailServerNode *server,
    const char *mailbox, struct IMAPAppendResult *result)
{
  struct IMAPUploadQueue queue;
  struct IMAPUploadRecord *record;
  struct Connection *conn = NULL;
  struct IMAPSelection selection = { 0, 0 };
  char command[SIZE_PATHFILE + 64];
  char *cursor;
  size_t remaining;
  int length;
  int commandNumber = 1;
  BOOL retryConfirmed = FALSE;
  enum IMAPUploadExecutionStatus execution = IMAP_UPLOAD_EXECUTION_ERROR;

  if(result == NULL)
    return execution;
  result->status = IMAP_APPEND_NOT_ATTEMPTED;
  result->uidValidity = 0;
  result->uid = 0;
  if(request == NULL || request->lockedFolder == NULL || request->sentFile == NULL ||
     ValidIMAPUploadRecord(request->filenameKey, IMAP_UPLOAD_PENDING, 0, 0) == FALSE ||
     LoadIMAPUploadQueue(request->lockedFolder, server, mailbox, &queue) == FALSE)
    return execution;

  for(record = queue.records; record != NULL; record = record->next)
  {
    if(strcmp(record->filenameKey, request->filenameKey) == 0)
    {
      if(request->allowRecordedRetry == FALSE)
      {
        execution = IMAP_UPLOAD_ALREADY_RECORDED;
        goto out;
      }
      break;
    }
  }

  if(SetIMAPUploadRecord(&queue, request->filenameKey, IMAP_UPLOAD_PENDING, 0, 0) == FALSE ||
     SaveIMAPUploadQueue(request->lockedFolder, server, &queue) == FALSE)
    goto out;

connectForAppend:
  selection.uidValidity = 0;
  selection.uidNext = 0;
  if((conn = ConnectToIMAPServer(server, &commandNumber)) == NULL)
  {
    execution = IMAP_UPLOAD_CONNECTION_ERROR;
    goto out;
  }

  length = snprintf(command, sizeof(command), "SELECT ");
  if(length < 0 || (size_t)length >= sizeof(command))
    goto out;
  cursor = command + length;
  remaining = sizeof(command) - (size_t)length;
  if(AppendQuotedString(&cursor, &remaining, mailbox, FALSE) == FALSE ||
     SendIMAPCommand(conn, &commandNumber, command, FALSE, ReadSelectionInfo, &selection) == FALSE ||
     selection.uidValidity == 0 || selection.uidNext == 0)
    goto out;

  request->selectedUidValidity = selection.uidValidity;
  if(SendIMAPSyncRequest(request, IMAP_SYNC_UPLOAD_SELECTED) != TRUE)
    goto out;

  if(SetIMAPUploadRecord(&queue, request->filenameKey, IMAP_UPLOAD_UNCERTAIN, 0, 0) == FALSE ||
     SaveIMAPUploadQueue(request->lockedFolder, server, &queue) == FALSE)
    goto out;

  *result = AppendIMAPMessageLiteral(conn, &commandNumber, mailbox, request->sentFile->FP);
  if(result->status == IMAP_APPEND_CONFIRMED)
  {
    if(SetIMAPUploadRecord(&queue, request->filenameKey, IMAP_UPLOAD_CONFIRMED,
                           result->uidValidity, result->uid) == FALSE ||
       SaveIMAPUploadQueue(request->lockedFolder, server, &queue) == FALSE)
    {
      execution = IMAP_UPLOAD_FINAL_STATE_ERROR;
      goto out;
    }
    if(result->uid != 0 && result->uidValidity == request->selectedUidValidity)
    {
      request->uid = result->uid;
      request->uidValidity = result->uidValidity;
      if(SendIMAPSyncRequest(request, IMAP_SYNC_UPLOAD_MAP) != TRUE)
      {
        execution = IMAP_UPLOAD_FINAL_STATE_ERROR;
        goto out;
      }
      if(PruneMappedIMAPUploads(request, &queue) == FALSE)
        W(DBF_NET, "could not clean up confirmed IMAP upload records");
    }
  }
  else if(result->status == IMAP_APPEND_UNKNOWN && retryConfirmed == FALSE)
  {
    DeleteConnection(conn);
    conn = NULL;
    if(SendIMAPSyncRequest(request, IMAP_SYNC_UPLOAD_CONFIRM_RETRY) == TRUE)
    {
      retryConfirmed = TRUE;
      if(SetIMAPUploadRecord(&queue, request->filenameKey, IMAP_UPLOAD_PENDING, 0, 0) == FALSE ||
         SaveIMAPUploadQueue(request->lockedFolder, server, &queue) == FALSE)
      {
        execution = IMAP_UPLOAD_FINAL_STATE_ERROR;
        goto out;
      }
      result->status = IMAP_APPEND_NOT_ATTEMPTED;
      result->uidValidity = 0;
      result->uid = 0;
      commandNumber = 1;
      goto connectForAppend;
    }
  }
  else if(result->status == IMAP_APPEND_NOT_ATTEMPTED || result->status == IMAP_APPEND_REJECTED)
  {
    if(SetIMAPUploadRecord(&queue, request->filenameKey, IMAP_UPLOAD_PENDING, 0, 0) == FALSE ||
       SaveIMAPUploadQueue(request->lockedFolder, server, &queue) == FALSE)
    {
      execution = IMAP_UPLOAD_FINAL_STATE_ERROR;
      goto out;
    }
  }
  execution = IMAP_UPLOAD_EXECUTION_FINISHED;

out:
  // An interrupted APPEND can leave the connection inside a literal exchange.
  if(conn != NULL)
    DeleteConnection(conn);
  FreeIMAPUploadQueue(&queue);
  return execution;
}

///
// parse an IMAP quoted string or atom from the cursor
static char *ParseIMAPString(const char **cursor)
{
  const char *p = *cursor;
  char *value;
  size_t length = 0;
  size_t capacity;
  BOOL quoted = FALSE;

  while(*p == ' ' || *p == '\t')
    p++;

  if(*p == '"')
  {
    quoted = TRUE;
    p++;
  }
  else if(*p == '{')
  {
    return NULL;
  }

  capacity = strlen(p) + 1;
  if((value = malloc(capacity)) == NULL)
    return NULL;

  while(*p != '\0' && *p != '\r' && *p != '\n')
  {
    if(quoted == TRUE && *p == '"')
    {
      p++;
      break;
    }
    if(quoted == FALSE && (*p == ' ' || *p == '\t'))
      break;

    if(quoted == TRUE && *p == '\\')
    {
      p++;
      if(*p == '\0' || *p == '\r' || *p == '\n')
      {
        free(value);
        return NULL;
      }
    }

    if((unsigned char)*p < 0x20 || (unsigned char)*p == 0x7f)
    {
      free(value);
      return NULL;
    }

    value[length++] = *p++;
  }
  value[length] = '\0';
  *cursor = p;

  return value;
}

///
// Match complete LIST attributes, not substrings of other attributes.
static BOOL HasIMAPMailboxFlag(const char *flags, const char *wanted)
{
  size_t wantedLength = strlen(wanted);
  const char *p = flags;

  while(*p != '\0')
  {
    const char *start;
    size_t length;

    while(*p != '\0' && (*p == '(' || *p == ')' || isspace((unsigned char)*p)))
      p++;
    start = p;
    while(*p != '\0' && *p != '(' && *p != ')' && !isspace((unsigned char)*p))
      p++;
    length = (size_t)(p - start);
    if(length == wantedLength && strnicmp(start, wanted, length) == 0)
      return TRUE;
  }

  return FALSE;
}

///
// Prefer server special-use attributes; fall back to common mailbox names.
static int IMAPMailboxSortOrder(const char *name, const char *delimiter, const char *flags)
{
  const char *leaf = name;
  const char *p;
  char separator = delimiter[0] != '\0' && delimiter[1] == '\0' ? delimiter[0] : '\0';
  BOOL archiveParent = FALSE;

  if(separator != '\0')
  {
    for(p = name; *p != '\0'; p++)
    {
      if(*p == separator)
      {
        size_t length = (size_t)(p - leaf);
        if((length == 7 && strnicmp(leaf, "Archive", length) == 0) ||
           (length == 8 && strnicmp(leaf, "Archives", length) == 0))
          archiveParent = TRUE;
        leaf = p + 1;
      }
    }
  }

  if(stricmp(name, "INBOX") == 0)
    return IMAP_MAILBOX_INBOX;
  if(HasIMAPMailboxFlag(flags, "\\Drafts"))
    return IMAP_MAILBOX_DRAFTS;
  if(HasIMAPMailboxFlag(flags, "\\Sent"))
    return IMAP_MAILBOX_SENT;
  if(HasIMAPMailboxFlag(flags, "\\Trash"))
    return IMAP_MAILBOX_TRASH;
  if(HasIMAPMailboxFlag(flags, "\\Junk"))
    return IMAP_MAILBOX_JUNK;
  if(HasIMAPMailboxFlag(flags, "\\Archive"))
    return IMAP_MAILBOX_ARCHIVE;

  if(archiveParent == TRUE || stricmp(leaf, "Archive") == 0 || stricmp(leaf, "Archives") == 0)
    return IMAP_MAILBOX_ARCHIVE;
  if(stricmp(leaf, "Drafts") == 0 || stricmp(leaf, "Draft") == 0)
    return IMAP_MAILBOX_DRAFTS;
  if(stricmp(leaf, "Sent") == 0 || stricmp(leaf, "Sent Mail") == 0 ||
     stricmp(leaf, "Sent Items") == 0 || stricmp(leaf, "Sent Messages") == 0)
    return IMAP_MAILBOX_SENT;
  if(stricmp(leaf, "Trash") == 0 || stricmp(leaf, "Deleted") == 0 ||
     stricmp(leaf, "Deleted Items") == 0 || stricmp(leaf, "Deleted Messages") == 0)
    return IMAP_MAILBOX_TRASH;
  if(stricmp(leaf, "Junk") == 0 || stricmp(leaf, "Spam") == 0 ||
     stricmp(leaf, "Junk Mail") == 0 || stricmp(leaf, "Junk E-mail") == 0 ||
     stricmp(leaf, "Junk Email") == 0)
    return IMAP_MAILBOX_JUNK;

  return IMAP_MAILBOX_OTHER;
}

///
// collect mailboxes from LIST responses
static BOOL CollectMailbox(const char *line, void *data)
{
  struct IMAPMailbox **mailboxes = data;
  const char *cursor;
  const char *flagEnd;
  char *flags;
  char *delimiter;
  char *name;
  struct IMAPMailbox *entry;
  struct IMAPMailbox **position;

  if(strnicmp(line, "* LIST ", 7) != 0)
    return TRUE;

  cursor = line + 7;
  while(*cursor == ' ' || *cursor == '\t')
    cursor++;
  if(*cursor == '(')
  {
    flagEnd = strchr(cursor, ')');
    if(flagEnd == NULL)
      return FALSE;
    {
      size_t flagsLength = (size_t)(flagEnd - cursor + 1);
      if((flags = malloc(flagsLength + 1)) != NULL)
      {
        memcpy(flags, cursor, flagsLength);
        flags[flagsLength] = '\0';
      }
    }
    cursor = flagEnd + 1;
  }
  else
    flags = ParseIMAPString(&cursor);

  delimiter = ParseIMAPString(&cursor);
  name = ParseIMAPString(&cursor);
  if(flags == NULL || delimiter == NULL || name == NULL)
  {
    free(flags);
    free(delimiter);
    free(name);
    return FALSE;
  }

  if(HasIMAPMailboxFlag(flags, "\\Noselect") == TRUE || name[0] == '\0')
  {
    free(flags);
    free(delimiter);
    free(name);
    return TRUE;
  }

  for(entry = *mailboxes; entry != NULL; entry = entry->next)
  {
    if(strcmp(entry->name, name) == 0)
    {
      free(flags);
      free(delimiter);
      free(name);
      return TRUE;
    }
  }

  if((entry = calloc(1, sizeof(*entry))) == NULL)
  {
    free(flags);
    free(delimiter);
    free(name);
    return FALSE;
  }
  entry->name = name;
  entry->delimiter = delimiter[0] != '\0' && delimiter[1] == '\0' ? delimiter[0] : '\0';
  entry->sortOrder = IMAPMailboxSortOrder(name, delimiter, flags);

  for(position = mailboxes; *position != NULL; position = &(*position)->next)
  {
    int comparison = stricmp((*position)->name, name);
    if((*position)->sortOrder > entry->sortOrder ||
       ((*position)->sortOrder == entry->sortOrder &&
        (comparison > 0 || (comparison == 0 && strcmp((*position)->name, name) > 0))))
      break;
  }
  entry->next = *position;
  *position = entry;

  free(flags);
  free(delimiter);
  return TRUE;
}

static BOOL PruneConfirmedIMAPDraftHistory(struct IMAPSyncRequest *request,
                                          struct IMAPUploadQueue *queue,
                                          struct IMAPUploadRecord *current,
                                          BOOL previousAbsent)
{
  struct IMAPUploadRecord *record;
  struct IMAPUploadRecord *dependent;
  struct IMAPUploadRecord **link;
  struct IMAPUploadRecord *removed = NULL;
  struct IMAPUploadRecord *failed = NULL;
  unsigned long oldPreviousRevision;
  unsigned long oldPreviousUidValidity;
  unsigned long oldPreviousUid;
  BOOL changed = FALSE;
  BOOL cleanupSucceeded = TRUE;
  BOOL foundPrevious = FALSE;

  if(request == NULL || queue == NULL || queue->kind != IMAP_UPLOAD_QUEUE_DRAFT ||
     current == NULL || current->phase != IMAP_UPLOAD_CONFIRMED || current->uid == 0)
    return TRUE;

  for(record = queue->records; record != NULL; record = record->next)
    if(record->phase == IMAP_UPLOAD_MOVE_UNCERTAIN &&
       strcmp(record->draftKey, current->draftKey) == 0)
      return TRUE;

  for(record = queue->records; record != NULL; record = record->next)
  {
    if(record == current || strcmp(record->draftKey, current->draftKey) != 0 ||
       record->revision >= current->revision)
      continue;
    // A newer upload alone does not prove that an older server copy is gone.
    if(previousAbsent == FALSE || record->revision != current->previousRevision)
      return TRUE;
    if(record->phase != IMAP_UPLOAD_CONFIRMED || record->uid == 0)
      return TRUE;
    foundPrevious = TRUE;

    for(dependent = queue->records; dependent != NULL; dependent = dependent->next)
      if(dependent != current && dependent->revision >= current->revision &&
         strcmp(dependent->draftKey, current->draftKey) == 0 &&
         dependent->previousRevision == record->revision)
        return TRUE;
    changed = TRUE;
  }

  oldPreviousRevision = current->previousRevision;
  oldPreviousUidValidity = current->previousUidValidity;
  oldPreviousUid = current->previousUid;
  if(current->previousRevision != 0 && foundPrevious == FALSE)
  {
    W(DBF_NET, "cannot prune IMAP draft history with a missing predecessor");
    return TRUE;
  }
  if(current->previousUid != 0 && previousAbsent == FALSE)
    return TRUE;
  if(current->previousRevision != 0 ||
     current->previousUidValidity != 0 || current->previousUid != 0)
  {
    current->previousRevision = 0;
    current->previousUidValidity = 0;
    current->previousUid = 0;
    changed = TRUE;
  }
  if(changed == FALSE)
    return TRUE;

  link = &queue->records;
  while(*link != NULL)
  {
    record = *link;
    if(record != current && strcmp(record->draftKey, current->draftKey) == 0 &&
       record->revision < current->revision)
    {
      *link = record->next;
      record->next = removed;
      removed = record;
    }
    else
      link = &record->next;
  }

  if(SaveIMAPUploadQueue(request->lockedFolder, request->server, queue) == FALSE)
  {
    W(DBF_NET, "could not save pruned IMAP draft upload history");
    current->previousRevision = oldPreviousRevision;
    current->previousUidValidity = oldPreviousUidValidity;
    current->previousUid = oldPreviousUid;
    while(removed != NULL)
    {
      record = removed;
      removed = removed->next;
      record->next = queue->records;
      queue->records = record;
    }
    return FALSE;
  }

  while(removed != NULL)
  {
    char name[sizeof(IMAP_DRAFT_SNAPSHOT_PREFIX) + 17];
    char path[SIZE_PATHFILE];

    record = removed;
    removed = removed->next;
    snprintf(name, sizeof(name), "%s%s", IMAP_DRAFT_SNAPSHOT_PREFIX, record->filenameKey);
    if(AddPath(path, request->lockedFolder->Fullpath, name, sizeof(path)) == NULL ||
       (DeleteFile(path) == DOSFALSE && FileExists(path) == TRUE))
    {
      W(DBF_NET, "could not remove pruned IMAP draft snapshot '%s'", name);
      cleanupSucceeded = FALSE;
      record->next = failed;
      failed = record;
    }
    else
      free(record);
  }

  if(failed != NULL)
  {
    current->previousRevision = oldPreviousRevision;
    current->previousUidValidity = oldPreviousUidValidity;
    current->previousUid = oldPreviousUid;
    while(failed != NULL)
    {
      record = failed;
      failed = failed->next;
      record->next = queue->records;
      queue->records = record;
    }
    if(SaveIMAPUploadQueue(request->lockedFolder, request->server, queue) == FALSE)
      W(DBF_NET, "could not retain IMAP draft snapshots after cleanup failure");
  }
  return cleanupSucceeded;
}

struct IMAPDraftHistoryEntry
{
  char key[18];
  unsigned long revision;
};

static int CompareIMAPDraftHistoryEntries(const void *left, const void *right)
{
  const struct IMAPDraftHistoryEntry *a = left;
  const struct IMAPDraftHistoryEntry *b = right;

  if(a->revision < b->revision)
    return -1;
  if(a->revision > b->revision)
    return 1;
  return strcmp(a->key, b->key);
}

static BOOL RetryAbsentIMAPDraftHistory(struct Connection *conn, int *commandNumber,
                                        struct IMAPSyncRequest *request,
                                        unsigned long selectedUidValidity)
{
  struct IMAPUploadQueue queue;
  struct IMAPUploadRecord *current;
  struct IMAPDraftHistoryEntry *entries = NULL;
  size_t count = 0;
  size_t i;
  BOOL success = TRUE;

  if(LoadIMAPDraftUploadQueue(request->lockedFolder, request->server,
                              request->mailbox, &queue) == FALSE)
    return FALSE;
  for(current = queue.records; current != NULL; current = current->next)
    if(current->phase == IMAP_UPLOAD_CONFIRMED && current->uid != 0 &&
       current->uidValidity == selectedUidValidity && current->previousRevision != 0)
    {
      if(count == (size_t)-1 / sizeof(*entries))
      {
        success = FALSE;
        goto out;
      }
      count++;
    }

  if(count != 0)
  {
    if((entries = malloc(count * sizeof(*entries))) == NULL)
    {
      W(DBF_NET, "could not allocate the IMAP draft history retry list");
      success = FALSE;
      goto out;
    }
    i = 0;
    for(current = queue.records; current != NULL; current = current->next)
      if(current->phase == IMAP_UPLOAD_CONFIRMED && current->uid != 0 &&
         current->uidValidity == selectedUidValidity && current->previousRevision != 0)
      {
        strlcpy(entries[i].key, current->filenameKey, sizeof(entries[i].key));
        entries[i++].revision = current->revision;
      }
    qsort(entries, count, sizeof(*entries), CompareIMAPDraftHistoryEntries);
  }

  for(i = 0; i < count; i++)
  {
    struct IMAPUploadRecord *previous;
    struct IMAPUIDMapping mapping;
    struct IMAPUIDMapping *mappings[] = { &mapping };
    struct IMAPStatusFetchBatch batch;

    for(current = queue.records; current != NULL; current = current->next)
      if(strcmp(current->filenameKey, entries[i].key) == 0)
        break;
    if(current == NULL)
    {
      W(DBF_NET, "IMAP draft history changed during cleanup");
      success = FALSE;
      continue;
    }
    for(previous = queue.records; previous != NULL; previous = previous->next)
      if(previous->revision == current->previousRevision &&
         strcmp(previous->draftKey, current->draftKey) == 0)
        break;
    if(previous == NULL || previous->phase != IMAP_UPLOAD_CONFIRMED ||
       previous->uid == 0 || previous->uid == current->uid ||
       previous->uidValidity != selectedUidValidity)
      continue;
    memset(&mapping, 0, sizeof(mapping));
    mapping.uid = previous->uid;
    if(FetchIMAPStatusBatch(conn, commandNumber, mappings, 1, &batch) == FALSE)
    {
      success = FALSE;
      break;
    }
    if(FindIMAPStatusFetchResult(&batch, previous->uid) == NULL &&
       PruneConfirmedIMAPDraftHistory(request, &queue, current, TRUE) == FALSE)
      success = FALSE;
  }

out:
  free(entries);
  FreeIMAPUploadQueue(&queue);
  return success;
}

static BOOL IsFinalIMAPDraftSnapshot(const struct IMAPUploadQueue *queue,
                                     const struct IMAPUploadRecord *record,
                                     unsigned long uidValidity)
{
  const struct IMAPUploadRecord *other;

  if(queue == NULL || queue->kind != IMAP_UPLOAD_QUEUE_DRAFT || record == NULL ||
     record->phase != IMAP_UPLOAD_CONFIRMED || record->uid == 0 ||
     uidValidity == 0 || record->uidValidity != uidValidity ||
     record->previousRevision != 0 || record->previousUidValidity != 0 ||
     record->previousUid != 0)
    return FALSE;
  for(other = queue->records; other != NULL; other = other->next)
    if(other != record && strcmp(other->draftKey, record->draftKey) == 0)
      return FALSE;
  return TRUE;
}

static BOOL RetryAbsentIMAPFinalDraftSnapshots(struct Connection *conn, int *commandNumber,
                                                struct IMAPSyncRequest *request,
                                                unsigned long selectedUidValidity)
{
  struct IMAPUploadQueue queue;
  struct IMAPUploadRecord *next;
  BOOL success = TRUE;

  if(LoadIMAPDraftUploadQueue(request->lockedFolder, request->server,
                              request->mailbox, &queue) == FALSE)
    return FALSE;
  request->selectedUidValidity = selectedUidValidity;
  next = queue.records;
  while(next != NULL)
  {
    struct IMAPUIDMapping mappings[IMAP_UID_BATCH_SIZE];
    struct IMAPUIDMapping *mappingPointers[IMAP_UID_BATCH_SIZE];
    struct IMAPUploadRecord *records[IMAP_UID_BATCH_SIZE];
    struct IMAPStatusFetchBatch batch;
    size_t count = 0;
    size_t i;

    while(next != NULL && count < IMAP_UID_BATCH_SIZE)
    {
      struct IMAPUploadRecord *record = next;
      next = next->next;
      if(IsFinalIMAPDraftSnapshot(&queue, record, selectedUidValidity))
      {
        memset(&mappings[count], 0, sizeof(mappings[count]));
        mappings[count].uid = record->uid;
        mappingPointers[count] = &mappings[count];
        records[count++] = record;
      }
    }
    if(count == 0)
      continue;
    if(FetchIMAPStatusBatch(conn, commandNumber, mappingPointers, count, &batch) == FALSE)
    {
      success = FALSE;
      break;
    }
    for(i = 0; i < count; i++)
      if(FindIMAPStatusFetchResult(&batch, records[i]->uid) == NULL)
      {
        strlcpy(request->draftSnapshotKey, records[i]->filenameKey,
                sizeof(request->draftSnapshotKey));
        request->uid = records[i]->uid;
        request->uidValidity = records[i]->uidValidity;
        if(SendIMAPSyncRequest(request, IMAP_SYNC_CLEAN_LOCAL_DRAFT_SNAPSHOT) != TRUE)
          success = FALSE;
      }
  }
  FreeIMAPUploadQueue(&queue);
  return success;
}

///
// read UIDVALIDITY and UIDNEXT from SELECT responses
static BOOL ReadSelectionInfo(const char *line, void *data)
{
  struct IMAPSelection *selection = data;
  const char *p = line;

  while((p = strchr(p, '[')) != NULL)
  {
    p++;
    if(strnicmp(p, "UIDVALIDITY ", 12) == 0)
      selection->uidValidity = strtoul(p + 12, NULL, 10);
    else if(strnicmp(p, "UIDNEXT ", 8) == 0)
      selection->uidNext = strtoul(p + 8, NULL, 10);
  }

  return TRUE;
}

///
// parse UIDs returned by a bounded UID SEARCH
static BOOL CollectSearchResults(const char *line, void *data)
{
  struct IMAPSearchResult *search = data;
  const char *cursor;

  if(strnicmp(line, "* SEARCH", 8) != 0)
    return TRUE;

  cursor = line + 8;
  while(*cursor != '\0' && *cursor != '\r' && *cursor != '\n')
  {
    char *end;
    unsigned long uid;
    size_t position;

    while(*cursor == ' ' || *cursor == '\t')
      cursor++;
    if(*cursor == '\0' || *cursor == '\r' || *cursor == '\n')
      break;

    uid = strtoul(cursor, &end, 10);
    if(end == cursor || uid == 0 || search->count >= IMAP_UID_BATCH_SIZE)
      return FALSE;

    for(position = 0; position < search->count && search->uids[position] < uid; position++)
      ;
    if(position < search->count && search->uids[position] == uid)
      return FALSE;
    memmove(&search->uids[position + 1], &search->uids[position],
            (search->count - position) * sizeof(search->uids[0]));
    search->uids[position] = uid;
    search->count++;
    cursor = end;
  }

  return TRUE;
}

///
// generate a stable local folder path for an account/mailbox pair
void BuildIMAPFolderNames(const struct MailServerNode *msn, const char *mailbox,
                          char *path, size_t pathSize, char *name, size_t nameSize)
{
  unsigned long hash1 = 2166136261UL;
  unsigned long hash2 = 5381UL;
  const unsigned char *p;

  for(p = (const unsigned char *)msn->hostname; *p != '\0'; p++)
  {
    hash1 = ((hash1 ^ *p) * 16777619UL) & 0xffffffffUL;
    hash2 = ((hash2 << 5) + hash2) ^ *p;
    hash2 &= 0xffffffffUL;
  }
  hash1 = ((hash1 ^ 0xff) * 16777619UL) & 0xffffffffUL;
  hash2 = ((hash2 << 5) + hash2) ^ 0xff;
  hash2 &= 0xffffffffUL;

  for(p = (const unsigned char *)msn->username; *p != '\0'; p++)
  {
    hash1 = ((hash1 ^ *p) * 16777619UL) & 0xffffffffUL;
    hash2 = ((hash2 << 5) + hash2) ^ *p;
    hash2 &= 0xffffffffUL;
  }
  hash1 = ((hash1 ^ 0xff) * 16777619UL) & 0xffffffffUL;
  hash2 = ((hash2 << 5) + hash2) ^ 0xff;
  hash2 &= 0xffffffffUL;

  for(p = (const unsigned char *)mailbox; *p != '\0'; p++)
  {
    hash1 = ((hash1 ^ *p) * 16777619UL) & 0xffffffffUL;
    hash2 = ((hash2 << 5) + hash2) ^ *p;
    hash2 &= 0xffffffffUL;
  }

  snprintf(path, pathSize, "IMAP%08lx-%08lx-%08lx", (unsigned long)msn->id, hash1, hash2);
  snprintf(name, nameSize, "%s - %s", msn->description, mailbox);
}

///
// make a string safe for use as one directory name
// Fit a 30-byte component, reserving nine bytes for a hash and five for a collision suffix.
#define IMAP_NEW_COMPONENT_PREFIX 16

static void SanitizeIMAPPathComponent(const char *src, const char delimiter, size_t maxLength,
                                      char *dst, const size_t dstSize)
{
  unsigned long hash = 5381UL;
  size_t length = 0;
  BOOL lossy = FALSE;
  const unsigned char *p;

  if(maxLength + 10 > dstSize)
    maxLength = dstSize - 10;

  for(p = (const unsigned char *)src; *p != '\0'; p++)
  {
    unsigned char c = *p;

    hash = (((hash << 5) + hash) ^ c) & 0xffffffffUL;

    if(delimiter != '\0' && c == (unsigned char)delimiter)
      c = '.';
    else if(c < 0x20 || c == 0x7f || strchr("/:\\\"*?<>|#%", c) != NULL)
    {
      c = '_';
      lossy = TRUE;
    }

    if(length < maxLength)
      dst[length++] = (char)c;
    else
      lossy = TRUE;
  }

  while(length > 0 && dst[length - 1] == ' ')
  {
    length--;
    lossy = TRUE;
  }
  if(length == 0)
  {
    dst[length++] = '_';
    lossy = TRUE;
  }
  if(dst[0] == '.')
  {
    dst[0] = '_';
    lossy = TRUE;
  }
  dst[length] = '\0';

  // altered names get a hash so that different mailboxes can't share a directory
  if(lossy == TRUE)
    snprintf(dst + length, dstSize - length, "-%08lx", hash);
}

///
// directory name for an IMAP account below the Folders directory
void BuildIMAPAccountDirName(const struct MailServerNode *msn, char *dir, size_t dirSize)
{
  SanitizeIMAPPathComponent(IsStrEmpty(msn->description) ? msn->hostname : msn->description,
                            '\0', IMAP_NEW_COMPONENT_PREFIX, dir, dirSize);
}

///
// relative folder path "<account>/<mailbox>" of an IMAP mailbox
void BuildIMAPMailboxPath(const char *accountDir, const char *mailbox, const char delimiter,
                          char *path, size_t pathSize)
{
  char leaf[SIZE_FILE];

  SanitizeIMAPPathComponent(mailbox, delimiter, 60, leaf, sizeof(leaf));
  snprintf(path, pathSize, "%s/%s", accountDir, leaf);
}

void BuildIMAPNewMailboxPath(const char *accountDir, const char *mailbox, const char delimiter,
                             char *path, size_t pathSize)
{
  char leaf[SIZE_FILE];

  SanitizeIMAPPathComponent(mailbox, delimiter, IMAP_NEW_COMPONENT_PREFIX, leaf, sizeof(leaf));
  snprintf(path, pathSize, "%s/%s", accountDir, leaf);
}

///
// restore the previous checkpoint if a replacement was interrupted
static BOOL RestoreIMAPSyncState(const struct Folder *folder)
{
  char filename[SIZE_PATHFILE];
  char backup[SIZE_PATHFILE];

  AddPath(filename, folder->Fullpath, IMAP_STATE_FILE, sizeof(filename));
  AddPath(backup, folder->Fullpath, IMAP_STATE_BACKUP, sizeof(backup));

  if(FileExists(filename) == FALSE && FileExists(backup) == TRUE)
    return Rename(backup, filename) != DOSFALSE;

  return TRUE;
}

///
// load the saved UID checkpoint for a mailbox
static BOOL LoadIMAPSyncState(const struct MailServerNode *msn, const char *mailbox,
                              const struct Folder *folder, struct IMAPSyncState *state)
{
  char filename[SIZE_PATHFILE];
  char line[SIZE_PATHFILE + 32];
  FILE *fh;
  BOOL success;

  memset(state, 0, sizeof(*state));
  strlcpy(state->mailbox, mailbox, sizeof(state->mailbox));
  strlcpy(state->hostname, msn->hostname, sizeof(state->hostname));
  strlcpy(state->username, msn->username, sizeof(state->username));

  if(RestoreIMAPSyncState(folder) == FALSE)
    return FALSE;

  AddPath(filename, folder->Fullpath, IMAP_STATE_FILE, sizeof(filename));
  if((fh = fopen(filename, "r")) == NULL)
  {
    state->uidMapAvailable = FALSE;
    return errno == ENOENT;
  }

  if(fgets(line, sizeof(line), fh) == NULL)
  {
    fclose(fh);
    return FALSE;
  }
  line[strcspn(line, "\r\n")] = '\0';
  if(strcmp(line, "YAM-IMAP-SYNC 1") != 0)
  {
    fclose(fh);
    return FALSE;
  }

  while(fgets(line, sizeof(line), fh) != NULL)
  {
    char *value = strchr(line, '=');
    if(value == NULL)
      continue;

    *value++ = '\0';
    value[strcspn(value, "\r\n")] = '\0';
    if(strcmp(line, "Mailbox") == 0)
      strlcpy(state->mailbox, value, sizeof(state->mailbox));
    else if(strcmp(line, "Server") == 0)
      strlcpy(state->hostname, value, sizeof(state->hostname));
    else if(strcmp(line, "User") == 0)
      strlcpy(state->username, value, sizeof(state->username));
    else if(strcmp(line, "UIDVALIDITY") == 0)
      state->uidValidity = strtoul(value, NULL, 10);
    else if(strcmp(line, "LastUID") == 0)
      state->lastUID = strtoul(value, NULL, 10);
  }

  success = ferror(fh) == 0;
  if(fclose(fh) != 0)
    success = FALSE;
  if(success == FALSE)
    return FALSE;

  return strcmp(state->mailbox, mailbox) == 0 &&
         strcmp(state->hostname, msn->hostname) == 0 &&
         strcmp(state->username, msn->username) == 0;
}

///
// persist the UID checkpoint after a successfully handled UID batch
static BOOL SaveIMAPSyncState(const struct IMAPSyncState *state, const struct Folder *folder)
{
  char filename[SIZE_PATHFILE];
  char temporary[SIZE_PATHFILE];
  char backup[SIZE_PATHFILE];
  FILE *fh;
  BOOL success;

  if(RestoreIMAPSyncState(folder) == FALSE)
    return FALSE;

  AddPath(filename, folder->Fullpath, IMAP_STATE_FILE, sizeof(filename));
  AddPath(backup, folder->Fullpath, IMAP_STATE_BACKUP, sizeof(backup));
  if(snprintf(temporary, sizeof(temporary), "%s.tmp", filename) >= (int)sizeof(temporary))
    return FALSE;

  if((fh = fopen(temporary, "w")) == NULL)
    return FALSE;

  fprintf(fh, "YAM-IMAP-SYNC 1\n");
  fprintf(fh, "Mailbox=%s\n", state->mailbox);
  fprintf(fh, "Server=%s\n", state->hostname);
  fprintf(fh, "User=%s\n", state->username);
  fprintf(fh, "UIDVALIDITY=%lu\n", state->uidValidity);
  fprintf(fh, "LastUID=%lu\n", state->lastUID);
  success = ferror(fh) == 0;
  if(fclose(fh) != 0)
    success = FALSE;

  if(success == TRUE)
  {
    if(FileExists(filename) == TRUE)
    {
      if((FileExists(backup) == TRUE && DeleteFile(backup) == DOSFALSE) ||
         Rename(filename, backup) == DOSFALSE)
        success = FALSE;
    }

    if(success == TRUE && Rename(temporary, filename) != DOSFALSE)
      return TRUE;

    // Keep the old checkpoint available if installing the new one failed.
    RestoreIMAPSyncState(folder);
  }

  remove(temporary);
  return FALSE;
}

static struct IMAPUIDMapping *FindIMAPUIDMapping(const struct IMAPSyncState *state, unsigned long uid)
{
  struct IMAPUIDMapping *mapping;
  for(mapping = state->uidMappings; mapping != NULL; mapping = mapping->next)
    if(mapping->uid == uid)
      return mapping;
  return NULL;
}

static unsigned int GetIMAPStatusFlags(const unsigned int yamFlags)
{
  unsigned int flags = 0;
  if((yamFlags & SFLAG_READ) != 0)    flags |= 1;
  if((yamFlags & SFLAG_REPLIED) != 0) flags |= 2;
  if((yamFlags & SFLAG_MARKED) != 0)  flags |= 4;
  return flags;
}

static void SetYAMStatusFromIMAPFlags(struct Mail *mail, const unsigned int flags)
{
  int addflags = 0;
  int clearflags = 0;

  if(flags & 1)
  {
    addflags |= SFLAG_READ;
    clearflags |= SFLAG_NEW;
  }
  else clearflags |= SFLAG_READ;
  if(flags & 2) addflags |= SFLAG_REPLIED;
  else clearflags |= SFLAG_REPLIED;
  if(flags & 4) addflags |= SFLAG_MARKED;
  else clearflags |= SFLAG_MARKED;
  MA_ChangeMailStatusFromIMAP(mail, addflags, clearflags);
}

static void FreeIMAPUIDMappings(struct IMAPSyncState *state)
{
  struct IMAPUIDMapping *mapping = state->uidMappings;
  while(mapping != NULL)
  {
    struct IMAPUIDMapping *next = mapping->next;
    free(mapping);
    mapping = next;
  }
  state->uidMappings = NULL;
}

static BOOL SetIMAPUIDMapping(struct IMAPSyncState *state, const unsigned long uid,
                              const char *filenameKey, const unsigned int flags)
{
  struct IMAPUIDMapping *mapping;

  if(uid == 0 || strlen(filenameKey) != 17 || flags > 7)
    return FALSE;

  if((mapping = FindIMAPUIDMapping(state, uid)) == NULL)
  {
    if((mapping = calloc(1, sizeof(*mapping))) == NULL)
      return FALSE;
    mapping->uid = uid;
    mapping->next = state->uidMappings;
    state->uidMappings = mapping;
  }
  else if(mapping->flags == flags && strcmp(mapping->filenameKey, filenameKey) == 0)
    return TRUE;

  strlcpy(mapping->filenameKey, filenameKey, sizeof(mapping->filenameKey));
  mapping->flags = flags;
  state->uidMapDirty = TRUE;
  return TRUE;
}

static BOOL RestoreIMAPUIDMap(const struct Folder *folder)
{
  char filename[SIZE_PATHFILE];
  char backup[SIZE_PATHFILE];

  AddPath(filename, folder->Fullpath, IMAP_UID_MAP_FILE, sizeof(filename));
  AddPath(backup, folder->Fullpath, IMAP_UID_MAP_BACKUP, sizeof(backup));
  if(FileExists(filename) == FALSE && FileExists(backup) == TRUE)
    return Rename(backup, filename) != DOSFALSE;
  return TRUE;
}

static BOOL LoadIMAPUIDMap(const struct Folder *folder, struct IMAPSyncState *state)
{
  char filename[SIZE_PATHFILE];
  char line[128];
  FILE *fh;
  BOOL valid = TRUE;

  state->uidMapAvailable = FALSE;
  state->uidMapRebuilding = FALSE;
  if(RestoreIMAPUIDMap(folder) == FALSE)
    return FALSE;
  AddPath(filename, folder->Fullpath, IMAP_UID_MAP_FILE, sizeof(filename));
  if((fh = fopen(filename, "r")) == NULL)
    return errno == ENOENT;

  if(fgets(line, sizeof(line), fh) == NULL)
    valid = FALSE;
  else if(strcmp(line, "YAM-IMAP-UID-MAP 1 INCOMPLETE\n") == 0)
    state->uidMapRebuilding = TRUE;
  else if(strcmp(line, "YAM-IMAP-UID-MAP 1\n") != 0)
    valid = FALSE;

  while(valid == TRUE && fgets(line, sizeof(line), fh) != NULL)
  {
    unsigned long uid;
    unsigned long flags;
    char filenameKey[18];
    char *fileStart;
    char *flagsStart;
    char *end;

    if(strchr(line, '\n') == NULL && feof(fh) == 0)
    {
      valid = FALSE;
      break;
    }
    line[strcspn(line, "\r\n")] = '\0';
    if(strncmp(line, "UID=", 4) != 0 || !isdigit((unsigned char)line[4]))
    {
      valid = FALSE;
      break;
    }

    errno = 0;
    uid = strtoul(line + 4, &end, 10);
    if(errno == ERANGE || end == line + 4 || strncmp(end, ",File=", 6) != 0)
    {
      valid = FALSE;
      break;
    }

    fileStart = end + 6;
    flagsStart = strstr(fileStart, ",Flags=");
    if(flagsStart == NULL || flagsStart - fileStart != 17 ||
       !isdigit((unsigned char)flagsStart[7]))
    {
      valid = FALSE;
      break;
    }

    memcpy(filenameKey, fileStart, 17);
    filenameKey[17] = '\0';
    errno = 0;
    flags = strtoul(flagsStart + 7, &end, 10);
    if(errno == ERANGE || *end != '\0' || flags > 7 ||
       FindIMAPUIDMapping(state, uid) != NULL ||
       SetIMAPUIDMapping(state, uid, filenameKey, flags) == FALSE)
      valid = FALSE;
  }

  if(ferror(fh) != 0)
    valid = FALSE;
  if(fclose(fh) != 0)
    valid = FALSE;

  if(valid == FALSE)
  {
    FreeIMAPUIDMappings(state);
    state->uidMapDirty = FALSE;
    return FALSE;
  }

  state->uidMapDirty = FALSE;
  state->uidMapAvailable = TRUE;
  return TRUE;
}

static BOOL SaveIMAPUIDMap(const struct Folder *folder, struct IMAPSyncState *state)
{
  char filename[SIZE_PATHFILE];
  char temporary[SIZE_PATHFILE];
  char backup[SIZE_PATHFILE];
  struct IMAPUIDMapping *mapping;
  FILE *fh;
  BOOL success;

  if(RestoreIMAPUIDMap(folder) == FALSE)
    return FALSE;
  AddPath(filename, folder->Fullpath, IMAP_UID_MAP_FILE, sizeof(filename));
  AddPath(backup, folder->Fullpath, IMAP_UID_MAP_BACKUP, sizeof(backup));
  if(snprintf(temporary, sizeof(temporary), "%s", filename) >= (int)sizeof(temporary) - 4)
    return FALSE;
  strcat(temporary, ".tmp");
  if((fh = fopen(temporary, "w")) == NULL)
    return FALSE;

  fprintf(fh, "YAM-IMAP-UID-MAP 1%s\n", state->uidMapRebuilding ? " INCOMPLETE" : "");
  for(mapping = state->uidMappings; mapping != NULL; mapping = mapping->next)
    fprintf(fh, "UID=%lu,File=%s,Flags=%u\n", mapping->uid, mapping->filenameKey, mapping->flags);
  success = ferror(fh) == 0;
  if(fclose(fh) != 0)
    success = FALSE;

  if(success == TRUE)
  {
    if(FileExists(filename) == TRUE)
    {
      if((FileExists(backup) == TRUE && DeleteFile(backup) == DOSFALSE) ||
         Rename(filename, backup) == DOSFALSE)
        success = FALSE;
    }

    if(success == TRUE && Rename(temporary, filename) != DOSFALSE)
    {
      state->uidMapDirty = FALSE;
      state->uidMapAvailable = TRUE;
      return TRUE;
    }

    RestoreIMAPUIDMap(folder);
  }

  remove(temporary);
  return FALSE;
}

///
// create or find the local folder for one IMAP mailbox
static struct Folder *EnsureIMAPLocalFolder(const struct MailServerNode *msn, const char *mailbox,
                                            char delimiter, int kind)
{
  IPTR result = PushMethodOnStackWait(G->App, 5,
      MUIM_YAMApplication_EnsureIMAPFolder, msn, mailbox, delimiter, kind);
  return result == (IPTR)-1 ? NULL : (struct Folder *)result;
}

static BOOL IMAPLocalFileExists(const char *path, BOOL *exists)
{
  BPTR lock = Lock(path, ACCESS_READ);

  if(lock != 0)
  {
    UnLock(lock);
    *exists = TRUE;
    return TRUE;
  }
  if(IoErr() == ERROR_OBJECT_NOT_FOUND)
  {
    *exists = FALSE;
    return TRUE;
  }
  W(DBF_NET, "failed to check IMAP mail file '%s'", path);
  return FALSE;
}

static struct TempFile *PrepareIMAPDraftSnapshot(const struct Folder *folder, const char *path)
{
  struct TempFile *temp = NULL;
  char unpackedPath[SIZE_PATHFILE];
  char *sourcePath;
  FILE *source = NULL;
  BOOL unpacked;
  BOOL success = FALSE;

  if(folder == NULL || path == NULL)
    return NULL;
  if((sourcePath = StartUnpack(path, unpackedPath, folder)) == NULL)
  {
    W(DBF_NET, "could not unpack IMAP draft snapshot '%s'", path);
    return NULL;
  }
  unpacked = strcmp(path, sourcePath) != 0;
  if((source = fopen(sourcePath, "rb")) != NULL &&
     (temp = OpenTempFile("w+b")) != NULL)
    success = PrepareIMAPSentMessage(source, temp->FP) &&
              fseek(temp->FP, 0, SEEK_SET) == 0;
  if(source != NULL && fclose(source) != 0)
    success = FALSE;
  if(unpacked)
    FinishUnpack(sourcePath);
  if(success == FALSE)
  {
    W(DBF_NET, "could not prepare IMAP draft snapshot '%s'", path);
    CloseTempFile(temp);
    temp = NULL;
  }
  return temp;
}

// Called on the main thread while the server draft folder is reserved.
static BOOL IMAPLocalDraftMatchesSnapshot(const struct Folder *folder,
                                           const struct MailServerNode *server,
                                           const struct IMAPUploadQueue *queue,
                                           const struct IMAPUploadRecord *record)
{
  struct Folder *localFolder;
  struct MailNode *node;
  struct Mail *mail = NULL;
  char snapshotPath[SIZE_PATHFILE], localPath[SIZE_PATHFILE], unpackedPath[SIZE_PATHFILE];
  char mailFile[SIZE_MFILE];
  char *sourcePath = NULL;
  FILE *localFile = NULL, *snapshotFile = NULL;
  unsigned int matches = 0;
  BOOL unpacked = FALSE, same = FALSE;

  if(record == NULL ||
     GetIMAPDraftSnapshotPath(folder, server, queue, record->filenameKey,
                              snapshotPath, sizeof(snapshotPath)) == FALSE ||
     (localFolder = FO_GetFolderByType(FT_DRAFTS, NULL)) == NULL ||
     localFolder == folder || MA_GetIndex(localFolder) == FALSE)
    return FALSE;

  LockMailListShared(localFolder->messages);
  ForEachMailNode(localFolder->messages, node)
    if(strncmp(node->mail->MailFile, record->draftKey, 17) == 0)
    {
      mail = node->mail;
      matches++;
    }
  if(matches == 1 && mail->Folder == localFolder)
    ReferenceMail(mail);
  else
    mail = NULL;
  UnlockMailList(localFolder->messages);
  if(mail == NULL)
    return FALSE;

  strlcpy(mailFile, mail->MailFile, sizeof(mailFile));
  GetMailFile(localPath, sizeof(localPath), localFolder, mail);
  if((sourcePath = StartUnpack(localPath, unpackedPath, localFolder)) != NULL)
  {
    unpacked = strcmp(localPath, sourcePath) != 0;
    if((localFile = fopen(sourcePath, "rb")) != NULL &&
       (snapshotFile = fopen(snapshotPath, "rb")) != NULL)
      same = IMAPFilesMatch(localFile, snapshotFile);
  }
  if(localFile != NULL && fclose(localFile) != 0)
    same = FALSE;
  if(snapshotFile != NULL && fclose(snapshotFile) != 0)
    same = FALSE;
  if(unpacked)
    FinishUnpack(sourcePath);
  if(FO_GetFolderByType(FT_DRAFTS, NULL) != localFolder ||
     IMAPSentMailIsPresent(mail, localFolder) == FALSE ||
     strcmp(mailFile, mail->MailFile) != 0)
    same = FALSE;
  DereferenceMail(mail);
  return same;
}

BOOL FindIMAPDraftSnapshotReference(const struct Folder *folder,
                                    const struct MailServerNode *server,
                                    const struct Mail *draftMail, char snapshotKey[18])
{
  struct IMAPUploadQueue queue;
  const struct IMAPUploadRecord *candidate, *latest;
  char draftKey[18];
  BOOL found = FALSE;

  if(snapshotKey == NULL)
    return FALSE;
  snapshotKey[0] = '\0';
  if(IsMainThread() == FALSE || folder == NULL || server == NULL ||
     folder->imapIconType != FT_DRAFTS || folder->imapEditing ||
     IsIMAPFolderSyncing(folder) || draftMail == NULL ||
     !isDraftsFolder(draftMail->Folder) || strlen(draftMail->MailFile) < 17 ||
     MailExists(draftMail, draftMail->Folder) == FALSE ||
     LoadIMAPDraftUploadQueue(folder, server, folder->imapMailbox, &queue) == FALSE)
    return FALSE;
  strlcpy(draftKey, draftMail->MailFile, sizeof(draftKey));
  if(InspectIMAPDraftDiscard(&queue, draftKey, &candidate, &latest) ==
       IMAP_DRAFT_DISCARD_CANDIDATE &&
     latest->phase == IMAP_UPLOAD_CONFIRMED &&
     IMAPLocalDraftMatchesSnapshot(folder, server, &queue, latest) &&
     MailExists(draftMail, draftMail->Folder))
  {
    strlcpy(snapshotKey, latest->filenameKey, 18);
    found = TRUE;
  }
  FreeIMAPUploadQueue(&queue);
  return found;
}

// Return the unchanged local draft whose confirmed upload is this server draft.
struct Mail *FindIMAPServerDraftLocalMail(const struct Folder *folder,
                                          const struct MailServerNode *server,
                                          const struct Mail *serverMail)
{
  struct IMAPSyncState state;
  struct IMAPUIDMapping *mapping;
  struct IMAPUploadQueue queue;
  const struct IMAPUploadRecord *record, *candidate, *latest;
  struct Folder *localFolder;
  struct MailNode *node;
  struct Mail *result = NULL;

  if(IsMainThread() == FALSE || folder == NULL || server == NULL || serverMail == NULL ||
     folder->imapIconType != FT_DRAFTS || IsIMAPFolderSyncing(folder) ||
     (localFolder = FO_GetFolderByType(FT_DRAFTS, NULL)) == NULL ||
     localFolder == folder || MA_GetIndex(localFolder) == FALSE)
    return NULL;

  memset(&state, 0, sizeof(state));
  // LoadIMAPSyncState() clears the state, so it must run before loading the UID map
  if(LoadIMAPSyncState(server, folder->imapMailbox, folder, &state) == TRUE &&
     LoadIMAPUIDMap(folder, &state) == TRUE &&
     (mapping = FindIMAPFilenameMapping(&state, serverMail->MailFile)) != NULL &&
     LoadIMAPDraftUploadQueue(folder, server, folder->imapMailbox, &queue) == TRUE)
  {
    for(record = queue.records; record != NULL && result == NULL; record = record->next)
    {
      unsigned int matches = 0;
      struct Mail *mail = NULL;

      if(record->phase != IMAP_UPLOAD_CONFIRMED || record->uid != mapping->uid ||
         record->uidValidity != state.uidValidity ||
         InspectIMAPDraftDiscard(&queue, record->draftKey, &candidate, &latest) !=
           IMAP_DRAFT_DISCARD_CANDIDATE ||
         latest != record ||
         IMAPLocalDraftMatchesSnapshot(folder, server, &queue, record) == FALSE)
        continue;

      LockMailListShared(localFolder->messages);
      ForEachMailNode(localFolder->messages, node)
      {
        if(strncmp(node->mail->MailFile, record->draftKey, 17) == 0)
        {
          mail = node->mail;
          matches++;
        }
      }
      UnlockMailList(localFolder->messages);
      if(matches == 1)
        result = mail;
    }
    FreeIMAPUploadQueue(&queue);
  }
  FreeIMAPUIDMappings(&state);
  return result;
}

static BOOL IMAPLocalDraftAbsentOnDisk(const struct Folder *folder, const char *draftKey,
                                       BOOL *absent)
{
  APTR context;
  struct ExamineData *ed;
  LONG error;

  *absent = FALSE;
  if((context = ObtainDirContextTags(EX_StringName, (IPTR)folder->Fullpath,
                                     EX_DataFields, EXF_TYPE|EXF_NAME, TAG_DONE)) == NULL)
    return FALSE;
  while((ed = ExamineDir(context)) != NULL)
  {
    const char *name = ed->Name;

    // A staging file cannot be associated with a draft until it is installed.
    if(strncmp(name, DRAFT_SAVE_TEMP_PREFIX, sizeof(DRAFT_SAVE_TEMP_PREFIX) - 1) == 0 ||
       strncmp(name, draftKey, 17) == 0 ||
       (strncmp(name, DRAFT_SAVE_BACKUP_PREFIX, sizeof(DRAFT_SAVE_BACKUP_PREFIX) - 1) == 0 &&
        strncmp(name + sizeof(DRAFT_SAVE_BACKUP_PREFIX) - 1, draftKey, 17) == 0))
      break;
  }
  error = ed != NULL ? 0 : IoErr();
  *absent = ed == NULL;
  ReleaseDirContext(context);
  if(error != 0 && error != ERROR_NO_MORE_ENTRIES)
    return FALSE;
  return TRUE;
}

static BOOL CleanAbsentIMAPFinalDraftSnapshot(struct IMAPSyncRequest *request)
{
  struct IMAPUploadQueue queue;
  struct IMAPUploadRecord **link;
  struct IMAPUploadRecord *record;
  struct Folder *localFolder;
  struct MailNode *node;
  struct Mail *mail = NULL;
  char snapshotPath[SIZE_PATHFILE];
  char localPath[SIZE_PATHFILE];
  char unpackedPath[SIZE_PATHFILE];
  char mailFile[SIZE_MFILE];
  char *sourcePath = NULL;
  FILE *localFile = NULL;
  FILE *snapshotFile = NULL;
  unsigned int matches = 0;
  BOOL unpacked = FALSE;
  BOOL same = FALSE;
  BOOL result = TRUE;
  BOOL exists;
  BOOL absent;

  if(request == NULL || request->lock == NULL || request->lockedFolder == NULL ||
     request->lockedFolder->imapIconType != FT_DRAFTS ||
     request->uid == 0 || request->uidValidity == 0 ||
     request->uidValidity != request->selectedUidValidity ||
     request->state.uidValidity != request->selectedUidValidity ||
     LoadIMAPDraftUploadQueue(request->lockedFolder, request->server,
                              request->mailbox, &queue) == FALSE)
    return FALSE;
  for(link = &queue.records; *link != NULL; link = &(*link)->next)
    if(strcmp((*link)->filenameKey, request->draftSnapshotKey) == 0)
      break;
  record = *link;
  if(record == NULL || !IsFinalIMAPDraftSnapshot(&queue, record, request->uidValidity) ||
     record->uid != request->uid)
    goto out;
  if(GetIMAPDraftSnapshotPath(request->lockedFolder, request->server, &queue,
                              record->filenameKey, snapshotPath, sizeof(snapshotPath)) == FALSE)
  {
    result = FALSE;
    goto out;
  }

  localFolder = FO_GetFolderByType(FT_DRAFTS, NULL);
  if(localFolder == NULL || localFolder == request->lockedFolder)
    goto out;
  if(MA_GetIndex(localFolder) == FALSE)
  {
    result = FALSE;
    goto out;
  }
  LockMailListShared(localFolder->messages);
  ForEachMailNode(localFolder->messages, node)
    if(strncmp(node->mail->MailFile, record->draftKey, 17) == 0)
    {
      mail = node->mail;
      matches++;
    }
  if(matches == 1 && mail->Folder == localFolder)
    ReferenceMail(mail);
  else
    mail = NULL;
  UnlockMailList(localFolder->messages);
  if(matches == 0)
  {
    if(IMAPLocalDraftAbsentOnDisk(localFolder, record->draftKey, &absent) == FALSE)
    {
      result = FALSE;
      goto out;
    }
    if(absent == FALSE || FO_GetFolderByType(FT_DRAFTS, NULL) != localFolder)
      goto out;

    record->phase = IMAP_UPLOAD_CANCELLED;
    record->uid = 0;
    record->uidValidity = 0;
    if(SaveIMAPUploadQueue(request->lockedFolder, request->server, &queue) == FALSE ||
       CleanCancelledIMAPDraftSnapshots(request->lockedFolder, &queue, record->draftKey) == FALSE)
      result = FALSE;
    goto out;
  }
  if(mail == NULL)
    goto out;

  strlcpy(mailFile, mail->MailFile, sizeof(mailFile));
  GetMailFile(localPath, sizeof(localPath), localFolder, mail);
  if((sourcePath = StartUnpack(localPath, unpackedPath, localFolder)) == NULL)
  {
    result = FALSE;
    goto out;
  }
  unpacked = strcmp(localPath, sourcePath) != 0;
  if((localFile = fopen(sourcePath, "rb")) == NULL ||
     (snapshotFile = fopen(snapshotPath, "rb")) == NULL)
  {
    result = FALSE;
    goto out;
  }
  same = IMAPFilesMatch(localFile, snapshotFile);
  if(fclose(localFile) != 0)
    result = FALSE;
  localFile = NULL;
  if(fclose(snapshotFile) != 0)
    result = FALSE;
  snapshotFile = NULL;
  if(result == FALSE)
    goto out;
  if(same == FALSE)
  {
    W(DBF_NET, "local draft differs from its final IMAP snapshot or could not be compared");
    goto out;
  }
  if(FO_GetFolderByType(FT_DRAFTS, NULL) != localFolder ||
     mail->Folder != localFolder || MailExists(mail, localFolder) == FALSE ||
     strcmp(mailFile, mail->MailFile) != 0)
    goto out;

  *link = record->next;
  record->next = NULL;
  if(SaveIMAPUploadQueue(request->lockedFolder, request->server, &queue) == FALSE)
  {
    record->next = queue.records;
    queue.records = record;
    result = FALSE;
    goto out;
  }
  if(DeleteFile(snapshotPath) == DOSFALSE &&
     (IMAPLocalFileExists(snapshotPath, &exists) == FALSE || exists == TRUE))
  {
    record->next = queue.records;
    queue.records = record;
    if(SaveIMAPUploadQueue(request->lockedFolder, request->server, &queue) == FALSE)
      W(DBF_NET, "could not retain an IMAP draft snapshot after cleanup failure");
    result = FALSE;
    goto out;
  }
  free(record);

out:
  if(localFile != NULL && fclose(localFile) != 0)
    result = FALSE;
  if(snapshotFile != NULL && fclose(snapshotFile) != 0)
    result = FALSE;
  if(unpacked)
    FinishUnpack(sourcePath);
  if(mail != NULL)
    DereferenceMail(mail);
  FreeIMAPUploadQueue(&queue);
  return result;
}

// All operations in this function are performed on the main thread.
int ProcessIMAPSyncRequest(struct IMAPSyncRequest *request)
{
  struct Folder *folder;
  struct IMAPSyncLock *lock;
  char key[SIZE_PATHFILE];
  char name[SIZE_NAME];

  if(request->operation == IMAP_SYNC_MOVE_END)
  {
    struct IMAPDeleteBatch **link = &imapActiveMoves;
    while(*link != NULL)
    {
      if(*link == request->activeMove)
      {
        struct IMAPDeleteBatch *finished = *link;
        *link = finished->nextActive;
        request->activeMove = NULL;
        free(finished);
        return TRUE;
      }
      link = &(*link)->nextActive;
    }
    return FALSE;
  }

  if(request->operation == IMAP_SYNC_END)
  {
    BOOL released = request->lock == NULL && request->trashLock == NULL ? FALSE : TRUE;
    struct IMAPSyncLock **link;

    link = &imapSyncLocks;
    while(*link != NULL)
    {
      if(*link == request->lock || *link == request->trashLock)
      {
        lock = *link;
        *link = lock->next;
        free(lock);
        if(lock == request->lock)
          request->lock = NULL;
        if(lock == request->trashLock)
          request->trashLock = NULL;
      }
      else
        link = &(*link)->next;
    }
    FreeIMAPUIDMappings(&request->state);
    CloseTempFile(request->sentFile);
    request->sentFile = NULL;
    CloseTempFile(request->comparisonFile);
    request->comparisonFile = NULL;
    request->lockedFolder = NULL;
    return released && request->lock == NULL && request->trashLock == NULL;
  }

  if(request->operation == IMAP_SYNC_BEGIN && request->sentDraftCleanup == TRUE &&
     request->folderID == 0)
  {
    struct FolderNode *node;
    unsigned int matches = 0;

    folder = NULL;
    BuildIMAPFolderNames(request->server, "", key, sizeof(key), name, sizeof(name));
    LockFolderListShared(G->folders);
    ForEachFolderNode(G->folders, node)
      if(node->folder != NULL && !isGroupFolder(node->folder) &&
         strcmp(node->folder->imapAccountKey, key) == 0 &&
         strcmp(node->folder->imapMailbox, request->mailbox) == 0)
      {
        folder = node->folder;
        matches++;
      }
    UnlockFolderList(G->folders);
    if(matches != 1 || folder->imapIconType != FT_DRAFTS)
      return FALSE;
  }
  else if((request->operation == IMAP_SYNC_BEGIN || request->operation == IMAP_SYNC_DELETE_BEGIN) &&
     request->folderID == 0)
    folder = (struct Folder *)DoMethod(G->App, MUIM_YAMApplication_EnsureIMAPFolder,
                                      request->server, request->mailbox, request->delimiter, request->kind);
  else
    folder = FindFolderByID(G->folders, request->folderID);

  if(folder == NULL || folder->ID == 0)
    return FALSE;

  BuildIMAPFolderNames(request->server, "", key, sizeof(key), name, sizeof(name));
  if(strcmp(folder->imapAccountKey, key) != 0 ||
     strcmp(folder->imapMailbox, request->mailbox) != 0)
    return FALSE;

  if(request->operation == IMAP_SYNC_BEGIN || request->operation == IMAP_SYNC_DELETE_BEGIN)
  {
    if(folder->imapEditing)
      return IMAP_SYNC_BUSY;

    if(folder->imapSyncGeneration == 0)
    {
      if(++imapSyncGeneration == 0)
        ++imapSyncGeneration;
      folder->imapSyncGeneration = imapSyncGeneration;
    }

    for(lock = imapSyncLocks; lock != NULL; lock = lock->next)
      if(lock->folderID == folder->ID && lock->generation == folder->imapSyncGeneration)
        return IMAP_SYNC_BUSY;

    if(LoadIMAPSyncState(request->server, request->mailbox, folder, &request->state) == FALSE ||
       LoadIMAPUIDMap(folder, &request->state) == FALSE ||
       (lock = calloc(1, sizeof(*lock))) == NULL)
    {
      FreeIMAPUIDMappings(&request->state);
      return FALSE;
    }

    if(request->operation == IMAP_SYNC_DELETE_BEGIN)
    {
      struct Folder *trashFolder = FindFolderByID(G->folders, request->trashFolderID);
      struct IMAPSyncLock *trashLock;
      struct IMAPSyncLock *existingLock;
      struct IMAPSyncLock *sourceLock = lock;
      struct MailNode *mailNode;
      size_t i;

      if(request->deleteBatch == NULL || request->deleteBatch->count == 0 ||
         request->state.uidMapAvailable == FALSE || request->state.uidMapRebuilding == TRUE ||
         request->state.uidValidity == 0 || trashFolder == NULL || trashFolder == folder ||
         trashFolder->imapEditing ||
         (request->deleteBatch->manualMove == FALSE &&
          trashFolder != ResolveIMAPTrashFolder(request->server)) ||
         strcmp(trashFolder->imapAccountKey, key) != 0 ||
         strcmp(trashFolder->imapMailbox, folder->imapMailbox) == 0 ||
         strcmp(trashFolder->imapMailbox, request->deleteBatch->trashMailbox) != 0)
      {
        free(lock);
        FreeIMAPUIDMappings(&request->state);
        return FALSE;
      }

      if(MA_GetIndex(folder) == FALSE)
      {
        free(lock);
        FreeIMAPUIDMappings(&request->state);
        return FALSE;
      }

      if(trashFolder->imapSyncGeneration == 0)
      {
        if(++imapSyncGeneration == 0)
          ++imapSyncGeneration;
        trashFolder->imapSyncGeneration = imapSyncGeneration;
      }

      for(existingLock = imapSyncLocks; existingLock != NULL; existingLock = existingLock->next)
        if((existingLock->folderID == folder->ID && existingLock->generation == folder->imapSyncGeneration) ||
           (existingLock->folderID == trashFolder->ID && existingLock->generation == trashFolder->imapSyncGeneration))
        {
          free(sourceLock);
          FreeIMAPUIDMappings(&request->state);
          return IMAP_SYNC_BUSY;
        }

      for(i = 0; i < request->deleteBatch->count; i++)
      {
        struct IMAPUIDMapping *mapping;
        unsigned int matchingMappings = 0;
        unsigned int matchingMails = 0;
        BOOL movingMail = FALSE;
        char filenameKey[18];
        size_t j;

        strlcpy(filenameKey, request->deleteBatch->items[i].mailFile, sizeof(filenameKey));
        filenameKey[17] = '\0';
        for(mapping = request->state.uidMappings; mapping != NULL; mapping = mapping->next)
          if(strcmp(mapping->filenameKey, filenameKey) == 0)
          {
            matchingMappings++;
            request->deleteBatch->items[i].uid = mapping->uid;
          }
        for(j = 0; j < i; j++)
          if(request->deleteBatch->items[j].uid == request->deleteBatch->items[i].uid)
            matchingMappings = 2;

        LockMailListShared(folder->messages);
        ForEachMailNode(folder->messages, mailNode)
          if((request->deleteBatch->manualMove == TRUE &&
              strncmp(mailNode->mail->MailFile, filenameKey, 17) == 0) ||
             (request->deleteBatch->manualMove == FALSE &&
              strcmp(mailNode->mail->MailFile, request->deleteBatch->items[i].mailFile) == 0))
          {
            matchingMails++;
            if(IsIMAPMailMoveInProgress(mailNode->mail))
              movingMail = TRUE;
          }
        UnlockMailList(folder->messages);

        if(movingMail)
        {
          free(sourceLock);
          FreeIMAPUIDMappings(&request->state);
          return IMAP_SYNC_BUSY;
        }

        if(matchingMappings != 1 || matchingMails != 1)
        {
          free(sourceLock);
          FreeIMAPUIDMappings(&request->state);
          return FALSE;
        }
      }

      if((trashLock = calloc(1, sizeof(*trashLock))) == NULL)
      {
        free(sourceLock);
        FreeIMAPUIDMappings(&request->state);
        return FALSE;
      }

      if(request->deleteBatch->manualMove == TRUE)
      {
        size_t size = sizeof(*request->deleteBatch) +
                      (request->deleteBatch->count - 1) * sizeof(request->deleteBatch->items[0]);
        request->activeMove = malloc(size);
        if(request->activeMove == NULL)
        {
          free(trashLock);
          free(sourceLock);
          FreeIMAPUIDMappings(&request->state);
          return FALSE;
        }
        memcpy(request->activeMove, request->deleteBatch, size);
      }

      request->folderID = folder->ID;
      request->trashFolderID = trashFolder->ID;
      request->folderGeneration = folder->imapSyncGeneration;
      sourceLock->folderID = folder->ID;
      sourceLock->generation = folder->imapSyncGeneration;
      sourceLock->next = imapSyncLocks;
      imapSyncLocks = sourceLock;
      request->lock = sourceLock;

      request->trashLock = trashLock;
      trashLock->folderID = trashFolder->ID;
      trashLock->generation = trashFolder->imapSyncGeneration;
      trashLock->next = imapSyncLocks;
      imapSyncLocks = trashLock;
      if(request->deleteBatch->manualMove == TRUE)
      {
        request->activeMove->nextActive = imapActiveMoves;
        imapActiveMoves = request->activeMove;
      }
      return TRUE;
    }

    request->folderID = folder->ID;
    request->folderGeneration = folder->imapSyncGeneration;
    request->lockedFolder = folder;
    lock->folderID = folder->ID;
    lock->generation = folder->imapSyncGeneration;
    lock->next = imapSyncLocks;
    imapSyncLocks = lock;
    request->lock = lock;
    return TRUE;
  }

  if(request->lock == NULL || folder->imapSyncGeneration != request->folderGeneration)
    return FALSE;

  if(request->operation == IMAP_SYNC_CLEAN_LOCAL_DRAFT_SNAPSHOT)
    return request->lockedFolder == folder && CleanAbsentIMAPFinalDraftSnapshot(request);

  if(request->operation == IMAP_SYNC_CLEAN_CANCELLED_DRAFT_SNAPSHOTS)
  {
    struct IMAPUploadQueue queue;
    BOOL result;

    if(request->lockedFolder != folder ||
       LoadIMAPDraftUploadQueue(folder, request->server, request->mailbox, &queue) == FALSE)
      return FALSE;
    result = CleanAllCancelledIMAPDraftSnapshots(folder, &queue);
    if(PruneCancelledIMAPDraftRecords(folder, request->server, &queue) == FALSE)
      result = FALSE;
    FreeIMAPUploadQueue(&queue);
    return result;
  }

  if(request->operation == IMAP_SYNC_LOCK_DISCARD_TRASH)
  {
    struct Folder *trashFolder = FindFolderByID(G->folders, request->trashFolderID);
    struct IMAPSyncLock *trashLock;
    struct IMAPSyncLock *existing;

    if(request->lockedFolder != folder || request->trashLock != NULL ||
       request->lock->draftUpload == FALSE ||
       strcmp(request->lock->uploadKey, request->draftDiscardKey) != 0 ||
       request->comparisonFile == NULL || request->uid == 0 || request->uidValidity == 0 ||
       trashFolder == NULL || trashFolder == folder || trashFolder->ID == 0 ||
       trashFolder != ResolveIMAPTrashFolder(request->server) || trashFolder->imapEditing ||
       request->discardTrashMailbox == NULL || request->discardTrashMailbox[0] == '\0' ||
       strcmp(trashFolder->imapAccountKey, key) != 0 ||
       strcmp(trashFolder->imapMailbox, request->discardTrashMailbox) != 0 ||
       strcmp(trashFolder->imapMailbox, request->mailbox) == 0)
      return FALSE;
    if(trashFolder->imapSyncGeneration == 0)
    {
      if(++imapSyncGeneration == 0)
        ++imapSyncGeneration;
      trashFolder->imapSyncGeneration = imapSyncGeneration;
    }
    for(existing = imapSyncLocks; existing != NULL; existing = existing->next)
      if(existing->folderID == trashFolder->ID &&
         existing->generation == trashFolder->imapSyncGeneration)
        return IMAP_SYNC_BUSY;
    if((trashLock = calloc(1, sizeof(*trashLock))) == NULL)
      return FALSE;
    trashLock->folderID = trashFolder->ID;
    trashLock->generation = trashFolder->imapSyncGeneration;
    trashLock->next = imapSyncLocks;
    imapSyncLocks = trashLock;
    request->trashLock = trashLock;
    request->discardTrashDelimiter = trashFolder->imapDelimiter;
    return TRUE;
  }

  if(request->operation == IMAP_SYNC_MARK_DRAFT_MOVE)
  {
    struct IMAPUploadQueue queue;
    struct IMAPUploadRecord *record;
    struct Folder *trashFolder = FindFolderByID(G->folders, request->trashFolderID);
    BOOL result = FALSE;

    if(request->lockedFolder != folder || request->lock->draftUpload == FALSE ||
       strcmp(request->lock->uploadKey, request->draftDiscardKey) != 0 ||
       request->comparisonFile == NULL || request->trashLock == NULL ||
       trashFolder == NULL || trashFolder->ID != request->trashLock->folderID ||
       trashFolder->imapSyncGeneration != request->trashLock->generation ||
       trashFolder != ResolveIMAPTrashFolder(request->server) || trashFolder->imapEditing ||
       request->discardTrashMailbox == NULL ||
       strcmp(trashFolder->imapAccountKey, key) != 0 ||
       strcmp(trashFolder->imapMailbox, request->discardTrashMailbox) != 0 ||
       request->uid == 0 || request->uidValidity == 0 ||
       request->uidValidity != request->selectedUidValidity ||
       LoadIMAPDraftUploadQueue(folder, request->server, request->mailbox, &queue) == FALSE)
      return FALSE;
    for(record = queue.records; record != NULL; record = record->next)
      if(strcmp(record->filenameKey, request->draftSnapshotKey) == 0)
        break;
    if(record != NULL && strcmp(record->draftKey, request->draftDiscardKey) == 0 &&
       record->uid == request->uid && record->uidValidity == request->uidValidity)
      result = SaveUncertainIMAPDraftMove(folder, request->server, &queue, record, request);
    FreeIMAPUploadQueue(&queue);
    return result;
  }

  if(request->operation == IMAP_SYNC_FINISH_DRAFT_MOVE)
  {
    struct IMAPUploadQueue queue;
    struct IMAPUploadRecord *record;
    BOOL result = FALSE;

    if(request->lockedFolder != folder || request->lock->draftUpload == FALSE ||
       strcmp(request->lock->uploadKey, request->draftDiscardKey) != 0 ||
       request->trashLock == NULL || request->uid == 0 || request->uidValidity == 0 ||
       LoadIMAPDraftUploadQueue(folder, request->server, request->mailbox, &queue) == FALSE)
      return FALSE;
    for(record = queue.records; record != NULL; record = record->next)
      if(strcmp(record->filenameKey, request->draftSnapshotKey) == 0)
        break;
    if(record != NULL && strcmp(record->draftKey, request->draftDiscardKey) == 0 &&
       record->uid == request->uid && record->uidValidity == request->uidValidity)
      result = FinishIMAPDraftMove(folder, request->server, &queue, record, request);
    FreeIMAPUploadQueue(&queue);
    return result;
  }

  if(request->operation == IMAP_SYNC_PREPARE_SENT)
  {
    if(request->sentMail == NULL || request->sentMail->Folder != folder || request->sentFile != NULL)
      return FALSE;
    strlcpy(request->filenameKey, request->sentMail->MailFile, sizeof(request->filenameKey));
    request->statusFlags = request->sentMail->sflags;
    if(ValidIMAPUploadRecord(request->filenameKey, IMAP_UPLOAD_PENDING, 0, 0) == FALSE)
      return FALSE;
    strlcpy(request->lock->uploadKey, request->filenameKey, sizeof(request->lock->uploadKey));
    request->lock->draftUpload = FALSE;
    request->sentFile = PrepareIMAPSentMailFile(request->sentMail);
    if(request->sentFile != NULL &&
       (request->sentMail->Folder != folder ||
        strncmp(request->filenameKey, request->sentMail->MailFile, 17) != 0))
    {
      CloseTempFile(request->sentFile);
      request->sentFile = NULL;
    }
    if(request->sentFile == NULL)
      request->lock->uploadKey[0] = '\0';
    return request->sentFile != NULL;
  }

  if(request->operation == IMAP_SYNC_PREPARE_DRAFT)
  {
    struct IMAPUploadQueue queue;
    struct IMAPUploadRecord *record;
    struct IMAPUploadRecord *latest;
    struct IMAPUploadRecord *candidate;
    char snapshotPath[SIZE_PATHFILE];

    if(request->draftSnapshotKey[0] == '\0' || request->sentFile != NULL)
      return FALSE;
    if(LoadIMAPDraftUploadQueue(folder, request->server, request->mailbox, &queue) == FALSE)
      return FALSE;
    for(record = queue.records; record != NULL; record = record->next)
      if(strcmp(record->filenameKey, request->draftSnapshotKey) == 0)
        break;
    if(record != NULL && record->phase == IMAP_UPLOAD_CANCELLED)
    {
      FreeIMAPUploadQueue(&queue);
      return IMAP_SYNC_DRAFT_CANCELLED;
    }
    if(record == NULL || record->phase != IMAP_UPLOAD_PENDING ||
       GetIMAPDraftSnapshotPath(folder, request->server, &queue,
                                request->draftSnapshotKey, snapshotPath,
                                sizeof(snapshotPath)) == FALSE)
    {
      FreeIMAPUploadQueue(&queue);
      return FALSE;
    }
    latest = record;
    for(candidate = queue.records; candidate != NULL; candidate = candidate->next)
      if(strcmp(candidate->draftKey, record->draftKey) == 0 &&
         candidate->revision > latest->revision)
        latest = candidate;
    if(IMAPLocalDraftMatchesSnapshot(folder, request->server, &queue, latest) == FALSE)
    {
      W(DBF_NET, "local IMAP draft is missing or differs from its latest snapshot; upload held for recovery");
      FreeIMAPUploadQueue(&queue);
      return FALSE;
    }
    strlcpy(request->filenameKey, request->draftSnapshotKey, sizeof(request->filenameKey));
    strlcpy(request->lock->uploadKey, record->draftKey, sizeof(request->lock->uploadKey));
    request->lock->draftUpload = TRUE;
    request->delimiter = (char)folder->imapDelimiter;
    request->sentFile = PrepareIMAPDraftSnapshot(folder, snapshotPath);
    if(request->sentFile == NULL)
    {
      request->lock->uploadKey[0] = '\0';
      request->lock->draftUpload = FALSE;
    }
    FreeIMAPUploadQueue(&queue);
    return request->sentFile != NULL;
  }

  if(request->operation == IMAP_SYNC_PREPARE_DRAFT_DISCARD)
  {
    struct IMAPUploadQueue queue;
    const struct IMAPUploadRecord *candidate;
    const struct IMAPUploadRecord *latest;
    enum IMAPDraftDiscardStatus inspection;
    char snapshotPath[SIZE_PATHFILE];
    int result = FALSE;

    if(request->lockedFolder != folder || folder->imapIconType != FT_DRAFTS ||
       request->draftDiscardKey[0] == '\0' || request->comparisonFile != NULL ||
       request->lock->uploadKey[0] != '\0' ||
       LoadIMAPDraftUploadQueue(folder, request->server, request->mailbox, &queue) == FALSE)
      return FALSE;
    request->uid = 0;
    request->uidValidity = 0;
    inspection = InspectIMAPDraftDiscard(&queue, request->draftDiscardKey, &candidate, &latest);
    if(request->sentDraftCleanup == TRUE)
    {
      struct IMAPUploadRecord *record;
      struct Folder *trashFolder = ResolveIMAPTrashFolder(request->server);

      for(record = queue.records; record != NULL; record = record->next)
        if(strcmp(record->filenameKey, request->draftSnapshotKey) == 0)
          break;
      if(record == NULL ||
         IsUniqueConfirmedSentIMAPDraftSnapshot(&queue, request->draftDiscardKey,
                                                request->draftSnapshotKey, record) == FALSE ||
         trashFolder == NULL ||
         trashFolder == folder ||
         GetIMAPDraftSnapshotPath(folder, request->server, &queue,
                                  record->filenameKey, snapshotPath,
                                  sizeof(snapshotPath)) == FALSE ||
         (request->comparisonFile = PrepareIMAPDraftSnapshot(folder, snapshotPath)) == NULL)
        goto discardPrepareDone;

      request->trashFolderID = trashFolder->ID;
      strlcpy(request->resolvedTrashMailbox, trashFolder->imapMailbox,
              sizeof(request->resolvedTrashMailbox));
      request->discardTrashMailbox = request->resolvedTrashMailbox;
      request->uid = record->uid;
      request->uidValidity = record->uidValidity;
      strlcpy(request->draftSnapshotKey, record->filenameKey,
              sizeof(request->draftSnapshotKey));
      strlcpy(request->lock->uploadKey, request->draftDiscardKey,
              sizeof(request->lock->uploadKey));
      request->lock->draftUpload = TRUE;
      request->delimiter = (char)folder->imapDelimiter;
      result = TRUE;
      goto discardPrepareDone;
    }

    if(inspection == IMAP_DRAFT_DISCARD_NOT_FOUND ||
       inspection == IMAP_DRAFT_DISCARD_NO_REMOTE)
    {
      BOOL changed = FALSE;
      struct IMAPUploadRecord *record;
      for(record = queue.records; record != NULL; record = record->next)
        if(strcmp(record->draftKey, request->draftDiscardKey) == 0 &&
           record->phase == IMAP_UPLOAD_PENDING)
        {
          record->phase = IMAP_UPLOAD_CANCELLED;
          changed = TRUE;
        }
      if(changed && SaveIMAPUploadQueue(folder, request->server, &queue) == FALSE)
        goto discardPrepareDone;
    }
    if(inspection != IMAP_DRAFT_DISCARD_NO_REMOTE &&
       inspection != IMAP_DRAFT_DISCARD_CANDIDATE)
      goto discardPrepareDone;

    strlcpy(request->lock->uploadKey, request->draftDiscardKey,
            sizeof(request->lock->uploadKey));
    request->lock->draftUpload = TRUE;
    request->delimiter = (char)folder->imapDelimiter;
    if(inspection == IMAP_DRAFT_DISCARD_NO_REMOTE)
      result = IMAP_SYNC_DRAFT_DISCARD_NO_REMOTE;
    else if(GetIMAPDraftSnapshotPath(folder, request->server, &queue,
                                     candidate->filenameKey, snapshotPath,
                                     sizeof(snapshotPath)) == TRUE &&
            (request->comparisonFile = PrepareIMAPDraftSnapshot(folder, snapshotPath)) != NULL)
    {
      request->uid = candidate->uid;
      request->uidValidity = candidate->uidValidity;
      strlcpy(request->draftSnapshotKey, candidate->filenameKey,
              sizeof(request->draftSnapshotKey));
      result = TRUE;
    }

discardPrepareDone:
    if(result == FALSE)
    {
      request->lock->uploadKey[0] = '\0';
      request->lock->draftUpload = FALSE;
    }
    FreeIMAPUploadQueue(&queue);
    return result;
  }

  if(request->operation == IMAP_SYNC_PREPARE_DRAFT_COMPARE)
  {
    struct IMAPUploadQueue queue;
    struct IMAPUploadRecord *record;
    struct IMAPUploadRecord *predecessor;
    char snapshotPath[SIZE_PATHFILE];

    if(request->comparisonFile != NULL || request->filenameKey[0] == '\0' ||
       request->draftSnapshotKey[0] == '\0' || request->lock == NULL ||
       LoadIMAPDraftUploadQueue(folder, request->server, request->mailbox, &queue) == FALSE)
      return FALSE;
    for(record = queue.records; record != NULL; record = record->next)
      if(strcmp(record->filenameKey, request->draftSnapshotKey) == 0)
        break;
    for(predecessor = queue.records; predecessor != NULL; predecessor = predecessor->next)
      if(strcmp(predecessor->filenameKey, request->filenameKey) == 0)
        break;
    if(record == NULL || record->phase != IMAP_UPLOAD_PENDING ||
       predecessor == NULL || predecessor->phase != IMAP_UPLOAD_CONFIRMED ||
       strcmp(record->draftKey, predecessor->draftKey) != 0 ||
       record->previousRevision != predecessor->revision ||
       strcmp(request->lock->uploadKey, record->draftKey) != 0 ||
       GetIMAPDraftSnapshotPath(folder, request->server, &queue,
                                request->filenameKey, snapshotPath,
                                sizeof(snapshotPath)) == FALSE)
    {
      FreeIMAPUploadQueue(&queue);
      return FALSE;
    }

    request->comparisonFile = PrepareIMAPDraftSnapshot(folder, snapshotPath);
    FreeIMAPUploadQueue(&queue);
    return request->comparisonFile != NULL;
  }

  if(request->operation == IMAP_SYNC_UPLOAD_SELECTED)
  {
    if(request->selectedUidValidity == 0)
      return FALSE;
    if(request->state.uidValidity != request->selectedUidValidity)
    {
      FreeIMAPUIDMappings(&request->state);
      request->state.uidValidity = request->selectedUidValidity;
      request->state.lastUID = 0;
      request->state.uidMapRebuilding = TRUE;
      request->state.uidMapDirty = TRUE;
      if(SaveIMAPUIDMap(folder, &request->state) == FALSE ||
         SaveIMAPSyncState(&request->state, folder) == FALSE)
        return FALSE;
    }
    else if(request->state.uidMapAvailable == FALSE &&
            request->state.uidMapRebuilding == FALSE)
    {
      request->state.uidMapRebuilding = TRUE;
      request->state.uidMapDirty = TRUE;
      if(SaveIMAPUIDMap(folder, &request->state) == FALSE)
        return FALSE;
    }
    return TRUE;
  }

  if(request->operation == IMAP_SYNC_UPLOAD_CONFIRM_RETRY)
  {
    if(request->lock->uploadKey[0] == '\0' ||
       strcmp(request->lock->uploadKey, request->filenameKey) != 0 ||
       request->sentMail == NULL || request->sentMail->Folder != folder ||
       IMAPSentMailIsPresent(request->sentMail, folder) == FALSE)
      return FALSE;
    return MUI_Request(G->App, G->MA->GUI.WI, MUIF_NONE,
                       tr(MSG_MA_ConfirmReq), tr(MSG_YesNoReq2),
                       tr(MSG_CO_IMAP_SENT_UPLOAD_RETRY_CONFIRM)) != 0;
  }

  if(request->operation == IMAP_SYNC_UPLOAD_DRAFT_MAP)
  {
    struct IMAPUploadQueue queue;
    struct IMAPUploadRecord *record;
    struct IMAPUIDMapping *mapping;
    struct MailNode *node;
    struct Mail *mail = NULL;
    struct TempFile *localFile = NULL;
    struct TempFile *snapshotFile = NULL;
    char snapshotPath[SIZE_PATHFILE];
    BOOL result = FALSE;

    if(request->uid == 0 || request->uidValidity == 0 ||
       request->uidValidity != request->selectedUidValidity ||
       request->state.uidValidity != request->selectedUidValidity ||
       request->lock == NULL ||
       request->lock->uploadKey[0] == '\0' ||
       LoadIMAPDraftUploadQueue(folder, request->server, request->mailbox, &queue) == FALSE)
      return FALSE;
    for(record = queue.records; record != NULL; record = record->next)
      if(strcmp(record->filenameKey, request->draftSnapshotKey) == 0)
        break;
    if(record == NULL || record->phase != IMAP_UPLOAD_CONFIRMED ||
       record->uidValidity != request->uidValidity || record->uid != request->uid ||
       strcmp(request->lock->uploadKey, record->draftKey) != 0 ||
       GetIMAPDraftSnapshotPath(folder, request->server, &queue,
                                request->draftSnapshotKey, snapshotPath,
                                sizeof(snapshotPath)) == FALSE)
    {
      FreeIMAPUploadQueue(&queue);
      return FALSE;
    }

    if(request->state.uidMapAvailable == FALSE || request->state.uidMapRebuilding == TRUE)
    {
      W(DBF_NET, "skipping IMAP draft UID mapping while the UID map is rebuilding");
      FreeIMAPUploadQueue(&queue);
      return TRUE;
    }
    if(MA_GetIndex(folder) == FALSE)
    {
      FreeIMAPUploadQueue(&queue);
      return FALSE;
    }

    LockMailListShared(folder->messages);
    node = FindMailByFilename(folder->messages, record->draftKey);
    if(node != NULL)
      mail = node->mail;
    UnlockMailList(folder->messages);
    if(mail == NULL)
    {
      W(DBF_NET, "skipping IMAP draft UID mapping because its local draft is missing");
      FreeIMAPUploadQueue(&queue);
      return TRUE;
    }
    if(mail->Folder != folder || IsIMAPMailUploadInProgress(mail) == FALSE)
    {
      FreeIMAPUploadQueue(&queue);
      return FALSE;
    }
    request->statusFlags = mail->sflags;

    localFile = PrepareIMAPSentMailFile(mail);
    snapshotFile = PrepareIMAPDraftSnapshot(folder, snapshotPath);
    if(localFile == NULL || snapshotFile == NULL)
    {
      W(DBF_NET, "could not prepare local IMAP draft for UID mapping");
      goto draftMapCleanup;
    }
    if(IMAPFilesMatch(localFile->FP, snapshotFile->FP) == FALSE)
    {
      W(DBF_NET, "local IMAP draft changed since its uploaded snapshot; leaving the server copy unmapped");
      result = TRUE;
      goto draftMapCleanup;
    }

    mapping = FindIMAPUIDMapping(&request->state, request->uid);
    if(mapping != NULL && strcmp(mapping->filenameKey, record->draftKey) != 0)
    {
      W(DBF_NET, "skipping IMAP draft UID mapping because the UID is already mapped");
      result = TRUE;
      goto draftMapCleanup;
    }
    result = SetIMAPUIDMapping(&request->state, request->uid, record->draftKey,
                               GetIMAPStatusFlags(request->statusFlags)) &&
             SaveIMAPUIDMap(folder, &request->state);

draftMapCleanup:
    CloseTempFile(localFile);
    CloseTempFile(snapshotFile);
    FreeIMAPUploadQueue(&queue);
    return result;
  }

  if(request->operation == IMAP_SYNC_UPLOAD_MAP)
  {
    struct IMAPUIDMapping *mapping;
    char filenameKey[18];

    if(request->uid == 0 || request->uidValidity == 0 ||
       request->uidValidity != request->selectedUidValidity ||
       request->state.uidValidity != request->selectedUidValidity ||
       request->lock->uploadKey[0] == '\0' ||
       strcmp(request->lock->uploadKey, request->filenameKey) != 0 ||
       request->sentMail == NULL || request->sentMail->Folder != folder ||
       IMAPSentMailIsPresent(request->sentMail, folder) == FALSE)
      return FALSE;
    strlcpy(filenameKey, request->sentMail->MailFile, sizeof(filenameKey));
    if(strcmp(filenameKey, request->filenameKey) != 0)
      return FALSE;

    mapping = FindIMAPUIDMapping(&request->state, request->uid);
    if(mapping != NULL && strcmp(mapping->filenameKey, filenameKey) != 0)
      return FALSE;
    return SetIMAPUIDMapping(&request->state, request->uid, filenameKey,
                             GetIMAPStatusFlags(request->statusFlags)) &&
           SaveIMAPUIDMap(folder, &request->state);
  }

  if(request->operation == IMAP_SYNC_DELETE_COMPLETE)
  {
    struct Folder *trashFolder = FindFolderByID(G->folders, request->trashFolderID);
    struct MailNode *mailNode;
    struct Mail *mail = NULL;

    if(trashFolder == NULL || request->trashLock == NULL ||
       trashFolder->imapSyncGeneration != request->trashLock->generation ||
       trashFolder != ResolveIMAPTrashFolder(request->server) ||
       strcmp(trashFolder->imapAccountKey, key) != 0 ||
       request->deleteBatch == NULL || request->deleteItemIndex >= request->deleteBatch->count ||
       MA_GetIndex(folder) == FALSE || MA_GetIndex(trashFolder) == FALSE)
      return FALSE;

    LockMailListShared(folder->messages);
    ForEachMailNode(folder->messages, mailNode)
      if(strcmp(mailNode->mail->MailFile,
                request->deleteBatch->items[request->deleteItemIndex].mailFile) == 0)
      {
        mail = mailNode->mail;
        ReferenceMail(mail);
        break;
      }
    UnlockMailList(folder->messages);

    if(mail == NULL)
      return FALSE;

    MA_MoveCopy(mail, trashFolder, "delete", MVCPF_CLOSE_WINDOWS | MVCPF_CHECK_CONNECTIONS);
    {
      BOOL moved = mail->Folder == trashFolder;
      DereferenceMail(mail);
      return moved;
    }
  }

  if(request->operation == IMAP_SYNC_SAVE)
    return SaveIMAPSyncState(&request->state, folder);

  if(request->operation == IMAP_SYNC_SAVE_UID_MAP)
    return request->state.uidMapDirty ? SaveIMAPUIDMap(folder, &request->state) : TRUE;

  if(request->operation == IMAP_SYNC_REMOVE_LOCAL)
  {
    struct MailNode *node;
    struct Mail *mail = NULL;
    struct IMAPUploadQueue queue;
    struct IMAPUploadRecord *record;
    char mailPath[SIZE_PATHFILE];
    BOOL unresolvedUpload = FALSE;

    if(MA_GetIndex(folder) == FALSE)
      return FALSE;
    LockMailListShared(folder->messages);
    node = FindMailByFilename(folder->messages, request->filenameKey);
    if(node != NULL)
      mail = node->mail;
    UnlockMailList(folder->messages);
    if(mail == NULL)
      return TRUE;

    if(LoadIMAPUploadQueue(folder, request->server, request->mailbox, &queue) == FALSE)
      return FALSE;
    for(record = queue.records; record != NULL; record = record->next)
    {
      if(strcmp(record->filenameKey, request->filenameKey) == 0 &&
         record->phase != IMAP_UPLOAD_CONFIRMED)
      {
        unresolvedUpload = TRUE;
        break;
      }
    }
    FreeIMAPUploadQueue(&queue);
    if(unresolvedUpload == TRUE)
      return TRUE;

    if(LoadIMAPDraftUploadQueue(folder, request->server, request->mailbox, &queue) == FALSE)
      return FALSE;
    for(record = queue.records; record != NULL; record = record->next)
    {
      if(strcmp(record->draftKey, request->filenameKey) == 0 &&
         record->phase != IMAP_UPLOAD_CONFIRMED)
      {
        unresolvedUpload = TRUE;
        break;
      }
    }
    FreeIMAPUploadQueue(&queue);
    if(unresolvedUpload == TRUE)
      return TRUE;

    GetMailFile(mailPath, sizeof(mailPath), NULL, mail);
    if(DeleteFile(mailPath) == DOSFALSE && IoErr() != ERROR_OBJECT_NOT_FOUND)
    {
      W(DBF_NET, "failed to remove server-deleted mail '%s'", mailPath);
      return FALSE;
    }

    ReferenceMail(mail);
    if(folder == GetCurrentFolder() && C->EmbeddedReadPane == TRUE)
      DoMethod(G->MA->GUI.MN_EMBEDDEDREADPANE, MUIM_ReadMailGroup_Clear, MUIF_NONE);
    SetWriteMailDataMailRef(mail, NULL);
    RemoveMailFromFolder(mail, TRUE, TRUE);
    DereferenceMail(mail);
    DisplayStatistics(folder, TRUE);
    if(folder == GetCurrentFolder())
      MA_ChangeSelected(FALSE);
    return TRUE;
  }

  if(request->operation == IMAP_SYNC_RECONCILE)
  {
    struct MailNode *node;
    struct Mail *mail = NULL;
    char mailPath[SIZE_PATHFILE];
    BOOL exists;

    if(MA_GetIndex(folder) == FALSE)
      return FALSE;
    LockMailListShared(folder->messages);
    node = FindMailByFilename(folder->messages, request->filenameKey);
    if(node != NULL)
      mail = node->mail;
    UnlockMailList(folder->messages);

    request->foundMail = mail != NULL;
    if(mail == NULL)
      return TRUE;

    GetMailFile(mailPath, sizeof(mailPath), NULL, mail);
    if(IMAPLocalFileExists(mailPath, &exists) == FALSE)
      return FALSE;
    if(exists == FALSE)
    {
      request->foundMail = FALSE;
      return TRUE;
    }
    if(IsIMAPJunkFolder(request->server, folder) &&
       !hasStatusSpam(mail) && !hasStatusHam(mail))
      MA_ChangeMailStatusFromIMAP(mail, SFLAG_AUTOSPAM, 0);
    request->localFlags = GetIMAPStatusFlags(mail->sflags);
    // Only copy server changes when the local status still matches the last sync.
    if(request->localFlags == request->baselineFlags)
    {
      if(request->serverFlags != request->baselineFlags)
        SetYAMStatusFromIMAPFlags(mail, request->serverFlags);
      request->localFlags = GetIMAPStatusFlags(mail->sflags);
    }
    return TRUE;
  }

  if(request->operation == IMAP_SYNC_DELIVER)
  {
    char mailPath[SIZE_PATHFILE] = "";
    struct ExtendedMail *email = NULL;
    FILE *destination;
    BOOL fileCreated = FALSE;
    BOOL copied;
    BOOL result = FALSE;
    char oldKey[sizeof(request->filenameKey)];

    strlcpy(oldKey, request->filenameKey, sizeof(oldKey));

    if(MA_GetIndex(folder) == FALSE ||
       MA_NewMailFile(folder, mailPath, sizeof(mailPath)) == FALSE ||
       (destination = fopen(mailPath, "wb")) == NULL)
      goto deliveryCleanup;

    fileCreated = TRUE;
    copied = CopyFile(NULL, destination, request->tempPath, NULL);
    if(fclose(destination) != 0)
      copied = FALSE;
    if(copied == FALSE || (email = MA_ExamineMail(folder, FilePart(mailPath), FALSE)) == NULL)
      goto deliveryCleanup;

    if(request->restoreMissing == TRUE)
    {
      struct MailNode *node;
      struct Mail *mail = NULL;
      char existingPath[SIZE_PATHFILE];
      BOOL exists;

      LockMailListShared(folder->messages);
      node = FindMailByFilename(folder->messages, oldKey);
      if(node != NULL)
        mail = node->mail;
      UnlockMailList(folder->messages);
      if(mail != NULL)
      {
        GetMailFile(existingPath, sizeof(existingPath), NULL, mail);
        if(IMAPLocalFileExists(existingPath, &exists) == FALSE || exists == TRUE ||
           Rename(mailPath, existingPath) == DOSFALSE)
          goto deliveryCleanup;
        fileCreated = FALSE;
        result = TRUE;
        goto deliveryCleanup;
      }
    }

    if(email->messageID != NULL && email->messageID[0] != '\0')
    {
      struct Mail *existing = FindMailByMsgID(folder, email->messageID);
      if(existing != NULL)
      {
        struct IMAPUploadQueue queue;
        struct IMAPUploadRecord *record;
        BOOL uploadCopy = FALSE;

        if(LoadIMAPUploadQueue(folder, request->server, request->mailbox, &queue) == FALSE)
          goto deliveryCleanup;
        for(record = queue.records; record != NULL; record = record->next)
        {
          if(strncmp(record->filenameKey, existing->MailFile, 17) == 0)
          {
            uploadCopy = TRUE;
            break;
          }
        }
        FreeIMAPUploadQueue(&queue);
        if(LoadIMAPDraftUploadQueue(folder, request->server, request->mailbox, &queue) == FALSE)
          goto deliveryCleanup;
        for(record = queue.records; record != NULL; record = record->next)
        {
          if(strcmp(record->draftKey, existing->MailFile) == 0)
          {
            uploadCopy = TRUE;
            break;
          }
        }
        FreeIMAPUploadQueue(&queue);

        // Message-ID alone cannot identify a queued, mapped, or unverified local copy.
        if(uploadCopy == FALSE && request->state.uidMapRebuilding == FALSE &&
           FindIMAPFilenameMapping(&request->state, existing->MailFile) == NULL)
        {
          strlcpy(request->filenameKey, existing->MailFile, sizeof(request->filenameKey));
          request->filenameKey[17] = '\0';
          result = SetIMAPUIDMapping(&request->state, request->uid, request->filenameKey,
                                     request->restoreMissing ? request->baselineFlags :
                                     GetIMAPStatusFlags(request->statusFlags));
          goto deliveryCleanup;
        }
      }
    }

    {
      struct Mail *mail = CloneMail(&email->Mail);
      if(mail == NULL)
        goto deliveryCleanup;
      mail->Folder = folder;
      GetSysTimeUTC(&mail->transDate);
      mail->sflags = request->statusFlags;
      if(IsIMAPJunkFolder(request->server, folder) &&
         !hasStatusSpam(mail) && !hasStatusHam(mail))
        setFlag(mail->sflags, SFLAG_AUTOSPAM);
      if(request->markAsNew == TRUE && (request->statusFlags & SFLAG_READ) == 0)
        setFlag(mail->sflags, SFLAG_NEW);
      if(MA_UpdateMailFile(mail) == FALSE)
      {
        FreeMail(mail);
        goto deliveryCleanup;
      }
      AddPath(mailPath, folder->Fullpath, mail->MailFile, sizeof(mailPath));
      if(AddMailToFolder(mail, folder) == FALSE)
      {
        FreeMail(mail);
        goto deliveryCleanup;
      }
      if(folder == GetCurrentFolder())
        DoMethod(G->MA->GUI.PG_MAILLIST, MUIM_NList_InsertSingle, mail, MUIV_NList_Insert_Sorted);
      DisplayStatistics(folder, TRUE);
      strlcpy(request->filenameKey, mail->MailFile, sizeof(request->filenameKey));
      request->filenameKey[17] = '\0';
      if(SetIMAPUIDMapping(&request->state, request->uid, request->filenameKey,
                           request->restoreMissing ? request->baselineFlags :
                           GetIMAPStatusFlags(request->statusFlags)) == FALSE)
      {
        fileCreated = FALSE;
        goto deliveryCleanup;
      }
      fileCreated = FALSE;
      result = TRUE;
      request->newlyImported = TRUE;
    }

deliveryCleanup:
    if(email != NULL)
      MA_FreeEMailStruct(email);
    if(fileCreated && DeleteFile(mailPath) == DOSFALSE)
      result = FALSE;
    if(result == TRUE && request->restoreMissing == TRUE && strcmp(oldKey, request->filenameKey) != 0)
    {
      struct IMAPUIDMapping *mapping;
      for(mapping = request->state.uidMappings; mapping != NULL; mapping = mapping->next)
      {
        if(strcmp(mapping->filenameKey, oldKey) == 0)
        {
          strlcpy(mapping->filenameKey, request->filenameKey, sizeof(mapping->filenameKey));
          request->state.uidMapDirty = TRUE;
        }
      }
    }
    if(result == FALSE)
      setFlag(folder->Flags, FOFL_MODIFY);
    return result;
  }

  return FALSE;
}

static IPTR SendIMAPSyncRequest(struct IMAPSyncRequest *request, enum IMAPSyncOperation operation)
{
  request->operation = operation;
  return PushMethodOnStackWait(G->App, 2, MUIM_YAMApplication_ProcessIMAPSyncRequest, request);
}

// The caller must retain the mail and keep the server configuration stable.
static enum IMAPUploadExecutionStatus UploadIMAPSentMailInternal(
    struct MailServerNode *server, const char *mailbox, int folderID,
    const struct Mail *mail, struct IMAPAppendResult *result, BOOL *cleanupSucceeded,
    BOOL allowRecordedRetry)
{
  struct IMAPSyncRequest request;
  enum IMAPUploadExecutionStatus execution = IMAP_UPLOAD_EXECUTION_ERROR;
  IPTR beginResult;

  if(result == NULL || cleanupSucceeded == NULL)
    return execution;
  *cleanupSucceeded = TRUE;
  result->status = IMAP_APPEND_NOT_ATTEMPTED;
  result->uidValidity = 0;
  result->uid = 0;
  if(server == NULL || mailbox == NULL || mailbox[0] == '\0' || folderID == 0 || mail == NULL)
    return execution;

  memset(&request, 0, sizeof(request));
  request.server = server;
  request.mailbox = mailbox;
  request.folderID = folderID;
  request.sentMail = mail;
  request.allowRecordedRetry = allowRecordedRetry;
  beginResult = SendIMAPSyncRequest(&request, IMAP_SYNC_BEGIN);
  if(beginResult == IMAP_SYNC_BUSY)
    return IMAP_UPLOAD_FOLDER_BUSY;
  if(beginResult != TRUE)
    return execution;

  execution = IMAP_UPLOAD_PREPARATION_ERROR;
  if(SendIMAPSyncRequest(&request, IMAP_SYNC_PREPARE_SENT) == TRUE &&
     request.lockedFolder != NULL && request.sentFile != NULL)
  {
    if(allowRecordedRetry == FALSE && request.state.uidMapAvailable == TRUE &&
       FindIMAPFilenameMapping(&request.state, request.filenameKey) != NULL)
      execution = IMAP_UPLOAD_ALREADY_RECORDED;
    else
      execution = ExecuteIMAPSentUpload(&request, server, mailbox, result);
  }

  *cleanupSucceeded = SendIMAPSyncRequest(&request, IMAP_SYNC_END) == TRUE;
  return execution;
}

enum IMAPUploadExecutionStatus UploadIMAPSentMail(
    struct MailServerNode *server, const char *mailbox, int folderID,
    const struct Mail *mail, struct IMAPAppendResult *result, BOOL *cleanupSucceeded)
{
  return UploadIMAPSentMailInternal(server, mailbox, folderID, mail, result,
                                    cleanupSucceeded, FALSE);
}

enum IMAPUploadExecutionStatus RetryIMAPSentMail(
    struct MailServerNode *server, const char *mailbox, int folderID,
    const struct Mail *mail, struct IMAPAppendResult *result, BOOL *cleanupSucceeded)
{
  return UploadIMAPSentMailInternal(server, mailbox, folderID, mail, result,
                                    cleanupSucceeded, TRUE);
}

enum IMAPUploadExecutionStatus UploadIMAPDraftMail(
    struct MailServerNode *server, const char *mailbox, int folderID,
    const char *snapshotKey, struct IMAPAppendResult *result, BOOL *cleanupSucceeded)
{
  struct IMAPSyncRequest request;
  enum IMAPUploadExecutionStatus execution = IMAP_UPLOAD_EXECUTION_ERROR;
  IPTR beginResult;
  IPTR prepareResult;

  if(result == NULL || cleanupSucceeded == NULL)
    return execution;
  *cleanupSucceeded = TRUE;
  result->status = IMAP_APPEND_NOT_ATTEMPTED;
  result->uidValidity = 0;
  result->uid = 0;
  if(server == NULL || mailbox == NULL || mailbox[0] == '\0' ||
     folderID == 0 || snapshotKey == NULL || snapshotKey[0] == '\0')
    return execution;

  // Draft upload is paused until snapshot preparation and conflict handling are safe.
  if(IMAP_DRAFT_UPLOADS_ENABLED == FALSE)
  {
    W(DBF_NET, "IMAP draft upload is temporarily unavailable");
    return IMAP_UPLOAD_PREPARATION_ERROR;
  }

  memset(&request, 0, sizeof(request));
  request.server = server;
  request.mailbox = mailbox;
  request.folderID = folderID;
  strlcpy(request.draftSnapshotKey, snapshotKey, sizeof(request.draftSnapshotKey));

  beginResult = SendIMAPSyncRequest(&request, IMAP_SYNC_BEGIN);
  if(beginResult == IMAP_SYNC_BUSY)
    return IMAP_UPLOAD_FOLDER_BUSY;
  if(beginResult != TRUE)
    return execution;

  execution = IMAP_UPLOAD_PREPARATION_ERROR;
  prepareResult = SendIMAPSyncRequest(&request, IMAP_SYNC_PREPARE_DRAFT);
  if(prepareResult == IMAP_SYNC_DRAFT_CANCELLED)
    execution = IMAP_UPLOAD_EXECUTION_CANCELLED;
  else if(prepareResult == TRUE &&
     request.lockedFolder != NULL && request.sentFile != NULL)
    execution = ExecuteIMAPDraftUpload(&request, server, mailbox, result);

  *cleanupSucceeded = SendIMAPSyncRequest(&request, IMAP_SYNC_END) == TRUE;
  if(*cleanupSucceeded == TRUE && execution == IMAP_UPLOAD_EXECUTION_FINISHED &&
     result->status == IMAP_APPEND_CONFIRMED &&
     SyncIMAPFolder(server, mailbox, request.delimiter, folderID) != TRUE)
    W(DBF_NET, "could not refresh IMAP drafts after a confirmed upload");
  return execution;
}

struct IMAPPendingDraft
{
  char key[18];
  unsigned long revision;
};

static int ComparePendingIMAPDrafts(const void *left, const void *right)
{
  const struct IMAPPendingDraft *a = left;
  const struct IMAPPendingDraft *b = right;

  if(a->revision < b->revision)
    return -1;
  if(a->revision > b->revision)
    return 1;
  return strcmp(a->key, b->key);
}

enum IMAPUploadExecutionStatus ProcessPendingIMAPDraftUploads(
    struct MailServerNode *server, const char *mailbox, int folderID)
{
  struct IMAPSyncRequest request;
  struct IMAPUploadQueue queue;
  struct IMAPUploadRecord *record;
  struct IMAPPendingDraft *pending = NULL;
  size_t count = 0;
  size_t i;
  IPTR beginResult;
  enum IMAPUploadExecutionStatus execution = IMAP_UPLOAD_EXECUTION_FINISHED;

  if(server == NULL || mailbox == NULL || mailbox[0] == '\0' || folderID == 0)
    return IMAP_UPLOAD_EXECUTION_ERROR;

  if(IMAP_DRAFT_UPLOADS_ENABLED == FALSE)
  {
    W(DBF_NET, "pending IMAP draft uploads are temporarily unavailable");
    return IMAP_UPLOAD_PREPARATION_ERROR;
  }

  memset(&request, 0, sizeof(request));
  request.server = server;
  request.mailbox = mailbox;
  request.folderID = folderID;
  beginResult = SendIMAPSyncRequest(&request, IMAP_SYNC_BEGIN);
  if(beginResult == IMAP_SYNC_BUSY)
    return IMAP_UPLOAD_FOLDER_BUSY;
  if(beginResult != TRUE)
    return IMAP_UPLOAD_EXECUTION_ERROR;

  if(SendIMAPSyncRequest(&request, IMAP_SYNC_CLEAN_CANCELLED_DRAFT_SNAPSHOTS) != TRUE)
    W(DBF_NET, "could not retry cancelled IMAP draft snapshot cleanup");

  if(LoadIMAPDraftUploadQueue(request.lockedFolder, server, mailbox, &queue) == TRUE)
  {
    for(record = queue.records; record != NULL; record = record->next)
      if(record->phase == IMAP_UPLOAD_CONFIRMED)
      {
        struct IMAPUploadRecord *newer;

        for(newer = queue.records; newer != NULL; newer = newer->next)
          if(strcmp(newer->draftKey, record->draftKey) == 0 &&
             newer->phase == IMAP_UPLOAD_CONFIRMED &&
             newer->revision > record->revision)
            break;
        if(newer == NULL &&
           PruneConfirmedIMAPDraftHistory(&request, &queue, record, FALSE) == FALSE)
          W(DBF_NET, "could not retry IMAP draft snapshot cleanup");
      }

    for(record = queue.records; record != NULL; record = record->next)
      if(record->phase == IMAP_UPLOAD_PENDING)
      {
        if(count == (size_t)-1 / sizeof(*pending))
        {
          W(DBF_NET, "too many pending IMAP draft uploads");
          execution = IMAP_UPLOAD_EXECUTION_ERROR;
          break;
        }
        count++;
      }
    if(execution == IMAP_UPLOAD_EXECUTION_FINISHED && count != 0)
    {
      if((pending = malloc(count * sizeof(*pending))) == NULL)
      {
        W(DBF_NET, "could not allocate the pending IMAP draft list");
        execution = IMAP_UPLOAD_EXECUTION_ERROR;
      }
      else
      {
        i = 0;
        for(record = queue.records; record != NULL; record = record->next)
          if(record->phase == IMAP_UPLOAD_PENDING)
          {
            strlcpy(pending[i].key, record->filenameKey, sizeof(pending[i].key));
            pending[i++].revision = record->revision;
          }
      }
    }
    FreeIMAPUploadQueue(&queue);
  }
  else
  {
    W(DBF_NET, "could not load the IMAP draft upload journal");
    execution = IMAP_UPLOAD_EXECUTION_ERROR;
  }

  if(SendIMAPSyncRequest(&request, IMAP_SYNC_END) != TRUE)
  {
    W(DBF_NET, "could not release the IMAP draft folder lock");
    execution = IMAP_UPLOAD_FINAL_STATE_ERROR;
  }

  if(execution == IMAP_UPLOAD_EXECUTION_FINISHED && count != 0)
  {
    qsort(pending, count, sizeof(*pending), ComparePendingIMAPDrafts);
    for(i = 0; i < count; i++)
    {
      struct IMAPAppendResult result;
      BOOL cleaned = TRUE;
      enum IMAPUploadExecutionStatus current =
          UploadIMAPDraftMail(server, mailbox, folderID, pending[i].key, &result, &cleaned);
      if(cleaned == TRUE && (current == IMAP_UPLOAD_EXECUTION_CANCELLED ||
                             current == IMAP_UPLOAD_ALREADY_RECORDED ||
                             current == IMAP_UPLOAD_FOLDER_BUSY))
        continue;
      if(current == IMAP_UPLOAD_EXECUTION_FINISHED &&
         (result.status == IMAP_APPEND_UNKNOWN || result.status == IMAP_APPEND_REJECTED))
        current = IMAP_UPLOAD_EXECUTION_ERROR;
      if(cleaned == FALSE || current != IMAP_UPLOAD_EXECUTION_FINISHED)
        W(DBF_NET, "IMAP draft upload failed or could not be cleaned up");
      if(cleaned == FALSE || current == IMAP_UPLOAD_FINAL_STATE_ERROR)
      {
        execution = IMAP_UPLOAD_FINAL_STATE_ERROR;
        break;
      }
      else if(execution == IMAP_UPLOAD_EXECUTION_FINISHED &&
              current != IMAP_UPLOAD_EXECUTION_FINISHED)
        execution = current;
    }
  }
  free(pending);
  return execution;
}

static BOOL
ReconcileIMAPStatus(struct Connection *conn, int *commandNumber,
                    struct IMAPSyncRequest *request, struct IMAPUIDMapping *mapping,
                    const unsigned int serverFlags);

BOOL InitIMAPIdle(struct IMAPIdleState *state, const char *tag)
{
  size_t length;
  const unsigned char *p;

  if(state == NULL || tag == NULL || (length = strlen(tag)) == 0 || length >= sizeof(state->tag))
    return FALSE;
  for(p = (const unsigned char *)tag; *p != '\0'; p++)
    if(!isalnum(*p))
      return FALSE;
  memset(state, 0, sizeof(*state));
  memcpy(state->tag, tag, length + 1);
  state->phase = IMAP_IDLE_WAIT_CONTINUATION;
  return TRUE;
}

static BOOL IMAPIdleToken(const char *text, const char *token)
{
  size_t length = strlen(token);
  return strnicmp(text, token, length) == 0 &&
         (text[length] == ' ' || text[length] == '\r' || text[length] == '\n');
}

enum IMAPIdlePhase HandleIMAPIdleResponse(struct IMAPIdleState *state, const char *line)
{
  size_t length;
  size_t tagLength;
  const char *cursor;

  if(state == NULL)
    return IMAP_IDLE_FAILED;
  if(state->phase == IMAP_IDLE_COMPLETE || state->phase == IMAP_IDLE_REJECTED ||
     state->phase == IMAP_IDLE_FAILED)
    return state->phase;

  if(line == NULL || (length = strlen(line)) < 2 ||
     line[length - 2] != '\r' || line[length - 1] != '\n' ||
     memchr(line, '\r', length - 2) != NULL || memchr(line, '\n', length - 2) != NULL)
    return state->phase = IMAP_IDLE_FAILED;

  if(line[0] == '*' && line[1] == ' ')
  {
    cursor = line + 2;
    if(IMAPIdleToken(cursor, "BYE"))
      return state->phase = IMAP_IDLE_FAILED;

    if(isdigit((unsigned char)*cursor))
    {
      while(isdigit((unsigned char)*cursor))
        cursor++;
      if(*cursor == ' ')
      {
        cursor++;
        if(IMAPIdleToken(cursor, "EXISTS") || IMAPIdleToken(cursor, "EXPUNGE") ||
           IMAPIdleToken(cursor, "FETCH"))
        {
          state->syncNeeded = TRUE;
          if(state->phase == IMAP_IDLE_ACTIVE)
            state->phase = IMAP_IDLE_SEND_DONE;
        }
      }
    }
    return state->phase;
  }

  if(line[0] == '+' && (line[1] == ' ' || line[1] == '\r'))
  {
    if(state->phase != IMAP_IDLE_WAIT_CONTINUATION)
      return state->phase = IMAP_IDLE_FAILED;
    state->phase = state->syncNeeded || state->stopRequested ?
                   IMAP_IDLE_SEND_DONE : IMAP_IDLE_ACTIVE;
    return state->phase;
  }

  tagLength = strlen(state->tag);
  if(length > tagLength && strncmp(line, state->tag, tagLength) == 0 && line[tagLength] == ' ')
  {
    cursor = line + tagLength + 1;
    if(IMAPIdleToken(cursor, "NO") || IMAPIdleToken(cursor, "BAD"))
      return state->phase = IMAP_IDLE_REJECTED;
    if(state->phase == IMAP_IDLE_WAIT_COMPLETION && IMAPIdleToken(cursor, "OK"))
      return state->phase = IMAP_IDLE_COMPLETE;
  }

  return state->phase = IMAP_IDLE_FAILED;
}

enum IMAPIdlePhase StopIMAPIdle(struct IMAPIdleState *state)
{
  if(state == NULL)
    return IMAP_IDLE_FAILED;
  if(state->phase == IMAP_IDLE_WAIT_CONTINUATION)
    state->stopRequested = TRUE;
  else if(state->phase == IMAP_IDLE_ACTIVE)
    state->phase = IMAP_IDLE_SEND_DONE;
  return state->phase;
}

BOOL IMAPIdleDoneSent(struct IMAPIdleState *state)
{
  if(state == NULL || state->phase != IMAP_IDLE_SEND_DONE)
    return FALSE;
  state->phase = IMAP_IDLE_WAIT_COMPLETION;
  return TRUE;
}

BOOL StartIMAPIdleExchange(struct IMAPIdleExchange *exchange, struct Connection *conn,
                           int *commandNumber)
{
  char tag[16];
  char command[32];
  int length;

  if(exchange == NULL || conn == NULL || commandNumber == NULL ||
     *commandNumber < 1 || *commandNumber == INT_MAX)
    return FALSE;

  memset(exchange, 0, sizeof(*exchange));
  length = snprintf(tag, sizeof(tag), "A%03d", *commandNumber);
  if(length < 0 || (size_t)length >= sizeof(tag) || InitIMAPIdle(&exchange->state, tag) == FALSE)
    return FALSE;

  length = snprintf(command, sizeof(command), "%s IDLE\r\n", tag);
  if(length < 0 || (size_t)length >= sizeof(command))
    return FALSE;
  (*commandNumber)++;
  if(SendLineToHost(conn, command) != length)
  {
    W(DBF_NET, "could not send IMAP IDLE command");
    exchange->state.phase = IMAP_IDLE_FAILED;
    return FALSE;
  }
  return TRUE;
}

enum IMAPIdleExchangeResult AdvanceIMAPIdleExchange(struct IMAPIdleExchange *exchange,
    struct Connection *conn, const struct timeval *timeout, ULONG signalMask,
    ULONG *receivedSignals)
{
  enum IMAPIdlePhase previous;
  enum IdleReadResult result;

  if(receivedSignals != NULL)
    *receivedSignals = 0;
  if(exchange == NULL || conn == NULL || timeout == NULL || receivedSignals == NULL)
    return IMAP_IDLE_EXCHANGE_ERROR;

  if(exchange->state.phase == IMAP_IDLE_COMPLETE)
    return IMAP_IDLE_EXCHANGE_COMPLETE;
  if(exchange->state.phase == IMAP_IDLE_REJECTED)
    return IMAP_IDLE_EXCHANGE_REJECTED;
  if(exchange->state.phase == IMAP_IDLE_FAILED)
    return IMAP_IDLE_EXCHANGE_ERROR;
  if(exchange->state.phase == IMAP_IDLE_SEND_DONE)
  {
    if(SendLineToHost(conn, "DONE\r\n") != 6 || IMAPIdleDoneSent(&exchange->state) == FALSE)
    {
      W(DBF_NET, "could not finish IMAP IDLE command");
      exchange->state.phase = IMAP_IDLE_FAILED;
      return IMAP_IDLE_EXCHANGE_ERROR;
    }
    return IMAP_IDLE_EXCHANGE_PROGRESS;
  }

  result = ReceiveIdleLine(conn, exchange->line, sizeof(exchange->line),
                           &exchange->lineLength, timeout, signalMask, receivedSignals);
  switch(result)
  {
    case IDLE_READ_LINE:
      previous = exchange->state.phase;
      HandleIMAPIdleResponse(&exchange->state, exchange->line);
      exchange->lineLength = 0;
      if(exchange->state.phase == IMAP_IDLE_COMPLETE)
        return IMAP_IDLE_EXCHANGE_COMPLETE;
      if(exchange->state.phase == IMAP_IDLE_REJECTED)
        return IMAP_IDLE_EXCHANGE_REJECTED;
      if(exchange->state.phase == IMAP_IDLE_FAILED)
        return IMAP_IDLE_EXCHANGE_ERROR;
      if(previous == IMAP_IDLE_WAIT_CONTINUATION && exchange->line[0] == '+')
        return IMAP_IDLE_EXCHANGE_ESTABLISHED;
      return IMAP_IDLE_EXCHANGE_PROGRESS;
    case IDLE_READ_PROGRESS:
      return IMAP_IDLE_EXCHANGE_PROGRESS;
    case IDLE_READ_TIMEOUT:
      return IMAP_IDLE_EXCHANGE_TIMEOUT;
    case IDLE_READ_SIGNAL:
      return IMAP_IDLE_EXCHANGE_SIGNAL;
    case IDLE_READ_ABORTED:
      exchange->state.phase = IMAP_IDLE_FAILED;
      return IMAP_IDLE_EXCHANGE_ABORTED;
    case IDLE_READ_CLOSED:
      exchange->state.phase = IMAP_IDLE_FAILED;
      return IMAP_IDLE_EXCHANGE_CLOSED;
    case IDLE_READ_ERROR:
      exchange->state.phase = IMAP_IDLE_FAILED;
      return IMAP_IDLE_EXCHANGE_ERROR;
  }
  exchange->state.phase = IMAP_IDLE_FAILED;
  return IMAP_IDLE_EXCHANGE_ERROR;
}

struct IMAPCapabilityData
{
  BOOL moveSupported;
  BOOL idleSupported;
};

static BOOL CollectIMAPCapabilities(const char *line, void *data)
{
  struct IMAPCapabilityData *capabilities = data;
  const char *cursor = line;

  if(strnicmp(cursor, "* CAPABILITY ", 12) != 0)
    return TRUE;

  cursor += 12;
  while(*cursor != '\0')
  {
    const char *start;
    size_t length;

    while(isspace((unsigned char)*cursor))
      cursor++;
    start = cursor;
    while(*cursor != '\0' && !isspace((unsigned char)*cursor))
      cursor++;
    length = (size_t)(cursor - start);
    if(length == 4 && strnicmp(start, "MOVE", length) == 0)
      capabilities->moveSupported = TRUE;
    else if(length == 4 && strnicmp(start, "IDLE", length) == 0)
      capabilities->idleSupported = TRUE;
  }

  return TRUE;
}

static BOOL MoveIMAPDraftToTrash(struct MailServerNode *server,
                                 const char *draftMailbox, const char *trashMailbox,
                                 int draftFolderID, int trashFolderID,
                                 const char *draftKey, const char *snapshotKey,
                                 BOOL sentDraftCleanup)
{
  struct IMAPSyncRequest prepare;
  struct Connection *conn = NULL;
  struct IMAPSelection selection = {0, 0};
  struct IMAPCapabilityData capabilities = {FALSE, FALSE};
  struct IMAPUIDMapping mapping;
  struct IMAPUIDMapping *mappingPointer = &mapping;
  struct IMAPUploadRecord candidate;
  struct IMAPStatusFetchBatch fetchBatch;
  const struct IMAPStatusFetchResult *status;
  char command[SIZE_PATHFILE + 64];
  char *cursor;
  size_t remaining;
  int length;
  int commandNumber = 1;
  IPTR prepared;
  BOOL moved = FALSE;

  if(server == NULL || draftMailbox == NULL || draftMailbox[0] == '\0' ||
     draftKey == NULL || strlen(draftKey) != 17 ||
     (sentDraftCleanup == TRUE ?
      (snapshotKey == NULL || strlen(snapshotKey) != 17) :
      (trashMailbox == NULL || trashMailbox[0] == '\0' ||
       draftFolderID == 0 || trashFolderID == 0)))
    return FALSE;
  memset(&prepare, 0, sizeof(prepare));
  prepare.server = server;
  prepare.mailbox = draftMailbox;
  prepare.folderID = draftFolderID;
  prepare.trashFolderID = trashFolderID;
  prepare.sentDraftCleanup = sentDraftCleanup;
  prepare.discardTrashMailbox = trashMailbox;
  strlcpy(prepare.draftDiscardKey, draftKey, sizeof(prepare.draftDiscardKey));
  if(snapshotKey != NULL)
    strlcpy(prepare.draftSnapshotKey, snapshotKey, sizeof(prepare.draftSnapshotKey));

  if(SendIMAPSyncRequest(&prepare, IMAP_SYNC_BEGIN) != TRUE)
    return FALSE;
  prepared = SendIMAPSyncRequest(&prepare, IMAP_SYNC_PREPARE_DRAFT_DISCARD);
  if(prepared == FALSE)
  {
    SendIMAPSyncRequest(&prepare, IMAP_SYNC_END);
    return FALSE;
  }
  if(prepared == IMAP_SYNC_DRAFT_DISCARD_NO_REMOTE)
  {
    return SendIMAPSyncRequest(&prepare, IMAP_SYNC_END) == TRUE;
  }
  if(sentDraftCleanup == TRUE)
  {
    trashMailbox = prepare.discardTrashMailbox;
    draftFolderID = prepare.lockedFolder->ID;
    trashFolderID = prepare.trashFolderID;
  }
  if(SendIMAPSyncRequest(&prepare, IMAP_SYNC_LOCK_DISCARD_TRASH) != TRUE)
  {
    SendIMAPSyncRequest(&prepare, IMAP_SYNC_END);
    return FALSE;
  }

  conn = ConnectToIMAPServer(server, &commandNumber);
  if(conn == NULL)
    goto out;
  if(SendIMAPCommand(conn, &commandNumber, "CAPABILITY", FALSE,
                     CollectIMAPCapabilities, &capabilities) == FALSE ||
     capabilities.moveSupported == FALSE)
    goto out;
  length = snprintf(command, sizeof(command), "SELECT ");
  if(length < 0 || (size_t)length >= sizeof(command))
    goto out;
  cursor = command + length;
  remaining = sizeof(command) - (size_t)length;
  if(AppendQuotedString(&cursor, &remaining, draftMailbox, FALSE) == FALSE ||
     SendIMAPCommand(conn, &commandNumber, command, FALSE, ReadSelectionInfo, &selection) == FALSE ||
     selection.uidValidity == 0 || selection.uidValidity != prepare.uidValidity)
    goto out;
  prepare.selectedUidValidity = selection.uidValidity;
  if(SendIMAPSyncRequest(&prepare, IMAP_SYNC_UPLOAD_SELECTED) != TRUE)
    goto out;

  memset(&mapping, 0, sizeof(mapping));
  mapping.uid = prepare.uid;
  strlcpy(mapping.filenameKey, draftKey, sizeof(mapping.filenameKey));
  if(FetchIMAPStatusBatch(conn, &commandNumber, &mappingPointer, 1, &fetchBatch) == FALSE)
    goto out;
  status = FindIMAPStatusFetchResult(&fetchBatch, prepare.uid);
  if(status == NULL)
  {
    if(SendIMAPSyncRequest(&prepare, IMAP_SYNC_MARK_DRAFT_MOVE) == TRUE)
      moved = SendIMAPSyncRequest(&prepare, IMAP_SYNC_FINISH_DRAFT_MOVE) == TRUE;
    goto out;
  }
  memset(&candidate, 0, sizeof(candidate));
  candidate.phase = IMAP_UPLOAD_CONFIRMED;
  candidate.uid = prepare.uid;
  candidate.uidValidity = prepare.uidValidity;
  if(VerifyIMAPDraftCandidate(conn, &commandNumber, selection.uidValidity,
                              &candidate, status, prepare.comparisonFile) == FALSE)
    goto out;

  length = snprintf(command, sizeof(command), "UID MOVE %lu ", prepare.uid);
  if(length < 0 || (size_t)length >= sizeof(command))
    goto out;
  cursor = command + length;
  remaining = sizeof(command) - (size_t)length;
  if(AppendQuotedString(&cursor, &remaining, trashMailbox, FALSE) == FALSE ||
     SendIMAPSyncRequest(&prepare, IMAP_SYNC_MARK_DRAFT_MOVE) != TRUE)
    goto out;
  if(SendIMAPCommand(conn, &commandNumber, command, FALSE, NULL, NULL) == TRUE)
    moved = SendIMAPSyncRequest(&prepare, IMAP_SYNC_FINISH_DRAFT_MOVE) == TRUE;
  else
    W(DBF_NET, "IMAP draft move could not be confirmed; recovery data was retained");

out:
  if(conn != NULL)
  {
    SendIMAPCommand(conn, &commandNumber, "LOGOUT", FALSE, NULL, NULL);
    DeleteConnection(conn);
  }
  if(SendIMAPSyncRequest(&prepare, IMAP_SYNC_END) != TRUE)
  {
    W(DBF_NET, "could not release IMAP draft discard locks");
    moved = FALSE;
  }
  if(moved)
  {
    if(SyncIMAPFolder(server, draftMailbox, prepare.delimiter, draftFolderID) != TRUE)
      W(DBF_NET, "could not refresh IMAP drafts after moving a draft");
    if(SyncIMAPFolder(server, trashMailbox, prepare.discardTrashDelimiter, trashFolderID) != TRUE)
      W(DBF_NET, "could not refresh IMAP trash after moving a draft");
  }
  return moved;
}

BOOL DiscardIMAPDraftMail(struct MailServerNode *server,
                          const char *draftMailbox, const char *trashMailbox,
                          int draftFolderID, int trashFolderID,
                          const char *draftKey)
{
  return MoveIMAPDraftToTrash(server, draftMailbox, trashMailbox,
                              draftFolderID, trashFolderID, draftKey, NULL, FALSE);
}

BOOL CleanupSentIMAPDraft(struct MailServerNode *server, const char *draftMailbox,
                          const char *draftKey, const char *snapshotKey)
{
  return MoveIMAPDraftToTrash(server, draftMailbox, NULL, 0, 0,
                              draftKey, snapshotKey, TRUE);
}

int MoveIMAPMessagesToTrash(struct MailServerNode *msn, struct IMAPDeleteBatch *batch)
{
  struct Connection *conn = NULL;
  struct IMAPSyncRequest request;
  struct IMAPCapabilityData capabilities = { FALSE, FALSE };
  struct IMAPSelection selection = { 0, 0 };
  BOOL began = FALSE;
  BOOL success = FALSE;
  BOOL allSucceeded = TRUE;
  BOOL moveAttempted = FALSE;
  int result = FALSE;
  int commandNumber = 1;
  char command[SIZE_PATHFILE + 64];
  char *cursor;
  size_t remaining;
  int length;
  size_t i;

  if(msn == NULL || batch == NULL || batch->count == 0 ||
     batch->sourceMailbox[0] == '\0' || batch->trashMailbox[0] == '\0')
    return FALSE;
  if(IsMainThread() == TRUE)
  {
    W(DBF_NET, "IMAP moves must run on a worker thread");
    return FALSE;
  }

  memset(&request, 0, sizeof(request));
  request.server = msn;
  request.mailbox = batch->sourceMailbox;
  request.folderID = batch->sourceFolderID;
  request.trashFolderID = batch->trashFolderID;
  request.deleteBatch = batch;

  if((conn = ConnectToIMAPServer(msn, &commandNumber)) == NULL)
    goto out;

  {
    IPTR beginResult = SendIMAPSyncRequest(&request, IMAP_SYNC_DELETE_BEGIN);
    if(beginResult == IMAP_SYNC_BUSY)
    {
      result = IMAP_SYNC_BUSY;
      goto out;
    }
    if(beginResult != TRUE)
      goto out;
    began = TRUE;
  }

  if(SendIMAPCommand(conn, &commandNumber, "CAPABILITY", FALSE,
                     CollectIMAPCapabilities, &capabilities) == FALSE ||
     capabilities.moveSupported == FALSE)
    goto out;

  length = snprintf(command, sizeof(command), "SELECT ");
  if(length < 0 || (size_t)length >= sizeof(command))
    goto out;
  cursor = command + length;
  remaining = sizeof(command) - (size_t)length;
  if(AppendQuotedString(&cursor, &remaining, batch->sourceMailbox, FALSE) == FALSE ||
     SendIMAPCommand(conn, &commandNumber, command, FALSE, ReadSelectionInfo, &selection) == FALSE ||
     selection.uidValidity == 0 || selection.uidValidity != request.state.uidValidity)
    goto out;

  for(i = 0; i < batch->count; i++)
  {
    struct IMAPUIDMapping *mapping = FindIMAPUIDMapping(&request.state, batch->items[i].uid);
    struct IMAPStatusFetchBatch fetchBatch;
    const struct IMAPStatusFetchResult *status;

    if(mapping == NULL)
    {
      allSucceeded = FALSE;
      continue;
    }

    if(FetchIMAPStatusBatch(conn, &commandNumber, &mapping, 1, &fetchBatch) == FALSE)
    {
      allSucceeded = FALSE;
      if(batch->manualMove == TRUE)
        break;
      continue;
    }

    if((status = FindIMAPStatusFetchResult(&fetchBatch, batch->items[i].uid)) == NULL)
    {
      allSucceeded = FALSE;
      continue;
    }

    if(batch->manualMove == TRUE)
    {
      request.uid = batch->items[i].uid;
      if(ReconcileIMAPStatus(conn, &commandNumber, &request, mapping, status->statusFlags) == FALSE ||
         request.foundMail == FALSE ||
         SendIMAPSyncRequest(&request, IMAP_SYNC_SAVE_UID_MAP) != TRUE)
      {
        allSucceeded = FALSE;
        break;
      }
    }

    length = snprintf(command, sizeof(command), "UID MOVE %lu ", batch->items[i].uid);
    if(length < 0 || (size_t)length >= sizeof(command))
    {
      allSucceeded = FALSE;
      continue;
    }
    cursor = command + length;
    remaining = sizeof(command) - (size_t)length;
    if(AppendQuotedString(&cursor, &remaining, batch->trashMailbox, FALSE) == FALSE)
    {
      allSucceeded = FALSE;
      continue;
    }

    moveAttempted = TRUE;
    if(SendIMAPCommand(conn, &commandNumber, command, FALSE, NULL, NULL) == FALSE)
    {
      allSucceeded = FALSE;
      if(batch->manualMove == TRUE)
        break;
      continue;
    }

    if(batch->manualMove == FALSE)
    {
      request.deleteItemIndex = i;
      if(SendIMAPSyncRequest(&request, IMAP_SYNC_DELETE_COMPLETE) != TRUE)
        allSucceeded = FALSE;
    }
  }

  success = allSucceeded;
  result = success;

out:
  if(began == TRUE && SendIMAPSyncRequest(&request, IMAP_SYNC_END) != TRUE)
    result = FALSE;
  if(conn != NULL)
  {
    SendIMAPCommand(conn, &commandNumber, "LOGOUT", FALSE, NULL, NULL);
    DeleteConnection(conn);
  }
  if(batch->manualMove == TRUE && moveAttempted == TRUE)
  {
    int sourceResult = SyncIMAPFolder(msn, batch->sourceMailbox, batch->sourceDelimiter,
                                      batch->sourceFolderID);
    int destinationResult = SyncIMAPFolder(msn, batch->trashMailbox, batch->destinationDelimiter,
                                           batch->trashFolderID);
    if(sourceResult != TRUE || destinationResult != TRUE)
      result = FALSE;
  }
  if(began == TRUE && batch->manualMove == TRUE &&
     SendIMAPSyncRequest(&request, IMAP_SYNC_MOVE_END) != TRUE)
    result = FALSE;
  return result;
}

struct IMAPFetchData
{
  struct Connection *connection;
  struct TempFile *temp;
  unsigned int statusFlags;
  BOOL isDraft;
  BOOL foundLiteral;
  BOOL writeSuccess;
};

///
// capture message flags from an untagged FETCH response
static void ReadIMAPMessageFlags(const char *line, struct IMAPFetchData *fetch)
{
  const char *cursor;
  const char *end;

  if((cursor = strcasestr(line, "FLAGS (")) == NULL ||
     (end = strchr(cursor + 7, ')')) == NULL)
    return;

  cursor += 7;
  while(cursor < end)
  {
    const char *flag;
    size_t flagLength;

    while(cursor < end && isspace((unsigned char)*cursor))
      cursor++;
    flag = cursor;
    while(cursor < end && !isspace((unsigned char)*cursor))
      cursor++;
    flagLength = (size_t)(cursor - flag);

    if(flagLength == 5 && strnicmp(flag, "\\Seen", flagLength) == 0)
      setFlag(fetch->statusFlags, SFLAG_READ);
    else if(flagLength == 9 && strnicmp(flag, "\\Answered", flagLength) == 0)
      setFlag(fetch->statusFlags, SFLAG_REPLIED);
    else if(flagLength == 8 && strnicmp(flag, "\\Flagged", flagLength) == 0)
      setFlag(fetch->statusFlags, SFLAG_MARKED);
    else if(flagLength == 6 && strnicmp(flag, "\\Draft", flagLength) == 0)
      fetch->isDraft = TRUE;
  }
}

///
// stream an IMAP message literal into its destination file
static BOOL ReceiveIMAPLiteral(struct IMAPFetchData *fetch, const unsigned long literalSize)
{
  char buffer[4096];
  unsigned long remaining = literalSize;

  fetch->temp = OpenTempFile("wb");
  if(fetch->temp == NULL)
    fetch->writeSuccess = FALSE;

  while(remaining > 0)
  {
    int amount = (int)MIN(remaining, sizeof(buffer));
    int received = ReceiveBytesFromHost(fetch->connection, buffer, amount);

    if(received <= 0)
      return FALSE;

    if(fetch->temp != NULL && fwrite(buffer, 1, (size_t)received, fetch->temp->FP) != (size_t)received)
      fetch->writeSuccess = FALSE;

    remaining -= (unsigned long)received;
  }

  fetch->foundLiteral = TRUE;
  return TRUE;
}

///
// store the message literal found in a FETCH response
static BOOL StoreIMAPFetchLiteral(const char *line, void *data)
{
  struct IMAPFetchData *fetch = data;
  const char *open;
  char *end;
  unsigned long literalSize;

  if(line[0] != '*' || strcasestr(line, " FETCH ") == NULL)
    return TRUE;
  ReadIMAPMessageFlags(line, fetch);
  if(fetch->foundLiteral == TRUE)
    return TRUE;

  open = strrchr(line, '{');
  if(open == NULL)
    return TRUE;

  literalSize = strtoul(open + 1, &end, 10);
  if(end == open + 1 || (*end != '}' && !(*end == '+' && end[1] == '}')))
    return FALSE;

  return ReceiveIMAPLiteral(fetch, literalSize);
}

///
// download and add one message to its local mailbox folder
static BOOL FetchIMAPMessage(struct Connection *conn, int *commandNumber, struct IMAPSyncRequest *request,
                             const unsigned long uid, const BOOL markAsNew)
{
  char tag[16];
  char line[128];
  struct IMAPFetchData fetch;
  BOOL responseSuccess;
  BOOL result = FALSE;
  int length;

  memset(&fetch, 0, sizeof(fetch));
  fetch.connection = conn;
  fetch.writeSuccess = TRUE;
  request->delivered = FALSE;
  request->newlyImported = FALSE;

  snprintf(tag, sizeof(tag), "A%03d", *commandNumber);
  (*commandNumber)++;
  length = snprintf(line, sizeof(line), "%s UID FETCH %lu (FLAGS BODY.PEEK[])\r\n", tag, uid);
  if(length < 0 || (size_t)length >= sizeof(line) || SendLineToHost(conn, line) <= 0)
    return FALSE;

  responseSuccess = ReadIMAPResponse(conn, tag, StoreIMAPFetchLiteral, &fetch);
  if(fetch.temp != NULL)
  {
    if(fclose(fetch.temp->FP) != 0)
      fetch.writeSuccess = FALSE;
    fetch.temp->FP = NULL;
  }

  if(responseSuccess == FALSE || fetch.writeSuccess == FALSE)
    goto cleanup;

  // The message may have been expunged after SEARCH returned its UID.
  if(fetch.foundLiteral == FALSE)
  {
    result = TRUE;
    goto cleanup;
  }

  request->tempPath = fetch.temp->Filename;
  request->statusFlags = fetch.statusFlags;
  request->markAsNew = markAsNew;
  result = SendIMAPSyncRequest(request, IMAP_SYNC_DELIVER) == TRUE;
  request->delivered = result;

cleanup:
  if(fetch.temp != NULL)
    CloseTempFile(fetch.temp);
  request->tempPath = NULL;

  return result;
}

static BOOL CollectIMAPStatusFlags(const char *line, void *data)
{
  struct IMAPStatusFetchBatch *batch = data;
  struct IMAPFetchData fetch;
  const char *cursor;
  const char *flagsText = NULL;
  char *end;
  unsigned long uid = 0;
  unsigned int depth = 1;
  unsigned int brackets = 0;
  size_t i;
  BOOL quoted = FALSE;
  BOOL escaped = FALSE;
  BOOL foundUID = FALSE;
  BOOL requested = FALSE;

  memset(&fetch, 0, sizeof(fetch));

  if(line[0] != '*' || (cursor = strcasestr(line, " FETCH ")) == NULL)
    return TRUE;
  cursor += 7;
  if(*cursor++ != '(')
    return FALSE;

  while(*cursor != '\0' && depth != 0)
  {
    if(quoted == TRUE)
    {
      if(escaped == TRUE)
        escaped = FALSE;
      else if(*cursor == '\\')
        escaped = TRUE;
      else if(*cursor == '"')
        quoted = FALSE;
    }
    else if(*cursor == '"')
      quoted = TRUE;
    else if(*cursor == '[')
      brackets++;
    else if(*cursor == ']' && brackets != 0)
      brackets--;
    else if(brackets == 0 && *cursor == '(')
      depth++;
    else if(brackets == 0 && *cursor == ')')
      depth--;
    else if(brackets == 0 && depth == 1 &&
            (cursor[-1] == '(' || isspace((unsigned char)cursor[-1])))
    {
      if(strnicmp(cursor, "UID ", 4) == 0)
      {
        if(foundUID == TRUE || !isdigit((unsigned char)cursor[4]))
          return FALSE;
        errno = 0;
        uid = strtoul(cursor + 4, &end, 10);
        if(errno == ERANGE || uid == 0 || (uid & ~0xffffffffUL) != 0 ||
           (*end != ')' && !isspace((unsigned char)*end)))
          return FALSE;
        foundUID = TRUE;
      }
      else if(strnicmp(cursor, "FLAGS (", 7) == 0)
      {
        if(flagsText != NULL)
          return FALSE;
        flagsText = cursor;
      }
    }
    cursor++;
  }
  if(depth != 0 || brackets != 0 || quoted == TRUE || foundUID == FALSE)
    return FALSE;

  for(i = 0; i < batch->requestedCount; i++)
    if(batch->requested[i]->uid == uid)
    {
      requested = TRUE;
      break;
    }
  if(requested == FALSE)
    return TRUE;
  if(flagsText == NULL || batch->count >= IMAP_UID_BATCH_SIZE)
    return FALSE;

  for(i = 0; i < batch->count; i++)
    if(batch->results[i].uid == uid)
      return FALSE;

  ReadIMAPMessageFlags(flagsText, &fetch);
  batch->results[batch->count].uid = uid;
  batch->results[batch->count].statusFlags = fetch.statusFlags;
  batch->results[batch->count].isDraft = fetch.isDraft;
  batch->count++;
  return TRUE;
}

static BOOL FetchIMAPStatusBatch(struct Connection *conn, int *commandNumber,
                                 struct IMAPUIDMapping *const mappings[],
                                 const size_t count, struct IMAPStatusFetchBatch *batch)
{
  char tag[16];
  char command[IMAP_UID_BATCH_SIZE * (sizeof(unsigned long) * 3 + 1) + 64];
  size_t used;
  size_t i;
  int length;

  if(count == 0 || count > IMAP_UID_BATCH_SIZE)
    return FALSE;
  snprintf(tag, sizeof(tag), "A%03d", *commandNumber);
  (*commandNumber)++;
  length = snprintf(command, sizeof(command), "%s UID FETCH ", tag);
  if(length < 0 || (size_t)length >= sizeof(command))
    return FALSE;
  used = (size_t)length;

  for(i = 0; i < count; i++)
  {
    length = snprintf(command + used, sizeof(command) - used, "%s%lu",
                      i == 0 ? "" : ",", mappings[i]->uid);
    if(length < 0 || (size_t)length >= sizeof(command) - used)
      return FALSE;
    used += (size_t)length;
  }

  length = snprintf(command + used, sizeof(command) - used, " (UID FLAGS)\r\n");
  if(length < 0 || (size_t)length >= sizeof(command) - used)
    return FALSE;

  memset(batch, 0, sizeof(*batch));
  batch->requested = mappings;
  batch->requestedCount = count;
  return SendLineToHost(conn, command) > 0 &&
         ReadIMAPResponse(conn, tag, CollectIMAPStatusFlags, batch) == TRUE;
}

static const struct IMAPStatusFetchResult *FindIMAPStatusFetchResult(
    const struct IMAPStatusFetchBatch *batch, const unsigned long uid)
{
  size_t i;
  for(i = 0; i < batch->count; i++)
    if(batch->results[i].uid == uid)
      return &batch->results[i];
  return NULL;
}

static BOOL StoreIMAPStatusFlags(struct Connection *conn, int *commandNumber,
                                const unsigned long uid, const unsigned int addFlags,
                                const unsigned int removeFlags)
{
  const unsigned int bits[] = { 1, 2, 4 };
  const char *names[] = { "\\Seen", "\\Answered", "\\Flagged" };
  char tag[16];
  char command[128];
  size_t i;
  int length;

  for(i = 0; i < 2; i++)
  {
    unsigned int flags = i == 0 ? addFlags : removeFlags;
    char flagList[48] = "";
    size_t used = 0;
    size_t j;

    if(flags == 0)
      continue;

    for(j = 0; j < sizeof(bits) / sizeof(bits[0]); j++)
    {
      if((flags & bits[j]) != 0)
      {
        int written = snprintf(flagList + used, sizeof(flagList) - used, "%s%s",
                               used == 0 ? "" : " ", names[j]);
        if(written < 0 || (size_t)written >= sizeof(flagList) - used)
          return FALSE;
        used += (size_t)written;
      }
    }

    snprintf(tag, sizeof(tag), "A%03d", *commandNumber);
    (*commandNumber)++;
    length = snprintf(command, sizeof(command), "%s UID STORE %lu %sFLAGS.SILENT (%s)\r\n",
                      tag, uid, i == 0 ? "+" : "-", flagList);
    if(length < 0 || (size_t)length >= sizeof(command) ||
       SendLineToHost(conn, command) <= 0 ||
       ReadIMAPResponse(conn, tag, NULL, NULL) == FALSE)
      return FALSE;
  }
  return TRUE;
}

static BOOL ReconcileIMAPStatus(struct Connection *conn, int *commandNumber,
                                struct IMAPSyncRequest *request,
                                struct IMAPUIDMapping *mapping,
                                const unsigned int serverFlags)
{
  unsigned int baselineFlags = mapping->flags;

  strlcpy(request->filenameKey, mapping->filenameKey, sizeof(request->filenameKey));
  request->baselineFlags = baselineFlags;
  request->serverFlags = GetIMAPStatusFlags(serverFlags);
  if(SendIMAPSyncRequest(request, IMAP_SYNC_RECONCILE) != TRUE)
    return FALSE;

  if(request->foundMail == FALSE)
  {
    BOOL fetched;

    request->restoreMissing = TRUE;
    fetched = FetchIMAPMessage(conn, commandNumber, request, request->uid, FALSE);
    request->restoreMissing = FALSE;
    if(fetched == FALSE)
      return FALSE;
    if(request->delivered == FALSE)
      return TRUE;

    strlcpy(request->filenameKey, mapping->filenameKey, sizeof(request->filenameKey));
    request->serverFlags = GetIMAPStatusFlags(request->statusFlags);
    if(SendIMAPSyncRequest(request, IMAP_SYNC_RECONCILE) != TRUE || request->foundMail == FALSE)
      return FALSE;
  }

  if(request->foundMail == TRUE)
  {
    unsigned int desiredFlags = request->localFlags;
    if(desiredFlags != baselineFlags &&
       StoreIMAPStatusFlags(conn, commandNumber, request->uid,
                            desiredFlags & ~request->serverFlags,
                            request->serverFlags & ~desiredFlags) == FALSE)
      return FALSE;

    if(SetIMAPUIDMapping(&request->state, request->uid, mapping->filenameKey, desiredFlags) == FALSE)
      return FALSE;
  }
  return TRUE;
}

struct IMAPDraftVerificationFetch
{
  struct IMAPFetchData fetch;
  unsigned long expectedUID;
  BOOL awaitingUID;
  BOOL invalid;
};

static BOOL StoreIMAPDraftVerificationLiteral(const char *line, void *data)
{
  struct IMAPDraftVerificationFetch *verification = data;
  struct IMAPFetchData fetch;
  const char *cursor, *open, *bodyEnd;
  char *end;
  unsigned long uid = 0;
  int depth = 1, brackets = 0;
  BOOL quoted = FALSE, escaped = FALSE, foundUID = FALSE, valid = TRUE;
  BOOL result;

  if(verification->awaitingUID)
  {
    cursor = line;
    while(isspace((unsigned char)*cursor))
      cursor++;
    if(strnicmp(cursor, "UID ", 4) != 0 || !isdigit((unsigned char)cursor[4]))
      verification->invalid = TRUE;
    else
    {
      errno = 0;
      uid = strtoul(cursor + 4, &end, 10);
      if(errno == ERANGE || uid == 0 || (uid & ~0xffffffffUL) != 0 ||
         uid != verification->expectedUID)
        verification->invalid = TRUE;
      while(isspace((unsigned char)*end))
        end++;
      if(*end++ != ')')
        verification->invalid = TRUE;
      else
      {
        while(isspace((unsigned char)*end))
          end++;
        if(*end != '\0')
          verification->invalid = TRUE;
      }
    }
    verification->awaitingUID = FALSE;
    return TRUE;
  }

  if(line[0] != '*' || (cursor = strcasestr(line, " FETCH ")) == NULL ||
     (open = strrchr(cursor, '{')) == NULL)
    return TRUE;
  cursor += 7;
  if(*cursor++ != '(')
    valid = FALSE;
  while(cursor < open && valid == TRUE)
  {
    if(quoted == TRUE)
    {
      if(escaped == TRUE)
        escaped = FALSE;
      else if(*cursor == '\\')
        escaped = TRUE;
      else if(*cursor == '"')
        quoted = FALSE;
    }
    else if(*cursor == '"')
      quoted = TRUE;
    else if(*cursor == '[')
      brackets++;
    else if(*cursor == ']' && brackets > 0)
      brackets--;
    else if(brackets == 0 && *cursor == '(')
      depth++;
    else if(brackets == 0 && *cursor == ')')
      depth--;
    else if(brackets == 0 && depth == 1 &&
            (cursor[-1] == '(' || isspace((unsigned char)cursor[-1])) &&
            strnicmp(cursor, "UID ", 4) == 0)
    {
      if(foundUID == TRUE || !isdigit((unsigned char)cursor[4]))
      {
        valid = FALSE;
        break;
      }
      errno = 0;
      uid = strtoul(cursor + 4, &end, 10);
      if(errno == ERANGE || uid == 0 || (uid & ~0xffffffffUL) != 0 ||
         end > open || !isspace((unsigned char)*end))
      {
        valid = FALSE;
        break;
      }
      foundUID = TRUE;
    }
    if(depth < 1)
      valid = FALSE;
    cursor++;
  }
  bodyEnd = open;
  while(bodyEnd > line && isspace((unsigned char)bodyEnd[-1]))
    bodyEnd--;
  if(quoted || brackets != 0 || depth != 1 ||
     (foundUID == TRUE && uid != verification->expectedUID) || bodyEnd - line < 6 ||
     strnicmp(bodyEnd - 6, "BODY[]", 6) != 0 ||
     (bodyEnd - line > 6 && bodyEnd[-7] != '(' &&
      !isspace((unsigned char)bodyEnd[-7])))
    valid = FALSE;

  memset(&fetch, 0, sizeof(fetch));
  fetch.connection = verification->fetch.connection;
  fetch.writeSuccess = TRUE;
  result = StoreIMAPFetchLiteral(line, &fetch);
  if(result == FALSE || fetch.foundLiteral == FALSE || fetch.writeSuccess == FALSE ||
     valid == FALSE || verification->fetch.foundLiteral == TRUE)
  {
    verification->invalid = TRUE;
    if(fetch.temp != NULL)
      CloseTempFile(fetch.temp);
  }
  else
  {
    verification->fetch = fetch;
    verification->awaitingUID = foundUID == FALSE;
  }
  return result;
}

static BOOL VerifyIMAPDraftServerCopy(struct Connection *conn, int *commandNumber,
                                      const unsigned long uid, struct TempFile *expected)
{
  struct IMAPDraftVerificationFetch verification;
  FILE *serverFile = NULL;
  char tag[16];
  char command[128];
  int length;
  BOOL responseSuccess;
  BOOL matches = FALSE;

  if(conn == NULL || commandNumber == NULL || uid == 0 || expected == NULL ||
     expected->FP == NULL)
    return FALSE;

  memset(&verification, 0, sizeof(verification));
  verification.fetch.connection = conn;
  verification.expectedUID = uid;
  snprintf(tag, sizeof(tag), "A%03d", *commandNumber);
  (*commandNumber)++;
  length = snprintf(command, sizeof(command), "%s UID FETCH %lu (UID BODY.PEEK[])\r\n", tag, uid);
  if(length < 0 || (size_t)length >= sizeof(command) || SendLineToHost(conn, command) <= 0)
    goto out;

  responseSuccess = ReadIMAPResponse(conn, tag, StoreIMAPDraftVerificationLiteral, &verification);
  if(verification.fetch.temp != NULL)
  {
    if(fclose(verification.fetch.temp->FP) != 0)
      verification.fetch.writeSuccess = FALSE;
    verification.fetch.temp->FP = NULL;
    if(verification.fetch.writeSuccess == TRUE &&
       (serverFile = fopen(verification.fetch.temp->Filename, "rb")) == NULL)
      verification.fetch.writeSuccess = FALSE;
  }
  if(responseSuccess == TRUE && verification.invalid == FALSE && verification.awaitingUID == FALSE &&
     verification.fetch.foundLiteral == TRUE && verification.fetch.writeSuccess == TRUE &&
     verification.fetch.temp != NULL &&
     serverFile != NULL)
  {
    matches = IMAPFilesMatch(expected->FP, serverFile);
  }
  else
    W(DBF_NET, "could not fetch the previous IMAP draft message");

out:
  if(serverFile != NULL && fclose(serverFile) != 0)
    matches = FALSE;
  if(verification.fetch.temp != NULL)
    CloseTempFile(verification.fetch.temp);
  return matches;
}

static BOOL IMAPFilesMatch(FILE *first, FILE *second)
{
  unsigned char firstBytes[4096];
  unsigned char secondBytes[4096];
  size_t firstCount;
  size_t secondCount;

  if(first == NULL || second == NULL ||
     fseek(first, 0, SEEK_SET) != 0 || fseek(second, 0, SEEK_SET) != 0)
    return FALSE;

  do
  {
    firstCount = fread(firstBytes, 1, sizeof(firstBytes), first);
    secondCount = fread(secondBytes, 1, sizeof(secondBytes), second);
    if(firstCount != secondCount || memcmp(firstBytes, secondBytes, firstCount) != 0)
      return FALSE;
  }
  while(firstCount == sizeof(firstBytes));

  return ferror(first) == 0 && ferror(second) == 0 &&
         feof(first) == TRUE && feof(second) == TRUE;
}

static BOOL RemoveVanishedIMAPMessages(struct IMAPSyncRequest *request)
{
  struct IMAPUIDMapping **link = &request->state.uidMappings;

  // Several UIDs can share one local file when their Message-IDs match.
  while(*link != NULL)
  {
    struct IMAPUIDMapping *mapping = *link;
    struct IMAPUIDMapping *other;
    BOOL hasOtherAlias = FALSE;

    if(mapping->serverPresent == TRUE)
    {
      link = &mapping->next;
      continue;
    }

    for(other = request->state.uidMappings; other != NULL; other = other->next)
    {
      if(other != mapping &&
         strcmp(other->filenameKey, mapping->filenameKey) == 0)
      {
        hasOtherAlias = TRUE;
        break;
      }
    }

    if(hasOtherAlias == FALSE)
    {
      strlcpy(request->filenameKey, mapping->filenameKey, sizeof(request->filenameKey));
      if(SendIMAPSyncRequest(request, IMAP_SYNC_REMOVE_LOCAL) != TRUE)
        return FALSE;
    }

    *link = mapping->next;
    free(mapping);
    request->state.uidMapDirty = TRUE;
  }

  return SendIMAPSyncRequest(request, IMAP_SYNC_SAVE_UID_MAP) == TRUE;
}

///
// select one remote mailbox and synchronize its messages and status flags
static int SynchronizeIMAPMailbox(struct Connection *conn, struct MailServerNode *msn,
                                   const char *mailbox, char delimiter, int kind, int folderID, int *commandNumber)
{
  char command[SIZE_PATHFILE + 32];
  char *cursor;
  size_t remaining;
  struct IMAPSelection selection = { 0, 0 };
  struct IMAPSyncRequest request;
  struct IMAPSyncState *state = &request.state;
  unsigned long lowUID;
  unsigned long previousLastUID;
  BOOL markAsNew;
  BOOL sameUIDValidity;
  BOOL rebuildUIDMap;
  BOOL result = FALSE;
  IPTR beginResult;
  int length;
  unsigned long newMailCount = 0;
  BOOL notifyInbox;

  memset(&request, 0, sizeof(request));
  request.server = msn;
  request.mailbox = mailbox;
  request.delimiter = delimiter;
  request.kind = kind;
  request.folderID = folderID;

  if(strlen(mailbox) >= sizeof(state->mailbox))
    return FALSE;
  beginResult = SendIMAPSyncRequest(&request, IMAP_SYNC_BEGIN);
  if(beginResult == IMAP_SYNC_BUSY)
    return IMAP_SYNC_BUSY;
  if(beginResult != TRUE)
    return FALSE;

  length = snprintf(command, sizeof(command), "SELECT ");
  if(length < 0 || (size_t)length >= sizeof(command))
    goto out;
  cursor = command + length;
  remaining = sizeof(command) - (size_t)length;
  if(AppendQuotedString(&cursor, &remaining, mailbox, FALSE) == FALSE)
    goto out;

  if(SendIMAPCommand(conn, commandNumber, command, FALSE, ReadSelectionInfo, &selection) == FALSE ||
     selection.uidValidity == 0 || selection.uidNext == 0)
    goto out;

  previousLastUID = state->lastUID;
  sameUIDValidity = state->uidValidity == selection.uidValidity && state->uidValidity != 0;
  rebuildUIDMap = state->uidMapAvailable == FALSE || state->uidMapRebuilding == TRUE;
  notifyInbox = stricmp(mailbox, "INBOX") == 0 && sameUIDValidity && !rebuildUIDMap;
  if(state->uidValidity != selection.uidValidity)
  {
    FreeIMAPUIDMappings(state);
    state->uidMapAvailable = FALSE;
    state->uidMapDirty = TRUE;
    state->uidMapRebuilding = TRUE;
    rebuildUIDMap = TRUE;
    state->uidValidity = selection.uidValidity;
    state->lastUID = 0;
    if(SendIMAPSyncRequest(&request, IMAP_SYNC_SAVE_UID_MAP) != TRUE ||
       SendIMAPSyncRequest(&request, IMAP_SYNC_SAVE) != TRUE)
      goto out;
  }

  if(rebuildUIDMap == TRUE && state->uidMapRebuilding == FALSE)
  {
    state->uidMapRebuilding = TRUE;
    state->uidMapDirty = TRUE;
    if(SendIMAPSyncRequest(&request, IMAP_SYNC_SAVE_UID_MAP) != TRUE)
      goto out;
  }

  if(rebuildUIDMap == FALSE)
  {
    struct IMAPUIDMapping *nextMapping = state->uidMappings;
    while(nextMapping != NULL)
    {
      struct IMAPUIDMapping *mappings[IMAP_UID_BATCH_SIZE];
      struct IMAPStatusFetchBatch batch;
      size_t count = 0;
      size_t i;

      while(nextMapping != NULL && count < IMAP_UID_BATCH_SIZE)
      {
        mappings[count++] = nextMapping;
        nextMapping = nextMapping->next;
      }

      if(FetchIMAPStatusBatch(conn, commandNumber, mappings, count, &batch) == FALSE)
        goto out;

      for(i = 0; i < count; i++)
      {
        const struct IMAPStatusFetchResult *status = FindIMAPStatusFetchResult(&batch, mappings[i]->uid);
        mappings[i]->serverPresent = status != NULL;
        if(status != NULL)
        {
          request.uid = mappings[i]->uid;
          if(ReconcileIMAPStatus(conn, commandNumber, &request, mappings[i], status->statusFlags) == FALSE)
            goto out;
        }
      }

      if(SendIMAPSyncRequest(&request, IMAP_SYNC_SAVE_UID_MAP) != TRUE)
        goto out;
    }
  }

  lowUID = rebuildUIDMap ? 1 :
      (previousLastUID >= selection.uidNext - 1 ? selection.uidNext : previousLastUID + 1);
  while(lowUID < selection.uidNext)
  {
    struct IMAPSearchResult search;
    unsigned long lastUID = selection.uidNext - 1;
    unsigned long highUID = lastUID - lowUID < IMAP_UID_BATCH_SIZE - 1 ? lastUID : lowUID + IMAP_UID_BATCH_SIZE - 1;
    size_t i;

    memset(&search, 0, sizeof(search));
    length = snprintf(command, sizeof(command), "UID SEARCH UID %lu:%lu", lowUID, highUID);
    if(length < 0 || (size_t)length >= sizeof(command) ||
       SendIMAPCommand(conn, commandNumber, command, FALSE, CollectSearchResults, &search) == FALSE)
      goto out;

    for(i = 0; i < search.count; i++)
    {
      struct IMAPUIDMapping *mapping;
      unsigned long uid = search.uids[i];

      request.uid = uid;
      if(uid < lowUID || uid > highUID)
        goto out;

      if((mapping = FindIMAPUIDMapping(state, uid)) == NULL)
      {
        markAsNew = sameUIDValidity && uid > previousLastUID;
        if(FetchIMAPMessage(conn, commandNumber, &request, uid, markAsNew) == FALSE)
          goto out;
        if(notifyInbox && markAsNew && request.newlyImported &&
           (request.statusFlags & SFLAG_READ) == 0)
          newMailCount++;
        if((mapping = FindIMAPUIDMapping(state, uid)) != NULL)
        {
          mapping->serverPresent = TRUE;
          if(ReconcileIMAPStatus(conn, commandNumber, &request, mapping,
                                 request.statusFlags) == FALSE)
            goto out;
        }
      }
      else if(rebuildUIDMap == TRUE)
      {
        struct IMAPStatusFetchBatch batch;
        const struct IMAPStatusFetchResult *status;

        if(FetchIMAPStatusBatch(conn, commandNumber, &mapping, 1, &batch) == FALSE)
          goto out;
        status = FindIMAPStatusFetchResult(&batch, uid);
        if(status != NULL)
        {
          mapping->serverPresent = TRUE;
          if(ReconcileIMAPStatus(conn, commandNumber, &request, mapping, status->statusFlags) == FALSE)
            goto out;
        }
      }

    }

    if(SendIMAPSyncRequest(&request, IMAP_SYNC_SAVE_UID_MAP) != TRUE)
      goto out;
    state->lastUID = highUID;
    if(SendIMAPSyncRequest(&request, IMAP_SYNC_SAVE) != TRUE)
      goto out;

    lowUID = highUID + 1;
  }

  if(rebuildUIDMap == TRUE)
  {
    state->uidMapRebuilding = FALSE;
    state->uidMapDirty = TRUE;
    if(SendIMAPSyncRequest(&request, IMAP_SYNC_SAVE_UID_MAP) != TRUE)
      goto out;
  }
  else
  {
    // Defer removal until all mapped UIDs and newly downloaded messages were checked.
    if(RemoveVanishedIMAPMessages(&request) == FALSE)
      goto out;
  }

  if(IMAP_DRAFT_UPLOADS_ENABLED == TRUE && request.lockedFolder->imapIconType == FT_DRAFTS)
  {
    if(RetryAbsentIMAPDraftHistory(conn, commandNumber, &request, selection.uidValidity) == FALSE)
      W(DBF_NET, "could not retry cleanup of absent IMAP draft revisions");
    else if(RetryAbsentIMAPFinalDraftSnapshots(conn, commandNumber, &request, selection.uidValidity) == FALSE)
      W(DBF_NET, "could not retry cleanup of final IMAP draft snapshots");
  }

  {
    struct IMAPUploadQueue queue;

    if(LoadIMAPUploadQueue(request.lockedFolder, request.server, request.mailbox, &queue) == FALSE)
      W(DBF_NET, "could not load IMAP upload records for cleanup");
    else
    {
      if(PruneMappedIMAPUploads(&request, &queue) == FALSE)
        W(DBF_NET, "could not clean up confirmed IMAP upload records");
      FreeIMAPUploadQueue(&queue);
    }
  }
  result = TRUE;
out:
  if(SendIMAPSyncRequest(&request, IMAP_SYNC_END) != TRUE)
    result = FALSE;
  if(newMailCount > 0)
    PushMethodOnStackWait(G->App, 3, MUIM_YAMApplication_NewIMAPMailAlert, msn, newMailCount);
  return result;
}

int SyncIMAPFolder(struct MailServerNode *msn, const char *mailbox, char delimiter, int folderID)
{
  struct Connection *conn;
  int success = FALSE;
  int commandNumber = 1;

  if(msn == NULL || mailbox == NULL || mailbox[0] == '\0' || folderID == 0)
    return FALSE;

  if((conn = ConnectToIMAPServer(msn, &commandNumber)) != NULL)
  {
    success = SynchronizeIMAPMailbox(conn, msn, mailbox, delimiter, IMAP_MAILBOX_OTHER, folderID, &commandNumber);
    SendIMAPCommand(conn, &commandNumber, "LOGOUT", FALSE, NULL, NULL);
    DeleteConnection(conn);
  }
  return success;
}

///
void FreeIMAPMailboxes(struct IMAPMailbox *mailboxes)
{
  while(mailboxes != NULL)
  {
    struct IMAPMailbox *next = mailboxes->next;
    free(mailboxes->name);
    free(mailboxes);
    mailboxes = next;
  }
}

///
const struct IMAPMailbox *FindUniqueIMAPMailbox(const struct IMAPMailbox *mailboxes, enum IMAPMailboxKind kind)
{
  const struct IMAPMailbox *found = NULL;

  while(mailboxes != NULL)
  {
    if(mailboxes->sortOrder == (int)kind)
    {
      if(found != NULL)
        return NULL;
      found = mailboxes;
    }
    mailboxes = mailboxes->next;
  }
  return found;
}

///
// List mailboxes without creating local folders or downloading messages.
BOOL ListIMAPMailboxes(struct MailServerNode *msn, struct IMAPMailbox **mailboxes)
{
  struct Connection *conn;
  struct IMAPMailbox *found = NULL;
  BOOL success = FALSE;
  int commandNumber = 1;

  if(msn == NULL || mailboxes == NULL)
    return FALSE;
  *mailboxes = NULL;

  if((conn = ConnectToIMAPServer(msn, &commandNumber)) != NULL)
  {
    success = SendIMAPCommand(conn, &commandNumber, "LIST \"\" \"*\"", FALSE, CollectMailbox, &found);
    SendIMAPCommand(conn, &commandNumber, "LOGOUT", FALSE, NULL, NULL);
    DeleteConnection(conn);
  }
  if(success)
    *mailboxes = found;
  else
    FreeIMAPMailboxes(found);
  return success;
}

///
// discover or synchronize all selectable mailboxes for one IMAP account
static BOOL ProcessIMAPMailboxes(struct MailServerNode *msn, BOOL download)
{
  struct Connection *conn = NULL;
  struct IMAPMailbox *mailboxes = NULL;
  struct IMAPMailbox *mailbox;
  BOOL success = FALSE;
  int commandNumber = 1;

  ENTER();

  if(G->AccountFolderLayout &&
     PushMethodOnStackWait(G->App, 2, MUIM_YAMApplication_UpdateIMAPAccountFolderTree, TRUE) == FALSE)
    return FALSE;

  if((conn = ConnectToIMAPServer(msn, &commandNumber)) != NULL &&
     SendIMAPCommand(conn, &commandNumber, "LIST \"\" \"*\"", FALSE, CollectMailbox, &mailboxes) == TRUE)
  {
    success = TRUE;
    for(mailbox = mailboxes; mailbox != NULL; mailbox = mailbox->next)
    {
      if((download == TRUE &&
          SynchronizeIMAPMailbox(conn, msn, mailbox->name, mailbox->delimiter, mailbox->sortOrder, 0, &commandNumber) != TRUE) ||
         (download == FALSE &&
          EnsureIMAPLocalFolder(msn, mailbox->name, mailbox->delimiter, mailbox->sortOrder) == NULL))
      {
        success = FALSE;
        break;
      }
    }

    SendIMAPCommand(conn, &commandNumber, "LOGOUT", FALSE, NULL, NULL);
  }

  while(mailboxes != NULL)
  {
    struct IMAPMailbox *next = mailboxes->next;
    free(mailboxes->name);
    free(mailboxes);
    mailboxes = next;
  }

  if(conn != NULL)
    DeleteConnection(conn);

  if(G->AccountFolderLayout &&
     PushMethodOnStackWait(G->App, 2, MUIM_YAMApplication_UpdateIMAPAccountFolderTree, TRUE) == FALSE)
    success = FALSE;

  D(DBF_NET, "IMAP mailbox %s for '%s' %s", download ? "synchronization" : "discovery",
    msn != NULL ? msn->hostname : "(null)", success == TRUE ? "succeeded" : "failed");
  RETURN(success);
  return success;
}

///
BOOL DiscoverIMAPMailboxes(struct MailServerNode *msn)
{
  return ProcessIMAPMailboxes(msn, FALSE);
}

BOOL SyncIMAPMailboxes(struct MailServerNode *msn)
{
  return ProcessIMAPMailboxes(msn, TRUE);
}

///
// test an IMAP account by establishing a session and authenticating
BOOL TestIMAPConnection(struct MailServerNode *msn)
{
  struct Connection *conn = NULL;
  BOOL success = FALSE;
  int commandNumber = 1;

  ENTER();

  if((conn = ConnectToIMAPServer(msn, &commandNumber)) != NULL)
  {
    success = TRUE;
    SendIMAPCommand(conn, &commandNumber, "LOGOUT", FALSE, NULL, NULL);
    DeleteConnection(conn);
  }

  D(DBF_NET, "IMAP connection test for '%s' %s", msn != NULL ? msn->hostname : "(null)", success ? "succeeded" : "failed");
  RETURN(success);
  return success;
}

enum IMAPIdleConnectResult ConnectIMAPIdleInbox(struct MailServerNode *server,
    struct Connection **connection, int *commandNumber)
{
  struct Connection *conn;
  struct IMAPCapabilityData capabilities = { FALSE, FALSE };
  enum IMAPIdleConnectResult result = IMAP_IDLE_CONNECT_ERROR;

  if(connection != NULL)
    *connection = NULL;
  if(server == NULL || connection == NULL || commandNumber == NULL)
    return result;

  *commandNumber = 1;
  conn = ConnectToIMAPServer(server, commandNumber);
  if(conn == NULL)
  {
    W(DBF_NET, "could not connect to IMAP server for IDLE");
    return result;
  }

  if(SnapshotIMAPConnectionServer(conn) == FALSE)
    W(DBF_NET, "could not retain IMAP IDLE connection settings");
  else if(SendIMAPCommand(conn, commandNumber, "CAPABILITY", FALSE,
                     CollectIMAPCapabilities, &capabilities) == FALSE)
    W(DBF_NET, "could not query IMAP IDLE capability");
  else if(capabilities.idleSupported == FALSE)
    result = IMAP_IDLE_CONNECT_UNSUPPORTED;
  else if(SendIMAPCommand(conn, commandNumber, "SELECT INBOX", FALSE, NULL, NULL) == FALSE)
    W(DBF_NET, "could not select IMAP Inbox for IDLE");
  else
  {
    *connection = conn;
    return IMAP_IDLE_CONNECT_READY;
  }

  DeleteConnection(conn);
  return result;
}

static void RestartIMAPIdleTimer(ULONG timerMask, ULONG seconds)
{
  StopThreadTimer();
  SetSignal(0UL, timerMask);
  StartThreadTimer(seconds, 0);
}

enum IMAPIdleListenerResult RunIMAPIdleListener(struct Connection *conn,
    int *commandNumber, BOOL (*notify)(void *), void *context)
{
  struct IMAPIdleExchange *exchange;
  struct timeval timeout;
  enum IMAPIdleListenerResult result = IMAP_IDLE_LISTENER_ERROR;
  ULONG timerMask, abortMask, wakeupMask, signalMask;
  LONG timerBit;
  BOOL stopping = FALSE;

  if(conn == NULL || commandNumber == NULL || notify == NULL || IsMainThread())
    return result;
  if((exchange = calloc(1, sizeof(*exchange))) == NULL)
  {
    E(DBF_NET, "could not allocate IMAP IDLE exchange");
    return result;
  }
  if(InitThreadTimer() == FALSE)
  {
    E(DBF_NET, "could not initialize IMAP IDLE timer");
    free(exchange);
    return result;
  }
  timerBit = ThreadTimerSignal();
  if(timerBit < 0 || (ULONG)timerBit >= sizeof(ULONG) * CHAR_BIT ||
     ThreadAbortSignal() >= sizeof(ULONG) * CHAR_BIT ||
     ThreadWakeupSignal() >= sizeof(ULONG) * CHAR_BIT)
  {
    E(DBF_NET, "invalid IMAP IDLE signal");
    CleanupThreadTimer();
    free(exchange);
    return result;
  }

  timerMask = 1UL << timerBit;
  abortMask = 1UL << ThreadAbortSignal();
  wakeupMask = 1UL << ThreadWakeupSignal();
  signalMask = timerMask | abortMask | wakeupMask;
  timeout.tv_sec = 29 * 60;
  timeout.tv_usec = 0;
  if(SetConnectionBackground(conn) == FALSE)
  {
    E(DBF_NET, "could not mark IMAP IDLE connection as background");
    goto out;
  }

  while(stopping == FALSE)
  {
    if(ThreadWasAborted())
    {
      result = IMAP_IDLE_LISTENER_ABORTED;
      break;
    }
    if(SetSignal(0UL, wakeupMask) & wakeupMask)
    {
      result = IMAP_IDLE_LISTENER_STOPPED;
      break;
    }
    if(StartIMAPIdleExchange(exchange, conn, commandNumber) == FALSE)
      break;
    RestartIMAPIdleTimer(timerMask, 60);

    while(TRUE)
    {
      enum IMAPIdleExchangeResult step;
      enum IMAPIdlePhase previous;
      ULONG signals = 0;

      if(ThreadWasAborted())
      {
        result = IMAP_IDLE_LISTENER_ABORTED;
        goto out;
      }

      previous = exchange->state.phase;
      step = AdvanceIMAPIdleExchange(exchange, conn, &timeout, signalMask, &signals);
      if(previous == IMAP_IDLE_SEND_DONE && step == IMAP_IDLE_EXCHANGE_PROGRESS)
        RestartIMAPIdleTimer(timerMask, 60);

      if(step == IMAP_IDLE_EXCHANGE_PROGRESS && exchange->state.syncNeeded)
      {
        if(notify(context) == FALSE)
        {
          E(DBF_NET, "could not retain IMAP IDLE change notification");
          goto out;
        }
        exchange->state.syncNeeded = FALSE;
      }
      else if(step == IMAP_IDLE_EXCHANGE_ESTABLISHED)
      {
        RestartIMAPIdleTimer(timerMask, 27 * 60);
        if(stopping == FALSE && notify(context) == FALSE)
        {
          E(DBF_NET, "could not retain IMAP IDLE catch-up request");
          goto out;
        }
      }
      else if(step == IMAP_IDLE_EXCHANGE_SIGNAL)
      {
        if(signals & abortMask)
        {
          result = IMAP_IDLE_LISTENER_ABORTED;
          goto out;
        }
        if(signals & wakeupMask)
        {
          stopping = TRUE;
          StopIMAPIdle(&exchange->state);
        }
        if(signals & timerMask)
        {
          if(exchange->state.phase == IMAP_IDLE_WAIT_CONTINUATION ||
             exchange->state.phase == IMAP_IDLE_WAIT_COMPLETION)
          {
            W(DBF_NET, "IMAP IDLE response timed out");
            goto out;
          }
          StopIMAPIdle(&exchange->state);
        }
      }
      else if(step == IMAP_IDLE_EXCHANGE_COMPLETE)
      {
        if(exchange->state.syncNeeded && notify(context) == FALSE)
        {
          E(DBF_NET, "could not retain IMAP IDLE change notification");
          goto out;
        }
        if(stopping)
          result = IMAP_IDLE_LISTENER_STOPPED;
        break;
      }
      else if(step == IMAP_IDLE_EXCHANGE_REJECTED)
      {
        result = IMAP_IDLE_LISTENER_REJECTED;
        goto out;
      }
      else if(step == IMAP_IDLE_EXCHANGE_ABORTED)
      {
        result = IMAP_IDLE_LISTENER_ABORTED;
        goto out;
      }
      else if(step == IMAP_IDLE_EXCHANGE_CLOSED)
      {
        result = IMAP_IDLE_LISTENER_DISCONNECTED;
        goto out;
      }
      else if(step == IMAP_IDLE_EXCHANGE_TIMEOUT)
      {
        W(DBF_NET, "IMAP IDLE wait timed out");
        goto out;
      }
      else if(step == IMAP_IDLE_EXCHANGE_ERROR)
        goto out;
    }
  }

out:
  StopThreadTimer();
  SetSignal(0UL, timerMask);
  CleanupThreadTimer();
  free(exchange);
  return result;
}
