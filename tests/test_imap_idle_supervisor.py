"""Host tests for the main-thread IMAP IDLE supervisor."""

import pathlib
import subprocess
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


class IMAPIdleSupervisorTest(unittest.TestCase):
    def test_worker_lifecycle_and_retry(self):
        source = (ROOT / "src/Timer.c").read_text()
        code = source[source.index("struct IMAPIdleSupervisor\n"):]
        header = (ROOT / "src/tcp/imap.h").read_text()
        start = header.index("enum IMAPIdleWorkerResult\n")
        worker_enum = header[start:header.index("};", start) + 2]
        harness = r'''
#include <assert.h>
#include <stdarg.h>
#include <stddef.h>
#include <stdlib.h>
typedef int BOOL;
#define TRUE 1
#define FALSE 0
#define TAG_DONE 0
#define TIMER_IMAPIDLE 0
#define TA_ListenIMAPInbox 1
#define TT_ListenIMAPInbox_ServerID 2
#define TT_ListenIMAPInbox_ListenerToken 3
#define DBF_TIMER 0
#define W(...) ((void)0)
#define E(...) ((void)0)
struct TRequest { void *tr; int isRunning, isPrepared; unsigned long seconds; };
struct MailServerNode {
  struct MailServerNode *next;
  int id, active;
  unsigned long imapIdleToken, imapPollToken;
  BOOL imapSyncPending, imapSyncRetry;
  struct TRequest downloadTimer;
  char hostname[32];
};
static struct { struct MailServerNode *imapServerList; } config, *C = &config;
static struct {
  int Terminating;
  void *configSemaphore;
  struct { struct TRequest timer[1]; } timerData;
} global, *G = &global;
#define IterateList(list, type, node) for ((node) = *(list); (node); (node) = (node)->next)
#define isServerActive(s) ((s)->active)
#define ObtainSemaphoreShared(s) ((void)0)
#define ReleaseSemaphore(s) ((void)0)
static int launches, fails, wakeups, stoppedTimers;
static int workerHandles[100];
static void (*duringLaunch)(void);
static void *DoAction(void *obj, int action, ...) {
  va_list ap; int tag, id = 0; unsigned long token = 0;
  (void)obj; assert(action == TA_ListenIMAPInbox);
  va_start(ap, action);
  while ((tag = va_arg(ap, int)) != TAG_DONE) {
    if (tag == TT_ListenIMAPInbox_ServerID) id = va_arg(ap, int);
    else if (tag == TT_ListenIMAPInbox_ListenerToken) token = va_arg(ap, unsigned long);
    else assert(0);
  }
  va_end(ap);
  assert(id && token);
  launches++;
  if (duringLaunch) { void (*hook)(void) = duringLaunch; duringLaunch = NULL; hook(); }
  return fails ? NULL : &workerHandles[launches];
}
static void WakeupThread(void *thread) { assert(thread); wakeups++; }
static void PrepareTRequest(struct TRequest *t, unsigned long seconds, unsigned long micros, BOOL absolute) {
  (void)micros; (void)absolute;
  assert(!t->isRunning && !t->isPrepared);
  t->isPrepared = 1; t->seconds = seconds;
}
static void StartTRequest(struct TRequest *t) {
  assert(t->isPrepared && !t->isRunning);
  t->isPrepared = 0; t->isRunning = 1;
}
static void StopTRequest(struct TRequest *t) {
  assert(t->isRunning); stoppedTimers++;
  t->isRunning = t->isPrepared = 0;
}
static void PrepareTimer(int id, unsigned long s, unsigned long us, BOOL abs) {
  assert(id == TIMER_IMAPIDLE); PrepareTRequest(&G->timerData.timer[id], s, us, abs);
}
static void StartTimer(int id) { StartTRequest(&G->timerData.timer[id]); }
void StopIMAPIdleSupervisor(int serverID);
'''
        main = r'''
static void tick(void) {
  struct TRequest *t = &G->timerData.timer[TIMER_IMAPIDLE];
  assert(t->isRunning && t->seconds == 10);
  t->isRunning = 0;
  ProcessIMAPIdleRetries();
  if (t->isPrepared) StartTimer(TIMER_IMAPIDLE);
}
static void *endingThread;
static unsigned long endingToken;
static void finishOther(void) {
  FinishIMAPIdleWorker(8, endingToken, endingThread, IMAP_IDLE_WORKER_STOPPED);
}
int main(void) {
  struct MailServerNode a = { .id = 7, .active = 1 };
  struct MailServerNode replacement = { .id = 7, .active = 1 };
  struct MailServerNode b = { .id = 8, .active = 1 };
  struct MailServerNode *account = &a;
  struct IMAPIdleSupervisor *s;
  void *first;
  unsigned long token;
  G->timerData.timer[0].tr = &global;
  C->imapServerList = &a; a.next = &b;
  assert(!StartIMAPIdleSupervisor(9));
  assert(StartIMAPIdleSupervisor(7) && StartIMAPIdleSupervisor(7) && launches == 1);
  s = FindIMAPIdleSupervisor(7); first = s->thread; token = s->token;
  assert(first && token == a.imapIdleToken);
  StopIMAPIdleSupervisor(7);
  assert(wakeups == 1 && a.imapIdleToken == 0);
  StopIMAPIdleSupervisor(7);
  assert(wakeups == 1);
  replacement.next = &b; C->imapServerList = &replacement; account = &replacement;
  assert(StartIMAPIdleSupervisor(7) && launches == 1);
  assert(account->imapIdleToken == 0);
  FinishIMAPIdleWorker(7, token + 1, first, IMAP_IDLE_WORKER_STOPPED);
  assert(s->thread == first);
  FinishIMAPIdleWorker(7, token, first, IMAP_IDLE_WORKER_STOPPED);
  assert(!s->thread && s->retryTicks == 1);
  tick();
  assert(launches == 2 && s->thread && s->token != token);
  first = s->thread; token = s->token;

  account->downloadTimer.isRunning = 1;
  FinishIMAPIdleWorker(7, token, first, IMAP_IDLE_WORKER_DISCONNECTED);
  assert(account->imapSyncPending && account->imapSyncRetry && stoppedTimers == 1);
  assert(account->downloadTimer.isRunning && account->downloadTimer.seconds == 1);
  assert(s->retryTicks == 1 && s->backoffTicks == 2);
  fails = 1; tick();
  assert(!s->thread && s->retryTicks == 2 && s->backoffTicks == 4);
  tick(); assert(s->retryTicks == 1);
  fails = 0; tick();
  assert(s->thread && s->token != token);
  NoteIMAPIdleActivity(7, s->token);
  assert(s->backoffTicks == 1);
  FinishIMAPIdleWorker(7, s->token, s->thread, IMAP_IDLE_WORKER_UNSUPPORTED);
  assert(s->retryTicks == 30 && s->backoffTicks == 30);
  StopIMAPIdleSupervisor(7);
  assert(!FindIMAPIdleSupervisor(7));

  account->imapSyncPending = account->imapSyncRetry = 0;
  assert(StartIMAPIdleSupervisor(7));
  s = FindIMAPIdleSupervisor(7);
  FinishIMAPIdleWorker(7, s->token, s->thread, IMAP_IDLE_WORKER_CONNECT_ERROR);
  assert(!account->imapSyncPending && !account->imapSyncRetry);
  tick();
  FinishIMAPIdleWorker(7, s->token, s->thread, IMAP_IDLE_WORKER_LISTENER_ABORTED);
  assert(account->imapSyncPending && account->imapSyncRetry);
  C->imapServerList = &b;
  tick(); tick();
  assert(!FindIMAPIdleSupervisor(7));
  C->imapServerList = account;

  assert(StartIMAPIdleSupervisor(8));
  s = FindIMAPIdleSupervisor(8); endingThread = s->thread; endingToken = s->token;
  StopIMAPIdleSupervisor(8);
  fails = 1; assert(StartIMAPIdleSupervisor(7)); fails = 0;
  duringLaunch = finishOther;
  tick();
  assert(!FindIMAPIdleSupervisor(8) && FindIMAPIdleSupervisor(7)->thread);
  s = FindIMAPIdleSupervisor(7);
  G->Terminating = 1;
  FinishIMAPIdleWorker(7, s->token, s->thread, IMAP_IDLE_WORKER_DISCONNECTED);
  assert(!FindIMAPIdleSupervisor(7) && !StartIMAPIdleSupervisor(7));
  StopAllIMAPIdleSupervisors();
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "supervisor.c"
            executable = pathlib.Path(tmp) / "supervisor"
            path.write_text(harness + worker_enum + code + main)
            subprocess.run(
                ["cc", "-std=gnu89", "-Wall", "-Wextra", "-Werror",
                 "-Wdeclaration-after-statement", str(path), "-o", str(executable)],
                check=True,
            )
            subprocess.run([str(executable)], check=True)


if __name__ == "__main__":
    unittest.main()
