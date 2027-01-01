"""Host checks for configuration page structure."""

import pathlib
import re
import subprocess
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


class ConfigUITest(unittest.TestCase):
    def test_removing_assigned_servers_requires_confirmation(self):
        source = (ROOT / "src/mui/EmailServersConfigPage.c").read_text()
        start = source.index("static BOOL IsServerIdentity(")
        code = source[start:source.index("static void RefreshServerInfo(", start)]
        start = source.index("static BOOL ConfirmServerRemoval(")
        code += source[start:source.index("/* Overloaded Methods */", start)]
        harness = r'''
#include <assert.h>
#include <stddef.h>
typedef int BOOL;
typedef unsigned long ULONG;
typedef int Object;
enum { FALSE, TRUE, MST_POP3, MST_IMAP, MST_SMTP, MUIF_NONE,
       MSG_MA_ConfirmReq, MSG_YesNoReq2, MSG_CO_REMOVE_SMTP_IN_USE,
       MSG_CO_REMOVE_INCOMING_IN_USE };
struct MailServerNode { int type, id; };
struct UserIdentityNode {
  struct MailServerNode *smtpServer;
  int incomingType, incomingServerID;
};
struct Config { struct UserIdentityNode *userIdentityList[4]; };
#define IterateList(list, type, var) \
  for(int index = 0; index < 4 && ((var) = (*(list))[index]) != NULL; index++)
#define _app(obj) (obj)
#define _win(obj) (obj)
#define tr(id) (id)
static int prompts, answer, lastMessage;
static unsigned long lastCount;
static int MUI_Request(Object *app, Object *win, int flags, int title, int buttons,
                       int message, unsigned long count) {
  (void)app; (void)win;
  assert(flags == MUIF_NONE && title == MSG_MA_ConfirmReq && buttons == MSG_YesNoReq2);
  prompts++; lastMessage = message; lastCount = count;
  return answer;
}
'''
        main = r'''
int main(void) {
  Object object = 0;
  struct MailServerNode imap = { MST_IMAP, 42 }, pop = { MST_POP3, 42 };
  struct MailServerNode smtp = { MST_SMTP, 3 }, other = { MST_SMTP, 4 };
  struct UserIdentityNode first = { &smtp, MST_IMAP, 42 };
  struct UserIdentityNode second = { &smtp, MST_IMAP, 42 };
  struct UserIdentityNode third = { &other, MST_POP3, 42 };
  struct Config config = { { &first, &second, &third, NULL } };
  answer = 0;
  assert(!ConfirmServerRemoval(&object, &config, &imap));
  assert(prompts == 1 && lastCount == 2 && lastMessage == MSG_CO_REMOVE_INCOMING_IN_USE);
  answer = 1;
  assert(ConfirmServerRemoval(&object, &config, &pop));
  assert(prompts == 2 && lastCount == 1 && lastMessage == MSG_CO_REMOVE_INCOMING_IN_USE);
  assert(ConfirmServerRemoval(&object, &config, &smtp));
  assert(prompts == 3 && lastCount == 2 && lastMessage == MSG_CO_REMOVE_SMTP_IN_USE);
  imap.id = 0;
  assert(ConfirmServerRemoval(&object, &config, &imap) && prompts == 3);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "remove-server.c"
            executable = pathlib.Path(tmp) / "remove-server"
            path.write_text(harness + code + main)
            subprocess.run(["cc", "-std=gnu99", "-Wall", "-Wextra", "-Werror",
                            str(path), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True)

        for protocol in ("POP3", "IMAP", "SMTP"):
            method = source[source.index(f"DECLARE(Delete{protocol}Entry)\n"):]
            method = method[:method.index("\n///")]
            self.assertLess(method.index("if(!ConfirmServerRemoval(obj, CE, msn))"),
                            method.index("MUIM_NList_Remove"))
            self.assertIn("return 0;", method[method.index("if(!ConfirmServerRemoval"):])

    def test_server_plus_offers_identity_without_affecting_internal_creation(self):
        source = (ROOT / "src/mui/EmailServersConfigPage.c").read_text()
        start = source.index("DECLARE(AddIncomingAccount) //")
        code = source[start:source.index("\n///", start)]
        harness = r'''
#include <assert.h>
#include <stdarg.h>
typedef unsigned long ULONG;
enum { MST_IMAP = 1, MST_POP3, MST_SMTP, MSG_MA_ConfirmReq,
       MSG_YesNoReq2, MSG_CO_NEW_SERVER_IDENTITY, MUIF_NONE,
       MUIM_ConfigWindow_AddIncomingIdentity, AddIMAPEntry, AddPOP3Entry };
struct Message { ULONG type; };
#define DECLARE(name) static int name(struct Message *msg)
#define METHOD(name) name
#define obj ((void *)1)
#define _app(o) ((void *)2)
#define _win(o) ((void *)3)
#define tr(x) (x)
static int choice, prompts, identities, imap, pop;
static ULONG identityType;
static int MUI_Request(void *app, void *win, int flags, int title, int buttons, int text) {
  (void)app; (void)win; (void)flags; (void)title; (void)buttons;
  assert(text == MSG_CO_NEW_SERVER_IDENTITY);
  prompts++; return choice;
}
static void DoMethod(void *target, int method, ...) {
  va_list args;
  va_start(args, method);
  if(method == MUIM_ConfigWindow_AddIncomingIdentity) {
    assert(target == _win(obj));
    identityType = va_arg(args, ULONG); identities++;
  } else {
    assert(target == obj);
    if(method == AddIMAPEntry) imap++;
    else { assert(method == AddPOP3Entry); pop++; }
  }
  va_end(args);
}
'''
        main = r'''
