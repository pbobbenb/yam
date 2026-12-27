"""Verify that sent uploads journal uncertainty before contacting the server."""

import pathlib
import subprocess
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


class IMAPUploadExecutionTest(unittest.TestCase):
    def test_worker_serializes_preparation_upload_and_cleanup(self):
        source = (ROOT / "src/tcp/imap.c").read_text()
        code = source[source.index("static enum IMAPUploadExecutionStatus UploadIMAPSentMailInternal("):
                      source.index("static BOOL\nReconcileIMAPStatus(")]
        header = (ROOT / "src/tcp/imap.h").read_text()
        draft_switch = next(line for line in header.splitlines()
                            if line.startswith("#define IMAP_DRAFT_UPLOADS_ENABLED "))
        harness = r'''
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef long IPTR;
typedef int BOOL;
#define TRUE 1
#define FALSE 0
#define IMAP_SYNC_BUSY 2
#define IMAP_SYNC_DRAFT_CANCELLED 3
#define IMAP_DRAFT_UPLOADS_ENABLED FALSE
#define W(...) ((void)0)
enum IMAPAppendStatus { IMAP_APPEND_NOT_ATTEMPTED, IMAP_APPEND_REJECTED, IMAP_APPEND_UNKNOWN, IMAP_APPEND_CONFIRMED };
enum IMAPUploadPhase { IMAP_UPLOAD_PENDING, IMAP_UPLOAD_UNCERTAIN, IMAP_UPLOAD_CONFIRMED };
enum IMAPUploadExecutionStatus {
  IMAP_UPLOAD_EXECUTION_ERROR, IMAP_UPLOAD_ALREADY_RECORDED, IMAP_UPLOAD_CONNECTION_ERROR,
  IMAP_UPLOAD_EXECUTION_FINISHED, IMAP_UPLOAD_FINAL_STATE_ERROR, IMAP_UPLOAD_FOLDER_BUSY,
  IMAP_UPLOAD_PREPARATION_ERROR, IMAP_UPLOAD_EXECUTION_CANCELLED
};
enum IMAPSyncOperation { IMAP_SYNC_BEGIN, IMAP_SYNC_PREPARE_SENT, IMAP_SYNC_PREPARE_DRAFT,
                         IMAP_SYNC_CLEAN_CANCELLED_DRAFT_SNAPSHOTS, IMAP_SYNC_END };
struct IMAPAppendResult { enum IMAPAppendStatus status; unsigned long uidValidity, uid; };
struct MailServerNode { int unused; };
struct Mail { int unused; };
struct Folder { int unused; };
struct TempFile { FILE *FP; };
struct IMAPUploadRecord {
  struct IMAPUploadRecord *next; char filenameKey[18]; int phase; unsigned long revision;
  char draftKey[18];
};
struct IMAPUploadQueue { struct IMAPUploadRecord *records; };
struct IMAPUIDMapping { char filenameKey[18]; };
struct IMAPSyncState {
  BOOL uidMapAvailable; unsigned long uidValidity; struct IMAPUIDMapping *uidMappings;
};
struct IMAPSyncRequest {
  struct MailServerNode *server; const char *mailbox; int folderID; char delimiter;
  const struct Mail *sentMail; struct Folder *lockedFolder; struct TempFile *sentFile;
  char filenameKey[18]; BOOL allowRecordedRetry; struct IMAPSyncState state;
  char draftSnapshotKey[18];
};
static BOOL PruneConfirmedIMAPDraftHistory(struct IMAPSyncRequest *request,
    struct IMAPUploadQueue *queue, struct IMAPUploadRecord *current, BOOL previousAbsent) {
  (void)request; (void)queue; (void)current; (void)previousAbsent; return TRUE;
}
static struct Folder folder;
static struct TempFile temp;
static size_t strlcpy(char *dst, const char *src, size_t size) {
  size_t len = strlen(src), n = len < size - 1 ? len : size - 1;
  if(size) memcpy(dst, src, n), dst[n] = 0;
  return len;
}
static struct IMAPUIDMapping mapping;
static int begin_result, prepare_ok, draft_cancelled, end_ok, locked, prepares, executions, ends, mapped, expectedRetry, loads, draft_executions;
static int refreshes, refresh_result;
static enum IMAPUploadExecutionStatus execution_result;
static enum IMAPAppendStatus append_status;
static struct IMAPUIDMapping *FindIMAPFilenameMapping(const struct IMAPSyncState *state,
                                                       const char *key) {
  return state->uidMappings && !strcmp(state->uidMappings->filenameKey, key) ? state->uidMappings : NULL;
}
static IPTR SendIMAPSyncRequest(struct IMAPSyncRequest *r, enum IMAPSyncOperation op) {
  if (op == IMAP_SYNC_BEGIN) {
    assert(!locked && r->server && r->mailbox && r->folderID == 12);
    if (begin_result == TRUE) {
      locked = 1; r->lockedFolder = &folder;
      r->state.uidMapAvailable = TRUE; r->state.uidValidity = 7;
      r->state.uidMappings = mapped ? &mapping : NULL;
    }
    return begin_result;
  }
  assert(locked);
  if (op == IMAP_SYNC_CLEAN_CANCELLED_DRAFT_SNAPSHOTS) return TRUE;
  if (op == IMAP_SYNC_PREPARE_SENT) {
    prepares++;
    if (!prepare_ok) return FALSE;
    r->sentFile = &temp; strcpy(r->filenameKey, "abcdefghijkl.001,");
    return TRUE;
  }
  if (op == IMAP_SYNC_PREPARE_DRAFT) {
    if (draft_cancelled) return IMAP_SYNC_DRAFT_CANCELLED;
    if (!prepare_ok) return FALSE;
    r->delimiter = '/'; r->sentFile = &temp;
    strcpy(r->filenameKey, r->draftSnapshotKey); return TRUE;
  }
  assert(op == IMAP_SYNC_END);
  ends++; locked = 0;
  return end_ok;
}
static enum IMAPUploadExecutionStatus ExecuteIMAPSentUpload(
    struct IMAPSyncRequest *request, struct MailServerNode *server, const char *mailbox,
    struct IMAPAppendResult *result) {
  assert(locked && request->lockedFolder == &folder && server && !strcmp(mailbox, "Sent"));
  assert(!strcmp(request->filenameKey, "abcdefghijkl.001,") && request->sentFile == &temp);
  assert(request->allowRecordedRetry == expectedRetry);
  executions++; result->status = append_status;
  return execution_result;
}
static enum IMAPUploadExecutionStatus ExecuteIMAPDraftUpload(
    struct IMAPSyncRequest *request, struct MailServerNode *server, const char *mailbox,
    struct IMAPAppendResult *result) {
  (void)request; (void)server; (void)mailbox;
  draft_executions++;
  result->status = append_status;
  return execution_result;
}
static BOOL LoadIMAPDraftUploadQueue(struct Folder *folder, struct MailServerNode *server,
                                     const char *mailbox, struct IMAPUploadQueue *queue) {
  (void)folder; (void)server; (void)mailbox; loads++; queue->records = NULL; return TRUE;
}
static void FreeIMAPUploadQueue(struct IMAPUploadQueue *queue) { queue->records = NULL; }
static int SyncIMAPFolder(struct MailServerNode *server, const char *mailbox, char delimiter, int folderID) {
  assert(!locked && server && !strcmp(mailbox, "Drafts") && delimiter == '/' && folderID == 12);
  refreshes++;
  return refresh_result;
}
'''
        main = r'''
int main(void) {
  struct MailServerNode server = {0};
  struct Mail mail = {0};
  struct IMAPAppendResult result;
  enum IMAPUploadExecutionStatus status;
  BOOL cleaned;
  temp.FP = tmpfile(); assert(temp.FP);
  result.status = IMAP_APPEND_CONFIRMED;
  assert(UploadIMAPDraftMail(&server, "Drafts", 12, "abcdefghijkl.001,",
                             &result, &cleaned) == IMAP_UPLOAD_PREPARATION_ERROR);
  assert(result.status == IMAP_APPEND_NOT_ATTEMPTED && cleaned);
  assert(!locked && !prepares && !executions && !ends);
  assert(ProcessPendingIMAPDraftUploads(&server, "Drafts", 12) == IMAP_UPLOAD_PREPARATION_ERROR);
  assert(!locked && !prepares && !executions && !ends && !loads);
  assert(UploadIMAPSentMail(&server, "Sent", 12, &mail, NULL, &cleaned) == IMAP_UPLOAD_EXECUTION_ERROR);
  assert(UploadIMAPSentMail(&server, "", 12, &mail, &result, &cleaned) == IMAP_UPLOAD_EXECUTION_ERROR);
  assert(cleaned);
  assert(result.status == IMAP_APPEND_NOT_ATTEMPTED && !prepares && !ends);
  assert(UploadIMAPSentMail(&server, "Sent", 12, &mail, &result, &cleaned) == IMAP_UPLOAD_EXECUTION_ERROR);
  assert(cleaned && !prepares && !executions && !ends);
  begin_result = IMAP_SYNC_BUSY;
  assert(UploadIMAPSentMail(&server, "Sent", 12, &mail, &result, &cleaned) == IMAP_UPLOAD_FOLDER_BUSY);
  assert(!prepares && !executions && !ends);
  begin_result = TRUE; end_ok = TRUE;
  assert(UploadIMAPSentMail(&server, "Sent", 12, &mail, &result, &cleaned) == IMAP_UPLOAD_PREPARATION_ERROR);
  assert(prepares == 1 && !executions && ends == 1 && !locked);
  prepare_ok = TRUE; execution_result = IMAP_UPLOAD_EXECUTION_FINISHED;
  append_status = IMAP_APPEND_UNKNOWN;
  status = UploadIMAPSentMail(&server, "Sent", 12, &mail, &result, &cleaned);
  assert(status == IMAP_UPLOAD_EXECUTION_FINISHED && result.status == IMAP_APPEND_UNKNOWN);
  assert(cleaned && executions == 1 && ends == 2 && !locked);
  end_ok = FALSE; append_status = IMAP_APPEND_CONFIRMED;
  status = UploadIMAPSentMail(&server, "Sent", 12, &mail, &result, &cleaned);
  assert(status == IMAP_UPLOAD_EXECUTION_FINISHED && result.status == IMAP_APPEND_CONFIRMED && !cleaned);
  assert(executions == 2 && ends == 3 && !locked);
  execution_result = IMAP_UPLOAD_ALREADY_RECORDED; append_status = IMAP_APPEND_NOT_ATTEMPTED;
  status = UploadIMAPSentMail(&server, "Sent", 12, &mail, &result, &cleaned);
  assert(status == IMAP_UPLOAD_ALREADY_RECORDED && !cleaned);
  end_ok = TRUE; mapped = 1;
  strcpy(mapping.filenameKey, "abcdefghijkl.001,");
  status = UploadIMAPSentMail(&server, "Sent", 12, &mail, &result, &cleaned);
  assert(status == IMAP_UPLOAD_ALREADY_RECORDED && executions == 3 && cleaned);
  expectedRetry = TRUE; execution_result = IMAP_UPLOAD_EXECUTION_FINISHED;
  status = RetryIMAPSentMail(&server, "Sent", 12, &mail, &result, &cleaned);
  assert(status == IMAP_UPLOAD_EXECUTION_FINISHED && executions == 4 && cleaned);
  fclose(temp.FP);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "test.c"
            executable = pathlib.Path(tmp) / "test"
            path.write_text(harness.replace("#define IMAP_DRAFT_UPLOADS_ENABLED FALSE",
                                            draft_switch) + code + main)
            subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra",
                            "-Wdeclaration-after-statement", "-Werror",
                            str(path), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True)
            enabled_main = r'''
