"""Check platform-specific MIME viewer defaults."""

import pathlib
import subprocess
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


class MimeDefaultsTest(unittest.TestCase):
    def test_pdf_viewer_only_for_new_os4_configs(self):
        source = (ROOT / "src/YAM.c").read_text()
        start = source.index("  #if defined(__amigaos4__)\n  if(newConfig)")
        block = source[start:source.index("  #endif", start) + len("  #endif")]
        self.assertIn("newConfig = FO_IsNewAccountConfig(res, G->CO_PrefsFile);",
                      source[:start])
        harness = r'''
#include <assert.h>
#include <stddef.h>
#include <stdlib.h>
#include <string.h>
struct Node { int unused; };
struct List { struct Node *first; int count; };
struct MimeTypeNode {
  struct Node node;
  char ContentType[64], Extension[64], Description[64], Command[128];
};
struct Config { struct List mimeTypeList; };
static struct Config config, *C = &config;
static int fail, warnings;
#define MSG_CTapplicationpdf 1
#define DBF_CONFIG 0
#define tr(id) ((void)(id), "PDF document")
#define W(...) (warnings++)
static size_t test_strlcpy(char *dst, const char *src, size_t size) {
  size_t len = strlen(src);
  if(size) {
    size_t n = len < size - 1 ? len : size - 1;
    memcpy(dst, src, n);
    dst[n] = 0;
  }
  return len;
}
#define strlcpy test_strlcpy
static struct MimeTypeNode *CreateNewMimeType(void) {
  return fail ? NULL : calloc(1, sizeof(struct MimeTypeNode));
}
static void AddTail(struct List *list, struct Node *node) {
  list->first = node;
  list->count++;
}
static void initialize(int newConfig) {
''' + block + r'''
  (void)newConfig;
}
int main(void) {
  struct MimeTypeNode *pdf;
  initialize(0);
  assert(C->mimeTypeList.count == 0);
  initialize(1);
#if defined(__amigaos4__)
  assert(C->mimeTypeList.count == 1);
  pdf = (struct MimeTypeNode *)C->mimeTypeList.first;
  assert(!strcmp(pdf->ContentType, "application/pdf"));
  assert(!strcmp(pdf->Extension, "pdf"));
  assert(!strcmp(pdf->Description, "PDF document"));
  assert(!strcmp(pdf->Command, "SYS:Utilities/AmiPDF/AmiPDF \"%s\""));
  free(pdf);
  C->mimeTypeList.first = NULL;
  C->mimeTypeList.count = 0;
  fail = 1;
  initialize(1);
  assert(C->mimeTypeList.count == 0 && warnings == 1);
#else
  (void)pdf; (void)fail; (void)warnings;
  (void)CreateNewMimeType; (void)AddTail; (void)test_strlcpy;
  assert(C->mimeTypeList.count == 0);
#endif
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "mime-default.c"
            path.write_text(harness)
            for name, flags in (("os4", ["-D__amigaos4__"]), ("os3", [])):
                executable = pathlib.Path(tmp) / name
                subprocess.run(
                    ["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                     *flags, str(path), "-o", str(executable)], check=True)
                subprocess.run([str(executable)], check=True)


if __name__ == "__main__":
    unittest.main()
