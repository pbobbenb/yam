"""Exercise YAM's folder cleanup with a simulated Amiga directory API."""

import pathlib
import subprocess
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


class IMAPFolderCleanupTest(unittest.TestCase):
    def test_folder_deletion_rechecks_imap_lock_after_confirmation(self):
        source = (ROOT / "src/mui/MainFolderListtree.c").read_text()
        method = source.index("DECLARE(DeleteFolder)")
        confirmation = source.index("if(MUI_Request(", method)
        start = source.index("if(folder->imapEditing || IsIMAPFolderSyncing(folder))",
                             confirmation)
        end = source.index("// check if the folder", start)
        guard = source[start:end]
        harness = r'''
#include <assert.h>
typedef int BOOL;
#define FALSE 0
#define TRUE 1
#define MSG_CO_IMAP_SETTINGS_IN_USE 1
#define tr(x) (x)
struct Folder { int imapEditing; };
static int syncing, errors;
static int IsIMAPFolderSyncing(const struct Folder *folder) { (void)folder; return syncing; }
static void ER_NewError(int message) { assert(message == 1); errors++; }
static int delete_after_confirmation(struct Folder *folder) {
'''
        main = r'''
  return 1;
}
int main(void) {
  struct Folder folder = {0};
  assert(delete_after_confirmation(&folder) && !errors);
  syncing = 1;
  assert(!delete_after_confirmation(&folder) && errors == 1);
  syncing = 0; folder.imapEditing = 1;
  assert(!delete_after_confirmation(&folder) && errors == 2);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            cfile, executable = pathlib.Path(tmp) / "check.c", pathlib.Path(tmp) / "check"
            cfile.write_text(harness + guard + main)
            subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                            str(cfile), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True)

    def test_move_preserves_imap_checkpoints(self):
        source = (ROOT / "src/YAM_FO.c").read_text(encoding="latin-1")
        start = source.index("static const char *const imapSyncFileNames[]")
        end = source.index("/// FO_MoveFolderDir", start)
        move = source[source.index("BOOL FO_MoveFolderDir("):]
        self.assertLess(move.index("CanMoveIMAPSyncFiles(fo, oldfo)"), move.index("BusyBegin("))
        harness = r'''
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include <sys/stat.h>
typedef int BOOL;
#define TRUE 1
#define FALSE 0
#define SIZE_PATHFILE 256
#define IMAP_STATE_FILE ".imap-sync"
#define IMAP_STATE_BACKUP ".imap-sync.bak"
#define IMAP_STATE_TEMP ".imap-sync.tmp"
#define IMAP_UID_MAP_FILE ".imap-uid-map"
#define IMAP_UID_MAP_BACKUP ".imap-uid-map.bak"
#define IMAP_UID_MAP_TEMP ".imap-uid-map.tmp"
#define IMAP_UPLOAD_FILE ".imap-upload"
#define IMAP_UPLOAD_BACKUP ".imap-upload.bak"
#define IMAP_UPLOAD_TEMP ".imap-upload.tmp"
#define IMAP_DRAFT_UPLOAD_FILE ".imap-draft-upload"
#define IMAP_DRAFT_UPLOAD_BACKUP ".imap-draft-upload.bak"
#define IMAP_DRAFT_UPLOAD_TEMP ".imap-draft-upload.tmp"
#define IMAP_DRAFT_SNAPSHOT_MARKER ".imd-present"
#define IMAP_DRAFT_SNAPSHOT_INTENT ".imd-pending"
#define DOSFALSE 0
#define W(...) ((void)0)
struct Folder { const char *Fullpath; };
static int fail_rename;
static char *AddPath(char *out, const char *dir, const char *name, size_t size) {
  int n = snprintf(out, size, "%s/%s", dir, name);
  return n < 0 || (size_t)n >= size ? NULL : out;
}
static BOOL FileExists(const char *path) {
  FILE *fh = fopen(path, "rb"); if (fh) { fclose(fh); return TRUE; } return FALSE;
}
static BOOL RenameFile(const char *old, const char *new) {
  assert(!strncmp(old, "old/", 4) && !strncmp(new, "new/", 4));
  assert(!strcmp(old + 4, new + 4)); return !fail_rename && rename(old, new) == 0;
}
static BOOL CopyFile(const char *a, FILE *b, const char *c, FILE *d) {
  char buf[64]; size_t n; FILE *in;
  assert(a == NULL && d == NULL); in = fopen(c, "rb"); if (!in) return FALSE;
  while ((n = fread(buf, 1, sizeof(buf), in)) > 0) if (fwrite(buf, 1, n, b) != n) break;
  n = !ferror(in) && !ferror(b); fclose(in); return (BOOL)n;
}
static int DeleteFile(const char *path) { return remove(path) == 0; }
static void put(const char *name) { FILE *f = fopen(name, "wb"); assert(f); fputs("checkpoint", f); fclose(f); }
'''
        main = r'''