int main(void) {
  struct MailServerNode server = {0};
  struct IMAPAppendResult result;
  BOOL cleaned;
  begin_result = TRUE; prepare_ok = TRUE; end_ok = TRUE; refresh_result = TRUE;
  draft_cancelled = TRUE;
  assert(UploadIMAPDraftMail(&server, "Drafts", 12, "abcdefghijkl.001,", &result, &cleaned) ==
         IMAP_UPLOAD_EXECUTION_CANCELLED);
  assert(cleaned && !locked && !draft_executions && !refreshes &&
         result.status == IMAP_APPEND_NOT_ATTEMPTED);
  end_ok = FALSE;
  assert(UploadIMAPDraftMail(&server, "Drafts", 12, "abcdefghijkl.001,", &result, &cleaned) ==
         IMAP_UPLOAD_EXECUTION_CANCELLED);
  assert(!cleaned && !draft_executions && !refreshes &&
         result.status == IMAP_APPEND_NOT_ATTEMPTED);
  end_ok = TRUE;
  draft_cancelled = FALSE;
  execution_result = IMAP_UPLOAD_EXECUTION_FINISHED;
  append_status = IMAP_APPEND_CONFIRMED;
  assert(UploadIMAPDraftMail(&server, "Drafts", 12, "abcdefghijkl.001,", &result, &cleaned) ==
         IMAP_UPLOAD_EXECUTION_FINISHED);
  assert(cleaned && refreshes == 1 && result.status == IMAP_APPEND_CONFIRMED);
  append_status = IMAP_APPEND_UNKNOWN;
  assert(UploadIMAPDraftMail(&server, "Drafts", 12, "abcdefghijkl.001,", &result, &cleaned) ==
         IMAP_UPLOAD_EXECUTION_FINISHED);
  assert(refreshes == 1);
  append_status = IMAP_APPEND_CONFIRMED; end_ok = FALSE;
  assert(UploadIMAPDraftMail(&server, "Drafts", 12, "abcdefghijkl.001,", &result, &cleaned) ==
         IMAP_UPLOAD_EXECUTION_FINISHED);
  assert(!cleaned && refreshes == 1);
  end_ok = TRUE; execution_result = IMAP_UPLOAD_FINAL_STATE_ERROR;
  assert(UploadIMAPDraftMail(&server, "Drafts", 12, "abcdefghijkl.001,", &result, &cleaned) ==
         IMAP_UPLOAD_FINAL_STATE_ERROR);
  assert(refreshes == 1);
  execution_result = IMAP_UPLOAD_EXECUTION_FINISHED; refresh_result = FALSE;
  assert(UploadIMAPDraftMail(&server, "Drafts", 12, "abcdefghijkl.001,", &result, &cleaned) ==
         IMAP_UPLOAD_EXECUTION_FINISHED);
  assert(cleaned && refreshes == 2 && result.status == IMAP_APPEND_CONFIRMED);
  return 0;
}
'''
            path.write_text(harness.replace("#define IMAP_DRAFT_UPLOADS_ENABLED FALSE",
                                            "#define IMAP_DRAFT_UPLOADS_ENABLED TRUE") +
                            code + enabled_main)
            subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra",
                            "-Wdeclaration-after-statement", "-Werror",
                            str(path), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True)

    def test_journal_order_and_duplicate_prevention(self):
        source = (ROOT / "src/tcp/imap.c").read_text()
        code = source[source.index("enum IMAPUploadExecutionStatus ExecuteIMAPSentUpload("):
                      source.index("///\n// parse an IMAP quoted string")]
        prune = source[source.index("static BOOL PruneMappedIMAPUploads("):
                       source.index("// Copy an unpacked message")]
        harness = r'''
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef long IPTR;
typedef int BOOL;
#define SIZE_PATHFILE 256
#define TRUE 1
#define FALSE 0
enum IMAPAppendStatus {
  IMAP_APPEND_NOT_ATTEMPTED, IMAP_APPEND_REJECTED,
  IMAP_APPEND_UNKNOWN, IMAP_APPEND_CONFIRMED
};
enum IMAPUploadPhase { IMAP_UPLOAD_PENDING, IMAP_UPLOAD_UNCERTAIN, IMAP_UPLOAD_CONFIRMED };
enum IMAPUploadExecutionStatus {
  IMAP_UPLOAD_EXECUTION_ERROR, IMAP_UPLOAD_ALREADY_RECORDED,
  IMAP_UPLOAD_CONNECTION_ERROR, IMAP_UPLOAD_EXECUTION_FINISHED, IMAP_UPLOAD_FINAL_STATE_ERROR
};
enum IMAPSyncOperation {
  IMAP_SYNC_UPLOAD_SELECTED, IMAP_SYNC_UPLOAD_MAP, IMAP_SYNC_UPLOAD_CONFIRM_RETRY
};
struct IMAPAppendResult { enum IMAPAppendStatus status; unsigned long uidValidity, uid; };
struct IMAPUploadRecord {
  struct IMAPUploadRecord *next; char filenameKey[18]; enum IMAPUploadPhase phase;
  unsigned long uidValidity, uid;
};
struct IMAPUploadQueue { struct IMAPUploadRecord *records; };
struct IMAPUIDMapping { struct IMAPUIDMapping *next; unsigned long uid; char filenameKey[18]; };
struct IMAPSyncState {
  struct IMAPUIDMapping *uidMappings; unsigned long uidValidity;
  BOOL uidMapAvailable, uidMapDirty;
};
struct Connection { int unused; };
struct Folder { int unused; };
struct MailServerNode { int unused; };
struct TempFile { FILE *FP; };
struct IMAPSyncRequest {
  struct Folder *lockedFolder;
  struct MailServerNode *server;
  struct TempFile *sentFile;
  char filenameKey[18];
  unsigned long uid, uidValidity, selectedUidValidity;
  BOOL allowRecordedRetry; struct IMAPSyncState state;
};
struct IMAPSelection { unsigned long uidValidity, uidNext; };
static struct IMAPUploadRecord disk;
static struct IMAPUIDMapping mapping;
static int exists, saves, fail_save, appends, load_error, connections, closes, fail_connect;
static int selections, sync_requests, fail_selection, fail_map, retry_confirmation, retry_prompts;
static struct Connection connection;
static struct IMAPAppendResult response;
static struct IMAPAppendResult retry_response;
static struct IMAPSelection selection = {7, 1};
static BOOL ValidIMAPUploadRecord(const char *key, enum IMAPUploadPhase phase,
                                  unsigned long validity, unsigned long uid) {
  (void)phase; (void)validity; (void)uid;
  return key && strlen(key) == 17;
}
static BOOL LoadIMAPUploadQueue(const struct Folder *folder, const struct MailServerNode *server,
                                const char *mailbox, struct IMAPUploadQueue *queue) {
  (void)folder; (void)server; (void)mailbox;
  if (load_error) return FALSE;
  queue->records = NULL;
  if (exists) {
    queue->records = malloc(sizeof(disk)); assert(queue->records);
    *queue->records = disk; queue->records->next = NULL;
  }
  return TRUE;
}
static BOOL SetIMAPUploadRecord(struct IMAPUploadQueue *queue, const char *key,
                                enum IMAPUploadPhase phase, unsigned long validity, unsigned long uid) {
  if (!queue->records) {
    queue->records = calloc(1, sizeof(*queue->records)); assert(queue->records);
    strcpy(queue->records->filenameKey, key);
  }
  queue->records->phase = phase;
  queue->records->uidValidity = validity; queue->records->uid = uid;
  return TRUE;
}
static BOOL SaveIMAPUploadQueue(const struct Folder *folder, const struct MailServerNode *server,
                                 const struct IMAPUploadQueue *queue) {
  (void)folder; (void)server; saves++;
  if (saves == fail_save) return FALSE;
  if (queue->records) { disk = *queue->records; disk.next = NULL; exists = 1; }
  else exists = 0;
  return TRUE;
}
static void FreeIMAPUploadQueue(struct IMAPUploadQueue *queue) { free(queue->records); }
static void RemoveIMAPUploadRecord(struct IMAPUploadQueue *queue, const char *key) {
  assert(queue->records && !strcmp(queue->records->filenameKey, key));
  free(queue->records); queue->records = NULL;
}
static struct IMAPUIDMapping *FindIMAPFilenameMapping(const struct IMAPSyncState *state,
                                                       const char *key) {
  struct IMAPUIDMapping *item;
  for (item = state->uidMappings; item; item = item->next)
    if (!strncmp(item->filenameKey, key, 17)) return item;
  return NULL;
}
#define DBF_NET 0
#define W(...) ((void)0)
static struct Connection *ConnectToIMAPServer(struct MailServerNode *server, int *number) {
  (void)server; assert(*number == 1);
  assert(exists && disk.phase == IMAP_UPLOAD_PENDING);
  connections++;
  return fail_connect ? NULL : &connection;
}
static BOOL AppendQuotedString(char **buffer, size_t *remaining, const char *value, BOOL appendSpace) {
  (void)appendSpace;
  if (*remaining < strlen(value) + 4) return FALSE;
  *buffer += sprintf(*buffer, "\"%s\"", value);
  *remaining -= strlen(value) + 2;
  return TRUE;
}
typedef BOOL (*IMAPResponseHandler)(const char *, void *);
static BOOL ReadSelectionInfo(const char *line, void *data) {
  struct IMAPSelection *selected = data;
  (void)line;
  *selected = selection;
  return TRUE;
}
static BOOL SendIMAPCommand(struct Connection *conn, int *number, const char *command,
                            BOOL literal, IMAPResponseHandler handler, void *data) {
  (void)conn; (void)number; (void)literal;
  assert(!strcmp(command, "SELECT \"Sent\""));
  selections++;
  if (fail_selection) return FALSE;
  if (handler) handler("", data);
  return TRUE;
}
static IPTR SendIMAPSyncRequest(struct IMAPSyncRequest *request, enum IMAPSyncOperation operation) {
  sync_requests++;
  if (operation == IMAP_SYNC_UPLOAD_SELECTED) {
    assert(request->selectedUidValidity == selection.uidValidity);
    assert(disk.phase == IMAP_UPLOAD_PENDING);
  } else if (operation == IMAP_SYNC_UPLOAD_CONFIRM_RETRY) {
    assert(disk.phase == IMAP_UPLOAD_UNCERTAIN);
    retry_prompts++;
    return retry_confirmation;
  } else {
    assert(operation == IMAP_SYNC_UPLOAD_MAP);
    assert(request->uidValidity == selection.uidValidity &&
           request->uid == (appends == 2 ? retry_response.uid : response.uid));
    assert(disk.phase == IMAP_UPLOAD_CONFIRMED);
    if (fail_map) return FALSE;
    mapping.uid = request->uid;
    strcpy(mapping.filenameKey, request->filenameKey);
    request->state.uidMappings = &mapping;
    request->state.uidValidity = request->uidValidity;
    request->state.uidMapAvailable = TRUE;
    request->state.uidMapDirty = FALSE;
  }
  return TRUE;
}
static void DeleteConnection(struct Connection *conn) {
  assert(conn == &connection); closes++;
}
static struct IMAPAppendResult AppendIMAPMessageLiteral(struct Connection *conn, int *number,
                                                         const char *mailbox, FILE *message) {
  (void)conn; (void)number; (void)mailbox; (void)message;
  assert(exists && disk.phase == IMAP_UPLOAD_UNCERTAIN);
  appends++;
  return appends == 2 ? retry_response : response;
}
'''
        main = r'''
