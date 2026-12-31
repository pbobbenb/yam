"""Host checks for safe server-side IMAP delete moves."""

import pathlib
import subprocess
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


class IMAPRemoteDeleteTest(unittest.TestCase):
    def test_selected_trash_is_used_only_when_enabled_and_valid(self):
        servers = (ROOT / "src/MailServers.c").read_text()
        resolver = servers[servers.index("struct Folder *ResolveIMAPSpecialFolder("):
                           servers.index("/// CreateNewMailServer")]
        source = (ROOT / "src/YAM_MA.c").read_text()
        queue = source[source.index("static BOOL MA_QueueIMAPBatch("):
                       source.index("BOOL MA_QueueIMAPDelete(")]
        header = (ROOT / "src/tcp/imap.h").read_text()
        batch = header[header.index("struct IMAPDeleteItem\n"):
                       header.index("enum IMAPMailboxKind")]
        harness = r'''
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
typedef int BOOL;
typedef void *APTR;
#define TRUE 1
#define FALSE 0
#define SIZE_PATHFILE 512
#define SIZE_NAME 128
#define SIZE_MFILE 64
#define MST_IMAP 3
#define FT_TRASH 2
#define FT_SPAM 3
#define FT_INCOMING 4
#define FT_ARCHIVE 5
#define stricmp strcasecmp
#define TA_MoveIMAPMessagesToTrash 1
#define TT_MoveIMAPMessagesToTrash_Batch 2
#define TAG_DONE 0
#define MSG_CO_IMAP_SYNC_FAILURE 1
#define tr(x) (x)
#define W(...) ((void)0)
#define isGroupFolder(f) ((f)->group)
#define isServerActive(s) ((s)->active)
#define ForEachFolderNode(list, node) for((node) = (list); (node); (node) = (node)->next)
#define ForEachMailNode(list, node) for((node) = (list)->head; (node); (node) = (node)->next)
#define FirstMailNode(list) ((list)->head)
#define IterateList(list, type, node) for((node) = *(list); (node); (node) = (node)->next)
struct Folder {
  int ID, group, imapIconType;
  char imapDelimiter;
  char imapMailbox[SIZE_PATHFILE], imapAccountKey[40], Name[SIZE_NAME];
};
struct FolderNode { struct FolderNode *next; struct Folder *folder; };
struct MailServerNode {
  struct MailServerNode *next;
  int id, type, active, imapUseServerFolders, imapTrashFolderID, imapJunkFolderID, imapArchiveFolderID;
  const char *key, *hostname;
};
struct Mail { struct Folder *Folder; char MailFile[SIZE_MFILE]; };
struct MailNode { struct MailNode *next; struct Mail *mail; };
struct MailList { size_t count; struct MailNode *head; };
static struct { struct FolderNode *folders; void *configSemaphore; } globals, *G = &globals;
static struct { struct MailServerNode *imapServerList; } config, *C = &config;
static struct IMAPDeleteBatch *queued;
static int errors, locks;
static void LockFolderListShared(struct FolderNode *list) { (void)list; locks++; }
static void UnlockFolderList(struct FolderNode *list) { (void)list; locks--; }
static void ObtainSemaphoreShared(void *s) { (void)s; }
static void ReleaseSemaphore(void *s) { (void)s; }
static struct Folder *FindFolderByID(struct FolderNode *list, int id) {
  for(; list; list = list->next)
    if(list->folder->ID == id) return list->folder;
  return NULL;
}
#define strlcpy test_strlcpy
static size_t strlcpy(char *dst, const char *src, size_t size) {
  size_t len = strlen(src), n = len < size - 1 ? len : size - 1;
  memcpy(dst, src, n); dst[n] = 0; return len;
}
static void BuildIMAPFolderNames(const struct MailServerNode *server, const char *mailbox,
                                char *key, size_t size, char *name, size_t nameSize) {
  (void)mailbox; (void)name; (void)nameSize;
  strlcpy(key, server->key, size);
}
static int MA_ReportIMAPMailBusy(struct Mail *mail) { (void)mail; return FALSE; }
static void ER_NewError(int message, const char *name) { (void)message; (void)name; errors++; }
static APTR DoAction(void *obj, int action, int tag, struct IMAPDeleteBatch *batch, int end) {
  (void)obj; (void)action; (void)tag; (void)end; assert(!queued); queued = batch; return batch;
}
'''
        main = r'''
int main(void) {
  struct Folder inbox = { .ID = 1, .imapMailbox = "INBOX", .imapAccountKey = "a" };
  struct Folder detected = { .ID = 2, .imapIconType = FT_TRASH,
                            .imapMailbox = "Trash", .imapAccountKey = "a" };
  struct Folder custom = { .ID = 3, .imapMailbox = "DeletedByYAM", .imapAccountKey = "a" };
  struct Folder other = { .ID = 4, .imapIconType = FT_TRASH,
                         .imapMailbox = "Trash", .imapAccountKey = "b" };
  struct Folder duplicate = { .ID = 5, .imapIconType = FT_TRASH,
                             .imapMailbox = "OtherTrash", .imapAccountKey = "a" };
  struct FolderNode extra = { NULL, &duplicate }, foreign = { NULL, &other },
                    chosen = { &foreign, &custom }, trash = { &chosen, &detected },
                    root = { &trash, &inbox };
  struct MailServerNode server = { .id = 7, .type = MST_IMAP, .active = TRUE,
                                  .key = "a", .hostname = "imap.example",
                                  .imapTrashFolderID = 3 };
  struct Mail mail = { .Folder = &inbox, .MailFile = "abcdefghijkl.001," };
  struct MailNode node = { NULL, &mail };
  struct MailList list = { 1, &node };
  G->folders = &root; C->imapServerList = &server;
  assert(MA_QueueIMAPBatch(&list, NULL));
  assert(queued->trashFolderID == 2 && !strcmp(queued->trashMailbox, "Trash"));
  free(queued); queued = NULL;
  server.imapUseServerFolders = TRUE;
  foreign.next = &extra;
  assert(MA_QueueIMAPBatch(&list, NULL));
  assert(queued->trashFolderID == 3 && !strcmp(queued->trashMailbox, "DeletedByYAM"));
  assert(queued->sourceFolderID == 1 && queued->serverID == 7 && !queued->manualMove);
  free(queued); queued = NULL;
  server.imapTrashFolderID = 4;
  assert(!MA_QueueIMAPBatch(&list, NULL) && !queued);
  server.imapTrashFolderID = 99;
  assert(!MA_QueueIMAPBatch(&list, NULL) && !queued);
  server.imapTrashFolderID = 3;
  custom.group = TRUE;
  assert(!MA_QueueIMAPBatch(&list, NULL) && !queued);
  custom.group = FALSE; custom.imapMailbox[0] = 0;
  assert(!MA_QueueIMAPBatch(&list, NULL) && !queued);
  strcpy(custom.imapMailbox, "DeletedByYAM");
  mail.Folder = &custom;
  assert(!MA_QueueIMAPBatch(&list, NULL) && !queued);
  mail.Folder = &inbox;
  server.imapUseServerFolders = FALSE;
  assert(!MA_QueueIMAPBatch(&list, NULL) && !queued);
  foreign.next = NULL;
  assert(MA_QueueIMAPBatch(&list, NULL) && queued->trashFolderID == 2);
  free(queued); queued = NULL;
  server.imapUseServerFolders = TRUE; server.imapTrashFolderID = 0;
  assert(MA_QueueIMAPBatch(&list, NULL) && queued->trashFolderID == 2);
  free(queued); queued = NULL;
  trash.next = NULL;
  detected.imapIconType = 0;
  assert(!MA_QueueIMAPBatch(&list, NULL) && !queued);
  trash.next = &chosen;
  server.imapTrashFolderID = 99;
  assert(MA_QueueIMAPBatch(&list, &custom));
  assert(queued->trashFolderID == 3 && queued->manualMove);
  free(queued); queued = NULL;
  server.imapJunkFolderID = custom.ID;
  assert(ResolveIMAPSpecialFolder(&server, FT_SPAM) == &custom);
  assert(IsIMAPJunkFolder(&server, &custom));
  assert(FindIMAPMailServer(&custom) == &server);
  assert(ResolveIMAPSpecialFolder(&server, FT_INCOMING) == &inbox);
  server.imapJunkFolderID = other.ID;
  assert(!ResolveIMAPSpecialFolder(&server, FT_SPAM));
  server.imapJunkFolderID = 99;
  assert(!ResolveIMAPSpecialFolder(&server, FT_SPAM));
  server.imapJunkFolderID = 0;
  detected.imapIconType = FT_SPAM;
  assert(ResolveIMAPSpecialFolder(&server, FT_SPAM) == &detected);
  assert(IsIMAPJunkFolder(&server, &detected));
  custom.imapIconType = FT_SPAM;
  assert(!ResolveIMAPSpecialFolder(&server, FT_SPAM));
  custom.imapIconType = 0;
  strcpy(duplicate.imapMailbox, "inbox"); foreign.next = &extra;
  assert(!ResolveIMAPSpecialFolder(&server, FT_INCOMING));
  foreign.next = NULL; strcpy(inbox.imapMailbox, "INBOX-subfolder");
  assert(!ResolveIMAPSpecialFolder(&server, FT_INCOMING));
  server.imapUseServerFolders = FALSE;
  assert(!IsIMAPJunkFolder(&server, &detected));
  server.imapUseServerFolders = TRUE;
  server.imapArchiveFolderID = custom.ID;
  assert(ResolveIMAPSpecialFolder(&server, FT_ARCHIVE) == &custom);
  server.imapArchiveFolderID = other.ID;
  assert(!ResolveIMAPSpecialFolder(&server, FT_ARCHIVE));
  server.imapArchiveFolderID = 99;
  assert(!ResolveIMAPSpecialFolder(&server, FT_ARCHIVE));
  server.imapArchiveFolderID = 0;
  strcpy(custom.imapMailbox, "INBOX/Archive"); custom.imapDelimiter = '/';
  assert(ResolveIMAPSpecialFolder(&server, FT_ARCHIVE) == &custom);
  strcpy(detected.imapMailbox, "Archives");
  assert(!ResolveIMAPSpecialFolder(&server, FT_ARCHIVE));
  detected.group = TRUE;
  assert(ResolveIMAPSpecialFolder(&server, FT_ARCHIVE) == &custom);
  assert(errors == 7 && !locks);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "test.c"
            executable = pathlib.Path(tmp) / "test"
            path.write_text(harness + batch + resolver + queue + main)
            subprocess.run(["cc", "-std=gnu89", "-Wall", "-Wextra", "-Werror",
                            "-Wdeclaration-after-statement", str(path), "-o", str(executable)],
                           check=True)
            subprocess.run([str(executable)], check=True)

    def test_discard_worker_finishes_only_confirmed_moves(self):
        source = (ROOT / "src/tcp/imap.c").read_text()
        helper_start = source.index("static BOOL MoveIMAPDraftToTrash(")
        helper_end = source.index("BOOL DiscardIMAPDraftMail(", helper_start)
        api_start = helper_end
        api_end = source.index("\nint MoveIMAPMessagesToTrash(", api_start)
        implementation = source[helper_start:helper_end] + source[api_start:api_end]
        harness = r'''
