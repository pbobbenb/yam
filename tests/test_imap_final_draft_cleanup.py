"""Verify cleanup of absent final server drafts and protection of local drafts."""

import pathlib
import subprocess
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


class IMAPFinalDraftCleanupTest(unittest.TestCase):
    def test_absent_server_draft_cleanup(self):
        source = (ROOT / "src/tcp/imap.c").read_text()
        start = source.index("static BOOL IsFinalIMAPDraftSnapshot(")
        end = source.index("///\n// read UIDVALIDITY", start)
        worker = source[start:end]
        start = source.index("static BOOL IMAPLocalDraftAbsentOnDisk(")
        end = source.index("// All operations in this function", start)
        cleanup = source[start:end]
        start = source.index("static BOOL IMAPFilesMatch(FILE *first, FILE *second)\n{")
        end = source.index("static BOOL RemoveVanishedIMAPMessages(", start)
        compare = source[start:end]
        header = (ROOT / "src/YAM_mainFolder.h").read_text()
        draft_macros = "\n".join(line for line in header.splitlines()
                                 if line.startswith("#define DRAFT_SAVE_")) + "\n"
        harness = r'''
#include <assert.h>
#include <dirent.h>
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
typedef int BOOL;
typedef long IPTR;
typedef long LONG;
typedef void *APTR;
#define TRUE 1
#define FALSE 0
#define DOSFALSE 0
#define SIZE_PATHFILE 512
#define SIZE_MFILE 64
#define IMAP_UID_BATCH_SIZE 100
#define FT_DRAFTS 1
#define IMAP_SYNC_CLEAN_LOCAL_DRAFT_SNAPSHOT 9
#define ERROR_NO_MORE_ENTRIES 232
#define W(...) ((void)0)
enum IMAPUploadPhase { IMAP_UPLOAD_PENDING, IMAP_UPLOAD_UNCERTAIN, IMAP_UPLOAD_CONFIRMED, IMAP_UPLOAD_CANCELLED };
enum IMAPUploadQueueKind { IMAP_UPLOAD_QUEUE_SENT, IMAP_UPLOAD_QUEUE_DRAFT };
struct IMAPUploadRecord {
  struct IMAPUploadRecord *next;
  char filenameKey[18];
  enum IMAPUploadPhase phase;
  unsigned long uidValidity, uid;
  char draftKey[18];
  unsigned long revision, previousRevision, previousUidValidity, previousUid;
};
struct IMAPUploadQueue { enum IMAPUploadQueueKind kind; struct IMAPUploadRecord *records; };
struct Folder;
struct Mail { struct Folder *Folder; char MailFile[SIZE_MFILE]; int references; };
struct MailNode { struct MailNode *next; struct Mail *mail; };
struct MailList { struct MailNode *head; };
struct Folder { char Fullpath[SIZE_PATHFILE]; int imapIconType; struct MailList *messages; };
struct MailServerNode { int unused; };
struct Connection { int unused; };
struct IMAPUIDMapping { unsigned long uid; };
struct IMAPStatusFetchResult { unsigned long uid; };
struct IMAPStatusFetchBatch { struct IMAPStatusFetchResult results[IMAP_UID_BATCH_SIZE]; size_t count; };
struct IMAPSyncState { unsigned long uidValidity; };
struct IMAPSyncRequest {
  struct Folder *lockedFolder; struct MailServerNode *server; const char *mailbox;
  void *lock; struct IMAPSyncState state;
  unsigned long uid, uidValidity, selectedUidValidity;
  char draftSnapshotKey[18];
};
#define LockMailListShared(list) ((void)0)
#define UnlockMailList(list) ((void)0)
#define ForEachMailNode(list, node) for ((node) = (list)->head; (node); (node) = (node)->next)
#define strlcpy test_strlcpy
static size_t strlcpy(char *dst, const char *src, size_t size) {
  size_t len = strlen(src), n = len < size - 1 ? len : size - 1;
  memcpy(dst, src, n); dst[n] = 0; return len;
}
static struct IMAPUploadRecord disk[150];
static int disk_count, saves, fail_save_before, fail_save_after, fail_delete, fail_exists;
static int fetch_calls, fetch_fail, all_present, send_calls, disappear, local_available, index_ok;
static int change_uid_before_cleanup, change_name_during_unpack;
static int compressed_local, unpack_finished;
static int fail_directory_open, fail_directory_read, fail_cancel_cleanup, cancelled_cleanup_calls;
static unsigned long present_uid;
static struct Folder remote, local;
static struct MailList list;
static struct Mail mail, duplicate_mail;
static struct MailNode node, duplicate_node;
static char local_path[SIZE_PATHFILE], snapshot_path[SIZE_PATHFILE];
struct ExamineData { const char *Name; };
static struct ExamineData entry;
static LONG directory_error;
static APTR open_directory(const char *path) {
  if (fail_directory_open) return NULL;
  return opendir(path);
}
#define ObtainDirContextTags(tag, path, ...) open_directory((const char *)(path))
static struct ExamineData *ExamineDir(APTR context) {
  struct dirent *item;
  if (fail_directory_read) { directory_error = 123; return NULL; }
  errno = 0;
  item = readdir(context);
  if (!item) { directory_error = errno ? 123 : ERROR_NO_MORE_ENTRIES; return NULL; }
  entry.Name = item->d_name;
  return &entry;
}
static LONG IoErr(void) { return directory_error; }
static void ReleaseDirContext(APTR context) { assert(closedir(context) == 0); }
static BOOL CleanAbsentIMAPFinalDraftSnapshot(struct IMAPSyncRequest *request);
static BOOL LoadIMAPDraftUploadQueue(const struct Folder *folder, const struct MailServerNode *server,
                                     const char *mailbox, struct IMAPUploadQueue *queue) {
  int i; (void)folder; (void)server; (void)mailbox;
  queue->kind = IMAP_UPLOAD_QUEUE_DRAFT; queue->records = NULL;
  for (i = 0; i < disk_count; i++) {
    struct IMAPUploadRecord *record = malloc(sizeof(*record)); assert(record);
    *record = disk[i]; record->next = queue->records; queue->records = record;
  }
  return TRUE;
}
static void FreeIMAPUploadQueue(struct IMAPUploadQueue *queue) {
  while (queue->records) {
    struct IMAPUploadRecord *next = queue->records->next;
    free(queue->records); queue->records = next;
  }
}
static BOOL SaveIMAPUploadQueue(const struct Folder *folder, const struct MailServerNode *server,
                                const struct IMAPUploadQueue *queue) {
  const struct IMAPUploadRecord *record;
  (void)folder; (void)server; saves++;
  if (saves == fail_save_before) return FALSE;
  disk_count = 0;
  for (record = queue->records; record; record = record->next) {
    assert(disk_count < 150); disk[disk_count] = *record; disk[disk_count++].next = NULL;
  }
  return saves != fail_save_after;
}
static BOOL GetIMAPDraftSnapshotPath(const struct Folder *folder, const struct MailServerNode *server,
                                     const struct IMAPUploadQueue *queue, const char *key,
                                     char *path, size_t size) {
  int written; (void)server; (void)queue;
  written = snprintf(path, size, "%s/.imd-%s", folder->Fullpath, key);
  return written >= 0 && (size_t)written < size;
}
static struct Folder *FO_GetFolderByType(int type, int *pos) {
  assert(type == FT_DRAFTS && pos == NULL);
  return local_available ? &local : NULL;
}
static BOOL MA_GetIndex(struct Folder *folder) { assert(folder == &local); return index_ok; }
static void ReferenceMail(struct Mail *m) { m->references++; }
static void DereferenceMail(struct Mail *m) { assert(m->references > 0); m->references--; }
static void GetMailFile(char *path, size_t size, const struct Folder *folder, const struct Mail *m) {
  (void)folder; (void)m; strlcpy(path, local_path, size);
}
static char *StartUnpack(const char *path, char *out, const struct Folder *folder) {
  FILE *in, *unpacked;
  int byte;
  (void)folder;
  if (change_name_during_unpack) strcpy(mail.MailFile, "mnopqrstuvwx.002,R");
  if (compressed_local) {
    assert(snprintf(out, SIZE_PATHFILE, "%s.unp", path) < SIZE_PATHFILE);
    in = fopen(path, "rb"); unpacked = fopen(out, "wb"); assert(in && unpacked);
    while ((byte = fgetc(in)) != EOF) assert(fputc(byte, unpacked) != EOF);
    assert(!ferror(in) && fclose(in) == 0 && fclose(unpacked) == 0);
    return out;
  }
  strcpy(out, path); return out;
}
static void FinishUnpack(const char *path) { assert(remove(path) == 0); unpack_finished++; }
static BOOL MailExists(const struct Mail *m, struct Folder *folder) {
  return !disappear && m->Folder == folder && list.head != NULL;
}
static int DeleteFile(const char *path) { return !fail_delete && remove(path) == 0; }
static BOOL IMAPLocalFileExists(const char *path, BOOL *exists) {
  struct stat st;
  if (fail_exists) return FALSE;
  if (stat(path, &st) == 0) { *exists = TRUE; return TRUE; }
  if (errno == ENOENT) { *exists = FALSE; return TRUE; }
  return FALSE;
}
static BOOL CleanCancelledIMAPDraftSnapshots(const struct Folder *folder,
                                             const struct IMAPUploadQueue *queue,
                                             const char *draftKey) {
  const struct IMAPUploadRecord *record = queue->records;
  (void)folder;
  assert(record && record->phase == IMAP_UPLOAD_CANCELLED &&
         record->uid == 0 && record->uidValidity == 0 &&
         strcmp(record->draftKey, draftKey) == 0);
  cancelled_cleanup_calls++;
  if (fail_cancel_cleanup) return FALSE;
  return remove(snapshot_path) == 0 || errno == ENOENT;
}
static BOOL FetchIMAPStatusBatch(struct Connection *conn, int *number,
                                 struct IMAPUIDMapping *const mappings[], size_t count,
                                 struct IMAPStatusFetchBatch *batch) {
  size_t i; (void)conn; (void)number;
  fetch_calls++; batch->count = 0;
  if (fetch_fail) return FALSE;
  for (i = 0; i < count; i++)
    if (all_present || mappings[i]->uid == present_uid)
      batch->results[batch->count++].uid = mappings[i]->uid;
  return TRUE;
}
static const struct IMAPStatusFetchResult *FindIMAPStatusFetchResult(
    const struct IMAPStatusFetchBatch *batch, unsigned long uid) {
  size_t i;
  for (i = 0; i < batch->count; i++)
    if (batch->results[i].uid == uid) return &batch->results[i];
  return NULL;
}
static IPTR SendIMAPSyncRequest(struct IMAPSyncRequest *request, int operation) {
  assert(operation == IMAP_SYNC_CLEAN_LOCAL_DRAFT_SNAPSHOT);
  send_calls++;
  if (change_uid_before_cleanup) disk[0].uid = 43;
  return CleanAbsentIMAPFinalDraftSnapshot(request);
}
'''
        main = r'''
static void write_file(const char *path, const char *content) {
  FILE *fp = fopen(path, "wb"); assert(fp);
  assert(fputs(content, fp) >= 0 && fclose(fp) == 0);
}
static BOOL exists(const char *path) { struct stat st; return stat(path, &st) == 0; }
static void reset(const char *dir, struct IMAPSyncRequest *request) {
  memset(disk, 0, sizeof(disk)); disk_count = 1;
  strcpy(disk[0].filenameKey, "abcdefghijkl.001,");
  strcpy(disk[0].draftKey, "mnopqrstuvwx.002,");
  disk[0].phase = IMAP_UPLOAD_CONFIRMED;
  disk[0].revision = 1; disk[0].uidValidity = 7; disk[0].uid = 42;
  memset(&remote, 0, sizeof(remote)); memset(&local, 0, sizeof(local));
  strcpy(remote.Fullpath, dir); strcpy(local.Fullpath, dir); remote.imapIconType = FT_DRAFTS;
  local.messages = &list; node.next = NULL; node.mail = &mail; list.head = &node;
  memset(&mail, 0, sizeof(mail)); mail.Folder = &local; strcpy(mail.MailFile, "mnopqrstuvwx.002,N");
  snprintf(local_path, sizeof(local_path), "%s/local.eml", dir);
  snprintf(snapshot_path, sizeof(snapshot_path), "%s/.imd-abcdefghijkl.001,", dir);
  write_file(local_path, "X-YAM-Options: a\n\nbody\n");
  write_file(snapshot_path, "X-YAM-Options: a\n\nbody\n");
  memset(request, 0, sizeof(*request));
  request->lockedFolder = &remote; request->mailbox = "Drafts"; request->lock = &remote;
  request->state.uidValidity = 7;
  saves = fail_save_before = fail_save_after = fail_delete = fail_exists = 0;
  fetch_calls = fetch_fail = all_present = send_calls = disappear = 0;
  change_uid_before_cleanup = change_name_during_unpack = 0;
  compressed_local = unpack_finished = 0;
  fail_directory_open = fail_directory_read = fail_cancel_cleanup = cancelled_cleanup_calls = 0;
  present_uid = 0; local_available = index_ok = TRUE;
}
int main(int argc, char **argv) {
  struct IMAPSyncRequest request;
  struct IMAPUploadQueue queue;
  struct Connection conn = {0};
  struct MailServerNode server = {0};
  int command = 1, i;
  assert(argc == 2);

  reset(argv[1], &request); request.server = &server;
  assert(RetryAbsentIMAPFinalDraftSnapshots(&conn, &command, &request, 7));
  assert(fetch_calls == 1 && send_calls == 1 && disk_count == 0 &&
         !exists(snapshot_path) && exists(local_path) && mail.references == 0);

  reset(argv[1], &request); request.server = &server; compressed_local = TRUE;
  assert(RetryAbsentIMAPFinalDraftSnapshots(&conn, &command, &request, 7));
  assert(unpack_finished == 1 && disk_count == 0 && !exists(snapshot_path) && exists(local_path));

  reset(argv[1], &request); request.server = &server; present_uid = 42; list.head = NULL;
  assert(RetryAbsentIMAPFinalDraftSnapshots(&conn, &command, &request, 7));
  assert(fetch_calls == 1 && send_calls == 0 && disk_count == 1 && exists(snapshot_path));

  reset(argv[1], &request); request.server = &server;
  write_file(local_path, "X-YAM-Options: b\n\nbody\n");
  assert(RetryAbsentIMAPFinalDraftSnapshots(&conn, &command, &request, 7));
  assert(send_calls == 1 && saves == 0 && disk_count == 1 && exists(snapshot_path));

  reset(argv[1], &request); request.server = &server; local_available = FALSE;
  assert(RetryAbsentIMAPFinalDraftSnapshots(&conn, &command, &request, 7));
  assert(disk_count == 1 && exists(snapshot_path) && saves == 0);

  reset(argv[1], &request); request.server = &server; list.head = NULL;
  assert(RetryAbsentIMAPFinalDraftSnapshots(&conn, &command, &request, 7));
  assert(send_calls == 1 && saves == 1 && disk_count == 1 &&
         disk[0].phase == IMAP_UPLOAD_CANCELLED && disk[0].uid == 0 &&
         disk[0].uidValidity == 0 && cancelled_cleanup_calls == 1 && !exists(snapshot_path));

  reset(argv[1], &request); request.server = &server; list.head = NULL;
  {
    char path[SIZE_PATHFILE];
    snprintf(path, sizeof(path), "%s/mnopqrstuvwx.002,N", argv[1]);
    write_file(path, "unindexed");
    assert(RetryAbsentIMAPFinalDraftSnapshots(&conn, &command, &request, 7));
    assert(saves == 0 && exists(snapshot_path));
    assert(remove(path) == 0);
    snprintf(path, sizeof(path), "%s/.yb-mnopqrstuvwx.002,N", argv[1]);
    write_file(path, "backup");
    assert(RetryAbsentIMAPFinalDraftSnapshots(&conn, &command, &request, 7));
    assert(saves == 0 && exists(snapshot_path));
    assert(remove(path) == 0);
    snprintf(path, sizeof(path), "%s/.yt-test", argv[1]);
    write_file(path, "staged");
    assert(RetryAbsentIMAPFinalDraftSnapshots(&conn, &command, &request, 7));
    assert(saves == 0 && exists(snapshot_path));
    assert(remove(path) == 0);
  }

  reset(argv[1], &request); request.server = &server; list.head = NULL; fail_directory_open = TRUE;
  assert(!RetryAbsentIMAPFinalDraftSnapshots(&conn, &command, &request, 7));
  assert(saves == 0 && exists(snapshot_path));
  reset(argv[1], &request); request.server = &server; list.head = NULL; fail_directory_read = TRUE;
  assert(!RetryAbsentIMAPFinalDraftSnapshots(&conn, &command, &request, 7));
  assert(saves == 0 && exists(snapshot_path));
  reset(argv[1], &request); request.server = &server; list.head = NULL; index_ok = FALSE;
  assert(!RetryAbsentIMAPFinalDraftSnapshots(&conn, &command, &request, 7));
  assert(saves == 0 && exists(snapshot_path));

  reset(argv[1], &request); request.server = &server; list.head = NULL; fail_save_before = 1;
  assert(!RetryAbsentIMAPFinalDraftSnapshots(&conn, &command, &request, 7));
  assert(disk[0].phase == IMAP_UPLOAD_CONFIRMED && !cancelled_cleanup_calls && exists(snapshot_path));
  reset(argv[1], &request); request.server = &server; list.head = NULL; fail_save_after = 1;
  assert(!RetryAbsentIMAPFinalDraftSnapshots(&conn, &command, &request, 7));
  assert(disk[0].phase == IMAP_UPLOAD_CANCELLED && !cancelled_cleanup_calls && exists(snapshot_path));
  assert(LoadIMAPDraftUploadQueue(&remote, &server, "Drafts", &queue));
  assert(CleanCancelledIMAPDraftSnapshots(&remote, &queue, disk[0].draftKey));
  assert(!exists(snapshot_path));
  FreeIMAPUploadQueue(&queue);
  reset(argv[1], &request); request.server = &server; list.head = NULL; fail_cancel_cleanup = TRUE;
  assert(!RetryAbsentIMAPFinalDraftSnapshots(&conn, &command, &request, 7));
  assert(disk[0].phase == IMAP_UPLOAD_CANCELLED && cancelled_cleanup_calls == 1 && exists(snapshot_path));
  fail_cancel_cleanup = FALSE;
  assert(LoadIMAPDraftUploadQueue(&remote, &server, "Drafts", &queue));
  assert(CleanCancelledIMAPDraftSnapshots(&remote, &queue, disk[0].draftKey));
  assert(!exists(snapshot_path));
  FreeIMAPUploadQueue(&queue);

  reset(argv[1], &request); request.server = &server; fetch_fail = TRUE;
  list.head = NULL;
  assert(!RetryAbsentIMAPFinalDraftSnapshots(&conn, &command, &request, 7));
  assert(send_calls == 0 && disk_count == 1 && exists(snapshot_path));

  reset(argv[1], &request); request.server = &server;
  list.head = NULL;
  assert(RetryAbsentIMAPFinalDraftSnapshots(&conn, &command, &request, 8));
  assert(fetch_calls == 0 && disk_count == 1 && exists(snapshot_path));

  reset(argv[1], &request); request.server = &server;
  list.head = NULL;
  disk[1] = disk[0]; strcpy(disk[1].filenameKey, "ABCDEFGHIJKL.003,");
  disk[1].phase = IMAP_UPLOAD_UNCERTAIN; disk[1].revision = 2; disk_count = 2;
  assert(RetryAbsentIMAPFinalDraftSnapshots(&conn, &command, &request, 7));
  assert(fetch_calls == 0 && disk_count == 2 && exists(snapshot_path));

  reset(argv[1], &request); request.server = &server; disk[0].previousRevision = 1;
  assert(RetryAbsentIMAPFinalDraftSnapshots(&conn, &command, &request, 7));
  assert(fetch_calls == 0 && disk_count == 1 && exists(snapshot_path));

  reset(argv[1], &request); request.server = &server; request.state.uidValidity = 8; list.head = NULL;
  assert(!RetryAbsentIMAPFinalDraftSnapshots(&conn, &command, &request, 7));
  assert(send_calls == 1 && saves == 0 && disk_count == 1 && exists(snapshot_path));

  reset(argv[1], &request); request.server = &server; change_uid_before_cleanup = TRUE; list.head = NULL;
  assert(RetryAbsentIMAPFinalDraftSnapshots(&conn, &command, &request, 7));
  assert(send_calls == 1 && saves == 0 && disk_count == 1 && exists(snapshot_path));

  reset(argv[1], &request); request.server = &server; change_name_during_unpack = TRUE;
  assert(RetryAbsentIMAPFinalDraftSnapshots(&conn, &command, &request, 7));
  assert(send_calls == 1 && saves == 0 && disk_count == 1 && exists(snapshot_path));

  reset(argv[1], &request); request.server = &server; fail_save_before = 1;
  assert(!RetryAbsentIMAPFinalDraftSnapshots(&conn, &command, &request, 7));
  assert(disk_count == 1 && exists(snapshot_path) && exists(local_path));

  reset(argv[1], &request); request.server = &server; fail_save_after = 1;
  assert(!RetryAbsentIMAPFinalDraftSnapshots(&conn, &command, &request, 7));
  assert(disk_count == 0 && exists(snapshot_path) && exists(local_path));

  reset(argv[1], &request); request.server = &server; fail_delete = TRUE;
  assert(!RetryAbsentIMAPFinalDraftSnapshots(&conn, &command, &request, 7));
  assert(saves == 2 && disk_count == 1 && exists(snapshot_path) && exists(local_path));

  reset(argv[1], &request); request.server = &server; fail_delete = TRUE; fail_save_after = 2;
  assert(!RetryAbsentIMAPFinalDraftSnapshots(&conn, &command, &request, 7));
  assert(saves == 2 && disk_count == 1 && exists(snapshot_path) && exists(local_path));

  reset(argv[1], &request); request.server = &server; fail_delete = TRUE; fail_exists = TRUE;
  assert(!RetryAbsentIMAPFinalDraftSnapshots(&conn, &command, &request, 7));
  assert(saves == 2 && disk_count == 1 && exists(snapshot_path));

  reset(argv[1], &request); request.server = &server; disappear = TRUE;
  assert(RetryAbsentIMAPFinalDraftSnapshots(&conn, &command, &request, 7));
  assert(saves == 0 && disk_count == 1 && exists(snapshot_path));

  reset(argv[1], &request); request.server = &server;
  duplicate_mail = mail; duplicate_node.mail = &duplicate_mail; duplicate_node.next = NULL;
  node.next = &duplicate_node;
  assert(RetryAbsentIMAPFinalDraftSnapshots(&conn, &command, &request, 7));
  assert(saves == 0 && disk_count == 1 && exists(snapshot_path));

  reset(argv[1], &request); request.server = &server;
  assert(remove(local_path) == 0);
  assert(!RetryAbsentIMAPFinalDraftSnapshots(&conn, &command, &request, 7));
  assert(saves == 0 && disk_count == 1 && exists(snapshot_path));

  reset(argv[1], &request); request.server = &server;
  assert(remove(snapshot_path) == 0);
  assert(!RetryAbsentIMAPFinalDraftSnapshots(&conn, &command, &request, 7));
  assert(saves == 0 && disk_count == 1 && exists(local_path));

  reset(argv[1], &request); request.server = &server; all_present = TRUE;
  disk_count = 101;
  for (i = 0; i < disk_count; i++) {
    memset(&disk[i], 0, sizeof(disk[i]));
    snprintf(disk[i].filenameKey, sizeof(disk[i].filenameKey), "%012d.001,", i + 1);
    snprintf(disk[i].draftKey, sizeof(disk[i].draftKey), "%012d.002,", i + 1);
    disk[i].phase = IMAP_UPLOAD_CONFIRMED;
    disk[i].revision = 1; disk[i].uidValidity = 7; disk[i].uid = (unsigned long)i + 100;
  }
  assert(RetryAbsentIMAPFinalDraftSnapshots(&conn, &command, &request, 7));
  assert(fetch_calls == 2 && send_calls == 0 && disk_count == 101);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "test.c"
            executable = pathlib.Path(tmp) / "test"
            path.write_text(harness + draft_macros + compare + worker + cleanup + main)
            subprocess.run(["cc", "-std=gnu89", "-Wall", "-Wextra", "-Werror",
                            "-Wdeclaration-after-statement", str(path), "-o", str(executable)],
                           check=True)
            subprocess.run([str(executable), tmp], check=True)


if __name__ == "__main__":
    unittest.main()
