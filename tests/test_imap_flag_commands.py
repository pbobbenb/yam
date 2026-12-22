"""Host checks for IMAP flag fetching and local-wins flag updates."""

import pathlib
import subprocess
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


class IMAPFlagCommandTest(unittest.TestCase):
    def test_fetch_and_store_only_supported_flags(self):
        source = (ROOT / "src/tcp/imap.c").read_text()
        fetch_start = source.index("struct IMAPFetchData\n")
        fetch_end = source.index("static BOOL ReceiveIMAPLiteral(", fetch_start)
        store_start = source.index("static BOOL CollectIMAPStatusFlags(", fetch_end)
        store_end = source.index("static BOOL ReconcileIMAPStatus(", store_start)
        implementation = source[fetch_start:fetch_end] + source[store_start:store_end]
        harness = r'''
#define _GNU_SOURCE
#include <assert.h>
#include <ctype.h>
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
typedef int BOOL;
#define TRUE 1
#define FALSE 0
#define SFLAG_READ 1
#define SFLAG_REPLIED 4
#define SFLAG_MARKED 8
#define MIN(a, b) ((a) < (b) ? (a) : (b))
#define setFlag(flags, flag) ((flags) |= (flag))
#define strnicmp strncasecmp
#define IMAP_UID_BATCH_SIZE 100
#define IMAP_RESPONSE_LINE_SIZE 8192
struct Connection { int unused; };
struct TempFile { FILE *FP; char Filename[64]; };
struct IMAPUIDMapping { unsigned long uid; };
struct IMAPStatusFetchResult { unsigned long uid; unsigned int statusFlags; BOOL isDraft; };
struct IMAPStatusFetchBatch {
  struct IMAPStatusFetchResult results[IMAP_UID_BATCH_SIZE];
  struct IMAPUIDMapping *const *requested;
  size_t requestedCount;
  size_t count;
};
static char commands[8][128];
static int commandCount;
static BOOL sendUnsolicited, noFetchResponse, lowercaseFetch;
static int SendLineToHost(struct Connection *conn, const char *line) {
  (void)conn;
  assert(commandCount < 8);
  snprintf(commands[commandCount++], sizeof(commands[0]), "%s", line);
  return 1;
}
static BOOL ReadIMAPResponse(struct Connection *conn, const char *tag,
                             BOOL (*handler)(const char *, void *), void *data) {
  (void)conn;
  if(handler != NULL) {
    char line[128];
    if(noFetchResponse) {
      snprintf(line, sizeof(line), "%s OK FETCH completed", tag);
      return handler(line, data);
    }
    if(sendUnsolicited) {
      snprintf(line, sizeof(line), "* 9 FETCH (UID 99 FLAGS (\\Flagged))");
      assert(handler(line, data));
    }
    snprintf(line, sizeof(line), lowercaseFetch ?
             "* 1 fetch (uid 42 flags (\\Seen \\Answered \\Draft))" :
             "* 1 FETCH (UID 42 FLAGS (\\Seen \\Answered \\Draft))");
    return handler(line, data);
  }
  assert(tag[0] == 'A');
  return TRUE;
}
'''
        main = r'''
int main(void) {
  struct Connection conn = {0};
  struct IMAPUIDMapping first = { 7 }, second = { 42 };
  struct IMAPUIDMapping *mappings[] = { &first, &second };
  struct IMAPStatusFetchBatch batch;
  struct IMAPStatusFetchBatch emptyBatch;
  const struct IMAPStatusFetchResult *result;
  int command = 1;
  sendUnsolicited = TRUE;
  assert(FetchIMAPStatusBatch(&conn, &command, mappings, 2, &batch));
  assert(batch.count == 1 && !strcmp(commands[0], "A001 UID FETCH 7,42 (UID FLAGS)\r\n"));
  result = FindIMAPStatusFetchResult(&batch, 42);
  assert(result && result->statusFlags == (SFLAG_READ | SFLAG_REPLIED) && result->isDraft);
  assert(StoreIMAPStatusFlags(&conn, &command, 42, 5, 2));
  assert(commandCount == 3);
  assert(!strcmp(commands[1], "A002 UID STORE 42 +FLAGS.SILENT (\\Seen \\Flagged)\r\n"));
  assert(!strcmp(commands[2], "A003 UID STORE 42 -FLAGS.SILENT (\\Answered)\r\n"));
  assert(StoreIMAPStatusFlags(&conn, &command, 42, 0, 0));
  assert(commandCount == 3);
  noFetchResponse = TRUE;
  assert(FetchIMAPStatusBatch(&conn, &command, mappings, 2, &emptyBatch));
  assert(emptyBatch.count == 0 &&
         !strcmp(commands[3], "A004 UID FETCH 7,42 (UID FLAGS)\r\n"));

  noFetchResponse = FALSE; lowercaseFetch = TRUE;
  assert(FetchIMAPStatusBatch(&conn, &command, mappings, 2, &batch));
  result = FindIMAPStatusFetchResult(&batch, 42);
  assert(result && result->statusFlags == (SFLAG_READ | SFLAG_REPLIED) && result->isDraft);

  batch.count = 0;
  assert(CollectIMAPStatusFlags("* 1 fEtCh (uId 42 fLaGs (\\sEeN \\dRaFt))\r\n", &batch));
  result = FindIMAPStatusFetchResult(&batch, 42);
  assert(result && result->statusFlags == SFLAG_READ && result->isDraft);

  batch.count = 0;
  assert(CollectIMAPStatusFlags("* 1 FETCH (FLAGS ($UID 7 \\Draft) UID 42)\r\n", &batch));
  assert(batch.count == 1 && FindIMAPStatusFetchResult(&batch, 42)->isDraft &&
         FindIMAPStatusFetchResult(&batch, 7) == NULL);

  batch.count = 0;
  assert(CollectIMAPStatusFlags(
      "* 1 FETCH (BODY[HEADER.FIELDS (UID 7)] \"UID 7\" UID 42 FLAGS ())\r\n", &batch));
  assert(batch.count == 1 && FindIMAPStatusFetchResult(&batch, 42) &&
         FindIMAPStatusFetchResult(&batch, 7) == NULL);

  batch.count = 0;
  assert(!CollectIMAPStatusFlags("* 1 FETCH (UID 42 FLAGS (\\Seen)\r\n", &batch));
  assert(!CollectIMAPStatusFlags("* 1 FETCH (UID 42)\r\n", &batch));
  assert(!CollectIMAPStatusFlags("* 1 FETCH (UID 42x FLAGS ())\r\n", &batch));
  assert(!CollectIMAPStatusFlags("* 1 FETCH (UID 42 UID 7 FLAGS ())\r\n", &batch));
  assert(!CollectIMAPStatusFlags("* 1 FETCH (FLAGS (\\Seen))\r\n", &batch));
  assert(batch.count == 0);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "test.c"
            executable = pathlib.Path(tmp) / "test"
            path.write_text(harness + implementation + main)
            subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                            str(path), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True)


if __name__ == "__main__":
    unittest.main()