int main(void) {
  const char *key = "abcdefghijkl.001,";
  struct Folder folder = {0};
  struct MailServerNode server = {0};
  struct TempFile temp;
  struct IMAPSyncRequest request;
  struct IMAPAppendResult result;
  enum IMAPUploadExecutionStatus status;
  FILE *message = tmpfile();
  int i;
  assert(message);
  temp.FP = message;
  memset(&request, 0, sizeof(request));
  request.lockedFolder = &folder;
  request.server = &server;
  request.sentFile = &temp;
  strcpy(request.filenameKey, key);

  for (i = 1; i <= 2; i++) {
    exists = saves = appends = connections = closes = 0; fail_save = i;
    status = ExecuteIMAPSentUpload(&request, &server, "Sent", &result);
    assert(status == IMAP_UPLOAD_EXECUTION_ERROR && !appends);
    assert(connections == i - 1 && closes == connections);
    if (i == 2) {
      assert(exists && disk.phase == IMAP_UPLOAD_PENDING);
      status = ExecuteIMAPSentUpload(&request, &server, "Sent", &result);
      assert(status == IMAP_UPLOAD_ALREADY_RECORDED && !appends);
      assert(connections == 1);
    }
  }
  exists = saves = appends = connections = closes = fail_save = 0;
  fail_connect = 1;
  status = ExecuteIMAPSentUpload(&request, &server, "Sent", &result);
  assert(status == IMAP_UPLOAD_CONNECTION_ERROR && result.status == IMAP_APPEND_NOT_ATTEMPTED);
  assert(exists && disk.phase == IMAP_UPLOAD_PENDING && connections == 1 && !closes && !appends);
  fail_connect = 0;
  status = ExecuteIMAPSentUpload(&request, &server, "Sent", &result);
  assert(status == IMAP_UPLOAD_ALREADY_RECORDED && connections == 1 && !appends);

  exists = saves = appends = connections = closes = fail_save = 0;
  fail_selection = 1;
  status = ExecuteIMAPSentUpload(&request, &server, "Sent", &result);
  assert(status == IMAP_UPLOAD_EXECUTION_ERROR && disk.phase == IMAP_UPLOAD_PENDING);
  assert(selections > 0 && !appends);
  fail_selection = 0;

  exists = saves = appends = connections = closes = fail_save = 0;
  response.status = IMAP_APPEND_UNKNOWN; response.uidValidity = response.uid = 0;
  status = ExecuteIMAPSentUpload(&request, &server, "Sent", &result);
  assert(status == IMAP_UPLOAD_EXECUTION_FINISHED && result.status == IMAP_APPEND_UNKNOWN);
  assert(appends == 1 && disk.phase == IMAP_UPLOAD_UNCERTAIN && saves == 2 && connections == 1 && closes == 1);
  assert(retry_prompts == 1);
  status = ExecuteIMAPSentUpload(&request, &server, "Sent", &result);
  assert(status == IMAP_UPLOAD_ALREADY_RECORDED && appends == 1);

  exists = saves = appends = connections = closes = retry_prompts = 0;
  response.status = IMAP_APPEND_UNKNOWN; response.uidValidity = response.uid = 0;
  retry_response.status = IMAP_APPEND_CONFIRMED;
  retry_response.uidValidity = 7; retry_response.uid = 43;
  retry_confirmation = TRUE;
  status = ExecuteIMAPSentUpload(&request, &server, "Sent", &result);
  assert(status == IMAP_UPLOAD_EXECUTION_FINISHED && result.status == IMAP_APPEND_CONFIRMED);
  assert(!exists);
  assert(appends == 2 && retry_prompts == 1 && connections == 2 && closes == 2 && saves == 6);

  exists = saves = appends = 0;
  retry_confirmation = FALSE;
  response.status = IMAP_APPEND_CONFIRMED; response.uidValidity = 7; response.uid = 42;
  status = ExecuteIMAPSentUpload(&request, &server, "Sent", &result);
  assert(status == IMAP_UPLOAD_EXECUTION_FINISHED && !exists);
  assert(saves == 4 && appends == 1);
  assert(sync_requests >= 2 && selections > 0);

  exists = saves = appends = 0; fail_map = 1;
  status = ExecuteIMAPSentUpload(&request, &server, "Sent", &result);
  assert(status == IMAP_UPLOAD_FINAL_STATE_ERROR && result.status == IMAP_APPEND_CONFIRMED);
  assert(disk.phase == IMAP_UPLOAD_CONFIRMED && appends == 1);
  fail_map = 0;

  exists = saves = appends = 0; fail_save = 4;
  status = ExecuteIMAPSentUpload(&request, &server, "Sent", &result);
  assert(status == IMAP_UPLOAD_EXECUTION_FINISHED && result.status == IMAP_APPEND_CONFIRMED);
  assert(exists && disk.phase == IMAP_UPLOAD_CONFIRMED && disk.uid == 42);
  fail_save = 0;

  exists = saves = appends = 0; fail_save = 3;
  status = ExecuteIMAPSentUpload(&request, &server, "Sent", &result);
  assert(status == IMAP_UPLOAD_FINAL_STATE_ERROR && result.status == IMAP_APPEND_CONFIRMED);
  assert(disk.phase == IMAP_UPLOAD_UNCERTAIN && appends == 1);
  status = ExecuteIMAPSentUpload(&request, &server, "Sent", &result);
  assert(status == IMAP_UPLOAD_ALREADY_RECORDED && appends == 1);

  exists = saves = appends = fail_save = 0;
  response.status = IMAP_APPEND_REJECTED; response.uidValidity = response.uid = 0;
  status = ExecuteIMAPSentUpload(&request, &server, "Sent", &result);
  assert(status == IMAP_UPLOAD_EXECUTION_FINISHED && disk.phase == IMAP_UPLOAD_PENDING);
  assert(result.status == IMAP_APPEND_REJECTED && appends == 1);
  exists = saves = appends = 0; fail_save = 3;
  response.status = IMAP_APPEND_NOT_ATTEMPTED;
  status = ExecuteIMAPSentUpload(&request, &server, "Sent", &result);
  assert(status == IMAP_UPLOAD_FINAL_STATE_ERROR && result.status == IMAP_APPEND_NOT_ATTEMPTED);
  assert(disk.phase == IMAP_UPLOAD_UNCERTAIN && appends == 1);
  exists = saves = appends = connections = closes = fail_save = 0;
  memset(&disk, 0, sizeof(disk));
  strcpy(disk.filenameKey, key);
  disk.phase = IMAP_UPLOAD_UNCERTAIN;
  exists = 1;
  request.allowRecordedRetry = TRUE;
  response.status = IMAP_APPEND_CONFIRMED;
  response.uidValidity = 7; response.uid = 44;
  status = ExecuteIMAPSentUpload(&request, &server, "Sent", &result);
  assert(status == IMAP_UPLOAD_EXECUTION_FINISHED && result.status == IMAP_APPEND_CONFIRMED);
  assert(!exists && appends == 1);
  request.allowRecordedRetry = FALSE;
  exists = 1; disk.phase = IMAP_UPLOAD_CONFIRMED;
  status = ExecuteIMAPSentUpload(&request, &server, "Sent", &result);
  assert(status == IMAP_UPLOAD_ALREADY_RECORDED && appends == 1);

  exists = saves = appends = connections = closes = 0;
  memset(&disk, 0, sizeof(disk));
  strcpy(disk.filenameKey, key);
  disk.phase = IMAP_UPLOAD_CONFIRMED;
  exists = 1;
  request.allowRecordedRetry = TRUE;
  response.uid = 45;
  status = ExecuteIMAPSentUpload(&request, &server, "Sent", &result);
  assert(status == IMAP_UPLOAD_EXECUTION_FINISHED && !exists && appends == 1);

  exists = saves = appends = connections = closes = 0;
  memset(&disk, 0, sizeof(disk));
  strcpy(disk.filenameKey, key);
  disk.phase = IMAP_UPLOAD_PENDING;
  exists = 1;
  response.uid = 46;
  status = ExecuteIMAPSentUpload(&request, &server, "Sent", &result);
  assert(status == IMAP_UPLOAD_EXECUTION_FINISHED && result.status == IMAP_APPEND_CONFIRMED);
  assert(!exists && appends == 1);

  exists = saves = appends = 0;
  response.uidValidity = response.uid = 0;
  status = ExecuteIMAPSentUpload(&request, &server, "Sent", &result);
  assert(status == IMAP_UPLOAD_EXECUTION_FINISHED && result.status == IMAP_APPEND_CONFIRMED);
  assert(exists && disk.phase == IMAP_UPLOAD_CONFIRMED && disk.uid == 0);

  exists = saves = appends = 0;
  response.uidValidity = 8; response.uid = 47;
  status = ExecuteIMAPSentUpload(&request, &server, "Sent", &result);
  assert(status == IMAP_UPLOAD_EXECUTION_FINISHED && exists);
  assert(disk.phase == IMAP_UPLOAD_CONFIRMED && disk.uid == 47);

  exists = saves = appends = 0; load_error = 1;
  status = ExecuteIMAPSentUpload(&request, &server, "Sent", &result);
  assert(status == IMAP_UPLOAD_EXECUTION_ERROR && !appends && !saves);
  fclose(message);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "test.c"
            executable = pathlib.Path(tmp) / "test"
            path.write_text(harness + prune + code + main)
            subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra",
                            "-Wdeclaration-after-statement", "-Werror",
                            str(path), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True)

    def test_retry_menu_accepts_imap_sent_folder_role(self):
        source = (ROOT / "src/mui/MainMailList.c").read_text()
        start = source.index("static BOOL CanRetryIMAPSentUpload(")
        code = source[start:source.index("/// MailCompare", start)]
        menu = source[source.index("OVERLOAD(MUIM_NList_ContextMenuBuild)"):
                      source.index("OVERLOAD(MUIM_ContextMenuChoice)")]
        handler = source[source.index("case MMEN_IMAP_SENT_UPLOAD:"):
                         source.index("default:", source.index("case MMEN_IMAP_SENT_UPLOAD:"))]
        self.assertIn("CanRetryIMAPSentUpload(mail)", menu)
        self.assertIn("CanRetryIMAPSentUpload(mail)", handler)
        harness = r'''
#include <assert.h>
#include <stddef.h>
typedef int BOOL;
enum { FT_CUSTOM, FT_SENT, FT_CUSTOMSENT };
struct Folder { int ID, Type, imapIconType; char imapMailbox[20], imapAccountKey[20]; };
struct Mail { struct Folder *Folder; };
#define isSentMailFolder(folder) ((folder)->Type == FT_SENT || (folder)->Type == FT_CUSTOMSENT)
'''
        main = r'''
int main(void) {
  struct Folder folder = { 1, FT_CUSTOM, FT_SENT, "Sent", "account" };
  struct Mail mail = { &folder };
  assert(CanRetryIMAPSentUpload(&mail));
  folder.imapIconType = FT_CUSTOM;
  assert(!CanRetryIMAPSentUpload(&mail));
  folder.Type = FT_CUSTOMSENT;
  assert(CanRetryIMAPSentUpload(&mail));
  folder.Type = FT_CUSTOM; folder.imapIconType = FT_SENT;
  folder.ID = 0; assert(!CanRetryIMAPSentUpload(&mail)); folder.ID = 1;
  folder.imapMailbox[0] = 0; assert(!CanRetryIMAPSentUpload(&mail));
  folder.imapMailbox[0] = 'S'; folder.imapAccountKey[0] = 0;
  assert(!CanRetryIMAPSentUpload(&mail));
  mail.Folder = NULL; assert(!CanRetryIMAPSentUpload(&mail));
  assert(!CanRetryIMAPSentUpload(NULL));
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "test.c"
            executable = pathlib.Path(tmp) / "test"
            path.write_text(harness + code + main)
            subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                            str(path), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True)

    def test_manual_retry_requires_confirmation_and_releases_retained_mail(self):
        ui = (ROOT / "src/mui/MainMailList.c").read_text()
        handler = ui[ui.index("case MMEN_IMAP_SENT_UPLOAD:"):
                     ui.index("default:", ui.index("case MMEN_IMAP_SENT_UPLOAD:"))]
        self.assertLess(handler.index("MUI_Request("), handler.index("ReferenceMail(mail)"))
        self.assertLess(handler.index("ReferenceMail(mail)"), handler.index("DoAction("))
        self.assertIn("DereferenceMail(mail);", handler)
        self.assertIn("TA_RetryIMAPSentUpload", handler)
        threads = (ROOT / "src/Threads.c").read_text()
        worker = threads[threads.index("case TA_RetryIMAPSentUpload:"):
                         threads.index("case TA_ImportMails:", threads.index("case TA_RetryIMAPSentUpload:"))]
        self.assertIn("RetryIMAPSentMail(", worker)
        self.assertIn("DereferenceMail(mail);", worker)
        source = (ROOT / "src/tcp/imap.c").read_text()
        remove_local = source[source.index("if(request->operation == IMAP_SYNC_REMOVE_LOCAL)"):
                              source.index("if(request->operation == IMAP_SYNC_RECONCILE)",
                                           source.index("if(request->operation == IMAP_SYNC_REMOVE_LOCAL)"))]
        self.assertIn("LoadIMAPUploadQueue(", remove_local)
        self.assertIn("record->phase != IMAP_UPLOAD_CONFIRMED", remove_local)
        pot = (ROOT / "locale/YAM.pot").read_text()
        self.assertIn("MSG_CO_IMAP_SENT_UPLOAD_MANUAL_CONFIRM (2601//)", pot)

    def test_retry_confirmation_yes_uploads_and_no_cancels(self):
        ui = (ROOT / "src/mui/MainMailList.c").read_text()
        start = ui.index("case MMEN_IMAP_SENT_UPLOAD:")
        handler = ui[start:ui.index("    default:", start)]
        source = (ROOT / "src/tcp/imap.c").read_text()
        start = source.index("  if(request->operation == IMAP_SYNC_UPLOAD_CONFIRM_RETRY)")
        end = source.index("  if(request->operation == IMAP_SYNC_UPLOAD_DRAFT_MAP)", start)
        confirm = source[start:end]
        harness = r'''
