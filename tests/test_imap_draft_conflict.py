"""Verify that draft upload rejects changed server-side predecessor content."""

import pathlib
import subprocess
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


class IMAPDraftConflictTest(unittest.TestCase):
    def test_server_copy_must_match_immutable_snapshot(self):
        source = (ROOT / "src/tcp/imap.c").read_text()
        reconcile = source.index("static BOOL ReconcileIMAPStatus(")
        start = source.index("static BOOL VerifyIMAPDraftServerCopy(", reconcile)
        end = source.index("static BOOL RemoveVanishedIMAPMessages(", start)
        implementation = source[start:end]
        harness = r'''
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef int BOOL;
#define TRUE 1
#define FALSE 0
#define SIZE_PATHFILE 256
#define DBF_NET 1
#define W(...) ((void)0)
struct Connection { int unused; };
struct TempFile { FILE *FP; char Filename[SIZE_PATHFILE]; };
struct IMAPFetchData {
  struct Connection *connection;
  struct TempFile *temp;
  unsigned int statusFlags;
  BOOL isDraft, foundLiteral, writeSuccess;
};
typedef BOOL (*IMAPResponseHandler)(const char *, void *);
static BOOL IMAPFilesMatch(FILE *first, FILE *second);
static unsigned char remoteBytes[10000];
static size_t remoteSize;
static int nextTemp, commandCount;
static BOOL responseSuccess = TRUE, literalFound = TRUE;
static char lastCommand[128];
static struct TempFile *OpenTempFile(const char *mode) {
  struct TempFile *temp = calloc(1, sizeof(*temp)); assert(temp);
  snprintf(temp->Filename, sizeof(temp->Filename), "temp-%d.bin", ++nextTemp);
  temp->FP = fopen(temp->Filename, mode); assert(temp->FP);
  return temp;
}
static void CloseTempFile(struct TempFile *temp) {
  if (temp == NULL) return;
  if (temp->FP != NULL) fclose(temp->FP);
  remove(temp->Filename);
  free(temp);
}
static struct TempFile *PrepareIMAPDraftSnapshot(const char *path) {
  unsigned char buffer[4096];
  struct TempFile *temp = OpenTempFile("w+b");
  FILE *source = fopen(path, "rb"); assert(source);
  size_t count;
  while ((count = fread(buffer, 1, sizeof(buffer), source)) > 0)
    assert(fwrite(buffer, 1, count, temp->FP) == count);
  assert(!ferror(source) && fclose(source) == 0);
  assert(fflush(temp->FP) == 0 && fseek(temp->FP, 0, SEEK_SET) == 0);
  return temp;
}
static BOOL SendLineToHost(struct Connection *conn, const char *line) {
  (void)conn;
  snprintf(lastCommand, sizeof(lastCommand), "%s", line);
  commandCount++;
  return 1;
}
static BOOL StoreIMAPFetchLiteral(const char *line, void *data) {
  struct IMAPFetchData *fetch = data;
  (void)line;
  if (!literalFound) return TRUE;
  fetch->temp = OpenTempFile("wb");
  assert(fwrite(remoteBytes, 1, remoteSize, fetch->temp->FP) == remoteSize);
  fetch->foundLiteral = TRUE;
  return TRUE;
}
static BOOL ReadIMAPResponse(struct Connection *conn, const char *tag,
                             IMAPResponseHandler handler, void *data) {
  (void)conn; (void)tag;
  assert(handler("* 1 FETCH (UID 42 BODY[] {8193})", data));
  return responseSuccess;
}
'''
        main = r'''
int main(void) {
  struct Connection connection = {0};
  unsigned char expectedBytes[8193];
  int number = 1;
  size_t i;
  FILE *file = fopen("previous.eml", "wb"); assert(file);
  for (i = 0; i < sizeof(expectedBytes); i++)
    expectedBytes[i] = remoteBytes[i] = (unsigned char)(i % 251);
  assert(fwrite(expectedBytes, 1, sizeof(expectedBytes), file) == sizeof(expectedBytes));
  assert(fclose(file) == 0);
  remoteSize = sizeof(expectedBytes);
  assert(VerifyIMAPDraftServerCopy(&connection, &number, 42, "previous.eml"));
  assert(!strcmp(lastCommand, "A001 UID FETCH 42 (BODY.PEEK[])\r\n"));

  remoteBytes[8000] ^= 0xff;
  assert(!VerifyIMAPDraftServerCopy(&connection, &number, 42, "previous.eml"));
  remoteBytes[8000] ^= 0xff;
  remoteSize--;
  assert(!VerifyIMAPDraftServerCopy(&connection, &number, 42, "previous.eml"));
  remoteSize++;
  literalFound = FALSE;
  assert(!VerifyIMAPDraftServerCopy(&connection, &number, 42, "previous.eml"));
  literalFound = TRUE; responseSuccess = FALSE;
  assert(!VerifyIMAPDraftServerCopy(&connection, &number, 42, "previous.eml"));
  assert(commandCount == 5);
  remove("previous.eml");
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "test.c"
            executable = pathlib.Path(tmp) / "test"
            path.write_text(harness + implementation + main)
            subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                            str(path), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True, cwd=tmp)


if __name__ == "__main__":
    unittest.main()
