"""Host tests for the IMAP IDLE command exchange."""

import pathlib
import subprocess
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


class IMAPIdleExchangeTest(unittest.TestCase):
    def test_idle_wire_order_and_interruptions(self):
        header = (ROOT / "src/tcp/imap.h").read_text()
        types = header[header.index("enum IMAPIdlePhase"):header.index("#define IMAP_STATE_FILE")]
        source = (ROOT / "src/tcp/imap.c").read_text()
        implementation = source[source.index("BOOL InitIMAPIdle("):source.index("struct IMAPCapabilityData\n")]
        harness = r'''
#include <assert.h>
#include <ctype.h>
#include <limits.h>
#include <stddef.h>
#include <stdio.h>
#include <string.h>
#include <strings.h>
typedef int BOOL;
typedef unsigned long ULONG;
#define TRUE 1
#define FALSE 0
#define DBF_NET 0
#define W(...) ((void)0)
#define strnicmp strncasecmp
struct Connection { int unused; };
struct MailServerNode;
struct timeval { long tv_sec, tv_usec; };
enum IdleReadResult {
  IDLE_READ_LINE, IDLE_READ_PROGRESS, IDLE_READ_TIMEOUT, IDLE_READ_SIGNAL,
  IDLE_READ_ABORTED, IDLE_READ_CLOSED, IDLE_READ_ERROR
};
static char sent[128];
static int failWrite;
static enum IdleReadResult nextResult;
static const char *nextLine;
static int SendLineToHost(struct Connection *conn, const char *line) {
  (void)conn;
  if(failWrite) return -1;
  assert(strlen(sent) + strlen(line) < sizeof(sent));
  strcat(sent, line);
  return (int)strlen(line);
}
static enum IdleReadResult ReceiveIdleLine(struct Connection *conn, char *line, size_t capacity,
    size_t *length, const struct timeval *timeout, ULONG mask, ULONG *signals) {
  (void)conn; (void)timeout;
  *signals = nextResult == IDLE_READ_SIGNAL ? mask : 0;
  if(nextLine != NULL && (nextResult == IDLE_READ_LINE || nextResult == IDLE_READ_PROGRESS)) {
    size_t n = strlen(nextLine);
    assert(*length + n < capacity);
    memcpy(line + *length, nextLine, n + 1);
    *length += n;
  }
  return nextResult;
}
'''
        main = r'''
int main(void) {
  struct Connection conn = {0};
  struct IMAPIdleExchange exchange;
  struct timeval timeout = {10, 0};
  ULONG signals;
  int number = 1;
  assert(StartIMAPIdleExchange(&exchange, &conn, &number));
  assert(number == 2 && !strcmp(sent, "A001 IDLE\r\n"));
  nextResult = IDLE_READ_LINE; nextLine = "* 3 EXISTS\r\n";
  assert(AdvanceIMAPIdleExchange(&exchange, &conn, &timeout, 4, &signals) == IMAP_IDLE_EXCHANGE_PROGRESS);
  assert(exchange.state.syncNeeded && exchange.state.phase == IMAP_IDLE_WAIT_CONTINUATION);
  nextLine = "+ idling\r\n";
  assert(AdvanceIMAPIdleExchange(&exchange, &conn, &timeout, 4, &signals) == IMAP_IDLE_EXCHANGE_ESTABLISHED);
  assert(exchange.state.phase == IMAP_IDLE_SEND_DONE && !strcmp(sent, "A001 IDLE\r\n"));
  assert(AdvanceIMAPIdleExchange(&exchange, &conn, &timeout, 4, &signals) == IMAP_IDLE_EXCHANGE_PROGRESS);
  assert(!strcmp(sent, "A001 IDLE\r\nDONE\r\n"));
  nextLine = "* 2 EXPUNGE\r\n";
  assert(AdvanceIMAPIdleExchange(&exchange, &conn, &timeout, 4, &signals) == IMAP_IDLE_EXCHANGE_PROGRESS);
  nextLine = "A001 OK finished\r\n";
  assert(AdvanceIMAPIdleExchange(&exchange, &conn, &timeout, 4, &signals) == IMAP_IDLE_EXCHANGE_COMPLETE);
  assert(exchange.state.syncNeeded);

  sent[0] = 0;
  assert(StartIMAPIdleExchange(&exchange, &conn, &number));
  assert(StopIMAPIdle(&exchange.state) == IMAP_IDLE_WAIT_CONTINUATION);
  nextResult = IDLE_READ_TIMEOUT;
  assert(AdvanceIMAPIdleExchange(&exchange, &conn, &timeout, 4, &signals) == IMAP_IDLE_EXCHANGE_TIMEOUT);
  assert(!strcmp(sent, "A002 IDLE\r\n"));
  nextResult = IDLE_READ_SIGNAL;
  assert(AdvanceIMAPIdleExchange(&exchange, &conn, &timeout, 4, &signals) == IMAP_IDLE_EXCHANGE_SIGNAL);
  assert(signals == 4);
  nextResult = IDLE_READ_LINE; nextLine = "+ go\r\n";
  assert(AdvanceIMAPIdleExchange(&exchange, &conn, &timeout, 4, &signals) == IMAP_IDLE_EXCHANGE_ESTABLISHED);
  assert(AdvanceIMAPIdleExchange(&exchange, &conn, &timeout, 4, &signals) == IMAP_IDLE_EXCHANGE_PROGRESS);
  nextLine = "A002 OK done\r\n";
  assert(AdvanceIMAPIdleExchange(&exchange, &conn, &timeout, 4, &signals) == IMAP_IDLE_EXCHANGE_COMPLETE);

  assert(StartIMAPIdleExchange(&exchange, &conn, &number));
  nextLine = "A003 BAD not supported\r\n";
  assert(AdvanceIMAPIdleExchange(&exchange, &conn, &timeout, 4, &signals) == IMAP_IDLE_EXCHANGE_REJECTED);
  assert(StartIMAPIdleExchange(&exchange, &conn, &number));
  nextLine = "+ ready\r\n";
  assert(AdvanceIMAPIdleExchange(&exchange, &conn, &timeout, 4, &signals) == IMAP_IDLE_EXCHANGE_ESTABLISHED);
  assert(StopIMAPIdle(&exchange.state) == IMAP_IDLE_SEND_DONE);
  failWrite = 1;
  assert(AdvanceIMAPIdleExchange(&exchange, &conn, &timeout, 4, &signals) == IMAP_IDLE_EXCHANGE_ERROR);
  assert(exchange.state.phase == IMAP_IDLE_FAILED);
  failWrite = 0;
  assert(StartIMAPIdleExchange(&exchange, &conn, &number));
  nextResult = IDLE_READ_ABORTED;
  assert(AdvanceIMAPIdleExchange(&exchange, &conn, &timeout, 4, &signals) == IMAP_IDLE_EXCHANGE_ABORTED);
  assert(exchange.state.phase == IMAP_IDLE_FAILED);

  assert(StartIMAPIdleExchange(&exchange, &conn, &number));
  nextResult = IDLE_READ_PROGRESS; nextLine = "+ rea";
  assert(AdvanceIMAPIdleExchange(&exchange, &conn, &timeout, 4, &signals) == IMAP_IDLE_EXCHANGE_PROGRESS);
  nextResult = IDLE_READ_LINE; nextLine = "dy\r\n";
  assert(AdvanceIMAPIdleExchange(&exchange, &conn, &timeout, 4, &signals) == IMAP_IDLE_EXCHANGE_ESTABLISHED);
  nextLine = "* 9 FETCH (FLAGS (\\Seen))\r\n";
  assert(AdvanceIMAPIdleExchange(&exchange, &conn, &timeout, 4, &signals) == IMAP_IDLE_EXCHANGE_PROGRESS);
  assert(exchange.state.syncNeeded && exchange.state.phase == IMAP_IDLE_SEND_DONE);
  assert(AdvanceIMAPIdleExchange(&exchange, &conn, &timeout, 4, &signals) == IMAP_IDLE_EXCHANGE_PROGRESS);
  nextLine = "A999 OK wrong tag\r\n";
  assert(AdvanceIMAPIdleExchange(&exchange, &conn, &timeout, 4, &signals) == IMAP_IDLE_EXCHANGE_ERROR);
  assert(exchange.state.phase == IMAP_IDLE_FAILED);

  assert(StartIMAPIdleExchange(&exchange, &conn, &number));
  nextResult = IDLE_READ_CLOSED;
  assert(AdvanceIMAPIdleExchange(&exchange, &conn, &timeout, 4, &signals) == IMAP_IDLE_EXCHANGE_CLOSED);
  failWrite = 1;
  assert(!StartIMAPIdleExchange(&exchange, &conn, &number));
  assert(exchange.state.phase == IMAP_IDLE_FAILED);
  failWrite = 0;
  number = INT_MAX;
  assert(!StartIMAPIdleExchange(&exchange, &conn, &number));
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "exchange.c"
            executable = pathlib.Path(tmp) / "exchange"
            path.write_text(harness + types + implementation + main)
            subprocess.run(
                ["cc", "-std=gnu89", "-Wall", "-Wextra", "-Werror",
                 "-Wdeclaration-after-statement", str(path), "-o", str(executable)],
                check=True,
            )
            subprocess.run([str(executable)], check=True)


if __name__ == "__main__":
    unittest.main()
