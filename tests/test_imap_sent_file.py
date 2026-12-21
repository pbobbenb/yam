"""Verify preparation of IMAP upload snapshots from ordinary and unpacked files."""

import pathlib
import subprocess
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


class IMAPSentFileTest(unittest.TestCase):
    def test_draft_snapshot_preparation_supports_compressed_content(self):
        source = (ROOT / "src/tcp/imap.c").read_text()
        normalize = source[source.index("BOOL PrepareIMAPSentMessage("):
                           source.index("static BOOL IMAPSentMailIsPresent(")]
        prepare = source[source.index("static struct TempFile *PrepareIMAPDraftSnapshot("):
                         source.index("// All operations in this function are performed on the main thread.")]
        harness = r'''
#define _POSIX_C_SOURCE 200809L
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <sys/types.h>
typedef int BOOL;
#define TRUE 1
#define FALSE 0
#define SIZE_PATHFILE 256
#define strnicmp strncasecmp
#define W(...) ((void)0)
struct Folder { int unused; };
struct TempFile { FILE *FP; };
static int fail_temp, fail_write, fail_unpack, opened, closed, finished;
static char *StartUnpack(const char *file, char *out, const struct Folder *folder) {
  unsigned char signature[3];
  FILE *source;
  assert(folder != NULL);
  if(fail_unpack || (source = fopen(file, "rb")) == NULL)
    return NULL;
  if(fread(signature, 1, sizeof(signature), source) == sizeof(signature) &&
     memcmp(signature, "XPK", sizeof(signature)) == 0) {
    fclose(source); strcpy(out, "unpacked"); return out;
  }
  fclose(source); strcpy(out, file); return out;
}
static void FinishUnpack(const char *file) {
  assert(!strcmp(file, "unpacked")); finished++;
}
static struct TempFile *OpenTempFile(const char *mode) {
  struct TempFile *temp;
  assert(!strcmp(mode, "w+b"));
  if (fail_temp) return NULL;
  temp = malloc(sizeof(*temp)); assert(temp);
  temp->FP = fail_write ? fopen("/dev/full", "wb") : tmpfile();
  assert(temp->FP); opened++; return temp;
}
static void CloseTempFile(struct TempFile *temp) {
  if (temp) { fclose(temp->FP); free(temp); closed++; }
}
'''
        main = r'''
int main(void) {
  struct Folder folder = {0};
  const char input[] = "From: alice\nBcc: bob\r\nX-YAM-Local: secret\n"
                       " continuation\nSubject: draft\n\nbody\0data\n";
  const char expected[] = "From: alice\r\nBcc: bob\r\nSubject: draft\r\n\r\nbody\0data\r\n";
  char result[sizeof(expected)];
  struct TempFile *temp;
  FILE *file = fopen("snapshot", "wb");
  size_t count;
  assert(file && fwrite(input, 1, sizeof(input) - 1, file) == sizeof(input) - 1);
  assert(fclose(file) == 0);
  temp = PrepareIMAPDraftSnapshot(&folder, "snapshot"); assert(temp);
  count = fread(result, 1, sizeof(result), temp->FP);
  assert(count == sizeof(expected) - 1 && !memcmp(result, expected, count));
  CloseTempFile(temp);

  fail_temp = 1;
  assert(!PrepareIMAPDraftSnapshot(&folder, "snapshot"));
  fail_temp = 0; fail_write = 1;
  assert(!PrepareIMAPDraftSnapshot(&folder, "snapshot"));
  fail_write = 0;
  file = fopen("snapshot", "wb"); assert(file);
  assert(fwrite("XPK\0secret", 1, 10, file) == 10 && fclose(file) == 0);
  file = fopen("unpacked", "wb"); assert(file);
  assert(fwrite(input, 1, sizeof(input) - 1, file) == sizeof(input) - 1 && fclose(file) == 0);
  temp = PrepareIMAPDraftSnapshot(&folder, "snapshot"); assert(temp && finished == 1);
  count = fread(result, 1, sizeof(result), temp->FP);
  assert(count == sizeof(expected) - 1 && !memcmp(result, expected, count));
  CloseTempFile(temp);
  fail_unpack = 1;
  assert(!PrepareIMAPDraftSnapshot(&folder, "snapshot"));
  fail_unpack = 0;
  assert(!PrepareIMAPDraftSnapshot(&folder, "missing"));
  assert(opened == 3 && closed == 3);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "test.c"
            executable = pathlib.Path(tmp) / "test"
            path.write_text(harness + normalize + prepare + main)
            subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra",
                            "-Wdeclaration-after-statement", "-Werror",
                            str(path), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], cwd=tmp, check=True)

    def test_temporary_file_preparation_and_cleanup(self):
        source = (ROOT / "src/tcp/imap.c").read_text()
        code = source[source.index("static BOOL IMAPSentMailIsPresent("):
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
#define SIZE_MFILE 64
struct Folder { void *messages; };
struct Mail { struct Folder *Folder; char MailFile[SIZE_MFILE]; };
struct MailNode { int unused; };
struct TempFile { FILE *FP; };
static int compressed, fail_unpack, fail_temp, fail_prepare, fail_index, missing_mail, moved_during_unpack, finished, closed;
static struct MailNode node;
static struct Mail *active_mail;
static size_t strlcpy(char *out, const char *in, size_t size) {
  size_t len = strlen(in), n = len < size - 1 ? len : size - 1;
  memcpy(out, in, n); out[n] = 0; return len;
}
static BOOL MA_GetIndex(struct Folder *folder) { (void)folder; return !fail_index; }
static void LockMailListShared(void *messages) { (void)messages; }
static void UnlockMailList(void *messages) { (void)messages; }
static struct MailNode *FindMailByAddress(void *messages, const struct Mail *mail) {
  (void)messages; (void)mail; return missing_mail ? NULL : &node;
}
static void GetMailFile(char *out, size_t size, const struct Folder *folder, const struct Mail *mail) {
  (void)folder; (void)mail; snprintf(out, size, "message");
}
static char *StartUnpack(const char *file, char *out, const struct Folder *folder) {
  (void)folder;
  if (fail_unpack) return NULL;
  if (moved_during_unpack) active_mail->Folder = NULL;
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
  struct Mail mail = { .Folder = &folder, .MailFile = "message" };
  struct TempFile *temp;
  FILE *fh = fopen("message", "wb");
  assert(fh); fputs("regular", fh); fclose(fh);
  fh = fopen("unpacked", "wb"); assert(fh); fputs("expanded", fh); fclose(fh);
  active_mail = &mail;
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
  fail_unpack = 0; fail_index = 1;
  assert(!PrepareIMAPSentMailFile(&mail) && finished == 3);
  fail_index = 0; missing_mail = 1;
  assert(!PrepareIMAPSentMailFile(&mail) && finished == 3);
  missing_mail = 0; moved_during_unpack = 1;
  assert(!PrepareIMAPSentMailFile(&mail) && finished == 4 && closed == 3);
  mail.Folder = &folder; moved_during_unpack = 0;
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
