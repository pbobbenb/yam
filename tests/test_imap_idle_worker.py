"""Host checks for IDLE worker ownership and notification delivery."""

import pathlib
import subprocess
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


def enum(source, name):
    start = source.index("enum " + name + "\n")
    return source[start:source.index("};", start) + 2]


class IMAPIdleWorkerTest(unittest.TestCase):
    def test_worker_generation_and_cleanup(self):
        source = (ROOT / "src/Threads.c").read_text()
        start = source.index("struct IMAPIdleWorkerContext\n")
        code = source[start:source.index("static BOOL IsCurrentIMAPPoll(", start)]
        header = (ROOT / "src/tcp/imap.h").read_text()
        enums = "\n".join(enum(header, name) for name in (
            "IMAPIdleConnectResult", "IMAPIdleListenerResult", "IMAPIdleWorkerResult"
        ))
        harness = r'''
#include <assert.h>
#include <stddef.h>
typedef int BOOL;
#define TRUE 1
#define FALSE 0
#define MUIM_YAMApplication_QueueIMAPIdleSync 42
struct MailServerNode { struct MailServerNode *next; int id, active; unsigned long imapIdleToken; };
struct Connection { int unused; };
static struct { int Terminating; void *configSemaphore, *App; } global, *G = &global;
static struct { struct MailServerNode *imapServerList; } config, *C = &config;
#define isServerActive(s) ((s)->active)
#define IterateList(list, type, node) for((node) = *(list); (node) != NULL; (node) = (node)->next)
static int locked, aborted, abortDuringConnect, deleted, calls, listenerCalls, notifications, failNotify;
static int lastServer;
static unsigned long lastToken;
static struct Connection session;
static BOOL ThreadWasAborted(void) { return aborted; }
static void ObtainSemaphoreShared(void *sem) { (void)sem; assert(!locked); locked = 1; }
static void ReleaseSemaphore(void *sem) { (void)sem; assert(locked); locked = 0; }
static BOOL PushMethodOnStack(void *app, int count, int method, int server, unsigned long token) {
  (void)app; assert(!locked && count == 3 && method == 42);
  notifications++; lastServer = server; lastToken = token; return !failNotify;
}
static void DeleteConnection(struct Connection *conn) { assert(!locked && conn == &session); deleted++; }
'''
        stubs = r'''
static enum IMAPIdleConnectResult connectResult;
static enum IMAPIdleListenerResult listenerResult;
static enum IMAPIdleConnectResult ConnectIMAPIdleInbox(struct MailServerNode *server,
    struct Connection **conn, int *commandNumber) {
  assert(locked && server); calls++; *commandNumber = 4;
  if(abortDuringConnect) aborted = 1;
  *conn = connectResult == IMAP_IDLE_CONNECT_READY ? &session : NULL;
  return connectResult;
}
static enum IMAPIdleListenerResult RunIMAPIdleListener(struct Connection *conn,
    int *commandNumber, BOOL (*notify)(void *), void *context) {
  assert(!locked && conn == &session && *commandNumber == 4); listenerCalls++;
  if(!notify(context)) return IMAP_IDLE_LISTENER_ERROR;
  return listenerResult;
}
'''
        main = r'''
int main(void) {
  struct MailServerNode account = {NULL, 7, 1, 123};
  C->imapServerList = &account;
  assert(ListenIMAPInbox(7, 0) == IMAP_IDLE_WORKER_STALE);
  assert(ListenIMAPInbox(7, 122) == IMAP_IDLE_WORKER_STALE && calls == 0);
  account.active = 0;
  assert(ListenIMAPInbox(7, 123) == IMAP_IDLE_WORKER_STALE && calls == 0);
  account.active = 1;
  connectResult = IMAP_IDLE_CONNECT_READY; listenerResult = IMAP_IDLE_LISTENER_STOPPED;
  assert(ListenIMAPInbox(7, 123) == IMAP_IDLE_WORKER_STOPPED);
  assert(calls == 1 && listenerCalls == 1 && notifications == 1 && deleted == 1);
  assert(lastServer == 7 && lastToken == 123 && !locked);
  connectResult = IMAP_IDLE_CONNECT_UNSUPPORTED;
  assert(ListenIMAPInbox(7, 123) == IMAP_IDLE_WORKER_UNSUPPORTED && deleted == 1);
  connectResult = IMAP_IDLE_CONNECT_ERROR;
  assert(ListenIMAPInbox(7, 123) == IMAP_IDLE_WORKER_CONNECT_ERROR && deleted == 1);
  connectResult = IMAP_IDLE_CONNECT_READY; abortDuringConnect = 1;
  assert(ListenIMAPInbox(7, 123) == IMAP_IDLE_WORKER_ABORTED && deleted == 2);
  aborted = abortDuringConnect = 0;
  listenerResult = IMAP_IDLE_LISTENER_REJECTED;
  assert(ListenIMAPInbox(7, 123) == IMAP_IDLE_WORKER_REJECTED);
  listenerResult = IMAP_IDLE_LISTENER_DISCONNECTED;
  assert(ListenIMAPInbox(7, 123) == IMAP_IDLE_WORKER_DISCONNECTED);
  listenerResult = IMAP_IDLE_LISTENER_ABORTED;
  assert(ListenIMAPInbox(7, 123) == IMAP_IDLE_WORKER_LISTENER_ABORTED);
  failNotify = 1;
  assert(ListenIMAPInbox(7, 123) == IMAP_IDLE_WORKER_ERROR);
  global.Terminating = 1;
  assert(ListenIMAPInbox(7, 123) == IMAP_IDLE_WORKER_STALE);
  assert(!locked);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "worker.c"
            executable = pathlib.Path(tmp) / "worker"
            path.write_text(harness + enums + stubs + code + main)
            subprocess.run(
                ["cc", "-std=gnu89", "-Wall", "-Wextra", "-Werror",
                 "-Wdeclaration-after-statement", str(path), "-o", str(executable)],
                check=True,
            )
            subprocess.run([str(executable)], check=True)

    def test_method_stack_reports_argument_allocation_failure(self):
        source = (ROOT / "src/MethodStack.c").read_text()
        start = source.index("BOOL PushMethodOnStackA(")
        code = source[start:source.index("/// PushMethodOnStackWait", start)]
        harness = r'''