#include <assert.h>
#include <stddef.h>
#include <stdio.h>
#include <string.h>
typedef int BOOL;
typedef long IPTR;
#define TRUE 1
#define FALSE 0
#define SIZE_PATHFILE 512
#define FT_DRAFTS 1
#define IMAP_UPLOAD_CONFIRMED 1
#define IMAP_SYNC_BEGIN 1
#define IMAP_SYNC_END 2
#define IMAP_SYNC_PREPARE_DRAFT_DISCARD 3
#define IMAP_SYNC_DRAFT_DISCARD_NO_REMOTE 4
#define IMAP_SYNC_LOCK_DISCARD_TRASH 5
#define IMAP_SYNC_UPLOAD_SELECTED 6
#define IMAP_SYNC_MARK_DRAFT_MOVE 7
#define IMAP_SYNC_FINISH_DRAFT_MOVE 8
struct MailServerNode;
struct Folder { int ID; };
struct Connection;
struct TempFile;
struct IMAPSelection { unsigned long uidValidity, uidNext; };
struct IMAPCapabilityData { BOOL moveSupported, idleSupported; };
struct IMAPUIDMapping { unsigned long uid; char filenameKey[18]; };
struct IMAPUploadRecord { int phase; unsigned long uid, uidValidity; };
struct IMAPStatusFetchBatch { int unused; };
struct IMAPStatusFetchResult;
struct IMAPSyncRequest {
  struct MailServerNode *server;
  struct Folder *lockedFolder;
  const char *mailbox, *discardTrashMailbox;
  int folderID, trashFolderID;
  int kind;
  BOOL sentDraftCleanup;
  char draftSnapshotKey[18];
  char draftDiscardKey[18], delimiter, discardTrashDelimiter;
  unsigned long uid, uidValidity, selectedUidValidity;
  struct TempFile *comparisonFile;
};
IPTR SendIMAPSyncRequest(struct IMAPSyncRequest *, int);
struct Connection *ConnectToIMAPServer(struct MailServerNode *, int *);
BOOL SendIMAPCommand(struct Connection *, int *, const char *, BOOL,
                     BOOL (*)(const char *, void *), void *);
