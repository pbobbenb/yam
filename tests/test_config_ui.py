"""Host checks for configuration page structure."""

import pathlib
import subprocess
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


class ConfigUITest(unittest.TestCase):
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

    def test_servers_are_part_of_identities(self):
        window = (ROOT / "src/mui/ConfigWindow.c").read_text()
        identities = (ROOT / "src/mui/IdentitiesConfigPage.c").read_text()
        config = (ROOT / "src/Config.c").read_text()

        self.assertNotIn("cp_TCPIP", window)
        self.assertIn("Child, PG_SERVERS = TCPIPConfigPageObject", identities)
        self.assertIn("DoMethod(data->PG_SERVERS, MUIM_ConfigPage_ConfigToGUI)", identities)
        self.assertIn("DoMethod(data->PG_SERVERS, MUIM_ConfigPage_GUIToConfig)", identities)
        self.assertIn("visited[cp_Identities] == TRUE || updateAll == TRUE", config)

    def test_protocol_visibility_does_not_change_accounts(self):
        source = (ROOT / "src/mui/TCPIPConfigPage.c").read_text()
        start = source.index("DECLARE(UpdateProtocolVisibility) // Object *checkbox")
        end = source.index("\n///", start)
        implementation = source[start:end]
        harness = r'''
#include <assert.h>
typedef int BOOL;
typedef unsigned long ULONG;
typedef struct Object { ULONG selected, visible, active; } Object;
enum { MUIA_Group_ActivePage, MUIA_ShowMe };
struct Data { Object *CH_SHOWPOP3, *CH_SHOWIMAP, *BT_SHOWPOP3, *BT_SHOWIMAP, *PG_SERVERS; };
struct Message { Object *checkbox; };
static struct Data *current;
#define GETDATA struct Data *data = current
#define DECLARE(name) static int name(struct Message *msg)
#define GetMUICheck(obj) ((obj)->selected)
#define xget(obj, attr) ((void)(attr), (obj)->active)
static void set(Object *obj, int attr, ULONG value) {
  if(attr == MUIA_ShowMe) obj->visible = value;
  else obj->active = value;
}
'''
        main = r'''
int main(void) {
  Object pop = {0}, imap = {0}, popButton = {0}, imapButton = {0}, pages = {0};
  struct Data data = { &pop, &imap, &popButton, &imapButton, &pages };
  struct Message msg = {0};
  current = &data;
  UpdateProtocolVisibility(&msg);
  assert(!popButton.visible && !imapButton.visible && pages.active == 2);
  pop.selected = 1; msg.checkbox = &pop;
  UpdateProtocolVisibility(&msg);
  assert(popButton.visible && !imapButton.visible && pages.active == 0);
  imap.selected = 1; msg.checkbox = &imap;
  UpdateProtocolVisibility(&msg);
  assert(popButton.visible && imapButton.visible && pages.active == 1);
  pop.selected = 0; msg.checkbox = &pop;
  UpdateProtocolVisibility(&msg);
  assert(!popButton.visible && imapButton.visible && pages.active == 1);
  imap.selected = 0; msg.checkbox = &imap;
  UpdateProtocolVisibility(&msg);
  assert(!popButton.visible && !imapButton.visible && pages.active == 2);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "visibility.c"
            executable = pathlib.Path(tmp) / "visibility"
            path.write_text(harness + implementation + main)
            subprocess.run(
                ["cc", "-std=gnu89", "-Wall", "-Wextra", "-Werror",
                 str(path), "-o", str(executable)],
                check=True,
            )
            subprocess.run([str(executable)], check=True)

    def test_deleting_smtp_server_reassigns_linked_identities(self):
        source = (ROOT / "src/mui/TCPIPConfigPage.c").read_text()
        start = source.index("\nDECLARE(DeleteSMTPEntry)\n") + 1
        end = source.index("\n///", start)
        implementation = source[start:end]
        harness = r'''
#include <assert.h>
#include <stddef.h>
typedef struct MailServerNode {
  struct MailServerNode *next;
} Node;
struct Node { int unused; };
struct UserIdentityNode {
  struct UserIdentityNode *next;
  Node *smtpServer;
};
struct Config { Node *smtpServerList; struct UserIdentityNode *userIdentityList; } config, *CE = &config;
struct Data { void *LV_SMTP; } data;
static Node *selected;
static int freed, notified;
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
#define obj NULL
#define IterateList(list, type, var) for((var) = *(list); (var); (var) = (var)->next)
static int xget(void *object, int attr) { (void)object; (void)attr; return 2; }
static void DoMethod(void *list, int method, int index, ...) {
  (void)list; (void)index;
  if(method == MUIM_NList_GetEntry) {
    __builtin_va_list args;
    __builtin_va_start(args, index);
    *(__builtin_va_arg(args, Node **)) = selected;
    __builtin_va_end(args);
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
  Node keep = {NULL}, remove = {&keep};
  struct UserIdentityNode third = {NULL, NULL}, second = {&third, &keep}, first = {&second, &remove};
  CE->smtpServerList = &remove;
  CE->userIdentityList = &first;
  selected = &remove;
  DeleteSMTPEntry();
  assert(CE->smtpServerList == &keep && freed == 1 && notified == 1);
  assert(first.smtpServer == &keep && second.smtpServer == &keep && third.smtpServer == NULL);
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


if __name__ == "__main__":
    unittest.main()
