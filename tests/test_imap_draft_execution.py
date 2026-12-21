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
        execute = source[source.index("static enum IMAPUploadExecutionStatus ExecuteIMAPDraftUpload("):
                         source.index("static enum IMAPUploadExecutionStatus ExecuteIMAPSentUpload(")]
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
#define W(...) ((void)0)
enum IMAPAppendStatus {
  IMAP_APPEND_NOT_ATTEMPTED, IMAP_APPEND_REJECTED, IMAP_APPEND_UNKNOWN, IMAP_APPEND_CONFIRMED
};
enum IMAPUploadPhase { IMAP_UPLOAD_PENDING, IMAP_UPLOAD_UNCERTAIN, IMAP_UPLOAD_CONFIRMED };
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
  IMAP_SYNC_UPLOAD_SELECTED, IMAP_SYNC_UPLOAD_DRAFT_MAP, IMAP_SYNC_PREPARE_DRAFT_COMPARE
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
struct IMAPStatusFetchResult { int unused; BOOL isDraft; };
struct Folder { int unused; };
struct MailServerNode { int unused; };
struct Connection { int unused; };
struct TempFile { FILE *FP; };
struct IMAPSyncRequest {
  struct Folder *lockedFolder;
  struct TempFile *sentFile;
  struct TempFile *comparisonFile;
  char draftSnapshotKey[18], filenameKey[18];
  unsigned long selectedUidValidity, uidValidity, uid;
};
static size_t strlcpy(char *dst, const char *src, size_t size) {
  size_t len = strlen(src), n = len < size - 1 ? len : size - 1;
  memcpy(dst, src, n); dst[n] = 0; return len;
}
'''
        stubs = r'''
static struct IMAPUploadRecord disk[4];
static int disk_count, saves, fail_save, fail_draft_map, appends, fetch_ok = 1, fetch_present = 1;
static struct Connection connection;
static struct IMAPAppendResult response;
static struct IMAPStatusFetchResult fetched;
static struct TempFile comparisonFile;
static BOOL snapshot_matches = TRUE;
static BOOL VerifyIMAPDraftServerCopy(struct Connection *conn, int *number,
                                      unsigned long uid, struct TempFile *expected) {
  (void)conn; (void)number;
  assert(uid == 42 && expected == &comparisonFile);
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
  if (op == IMAP_SYNC_UPLOAD_DRAFT_MAP) return !fail_draft_map;
  if (op == IMAP_SYNC_PREPARE_DRAFT_COMPARE) {
    request->comparisonFile = &comparisonFile;
    return TRUE;
  }
  assert(op == IMAP_SYNC_UPLOAD_SELECTED && request->selectedUidValidity == 7); return TRUE;
}
static BOOL FetchIMAPStatusBatch(struct Connection *conn, int *number,
                                 struct IMAPUIDMapping *const mappings[], size_t count,
                                 struct IMAPStatusFetchBatch *batch) {
  (void)conn; (void)number; assert(count == 1 && mappings[0]->uid == 42);
  batch->present = fetch_present; return fetch_ok;
}
static const struct IMAPStatusFetchResult *FindIMAPStatusFetchResult(
    const struct IMAPStatusFetchBatch *batch, unsigned long uid) {
  assert(uid == 42); return batch->present ? &fetched : NULL;
}
static struct IMAPAppendResult AppendIMAPDraftLiteral(struct Connection *conn, int *number,
                                                       const char *mailbox, FILE *message) {
  (void)conn; (void)number; (void)mailbox; (void)message;
  assert(disk_count && on_disk("abcdefghijkl.001,")->phase == IMAP_UPLOAD_UNCERTAIN);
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
  fail_save = 0; assert(SaveIMAPUploadQueue(folder, server, &queue));
  FreeIMAPUploadQueue(&queue); saves = appends = 0;
}
int main(void) {
  struct Folder folder = {0};
  struct MailServerNode server = {0};
  struct TempFile temp;
  struct IMAPSyncRequest request;
  struct IMAPAppendResult result;
  struct IMAPUploadQueue queue;
  unsigned long uid;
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
  assert(ExecuteIMAPDraftUpload(&request, &server, "Drafts", &result) == IMAP_UPLOAD_EXECUTION_FINISHED);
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
  fclose(temp.FP); return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "test.c"
            executable = pathlib.Path(tmp) / "test"
            path.write_text(harness + queue + stubs + execute + main)
            subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra",
                            "-Wdeclaration-after-statement", "-Werror",
                            str(path), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True)


if __name__ == "__main__":
    unittest.main()
