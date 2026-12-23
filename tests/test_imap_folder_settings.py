"""Exercise standard IMAP folder settings and deletion protection."""

import pathlib
import subprocess
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


class IMAPFolderSettingsTest(unittest.TestCase):
    def test_standard_roles_are_protected_without_changing_global_types(self):
        header = (ROOT / "src/YAM_folderconfig.h").read_text()
        types = header[header.index("enum FolderType"):header.index("extern const")]
        macros = header[header.index("#define isCustomFolder"):
                        header.index("#define isSentMailFolder")]
        editor = (ROOT / "src/mui/FolderEditWindow.c").read_text()
        helper = editor[editor.index("static BOOL MustExpireUnread("):
                        editor.index("/// CompareFolders")]
        methods = editor[editor.index("\nDECLARE(FolderToGUI)\n") + 1:
                         editor.index("/// DECLARE(MLSupportUpdate)")]
        tree = (ROOT / "src/mui/MainFolderListtree.c").read_text()
        start = tree.index("  folder = GetCurrentFolder();", tree.index("DECLARE(DeleteFolder)"))
        deletion = tree[start:tree.index("  fnode =", start)]
        confirmation = tree.index("if(MUI_Request(", start)
        start = tree.index("        if(isStandardIMAPFolder(folder))", confirmation)
        recheck = tree[start:tree.index("        // check if the folder", start)]
        start = tree.index("    if((isDefaultFolder(folder)")
        menu = tree[start:tree.index("\n\n", start)]
        harness = r'''
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef int BOOL;
#define TRUE 1
#define FALSE 0
'''
        stubs = r'''
struct SignatureNode { int id; };
struct UserIdentityNode { int id; };
struct Folder {
  enum FolderType Type, imapIconType;
  int Mode, MaxAge, Sort[2], ExpireUnread, Stats, JumpToUnread, JumpToRecent;
  int MLSupport, imapEditing;
  char Name[128], Path[256], Fullpath[256], imapMailbox[256];
  char WriteIntro[128], WriteGreetings[128], MLPattern[128], MLAddress[128];
  char MLReplyToAddress[128];
  struct SignatureNode *MLSignature;
  struct UserIdentityNode *MLIdentity;
};
enum { MUIA_String_Contents, MUIA_String_Integer, MUIA_Disabled, MUIA_Cycle_Active,
  MUIA_Selected, MUIA_ShowMe, MUIA_SignatureChooser_Signature,
  MUIA_IdentityChooser_Identity, MUIA_Window_ActiveObject, MUIA_Window_Open };
struct Data {
  int ST_FNAME, ST_FPATH, ST_MAXAGE, CY_FMODE, CY_FTYPE, CY_SORT[2], CH_REVERSE[2];
  int CH_EXPIREUNREAD, ST_MLPATTERN, CY_MLIDENTITY, ST_MLREPLYTOADDRESS, ST_MLADDRESS;
  int CY_MLSIGNATURE, CH_STATS, CH_JUMPTOUNREAD, CH_JUMPTORECENT, CH_MLSUPPORT;
  int BT_AUTODETECT, ST_HELLOTEXT, ST_BYETEXT, GR_MLPRORPERTIES;
  struct Folder *oldFolder, *editFolder;
};
static struct Data state = {
  .ST_FNAME=1, .ST_FPATH=2, .ST_MAXAGE=3, .CY_FMODE=4, .CY_FTYPE=5,
  .CY_SORT={6,7}, .CH_REVERSE={8,9}, .CH_EXPIREUNREAD=10, .ST_MLPATTERN=11,
  .CY_MLIDENTITY=12, .ST_MLREPLYTOADDRESS=13, .ST_MLADDRESS=14,
  .CY_MLSIGNATURE=15, .CH_STATS=16, .CH_JUMPTOUNREAD=17, .CH_JUMPTORECENT=18,
  .CH_MLSUPPORT=19, .BT_AUTODETECT=20, .ST_HELLOTEXT=21, .ST_BYETEXT=22,
  .GR_MLPRORPERTIES=23
};
static struct Data *data = &state;
static struct { struct Folder *folder; const char *name; } message, *msg = &message;
static struct { int SpamFilterEnabled; } config = {1}, *C = &config;
static intptr_t attributes[24][10];
static int beeps, errors;
#define obj 0
#define DECLARE(name) static int name(void)
#define GETDATA
#define ENTER() ((void)0)
#define RETURN(x) ((void)0)
#define D(...) ((void)0)
#define set(o,a,v) (attributes[o][a] = (intptr_t)(v))
#define nnset(o,a,v) set(o,a,v)
#define set3(o,a,v) set(o,a,v)
#define set5(o,a,v,b,w) do { set(o,a,v); set(o,b,w); } while(0)
#define choose_set(_1,_2,_3,_4,_5,NAME,...) NAME
#define xset(...) choose_set(__VA_ARGS__,set5,unused,set3)(__VA_ARGS__)
#define xget(o,a) (attributes[o][a])
#define GetMUIInteger(o) ((int)xget(o,MUIA_String_Integer))
#define GetMUICycle(o) ((int)xget(o,MUIA_Cycle_Active))
#define GetMUICheck(o) ((int)xget(o,MUIA_Selected))
#define GetMUIString(dst,o,size) snprintf(dst,size,"%s",(const char *)xget(o,MUIA_String_Contents))
#define DoMethod(...) ((void)0)
#define INVALID_PATH_CHARACTERS ":/\";#?*|()[]<>"
#define GetCurrentFolder() selected
#define _screen(o) 0
#define DisplayBeep(screen) (++beeps)
#define MSG_CO_IMAP_SETTINGS_IN_USE 1
#define tr(x) (x)
#define ER_NewError(message) (++errors)
#define IsIMAPFolderSyncing(folder) FALSE
static void BuildFolderPath(char *out, const char *path, size_t size) {
  assert(snprintf(out,size,"Folders/%s",path) < (int)size);
}
'''
        main = r'''
  return 1;
}
int main(void) {
  int i, j, localCycle=0;
  const enum FolderType roles[] = {FT_INCOMING, FT_DRAFTS, FT_SENT, FT_TRASH, FT_SPAM};
  struct Folder folder = {0}, original;
  assert(!isStandardIMAPFolder((struct Folder *)NULL));
  strcpy(folder.Name,"Inbox");
  strcpy(folder.Path,"Account/INBOX");
  strcpy(folder.Fullpath,"Folders/Account/INBOX");
  folder.MaxAge=30; folder.Sort[0]=1; folder.Sort[1]=2;
  data->editFolder = data->oldFolder = msg->folder = &folder;
  for (i=0; i<5; i++) {
    /* Local and IMAP standard folders get identical editor restrictions. */
    for (j=0; j<2; j++) {
      folder.Type = j ? FT_CUSTOM : roles[i];
      folder.imapIconType = j ? roles[i] : FT_CUSTOM;
      strcpy(folder.imapMailbox,j ? "Mailbox" : "");
      assert((!!isStandardIMAPFolder(&folder)) == j);
      assert((!!isDefaultFolder(&folder)) == !j);
      FolderToGUI();
      assert(xget(data->ST_FPATH,MUIA_Disabled));
      assert(xget(data->CY_FTYPE,MUIA_Disabled));
      assert(xget(data->CY_FMODE,MUIA_Disabled));
      assert(!xget(data->GR_MLPRORPERTIES,MUIA_ShowMe));
      assert(!xget(data->ST_FNAME,MUIA_Disabled));
      if (!j) localCycle=xget(data->CY_FTYPE,MUIA_Cycle_Active);
      else assert(xget(data->CY_FTYPE,MUIA_Cycle_Active) == localCycle);
      MaxAgeUpdate();
      assert((!!xget(data->CH_EXPIREUNREAD,MUIA_Disabled)) ==
             (roles[i] == FT_TRASH || roles[i] == FT_SPAM));
      if (roles[i] == FT_TRASH || roles[i] == FT_SPAM)
        assert(xget(data->CH_EXPIREUNREAD,MUIA_Selected));
      assert(!menu_can_delete(&folder));
      if (j) {
        beeps=errors=0;
        assert(!delete_start(&folder) && beeps==1 && !errors);
      }
      /* Even altered gadget values cannot overwrite protected settings. */
      original=folder;
      set(data->ST_FPATH,MUIA_String_Contents,"wrong/path");
      set(data->CY_FTYPE,MUIA_Cycle_Active,2);
      set(data->CY_FMODE,MUIA_Cycle_Active,3);
      set(data->CH_MLSUPPORT,MUIA_Selected,TRUE);
      GUIToFolder();
      assert(folder.Type==original.Type && folder.Mode==original.Mode);
      assert(!strcmp(folder.Path,original.Path) && !strcmp(folder.Fullpath,original.Fullpath));
      assert(!folder.MLSupport);
    }
  }
  /* Junk stays protected even if the local POP3 spam filter is disabled. */
  C->SpamFilterEnabled=FALSE;
  FolderToGUI();
  assert(xget(data->CY_FTYPE,MUIA_Disabled) && !menu_can_delete(&folder));
  /* Renaming a standard folder must not indirectly change its directory. */
  strcpy(folder.Path,"Inbox"); FolderToGUI(); msg->name="Inbox renamed";
  AdaptPath();
  assert(!strcmp((const char *)xget(data->ST_FPATH,MUIA_String_Contents),"Inbox"));
  /* Custom IMAP folders and hierarchy groups remain editable/deletable. */
  folder.imapIconType=FT_CUSTOM;
  FolderToGUI();
  assert(!xget(data->ST_FPATH,MUIA_Disabled));
  assert(!xget(data->CY_FTYPE,MUIA_Disabled) && !xget(data->CY_FMODE,MUIA_Disabled));
  assert(xget(data->GR_MLPRORPERTIES,MUIA_ShowMe));
  assert(menu_can_delete(&folder) && delete_start(&folder));
  assert(delete_after_confirmation(&folder));
  folder.imapIconType=FT_INCOMING;
  assert(!delete_after_confirmation(&folder));
  folder.imapIconType=FT_CUSTOM;
  set(data->ST_FPATH,MUIA_String_Contents,"custom/path");
  set(data->CY_FTYPE,MUIA_Cycle_Active,1);
  set(data->CY_FMODE,MUIA_Cycle_Active,2);
  GUIToFolder();
  assert(folder.Type==FT_CUSTOMSENT && folder.Mode==2 && !strcmp(folder.Path,"custom/path"));
  folder.Type=FT_GROUP; folder.imapIconType=FT_INCOMING;
  assert(!isStandardIMAPFolder(&folder) && menu_can_delete(&folder) && delete_start(&folder));
  folder.Type=FT_CUSTOM; folder.imapMailbox[0]=0;
  assert(!isStandardIMAPFolder(&folder) && menu_can_delete(&folder));
  return 0;
}
'''
        code = (harness + types + macros + stubs + helper + methods +
                "\nstatic int menu_can_delete(struct Folder *folder) {\n"
                "  int disable_delete=FALSE;\n" + menu +
                "\n  return !disable_delete;\n}\n"
                "static int delete_after_confirmation(struct Folder *folder) {\n" +
                recheck + "\n  return 1;\n}\n"
                "static int delete_start(struct Folder *selected) {\n"
                "  struct Folder *folder;\n" + deletion + main)
        with tempfile.TemporaryDirectory() as tmp:
            cfile = pathlib.Path(tmp) / "check.c"
            executable = pathlib.Path(tmp) / "check"
            cfile.write_text(code)
            subprocess.run(["cc", "-std=gnu99", "-Wall", "-Wextra", "-Werror",
                            str(cfile), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True)


if __name__ == "__main__":
    unittest.main()
