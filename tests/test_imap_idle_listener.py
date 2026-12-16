"""Host checks for the IMAP IDLE listener loop."""

import pathlib
import subprocess
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


class IMAPIdleListenerTest(unittest.TestCase):
    def test_listener_renewal_and_shutdown(self):
        source = (ROOT / "src/tcp/imap.c").read_text()
        protocol = source[source.index("BOOL InitIMAPIdle("):source.index("struct IMAPCapabilityData\n")]
        listener = source[source.index("static void RestartIMAPIdleTimer("):]
        header = (ROOT / "src/tcp/imap.h").read_text()
        types = header[header.index("enum IMAPIdlePhase"):header.index("#define IMAP_STATE_FILE")]
        harness = r'''
#include <assert.h>
#include <ctype.h>
#include <limits.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <sys/time.h>
typedef int BOOL;
typedef long LONG;
typedef unsigned long ULONG;
#define TRUE 1
#define FALSE 0
#define DBF_NET 0
#define W(...) ((void)0)
#define E(...) ((void)0)
#define strnicmp strncasecmp
struct Connection { int unused; };
struct MailServerNode;
enum IdleReadResult {
  IDLE_READ_LINE, IDLE_READ_PROGRESS, IDLE_READ_TIMEOUT, IDLE_READ_SIGNAL,
  IDLE_READ_ABORTED, IDLE_READ_CLOSED, IDLE_READ_ERROR
};
struct Input { enum IdleReadResult result; const char *line; ULONG signals; };
static struct Input inputs[32];
static int inputIndex, notifyCount, notifyFails, aborted, timerInit, timerCleanup, timerRunning;
static ULONG timerStarts[32];
static ULONG pendingSignals;
static int timerCount;
static char sent[512];
static BOOL IsMainThread(void) { return FALSE; }
static BOOL SetConnectionBackground(struct Connection *conn) { return conn != NULL; }
static BOOL InitThreadTimer(void) { timerInit++; return TRUE; }
static void CleanupThreadTimer(void) { timerCleanup++; }
static LONG ThreadTimerSignal(void) { return 4; }
static ULONG ThreadAbortSignal(void) { return 2; }
static ULONG ThreadWakeupSignal(void) { return 3; }
static BOOL ThreadWasAborted(void) { return aborted; }
static void StopThreadTimer(void) { timerRunning = 0; }
static ULONG SetSignal(ULONG value, ULONG mask) {
  ULONG old = pendingSignals; pendingSignals = (pendingSignals & ~mask) | (value & mask); return old;
}
static void StartThreadTimer(ULONG seconds, ULONG micros) {
  assert(!timerRunning && micros == 0 && timerCount < 32);
  timerRunning = 1; timerStarts[timerCount++] = seconds;
}
static int SendLineToHost(struct Connection *conn, const char *line) {
  (void)conn; assert(strlen(sent) + strlen(line) < sizeof(sent)); strcat(sent, line);
  return (int)strlen(line);
}
static enum IdleReadResult ReceiveIdleLine(struct Connection *conn, char *line, size_t capacity,
    size_t *length, const struct timeval *timeout, ULONG mask, ULONG *signals) {
  struct Input *input = &inputs[inputIndex++];
  (void)conn; assert(timeout->tv_sec == 29 * 60 && timeout->tv_usec == 0);
  assert(mask == (4 | 8 | 16)); *signals = input->signals;
  if(input->result == IDLE_READ_LINE) {
    size_t n = strlen(input->line); assert(*length + n < capacity);
    memcpy(line + *length, input->line, n + 1); *length += n;
  }
  return input->result;
}
static BOOL notify(void *context) {
  assert(context == &notifyCount); notifyCount++;
  return !notifyFails;
}
static void reset(void) {
  memset(inputs, 0, sizeof(inputs)); memset(sent, 0, sizeof(sent));
  inputIndex = notifyCount = notifyFails = aborted = timerInit = timerCleanup = timerRunning = timerCount = 0;
  pendingSignals = 0;
}
'''
        main = r'''
int main(void) {
  struct Connection conn = {0};
  int number = 1;
  reset();
  inputs[0] = (struct Input){IDLE_READ_LINE, "+ ready\r\n", 0};
  inputs[1] = (struct Input){IDLE_READ_LINE, "* OK still here\r\n", 0};
  inputs[2] = (struct Input){IDLE_READ_LINE, "* 3 EXISTS\r\n", 0};
  inputs[3] = (struct Input){IDLE_READ_LINE, "* 2 EXPUNGE\r\n", 0};
  inputs[4] = (struct Input){IDLE_READ_LINE, "A001 OK finished\r\n", 0};
  inputs[5] = (struct Input){IDLE_READ_LINE, "+ ready\r\n", 0};
  inputs[6] = (struct Input){IDLE_READ_SIGNAL, NULL, 16};
  inputs[7] = (struct Input){IDLE_READ_LINE, "A002 OK renewed\r\n", 0};
  inputs[8] = (struct Input){IDLE_READ_LINE, "+ ready\r\n", 0};
  inputs[9] = (struct Input){IDLE_READ_SIGNAL, NULL, 8};
  inputs[10] = (struct Input){IDLE_READ_LINE, "A003 OK stopped\r\n", 0};
  assert(RunIMAPIdleListener(&conn, &number, notify, &notifyCount) == IMAP_IDLE_LISTENER_STOPPED);
  assert(!strcmp(sent, "A001 IDLE\r\nDONE\r\nA002 IDLE\r\nDONE\r\nA003 IDLE\r\nDONE\r\n"));
  assert(number == 4 && notifyCount == 5 && timerCount == 9);
  assert(timerStarts[0] == 60 && timerStarts[1] == 27 * 60 && timerStarts[2] == 60);
  assert(timerStarts[3] == 60 && timerStarts[4] == 27 * 60 && timerStarts[5] == 60);
  assert(timerStarts[6] == 60 && timerStarts[7] == 27 * 60 && timerStarts[8] == 60);
  assert(timerInit == 1 && timerCleanup == 1 && !timerRunning);

  reset(); number = 1;
  inputs[0] = (struct Input){IDLE_READ_SIGNAL, NULL, 8};
  inputs[1] = (struct Input){IDLE_READ_LINE, "+ ready\r\n", 0};
  inputs[2] = (struct Input){IDLE_READ_LINE, "A001 OK stopped\r\n", 0};
  assert(RunIMAPIdleListener(&conn, &number, notify, &notifyCount) == IMAP_IDLE_LISTENER_STOPPED);
  assert(!strcmp(sent, "A001 IDLE\r\nDONE\r\n") && notifyCount == 0);

  reset(); number = 1;
  inputs[0] = (struct Input){IDLE_READ_SIGNAL, NULL, 16};
  assert(RunIMAPIdleListener(&conn, &number, notify, &notifyCount) == IMAP_IDLE_LISTENER_ERROR);
  assert(!strcmp(sent, "A001 IDLE\r\n") && timerCleanup == 1);

  reset(); number = 1;
  inputs[0] = (struct Input){IDLE_READ_LINE, "+ ready\r\n", 0};
  inputs[1] = (struct Input){IDLE_READ_LINE, "* 3 EXISTS\r\n", 0};
  inputs[2] = (struct Input){IDLE_READ_SIGNAL, NULL, 16};
  assert(RunIMAPIdleListener(&conn, &number, notify, &notifyCount) == IMAP_IDLE_LISTENER_ERROR);
  assert(!strcmp(sent, "A001 IDLE\r\nDONE\r\n"));
  assert(notifyCount == 2);

  reset(); number = 1;
  inputs[0] = (struct Input){IDLE_READ_LINE, "A001 BAD no IDLE\r\n", 0};
  assert(RunIMAPIdleListener(&conn, &number, notify, &notifyCount) == IMAP_IDLE_LISTENER_REJECTED);
  reset(); number = 1;
  inputs[0] = (struct Input){IDLE_READ_CLOSED, NULL, 0};
  assert(RunIMAPIdleListener(&conn, &number, notify, &notifyCount) == IMAP_IDLE_LISTENER_DISCONNECTED);
  reset(); number = 1;
  inputs[0] = (struct Input){IDLE_READ_ABORTED, NULL, 0};
  assert(RunIMAPIdleListener(&conn, &number, notify, &notifyCount) == IMAP_IDLE_LISTENER_ABORTED);
  reset(); number = 1; notifyFails = 1;
  inputs[0] = (struct Input){IDLE_READ_LINE, "+ ready\r\n", 0};
  assert(RunIMAPIdleListener(&conn, &number, notify, &notifyCount) == IMAP_IDLE_LISTENER_ERROR);
  assert(notifyCount == 1 && timerCleanup == 1);
  reset(); number = 1; pendingSignals = 8;
  assert(RunIMAPIdleListener(&conn, &number, notify, &notifyCount) == IMAP_IDLE_LISTENER_STOPPED);
  assert(number == 1 && sent[0] == '\0' && timerCleanup == 1);
  reset(); number = 1;
  inputs[0] = (struct Input){IDLE_READ_LINE, "+ ready\r\n", 0};
  inputs[1] = (struct Input){IDLE_READ_SIGNAL, NULL, 8 | 16};
  inputs[2] = (struct Input){IDLE_READ_LINE, "A001 OK stopped\r\n", 0};
  assert(RunIMAPIdleListener(&conn, &number, notify, &notifyCount) == IMAP_IDLE_LISTENER_STOPPED);
  assert(!strcmp(sent, "A001 IDLE\r\nDONE\r\n"));
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "listener.c"
            executable = pathlib.Path(tmp) / "listener"
            path.write_text(harness + types + protocol + listener + main)
            subprocess.run(
                ["cc", "-std=gnu89", "-Wall", "-Wextra", "-Werror",
                 "-Wdeclaration-after-statement", str(path), "-o", str(executable)],
                check=True,
            )
            subprocess.run([str(executable)], check=True)


if __name__ == "__main__":
    unittest.main()