BOOL CollectIMAPCapabilities(const char *, void *);
BOOL ReadSelectionInfo(const char *, void *);
BOOL AppendQuotedString(char **, size_t *, const char *, BOOL);
size_t strlcpy(char *, const char *, size_t);
BOOL FetchIMAPStatusBatch(struct Connection *, int *,
                          struct IMAPUIDMapping *const [], size_t,
                          struct IMAPStatusFetchBatch *);
const struct IMAPStatusFetchResult *FindIMAPStatusFetchResult(
    const struct IMAPStatusFetchBatch *, unsigned long);
BOOL VerifyIMAPDraftCandidate(struct Connection *, int *, unsigned long,
                              const struct IMAPUploadRecord *,
                              const struct IMAPStatusFetchResult *, struct TempFile *);
void DeleteConnection(struct Connection *);
BOOL SyncIMAPFolder(struct MailServerNode *, const char *, char, int);
#define W(...) ((void)0)
'''
        main = r'''
struct MailServerNode { int unused; };
struct Connection { int unused; };
struct TempFile { int unused; };
struct IMAPStatusFetchResult { int unused; };
static struct Connection connection;
static struct TempFile comparison;
static struct IMAPStatusFetchResult status;
static struct Folder source_folder = {1};
static int no_remote, verified, fail_mark, move_success, fail_finish, fail_end, absent;
static int ends, marks, moves, connections, finishes, syncs, selected_validity = 7;
IPTR SendIMAPSyncRequest(struct IMAPSyncRequest *request, int operation) {
  if(operation == IMAP_SYNC_BEGIN) {
    if(request->sentDraftCleanup) request->lockedFolder = &source_folder;
    return TRUE;
  }
  if(operation == IMAP_SYNC_LOCK_DISCARD_TRASH) return TRUE;
  if(operation == IMAP_SYNC_UPLOAD_SELECTED)
    return request->selectedUidValidity == 7;
  if(operation == IMAP_SYNC_PREPARE_DRAFT_DISCARD) {
    if(no_remote) return IMAP_SYNC_DRAFT_DISCARD_NO_REMOTE;
    request->uid = 42; request->uidValidity = 7; request->comparisonFile = &comparison;
    if(request->sentDraftCleanup) {
      request->discardTrashMailbox = "Trash";
      request->trashFolderID = 2;
      request->delimiter = '/';
      request->discardTrashDelimiter = '/';
    }
    return TRUE;
  }
  if(operation == IMAP_SYNC_MARK_DRAFT_MOVE) {
    assert((verified || absent) && request->selectedUidValidity == 7);
    marks++;
    return !fail_mark;
  }
  if(operation == IMAP_SYNC_FINISH_DRAFT_MOVE) {
    assert(absent || (moves && move_success)); finishes++; return !fail_finish;
  }
  assert(operation == IMAP_SYNC_END);
  ends++;
  return !fail_end;
}
struct Connection *ConnectToIMAPServer(struct MailServerNode *server, int *number) {
  (void)server; (void)number; connections++; return &connection;
}
BOOL SendIMAPCommand(struct Connection *conn, int *number, const char *command, BOOL sensitive,
                     BOOL (*callback)(const char *, void *), void *data) {
  (void)conn; (void)number; (void)sensitive; (void)callback;
  if(!strcmp(command, "CAPABILITY")) ((struct IMAPCapabilityData *)data)->moveSupported = TRUE;
  else if(!strncmp(command, "SELECT ", 7)) ((struct IMAPSelection *)data)->uidValidity = selected_validity;
  else if(!strncmp(command, "UID MOVE ", 9)) {
    assert(marks && !fail_mark); moves++; return move_success;
  }
  return TRUE;
}
BOOL CollectIMAPCapabilities(const char *line, void *data) { (void)line; (void)data; return TRUE; }
BOOL ReadSelectionInfo(const char *line, void *data) { (void)line; (void)data; return TRUE; }
BOOL AppendQuotedString(char **cursor, size_t *remaining, const char *text, BOOL flag) {
  int n = snprintf(*cursor, *remaining, "\"%s\"", text);
  (void)flag;
  if(n < 0 || (size_t)n >= *remaining) return FALSE;
  *cursor += n; *remaining -= (size_t)n; return TRUE;
}
size_t strlcpy(char *destination, const char *source, size_t size) {
  size_t len = strlen(source), n = len < size - 1 ? len : size - 1;
  memcpy(destination, source, n); destination[n] = 0; return len;
}
BOOL FetchIMAPStatusBatch(struct Connection *conn, int *number,
                          struct IMAPUIDMapping *const mappings[], size_t count,
                          struct IMAPStatusFetchBatch *batch) {
  (void)conn; (void)number; (void)batch;
  assert(count == 1 && mappings[0]->uid == 42); return TRUE;
}
const struct IMAPStatusFetchResult *FindIMAPStatusFetchResult(
    const struct IMAPStatusFetchBatch *batch, unsigned long uid) {
  (void)batch; assert(uid == 42); return absent ? NULL : &status;
}
BOOL VerifyIMAPDraftCandidate(struct Connection *conn, int *number, unsigned long validity,
                              const struct IMAPUploadRecord *candidate,
                              const struct IMAPStatusFetchResult *result, struct TempFile *expected) {
  (void)conn; (void)number;
  assert(validity == 7 && candidate->uid == 42 && result == &status && expected == &comparison);
  return verified;
}
void DeleteConnection(struct Connection *conn) { assert(conn == &connection); }
BOOL SyncIMAPFolder(struct MailServerNode *server, const char *mailbox, char delimiter, int folderID) {
  (void)server; (void)delimiter; (void)folderID;
  assert(ends && (!strcmp(mailbox, "Drafts") || !strcmp(mailbox, "Trash")));
  syncs++; return TRUE;
}
int main(void) {
  struct MailServerNode server = {0};
  const char *key = "abcdefghijkl.001,";
  no_remote = TRUE;
  assert(DiscardIMAPDraftMail(&server, "Drafts", "Trash", 1, 2, key));
  assert(ends == 1 && !connections && !marks && !moves);
  no_remote = FALSE; verified = FALSE;
  assert(!DiscardIMAPDraftMail(&server, "Drafts", "Trash", 1, 2, key));
  assert(ends == 2 && connections == 1 && !marks && !moves);
  verified = TRUE; fail_mark = TRUE;
  assert(!DiscardIMAPDraftMail(&server, "Drafts", "Trash", 1, 2, key));
  assert(ends == 3 && marks == 1 && !moves);
  fail_mark = FALSE; move_success = FALSE;
  assert(!DiscardIMAPDraftMail(&server, "Drafts", "Trash", 1, 2, key));
  assert(ends == 4 && marks == 2 && moves == 1);
  move_success = TRUE;
  fail_finish = TRUE;
  assert(!DiscardIMAPDraftMail(&server, "Drafts", "Trash", 1, 2, key));
  assert(ends == 5 && marks == 3 && moves == 2 && finishes == 1 && !syncs);
  fail_finish = FALSE; fail_end = TRUE;
  assert(!DiscardIMAPDraftMail(&server, "Drafts", "Trash", 1, 2, key));
  assert(ends == 6 && finishes == 2 && !syncs);
  fail_end = FALSE;
  assert(DiscardIMAPDraftMail(&server, "Drafts", "Trash", 1, 2, key));
  assert(ends == 7 && finishes == 3 && syncs == 2);
  absent = TRUE; verified = FALSE;
  assert(DiscardIMAPDraftMail(&server, "Drafts", "Trash", 1, 2, key));
  assert(ends == 8 && finishes == 4 && moves == 4 && syncs == 4);
  absent = FALSE; verified = TRUE;
  assert(CleanupSentIMAPDraft(&server, "Drafts", key, "mnopqrstuvwx.002,"));
  assert(ends == 9 && finishes == 5 && moves == 5 && syncs == 6);
  selected_validity = 8;
  assert(!CleanupSentIMAPDraft(&server, "Drafts", key, "mnopqrstuvwx.002,"));
  assert(ends == 10 && finishes == 5 && moves == 5 && syncs == 6);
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

    def test_move_requires_capability_matching_uidvalidity_and_server_success(self):
        source = (ROOT / "src/tcp/imap.c").read_text()
        start = source.index("struct IMAPCapabilityData\n")
        end = source.index("static BOOL MoveIMAPDraftToTrash(", start)
        move_start = source.index("int MoveIMAPMessagesToTrash(", start)
        move_end = source.index("struct IMAPFetchData\n", move_start)
        implementation = (source[start:end] +
                          source[move_start:move_end])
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
#define IMAP_SYNC_SAVE_UID_MAP 6
#define IMAP_SYNC_MOVE_END 7
#define SIZE_PATHFILE 512
#define strnicmp strncasecmp
#define W(...) ((void)0)
struct MailServerNode { int unused; };
struct Connection { int unused; };
struct IMAPUIDMapping { unsigned long uid; };
struct IMAPSyncState { unsigned long uidValidity; struct IMAPUIDMapping mapping; };
struct IMAPDeleteItem { unsigned long uid; char mailFile[30]; };
struct IMAPDeleteBatch {
  int serverID, sourceFolderID, trashFolderID;
  BOOL manualMove;
  char sourceDelimiter, destinationDelimiter;
  size_t count;
  char accountKey[40], sourceMailbox[SIZE_PATHFILE], trashMailbox[SIZE_PATHFILE];
  struct IMAPDeleteItem items[1];
};
struct IMAPSyncRequest {
  const struct MailServerNode *server;
  const char *mailbox;
  int folderID, trashFolderID, operation;
  size_t deleteItemIndex;
  unsigned long uid;
  BOOL foundMail;
  struct IMAPDeleteBatch *deleteBatch;
  struct IMAPSyncState state;
};
struct IMAPSelection { unsigned long uidValidity, uidNext; };
struct IMAPStatusFetchBatch { int unused; };
struct IMAPStatusFetchResult { unsigned long uid; unsigned int statusFlags; };
typedef BOOL (*IMAPResponseHandler)(const char *, void *);
static struct Connection connection;
static int commandNumber, moves, completions, ends, reconciliations, syncs, saves, connections, mainThread;
static int activeMove, moveEnds;
static int moveSucceeds = 1, fetchSucceeds = 1, selectedUIDValidity = 7;
static int reconcileSucceeds = 1, syncSucceeds = 1, saveSucceeds = 1, localFound = 1;
static int fetchCommandSucceeds = 1;
static int beginResult = 1;
static const char *capabilityLine = "* CAPABILITY IMAP4rev1 MOVE";
static char lastMove[256];
static struct IMAPStatusFetchResult fetchResult = { 42, 0 };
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
  return fetchCommandSucceeds;
}
static BOOL ReconcileIMAPStatus(struct Connection *conn, int *number,
                                struct IMAPSyncRequest *request,
                                struct IMAPUIDMapping *mapping, unsigned int serverFlags) {
  (void)conn; (void)number; (void)mapping; (void)serverFlags;
  reconciliations++;
  request->foundMail = localFound;
  return reconcileSucceeds;
}
static int SyncIMAPFolder(struct MailServerNode *server, const char *mailbox,
                          char delimiter, int folderID) {
  (void)server; (void)delimiter; (void)folderID;
  assert(activeMove);
  assert(!strcmp(mailbox, syncs % 2 == 0 ? "INBOX" : "Trash"));
  syncs++;
  return syncSucceeds;
}
static struct Connection *ConnectToIMAPServer(struct MailServerNode *server, int *number) {
  (void)server; connections++; commandNumber = *number; return &connection;
}
static BOOL IsMainThread(void) { return mainThread; }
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
    activeMove = request->deleteBatch->manualMove;
    request->state.uidValidity = 7;
    request->state.mapping.uid = 42;
  } else if(operation == IMAP_SYNC_DELETE_COMPLETE) {
    completions++;
  } else if(operation == IMAP_SYNC_END) {
    ends++;
  } else if(operation == IMAP_SYNC_SAVE_UID_MAP) {
    saves++;
    return saveSucceeds;
  } else if(operation == IMAP_SYNC_MOVE_END) {
    assert(activeMove);
    activeMove = 0;
    moveEnds++;
  }
  return TRUE;
}
static void DeleteConnection(struct Connection *conn) { (void)conn; }
'''
        main = r'''
