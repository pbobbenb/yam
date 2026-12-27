"""Exercise safe local draft replacement and interrupted-save recovery."""

import pathlib
import subprocess
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


class DraftSaveTest(unittest.TestCase):
    def test_replacement_failures_and_recovery(self):
        source = (ROOT / "src/YAM_MAf.c").read_text(encoding="latin-1")
        code = source[source.index('static BOOL DraftSaveFileExists('):
                      source.index('/// MA_LoadIndex')]
        header = (ROOT / "src/YAM_mainFolder.h").read_text(encoding="latin-1")
        draft_macros = "\n".join(line for line in header.splitlines()
                                 if line.startswith("#define DRAFT_SAVE_")) + "\n"
        utilities = (ROOT / "src/YAM_utilities.h").read_text(encoding="latin-1")
        filename_macro = next(line for line in utilities.splitlines()
                              if line.startswith("#define isValidMailFile("))
        harness = r'''
#define _POSIX_C_SOURCE 200809L
#include <assert.h>
#include <ctype.h>
#include <dirent.h>
#include <errno.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>
typedef int BOOL;
typedef int BPTR;
typedef long LONG;
typedef intptr_t IPTR;
typedef void *APTR;
#define TRUE 1
#define FALSE 0
#define DOSFALSE 0
#define ACCESS_READ 0
#define ERROR_OBJECT_NOT_FOUND 205
#define ERROR_NO_MORE_ENTRIES 232
#define EX_StringName 1
#define EX_DataFields 2
#define EXF_TYPE 1
#define EXF_NAME 2
#define TAG_DONE 0
#define SIZE_MFILE 30
#define SIZE_PATHFILE 512
#define EXD_IS_FILE(ed) ((void)(ed), 1)
#define W(...) ((void)0)
struct Folder { char Fullpath[SIZE_PATHFILE]; };
struct ExamineData { const char *Name; };
static int last_error, rename_calls, fail_rename, fail_restore, fail_delete_index;
static unsigned long unique_id = 1;
static int IoErr(void) { return last_error; }
static BPTR Lock(const char *path, int mode) {
  struct stat st; (void)mode;
  if (stat(path, &st) == 0) return 1;
  last_error = errno == ENOENT ? ERROR_OBJECT_NOT_FOUND : 999;
  return 0;
}
static void UnLock(BPTR lock) { (void)lock; }
static int DeleteFile(const char *path) {
  const char *name = strrchr(path, '/');
  if (fail_delete_index && name && !strcmp(name + 1, ".index")) return 0;
  return unlink(path) == 0;
}
static int Rename(const char *from, const char *to) {
  struct stat st;
  rename_calls++;
  if (rename_calls == fail_rename || (fail_restore && rename_calls == 3) ||
      stat(to, &st) == 0) return 0;
  return rename(from, to) == 0;
}
static unsigned long GetUniqueID(void) { return unique_id++; }
static char *FilePart(char *path) {
  char *slash = strrchr(path, '/'); return slash ? slash + 1 : path;
}
static char *AddPath(char *out, const char *dir, const char *name, size_t size) {
  int n = snprintf(out, size, "%s/%s", dir, name);
  return n >= 0 && (size_t)n < size ? out : NULL;
}
static size_t strlcpy(char *out, const char *in, size_t size) {
  size_t len = strlen(in), count = len < size - 1 ? len : size - 1;
  memcpy(out, in, count); out[count] = 0; return len;
}
static APTR ObtainDirContextTags(int tag, IPTR path, ...) {
  (void)tag; return opendir((const char *)path);
}
static struct ExamineData *ExamineDir(APTR context) {
  static struct ExamineData ed;
  struct dirent *entry;
  errno = 0; entry = readdir(context);
  if (!entry) {
    last_error = errno ? 999 : ERROR_NO_MORE_ENTRIES;
    return NULL;
  }
  ed.Name = entry->d_name;
  return &ed;
}
static void ReleaseDirContext(APTR context) { closedir(context); }
'''
        main = r'''
static void put(const char *path, const char *contents) {
  FILE *f = fopen(path, "w"); assert(f);
  assert(fputs(contents, f) >= 0 && fclose(f) == 0);
}
static void expect(const char *path, const char *contents) {
  char buffer[128]; FILE *f = fopen(path, "r"); assert(f);
  assert(fgets(buffer, sizeof(buffer), f) && !strcmp(buffer, contents));
  assert(fclose(f) == 0);
}
int main(int argc, char **argv) {
  struct Folder folder;
  char target[SIZE_PATHFILE], backup[SIZE_PATHFILE], temp[SIZE_PATHFILE], index[SIZE_PATHFILE];
  FILE *f;
  assert(argc == 2);
  strlcpy(folder.Fullpath, argv[1], sizeof(folder.Fullpath));
  assert(AddPath(target, folder.Fullpath, "abcdefghijkl.001,N", sizeof(target)));
  assert(AddPath(backup, folder.Fullpath, ".yb-abcdefghijkl.001,N", sizeof(backup)));
  assert(AddPath(index, folder.Fullpath, ".index", sizeof(index)));
  put(target, "old"); put(index, "index");

  f = MA_OpenDraftSave(&folder, target, TRUE, temp, sizeof(temp)); assert(f);
  assert(fputs("new", f) >= 0 && fclose(f) == 0);
  expect(target, "old");
  assert(MA_CommitDraftSave(&folder, target, temp, TRUE));
  expect(target, "new");
  assert(access(backup, F_OK) != 0 && access(index, F_OK) != 0);

  f = MA_OpenDraftSave(&folder, target, TRUE, temp, sizeof(temp)); assert(f);
  assert(fputs("incomplete", f) >= 0 && fclose(f) == 0 && DeleteFile(temp));
  expect(target, "new");

  f = MA_OpenDraftSave(&folder, target, TRUE, temp, sizeof(temp)); assert(f);
  assert(fputs("replacement", f) >= 0 && fclose(f) == 0);
  rename_calls = 0; fail_rename = 2;
  assert(!MA_CommitDraftSave(&folder, target, temp, TRUE));
  expect(target, "new");
  assert(access(backup, F_OK) != 0 && access(temp, F_OK) != 0);
  fail_rename = 0;

  f = MA_OpenDraftSave(&folder, target, TRUE, temp, sizeof(temp)); assert(f);
  assert(fputs("replacement", f) >= 0 && fclose(f) == 0);
  rename_calls = 0; fail_rename = 1;
  assert(!MA_CommitDraftSave(&folder, target, temp, TRUE));
  expect(target, "new"); expect(temp, "replacement");
  assert(access(backup, F_OK) != 0 && DeleteFile(temp));
  fail_rename = 0;

  f = MA_OpenDraftSave(&folder, target, TRUE, temp, sizeof(temp)); assert(f);
  assert(fputs("replacement", f) >= 0 && fclose(f) == 0);
  rename_calls = 0; fail_rename = 2; fail_restore = 1;
  assert(!MA_CommitDraftSave(&folder, target, temp, TRUE));
  assert(access(target, F_OK) != 0);
  expect(backup, "new"); expect(temp, "replacement");
  fail_rename = fail_restore = 0;
  assert(RecoverDraftSaves(&folder));
  expect(target, "new"); expect(temp, "replacement");
  assert(DeleteFile(temp));

  put(index, "index");
  f = MA_OpenDraftSave(&folder, target, TRUE, temp, sizeof(temp)); assert(f);
  assert(fputs("replacement", f) >= 0 && fclose(f) == 0);
  fail_delete_index = 1;
  assert(!MA_CommitDraftSave(&folder, target, temp, TRUE));
  expect(target, "new"); expect(index, "index");
  fail_delete_index = 0; assert(DeleteFile(temp));

  put(temp, "unfinished"); rename_calls = 0;
  assert(Rename(target, backup));
  assert(RecoverDraftSaves(&folder));
  expect(target, "new"); expect(temp, "unfinished");
  assert(access(backup, F_OK) != 0 && access(index, F_OK) != 0);
  assert(DeleteFile(temp));

  put(index, "index");
  assert(Rename(target, backup)); put(target, "installed");
  fail_delete_index = 1;
  assert(!RecoverDraftSaves(&folder));
  expect(target, "installed"); expect(backup, "new");
  fail_delete_index = 0;
  assert(RecoverDraftSaves(&folder));
  expect(target, "installed");
  assert(access(backup, F_OK) != 0 && access(index, F_OK) != 0);

  assert(!MA_OpenDraftSave(&folder, target, FALSE, temp, sizeof(temp)));
  expect(target, "installed");
  assert(DeleteFile(target));
  f = MA_OpenDraftSave(&folder, target, FALSE, temp, sizeof(temp)); assert(f);
  assert(fputs("first draft", f) >= 0 && fclose(f) == 0);
  assert(MA_CommitDraftSave(&folder, target, temp, FALSE));
  expect(target, "first draft");
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "draft-save.c"
            executable = pathlib.Path(tmp) / "draft-save"
            folder = pathlib.Path(tmp) / "mail"
            folder.mkdir()
            path.write_text(harness + filename_macro + "\n" + draft_macros + code + main)
            subprocess.run(["cc", "-std=gnu89", "-Wall", "-Wextra", "-Werror",
                            "-Wdeclaration-after-statement", str(path), "-o", str(executable)], check=True)
            subprocess.run([str(executable), str(folder)], check=True)

    def test_compose_installs_only_after_successful_close(self):
        source = (ROOT / "src/mui/WriteWindow.c").read_text()
        start = source.index("        if((comp.FH = mode == WRITE_DRAFT ?")
        end = source.index("          // stop any pending file notification.", start)
        code = source[start:end]
        self.assertLess(code.index("WriteOutMessage(&comp)"), code.index("fclose(comp.FH)"))
        self.assertIn("ferror(comp.FH)", code)
        self.assertLess(code.index("fclose(comp.FH)"), code.index("MA_CommitDraftSave("))
        self.assertIn("DeleteFile(mode == WRITE_DRAFT ? draftTemporary : newMailFile)", code)
        self.assertIn("success = FALSE;", code[code.index("MA_CommitDraftSave("):])
        index_loader = (ROOT / "src/YAM_MAf.c").read_text(encoding="latin-1")
        loader = index_loader[index_loader.index("enum LoadedMode MA_LoadIndex("):]
        self.assertLess(loader.index("RecoverDraftSaves(folder)"), loader.index("ObtainFileInfo("))


if __name__ == "__main__":
    unittest.main()
