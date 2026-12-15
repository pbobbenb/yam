"""Verify that tracked IMAP sync only initializes fresh, empty local folders."""

import pathlib
import subprocess
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


class IMAPTrackingPrepareTest(unittest.TestCase):
    def test_prepare_creates_only_matching_empty_tracking_state(self):
        source = (ROOT / "src/tcp/imap.c").read_text()
        start = source.index("static BOOL IMAPFolderHasNoMessages(")
        end = source.index("\nstatic BOOL IMAPMailIsLoaded", start)
        harness = r'''
#include <assert.h>
#include <ctype.h>
#include <errno.h>
#include <stdio.h>
#include <string.h>
#include <strings.h>
#include <unistd.h>
#include "imap_status.h"

typedef int BOOL;
typedef void *APTR;
typedef long IPTR;
typedef long LONG;
#define TRUE 1
#define FALSE 0
#define IMAP_STATUS_FILE ".imap-status"
#define IMAP_DOWNLOAD_PREFIX ".imap-download-"
#define IMAP_TRACK_ERROR 0
#define IMAP_TRACK_READY 1
#define MSG_CO_IMAP_TRACKING_UNAVAILABLE 1
#define MSG_CO_IMAP_STATUS_ERROR 2
#define EX_StringName 1
#define EX_DataFields 2
#define EXF_TYPE 1
#define EXF_NAME 2
#define TAG_DONE 0
#define ERROR_NO_MORE_ENTRIES 232
#define EXD_IS_FILE(data) 1
#define isValidMailFile(file) (!(strlen(file) < 17 || (file)[12] != '.' || (file)[16] != ',' || !isdigit((file)[13])))
#define ObtainDirContextTags(...) ((void *)1)
#define tr(id) ((id) == 1 ? "%s" : "%s")
#define strnicmp strncasecmp
struct MailServerNode { char hostname[SIZE_HOST], username[SIZE_USERID]; };
struct Folder { char Fullpath[SIZE_PATHFILE], Name[32]; unsigned long Total; };
struct IMAPSyncState {
  unsigned long uidValidity, lastUID;
  int version;
  char mailbox[SIZE_PATHFILE], hostname[SIZE_HOST], username[SIZE_USERID];
};
struct IMAPTrackingRequest {
  int action;
  struct Folder *folder;
  const struct MailServerNode *server;
  const char *mailbox;
  unsigned long uidValidity, uid;
  unsigned int flags;
  BOOL markAsNew;
};
struct ExamineData { char Name[64]; };
static struct { void *globalSemaphore; } global, *G = &global;
static struct IMAPSyncState disk;
static int locked, remnant, saves, errors, dir_error;
static struct ExamineData examined;
static size_t strlcpy(char *dst, const char *src, size_t size) {
  size_t len = strlen(src), n = len < size - 1 ? len : size - 1;
  memcpy(dst, src, n); dst[n] = 0; return len;
}
static void AddPath(char *dst, const char *dir, const char *file, size_t size) {
  int n = snprintf(dst, size, "%s/%s", dir, file);
  assert(n >= 0 && (size_t)n < size);
}
static void ObtainSemaphore(void *sem) { (void)sem; assert(!locked); locked = 1; }
static void ReleaseSemaphore(void *sem) { (void)sem; assert(locked); locked = 0; }
static BOOL IsMainThread(void) { return TRUE; }
static BOOL MA_GetIndex(struct Folder *folder) { (void)folder; return TRUE; }
static BOOL LoadIMAPSyncState(const struct MailServerNode *server, const char *mailbox,
    const struct Folder *folder, struct IMAPSyncState *state) {
  (void)folder; *state = disk;
  if (state->version == 0) {
    strlcpy(state->hostname, server->hostname, sizeof(state->hostname));
    strlcpy(state->username, server->username, sizeof(state->username));
    strlcpy(state->mailbox, mailbox, sizeof(state->mailbox));
  }
  return TRUE;
}
static BOOL SaveIMAPSyncState(const struct IMAPSyncState *state, const struct Folder *folder) {
  (void)folder; assert(state->version == 2); disk = *state; saves++; return TRUE;
}
static void ER_NewError(const char *text, const char *name) {
  assert(text && name && !locked); errors++;
}
'''
        harness = harness.replace("APTR context;", "void *context;")
        harness += r'''
static struct ExamineData *ExamineDir(void *context) {
  (void)context;
  if (remnant) {
    remnant = 0;
    strcpy(examined.Name, ".imap-download-77");
    return &examined;
  }
  dir_error = ERROR_NO_MORE_ENTRIES;
  return NULL;
}
static LONG IoErr(void) { return dir_error; }
static void ReleaseDirContext(void *context) { (void)context; }
'''
        main = r'''
int main(int argc, char **argv) {
  struct MailServerNode server = {"mail", "user"};
  struct Folder folder = {0};
  struct IMAPTrackingRequest request = {0};
  struct IMAPStatus loaded = {0};
  struct IMAPStatusEntry entry = {1, 0, 0, 0, "123456789012.001,N"};
  char path[SIZE_PATHFILE];
  assert(argc == 2);
  assert(strlcpy(folder.Fullpath, argv[1], sizeof(folder.Fullpath)) < sizeof(folder.Fullpath));
  strcpy(folder.Name, "INBOX");
  request.folder = &folder; request.server = &server;
  request.mailbox = "INBOX"; request.uidValidity = 123;
  AddPath(path, folder.Fullpath, IMAP_STATUS_FILE, sizeof(path));

  assert(IMAPPrepareTracking(&request) == IMAP_TRACK_READY);
  assert(disk.version == 2 && disk.uidValidity == 123 && disk.lastUID == 0 && saves == 1);
  assert(IMAPStatusLoad(path, &loaded) == IMAP_STATUS_OK && loaded.count == 0);
  assert(IMAPStatusMatchesMailbox(&loaded, "mail", "user", "INBOX", 123));
  IMAPStatusFree(&loaded);
  assert(IMAPPrepareTracking(&request) == IMAP_TRACK_READY && saves == 1);

  assert(remove(path) == 0);
  disk.version = 2;
  assert(IMAPPrepareTracking(&request) == IMAP_TRACK_ERROR && saves == 1);

  disk.version = 1; disk.uidValidity = 123;
  assert(IMAPPrepareTracking(&request) == IMAP_TRACK_ERROR && saves == 1);
  assert(errors == 2);

  disk.version = 0; disk.uidValidity = disk.lastUID = 0;
  memset(&loaded, 0, sizeof(loaded));
  loaded.uidValidity = 123;
  strcpy(loaded.hostname, "mail"); strcpy(loaded.username, "user");
  strcpy(loaded.mailbox, "INBOX"); loaded.entries = &entry; loaded.count = 1;
  assert(IMAPStatusSave(path, &loaded));
  assert(IMAPPrepareTracking(&request) == IMAP_TRACK_ERROR && saves == 1);
  assert(errors == 3);

  assert(remove(path) == 0);
  memset(&disk, 0, sizeof(disk));
  remnant = 1;
  assert(IMAPPrepareTracking(&request) == IMAP_TRACK_ERROR && saves == 1);
  folder.Total = 1;
  assert(IMAPPrepareTracking(&request) == IMAP_TRACK_ERROR && saves == 1);
  assert(errors == 5 && locked == 0);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "test.c"
            executable = pathlib.Path(tmp) / "test"
            path.write_text(
                harness + source[start:end] + main
            )
            subprocess.run(
                ["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                 "-I", str(ROOT / "src"), "-I", str(ROOT / "src/tcp"), str(path),
                 str(ROOT / "src/tcp/imap_status.c"), "-o", str(executable)],
                check=True,
            )
            subprocess.run([str(executable), tmp], check=True)


if __name__ == "__main__":
    unittest.main()
