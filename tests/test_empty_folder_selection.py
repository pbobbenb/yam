"""Host checks for operations without a selected folder."""

import pathlib
import subprocess
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


def run_c(code):
    with tempfile.TemporaryDirectory() as tmp:
        source = pathlib.Path(tmp) / "check.c"
        executable = pathlib.Path(tmp) / "check"
        source.write_text(code)
        subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                        str(source), "-o", str(executable)], check=True)
        subprocess.run([str(executable)], check=True)


class EmptyFolderSelectionTest(unittest.TestCase):
    def test_new_mail_uses_local_context_only_for_account_layout(self):
        source = (ROOT / "src/YAM_WR.c").read_text(encoding="latin-1")
        start = source.index("static struct Folder *NewMailContextFolder(void)")
        end = source.index("/// NewWriteMailWindow()", start)
        code = r'''
#include <assert.h>
#include <stddef.h>
struct Folder { int id; };
static struct Folder incoming = {1}, selected = {2}, *current;
static struct { int AccountFolderLayout; } globals, *G = &globals;
static int missing_incoming;
#define FT_INCOMING 1
static struct Folder *GetCurrentFolder(void) { return current; }
static struct Folder *FO_GetFolderByType(int type, int *pos) {
  assert(type == FT_INCOMING && pos == NULL);
  return missing_incoming ? NULL : &incoming;
}
''' + source[start:end] + r'''
int main(void) {
  assert(NewMailContextFolder() == NULL);
  G->AccountFolderLayout = 1;
  assert(NewMailContextFolder() == &incoming);
  missing_incoming = 1;
  assert(NewMailContextFolder() == NULL);
  missing_incoming = 0;
  current = &selected;
  assert(NewMailContextFolder() == &selected);
  G->AccountFolderLayout = 0;
  assert(NewMailContextFolder() == &selected);
  return 0;
}
'''
        run_c(code)

    def test_controls_distinguish_empty_folder_selection(self):
        source = (ROOT / "src/YAM_MA.c").read_text(encoding="latin-1")
        start = source.index("    folderEnabled = folder != NULL")
        end = source.index("    // deal with the toolbar", start)
        code = r'''
#include <assert.h>
#include <stddef.h>
typedef int BOOL;
struct Folder { int group; };
static struct Folder incoming = {0};
static int missing_incoming;
static struct { int AccountFolderLayout; } globals, *G = &globals;
#define FT_INCOMING 1
#define isGroupFolder(folder) ((folder) != NULL && (folder)->group)
static struct Folder *FO_GetFolderByType(int type, int *pos) {
  assert(type == FT_INCOMING && pos == NULL);
  return missing_incoming ? NULL : &incoming;
}
static void check(struct Folder *folder, int expected_folder, int expected_compose) {
  BOOL folderEnabled, composeEnabled;
''' + source[start:end] + r'''
  assert(folderEnabled == expected_folder && composeEnabled == expected_compose);
}
int main(void) {
  struct Folder regular = {0}, group = {1};
  check(NULL, 0, 0);
  G->AccountFolderLayout = 1;
  check(NULL, 0, 1);
  missing_incoming = 1;
  check(NULL, 0, 0);
  check(&regular, 1, 1);
  check(&group, 0, 0);
  return 0;
}
'''
        run_c(code)

    def test_message_lookup_handles_no_selected_folder(self):
        source = (ROOT / "src/YAM_MAf.c").read_text(encoding="latin-1")
        start = source.index("struct Mail *FindMailByMsgID(")
        end = source.index("/*** Mail header scanning ***/", start)
        code = r'''
#include <assert.h>
#include <stddef.h>
#include <string.h>
struct Mail { unsigned long cMsgID; const char *MailFile; };
struct MailNode { struct Mail *mail; };
struct Folder { struct MailNode *messages; };
struct ExtendedMail { const char *messageID; };
#define ENTER() ((void)0)
#define RETURN(x) ((void)0)
#define W(...) ((void)0)
#define ForEachMailNode(list, node) for((node)=(list); (node)!=NULL; (node)=NULL)
static int locks;
static unsigned long CompressMsgID(const char *id) { (void)id; return 42; }
static void LockMailList(struct MailNode *list) { (void)list; locks++; }
static void UnlockMailList(struct MailNode *list) { (void)list; locks--; }
static struct ExtendedMail *MA_ExamineMail(struct Folder *folder, const char *path, int all) {
  static struct ExtendedMail mail = {"match"};
  (void)folder; (void)path; (void)all;
  return &mail;
}
static void MA_FreeEMailStruct(struct ExtendedMail *mail) { (void)mail; }
#define TRUE 1
''' + source[start:end] + r'''
int main(void) {
  struct Mail mail = {42, "file"};
  struct MailNode node = {&mail};
  struct Folder folder = {&node};
  assert(FindMailByMsgID(NULL, "match") == NULL);
  assert(locks == 0);
  assert(FindMailByMsgID(&folder, "match") == &mail);
  assert(FindMailByMsgID(&folder, "other") == NULL);
  assert(locks == 0);
  return 0;
}
'''
        run_c(code)

    def test_selecting_a_folder_after_empty_selection(self):
        source = (ROOT / "src/YAM_MAf.c").read_text(encoding="latin-1")
        start = source.index("void MA_ChangeFolder(")
        end = source.index("/// MA_ConvertOldMailFile", start)
        code = r'''
#include <assert.h>
#include <stddef.h>
typedef int BOOL;
struct Folder { int group; };
struct MA_GUIData {
  void *MN_EMBEDDEDREADPANE, *PG_MAILLIST, *GR_QUICKSEARCHBAR, *IB_INFOBAR;
};
static struct { struct MA_GUIData GUI; } main_window;
static struct { __typeof__(main_window) *MA; } globals = {&main_window}, *G=&globals;
static struct { int EmbeddedReadPane, QuickSearchBarPos; } config, *C=&config;
static struct Folder *current;
static int fail_activation, activations, displayed;
#define TRUE 1
#define FALSE 0
#define ENTER() ((void)0)
#define LEAVE() ((void)0)
#define QSB_POS_OFF 0
#define MUIM_ReadMailGroup_Clear 1
#define MUIM_NList_Clear 2
#define MUIF_NONE 0
#define MUIA_Disabled 3
#define MUIA_NList_Active 4
#define MUIV_NList_Active_Off 5
#define MUIA_QuickSearchBar_AbortSearch 6
#define MUIM_InfoBar_SetFolder 7
#define MUIM_QuickSearchBar_Clear 8
#define MUIM_MainMailListGroup_DisplayMailsOfFolder 9
#define isGroupFolder(folder) ((folder)->group)
static struct Folder *GetCurrentFolder(void) { return current; }
static void ActivateFolder(struct Folder *folder) {
  activations++;
  if(!fail_activation) current=folder;
}
static int MA_GetIndex(struct Folder *folder) { (void)folder; return TRUE; }
static void MA_SetSortFlag(void) {}
static void MA_ChangeSelected(int force) { (void)force; }
static int do_method(void *obj, int method, ...) {
  (void)obj;
  if(method==MUIM_MainMailListGroup_DisplayMailsOfFolder) displayed++;
  return 0;
}
#define DoMethod(...) do_method(__VA_ARGS__)
#define xset(...) ((void)0)
#define set(...) ((void)0)
''' + source[start:end] + r'''
int main(void) {
  struct Folder first={0}, second={0};
  MA_ChangeFolder(&first,TRUE);
  assert(current==&first && activations==1 && displayed==1);
  MA_ChangeFolder(&first,TRUE);
  assert(activations==1 && displayed==1);
  fail_activation=1;
  MA_ChangeFolder(&second,TRUE);
  assert(current==&first && activations==2 && displayed==1);
  fail_activation=0;
  MA_ChangeFolder(&second,TRUE);
  assert(current==&second && activations==3 && displayed==2);
  return 0;
}
'''
        run_c(code)


if __name__ == "__main__":
    unittest.main()