int main(void) {
  struct Folder old = { "old" }, new = { "new" };
  assert(!mkdir("old", 0700) && !mkdir("new", 0700));
  put("old/.imd-present");
  assert(!CanMoveIMAPSyncFiles(&new, &old));
  assert(!MoveIMAPSyncFiles(&new, &old));
  assert(DeleteFile("old/.imd-present"));
  put("old/.imd-pending");
  assert(!CanMoveIMAPSyncFiles(&new, &old));
  assert(DeleteFile("old/.imd-pending"));
  put("old/.imap-sync"); put("old/.imap-sync.bak");
  put("old/.imap-uid-map"); put("old/.imap-uid-map.bak");
  put("old/.imap-upload"); put("old/.imap-upload.bak");
  put("old/.imap-draft-upload"); put("old/.imap-draft-upload.bak");
  assert(MoveIMAPSyncFiles(&new, &old));
  assert(FileExists("new/.imap-sync") && FileExists("new/.imap-sync.bak"));
  assert(FileExists("new/.imap-uid-map") && FileExists("new/.imap-uid-map.bak"));
  assert(FileExists("new/.imap-upload") && FileExists("new/.imap-upload.bak"));
  assert(FileExists("new/.imap-draft-upload") && FileExists("new/.imap-draft-upload.bak"));
  assert(!FileExists("old/.imap-sync"));
  fail_rename = 1; put("old/.imap-sync.tmp"); put("old/.imap-uid-map.tmp"); put("old/.imap-upload.tmp");
  put("old/.imap-draft-upload.tmp");
  assert(MoveIMAPSyncFiles(&new, &old));
  assert(FileExists("new/.imap-sync.tmp") && !FileExists("old/.imap-sync.tmp"));
  assert(FileExists("new/.imap-uid-map.tmp") && !FileExists("old/.imap-uid-map.tmp"));
  assert(FileExists("new/.imap-upload.tmp") && !FileExists("old/.imap-upload.tmp"));
  assert(FileExists("new/.imap-draft-upload.tmp") && !FileExists("old/.imap-draft-upload.tmp"));
  put("old/.imap-sync");
  assert(!CanMoveIMAPSyncFiles(&new, &old));
  assert(!MoveIMAPSyncFiles(&new, &old) && FileExists("old/.imap-sync"));
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            cfile, executable = pathlib.Path(tmp) / "check.c", pathlib.Path(tmp) / "check"
            cfile.write_text(harness + source[start:end] + main)
            subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                            str(cfile), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], cwd=tmp, check=True)

    def test_folder_deletion_failure_is_reported(self):
        source = (ROOT / "src/mui/MainFolderListtree.c").read_text()
        start = source.index("        if(DeleteMailDir(folder->Fullpath, FALSE) == TRUE)")
        end = source.index("\n      }\n    }\n    break;", start)
        harness = r'''
#include <assert.h>
#include <string.h>
typedef int BOOL;
#define TRUE 1
#define FALSE 0
#define DBF_FOLDER 0
#define MSG_ER_DELETE_FOLDER_DIRECTORY 42
#define tr(id) (id)
#define W(...) ((void)0)
struct Folder { const char *Fullpath; };
static int delete_result, errors;
static BOOL DeleteMailDir(const char *path, BOOL root) {
  assert(!strcmp(path, "account/inbox") && root == FALSE);
  return delete_result;
}
static void ER_NewError(int message, const char *path) {
  assert(message == 42 && !strcmp(path, "account/inbox"));
  errors++;
}
static int delete_folder(struct Folder *folder) {
  BOOL cleanup_account_dir = FALSE;
'''
        main = r'''
  return cleanup_account_dir;
}
int main(void) {
  struct Folder folder = { "account/inbox" };
  delete_result = TRUE;
  assert(delete_folder(&folder) && errors == 0);
  delete_result = FALSE;
  assert(!delete_folder(&folder) && errors == 1);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            cfile, executable = pathlib.Path(tmp) / "check.c", pathlib.Path(tmp) / "check"
            cfile.write_text(harness + source[start:end] + main)
            subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                            str(cfile), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True)

    def test_account_directory_is_persisted_in_folder_config(self):
        source = (ROOT / "src/YAM_FO.c").read_text(encoding="latin-1")
        load_start = source.index('else if(stricmp(buf, "IMAPAccountDir")')
        load_end = source.index("\n", load_start)
        load = source[load_start:load_end].replace("else if", "if", 1)
        save_start = source.index("    if(fo->imapAccountDir[0]")
        save_end = source.index('    if(fo->imapIconType', save_start)
        harness = r'''
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include <strings.h>
#define stricmp strcasecmp
struct Folder { char imapAccountDir[108]; };
static size_t strlcpy(char *dst, const char *src, size_t size) {
  size_t len = strlen(src), n = len < size - 1 ? len : size - 1;
  memcpy(dst, src, n); dst[n] = 0; return len;
}
static void save(FILE *fh, const struct Folder *fo) {
'''
        helpers = "\n}\nstatic void load(struct Folder *fo, const char *buf, const char *value) {\n"
        main = r'''
}
int main(void) {
  struct Folder a = {""}, b = {""};
  char line[256], key[128], value[128];
  FILE *fh = tmpfile(); assert(fh);
  save(fh, &a); assert(ftell(fh) == 0);
  strcpy(a.imapAccountDir, "Account name"); save(fh, &a);
  rewind(fh); assert(fgets(line, sizeof(line), fh));
  assert(sscanf(line, "%127s = %127[^\n]", key, value) == 2);
  load(&b, key, value); assert(!strcmp(b.imapAccountDir, "Account name"));
  fclose(fh); return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            cfile, executable = pathlib.Path(tmp) / "check.c", pathlib.Path(tmp) / "check"
            cfile.write_text(harness + source[save_start:save_end] + helpers + load + main)
            subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                            str(cfile), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True)

    def test_removing_group_preserves_legacy_mailbox_ownership(self):
        source = (ROOT / "src/mui/MainFolderListtree.c").read_text()
        start = source.index("static BOOL RememberIMAPAccountDir(")
        end = source.index("\n// Delete only the empty account", start)
        harness = r'''
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include <strings.h>
typedef int BOOL;
#define TRUE 1
#define FALSE 0
#define SIZE_FILE 108
#define strnicmp strncasecmp
struct Folder { int group; char Path[256], imapAccountDir[SIZE_FILE]; };
struct FolderNode { struct FolderNode *next; struct Folder *folder; };
static struct { struct FolderNode *folders; } global, *G = &global;
#define isGroupFolder(f) ((f)->group)
#define ForEachFolderNode(list, node) for ((node) = (list); (node); (node) = (node)->next)
#define LockFolderListShared(list) ((void)(list))
#define UnlockFolderList(list) ((void)(list))
static size_t strlcpy(char *dst, const char *src, size_t size) {
  size_t len = strlen(src), n = len < size - 1 ? len : size - 1;
  memcpy(dst, src, n); dst[n] = 0; return len;
}
static int fail_save, saves;
static BOOL FO_SaveConfig(struct Folder *folder) {
  (void)folder; saves++; return !fail_save;
}
'''
        main = r'''
int main(void) {
  struct Folder group = {1, "", "Account"}, a = {0, "Account/INBOX", ""};
  struct Folder b = {0, "Account2/INBOX", ""};
  struct FolderNode second = {NULL, &b}, first = {&second, &a};
  G->folders = &first;
  fail_save = 1;
  assert(!RememberIMAPAccountDir(&group) && !a.imapAccountDir[0]);
  fail_save = 0;
  assert(RememberIMAPAccountDir(&group));
  assert(!strcmp(a.imapAccountDir, "Account") && !b.imapAccountDir[0] && saves == 2);
  assert(RememberIMAPAccountDir(&group) && saves == 2);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            cfile, executable = pathlib.Path(tmp) / "check.c", pathlib.Path(tmp) / "check"
            cfile.write_text(harness + source[start:end] + main)
            subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                            str(cfile), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True)

    def test_removes_only_empty_account_directories(self):
        source = (ROOT / "src/mui/MainFolderListtree.c").read_text()
        start = source.index("static void DeleteEmptyIMAPAccountDir(")
        end = source.index("\n/* Overloaded Methods */", start)
        harness = r'''
