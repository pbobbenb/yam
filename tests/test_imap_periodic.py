"""Host tests for automatic IMAP Inbox polling."""

import pathlib
import subprocess
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


class IMAPPeriodicTest(unittest.TestCase):
    def test_scheduling_and_completion(self):
        source = (ROOT / "src/Timer.c").read_text()
        start = source.index("static unsigned long imapPollSequence;")
        end = source.index("/// ProcessTimerEvent", start)
        implementation = source[start:end]
        harness = r'''
#include <assert.h>
#include <stdarg.h>
#include <stdio.h>
#include <string.h>
#include <strings.h>
typedef int BOOL;
typedef unsigned long ULONG;
typedef void *APTR;
#define TRUE 1
#define FALSE 0
#define SIZE_PATHFILE 128
#define SIZE_NAME 128
#define IMAP_SYNC_BUSY 2
#define TA_SyncIMAPFolder 1
#define TA_DiscoverIMAPMailboxes 2
#define TT_SyncIMAPFolder_ServerID 10
#define TT_SyncIMAPFolder_FolderID 11
#define TT_SyncIMAPFolder_Delimiter 12
#define TT_SyncIMAPFolder_Mailbox 13
#define TT_SyncIMAPFolder_AccountKey 14
#define TT_SyncIMAPFolder_PollToken 15
#define TT_DiscoverIMAPMailboxes_ServerID 16
#define TT_DiscoverIMAPMailboxes_PollToken 17
#define TAG_DONE 0
#define DBF_TIMER 0
#define W(...) ((void)0)
#define stricmp strcasecmp
struct TRequest { unsigned long seconds; int running; };
struct Folder {
  int ID, group;
  unsigned char imapDelimiter;
  char imapAccountKey[128], imapMailbox[128];
};
struct FolderNode { struct FolderNode *next; struct Folder *folder; };
struct MailServerNode {
  struct MailServerNode *next;
  int id, active, periodic, downloadInterval;
  unsigned long imapPollToken;
  char hostname[32];
  struct TRequest downloadTimer;
};
struct Config { struct MailServerNode *imapServerList; };
static struct Config config, *C = &config;
static struct { int Terminating; void *configSemaphore; struct FolderNode *folders; } global, *G = &global;
#define IterateList(list, type, node) for ((node) = *(list); (node); (node) = (node)->next)
#define ForEachFolderNode(list, node) for ((node) = (list); (node); (node) = (node)->next)
#define LockFolderListShared(list) ((void)0)
#define UnlockFolderList(list) ((void)0)
#define ObtainSemaphoreShared(s) ((void)0)
#define ReleaseSemaphore(s) ((void)0)
#define isGroupFolder(f) ((f)->group)
#define isServerActive(s) ((s)->active)
#define hasServerDownloadPeriodically(s) ((s)->periodic)
static int actionType, failAction;
static unsigned long actionToken;
static char actionMailbox[128];
static void BuildIMAPFolderNames(const struct MailServerNode *s, const char *mailbox,
                                 char *key, size_t keySize, char *name, size_t nameSize) {
  (void)mailbox; (void)name; (void)nameSize;
  snprintf(key, keySize, "account-%d", s->id);
}
static APTR DoAction(void *obj, int action, ...) {
  va_list ap; int tag;
  (void)obj;
  actionType = action;
  va_start(ap, action);
  while ((tag = va_arg(ap, int)) != TAG_DONE) {
    if (tag == TT_SyncIMAPFolder_Mailbox || tag == TT_SyncIMAPFolder_AccountKey) {
      const char *value = va_arg(ap, const char *);
      if (tag == TT_SyncIMAPFolder_Mailbox) strcpy(actionMailbox, value);
    } else if (tag == TT_SyncIMAPFolder_PollToken || tag == TT_DiscoverIMAPMailboxes_PollToken) {
      actionToken = va_arg(ap, unsigned long);
    } else {
      (void)va_arg(ap, int);
    }
  }
  va_end(ap);
  return failAction ? NULL : C;
}
static void PrepareTRequest(struct TRequest *timer, ULONG seconds, ULONG micros, BOOL absolute) {
  (void)micros; (void)absolute; timer->seconds = seconds;
}
static void StartTRequest(struct TRequest *timer) { timer->running = 1; }
'''
        main = r'''
int main(void) {
  struct MailServerNode account = { .id = 7, .active = 1, .periodic = 1, .downloadInterval = 5 };
  struct Folder folder = { .ID = 23, .imapDelimiter = '/', .imapAccountKey = "account-7", .imapMailbox = "Inbox" };
  struct FolderNode node = { NULL, &folder };
  unsigned long oldToken;
  C->imapServerList = &account;
  G->folders = &node;
  ScheduleIMAPPoll(&account);
  assert(actionType == TA_SyncIMAPFolder && !strcmp(actionMailbox, "Inbox"));
  assert(actionToken != 0 && actionToken == account.imapPollToken);
  FinishIMAPPoll(7, actionToken, IMAP_SYNC_BUSY, FALSE);
  assert(account.imapPollToken == 0 && account.downloadTimer.seconds == 10);
  ScheduleIMAPPoll(&account);
  oldToken = actionToken;
  ScheduleIMAPPoll(&account);
  account.downloadTimer.seconds = 0;
  FinishIMAPPoll(7, oldToken, TRUE, FALSE);
  assert(account.downloadTimer.seconds == 0 && account.imapPollToken == actionToken);
  FinishIMAPPoll(7, actionToken, TRUE, FALSE);
  assert(account.downloadTimer.seconds == 300 && account.imapPollToken == 0);
  G->folders = NULL;
  ScheduleIMAPPoll(&account);
  assert(actionType == TA_DiscoverIMAPMailboxes);
  FinishIMAPPoll(7, actionToken, TRUE, TRUE);
  assert(account.downloadTimer.seconds == 300);
  ScheduleIMAPPoll(&account);
  G->folders = &node;
  FinishIMAPPoll(7, actionToken, TRUE, TRUE);
  assert(account.downloadTimer.seconds == 1);
  ScheduleIMAPPoll(&account);
  account.periodic = 0;
  account.downloadTimer.seconds = 0;
  FinishIMAPPoll(7, actionToken, TRUE, FALSE);
  assert(account.downloadTimer.seconds == 0);
  account.periodic = 1;
  failAction = 1;
  ScheduleIMAPPoll(&account);
  assert(account.imapPollToken == 0 && account.downloadTimer.seconds == 300);
  failAction = 0;
  strcpy(folder.imapAccountKey, "account-8");
  ScheduleIMAPPoll(&account);
  assert(actionType == TA_DiscoverIMAPMailboxes);
  account.downloadTimer.seconds = 0;
  G->Terminating = 1;
  FinishIMAPPoll(7, actionToken, TRUE, TRUE);
  assert(account.downloadTimer.seconds == 0);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as directory:
            path = pathlib.Path(directory)
            (path / "test.c").write_text(harness + implementation + main)
            subprocess.run(
                ["cc", "-std=c99", "-Wall", "-Wextra", "-Werror", str(path / "test.c"), "-o", str(path / "test")],
                check=True,
                capture_output=True,
                text=True,
            )
            subprocess.run([str(path / "test")], check=True)


if __name__ == "__main__":
    unittest.main()
