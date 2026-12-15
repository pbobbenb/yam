"""Verify that FETCH literals and flags belong to the requested UID."""

import pathlib
import subprocess
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


class IMAPFetchIdentityTest(unittest.TestCase):
    def test_download_uses_only_matching_fetch_flags(self):
        source = (ROOT / "src/tcp/imap.c").read_text()
        start = source.index("struct IMAPFetchData")
        flags_end = source.index("\n///\n// stream an IMAP message literal", start)
        store_start = source.index("static BOOL StoreIMAPFetchLiteral(")
        fetch_end = source.index("\n///\n// select one remote mailbox", store_start)
        harness = r'''
#include <assert.h>
#include <ctype.h>
#include <errno.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <stdarg.h>
typedef int BOOL;
#define TRUE 1
#define FALSE 0
#define SIZE_PATHFILE 619
#define SFLAG_READ 1
#define SFLAG_REPLIED 2
#define SFLAG_MARKED 4
#define SFLAG_NEW 8
#define FOFL_MODIFY 16
#define MUIM_NList_InsertSingle 1
#define MUIV_NList_Insert_Sorted 0
#define MUIM_YAMApplication_DisplayStatistics 2
#define MUIM_YAMApplication_ProcessIMAPTracking 3
#define IMAP_TRACK_COMMIT 1
#define IMAP_TRACK_READY 1
#define strnicmp strncasecmp
#define setFlag(flags, flag) ((flags) |= (flag))
struct Connection { int unused; };
struct MailServerNode { int unused; };
struct Folder { int Flags, count; };
struct Mail { unsigned int sflags; int transDate; };
struct ExtendedMail { struct Mail Mail; char *messageID; };
struct IMAPTrackingRequest {
  int action;
  struct Folder *folder;
  const void *server;
  const char *mailbox;
  unsigned long uidValidity, uid;
  unsigned int flags;
  BOOL markAsNew;
};
static struct { struct { struct { void *PG_MAILLIST; } GUI; } *MA; void *App; } global, *G = &global;
'''
        stubs = r'''
static BOOL ReceiveIMAPLiteral(struct IMAPFetchData *fetch, unsigned long size) {
  assert(size == 4); (void)fetch; return TRUE;
}
'''
        app_stubs = r'''
static int scenario, commits, commit_result = IMAP_TRACK_READY;
static struct IMAPTrackingRequest committed;
static int SendLineToHost(struct Connection *conn, const char *line) {
  (void)conn; assert(strstr(line, "(UID FLAGS BODY.PEEK[])")); return 1;
}
static BOOL ReadIMAPResponse(struct Connection *conn, const char *tag,
                             BOOL (*handler)(const char *, void *), void *data) {
  (void)conn; (void)tag;
  assert(handler("* 1 FETCH (UID 41 FLAGS (\\Seen))\r\n", data));
  if (scenario == 4) return TRUE;
  if (!handler("* 2 FETCH (BODY[] {4}\r\n", data)) return FALSE;
  if (scenario == 2) return handler(" UID 41 FLAGS (\\Seen))\r\n", data);
  if (scenario == 3) return handler(" UID 42)\r\n", data);
  return handler(scenario == 0 ? " UID 42 FLAGS ())\r\n" :
                                " UID 42 FLAGS (\\Seen))\r\n", data);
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
  return commit_result;
}
'''
        main = r'''
int main(void) {
  struct Connection conn = {0};
  struct Folder folder = {0};
  int number = 1;
  commits = 0;
  scenario = 0;
  assert(FetchIMAPMessage(&conn, &number, &folder, NULL, "INBOX", 123, 42, TRUE));
  assert(commits == 1 && committed.uid == 42 && committed.flags == 0 && committed.markAsNew);
  scenario = 1;
  assert(FetchIMAPMessage(&conn, &number, &folder, NULL, "INBOX", 123, 42, TRUE));
  assert(commits == 2 && committed.uid == 42 && committed.flags == SFLAG_READ);
  scenario = 2;
  assert(!FetchIMAPMessage(&conn, &number, &folder, NULL, "INBOX", 123, 42, TRUE));
  assert(commits == 2);
  scenario = 3;
  assert(!FetchIMAPMessage(&conn, &number, &folder, NULL, "INBOX", 123, 42, TRUE));
  assert(commits == 2);
  scenario = 4;
  assert(FetchIMAPMessage(&conn, &number, &folder, NULL, "INBOX", 123, 42, TRUE));
  assert(commits == 2);
  scenario = 1; commit_result = 0;
  assert(!FetchIMAPMessage(&conn, &number, &folder, NULL, "INBOX", 123, 42, TRUE));
  assert(commits == 3 && committed.uid == 42);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "test.c"
            executable = pathlib.Path(tmp) / "test"
            path.write_text(
                harness + source[start:flags_end] + stubs +
                source[store_start:source.index("\n///\n// download and add one message", store_start)] +
                app_stubs +
                source[source.index("static BOOL FetchIMAPMessage(", store_start):fetch_end] + main
            )
            subprocess.run(
                ["cc", "-std=c99", "-Wall", "-Wextra", "-Werror", str(path),
                 "-o", str(executable)],
                check=True,
            )
            subprocess.run([str(executable)], check=True)

    def test_uid_and_flags_are_bound_to_the_literal_response(self):
        source = (ROOT / "src/tcp/imap.c").read_text()
        start = source.index("struct IMAPFetchData")
        flags_end = source.index("\n///\n// stream an IMAP message literal", start)
        store_start = source.index("static BOOL StoreIMAPFetchLiteral(")
        store_end = source.index("\n///\n// download and add one message", store_start)
        harness = r'''
