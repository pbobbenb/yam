"""Exercise IMAP status and folder statistics on initial and later syncs."""

import pathlib
import subprocess
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


class IMAPMessageStatusTest(unittest.TestCase):
    def test_fetch_applies_server_status_before_insertion(self):
        source = (ROOT / "src/tcp/imap.c").read_text()
        start = source.index("static BOOL FetchIMAPMessage(")
        end = source.index("\n///\n// select one remote mailbox", start)
        harness = r'''
#include <assert.h>
#include <stdarg.h>
#include <stdio.h>
#include <string.h>
typedef int BOOL;
#define TRUE 1
#define FALSE 0
#define SFLAG_READ 1
#define SFLAG_NEW 2
#define FOFL_MODIFY 4
#define MUIM_NList_InsertSingle 1
#define MUIV_NList_Insert_Sorted 0
#define MUIM_YAMApplication_DisplayStatistics 2
#define MUIM_YAMApplication_ProcessIMAPTracking 3
#define IMAP_TRACK_COMMIT 1
#define IMAP_TRACK_READY 1
#define setFlag(flags, flag) ((flags) |= (flag))
struct Connection { int unused; };
struct MailServerNode { char hostname[32], username[32]; };
struct Folder { int Flags, Total, Unread, New; };
struct IMAPTrackingRequest {
  int action;
  struct Folder *folder;
  const void *server;
  const char *mailbox;
  unsigned long uidValidity, uid;
  unsigned int flags;
  BOOL markAsNew;
};
struct IMAPFetchData {
  struct Connection *connection;
  struct Folder *folder;
  char mailPath[128];
  FILE *fh;
  unsigned int statusFlags;
  unsigned long requestedUID;
  BOOL markAsNew, foundLiteral, foundTarget, inFetch, writeSuccess;
};
static struct { struct { struct { void *PG_MAILLIST; } GUI; } *MA; void *App; } global, *G = &global;
static unsigned int server_flags;
static struct IMAPTrackingRequest committed;
static int commits;
static int StoreIMAPFetchLiteral(const char *line, void *data) { (void)line; (void)data; return TRUE; }
static int SendLineToHost(struct Connection *conn, const char *line) { (void)conn; (void)line; return 1; }
static BOOL ReadIMAPResponse(struct Connection *conn, const char *tag,
                             int (*handler)(const char *, void *), void *data) {
  struct IMAPFetchData *fetch = data; (void)conn; (void)tag; (void)handler;
  fetch->statusFlags = server_flags; fetch->foundLiteral = TRUE;
  strcpy(fetch->mailPath, "message"); return TRUE;
}
static int PushMethodOnStackWait(void *obj, int n, ...) {
  va_list args;
  unsigned int method;
  struct IMAPTrackingRequest *request;
  (void)obj; assert(n == 2);
  va_start(args, n);
  method = va_arg(args, unsigned int);
  request = va_arg(args, struct IMAPTrackingRequest *);
  va_end(args);
  assert(method == MUIM_YAMApplication_ProcessIMAPTracking);
  committed = *request; commits++;
  return IMAP_TRACK_READY;
}
'''
        main = r'''
int main(void) {
  struct Folder folder = {0};
  struct Connection conn = {0};
  int command = 1;
  server_flags = SFLAG_READ;
  assert(FetchIMAPMessage(&conn, &command, &folder, NULL, "INBOX", 123, 1, FALSE));
  assert(committed.uid == 1 && committed.flags == SFLAG_READ && !committed.markAsNew);
  server_flags = 0;
  assert(FetchIMAPMessage(&conn, &command, &folder, NULL, "INBOX", 123, 2, FALSE));
  assert(committed.uid == 2 && committed.flags == 0 && !committed.markAsNew);
  server_flags = SFLAG_READ;
  assert(FetchIMAPMessage(&conn, &command, &folder, NULL, "INBOX", 123, 3, TRUE));
  assert(committed.uid == 3 && committed.flags == SFLAG_READ && committed.markAsNew);
  server_flags = 0;
  assert(FetchIMAPMessage(&conn, &command, &folder, NULL, "INBOX", 123, 4, TRUE));
  assert(committed.uid == 4 && committed.flags == 0 && committed.markAsNew);
  assert(commits == 4 && folder.Total == 0);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "test.c"
            executable = pathlib.Path(tmp) / "test"
            path.write_text(harness + source[start:end] + main)
            subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                            str(path), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True)


if __name__ == "__main__":
    unittest.main()