int main(void) {
  struct Message msg = { MST_IMAP };
  choice = 1; AddIncomingAccount(&msg);
  assert(identities == 1 && identityType == MST_IMAP && imap == 0);
  msg.type = MST_POP3; AddIncomingAccount(&msg);
  assert(identities == 2 && identityType == MST_POP3 && pop == 0);
  choice = 0; AddIncomingAccount(&msg);
  msg.type = MST_IMAP; AddIncomingAccount(&msg);
  assert(pop == 1 && imap == 1 && identities == 2 && prompts == 4);
  msg.type = MST_SMTP; AddIncomingAccount(&msg);
  assert(prompts == 4);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "incoming-account.c"
            executable = pathlib.Path(tmp) / "incoming-account"
            path.write_text(harness + code + main)
            subprocess.run(["cc", "-std=gnu89", "-Wall", "-Wextra", "-Werror",
                            str(path), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True)
        internal = source[source.index("DECLARE(CreateServer) //"):]
        internal = internal[:internal.index("\n///")]
        self.assertNotIn("AddIncomingAccount", internal)
        self.assertNotIn("MUI_Request", internal)
        window = (ROOT / "src/mui/ConfigWindow.c").read_text()
        handoff = window[window.index("DECLARE(AddIncomingIdentity) //"):]
        handoff = handoff[:handoff.index("\n///")]
        self.assertLess(handoff.index("METHOD(ChangePage), cp_Identities"),
                        handoff.index("MUIM_IdentitiesConfigPage_AddIncomingIdentity"))

    def test_new_incoming_identity(self):
        source = (ROOT / "src/mui/IdentitiesConfigPage.c").read_text()
        start = source.index("DECLARE(AddIncomingIdentity) //")
        code = source[start:source.index("/// DECLARE(DeleteIdentityEntry)", start)]
        harness = r'''
#include <assert.h>
#include <stdarg.h>
#include <stddef.h>
typedef unsigned long ULONG;
enum { MST_IMAP = 1, MST_POP3, MST_SMTP, MUIA_NList_Entries,
       MUIM_NList_GetEntry, MUIV_NList_GetEntry_Active, AddIdentityEntry,
       IdentityToGUI, FocusDescription, MSG_CO_IDENTITY_CREATE_FAILED };
typedef struct Object { ULONG active, entries, createIndex; } Object;
struct UserIdentityNode { ULONG incomingType; int incomingServerID; char address[64]; };
struct Data { Object *LV_IDENTITY, *ST_IDENTITY_EMAIL, *CY_INCOMING_SERVER; };
struct Message { ULONG type; };
static struct Data *current;
static struct UserIdentityNode existing = { MST_IMAP, 42, "old@example.org" };
static struct UserIdentityNode fresh, *selected;
static int allocationFails, errors;
#define GETDATA struct Data *data = current
#define DECLARE(name) static int name(struct Message *msg __attribute__((unused)))
#define METHOD(name) name
#define obj NULL
#define tr(x) (x)
static ULONG xget(Object *o, int attr) {
  return attr == MUIA_NList_Entries ? o->entries : o->createIndex;
}
static void ER_NewError(int message) {
  assert(message == MSG_CO_IDENTITY_CREATE_FAILED);
  errors++;
}
static void DoMethod(Object *target, int method, ...) {
  va_list args; (void)target;
  va_start(args, method);
  if(method == AddIdentityEntry) {
    if(!allocationFails) { current->LV_IDENTITY->entries++; selected = &fresh; }
  } else if(method == MUIM_NList_GetEntry) {
    (void)va_arg(args, int);
    *va_arg(args, struct UserIdentityNode **) = selected;
  } else assert(method == IdentityToGUI || method == FocusDescription);
  va_end(args);
}
'''
        main = r'''
int main(void) {
  Object list = {0, 1, 0}, email = {0}, chooser = {0, 0, 4};
  struct Data data = { &list, &email, &chooser };
  struct Message msg = { MST_POP3 };
  current = &data; selected = &existing;
  AddIncomingIdentity(&msg);
  assert(selected == &fresh && fresh.incomingType == MST_POP3 && list.entries == 2);
  assert(existing.incomingType == MST_IMAP && existing.incomingServerID == 42);
  msg.type = MST_IMAP; AddIncomingIdentity(&msg);
  assert(fresh.incomingType == MST_IMAP && list.entries == 3);
  allocationFails = 1; selected = &existing; msg.type = MST_POP3;
  AddIncomingIdentity(&msg);
  assert(errors == 1 && selected == &existing && existing.incomingType == MST_IMAP);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "incoming-identity.c"
            executable = pathlib.Path(tmp) / "incoming-identity"
            path.write_text(harness + code + main)
            subprocess.run(["cc", "-std=gnu89", "-Wall", "-Wextra", "-Werror",
                            str(path), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True)

    def test_pop_sent_folder_initialized_before_protocol_assignment(self):
        source = (ROOT / "src/mui/IdentitiesConfigPage.c").read_text()
        start = source.index("    {\n      int popSentFolderID = uin->sentFolderID;")
        self.assertNotIn("if(incomingType", source[source.rfind("\n    }", 0, start):start])
        end = source.index("    set(data->GR_POP_SENT_FOLDERS,", start)
        code = source[start:end]
        harness = r'''
#include <assert.h>
#include <stddef.h>
enum { FT_SENT, MUIA_FolderRequestPopup_FolderID };
struct Folder { int ID; };
struct Server { int mailStoreFolderID; };
struct Identity { int sentFolderID; struct Server *smtpServer; };
typedef struct Object { int folderID; } Object;
struct Data { Object *PO_IDENTITY_POP_SENTFOLDER; };
static struct Folder sent = {42};
static int haveSent = 1;
static struct Folder *FO_GetFolderByType(int type, void *position) {
  assert(type == FT_SENT && position == NULL);
  return haveSent ? &sent : NULL;
}
#define nnset(o, a, v) ((void)(a), (o)->folderID = (v))
static void refresh(struct Data *data, struct Identity *uin) {
'''
        main = r'''
}
int main(void) {
  Object popup = {0};
  struct Data data = {&popup};
  struct Server smtp = {0};
  struct Identity identity = {0, &smtp};
  refresh(&data, &identity); assert(popup.folderID == 42);
  smtp.mailStoreFolderID = 73;
  refresh(&data, &identity); assert(popup.folderID == 73);
  identity.sentFolderID = 91;
  refresh(&data, &identity); assert(popup.folderID == 91);
  identity.sentFolderID = 0; identity.smtpServer = NULL;
  refresh(&data, &identity); assert(popup.folderID == 42);
  haveSent = 0;
  refresh(&data, &identity); assert(popup.folderID == 0);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "pop-sent-folder.c"
            executable = pathlib.Path(tmp) / "pop-sent-folder"
            path.write_text(harness + code + main)
            subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                            str(path), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True)

    def test_sent_folder_layout_only_reserves_visible_protocol_controls(self):
        source = (ROOT / "src/mui/IdentitiesConfigPage.c").read_text()
        self.assertIn("GR_POP_SENT_FOLDERS = VGroup,", source)
        self.assertIn("GR_IMAP_SENT_FOLDERS = VGroup,\n                    MUIA_ShowMe, FALSE,", source)
        start = source.index("    set(data->GR_POP_SENT_FOLDERS,")
        end = source.index("    nnset(data->CH_IDENTITY_QUOTEMAILS,", start)
        code = source[start:end]
        harness = r'''
#include <assert.h>
enum { MST_POP3, MST_IMAP, MST_UNKNOWN, MUIA_ShowMe };
typedef struct Object { int visible; } Object;
struct Data { Object *GR_POP_SENT_FOLDERS, *GR_IMAP_SENT_FOLDERS; };
static void set(Object *object, int attribute, int value) {
  assert(attribute == MUIA_ShowMe); object->visible = value;
}
static void refresh(struct Data *data, int incomingType) {
'''
        main = r'''
}
int main(void) {
  Object pop = {1}, imap = {0};
  struct Data data = {&pop, &imap};
  refresh(&data, MST_IMAP); assert(!pop.visible && imap.visible);
  refresh(&data, MST_POP3); assert(pop.visible && !imap.visible);
  refresh(&data, MST_IMAP); assert(!pop.visible && imap.visible);
  refresh(&data, MST_UNKNOWN); assert(pop.visible && !imap.visible);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "sent-folder-layout.c"
            executable = pathlib.Path(tmp) / "sent-folder-layout"
            path.write_text(harness + code + main)
            subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                            str(path), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True)

    def test_first_imap_account_username_suggestion(self):
        source = (ROOT / "src/MailServers.c").read_text()
        start = source.index("          if(first == TRUE)", source.index("      case MST_IMAP:"))
        end = source.index("          msn->port = 143;", start)
        code = source[start:end]
        page = (ROOT / "src/mui/EmailServersConfigPage.c").read_text()
        self.assertIn(
            "CreateNewMailServer(MST_IMAP, CE, IsMinListEmpty(&CE->imapServerList))",
            page,
        )
        harness = r'''
#include <assert.h>
#include <stddef.h>
#include <string.h>
#define TRUE 1
#define MIN(a, b) ((a) < (b) ? (a) : (b))
struct UserIdentityNode { char address[128]; };
struct Config { struct UserIdentityNode *userIdentityList; };
struct MailServerNode { char username[16]; };
static struct UserIdentityNode *GetUserIdentity(struct UserIdentityNode *const *list,
                                               int index, int active) {
  (void)index; (void)active; return *list;
}
static size_t strlcpy(char *dest, const char *src, size_t size) {
  size_t length = strlen(src);
  if(size > 0) {
    size_t copied = MIN(length, size - 1);
    memcpy(dest, src, copied); dest[copied] = '\0';
  }
  return length;
}
static void suggest(struct MailServerNode *msn, const struct Config *co, int first) {
'''
        main = r'''
}
int main(void) {
  struct UserIdentityNode identity = {"bob@example.com"};
  struct Config config = {&identity};
  struct MailServerNode server = {{0}};
  suggest(&server, &config, 1);
  assert(strcmp(server.username, "bob") == 0);
  strcpy(server.username, "custom-login");
  suggest(&server, &config, 0);
  assert(strcmp(server.username, "custom-login") == 0);
  strcpy(identity.address, "abcdefghijklmnopqrstuvwxyz@example.com");
  suggest(&server, &config, 1);
  assert(strcmp(server.username, "abcdefghijklmno") == 0);
  strcpy(identity.address, "plain-login");
  suggest(&server, &config, 1);
  assert(strcmp(server.username, "plain-login") == 0);
  identity.address[0] = '\0';
  suggest(&server, &config, 1);
  assert(server.username[0] == '\0');
  config.userIdentityList = NULL;
  suggest(&server, &config, 1);
  assert(server.username[0] == '\0');
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "imap-username.c"
            executable = pathlib.Path(tmp) / "imap-username"
            path.write_text(harness + code + main)
            subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                            str(path), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True)

    def test_imap_test_hint_tracks_guided_account(self):
        source = (ROOT / "src/mui/EmailServersConfigPage.c").read_text()
        start = source.index("\nDECLARE(RefreshIncomingSetup)\n") + 1
        end = source.index("\n///", start)
        code = source[start:end]
        imap = source[source.index("// IMAP account settings"):
                      source.index("// Receive MailServer List (POP3)")]
        self.assertRegex(imap, r"(?s)GR_IMAP_TEST_HINT = HGroup,.*?MSG_CO_IMAP_SETUP_TEST_HINT.*?"
                               r"BT_IMAPTEST = MakeButton")
        self.assertIn('MUIA_Text_PreParse, "\\033b\\033l"', imap)
        harness = r'''
#include <assert.h>
#include <stddef.h>
typedef struct MailServerNode { int id, useCount; } Server;
typedef struct Identity { int serverID; } Identity;
typedef struct Object { int visible, disabled; Server *server; } Object;
struct Data {
  Object *LV_POP3, *LV_IMAP, *GR_POP3_SETUP, *GR_IMAP_SETUP, *GR_IMAP_TEST_HINT;
  Object *BT_POP3_APPLY, *BT_IMAP_APPLY;
  Identity *setupIdentity;
  int setupSMTP;
};
static struct Data *current;
#define GETDATA struct Data *data = current
#define DECLARE(name) static int name(void)
#define MUIM_NList_GetEntry 1
#define MUIV_NList_GetEntry_Active 0
#define MUIA_ShowMe 2
#define MUIA_Disabled 3
static void DoMethod(Object *list, int method, int index, Server **server) {
  (void)method; (void)index; *server = list->server;
}
static void set(Object *obj, int attr, int value) {
  if(attr == MUIA_ShowMe) obj->visible = value;
  else obj->disabled = value;
}
static int IsServerIdentity(Server *s, Identity *i) { return s->id == i->serverID; }
'''
        main = r'''
int main(void) {
  Server imap = {1, 0}, other = {2, 0};
  Identity identity = {1};
  Object popList = {0}, imapList = {0}, popSetup = {0}, imapSetup = {0};
  Object hint = {0}, popApply = {0}, imapApply = {0};
  struct Data data = {&popList, &imapList, &popSetup, &imapSetup, &hint,
                      &popApply, &imapApply, NULL, 0};
  current = &data; imapList.server = &imap;
  RefreshIncomingSetup(); assert(!hint.visible);
  data.setupIdentity = &identity;
  RefreshIncomingSetup(); assert(hint.visible && !imapApply.disabled);
  imapList.server = &other;
  RefreshIncomingSetup(); assert(!hint.visible && imapApply.disabled);
  imapList.server = NULL;
  RefreshIncomingSetup(); assert(!hint.visible);
  imapList.server = &imap; data.setupSMTP = 1;
  RefreshIncomingSetup(); assert(!hint.visible);
  data.setupSMTP = 0; data.setupIdentity = NULL;
  RefreshIncomingSetup(); assert(!hint.visible);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "setup-hint.c"
            executable = pathlib.Path(tmp) / "setup-hint"
            path.write_text(harness + code + main)
            subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                            str(path), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True)

    def test_imap_server_folder_autofill_preserves_choices_and_handles_ambiguity(self):
        source = (ROOT / "src/mui/EmailServersConfigPage.c").read_text()
        start = source.index("static int FindAutomaticIMAPSpecialFolder(")
        end = source.index("/// DECLARE(GUIToIMAP)", start)
        code = source[start:end]
        harness = r'''
#include <assert.h>
#include <stddef.h>
#include <stdarg.h>
#include <string.h>
#include <strings.h>
typedef int BOOL;
enum IMAPMailboxKind { IMAP_MAILBOX_TRASH, IMAP_MAILBOX_JUNK, IMAP_MAILBOX_ARCHIVE };
typedef struct Object { int value, disabled; } Object;
#define FALSE 0
#define TRUE 1
#define FT_TRASH 1
#define FT_SPAM 2
#define SIZE_PATHFILE 128
#define SIZE_NAME 64
#define MUIA_FolderRequestPopup_FolderID 1
#define MUIA_Disabled 2
#define MUIM_NList_GetEntry 3
#define MUIV_NList_GetEntry_Active 0
#define MSG_OkayReq 4
#define MSG_CO_IMAP_FOLDER_AUTOFILL_MISSING 5
#define MUIF_NONE 0
#define stricmp strcasecmp
#define tr(x) (x)
#define _app(x) NULL
#define _win(x) NULL
#define obj NULL
#define GETDATA struct Data *data = current
#define DECLARE(name) static int name(void)
#define METHOD(name) 6
struct MailServerNode { int useCount, imapUseServerFolders, imapTrashFolderID, imapJunkFolderID, imapArchiveFolderID; };
struct Folder { int ID, group, imapIconType; char imapAccountKey[32], imapMailbox[32], imapDelimiter; };
struct FolderNode { struct FolderNode *next; struct Folder *folder; };
struct Data { Object *LV_IMAP, *CH_IMAPSERVERFOLDERS, *PO_IMAPTRASH, *PO_IMAPJUNK, *PO_IMAPARCHIVE; };
static struct Data *current;
static struct MailServerNode *selected;
static struct { struct FolderNode *folders; } globals, *G = &globals;
static int warnings, pending, refreshes;
#define ForEachFolderNode(list, node) for((node) = (list); (node); (node) = (node)->next)
#define LockFolderListShared(list) ((void)(list))
#define UnlockFolderList(list) ((void)(list))
#define isGroupFolder(f) ((f)->group)
#define GetMUICheck(o) ((o)->value)
#define nnset(o, attr, val) ((void)(attr), (o)->value = (val))
#define set(o, attr, val) ((void)(attr), (o)->disabled = (val))
static void DoMethod(Object *o, int method, ...) {
  va_list ap; (void)o;
  va_start(ap, method);
  if(method == MUIM_NList_GetEntry) {
    struct MailServerNode **server;
    (void)va_arg(ap, int);
    server = va_arg(ap, struct MailServerNode **);
    *server = selected;
  } else refreshes++;
  va_end(ap);
}
static const char *GetIMAPServerFolderPreview(struct Data *d, const struct MailServerNode *s,
                                              int id, enum IMAPMailboxKind kind) {
  (void)d; (void)s;
  return pending && !id && kind == IMAP_MAILBOX_TRASH ? "Trash" : NULL;
}
static void BuildIMAPFolderNames(const struct MailServerNode *s, const char *mailbox,
                                 char *key, size_t keySize, char *name, size_t nameSize) {
  (void)s; (void)mailbox; (void)keySize; (void)nameSize;
  strcpy(key, "account"); name[0] = 0;
}
static void MUI_Request(void *a, void *b, int c, void *d, int e, int f) {
  (void)a; (void)b; (void)c; (void)d; (void)e; (void)f; warnings++;
}
'''
        main = r'''
int main(void) {
  Object list = {0}, check = {1, 0}, trash = {0}, junk = {0}, archive = {0};
  struct Data data = {&list, &check, &trash, &junk, &archive};
  struct MailServerNode server = {0};
  struct Folder a = {1, 0, FT_TRASH, "account", "Trash", '/'};
  struct Folder b = {2, 0, FT_SPAM, "account", "Junk", '/'};
  struct Folder c = {3, 0, 0, "account", "INBOX/Archive", '/'};
  struct Folder d = {4, 0, FT_TRASH, "other", "Trash", '/'};
  struct FolderNode nd = {NULL, &d}, nc = {&nd, &c}, nb = {&nc, &b}, na = {&nb, &a};
  current = &data; selected = &server; G->folders = &na;
  IMAPServerFoldersChanged();
  assert(server.imapUseServerFolders && server.imapTrashFolderID == 1 &&
         server.imapJunkFolderID == 2 && server.imapArchiveFolderID == 3 && !warnings);
  check.value = 0; IMAPServerFoldersChanged();
  assert(!server.imapUseServerFolders && trash.disabled && junk.disabled && archive.disabled);
  assert(server.imapTrashFolderID == 1 && server.imapJunkFolderID == 2 && server.imapArchiveFolderID == 3);
  server.imapTrashFolderID = 0; strcpy(d.imapAccountKey, "account");
  check.value = 1; IMAPServerFoldersChanged();
  assert(!server.imapTrashFolderID && server.imapJunkFolderID == 2 && warnings == 1);
  pending = 1; IMAPServerFoldersChanged();
  assert(!server.imapTrashFolderID && warnings == 1 && refreshes == 4);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "imap-folder-autofill.c"
            executable = pathlib.Path(tmp) / "imap-folder-autofill"
            path.write_text(harness + code + main)
            subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                            str(path), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True)

    def test_imap_folder_selection_is_account_scoped(self):
        source = (ROOT / "src/mui/EmailServersConfigPage.c").read_text()
        start = source.index("\nDECLARE(IMAPFolderChanged) //") + 1
        end = source.index("\n///", start)
        implementation = source[start:end]
        harness = r'''
#include <assert.h>
#include <stdarg.h>
#include <string.h>
typedef int BOOL;
typedef struct Object { int value; } Object;
#define FALSE 0
#define TRUE 1
#define SIZE_PATHFILE 128
#define SIZE_NAME 64
#define MUIA_FolderRequestPopup_FolderID 1
#define MUIM_NList_GetEntry 2
#define MUIV_NList_GetEntry_Active 0
#define MSG_CO_IMAP_FOLDER_WRONG_ACCOUNT 1
#define tr(x) (x)
#define GETDATA struct Data *data = current
#define DECLARE(name) static int name(struct Message *msg)
#define obj NULL
#define METHOD(name) 3
struct MailServerNode { int useCount, imapTrashFolderID, imapJunkFolderID, imapArchiveFolderID, imapUseServerFolders; };
struct Folder { int group; char imapMailbox[32], imapAccountKey[32]; };
struct Data { Object *LV_IMAP, *PO_IMAPTRASH, *PO_IMAPJUNK, *PO_IMAPARCHIVE; };
struct Message { int role; };
static struct Data *current;
static struct MailServerNode *selected;
static struct Folder folder;
static struct { void *folders; } globals, *G = &globals;
static int errors;
#define isGroupFolder(f) ((f)->group)
#define xget(o, attr) ((void)(attr), (o)->value)
#define nnset(o, attr, val) ((void)(attr), (o)->value = (val))
static void DoMethod(Object *o, int method, ...) {
  va_list ap; (void)o;
  va_start(ap, method);
  if(method == MUIM_NList_GetEntry) {
    struct MailServerNode **server;
    (void)va_arg(ap, int);
    server = va_arg(ap, struct MailServerNode **);
    *server = selected;
  }
  va_end(ap);
}
static struct Folder *FindFolderByID(void *list, int id) {
  (void)list; return id == 12 ? &folder : NULL;
}
static void BuildIMAPFolderNames(struct MailServerNode *server, const char *mailbox,
                                 char *key, size_t keySize, char *name, size_t nameSize) {
  (void)server; (void)mailbox; (void)keySize; (void)nameSize;
  strcpy(key, "account"); name[0] = 0;
}
static void ER_NewError(int message) { assert(message == 1); errors++; }
'''
        main = r'''
int main(void) {
  Object list = {0}, trash = {12}, junk = {12}, archive = {12};
  struct Data data = {&list, &trash, &junk, &archive};
  struct MailServerNode server = {0};
  struct Message msg = {0};
  current = &data; selected = &server;
  server.imapUseServerFolders = TRUE;
  strcpy(folder.imapMailbox, "Trash"); strcpy(folder.imapAccountKey, "account");
  IMAPFolderChanged(&msg); assert(server.imapTrashFolderID == 12 && !errors);
  msg.role = 1; IMAPFolderChanged(&msg); assert(server.imapJunkFolderID == 12);
  msg.role = 2; IMAPFolderChanged(&msg); assert(server.imapArchiveFolderID == 12);
  strcpy(folder.imapAccountKey, "other");
  archive.value = 12; IMAPFolderChanged(&msg);
  assert(errors == 1 && server.imapArchiveFolderID == 12 && archive.value == 12);
  archive.value = 0; IMAPFolderChanged(&msg);
  assert(errors == 2 && archive.value == 12);
  server.useCount = 1; msg.role = 0; IMAPFolderChanged(&msg);
  assert(server.imapTrashFolderID == 12);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "imap-folder-selection.c"
            executable = pathlib.Path(tmp) / "imap-folder-selection"
            path.write_text(harness + implementation + main)
            subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                            str(path), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True)

    def test_signature_list_uses_full_width_add_remove_and_drag_sort(self):
        source = (ROOT / "src/mui/SignatureConfigPage.c").read_text()
        signature_list = (ROOT / "src/mui/SignatureList.c").read_text()
        controls = source[source.index("Child, NListviewObject,"):
                          source.index("Child, NBalanceObject,")]
        self.assertIn("MUIA_NList_DragSortable, TRUE", signature_list)
        self.assertIn("SortNListToExecList(data->LV_SIGNATURE, &CE->signatureList)", source)
        self.assertNotIn("BT_SIGUP", source)
        self.assertNotIn("BT_SIGDOWN", source)
        self.assertIn('Child, BT_SIGADD = MakeButton(MUIX_B "+" MUIX_N)', controls)
        self.assertIn('Child, BT_SIGDEL = MakeButton(MUIX_B "-" MUIX_N)', controls)
        self.assertNotIn("MUIA_Weight, 1", controls)
        self.assertNotIn("HSpace(0)", controls)

    def test_identity_list_uses_full_width_add_remove_and_drag_sort(self):
        source = (ROOT / "src/mui/IdentitiesConfigPage.c").read_text()
        identity_list = (ROOT / "src/mui/IdentityList.c").read_text()
        controls = source[source.index("Child, NListviewObject,"):
                          source.index("Child, NBalanceObject,")]
        self.assertIn("MUIA_NList_DragSortable, TRUE", identity_list)
        self.assertIn("SortNListToExecList(data->LV_IDENTITY, &CE->userIdentityList)", source)
        self.assertNotIn("BT_IDENTITYUP", source)
        self.assertNotIn("BT_IDENTITYDOWN", source)
        self.assertIn('Child, BT_IADD = MakeButton(MUIX_B "+" MUIX_N)', controls)
        self.assertIn('Child, BT_IDEL = MakeButton(MUIX_B "-" MUIX_N)', controls)
        self.assertNotIn("MUIA_Weight, 1", controls)
        self.assertNotIn("HSpace(0)", controls)

    def test_account_lists_use_drag_sort_instead_of_reorder_buttons(self):
        source = (ROOT / "src/mui/EmailServersConfigPage.c").read_text()
        account_list = (ROOT / "src/mui/AccountList.c").read_text()
        self.assertIn("MUIA_NList_DragSortable, TRUE", account_list)
        for protocol, config_list in (("POP3", "pop3"), ("IMAP", "imap"), ("SMTP", "smtp")):
            self.assertIn("LV_%s = AccountListObject" % protocol, source)
            self.assertIn("SortNListToExecList(data->LV_%s, &CE->%sServerList)" % (protocol, config_list), source)
        for name in ("BT_POPUP", "BT_POPDOWN", "BT_SMTPUP", "BT_SMTPDOWN"):
            self.assertNotIn(name, source)

    def test_server_certificate_warnings_align_with_settings(self):
        source = (ROOT / "src/mui/EmailServersConfigPage.c").read_text()
        for protocol in ("POP3", "IMAP", "SMTP"):
            self.assertRegex(
                source,
                r"Child, HSpace\(1\),\s*Child, GR_%s_SSLCERTWARNINGS = VGroup," % protocol,
            )

    def test_imap_options_heading_precedes_polling(self):
        source = (ROOT / "src/mui/EmailServersConfigPage.c").read_text()
        imap = source[source.index("// IMAP account settings"):
                      source.index("// Receive MailServer List (POP3)")]
        self.assertRegex(
            imap,
            r"Child, HSpace\(1\),\s*Child, HBarT\(tr\(MSG_CO_IDENTITY_COMPOSE_OPTIONS\)\), End,"
            r"\s*Child, HSpace\(1\),\s*Child, HGroup,\s*Child, CH_IMAPINTERVAL",
        )
        self.assertLess(imap.index("BT_IMAPTEST ="), imap.index("HBarT(tr(MSG_CO_IDENTITY_COMPOSE_OPTIONS))"))

    def test_imap_server_folders_heading_follows_idle(self):
        source = (ROOT / "src/mui/EmailServersConfigPage.c").read_text()
        imap = source[source.index("// IMAP account settings"):
                      source.index("// Receive MailServer List (POP3)")]
        self.assertRegex(
            imap,
            r"MakeCheckGroup\(&CH_IMAPIDLE, tr\(MSG_CO_IMAP_IDLE\)\),[\s\S]*?"
            r"Child, HSpace\(1\),\s*Child, HBarT\(tr\(MSG_CO_IMAP_SERVER_FOLDERS\)\), End,\s*"
            r"Child, HSpace\(1\),\s*Child, MakeCheckGroup\(&CH_IMAPSERVERFOLDERS, tr\(MSG_CO_IMAP_USE_SERVER_FOLDERS\)\)",
        )

    def test_imap_server_folder_labels_align_with_fields(self):
        source = (ROOT / "src/mui/EmailServersConfigPage.c").read_text()
        start = source.index("Child, MakeCheckGroup(&CH_IMAPSERVERFOLDERS")
        end = source.index("Child, GR_IMAP_SSLCERTWARNINGS", start)
        section = source[start:end]
        self.assertRegex(
            section,
            r"MakeCheckGroup\(&CH_IMAPSERVERFOLDERS, tr\(MSG_CO_IMAP_USE_SERVER_FOLDERS\)\),\s*"
            r"Child, Label2\(tr\(MSG_MA_TRASH\)\),\s*Child, PO_IMAPTRASH = FolderRequestPopupObject,"
            r"\s*MUIA_FolderRequestPopup_ShowAccount, TRUE,\s*End,\s*"
            r"Child, Label2\(tr\(MSG_MA_SPAM\)\),\s*Child, PO_IMAPJUNK = FolderRequestPopupObject,"
            r"\s*MUIA_FolderRequestPopup_ShowAccount, TRUE,\s*End,\s*"
            r"Child, Label2\(tr\(MSG_MA_ARCHIVE\)\),\s*Child, PO_IMAPARCHIVE = FolderRequestPopupObject,"
            r"\s*MUIA_FolderRequestPopup_ShowAccount, TRUE,\s*End,\s*Child, HSpace\(1\),",
        )

    def test_incoming_account_change_is_in_options_below_signature(self):
        source = (ROOT / "src/mui/IdentitiesConfigPage.c").read_text()
        start = source.index("Child, Label2(tr(MSG_CO_ACCOUNT_TYPE))")
        end = source.index("Child, HVSpace,\n              Child, HVSpace", start)
        incoming = source[start:end]
        self.assertNotIn("MSG_CO_INCOMING_ACCOUNT", source)
        self.assertIn("Child, HBarT(tr(MSG_CO_IDENTITY_COMPOSE_OPTIONS)), End", incoming)
        self.assertLess(incoming.index("CY_IDENTITY_SIGNATURE"), incoming.index("MSG_CO_IDENTITY_COMPOSE_OPTIONS"))
        self.assertLess(incoming.index("MSG_CO_IDENTITY_COMPOSE_OPTIONS"), incoming.index("BT_CHANGE_INCOMING"))
        self.assertRegex(
            incoming,
            r"Child, HGroup,\s*MUIA_Group_Spacing, 0,\s*"
            r"Child, HSpace\(0\),\s*Child, BT_CHANGE_INCOMING = MakeButton.*?,\s*"
            r"Child, HSpace\(0\),\s*End",
        )

    def test_connection_and_offline_buttons_are_below_fields_on_all_protocols(self):
        source = (ROOT / "src/mui/EmailServersConfigPage.c").read_text()
        imap = source[source.index("// IMAP account settings"):
                      source.index("// Receive MailServer List (POP3)")]
        self.assertNotIn("BT_IMAPSYNC", source)
        self.assertNotIn("MakeButton(tr(MSG_CO_IMAP_SYNC_NOW))", imap)
        protocols = (
            (imap, "ST_IMAPPASS = MakePassString", "BT_IMAPTEST = MakeButton", "BT_IMAP_APPLY = MakeButton"),
            (source[source.index("// Receive MailServer List (POP3)"):
                    source.index("// Send MailServer List (SMTP)")],
             "ST_PASSWD = MakePassString", "BT_POPTEST = MakeButton", "BT_POP3_APPLY = MakeButton"),
            (source[source.index("// Send MailServer List (SMTP)"):
                    source.index("TAG_MORE, inittags(msg)")],
             "ST_SMTPAUTHPASS = MakePassString", "BT_SMTPTEST = MakeButton", "BT_SMTP_APPLY = MakeButton"),
        )
        for protocol, password, test_button, offline_button in protocols:
            with self.subTest(protocol=test_button):
                self.assertLess(protocol.index(password), protocol.index(test_button))
                self.assertLess(protocol.index(test_button), protocol.index(offline_button))
                self.assertIn("Child, GR_", protocol[protocol.index(test_button):protocol.index(offline_button) + len(offline_button)])

    def test_smtp_server_list_is_outside_settings_scrollgroup(self):
        source = (ROOT / "src/mui/EmailServersConfigPage.c").read_text()
        smtp = source[source.index("// Send MailServer List (SMTP)"):
                      source.index("TAG_MORE, inittags(msg)")]
        list_pos = smtp.index("LV_SMTP = AccountListObject")
        divider_pos = smtp.index("Child, NBalanceObject")
        scroll_pos = smtp.index("Child, ScrollgroupObject")
        settings_pos = smtp.index("GR_SMTP_VIRTROOT = VGroupV")
        self.assertLess(list_pos, divider_pos)
        self.assertLess(divider_pos, scroll_pos)
        self.assertLess(scroll_pos, settings_pos)
        self.assertRegex(smtp[divider_pos:scroll_pos],
                         r"Child, VGroup,\s*MUIA_HorizWeight, 70,")
        self.assertIn("Child, ST_SMTPDESC", smtp[settings_pos:])
        self.assertRegex(
            smtp,
            r"Child, ST_SMTPAUTHPASS = MakePassString[\s\S]*?"
            r"Child, HSpace\(1\),\s*Child, HGroup,\s*"
            r"Child, HSpace\(0\),\s*Child, BT_SMTPTEST = MakeButton.*?,\s*"
            r"Child, GR_SMTP_SETUP = HGroup,\s*MUIA_ShowMe, FALSE,",
        )

    def test_incoming_server_info_is_outside_settings_scrollgroup(self):
        source = (ROOT / "src/mui/EmailServersConfigPage.c").read_text()
        tabs = (("IMAP", "// IMAP account settings", "// Receive MailServer List (POP3)"),
                ("POP3", "// Receive MailServer List (POP3)", "// Send MailServer List (SMTP)"))
        for name, start, end in tabs:
            tab = source[source.index(start):source.index(end)]
            self.assertEqual(tab.count("Child, ScrollgroupObject"), 1)
            self.assertLess(tab.index(f"TX_{name}_SECURITY"), tab.index("Child, ScrollgroupObject"))
            self.assertLess(tab.index("Child, NBalanceObject"), tab.index("Child, ScrollgroupObject"))

    def test_server_tab_object_constructors_have_balanced_ends(self):
        source = (ROOT / "src/mui/EmailServersConfigPage.c").read_text()
        contents = source[source.index("RG_SERVER_TABS = RegisterGroup(serverTabs)"):
                          source.index("TAG_MORE, inittags(msg)")]
        contents = re.sub(r"/\*.*?\*/|//[^\n]*|\"(?:\\.|[^\"\\])*\"",
                          "", contents, flags=re.S)
        tokens = re.findall(
            r"\b(?:\w+Object|RegisterGroup|ColGroup|HGroup|VGroup|VGroupV|HBarT|End)\b",
            contents,
        )
        depth = 0
        for token in tokens:
            depth += -1 if token == "End" else 1
            self.assertGreaterEqual(depth, 0, "Extra End in server tab constructor")
        self.assertEqual(depth, 0, "Unclosed server tab constructor")

    def test_pop3_and_smtp_empty_and_selected_forms(self):
        source = (ROOT / "src/mui/EmailServersConfigPage.c").read_text()
        pop = source[source.index("\nDECLARE(POP3ToGUI)\n") + 1:source.index("/// DECLARE(GUIToPOP3)")]
        smtp = source[source.index("\nDECLARE(SMTPToGUI)\n") + 1:source.index("/// DECLARE(GUIToSMTP)")]
        fields = sorted(set(re.findall(r"data->(\w+)", pop + smtp)))
        declarations = "\n".join("  Object *%s;" % field for field in fields)
        bindings = "\n".join("  data.%s = &objects[%d];" % (field, i) for i, field in enumerate(fields))
        harness = r'''
#include <assert.h>
#include <stdarg.h>
#include <stdint.h>
#include <string.h>
typedef long LONG;
typedef unsigned long ULONG;
typedef struct Object { intptr_t value[8]; } Object;
struct MailServerNode {
  int port, flags, useCount, downloadInterval, largeMailSizeLimit, preselection, notifyByRequester;
  int notifyBySound, notifyByCommand, mailStoreFolderID;
  char description[64], hostname[64], username[64], password[64], notifySound[64], notifyCommand[64];
};
struct Data {
'''
        harness += declarations + r'''
};
static struct Data *current;
static struct MailServerNode *selected;
static struct { void *sslCtx; } globals, *G = &globals;
enum { MUIA_Disabled, MUIA_Selected, MUIA_String_Contents, MUIA_String_Integer,
       MUIA_Numeric_Value, MUIA_Cycle_Active, MUIA_Text_Contents, MUIA_FolderRequestPopup_FolderID,
       MUIA_NoNotify = 100 };
enum { MUIM_NList_GetEntry, ShowSSLCertWarnings, RefreshIncomingSetup, RefreshSetupSMTP };
#define MUIV_NList_GetEntry_Active 0
#define DOWNLOAD_INTERVAL_DEFAULT 10
#define FALSE 0
#define TRUE 1
#define GETDATA struct Data *data = current
#define DECLARE(name) static int name(void)
#define METHOD(name) name
#define obj NULL
#define ENTER() ((void)0)
#define RETURN(x) ((void)(x))
#define isServerActive(s) ((s)->flags & 1)
#define hasServerSSL(s) (((s)->flags & 2) != 0)
#define hasServerTLS(s) (((s)->flags & 4) != 0)
#define hasServerAuth(s) (((s)->flags & 8) != 0)
#define hasServer8bit(s) 0
#define hasServerAPOP(s) 0
#define hasServerDownloadOnStartup(s) 0
#define hasServerDownloadPeriodically(s) (((s)->flags & 16) != 0)
#define hasServerDownloadLargeMails(s) (((s)->flags & 32) != 0)
#define hasServerApplyRemoteFilters(s) 0
#define hasServerPurge(s) 0
#define MSF2SMTPSecMethod(s) (hasServerSSL(s) ? 2 : hasServerTLS(s) ? 1 : 0)
#define MSF2SMTPAuthMethod(s) 0
#define CE NULL
#define RefreshServerInfo(...) ((void)0)
#define set(o, attr, val) ((o)->value[(attr)] = (intptr_t)(val))
#define nnset(o, attr, val) set(o, attr, val)
#define xset(o, a, b, c, d, e, f) (set(o, c, d), set(o, e, f))
static void DoMethod(void *target, int method, ...) {
  va_list args;
  (void)target;
  va_start(args, method);
  if(method == MUIM_NList_GetEntry) {
    (void)va_arg(args, int);
    *va_arg(args, struct MailServerNode **) = selected;
  }
  va_end(args);
}
'''
        main = r'''
int main(void) {
  struct Data data;
  Object objects[OBJECT_COUNT] = {{{0}}};
  struct MailServerNode server = {0};
  current = &data;
BINDINGS
  POP3ToGUI(); SMTPToGUI();
  assert(data.ST_POPHOST->value[MUIA_Disabled] && data.ST_SMTPHOST->value[MUIA_Disabled]);
  assert(data.CY_POPSECURE->value[MUIA_Disabled] && data.CY_SMTPSECURE->value[MUIA_Disabled]);
  assert(data.NM_INTERVAL->value[MUIA_Disabled] && data.ST_SMTPAUTHUSER->value[MUIA_Disabled]);
  assert(data.ST_POPPORT->value[MUIA_String_Integer] == 110);
  assert(data.ST_SMTPPORT->value[MUIA_String_Integer] == 25);
  assert(!strcmp((char *)data.LB_POPPORT->value[MUIA_Text_Contents], "110"));
  assert(!strcmp((char *)data.LB_SMTPPORT->value[MUIA_Text_Contents], "25"));
  server.port = 1234; server.flags = 2; selected = &server;
  globals.sslCtx = &server;
  POP3ToGUI(); SMTPToGUI();
  assert(!data.ST_POPHOST->value[MUIA_Disabled] && !data.ST_SMTPHOST->value[MUIA_Disabled]);
  assert(!data.CY_POPSECURE->value[MUIA_Disabled] && !data.CY_SMTPSECURE->value[MUIA_Disabled]);
  assert(data.NM_INTERVAL->value[MUIA_Disabled] && data.ST_SMTPAUTHUSER->value[MUIA_Disabled]);
  assert(data.ST_POPPORT->value[MUIA_String_Integer] == 1234);
  assert(data.ST_SMTPPORT->value[MUIA_String_Integer] == 1234);
  assert(!strcmp((char *)data.LB_POPPORT->value[MUIA_Text_Contents], "995"));
  assert(!strcmp((char *)data.LB_SMTPPORT->value[MUIA_Text_Contents], "465"));
  server.flags |= 8 | 16 | 32;
  server.notifyBySound = 1; server.notifyByCommand = 1;
  POP3ToGUI(); SMTPToGUI();
  assert(!data.NM_INTERVAL->value[MUIA_Disabled] && !data.ST_WARNSIZE->value[MUIA_Disabled]);
  assert(!data.PO_POP3_NOTIFY_SOUND->value[MUIA_Disabled] && !data.PO_POP3_NOTIFY_CMD->value[MUIA_Disabled]);
  assert(!data.ST_SMTPAUTHUSER->value[MUIA_Disabled] && !data.ST_SMTPAUTHPASS->value[MUIA_Disabled]);
  server.useCount = 1;
  POP3ToGUI(); SMTPToGUI();
  assert(data.ST_POPHOST->value[MUIA_Disabled] && data.ST_SMTPHOST->value[MUIA_Disabled]);
  assert(data.BT_POPTEST->value[MUIA_Disabled] && data.BT_SMTPTEST->value[MUIA_Disabled]);
  assert(data.ST_POPDESC->value[MUIA_Disabled] && data.CH_INTERVAL->value[MUIA_Disabled]);
  assert(data.NM_INTERVAL->value[MUIA_Disabled] && data.PO_POP3_NOTIFY_SOUND->value[MUIA_Disabled]);
  assert(data.ST_SMTPDESC->value[MUIA_Disabled] && data.CH_SMTP8BIT->value[MUIA_Disabled]);
  assert(data.BT_SMTP_APPLY->value[MUIA_Disabled]);
  server.useCount = 0;
  POP3ToGUI(); SMTPToGUI();
  assert(!data.ST_POPHOST->value[MUIA_Disabled] && !data.ST_SMTPHOST->value[MUIA_Disabled]);
  assert(!data.ST_POPDESC->value[MUIA_Disabled] && !data.ST_SMTPDESC->value[MUIA_Disabled]);
  selected = NULL; POP3ToGUI(); SMTPToGUI();
  assert(data.ST_POPHOST->value[MUIA_Disabled] && data.ST_SMTPHOST->value[MUIA_Disabled]);
  assert(data.NM_INTERVAL->value[MUIA_Disabled] && data.ST_SMTPAUTHUSER->value[MUIA_Disabled]);
  assert(data.ST_POPPORT->value[MUIA_String_Integer] == 110 && data.ST_SMTPPORT->value[MUIA_String_Integer] == 25);
  return 0;
}
'''.replace("OBJECT_COUNT", str(len(fields))).replace("BINDINGS", bindings)
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "empty-servers.c"
            executable = pathlib.Path(tmp) / "empty-servers"
            path.write_text(harness + pop + smtp + main)
            subprocess.run(
                ["cc", "-std=gnu89", "-Wall", "-Wextra", "-Werror",
                 str(path), "-o", str(executable)],
                check=True,
            )
            subprocess.run([str(executable)], check=True)

    def test_unassigned_smtp_survives_reload(self):
        source = (ROOT / "src/Config.c").read_text()
        start = source.index('else if(stricmp(q, "MailServerID") == 0)')
        end = source.index('else if(stricmp(q, "IncomingType") == 0)', start)
        implementation = source[start:end].replace("else if", "if", 1)
        harness = r'''
#include <assert.h>
#include <stdlib.h>
#include <strings.h>
#define stricmp strcasecmp
struct Server { int id; };
struct Config { struct Server smtpServerList; };
struct UserIdentity { struct Server *smtpServer; };
static struct Server *FindMailServer(struct Server *server, int id) {
  return server->id == id ? server : NULL;
}
static void readValue(struct Config *co, struct UserIdentity *uin, const char *q, const char *value) {
'''
        main = r'''
}
int main(void) {
  struct Config config = {{42}};
  struct UserIdentity identity = {&config.smtpServerList};
  readValue(&config, &identity, "MailServerID", "00000000");
  assert(identity.smtpServer == NULL);
  readValue(&config, &identity, "MailServerID", "0000002a");
  assert(identity.smtpServer == &config.smtpServerList);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "smtp-config.c"
            executable = pathlib.Path(tmp) / "smtp-config"
            path.write_text(harness + implementation + main)
            subprocess.run(
                ["cc", "-std=gnu89", "-Wall", "-Wextra", "-Werror",
                 str(path), "-o", str(executable)],
                check=True,
            )
            subprocess.run([str(executable)], check=True)

    def test_missing_incoming_server_does_not_select_another_server(self):
        source = (ROOT / "src/mui/IdentitiesConfigPage.c").read_text()
        start = source.index("static struct MailServerNode *FindIncomingServer(")
        end = source.index("static BOOL IncomingAssignmentLocked(", start)
        implementation = source[start:end]
        harness = r'''
#include <assert.h>
#include <stddef.h>
struct MailServerNode { struct MailServerNode *next; int id; };
struct MinList { struct MailServerNode *first; };
#define IterateList(list, type, var) for((var) = (list)->first; (var); (var) = (var)->next)
#define W(...) ((void)0)
#define DBF_GUI 0
'''
        main = r'''
int main(void) {
  struct MailServerNode second = {NULL, 22}, first = {&second, 11};
  struct MinList servers = {&first};
  assert(FindIncomingServer(&servers, 22) == &second);
  assert(FindIncomingServer(&servers, 0) == NULL);
  assert(FindIncomingServer(&servers, 33) == NULL);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "find-incoming.c"
            executable = pathlib.Path(tmp) / "find-incoming"
            path.write_text(harness + implementation + main)
            subprocess.run(
                ["cc", "-std=gnu89", "-Wall", "-Wextra", "-Werror",
                 str(path), "-o", str(executable)],
                check=True,
            )
            subprocess.run([str(executable)], check=True)

    def test_column_visibility_layout_round_trip(self):
        source = (ROOT / "src/YAM_UT.c").read_text()
        start = source.index('  if(asprintf(&buf, "MAINFOLDERTREEHORIZ=')
        save = source[start:source.index("\n    setstring(", start)]
        start = source.index("        if(G->InStartupPhase)")
        load = source[start:source.index("\n        if(args.vars.dummy", start)]
        start = source.index("  if(reloadColumns)")
        reimport = source[start:source.index("\n  for(i = 0;", start)]
        self.assertLess(source.index("FreeDosObject(DOS_RDARGS, rdsource);", source.index(load)),
                        start)
        template = source[source.index("#define LAYOUT_TEMPLATE"):
                          source.index("union LayoutArgs")]
        self.assertIn('"FOLDERCOLS/K/N,"', template)
        self.assertIn('"MESSAGECOLS/K/N,"', template)
        harness = r'''
#define _GNU_SOURCE
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef int BOOL;
#define FALSE 0
#define TRUE 1
struct Config { int FolderCols, MessageCols; };
static struct Config config, *C = &config;
struct GUI { void *LT_FOLDERS, *PG_MAILLIST; };
struct Main { struct GUI GUI; };
static struct Main mainWindow;
struct Global {
  int Weights[12], quickSearchViewOptions, InStartupPhase;
  char preselectionListLayout[32];
  struct Main *MA;
  void *App;
};
static struct Global global, *G = &global;
#define MUIM_MainFolderListtree_MakeFormat 1
#define MUIM_MainMailListGroup_MakeFormat 2
#define MUIM_Application_Load 3
#define MUIV_Application_Load_ENV 0
static int refreshes, imports, folderWidth, mailWidth;
static void method(void *obj, int id) {
  (void)obj;
  if(id == MUIM_Application_Load) {
    imports++;
    folderWidth = 75;
    mailWidth = 230;
  } else {
    refreshes++;
    if(id == MUIM_MainFolderListtree_MakeFormat) folderWidth = -1;
    if(id == MUIM_MainMailListGroup_MakeFormat) mailWidth = -1;
  }
}
#define DoMethod(obj, id, ...) method(obj, id)
static char *save(void) {
  char *buf = NULL;
''' + save + r'''
  }
  return buf;
}
static void load(int *folders, int *messages) {
  BOOL reloadColumns = FALSE;
  struct {
    struct { int *folderCols, *messageCols; } vars;
  } args;
  args.vars.folderCols = folders;
  args.vars.messageCols = messages;
''' + load + r'''
''' + reimport + r'''
}
int main(void) {
  char *layout, *folderKey, *messageKey;
  int folders, messages;
  G->MA = &mainWindow;
  C->FolderCols = 31; C->MessageCols = 57;
  layout = save();
  assert(layout != NULL);
  folderKey = strstr(layout, "FOLDERCOLS=");
  messageKey = strstr(layout, "MESSAGECOLS=");
  assert(folderKey != NULL && messageKey != NULL);
  folders = atoi(folderKey + strlen("FOLDERCOLS="));
  messages = atoi(messageKey + strlen("MESSAGECOLS="));
  C->FolderCols = 3; C->MessageCols = 1;
  G->InStartupPhase = 1;
  method(G->App, MUIM_Application_Load);
  load(NULL, NULL);
  assert(C->FolderCols == 3 && C->MessageCols == 1 && imports == 1);
  assert(folderWidth == 75 && mailWidth == 230);
  load(&folders, &messages);
  assert(C->FolderCols == 31 && C->MessageCols == 57);
  assert(refreshes == 2 && imports == 2);
  assert(folderWidth == 75 && mailWidth == 230);
  load(&folders, &messages);
  assert(refreshes == 2 && imports == 2);
  G->InStartupPhase = 0;
  C->FolderCols = 7; C->MessageCols = 15;
  load(&folders, &messages);
  assert(C->FolderCols == 7 && C->MessageCols == 15 && refreshes == 2 && imports == 2);
  G->InStartupPhase = 1;
  folders = 0;
  load(&folders, NULL);
  assert(C->FolderCols == 0 && C->MessageCols == 15);
  assert(refreshes == 3 && imports == 3 && folderWidth == 75 && mailWidth == 230);
  free(layout);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "column-layout.c"
            executable = pathlib.Path(tmp) / "column-layout"
            path.write_text(harness)
            subprocess.run(
                ["cc", "-std=gnu89", "-Wall", "-Wextra", "-Werror",
                 str(path), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True)

    def test_identity_bulk_updates_work_before_window_setup(self):
        source = (ROOT / "src/mui/IdentitiesConfigPage.c").read_text()
        identity = source[source.index("\nDECLARE(IdentityToGUI)\n"):
                          source.index("\nDECLARE(UnlockIncoming)\n")]
        start = identity.index("  DoMethod(", identity.index("incomingLocked ="))
        updates = identity[start:identity.index("\n  set(data->CH_IDENTITY_UPLOADDRAFTMAIL", start)]
        fields = sorted(set(re.findall(r"data->(\w+)", updates)))
        harness = r'''
#include <assert.h>
#include <stdarg.h>
#include <stddef.h>
#define TRUE 1
#define FALSE 0
#define MUIM_MultiSet 1
#define MUIA_Disabled 2
struct UserIdentityNode { int usePGP; };
static int page, calls;
static int DoMethod(void *obj, int method, int attr, int disabled, ...) {
  va_list ap;
  void *gadget;
  assert(obj == &page);
  assert(method == MUIM_MultiSet && attr == MUIA_Disabled);
  va_start(ap, disabled);
  while((gadget = va_arg(ap, void *)) != NULL)
    *(int *)gadget = disabled;
  va_end(ap);
  calls++;
  return 0;
}
'''
        harness += "struct Data { " + "".join(
            f"int *{field}; " for field in fields) + "};\n"
        harness += ("static void update(void *obj, struct Data *data, "
                    "struct UserIdentityNode *uin) {\n" + updates + "\n}\n")
        harness += "int main(void) {\nstruct Data data;\n"
        harness += "".join(f"int {field} = -1; data.{field} = &{field};\n"
                           for field in fields)
        harness += "struct UserIdentityNode identity = { TRUE };\n"
        harness += "update(&page, &data, NULL);\n"
        harness += "".join(f"assert({field} == TRUE);\n" for field in fields)
        harness += "update(&page, &data, &identity);\n"
        harness += "".join(f"assert({field} == FALSE);\n" for field in fields)
        harness += ("identity.usePGP = FALSE;\nupdate(&page, &data, &identity);\n"
                    "assert(PO_IDENTITY_PGPID == TRUE);\n"
                    "assert(CH_IDENTITY_UPLOADSENTMAIL == FALSE);\n"
                    "assert(calls == 6);\nreturn 0;\n}\n")
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "identity-initialization.c"
            executable = pathlib.Path(tmp) / "identity-initialization"
            path.write_text(harness)
            subprocess.run(
                ["cc", "-std=gnu89", "-Wall", "-Wextra", "-Werror",
                 str(path), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True)

    def test_identity_previews_wait_for_window_setup(self):
        source = (ROOT / "src/mui/IdentitiesConfigPage.c").read_text()
        identity = source[source.index("\nDECLARE(IdentityToGUI)\n"):
                          source.index("\nDECLARE(UnlockIncoming)\n")]
        start = identity.index("      if(muiRenderInfo(obj) != NULL)")
        block = identity[start:identity.index("\n      }", start) + len("\n      }")]
        harness = r'''
#include <assert.h>
#include <stddef.h>
#define MUIM_ConfigWindow_GetIMAPPreviewMailbox 1
#define IMAP_MAILBOX_DRAFTS 2
#define IMAP_MAILBOX_SENT 3
static int ready, calls;
#define muiRenderInfo(obj) (ready ? (obj) : NULL)
static void *window(void *obj) { assert(ready); return obj; }
#define _win(obj) window(obj)
static const char *DoMethod(void *obj, int method, void *uin, int kind) {
  assert(obj != NULL && uin != NULL);
  assert(method == MUIM_ConfigWindow_GetIMAPPreviewMailbox);
  calls++;
  return kind == IMAP_MAILBOX_DRAFTS ? "Drafts" : "Sent";
}
static void update(void *obj, void *uin) {
  const char *draftPreview = NULL, *sentPreview = NULL;
'''
        harness += block + r'''
  assert(ready ? draftPreview != NULL && sentPreview != NULL :
                 draftPreview == NULL && sentPreview == NULL);
}
int main(void) {
  update(&ready, &calls);
  assert(calls == 0);
  ready = 1;
  update(&ready, &calls);
  assert(calls == 2);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "identity-preview-setup.c"
            executable = pathlib.Path(tmp) / "identity-preview-setup"
            path.write_text(harness)
            subprocess.run(
                ["cc", "-std=gnu89", "-Wall", "-Wextra", "-Werror",
                 str(path), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True)

    def test_blank_unknown_identity_displays_imap_by_default(self):
        source = (ROOT / "src/mui/IdentitiesConfigPage.c").read_text()
        start = source.index("static int GetDisplayedIncomingType(")
        end = source.index("static struct MailServerNode *FindIncomingServer(", start)
        implementation = source[start:end]
        identity_to_gui = source[
            source.index("\nDECLARE(IdentityToGUI)\n"):
            source.index("\nDECLARE(UnlockIncoming)\n")
        ]
        self.assertIn("int incomingType = GetDisplayedIncomingType(uin);", identity_to_gui)
        self.assertIn("incomingType == MST_IMAP ? 0 : 1", identity_to_gui)
        harness = r'''
#include <assert.h>
enum { MST_UNKNOWN, MST_POP3, MST_IMAP };
struct UserIdentityNode { int incomingType, incomingServerID; char address[64]; };
'''
        main = r'''
int main(void) {
  struct UserIdentityNode identity = {MST_UNKNOWN, 0, ""};
  assert(GetDisplayedIncomingType(&identity) == MST_IMAP);
  strcpy(identity.address, "legacy@example.com");
  assert(GetDisplayedIncomingType(&identity) == MST_UNKNOWN);
  identity.incomingType = MST_POP3;
  assert(GetDisplayedIncomingType(&identity) == MST_POP3);
  identity.incomingType = MST_IMAP;
  assert(GetDisplayedIncomingType(&identity) == MST_IMAP);
  return 0;
}
'''
        harness += "#include <string.h>\n" + implementation + main
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "identity-default.c"
            executable = pathlib.Path(tmp) / "identity-default"
            path.write_text(harness)
            subprocess.run(
                ["cc", "-std=gnu89", "-Wall", "-Wextra", "-Werror",
                 str(path), "-o", str(executable)],
                check=True,
            )
            subprocess.run([str(executable)], check=True)

    def test_incoming_association_persists_independent_of_key_order(self):
        source = (ROOT / "src/Config.c").read_text()
        lines = source.splitlines()
        start = source.index('else if(stricmp(q, "IncomingType") == 0)')
        end = source.index('else if(stricmp(q, "SignatureID") == 0)', start)
        reads = source[start:end].replace("else if", "if", 1)
        writes = [line.strip() for line in lines if 'fprintf(fh, "ID%02d.IncomingType' in line
                  or 'fprintf(fh, "ID%02d.IncomingServerID' in line]
        self.assertEqual(len(writes), 2)
        harness = r'''
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#define TRUE 1
#define stricmp strcasecmp
struct UserIdentityNode { int incomingType, incomingServerID; };
static void readValue(struct UserIdentityNode *uin, const char *q, const char *value) {
'''
        harness += reads + "\n}\n"
        harness += r'''
int main(void) {
  struct UserIdentityNode identity = {0, 0}, *uin = &identity;
  FILE *fh = tmpfile();
  int i = 0;
  char result[256];
  size_t size;
  assert(fh && identity.incomingType == 0 && identity.incomingServerID == 0);
  readValue(uin, "IncomingServerID", "000012ab");
  readValue(uin, "IncomingType", "3");
  assert(identity.incomingType == 3 && identity.incomingServerID == 0x12ab);
'''
        harness += "\n".join(writes) + "\n"
        harness += r'''
  rewind(fh);
  size = fread(result, 1, sizeof(result) - 1, fh);
  assert(size > 0);
  result[size] = '\0';
  assert(strstr(result, "IncomingType") && strstr(result, "IncomingServerID"));
  fclose(fh);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "identity-config.c"
            executable = pathlib.Path(tmp) / "identity-config"
            path.write_text(harness)
            subprocess.run(
                ["cc", "-std=gnu89", "-Wall", "-Wextra", "-Werror",
                 str(path), "-o", str(executable)],
                check=True,
            )
            subprocess.run([str(executable)], check=True)

    def test_placeholder_server_description_is_replaced(self):
        source = (ROOT / "src/Config.c").read_text()
        start = source.index("static BOOL SetDefaultServerDescription(")
        end = source.index("/// ValidateConfig", start)
        harness = r'''
#include <assert.h>
#include <stdio.h>
#include <string.h>
typedef int BOOL;
#define FALSE 0
#define TRUE 1
#define ENTER()
#define RETURN(x)
struct MailServerNode { char description[64], username[16], hostname[32]; };
static void copy(char *d, const char *s, size_t n) { snprintf(d, n, "%s", s); }
#define strlcpy copy
'''
        main = r'''
int main(void) {
  struct MailServerNode full = {"@", "user", "mail.example"};
  struct MailServerNode smtp = {"@", "", "smtp.example"};
  struct MailServerNode blank = {"@", "", ""};
  struct MailServerNode named = {"Work", "user", "mail.example"};
  assert(SetDefaultServerDescription(&full) && !strcmp(full.description, "user@mail.example"));
  assert(SetDefaultServerDescription(&smtp) && !strcmp(smtp.description, "smtp.example"));
  assert(SetDefaultServerDescription(&blank) && !blank.description[0]);
  assert(!SetDefaultServerDescription(&named) && !strcmp(named.description, "Work"));
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "server-description.c"
            executable = pathlib.Path(tmp) / "server-description"
            path.write_text(harness + source[start:end] + main)
            subprocess.run(["cc", "-std=gnu89", "-Wall", "-Wextra", "-Werror",
                            str(path), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True)

    def test_legacy_pop3_identity_migration(self):
        source = (ROOT / "src/Config.c").read_text()
        start = source.index("static void MigrateLegacyIncomingServers(")
        end = source.index("/// LoadConfig", start)
        code = source[start:end]
        self.assertIn("MigrateLegacyIncomingServers(co);", source)
        harness = r'''
#include <assert.h>
#include <stdlib.h>
#include <string.h>
typedef int BOOL;
#define FALSE 0
#define TRUE 1
#define MST_UNKNOWN 0
#define MST_POP3 2
#define MST_IMAP 3
struct MailServerNode { struct MailServerNode *next; int id; char hostname[32]; int active; };
#define isServerActive(v) ((v)->active)
struct UserIdentityNode { struct UserIdentityNode *next; int incomingType, incomingServerID; };
struct MinList { void *first; };
struct Config { struct MinList pop3ServerList, imapServerList, userIdentityList; };
#define IterateList(list, type, var) for((var) = (list)->first; (var); (var) = (var)->next)
static struct MailServerNode *GetMailServer(const struct MinList *list, unsigned int index) {
  struct MailServerNode *server = list->first;
  while(server && index--) server = server->next;
  return server;
}
'''
        main = r'''
int main(void) {
  struct MailServerNode pop = {NULL, 0x1234, "mail.example", TRUE};
  struct MailServerNode off = {&pop, 0x5678, "other", FALSE};
  struct UserIdentityNode b = {NULL, MST_POP3, 0}, a = {&b, 0, 0};
  struct Config co = {{&off}, {NULL}, {&a}};
  /* several POP3 servers: the first active one is used, "Not assigned" is kept */
  MigrateLegacyIncomingServers(&co);
  assert(a.incomingType == MST_POP3 && a.incomingServerID == 0x1234);
  assert(b.incomingType == MST_POP3 && !b.incomingServerID);
  a.incomingType = a.incomingServerID = 0;
  pop.active = FALSE;
  MigrateLegacyIncomingServers(&co);
  assert(a.incomingServerID == 0x5678);
  a.incomingType = a.incomingServerID = 0;
  co.imapServerList.first = &off;
  MigrateLegacyIncomingServers(&co);
  assert(!a.incomingType);
  co.imapServerList.first = NULL; co.pop3ServerList.first = &pop; pop.hostname[0] = '\0';
  MigrateLegacyIncomingServers(&co);
  assert(!a.incomingType);
  strcpy(pop.hostname, "mail.example"); pop.id = 0;
  MigrateLegacyIncomingServers(&co);
  assert(pop.id != 0 && a.incomingServerID == pop.id && a.incomingType == MST_POP3);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "legacy-pop3.c"
            executable = pathlib.Path(tmp) / "legacy-pop3"
            path.write_text(harness + code + main)
            subprocess.run(["cc", "-std=gnu89", "-Wall", "-Wextra", "-Werror",
                            "-Wdeclaration-after-statement", str(path), "-o", str(executable)],
                           check=True)
            subprocess.run([str(executable)], check=True)

    def test_removing_incoming_server_clears_only_matching_associations(self):
        source = (ROOT / "src/mui/EmailServersConfigPage.c").read_text()
        start = source.index("static void ClearIncomingServerAssociations(")
        end = source.index("static BOOL IsServerIdentity(", start)
        implementation = source[start:end]
        harness = r'''
#include <assert.h>
struct MailServerNode { int id, type; };
struct UserIdentityNode { struct UserIdentityNode *next; int incomingType, incomingServerID; };
struct Config { struct UserIdentityNode *userIdentityList; };
#define IterateList(list, type, var) for((var) = *(list); (var); (var) = (var)->next)
'''
        main = r'''
int main(void) {
  struct UserIdentityNode third = {0, 2, 0}, second = {&third, 3, 42}, first = {&second, 2, 42};
  struct Config config = {&first};
  struct MailServerNode server = {42, 2};
  ClearIncomingServerAssociations(&config, &server);
  assert(first.incomingServerID == 0 && second.incomingServerID == 42);
  server.id = 0;
  ClearIncomingServerAssociations(&config, &server);
  assert(third.incomingServerID == 0 && second.incomingServerID == 42);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "unlink.c"
            executable = pathlib.Path(tmp) / "unlink"
            path.write_text(harness + implementation + main)
            subprocess.run(
                ["cc", "-std=gnu89", "-Wall", "-Wextra", "-Werror",
                 str(path), "-o", str(executable)],
                check=True,
            )
            subprocess.run([str(executable)], check=True)

    def test_server_chooser_includes_unassigned_and_create(self):
        source = (ROOT / "src/mui/MailServerChooser.c").read_text()
        start = source.index("\nDECLARE(UpdateMailServers)\n") + 1
        end = source.index("\n///", start)
        implementation = source[start:end]
        harness = r'''
#include <assert.h>
#include <stdlib.h>
#include <string.h>
typedef struct MailServerNode { struct MailServerNode *next; char description[32]; } Node;
struct MinList { Node *first; };
typedef struct Object { char **entries; int active; } Object;
struct Data { struct MinList *serverList; Node *curServer; char **serverArray; unsigned long createIndex; };
static struct Data *current;
static Object widget;
#define obj (&widget)
#define GETDATA struct Data *data = current
#define DECLARE(name) static int name(void)
#define ENTER() ((void)0)
#define RETURN(x) ((void)(x))
#define E(...) abort()
#define DBF_GUI 0
#define MSG_CO_SERVER_UNASSIGNED "Not assigned"
#define MSG_CO_CREATE_SERVER "Create new server..."
#define MSG_NewEntry "New entry"
#define tr(x) (x)
#define MUIA_Cycle_Entries 1
#define MUIA_Cycle_Active 2
#define IterateList(list, type, var) for((var) = (list)->first; (var); (var) = (var)->next)
#define nnset(o, attr, value) mock_set((o), (attr), (unsigned long)(value))
static void mock_set(Object *o, int attr, unsigned long value) {
  if(attr == MUIA_Cycle_Entries) o->entries = (char **)value;
  else o->active = (int)value;
}
static void FreeStrArray(char **entries) {
  int i;
  if(entries) { for(i = 0; entries[i]; i++) free(entries[i]); free(entries); }
}
'''
        main = r'''
int main(void) {
  Node second = {NULL, "Second"}, first = {&second, "First"}, blank = {NULL, "@"};
  struct MinList servers = {NULL};
  struct Data data = { &servers, NULL, NULL, 0 };
  current = &data;
  UpdateMailServers();
  assert(data.createIndex == 1 && widget.active == 0);
  assert(!strcmp(widget.entries[0], "Not assigned"));
  assert(!strcmp(widget.entries[1], "Create new server...") && !widget.entries[2]);
  servers.first = &first; data.curServer = &second;
  UpdateMailServers();
  assert(data.createIndex == 3 && widget.active == 2);
  assert(!strcmp(widget.entries[1], "First") && !strcmp(widget.entries[2], "Second"));
  assert(!strcmp(widget.entries[3], "Create new server...") && !widget.entries[4]);
  second.next = &blank;
  strcpy(first.description, "Renamed");
  UpdateMailServers();
  assert(data.curServer == &second && data.createIndex == 4 && widget.active == 2);
  assert(!strcmp(widget.entries[1], "Renamed") && !strcmp(widget.entries[3], "New entry"));
  first.next = NULL; UpdateMailServers();
  assert(data.curServer == NULL && data.createIndex == 2 && widget.active == 0);
  servers.first = &blank; UpdateMailServers();
  assert(!strcmp(widget.entries[1], "New entry"));
  FreeStrArray(data.serverArray);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "chooser.c"
            executable = pathlib.Path(tmp) / "chooser"
            path.write_text(harness + implementation + main)
            subprocess.run(
                ["cc", "-std=gnu89", "-Wall", "-Wextra", "-Werror",
                 str(path), "-o", str(executable)],
                check=True,
            )
            subprocess.run([str(executable)], check=True)

    def test_returning_from_shared_servers_refreshes_both_choosers(self):
        source = (ROOT / "src/mui/IdentitiesConfigPage.c").read_text()
        servers = (ROOT / "src/mui/EmailServersConfigPage.c").read_text()
        self.assertIn("MUIA_ConfigPage_ConfigUpdate, cp_Identities", servers)
        update = source[source.index("OVERLOAD(MUIM_ConfigPage_ConfigUpdate)\n{"):
                        source.index("static struct MailServerNode *FindIncomingServer")]
        self.assertIn("DoMethod(data->CY_IDENTITY_MAILSERVER, MUIM_MailServerChooser_UpdateMailServers)", update)
        self.assertIn("DoMethod(obj, METHOD(IdentityToGUI))", update)
        identity = source[source.index("\nDECLARE(IdentityToGUI)\n"):
                          source.index("/// DECLARE(IncomingTypeChanged)")]
        self.assertIn("set(data->CY_INCOMING_SERVER, MUIA_MailServerChooser_MailServerList, incomingList)", identity)
        self.assertIn("nnset(data->CY_INCOMING_SERVER, MUIA_MailServerChooser_MailServer, incoming)", identity)
        self.assertIn("nnset(data->CY_IDENTITY_MAILSERVER, MUIA_MailServerChooser_MailServer, uin->smtpServer)", identity)

    def test_signature_chooser_create_entry_is_opt_in(self):
        source = (ROOT / "src/mui/SignatureChooser.c").read_text()
        start = source.index("\nDECLARE(UpdateSignatures)\n") + 1
        end = source.index("\n///", start)
        implementation = source[start:end]
        harness = r'''
#include <assert.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
typedef intptr_t IPTR;
typedef int BOOL;
typedef struct SignatureNode {
  struct SignatureNode *next;
  int id, active;
  char description[32];
} SignatureNode;
struct MinList { SignatureNode *first; };
typedef struct Object { char **entries; int active; } Object;
struct Data {
  struct MinList *signatureList;
  struct SignatureNode *curSignature;
  char **signatureArray;
  BOOL createEntry;
  unsigned long createIndex;
};
static struct Data *current;
static Object widget;
#define obj (&widget)
#define GETDATA struct Data *data = current
#define DECLARE(name) static int name(void)
#define ENTER() ((void)0)
#define RETURN(x) ((void)(x))
#define TRUE 1
#define MSG_CO_IDENTITY_NOSIGNATURE "No Signature"
#define MSG_CO_CREATE_SIGNATURE "Create new signature..."
#define tr(x) (x)
#define MUIA_Cycle_Entries 1
#define MUIA_Cycle_Active 2
#define IterateList(list, type, var) for((var) = (list)->first; (var); (var) = (var)->next)
#define nnset(o, attr, value) mock_set((o), (attr), (intptr_t)(value))
static void mock_set(Object *o, int attr, intptr_t value) {
  if(attr == MUIA_Cycle_Entries) o->entries = (char **)value;
  else o->active = (int)value;
}
static void FreeStrArray(char **entries) {
  int i;
  if(entries) { for(i = 0; entries[i]; i++) free(entries[i]); free(entries); }
}
'''
        main = r'''
int main(void) {
  SignatureNode inactive = {NULL, 3, 0, "Inactive"};
  SignatureNode second = {&inactive, 2, 1, "Second"};
  SignatureNode first = {&second, 1, 1, "First"};
  struct MinList signatures = {&first};
  struct Data data = {&signatures, &second, NULL, 1, 0};
  current = &data;
  UpdateSignatures();
  assert(data.createIndex == 3 && widget.active == 2);
  assert(!strcmp(widget.entries[0], "No Signature"));
  assert(!strcmp(widget.entries[1], "First") && !strcmp(widget.entries[2], "Second"));
  assert(!strcmp(widget.entries[3], "Create new signature...") && !widget.entries[4]);
  FreeStrArray(data.signatureArray);
  data.signatureArray = NULL;
  data.createEntry = 0;
  UpdateSignatures();
  assert(data.createIndex == 0 && widget.active == 2);
  assert(!strcmp(widget.entries[2], "Second") && !widget.entries[3]);
  FreeStrArray(data.signatureArray);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "signature-chooser.c"
            executable = pathlib.Path(tmp) / "signature-chooser"
            path.write_text(harness + implementation + main)
            subprocess.run(
                ["cc", "-std=gnu89", "-Wall", "-Wextra", "-Werror",
                 str(path), "-o", str(executable)],
                check=True,
            )
            subprocess.run([str(executable)], check=True)

    def test_identity_signature_creation_opens_editor(self):
        identity = (ROOT / "src/mui/IdentitiesConfigPage.c").read_text()
        chooser = (ROOT / "src/mui/SignatureChooser.c").read_text()
        config_window = (ROOT / "src/mui/ConfigWindow.c").read_text()
        signature_page = (ROOT / "src/mui/SignatureConfigPage.c").read_text()

        self.assertIn("MUIA_SignatureChooser_CreateEntry, TRUE", identity)
        self.assertIn("MUIA_SignatureChooser_CreateIndex", identity)
        self.assertIn("MUIM_ConfigWindow_CreateSignature", identity)
        self.assertIn("case ATTR(CreateIndex)", chooser)
        self.assertIn("MUIM_SignatureConfigPage_AddSignatureEntry", config_window)
        self.assertIn("RETURN((IPTR)sn)", signature_page)
        add = signature_page[signature_page.index("\nDECLARE(AddSignatureEntry)\n"):
                             signature_page.index("\nDECLARE(DeleteSignatureEntry)\n")]
        self.assertNotIn("strlcpy(sn->description, tr(MSG_NewEntry)", add)
        self.assertIn("MUIA_NList_Active, MUIV_List_Active_Bottom", add)
        self.assertIn("MUIA_Window_ActiveObject, data->ST_SIG_DESC", add)

    def test_programmatic_page_change_updates_preferences_selection(self):
        source = (ROOT / "src/mui/ConfigWindow.c").read_text()
        start = source.index("\nDECLARE(ChangePage)") + 1
        end = source.index("\n///", start)
        implementation = source[start:end]
        harness = r'''
#include <assert.h>
typedef struct Object { int active; int saved; int loaded; } Object;
enum { cp_Identities, cp_Signature, cp_Max };
enum { MUIM_ConfigPage_GUIToConfig, MUIM_ConfigPage_ConfigToGUI };
enum { MUIA_Group_ActivePage, MUIA_NList_Active };
struct Data {
  Object *LV_PAGE, *GR_PAGE, *PG_PAGES[cp_Max];
  int visiblePage, visitedPages[cp_Max];
};
struct Message { int page; };
static struct Data *current;
#define GETDATA struct Data *data = current
#define DECLARE(name) static int name(struct Message *msg)
#define ENTER() ((void)0)
#define RETURN(x) ((void)(x))
#define TRUE 1
#define set(o, attr, value) ((void)(attr), (o)->active = (value))
#define nnset(o, attr, value) set(o, attr, value)
static void DoMethod(Object *page, int method) {
  if(method == MUIM_ConfigPage_GUIToConfig) page->saved++;
  else page->loaded++;
}
'''
        main = r'''
int main(void) {
  Object list = {0}, group = {0}, identity = {0}, signature = {0};
  struct Data data = {&list, &group, {&identity, &signature}, cp_Identities, {0}};
  struct Message msg = {cp_Signature};
  current = &data;
  ChangePage(&msg);
  assert(list.active == cp_Signature && group.active == cp_Signature);
  assert(data.visiblePage == cp_Signature && data.visitedPages[cp_Signature]);
  assert(identity.saved == 1 && signature.loaded == 1);
  msg.page = cp_Max;
  ChangePage(&msg);
  assert(list.active == cp_Signature && group.active == cp_Signature);
  assert(identity.saved == 1 && signature.loaded == 1);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "config-page.c"
            executable = pathlib.Path(tmp) / "config-page"
            path.write_text(harness + implementation + main)
            subprocess.run(
                ["cc", "-std=gnu89", "-Wall", "-Wextra", "-Werror",
                 str(path), "-o", str(executable)],
                check=True,
            )
            subprocess.run([str(executable)], check=True)

    def test_identity_server_selection_and_creation(self):
        source = (ROOT / "src/mui/IdentitiesConfigPage.c").read_text()
        start = source.index("static void EnsureIncomingServerID(")
        end = source.index("/// DECLARE(SignatureChanged)", start)
        implementation = source[start:end]
        harness = r'''
#include <assert.h>
#include <stdarg.h>
#include <stdlib.h>
typedef unsigned long ULONG;
enum { MST_UNKNOWN, MST_SMTP, MST_POP3, MST_IMAP };
enum { MUIA_Cycle_Active, MUIA_Group_ActivePage, MUIA_MailServerChooser_CreateIndex, MUIA_ConfigWindow_ServerPage };
enum { MUIM_NList_GetEntry, MUIM_EmailServersConfigPage_CreateServer, MUIM_EmailServersConfigPage_BeginIdentitySetup, MUIM_ConfigWindow_ChangePage, IdentityToGUI };
enum { cp_Servers, MSG_CO_SERVER_CREATE_FAILED, MUIA_ConfigPage_ConfigUpdate };
enum { MUIV_NList_GetEntry_Active };
typedef struct Object { ULONG active, createIndex; } Object;
struct MailServerNode { struct MailServerNode *next; int id; };
struct MinList { struct MailServerNode *first; };
struct UserIdentityNode { int incomingType, incomingServerID; struct MailServerNode *smtpServer; };
struct Config { struct MinList pop3ServerList, imapServerList, smtpServerList; } config, *CE = &config;
struct Data { Object *CY_INCOMING_TYPE, *CY_INCOMING_SERVER, *CY_IDENTITY_MAILSERVER, *LV_IDENTITY, *PG_SERVERS, *RG_SECTIONS; };
static struct Data *current;
static struct UserIdentityNode *identity;
static struct MailServerNode *created;
static int createdType, refreshes, setupStarts;
static Object *window, *serverPage;
#define GETDATA struct Data *data = current
#define DECLARE(name) static int name(void)
#define METHOD(name) name
#define obj NULL
#define _win(obj) window
#define tr(x) (x)
#define ER_NewError(x) assert(0)
#define GetMUICycle(o) ((o)->active)
#define set(o, a, v) ((void)(o), (void)(a), (void)(v))
static ULONG xget(Object *o, int attr) {
  if(attr == MUIA_ConfigWindow_ServerPage) return (ULONG)serverPage;
  return attr == MUIA_MailServerChooser_CreateIndex ? o->createIndex : o->active;
}
static struct MailServerNode *GetMailServer(struct MinList *list, ULONG index) {
  struct MailServerNode *server = list->first;
  while(server && index--) server = server->next;
  return server;
}
static int IsUniqueMailServerID(const struct MinList *list, int id) {
  struct MailServerNode *server = list->first;
  while(server) { if(server->id == id) return 0; server = server->next; }
  return 1;
}
static int DoMethod(Object *target, int method, ...) {
  va_list args;
  (void)target;
  va_start(args, method);
  if(method == MUIM_NList_GetEntry) {
    (void)va_arg(args, int);
    *va_arg(args, struct UserIdentityNode **) = identity;
  } else if(method == MUIM_EmailServersConfigPage_CreateServer) {
    createdType = va_arg(args, int);
    *va_arg(args, struct MailServerNode **) = created;
  } else if(method == MUIM_EmailServersConfigPage_BeginIdentitySetup) {
    assert(target == serverPage && va_arg(args, struct UserIdentityNode *) == identity);
    assert(identity->incomingType == createdType && identity->incomingServerID == created->id);
    setupStarts++;
  } else if(method == MUIM_ConfigWindow_ChangePage) {
    assert(target == window && va_arg(args, int) == cp_Servers);
    window->active = 1;
  } else if(method == IdentityToGUI)
    refreshes++;
  va_end(args);
  return 1;
}
'''
        main = r'''
int main(void) {
  Object type = {1, 0}, incoming = {0, 3}, smtp = {0, 2}, list = {0}, editor = {0}, sections = {0};
  struct Data data = { &type, &incoming, &smtp, &list, &editor, &sections };
  struct MailServerNode pop2 = {NULL, 22}, pop1 = {&pop2, 11}, imap = {NULL, 33}, out = {NULL, 44}, newServer = {NULL, 0};
  struct UserIdentityNode uin = { MST_UNKNOWN, 0, &out };
  current = &data; identity = &uin; window = &sections; serverPage = &editor;
  CE->pop3ServerList.first = &pop1; CE->imapServerList.first = &imap; CE->smtpServerList.first = &out;
  incoming.active = 2; IncomingServerChanged();
  assert(uin.incomingType == MST_POP3 && uin.incomingServerID == 22);
  type.active = 0; IncomingTypeChanged();
  assert(uin.incomingType == MST_IMAP && uin.incomingServerID == 0);
  incoming.active = 1; IncomingServerChanged();
  assert(uin.incomingServerID == 33);
  incoming.active = 3; created = NULL; IncomingServerChanged();
  assert(uin.incomingServerID == 33 && createdType == MST_IMAP);
  imap.next = &newServer; created = &newServer; IncomingServerChanged();
  assert(uin.incomingServerID != 0 && uin.incomingType == MST_IMAP && sections.active == 1 && setupStarts == 1);
  smtp.active = 0; SMTPServerChanged(); assert(uin.smtpServer == NULL);
  smtp.active = 1; SMTPServerChanged(); assert(uin.smtpServer == &out);
  smtp.active = 2; created = &newServer; SMTPServerChanged();
  assert(uin.smtpServer == &newServer && createdType == MST_SMTP && refreshes > 0);
  return 0;
}
'''
        # SMTP selection refreshes the chooser separately from the form.
        harness = harness.replace(
            "MUIM_ConfigWindow_ChangePage, IdentityToGUI };",
            "MUIM_ConfigWindow_ChangePage, IdentityToGUI, MUIM_MailServerChooser_UpdateMailServers };",
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "identity-servers.c"
            executable = pathlib.Path(tmp) / "identity-servers"
            path.write_text(harness + implementation + main)
            subprocess.run(
                ["cc", "-std=gnu89", "-Wall", "-Wextra", "-Werror",
                 str(path), "-o", str(executable)],
                check=True,
            )
            subprocess.run([str(executable)], check=True, timeout=5)

    def test_first_steps_page_is_not_registered(self):
        window = (ROOT / "src/mui/ConfigWindow.c").read_text()
        page_list = (ROOT / "src/mui/ConfigPageList.c").read_text()
        makefile = (ROOT / "src/Makefile").read_text()

        self.assertNotIn("FirstStepsConfigPageObject", window)
        self.assertNotIn("cp_FirstSteps", window)
        self.assertNotIn("cp_FirstSteps", page_list)
        self.assertNotIn("FirstStepsConfigPage.o", makefile)
        self.assertFalse((ROOT / "src/mui/FirstStepsConfigPage.c").exists())
        self.assertIn("data->visitedPages[cp_Identities] = TRUE", window)

    def test_servers_have_a_separate_page(self):
        window = (ROOT / "src/mui/ConfigWindow.c").read_text()
        identities = (ROOT / "src/mui/IdentitiesConfigPage.c").read_text()
        config = (ROOT / "src/Config.c").read_text()

        pages = (ROOT / "src/mui/ConfigPageList.c").read_text()
        self.assertIn("PG_PAGES[cp_Servers]      = EmailServersConfigPageObject", window)
        self.assertNotIn("EmailServersConfigPageObject", identities)
        self.assertIn('MakeImageObject("config_network",', pages)
        self.assertIn("visited[cp_Servers] == TRUE", config)
        self.assertIn("page == cp_Servers || page == cp_AllPages", config)

    def test_identity_setup_request_focuses_description(self):
        config = (ROOT / "src/Config.c").read_text()
        window = (ROOT / "src/mui/ConfigWindow.c").read_text()
        page = (ROOT / "src/mui/IdentitiesConfigPage.c").read_text()
        setup = config[config.index("tr(MSG_CO_ADD_IDENTITY)"):config.index("tr(MSG_CO_InvalidConf)")]
        self.assertLess(setup.index("MUIM_YAMApplication_OpenConfigWindow"),
                        setup.index("MUIM_ConfigWindow_FocusIdentityDescription"))
        focus = window[window.index("\nDECLARE(FocusIdentityDescription)\n"):
                       window.index("\nDECLARE(CreateSignature)\n")]
        self.assertIn("METHOD(ChangePage), cp_Identities", focus)
        self.assertIn("data->PG_PAGES[cp_Identities], MUIM_IdentitiesConfigPage_FocusDescription", focus)
        focus = page[page.index("\nDECLARE(FocusDescription)\n"):page.index("\nDECLARE(AddIdentityEntry)\n")]
        self.assertLess(focus.index("MUIA_Group_ActivePage, 0"),
                        focus.index("MUIA_Window_ActiveObject, data->ST_IDENTITY_DESCRIPTION"))
        self.assertIn("uin->incomingType == MST_UNKNOWN && uin->incomingServerID == 0", focus)
        self.assertIn("uin->incomingType = MST_IMAP", focus)
        self.assertIn("incomingTypes[0] = tr(MSG_CO_IMAP)", page)
        add = page[page.index("\nDECLARE(AddIdentityEntry)\n"):
                   page.index("\nDECLARE(DeleteIdentityEntry)\n")]
        self.assertLess(add.index("MUIV_List_Active_Bottom"),
                        add.index("METHOD(IdentityToGUI)"))
        self.assertNotIn("strlcpy(uin->description, tr(MSG_NewEntry)", add)
        self.assertLess(add.index("METHOD(IdentityToGUI)"),
                        add.index("METHOD(FocusDescription)"))

    def test_identity_cannot_be_deleted_while_its_imap_server_is_in_use(self):
        page = (ROOT / "src/mui/IdentitiesConfigPage.c").read_text()
        delete = page[page.index("\nDECLARE(DeleteIdentityEntry)\n") + 1:
                      page.index("\n///\n", page.index("\nDECLARE(DeleteIdentityEntry)\n"))]
        guard = delete.index("server != NULL && server->useCount > 0")
        self.assertIn("FindIncomingServer(&CE->imapServerList, uin->incomingServerID)", delete)
        self.assertLess(guard, delete.index("DoMethod(data->LV_IDENTITY, MUIM_NList_Remove"))
        self.assertLess(guard, delete.index("FreeSysObject(ASOT_NODE, uin)"))

    def test_config_refresh_keeps_active_imap_mailbox_result_alive(self):
        source = (ROOT / "src/mui/EmailServersConfigPage.c").read_text()
        clear = source[source.index("static void ClearIMAPSetupPreviews("):
                       source.index("static BOOL IMAPSetupPreviewMatches(")]
        self.assertIn("data->activeIMAPPreview->server->useCount == 0", clear)

    def test_guided_imap_previews_survive_page_refresh_until_config_is_replaced(self):
        servers = (ROOT / "src/mui/EmailServersConfigPage.c").read_text()
        window = (ROOT / "src/mui/ConfigWindow.c").read_text()
        refresh = servers[servers.index("OVERLOAD(MUIM_ConfigPage_ConfigToGUI)"):]
        refresh = refresh[:refresh.index("\n///", 1)]
        self.assertNotIn("ClearIMAPSetupPreviews", refresh)

        discard = "MUIM_EmailServersConfigPage_DiscardIMAPPreviews"
        for method, replacement in (("OpenConfig", "LoadConfig(CE, cname)"),
                                    ("ResetToDefault", "SetDefaultConfig(CE"),
                                    ("LastSaved", "LoadConfig(CE, G->CO_PrefsFile)"),
                                    ("Restore", "ClearConfig(CE)")):
            body = window[window.index(f"\nDECLARE({method})"):]
            body = body[:body.index("\n///", 1)]
            self.assertLess(body.index(discard), body.index(replacement), method)

    def test_save_with_missing_identity_keeps_edits_when_setup_is_requested(self):
        config = (ROOT / "src/Config.c").read_text()
        window = (ROOT / "src/mui/ConfigWindow.c").read_text()
        validity = config[config.index("BOOL IsValidConfigWithSetup("):
                          config.index("/// DetectPGP")]
        close = window[window.index("\nDECLARE(Close) // ULONG how") + 1:]
        close = close[:close.index("\n///", 1)]
        harness = r'''
#include <assert.h>
#include <stddef.h>
#include <string.h>
typedef int BOOL;
enum { FALSE, TRUE };
enum { MUIV_ConfigWindow_Close_Cancel, MUIV_ConfigWindow_Close_Use, MUIV_ConfigWindow_Close_Save };
enum { MUIM_ConfigPage_GUIToConfig, MUIM_YAMApplication_OpenConfigWindow,
       MUIM_ConfigWindow_FocusIdentityDescription, MUIM_Application_PushMethod,
       MUIM_YAMApplication_CloseConfigWindow, MUIA_Window_Open,
       MUIM_EmailServersConfigPage_CommitIMAPPreviews,
       MUIM_EmailServersConfigPage_DiscardIMAPPreviews };
enum { cp_Servers = 0 };
enum { MSG_YesNoReq, MSG_CO_ADD_IDENTITY, MSG_OkayReq, MSG_CO_InvalidConf,
       MSG_FO_LAYOUT_FAILED, MSG_CO_CONFIGWARNING_TITLE, MSG_CO_CONFIGWARNING_BT,
       MSG_CO_CONFIGWARNING, MSG_CO_CONFIG_IS_LOCKED };
#define MUIF_NONE 0
#define ENTER() ((void)0)
#define RETURN(x) ((void)(x))
#define D(...) ((void)0)
#define tr(x) (x)
#define GETDATA struct Data *data = &data_storage
#define DECLARE(name) static int Close(struct Message *msg)
#define obj NULL
#define _app(o) NULL
struct UserIdentityNode { char address[16], realname[16]; };
struct MailServerNode { char hostname[16]; };
struct List { void *first; };
struct Config { struct List userIdentityList, pop3ServerList, imapServerList, smtpServerList; };
struct MainApp { struct { void *WI; } GUI; };
struct Globals { int Terminating; void *configSemaphore, *App, *ConfigWinObject; struct MainApp *MA; const char *CO_PrefsFile; } globals, *G = &globals;
struct Data { void *PG_PAGES[2]; int visiblePage; BOOL visitedPages[2]; } data_storage;
struct Message { int how; };
static struct Config original, edited, *C = &original, *CE = &edited;
static int answer, requests, focus, closed, released, saved, validated, offers;
static struct UserIdentityNode *GetUserIdentity(const struct List *l, int n, int active) {
  (void)n; (void)active; return l->first;
}
static struct MailServerNode *GetMailServer(const struct List *l, int n) { (void)n; return l->first; }
static int xget(void *o, int attr) { (void)o; (void)attr; return TRUE; }
static int MUI_Request(void *a, void *b, int c, ...) {
  (void)a; (void)b; (void)c; requests++; return answer;
}
static int DoMethod(void *o, int method, ...) {
  (void)o;
  if(method == MUIM_ConfigWindow_FocusIdentityDescription) focus++;
  if(method == MUIM_Application_PushMethod) closed++;
  if(method == MUIM_EmailServersConfigPage_CommitIMAPPreviews) return TRUE;
  return 0;
}
static int IMAPSettingsInUse(void) { return FALSE; }
static int OtherServerSettingsInUse(void) { return FALSE; }
static int AttemptSemaphore(void *s) { (void)s; return TRUE; }
static void ReleaseSemaphore(void *s) { (void)s; released++; }
static int CompareConfigs(struct Config *a, struct Config *b) { (void)a; (void)b; return FALSE; }
static void OfferIMAPFolderReconnection(void *o) { (void)o; offers++; }
static int PrepareLocalFoldersForConfigChange(BOOL *v) { (void)v; return TRUE; }
static int CheckConfigDiffs(BOOL *v) { (void)v; return FALSE; }
static void StopAllIMAPIdleSupervisors(void) {}
static void ValidateConfig(struct Config *c, BOOL u, BOOL s, BOOL check) {
  (void)c; (void)u; (void)s; assert(!check); validated++;
}
static void US_ApplyInitialIdentityName(void) {}
static void ResolveConfigFolders(struct Config *c) { (void)c; }
static void SaveConfig(struct Config *c, const char *p, BOOL s) { (void)c; (void)p; (void)s; saved++; }
static void DiscoverNewIMAPAccounts(struct Config *c) { (void)c; }
static int FO_HideUnconfiguredLocalFolders(void) { return TRUE; }
static void FreeConfig(struct Config *c) { (void)c; }
static void ER_NewError(int e) { (void)e; assert(0); }
'''
        main = r'''
int main(void) {
  struct MainApp app = {{NULL}};
  struct UserIdentityNode identity = {"", ""};
  struct MailServerNode incoming = {"imap"}, outgoing = {"smtp"};
  struct Message msg = {MUIV_ConfigWindow_Close_Save};
  G->MA = &app; G->ConfigWinObject = &app;
  edited.userIdentityList.first = &identity;
  edited.imapServerList.first = &incoming;
  edited.smtpServerList.first = &outgoing;
  answer = TRUE;
  Close(&msg);
  assert(requests == 1 && focus == 1 && released == 1);
  assert(!closed && !saved && !validated && !offers && C == &original && CE == &edited);
  answer = FALSE;
  Close(&msg);
  assert(requests == 2 && focus == 1 && closed == 1 && saved == 1 && validated == 1 && offers == 1);
  assert(C == &edited && CE == NULL && released == 2);

  C = &original; CE = &edited; answer = TRUE; msg.how = MUIV_ConfigWindow_Close_Use;
  Close(&msg);
  assert(requests == 3 && focus == 2 && closed == 1 && saved == 1 && validated == 1);
  assert(C == &original && CE == &edited && released == 3);

  strcpy(identity.address, "a@example.org"); strcpy(identity.realname, "Example");
  msg.how = MUIV_ConfigWindow_Close_Save;
  Close(&msg);
  assert(requests == 3 && focus == 2 && closed == 2 && saved == 2 && validated == 2 && offers == 2);
  assert(C == &edited && CE == NULL && released == 4);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "close-config.c"
            executable = pathlib.Path(tmp) / "close-config"
            path.write_text(harness + validity + close + main)
            subprocess.run(["cc", "-std=gnu89", "-Wall", "-Wextra", "-Werror",
                            str(path), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True)

    def test_resetting_server_and_identity_pages_keeps_their_defaults_separate(self):
        source = (ROOT / "src/Config.c").read_text()
        start = source.index("  if(page == cp_Servers || page == cp_AllPages)")
        end = source.index("  if(page == cp_Filters || page == cp_AllPages)", start)
        code = source[start:end]
        harness = r'''
#include <assert.h>
#include <stddef.h>
enum { cp_AllPages = -1, cp_Identities, cp_Servers };
enum { MST_POP3 = 2, MST_IMAP };
struct UserIdentityNode { struct UserIdentityNode *next; void *smtpServer; int incomingServerID, incomingType; };
struct List { struct UserIdentityNode *first; int count; };
struct Config { struct List userIdentityList, pop3ServerList, imapServerList, smtpServerList; };
struct Node { int unused; };
#define IterateList(list, type, node) for((node)=(list)->first; (node); (node)=(node)->next)
static int freed_servers, freed_identities;
static void FreeMailServerList(struct List *list) { list->count = 0; freed_servers++; }
static void FreeUserIdentityList(struct List *list) { list->first = NULL; freed_identities++; }
static struct UserIdentityNode fresh;
#define E(...) ((void)0)
static struct UserIdentityNode *CreateNewUserIdentity(struct Config *co) { (void)co; return &fresh; }
static void AddTail(struct List *list, struct Node *node) { list->first = (struct UserIdentityNode *)node; }
static void reset_page(struct Config *co, int page) {
'''
        main = r'''
}
int main(void) {
  struct UserIdentityNode identity = { NULL, &fresh, 42, MST_POP3 };
  struct Config co = { {&identity, 1}, {NULL, 1}, {NULL, 1}, {NULL, 1} };
  reset_page(&co, cp_Servers);
  assert(!identity.smtpServer && !identity.incomingServerID);
  assert(identity.incomingType == MST_POP3);
  assert(freed_servers == 3 && freed_identities == 0 && co.userIdentityList.first == &identity);
  co.pop3ServerList.count = co.imapServerList.count = co.smtpServerList.count = 1;
  reset_page(&co, cp_Identities);
  assert(freed_servers == 3 && freed_identities == 1 && co.userIdentityList.first == &fresh);
  assert(fresh.incomingType == MST_IMAP && fresh.incomingServerID == 0);
  assert(co.pop3ServerList.count && co.imapServerList.count && co.smtpServerList.count);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "reset.c"
            executable = pathlib.Path(tmp) / "reset"
            path.write_text(harness + code + main)
            subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                            str(path), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True)

    def test_servers_page_has_one_tab_for_each_protocol(self):
        source = (ROOT / "src/mui/EmailServersConfigPage.c").read_text()
        self.assertIn("serverTabs[0] = tr(MSG_CO_IMAP)", source)
        self.assertIn("serverTabs[1] = tr(MSG_CO_POP3_TAB)", source)
        self.assertIn("serverTabs[2] = tr(MSG_CO_SMTP_TAB)", source)
        self.assertIn("RegisterGroup(serverTabs)", source)
        imap = source.index("GR_IMAP_VIRTROOT = VGroupV")
        pop3 = source.index("GR_POP3_VIRTROOT = VGroupV")
        smtp = source.index("GR_SMTP_VIRTROOT = VGroupV")
        self.assertLess(imap, pop3)
        self.assertLess(pop3, smtp)
        self.assertNotIn("CY_PROTOCOL", source)
        self.assertNotIn("SelectIncomingType", source)
        self.assertNotIn("SC_SMTP", source)

    def test_server_info_shows_linked_identities_port_and_security(self):
        source = (ROOT / "src/mui/EmailServersConfigPage.c").read_text()
        start = source.index("static BOOL IsServerIdentity(")
        end = source.index("static void FreeIMAPSetupPreview", start)
        implementation = source[start:end]
        harness = r'''
#include <assert.h>
#include <stdarg.h>
#include <stdio.h>
#include <string.h>
typedef int BOOL;
typedef unsigned long IPTR;
enum { MST_POP3 = 1, MST_IMAP, MST_SMTP };
enum { MUIM_NList_GetEntry, MUIV_NList_GetEntry_Active, MUIA_Text_Contents };
#define MSG_CO_SMTP_SECURITY_TLS "STARTTLS"
#define MSG_CO_SMTP_SECURITY_SSL "SSL/TLS"
#define MSG_CO_SMTP_SECURITY_NONE "No Security"
#define MSG_CO_POP_SECURITY_TLS "STARTTLS"
#define MSG_CO_POP_SECURITY_SSL "SSL/TLS"
#define MSG_CO_POP_SECURITY_NONE "No Security"
#define TRUE 1
#define FALSE 0
#define hasServerTLS(server) ((server)->security == 1)
#define hasServerSSL(server) ((server)->security == 2)
#define tr(text) (text)
#define strlcat test_strlcat
struct MailServerNode { int type, id, port, security; };
struct UserIdentityNode {
  struct UserIdentityNode *next;
  struct MailServerNode *smtpServer;
  int incomingType, incomingServerID;
  char description[32];
};
struct MinList { struct UserIdentityNode *first; };
struct Config { struct MinList userIdentityList; };
typedef struct Object { struct MailServerNode *server; const char *text; } Object;
#define IterateList(list, type, var) for((var) = (list)->first; (var); (var) = (var)->next)
static size_t strlcat(char *dest, const char *src, size_t size) {
  size_t used = strlen(dest), length = strlen(src);
  if(used < size) {
    size_t copy = size - used - 1;
    if(copy > length) copy = length;
    memcpy(dest + used, src, copy);
    dest[used + copy] = '\0';
  }
  return used + length;
}
static void set(Object *object, int attribute, ...) {
  va_list args;
  (void)attribute;
  va_start(args, attribute);
  object->text = va_arg(args, const char *);
  va_end(args);
}
static void DoMethod(Object *list, int method, ...) {
  va_list args;
  va_start(args, method);
  assert(method == MUIM_NList_GetEntry);
  (void)va_arg(args, int);
  *va_arg(args, struct MailServerNode **) = list->server;
  va_end(args);
}
'''
        main = r'''
int main(void) {
  struct MailServerNode pop = {MST_POP3, 5, 110, 0}, smtp = {MST_SMTP, 0, 587, 1};
  struct UserIdentityNode second = {0, 0, MST_POP3, 5, "Secondary"};
  struct UserIdentityNode first = {&second, 0, MST_POP3, 5, "Primary"};
  struct UserIdentityNode unrelated = {&first, &smtp, MST_IMAP, 5, "Outgoing"};
  struct Config config = {{&unrelated}};
  Object list = {&pop, 0}, identities = {0, 0}, port = {0, 0}, security = {0, 0};
  char names[128], portNumber[8];
  RefreshServerInfo(&list, &identities, &port, &security, names, sizeof(names),
                    portNumber, sizeof(portNumber), &config);
  assert(strcmp(identities.text, "Primary, Secondary") == 0);
  assert(strcmp(port.text, "110") == 0 && strcmp(security.text, "No Security") == 0);
  list.server = &smtp;
  RefreshServerInfo(&list, &identities, &port, &security, names, sizeof(names),
                    portNumber, sizeof(portNumber), &config);
  assert(strcmp(identities.text, "Outgoing") == 0);
  assert(strcmp(port.text, "587") == 0 && strcmp(security.text, "STARTTLS") == 0);
  list.server = 0;
  RefreshServerInfo(&list, &identities, &port, &security, names, sizeof(names),
                    portNumber, sizeof(portNumber), &config);
  assert(strcmp(identities.text, "") == 0 && strcmp(port.text, "") == 0);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "server-info.c"
            executable = pathlib.Path(tmp) / "server-info"
            path.write_text(harness + implementation + main)
            subprocess.run(
                ["cc", "-std=gnu89", "-Wall", "-Wextra", "-Werror",
                 str(path), "-o", str(executable)],
                check=True,
            )
            subprocess.run([str(executable)], check=True)

    def test_server_info_labels_are_localized_for_all_protocols(self):
        source = (ROOT / "src/mui/EmailServersConfigPage.c").read_text()
        catalog = (ROOT / "locale/YAM.pot").read_text()
        swedish = (ROOT / "locale/swedish.po").read_text()
        labels = (
            ("MSG_CO_SERVER_INFO_ACCOUNT", "Connected to identity:", "Ansluten till identitet:"),
            ("MSG_CO_SERVER_INFO_PORT", "Port:", "Port:"),
            ("MSG_CO_SERVER_INFO_SECURITY", "Connection security:", "Anslutningssäkerhet:"),
        )
        self.assertEqual(source.count("GroupFrameT(tr(MSG_CO_LOOKFEEL_TITLE_INFO))"), 3)
        for protocol in ("IMAP", "POP3", "SMTP"):
            field = source.index("TX_%s_IDENTITIES = TextObject" % protocol)
            panel = source[source.rindex("GroupFrameT(", 0, field):
                           source.index("Child, ColGroup(2),\n", field)]
            self.assertIn("GroupFrameT(tr(MSG_CO_LOOKFEEL_TITLE_INFO))", panel)
            for key, _, _ in labels:
                self.assertIn("Label2(tr(%s))" % key, panel)
        for key, english, translation in labels:
            self.assertEqual(source.count("Label2(tr(%s))" % key), 3)
            for text, value in ((catalog, english), (swedish, translation)):
                self.assertRegex(text, r'msgctxt "%s \(\d+//\)"\s+msgid "%s"\s+msgstr "%s"'
                                 % (key, re.escape(english), re.escape(value)))

    def test_mail_servers_page_label_is_localized(self):
        catalog = (ROOT / "locale/YAM.pot").read_text()
        swedish = (ROOT / "locale/swedish.po").read_text()
        for text, value in ((catalog, "Email servers"), (swedish, "E-postservrar")):
            self.assertRegex(text, r'msgctxt "MSG_CO_MAIL_SERVERS \(\d+//\)"\s+'
                             r'msgid "Email servers"\s+msgstr "%s"' % re.escape(value))

    def test_incoming_assignment_lock_and_confirmation(self):
        source = (ROOT / "src/mui/IdentitiesConfigPage.c").read_text()
        start = source.index("static BOOL IncomingAssignmentLocked(")
        end = source.index("\n///", start)
        helper = source[start:end]
        start = source.index("\nDECLARE(UnlockIncoming)\n") + 1
        end = source.index("\nstatic void EnsureIncomingServerID(", start)
        implementation = source[start:end]
        identity = source[source.index("\nDECLARE(IdentityToGUI)\n"):start]
        self.assertIn("uin == NULL || incomingLocked", identity)
        self.assertIn("set(data->BT_CHANGE_INCOMING, MUIA_Disabled, !incomingLocked)", identity)
        harness = r'''
#include <assert.h>
#include <stddef.h>
#include <stdarg.h>
typedef int BOOL;
#define FALSE 0
#define TRUE 1
struct UserIdentityNode { int id, incomingServerID; };
struct MinList { struct UserIdentityNode *identity; };
struct Config { struct MinList userIdentityList; };
struct Data { void *LV_IDENTITY; int unlockedIncomingIdentityID; };
static struct Config config;
static struct Config *C = &config;
static struct UserIdentityNode *selected;
static int answer, refreshes;
static struct Data *current;
#define GETDATA struct Data *data = current
#define DECLARE(name) static int name(void)
#define MUIM_NList_GetEntry 1
#define MUIV_NList_GetEntry_Active 0
#define IdentityToGUI 2
#define METHOD(name) name
#define obj NULL
#define _app(o) NULL
#define _win(o) NULL
#define MUIF_NONE 0
#define MSG_MA_ConfirmReq 0
#define MSG_YesNoReq2 0
#define MSG_CO_CHANGE_INCOMING_WARNING 0
#define tr(x) (x)
static struct UserIdentityNode *FindUserIdentityByID(const struct MinList *list, int id) {
  return list->identity && list->identity->id == id ? list->identity : NULL;
}
static void DoMethod(void *target, int method, ...) {
  va_list args;
  (void)target;
  va_start(args, method);
  if(method == MUIM_NList_GetEntry) {
    (void)va_arg(args, int);
    *va_arg(args, struct UserIdentityNode **) = selected;
  } else if(method == IdentityToGUI) refreshes++;
  va_end(args);
}
static int MUI_Request(void *app, void *win, int flags, int title, int buttons, int message) {
  (void)app; (void)win; (void)flags; (void)title; (void)buttons; (void)message;
  return answer;
}
'''
        main = r'''
int main(void) {
  struct UserIdentityNode saved = {42, 5}, editing = {42, 5}, other = {43, 5};
  struct Data state = {NULL, 0};
  current = &state;
  config.userIdentityList.identity = &saved;
  selected = &editing;
  assert(IncomingAssignmentLocked(selected, C, 0));
  assert(!IncomingAssignmentLocked(NULL, C, 0));
  assert(!IncomingAssignmentLocked(&other, C, 0));
  editing.id = 0;
  assert(!IncomingAssignmentLocked(&editing, C, 0));
  editing.id = 42; editing.incomingServerID = 0;
  assert(!IncomingAssignmentLocked(&editing, C, 0));
  editing.incomingServerID = 5; saved.incomingServerID = 0;
  assert(!IncomingAssignmentLocked(&editing, C, 0));
  saved.incomingServerID = 5;
  answer = 0; UnlockIncoming();
  assert(state.unlockedIncomingIdentityID == 0 && refreshes == 0);
  answer = 1; UnlockIncoming();
  assert(state.unlockedIncomingIdentityID == 42 && refreshes == 1);
  assert(!IncomingAssignmentLocked(&editing, C, state.unlockedIncomingIdentityID));
  saved.id = 43;
  assert(IncomingAssignmentLocked(&other, C, state.unlockedIncomingIdentityID));
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "incoming-lock.c"
            executable = pathlib.Path(tmp) / "incoming-lock"
            path.write_text(harness + helper + implementation + main)
            subprocess.run(["cc", "-std=gnu89", "-Wall", "-Wextra", "-Werror",
                            str(path), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True)

    def test_guided_server_setup_validates_and_links_only_the_originating_identity(self):
        source = (ROOT / "src/mui/EmailServersConfigPage.c").read_text()
        matching = source[source.index("static BOOL IsServerIdentity("):
                          source.index("static void RefreshServerInfo(")]
        start = source.index("static BOOL IsConfiguredSMTPServer(")
        end = source.index("/// OVERLOAD(MUIM_ConfigPage_GUIToConfig)", start)
        methods = source[start:end]
        harness = r'''
#include <assert.h>
#include <stddef.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef int BOOL;
typedef long LONG;
typedef unsigned long ULONG;
enum { MST_SMTP = 1, MST_POP3, MST_IMAP };
enum { GUIToIMAP, GUIToPOP3, GUIToSMTP, MUIM_NList_GetEntry, MUIM_NList_GetPos,
       FinishIdentitySetup, CreateServer, RefreshIncomingSetup, FocusSetupSMTP, MUIM_Application_PushMethod,
       MUIM_Window_ToFront };
enum { MUIA_ShowMe, MUIA_Group_ActivePage, MUIA_NList_Active, MUIA_Window_ActiveObject,
       MUIA_ConfigWindow_VisiblePage, MUIA_Disabled, MUIA_Window_Activate };
enum { cp_Servers = 1 };
enum { MSG_CO_SETUP_INCOMING_REQUIRED = 1, MSG_CO_SETUP_SMTP_REQUIRED, MSG_CO_SETUP_INCOMING_REMOVED,
       MSG_YesNoReq2, MSG_CO_SETUP_SMTP_ASK, MSG_CO_CONFIG_IS_LOCKED };
#define MSG_CO_CREATE_SERVER "Create new server..."
#define MSG_CO_SETUP_SMTP_SELECT "Choose a server"
#define MSG_OkayReq "OK"
#define MSG_Cancel "Cancel"
#define SIZE_DEFAULT 128
#define E(...) ((void)0)
#define D(...) ((void)0)
#define MUIV_NList_Active_Off (-1)
#define MUIV_NList_GetEntry_Active (-1)
#define TRUE 1
#define FALSE 0
#define MUIF_NONE 0
struct MailServerNode {
  struct MailServerNode *next;
  int type, id, auth, useCount;
  char hostname[16], username[16], password[16], description[16];
};
struct UserIdentityNode { int incomingType, incomingServerID; struct MailServerNode *smtpServer; };
struct MinList { struct MailServerNode *first; };
struct Config { struct MinList smtpServerList, imapServerList, pop3ServerList; } config, *CE = &config;
typedef struct { struct MailServerNode *selected; int value; } Object;
struct Data {
  struct UserIdentityNode *setupIdentity;
  BOOL setupSMTP;
  struct MailServerNode *pendingSMTPFocus;
  ULONG smtpFocusRetries;
  Object *LV_IMAP, *LV_POP3, *LV_SMTP, *GR_SMTP_SETUP, *RG_SERVER_TABS, *ST_SMTPDESC;
} state;
struct Message { ULONG type, tested; struct MailServerNode *server; };
static int answer, prompts, cyclePrompts, finishes, creates, lastError;
static int focusCalls, rejectFocus, windowActive, broughtToFront;
static Object *activeObject;
static struct MailServerNode *created, *focusServer;
static Object window, tabs, description;
static ULONG cycleChoice;
#define GETDATA struct Data *data = &state
#define DECLARE(name) static int fn_##name(struct Message *msg __attribute__((unused)))
#define METHOD(name) name
#define obj NULL
#define _app(o) NULL
#define _win(o) (&window)
#define tr(x) (x)
#define ER_NewError(x) (lastError = (x))
#define hasServerAuth(s) ((s)->auth)
#define set(o, a, v) do { \
  Object *target = (o); \
  intptr_t value = (intptr_t)(v); \
  if((a) == MUIA_Group_ActivePage) target->value = (int)value; \
  else if((a) == MUIA_Window_Activate) { assert(broughtToFront); windowActive = (int)value; } \
  else if((a) == MUIA_Window_ActiveObject) { \
    assert(windowActive); \
    assert(value == (intptr_t)&description); focusCalls++; \
    if(!rejectFocus) activeObject = &description; \
  } \
} while(0)
#define xget(o, a) ((a) == MUIA_Window_ActiveObject ? (intptr_t)activeObject : (o)->value)
#define IterateList(list, type, var) for((var) = (list)->first; (var); (var) = (var)->next)
static struct MailServerNode *FindMailServer(const struct MinList *list, int id) {
  struct MailServerNode *server;
  IterateList(list, struct MailServerNode *, server) if(server->id == id) return server;
  return NULL;
}
static LONG CycleRequest(Object *win, const char *buttons, const char *text,
                         const char *const *entries, ULONG *selection) {
  (void)win; (void)buttons; (void)text;
  assert(strcmp(entries[0], "other.smtp") == 0);
  assert(strcmp(entries[1], MSG_CO_CREATE_SERVER) == 0 && entries[2] == NULL);
  *selection = cycleChoice;
  cyclePrompts++;
  return answer;
}
static int MUI_Request(void *app, void *win, int flags, void *title, int buttons, int message) {
  (void)app; (void)win; (void)flags; (void)title; (void)buttons;
  assert(message == MSG_CO_SETUP_SMTP_ASK);
  prompts++;
  return answer;
}
static int DoMethod(Object *o, int method, ...) {
  va_list args;
  va_start(args, method);
  if(method == MUIM_Window_ToFront) {
    assert(o == &window);
    broughtToFront++;
  } else if(method == MUIM_NList_GetEntry) {
    (void)va_arg(args, int);
    *va_arg(args, struct MailServerNode **) = o->selected;
  } else if(method == MUIM_NList_GetPos) {
    o->selected = va_arg(args, struct MailServerNode *);
    *va_arg(args, LONG *) = 0;
  } else if(method == FinishIdentitySetup) {
    finishes++;
    state.setupSMTP = 0;
  } else if(method == CreateServer) {
    assert(va_arg(args, int) == MST_SMTP);
    *va_arg(args, struct MailServerNode **) = created;
    creates++;
  } else if(method == MUIM_Application_PushMethod) {
    (void)va_arg(args, Object *);
    assert(va_arg(args, int) == 2);
    assert(va_arg(args, int) == FocusSetupSMTP);
    focusServer = va_arg(args, struct MailServerNode *);
  }
  va_end(args);
  return 0;
}
'''
        main = r'''
int main(void) {
  struct MailServerNode imap = {NULL, MST_IMAP, 1, 0, 0, "imap", "user", "", ""},
    unrelated = {NULL, MST_IMAP, 2, 0, 0, "imap", "user", "secret", ""},
    alternative = {NULL, MST_SMTP, 5, 0, 0, "other.smtp", "", "", ""},
    smtp = {&alternative, MST_SMTP, 3, 1, 0, "smtp", "user", "", ""},
    blank = {NULL, MST_SMTP, 4, 0, 0, "", "", "", ""};
  Object imapList = {&unrelated, 0}, smtpList = {NULL, 0};
  struct UserIdentityNode target = {MST_IMAP, 1, NULL}, other = {MST_IMAP, 2, &smtp};
  struct Message msg = {MST_IMAP, 0, NULL};
  CE->imapServerList.first = &imap;
  state.LV_IMAP = &imapList;
  state.LV_SMTP = &smtpList;
  state.RG_SERVER_TABS = &tabs;
  state.ST_SMTPDESC = &description;
  window.value = cp_Servers;
  state.setupIdentity = &target;
  fn_ApplyIncomingSetup(&msg);
  assert(!lastError && !prompts && !state.setupSMTP);
  imapList.selected = &imap;
  imap.useCount = 1;
  fn_ApplyIncomingSetup(&msg);
  assert(lastError == MSG_CO_CONFIG_IS_LOCKED && !prompts);
  imap.useCount = 0;
  fn_ApplyIncomingSetup(&msg);
  assert(lastError == MSG_CO_SETUP_INCOMING_REQUIRED && !prompts);
  imap.password[0] = 'x';
  fn_ApplyIncomingSetup(&msg);
  assert(prompts == 1 && finishes == 1 && !creates && target.smtpServer == NULL);
  answer = 1;
  created = &blank;
  fn_ApplyIncomingSetup(&msg);
  assert(prompts == 2 && creates == 1 && state.setupSMTP && smtpList.selected == &blank && !cyclePrompts);
  assert(focusCalls == 0 && focusServer == &blank);
  msg.server = focusServer;
  rejectFocus = 1;
  fn_FocusSetupSMTP(&msg);
  assert(focusCalls == 1 && state.pendingSMTPFocus == &blank);
  rejectFocus = 0;
  fn_FocusSetupSMTP(&msg);
  assert(focusCalls == 2 && state.pendingSMTPFocus == NULL && activeObject == &description);
  assert(windowActive && broughtToFront == 2);
  fn_FocusSetupSMTP(&msg);
  assert(focusCalls == 2);
  state.pendingSMTPFocus = &blank;
  smtpList.selected = &smtp;
  fn_FocusSetupSMTP(&msg);
  assert(focusCalls == 2 && state.pendingSMTPFocus == NULL);
  smtpList.selected = &blank;
  state.pendingSMTPFocus = &blank;
  window.value = 0;
  fn_FocusSetupSMTP(&msg);
  assert(focusCalls == 2 && state.pendingSMTPFocus == NULL);
  window.value = cp_Servers;
  state.pendingSMTPFocus = &blank;
  description.value = 1;
  fn_FocusSetupSMTP(&msg);
  assert(focusCalls == 2 && state.pendingSMTPFocus == &blank);
  description.value = 0;
  tabs.value = 0;
  fn_FocusSetupSMTP(&msg);
  assert(focusCalls == 2 && state.pendingSMTPFocus == NULL);
  tabs.value = 2;
  state.pendingSMTPFocus = &blank;
  state.setupSMTP = 0;
  fn_FocusSetupSMTP(&msg);
  assert(focusCalls == 2 && state.pendingSMTPFocus == NULL);
  state.setupSMTP = 1;
  blank.useCount = 1;
  fn_ApplySMTPSetup(&msg);
  assert(lastError == MSG_CO_CONFIG_IS_LOCKED && finishes == 1);
  blank.useCount = 0;
  fn_ApplySMTPSetup(&msg);
  assert(lastError == MSG_CO_SETUP_SMTP_REQUIRED && finishes == 1 && target.smtpServer == NULL);
  state.setupSMTP = 0;
  CE->smtpServerList.first = &smtp;
  answer = 0;
  fn_ApplyIncomingSetup(&msg);
  assert(!state.setupSMTP && cyclePrompts == 1 && finishes == 1 && target.smtpServer == NULL);
  answer = 1;
  fn_ApplyIncomingSetup(&msg);
  assert(!state.setupSMTP && prompts == 2 && cyclePrompts == 2);
  assert(finishes == 2 && target.smtpServer == &alternative && other.smtpServer == &smtp);
  cycleChoice = 1;
  fn_ApplyIncomingSetup(&msg);
  assert(state.setupSMTP && cyclePrompts == 3 && creates == 2);
  strcpy(blank.hostname, "new.smtp");
  fn_ApplySMTPSetup(&msg);
  assert(finishes == 3 && target.smtpServer == &blank && other.smtpServer == &smtp);
  state.setupSMTP = 0;
  CE->smtpServerList.first = NULL;
  answer = 0;
  imap.password[0] = '\0';
  msg.tested = 1;
  fn_ApplyIncomingSetup(&msg);
  assert(prompts == 3 && finishes == 4);
  state.setupSMTP = 1;
  blank.hostname[0] = '\0';
  fn_ApplySMTPSetup(&msg);
  assert(finishes == 5 && target.smtpServer == &blank);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "server-setup.c"
            executable = pathlib.Path(tmp) / "server-setup"
            path.write_text(harness + matching + methods + main)
            subprocess.run(["cc", "-std=gnu89", "-Wall", "-Wextra", "-Werror",
                            str(path), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True)

    def test_smtp_focus_retries_are_bounded_and_cancelled_by_input(self):
        source = (ROOT / "src/mui/EmailServersConfigPage.c").read_text()
        handler = source[source.index("\nOVERLOAD(MUIM_HandleEvent)\n") + 1:
                         source.index("/// OVERLOAD(MUIM_ConfigPage_ConfigToGUI)")]
        harness = r'''
#include <assert.h>
#include <stddef.h>
#include <stdarg.h>
enum { IDCMP_NEWSIZE = 1, IDCMP_INTUITICKS, IDCMP_RAWKEY, IDCMP_MOUSEBUTTONS,
       MUIM_Application_PushMethod, FocusSetupSMTP };
struct MailServerNode { int unused; } server;
struct Data { struct MailServerNode *pendingSMTPFocus; unsigned long smtpFocusRetries; } data_storage;
struct IntuiMessage { int Class; };
struct MUIP_HandleEvent { struct IntuiMessage *imsg; };
static int queued;
#define GETDATA struct Data *data = &data_storage
#define OVERLOAD(name) static int HandleEvent(struct MUIP_HandleEvent *msg)
#define _app(o) NULL
#define obj NULL
#define METHOD(name) name
#define D(...) ((void)0)
static int DoMethod(void *app, int method, ...) {
  va_list args;
  (void)app;
  assert(method == MUIM_Application_PushMethod);
  va_start(args, method);
  assert(va_arg(args, void *) == NULL);
  assert(va_arg(args, int) == 2);
  assert(va_arg(args, int) == FocusSetupSMTP);
  assert(va_arg(args, struct MailServerNode *) == &server);
  va_end(args);
  queued++;
  return 0;
}
'''
        main = r'''
int main(void) {
  struct IntuiMessage resize = {IDCMP_NEWSIZE}, tick = {IDCMP_INTUITICKS},
                      key = {IDCMP_RAWKEY}, mouse = {IDCMP_MOUSEBUTTONS}, other = {0};
  struct MUIP_HandleEvent event = {&resize};
  assert(HandleEvent(&event) == 0 && queued == 0);
  data_storage.pendingSMTPFocus = &server;
  assert(HandleEvent(&event) == 0 && queued == 1);
  event.imsg = &tick;
  HandleEvent(&event);
  assert(queued == 2);
  event.imsg = &other;
  HandleEvent(&event);
  event.imsg = NULL;
  HandleEvent(&event);
  assert(queued == 2);
  event.imsg = &key;
  HandleEvent(&event);
  assert(data_storage.pendingSMTPFocus == NULL);
  data_storage.pendingSMTPFocus = &server;
  event.imsg = &mouse;
  HandleEvent(&event);
  assert(data_storage.pendingSMTPFocus == NULL);
  data_storage.pendingSMTPFocus = &server;
  data_storage.smtpFocusRetries = 20;
  event.imsg = &tick;
  HandleEvent(&event);
  assert(data_storage.pendingSMTPFocus == NULL && queued == 2);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "smtp-resize.c"
            executable = pathlib.Path(tmp) / "smtp-resize"
            path.write_text(harness + handler + main)
            subprocess.run(["cc", "-std=gnu89", "-Wall", "-Wextra", "-Werror",
                            str(path), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True)

    def test_connection_completion_only_advances_matching_guided_setup(self):
        source = (ROOT / "src/mui/EmailServersConfigPage.c").read_text()
        start = source.index("\nOVERLOAD(MUIM_ThreadFinished)\n") + 1
        end = source.index("/// DECLARE(POP3ToGUI)", start)
        implementation = source[start:end]
        harness = r'''
#include <assert.h>
#include <stdarg.h>
#include <stddef.h>
#include <stdlib.h>
typedef unsigned long IPTR;
typedef int BOOL;
enum { FALSE, TRUE };
enum { MST_SMTP = 1, MST_POP3, MST_IMAP };
enum { TA_ReceiveMails, TA_TestIMAPConnection, TA_ListIMAPMailboxes,
       TA_SyncIMAPMailboxes, TA_SendMails };
enum { TT_ReceiveMails_MailServer, TT_TestIMAPConnection_MailServer,
       TT_ListIMAPMailboxes_MailServer, TT_ListIMAPMailboxes_Result,
       TT_SyncIMAPMailboxes_MailServer, TT_SendMails_UserIdentity };
enum { MUIM_NList_GetEntry, POP3ToGUI, IMAPToGUI, SMTPToGUI, ApplyIncomingSetup, ApplySMTPSetup };
enum { MUIA_Disabled, MUIA_ConfigWindow_VisiblePage, MUIA_Group_ActivePage };
enum { cp_Servers = 1, MUIV_NList_GetEntry_Active = -1 };
enum { MSG_CO_IMAP_SYNC_FAILURE, MSG_CO_IDENTITY_UPLOADDRAFTMAIL,
       MSG_CO_IDENTITY_UPLOADSENTMAIL, MSG_CO_IMAP_USE_SERVER_FOLDERS,
       MSG_CO_IMAP_IDLE,
       MSG_YesNoReq2, MSG_CO_POP3_CONNECTION_TITLE, MSG_OkayReq,
       MSG_CO_POP3_CONNECTION_SUCCESS, MSG_CO_POP3_CONNECTION_FAILURE,
       MSG_CO_IMAP_CONNECTION_TITLE, MSG_CO_IMAP_CONNECTION_SUCCESS,
       MSG_CO_IMAP_CONNECTION_FAILURE, MSG_CO_IMAP_SYNC_TITLE,
       MSG_CO_IMAP_SYNC_SUCCESS, MSG_CO_SMTP_CONNECTION_TITLE, MSG_CO_IMAP_SETUP_OPTIONS,
       MSG_CO_SMTP_CONNECTION_SUCCESS, MSG_CO_SMTP_CONNECTION_FAILURE };
enum { MUIF_NONE };
struct IMAPMailbox { struct IMAPMailbox *next; char *name; char delimiter; int sortOrder; };
struct MailServerNode { int type, id, useCount; const char *hostname; int imapUseServerFolders, flags; };
struct UserIdentityNode { int id, incomingType, incomingServerID, uploadDraftMail, uploadSentMail; struct MailServerNode *smtpServer; };
struct IMAPSetupPreview {
  struct IMAPSetupPreview *next;
  struct MailServerNode *server;
  int identityID;
  struct IMAPMailbox *mailboxes;
};
struct Config { int userIdentityList; } config, *CE = &config;
typedef struct Object { struct MailServerNode *selected; int value; } Object;
struct Data {
  struct UserIdentityNode *setupIdentity, *guidedPOPTest, *guidedIMAPTest, *guidedSMTPTest;
  struct MailServerNode *guidedPOPServer, *guidedIMAPServer, *guidedSMTPServer;
  struct IMAPSetupPreview *activeIMAPPreview, *imapPreviews;
  int setupSMTP;
  Object *BT_POPTEST, *BT_SMTPTEST, *LV_POP3, *LV_IMAP, *LV_SMTP, *RG_SERVER_TABS;
};
struct MUIP_ThreadFinished { int action, result; void *actionTags; };
static struct Data *current;
static Object window;
static int incomingCalls, smtpCalls, lastType;
static struct UserIdentityNode *FindUserIdentityByID(const void *list, int id) {
  (void)list;
  return current->setupIdentity != NULL && current->setupIdentity->id == id ? current->setupIdentity : NULL;
}
#define GETDATA struct Data *data = current
#define OVERLOAD(name) static int ThreadFinished(struct MUIP_ThreadFinished *msg)
#define METHOD(name) name
#define obj NULL
#define _app(o) ((void)(o), (void *)NULL)
#define _win(o) (&window)
#define ENTER() ((void)0)
#define D(...) ((void)0)
#define RETURN(x) ((void)(x))
#define tr(x) (x)
#define set(o, attr, val) ((void)(attr), (o)->value = (val))
#define xget(o, attr) ((void)(attr), (o)->value)
#define LockMailServer(s) ((void)(s))
#define UnlockMailServer(s) ((void)(s))
#define DeleteUserIdentity(i) ((void)(i))
#define ER_NewError(...) ((void)0)
#define GetTagData(tag, fallback, tags) ((void)(tag), (void)(fallback), (IPTR)(tags))
static int IsServerIdentity(struct MailServerNode *s, struct UserIdentityNode *i) {
  return i && i->incomingType == s->type && i->incomingServerID == s->id;
}
static int MUI_Request(void *app, void *win, int flags, ...) {
  (void)app; (void)win; (void)flags; return 1;
}
typedef long LONG;
typedef int BOOL_;
#define isFlagSet(v, f) (((v) & (f)) != 0)
#define MSF_IMAP_IDLE (1 << 6)
#define setFlag(v, f) ((v) |= (f))
#define clearFlag(v, f) ((v) &= ~(f))
static long checkboxMask = 15;
static long CheckboxRequest(void *parent, const char *title, int count, int text, ...) {
  (void)parent; (void)title; (void)text; assert(count == 4); return checkboxMask;
}
static int StartIMAPSetupMailboxList(Object *object, struct Data *data, struct MailServerNode *server) {
  (void)object;
  assert(data == current);
  assert(current->guidedIMAPServer == server);
  current->activeIMAPPreview = calloc(1, sizeof(*current->activeIMAPPreview));
  assert(current->activeIMAPPreview);
  current->activeIMAPPreview->server = server;
  current->activeIMAPPreview->identityID = current->setupIdentity->id;
  return TRUE;
}
static void FreeIMAPSetupPreview(struct IMAPSetupPreview *preview) { free(preview); }
static int DoMethod(Object *target, int method, ...) {
  va_list args;
  va_start(args, method);
  if(method == MUIM_NList_GetEntry) {
    (void)va_arg(args, int);
    *va_arg(args, struct MailServerNode **) = target->selected;
  } else if(method == ApplyIncomingSetup) {
    lastType = va_arg(args, int);
    assert(va_arg(args, int) == TRUE);
    incomingCalls++;
  } else if(method == ApplySMTPSetup) {
    assert(va_arg(args, int) == TRUE);
    smtpCalls++;
  }
  va_end(args);
  return 0;
}
'''
        main = r'''
int main(void) {
  struct MailServerNode imap = {MST_IMAP, 11, 10, "imap", 0, 0}, pop = {MST_POP3, 12, 1, "pop", 0, 0},
                        smtp = {MST_SMTP, 13, 1, "smtp", 0, 0}, other = {MST_IMAP, 14, 0, "other", 0, 0};
  struct UserIdentityNode identity = {1, MST_IMAP, 11, 0, 0, NULL},
                          testIdentity = {2, 0, 0, 0, 0, &smtp};
  Object popList = {&pop, 0}, imapList = {&imap, 0}, smtpList = {&smtp, 0},
         tabs = {NULL, 0}, button = {NULL, 0};
  struct Data data = {0};
  struct MUIP_ThreadFinished msg = {TA_TestIMAPConnection, TRUE, &imap};
  current = &data; window.value = cp_Servers;
  data.LV_POP3 = &popList; data.LV_IMAP = &imapList; data.LV_SMTP = &smtpList;
  data.RG_SERVER_TABS = &tabs; data.BT_POPTEST = data.BT_SMTPTEST = &button;
  data.setupIdentity = data.guidedIMAPTest = &identity; data.guidedIMAPServer = &imap;
  ThreadFinished(&msg);
  assert(incomingCalls == 0 && data.guidedIMAPTest == &identity && data.activeIMAPPreview);
  {
    struct IMAPMailbox mailbox = {NULL, "Drafts", '/', 0};
    data.activeIMAPPreview->mailboxes = &mailbox;
    msg.action = TA_ListIMAPMailboxes;
    msg.result = TRUE;
    ThreadFinished(&msg);
    assert(incomingCalls == 1 && lastType == MST_IMAP && !data.guidedIMAPTest);
    assert(identity.uploadDraftMail && identity.uploadSentMail && imap.imapUseServerFolders);
    assert(isFlagSet(imap.flags, MSF_IMAP_IDLE));
    assert(data.imapPreviews && data.imapPreviews->mailboxes == &mailbox);
  }
  {
    /* each checkbox controls its own option, canceling enables none */
    static const long masks[] = {1, 2, 4, 8, -1};
    int i;
    for(i = 0; i < 5; i++) {
      checkboxMask = masks[i];
      data.imapPreviews = NULL;
      data.guidedIMAPTest = &identity; data.guidedIMAPServer = &imap;
      msg.action = TA_TestIMAPConnection; ThreadFinished(&msg);
      msg.action = TA_ListIMAPMailboxes; ThreadFinished(&msg);
      assert(identity.uploadDraftMail == (masks[i] == 1));
      assert(identity.uploadSentMail == (masks[i] == 2));
      assert(imap.imapUseServerFolders == (masks[i] == 4));
      assert(isFlagSet(imap.flags, MSF_IMAP_IDLE) == (masks[i] == 8));
    }
    checkboxMask = 15;
  }
  msg.action = TA_TestIMAPConnection;
  data.imapPreviews = NULL;
  data.activeIMAPPreview = NULL;
  incomingCalls = 0;
  data.guidedIMAPTest = &identity; data.guidedIMAPServer = &imap;
  msg.result = FALSE; ThreadFinished(&msg); assert(incomingCalls == 0);
  incomingCalls = 0;
  msg.result = TRUE; data.guidedIMAPTest = &identity; data.guidedIMAPServer = &imap;
  imapList.selected = &other; ThreadFinished(&msg); assert(incomingCalls == 0);
  imapList.selected = &imap; data.guidedIMAPTest = &identity; data.guidedIMAPServer = &imap;
  window.value = 0; ThreadFinished(&msg); assert(incomingCalls == 0);
  window.value = cp_Servers; identity.incomingType = MST_POP3; identity.incomingServerID = 12;
  data.guidedPOPTest = &identity; data.guidedPOPServer = &pop; tabs.value = 1;
  msg.action = TA_ReceiveMails; msg.actionTags = &pop; ThreadFinished(&msg);
  assert(incomingCalls == 1 && lastType == MST_POP3 && pop.useCount == 0);
  msg.action = TA_SendMails; msg.actionTags = &testIdentity; tabs.value = 2;
  data.setupSMTP = TRUE;
  data.guidedSMTPTest = &identity; data.guidedSMTPServer = &smtp;
  ThreadFinished(&msg); assert(smtpCalls == 1 && smtp.useCount == 0);
  data.guidedSMTPTest = &identity; data.guidedSMTPServer = &smtp;
  smtp.useCount = 1;
  smtpList.selected = &other; ThreadFinished(&msg); assert(smtpCalls == 1);
  data.guidedSMTPTest = NULL; smtpList.selected = &smtp;
  smtp.useCount = 1;
  ThreadFinished(&msg); assert(smtpCalls == 1);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "setup-completion.c"
            executable = pathlib.Path(tmp) / "setup-completion"
            path.write_text(harness + implementation + main)
            subprocess.run(["cc", "-std=gnu89", "-Wall", "-Wextra", "-Werror",
                            str(path), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True)

    def test_create_server_opens_matching_tab(self):
        source = (ROOT / "src/mui/EmailServersConfigPage.c").read_text()
        start = source.index("DECLARE(CreateServer) // ULONG type")
        end = source.index("\n///", start)
        implementation = source[start:end]
        harness = r'''
#include <assert.h>
#include <stdarg.h>
#include <stddef.h>
typedef unsigned long ULONG;
enum { MST_POP3 = 2, MST_IMAP, MST_SMTP };
enum { MUIA_Group_ActivePage, MUIA_NList_Entries };
enum { AddPOP3Entry, AddIMAPEntry, AddSMTPEntry, MUIM_NList_GetEntry };
enum { MUIV_NList_GetEntry_Active };
typedef struct Object { ULONG active, count; } Object;
struct MailServerNode { int type; } server;
struct Data { Object *LV_POP3, *LV_IMAP, *LV_SMTP, *RG_SERVER_TABS; };
struct Message { ULONG type; struct MailServerNode **server; };
static struct Data *current;
#define GETDATA struct Data *data = current
#define DECLARE(name) static int name(struct Message *msg)
#define METHOD(name) name
#define obj NULL
#define MSG_CO_SERVER_CREATE_FAILED 0
#define tr(x) (x)
#define ER_NewError(x) assert(0)
static ULONG xget(Object *o, int attr) { return attr == MUIA_NList_Entries ? o->count : o->active; }
static void set(Object *o, int attr, ULONG value) { (void)attr; o->active = value; }
#define nnset set
static int DoMethod(Object *target, int method, ...) {
  va_list args;
  va_start(args, method);
  if(method == AddPOP3Entry) current->LV_POP3->count++;
  else if(method == AddIMAPEntry) current->LV_IMAP->count++;
  else if(method == AddSMTPEntry) current->LV_SMTP->count++;
  else if(method == MUIM_NList_GetEntry) {
    (void)va_arg(args, int);
    *va_arg(args, struct MailServerNode **) = &server;
  }
  (void)target;
  va_end(args);
  return 1;
}
'''
        main = r'''
int main(void) {
  Object pop = {0}, imap = {0}, smtp = {0}, tabs = {0};
  struct Data data = { &pop, &imap, &smtp, &tabs };
  struct MailServerNode *selected = NULL;
  struct Message msg = {MST_IMAP, &selected};
  current = &data;
  CreateServer(&msg);
  assert(selected == &server && imap.count == 1 && tabs.active == 0);
  msg.type = MST_SMTP; selected = NULL;
  CreateServer(&msg);
  assert(selected == &server && smtp.count == 1 && tabs.active == 2);
  msg.type = MST_POP3; selected = NULL;
  CreateServer(&msg);
  assert(selected == &server && pop.count == 1 && tabs.active == 1);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "create-server.c"
            executable = pathlib.Path(tmp) / "create-server"
            path.write_text(harness + implementation + main)
            subprocess.run(
                ["cc", "-std=gnu89", "-Wall", "-Wextra", "-Werror",
                 str(path), "-o", str(executable)],
                check=True,
            )
            subprocess.run([str(executable)], check=True)

    def test_new_servers_focus_description_and_description_starts_empty(self):
        source = (ROOT / "src/mui/EmailServersConfigPage.c").read_text()
        expectations = (
            ("AddPOP3Entry", "data->ST_POPDESC"),
            ("AddIMAPEntry", "data->ST_IMAPDESC"),
            ("AddSMTPEntry", "data->ST_SMTPDESC"),
        )
        for method, description in expectations:
            start = source.index("DECLARE(%s)" % method)
            end = source.index("\n///", start)
            implementation = source[start:end]
            with self.subTest(method=method):
                self.assertIn(
                    "set(_win(obj), MUIA_Window_ActiveObject, %s);" % description,
                    implementation,
                )
                self.assertNotIn(
                    "strlcpy(msn->description, tr(MSG_NewEntry)",
                    implementation,
                )

    def test_deleting_smtp_server_reassigns_linked_identities(self):
        source = (ROOT / "src/mui/EmailServersConfigPage.c").read_text()
        start = source.index("\nDECLARE(DeleteSMTPEntry)\n") + 1
        end = source.index("\n///", start)
        implementation = source[start:end]
        harness = r'''
#include <assert.h>
#include <stddef.h>
#include <stdarg.h>
typedef struct MailServerNode {
  struct MailServerNode *next;
  int useCount;
} Node;
struct Node { int unused; };
struct UserIdentityNode {
  struct UserIdentityNode *next;
  Node *smtpServer;
};
struct Config { Node *smtpServerList; struct UserIdentityNode *userIdentityList; } config, *CE = &config;
struct Data { void *LV_SMTP; } data;
static Node *selected;
static int freed, notified, errors, confirmed = 1;
#define GETDATA struct Data *data = &data_storage
static struct Data data_storage;
#define DECLARE(name) static int name(void)
#define ENTER() ((void)0)
#define RETURN(x) ((void)(x))
#define MUIV_NList_GetEntry_Active 0
#define MUIV_NList_Remove_Active 0
#define MUIM_NList_GetEntry 1
#define MUIM_NList_Remove 2
#define MUIA_NList_Entries 3
#define MUIA_ConfigPage_ConfigUpdate 4
#define ASOT_NODE 0
#define cp_Identities 0
#define MSG_CO_CONFIG_IS_LOCKED 1
#define tr(x) (x)
#define ER_NewError(x) ((void)(x), errors++)
#define obj NULL
#define IterateList(list, type, var) for((var) = *(list); (var); (var) = (var)->next)
static int ConfirmServerRemoval(void *object, struct Config *config, Node *server) {
  (void)object; (void)config; (void)server; return confirmed;
}
static void DoMethod(void *list, int method, ...) {
  (void)list;
  if(method == MUIM_NList_GetEntry) {
    va_list args;
    va_start(args, method);
    (void)va_arg(args, int);
    *va_arg(args, Node **) = selected;
    va_end(args);
  }
}
static void Remove(struct Node *entry) {
  Node *node = (Node *)entry;
  Node **p = &CE->smtpServerList;
  while(*p != node) p = &(*p)->next;
  *p = node->next;
}
static Node *GetMailServer(Node **list, int index) { (void)index; return *list; }
static void FreeSysObject(int type, Node *node) { (void)type; assert(node == selected); freed++; }
static void set(void *object, int attr, int value) {
  (void)object; (void)value; assert(attr == MUIA_ConfigPage_ConfigUpdate); notified++;
}
'''
        main = r'''
int main(void) {
  Node keep = {NULL, 0}, remove = {&keep, 1};
  struct UserIdentityNode third = {NULL, NULL}, second = {&third, &keep}, first = {&second, &remove};
  CE->smtpServerList = &remove;
  CE->userIdentityList = &first;
  selected = &remove;
  DeleteSMTPEntry();
  assert(errors == 1 && CE->smtpServerList == &remove && freed == 0);
  remove.useCount = 0;
  confirmed = 0;
  DeleteSMTPEntry();
  assert(CE->smtpServerList == &remove && first.smtpServer == &remove && freed == 0);
  confirmed = 1;
  DeleteSMTPEntry();
  assert(CE->smtpServerList == &keep && freed == 1 && notified == 1);
  assert(first.smtpServer == &keep && second.smtpServer == &keep && third.smtpServer == NULL);
  selected = &keep;
  DeleteSMTPEntry();
  assert(CE->smtpServerList == NULL && freed == 2);
  assert(first.smtpServer == NULL && second.smtpServer == NULL);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "delete-smtp.c"
            executable = pathlib.Path(tmp) / "delete-smtp"
            path.write_text(harness + implementation + main)
            subprocess.run(
                ["cc", "-std=gnu89", "-Wall", "-Wextra", "-Werror",
                 str(path), "-o", str(executable)],
                check=True,
            )
            subprocess.run([str(executable)], check=True)

    def test_timezone_and_local_codeset_are_on_mixed_page(self):
        mixed = (ROOT / "src/mui/MixedConfigPage.c").read_text()

        self.assertIn('GroupFrameT(tr(MSG_CO_SYSTEMSETTINGS))', mixed)
        self.assertIn("PO_DEFCODESET_LOCAL", mixed)
        self.assertIn("GR_TZONE = TZoneChooserObject", mixed)
        self.assertIn("strlcpy(CE->Location", mixed)
        self.assertIn("strlcpy(CE->DefaultLocalCodeset", mixed)

    def test_timezone_information_is_multiline_and_aligned_with_chooser(self):
        info = (ROOT / "src/mui/TZoneInfoBar.c").read_text()
        mixed = (ROOT / "src/mui/MixedConfigPage.c").read_text()
        self.assertIn('MUIA_Text_Contents, "X\\nX\\nX"', info)
        self.assertNotIn("MUIA_FixHeightTxt", info)
        system = mixed[mixed.index("Child, VGroup, GroupFrameT(tr(MSG_CO_SYSTEMSETTINGS))"):
                       mixed.index("Child, ColGroup(2), GroupFrameT(tr(MSG_CO_Paths))")]
        self.assertRegex(system, r"GR_TZONE = TZoneChooserObject, End,\s*"
                                 r"Child, HSpace\(-1\),\s*"
                                 r"Child, TX_TZONE = TZoneInfoBarObject, End,\s*End,")


if __name__ == "__main__":
    unittest.main()