#include <assert.h>
#include <errno.h>
#include <stdio.h>
#include <string.h>
#include <strings.h>
#include <unistd.h>
typedef long LONG;
#define SIZE_PATHFILE 4096
#define DOSFALSE 0
#define ERROR_DIRECTORY_NOT_EMPTY ENOTEMPTY
#define ERROR_OBJECT_NOT_FOUND ENOENT
#define DBF_FOLDER 0
#define W(...) ((void)0)
#define strnicmp strncasecmp
struct Folder { int group; char Path[256], imapAccountDir[108]; };
struct FolderNode { struct FolderNode *next; struct Folder *folder; };
static struct { struct FolderNode *folders; } global, *G = &global;
static const char *root;
#define isGroupFolder(f) ((f)->group)
#define ForEachFolderNode(list, node) for ((node) = (list); (node); (node) = (node)->next)
#define LockFolderListShared(list) ((void)(list))
#define UnlockFolderList(list) ((void)(list))
static void BuildFolderPath(char *out, const char *dir, size_t size) {
  snprintf(out, size, "%s/%s", root, dir);
}
static int DeleteFile(const char *path) { return rmdir(path) == 0; }
static LONG IoErr(void) { return errno; }
'''
        main = r'''
int main(int argc, char **argv) {
  struct Folder folder = {0}, group = {0};
  struct FolderNode node = { NULL, &group };
  assert(argc == 4); root = argv[1];
  if (!strcmp(argv[2], "group")) {
    folder.group = 1;
    strcpy(folder.imapAccountDir, argv[3]);
  } else {
    snprintf(folder.Path, sizeof(folder.Path), "%s/INBOX", argv[3]);
    if (!strcmp(argv[2], "saved")) strcpy(folder.imapAccountDir, argv[3]);
    else if (!strcmp(argv[2], "legacy")) {
      group.group = 1; strcpy(group.imapAccountDir, argv[3]); G->folders = &node;
    } else if (!strcmp(argv[2], "mismatch")) strcpy(folder.imapAccountDir, "other");
  }
  DeleteEmptyIMAPAccountDir(&folder);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            cfile, executable = root / "check.c", root / "check"
            cfile.write_text(harness + source[start:end] + main)
            subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                            str(cfile), "-o", str(executable)], check=True)
            account = root / "Account"
            for mode in ("saved", "legacy", "group"):
                account.mkdir()
                subprocess.run([str(executable), tmp, mode, "Account"], check=True)
                self.assertFalse(account.exists(), mode)
            account.mkdir()
            keep = account / "unknown"
            keep.write_text("keep")
            for mode in ("saved", "legacy", "group"):
                subprocess.run([str(executable), tmp, mode, "Account"], check=True)
                self.assertTrue(keep.exists(), mode)
            keep.unlink()
            subprocess.run([str(executable), tmp, "mismatch", "Account"], check=True)
            self.assertTrue(account.exists())
            subprocess.run([str(executable), tmp, "group", ".."], check=True)
            self.assertTrue(root.exists())

    def test_removes_checkpoints_but_preserves_unknown_files(self):
        source = (ROOT / "src/YAM_UT.c").read_text()
        start = source.index("BOOL DeleteMailDir(")
        end = source.index("\n}", start) + 2
        header = (ROOT / "src/tcp/imap.h").read_text()
        constants = "\n".join(
            line for line in header.splitlines()
            if line.startswith(("#define IMAP_STATE_", "#define IMAP_UID_MAP_",
                                "#define IMAP_UPLOAD_", "#define IMAP_DRAFT_UPLOAD_"))
        )
        constants += "\n" + "\n".join(
            line for line in header.splitlines() if line.startswith("#define IMAP_DRAFT_SNAPSHOT_")
        )
        imap = (ROOT / "src/tcp/imap.c").read_text()
        start_name = imap.index("BOOL IsIMAPDraftSnapshotName(")
        name_check = imap[start_name:imap.index("BOOL QueueIMAPDraftSnapshot(", start_name)]
        harness = r'''
#include <ctype.h>
#include <dirent.h>
#include <stdio.h>
#include <string.h>
#include <strings.h>
#include <unistd.h>
typedef int BOOL;
typedef long LONG;
typedef unsigned long ULONG;
typedef void *APTR;
#define TRUE 1
#define FALSE 0
#define SIZE_PATHFILE 4096
#define EX_StringName 0
#define EX_DataFields 0
#define EXF_TYPE 0
#define EXF_NAME 0
#define EX_DoCurrentDir 0
#define TAG_DONE 0
#define ERROR_NO_MORE_ENTRIES 232
#define ENTER()
#define RETURN(x)
#define W(...) ((void)0)
#define E(...) ((void)0)
#define DBF_FOLDER 0
#define stricmp strcasecmp
#define strnicmp strncasecmp
struct ExamineData { const char *Name; int isdir; };
#define EXD_IS_DIRECTORY(ed) ((ed)->isdir)
static int last_error;
static APTR ObtainDirContextTags(int tag, ULONG name, ...) {
  (void)tag; return opendir((const char *)name);
}
static struct ExamineData *ExamineDir(APTR context) {
  static struct ExamineData data;
  struct dirent *entry;
  do { entry = readdir(context); }
  while (entry && (!strcmp(entry->d_name, ".") || !strcmp(entry->d_name, "..")));
  if (!entry) { last_error = ERROR_NO_MORE_ENTRIES; return NULL; }
  data.Name = entry->d_name; data.isdir = entry->d_type == DT_DIR;
  return &data;
}
static void ReleaseDirContext(APTR context) { closedir(context); }
static LONG IoErr(void) { return last_error; }
static char *AddPath(char *out, const char *dir, const char *name, size_t size) {
  snprintf(out, size, "%s/%s", dir, name); return out;
}
static BOOL isValidMailFile(const char *name) { return !strcmp(name, "message"); }
static BOOL IsFolderDir(const char *name) { (void)name; return FALSE; }
static BOOL DeleteFile(const char *name) {
  return unlink(name) == 0 || rmdir(name) == 0;
}
'''
        main = r'''
int main(int argc, char **argv) {
  if (argc != 2) return 2;
  return DeleteMailDir(argv[1], FALSE) ? 0 : 1;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            cfile, executable = root / "check.c", root / "check"
            cfile.write_text(harness + constants + "\n" + name_check + source[start:end] + main)
            subprocess.run(
                ["cc", "-D_DEFAULT_SOURCE", "-std=c99", "-Wall", "-Wextra", "-Werror",
                 str(cfile), "-o", str(executable)], check=True,
            )
            mailbox = root / "mailbox"
            mailbox.mkdir()
            for name in (".imap-sync", ".imap-sync.bak", ".imap-sync.tmp",
                         ".imap-uid-map", ".imap-uid-map.bak", ".imap-uid-map.tmp",
                         ".imap-upload", ".imap-upload.bak", ".imap-upload.tmp",
                         ".imap-draft-upload", ".imap-draft-upload.bak", ".imap-draft-upload.tmp",
                         ".imd-12345678abcd.001,", ".imd.tmp", ".imd-present", ".imd-pending",
                         ".fconfig", ".index", "message"):
                (mailbox / name).write_text("data")
            subprocess.run([str(executable), str(mailbox)], check=True)
            self.assertFalse(mailbox.exists())

            mailbox.mkdir()
            unknown = mailbox / ".imap-sync-extra"
            unknown.write_text("keep")
            self.assertNotEqual(subprocess.run([str(executable), str(mailbox)]).returncode, 0)
            self.assertTrue(unknown.exists())


if __name__ == "__main__":
    unittest.main()
