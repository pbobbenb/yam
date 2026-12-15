"""Host checks for safe server-side IMAP delete moves."""

import pathlib
import subprocess
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


class IMAPRemoteDeleteTest(unittest.TestCase):
    def test_move_requires_capability_matching_uidvalidity_and_server_success(self):
        source = (ROOT / "src/tcp/imap.c").read_text()
        start = source.index("struct IMAPCapabilityData\n")
        end = source.index("struct IMAPFetchData\n", start)
        implementation = source[start:end]
        harness = r'''
#define _GNU_SOURCE
#include <assert.h>
#include <ctype.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
typedef int BOOL;
typedef long IPTR;
#define TRUE 1
#define FALSE 0
#define IMAP_SYNC_BEGIN 1
#define IMAP_SYNC_DELETE_BEGIN 2
#define IMAP_SYNC_DELETE_COMPLETE 3
#define IMAP_SYNC_END 4
#define IMAP_SYNC_BUSY 5
#define SIZE_PATHFILE 512
#define strnicmp strncasecmp
struct MailServerNode { int unused; };
struct Connection { int unused; };
struct IMAPUIDMapping { unsigned long uid; };
struct IMAPSyncState { unsigned long uidValidity; struct IMAPUIDMapping mapping; };
struct IMAPDeleteItem { unsigned long uid; char mailFile[30]; };
struct IMAPDeleteBatch {
  int serverID, sourceFolderID, trashFolderID;
  size_t count;
  char accountKey[40], sourceMailbox[SIZE_PATHFILE], trashMailbox[SIZE_PATHFILE];
  struct IMAPDeleteItem items[1];
};
struct IMAPSyncRequest {
  const struct MailServerNode *server;
  const char *mailbox;
  int folderID, trashFolderID, operation;
  size_t deleteItemIndex;
  struct IMAPDeleteBatch *deleteBatch;
  struct IMAPSyncState state;
};
struct IMAPSelection { unsigned long uidValidity, uidNext; };
struct IMAPStatusFetchBatch { int unused; };
struct IMAPStatusFetchResult { unsigned long uid; };
typedef BOOL (*IMAPResponseHandler)(const char *, void *);
static struct Connection connection;
static int commandNumber, moves, completions, ends;
static int moveSucceeds = 1, fetchSucceeds = 1, selectedUIDValidity = 7;
static int beginResult = 1;
static const char *capabilityLine = "* CAPABILITY IMAP4rev1 MOVE";
static char lastMove[256];
static struct IMAPStatusFetchResult fetchResult = { 42 };
static struct IMAPUIDMapping *FindIMAPUIDMapping(const struct IMAPSyncState *state,
                                                 unsigned long uid) {
  return state->mapping.uid == uid ? (struct IMAPUIDMapping *)&state->mapping : NULL;
}
static const struct IMAPStatusFetchResult *FindIMAPStatusFetchResult(
    struct IMAPStatusFetchBatch *batch, unsigned long uid) {
  (void)batch;
  return fetchSucceeds && uid == fetchResult.uid ? &fetchResult : NULL;
}
static BOOL FetchIMAPStatusBatch(struct Connection *conn, int *number,
                                 struct IMAPUIDMapping **requested, size_t count,
                                 struct IMAPStatusFetchBatch *batch) {
  (void)conn; (void)number; (void)requested; (void)count; (void)batch;
  return TRUE;
}
static struct Connection *ConnectToIMAPServer(struct MailServerNode *server, int *number) {
  (void)server; commandNumber = *number; return &connection;
}
static BOOL AppendQuotedString(char **cursor, size_t *remaining, const char *value, BOOL utf8) {
  int n;
  (void)utf8;
  n = snprintf(*cursor, *remaining, "\"%s\"", value);
  if(n < 0 || (size_t)n >= *remaining) return FALSE;
  *cursor += n; *remaining -= (size_t)n; return TRUE;
}
static BOOL ReadSelectionInfo(const char *line, void *data) {
  struct IMAPSelection *selection = data;
  (void)line;
  selection->uidValidity = (unsigned long)selectedUIDValidity;
  selection->uidNext = 100;
  return TRUE;
}
static BOOL SendIMAPCommand(struct Connection *conn, int *number, const char *command,
                            BOOL sensitive, IMAPResponseHandler handler, void *data) {
  char line[256];
  int tagNumber = *number;
  (void)conn; (void)sensitive;
  (*number)++;
  if(strncmp(command, "UID MOVE ", 9) == 0) {
    snprintf(lastMove, sizeof(lastMove), "A%03d %s", tagNumber, command);
    moves++;
    return moveSucceeds;
  }
  if(handler != NULL) {
    if(strncmp(command, "CAPABILITY", 10) == 0)
      return handler(capabilityLine, data);
    if(strncmp(command, "SELECT ", 7) == 0) {
      snprintf(line, sizeof(line), "* OK [UIDVALIDITY %d]", selectedUIDValidity);
      return handler(line, data);
    }
  }
  return TRUE;
}
static int SendIMAPSyncRequest(struct IMAPSyncRequest *request, int operation) {
  request->operation = operation;
  if(operation == IMAP_SYNC_DELETE_BEGIN) {
    if(beginResult != TRUE) return beginResult;
    request->state.uidValidity = 7;
    request->state.mapping.uid = 42;
  } else if(operation == IMAP_SYNC_DELETE_COMPLETE) {
    completions++;
  } else if(operation == IMAP_SYNC_END) {
    ends++;
  }
  return TRUE;
}
static void DeleteConnection(struct Connection *conn) { (void)conn; }
'''
        main = r'''
int main(void) {
  struct MailServerNode server = {0};
  struct IMAPDeleteBatch batch = {0};
  batch.count = 1;
  strcpy(batch.sourceMailbox, "INBOX");
  strcpy(batch.trashMailbox, "Trash");
  batch.items[0].uid = 42;

  capabilityLine = "* CAPABILITY IMAP4rev1 UIDPLUS";
  assert(!MoveIMAPMessagesToTrash(&server, &batch));
  assert(moves == 0 && completions == 0 && ends == 1);

  capabilityLine = "* CAPABILITY IMAP4rev1 MOVE";
  selectedUIDValidity = 8;
  assert(!MoveIMAPMessagesToTrash(&server, &batch));
  assert(moves == 0 && completions == 0 && ends == 2);

  selectedUIDValidity = 7;
  moveSucceeds = 0;
  assert(!MoveIMAPMessagesToTrash(&server, &batch));
  assert(moves == 1 && completions == 0 && ends == 3);

  moveSucceeds = 1;
  fetchSucceeds = 0;
  assert(!MoveIMAPMessagesToTrash(&server, &batch));
  assert(moves == 1 && completions == 0 && ends == 4);

  fetchSucceeds = 1;
  assert(MoveIMAPMessagesToTrash(&server, &batch));
  assert(moves == 2 && completions == 1 && ends == 5);
  assert(!strcmp(lastMove, "A003 UID MOVE 42 \"Trash\""));
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "test.c"
            executable = pathlib.Path(tmp) / "test"
            path.write_text(harness + implementation + main)
            subprocess.run(
                ["cc", "-std=c99", "-Wall", "-Wextra", "-Werror", str(path), "-o", str(executable)],
                check=True,
            )
            subprocess.run([str(executable)], check=True)


if __name__ == "__main__":
    unittest.main()
