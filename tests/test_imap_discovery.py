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
    def test_guided_setup_assigns_an_id_to_new_identity(self):
        source = (ROOT / "src/mui/EmailServersConfigPage.c").read_text()
        code = section(source, "\nDECLARE(BeginIdentitySetup)", "/// DECLARE(FinishIdentitySetup)")
        harness = r'''
#include <assert.h>
#include <stdlib.h>
typedef struct Object { int unused; } Object;
struct UserIdentityNode { int id; };
struct Data { struct UserIdentityNode *setupIdentity; } state, *current = &state;
struct Config { int userIdentityList; } config, *CE = &config;
struct Message { struct UserIdentityNode *identity; };
#define GETDATA struct Data *data = current
#define DECLARE(name) static int name(Object *obj, struct Message *msg)
#define METHOD(name) 1
static struct UserIdentityNode *FindUserIdentityByID(int *list, int id) {
  (void)list; (void)id; return NULL;
}
static void DoMethod(Object *obj, int method) { (void)obj; (void)method; }
'''
        main = r'''
int main(void) {
  Object object = {0}; struct UserIdentityNode identity = {0};
  struct Message msg = {&identity}; int id;
  BeginIdentitySetup(&object, &msg);
  assert(identity.id != 0 && state.setupIdentity == &identity);
  id = identity.id; BeginIdentitySetup(&object, &msg); assert(identity.id == id);
  return 0;
}
'''
        run_c(harness + code + main)

    def test_preview_commit_uses_created_folders_and_preserves_choices(self):
        source = (ROOT / "src/mui/EmailServersConfigPage.c").read_text()
        code = section(source, "static BOOL IsIMAPSetupFolder(",
                       "/// DECLARE(DiscardIMAPPreviews)")
        harness = r'''
#include <assert.h>
#include <stdarg.h>
#include <stdio.h>
#include <string.h>
typedef long IPTR;
typedef unsigned long ULONG;
typedef int BOOL;
enum { FALSE, TRUE, MST_IMAP };
enum { IMAP_MAILBOX_DRAFTS, IMAP_MAILBOX_SENT, IMAP_MAILBOX_TRASH,
       IMAP_MAILBOX_JUNK, IMAP_MAILBOX_ARCHIVE };
enum { MUIM_YAMApplication_EnsureIMAPFolder, MSG_CO_IMAP_SYNC_FAILURE };
#define SIZE_PATHFILE 128
#define SIZE_NAME 64
#define GETDATA struct Data *data = current
#define DECLARE(name) static IPTR name(struct Message *msg __attribute__((unused)))
#define IterateList(list, type, var) for((var) = *(list); (var); (var) = (var)->next)
#define isGroupFolder(f) ((f)->group)
#define tr(x) (x)
struct Folder { int ID, group; char Name[64], imapMailbox[64], imapAccountKey[64]; };
struct IMAPMailbox { struct IMAPMailbox *next; const char *name; int delimiter, sortOrder; };
struct MailServerNode {
  struct MailServerNode *next; int id, type, imapUseServerFolders;
  int imapTrashFolderID, imapJunkFolderID, imapArchiveFolderID; const char *hostname;
};
struct UserIdentityNode {
  int id, incomingType, incomingServerID, uploadDraftMail, uploadSentMail;
  int draftFolderID, sentFolderID; char sentFolderName[64];
};
struct IMAPSetupPreview {
  struct IMAPSetupPreview *next; struct MailServerNode *server; int identityID;
  struct IMAPMailbox *mailboxes;
};
struct Data { struct IMAPSetupPreview *imapPreviews; } state, *current = &state;
struct Config { struct MailServerNode *imapServerList; int userIdentityList; } config, *CE = &config;
struct Globals { int folders; void *App; } globals, *G = &globals;
struct Message { struct UserIdentityNode *identity; ULONG kind; };
static struct UserIdentityNode identity;
static struct Folder folders[] = {
  {10, 0, "Drafts", "Drafts", "account"},
  {11, 0, "Sent", "Sent", "account"},
  {12, 0, "Trash", "Trash", "account"},
  {13, 0, "Junk", "Junk", "account"},
  {14, 0, "Archive", "Archive", "account"},
  {20, 0, "Custom", "Custom", "account"},
  {21, 0, "Local sent", "", ""}
};
static int failKind = -1, cleared;
static struct Folder *FindFolderByID(int list, int id) {
  unsigned int i; (void)list;
  for(i = 0; i < sizeof(folders)/sizeof(folders[0]); i++)
    if(folders[i].ID == id) return &folders[i];
  return NULL;
}
static void BuildIMAPFolderNames(const struct MailServerNode *s, const char *m,
                                 char *key, size_t ks, char *name, size_t ns) {
  (void)s; (void)m; snprintf(key, ks, "account"); snprintf(name, ns, "legacy-path");
}
static struct MailServerNode *FindMailServer(struct MailServerNode **list, int id) {
  return *list && (*list)->id == id ? *list : NULL;
}
static struct UserIdentityNode *FindUserIdentityByID(int *list, int id) {
  (void)list; return identity.id == id ? &identity : NULL;
}
static int IsServerIdentity(const struct MailServerNode *s, const struct UserIdentityNode *i) {
  return s->id == i->incomingServerID && i->incomingType == MST_IMAP;
}
static int IMAPSetupPreviewMatches(struct IMAPSetupPreview *p) { (void)p; return TRUE; }
static const struct IMAPMailbox *FindUniqueIMAPMailbox(const struct IMAPMailbox *m, int kind) {
  const struct IMAPMailbox *found = NULL;
  for(; m; m = m->next) if(m->sortOrder == kind) { if(found) return NULL; found = m; }
  return found;
}
static void EnsureIMAPServerID(struct MailServerNode *s) { (void)s; }
static size_t strlcpy(char *dst, const char *src, size_t size) {
  size_t len = strlen(src); if(size) snprintf(dst, size, "%s", src); return len;
}
static IPTR DoMethod(void *app, int method, ...) {
  va_list ap; const char *name; unsigned int i; (void)app; (void)method;
  va_start(ap, method); (void)va_arg(ap, void *); name = va_arg(ap, const char *);
  (void)va_arg(ap, IPTR);
  if((int)va_arg(ap, IPTR) == failKind) { va_end(ap); return 0; }
  va_end(ap);
  for(i = 0; i < sizeof(folders)/sizeof(folders[0]); i++)
    if(strcmp(folders[i].imapMailbox, name) == 0) return (IPTR)&folders[i];
  return 0;
}
static void ER_NewError(int msg, const char *host) { (void)msg; (void)host; }
static void ClearIMAPSetupPreviews(struct Data *d) { d->imapPreviews = NULL; cleared++; }
'''
        main = r'''
int main(void) {
  struct MailServerNode server = {NULL, 7, MST_IMAP, TRUE, 0, 0, 0, "host"};
  struct IMAPMailbox a = {NULL, "Archive", '/', IMAP_MAILBOX_ARCHIVE};
  struct IMAPMailbox j = {&a, "Junk", '/', IMAP_MAILBOX_JUNK};
  struct IMAPMailbox t = {&j, "Trash", '/', IMAP_MAILBOX_TRASH};
  struct IMAPMailbox s = {&t, "Sent", '/', IMAP_MAILBOX_SENT};
  struct IMAPMailbox d = {&s, "Drafts", '/', IMAP_MAILBOX_DRAFTS};
  struct IMAPSetupPreview p = {NULL, &server, 1, &d};
  struct Message m = {&identity, IMAP_MAILBOX_DRAFTS};
  CE->imapServerList = &server; state.imapPreviews = &p;
  assert(!IsIMAPAccountFolder(NULL, 10));
  assert(!IsIMAPAccountFolder(&server, 0));
  assert(!IsIMAPAccountFolder(&server, 99));
  assert(!IsIMAPAccountFolder(&server, 21));
  assert(IsIMAPAccountFolder(&server, 10));
  folders[0].group = 1;
  assert(!IsIMAPAccountFolder(&server, 10));
  folders[0].group = 0;
  strcpy(folders[0].imapAccountKey, "other");
  assert(!IsIMAPAccountFolder(&server, 10));
  strcpy(folders[0].imapAccountKey, "account");
  identity.id = 1; identity.incomingType = MST_IMAP; identity.incomingServerID = 7;
  identity.uploadDraftMail = identity.uploadSentMail = TRUE;
  identity.sentFolderID = 21;
  assert(strcmp((char *)GetIMAPPreviewMailbox(&m), "Drafts") == 0);
  m.kind = IMAP_MAILBOX_SENT;
  assert(strcmp((char *)GetIMAPPreviewMailbox(&m), "Sent") == 0);
  failKind = IMAP_MAILBOX_JUNK;
  assert(!CommitIMAPPreviews(&m) && !cleared && !identity.draftFolderID);
  failKind = -1;
  assert(CommitIMAPPreviews(&m));
  assert(identity.draftFolderID == 10 && identity.sentFolderID == 11);
  assert(strcmp(identity.sentFolderName, "Sent") == 0);
  assert(server.imapTrashFolderID == 12 && server.imapJunkFolderID == 13 && server.imapArchiveFolderID == 14);
  identity.draftFolderID = identity.sentFolderID = 20;
  server.imapTrashFolderID = 20; state.imapPreviews = &p;
  assert(GetIMAPPreviewMailbox(&m) == 0);
  assert(CommitIMAPPreviews(&m));
  assert(identity.draftFolderID == 20 && identity.sentFolderID == 20 && server.imapTrashFolderID == 20);
  identity.draftFolderID = identity.sentFolderID = 0;
  identity.uploadDraftMail = identity.uploadSentMail = FALSE;
  state.imapPreviews = &p;
  assert(GetIMAPPreviewMailbox(&m) == 0);
  assert(CommitIMAPPreviews(&m));
  assert(identity.draftFolderID == 0 && identity.sentFolderID == 0);
  identity.uploadDraftMail = TRUE;
  {
    struct IMAPMailbox duplicate = {&d, "OtherDrafts", '/', IMAP_MAILBOX_DRAFTS};
    p.mailboxes = &duplicate; state.imapPreviews = &p; m.kind = IMAP_MAILBOX_DRAFTS;
    assert(GetIMAPPreviewMailbox(&m) == 0);
  }
  return 0;
}
'''
        helper = section((ROOT / "src/MailServers.c").read_text(),
                         "BOOL IsIMAPAccountFolder(", "/// ResolveIMAPSpecialFolder")
        run_c(harness + helper + code + main)

    def test_identity_page_displays_preview_and_recovers_missing_selections(self):
        ui = (ROOT / "src/mui/IdentitiesConfigPage.c").read_text()
        code = section(ui, "DECLARE(IdentityToGUI)", "/// DECLARE(")
        self.assertIn("MUIM_ConfigWindow_GetIMAPPreviewMailbox", code)
        self.assertIn("SetIMAPFolderPreview(data->PO_IDENTITY_DRAFTFOLDER, incoming, draftPreview)", code)
        self.assertIn("SetIMAPFolderPreview(data->PO_IDENTITY_ALTSENTFOLDER, incoming, sentPreview)", code)
        self.assertIn("uin->uploadDraftMail && draftPreview == NULL && !IsIMAPAccountFolder(incoming, uin->draftFolderID)", code)
        self.assertIn("uin->uploadSentMail && sentPreview == NULL && !IsIMAPAccountFolder(incoming, uin->sentFolderID)", code)
        self.assertEqual(code.count("tr(MSG_CO_IMAP_FOLDER_NOT_SELECTED)"), 2)
        self.assertIn("uin->draftFolderID = FindAutomaticIMAPFolder(incoming, FT_DRAFTS)", code)
        self.assertIn("uin->sentFolderID = FindAutomaticIMAPFolder(incoming, FT_SENT)", code)

    def test_server_folder_previews_respect_choices_and_ambiguity(self):
        ui = (ROOT / "src/mui/EmailServersConfigPage.c").read_text()
        helper = section(ui, "static const char *GetIMAPServerFolderPreview(",
                         "/// DECLARE(IMAPToGUI)")
        unique = section((ROOT / "src/tcp/imap.c").read_text(),
                         "const struct IMAPMailbox *FindUniqueIMAPMailbox(",
                         "// List mailboxes without creating")
        harness = r'''
#include <assert.h>
#include <stddef.h>
#include <string.h>
enum IMAPMailboxKind { IMAP_MAILBOX_TRASH, IMAP_MAILBOX_JUNK, IMAP_MAILBOX_ARCHIVE };
struct IMAPMailbox { struct IMAPMailbox *next; const char *name; int sortOrder; };
struct MailServerNode { int imapUseServerFolders; };
struct IMAPSetupPreview {
  struct IMAPSetupPreview *next;
  struct MailServerNode *server;
  struct IMAPMailbox *mailboxes;
  int matches;
};
struct Data { struct IMAPSetupPreview *imapPreviews; };
static int IMAPSetupPreviewMatches(struct IMAPSetupPreview *p) { return p->matches; }
'''
        main = r'''
int main(void) {
  struct MailServerNode server = {1}, other = {1};
  struct IMAPMailbox archive = {NULL, "Archive", IMAP_MAILBOX_ARCHIVE};
  struct IMAPMailbox junk = {&archive, "Junk", IMAP_MAILBOX_JUNK};
  struct IMAPMailbox trash = {&junk, "Trash", IMAP_MAILBOX_TRASH};
  struct IMAPSetupPreview p = {NULL, &server, &trash, 1};
  struct Data data = {&p};
  assert(!strcmp(GetIMAPServerFolderPreview(&data, &server, 0, IMAP_MAILBOX_TRASH), "Trash"));
  assert(!strcmp(GetIMAPServerFolderPreview(&data, &server, 0, IMAP_MAILBOX_JUNK), "Junk"));
  assert(!strcmp(GetIMAPServerFolderPreview(&data, &server, 0, IMAP_MAILBOX_ARCHIVE), "Archive"));
  assert(!GetIMAPServerFolderPreview(&data, &server, 42, IMAP_MAILBOX_TRASH));
  assert(!GetIMAPServerFolderPreview(&data, &other, 0, IMAP_MAILBOX_TRASH));
  p.matches = 0;
  assert(!GetIMAPServerFolderPreview(&data, &server, 0, IMAP_MAILBOX_TRASH));
  p.matches = 1; server.imapUseServerFolders = 0;
  assert(!GetIMAPServerFolderPreview(&data, &server, 0, IMAP_MAILBOX_TRASH));
  server.imapUseServerFolders = 1;
  {
    struct IMAPMailbox duplicate = {&trash, "Other Junk", IMAP_MAILBOX_JUNK};
    p.mailboxes = &duplicate;
    assert(!GetIMAPServerFolderPreview(&data, &server, 0, IMAP_MAILBOX_JUNK));
  }
  p.mailboxes = &trash; junk.next = NULL;
  assert(!GetIMAPServerFolderPreview(&data, &server, 0, IMAP_MAILBOX_ARCHIVE));
  return 0;
}
'''
        run_c(harness + unique + helper + main)
        gui = section(ui, "DECLARE(IMAPToGUI)", "/// DECLARE(IMAPFolderChanged)")
        for field in ("TRASH", "JUNK", "ARCHIVE"):
            self.assertIn(f"PO_IMAP{field} = FolderRequestPopupObject,\n"
                          "                    MUIA_FolderRequestPopup_ShowAccount, TRUE,", ui)
            self.assertIn(f"msn->imap{field.title()}FolderID, IMAP_MAILBOX_{field}", gui)
        self.assertIn("MUIA_FolderRequestPopup_PreviewName, label", gui)
        self.assertIn("msn->imapUseServerFolders && !IsIMAPAccountFolder(msn, ids[i])", gui)
        self.assertIn("MUIA_FolderRequestPopup_PreviewName, tr(MSG_CO_IMAP_FOLDER_NOT_SELECTED)", gui)

    def test_setup_preview_starts_with_passed_class_data(self):
        source = (ROOT / "src/mui/EmailServersConfigPage.c").read_text()
        preview = section(source, "struct IMAPSetupPreview\n", "/* CLASSDATA")
        matches = section(source, "static BOOL IMAPSetupPreviewMatches(",
                          "static BOOL ConfirmServerRemoval(")
        start = section(source, "static BOOL StartIMAPSetupMailboxList(",
                        "/// OVERLOAD(MUIM_ThreadFinished)")
        harness = r'''
#include <assert.h>
#include <stdlib.h>
#include <string.h>
typedef int BOOL;
typedef void Object;
#define TRUE 1
#define FALSE 0
#define SIZE_HOST 32
#define SIZE_USERID 32
#define SIZE_PASSWORD 32
#define MSF_SEC_TLS 1u
#define MSF_SEC_SSL 2u
#define TA_ListIMAPMailboxes 1
#define TT_ListIMAPMailboxes_MailServer 2
#define TT_ListIMAPMailboxes_Result 3
#define TAG_DONE 0
#define METHOD(x) 1
#define GETDATA struct Data *data = INST_DATA(cl, obj)
#define E(...) ((void)0)
#define LockMailServer(s) ((void)(s))
#define UnlockMailServer(s) ((void)(s))
struct MailServerNode {
  int id, port, useCount;
  unsigned int flags;
  char hostname[SIZE_HOST], username[SIZE_USERID], password[SIZE_PASSWORD];
};
struct UserIdentityNode { int id; };
struct IMAPMailbox;
'''
        stubs = r'''
struct Data {
  struct IMAPSetupPreview *activeIMAPPreview;
  struct UserIdentityNode *guidedIMAPTest, *setupIdentity;
  struct MailServerNode *guidedIMAPServer;
};
static int action_ok = 1;
static size_t strlcpy(char *dest, const char *src, size_t size) {
  size_t len = strlen(src);
  if(size) { size_t n = len < size - 1 ? len : size - 1; memcpy(dest, src, n); dest[n] = 0; }
  return len;
}
static BOOL IsServerIdentity(struct MailServerNode *server, struct UserIdentityNode *identity) {
  return server != NULL && identity != NULL;
}
static void FreeIMAPSetupPreview(struct IMAPSetupPreview *preview) { free(preview); }
static int DoAction(Object *obj, int action, ...) { (void)obj; (void)action; return action_ok; }
static int DoMethod(Object *obj, int method) { (void)obj; (void)method; return 0; }
'''
        main = r'''
int main(void) {
  struct MailServerNode server = { 7, 993, 0, MSF_SEC_SSL, "host", "user", "pass" };
  struct UserIdentityNode identity = { 8 };
  struct Data data = { NULL, &identity, &identity, &server };
  assert(StartIMAPSetupMailboxList(NULL, &data, &server));
  assert(data.activeIMAPPreview && server.useCount == 1);
  assert(IMAPSetupPreviewMatches(data.activeIMAPPreview));
  server.port = 143;
  assert(!IMAPSetupPreviewMatches(data.activeIMAPPreview));
  free(data.activeIMAPPreview);
  data.activeIMAPPreview = NULL;
  server.useCount = 0;
  action_ok = 0;
  assert(!StartIMAPSetupMailboxList(NULL, &data, &server));
  assert(data.activeIMAPPreview == NULL && server.useCount == 0);
  return 0;
}
'''
        run_c(harness + preview + stubs + matches + start + main)

    def test_preview_thread_passes_edited_server_and_result_to_listing(self):
        source = (ROOT / "src/Threads.c").read_text()
        code = section(source, "    case TA_ListIMAPMailboxes:",
                       "    case TA_SyncIMAPMailboxes:")
        harness = r'''
#include <assert.h>
#include <stddef.h>
typedef long IPTR;
#define TA_ListIMAPMailboxes 1
#define TT_ListIMAPMailboxes_MailServer 2
#define TT_ListIMAPMailboxes_Result 3
struct MailServerNode { int id; };
struct IMAPMailbox { int kind; };
struct Tags { struct MailServerNode *server; struct IMAPMailbox **result; };
struct Message { struct Tags *actionTags; };
static IPTR GetTagData(int tag, IPTR fallback, struct Tags *tags) {
  (void)fallback;
  return tag == TT_ListIMAPMailboxes_MailServer ? (IPTR)tags->server : (IPTR)tags->result;
}
static struct MailServerNode *expected;
static struct IMAPMailbox mailbox;
static int ListIMAPMailboxes(struct MailServerNode *server, struct IMAPMailbox **result) {
  assert(server == expected);
  *result = &mailbox;
  return 1;
}
'''
        main = r'''
int main(void) {
  struct MailServerNode server = {42};
  struct IMAPMailbox *preview = NULL;
  struct Tags tags = {&server, &preview};
  struct Message message = {&tags}, *msg = &message;
  int result = 0;
  expected = &server;
  switch(TA_ListIMAPMailboxes) {
'''
        main += code + r'''
  }
  assert(result && preview == &mailbox);
  return 0;
}
'''
        run_c(harness + main)

    def test_preview_lists_without_creating_folders_and_discards_failed_results(self):
        source = (ROOT / "src/tcp/imap.c").read_text()
        code = section(source, "void FreeIMAPMailboxes(", "// discover or synchronize all selectable")
        harness = r'''
#include <assert.h>
#include <stdlib.h>
#include <string.h>
typedef int BOOL;
#define TRUE 1
#define FALSE 0
enum IMAPMailboxKind { IMAP_MAILBOX_DRAFTS, IMAP_MAILBOX_SENT, IMAP_MAILBOX_TRASH };
struct IMAPMailbox { struct IMAPMailbox *next; char *name; char delimiter; int sortOrder; };
struct MailServerNode { int unused; };
struct Connection { int unused; };
static struct Connection connection;
static int connect_ok = 1, list_ok = 1, logouts, closed;
static struct Connection *ConnectToIMAPServer(struct MailServerNode *server, int *number) {
  (void)server; (void)number;
  return connect_ok ? &connection : NULL;
}
static BOOL CollectMailbox(const char *line, void *data) { (void)line; (void)data; return TRUE; }
static BOOL SendIMAPCommand(struct Connection *conn, int *number, const char *command,
                            int quiet, BOOL (*handler)(const char *, void *), void *data) {
  (void)conn; (void)number; (void)quiet; (void)handler;
  if(strcmp(command, "LOGOUT") == 0) { logouts++; return TRUE; }
  assert(strcmp(command, "LIST \"\" \"*\"") == 0);
  * (struct IMAPMailbox **)data = calloc(1, sizeof(struct IMAPMailbox));
  assert(*(struct IMAPMailbox **)data);
  (*(struct IMAPMailbox **)data)->name = malloc(7);
  assert((*(struct IMAPMailbox **)data)->name);
  strcpy((*(struct IMAPMailbox **)data)->name, "Drafts");
  return list_ok;
}
static void DeleteConnection(struct Connection *conn) { assert(conn == &connection); closed++; }
'''
        main = r'''
int main(void) {
  struct MailServerNode server = {0};
  struct IMAPMailbox *list = NULL;
  struct IMAPMailbox second = {NULL, "Draft", '/', IMAP_MAILBOX_DRAFTS};
  struct IMAPMailbox first = {&second, "Drafts", '/', IMAP_MAILBOX_DRAFTS};
  assert(!FindUniqueIMAPMailbox(NULL, IMAP_MAILBOX_DRAFTS));
  assert(!FindUniqueIMAPMailbox(&first, IMAP_MAILBOX_DRAFTS));
  assert(!FindUniqueIMAPMailbox(&first, IMAP_MAILBOX_SENT));
  second.sortOrder = IMAP_MAILBOX_SENT;
  assert(FindUniqueIMAPMailbox(&first, IMAP_MAILBOX_DRAFTS) == &first);
  assert(FindUniqueIMAPMailbox(&first, IMAP_MAILBOX_SENT) == &second);
  assert(ListIMAPMailboxes(&server, &list));
  assert(list && strcmp(list->name, "Drafts") == 0);
  FreeIMAPMailboxes(list);
  list = NULL; list_ok = 0;
  assert(!ListIMAPMailboxes(&server, &list) && !list);
  connect_ok = 0;
  assert(!ListIMAPMailboxes(&server, &list) && !list);
  assert(!ListIMAPMailboxes(NULL, &list));
  assert(!ListIMAPMailboxes(&server, NULL));
  assert(logouts == 2 && closed == 2);
  return 0;
}
'''
        run_c(harness + code + main)

    def test_reconnects_only_confirmed_unclaimed_matching_folders(self):
        source = (ROOT / "src/mui/ConfigWindow.c").read_text()
        code = section(source, "static int FindNextDisconnectedIMAPAccount(",
                       "static BOOL IMAPAccountNeedsDiscovery(")
        imap = (ROOT / "src/tcp/imap.c").read_text()
        names = section(imap, "void BuildIMAPFolderNames(",
                        "///\n// make a string safe")
        harness = r'''
#include <assert.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef int BOOL;
typedef void Object;
#define TRUE 1
#define FALSE 0
#define SIZE_PATHFILE 256
#define SIZE_NAME 128
#define MST_IMAP 3
#define MST_POP3 1
#define MUIF_NONE 0
#define MSG_MA_ConfirmReq 1
#define MSG_YesNoReq2 2
#define MSG_CO_IMAP_RECONNECT_FOLDERS 3
#define tr(x) (x)
#define _app(x) (x)
struct MailServerNode {
  struct MailServerNode *next;
  int id;
  char hostname[64], username[64], description[64];
};
struct UserIdentityNode {
  struct UserIdentityNode *next;
  int incomingType, incomingServerID;
};
struct Folder {
  char imapAccountKey[40], imapAccountDir[64], Path[64];
};
struct FolderNode { struct FolderNode *next; struct Folder *folder; };
struct Config { struct MailServerNode *imapServerList; struct UserIdentityNode *userIdentityList; };
static struct Config current, edited, *C = &current, *CE = &edited;
static struct { struct FolderNode *folders; } globals, *G = &globals;
#define IterateList(list, type, node) for ((node) = *(list); (node); (node) = (node)->next)
#define ForEachFolderNode(list, node) for ((node) = (list); (node); (node) = (node)->next)
#define LockFolderListShared(list) ((void)(list))
#define UnlockFolderList(list) ((void)(list))
static size_t strlcpy(char *dst, const char *src, size_t size) {
  size_t len = strlen(src), n = len < size - 1 ? len : size - 1;
  memcpy(dst, src, n); dst[n] = 0; return len;
}
static BOOL IsUniqueMailServerID(struct MailServerNode **list, int id) {
  struct MailServerNode *server;
  IterateList(list, struct MailServerNode *, server)
    if(server->id == id) return FALSE;
  return TRUE;
}
static int responses[8], requests;
static int MUI_Request(void *app, void *window, int flags, int title, int buttons,
                       int message, const char *user, const char *host, const char *dir,
                       unsigned long accountID) {
  (void)app; (void)window; (void)flags; (void)title; (void)buttons; (void)message;
  assert(!strcmp(user, "alice") && !strcmp(host, "mail.example") && *dir && accountID);
  return responses[requests++];
}
'''
        main = r'''
int main(void) {
  struct MailServerNode replacement = {NULL, 99, "mail.example", "alice", ""};
  struct MailServerNode original = {NULL, 10, "mail.example", "alice", ""};
  struct MailServerNode other = {NULL, 20, "mail.example", "alice", ""};
  struct MailServerNode unrelated = {NULL, 30, "mail.example", "bob", ""};
  struct UserIdentityNode pop = {NULL, MST_POP3, 99};
  struct UserIdentityNode identity = {&pop, MST_IMAP, 99};
  struct Folder a = {{0}, "old", ""}, b = {{0}, "old-2", ""}, c = {{0}, "other", ""};
  struct FolderNode nc = {NULL, &c}, nb = {&nc, &b}, na = {&nb, &a};
  char name[SIZE_NAME], dir[SIZE_PATHFILE];
  BuildIMAPFolderNames(&original, "", a.imapAccountKey, sizeof(a.imapAccountKey), name, sizeof(name));
  BuildIMAPFolderNames(&other, "", b.imapAccountKey, sizeof(b.imapAccountKey), name, sizeof(name));
  BuildIMAPFolderNames(&unrelated, "", c.imapAccountKey, sizeof(c.imapAccountKey), name, sizeof(name));
  edited.imapServerList = &replacement; edited.userIdentityList = &identity; G->folders = &na;
  assert(FindNextDisconnectedIMAPAccount(&replacement, 0, dir, sizeof(dir)) == 10);
  assert(!strcmp(dir, "old"));
  responses[0] = 0; responses[1] = 1;
  OfferIMAPFolderReconnection(NULL);
  assert(requests == 2 && replacement.id == 20 && identity.incomingServerID == 20);
  assert(pop.incomingServerID == 99);

  replacement.id = 99; identity.incomingServerID = 99; requests = 0;
  responses[0] = responses[1] = 0;
  OfferIMAPFolderReconnection(NULL);
  assert(requests == 2 && replacement.id == 99 && identity.incomingServerID == 99);

  other.id = 10; replacement.next = &other; requests = 0; responses[0] = 1;
  OfferIMAPFolderReconnection(NULL);
  assert(requests == 1 && replacement.id == 20 && identity.incomingServerID == 20);

  replacement.id = 99; replacement.next = NULL; identity.incomingServerID = 99; requests = 0;
  original.id = 99; current.imapServerList = &original;
  OfferIMAPFolderReconnection(NULL);
  assert(requests == 0 && replacement.id == 99);

  original.id = 10; requests = 0; responses[0] = 1;
  OfferIMAPFolderReconnection(NULL);
  assert(requests == 1 && replacement.id == 10 && identity.incomingServerID == 10);

  replacement.id = 99; identity.incomingServerID = 99; requests = 0;
  strcpy(replacement.hostname, "other.example");
  OfferIMAPFolderReconnection(NULL);
  assert(requests == 0 && replacement.id == 99 && identity.incomingServerID == 99);
  strcpy(replacement.hostname, "mail.example"); replacement.id = 0;
  OfferIMAPFolderReconnection(NULL);
  assert(requests == 0 && replacement.id == 0 && identity.incomingServerID == 99);
  return 0;
}
'''
        run_c(harness + names + code + main)

    def test_uid_search_results_are_ordered_before_checkpointing(self):
        source = (ROOT / "src/tcp/imap.c").read_text()
        code = section(source, "static BOOL CollectSearchResults(",
                       "///\n// generate a stable local folder path")
        harness = r'''
#include <assert.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
typedef int BOOL;
#define TRUE 1
#define FALSE 0
#define IMAP_UID_BATCH_SIZE 4
#define strnicmp strncasecmp
struct IMAPSearchResult { unsigned long uids[IMAP_UID_BATCH_SIZE]; size_t count; };
'''
        main = r'''
int main(void) {
  struct IMAPSearchResult search = {{0}, 0};
  assert(CollectSearchResults("* SEARCH 4 2 3 1\r\n", &search));
  assert(search.count == 4 && search.uids[0] == 1 && search.uids[1] == 2 &&
         search.uids[2] == 3 && search.uids[3] == 4);
  assert(!CollectSearchResults("* SEARCH 5\r\n", &search));
  search.count = 0;
  assert(!CollectSearchResults("* SEARCH 3 1 3\r\n", &search));
  return 0;
}
'''
        run_c(harness + code + main)

    def test_selected_folder_sync_checkpoints_and_releases_lock(self):
        source = (ROOT / "src/tcp/imap.c").read_text()
        code = section(source, "static int SynchronizeIMAPMailbox(",
                       "///\nvoid FreeIMAPMailboxes(")
        reconcile_start = source.index("static BOOL ReconcileIMAPStatus(")
        reconcile_end = source.index("struct IMAPDraftVerificationFetch", reconcile_start)
        reconcile = source[reconcile_start:reconcile_end]
        remove_vanished = section(source, "static BOOL RemoveVanishedIMAPMessages(",
                                  "static int SynchronizeIMAPMailbox(")
        harness = r'''
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
typedef int BOOL;
typedef long IPTR;
#define stricmp strcasecmp
#define SFLAG_READ 1
#define MUIM_YAMApplication_NewIMAPMailAlert 10
#define TRUE 1
#define FALSE 0
#define SIZE_PATHFILE 256
#define IMAP_UID_BATCH_SIZE 100
#define IMAP_SYNC_BUSY 2
#define IMAP_MAILBOX_OTHER 5
#define IMAP_DRAFT_UPLOADS_ENABLED TRUE
#define FT_DRAFTS 9
#define W(...) ((void)0)
enum IMAPSyncOperation { IMAP_SYNC_BEGIN, IMAP_SYNC_SAVE, IMAP_SYNC_DELIVER,
  IMAP_SYNC_RECONCILE, IMAP_SYNC_REMOVE_LOCAL, IMAP_SYNC_SAVE_UID_MAP, IMAP_SYNC_END };
struct MailServerNode { int unused; };
struct Folder { int imapIconType; };
struct IMAPUploadQueue { int unused; };
struct Connection { int unused; };
struct IMAPSelection { unsigned long uidValidity, uidNext; };
struct IMAPUIDMapping { struct IMAPUIDMapping *next; unsigned long uid; unsigned int flags; char filenameKey[18]; BOOL serverPresent; };
struct IMAPStatusFetchResult { unsigned long uid; unsigned int statusFlags; };
struct IMAPStatusFetchBatch { struct IMAPStatusFetchResult results[IMAP_UID_BATCH_SIZE]; size_t count; };
struct IMAPSyncState { unsigned long uidValidity, lastUID; char mailbox[SIZE_PATHFILE];
  struct IMAPUIDMapping *uidMappings; BOOL uidMapAvailable, uidMapDirty, uidMapRebuilding; };
struct IMAPSearchResult { unsigned long uids[IMAP_UID_BATCH_SIZE]; size_t count; };
struct IMAPSyncRequest {
  enum IMAPSyncOperation operation; const struct MailServerNode *server; const char *mailbox;
  int kind; char delimiter; int folderID; struct Folder *lockedFolder; struct IMAPSyncState state;
  unsigned long uid; unsigned int baselineFlags, serverFlags, localFlags; BOOL foundMail;
  char filenameKey[18]; unsigned int statusFlags; BOOL restoreMissing, delivered, newlyImported;
};
static struct { void *App; } globals, *G = &globals;
static unsigned long alert_count;
static int alert_calls;
static unsigned long read_uid, existing_uid;
static const char *test_mailbox = "INBOX";
static IPTR PushMethodOnStackWait(void *app, int args, int method,
                                  const struct MailServerNode *server, unsigned long count) {
  (void)app; (void)server; assert(args == 3 && method == MUIM_YAMApplication_NewIMAPMailAlert);
  alert_calls++; alert_count += count; return TRUE;
}
static int begins, saves, map_saves, ends, fetches, searches, closes, fail_uid, fail_end, begin_status = TRUE;
static int fail_status_fetch, status_calls, local_removals, introduce_alias;
static unsigned long saved_uid, initial_validity, initial_last_uid, selection_next = 5;
static BOOL initial_map_available;
static BOOL marked_new;
static struct IMAPUIDMapping *initial_mappings;
static char removed_key[18];
static BOOL recovery_test, disk_map_available, disk_map_rebuilding, fail_checkpoint, fail_map_completion;
static unsigned long disk_uids[100];
static size_t disk_count;
static BOOL missing_local, restore_failed, restore_without_literal;
static int restore_fetches;
static struct Folder folder;
static int cleanup_calls, draft_cleanup_calls, draft_cleanup_failure, final_cleanup_calls;
static BOOL RetryAbsentIMAPDraftHistory(struct Connection *conn, int *number,
                                       struct IMAPSyncRequest *request, unsigned long validity) {
  assert(conn && number && request->lockedFolder == &folder && validity == 123);
  draft_cleanup_calls++;
  return !draft_cleanup_failure;
}
static BOOL RetryAbsentIMAPFinalDraftSnapshots(struct Connection *conn, int *number,
                                                struct IMAPSyncRequest *request, unsigned long validity) {
  assert(conn && number && request->lockedFolder == &folder && validity == 123);
  final_cleanup_calls++;
  return TRUE;
}
static BOOL LoadIMAPUploadQueue(const struct Folder *f, const struct MailServerNode *s,
                                const char *mailbox, struct IMAPUploadQueue *queue) {
  assert(f == &folder && s && !strcmp(mailbox, test_mailbox) && queue);
  return TRUE;
}
static BOOL PruneMappedIMAPUploads(struct IMAPSyncRequest *r, struct IMAPUploadQueue *queue) {
  assert(r->lockedFolder == &folder && queue); cleanup_calls++; return TRUE;
}
static void FreeIMAPUploadQueue(struct IMAPUploadQueue *queue) { assert(queue); }
static void FreeIMAPUIDMappings(struct IMAPSyncState *state) {
  while (state->uidMappings) {
    struct IMAPUIDMapping *next = state->uidMappings->next;
    free(state->uidMappings); state->uidMappings = next;
  }
}
static struct IMAPUIDMapping *FindIMAPUIDMapping(const struct IMAPSyncState *state, unsigned long uid) {
  struct IMAPUIDMapping *mapping;
  for (mapping = state->uidMappings; mapping; mapping = mapping->next)
    if (mapping->uid == uid) return mapping;
  return NULL;
}
static BOOL SetIMAPUIDMapping(struct IMAPSyncState *state, unsigned long uid, const char *key, unsigned int flags) {
  (void)state; (void)uid; (void)key; (void)flags; return TRUE;
}
static unsigned int GetIMAPStatusFlags(unsigned int flags) { return flags & 7; }
static BOOL FetchIMAPStatusBatch(struct Connection *c, int *n, struct IMAPUIDMapping *const mappings[],
                                size_t count, struct IMAPStatusFetchBatch *batch) {
  size_t i;
  (void)c; (void)n; batch->count = 0;
  status_calls++;
  if (fail_status_fetch && status_calls == fail_status_fetch) return FALSE;
  for (i = 0; i < count; i++)
    if (mappings[i]->uid == 2) {
      batch->results[batch->count].uid = 2;
      batch->results[batch->count++].statusFlags = 0;
    }
  return TRUE;
}
static const struct IMAPStatusFetchResult *FindIMAPStatusFetchResult(
    const struct IMAPStatusFetchBatch *batch, unsigned long uid) {
  size_t i;
  for (i = 0; i < batch->count; i++)
    if (batch->results[i].uid == uid) return &batch->results[i];
  return NULL;
}
static BOOL StoreIMAPStatusFlags(struct Connection *c, int *n, unsigned long uid,
                                 unsigned int add, unsigned int remove) {
  (void)c; (void)n; (void)uid; (void)add; (void)remove; return TRUE;
}
static size_t strlcpy(char *dst, const char *src, size_t size) {
  size_t len = strlen(src), n = len < size - 1 ? len : size - 1;
  memcpy(dst, src, n); dst[n] = 0; return len;
}
static IPTR SendIMAPSyncRequest(struct IMAPSyncRequest *r, enum IMAPSyncOperation op) {
  if (op == IMAP_SYNC_BEGIN) {
    begins++; assert(r->folderID == 42 && !strcmp(r->mailbox, test_mailbox));
    r->lockedFolder = &folder;
    r->state.uidValidity = initial_validity;
    r->state.lastUID = initial_last_uid;
    r->state.uidMapAvailable = initial_map_available;
    r->state.uidMappings = initial_mappings; initial_mappings = NULL;
    if (recovery_test) {
      size_t i;
      r->state.uidMapAvailable = disk_map_available;
      r->state.uidMapRebuilding = disk_map_rebuilding;
      for (i = 0; i < disk_count; i++) {
        struct IMAPUIDMapping *m = calloc(1, sizeof(*m)); assert(m);
        m->uid = disk_uids[i]; strcpy(m->filenameKey, "76543210987654321");
        m->next = r->state.uidMappings; r->state.uidMappings = m;
      }
    }
    return begin_status;
  }
  if (op == IMAP_SYNC_SAVE) {
    saves++;
    if (fail_checkpoint) { fail_checkpoint = FALSE; return FALSE; }
    saved_uid = r->state.lastUID;
    if (recovery_test) initial_last_uid = r->state.lastUID;
    return TRUE;
  }
  if (op == IMAP_SYNC_SAVE_UID_MAP) {
    map_saves++;
    if (recovery_test && r->state.uidMapDirty) {
      struct IMAPUIDMapping *m;
      if (fail_map_completion && !r->state.uidMapRebuilding) {
        fail_map_completion = FALSE; return FALSE;
      }
      disk_count = 0;
      for (m = r->state.uidMappings; m; m = m->next) {
        assert(disk_count < 100); disk_uids[disk_count++] = m->uid;
      }
      disk_map_available = TRUE;
      disk_map_rebuilding = r->state.uidMapRebuilding;
      r->state.uidMapDirty = FALSE;
    }
    r->state.uidMapAvailable = TRUE; return TRUE;
  }
  if (op == IMAP_SYNC_RECONCILE) { r->foundMail = !missing_local; r->localFlags = r->baselineFlags; return TRUE; }
  if (op == IMAP_SYNC_REMOVE_LOCAL) {
    local_removals++; strcpy(removed_key, r->filenameKey); return TRUE;
  }
  assert(op == IMAP_SYNC_END); ends++; FreeIMAPUIDMappings(&r->state); return !fail_end;
}
static BOOL AppendQuotedString(char **p, size_t *remaining, const char *s, BOOL space) {
  int n; (void)space; n = snprintf(*p, *remaining, "\"%s\"", s);
  if (n < 0 || (size_t)n >= *remaining) return FALSE;
  *p += n; *remaining -= (size_t)n; return TRUE;
}
static BOOL ReadSelectionInfo(const char *s, void *p) { (void)s; (void)p; return TRUE; }
static BOOL CollectSearchResults(const char *s, void *p) { (void)s; (void)p; return TRUE; }
static BOOL SendIMAPCommand(struct Connection *c, int *n, const char *cmd, BOOL sensitive,
                            BOOL (*handler)(const char *, void *), void *data) {
  (void)c; (void)n; (void)sensitive; (void)handler;
  if (!strncmp(cmd, "SELECT ", 7)) {
    struct IMAPSelection *sel = data;
    char expected[128];
    snprintf(expected, sizeof(expected), "SELECT \"%s\"", test_mailbox);
    assert(!strcmp(cmd, expected)); sel->uidValidity = 123; sel->uidNext = selection_next;
  } else if (!strncmp(cmd, "UID SEARCH ", 11)) {
    struct IMAPSearchResult *search = data;
    unsigned long low, high, candidates[] = {2, 4, 400};
    size_t i;
    assert(sscanf(cmd, "UID SEARCH UID %lu:%lu", &low, &high) == 2);
    searches++;
    for (i = 0; i < sizeof(candidates) / sizeof(candidates[0]); i++)
      if (candidates[i] >= low && candidates[i] <= high)
        search->uids[search->count++] = candidates[i];
  } else assert(!strcmp(cmd, "LOGOUT"));
  return TRUE;
}
static BOOL FetchIMAPMessage(struct Connection *c, int *n, struct IMAPSyncRequest *r,
                             unsigned long uid, BOOL mark) {
  (void)c; (void)n; fetches++; marked_new = mark;
  r->delivered = FALSE;
  r->newlyImported = FALSE;
  if (r->restoreMissing) {
    restore_fetches++;
    if (restore_failed) return FALSE;
    if (!restore_without_literal) { missing_local = FALSE; r->delivered = TRUE; r->statusFlags = 0; }
    return TRUE;
  }
  r->delivered = uid != (unsigned long)fail_uid;
  r->newlyImported = r->delivered && uid != existing_uid;
  r->statusFlags = uid == read_uid ? SFLAG_READ : 0;
  if ((introduce_alias && uid == 4) || recovery_test) {
    struct IMAPUIDMapping *mapping = calloc(1, sizeof(*mapping)); assert(mapping);
    mapping->uid = uid; strcpy(mapping->filenameKey, "76543210987654321");
    mapping->next = r->state.uidMappings; r->state.uidMappings = mapping;
    r->state.uidMapDirty = TRUE;
  }
  return uid != (unsigned long)fail_uid;
}
static struct Connection connection;
static struct Connection *ConnectToIMAPServer(struct MailServerNode *s, int *n) {
  (void)s; (void)n; return &connection;
}
static void DeleteConnection(struct Connection *c) { assert(c == &connection); closes++; }
static void AddMapping(unsigned long uid, const char *key) {
  struct IMAPUIDMapping *mapping = calloc(1, sizeof(*mapping)); assert(mapping);
  mapping->uid = uid; strcpy(mapping->filenameKey, key);
  mapping->next = initial_mappings; initial_mappings = mapping;
}
'''
        main = r'''
int main(void) {
  struct MailServerNode server = {0};
  initial_validity = 123; fail_uid = 4;
  assert(!SyncIMAPFolder(&server, "INBOX", '/', 42));
  assert(begins == 1 && ends == 1 && fetches == 2 && saves == 0 && saved_uid == 0 && marked_new && !cleanup_calls);
  fail_uid = 0; initial_validity = 0;
  assert(SyncIMAPFolder(&server, "INBOX", '/', 42) == TRUE);
  assert(ends == 2 && saved_uid == 4 && !marked_new && closes == 2 && map_saves == 4 && saves == 2 && cleanup_calls == 1);
  begin_status = IMAP_SYNC_BUSY;
  assert(SyncIMAPFolder(&server, "INBOX", '/', 42) == IMAP_SYNC_BUSY);
  assert(ends == 2 && fetches == 4);
  begin_status = -1;
  assert(!SyncIMAPFolder(&server, "INBOX", '/', 42));
  assert(ends == 2);
  begin_status = TRUE; fail_end = 1;
  assert(!SyncIMAPFolder(&server, "INBOX", '/', 42));
  assert(ends == 3 && closes == 5);
  fail_end = 0; initial_validity = 123; initial_map_available = TRUE; initial_last_uid = 2;
  assert(SyncIMAPFolder(&server, "INBOX", '/', 42));
  assert(searches == 4 && fetches == 7 && marked_new && saved_uid == 4 && ends == 4);
  assert(alert_calls == 1 && alert_count == 1);
  initial_last_uid = 4;
  AddMapping(1, "12345678901234567");
  AddMapping(2, "12345678901234567");
  AddMapping(3, "76543210987654321");
  fail_status_fetch = 1;
  assert(!SyncIMAPFolder(&server, "INBOX", '/', 42) && local_removals == 0);
  fail_status_fetch = 0; status_calls = 0;
  AddMapping(1, "12345678901234567");
  AddMapping(2, "12345678901234567");
  AddMapping(3, "76543210987654321");
  assert(SyncIMAPFolder(&server, "INBOX", '/', 42));
  assert(local_removals == 1 && !strcmp(removed_key, "76543210987654321"));
  {
    unsigned long i;
    selection_next = 102; initial_last_uid = 101;
    for (i = 1; i <= 101; i++) AddMapping(i, "33333333333333333");
    status_calls = 0; fail_status_fetch = 2;
    assert(!SyncIMAPFolder(&server, "INBOX", '/', 42) && local_removals == 1);
    fail_status_fetch = 0; status_calls = 0;
    for (i = 1; i <= 101; i++) AddMapping(i, "33333333333333333");
    assert(SyncIMAPFolder(&server, "INBOX", '/', 42) && local_removals == 1);
    selection_next = 5;
  }
  initial_last_uid = 0; fail_uid = 4;
  AddMapping(3, "76543210987654321");
  assert(!SyncIMAPFolder(&server, "INBOX", '/', 42) && local_removals == 1);
  fail_uid = 0; initial_last_uid = 4;
  AddMapping(1, "12345678901234567");
  AddMapping(3, "12345678901234567");
  assert(SyncIMAPFolder(&server, "INBOX", '/', 42) && local_removals == 2);
  initial_last_uid = 3; introduce_alias = 1;
  AddMapping(3, "76543210987654321");
  assert(SyncIMAPFolder(&server, "INBOX", '/', 42) && local_removals == 2);
  introduce_alias = 0; initial_last_uid = 4;
  AddMapping(3, "76543210987654321");
  initial_validity = 122;
  assert(SyncIMAPFolder(&server, "INBOX", '/', 42) && local_removals == 2);
  recovery_test = TRUE; initial_validity = 123; initial_last_uid = 1000;
  selection_next = 1002; disk_map_available = FALSE; disk_count = 0;
  fail_checkpoint = TRUE;
  assert(!SyncIMAPFolder(&server, "INBOX", '/', 42));
  assert(disk_map_available && disk_map_rebuilding && disk_count == 2 && initial_last_uid == 1000);
  assert(SyncIMAPFolder(&server, "INBOX", '/', 42));
  assert(!disk_map_rebuilding && disk_count == 3 && initial_last_uid == 1001);
  {
    size_t i;
    BOOL found = FALSE;
    for (i = 0; i < disk_count; i++) if (disk_uids[i] == 400) found = TRUE;
    assert(found && local_removals == 2);
  }
  disk_map_available = FALSE; disk_map_rebuilding = FALSE; disk_count = 0;
  initial_last_uid = 0; selection_next = 5; fail_map_completion = TRUE;
  assert(!SyncIMAPFolder(&server, "INBOX", '/', 42));
  assert(disk_map_rebuilding && disk_count == 2 && initial_last_uid == 4);
  assert(SyncIMAPFolder(&server, "INBOX", '/', 42));
  assert(!disk_map_rebuilding && disk_count == 2);
  disk_map_available = FALSE; disk_count = 0; initial_last_uid = 0; selection_next = 1;
  assert(SyncIMAPFolder(&server, "INBOX", '/', 42));
  assert(disk_map_available && !disk_map_rebuilding && disk_count == 0 && local_removals == 2);
  recovery_test = FALSE; initial_map_available = TRUE; initial_last_uid = 4;
  selection_next = 5; missing_local = TRUE;
  AddMapping(2, "12345678901234567");
  assert(SyncIMAPFolder(&server, "INBOX", '/', 42));
  assert(restore_fetches == 1 && !missing_local && !marked_new);
  missing_local = TRUE; restore_failed = TRUE;
  AddMapping(2, "12345678901234567");
  assert(!SyncIMAPFolder(&server, "INBOX", '/', 42));
  assert(restore_fetches == 2 && missing_local && local_removals == 2);
  restore_failed = FALSE; restore_without_literal = TRUE;
  AddMapping(2, "12345678901234567");
  assert(SyncIMAPFolder(&server, "INBOX", '/', 42));
  assert(restore_fetches == 3 && missing_local && local_removals == 2);
  restore_without_literal = FALSE; recovery_test = TRUE;
  disk_map_available = TRUE; disk_map_rebuilding = TRUE; disk_count = 1; disk_uids[0] = 2;
  assert(SyncIMAPFolder(&server, "INBOX", '/', 42));
  assert(restore_fetches == 4 && !missing_local && !disk_map_rebuilding);
  folder.imapIconType = FT_DRAFTS; draft_cleanup_failure = TRUE;
  assert(SyncIMAPFolder(&server, "INBOX", '/', 42));
  assert(draft_cleanup_calls == 1 && final_cleanup_calls == 0);
  draft_cleanup_failure = FALSE;
  assert(SyncIMAPFolder(&server, "INBOX", '/', 42));
  assert(draft_cleanup_calls == 2 && final_cleanup_calls == 1);
  folder.imapIconType = 0;
  assert(SyncIMAPFolder(&server, "INBOX", '/', 42));
  assert(draft_cleanup_calls == 2 && final_cleanup_calls == 1);
  recovery_test = FALSE; missing_local = FALSE; initial_map_available = TRUE;
  initial_validity = 123; initial_last_uid = 0; selection_next = 5;
  alert_calls = 0; alert_count = 0; read_uid = 2;
  assert(SyncIMAPFolder(&server, "INBOX", '/', 42));
  assert(alert_calls == 1 && alert_count == 1);
  alert_calls = 0; alert_count = 0; existing_uid = 4;
  assert(SyncIMAPFolder(&server, "INBOX", '/', 42));
  assert(alert_calls == 0);
  existing_uid = 0; read_uid = 0; test_mailbox = "Sent";
  assert(SyncIMAPFolder(&server, "Sent", '/', 42));
  assert(alert_calls == 0);
  test_mailbox = "INBOX"; initial_validity = 0;
  assert(SyncIMAPFolder(&server, "INBOX", '/', 42));
  assert(alert_calls == 0);
  initial_validity = 123; initial_map_available = FALSE;
  assert(SyncIMAPFolder(&server, "INBOX", '/', 42));
  assert(alert_calls == 0);
  initial_map_available = TRUE;
  initial_validity = 123; fail_uid = 4;
  assert(!SyncIMAPFolder(&server, "INBOX", '/', 42));
  assert(alert_calls == 1 && alert_count == 1);
  fail_uid = 0; AddMapping(2, "12345678901234567");
  assert(SyncIMAPFolder(&server, "INBOX", '/', 42));
  assert(alert_calls == 2 && alert_count == 2);
  return 0;
}
'''
        run_c(harness + reconcile + remove_vanished + code + main)

    def test_selecting_a_mailbox_schedules_only_its_account(self):
        source = (ROOT / "src/mui/MainFolderListtree.c").read_text()
        code = section(source, "static void SyncSelectedIMAPFolder(",
                       "// Keep ownership of existing mailboxes")
        harness = r'''
#include <assert.h>
#include <stdarg.h>
#include <stdio.h>
#include <string.h>
typedef int BOOL;
typedef void *APTR;
#define TRUE 1
#define FALSE 0
#define SIZE_PATHFILE 256
#define SIZE_NAME 128
#define TA_DiscoverIMAPMailboxes 1
#define TA_SyncIMAPFolder 2
#define TT_DiscoverIMAPMailboxes_ServerID 10
#define TT_SyncIMAPFolder_ServerID 10
#define TT_SyncIMAPFolder_FolderID 11
#define TT_SyncIMAPFolder_Delimiter 12
#define TT_SyncIMAPFolder_Mailbox 13
#define TT_SyncIMAPFolder_AccountKey 14
#define TAG_DONE 0
#define MSG_CO_IMAP_SYNC_FAILURE 1
#define tr(x) (x)
struct Folder { int group, ID; char imapMailbox[64], imapAccountKey[64], imapAccountDir[64];
  unsigned char imapDelimiter; };
struct FolderNode { struct FolderNode *next; struct Folder *folder; };
struct MailServerNode { struct MailServerNode *next; int active, id; char *hostname; };
struct Config { struct MailServerNode *imapServerList; };
static struct Config config, *C = &config;
static struct { struct FolderNode *folders; } global, *G = &global;
#define IterateList(list, type, node) for ((node) = *(list); (node); (node) = (node)->next)
#define ForEachFolderNode(list, node) for ((node) = (list); (node); (node) = (node)->next)
#define LockFolderListShared(x) ((void)0)
#define UnlockFolderList(x) ((void)0)
#define isGroupFolder(f) ((f)->group)
#define isServerActive(s) ((s)->active)
static int scheduled, errors, last_action, selected_server, selected_folder, delimiter;
static char selected_mailbox[64], selected_key[64];
static void BuildIMAPFolderNames(const struct MailServerNode *s, const char *mailbox,
                                 char *key, size_t size, char *name, size_t namesize) {
  (void)mailbox; (void)name; (void)namesize;
  snprintf(key, size, "account-%d", s->id);
}
static APTR DoAction(void *obj, int action, ...) {
  va_list ap; int tag; (void)obj;
  scheduled++; last_action = action;
  va_start(ap, action);
  while ((tag = va_arg(ap, int)) != TAG_DONE) {
    if (tag == TT_SyncIMAPFolder_ServerID) selected_server = va_arg(ap, int);
    else if (tag == TT_SyncIMAPFolder_FolderID) selected_folder = va_arg(ap, int);
    else if (tag == TT_SyncIMAPFolder_Delimiter) delimiter = va_arg(ap, int);
    else if (tag == TT_SyncIMAPFolder_Mailbox) strcpy(selected_mailbox, va_arg(ap, char *));
    else if (tag == TT_SyncIMAPFolder_AccountKey) strcpy(selected_key, va_arg(ap, char *));
    else assert(0);
  }
  va_end(ap); return C;
}
static void ER_NewError(int id, const char *host) { (void)id; (void)host; errors++; }
'''
        main = r'''
int main(void) {
  struct MailServerNode disabled = { NULL, 0, 2, "disabled" };
  struct MailServerNode active = { &disabled, 1, 1, "host" };
  struct Folder folder = { .ID = 33, .imapMailbox = "INBOX/One",
                           .imapAccountKey = "account-1", .imapAccountDir = "disk",
                           .imapDelimiter = '/' };
  struct Folder group = { .group = 1, .imapAccountKey = "account-1", .imapAccountDir = "disk" };
  struct FolderNode node = { NULL, &group };
  C->imapServerList = &active; G->folders = &node;
  SyncSelectedIMAPFolder(&folder);
  assert(scheduled == 1 && last_action == TA_SyncIMAPFolder && selected_server == 1);
  assert(selected_folder == 33 && delimiter == '/' && !strcmp(selected_mailbox, "INBOX/One"));
  assert(!strcmp(selected_key, "account-1"));
  folder.imapMailbox[0] = 0;
  SyncSelectedIMAPFolder(&folder);
  assert(scheduled == 2 && last_action == TA_DiscoverIMAPMailboxes && selected_server == 1);
  group.imapAccountDir[0] = 0;
  SyncSelectedIMAPFolder(&folder);
  assert(scheduled == 2 && errors == 0);
  folder.group = 1;
  SyncSelectedIMAPFolder(&folder);
  assert(scheduled == 2);
  return 0;
}
'''
        run_c(harness + code + main)

    def test_discovery_creates_folders_without_fetching_messages(self):
        source = (ROOT / "src/tcp/imap.c").read_text()
        code = section(source, "static BOOL ProcessIMAPMailboxes(",
                       "// test an IMAP account by establishing")
        harness = r'''
#include <assert.h>
#include <stdlib.h>
#include <string.h>
typedef int BOOL;
typedef long IPTR;
#define TRUE 1
#define FALSE 0
#define MUIM_YAMApplication_UpdateIMAPAccountFolderTree 1
#define ENTER() ((void)0)
#define RETURN(x) ((void)0)
#define D(...) ((void)0)
struct MailServerNode { const char *hostname; };
struct Global { void *App; int AccountFolderLayout; };
static struct Global global, *G=&global;
static int layout_calls, fail_layout;
static IPTR PushMethodOnStackWait(void *app, int count, int method, int flatten) {
  assert(app == G->App && count == 2 && method == MUIM_YAMApplication_UpdateIMAPAccountFolderTree);
  assert(flatten);
  layout_calls++;
  return !fail_layout;
}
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
static int SynchronizeIMAPMailbox(struct Connection *c, struct MailServerNode *msn,
                                   const char *name, char delimiter, int kind, int folderID, int *n)
{
  (void)c; (void)msn; (void)n;
  assert(folderID == 0);
  assert(!strcmp(name, "INBOX") && delimiter == '.' && kind == 7);
  synced++;
  return TRUE;
}
static void DeleteConnection(struct Connection *c) { assert(c == &conn); closed++; }
'''
        main = r'''
int main(void) {
  struct MailServerNode msn = { "example" };
  G->App = &conn; G->AccountFolderLayout = TRUE;
  assert(DiscoverIMAPMailboxes(&msn));
  assert(created == 1 && synced == 0 && closed == 1 && logouts == 1);
  assert(layout_calls == 2);
  assert(SyncIMAPMailboxes(&msn));
  assert(created == 1 && synced == 1 && closed == 2 && logouts == 2);
  assert(layout_calls == 4);
  fail_folder = 1;
  assert(!DiscoverIMAPMailboxes(&msn));
  assert(created == 2 && synced == 1 && closed == 3 && logouts == 3);
  assert(layout_calls == 6);
  fail_list = 1;
  assert(!DiscoverIMAPMailboxes(&msn));
  assert(created == 2 && closed == 4);
  assert(layout_calls == 8);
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
