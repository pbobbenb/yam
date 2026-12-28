"""Host checks for persistent IMAP sent-upload state."""

import pathlib
import subprocess
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


class IMAPUploadQueueTest(unittest.TestCase):
    def test_persistence_identity_corruption_and_interrupted_replacement(self):
        source = (ROOT / "src/tcp/imap.c").read_text()
        code = source[source.index("static BOOL ValidIMAPUploadRecord("):
                      source.index("// Copy an unpacked message")]
        if "enum LocalDraftDiscardResult PrepareLocalDraftDiscard(" in code:
            prepare = code.index("enum LocalDraftDiscardResult PrepareLocalDraftDiscard(")
            save_move = code.index("static BOOL SaveUncertainIMAPDraftMove(", prepare)
            remove_local = code.index("static BOOL RemoveSentLocalDraft(", save_move)
            finish = code.index("static BOOL FinishIMAPDraftMove(", remove_local)
            code = code[:prepare] + code[save_move:remove_local] + code[finish:]
        harness = r'''
#include <assert.h>
#include <ctype.h>
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
typedef int BOOL;
#define TRUE 1
#define FALSE 0
#define DOSFALSE 0
#define SIZE_HOST 80
#define SIZE_USERID 60
#define SIZE_NAME 128
#define SIZE_PATHFILE 256
#define IMAP_UPLOAD_FILE ".imap-upload"
#define IMAP_UPLOAD_BACKUP ".imap-upload.bak"
#define IMAP_UPLOAD_TEMP ".imap-upload.tmp"
#define IMAP_DRAFT_UPLOAD_FILE ".imap-draft-upload"
#define IMAP_DRAFT_UPLOAD_BACKUP ".imap-draft-upload.bak"
#define IMAP_DRAFT_UPLOAD_TEMP ".imap-draft-upload.tmp"
#define IMAP_DRAFT_SNAPSHOT_PREFIX ".imd-"
#define IMAP_DRAFT_SNAPSHOT_TEMP ".imd.tmp"
#define IMAP_DRAFT_SNAPSHOT_MARKER ".imd-present"
#define IMAP_DRAFT_SNAPSHOT_INTENT ".imd-pending"
#define W(...) ((void)0)
enum IMAPUploadPhase { IMAP_UPLOAD_PENDING, IMAP_UPLOAD_UNCERTAIN, IMAP_UPLOAD_CONFIRMED, IMAP_UPLOAD_CANCELLED, IMAP_UPLOAD_MOVE_UNCERTAIN };
enum IMAPDraftCancellationResult {
  IMAP_DRAFT_CANCEL_ERROR, IMAP_DRAFT_CANCEL_NOT_FOUND,
  IMAP_DRAFT_CANCEL_NO_KNOWN_REMOTE, IMAP_DRAFT_CANCEL_REMOTE_REMAINS
};
enum IMAPDraftDiscardStatus {
  IMAP_DRAFT_DISCARD_BLOCKED, IMAP_DRAFT_DISCARD_NOT_FOUND,
  IMAP_DRAFT_DISCARD_NO_REMOTE, IMAP_DRAFT_DISCARD_CANDIDATE
};
enum IMAPUploadQueueKind { IMAP_UPLOAD_QUEUE_SENT, IMAP_UPLOAD_QUEUE_DRAFT };
enum IMAPDraftUploadReadiness {
  IMAP_DRAFT_UPLOAD_INVALID, IMAP_DRAFT_UPLOAD_READY, IMAP_DRAFT_UPLOAD_WAIT_PREDECESSOR,
  IMAP_DRAFT_UPLOAD_UNCERTAIN, IMAP_DRAFT_UPLOAD_UNRESOLVED_PREDECESSOR,
  IMAP_DRAFT_UPLOAD_UIDVALIDITY_CHANGED, IMAP_DRAFT_UPLOAD_ALREADY_CONFIRMED
};
struct IMAPUploadRecord {
  struct IMAPUploadRecord *next;
  char filenameKey[18];
  enum IMAPUploadPhase phase;
  unsigned long uidValidity, uid;
  char draftKey[18];
  unsigned long revision, previousRevision, previousUidValidity, previousUid;
};
struct IMAPUploadQueue {
  enum IMAPUploadQueueKind kind;
  unsigned int serverID;
  char hostname[SIZE_HOST], username[SIZE_USERID], mailbox[SIZE_PATHFILE];
  struct IMAPUploadRecord *records;
};
struct Folder {
  const char *Fullpath;
  char imapAccountKey[80], imapMailbox[SIZE_PATHFILE];
  BOOL imapEditing;
};
struct MailServerNode { int id; char hostname[SIZE_HOST], username[SIZE_USERID]; };
struct IMAPUIDMapping { struct IMAPUIDMapping *next; unsigned long uid; char filenameKey[18]; };
struct IMAPSyncState {
  struct IMAPUIDMapping *uidMappings; unsigned long uidValidity;
  BOOL uidMapAvailable, uidMapDirty;
};
struct IMAPSyncRequest {
  struct Folder *lockedFolder; const struct MailServerNode *server; struct IMAPSyncState state;
  BOOL sentDraftCleanup; char draftSnapshotKey[18];
};
static BOOL RemoveSentLocalDraft(const struct Folder *, const struct MailServerNode *,
                                 const struct IMAPUploadQueue *, const struct IMAPUploadRecord *record,
                                 struct IMAPSyncRequest *request) {
  if(request != NULL && request->sentDraftCleanup)
    assert(record->phase == IMAP_UPLOAD_CANCELLED);
  return TRUE;
}
static int fail_install, fail_restore, fail_snapshot_rename, folder_syncing, not_main_thread, fail_marker_check, fail_intent_delete, fail_backup_delete, fail_snapshot_delete;
static int snapshot_deletes, fail_snapshot_delete_after;
BOOL GetIMAPDraftSnapshotPath(const struct Folder *folder, const struct MailServerNode *server,
                              const struct IMAPUploadQueue *queue, const char *snapshotKey,
                              char *path, size_t pathSize);
BOOL IsIMAPDraftSnapshotName(const char *filename);
static BOOL IsMainThread(void) { return !not_main_thread; }
static BOOL IsIMAPFolderSyncing(const struct Folder *folder) {
  assert(folder); return folder_syncing;
}
static unsigned long unique_id = 100;
static unsigned long GetUniqueID(void) { return ++unique_id; }
static size_t strlcpy(char *dst, const char *src, size_t size) {
  size_t len = strlen(src), n = len < size - 1 ? len : size - 1;
  memcpy(dst, src, n); dst[n] = 0; return len;
}
static char *AddPath(char *out, const char *dir, const char *name, size_t size) {
  int length = snprintf(out, size, "%s/%s", dir, name);
  return length < 0 || (size_t)length >= size ? NULL : out;
}
static BOOL FileExists(const char *path) {
  FILE *fh = fopen(path, "rb"); if (fh) { fclose(fh); return TRUE; } return FALSE;
}
static BOOL IMAPLocalFileExists(const char *path, BOOL *exists) {
  struct stat st;
  if (fail_marker_check) return FALSE;
  if (stat(path, &st) == 0) { *exists = TRUE; return TRUE; }
  if (errno == ENOENT) { *exists = FALSE; return TRUE; }
  return FALSE;
}
static int Rename(const char *old, const char *new) {
  if (fail_snapshot_rename && strstr(old, ".imd.tmp")) return FALSE;
  if (fail_install && (strstr(old, ".imap-upload.tmp") ||
                       strstr(old, ".imap-draft-upload.tmp"))) return FALSE;
  if (fail_restore && strstr(old, ".imap-draft-upload.bak")) return FALSE;
  return rename(old, new) == 0;
}
static int DeleteFile(const char *path) {
  if (fail_intent_delete && strstr(path, ".imd-pending")) return FALSE;
  if (fail_backup_delete && strstr(path, ".imap-draft-upload.bak")) return FALSE;
  if (fail_snapshot_delete && strstr(path, ".imd-")) return FALSE;
  if (strstr(path, ".imd-") && ++snapshot_deletes == fail_snapshot_delete_after) return FALSE;
  return remove(path) == 0;
}
static void BuildIMAPFolderNames(const struct MailServerNode *server, const char *mailbox,
                                 char *key, size_t keySize, char *name, size_t nameSize) {
  (void)mailbox; (void)name; (void)nameSize;
  snprintf(key, keySize, "%d:%s:%s", server->id, server->hostname, server->username);
}
'''
        main = r'''
int main(void) {
  const char *one = "abcdefghijkl.001,", *two = "mnopqrstuvwx.002,";
  const char *three = "ABCDEFGHIJKL.003,", *four = "MNOPQRSTUVWX.004,";
  struct Folder folder = {".", "17:imap.example:alice", "Sent/\"Work\"", FALSE};
  struct MailServerNode server = {17, "imap.example", "alice"};
  struct IMAPUploadQueue queue, loaded, drafts;
  struct IMAPUploadRecord *record;
  struct IMAPUIDMapping first = {0}, second = {0};
  struct IMAPSyncRequest request = {0};
  int count, saw_one, saw_two, saw_three, saw_four;
  BOOL hasData;
  unsigned long previousUid;
  FILE *fh;

  assert(HasIMAPDraftUploadData(&folder, &hasData) && !hasData);
  fail_marker_check = 1;
  assert(!HasIMAPDraftUploadData(&folder, &hasData));
  fail_marker_check = 0;

  {
    const char *firstKey = "0123456789ab.001,", *secondKey = "0123456789ab.002,";
    const char *otherKey = "abcdef012345.003,";
    struct Folder cleanupFolder = {"cleanup", "17:imap.example:alice", "Drafts", FALSE};
    struct IMAPUploadQueue initial, reloaded;
    struct IMAPUploadRecord *item, *firstRecord = NULL;

    assert(!mkdir("cleanup", 0700));
    assert(LoadIMAPDraftUploadQueue(&cleanupFolder, &server, "Drafts", &initial));
    assert(SetIMAPDraftUploadRecord(&initial, firstKey, two, 1, 0, 0, 0,
                                    IMAP_UPLOAD_CONFIRMED, 7, 42));
    assert(SetIMAPDraftUploadRecord(&initial, secondKey, two, 2, 1, 0, 0,
                                    IMAP_UPLOAD_CANCELLED, 0, 0));
    assert(SetIMAPDraftUploadRecord(&initial, otherKey, one, 1, 0, 0, 0,
                                    IMAP_UPLOAD_UNCERTAIN, 0, 0));
    assert(SaveIMAPUploadQueue(&cleanupFolder, &server, &initial));
    fh = fopen("cleanup/.imd-present", "wb"); assert(fh); fclose(fh);
    fh = fopen("cleanup/.imd-0123456789ab.001,", "wb"); assert(fh); fclose(fh);
    fh = fopen("cleanup/.imd-0123456789ab.002,", "wb"); assert(fh); fclose(fh);
    fh = fopen("cleanup/.imd-abcdef012345.003,", "wb"); assert(fh); fclose(fh);
    assert(CleanAllCancelledIMAPDraftSnapshots(&cleanupFolder, &initial));
    assert(FileExists("cleanup/.imd-0123456789ab.001,") &&
           FileExists("cleanup/.imd-0123456789ab.002,"));
    for(item = initial.records; item; item = item->next)
      if(!strcmp(item->filenameKey, firstKey)) firstRecord = item;
    assert(firstRecord);
    firstRecord->phase = IMAP_UPLOAD_UNCERTAIN;
    firstRecord->uidValidity = firstRecord->uid = 0;
    assert(CleanAllCancelledIMAPDraftSnapshots(&cleanupFolder, &initial));
    assert(FileExists("cleanup/.imd-0123456789ab.001,") &&
           FileExists("cleanup/.imd-0123456789ab.002,"));
    firstRecord->phase = IMAP_UPLOAD_CONFIRMED;
    firstRecord->uidValidity = 7; firstRecord->uid = 42;
    assert(firstRecord && SaveUncertainIMAPDraftMove(&cleanupFolder, &server, &initial, firstRecord, NULL));
    assert(CleanAllCancelledIMAPDraftSnapshots(&cleanupFolder, &initial));
    assert(FileExists("cleanup/.imd-0123456789ab.001,") &&
           FileExists("cleanup/.imd-0123456789ab.002,"));
    fail_backup_delete = 1;
    assert(FinishIMAPDraftMove(&cleanupFolder, &server, &initial, firstRecord, NULL));
    assert(FileExists("cleanup/.imd-0123456789ab.001,") &&
           FileExists("cleanup/.imd-0123456789ab.002,"));
    fail_backup_delete = 0; fail_snapshot_delete = 1;
    assert(!CleanAllCancelledIMAPDraftSnapshots(&cleanupFolder, &initial));
    assert(FileExists("cleanup/.imd-0123456789ab.001,") &&
           FileExists("cleanup/.imd-0123456789ab.002,"));
    fail_snapshot_delete = 0; snapshot_deletes = 0; fail_snapshot_delete_after = 2;
    assert(!CleanAllCancelledIMAPDraftSnapshots(&cleanupFolder, &initial));
    assert(FileExists("cleanup/.imd-0123456789ab.001,") !=
           FileExists("cleanup/.imd-0123456789ab.002,"));
    fail_snapshot_delete_after = 0;
    assert(CleanAllCancelledIMAPDraftSnapshots(&cleanupFolder, &initial));
    assert(!FileExists("cleanup/.imd-0123456789ab.001,") &&
           !FileExists("cleanup/.imd-0123456789ab.002,") &&
           FileExists("cleanup/.imd-abcdef012345.003,"));
    assert(!FileExists("cleanup/.imap-draft-upload.bak"));
    FreeIMAPUploadQueue(&initial);
    assert(LoadIMAPDraftUploadQueue(&cleanupFolder, &server, "Drafts", &reloaded));
    assert(CleanAllCancelledIMAPDraftSnapshots(&cleanupFolder, &reloaded));
    for(item = reloaded.records; item; item = item->next)
      if(!strcmp(item->draftKey, two)) assert(item->phase == IMAP_UPLOAD_CANCELLED);
    fh = fopen("cleanup/.imd-0123456789ab.002,", "wb"); assert(fh); fclose(fh);
    assert(PruneCancelledIMAPDraftRecords(&cleanupFolder, &server, &reloaded));
    count = 0;
    for(item = reloaded.records; item; item = item->next) count++;
    assert(count == 3);
    assert(!remove("cleanup/.imd-0123456789ab.002,"));
    assert(PruneCancelledIMAPDraftRecords(&cleanupFolder, &server, &reloaded));
    assert(reloaded.records && !reloaded.records->next &&
           !strcmp(reloaded.records->filenameKey, otherKey));
    reloaded.records->phase = IMAP_UPLOAD_CANCELLED;
    assert(!remove("cleanup/.imd-abcdef012345.003,"));
    assert(PruneCancelledIMAPDraftRecords(&cleanupFolder, &server, &reloaded));
    assert(!reloaded.records);
    FreeIMAPUploadQueue(&reloaded);
    assert(LoadIMAPDraftUploadQueue(&cleanupFolder, &server, "Drafts", &reloaded));
    assert(!reloaded.records);
    FreeIMAPUploadQueue(&reloaded);
  }

  {
    struct Folder immediate = {"cleanup-immediate", "17:imap.example:alice", "Drafts", FALSE};
    struct IMAPUploadQueue initial, reloaded;
    FILE *source = tmpfile();
    char firstKey[18], nextKey[18], firstPath[SIZE_PATHFILE], nextPath[SIZE_PATHFILE];
    struct IMAPUploadRecord *item, *firstRecord = NULL;

    assert(source && !mkdir("cleanup-immediate", 0700));
    assert(fputs("saved draft", source) >= 0 && fflush(source) == 0);
    assert(QueueIMAPDraftSnapshot(&immediate, &server, "Drafts", two, 0, 0, source, firstKey));
    assert(LoadIMAPDraftUploadQueue(&immediate, &server, "Drafts", &initial));
    assert(GetIMAPDraftSnapshotPath(&immediate, &server, &initial, firstKey, firstPath, sizeof(firstPath)));
    assert(SetIMAPDraftUploadRecord(&initial, firstKey, two, 1, 0, 0, 0,
                                    IMAP_UPLOAD_CONFIRMED, 7, 42));
    assert(SaveIMAPUploadQueue(&immediate, &server, &initial));
    assert(SaveUncertainIMAPDraftMove(&immediate, &server, &initial, initial.records, NULL));
    assert(FileExists(firstPath));
    assert(FinishIMAPDraftMove(&immediate, &server, &initial, initial.records, NULL));
    assert(!FileExists(firstPath));
    FreeIMAPUploadQueue(&initial);

    assert(QueueIMAPDraftSnapshot(&immediate, &server, "Drafts", two, 0, 0, source, nextKey));
    assert(LoadIMAPDraftUploadQueue(&immediate, &server, "Drafts", &reloaded));
    assert(GetIMAPDraftSnapshotPath(&immediate, &server, &reloaded, nextKey, nextPath, sizeof(nextPath)));
    for(item = reloaded.records; item; item = item->next)
      if(!strcmp(item->filenameKey, firstKey)) firstRecord = item;
    assert(firstRecord && firstRecord->phase == IMAP_UPLOAD_CANCELLED);
    assert(GetIMAPDraftUploadReadiness(&reloaded, nextKey, 7, &previousUid) == IMAP_DRAFT_UPLOAD_READY);
    FreeIMAPUploadQueue(&reloaded);
    assert(CancelPendingIMAPDraftUploads(&immediate, &server, "Drafts", two) ==
           IMAP_DRAFT_CANCEL_NO_KNOWN_REMOTE);
    assert(!FileExists(nextPath));
    fclose(source);
  }

  {
    struct IMAPUploadQueue selection = {0};
    struct IMAPUploadRecord *first, *second;
    const struct IMAPUploadRecord *candidate = NULL, *latest = NULL;

    selection.kind = IMAP_UPLOAD_QUEUE_DRAFT;
    assert(InspectIMAPDraftDiscard(&selection, two, &candidate, &latest) == IMAP_DRAFT_DISCARD_NOT_FOUND);
    assert(candidate == NULL && latest == NULL);
    assert(SetIMAPDraftUploadRecord(&selection, one, two, 1, 0, 0, 0,
                                    IMAP_UPLOAD_PENDING, 0, 0));
    first = selection.records;
    assert(InspectIMAPDraftDiscard(&selection, two, &candidate, &latest) == IMAP_DRAFT_DISCARD_BLOCKED);
    first->phase = IMAP_UPLOAD_CANCELLED;
    assert(InspectIMAPDraftDiscard(&selection, two, &candidate, &latest) == IMAP_DRAFT_DISCARD_NO_REMOTE);
    assert(candidate == NULL && latest == first);
    first->phase = IMAP_UPLOAD_CONFIRMED;
    assert(InspectIMAPDraftDiscard(&selection, two, &candidate, &latest) == IMAP_DRAFT_DISCARD_BLOCKED);
    first->uidValidity = 7; first->uid = 42;
    assert(InspectIMAPDraftDiscard(&selection, two, &candidate, &latest) == IMAP_DRAFT_DISCARD_CANDIDATE);
    assert(candidate == first && latest == first);
    assert(SetIMAPDraftUploadRecord(&selection, three, two, 2, 1, 0, 0,
                                    IMAP_UPLOAD_UNCERTAIN, 0, 0));
    second = selection.records;
    assert(InspectIMAPDraftDiscard(&selection, two, &candidate, &latest) == IMAP_DRAFT_DISCARD_BLOCKED);
    assert(candidate == NULL && latest == NULL);
    second->phase = IMAP_UPLOAD_CANCELLED;
    assert(InspectIMAPDraftDiscard(&selection, two, &candidate, &latest) == IMAP_DRAFT_DISCARD_CANDIDATE);
    assert(candidate == first && latest == second);
    second->phase = IMAP_UPLOAD_CONFIRMED; second->uidValidity = 7; second->uid = 43;
    assert(InspectIMAPDraftDiscard(&selection, two, &candidate, &latest) == IMAP_DRAFT_DISCARD_CANDIDATE);
    assert(candidate == first && latest == second);
    first->phase = IMAP_UPLOAD_CANCELLED; first->uidValidity = first->uid = 0;
    assert(InspectIMAPDraftDiscard(&selection, two, &candidate, &latest) == IMAP_DRAFT_DISCARD_CANDIDATE);
    assert(candidate == second && latest == second);
    first->phase = IMAP_UPLOAD_CONFIRMED; first->uidValidity = 7; first->uid = 42;
    second->phase = IMAP_UPLOAD_CANCELLED; second->uidValidity = second->uid = 0;
    second->revision = 3; second->previousRevision = 2;
    assert(InspectIMAPDraftDiscard(&selection, two, &candidate, &latest) == IMAP_DRAFT_DISCARD_BLOCKED);
    second->previousRevision = 0;
    assert(InspectIMAPDraftDiscard(&selection, two, &candidate, &latest) == IMAP_DRAFT_DISCARD_BLOCKED);
    second->previousRevision = 1;
    assert(SetIMAPDraftUploadRecord(&selection, four, two, 2, 1, 0, 0,
                                    IMAP_UPLOAD_CANCELLED, 0, 0));
    assert(InspectIMAPDraftDiscard(&selection, two, &candidate, &latest) == IMAP_DRAFT_DISCARD_BLOCKED);
    second->previousRevision = 2;
    assert(InspectIMAPDraftDiscard(&selection, two, &candidate, &latest) == IMAP_DRAFT_DISCARD_CANDIDATE);
    assert(RemoveIMAPUploadRecord(&selection, four) == FALSE);
    second->previousRevision = 1;
    assert(RemoveIMAPUploadRecord(&selection, four));
    second->previousRevision = 0; second->previousUidValidity = 7; second->previousUid = 99;
    assert(InspectIMAPDraftDiscard(&selection, two, &candidate, &latest) == IMAP_DRAFT_DISCARD_BLOCKED);
    assert(InspectIMAPDraftDiscard(&selection, two, NULL, &latest) == IMAP_DRAFT_DISCARD_BLOCKED);
    assert(InspectIMAPDraftDiscard(&selection, two, &candidate, NULL) == IMAP_DRAFT_DISCARD_BLOCKED);
    assert(InspectIMAPDraftDiscard(&selection, two, &candidate, &candidate) == IMAP_DRAFT_DISCARD_BLOCKED);
    FreeIMAPUploadQueue(&selection);
  }

  {
    struct Folder moveFolder = {"movesuccess", "17:imap.example:alice", "Drafts", FALSE};
    struct IMAPUploadQueue initial, reloaded;
    assert(!mkdir("movesuccess", 0700));
    assert(LoadIMAPDraftUploadQueue(&moveFolder, &server, "Drafts", &initial));
    assert(SetIMAPDraftUploadRecord(&initial, one, two, 1, 0, 0, 0,
                                    IMAP_UPLOAD_CONFIRMED, 7, 42));
    assert(SaveIMAPUploadQueue(&moveFolder, &server, &initial));
    assert(HasIMAPDraftUploadData(&moveFolder, &hasData) && hasData);
    fh = fopen("movesuccess/.imd-present", "wb"); assert(fh); fclose(fh);
    assert(SaveUncertainIMAPDraftMove(&moveFolder, &server, &initial, initial.records, NULL));
    assert(!FileExists("movesuccess/.imap-draft-upload.bak"));
    FreeIMAPUploadQueue(&initial);
    assert(LoadIMAPDraftUploadQueue(&moveFolder, &server, "Drafts", &reloaded));
    assert(reloaded.records && reloaded.records->phase == IMAP_UPLOAD_MOVE_UNCERTAIN &&
           reloaded.records->uidValidity == 7 && reloaded.records->uid == 42);
    fail_install = 1;
    assert(!FinishIMAPDraftMove(&moveFolder, &server, &reloaded, reloaded.records, NULL));
    assert(reloaded.records->phase == IMAP_UPLOAD_MOVE_UNCERTAIN && reloaded.records->uid == 42);
    fail_install = 0;
    assert(FinishIMAPDraftMove(&moveFolder, &server, &reloaded, reloaded.records, NULL));
    FreeIMAPUploadQueue(&reloaded);
    assert(LoadIMAPDraftUploadQueue(&moveFolder, &server, "Drafts", &reloaded));
    assert(reloaded.records && reloaded.records->phase == IMAP_UPLOAD_CANCELLED &&
           reloaded.records->uid == 0 && reloaded.records->uidValidity == 0);
    FreeIMAPUploadQueue(&reloaded);
    assert(DeleteFile("movesuccess/.imap-draft-upload.bak"));
    assert(Rename("movesuccess/.imap-draft-upload", "movesuccess/saved-journal"));
    assert(!LoadIMAPDraftUploadQueue(&moveFolder, &server, "Drafts", &reloaded));
    assert(Rename("movesuccess/saved-journal", "movesuccess/.imap-draft-upload"));
  }

  {
    struct Folder sentFolder = {"sentmove", "17:imap.example:alice", "Drafts", FALSE};
    struct IMAPUploadQueue initial;
    struct IMAPSyncRequest request;
    const struct IMAPUploadRecord *candidate, *latest;
    struct IMAPUploadRecord *target;
    struct IMAPUploadRecord *record;
    FILE *marker;

    assert(!mkdir("sentmove", 0700));
    assert(LoadIMAPDraftUploadQueue(&sentFolder, &server, "Drafts", &initial));
    assert(SetIMAPDraftUploadRecord(&initial, one, two, 1, 0, 0, 0,
                                    IMAP_UPLOAD_CONFIRMED, 7, 42));
    assert(SetIMAPDraftUploadRecord(&initial, three, two, 2, 1, 0, 0,
                                    IMAP_UPLOAD_CONFIRMED, 7, 43));
    assert(SetIMAPDraftUploadRecord(&initial, four, two, 3, 2, 0, 0,
                                    IMAP_UPLOAD_PENDING, 0, 0));
    marker = fopen("sentmove/.imd-present", "wb"); assert(marker); fclose(marker);
    assert(InspectIMAPDraftDiscard(&initial, two, &candidate, &latest) ==
           IMAP_DRAFT_DISCARD_BLOCKED);
    for(target = NULL, record = initial.records; record != NULL; record = record->next)
      if(!strcmp(record->filenameKey, one))
        target = record;
    assert(target && candidate == NULL && latest == NULL);
    memset(&request, 0, sizeof(request));
    request.sentDraftCleanup = TRUE;
    strcpy(request.draftSnapshotKey, one);
    assert(SaveUncertainIMAPDraftMove(&sentFolder, &server, &initial,
                                     target, &request));
    assert(target->phase == IMAP_UPLOAD_MOVE_UNCERTAIN);
    assert(FinishIMAPDraftMove(&sentFolder, &server, &initial, target, &request));
    assert(target->phase == IMAP_UPLOAD_CANCELLED && initial.records != target &&
           initial.records->phase == IMAP_UPLOAD_PENDING);
    FreeIMAPUploadQueue(&initial);
  }

  {
    struct Folder moveFolder = {"movestore", "17:imap.example:alice", "Drafts", FALSE};
    struct IMAPUploadQueue initial, reloaded;
    const struct IMAPUploadRecord *candidate, *latest;
    FILE *source = tmpfile();
    char snapshotKey[18];

    assert(source && !mkdir("movestore", 0700));
    assert(LoadIMAPDraftUploadQueue(&moveFolder, &server, "Drafts", &initial));
    assert(SetIMAPDraftUploadRecord(&initial, one, two, 1, 0, 0, 0,
                                    IMAP_UPLOAD_CONFIRMED, 7, 42));
    assert(SaveIMAPUploadQueue(&moveFolder, &server, &initial));
    assert(!SaveUncertainIMAPDraftMove(&moveFolder, &server, &initial, initial.records, NULL));
    assert(initial.records->phase == IMAP_UPLOAD_CONFIRMED);
    fh = fopen("movestore/.imd-present", "wb"); assert(fh); fclose(fh);
    fail_install = 1;
    assert(!SaveUncertainIMAPDraftMove(&moveFolder, &server, &initial, initial.records, NULL));
    fail_install = 0;
    FreeIMAPUploadQueue(&initial);
    assert(LoadIMAPDraftUploadQueue(&moveFolder, &server, "Drafts", &reloaded));
    assert(reloaded.records && reloaded.records->phase == IMAP_UPLOAD_CONFIRMED);
    fail_backup_delete = 1;
    assert(!SaveUncertainIMAPDraftMove(&moveFolder, &server, &reloaded, reloaded.records, NULL));
    fail_backup_delete = 0;
    FreeIMAPUploadQueue(&reloaded);
    assert(LoadIMAPDraftUploadQueue(&moveFolder, &server, "Drafts", &reloaded));
    assert(reloaded.records && reloaded.records->phase == IMAP_UPLOAD_MOVE_UNCERTAIN &&
           reloaded.records->uidValidity == 7 && reloaded.records->uid == 42);
    assert(InspectIMAPDraftDiscard(&reloaded, two, &candidate, &latest) ==
           IMAP_DRAFT_DISCARD_BLOCKED);
    assert(!RemoveIMAPUploadRecord(&reloaded, one));
    assert(!SetIMAPDraftUploadRecord(&reloaded, one, two, 1, 0, 0, 0,
                                     IMAP_UPLOAD_CONFIRMED, 7, 42));
    assert(GetIMAPDraftUploadReadiness(&reloaded, one, 7, &previousUid) ==
           IMAP_DRAFT_UPLOAD_INVALID);
    assert(SetIMAPDraftUploadRecord(&reloaded, three, two, 2, 1, 0, 0,
                                    IMAP_UPLOAD_PENDING, 0, 0));
    assert(GetIMAPDraftUploadReadiness(&reloaded, three, 7, &previousUid) ==
           IMAP_DRAFT_UPLOAD_INVALID);
    FreeIMAPUploadQueue(&reloaded);
    assert(!QueueIMAPDraftSnapshot(&moveFolder, &server, "Drafts", two, 0, 0, source, snapshotKey));
    assert(CancelPendingIMAPDraftUploads(&moveFolder, &server, "Drafts", two) ==
           IMAP_DRAFT_CANCEL_REMOTE_REMAINS);
    fclose(source);
  }

  {
    struct Folder cancelled = {"cancelstore", "17:imap.example:alice", "Drafts", FALSE};
    struct IMAPUploadQueue initial, reloaded;
    struct IMAPUploadRecord *item;
    FILE *source = tmpfile();
    char snapshotKey[18];
    int pending = 0, uncertain = 0, confirmed = 0, cancelledCount = 0;

    assert(source && !mkdir("cancelstore", 0700));
    assert(LoadIMAPDraftUploadQueue(&cancelled, &server, "Drafts", &initial));
    assert(SetIMAPDraftUploadRecord(&initial, one, two, 1, 0, 0, 0, IMAP_UPLOAD_PENDING, 0, 0));
    assert(SetIMAPDraftUploadRecord(&initial, three, two, 2, 1, 0, 0, IMAP_UPLOAD_UNCERTAIN, 0, 0));
    assert(SetIMAPDraftUploadRecord(&initial, four, one, 1, 0, 0, 0, IMAP_UPLOAD_CONFIRMED, 7, 42));
    assert(SaveIMAPUploadQueue(&cancelled, &server, &initial));
    FreeIMAPUploadQueue(&initial);
    fh = fopen("cancelstore/.imd-present", "wb"); assert(fh); fclose(fh);

    folder_syncing = 1;
    assert(!CancelPendingIMAPDraftUploads(&cancelled, &server, "Drafts", two));
    folder_syncing = 0; not_main_thread = 1;
    assert(!CancelPendingIMAPDraftUploads(&cancelled, &server, "Drafts", two));
    not_main_thread = 0; fail_install = 1;
    assert(!CancelPendingIMAPDraftUploads(&cancelled, &server, "Drafts", two));
    fail_install = 0;
    assert(LoadIMAPDraftUploadQueue(&cancelled, &server, "Drafts", &reloaded));
    for(item = reloaded.records; item; item = item->next)
      if(item->phase == IMAP_UPLOAD_PENDING) pending++;
    assert(pending == 1);
    FreeIMAPUploadQueue(&reloaded);

    fail_backup_delete = 1;
    assert(!CancelPendingIMAPDraftUploads(&cancelled, &server, "Drafts", two));
    fail_backup_delete = 0;
    assert(CancelPendingIMAPDraftUploads(&cancelled, &server, "Drafts", two) ==
           IMAP_DRAFT_CANCEL_REMOTE_REMAINS);
    assert(!FileExists("cancelstore/.imap-draft-upload.bak"));
    assert(CancelPendingIMAPDraftUploads(&cancelled, &server, "Drafts", two) ==
           IMAP_DRAFT_CANCEL_REMOTE_REMAINS);
    assert(CancelPendingIMAPDraftUploads(&cancelled, &server, "Drafts", one) ==
           IMAP_DRAFT_CANCEL_REMOTE_REMAINS);
    assert(CancelPendingIMAPDraftUploads(&cancelled, &server, "Drafts", three) ==
           IMAP_DRAFT_CANCEL_NOT_FOUND);
    assert(LoadIMAPDraftUploadQueue(&cancelled, &server, "Drafts", &reloaded));
    for(item = reloaded.records; item; item = item->next) {
      if(item->phase == IMAP_UPLOAD_CANCELLED) cancelledCount++;
      if(item->phase == IMAP_UPLOAD_UNCERTAIN) uncertain++;
      if(item->phase == IMAP_UPLOAD_CONFIRMED) confirmed++;
    }
    assert(cancelledCount == 1 && uncertain == 1 && confirmed == 1);
    assert(!SetIMAPDraftUploadRecord(&reloaded, one, two, 1, 0, 0, 0, IMAP_UPLOAD_PENDING, 0, 0));
    assert(GetIMAPDraftUploadReadiness(&reloaded, one, 7, &previousUid) == IMAP_DRAFT_UPLOAD_INVALID);
    FreeIMAPUploadQueue(&reloaded);
    assert(Rename("cancelstore/.imap-draft-upload", "cancelstore/saved-journal"));
    assert(!LoadIMAPDraftUploadQueue(&cancelled, &server, "Drafts", &reloaded));
    assert(Rename("cancelstore/saved-journal", "cancelstore/.imap-draft-upload"));
    assert(!QueueIMAPDraftSnapshot(&cancelled, &server, "Drafts", two, 0, 0, source, snapshotKey));
    fclose(source);
  }

  {
    struct Folder pendingFolder = {"pendingstore", "17:imap.example:alice", "Drafts", FALSE};
    struct IMAPUploadQueue initial, reloaded;
    assert(!mkdir("pendingstore", 0700));
    assert(LoadIMAPDraftUploadQueue(&pendingFolder, &server, "Drafts", &initial));
    assert(SetIMAPDraftUploadRecord(&initial, one, two, 1, 0, 0, 0, IMAP_UPLOAD_PENDING, 0, 0));
    assert(SetIMAPDraftUploadRecord(&initial, "ZZZZZZZZZZZZ.005,", two, 2, 1, 0, 0,
                                    IMAP_UPLOAD_PENDING, 0, 0));
    assert(SaveIMAPUploadQueue(&pendingFolder, &server, &initial));
    FreeIMAPUploadQueue(&initial);
    assert(CancelPendingIMAPDraftUploads(&pendingFolder, &server, "Drafts", two) ==
           IMAP_DRAFT_CANCEL_NO_KNOWN_REMOTE);
    assert(CancelPendingIMAPDraftUploads(&pendingFolder, &server, "Drafts", two) ==
           IMAP_DRAFT_CANCEL_NO_KNOWN_REMOTE);
    assert(LoadIMAPDraftUploadQueue(&pendingFolder, &server, "Drafts", &reloaded));
    assert(reloaded.records && reloaded.records->phase == IMAP_UPLOAD_CANCELLED &&
           reloaded.records->next && reloaded.records->next->phase == IMAP_UPLOAD_CANCELLED);
    assert(SetIMAPDraftUploadRecord(&reloaded, three, four, 1, 0, 7, 42,
                                    IMAP_UPLOAD_PENDING, 0, 0));
    assert(SetIMAPDraftUploadRecord(&reloaded, four, one, 2, 1, 0, 0,
                                    IMAP_UPLOAD_PENDING, 0, 0));
    assert(SaveIMAPUploadQueue(&pendingFolder, &server, &reloaded));
    FreeIMAPUploadQueue(&reloaded);
    assert(CancelPendingIMAPDraftUploads(&pendingFolder, &server, "Drafts", four) ==
           IMAP_DRAFT_CANCEL_REMOTE_REMAINS);
    assert(CancelPendingIMAPDraftUploads(&pendingFolder, &server, "Drafts", one) ==
           IMAP_DRAFT_CANCEL_REMOTE_REMAINS);
  }

  {
    struct Folder local = {"localresume", "17:imap.example:alice", "Drafts", FALSE};
    struct IMAPUploadQueue snapshots;
    char firstKey[18], nextKey[18];
    FILE *source = tmpfile();

    assert(source && !mkdir("localresume", 0700));
    assert(fputs("draft", source) >= 0 && fflush(source) == 0);
    assert(QueueIMAPDraftSnapshot(&local, &server, "Drafts", two, 0, 0, source, firstKey));
    assert(CancelPendingIMAPDraftUploads(&local, &server, "Drafts", two) ==
           IMAP_DRAFT_CANCEL_NO_KNOWN_REMOTE);
    assert(QueueIMAPDraftSnapshot(&local, &server, "Drafts", two, 0, 0, source, nextKey));
    assert(LoadIMAPDraftUploadQueue(&local, &server, "Drafts", &snapshots));
    assert(GetIMAPDraftUploadReadiness(&snapshots, nextKey, 7, &previousUid) ==
           IMAP_DRAFT_UPLOAD_READY && previousUid == 0);
    FreeIMAPUploadQueue(&snapshots);
    fclose(source);
  }

  {
    struct Folder resumed = {"resumed", "17:imap.example:alice", "Drafts", FALSE};
    struct IMAPUploadQueue snapshots;
    struct IMAPUploadRecord *item;
    const struct IMAPUploadRecord *candidate, *latest;
    char firstKey[18], secondKey[18], thirdKey[18], failedKey[18];
    FILE *source = tmpfile();

    assert(source && !mkdir("resumed", 0700));
    assert(fputs("draft", source) >= 0 && fflush(source) == 0);
    assert(QueueIMAPDraftSnapshot(&resumed, &server, "Drafts", two, 0, 0, source, firstKey));
    assert(LoadIMAPDraftUploadQueue(&resumed, &server, "Drafts", &snapshots));
    assert(SetIMAPDraftUploadRecord(&snapshots, firstKey, two, 1, 0, 0, 0,
                                    IMAP_UPLOAD_CONFIRMED, 7, 42));
    assert(SaveIMAPUploadQueue(&resumed, &server, &snapshots));
    FreeIMAPUploadQueue(&snapshots);
    assert(QueueIMAPDraftSnapshot(&resumed, &server, "Drafts", two, 0, 0, source, secondKey));
    assert(CancelPendingIMAPDraftUploads(&resumed, &server, "Drafts", two) ==
           IMAP_DRAFT_CANCEL_REMOTE_REMAINS);
    assert(QueueIMAPDraftSnapshot(&resumed, &server, "Drafts", two, 0, 0, source, thirdKey));
    assert(LoadIMAPDraftUploadQueue(&resumed, &server, "Drafts", &snapshots));
    assert(GetIMAPDraftUploadReadiness(&snapshots, thirdKey, 7, &previousUid) ==
           IMAP_DRAFT_UPLOAD_READY && previousUid == 0);
    for(item = snapshots.records; item && strcmp(item->filenameKey, firstKey); item = item->next) {}
    assert(item);
    item->phase = IMAP_UPLOAD_UNCERTAIN; item->uidValidity = item->uid = 0;
    assert(GetIMAPDraftUploadReadiness(&snapshots, thirdKey, 7, &previousUid) ==
           IMAP_DRAFT_UPLOAD_UNRESOLVED_PREDECESSOR);
    item->phase = IMAP_UPLOAD_CONFIRMED; item->uidValidity = 7; item->uid = 42;
    for(item = snapshots.records; item && strcmp(item->filenameKey, secondKey); item = item->next) {}
    assert(item && item->phase == IMAP_UPLOAD_CANCELLED);
    item->previousUidValidity = 7; item->previousUid = 99;
    assert(GetIMAPDraftUploadReadiness(&snapshots, thirdKey, 7, &previousUid) ==
           IMAP_DRAFT_UPLOAD_INVALID);
    item->previousUidValidity = item->previousUid = 0;
    assert(SetIMAPDraftUploadRecord(&snapshots, thirdKey, two, 3, 2, 0, 0,
                                    IMAP_UPLOAD_CONFIRMED, 7, 43));
    assert(InspectIMAPDraftDiscard(&snapshots, two, &candidate, &latest) ==
           IMAP_DRAFT_DISCARD_CANDIDATE);
    assert(!strcmp(candidate->filenameKey, firstKey) && !strcmp(latest->filenameKey, thirdKey));
    item->previousRevision = 0; item->previousUidValidity = 7; item->previousUid = 99;
    assert(SaveIMAPUploadQueue(&resumed, &server, &snapshots));
    assert(!QueueIMAPDraftSnapshot(&resumed, &server, "Drafts", two, 0, 0, source, failedKey));
    item->previousRevision = 1;
    item->previousUidValidity = item->previousUid = 0;
    item->phase = IMAP_UPLOAD_MOVE_UNCERTAIN; item->uidValidity = 7; item->uid = 50;
    assert(SaveIMAPUploadQueue(&resumed, &server, &snapshots));
    FreeIMAPUploadQueue(&snapshots);
    assert(!QueueIMAPDraftSnapshot(&resumed, &server, "Drafts", two, 0, 0, source, failedKey));
    fclose(source);
  }

  {
    struct Folder draftsFolder = {"draftstore", "17:imap.example:alice", "Drafts", FALSE};
    struct IMAPUploadQueue snapshots;
    char firstKey[18], secondKey[18], failedKey[18], path[256];
    const unsigned char original[] = {'X', 'P', 'K', 0, 'a', 'b', 'c', 'd'};
    const unsigned char updated[] = {'X', 'P', 'K', 0, 'e', 'f', 'g', 'h'};
    unsigned char actual[sizeof(original)];
    FILE *source = tmpfile(), *snapshot;

    assert(source && !mkdir("draftstore", 0700));
    assert(fwrite(original, 1, sizeof(original), source) == sizeof(original));
    assert(fflush(source) == 0);
    folder_syncing = 1;
    assert(!QueueIMAPDraftSnapshot(&draftsFolder, &server, "Drafts", two, 0, 0, source, failedKey));
    assert(!failedKey[0] && !FileExists("draftstore/.imap-draft-upload") &&
           !FileExists("draftstore/.imd-present"));
    folder_syncing = 0; draftsFolder.imapEditing = TRUE;
    assert(!QueueIMAPDraftSnapshot(&draftsFolder, &server, "Drafts", two, 0, 0, source, failedKey));
    draftsFolder.imapEditing = FALSE; not_main_thread = 1;
    assert(!QueueIMAPDraftSnapshot(&draftsFolder, &server, "Drafts", two, 0, 0, source, failedKey));
    not_main_thread = 0;
    assert(!failedKey[0] && !FileExists("draftstore/.imd-present"));
    assert(QueueIMAPDraftSnapshot(&draftsFolder, &server, "Drafts", two, 7, 42,
                                  source, firstKey));
    snprintf(path, sizeof(path), "draftstore/.imd-%s", firstKey);
    assert(IsIMAPDraftSnapshotName(path + strlen("draftstore/")));
    assert(path[strlen("draftstore/") + 12] != '.');
    assert(FileExists("draftstore/.imd-present"));
    snapshot = fopen(path, "rb"); assert(snapshot);
    assert(fread(actual, 1, sizeof(actual), snapshot) == sizeof(actual));
    assert(!memcmp(actual, original, sizeof(original)) && fgetc(snapshot) == EOF);
    fclose(snapshot);
    rewind(source);
    assert(fwrite(updated, 1, sizeof(updated), source) == sizeof(updated));
    assert(fflush(source) == 0);
    assert(QueueIMAPDraftSnapshot(&draftsFolder, &server, "Drafts", two, 0, 0,
                                  source, secondKey));
    assert(strcmp(firstKey, secondKey));
    snapshot = fopen(path, "rb"); assert(snapshot);
    assert(fread(actual, 1, sizeof(actual), snapshot) == sizeof(actual));
    assert(!memcmp(actual, original, sizeof(original)));
    fclose(snapshot);
    assert(LoadIMAPDraftUploadQueue(&draftsFolder, &server, "Drafts", &snapshots));
    assert(snapshots.records && snapshots.records->next && !snapshots.records->next->next);
    assert(GetIMAPDraftUploadReadiness(&snapshots, secondKey, 7, &previousUid) ==
           IMAP_DRAFT_UPLOAD_WAIT_PREDECESSOR);
    assert(GetIMAPDraftSnapshotPath(&draftsFolder, &server, &snapshots, firstKey, path, sizeof(path)));
    snapshot = fopen(path, "rb"); assert(snapshot);
    assert(fread(actual, 1, sizeof(actual), snapshot) == sizeof(actual));
    assert(!memcmp(actual, original, sizeof(original)));
    fclose(snapshot);
    assert(!GetIMAPDraftSnapshotPath(&draftsFolder, &server, &snapshots, "missing",
                                     path, sizeof(path)) && !path[0]);
    strcpy(server.username, "bob");
    assert(!GetIMAPDraftSnapshotPath(&draftsFolder, &server, &snapshots, firstKey,
                                     path, sizeof(path)) && !path[0]);
    strcpy(server.username, "alice");
    FreeIMAPUploadQueue(&snapshots);
    assert(!QueueIMAPDraftSnapshot(&draftsFolder, &server, "Drafts", two, 7, 42,
                                   source, failedKey) && !failedKey[0]);
    folder_syncing = 1;
    assert(!QueueIMAPDraftSnapshot(&draftsFolder, &server, "Drafts", two, 0, 0,
                                   source, failedKey) && !failedKey[0]);
    folder_syncing = 0;
    assert(Rename("draftstore/.imap-draft-upload", "draftstore/.imap-draft-upload.bak"));
    assert(LoadIMAPDraftUploadQueue(&draftsFolder, &server, "Drafts", &snapshots));
    assert(snapshots.records && snapshots.records->next && !snapshots.records->next->next);
    FreeIMAPUploadQueue(&snapshots);
    fh = fopen("draftstore/.imd-pending", "wb"); assert(fh);
    assert(fprintf(fh, "%s\n", firstKey) > 0 && fclose(fh) == 0);
    snprintf(path, sizeof(path), "draftstore/.imd-%s", firstKey);
    assert(Rename(path, "draftstore/snapshot-held"));
    assert(!LoadIMAPDraftUploadQueue(&draftsFolder, &server, "Drafts", &snapshots));
    assert(FileExists("draftstore/.imd-pending"));
    assert(Rename("draftstore/snapshot-held", path));
    assert(LoadIMAPDraftUploadQueue(&draftsFolder, &server, "Drafts", &snapshots));
    assert(!FileExists("draftstore/.imd-pending"));
    FreeIMAPUploadQueue(&snapshots);
    fh = fopen("draftstore/.imd-pending", "wb"); assert(fh);
    assert(fputs("partial", fh) >= 0 && fclose(fh) == 0);
    assert(!LoadIMAPDraftUploadQueue(&draftsFolder, &server, "Drafts", &snapshots));
    assert(FileExists("draftstore/.imd-pending") && DeleteFile("draftstore/.imd-pending"));
    fail_install = 1; fail_restore = 1;
    assert(!QueueIMAPDraftSnapshot(&draftsFolder, &server, "Drafts", two, 0, 0,
                                   source, failedKey));
    fail_install = 0; fail_restore = 0;
    assert(!failedKey[0] && FileExists("draftstore/.imd-present"));
    assert(FileExists("draftstore/.imd-pending"));
    assert(FileExists("draftstore/.imap-draft-upload.bak"));
    snprintf(path, sizeof(path), "draftstore/.imd-%08lx%04x.001,",
             unique_id, (unsigned int)(unique_id & 0xffffUL));
    assert(FileExists(path));
    assert(!LoadIMAPDraftUploadQueue(&draftsFolder, &server, "Drafts", &snapshots));
    assert(FileExists(path) && FileExists("draftstore/.imd-pending"));
    assert(!IsIMAPDraftSnapshotName(".imd-12345678abcd.001,x"));
    assert(!IsIMAPDraftSnapshotName(".imd-12345678abcg.001,"));
    fclose(source);
  }

  {
    struct Folder orphaned = {"orphaned", "17:imap.example:alice", "Drafts", FALSE};
    struct IMAPUploadQueue snapshots;
    char firstKey[18], secondKey[18], path[256];
    FILE *source = tmpfile();

    assert(source && !mkdir("orphaned", 0700));
    assert(fputs("original draft", source) >= 0 && fflush(source) == 0);
    assert(QueueIMAPDraftSnapshot(&orphaned, &server, "Drafts", two, 0, 0, source, firstKey));
    snprintf(path, sizeof(path), "orphaned/.imd-%s", firstKey);
    assert(DeleteFile("orphaned/.imap-draft-upload"));
    assert(!LoadIMAPDraftUploadQueue(&orphaned, &server, "Drafts", &snapshots));
    assert(QueueIMAPDraftSnapshot(&orphaned, &server, "Drafts", two, 0, 0, source, secondKey));
    assert(strcmp(firstKey, secondKey) && FileExists(path));
    assert(LoadIMAPDraftUploadQueue(&orphaned, &server, "Drafts", &snapshots));
    assert(snapshots.records && !snapshots.records->next &&
           !strcmp(snapshots.records->filenameKey, secondKey));
    FreeIMAPUploadQueue(&snapshots);
    fclose(source);
  }

  {
    struct Folder interrupted = {"interrupted", "17:imap.example:alice", "Drafts", FALSE};
    struct IMAPUploadQueue snapshots;
    char key[18], path[256], contents[32];
    FILE *source = tmpfile(), *snapshot;

    assert(source && !mkdir("interrupted", 0700));
    assert(fputs("original draft", source) >= 0 && fflush(source) == 0);
    fail_marker_check = 1;
    assert(!LoadIMAPDraftUploadQueue(&interrupted, &server, "Drafts", &snapshots));
    assert(!QueueIMAPDraftSnapshot(&interrupted, &server, "Drafts", two, 0, 0, source, key));
    fail_marker_check = 0;
    fail_install = 1;
    assert(!QueueIMAPDraftSnapshot(&interrupted, &server, "Drafts", two, 0, 0, source, key));
    fail_install = 0;
    assert(!key[0] && FileExists("interrupted/.imd-present"));
    assert(FileExists("interrupted/.imd-pending"));
    assert(!FileExists("interrupted/.imap-draft-upload"));
    snprintf(path, sizeof(path), "interrupted/.imd-%08lx%04x.001,",
             unique_id, (unsigned int)(unique_id & 0xffffUL));
    snapshot = fopen(path, "rb"); assert(snapshot);
    assert(fread(contents, 1, 14, snapshot) == 14 && !memcmp(contents, "original draft", 14));
    fclose(snapshot);
    assert(!LoadIMAPDraftUploadQueue(&interrupted, &server, "Drafts", &snapshots));
    assert(!QueueIMAPDraftSnapshot(&interrupted, &server, "Drafts", two, 0, 0, source, key));
    assert(FileExists(path) && FileExists("interrupted/.imd-pending"));
    fclose(source);
  }
  {
    struct Folder committed = {"committed", "17:imap.example:alice", "Drafts", FALSE};
    struct IMAPUploadQueue snapshots;
    char key[18];
    FILE *source = tmpfile();

    assert(source && !mkdir("committed", 0700));
    assert(fputs("draft", source) >= 0 && fflush(source) == 0);
    fail_intent_delete = 1;
    assert(QueueIMAPDraftSnapshot(&committed, &server, "Drafts", two, 0, 0, source, key));
    assert(key[0] && FileExists("committed/.imd-pending"));
    assert(!LoadIMAPDraftUploadQueue(&committed, &server, "Drafts", &snapshots));
    fail_intent_delete = 0;
    assert(LoadIMAPDraftUploadQueue(&committed, &server, "Drafts", &snapshots));
    assert(snapshots.records && !strcmp(snapshots.records->filenameKey, key));
    assert(!FileExists("committed/.imd-pending"));
    FreeIMAPUploadQueue(&snapshots);
    fclose(source);
  }
  {
    struct Folder badFolder = {"badstore", "17:imap.example:alice", "Drafts", FALSE};
    char key[18];
    FILE *source = fopen("/dev/null", "wb");
    assert(source && !mkdir("badstore", 0700));
    assert(!QueueIMAPDraftSnapshot(&badFolder, &server, "Drafts", two, 0, 0, source, key));
    assert(!key[0] && !FileExists("badstore/.imd-present") && !FileExists("badstore/.imd.tmp"));
    fclose(source);
    source = tmpfile(); assert(source);
    assert(fputs("draft", source) >= 0 && fflush(source) == 0);
    fail_snapshot_rename = 1;
    assert(!QueueIMAPDraftSnapshot(&badFolder, &server, "Drafts", two, 0, 0, source, key));
    fail_snapshot_rename = 0;
    assert(!key[0] && !FileExists("badstore/.imd-present") && !FileExists("badstore/.imd.tmp") &&
           !FileExists("badstore/.imd-pending"));
    fh = fopen("badstore/.imd.tmp", "wb"); assert(fh);
    assert(fputs("old data", fh) >= 0 && fclose(fh) == 0);
    assert(!QueueIMAPDraftSnapshot(&badFolder, &server, "Drafts", two, 0, 0, source, key));
    fh = fopen("badstore/.imd.tmp", "rb"); assert(fh);
    assert(fgetc(fh) == 'o'); fclose(fh);
    fclose(source);
  }

  server.username[0] = '\0';
  strcpy(folder.imapAccountKey, "17:imap.example:");
  assert(LoadIMAPUploadQueue(&folder, &server, "Sent/\"Work\"", &loaded));
  assert(!loaded.records && !SaveIMAPUploadQueue(&folder, &server, &loaded));
  FreeIMAPUploadQueue(&loaded);
  strcpy(server.username, "alice");
  strcpy(folder.imapAccountKey, "17:imap.example:alice");

  assert(LoadIMAPUploadQueue(&folder, &server, "Sent/\"Work\"", &queue));
  assert(!queue.records);
  assert(!SetIMAPUploadRecord(&queue, "short", IMAP_UPLOAD_PENDING, 0, 0));
  assert(!SetIMAPUploadRecord(&queue, one, (enum IMAPUploadPhase)-1, 0, 0));
  assert(!SetIMAPUploadRecord(&queue, one, (enum IMAPUploadPhase)3, 0, 0));
  assert(!SetIMAPUploadRecord(&queue, one, IMAP_UPLOAD_PENDING, 1, 2));
  assert(!SetIMAPUploadRecord(&queue, one, IMAP_UPLOAD_CONFIRMED, 1, 0));
  assert(SetIMAPUploadRecord(&queue, one, IMAP_UPLOAD_PENDING, 0, 0));
  assert(SetIMAPUploadRecord(&queue, two, IMAP_UPLOAD_CONFIRMED, 7, 42));
  assert(SaveIMAPUploadQueue(&folder, &server, &queue));
  assert(LoadIMAPDraftUploadQueue(&folder, &server, "Sent/\"Work\"", &drafts));
  assert(drafts.kind == IMAP_UPLOAD_QUEUE_DRAFT && !drafts.records);
  assert(!SetIMAPUploadRecord(&drafts, one, IMAP_UPLOAD_PENDING, 0, 0));
  assert(!SetIMAPDraftUploadRecord(&queue, one, two, 1, 0, 0, 0, IMAP_UPLOAD_PENDING, 0, 0));
  assert(!SetIMAPDraftUploadRecord(&drafts, one, two, 0, 0, 0, 0, IMAP_UPLOAD_PENDING, 0, 0));
  assert(!SetIMAPDraftUploadRecord(&drafts, one, two, 1, 0, 7, 0, IMAP_UPLOAD_PENDING, 0, 0));
  assert(!SetIMAPDraftUploadRecord(&drafts, one, "bad", 1, 0, 0, 0, IMAP_UPLOAD_PENDING, 0, 0));
  assert(!SetIMAPDraftUploadRecord(&drafts, one, two, 1, 1, 0, 0, IMAP_UPLOAD_PENDING, 0, 0));
  assert(!SetIMAPDraftUploadRecord(&drafts, one, two, 2, 1, 7, 42, IMAP_UPLOAD_PENDING, 0, 0));
  assert(SetIMAPDraftUploadRecord(&drafts, one, two, 1, 0, 7, 42, IMAP_UPLOAD_UNCERTAIN, 0, 0));
  assert(!SetIMAPDraftUploadRecord(&drafts, one, two, 2, 0, 7, 42, IMAP_UPLOAD_PENDING, 0, 0));
  assert(!SetIMAPDraftUploadRecord(&drafts, three, two, 1, 0, 7, 42, IMAP_UPLOAD_PENDING, 0, 0));
  assert(GetIMAPDraftUploadReadiness(&drafts, one, 7, &previousUid) == IMAP_DRAFT_UPLOAD_UNCERTAIN);
  assert(!SetIMAPDraftUploadRecord(&drafts, one, two, 1, 0, 7, 42, IMAP_UPLOAD_PENDING, 0, 0));
  assert(SetIMAPDraftUploadRecord(&drafts, three, two, 2, 1, 0, 0, IMAP_UPLOAD_PENDING, 0, 0));
  assert(GetIMAPDraftUploadReadiness(&drafts, three, 7, &previousUid) ==
         IMAP_DRAFT_UPLOAD_UNRESOLVED_PREDECESSOR && previousUid == 0);
  RemoveIMAPUploadRecord(&drafts, three);
  assert(SaveIMAPUploadQueue(&folder, &server, &drafts));
  assert(LoadIMAPDraftUploadQueue(&folder, &server, "Sent/\"Work\"", &loaded));
  assert(loaded.records && !loaded.records->next &&
         loaded.records->phase == IMAP_UPLOAD_UNCERTAIN &&
         !strcmp(loaded.records->filenameKey, one) && !strcmp(loaded.records->draftKey, two) &&
         loaded.records->revision == 1 && loaded.records->previousRevision == 0 &&
         loaded.records->previousUidValidity == 7 &&
         loaded.records->previousUid == 42);
  FreeIMAPUploadQueue(&loaded);
  assert(SetIMAPDraftUploadRecord(&drafts, one, two, 1, 0, 7, 42, IMAP_UPLOAD_CONFIRMED, 7, 55));
  fail_install = 1;
  assert(!SaveIMAPUploadQueue(&folder, &server, &drafts));
  fail_install = 0;
  assert(LoadIMAPDraftUploadQueue(&folder, &server, "Sent/\"Work\"", &loaded));
  assert(loaded.records && loaded.records->phase == IMAP_UPLOAD_UNCERTAIN);
  FreeIMAPUploadQueue(&loaded);
  assert(!FileExists("./.imap-draft-upload.tmp"));
  assert(Rename("./.imap-draft-upload", "./.imap-draft-upload.bak"));
  assert(LoadIMAPDraftUploadQueue(&folder, &server, "Sent/\"Work\"", &loaded));
  assert(loaded.records && loaded.records->phase == IMAP_UPLOAD_UNCERTAIN);
  FreeIMAPUploadQueue(&loaded);
  assert(Rename("./.imap-draft-upload", "./.imap-draft-upload.bak"));
  assert(Rename("./.imap-upload", "./.imap-draft-upload"));
  assert(!LoadIMAPDraftUploadQueue(&folder, &server, "Sent/\"Work\"", &loaded));
  assert(Rename("./.imap-draft-upload", "./.imap-upload"));
  assert(Rename("./.imap-draft-upload.bak", "./.imap-draft-upload"));
  strcpy(server.username, "bob");
  assert(!LoadIMAPDraftUploadQueue(&folder, &server, "Sent/\"Work\"", &loaded));
  strcpy(server.username, "alice");
  assert(SetIMAPDraftUploadRecord(&drafts, three, two, 2, 1, 0, 0, IMAP_UPLOAD_PENDING, 0, 0));
  assert(GetIMAPDraftUploadReadiness(&drafts, three, 8, &previousUid) ==
         IMAP_DRAFT_UPLOAD_UIDVALIDITY_CHANGED && previousUid == 0);
  assert(GetIMAPDraftUploadReadiness(&drafts, three, 7, &previousUid) == IMAP_DRAFT_UPLOAD_READY &&
         previousUid == 55);
  assert(SetIMAPDraftUploadRecord(&drafts, four, two, 3, 0, 7, 42, IMAP_UPLOAD_PENDING, 0, 0));
  assert(GetIMAPDraftUploadReadiness(&drafts, four, 7, &previousUid) == IMAP_DRAFT_UPLOAD_INVALID);
  RemoveIMAPUploadRecord(&drafts, four);
  record = drafts.records;
  assert(record && record->next);
  record->revision = record->next->revision;
  assert(!SaveIMAPUploadQueue(&folder, &server, &drafts));
  record->revision = 2;
  assert(SaveIMAPUploadQueue(&folder, &server, &drafts));
  assert(LoadIMAPDraftUploadQueue(&folder, &server, "Sent/\"Work\"", &loaded));
  assert(GetIMAPDraftUploadReadiness(&loaded, three, 7, &previousUid) == IMAP_DRAFT_UPLOAD_READY &&
         previousUid == 55);
  assert(!RemoveIMAPUploadRecord(&loaded, one));
  assert(RemoveIMAPUploadRecord(&loaded, three));
  assert(RemoveIMAPUploadRecord(&loaded, one));
  assert(SetIMAPDraftUploadRecord(&loaded, three, two, 2, 1, 0, 0, IMAP_UPLOAD_PENDING, 0, 0));
  assert(GetIMAPDraftUploadReadiness(&loaded, three, 7, &previousUid) ==
         IMAP_DRAFT_UPLOAD_UNRESOLVED_PREDECESSOR);
  FreeIMAPUploadQueue(&loaded);
  assert(!SetIMAPDraftUploadRecord(&drafts, one, two, 1, 0, 7, 42, IMAP_UPLOAD_PENDING, 0, 0));
  assert(RemoveIMAPUploadRecord(&drafts, three));
  assert(RemoveIMAPUploadRecord(&drafts, one));
  assert(SetIMAPDraftUploadRecord(&drafts, one, two, 1, 0, 7, 42, IMAP_UPLOAD_PENDING, 0, 0));
  assert(SetIMAPDraftUploadRecord(&drafts, three, two, 2, 1, 0, 0, IMAP_UPLOAD_PENDING, 0, 0));
  assert(GetIMAPDraftUploadReadiness(&drafts, three, 7, &previousUid) ==
         IMAP_DRAFT_UPLOAD_WAIT_PREDECESSOR);
  assert(GetIMAPDraftUploadReadiness(&drafts, one, 8, &previousUid) ==
         IMAP_DRAFT_UPLOAD_UIDVALIDITY_CHANGED);
  assert(GetIMAPDraftUploadReadiness(&drafts, one, 7, &previousUid) == IMAP_DRAFT_UPLOAD_READY &&
         previousUid == 42);
  assert(SetIMAPDraftUploadRecord(&drafts, one, two, 1, 0, 7, 42, IMAP_UPLOAD_CONFIRMED, 0, 0));
  assert(GetIMAPDraftUploadReadiness(&drafts, three, 7, &previousUid) ==
         IMAP_DRAFT_UPLOAD_UNRESOLVED_PREDECESSOR);
  fh = fopen("./.imap-draft-upload", "a"); assert(fh);
  fputs("File=", fh); WriteIMAPUploadHex(fh, four);
  fputs(",State=P,UIDValidity=0,UID=0,Draft=", fh); WriteIMAPUploadHex(fh, two);
  fputs(",Revision=2,PreviousRevision=1,PreviousUIDValidity=0,PreviousUID=0\n", fh);
  fclose(fh);
  assert(!LoadIMAPDraftUploadQueue(&folder, &server, "Sent/\"Work\"", &loaded));
  assert(!loaded.records);
  drafts.kind = (enum IMAPUploadQueueKind)2;
  assert(!SaveIMAPUploadQueue(&folder, &server, &drafts));
  FreeIMAPUploadQueue(&drafts);
  assert(LoadIMAPUploadQueue(&folder, &server, "Sent/\"Work\"", &loaded));
  record = loaded.records;
  assert(record && record->next && !record->next->next);
  assert(!strcmp(record->filenameKey, one) && record->phase == IMAP_UPLOAD_PENDING);
  assert(!strcmp(record->next->filenameKey, two) &&
         record->next->phase == IMAP_UPLOAD_CONFIRMED &&
         record->next->uidValidity == 7 && record->next->uid == 42);
  FreeIMAPUploadQueue(&loaded);
  assert(!LoadIMAPUploadQueue(&folder, &server, "Other", &loaded));
  strcpy(server.username, "bob");
  assert(!LoadIMAPUploadQueue(&folder, &server, "Sent/\"Work\"", &loaded));
  assert(!SaveIMAPUploadQueue(&folder, &server, &queue));
  strcpy(server.username, "alice");
  server.id++;
  assert(!LoadIMAPUploadQueue(&folder, &server, "Sent/\"Work\"", &loaded));
  server.id--;

  assert(SetIMAPUploadRecord(&queue, one, IMAP_UPLOAD_UNCERTAIN, 0, 0));
  fail_install = 1;
  assert(!SaveIMAPUploadQueue(&folder, &server, &queue));
  fail_install = 0;
  assert(!FileExists("./.imap-upload.tmp"));
  assert(LoadIMAPUploadQueue(&folder, &server, "Sent/\"Work\"", &loaded));
  assert(loaded.records && loaded.records->phase == IMAP_UPLOAD_PENDING);
  FreeIMAPUploadQueue(&loaded);
  assert(SaveIMAPUploadQueue(&folder, &server, &queue));

  assert(DeleteFile("./.imap-upload.bak"));
  assert(Rename("./.imap-upload", "./.imap-upload.bak"));
  fh = fopen("./.imap-upload.tmp", "w"); assert(fh); fputs("partial", fh); fclose(fh);
  assert(LoadIMAPUploadQueue(&folder, &server, "Sent/\"Work\"", &loaded));
  assert(loaded.records && loaded.records->phase == IMAP_UPLOAD_UNCERTAIN);
  RemoveIMAPUploadRecord(&loaded, one);
  assert(loaded.records && !loaded.records->next);
  assert(SaveIMAPUploadQueue(&folder, &server, &loaded));
  FreeIMAPUploadQueue(&loaded);

  fh = fopen("./.imap-upload", "a"); assert(fh);
  fputs("File=6162636465666768696A6B6C2E3030312C,State=U,UIDValidity=0,UID=0", fh);
  fclose(fh);
  assert(!LoadIMAPUploadQueue(&folder, &server, "Sent/\"Work\"", &loaded));
  assert(!loaded.records);

  assert(SetIMAPUploadRecord(&queue, three, IMAP_UPLOAD_CONFIRMED, 7, 43));
  assert(SetIMAPUploadRecord(&queue, four, IMAP_UPLOAD_CONFIRMED, 0, 0));
  assert(SaveIMAPUploadQueue(&folder, &server, &queue));
  strcpy(first.filenameKey, two); first.uid = 42; first.next = &second;
  strcpy(second.filenameKey, three); second.uid = 44;
  request.lockedFolder = &folder; request.server = &server;
  request.state.uidMappings = &first; request.state.uidMapAvailable = TRUE;
  request.state.uidValidity = 8;
  assert(PruneMappedIMAPUploads(&request, &queue));
  request.state.uidValidity = 7; request.state.uidMapDirty = TRUE;
  assert(PruneMappedIMAPUploads(&request, &queue));
  request.state.uidMapDirty = FALSE; fail_install = 1;
  assert(!PruneMappedIMAPUploads(&request, &queue));
  FreeIMAPUploadQueue(&queue);
  fail_install = 0;
  assert(LoadIMAPUploadQueue(&folder, &server, "Sent/\"Work\"", &queue));
  count = 0; saw_two = 0;
  for (record = queue.records; record; record = record->next) {
    count++; if (!strcmp(record->filenameKey, two)) saw_two = 1;
  }
  assert(count == 4 && saw_two);
  assert(PruneMappedIMAPUploads(&request, &queue));
  assert(LoadIMAPUploadQueue(&folder, &server, "Sent/\"Work\"", &loaded));
  count = saw_one = saw_two = saw_three = saw_four = 0;
  for (record = loaded.records; record; record = record->next) {
    count++;
    if (!strcmp(record->filenameKey, one)) saw_one = record->phase == IMAP_UPLOAD_UNCERTAIN;
    if (!strcmp(record->filenameKey, two)) saw_two = 1;
    if (!strcmp(record->filenameKey, three)) saw_three = record->uid == 43;
    if (!strcmp(record->filenameKey, four)) saw_four = record->uid == 0;
  }
  assert(count == 3 && saw_one && !saw_two && saw_three && saw_four);
  FreeIMAPUploadQueue(&loaded);
  FreeIMAPUploadQueue(&queue);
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
            subprocess.run([str(executable)], cwd=tmp, check=True)


if __name__ == "__main__":
    unittest.main()
