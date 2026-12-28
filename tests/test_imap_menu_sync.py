import os
import subprocess
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class IMAPMenuSyncTest(unittest.TestCase):
    def test_folder_menu_triggers_account_sync(self):
        source = (ROOT / "src/YAM_MA.c").read_text(encoding="latin-1")
        menu = source[source.index("MUIA_Menu_Title, tr(MSG_Folder)"):]
        menu = menu[:menu.index("End,")]
        self.assertIn("Menuitem(tr(MSG_MA_IMAP_SYNC), NULL, TRUE, FALSE, MMEN_IMAP_SYNC)", menu)
        self.assertIn("MMEN_IMAP_SYNC,      MUIV_Notify_Application, 1, "
                      "MUIM_YAMApplication_SyncIMAPAccounts", source)
        self.assertIn("MMEN_IMAP_SYNC", (ROOT / "src/YAM_main.h").read_text(encoding="latin-1"))
        for catalog in ("locale/YAM.pot", "locale/swedish.po"):
            self.assertIn('msgctxt "MSG_MA_IMAP_SYNC (2653//)"',
                          (ROOT / catalog).read_text(encoding="utf-8"))

    def test_sync_runs_for_active_accounts_by_id(self):
        app = (ROOT / "src/mui/YAMApplication.c").read_text(encoding="latin-1")
        app_start = app.index("DECLARE(SyncIMAPAccounts)\n{")
        app_body = app[app.index("{", app_start):app.index("/// DECLARE(RebuildFolderIndex)")]
        threads = (ROOT / "src/Threads.c").read_text(encoding="latin-1")
        start = threads.index("    case TA_SyncIMAPMailboxes:")
        handler = threads[start:threads.index("    case TA_DiscoverIMAPMailboxes:", start)]
        harness = r'''
#include <assert.h>
#include <stddef.h>
#include <string.h>
typedef unsigned long IPTR;
typedef int BOOL;
enum { FALSE, TRUE };
enum { TA_SyncIMAPMailboxes = 1, TAG_DONE = 0 };
enum { TT_SyncIMAPMailboxes_MailServer = 1, TT_SyncIMAPMailboxes_ServerID = 2 };
enum { MSG_CO_IMAP_SYNC_FAILURE };
struct MailServerNode { struct MailServerNode *next; int id, active; const char *hostname; };
struct Config { struct { struct MailServerNode *first; } imapServerList; };
static struct MailServerNode s3 = { NULL, 3, 1, "c" }, s2 = { &s3, 2, 0, "b" }, s1 = { &s2, 1, 1, "a" };
static struct Config config = { { &s1 } }, *C = &config;
static struct { int configSemaphore; } globals, *G = &globals;
static IPTR tags[3];
static int synced[4], errors, actions, locks, failAction;
#define ENTER()
#define RETURN(x)
#define DECLARE(x) static IPTR x(void)
#define IterateList(list, type, var) for(var = (list)->first; var != NULL; var = var->next)
#define isServerActive(m) ((m)->active)
#define tr(x) "failure"
static void ER_NewError(const char *fmt, ...) { (void)fmt; errors++; }
static void *DoAction(void *obj, int action, int tag, int id, int done)
{
  (void)obj; (void)done;
  assert(action == TA_SyncIMAPMailboxes && tag == TT_SyncIMAPMailboxes_ServerID);
  actions++;
  if(id == failAction) return NULL;
  tags[2] = id;
  return &tags;
}
static IPTR GetTagData(int tag, IPTR def, IPTR *t) { return t[tag] != 0 ? t[tag] : def; }
static void ObtainSemaphoreShared(int s) { (void)s; locks++; }
static void ReleaseSemaphore(int s) { (void)s; locks--; }
static BOOL SyncIMAPMailboxes(struct MailServerNode *m) { synced[m->id]++; return m->id != 3; }
SYNC_BODY
static int handle(IPTR *actionTags)
{
  struct { IPTR *actionTags; } msgData = { actionTags }, *msg = &msgData;
  int result = -1;
  switch(TA_SyncIMAPMailboxes) {
HANDLER
  }
  return result;
}
int main(void)
{
  IPTR byID[3] = { 0, 0, 1 }, byPtr[3] = { 0, (IPTR)&s3, 0 }, missing[3] = { 0, 0, 2 };
  SyncIMAPAccounts();
  assert(actions == 2 && errors == 0);
  failAction = 3;
  SyncIMAPAccounts();
  assert(actions == 4 && errors == 1);
  assert(handle(byID) == TRUE && synced[1] == 1 && locks == 0);
  assert(handle(missing) == FALSE && synced[2] == 0 && locks == 0);
  assert(handle(byPtr) == FALSE && synced[3] == 1 && errors == 1);
  byID[2] = 3;
  assert(handle(byID) == FALSE && synced[3] == 2 && errors == 2);
  return 0;
}
'''.replace("SYNC_BODY", "DECLARE(SyncIMAPAccounts)\n" + app_body).replace("HANDLER", handler)
        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, "t.c")
            exe = os.path.join(tmp, "t")
            Path(src).write_text(harness)
            subprocess.run(["cc", "-Wall", "-Werror", "-o", exe, src], check=True)
            subprocess.run([exe], check=True)


if __name__ == "__main__":
    unittest.main()
