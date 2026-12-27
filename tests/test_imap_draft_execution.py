"""Exercise draft upload journal transitions with a simulated IMAP server."""

import pathlib
import subprocess
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


class IMAPDraftExecutionTest(unittest.TestCase):
    def test_journal_survives_retries_failures_and_new_revisions(self):
        source = (ROOT / "src/tcp/imap.c").read_text()
        queue = source[source.index("static BOOL ValidIMAPUploadRecord("):
                       source.index("BOOL RemoveIMAPUploadRecord(")]
        candidate_start = source.index("static BOOL VerifyIMAPDraftCandidate(")
        draft_start = source.index("static enum IMAPUploadExecutionStatus ExecuteIMAPDraftUpload(")
        draft_end = source.index("static enum IMAPUploadExecutionStatus ExecuteIMAPSentUpload(", draft_start)
        execute = (source[candidate_start:draft_start] +
                   source[draft_start:draft_end])
        prune_start = source.index("static BOOL PruneConfirmedIMAPDraftHistory(",
                                   source.index("static BOOL PruneConfirmedIMAPDraftHistory(") + 1)
        prune_end = source.index("\n}\n", prune_start) + 3
        prune = source[prune_start:prune_end]
        retry = source[source.index("struct IMAPDraftHistoryEntry\n"):
                       source.index("static BOOL IsFinalIMAPDraftSnapshot(", prune_end)]
        harness = r'''
#include <assert.h>
#include <ctype.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef int BOOL;
typedef long IPTR;
#define TRUE 1
#define FALSE 0
#define SIZE_PATHFILE 256
#define IMAP_DRAFT_SNAPSHOT_PREFIX ".imd-"
#define DOSFALSE 0
#define W(...) ((void)0)
enum IMAPAppendStatus {
  IMAP_APPEND_NOT_ATTEMPTED, IMAP_APPEND_REJECTED, IMAP_APPEND_UNKNOWN, IMAP_APPEND_CONFIRMED
};
enum IMAPUploadPhase { IMAP_UPLOAD_PENDING, IMAP_UPLOAD_UNCERTAIN, IMAP_UPLOAD_CONFIRMED, IMAP_UPLOAD_CANCELLED, IMAP_UPLOAD_MOVE_UNCERTAIN };
enum IMAPUploadQueueKind { IMAP_UPLOAD_QUEUE_SENT, IMAP_UPLOAD_QUEUE_DRAFT };
enum IMAPDraftUploadReadiness {
  IMAP_DRAFT_UPLOAD_INVALID, IMAP_DRAFT_UPLOAD_READY, IMAP_DRAFT_UPLOAD_WAIT_PREDECESSOR,
  IMAP_DRAFT_UPLOAD_UNCERTAIN, IMAP_DRAFT_UPLOAD_UNRESOLVED_PREDECESSOR,
  IMAP_DRAFT_UPLOAD_UIDVALIDITY_CHANGED, IMAP_DRAFT_UPLOAD_ALREADY_CONFIRMED
};
enum IMAPUploadExecutionStatus {
  IMAP_UPLOAD_EXECUTION_ERROR, IMAP_UPLOAD_ALREADY_RECORDED, IMAP_UPLOAD_CONNECTION_ERROR,
  IMAP_UPLOAD_EXECUTION_FINISHED, IMAP_UPLOAD_FINAL_STATE_ERROR
};
enum IMAPSyncOperation {
  IMAP_SYNC_UPLOAD_SELECTED, IMAP_SYNC_UPLOAD_MAP, IMAP_SYNC_UPLOAD_DRAFT_MAP, IMAP_SYNC_PREPARE_DRAFT_COMPARE
};
struct IMAPUploadRecord {
  struct IMAPUploadRecord *next;
  char filenameKey[18];
  enum IMAPUploadPhase phase;
  unsigned long uidValidity, uid;
  char draftKey[18];
  unsigned long revision, previousRevision, previousUidValidity, previousUid;
};
struct IMAPUploadQueue { enum IMAPUploadQueueKind kind; struct IMAPUploadRecord *records; };
struct IMAPAppendResult { enum IMAPAppendStatus status; unsigned long uidValidity, uid; };
struct IMAPSelection { unsigned long uidValidity, uidNext; };
struct IMAPUIDMapping { unsigned long uid; char filenameKey[18]; };
struct IMAPStatusFetchBatch { int present; };
struct IMAPStatusFetchResult { unsigned long uid; BOOL isDraft; };
struct Folder { char Fullpath[SIZE_PATHFILE]; };
struct MailServerNode { int unused; };
struct Connection { int unused; };
struct TempFile { FILE *FP; };
struct IMAPSyncRequest {
  struct MailServerNode *server;
  const char *mailbox;
  struct Folder *lockedFolder;
  struct TempFile *sentFile;
  struct TempFile *comparisonFile;
  char draftSnapshotKey[18], filenameKey[18];
  unsigned long selectedUidValidity, uidValidity, uid;
  BOOL allowRecordedRetry;
};
static size_t strlcpy(char *dst, const char *src, size_t size) {
  size_t len = strlen(src), n = len < size - 1 ? len : size - 1;
  memcpy(dst, src, n); dst[n] = 0; return len;
}
'''
        stubs = r'''
static struct IMAPUploadRecord disk[4];
static int disk_count, saves, fail_save, fail_draft_map, fail_delete, appends;
static int fetch_ok = 1, fetch_present = 1, fetch_present_uid, fetch_count;
static struct Connection connection;
static struct IMAPAppendResult response;
static struct IMAPStatusFetchResult fetched;
static struct TempFile comparisonFile;
static int delete_count;
static int draft_map_calls;
static char deleted_paths[4][SIZE_PATHFILE];
static char append_snapshot_key[18] = "abcdefghijkl.001,";
static BOOL snapshot_matches = TRUE;
static int verification_calls;
static BOOL VerifyIMAPDraftServerCopy(struct Connection *conn, int *number,
                                      unsigned long uid, struct TempFile *expected) {
  (void)conn; (void)number;
  assert(uid == 42 && expected == &comparisonFile);
  verification_calls++;
  return snapshot_matches;
}
static BOOL LoadIMAPDraftUploadQueue(const struct Folder *folder, const struct MailServerNode *server,
                                     const char *mailbox, struct IMAPUploadQueue *queue) {
  int i;
  (void)folder; (void)server; (void)mailbox;
  queue->kind = IMAP_UPLOAD_QUEUE_DRAFT; queue->records = NULL;
  for (i = 0; i < disk_count; i++) {
    struct IMAPUploadRecord *record = malloc(sizeof(*record)); assert(record);
    *record = disk[i]; record->next = queue->records; queue->records = record;
  }
  return TRUE;
}
static BOOL SaveIMAPUploadQueue(const struct Folder *folder, const struct MailServerNode *server,
                                const struct IMAPUploadQueue *queue) {
  const struct IMAPUploadRecord *record;
  (void)folder; (void)server;
  saves++;
  if (saves == fail_save) return FALSE;
  disk_count = 0;
  for (record = queue->records; record; record = record->next) {
    assert(disk_count < 4); disk[disk_count] = *record; disk[disk_count++].next = NULL;
  }
  return TRUE;
}
static char *AddPath(char *path, const char *directory, const char *name, size_t size) {
  int length = snprintf(path, size, "%s/%s", directory, name);
  return length >= 0 && (size_t)length < size ? path : NULL;
}
static BOOL DeleteFile(const char *path) {
  assert(delete_count < 4);
  strlcpy(deleted_paths[delete_count++], path, sizeof(deleted_paths[0]));
  return fail_delete ? FALSE : TRUE;
}
static BOOL FileExists(const char *path) { (void)path; return fail_delete; }
static struct IMAPUploadRecord *on_disk(const char *key) {
  int i;
  for (i = 0; i < disk_count; i++)
    if (!strcmp(disk[i].filenameKey, key)) return &disk[i];
  return NULL;
}
static struct Connection *ConnectToIMAPServer(struct MailServerNode *server, int *number) {
  (void)server; (void)number; return &connection;
}
static void DeleteConnection(struct Connection *conn) { assert(conn == &connection); }
static BOOL AppendQuotedString(char **cursor, size_t *remaining, const char *value, BOOL space) {
  size_t len = strlen(value);
  (void)space; if (*remaining < len + 1) return FALSE;
  memcpy(*cursor, value, len + 1); *cursor += len; *remaining -= len; return TRUE;
}
static BOOL ReadSelectionInfo(const char *line, void *data) {
  struct IMAPSelection *selection = data; (void)line;
  selection->uidValidity = 7; return TRUE;
}
static BOOL SendIMAPCommand(struct Connection *conn, int *number, const char *command, BOOL literal,
                            BOOL (*handler)(const char *, void *), void *data) {
  (void)conn; (void)number; (void)command; (void)literal; return handler("", data);
}
static IPTR SendIMAPSyncRequest(struct IMAPSyncRequest *request, enum IMAPSyncOperation op) {
  if (op == IMAP_SYNC_UPLOAD_DRAFT_MAP) {
    draft_map_calls++;
    return !fail_draft_map;
  }
  if (op == IMAP_SYNC_PREPARE_DRAFT_COMPARE) {
    request->comparisonFile = &comparisonFile;
    return TRUE;
  }
  assert(op == IMAP_SYNC_UPLOAD_SELECTED && request->selectedUidValidity == 7); return TRUE;
}
static BOOL FetchIMAPStatusBatch(struct Connection *conn, int *number,
                                 struct IMAPUIDMapping *const mappings[], size_t count,
                                 struct IMAPStatusFetchBatch *batch) {
  (void)conn; (void)number;
  assert(count == 1 && (mappings[0]->uid == 42 || mappings[0]->uid == 43));
  fetch_count++;
  batch->present = fetch_present || (unsigned long)fetch_present_uid == mappings[0]->uid;
  return fetch_ok;
}
static const struct IMAPStatusFetchResult *FindIMAPStatusFetchResult(
    const struct IMAPStatusFetchBatch *batch, unsigned long uid) {
  assert(uid == 42 || uid == 43); fetched.uid = uid; return batch->present ? &fetched : NULL;
}
static struct IMAPAppendResult AppendIMAPDraftLiteral(struct Connection *conn, int *number,
                                                       const char *mailbox, FILE *message) {
  (void)conn; (void)number; (void)mailbox; (void)message;
  assert(disk_count && on_disk(append_snapshot_key)->phase == IMAP_UPLOAD_UNCERTAIN);
  appends++; return response;
}
'''
        main = r'''
static void initialize(struct Folder *folder, struct MailServerNode *server, BOOL successor) {
  struct IMAPUploadQueue queue = { IMAP_UPLOAD_QUEUE_DRAFT, NULL };
  fetched.isDraft = TRUE;
  snapshot_matches = TRUE;
  assert(SetIMAPDraftUploadRecord(&queue, "abcdefghijkl.001,", "mnopqrstuvwx.002,",
                                 1, 0, 0, 0, IMAP_UPLOAD_PENDING, 0, 0));
  if (successor)
    assert(SetIMAPDraftUploadRecord(&queue, "ABCDEFGHIJKL.003,", "mnopqrstuvwx.002,",
                                   2, 1, 0, 0, IMAP_UPLOAD_PENDING, 0, 0));
  fail_save = fail_draft_map = fail_delete = 0;
  assert(SaveIMAPUploadQueue(folder, server, &queue));
  FreeIMAPUploadQueue(&queue);
  saves = appends = draft_map_calls = 0;
  strlcpy(append_snapshot_key, "abcdefghijkl.001,", sizeof(append_snapshot_key));
}
static void initialize_history(struct Folder *folder, struct MailServerNode *server) {
  struct IMAPUploadQueue queue;
  struct IMAPUploadRecord swap;
  initialize(folder, server, FALSE);
  assert(LoadIMAPDraftUploadQueue(folder, server, "Drafts", &queue));
  assert(SetIMAPDraftUploadRecord(&queue, "abcdefghijkl.001,", "mnopqrstuvwx.002,",
                                 1, 0, 0, 0, IMAP_UPLOAD_CONFIRMED, 7, 42));
  assert(SetIMAPDraftUploadRecord(&queue, "ABCDEFGHIJKL.003,", "mnopqrstuvwx.002,",
                                 2, 1, 0, 0, IMAP_UPLOAD_CONFIRMED, 7, 43));
  assert(SetIMAPDraftUploadRecord(&queue, "ZYXWVUTSRQPO.004,", "mnopqrstuvwx.002,",
                                 3, 2, 0, 0, IMAP_UPLOAD_CONFIRMED, 7, 44));
  assert(SaveIMAPUploadQueue(folder, server, &queue));
  FreeIMAPUploadQueue(&queue);
  assert(disk_count == 3 && disk[0].revision == 3 && disk[2].revision == 1);
  swap = disk[0]; disk[0] = disk[2]; disk[2] = swap;
  delete_count = fetch_count = fetch_present_uid = 0;
  fetch_ok = 1; fetch_present = 0;
}
int main(void) {
  struct Folder folder = {0};
  struct MailServerNode server = {0};
  struct TempFile temp;
  struct IMAPSyncRequest request;
  struct IMAPAppendResult result;
  struct IMAPUploadQueue queue;
  unsigned long uid;
  {
    struct IMAPUploadRecord candidate = {0};
    struct IMAPStatusFetchResult status = {42, TRUE};
    int number = 1;
    candidate.phase = IMAP_UPLOAD_CONFIRMED;
    candidate.uidValidity = 7; candidate.uid = 42;
    assert(!VerifyIMAPDraftCandidate(&connection, &number, 8, &candidate, &status, &comparisonFile));
    status.uid = 43;
    assert(!VerifyIMAPDraftCandidate(&connection, &number, 7, &candidate, &status, &comparisonFile));
    status.uid = 42; status.isDraft = FALSE;
    assert(!VerifyIMAPDraftCandidate(&connection, &number, 7, &candidate, &status, &comparisonFile));
    status.isDraft = TRUE; candidate.phase = IMAP_UPLOAD_UNCERTAIN;
    assert(!VerifyIMAPDraftCandidate(&connection, &number, 7, &candidate, &status, &comparisonFile));
    assert(verification_calls == 0);
    candidate.phase = IMAP_UPLOAD_CONFIRMED; snapshot_matches = FALSE;
    assert(!VerifyIMAPDraftCandidate(&connection, &number, 7, &candidate, &status, &comparisonFile));
    snapshot_matches = TRUE;
    assert(VerifyIMAPDraftCandidate(&connection, &number, 7, &candidate, &status, &comparisonFile));
    assert(verification_calls == 2);
  }
  temp.FP = tmpfile(); assert(temp.FP);
  memset(&request, 0, sizeof(request));
  request.lockedFolder = &folder; request.sentFile = &temp;
  strcpy(request.draftSnapshotKey, "abcdefghijkl.001,");

  initialize(&folder, &server, TRUE);
  response.status = IMAP_APPEND_REJECTED;
  assert(ExecuteIMAPDraftUpload(&request, &server, "Drafts", &result) == IMAP_UPLOAD_EXECUTION_FINISHED);
  assert(appends == 1 && on_disk(request.draftSnapshotKey)->phase == IMAP_UPLOAD_PENDING);
  response.status = IMAP_APPEND_CONFIRMED; response.uidValidity = 7; response.uid = 42;
  assert(ExecuteIMAPDraftUpload(&request, &server, "Drafts", &result) == IMAP_UPLOAD_EXECUTION_FINISHED);
  assert(appends == 2 && disk_count == 2 && on_disk(request.draftSnapshotKey)->uid == 42);
  assert(LoadIMAPDraftUploadQueue(&folder, &server, "Drafts", &queue));
  assert(GetIMAPDraftUploadReadiness(&queue, "ABCDEFGHIJKL.003,", 7, &uid) == IMAP_DRAFT_UPLOAD_READY);
  assert(uid == 42); FreeIMAPUploadQueue(&queue);
  assert(ExecuteIMAPDraftUpload(&request, &server, "Drafts", &result) == IMAP_UPLOAD_ALREADY_RECORDED);
  assert(appends == 2);

  initialize(&folder, &server, TRUE);
  response.status = IMAP_APPEND_CONFIRMED; response.uidValidity = 0; response.uid = 0;
  assert(ExecuteIMAPDraftUpload(&request, &server, "Drafts", &result) == IMAP_UPLOAD_FINAL_STATE_ERROR);
  assert(on_disk(request.draftSnapshotKey)->phase == IMAP_UPLOAD_CONFIRMED &&
         on_disk(request.draftSnapshotKey)->uid == 0 && appends == 1 && !draft_map_calls);
  assert(ExecuteIMAPDraftUpload(&request, &server, "Drafts", &result) == IMAP_UPLOAD_ALREADY_RECORDED);
  assert(appends == 1);
  strcpy(request.draftSnapshotKey, "ABCDEFGHIJKL.003,");
  assert(ExecuteIMAPDraftUpload(&request, &server, "Drafts", &result) == IMAP_UPLOAD_EXECUTION_ERROR);
  assert(appends == 1 && on_disk(request.draftSnapshotKey)->phase == IMAP_UPLOAD_PENDING);

  strcpy(request.draftSnapshotKey, "abcdefghijkl.001,");
  initialize(&folder, &server, TRUE);
  response.status = IMAP_APPEND_CONFIRMED; response.uidValidity = 8; response.uid = 42;
  assert(ExecuteIMAPDraftUpload(&request, &server, "Drafts", &result) == IMAP_UPLOAD_FINAL_STATE_ERROR);
  assert(on_disk(request.draftSnapshotKey)->phase == IMAP_UPLOAD_CONFIRMED &&
         on_disk(request.draftSnapshotKey)->uidValidity == 8 && appends == 1 && !draft_map_calls);
  assert(ExecuteIMAPDraftUpload(&request, &server, "Drafts", &result) == IMAP_UPLOAD_ALREADY_RECORDED);
  assert(appends == 1);
  strcpy(request.draftSnapshotKey, "ABCDEFGHIJKL.003,");
  assert(ExecuteIMAPDraftUpload(&request, &server, "Drafts", &result) == IMAP_UPLOAD_EXECUTION_ERROR);
  assert(appends == 1 && on_disk(request.draftSnapshotKey)->phase == IMAP_UPLOAD_PENDING);
  strcpy(request.draftSnapshotKey, "abcdefghijkl.001,");

  initialize_history(&folder, &server);
  on_disk("ABCDEFGHIJKL.003,")->phase = IMAP_UPLOAD_CANCELLED;
  on_disk("ABCDEFGHIJKL.003,")->uidValidity = on_disk("ABCDEFGHIJKL.003,")->uid = 0;
  on_disk("ZYXWVUTSRQPO.004,")->phase = IMAP_UPLOAD_PENDING;
  on_disk("ZYXWVUTSRQPO.004,")->uidValidity = on_disk("ZYXWVUTSRQPO.004,")->uid = 0;
  strcpy(request.draftSnapshotKey, "ZYXWVUTSRQPO.004,");
  strcpy(append_snapshot_key, request.draftSnapshotKey);
  response.status = IMAP_APPEND_CONFIRMED; response.uidValidity = 7; response.uid = 44;
  assert(ExecuteIMAPDraftUpload(&request, &server, "Drafts", &result) == IMAP_UPLOAD_EXECUTION_FINISHED);
  assert(appends == 1 && fetch_count == 0 &&
         on_disk("abcdefghijkl.001,")->uid == 42 &&
         on_disk("ABCDEFGHIJKL.003,")->phase == IMAP_UPLOAD_CANCELLED &&
         on_disk(request.draftSnapshotKey)->uid == 44);
  strcpy(request.draftSnapshotKey, "abcdefghijkl.001,");

  {
    struct IMAPUploadRecord *current;
    struct IMAPSyncRequest syncRequest;
    strcpy(folder.Fullpath, "folder");
    initialize(&folder, &server, FALSE);
    assert(LoadIMAPDraftUploadQueue(&folder, &server, "Drafts", &queue));
    assert(SetIMAPDraftUploadRecord(&queue, "abcdefghijkl.001,", "mnopqrstuvwx.002,",
                                   1, 0, 0, 0, IMAP_UPLOAD_CONFIRMED, 7, 42));
    assert(SetIMAPDraftUploadRecord(&queue, "ABCDEFGHIJKL.003,", "mnopqrstuvwx.002,",
                                   2, 1, 0, 0, IMAP_UPLOAD_CONFIRMED, 7, 43));
    assert(SetIMAPDraftUploadRecord(&queue, "ZYXWVUTSRQPO.004,", "mnopqrstuvwx.002,",
                                   3, 2, 0, 0, IMAP_UPLOAD_PENDING, 0, 0));
    assert(SaveIMAPUploadQueue(&folder, &server, &queue));
    FreeIMAPUploadQueue(&queue);
    assert(LoadIMAPDraftUploadQueue(&folder, &server, "Drafts", &queue));
    for (current = queue.records; current != NULL; current = current->next)
      if (!strcmp(current->filenameKey, "ABCDEFGHIJKL.003,")) break;
    assert(current != NULL);
    memset(&syncRequest, 0, sizeof(syncRequest));
    syncRequest.server = &server;
    syncRequest.lockedFolder = &folder;
    delete_count = 0;
    fail_save = 0;
    assert(PruneConfirmedIMAPDraftHistory(&syncRequest, &queue, current, FALSE));
    assert(on_disk("abcdefghijkl.001,") != NULL && current->previousRevision == 1 &&
           delete_count == 0);
    assert(PruneConfirmedIMAPDraftHistory(&syncRequest, &queue, current, TRUE));
    assert(on_disk("abcdefghijkl.001,") == NULL &&
           on_disk("ABCDEFGHIJKL.003,")->previousRevision == 0 &&
           on_disk("ZYXWVUTSRQPO.004,")->previousRevision == 2);
    assert(delete_count == 1 && !strcmp(deleted_paths[0], "folder/.imd-abcdefghijkl.001,"));
    assert(GetIMAPDraftUploadReadiness(&queue, "ZYXWVUTSRQPO.004,", 7, &uid) ==
           IMAP_DRAFT_UPLOAD_READY && uid == 43);
    FreeIMAPUploadQueue(&queue);
  }

  {
    struct IMAPUploadRecord *current;
    struct IMAPSyncRequest syncRequest;
    initialize(&folder, &server, FALSE);
    assert(LoadIMAPDraftUploadQueue(&folder, &server, "Drafts", &queue));
    assert(SetIMAPDraftUploadRecord(&queue, "abcdefghijkl.001,", "mnopqrstuvwx.002,",
                                   1, 0, 0, 0, IMAP_UPLOAD_CONFIRMED, 7, 42));
    assert(SetIMAPDraftUploadRecord(&queue, "ABCDEFGHIJKL.003,", "mnopqrstuvwx.002,",
                                   2, 1, 0, 0, IMAP_UPLOAD_CONFIRMED, 7, 43));
    assert(SaveIMAPUploadQueue(&folder, &server, &queue));
    FreeIMAPUploadQueue(&queue);
    assert(LoadIMAPDraftUploadQueue(&folder, &server, "Drafts", &queue));
    for (current = queue.records; current != NULL; current = current->next)
      if (!strcmp(current->filenameKey, "ABCDEFGHIJKL.003,")) break;
    assert(current != NULL);
    memset(&syncRequest, 0, sizeof(syncRequest));
    syncRequest.server = &server;
    syncRequest.lockedFolder = &folder;
    delete_count = 0;
    {
      struct IMAPUploadRecord barrier = {0};
      barrier.phase = IMAP_UPLOAD_MOVE_UNCERTAIN;
      strcpy(barrier.draftKey, current->draftKey);
      barrier.next = queue.records;
      queue.records = &barrier;
      assert(PruneConfirmedIMAPDraftHistory(&syncRequest, &queue, current, TRUE));
      assert(delete_count == 0 && current->previousRevision == 1 &&
             on_disk("abcdefghijkl.001,") != NULL);
      queue.records = barrier.next;
    }
    fail_delete = 1;
    assert(!PruneConfirmedIMAPDraftHistory(&syncRequest, &queue, current, TRUE));
    assert(on_disk("abcdefghijkl.001,") != NULL &&
           on_disk("ABCDEFGHIJKL.003,")->previousRevision == 1 &&
           delete_count == 1);
    fail_delete = 0;
    delete_count = 0;
    assert(PruneConfirmedIMAPDraftHistory(&syncRequest, &queue, current, FALSE));
    assert(on_disk("abcdefghijkl.001,") != NULL && delete_count == 0);
    assert(PruneConfirmedIMAPDraftHistory(&syncRequest, &queue, current, TRUE));
    assert(on_disk("abcdefghijkl.001,") == NULL && delete_count == 1);
    FreeIMAPUploadQueue(&queue);
  }

  {
    struct IMAPUploadRecord *current;
    struct IMAPSyncRequest syncRequest;
    size_t deletedBefore;
    initialize(&folder, &server, FALSE);
    assert(LoadIMAPDraftUploadQueue(&folder, &server, "Drafts", &queue));
    assert(SetIMAPDraftUploadRecord(&queue, "abcdefghijkl.001,", "mnopqrstuvwx.002,",
                                   1, 0, 0, 0, IMAP_UPLOAD_CONFIRMED, 7, 42));
    assert(SetIMAPDraftUploadRecord(&queue, "ABCDEFGHIJKL.003,", "mnopqrstuvwx.002,",
                                   2, 1, 0, 0, IMAP_UPLOAD_CONFIRMED, 7, 43));
    assert(SaveIMAPUploadQueue(&folder, &server, &queue));
    FreeIMAPUploadQueue(&queue);
    assert(LoadIMAPDraftUploadQueue(&folder, &server, "Drafts", &queue));
    for (current = queue.records; current != NULL; current = current->next)
      if (!strcmp(current->filenameKey, "ABCDEFGHIJKL.003,")) break;
    assert(current != NULL);
    memset(&syncRequest, 0, sizeof(syncRequest));
    syncRequest.server = &server;
    syncRequest.lockedFolder = &folder;
    deletedBefore = (size_t)delete_count;
    fail_save = saves + 1;
    assert(!PruneConfirmedIMAPDraftHistory(&syncRequest, &queue, current, TRUE));
    assert(current->previousRevision == 1);
    assert(on_disk("abcdefghijkl.001,") != NULL);
    assert((size_t)delete_count == deletedBefore);
    fail_save = 0;
    FreeIMAPUploadQueue(&queue);
  }

  {
    struct IMAPUploadRecord *current;
    struct IMAPSyncRequest syncRequest;
    int savesBefore;
    initialize(&folder, &server, FALSE);
    assert(LoadIMAPDraftUploadQueue(&folder, &server, "Drafts", &queue));
    assert(SetIMAPDraftUploadRecord(&queue, "abcdefghijkl.001,", "mnopqrstuvwx.002,",
                                   1, 0, 0, 0, IMAP_UPLOAD_UNCERTAIN, 0, 0));
    assert(SetIMAPDraftUploadRecord(&queue, "ABCDEFGHIJKL.003,", "mnopqrstuvwx.002,",
                                   2, 1, 0, 0, IMAP_UPLOAD_CONFIRMED, 7, 43));
    assert(SaveIMAPUploadQueue(&folder, &server, &queue));
    FreeIMAPUploadQueue(&queue);
    assert(LoadIMAPDraftUploadQueue(&folder, &server, "Drafts", &queue));
    for (current = queue.records; current != NULL; current = current->next)
      if (!strcmp(current->filenameKey, "ABCDEFGHIJKL.003,")) break;
    assert(current != NULL);
    memset(&syncRequest, 0, sizeof(syncRequest));
    syncRequest.server = &server;
    syncRequest.lockedFolder = &folder;
    savesBefore = saves;
    delete_count = 0;
    assert(PruneConfirmedIMAPDraftHistory(&syncRequest, &queue, current, TRUE));
    assert(current->previousRevision == 1 && on_disk("abcdefghijkl.001,") != NULL &&
           delete_count == 0 && saves == savesBefore);
    FreeIMAPUploadQueue(&queue);
  }

  {
    struct IMAPUploadRecord *current;
    struct IMAPSyncRequest syncRequest;
    int savesBefore;
    initialize(&folder, &server, FALSE);
    assert(LoadIMAPDraftUploadQueue(&folder, &server, "Drafts", &queue));
    strcpy(queue.records->draftKey, "xxxxxxxxxxxx.005,");
    assert(SetIMAPDraftUploadRecord(&queue, "ABCDEFGHIJKL.003,", "mnopqrstuvwx.002,",
                                   2, 1, 0, 0, IMAP_UPLOAD_CONFIRMED, 7, 43));
    assert(SaveIMAPUploadQueue(&folder, &server, &queue));
    for (current = queue.records; current != NULL; current = current->next)
      if (current->revision == 2) break;
    assert(current);
    memset(&syncRequest, 0, sizeof(syncRequest));
    syncRequest.server = &server; syncRequest.lockedFolder = &folder;
    savesBefore = saves; delete_count = 0;
    assert(PruneConfirmedIMAPDraftHistory(&syncRequest, &queue, current, FALSE));
    assert(current->previousRevision == 1 && saves == savesBefore && delete_count == 0);
    assert(PruneConfirmedIMAPDraftHistory(&syncRequest, &queue, current, TRUE));
    assert(current->previousRevision == 1 && saves == savesBefore && delete_count == 0);
    FreeIMAPUploadQueue(&queue);
  }

  {
    struct IMAPUploadRecord *current;
    struct IMAPSyncRequest syncRequest;
    initialize(&folder, &server, FALSE);
    assert(LoadIMAPDraftUploadQueue(&folder, &server, "Drafts", &queue));
    assert(SetIMAPDraftUploadRecord(&queue, "abcdefghijkl.001,", "mnopqrstuvwx.002,",
                                   1, 0, 0, 0, IMAP_UPLOAD_CONFIRMED, 7, 42));
    assert(SetIMAPDraftUploadRecord(&queue, "ABCDEFGHIJKL.003,", "mnopqrstuvwx.002,",
                                   2, 1, 0, 0, IMAP_UPLOAD_CONFIRMED, 7, 43));
    assert(SetIMAPDraftUploadRecord(&queue, "ZYXWVUTSRQPO.004,", "mnopqrstuvwx.002,",
                                   3, 2, 0, 0, IMAP_UPLOAD_CONFIRMED, 7, 44));
    assert(SaveIMAPUploadQueue(&folder, &server, &queue));
    for (current = queue.records; current != NULL; current = current->next)
      if (current->revision == 3) break;
    assert(current);
    memset(&syncRequest, 0, sizeof(syncRequest));
    syncRequest.server = &server; syncRequest.lockedFolder = &folder;
    delete_count = 0;
    assert(PruneConfirmedIMAPDraftHistory(&syncRequest, &queue, current, TRUE));
    assert(delete_count == 0 && current->previousRevision == 2 &&
           on_disk("abcdefghijkl.001,") && on_disk("ABCDEFGHIJKL.003,"));
    FreeIMAPUploadQueue(&queue);
  }

  {
    strcpy(folder.Fullpath, "folder");
    initialize(&folder, &server, FALSE);
    assert(LoadIMAPDraftUploadQueue(&folder, &server, "Drafts", &queue));
    assert(SetIMAPDraftUploadRecord(&queue, "abcdefghijkl.001,", "mnopqrstuvwx.002,",
                                   1, 0, 0, 0, IMAP_UPLOAD_CONFIRMED, 7, 42));
    assert(SetIMAPDraftUploadRecord(&queue, "ABCDEFGHIJKL.003,", "mnopqrstuvwx.002,",
                                   2, 1, 0, 0, IMAP_UPLOAD_PENDING, 0, 0));
    assert(SaveIMAPUploadQueue(&folder, &server, &queue));
    FreeIMAPUploadQueue(&queue);
    strlcpy(request.draftSnapshotKey, "ABCDEFGHIJKL.003,", sizeof(request.draftSnapshotKey));
    strlcpy(append_snapshot_key, request.draftSnapshotKey, sizeof(append_snapshot_key));
    response.status = IMAP_APPEND_CONFIRMED; response.uidValidity = 7; response.uid = 43;
    fetched.isDraft = TRUE; fetch_present = fetch_ok = 1; snapshot_matches = TRUE;
    delete_count = draft_map_calls = 0;
    assert(ExecuteIMAPDraftUpload(&request, &server, "Drafts", &result) ==
           IMAP_UPLOAD_EXECUTION_FINISHED);
    assert(draft_map_calls == 1 && delete_count == 0);
    assert(on_disk("abcdefghijkl.001,") != NULL &&
           on_disk("ABCDEFGHIJKL.003,")->phase == IMAP_UPLOAD_CONFIRMED &&
           on_disk("ABCDEFGHIJKL.003,")->uid == 43 &&
           on_disk("ABCDEFGHIJKL.003,")->previousRevision == 1 &&
           on_disk("ABCDEFGHIJKL.003,")->previousUidValidity == 0 &&
           on_disk("ABCDEFGHIJKL.003,")->previousUid == 0);
    strlcpy(request.draftSnapshotKey, "abcdefghijkl.001,", sizeof(request.draftSnapshotKey));
  }

  {
    strcpy(folder.Fullpath, "folder");
    initialize(&folder, &server, FALSE);
    assert(LoadIMAPDraftUploadQueue(&folder, &server, "Drafts", &queue));
    assert(SetIMAPDraftUploadRecord(&queue, "abcdefghijkl.001,", "mnopqrstuvwx.002,",
                                   1, 0, 0, 0, IMAP_UPLOAD_CONFIRMED, 7, 42));
    assert(SetIMAPDraftUploadRecord(&queue, "ABCDEFGHIJKL.003,", "mnopqrstuvwx.002,",
                                   2, 1, 0, 0, IMAP_UPLOAD_PENDING, 0, 0));
    assert(SaveIMAPUploadQueue(&folder, &server, &queue));
    FreeIMAPUploadQueue(&queue);
    strlcpy(request.draftSnapshotKey, "ABCDEFGHIJKL.003,", sizeof(request.draftSnapshotKey));
    strlcpy(append_snapshot_key, request.draftSnapshotKey, sizeof(append_snapshot_key));
    response.status = IMAP_APPEND_CONFIRMED; response.uidValidity = 7; response.uid = 43;
    fetched.isDraft = TRUE; fetch_present = 0; fetch_ok = 1; snapshot_matches = TRUE;
    delete_count = draft_map_calls = 0;
    fail_delete = 1;
    assert(ExecuteIMAPDraftUpload(&request, &server, "Drafts", &result) ==
           IMAP_UPLOAD_EXECUTION_FINISHED);
    assert(result.status == IMAP_APPEND_CONFIRMED && appends == 1 &&
           on_disk("ABCDEFGHIJKL.003,")->phase == IMAP_UPLOAD_CONFIRMED &&
           on_disk("abcdefghijkl.001,") != NULL);
    fail_delete = 0;
    assert(ExecuteIMAPDraftUpload(&request, &server, "Drafts", &result) ==
           IMAP_UPLOAD_ALREADY_RECORDED);
    assert(appends == 1);
    fetch_present = 1;
    strlcpy(request.draftSnapshotKey, "abcdefghijkl.001,", sizeof(request.draftSnapshotKey));
  }

  initialize(&folder, &server, FALSE);
  response.status = IMAP_APPEND_CONFIRMED; response.uidValidity = 7; response.uid = 42;
  fail_draft_map = 1;
  assert(ExecuteIMAPDraftUpload(&request, &server, "Drafts", &result) == IMAP_UPLOAD_FINAL_STATE_ERROR);
  assert(appends == 1 && on_disk(request.draftSnapshotKey)->phase == IMAP_UPLOAD_CONFIRMED &&
         on_disk(request.draftSnapshotKey)->uid == 42 && result.status == IMAP_APPEND_CONFIRMED);
  fail_draft_map = 0;
  assert(ExecuteIMAPDraftUpload(&request, &server, "Drafts", &result) == IMAP_UPLOAD_ALREADY_RECORDED);
  assert(appends == 1);

  initialize(&folder, &server, FALSE);
  assert(LoadIMAPDraftUploadQueue(&folder, &server, "Drafts", &queue));
  assert(SetIMAPDraftUploadRecord(&queue, "abcdefghijkl.001,", "mnopqrstuvwx.002,",
                                 1, 0, 0, 0, IMAP_UPLOAD_CONFIRMED, 7, 42));
  assert(SetIMAPDraftUploadRecord(&queue, "ABCDEFGHIJKL.003,", "mnopqrstuvwx.002,",
                                 2, 1, 0, 0, IMAP_UPLOAD_PENDING, 0, 0));
  assert(SaveIMAPUploadQueue(&folder, &server, &queue));
  FreeIMAPUploadQueue(&queue);
  strcpy(request.draftSnapshotKey, "ABCDEFGHIJKL.003,");
  fetched.isDraft = FALSE;
  assert(ExecuteIMAPDraftUpload(&request, &server, "Drafts", &result) == IMAP_UPLOAD_EXECUTION_ERROR);
  assert(appends == 0 && on_disk(request.draftSnapshotKey)->phase == IMAP_UPLOAD_PENDING);

  initialize(&folder, &server, FALSE);
  assert(LoadIMAPDraftUploadQueue(&folder, &server, "Drafts", &queue));
  assert(SetIMAPDraftUploadRecord(&queue, "abcdefghijkl.001,", "mnopqrstuvwx.002,",
                                 1, 0, 0, 0, IMAP_UPLOAD_CONFIRMED, 7, 42));
  assert(SetIMAPDraftUploadRecord(&queue, "ABCDEFGHIJKL.003,", "mnopqrstuvwx.002,",
                                 2, 1, 0, 0, IMAP_UPLOAD_PENDING, 0, 0));
  assert(SaveIMAPUploadQueue(&folder, &server, &queue));
  FreeIMAPUploadQueue(&queue);
  strcpy(request.draftSnapshotKey, "ABCDEFGHIJKL.003,");
  snapshot_matches = FALSE;
  assert(ExecuteIMAPDraftUpload(&request, &server, "Drafts", &result) == IMAP_UPLOAD_EXECUTION_ERROR);
  assert(appends == 0 && on_disk(request.draftSnapshotKey)->phase == IMAP_UPLOAD_PENDING);

  strcpy(request.draftSnapshotKey, "abcdefghijkl.001,");
  initialize(&folder, &server, FALSE);
  response.status = IMAP_APPEND_NOT_ATTEMPTED; response.uidValidity = response.uid = 0;
  assert(ExecuteIMAPDraftUpload(&request, &server, "Drafts", &result) == IMAP_UPLOAD_EXECUTION_ERROR);
  assert(on_disk(request.draftSnapshotKey)->phase == IMAP_UPLOAD_PENDING && appends == 1);

  initialize(&folder, &server, FALSE);
  response.status = IMAP_APPEND_CONFIRMED; response.uidValidity = 7; response.uid = 42;
  fail_save = 3;
  assert(ExecuteIMAPDraftUpload(&request, &server, "Drafts", &result) == IMAP_UPLOAD_FINAL_STATE_ERROR);
  assert(on_disk(request.draftSnapshotKey)->phase == IMAP_UPLOAD_UNCERTAIN && appends == 1);
  fail_save = 0;
  assert(ExecuteIMAPDraftUpload(&request, &server, "Drafts", &result) == IMAP_UPLOAD_EXECUTION_FINISHED);
  assert(appends == 1);

  initialize(&folder, &server, FALSE);
  response.status = IMAP_APPEND_NOT_ATTEMPTED; response.uidValidity = response.uid = 0;
  fail_save = 3;
  assert(ExecuteIMAPDraftUpload(&request, &server, "Drafts", &result) == IMAP_UPLOAD_FINAL_STATE_ERROR);
  assert(on_disk(request.draftSnapshotKey)->phase == IMAP_UPLOAD_UNCERTAIN);
  fail_save = 0;
  assert(ExecuteIMAPDraftUpload(&request, &server, "Drafts", &result) == IMAP_UPLOAD_EXECUTION_FINISHED);
  assert(appends == 1 && on_disk(request.draftSnapshotKey)->phase == IMAP_UPLOAD_UNCERTAIN);

  initialize(&folder, &server, FALSE);
  response.status = IMAP_APPEND_UNKNOWN;
  assert(ExecuteIMAPDraftUpload(&request, &server, "Drafts", &result) == IMAP_UPLOAD_EXECUTION_FINISHED);
  assert(on_disk(request.draftSnapshotKey)->phase == IMAP_UPLOAD_UNCERTAIN && appends == 1);
  assert(ExecuteIMAPDraftUpload(&request, &server, "Drafts", &result) == IMAP_UPLOAD_EXECUTION_FINISHED);
  assert(appends == 1);

  initialize(&folder, &server, TRUE);
  strcpy(request.draftSnapshotKey, "ABCDEFGHIJKL.003,");
  assert(ExecuteIMAPDraftUpload(&request, &server, "Drafts", &result) == IMAP_UPLOAD_EXECUTION_FINISHED);
  assert(on_disk(request.draftSnapshotKey)->phase == IMAP_UPLOAD_PENDING && !appends);
  strcpy(request.draftSnapshotKey, "abcdefghijkl.001,");
  on_disk(request.draftSnapshotKey)->previousUidValidity = 7;
  on_disk(request.draftSnapshotKey)->previousUid = 42;
  fetch_ok = 0;
  assert(ExecuteIMAPDraftUpload(&request, &server, "Drafts", &result) == IMAP_UPLOAD_EXECUTION_ERROR);
  assert(on_disk(request.draftSnapshotKey)->phase == IMAP_UPLOAD_PENDING && !appends);
  fetch_ok = 1; fetch_present = 0;
  response.status = IMAP_APPEND_CONFIRMED; response.uidValidity = 7; response.uid = 43;
  assert(ExecuteIMAPDraftUpload(&request, &server, "Drafts", &result) == IMAP_UPLOAD_EXECUTION_FINISHED);
  assert(on_disk(request.draftSnapshotKey)->phase == IMAP_UPLOAD_CONFIRMED &&
         on_disk(request.draftSnapshotKey)->uid == 43 && appends == 1);

  initialize(&folder, &server, FALSE);
  on_disk(request.draftSnapshotKey)->previousUidValidity = 8;
  on_disk(request.draftSnapshotKey)->previousUid = 42;
  assert(ExecuteIMAPDraftUpload(&request, &server, "Drafts", &result) == IMAP_UPLOAD_EXECUTION_ERROR);
  assert(on_disk(request.draftSnapshotKey)->phase == IMAP_UPLOAD_PENDING && !appends);
  {
    int number = 1;
    initialize(&folder, &server, FALSE);
    assert(LoadIMAPDraftUploadQueue(&folder, &server, "Drafts", &queue));
    assert(SetIMAPDraftUploadRecord(&queue, "abcdefghijkl.001,", "mnopqrstuvwx.002,",
                                   1, 0, 0, 0, IMAP_UPLOAD_CONFIRMED, 7, 42));
    assert(SetIMAPDraftUploadRecord(&queue, "ABCDEFGHIJKL.003,", "mnopqrstuvwx.002,",
                                   2, 1, 0, 0, IMAP_UPLOAD_CONFIRMED, 7, 43));
    assert(SaveIMAPUploadQueue(&folder, &server, &queue));
    FreeIMAPUploadQueue(&queue);
    request.server = &server; request.mailbox = "Drafts";
    delete_count = 0; fetch_ok = fetch_present = 1;
    assert(RetryAbsentIMAPDraftHistory(&connection, &number, &request, 8));
    assert(on_disk("abcdefghijkl.001,") && delete_count == 0);
    fetch_ok = 0;
    assert(!RetryAbsentIMAPDraftHistory(&connection, &number, &request, 7));
    assert(on_disk("abcdefghijkl.001,") && delete_count == 0);
    fetch_ok = 1;
    assert(RetryAbsentIMAPDraftHistory(&connection, &number, &request, 7));
    assert(on_disk("abcdefghijkl.001,") && delete_count == 0);
    fetch_present = 0; fail_delete = 1;
    assert(!RetryAbsentIMAPDraftHistory(&connection, &number, &request, 7));
    assert(on_disk("abcdefghijkl.001,") && delete_count == 1 &&
           on_disk("ABCDEFGHIJKL.003,")->previousRevision == 1);
    fail_delete = 0;
    assert(RetryAbsentIMAPDraftHistory(&connection, &number, &request, 7));
    assert(!on_disk("abcdefghijkl.001,") && delete_count == 2 &&
           on_disk("ABCDEFGHIJKL.003,")->previousRevision == 0);
  }
  {
    int number = 1;
    request.server = &server; request.mailbox = "Drafts";
    initialize_history(&folder, &server);
    assert(RetryAbsentIMAPDraftHistory(&connection, &number, &request, 7));
    assert(fetch_count == 2 && delete_count == 2);
    assert(!on_disk("abcdefghijkl.001,") && !on_disk("ABCDEFGHIJKL.003,") &&
           on_disk("ZYXWVUTSRQPO.004,")->previousRevision == 0);

    initialize_history(&folder, &server);
    fetch_present_uid = 43;
    assert(RetryAbsentIMAPDraftHistory(&connection, &number, &request, 7));
    assert(fetch_count == 2 && delete_count == 1);
    assert(!on_disk("abcdefghijkl.001,") &&
           on_disk("ABCDEFGHIJKL.003,")->previousRevision == 0 &&
           on_disk("ZYXWVUTSRQPO.004,")->previousRevision == 2);

    initialize_history(&folder, &server);
    fetch_present_uid = 42;
    assert(RetryAbsentIMAPDraftHistory(&connection, &number, &request, 7));
    assert(fetch_count == 2 && delete_count == 0);
    assert(on_disk("abcdefghijkl.001,") && on_disk("ABCDEFGHIJKL.003,") &&
           on_disk("ZYXWVUTSRQPO.004,")->previousRevision == 2);

    initialize_history(&folder, &server);
    on_disk("abcdefghijkl.001,")->uidValidity = 8;
    assert(RetryAbsentIMAPDraftHistory(&connection, &number, &request, 7));
    assert(fetch_count == 1 && delete_count == 0);
    assert(on_disk("abcdefghijkl.001,") && on_disk("ABCDEFGHIJKL.003,") &&
           on_disk("ZYXWVUTSRQPO.004,")->previousRevision == 2);

    initialize_history(&folder, &server);
    fetch_ok = 0;
    assert(!RetryAbsentIMAPDraftHistory(&connection, &number, &request, 7));
    assert(fetch_count == 1 && delete_count == 0);
    assert(on_disk("abcdefghijkl.001,") && on_disk("ABCDEFGHIJKL.003,"));

    initialize_history(&folder, &server);
    fail_delete = 1;
    assert(!RetryAbsentIMAPDraftHistory(&connection, &number, &request, 7));
    assert(delete_count == 1 && on_disk("abcdefghijkl.001,") &&
           on_disk("ABCDEFGHIJKL.003,")->previousRevision == 1 &&
           on_disk("ZYXWVUTSRQPO.004,")->previousRevision == 2);
    fail_delete = 0;
  }
  fclose(temp.FP); return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "test.c"
            executable = pathlib.Path(tmp) / "test"
            path.write_text(harness + queue + stubs + prune + retry + execute + main)
            subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra",
                            "-Wdeclaration-after-statement", "-Werror",
                            str(path), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True)


if __name__ == "__main__":
    unittest.main()
