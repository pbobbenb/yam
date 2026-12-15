"""Exercise tracked status changes without an Amiga runtime."""

import pathlib
import subprocess
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


class IMAPLocalStatusTest(unittest.TestCase):
    def test_tracked_changes_are_persisted_before_the_mail_is_changed(self):
        adapter = (ROOT / "src/tcp/imap_status_yam.c").read_text()
        adapter = adapter[adapter.index("static void ReportStatusError("):]
        main_source = (ROOT / "src/YAM_MA.c").read_text()
        status_start = main_source.index("void MA_ChangeMailStatus(")
        status_end = main_source.index("\n///\n/// MA_UpdateMailFile", status_start)
        update_start = main_source.index("BOOL MA_UpdateMailFile(", status_end)
        update_end = main_source.index("\n///\n/// MA_CreateFullList", update_start)
        harness = r'''
#include <assert.h>
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include "imap_status.h"
typedef int BOOL;
typedef long LONG;
#define TRUE 1
#define FALSE 0
#define DOSFALSE 0
#define ERROR_OBJECT_NOT_FOUND ENOENT
#define IMAP_STATUS_FILE ".imap-status"
#define LM_REBUILD 3
#define FOFL_MODIFY 1
#define SFLAG_READ 1
#define SFLAG_NEW 8
#define SFLAG_SENT 64
#define SCHAR_READ 'R'
#define SCHAR_REPLIED 'A'
#define SCHAR_FORWARDED 'F'
#define SCHAR_NEW 'N'
#define SCHAR_SENT 'S'
#define SCHAR_MARKED 'M'
#define SCHAR_ERROR 'E'
#define SCHAR_USERSPAM 'X'
#define SCHAR_AUTOSPAM 'J'
#define SCHAR_HAM 'Y'
#define MSG_CO_IMAP_STATUS_ERROR 1
#define MUIM_MainMailListGroup_RedrawMail 1
#define MUIM_YAMApplication_SetStatusTo 2
#define tr(id) ((id) == 1 ? "%s" : "")
#define ENTER() ((void)0)
#define LEAVE() ((void)0)
#define D(...) ((void)0)
#define E(...) ((void)0)
#define RETURN(x) ((void)(x))
#define setFlag(flags, bit) ((flags) |= (bit))
#define getPERValue(mail) ((mail)->mflags & 7)
#define setPERValue(mail, value) ((mail)->mflags = ((mail)->mflags & ~7U) | (value))
#define hasStatusNew(mail) (((mail)->sflags & SFLAG_NEW) != 0)
#define hasStatusRead(mail) (((mail)->sflags & SFLAG_READ) != 0)
#define hasStatusSent(mail) (((mail)->sflags & SFLAG_SENT) != 0)
#define hasStatusReplied(mail) (((mail)->sflags & 2) != 0)
#define hasStatusForwarded(mail) (((mail)->sflags & 4) != 0)
#define hasStatusMarked(mail) (((mail)->sflags & 256) != 0)
#define hasStatusError(mail) (((mail)->sflags & 512) != 0)
#define hasStatusUserSpam(mail) (((mail)->sflags & 1024) != 0)
#define hasStatusAutoSpam(mail) (((mail)->sflags & 2048) != 0)
#define hasStatusHam(mail) (((mail)->sflags & 4096) != 0)
struct Folder {
  char Fullpath[SIZE_PATHFILE], Name[30];
  int Flags, LoadedMode, New, Unread, Sent;
};
struct Mail {
  struct Folder *Folder;
  unsigned int sflags, mflags;
  int transDate;
  char MailFile[SIZE_MFILE];
};
struct ReadMailData { struct ReadMailData *next; struct Mail *mail; char readFile[SIZE_PATHFILE]; };
#define IterateList(list, type, iter) for ((iter) = *(list); (iter) != NULL; (iter) = (iter)->next)
struct MAStub { struct { void *PG_MAILLIST; } GUI; };
static struct MAStub ma_stub;
static struct { struct MAStub *MA; void *App, *globalSemaphore; struct ReadMailData *readMailDataList; }
  global = {&ma_stub, NULL, NULL, NULL}, *G = &global;
static int main_thread = 1, locked, errors, rename_calls, base64_calls, fail_delete, fail_save;
static int checkpoint_ok = 1;
static int status_required;
static int IsMainThread(void) { return main_thread; }
static void ObtainSemaphore(void *sem) { (void)sem; assert(!locked); locked = 1; }
static void ReleaseSemaphore(void *sem) { (void)sem; assert(locked); locked = 0; }
static void AddPath(char *dst, const char *dir, const char *leaf, size_t size) {
  int n = snprintf(dst, size, "%s/%s", dir, leaf);
  assert(n >= 0 && (size_t)n < size);
}
static int DeleteFile(const char *path) {
  if (fail_delete) { errno = EACCES; return 0; }
  return unlink(path) == 0;
}
static int IoErr(void) { return errno; }
static int Rename(const char *old, const char *new) {
  (void)old; (void)new; rename_calls++; return 1;
}
static size_t strlcpy(char *dst, const char *src, size_t size) {
  size_t len = strlen(src), n = len < size - 1 ? len : size - 1;
  memcpy(dst, src, n); dst[n] = 0; return len;
}
static void base64encode(char **dst, char *src, size_t len) {
  (void)src; (void)len; base64_calls++;
  *dst = malloc(13); assert(*dst); strcpy(*dst, "123456789012");
}
static void ER_NewError(const char *message, const char *folder) {
  assert(message && folder && !locked); errors++;
}
static int IMAPStatusMatchesCheckpoint(const struct Folder *folder, const struct IMAPStatus *status) {
  (void)folder; (void)status; assert(locked); return checkpoint_ok;
}
static int IMAPStatusRequired(const struct Folder *folder) {
  (void)folder; assert(locked); return status_required;
}
static int injectable_save(const char *path, const struct IMAPStatus *status) {
  if (fail_save) return 0;
  return IMAPStatusSave(path, status);
}
#define IMAPStatusSave injectable_save
'''
        stubs = r'''
#undef IMAPStatusSave
static void MA_ExpireIndex(struct Folder *folder) { folder->Flags |= FOFL_MODIFY; }
static void UpdateReadMailDataStatus(struct Mail *mail) { (void)mail; }
static void DoMethod(void *obj, int id, ...) { (void)obj; (void)id; }
static void PushMethodOnStack(void *obj, int n, ...) { (void)obj; (void)n; }
'''
        main = r'''
static void createfile(const char *path) {
  FILE *fh = fopen(path, "w"); assert(fh); assert(fputs("data", fh) >= 0);
  assert(!fclose(fh));
}
static struct IMAPStatus readstatus(const char *path) {
  struct IMAPStatus result = {0};
  assert(IMAPStatusLoad(path, &result) == IMAP_STATUS_OK);
  return result;
}
int main(int argc, char **argv) {
  char path[SIZE_PATHFILE], index[SIZE_PATHFILE], message[SIZE_PATHFILE];
  struct Folder folder = {0}, pop = {0};
  struct Mail mail = {0}, ordinary = {0}, restored = {0};
  struct IMAPStatusEntry entry = {42, SFLAG_NEW, 0, 3, "123456789012.001,N"};
  struct IMAPStatus status = {0}, loaded;
  assert(argc == 2);
  strcpy(folder.Fullpath, argv[1]); strcpy(folder.Name, "INBOX");
  folder.New = folder.Unread = 1;
  mail.Folder = &folder; mail.sflags = SFLAG_NEW; mail.mflags = 3;
  strcpy(mail.MailFile, entry.filename);
  AddPath(path, folder.Fullpath, ".imap-status", sizeof(path));
  AddPath(index, folder.Fullpath, ".index", sizeof(index));
  AddPath(message, folder.Fullpath, mail.MailFile, sizeof(message));
  status.uidValidity = 123; status.entries = &entry; status.count = 1;
  strcpy(status.hostname, "mail"); strcpy(status.username, "user");
  strcpy(status.mailbox, "INBOX");
  assert(IMAPStatusSave(path, &status));
  createfile(index); createfile(message);

  {
    char reserved[SIZE_MFILE];
    assert(IMAPStatusFilenameReserved(&folder, entry.filename) == 1);
    assert(IMAPStatusFilenameReserved(&folder, "123456789012.002,N") == 0);
    assert(IMAPStatusReserveMail(&folder, 43, SFLAG_NEW, "123456789012.002,N",
                                 reserved, sizeof(reserved)));
    assert(!strcmp(reserved, "123456789012.002,N"));
    assert(IMAPStatusFilenameReserved(&folder, reserved) == 1);
    assert(IMAPStatusReserveMail(&folder, 43, 0, "123456789012.003,N",
                                 reserved, sizeof(reserved)));
    assert(!strcmp(reserved, "123456789012.002,N"));
  }

  MA_ChangeMailStatus(&mail, SFLAG_READ, SFLAG_NEW);
  assert(mail.sflags == SFLAG_READ && folder.New == 0 && folder.Unread == 0);
  assert(!rename_calls && access(message, F_OK) == 0 && access(index, F_OK) != 0);
  loaded = readstatus(path);
  assert(loaded.entries[0].localFlags == SFLAG_READ && loaded.entries[0].syncedRead == 0);
  restored.Folder = &folder; strcpy(restored.MailFile, "123456789012.001,n");
  IMAPStatusApplyMail(&loaded, &restored);
  assert(restored.sflags == SFLAG_READ && getPERValue(&restored) == 3);
  IMAPStatusFree(&loaded);

  createfile(index); fail_save = 1;
  MA_ChangeMailStatus(&mail, 0, SFLAG_READ);
  fail_save = 0;
  assert(mail.sflags == SFLAG_READ && folder.Unread == 0 && errors == 1);
  loaded = readstatus(path); assert(loaded.entries[0].localFlags == SFLAG_READ);
  IMAPStatusFree(&loaded);

  createfile(index); fail_delete = 1;
  MA_ChangeMailStatus(&mail, 0, SFLAG_READ);
  fail_delete = 0;
  assert(mail.sflags == SFLAG_READ && folder.Unread == 0 && errors == 2);
  assert(access(index, F_OK) == 0);
  loaded = readstatus(path); assert(loaded.entries[0].localFlags == SFLAG_READ);
  IMAPStatusFree(&loaded);

  folder.LoadedMode = LM_REBUILD;
  MA_ChangeMailStatus(&mail, 0, SFLAG_READ);
  assert(mail.sflags == SFLAG_READ && errors == 3);
  folder.LoadedMode = 0; main_thread = 0;
  assert(IMAPStatusStoreMail(&mail, 0, 3) == IMAP_LOCAL_ERROR && errors == 4);
  main_thread = 1;

  assert(IMAPStatusStoreMail(&mail, SFLAG_READ, 6) == IMAP_LOCAL_TRACKED);
  mail.mflags = 6;
  assert(MA_UpdateMailFile(&mail));
  assert(!rename_calls && !base64_calls);
  loaded = readstatus(path);
  assert(loaded.entries[0].permanent == 6 && loaded.entries[0].syncedRead == 0);
  assert(IMAPStatusSnapshotCurrent(&folder, &loaded));
  assert(IMAPStatusStoreMail(&mail, SFLAG_READ, 7) == IMAP_LOCAL_TRACKED);
  assert(!IMAPStatusSnapshotCurrent(&folder, &loaded) && errors == 5);
  IMAPStatusFree(&loaded);
  checkpoint_ok = 0;
  assert(IMAPStatusStoreMail(&mail, SFLAG_READ, 7) == IMAP_LOCAL_ERROR && errors == 6);
  checkpoint_ok = 1;

  strcpy(pop.Fullpath, argv[1]); strcat(pop.Fullpath, "/other");
  ordinary.Folder = &pop; ordinary.sflags = SFLAG_NEW;
  pop.New = pop.Unread = 1;
  MA_ChangeMailStatus(&ordinary, SFLAG_READ, SFLAG_NEW);
  assert(ordinary.sflags == SFLAG_READ && rename_calls == 1);
  status_required = 1;
  assert(IMAPStatusStoreMail(&ordinary, 0, 0) == IMAP_LOCAL_ERROR && errors == 7);
  status_required = 0;

  ordinary.Folder = &folder; ordinary.sflags = SFLAG_NEW;
  strcpy(ordinary.MailFile, "123456789012.004,N");
  MA_ChangeMailStatus(&ordinary, SFLAG_READ, SFLAG_NEW);
  assert(ordinary.sflags == SFLAG_NEW && rename_calls == 1 && errors == 8);

  loaded = readstatus(path);
  loaded.entries[0].localFlags = 0;
  assert(IMAPStatusSave(path, &loaded));
  IMAPStatusFree(&loaded);
  MA_ChangeMailStatus(&mail, 0, SFLAG_READ);
  assert(mail.sflags == SFLAG_READ && errors == 9);

  createfile(path);
  MA_ChangeMailStatus(&mail, 0, SFLAG_READ);
  assert(mail.sflags == SFLAG_READ && errors == 10);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "test.c"
            executable = pathlib.Path(tmp) / "test"
            path.write_text(harness + adapter + stubs +
                            main_source[update_start:update_end] +
                            main_source[status_start:status_end] + main)
            subprocess.run(
                ["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                 "-I", str(ROOT / "src"), "-I", str(ROOT / "src/tcp"),
                 str(path), str(ROOT / "src/tcp/imap_status.c"), "-o", str(executable)],
                check=True,
            )
            subprocess.run([str(executable), tmp], check=True)


if __name__ == "__main__":
    unittest.main()