#include <assert.h>
#include <stddef.h>
#include <string.h>
typedef int BOOL;
typedef long LONG;
#define TRUE 1
#define FALSE 0
#define MMEN_IMAP_SENT_UPLOAD 42
#define MUIA_NList_Active 0
#define MUIV_NList_Active_Off -1
#define MUIM_NList_GetEntry 1
#define MUIF_NONE 0
#define MSG_MA_ConfirmReq 1
#define MSG_YesNoReq2 2
#define MSG_CO_IMAP_SENT_UPLOAD_MANUAL_CONFIRM 3
#define MSG_CO_IMAP_SENT_UPLOAD_RETRY_CONFIRM 4
#define MSG_CO_IMAP_SENT_UPLOAD_WARNING 5
#define TA_RetryIMAPSentUpload 1
#define TT_RetryIMAPSentUpload_Mail 2
#define TT_RetryIMAPSentUpload_FolderID 3
#define TT_RetryIMAPSentUpload_Mailbox 4
#define TT_RetryIMAPSentUpload_AccountKey 5
#define TAG_DONE 0
#define tr(id) (id)
#define _app(obj) (obj)
#define _win(obj) (obj)
enum { IMAP_SYNC_UPLOAD_CONFIRM_RETRY };
struct Folder { int ID; char *imapMailbox, *imapAccountKey; };
struct Mail { struct Folder *Folder; };
struct Lock { char uploadKey[18]; };
struct Request {
  int operation; struct Lock *lock; char filenameKey[18]; struct Mail *sentMail;
};
struct Main { struct { int WI; } GUI; };
struct Global { int App; struct Main *MA; };
static struct Main main_window;
static struct Global global = {0, &main_window}, *G = &global;
static struct Folder folder_data = {1, "Sent", "account"};
static struct Mail mail_data = {&folder_data};
static int answer, actions, references, errors, prompts, eligible = 1, action_ok = 1;
static int xget(int obj, int attr) { (void)obj; (void)attr; return 0; }
static void DoMethod(int obj, int method, LONG active, struct Mail **mail) {
  (void)obj; (void)method; (void)active; *mail = &mail_data;
}
static BOOL CanRetryIMAPSentUpload(struct Mail *mail) { return mail && eligible; }
static int MUI_Request(int app, int win, int flags, int title, int buttons, int message) {
  (void)app; (void)win; (void)flags; (void)title; (void)message;
  assert(buttons == MSG_YesNoReq2);
  prompts++;
  return answer;
}
static void ReferenceMail(struct Mail *mail) { assert(mail == &mail_data); references++; }
static void DereferenceMail(struct Mail *mail) { assert(mail == &mail_data); references--; }
static void *DoAction(void *thread, int action, ...) {
  (void)thread; assert(action == TA_RetryIMAPSentUpload); actions++;
  return action_ok ? &mail_data : NULL;
}
static void ER_NewError(int message) { assert(message == MSG_CO_IMAP_SENT_UPLOAD_WARNING); errors++; }
static BOOL IMAPSentMailIsPresent(const struct Mail *mail, const struct Folder *folder) {
  return mail == &mail_data && folder == &folder_data;
}
static void manual_retry(void) {
  int obj = 0;
  switch (MMEN_IMAP_SENT_UPLOAD) {
'''
        middle = r'''
  }
}
static BOOL confirm_retry(struct Request *request, struct Folder *folder) {
'''
        main = r'''
  return FALSE;
}
int main(void) {
  struct Lock lock = {"abcdefghijkl.001,"};
  struct Request request = {IMAP_SYNC_UPLOAD_CONFIRM_RETRY, &lock, "abcdefghijkl.001,", &mail_data};
  answer = 0; manual_retry();
  assert(prompts == 1 && actions == 0 && references == 0);
  assert(confirm_retry(&request, &folder_data) == FALSE);
  answer = 1; manual_retry();
  assert(actions == 1 && references == 1);
  assert(confirm_retry(&request, &folder_data) == TRUE);
  DereferenceMail(&mail_data);
  action_ok = 0; manual_retry();
  assert(actions == 2 && references == 0 && errors == 1);
  eligible = 0; manual_retry();
  assert(actions == 2 && prompts == 5);
  lock.uploadKey[0] = 0;
  assert(confirm_retry(&request, &folder_data) == FALSE && prompts == 5);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "test.c"
            executable = pathlib.Path(tmp) / "test"
            path.write_text(harness + handler + middle + confirm + main)
            subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra",
                            "-Wdeclaration-after-statement", "-Werror",
                            str(path), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True)


if __name__ == "__main__":
    unittest.main()
