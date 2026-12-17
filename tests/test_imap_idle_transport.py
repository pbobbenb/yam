"""Host checks for interruptible IMAP IDLE reads."""

import pathlib
import subprocess
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


class IMAPIdleTransportTest(unittest.TestCase):
    def test_idle_line_reader(self):
        source = (ROOT / "src/tcp/Connection.c").read_text()
        start = source.index("enum IdleReadResult ReceiveIdleLine(")
        implementation = source[start:source.index("/// ReadFromHostBuffered", start)]
        header = (ROOT / "src/tcp/Connection.h").read_text()
        start = header.index("enum IdleReadResult\n")
        result_enum = header[start:header.index("// flags for SendToHost()", start)]
        harness = r'''
#include <assert.h>
#include <errno.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>
typedef long LONG;
typedef unsigned long ULONG;
typedef intptr_t IPTR;
typedef void *APTR;
typedef int BOOL;
#define TRUE 1
#define FALSE 0
#define INVALID_SOCKET -1
#define CONNECTERR_NOT_CONNECTED -12
#define CONNECTERR_UNKNOWN_ERROR -2
#define SSL_ERROR_ZERO_RETURN 1
#define SSL_ERROR_WANT_READ 2
#define SSL_ERROR_WANT_WRITE 3
#define SBTM_GETREF(x) (x)
#define SBTC_ERRNO 1
#define TAG_END 0
#define DBF_NET 0
#define W(...) ((void)0)
#define E(...) ((void)0)
#define GET_SOCKETBASE(conn) ((void)(conn))
#define FD_ZERO(fds) ((fds)->set = 0)
#define FD_SET(fd, fds) ((void)(fd), (fds)->set = 1)
#define FD_ISSET(fd, fds) ((void)(fd), (fds)->set)
#ifdef UNSIGNED_TIMEVAL
struct timeval { unsigned long tv_sec, tv_usec; };
#else
struct timeval { long tv_sec, tv_usec; };
#endif
struct fake_fdset { int set; };
struct TagItem { int ti_Tag; IPTR ti_Data; };
struct Connection {
  int socket, sslObject;
  void *ssl;
  char *receiveBuffer, *receivePtr;
  int receiveCount, receiveBufferSize;
  struct fake_fdset fdset;
  struct timeval timeout;
  int error, isConnected, abort;
};
static ULONG pending, waitSignals;
static int aborted, sslError, socketError, waitResult, waitWrite, waitCalls, reads;
static const char *input;
static int inputLength, sslMode;
static ULONG SetSignal(ULONG value, ULONG mask) {
  ULONG old = pending; pending = (pending & ~mask) | (value & mask); return old;
}
static int ThreadWasAborted(void) { return aborted; }
static void ERR_clear_error(void) {}
static int read_data(char *buffer, int size) {
  int n;
  reads++;
  if(inputLength <= 0) return inputLength;
  n = inputLength < size ? inputLength : size;
  memcpy(buffer, input, n);
  input += n; inputLength -= n;
  return n;
}
static int SSL_read(void *ssl, char *buffer, int size) {
  (void)ssl;
  if(sslMode) { reads++; return -1; }
  return read_data(buffer, size);
}
static int SSL_get_error(void *ssl, int result) { (void)ssl; (void)result; return sslError; }
static int fake_recv(int socket, char *buffer, int size, int flags) {
  (void)socket; (void)flags;
  if(socketError) { reads++; return -1; }
  return read_data(buffer, size);
}
#define recv fake_recv
static void SocketBaseTagList(struct TagItem *tags) { *(LONG *)tags[0].ti_Data = socketError; }
static LONG WaitSelect(int nfds, struct fake_fdset *rd, struct fake_fdset *wr,
                       void *except, struct timeval *timeout, ULONG *signals) {
  (void)nfds; (void)except; (void)timeout;
  waitCalls++; waitWrite = wr != NULL;
  assert((rd != NULL) != (wr != NULL));
  *signals = waitSignals & *signals;
  return waitResult;
}
'''
        main = r'''
int main(void) {
  struct Connection conn = {0};
  struct timeval timeout = {29, 0};
  char network[64], line[64] = "";
  size_t length = 0;
  ULONG signals;
  conn.socket = 4;
  conn.isConnected = 1;
  conn.receiveBuffer = network;
  conn.receiveBufferSize = sizeof(network);
  conn.ssl = &conn.sslObject;

  input = "* 3 EXISTS\r\n* 4 EXISTS\r\n";
  inputLength = (int)strlen(input);
  assert(ReceiveIdleLine(&conn, line, sizeof(line), &length, &timeout, 4, &signals) == IDLE_READ_LINE);
  assert(!strcmp(line, "* 3 EXISTS\r\n") && conn.receiveCount > 0 && reads == 1);
  length = 0;
  assert(ReceiveIdleLine(&conn, line, sizeof(line), &length, &timeout, 4, &signals) == IDLE_READ_LINE);
  assert(!strcmp(line, "* 4 EXISTS\r\n") && reads == 1);

  length = 0; input = "* 12 "; inputLength = 5;
  assert(ReceiveIdleLine(&conn, line, sizeof(line), &length, &timeout, 4, &signals) == IDLE_READ_PROGRESS);
  assert(length == 5 && !strcmp(line, "* 12 "));
  sslMode = 1; sslError = SSL_ERROR_WANT_READ; waitResult = 0; waitSignals = 0;
  assert(ReceiveIdleLine(&conn, line, sizeof(line), &length, &timeout, 4, &signals) == IDLE_READ_TIMEOUT);
  assert(length == 5 && !waitWrite && conn.error == 0);
  sslMode = 0; input = "EXISTS\r\n"; inputLength = 8;
  assert(ReceiveIdleLine(&conn, line, sizeof(line), &length, &timeout, 4, &signals) == IDLE_READ_LINE);
  assert(!strcmp(line, "* 12 EXISTS\r\n"));

  length = 0; sslMode = 1; sslError = SSL_ERROR_WANT_WRITE; waitResult = 1;
  assert(ReceiveIdleLine(&conn, line, sizeof(line), &length, &timeout, 4, &signals) == IDLE_READ_PROGRESS);
  assert(waitWrite);
  waitSignals = 4; waitResult = 1;
  assert(ReceiveIdleLine(&conn, line, sizeof(line), &length, &timeout, 4, &signals) == IDLE_READ_SIGNAL);
  assert(signals == 4);
  pending = 4; waitSignals = 0;
  { int oldReads = reads;
    assert(ReceiveIdleLine(&conn, line, sizeof(line), &length, &timeout, 4, &signals) == IDLE_READ_SIGNAL);
    assert(signals == 4 && reads == oldReads);
  }
    waitResult = -1;
    assert(ReceiveIdleLine(&conn, line, sizeof(line), &length, &timeout, 4, &signals) == IDLE_READ_ERROR);
  aborted = 1;
  assert(ReceiveIdleLine(&conn, line, sizeof(line), &length, &timeout, 4, &signals) == IDLE_READ_ABORTED);
  aborted = 0; sslError = SSL_ERROR_ZERO_RETURN;
  assert(ReceiveIdleLine(&conn, line, sizeof(line), &length, &timeout, 4, &signals) == IDLE_READ_CLOSED);
  sslError = 99;
  assert(ReceiveIdleLine(&conn, line, sizeof(line), &length, &timeout, 4, &signals) == IDLE_READ_ERROR);

  conn.error = 0; conn.ssl = NULL; socketError = EAGAIN; waitResult = 0;
  assert(ReceiveIdleLine(&conn, line, sizeof(line), &length, &timeout, 4, &signals) == IDLE_READ_TIMEOUT);
  socketError = EINTR;
  assert(ReceiveIdleLine(&conn, line, sizeof(line), &length, &timeout, 4, &signals) == IDLE_READ_PROGRESS);
  socketError = EIO;
  assert(ReceiveIdleLine(&conn, line, sizeof(line), &length, &timeout, 4, &signals) == IDLE_READ_ERROR);
  conn.error = 0; socketError = 0; input = "123456"; inputLength = 6;
  assert(ReceiveIdleLine(&conn, line, 4, &length, &timeout, 4, &signals) == IDLE_READ_ERROR);
  assert(conn.error == CONNECTERR_UNKNOWN_ERROR);

  conn.receiveCount = 0; length = 0; input = "a\0b\n"; inputLength = 4;
  assert(ReceiveIdleLine(&conn, line, sizeof(line), &length, &timeout, 4, &signals) == IDLE_READ_ERROR);
  conn.receiveCount = 0; length = 0; inputLength = 0;
  assert(ReceiveIdleLine(&conn, line, sizeof(line), &length, &timeout, 4, &signals) == IDLE_READ_CLOSED);
  conn.receiveCount = -1;
  assert(ReceiveIdleLine(&conn, line, sizeof(line), &length, &timeout, 4, &signals) == IDLE_READ_ERROR);
  conn.receiveCount = 1; conn.receivePtr = NULL;
  assert(ReceiveIdleLine(&conn, line, sizeof(line), &length, &timeout, 4, &signals) == IDLE_READ_ERROR);
  assert(ReceiveIdleLine(NULL, line, sizeof(line), &length, &timeout, 4, &signals) == IDLE_READ_ERROR);
  conn.receiveCount = 0; conn.receivePtr = network;
  timeout.tv_usec = 1000000;
  assert(ReceiveIdleLine(&conn, line, sizeof(line), &length, &timeout, 4, &signals) == IDLE_READ_ERROR);
#ifndef UNSIGNED_TIMEVAL
  timeout.tv_usec = 0; timeout.tv_sec = -1;
  assert(ReceiveIdleLine(&conn, line, sizeof(line), &length, &timeout, 4, &signals) == IDLE_READ_ERROR);
  timeout.tv_sec = 0; timeout.tv_usec = -1;
  assert(ReceiveIdleLine(&conn, line, sizeof(line), &length, &timeout, 4, &signals) == IDLE_READ_ERROR);
#endif
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "transport.c"
            executable = pathlib.Path(tmp) / "transport"
            path.write_text(harness + result_enum + implementation + main)
            for define in ([], ["-DUNSIGNED_TIMEVAL"]):
                subprocess.run(
                    ["cc", "-std=gnu89", "-Wall", "-Wextra", "-Werror",
                     "-Wdeclaration-after-statement", *define, str(path), "-o", str(executable)],
                    check=True,
                )
                subprocess.run([str(executable)], check=True)


if __name__ == "__main__":
    unittest.main()
