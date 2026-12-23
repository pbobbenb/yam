"""Verify that draft upload rejects changed server-side predecessor content."""

import pathlib
import subprocess
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


class IMAPDraftConflictTest(unittest.TestCase):
    def test_uid_after_literal_with_response_reader(self):
        source = (ROOT / "src/tcp/imap.c").read_text()
        reader = source[source.index("static BOOL ReadIMAPResponse("):
                        source.index("static BOOL ReadTaggedResponse(")]
        fetch = source[source.index("struct IMAPFetchData\n"):
                       source.index("static BOOL FetchIMAPMessage(")]
        start = source.index("struct IMAPDraftVerificationFetch",
                             source.index("static BOOL ReconcileIMAPStatus("))
        verification = source[start:source.index("static BOOL RemoveVanishedIMAPMessages(", start)]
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
#define IMAP_RESPONSE_LINE_SIZE 512
#define SFLAG_READ 1
#define SFLAG_REPLIED 2
#define SFLAG_MARKED 4
#define setFlag(flags, value) ((flags) |= (value))
#define MIN(a, b) ((a) < (b) ? (a) : (b))
#define strnicmp strncasecmp
#define W(...) ((void)0)
struct Connection { unsigned char data[1024]; size_t size, pos; };
struct TempFile { FILE *FP; char Filename[SIZE_PATHFILE]; };
typedef BOOL (*IMAPResponseHandler)(const char *, void *);
static BOOL IMAPFilesMatch(FILE *first, FILE *second);
static int nextTemp;
static struct TempFile *OpenTempFile(const char *mode) {
  struct TempFile *temp = calloc(1, sizeof(*temp)); assert(temp);
  snprintf(temp->Filename, sizeof(temp->Filename), "wire-%d.bin", ++nextTemp);
  temp->FP = fopen(temp->Filename, mode); assert(temp->FP); return temp;
}
static void CloseTempFile(struct TempFile *temp) {
  if (temp->FP) fclose(temp->FP);
  remove(temp->Filename); free(temp);
}
static int SendLineToHost(struct Connection *conn, const char *line) {
  (void)conn; assert(!strcmp(line, "A001 UID FETCH 42 (UID BODY.PEEK[])\r\n")); return 1;
}
static int ReceiveBytesFromHost(struct Connection *conn, char *buffer, int size) {
  size_t available = conn->size - conn->pos;
  size_t count = MIN((size_t)size, MIN(available, 3));
  memcpy(buffer, conn->data + conn->pos, count); conn->pos += count;
  return (int)count;
}
static int ReceiveLineFromHost(struct Connection *conn, char *line, int size) {
  int count = 0;
  while (count < size - 1 && conn->pos < conn->size) {
    line[count++] = (char)conn->data[conn->pos++];
    if (line[count - 1] == '\n') break;
  }
  line[count] = '\0'; return count;
}
'''
        main = r'''