int main(void) {
  struct MailServerNode server = {0};
  struct IMAPDeleteBatch batch = {0};
  struct IMAPDeleteBatch *multi;
  batch.count = 1;
  strcpy(batch.sourceMailbox, "INBOX");
  strcpy(batch.trashMailbox, "Trash");
  batch.items[0].uid = 42;

  mainThread = 1;
  assert(!MoveIMAPMessagesToTrash(&server, &batch));
  assert(!connections && !moves && !ends);
  mainThread = 0;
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

  batch.manualMove = TRUE;
  assert(MoveIMAPMessagesToTrash(&server, &batch));
  assert(moves == 3 && completions == 1 && reconciliations == 1 && saves == 1 && syncs == 2);
  assert(moveEnds == 1 && !activeMove);

  moveSucceeds = 0;
  assert(!MoveIMAPMessagesToTrash(&server, &batch));
  assert(moves == 4 && completions == 1 && syncs == 4);

  moveSucceeds = 1; reconcileSucceeds = 0;
  assert(!MoveIMAPMessagesToTrash(&server, &batch));
  assert(moves == 4 && syncs == 4);

  reconcileSucceeds = 1; saveSucceeds = 0;
  assert(!MoveIMAPMessagesToTrash(&server, &batch));
  assert(moves == 4 && syncs == 4);

  saveSucceeds = 1; syncSucceeds = 0;
  assert(!MoveIMAPMessagesToTrash(&server, &batch));
  assert(moves == 5 && syncs == 6);
  assert(!activeMove);

  syncSucceeds = 1; localFound = 0;
  assert(!MoveIMAPMessagesToTrash(&server, &batch));
  assert(moves == 5 && syncs == 6);

  localFound = 1; fetchCommandSucceeds = 0;
  assert(!MoveIMAPMessagesToTrash(&server, &batch));
  assert(moves == 5 && syncs == 6);

  fetchCommandSucceeds = 1; moveSucceeds = 0;
  multi = calloc(1, sizeof(*multi) + sizeof(multi->items[0]));
  assert(multi != NULL);
  *multi = batch;
  multi->count = 2;
  multi->items[1].uid = 42;
  assert(!MoveIMAPMessagesToTrash(&server, multi));
  assert(moves == 6 && syncs == 8 && !activeMove);
  free(multi);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "test.c"
            executable = pathlib.Path(tmp) / "test"
            path.write_text(harness + implementation + main)
            subprocess.run(
                ["cc", "-std=gnu89", "-Wall", "-Wextra", "-Werror",
                 "-Wdeclaration-after-statement", str(path), "-o", str(executable)],
                check=True,
            )
            subprocess.run([str(executable)], check=True)


if __name__ == "__main__":
    unittest.main()
