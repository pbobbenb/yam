"""Host-side checks for automatic, folder-only IMAP discovery."""

import pathlib
import subprocess
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


def section(source, start, end):
    return source[source.index(start):source.index(end, source.index(start))]


def run_c(source):
    with tempfile.TemporaryDirectory() as tmp:
        path = pathlib.Path(tmp) / "test.c"
        executable = pathlib.Path(tmp) / "test"
        path.write_text(source)
        subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                        str(path), "-o", str(executable)], check=True)
        subprocess.run([str(executable)], check=True)


class IMAPDiscoveryTest(unittest.TestCase):
    def test_discovery_creates_folders_without_fetching_messages(self):
        source = (ROOT / "src/tcp/imap.c").read_text()
        code = section(source, "static BOOL ProcessIMAPMailboxes(",
                       "// test an IMAP account by establishing")
        harness = r'''
#include <assert.h>
#include <stdlib.h>
#include <string.h>
typedef int BOOL;
#define TRUE 1
#define FALSE 0
#define ENTER() ((void)0)
#define RETURN(x) ((void)0)
#define D(...) ((void)0)
struct MailServerNode { const char *hostname; };
struct Connection { int dummy; };
struct Folder { int dummy; };
struct IMAPMailbox { struct IMAPMailbox *next; char *name; char delimiter; int sortOrder; };
static struct Connection conn;
static struct Folder folder;
static int created, synced, closed, logouts, fail_folder, fail_list;
static struct Connection *ConnectToIMAPServer(struct MailServerNode *msn, int *n)
{ (void)msn; (void)n; return &conn; }
static BOOL CollectMailbox(const char *line, void *data)
{ (void)line; (void)data; return TRUE; }
static BOOL SendIMAPCommand(struct Connection *c, int *n, const char *command,
                            BOOL sensitive, BOOL (*handler)(const char *, void *), void *data)
{
  (void)c; (void)n; (void)sensitive; (void)handler;
  if (!strcmp(command, "LOGOUT")) { logouts++; return TRUE; }
  assert(!strcmp(command, "LIST \"\" \"*\""));
  if (fail_list) return FALSE;
  struct IMAPMailbox *m = calloc(1, sizeof(*m));
  assert(m);
  m->name = malloc(6);
  assert(m->name);
  strcpy(m->name, "INBOX");
  m->delimiter = '.';
  m->sortOrder = 7;
  *(struct IMAPMailbox **)data = m;
  return TRUE;
}
static struct Folder *EnsureIMAPLocalFolder(struct MailServerNode *msn, const char *name,
                                             char delimiter, int kind)
{
  (void)msn; assert(!strcmp(name, "INBOX") && delimiter == '.' && kind == 7);
  created++;
  return fail_folder ? NULL : &folder;
}
static BOOL SynchronizeIMAPMailbox(struct Connection *c, struct MailServerNode *msn,
                                   const char *name, char delimiter, int kind, int *n)
{
  (void)c; (void)msn; (void)n;
  assert(!strcmp(name, "INBOX") && delimiter == '.' && kind == 7);
  synced++;
  return TRUE;
}
static void DeleteConnection(struct Connection *c) { assert(c == &conn); closed++; }
'''
        main = r'''
int main(void) {
  struct MailServerNode msn = { "example" };
  assert(DiscoverIMAPMailboxes(&msn));
  assert(created == 1 && synced == 0 && closed == 1 && logouts == 1);
  assert(SyncIMAPMailboxes(&msn));
  assert(created == 1 && synced == 1 && closed == 2 && logouts == 2);
  fail_folder = 1;
  assert(!DiscoverIMAPMailboxes(&msn));
  assert(created == 2 && synced == 1 && closed == 3 && logouts == 3);
  fail_list = 1;
  assert(!DiscoverIMAPMailboxes(&msn));
  assert(created == 2 && closed == 4);
  return 0;
}
'''
        run_c(harness + code + main)

    def test_only_new_or_reconfigured_active_accounts_are_scheduled(self):
        source = (ROOT / "src/mui/ConfigWindow.c").read_text()
        code = section(source, "static BOOL IMAPAccountNeedsDiscovery(",
                       "static void DiscoverNewIMAPAccounts(")
        code += section(source, "static void DiscoverNewIMAPAccounts(",
                       "\n}\n") + "\n}\n"
        harness = r'''
#include <assert.h>
#include <stddef.h>
#include <string.h>
typedef int BOOL;
#define TRUE 1
#define FALSE 0
struct MailServerNode {
  struct MailServerNode *next;
  int id, active, port, ssl, tls;
  const char *hostname, *username, *password;
};
struct Config { struct MailServerNode *imapServerList; };
static struct Config *C;
#define IterateList(list, type, node) for ((node) = *(list); (node); (node) = (node)->next)
#define isServerActive(msn) ((msn)->active)
#define hasServerSSL(msn) ((msn)->ssl)
#define hasServerTLS(msn) ((msn)->tls)
#define TA_DiscoverIMAPMailboxes 1
#define TT_DiscoverIMAPMailboxes_ServerID 2
#define TAG_DONE 0
#define MSG_CO_IMAP_SYNC_FAILURE 3
#define tr(x) (x)
static int scheduled, errors, failed_id;
static void *DoAction(void *obj, int action, int tag, int id, int end)
{
  (void)obj; assert(action == 1 && tag == 2 && end == 0);
  scheduled++;
  return id == failed_id ? NULL : C;
}
static void ER_NewError(int message, const char *host)
{ assert(message == 3 && host); errors++; }
'''
        main = r'''
int main(void) {
  struct MailServerNode inactive = { NULL, 3, 0, 143, 0, 0, "inactive", "u", "p" };
  struct MailServerNode added = { &inactive, 2, 1, 143, 0, 0, "new", "u", "p" };
  struct MailServerNode existing = { &added, 1, 1, 143, 0, 0, "old", "u", "p" };
  struct MailServerNode previous = { NULL, 1, 1, 143, 0, 0, "old", "u", "p" };
  struct Config current = { &existing }, old = { &previous };
  C = &current;
  DiscoverNewIMAPAccounts(&old);
  assert(scheduled == 1 && errors == 0);
  failed_id = 2;
  DiscoverNewIMAPAccounts(&old);
  assert(scheduled == 2 && errors == 1);
  existing.password = "changed";
  DiscoverNewIMAPAccounts(&old);
  assert(scheduled == 4 && errors == 2);
  return 0;
}
'''
        run_c(harness + code + main)


if __name__ == "__main__":
    unittest.main()
