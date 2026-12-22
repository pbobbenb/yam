"""Verify retry traversal of the persistent IMAP draft journal."""

import pathlib
import subprocess
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


class IMAPPendingDraftsTest(unittest.TestCase):
    def test_revision_order_and_failures(self):
        source = (ROOT / "src/tcp/imap.c").read_text()
        code = source[source.index("struct IMAPPendingDraft\n"):
                      source.index("static BOOL\nReconcileIMAPStatus(")]
        harness = r'''
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef int BOOL;
typedef long IPTR;
#define TRUE 1
#define FALSE 0
#define IMAP_SYNC_BUSY 2
#define IMAP_DRAFT_UPLOADS_ENABLED TRUE
#define W(...) ((void)0)
enum IMAPUploadPhase { IMAP_UPLOAD_PENDING, IMAP_UPLOAD_UNCERTAIN, IMAP_UPLOAD_CONFIRMED };
enum IMAPUploadExecutionStatus {
  IMAP_UPLOAD_EXECUTION_ERROR, IMAP_UPLOAD_ALREADY_RECORDED, IMAP_UPLOAD_CONNECTION_ERROR,
  IMAP_UPLOAD_EXECUTION_FINISHED, IMAP_UPLOAD_FINAL_STATE_ERROR, IMAP_UPLOAD_FOLDER_BUSY,
  IMAP_UPLOAD_PREPARATION_ERROR, IMAP_UPLOAD_EXECUTION_CANCELLED
};
enum IMAPSyncOperation { IMAP_SYNC_BEGIN, IMAP_SYNC_END };
struct IMAPUploadRecord {
  struct IMAPUploadRecord *next; char filenameKey[18];
  enum IMAPUploadPhase phase; unsigned long revision; char draftKey[18];
};
struct IMAPUploadQueue { struct IMAPUploadRecord *records; };
struct Folder { int unused; };
struct MailServerNode { int unused; };
struct IMAPSyncRequest {
  struct MailServerNode *server; const char *mailbox; int folderID; struct Folder *lockedFolder;
};
struct IMAPAppendResult { int unused; };
static struct Folder folder;
static struct IMAPUploadRecord records[125];
static int fail_load, fail_end, fail_alloc, begin_result = TRUE, locked, ends, uploads;
static int upload_error, upload_cancelled, cleanup_error, prune_calls, prune_error;
static unsigned long last_revision;
static void *test_malloc(size_t size) { return fail_alloc ? NULL : malloc(size); }
#define malloc test_malloc
static size_t strlcpy(char *dst, const char *src, size_t size) {
  size_t len = strlen(src), n = len < size - 1 ? len : size - 1;
  memcpy(dst, src, n); dst[n] = 0; return len;
}
static IPTR SendIMAPSyncRequest(struct IMAPSyncRequest *request, enum IMAPSyncOperation operation) {
  if (operation == IMAP_SYNC_BEGIN) {
    assert(!locked);
    if (begin_result == TRUE) { locked = 1; request->lockedFolder = &folder; }
    return begin_result;
  }
  assert(operation == IMAP_SYNC_END && locked); locked = 0; ends++;
  return !fail_end;
}
static BOOL LoadIMAPDraftUploadQueue(struct Folder *folderArg, struct MailServerNode *server,
                                     const char *mailbox, struct IMAPUploadQueue *queue) {
  assert(locked && folderArg == &folder && server && !strcmp(mailbox, "Drafts"));
  if (fail_load) return FALSE;
  queue->records = records; return TRUE;
}
static void FreeIMAPUploadQueue(struct IMAPUploadQueue *queue) { queue->records = NULL; }
static BOOL PruneConfirmedIMAPDraftHistory(struct IMAPSyncRequest *request,
    struct IMAPUploadQueue *queue, struct IMAPUploadRecord *current, BOOL previousAbsent) {
  assert(locked && request->lockedFolder == &folder && queue->records &&
         current->phase == IMAP_UPLOAD_CONFIRMED && !previousAbsent);
  prune_calls++;
  return !prune_error;
}
static enum IMAPUploadExecutionStatus UploadIMAPDraftMail(
    struct MailServerNode *server, const char *mailbox, int folderID, const char *key,
    struct IMAPAppendResult *result, BOOL *cleaned) {
  unsigned long revision;
  (void)result;
  assert(!locked && server && !strcmp(mailbox, "Drafts") && folderID == 12);
  revision = strtoul(key, NULL, 10);
  assert(revision >= last_revision);
  last_revision = revision; uploads++;
  *cleaned = uploads != cleanup_error;
  if(uploads == upload_cancelled) return IMAP_UPLOAD_EXECUTION_CANCELLED;
  return uploads == upload_error ? IMAP_UPLOAD_CONNECTION_ERROR : IMAP_UPLOAD_EXECUTION_FINISHED;
}
'''
        main = r'''
int main(void) {
  struct MailServerNode server = {0};
  int i;
  for (i = 0; i < 125; i++) {
    records[i].next = i == 124 ? NULL : &records[i + 1];
    records[i].revision = 125 - i;
    records[i].phase = IMAP_UPLOAD_PENDING;
    snprintf(records[i].filenameKey, sizeof(records[i].filenameKey),
             "%012lu.001,", records[i].revision);
  }
  records[1].phase = IMAP_UPLOAD_UNCERTAIN;
  records[2].phase = IMAP_UPLOAD_CONFIRMED;
  assert(ProcessPendingIMAPDraftUploads(&server, "Drafts", 12) == IMAP_UPLOAD_EXECUTION_FINISHED);
  assert(uploads == 123 && last_revision == 125 && ends == 1 && !locked);

  uploads = last_revision = 0; upload_cancelled = 1;
  assert(ProcessPendingIMAPDraftUploads(&server, "Drafts", 12) == IMAP_UPLOAD_EXECUTION_FINISHED);
  assert(uploads == 123);
  uploads = last_revision = 0; cleanup_error = 1;
  assert(ProcessPendingIMAPDraftUploads(&server, "Drafts", 12) == IMAP_UPLOAD_FINAL_STATE_ERROR);
  assert(uploads == 1);
  uploads = last_revision = upload_cancelled = cleanup_error = 0; upload_error = 1;
  assert(ProcessPendingIMAPDraftUploads(&server, "Drafts", 12) == IMAP_UPLOAD_CONNECTION_ERROR);
  assert(uploads == 123);
  uploads = last_revision = 0; cleanup_error = 2;
  assert(ProcessPendingIMAPDraftUploads(&server, "Drafts", 12) == IMAP_UPLOAD_FINAL_STATE_ERROR);
  assert(uploads == 2);
  uploads = last_revision = upload_error = cleanup_error = 0;
  fail_load = 1;
  assert(ProcessPendingIMAPDraftUploads(&server, "Drafts", 12) == IMAP_UPLOAD_EXECUTION_ERROR);
  assert(!uploads && !locked);
  fail_load = 0; fail_alloc = 1;
  assert(ProcessPendingIMAPDraftUploads(&server, "Drafts", 12) == IMAP_UPLOAD_EXECUTION_ERROR);
  assert(!uploads && !locked);
  fail_alloc = 0; fail_end = 1;
  assert(ProcessPendingIMAPDraftUploads(&server, "Drafts", 12) == IMAP_UPLOAD_FINAL_STATE_ERROR);
  assert(!uploads && !locked);
  fail_end = 0; begin_result = IMAP_SYNC_BUSY;
  assert(ProcessPendingIMAPDraftUploads(&server, "Drafts", 12) == IMAP_UPLOAD_FOLDER_BUSY);
  assert(!locked);

  begin_result = TRUE; prune_calls = uploads = 0; prune_error = 1;
  for (i = 0; i < 125; i++) {
    records[i].phase = IMAP_UPLOAD_CONFIRMED;
    records[i].revision = 125 - i;
    strcpy(records[i].draftKey, "same-draft");
  }
  assert(ProcessPendingIMAPDraftUploads(&server, "Drafts", 12) == IMAP_UPLOAD_EXECUTION_FINISHED);
  assert(!uploads && prune_calls == 1 && !locked);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "test.c"
            executable = pathlib.Path(tmp) / "test"
            path.write_text(harness + code + main)
            subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra",
                            "-Wdeclaration-after-statement", "-Werror",
                            str(path), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True)


if __name__ == "__main__":
    unittest.main()