#include <assert.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
typedef int BOOL;
typedef unsigned long ULONG;
typedef uintptr_t IPTR;
typedef void Object;
#define TRUE 1
#define FALSE 0
#define ENTER() ((void)0)
#define LEAVE() ((void)0)
#define RETURN(x) ((void)0)
#define ASOT_MESSAGE 1
#define ASOMSG_Size 2
#define TAG_DONE 0
#define DBF_ALWAYS 0
#define E(...) ((void)0)
struct Message { int unused; };
struct TagItem { IPTR value; };
struct PushedMethod { struct Message msg; Object *object; ULONG flags, argCount; IPTR *args; };
static struct { void *methodStack; } global, *G = &global;
static int failMessage, failArgs, freed, pushed;
static struct PushedMethod *queued;
static void *AllocSysObjectTags(int type, ...) {
  assert(type == ASOT_MESSAGE); return failMessage ? NULL : malloc(sizeof(struct PushedMethod));
}
static void FreeSysObject(int type, void *object) { assert(type == ASOT_MESSAGE); freed++; free(object); }
static void *memdup(const void *src, size_t size) {
  void *p; if(failArgs) return NULL; p = malloc(size); assert(p); memcpy(p, src, size); return p;
}
static void PutMsg(void *port, struct Message *message) {
  (void)port; pushed++; queued = (struct PushedMethod *)message;
}
'''
        main = r'''
int main(void) {
  struct TagItem args[3] = {{11}, {22}, {33}};
  failMessage = 1;
  assert(!PushMethodOnStackA(NULL, 3, args) && pushed == 0 && freed == 0);
  failMessage = 0; failArgs = 1;
  assert(!PushMethodOnStackA(NULL, 3, args) && pushed == 0 && freed == 1);
  failArgs = 0;
  assert(PushMethodOnStackA(NULL, 3, args) && pushed == 1);
  args[1].value = 99;
  assert(queued->argCount == 3 && queued->args[1] == 22);
  free(queued->args); FreeSysObject(ASOT_MESSAGE, queued);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "method.c"
            executable = pathlib.Path(tmp) / "method"
            path.write_text(harness + code + main)
            subprocess.run(
                ["cc", "-std=gnu89", "-Wall", "-Wextra", "-Werror",
                 "-Wdeclaration-after-statement", str(path), "-o", str(executable)],
                check=True,
            )
            subprocess.run([str(executable)], check=True)


if __name__ == "__main__":
    unittest.main()
