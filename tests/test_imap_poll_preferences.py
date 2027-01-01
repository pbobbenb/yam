"""Host-side tests for IMAP periodic polling preferences and server lifetime."""

import os
import pathlib
import subprocess
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]
SERVERS = (ROOT / "src/MailServers.c").read_text()
CONFIG = (ROOT / "src/Config.c").read_text()
GUI = (ROOT / "src/mui/EmailServersConfigPage.c").read_text()


def section(source, start, end):
    begin = source.index(start)
    return source[begin:source.index(end, begin)]


def run_c(source):
    executable = ROOT / ("tests/.imap-poll-test-" + str(os.getpid()))
    try:
        subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                        "-x", "c", "-", "-o", str(executable)],
                       input=source, text=True, check=True)
        subprocess.run([str(executable)], check=True)
    finally:
        executable.unlink(missing_ok=True)


class IMAPPollPreferencesTest(unittest.TestCase):
    def test_server_lifetime_and_comparison(self):
        functions = section(SERVERS, "struct MailServerNode *CreateNewMailServer(",
                            "/// CompareMailServerLists")
        harness = r'''
#include <assert.h>
#include <stdlib.h>
#include <string.h>
#include <stdio.h>
typedef int BOOL;
#define TRUE 1
#define FALSE 0
#define ENTER() ((void)0)
#define LEAVE() ((void)0)
#define RETURN(x) ((void)0)
#define ASOT_NODE 0
#define ASONODE_Size 0
#define ASONODE_Min 0
#define TAG_DONE 0
#define DOWNLOAD_INTERVAL_DEFAULT 10
#define MSF_ACTIVE 1
#define MSF_PURGEMESSAGES 2
#define MSF_AVOID_DUPLICATES 4
#define MSF_DOWNLOAD_LARGE_MAILS 8
#define MSF_DOWNLOAD_PERIODICALLY 16
#define setFlag(v, f) ((v) |= (f))
#define FT_INCOMING 1
#define FT_SENT 2
#define MSG_MA_Incoming 1
#define MSG_MA_Sent 2
#define tr(x) ((x) == 1 ? "Incoming" : "Sent")
enum MailServerType { MST_UNKNOWN, MST_SMTP, MST_POP3, MST_IMAP };
struct Node { int unused; };
struct MinList { int unused; };
struct Config { struct MinList userIdentityList, smtpServerList; };
struct UserIdentityNode { char address[32]; };
struct Folder { int ID; char Name[32]; };
struct TRequest { void *tr; int running; };
struct MailServerNode {
  int lock, type, id;
  char description[32], hostname[32], username[32], password[32], certFingerprint[32];
  int mailStoreFolderID;
  char mailStoreFolderName[32];
  int certFailures, port;
  unsigned int flags;
  int useCount;
  unsigned long imapPollToken, imapIdleToken;
  int imapTrashFolderID, imapJunkFolderID, imapArchiveFolderID;
  BOOL imapUseServerFolders;
  BOOL imapSyncPending, imapSyncIncludesIdle, imapSyncRetry;
  void *downloadedMails;
  int preselection, downloadInterval, largeMailSizeLimit;
  struct TRequest downloadTimer;
  int notifyByRequester, notifyByOS41System, notifyBySound, notifyByCommand;
  char notifySound[32], notifyCommand[32];
};
static int fail_timer, timers, deleted_timers, freed_nodes;
static void *AllocSysObjectTags(int type, ...) {
  (void)type; return malloc(sizeof(struct MailServerNode));
}
static void FreeSysObject(int type, void *p) { (void)type; freed_nodes++; free(p); }
static void InitSemaphore(int *p) { *p = 1; }
static void *DuplicateNode(const void *p, size_t n) {
  void *copy = malloc(n); if(copy) memcpy(copy, p, n); return copy;
}
static void *CreateMailList(void) { return malloc(1); }
static void DeleteMailList(void *p) { free(p); }
static BOOL CreateTRequest(struct TRequest *t, int id, struct MailServerNode *m) {
  (void)id; (void)m;
  assert(t->tr == NULL && !t->running);
  if(fail_timer) return FALSE;
  t->tr = malloc(1); timers++; return TRUE;
}
static void DeleteTRequest(struct TRequest *t) {
  assert(t->tr); free(t->tr); t->tr = NULL; deleted_timers++;
}
static struct UserIdentityNode *GetUserIdentity(const struct MinList *l, int n, int b) {
  (void)l; (void)n; (void)b; return NULL;
}
static struct MailServerNode *GetMailServer(const struct MinList *l, int n) {
  (void)l; (void)n; return NULL;
}
static struct Folder *FO_GetFolderByType(int type, void *p) {
  (void)type; (void)p; return NULL;
}
static size_t strlcpy(char *d, const char *s, size_t n) {
  size_t len = strlen(s); if(n) { size_t k = len < n-1 ? len : n-1; memcpy(d,s,k); d[k]=0; } return len;
}
#define SafeIterateList(list, type, node, next) \
  for ((void)(list), (node) = NULL, (next) = NULL; (node) != NULL; (node) = (next))
#define NewMinList(list) ((void)(list))
'''
        main = r'''
int main(void) {
  struct Config config = {{0}, {0}};
  struct MailServerNode *a = CreateNewMailServer(MST_IMAP, &config, FALSE);
  struct MailServerNode *b;
  assert(a && a->port == 143 && a->downloadInterval == 10);
  assert(!(a->flags & MSF_DOWNLOAD_PERIODICALLY) && !a->imapPollToken);
  a->imapPollToken = 123; a->imapIdleToken = 4;
  a->imapSyncPending = a->imapSyncIncludesIdle = a->imapSyncRetry = TRUE;
  a->downloadTimer.running = 1; a->useCount = 3;
  b = CloneMailServer(a);
  assert(b && b->downloadTimer.tr != a->downloadTimer.tr);
  assert(!b->downloadTimer.running && !b->imapPollToken && !b->imapIdleToken && !b->useCount);
  assert(!b->imapSyncPending && !b->imapSyncIncludesIdle && !b->imapSyncRetry);
  assert(CompareMailServerNodes((struct Node *)a, (struct Node *)b));
  b->imapTrashFolderID = 1;
  assert(!CompareMailServerNodes((struct Node *)a, (struct Node *)b));
  b->imapTrashFolderID = 0; b->imapJunkFolderID = 2;
  assert(!CompareMailServerNodes((struct Node *)a, (struct Node *)b));
  b->imapJunkFolderID = 0; b->imapArchiveFolderID = 3;
  assert(!CompareMailServerNodes((struct Node *)a, (struct Node *)b));
  b->imapArchiveFolderID = 0; b->imapUseServerFolders = TRUE;
  assert(!CompareMailServerNodes((struct Node *)a, (struct Node *)b));
  b->imapUseServerFolders = FALSE;
  b->notifyBySound = TRUE;
  assert(!CompareMailServerNodes((struct Node *)a, (struct Node *)b));
  b->notifyBySound = FALSE; strcpy(b->notifyCommand, "command");
  assert(!CompareMailServerNodes((struct Node *)a, (struct Node *)b));
  b->notifyCommand[0] = '\0';
  b->downloadInterval = 11;
  assert(!CompareMailServerNodes((struct Node *)a, (struct Node *)b));
  b->downloadInterval = 10; b->flags |= MSF_DOWNLOAD_PERIODICALLY;
  assert(!CompareMailServerNodes((struct Node *)a, (struct Node *)b));
  fail_timer = 1;
  assert(!CloneMailServer(a));
  assert(!CreateNewMailServer(MST_IMAP, &config, FALSE));
  assert(a->downloadTimer.tr && timers == 2);
  fail_timer = 0;
  DeleteMailServer(b); DeleteMailServer(a);
  assert(deleted_timers == 2 && freed_nodes == 4);
  a = CreateNewMailServer(MST_POP3, &config, FALSE);
  assert(a); a->downloadTimer.running = 1;
  b = CloneMailServer(a);
  assert(b && a->downloadTimer.tr != b->downloadTimer.tr && !b->downloadTimer.running);
  DeleteMailServer(b); DeleteMailServer(a);
  assert(timers == 4 && deleted_timers == 4);
  return 0;
}
'''
        run_c(harness + functions + main)

    def test_config_parser_bounds_and_legacy_default(self):
        imap = section(CONFIG, 'else if(strnicmp(buf, "IMAP", 4)',
                       "/* Signature */")
        periodic = section(imap, 'else if(stricmp(q, "DownloadPeriodically")',
                           'else if(stricmp(q, "SSLMode")')
        writer = section(CONFIG, 'fprintf(fh, "IMAP%02d.DownloadPeriodically',
                         'fprintf(fh, "IMAP%02d.IMAPIdle')
        interval_writer = section(CONFIG, 'fprintf(fh, "IMAP%02d.DownloadInterval',
                                  'fprintf(fh, "IMAP%02d.Description')
        use_writer = section(CONFIG, 'fprintf(fh, "IMAP%02d.UseServerFolders',
                             'fprintf(fh, "IMAP%02d.TrashFolderID')
        notify_writer = section(CONFIG, 'fprintf(fh, "IMAP%02d.NotifyByRequester',
                                'fprintf(fh, "IMAP%02d.UseServerFolders')
        folder_writer = section(CONFIG, 'fprintf(fh, "IMAP%02d.TrashFolderID',
                                'fprintf(fh, "IMAP%02d.DownloadInterval')
        writer = writer + interval_writer + use_writer + folder_writer + notify_writer
        harness = r'''
#include <assert.h>
#include <ctype.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
typedef int BOOL;
#define stricmp strcasecmp
#define TRUE 1
#define MSF_DOWNLOAD_PERIODICALLY 16
#define MSF_IMAP_IDLE 524288
#define DOWNLOAD_INTERVAL_MIN 1
#define DOWNLOAD_INTERVAL_MAX 240
#define DOWNLOAD_INTERVAL_DEFAULT 10
#define setFlag(v, f) ((v) |= (f))
#define clearFlag(v, f) ((v) &= ~(f))
#define hasServerDownloadPeriodically(v) (((v)->flags & MSF_DOWNLOAD_PERIODICALLY) != 0)
#define hasServerIMAPIdle(v) (((v)->flags & MSF_IMAP_IDLE) != 0)
struct MailServerNode {
  unsigned int flags;
  int downloadInterval, imapTrashFolderID, imapJunkFolderID, imapArchiveFolderID, imapUseServerFolders;
  int notifyByRequester, notifyByOS41System, notifyBySound, notifyByCommand;
  char notifySound[64], notifyCommand[64];
};
static size_t strlcpy(char *d, const char *s, size_t n) {
  size_t len = strlen(s), copied = len < n - 1 ? len : n - 1;
  memcpy(d, s, copied); d[copied] = '\0'; return len;
}
static int Txt2Bool(const char *v) { return strcmp(v, "Y") == 0; }
static const char *Bool2Txt(int v) { return v ? "Y" : "N"; }
static char output[1024];
static size_t used;
static void write_line(void *fh, const char *fmt, ...) {
  va_list ap; (void)fh; va_start(ap, fmt);
  used += vsnprintf(output + used, sizeof(output) - used, fmt, ap);
  va_end(ap);
}
static void parse(struct MailServerNode *msn, char *q, char *value) {
  if(0) {}
'''
        write_function = r'''
}
#define fprintf write_line
static void save(struct MailServerNode *msn) {
  void *fh = NULL;
  int i = 0;
  used = 0;
'''
        main = r'''
}
int main(void) {
  struct MailServerNode s = {0}, loaded = {0};
  char enabled[8], interval[32];
  unsigned int trash, junk, archive;
  s.downloadInterval = loaded.downloadInterval = 10;
  assert(!s.flags && s.downloadInterval == 10);
  parse(&s, "DownloadPeriodically", "Y"); assert(s.flags == 16);
  parse(&s, "DownloadInterval", "1"); assert(s.downloadInterval == 1);
  parse(&s, "DownloadInterval", "240"); assert(s.downloadInterval == 240);
  parse(&s, "TrashFolderID", "00000011");
  parse(&s, "JunkFolderID", "00000022");
  parse(&s, "ArchiveFolderID", "00000033");
  parse(&s, "UseServerFolders", "Y"); assert(s.imapUseServerFolders);
  parse(&s, "NotifyByRequester", "Y"); parse(&s, "NotifyByOS41System", "Y");
  parse(&s, "NotifyBySound", "Y"); parse(&s, "NotifyByCommand", "Y");
  parse(&s, "NotifySound", "RAM:sound"); parse(&s, "NotifyCommand", "echo mail");
  assert(s.notifyByRequester && s.notifyByOS41System && s.notifyBySound && s.notifyByCommand);
  assert(!strcmp(s.notifySound, "RAM:sound") && !strcmp(s.notifyCommand, "echo mail"));
  save(&s);
  assert(sscanf(output, "IMAP00.DownloadPeriodically = %7s\nIMAP00.DownloadInterval = %31s",
                enabled, interval) == 2);
  parse(&loaded, "DownloadPeriodically", enabled);
  parse(&loaded, "DownloadInterval", interval);
  assert(loaded.flags == s.flags && loaded.downloadInterval == s.downloadInterval);
  assert(strstr(output, "IMAP00.UseServerFolders = Y\n"));
  assert(strstr(output, "IMAP00.NotifyByRequester = Y\n"));
  assert(strstr(output, "IMAP00.NotifyByOS41System = Y\n"));
  assert(strstr(output, "IMAP00.NotifyBySound    = Y\n"));
  assert(strstr(output, "IMAP00.NotifyByCommand  = Y\n"));
  assert(strstr(output, "IMAP00.NotifySound      = RAM:sound\n"));
  assert(strstr(output, "IMAP00.NotifyCommand    = echo mail\n"));
  parse(&loaded, "UseServerFolders", "Y"); assert(loaded.imapUseServerFolders);
  parse(&s, "UseServerFolders", "N"); assert(!s.imapUseServerFolders);
  assert(sscanf(strstr(output, "IMAP00.TrashFolderID"),
                "IMAP00.TrashFolderID = %x\nIMAP00.JunkFolderID = %x\nIMAP00.ArchiveFolderID = %x",
                &trash, &junk, &archive) == 3);
  assert(trash == 0x11 && junk == 0x22 && archive == 0x33);
  parse(&s, "DownloadInterval", "13 \r"); assert(s.downloadInterval == 13);
  parse(&s, "DownloadInterval", "0"); assert(s.downloadInterval == 10);
  parse(&s, "DownloadInterval", "241"); assert(s.downloadInterval == 10);
  parse(&s, "DownloadInterval", "-1"); assert(s.downloadInterval == 10);
  parse(&s, "DownloadInterval", "999999999999999999999999"); assert(s.downloadInterval == 10);
  parse(&s, "DownloadInterval", "12junk"); assert(s.downloadInterval == 10);
  parse(&s, "DownloadInterval", ""); assert(s.downloadInterval == 10);
  parse(&s, "DownloadPeriodically", "N"); assert(!s.flags);
  return 0;
}
'''
        run_c(harness + periodic + write_function + writer + main)
        validate = section(CONFIG, "void ValidateConfig(", "// check all servers for valid and unique IDs\n  IterateList(&co->smtpServerList")
        self.assertIn("msn->downloadInterval = DOWNLOAD_INTERVAL_DEFAULT", validate)

    def test_gui_binds_per_account_controls(self):
        to_gui = section(GUI, "DECLARE(IMAPToGUI)", "DECLARE(GUIToIMAP)")
        from_gui = section(GUI, "\nDECLARE(GUIToIMAP)", "\nDECLARE(TestIMAPConnection)")
        self.assertIn("hasServerDownloadPeriodically(msn)", to_gui)
        self.assertIn("hasServerIMAPIdle(msn)", to_gui)
        self.assertIn("msn->downloadInterval", to_gui)
        self.assertIn("msn->useCount > 0 || hasServerDownloadPeriodically(msn) == FALSE", to_gui)
        self.assertIn("MSF_DOWNLOAD_PERIODICALLY", from_gui)
        self.assertIn("MSF_IMAP_IDLE", from_gui)
        self.assertIn("msn->downloadInterval = GetMUINumer(data->NM_IMAPINTERVAL)", from_gui)
        for field in ("REQ", "SOUND", "CMD", "OS41SYSTEM"):
            self.assertIn("CH_IMAP_NOTIFY_" + field, to_gui)
            self.assertIn("CH_IMAP_NOTIFY_" + field, from_gui)
        for field in ("notifyByRequester", "notifyBySound", "notifyByCommand",
                      "notifyByOS41System", "notifySound", "notifyCommand"):
            self.assertIn("msn->" + field, to_gui)
            self.assertIn("msn->" + field, from_gui)
        self.assertIn("METHOD(PlaySound), ST_IMAP_NOTIFY_SOUND", GUI)

    def test_shared_notification_actions(self):
        source = (ROOT / "src/mui/YAMApplication.c").read_text()
        code = section(source, "static void NotifyNewMail(", "/// DECLARE(NewIMAPMailAlert)")
        harness = r'''
#include <assert.h>
#include <string.h>
typedef unsigned long ULONG;
struct MailServerNode {
  int notifyByCommand, notifyBySound;
  const char *notifyCommand, *notifySound;
};
#define OUT_STDOUT 1
static int commands, sounds;
static void LaunchCommand(const char *command, int flags, int output) {
  assert(!strcmp(command, "command") && flags == 0 && output == OUT_STDOUT); commands++;
}
static void PlaySound(const char *sound) { assert(!strcmp(sound, "sound")); sounds++; }
'''
        main = r'''
int main(void) {
  struct MailServerNode server = {0, 0, "command", "sound"};
  NotifyNewMail(&server, 1); assert(!commands && !sounds);
  server.notifyBySound = 1; NotifyNewMail(&server, 2);
  assert(!commands && sounds == 1);
  server.notifyByCommand = 1; NotifyNewMail(&server, 2);
  assert(commands == 1 && sounds == 2);
  return 0;
}
'''
        run_c(harness + code + main)
        self.assertIn("NotifyNewMail(msg->msn, msg->count);", source)
        self.assertIn("NotifyNewMail(msg->msn, msg->downloadResult->downloaded - msg->filterResult->Spam);", source)

    def test_idle_preference_is_persisted_and_started(self):
        headers = (ROOT / "src/MailServers.h").read_text()
        config = (ROOT / "src/Config.c").read_text()
        timer = (ROOT / "src/Timer.c").read_text()
        readme = (ROOT / "README.md").read_text()
        self.assertIn("MSF_IMAP_IDLE", headers)
        self.assertIn("hasServerIMAPIdle", headers)
        self.assertIn("stricmp(q, \"IMAPIdle\")", config)
        self.assertIn('IMAP%02d.IMAPIdle', config)
        restart = section(timer, "void RestartIMAPTimers(void)", "///")
        self.assertIn("hasServerIMAPIdle(msn)", restart)
        self.assertIn("StartIMAPIdleSupervisor(msn->id)", restart)
        self.assertIn("Inbox IDLE listener", readme)


if __name__ == "__main__":
    unittest.main()
