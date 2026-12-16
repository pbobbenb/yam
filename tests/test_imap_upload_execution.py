"""Verify that sent uploads journal uncertainty before contacting the server."""

import pathlib
import subprocess
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


class IMAPUploadExecutionTest(unittest.TestCase):
    def test_journal_order_and_duplicate_prevention(self):
        source = (ROOT / "src/tcp/imap.c").read_text()
        code = source[source.index("enum IMAPUploadExecutionStatus ExecuteIMAPSentUpload("):
                      source.index("///\n// parse an IMAP quoted string")]
        harness = r'''
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef int BOOL;
#define TRUE 1
#define FALSE 0
enum IMAPAppendStatus {
  IMAP_APPEND_NOT_ATTEMPTED, IMAP_APPEND_REJECTED,
  IMAP_APPEND_UNKNOWN, IMAP_APPEND_CONFIRMED
};
enum IMAPUploadPhase { IMAP_UPLOAD_PENDING, IMAP_UPLOAD_UNCERTAIN, IMAP_UPLOAD_CONFIRMED };
enum IMAPUploadExecutionStatus {
  IMAP_UPLOAD_EXECUTION_ERROR, IMAP_UPLOAD_ALREADY_RECORDED,
  IMAP_UPLOAD_EXECUTION_FINISHED, IMAP_UPLOAD_FINAL_STATE_ERROR
};
struct IMAPAppendResult { enum IMAPAppendStatus status; unsigned long uidValidity, uid; };
struct IMAPUploadRecord {
  struct IMAPUploadRecord *next; char filenameKey[18]; enum IMAPUploadPhase phase;
  unsigned long validity, uid;
};
struct IMAPUploadQueue { struct IMAPUploadRecord *records; };
struct Connection { int unused; };
struct Folder { int unused; };
struct MailServerNode { int unused; };
static struct IMAPUploadRecord disk;
static int exists, saves, fail_save, appends, load_error;
static struct IMAPAppendResult response;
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
  queue->records->validity = validity; queue->records->uid = uid;
  return TRUE;
}
static BOOL SaveIMAPUploadQueue(const struct Folder *folder, const struct MailServerNode *server,
                                 const struct IMAPUploadQueue *queue) {
  (void)folder; (void)server; saves++;
  if (saves == fail_save) return FALSE;
  assert(queue->records); disk = *queue->records; disk.next = NULL; exists = 1;
  return TRUE;
}
static void FreeIMAPUploadQueue(struct IMAPUploadQueue *queue) { free(queue->records); }
static struct IMAPAppendResult AppendIMAPMessageLiteral(struct Connection *conn, int *number,
                                                         const char *mailbox, FILE *message) {
  (void)conn; (void)number; (void)mailbox; (void)message;
  assert(exists && disk.phase == IMAP_UPLOAD_UNCERTAIN);
  appends++;
  return response;
}
'''
        main = r'''
int main(void) {
  const char *key = "abcdefghijkl.001,";
  struct Connection conn = {0};
  struct Folder folder = {0};
  struct MailServerNode server = {0};
  struct IMAPAppendResult result;
  enum IMAPUploadExecutionStatus status;
  FILE *message = tmpfile();
  int number = 1, i;
  assert(message);

  for (i = 1; i <= 2; i++) {
    exists = saves = appends = 0; fail_save = i;
    status = ExecuteIMAPSentUpload(&conn, &number, &folder, &server, "Sent", key, message, &result);
    assert(status == IMAP_UPLOAD_EXECUTION_ERROR && !appends);
    if (i == 2) {
      assert(exists && disk.phase == IMAP_UPLOAD_PENDING);
      status = ExecuteIMAPSentUpload(&conn, &number, &folder, &server, "Sent", key, message, &result);
      assert(status == IMAP_UPLOAD_ALREADY_RECORDED && !appends);
    }
  }
  exists = saves = appends = fail_save = 0;
  response.status = IMAP_APPEND_UNKNOWN; response.uidValidity = response.uid = 0;
  status = ExecuteIMAPSentUpload(&conn, &number, &folder, &server, "Sent", key, message, &result);
  assert(status == IMAP_UPLOAD_EXECUTION_FINISHED && result.status == IMAP_APPEND_UNKNOWN);
  assert(appends == 1 && disk.phase == IMAP_UPLOAD_UNCERTAIN && saves == 2);
  status = ExecuteIMAPSentUpload(&conn, &number, &folder, &server, "Sent", key, message, &result);
  assert(status == IMAP_UPLOAD_ALREADY_RECORDED && appends == 1);

  exists = saves = appends = 0;
  response.status = IMAP_APPEND_CONFIRMED; response.uidValidity = 7; response.uid = 42;
  status = ExecuteIMAPSentUpload(&conn, &number, &folder, &server, "Sent", key, message, &result);
  assert(status == IMAP_UPLOAD_EXECUTION_FINISHED && disk.phase == IMAP_UPLOAD_CONFIRMED);
  assert(disk.validity == 7 && disk.uid == 42 && saves == 3 && appends == 1);

  exists = saves = appends = 0; fail_save = 3;
  status = ExecuteIMAPSentUpload(&conn, &number, &folder, &server, "Sent", key, message, &result);
  assert(status == IMAP_UPLOAD_FINAL_STATE_ERROR && result.status == IMAP_APPEND_CONFIRMED);
  assert(disk.phase == IMAP_UPLOAD_UNCERTAIN && appends == 1);
  status = ExecuteIMAPSentUpload(&conn, &number, &folder, &server, "Sent", key, message, &result);
  assert(status == IMAP_UPLOAD_ALREADY_RECORDED && appends == 1);

  exists = saves = appends = fail_save = 0;
  response.status = IMAP_APPEND_REJECTED; response.uidValidity = response.uid = 0;
  status = ExecuteIMAPSentUpload(&conn, &number, &folder, &server, "Sent", key, message, &result);
  assert(status == IMAP_UPLOAD_EXECUTION_FINISHED && disk.phase == IMAP_UPLOAD_PENDING);
  assert(result.status == IMAP_APPEND_REJECTED && appends == 1);
  exists = saves = appends = 0; fail_save = 3;
  response.status = IMAP_APPEND_NOT_ATTEMPTED;
  status = ExecuteIMAPSentUpload(&conn, &number, &folder, &server, "Sent", key, message, &result);
  assert(status == IMAP_UPLOAD_FINAL_STATE_ERROR && result.status == IMAP_APPEND_NOT_ATTEMPTED);
  assert(disk.phase == IMAP_UPLOAD_UNCERTAIN && appends == 1);
  exists = saves = appends = 0; load_error = 1;
  status = ExecuteIMAPSentUpload(&conn, &number, &folder, &server, "Sent", key, message, &result);
  assert(status == IMAP_UPLOAD_EXECUTION_ERROR && !appends && !saves);
  fclose(message);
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