static void response(struct Connection *conn, const char *prefix,
                     const unsigned char *body, size_t length, const char *suffix) {
  size_t prefixLength = strlen(prefix), suffixLength = strlen(suffix);
  assert(prefixLength + length + suffixLength <= sizeof(conn->data));
  memcpy(conn->data, prefix, prefixLength);
  memcpy(conn->data + prefixLength, body, length);
  memcpy(conn->data + prefixLength + length, suffix, suffixLength);
  conn->size = prefixLength + length + suffixLength; conn->pos = 0;
}
static BOOL verify(struct Connection *conn, struct TempFile *expected) {
  int number = 1;
  return VerifyIMAPDraftServerCopy(conn, &number, 42, expected);
}
int main(void) {
  static const unsigned char body[] = {'a', '\r', '\n', 'b', 0, 'c', '\r', '\n'};
  static const unsigned char changed[] = {'a', '\r', '\n', 'b', 0, 'x', '\r', '\n'};
  struct Connection conn = {0};
  struct TempFile expected = {0};
  expected.FP = tmpfile(); assert(expected.FP);
  assert(fwrite(body, 1, sizeof(body), expected.FP) == sizeof(body));
  assert(fflush(expected.FP) == 0);
  response(&conn, "* 3 FETCH (BODY[] {8}\r\n", body, sizeof(body), " UID 42)\r\nA001 OK done\r\n");
  assert(verify(&conn, &expected) && conn.pos == conn.size);
  response(&conn, "* 10 EXISTS\r\n* 3 FETCH (BODY[] {8}\r\n", body, sizeof(body),
           " UID 42)\r\n* 11 EXISTS\r\nA001 OK done\r\n");
  assert(verify(&conn, &expected) && conn.pos == conn.size);
  response(&conn, "* 3 FETCH (UID 42 BODY[] {8}\r\n", body, sizeof(body), ")\r\nA001 OK done\r\n");
  assert(verify(&conn, &expected) && conn.pos == conn.size);
  response(&conn, "* 3 FETCH (BODY[] {8}\r\n", body, sizeof(body), " UID 41)\r\nA001 OK done\r\n");
  assert(!verify(&conn, &expected));
  response(&conn, "* 3 FETCH (BODY[] {8}\r\n", changed, sizeof(changed), " UID 42)\r\nA001 OK done\r\n");
  assert(!verify(&conn, &expected));
  response(&conn, "* 3 FETCH (BODY[] {8}\r\n", body, sizeof(body), "A001 OK done\r\n");
  assert(!verify(&conn, &expected));
  response(&conn, "* 3 FETCH (BODY[] {8}\r\n", body, sizeof(body), " UID 42)\r\nA001 NO failed\r\n");
  assert(!verify(&conn, &expected));
  response(&conn, "* 3 FETCH (BODY[] {8}\r\n", body, 4, "");
  assert(!verify(&conn, &expected));
  fclose(expected.FP);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "wire-test.c"
            executable = pathlib.Path(tmp) / "wire-test"
            path.write_text(harness + reader + fetch + verification + main)
            subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                            str(path), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True, cwd=tmp)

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
  extraLine = " UID 42)";
  assert(VerifyIMAPDraftServerCopy(&connection, &number, 42, &expected));
  extraLine = " uid 42 )\r\n";
  assert(VerifyIMAPDraftServerCopy(&connection, &number, 42, &expected));
  extraLine = " UID 41)";
  assert(!VerifyIMAPDraftServerCopy(&connection, &number, 42, &expected));
  extraLine = " UID 4294967338)";
  assert(!VerifyIMAPDraftServerCopy(&connection, &number, 42, &expected));
  extraLine = " UID 42 UID 41)";
  assert(!VerifyIMAPDraftServerCopy(&connection, &number, 42, &expected));
  extraLine = " UID 42) trailing";
  assert(!VerifyIMAPDraftServerCopy(&connection, &number, 42, &expected));
  extraLine = "* 2 FETCH (UID 42)";
  assert(!VerifyIMAPDraftServerCopy(&connection, &number, 42, &expected));
  extraLine = " X \"UID 42\")";
  assert(!VerifyIMAPDraftServerCopy(&connection, &number, 42, &expected));
  extraLine = " UID 42";
  assert(!VerifyIMAPDraftServerCopy(&connection, &number, 42, &expected));
  extraLine = NULL;
  responseLine = "* 1 FETCH (UID 42 BODY[HEADER] {8193}";
  assert(!VerifyIMAPDraftServerCopy(&connection, &number, 42, &expected));
  responseLine = "* 1 FETCH (UID 42 UID 42 BODY[] {8193}";
  assert(!VerifyIMAPDraftServerCopy(&connection, &number, 42, &expected));
  responseLine = "* 1 FETCH (X \"UID 42\" BODY[] {8193}";
  assert(!VerifyIMAPDraftServerCopy(&connection, &number, 42, &expected));
  responseLine = "* 1 FETCH (UID 42 BODY[] {8193}";
  extraLine = "* 2 FETCH (UID 41 BODY[] {8193}";
  assert(!VerifyIMAPDraftServerCopy(&connection, &number, 42, &expected));
  assert(commandCount == 21 && literalCount == 21);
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
