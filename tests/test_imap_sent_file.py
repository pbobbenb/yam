"""Verify preparation of sent copies from ordinary and unpacked mail files."""

import pathlib
import subprocess
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


class IMAPSentFileTest(unittest.TestCase):
    def test_temporary_file_preparation_and_cleanup(self):
        source = (ROOT / "src/tcp/imap.c").read_text()
        code = source[source.index("struct TempFile *PrepareIMAPSentMailFile("):
                      source.index("static BOOL ParseIMAPAppendUID(")]
        harness = r'''
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef int BOOL;
#define TRUE 1
#define FALSE 0
#define SIZE_PATHFILE 256
struct Folder { int unused; };
struct Mail { struct Folder *Folder; };
struct TempFile { FILE *FP; };
static int compressed, fail_unpack, fail_temp, fail_prepare, finished, closed;
static void GetMailFile(char *out, size_t size, const struct Folder *folder, const struct Mail *mail) {
  (void)folder; (void)mail; snprintf(out, size, "message");
}
static char *StartUnpack(const char *file, char *out, const struct Folder *folder) {
  (void)folder;
  if (fail_unpack) return NULL;
  strcpy(out, compressed ? "unpacked" : file); return out;
}
static void FinishUnpack(const char *file) { assert(!strcmp(file, "unpacked")); finished++; }
static struct TempFile *OpenTempFile(const char *mode) {
  struct TempFile *temp;
  assert(!strcmp(mode, "w+b"));
  if (fail_temp) return NULL;
  temp = malloc(sizeof(*temp)); assert(temp);
  temp->FP = tmpfile(); assert(temp->FP); return temp;
}
static void CloseTempFile(struct TempFile *temp) {
  if (temp) { fclose(temp->FP); free(temp); closed++; }
}
static BOOL PrepareIMAPSentMessage(FILE *source, FILE *destination) {
  int byte;
  if (fail_prepare) return FALSE;
  while ((byte = fgetc(source)) != EOF) assert(fputc(byte, destination) != EOF);
  return fflush(destination) == 0;
}
'''
        main = r'''
int main(void) {
  struct Folder folder = {0};
  struct Mail mail = {&folder};
  struct TempFile *temp;
  FILE *fh = fopen("message", "wb");
  assert(fh); fputs("regular", fh); fclose(fh);
  fh = fopen("unpacked", "wb"); assert(fh); fputs("expanded", fh); fclose(fh);
  temp = PrepareIMAPSentMailFile(&mail); assert(temp && !finished);
  rewind(temp->FP); assert(fgetc(temp->FP) == 'r'); CloseTempFile(temp);
  compressed = 1;
  temp = PrepareIMAPSentMailFile(&mail); assert(temp && finished == 1);
  rewind(temp->FP); assert(fgetc(temp->FP) == 'e'); CloseTempFile(temp);
  fail_temp = 1;
  assert(!PrepareIMAPSentMailFile(&mail) && finished == 2);
  fail_temp = 0; fail_prepare = 1;
  assert(!PrepareIMAPSentMailFile(&mail) && finished == 3 && closed == 3);
  fail_prepare = 0; fail_unpack = 1;
  assert(!PrepareIMAPSentMailFile(&mail) && finished == 3);
  assert(!PrepareIMAPSentMailFile(NULL));
  mail.Folder = NULL; assert(!PrepareIMAPSentMailFile(&mail));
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
