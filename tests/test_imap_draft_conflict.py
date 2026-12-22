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
        start = source.index("struct IMAPDraftVerificationFetch", reconcile)
        end = source.index("static BOOL RemoveVanishedIMAPMessages(", start)
        implementation = source[start:end]
        harness = r'''
#define _GNU_SOURCE
#include <assert.h>
#include <ctype.h>
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
typedef int BOOL;
#define TRUE 1
#define FALSE 0
#define SIZE_PATHFILE 256
#define DBF_NET 1
#define W(...) ((void)0)
#define strnicmp strncasecmp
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
static int nextTemp, commandCount, literalCount;
static BOOL responseSuccess = TRUE, literalFound = TRUE;
static const char *responseLine = "* 1 FETCH (UID 42 BODY[] {8193}";
static const char *extraLine;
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
  literalCount++;
  fetch->temp = OpenTempFile("wb");
  assert(fwrite(remoteBytes, 1, remoteSize, fetch->temp->FP) == remoteSize);
  fetch->foundLiteral = TRUE;
  return TRUE;
}
static BOOL ReadIMAPResponse(struct Connection *conn, const char *tag,
                             IMAPResponseHandler handler, void *data) {
  BOOL ok;
  (void)conn; (void)tag;
  ok = handler(responseLine, data);
  if (extraLine != NULL && !handler(extraLine, data)) ok = FALSE;
  return responseSuccess && ok;
}
'''
        main = r'''
int main(void) {
  struct Connection connection = {0};
  struct TempFile expected = { .FP = NULL };
  unsigned char expectedBytes[8193];
  int number = 1;
  size_t i;
  expected.FP = tmpfile(); assert(expected.FP);
  for (i = 0; i < sizeof(expectedBytes); i++)
    expectedBytes[i] = remoteBytes[i] = (unsigned char)(i % 251);
  assert(fwrite(expectedBytes, 1, sizeof(expectedBytes), expected.FP) == sizeof(expectedBytes));
  assert(fflush(expected.FP) == 0 && fseek(expected.FP, 0, SEEK_SET) == 0);
  remoteSize = sizeof(expectedBytes);
  assert(VerifyIMAPDraftServerCopy(&connection, &number, 42, &expected));
  assert(!strcmp(lastCommand, "A001 UID FETCH 42 (UID BODY.PEEK[])\r\n"));
  responseLine = "* 1 FETCH (FLAGS (\\Draft \\Seen) uid 42 body[] {8193}";
  extraLine = "* 2 FETCH (FLAGS (\\Seen))";
  assert(VerifyIMAPDraftServerCopy(&connection, &number, 42, &expected));
  responseLine = "* 1 FETCH (UID 42 BODY[] {8193}";
  extraLine = NULL;

  remoteBytes[8000] ^= 0xff;
  assert(!VerifyIMAPDraftServerCopy(&connection, &number, 42, &expected));
  remoteBytes[8000] ^= 0xff;
  remoteSize--;
  assert(!VerifyIMAPDraftServerCopy(&connection, &number, 42, &expected));
  remoteSize++;
  literalFound = FALSE;
  assert(!VerifyIMAPDraftServerCopy(&connection, &number, 42, &expected));
  literalFound = TRUE; responseSuccess = FALSE;
  assert(!VerifyIMAPDraftServerCopy(&connection, &number, 42, &expected));
  responseSuccess = TRUE;
  responseLine = "* 1 FETCH (UID 41 BODY[] {8193}";
  assert(!VerifyIMAPDraftServerCopy(&connection, &number, 42, &expected));
  responseLine = "* 1 FETCH (BODY[] {8193}";
  assert(!VerifyIMAPDraftServerCopy(&connection, &number, 42, &expected));
  responseLine = "* 1 FETCH (UID 42 BODY[HEADER] {8193}";
  assert(!VerifyIMAPDraftServerCopy(&connection, &number, 42, &expected));
  responseLine = "* 1 FETCH (UID 42 UID 42 BODY[] {8193}";
  assert(!VerifyIMAPDraftServerCopy(&connection, &number, 42, &expected));
  responseLine = "* 1 FETCH (X \"UID 42\" BODY[] {8193}";
  assert(!VerifyIMAPDraftServerCopy(&connection, &number, 42, &expected));
  responseLine = "* 1 FETCH (UID 42 BODY[] {8193}";
  extraLine = "* 2 FETCH (UID 41 BODY[] {8193}";
  assert(!VerifyIMAPDraftServerCopy(&connection, &number, 42, &expected));
  assert(commandCount == 12 && literalCount == 12);
  fclose(expected.FP);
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
