"""Host-side checks for the IMAP APPEND literal exchange."""

import pathlib
import subprocess
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


class IMAPAppendTest(unittest.TestCase):
    def test_sent_copy_keeps_bcc_and_body_but_removes_local_headers(self):
        source = (ROOT / "src/tcp/imap.c").read_text()
        code = source[source.index("BOOL PrepareIMAPSentMessage("):
                      source.index("static BOOL IMAPSentMailIsPresent(")]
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
#define strnicmp strncasecmp
'''
        main = r'''
int main(void) {
  const char input[] = "From: alice\nBcc: bob\r\nX-YAM-Options: local\n"
                       " continuation\nx-yam-account: hidden\r\n"
                       "Subject: hello\n\n.X-YAM-body\nX-YAM-body: intact";
  const char expected[] = "From: alice\r\nBcc: bob\r\nSubject: hello\r\n\r\n"
                          ".X-YAM-body\r\nX-YAM-body: intact";
  char actual[sizeof(input)];
  size_t length;
  FILE *in = tmpfile(), *out = tmpfile(), *bad;
  assert(in && out);
  assert(fwrite(input, 1, sizeof(input) - 1, in) == sizeof(input) - 1);
  rewind(in);
  assert(PrepareIMAPSentMessage(in, out));
  rewind(out);
  length = fread(actual, 1, sizeof(actual), out);
  assert(length == sizeof(expected) - 1 && !memcmp(actual, expected, length));
  assert(!PrepareIMAPSentMessage(in, in));
  bad = fopen("/dev/null", "r"); assert(bad);
  rewind(in);
  assert(!PrepareIMAPSentMessage(in, bad));
  fclose(bad);
  fclose(out);
  fclose(in);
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
            subprocess.run([str(executable)], check=True)

    def test_literal_exchange_and_outcomes(self):
        source = (ROOT / "src/tcp/imap.c").read_text()
        quote = source[source.index("static BOOL AppendQuotedString("):
                       source.index("///\n// read through an IMAP response")]
        code = source[source.index("static BOOL ParseIMAPAppendUID("):
                      source.index("// The caller must hold the destination folder's IMAP lock")]
        harness = r'''
#include <assert.h>
#include <ctype.h>
#include <errno.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
typedef int BOOL;
#define TRUE 1
#define FALSE 0
#define SIZE_PATHFILE 256
#define IMAP_RESPONSE_LINE_SIZE 8192
#define TCPF_SENSITIVE 4
#define TCPF_FLUSH 1
#define strnicmp strncasecmp
enum IMAPAppendStatus {
  IMAP_APPEND_NOT_ATTEMPTED, IMAP_APPEND_REJECTED,
  IMAP_APPEND_UNKNOWN, IMAP_APPEND_CONFIRMED
};
struct IMAPAppendResult {
  enum IMAPAppendStatus status;
  unsigned long uidValidity, uid;
};
struct Connection {
  const char **responses;
  int next, failCommand, failData, failFlush;
  char command[512], data[20000];
  size_t dataLength;
};
static int SendLineToHost(struct Connection *conn, const char *line) {
  snprintf(conn->command, sizeof(conn->command), "%s", line);
  return conn->failCommand ? -1 : (int)strlen(line);
}
static int ReceiveLineFromHost(struct Connection *conn, char *line, int size) {
  const char *response = conn->responses[conn->next];
  if (!response) return 0;
  conn->next++;
  snprintf(line, (size_t)size, "%s", response);
  return (int)strlen(line);
}
static int SendToHost(struct Connection *conn, const char *data, int size, int flags) {
  assert(flags & TCPF_SENSITIVE);
  if (conn->failData || (conn->failFlush && (flags & TCPF_FLUSH))) return -1;
  assert(conn->dataLength + (size_t)size <= sizeof(conn->data));
  memcpy(conn->data + conn->dataLength, data, (size_t)size);
  conn->dataLength += (size_t)size;
  return size;
}
'''
        main = r'''
int main(void) {
  const char *ok[] = {"* 2 EXISTS\r\n", "+ continue\r\n",
                      "* 3 EXISTS\r\n", "A001 OK [APPENDUID 45 67] saved\r\n", NULL};
  const char *no_uid[] = {"+ go\r\n", "A001 OK saved\r\n", NULL};
  const char *bad_uid[] = {"+ go\r\n", "A001 OK [APPENDUID 45 0] saved\r\n", NULL};
  const char *reject_before[] = {"A001 NO no permission\r\n", NULL};
  const char *reject_after[] = {"+ go\r\n", "A001 BAD rejected\r\n", NULL};
  const char *interrupted[] = {"+ go\r\n", NULL};
  const char *lost_before[] = {"* 1 EXISTS\r\n", NULL};
  const char *partial_continuation[] = {"+ go", NULL};
  const char *partial_ok[] = {"+ go\r\n", "A001 OK", NULL};
  const char *partial_no[] = {"+ go\r\n", "A001 NO", NULL};
  const char *partial_untagged[] = {"+ go\r\n", "* 3 EXISTS", NULL};
  const char bytes[] = {'H', ':', ' ', 'x', '\r', '\n', '\r', '\n', '.', '\0', 'z'};
  struct Connection conn = {0};
  struct IMAPAppendResult result;
  unsigned long validity = 0, uid = 0;
  int number = 1;
  char big[9000];
  FILE *message = tmpfile();
  assert(message);
  assert(fwrite(bytes, 1, sizeof(bytes), message) == sizeof(bytes));
  assert(fflush(message) == 0);

  conn.responses = ok;
  result = AppendIMAPMessageLiteral(&conn, &number, "Sent \"Mail\"", message);
  assert(result.status == IMAP_APPEND_CONFIRMED && result.uidValidity == 45 && result.uid == 67);
  assert(number == 2);
  assert(!strcmp(conn.command, "A001 APPEND \"Sent \\\"Mail\\\"\" (\\Seen) {11}\r\n"));
  assert(conn.dataLength == sizeof(bytes) + 2);
  assert(!memcmp(conn.data, bytes, sizeof(bytes)));
  assert(!memcmp(conn.data + sizeof(bytes), "\r\n", 2));

  memset(&conn, 0, sizeof(conn)); number = 1; conn.responses = ok;
  result = AppendIMAPDraftLiteral(&conn, &number, "Drafts", message);
  assert(result.status == IMAP_APPEND_CONFIRMED && result.uidValidity == 45 && result.uid == 67);
  assert(!strcmp(conn.command, "A001 APPEND \"Drafts\" (\\Draft) {11}\r\n"));
  assert(conn.dataLength == sizeof(bytes) + 2 && !memcmp(conn.data, bytes, sizeof(bytes)));
  memset(&conn, 0, sizeof(conn)); number = 1; conn.responses = interrupted;
  result = AppendIMAPDraftLiteral(&conn, &number, "Drafts", message);
  assert(result.status == IMAP_APPEND_UNKNOWN);
  memset(&conn, 0, sizeof(conn)); number = 1; conn.responses = reject_before;
  result = AppendIMAPDraftLiteral(&conn, &number, "Drafts", message);
  assert(result.status == IMAP_APPEND_REJECTED && !conn.dataLength);

  memset(&conn, 0, sizeof(conn)); number = 1; conn.responses = no_uid;
  result = AppendIMAPMessageLiteral(&conn, &number, "Sent", message);
  assert(result.status == IMAP_APPEND_CONFIRMED && !result.uid && !result.uidValidity);
  memset(&conn, 0, sizeof(conn)); number = 1; conn.responses = bad_uid;
  result = AppendIMAPMessageLiteral(&conn, &number, "Sent", message);
  assert(result.status == IMAP_APPEND_CONFIRMED && !result.uid && !result.uidValidity);
  memset(&conn, 0, sizeof(conn)); number = 1; conn.responses = reject_before;
  result = AppendIMAPMessageLiteral(&conn, &number, "Sent", message);
  assert(result.status == IMAP_APPEND_REJECTED && !conn.dataLength);
  memset(&conn, 0, sizeof(conn)); number = 1; conn.responses = reject_after;
  result = AppendIMAPMessageLiteral(&conn, &number, "Sent", message);
  assert(result.status == IMAP_APPEND_REJECTED);
  memset(&conn, 0, sizeof(conn)); number = 1; conn.responses = interrupted;
  result = AppendIMAPMessageLiteral(&conn, &number, "Sent", message);
  assert(result.status == IMAP_APPEND_UNKNOWN);
  memset(&conn, 0, sizeof(conn)); number = 1; conn.responses = interrupted; conn.failFlush = 1;
  result = AppendIMAPMessageLiteral(&conn, &number, "Sent", message);
  assert(result.status == IMAP_APPEND_UNKNOWN);
  memset(&conn, 0, sizeof(conn)); number = 1; conn.responses = lost_before;
  result = AppendIMAPMessageLiteral(&conn, &number, "Sent", message);
  assert(result.status == IMAP_APPEND_NOT_ATTEMPTED);
  memset(&conn, 0, sizeof(conn)); number = 1; conn.responses = partial_continuation;
  result = AppendIMAPMessageLiteral(&conn, &number, "Sent", message);
  assert(result.status == IMAP_APPEND_NOT_ATTEMPTED && !conn.dataLength);
  memset(&conn, 0, sizeof(conn)); number = 1; conn.responses = partial_ok;
  result = AppendIMAPMessageLiteral(&conn, &number, "Sent", message);
  assert(result.status == IMAP_APPEND_UNKNOWN);
  memset(&conn, 0, sizeof(conn)); number = 1; conn.responses = partial_no;
  result = AppendIMAPMessageLiteral(&conn, &number, "Sent", message);
  assert(result.status == IMAP_APPEND_UNKNOWN);
  memset(&conn, 0, sizeof(conn)); number = 1; conn.responses = partial_untagged;
  result = AppendIMAPMessageLiteral(&conn, &number, "Sent", message);
  assert(result.status == IMAP_APPEND_UNKNOWN);
  memset(&conn, 0, sizeof(conn)); number = 1; conn.responses = interrupted; conn.failData = 1;
  result = AppendIMAPMessageLiteral(&conn, &number, "Sent", message);
  assert(result.status == IMAP_APPEND_UNKNOWN);
  memset(&conn, 0, sizeof(conn)); number = 1; conn.failCommand = 1;
  result = AppendIMAPMessageLiteral(&conn, &number, "Sent", message);
  assert(result.status == IMAP_APPEND_NOT_ATTEMPTED);
  memset(&conn, 0, sizeof(conn)); number = 1;
  result = AppendIMAPMessageLiteral(&conn, &number, "bad\r\nmailbox", message);
  assert(result.status == IMAP_APPEND_NOT_ATTEMPTED && !conn.command[0] && number == 1);
  assert(!ParseIMAPAppendUID(" [APPENDUID 4294967296 1] ok", &validity, &uid));
  assert(!ParseIMAPAppendUID(" [APPENDUID 1 -2] ok", &validity, &uid));
  assert(!ParseIMAPAppendUID(" [APPENDUID 1 2]extra", &validity, &uid));
  assert(ParseIMAPAppendUID(" [APPENDUID 4294967295 2] ok", &validity, &uid));
  assert(validity == 4294967295UL && uid == 2);
  fclose(message);

  message = tmpfile(); assert(message);
  memset(big, 'x', sizeof(big));
  assert(fwrite(big, 1, sizeof(big), message) == sizeof(big));
  assert(fflush(message) == 0);
  memset(&conn, 0, sizeof(conn)); number = 1; conn.responses = no_uid;
  result = AppendIMAPMessageLiteral(&conn, &number, "Sent", message);
  assert(result.status == IMAP_APPEND_CONFIRMED && conn.dataLength == sizeof(big) + 2);
  assert(!memcmp(conn.data, big, sizeof(big)));
  fclose(message);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "test.c"
            executable = pathlib.Path(tmp) / "test"
            path.write_text(harness + quote + code + main)
            subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra",
                            "-Wdeclaration-after-statement", "-Werror",
                            str(path), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True)


if __name__ == "__main__":
    unittest.main()
