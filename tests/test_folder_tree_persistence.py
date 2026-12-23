"""Host checks for persisted folder-tree entries."""

import pathlib
import subprocess
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


class FolderTreePersistenceTest(unittest.TestCase):
    def test_folder_record_keeps_name_path_and_identity(self):
        source = (ROOT / "src/YAM_FO.c").read_text(encoding="latin-1")
        start = source.index("static BOOL FO_SaveFolder(")
        end = source.index("/// FO_SaveSubTree", start)
        code = r'''
#include <assert.h>
#include <stdio.h>
#include <string.h>
typedef int BOOL;
struct Folder { const char *Name, *Path; unsigned int ID; };
''' + source[start:end] + r'''
int main(void) {
  struct Folder folder = {"Drafts", "Account/Drafts", 42};
  char text[128];
  size_t size;
  FILE *fh = tmpfile();
  assert(fh && FO_SaveFolder(fh, &folder));
  assert(fflush(fh) == 0 && fseek(fh, 0, SEEK_SET) == 0);
  size = fread(text, 1, sizeof(text) - 1, fh);
  text[size] = '\0';
  assert(strcmp(text, "@FOLDER Drafts\nAccount/Drafts\n0000002a\n@ENDFOLDER\n") == 0);
  assert(fclose(fh) == 0);
  fh = fopen("/dev/full", "w");
  assert(fh && setvbuf(fh, NULL, _IONBF, 0) == 0);
  assert(!FO_SaveFolder(fh, &folder));
  fclose(fh);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            cfile = pathlib.Path(tmp) / "check.c"
            executable = pathlib.Path(tmp) / "check"
            cfile.write_text(code)
            subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                            str(cfile), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True)


if __name__ == "__main__":
    unittest.main()
