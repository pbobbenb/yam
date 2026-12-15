"""Exercise YAM's folder cleanup with a simulated Amiga directory API."""

import pathlib
import subprocess
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


class IMAPFolderCleanupTest(unittest.TestCase):
    def test_removes_checkpoints_but_preserves_unknown_files(self):
        source = (ROOT / "src/YAM_UT.c").read_text()
        start = source.index("BOOL DeleteMailDir(")
        end = source.index("\n}", start) + 2
        header = (ROOT / "src/tcp/imap.h").read_text()
        constants = "\n".join(
            line for line in header.splitlines()
            if line.startswith(("#define IMAP_STATE_", "#define IMAP_STATUS_", "#define IMAP_DOWNLOAD_"))
        )
        harness = r'''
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
            cfile.write_text(harness + constants + "\n" + source[start:end] + main)
            subprocess.run(
                ["cc", "-D_DEFAULT_SOURCE", "-std=c99", "-Wall", "-Wextra", "-Werror",
                 str(cfile), "-o", str(executable)], check=True,
            )
            mailbox = root / "mailbox"
            mailbox.mkdir()
            for name in (".imap-sync", ".imap-sync.bak", ".imap-sync.tmp",
                         ".imap-status", ".imap-status.bak", ".imap-status.tmp",
                         ".imap-download-77",
                         ".fconfig", ".index", "message"):
                (mailbox / name).write_text("data")
            subprocess.run([str(executable), str(mailbox)], check=True)
            self.assertFalse(mailbox.exists())

            mailbox.mkdir()
            unknown = mailbox / ".imap-status-extra"
            unknown.write_text("keep")
            self.assertNotEqual(subprocess.run([str(executable), str(mailbox)]).returncode, 0)
            self.assertTrue(unknown.exists())


if __name__ == "__main__":
    unittest.main()