#include <assert.h>
#include <ctype.h>
#include <errno.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
typedef int BOOL;
#define TRUE 1
#define FALSE 0
#define SIZE_PATHFILE 619
#define SFLAG_READ 1
#define SFLAG_REPLIED 2
#define SFLAG_MARKED 4
#define strnicmp strncasecmp
#define setFlag(flags, flag) ((flags) |= (flag))
struct Connection;
struct Folder;
'''
        receive = r'''
static unsigned long received;
static BOOL ReceiveIMAPLiteral(struct IMAPFetchData *fetch, unsigned long size) {
  (void)fetch; received += size; return TRUE;
}
'''
        main = r'''
static struct IMAPFetchData new_fetch(void) {
  struct IMAPFetchData fetch;
  memset(&fetch, 0, sizeof(fetch));
  fetch.requestedUID = 42;
  return fetch;
}
int main(void) {
  struct IMAPFetchData f = new_fetch();
  assert(StoreIMAPFetchLiteral("* 1 FETCH (UID 41 FLAGS (\\Seen))\r\n", &f));
  assert(!f.foundTarget && !f.foundLiteral);
  assert(StoreIMAPFetchLiteral("* 2 FETCH (UID 42 FLAGS () BODY[] {3}\r\n", &f));
  assert(!f.foundLiteral && f.inFetch && received == 3);
  assert(StoreIMAPFetchLiteral(")\r\n", &f));
  assert(f.foundLiteral && f.foundTarget && !f.inFetch && f.statusFlags == 0);

  f = new_fetch();
  assert(StoreIMAPFetchLiteral("* 2 FETCH (BODY[] {4}\r\n", &f));
  assert(StoreIMAPFetchLiteral(" UID 42 FLAGS (\\Seen \\Answered \\Flagged))\r\n", &f));
  assert(f.foundLiteral && f.statusFlags == (SFLAG_READ | SFLAG_REPLIED | SFLAG_MARKED));

  f = new_fetch();
  assert(StoreIMAPFetchLiteral("* 2 FETCH (BODY[HEADER.FIELDS (UID)] NIL UID 42 "
                               "FLAGS (\\Seen) BODY[] {2}\r\n", &f));
  assert(StoreIMAPFetchLiteral(")\r\n", &f));
  assert(f.foundLiteral && f.statusFlags == SFLAG_READ);

  f = new_fetch();
  assert(StoreIMAPFetchLiteral("* 2 FETCH (FLAGS (\\Seen) BODY[] {2}\r\n", &f));
  assert(!StoreIMAPFetchLiteral(" UID 41)\r\n", &f));
  assert(!f.foundLiteral);
  f = new_fetch();
  assert(StoreIMAPFetchLiteral("* 2 FETCH (UID 42 BODY[] {2}\r\n", &f));
  assert(!StoreIMAPFetchLiteral(")\r\n", &f));
  f = new_fetch();
  assert(!StoreIMAPFetchLiteral("* 2 FETCH (UID 42 UID 42 FLAGS ())\r\n", &f));
  f = new_fetch();
  assert(!StoreIMAPFetchLiteral("* 2 FETCH (UID 4294967296 FLAGS ())\r\n", &f));
  f = new_fetch();
  assert(!StoreIMAPFetchLiteral("* 2 FETCH (UID 42 FLAGS () FLAGS ())\r\n", &f));
  f = new_fetch();
  assert(!StoreIMAPFetchLiteral("* 0 FETCH (UID 42 FLAGS ())\r\n", &f));
  f = new_fetch();
  assert(!StoreIMAPFetchLiteral("* 2 FETCH (UID 42 FLAGS () BODY[HEADER] {2}\r\n", &f));
  f = new_fetch();
  assert(!StoreIMAPFetchLiteral("* 2 FETCH (UID 41 FLAGS () BODY[] {2}\r\n", &f));
  f = new_fetch();
  assert(!StoreIMAPFetchLiteral("* 2 FETCH (UID 42 FLAGS ()\r\n", &f));
  f = new_fetch();
  assert(!StoreIMAPFetchLiteral("* LIST () \"/\" {4}\r\n", &f));
  assert(StoreIMAPFetchLiteral("* 2 EXISTS\r\n", &f));
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "test.c"
            executable = pathlib.Path(tmp) / "test"
            path.write_text(
                harness + source[start:flags_end] + receive +
                source[store_start:store_end] + main
            )
            subprocess.run(
                ["cc", "-std=c99", "-Wall", "-Wextra", "-Werror", str(path),
                 "-o", str(executable)],
                check=True,
            )
            subprocess.run([str(executable)], check=True)

    def test_handler_failure_stops_response_without_consuming_literal(self):
        source = (ROOT / "src/tcp/imap.c").read_text()
        start = source.index("static BOOL ReadIMAPResponse(")
        end = source.index("\n///\n// read through untagged responses", start)
        harness = r'''
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include <strings.h>
typedef int BOOL;
#define TRUE 1
#define FALSE 0
#define IMAP_RESPONSE_LINE_SIZE 128
#define strnicmp strncasecmp
struct Connection { int next; };
typedef BOOL (*IMAPResponseHandler)(const char *, void *);
static int ReceiveLineFromHost(struct Connection *conn, char *line, int size) {
  const char *lines[] = {"* 2 FETCH (BAD {4}\r\n", "BODY\r\n", "A001 OK done\r\n"};
  int n;
  assert(conn->next < 3);
  n = snprintf(line, (size_t)size, "%s", lines[conn->next++]);
  return n;
}
static BOOL reject(const char *line, void *data) {
  (void)line; (void)data; return FALSE;
}
'''
        main = r'''
int main(void) {
  struct Connection conn = {0};
  assert(!ReadIMAPResponse(&conn, "A001", reject, NULL));
  assert(conn.next == 1);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "test.c"
            executable = pathlib.Path(tmp) / "test"
            path.write_text(harness + source[start:end] + main)
            subprocess.run(
                ["cc", "-std=c99", "-Wall", "-Wextra", "-Werror", str(path),
                 "-o", str(executable)],
                check=True,
            )
            subprocess.run([str(executable)], check=True)


if __name__ == "__main__":
    unittest.main()
