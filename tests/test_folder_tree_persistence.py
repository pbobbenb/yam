"""Host checks for persisted folder-tree entries."""

import pathlib
import subprocess
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


class FolderTreePersistenceTest(unittest.TestCase):
    def test_unconfigured_empty_layout_and_restoration(self):
        source = (ROOT / "src/YAM_FO.c").read_text(encoding="latin-1")
        start = source.index("static const enum FolderType localStandardTypes[]")
        end = source.index("/// StripMailDir", start)
        code = r'''
#include <assert.h>
#include <stddef.h>
#include <string.h>
typedef int BOOL;
#define TRUE 1
#define FALSE 0
#define E(...) ((void)0)
enum FolderType { FT_INCOMING, FT_DRAFTS, FT_OUTGOING, FT_SENT, FT_TRASH, FT_SPAM, FT_NUM };
struct Folder { int hiddenFromTree, Total, protected, indexOK; void *parent; };
struct MailServerNode { struct MailServerNode *next; };
struct List { struct MailServerNode *first; };
static struct { int AccountFolderLayout; } globals, *G=&globals;
static struct { struct List pop3ServerList, imapServerList; } config, *C=&config;
static struct Folder folders[FT_NUM], *current;
static int main_thread=1, fail_hide=-1, fail_restore=-1, clears, absent=-1;
#define IterateList(list, type, server) \
  for((server)=(list)->first; (server)!=NULL; (server)=(server)->next)
#define isProtectedFolder(folder) ((folder)->protected)
static int IsMainThread(void) { return main_thread; }
static struct Folder *FO_GetFolderByType(enum FolderType type, int *pos) {
  assert(pos == NULL);
  return (int)type == absent ? NULL : &folders[type];
}
static int MA_GetIndex(struct Folder *folder) { return folder->indexOK; }
static struct Folder *GetCurrentFolder(void) { return current; }
static void MA_ClearFolderSelection(void) { current=NULL; clears++; }
static int FO_SetFolderTreeVisible(struct Folder *folder, int visible) {
  int id=(int)(folder-folders);
  if((!visible && id==fail_hide) || (visible && id==fail_restore))
    return FALSE;
  folder->hiddenFromTree=!visible;
  return TRUE;
}
''' + source[start:end] + r'''
static void reset(void) {
  int i;
  memset(folders,0,sizeof(folders));
  for(i=0;i<FT_NUM;i++) folders[i].indexOK=1;
  G->AccountFolderLayout=1;
  C->pop3ServerList.first=C->imapServerList.first=NULL;
  current=&folders[FT_INCOMING];
  main_thread=1; fail_hide=fail_restore=absent=-1; clears=0;
}
static void all_visible(void) {
  int i; for(i=0;i<FT_NUM;i++) assert(!folders[i].hiddenFromTree);
}
int main(void) {
  struct MailServerNode account={NULL};
  int i;
  reset(); G->AccountFolderLayout=0;
  assert(FO_HideUnconfiguredLocalFolders()); all_visible(); assert(!clears);
  reset(); C->pop3ServerList.first=&account;
  assert(FO_HideUnconfiguredLocalFolders()); all_visible();
  reset(); C->imapServerList.first=&account;
  assert(FO_HideUnconfiguredLocalFolders());
  for(i=0;i<FT_NUM;i++) assert(folders[i].hiddenFromTree);
  assert(clears==1 && !current);
  reset(); folders[FT_SENT].Total=1;
  assert(FO_HideUnconfiguredLocalFolders()); all_visible();
  reset(); folders[FT_DRAFTS].indexOK=0;
  assert(FO_HideUnconfiguredLocalFolders()); all_visible();
  reset(); folders[FT_OUTGOING].protected=1;
  assert(FO_HideUnconfiguredLocalFolders()); all_visible();
  reset(); absent=FT_DRAFTS;
  assert(FO_HideUnconfiguredLocalFolders()); all_visible();
  reset(); folders[FT_TRASH].parent=&folders[FT_TRASH];
  assert(FO_HideUnconfiguredLocalFolders()); all_visible();
  reset(); assert(FO_HideUnconfiguredLocalFolders()); assert(clears==1 && !current);
  for(i=0;i<FT_NUM;i++) assert(folders[i].hiddenFromTree);
  assert(FO_ShowHiddenLocalFolders()); all_visible();
  reset(); absent=FT_SPAM;
  assert(FO_HideUnconfiguredLocalFolders());
  for(i=0;i<FT_SPAM;i++) assert(folders[i].hiddenFromTree);
  assert(FO_ShowHiddenLocalFolders()); all_visible();
  reset(); fail_hide=FT_SENT;
  assert(!FO_HideUnconfiguredLocalFolders()); all_visible();
  reset(); assert(FO_HideUnconfiguredLocalFolders());
  fail_restore=FT_DRAFTS;
  assert(!FO_ShowHiddenLocalFolders());
  assert(folders[FT_DRAFTS].hiddenFromTree);
  fail_restore=-1; assert(FO_ShowHiddenLocalFolders()); all_visible();
  reset(); main_thread=0;
  assert(!FO_HideUnconfiguredLocalFolders()); all_visible();
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            cfile = pathlib.Path(tmp) / "check.c"
            executable = pathlib.Path(tmp) / "check"
            cfile.write_text(code)
            subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                            str(cfile), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True)

    def test_account_layout_marker_is_written_only_when_enabled(self):
        source = (ROOT / "src/YAM_FO.c").read_text(encoding="latin-1")
        start = source.index("BOOL FO_SaveTree(void)")
        end = source.index("/// FO_SetFolderImage", start)
        helper_start = source.index("static int FO_TreeFileExists(")
        helper_end = source.index("/// FO_LoadTree", helper_start)
        code = r'''
#include <assert.h>
#include <errno.h>
#include <stdio.h>
#include <string.h>
#include <sys/stat.h>
typedef int BOOL;
typedef int BPTR;
#define TRUE 1
#define FALSE 0
#define DOSFALSE 0
#define ACCESS_READ 0
#define ERROR_OBJECT_NOT_FOUND 205
#define SIZE_PATHFILE 128
#define SIZE_FILEBUF 1024
#define LATEST_FOLDER_VERSION 3
#define MUIV_NListtree_GetEntry_ListNode_Root NULL
#define ENTER() ((void)0)
#define RETURN(x) ((void)0)
#define E(...) ((void)0)
#define MSG_ER_CantCreateFile 1
#define tr(x) (x)
static int errors, fail_tree, fail_install, fail_restore, fail_probe, fail_path, io_error;
static struct { int AccountFolderLayout; const char *MA_MailDir; }
  globals = {0, "."}, *G=&globals;
static BPTR Lock(const char *path, int mode) {
  struct stat st;
  (void)mode;
  if(fail_probe) { io_error=1; return 0; }
  if(stat(path,&st)==0) return 1;
  io_error=errno==ENOENT ? ERROR_OBJECT_NOT_FOUND : 1;
  return 0;
}
static void UnLock(BPTR lock) { assert(lock); }
static int IoErr(void) { return io_error; }
static int Rename(const char *old, const char *new) {
  if((fail_install && !strcmp(old,".folders.tmp")) ||
     (fail_restore && !strcmp(old,".folders.bak"))) return 0;
  return rename(old,new)==0;
}
static int DeleteFile(const char *path) { return remove(path)==0; }
static void ER_NewError(int message, const char *path) {
  assert(message==1 && (!strcmp(path,".folders") || !strcmp(path,"."))); errors++;
}
static char *AddPath(char *out, const char *dir, const char *name, size_t size) {
  (void)dir;
  if(fail_path && !strcmp(name,".folders.tmp")) return NULL;
  assert(snprintf(out,size,"%s",name)<(int)size);
  return out;
}
static BOOL FO_SaveSubTree(FILE *fh, void *root) {
  (void)root;
  assert(fputs("@FOLDER Drafts\ndrafts\n0000002a\n@ENDFOLDER\n",fh)>=0);
  return !fail_tree;
}
static BOOL FO_SaveHiddenFolders(FILE *fh) { (void)fh; return TRUE; }
''' + source[helper_start:helper_end] + source[start:end] + r'''
static void check_file(const char *path, const char *expected) {
  char text[256];
  size_t size;
  FILE *fh=fopen(path,"r"); assert(fh);
  size=fread(text,1,sizeof(text)-1,fh); text[size]='\0'; fclose(fh);
  assert(!strcmp(text,expected));
}
int main(void) {
  const char *old="YFO3 - YAM Folders\n"
                  "@FOLDER Drafts\ndrafts\n0000002a\n@ENDFOLDER\n";
  const char *updated="YFO3 - YAM Folders\n@ACCOUNTLAYOUT 1\n"
                      "@FOLDER Drafts\ndrafts\n0000002a\n@ENDFOLDER\n";
  assert(FO_SaveTree());
  check_file(".folders",old);
  G->AccountFolderLayout=TRUE;
  assert(FO_SaveTree());
  check_file(".folders",updated);
  check_file(".folders.bak",old);
  fail_tree=1;
  assert(!FO_SaveTree() && errors==1);
  check_file(".folders",updated);
  check_file(".folders.bak",old);
  fail_tree=0; fail_install=1;
  assert(!FO_SaveTree() && errors==2);
  check_file(".folders",updated);
  fail_restore=1;
  assert(!FO_SaveTree() && errors==3);
  check_file(".folders.bak",updated);
  fail_install=0; fail_restore=0;
  assert(FO_RestoreTree(".folders",".folders.bak"));
  assert(rename(".folders",".folders.bak")==0);
  assert(FO_RestoreTree(".folders",".folders.bak"));
  check_file(".folders",updated);
  assert(rename(".folders",".folders.bak")==0);
  fail_restore=1;
  assert(!FO_RestoreTree(".folders",".folders.bak"));
  check_file(".folders.bak",updated);
  fail_restore=0; fail_probe=1;
  assert(!FO_SaveTree() && errors==4);
  check_file(".folders.bak",updated);
  fail_probe=0;
  assert(FO_RestoreTree(".folders",".folders.bak"));
  fail_path=1;
  assert(!FO_SaveTree() && errors==5);
  check_file(".folders",updated);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            cfile = pathlib.Path(tmp) / "check.c"
            executable = pathlib.Path(tmp) / "check"
            cfile.write_text(code)
            subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                            str(cfile), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True, cwd=tmp)

    def test_new_layout_is_selected_only_for_a_new_configuration_and_tree(self):
        source = (ROOT / "src/YAM_FO.c").read_text(encoding="latin-1")
        start = source.index("static BOOL FO_LayoutFileMissing(")
        end = source.index("/// FO_SaveFolder", start)
        marker_start = source.index('else if(strcmp(buffer, "@ACCOUNTLAYOUT 1")')
        marker_end = source.index('else if(strncmp(buffer, "@IMAPACCOUNT "', marker_start)
        marker = source[marker_start:marker_end].replace("else if", "if", 1)
        code = r'''
#include <assert.h>
#include <stdio.h>
#include <string.h>
typedef int BOOL;
typedef int BPTR;
#define TRUE 1
#define FALSE 0
#define ACCESS_READ 0
#define ERROR_OBJECT_NOT_FOUND 205
#define SIZE_PATHFILE 128
#define W(...) ((void)0)
enum LoadTreeResult { LTR_Failure, LTR_QuitYAM, LTR_Success };
static struct { const char *MA_MailDir; int AccountFolderLayout; }
  globals = {"mail", 0}, *G = &globals;
static int config_present, tree_present, error;
static BPTR Lock(const char *path, int mode) {
  int present;
  (void)mode;
  present=!strcmp(path,"config") ? config_present : tree_present;
  if(present) return 1;
  return 0;
}
static void UnLock(BPTR lock) { assert(lock); }
static int IoErr(void) { return error; }
static char *AddPath(char *out, const char *dir, const char *name, size_t size) {
  int n=snprintf(out,size,"%s/%s",dir,name);
  return n<0 || (size_t)n>=size ? NULL : out;
}
''' + source[start:end] + r'''
static int parse_marker(const char *buffer, int nested) {
  int accountLayout=FALSE;
''' + marker + r'''
  return accountLayout;
}
int main(void) {
  BOOL fresh;
  error=ERROR_OBJECT_NOT_FOUND;
  assert(!FO_IsNewAccountConfig(1,"config"));
  assert(!FO_IsNewAccountConfig(-1,NULL));
  config_present=1; assert(!FO_IsNewAccountConfig(-1,"config")); config_present=0;
  error=1; assert(!FO_IsNewAccountConfig(-1,"config"));
  error=ERROR_OBJECT_NOT_FOUND; fresh=FO_IsNewAccountConfig(-1,"config");
  assert(fresh);
  /* Configuration may be created between probing and loading the tree. */
  config_present=1;
  FO_SelectNewAccountLayout(fresh,LTR_Success);
  assert(!G->AccountFolderLayout);
  tree_present=1; FO_SelectNewAccountLayout(fresh,LTR_Failure);
  assert(!G->AccountFolderLayout);
  tree_present=0; error=1; FO_SelectNewAccountLayout(fresh,LTR_Failure);
  assert(!G->AccountFolderLayout);
  error=ERROR_OBJECT_NOT_FOUND; FO_SelectNewAccountLayout(FALSE,LTR_Failure);
  assert(!G->AccountFolderLayout);
  FO_SelectNewAccountLayout(fresh,LTR_Failure);
  assert(G->AccountFolderLayout);
  assert(parse_marker("@ACCOUNTLAYOUT 1",0));
  assert(!parse_marker("@ACCOUNTLAYOUT 1",1));
  assert(!parse_marker("@ACCOUNTLAYOUT 2",0));
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            cfile = pathlib.Path(tmp) / "check.c"
            executable = pathlib.Path(tmp) / "check"
            cfile.write_text(code)
            subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                            str(cfile), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True)

    def test_folder_record_keeps_name_path_and_identity(self):
        source = (ROOT / "src/YAM_FO.c").read_text(encoding="latin-1")
        start = source.index("static BOOL FO_SaveFolder(")
        end = source.index("static BOOL FO_SaveGroup(", start)
        code = r'''
#include <assert.h>
#include <stdio.h>
#include <string.h>
typedef int BOOL;
struct Folder { const char *Name, *Path; unsigned int ID; };
''' + source[start:end] + r'''
int main(void) {
  struct Folder folder = {"Drafts", "Account/Drafts", 42};
  char text[128];
  size_t size;
  FILE *fh = tmpfile();
  assert(fh && FO_SaveFolder(fh, &folder));
  assert(fflush(fh) == 0 && fseek(fh, 0, SEEK_SET) == 0);
  size = fread(text, 1, sizeof(text) - 1, fh);
  text[size] = '\0';
  assert(strcmp(text, "@FOLDER Drafts\nAccount/Drafts\n0000002a\n@ENDFOLDER\n") == 0);
  assert(fclose(fh) == 0);
  fh = fopen("/dev/full", "w");
  assert(fh && setvbuf(fh, NULL, _IONBF, 0) == 0);
  assert(!FO_SaveFolder(fh, &folder));
  fclose(fh);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            cfile = pathlib.Path(tmp) / "check.c"
            executable = pathlib.Path(tmp) / "check"
            cfile.write_text(code)
            subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                            str(cfile), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True)

    def test_hidden_folders_and_account_groups_are_persisted(self):
        source = (ROOT / "src/YAM_FO.c").read_text(encoding="latin-1")
        start = source.index("static BOOL FO_SaveFolder(")
        end = source.index("/// FO_SaveSubTree", start)
        code = r'''
#include <assert.h>
#include <stdio.h>
#include <string.h>
typedef int BOOL;
#define TRUE 1
#define FALSE 0
#define W(...) ((void)0)
#define isGroupFolder(f) ((f)->group)
struct Folder {
  const char *Name, *Path;
  unsigned int ID;
  char imapAccountKey[64], imapAccountDir[64];
  int group, hiddenFromTree;
  void *Treenode, *parent;
};
struct FolderNode { struct FolderNode *next; struct Folder *folder; };
struct FolderList { struct FolderNode *head; };
static struct FolderList list;
static struct { struct FolderList *folders; } globals = {&list}, *G = &globals;
static int locks;
#define LockFolderListShared(list) ((void)(list), locks++)
#define UnlockFolderList(list) ((void)(list), locks--)
#define ForEachFolderNode(list, node) for ((node) = (list)->head; (node); (node) = (node)->next)
''' + source[start:end] + r'''
int main(void) {
  struct Folder local = {.Name="Drafts", .Path="drafts", .ID=42, .hiddenFromTree=1};
  struct Folder account = {.Name="Account", .imapAccountKey="account-key",
                           .imapAccountDir="account-dir", .group=1, .hiddenFromTree=1};
  struct Folder visible = {.Name="Inbox", .Path="account/INBOX", .ID=43};
  struct FolderNode c={NULL,&visible}, b={&c,&account}, a={&b,&local};
  char text[512];
  size_t size;
  FILE *fh = tmpfile();
  list.head=&a;
  assert(fh && FO_SaveHiddenFolders(fh) && locks==0);
  assert(fflush(fh)==0 && fseek(fh,0,SEEK_SET)==0);
  size=fread(text,1,sizeof(text)-1,fh); text[size]='\0';
  assert(strcmp(text,"@FOLDER Drafts\ndrafts\n0000002a\n@ENDFOLDER\n"
                "@GROUP Account\n1\n@IMAPACCOUNT account-key\n"
                "@IMAPDIR account-dir\n@ENDGROUP\n")==0);
  assert(fclose(fh)==0);
  fh=tmpfile(); assert(fh);
  local.Treenode=&local;
  assert(!FO_SaveHiddenFolders(fh) && locks==0);
  local.Treenode=NULL; local.parent=&local;
  assert(!FO_SaveHiddenFolders(fh) && locks==0);
  assert(fclose(fh)==0);
  local.parent=NULL;
  fh=fopen("/dev/full","w"); assert(fh && setvbuf(fh,NULL,_IONBF,0)==0);
  assert(!FO_SaveHiddenFolders(fh) && locks==0);
  fclose(fh);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            cfile = pathlib.Path(tmp) / "check.c"
            executable = pathlib.Path(tmp) / "check"
            cfile.write_text(code)
            subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                            str(cfile), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True)

    def test_hidden_folder_statistics_do_not_touch_the_visible_tree(self):
        source = (ROOT / "src/YAM_FO.c").read_text(encoding="latin-1")
        start = source.index("void FO_UpdateTreeStatistics(")
        end = source.index("static const char *const imapSyncFileNames[]", start)
        code = r'''
#include <assert.h>
#include <stdint.h>
#include <stddef.h>
typedef int BOOL;
#define TRUE 1
#define FALSE 0
#define ENTER() ((void)0)
#define LEAVE() ((void)0)
#define MUIM_NListtree_Redraw 1
#define MUIM_NListtree_GetEntry 2
#define MUIV_NListtree_GetEntry_Position_Parent -1
#define MUIV_NListtree_GetEntry_Flag_SameLevel 0
#define MUIF_NONE 0
struct MUI_NListtree_TreeNode { void *tn_User; };
struct Folder {
  int hiddenFromTree, Unread, New, Total, Sent, Size;
  struct MUI_NListtree_TreeNode *Treenode;
};
struct FolderNode { struct Folder *folder; };
static struct { struct { struct { void *LT_FOLDERS; } GUI; } *MA; }
  globals, *G=&globals;
static int redraws, queries;
static intptr_t DoMethod(void *obj, int method, ...) {
  (void)obj;
  if(method==MUIM_NListtree_Redraw) redraws++;
  else { assert(method==MUIM_NListtree_GetEntry); queries++; }
  return 0;
}
''' + source[start:end] + r'''
int main(void) {
  struct MUI_NListtree_TreeNode node={0};
  struct Folder folder={.hiddenFromTree=1, .Total=3};
  static typeof(*G->MA) main_window;
  G->MA=&main_window;
  FO_UpdateTreeStatistics(&folder,TRUE);
  assert(redraws==0 && queries==0 && folder.Total==3);
  folder.hiddenFromTree=0; folder.Treenode=&node;
  FO_UpdateTreeStatistics(&folder,TRUE);
  assert(redraws==1 && queries==1);
  FO_UpdateTreeStatistics(&folder,FALSE);
  assert(redraws==1 && queries==2);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            cfile = pathlib.Path(tmp) / "check.c"
            executable = pathlib.Path(tmp) / "check"
            cfile.write_text(code)
            subprocess.run(["cc", "-std=gnu99", "-Wall", "-Wextra", "-Werror",
                            str(cfile), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True)

    def test_root_folder_visibility_preserves_its_identity(self):
        source = (ROOT / "src/YAM_FO.c").read_text(encoding="latin-1")
        start = source.index("BOOL FO_SetFolderTreeVisible(")
        end = source.index("static const enum FolderType localStandardTypes[]", start)
        code = r'''
#include <assert.h>
#include <stdint.h>
#include <stddef.h>
typedef int BOOL;
typedef void Object;
#define TRUE 1
#define FALSE 0
#define MUIF_NONE 0
#define TNF_LIST 1
#define TNF_OPEN 2
#define MUIM_NListtree_Insert 1
#define MUIM_NListtree_GetEntry 2
#define MUIM_NListtree_Remove 3
#define MUIM_NListtree_FindUserData 4
#define MUIV_NListtree_Insert_ListNode_Root 0
#define MUIV_NListtree_Insert_PrevNode_Tail 0
#define MUIV_NListtree_GetEntry_Position_Head 0
#define MUIV_NListtree_Remove_ListNode_Root 0
#define MUIV_NListtree_FindUserData_ListNode_Root 0
#define MUIA_NListtree_Active 0
#define MUIA_MainFolderListtree_TreeChanged 1
#define W(...) ((void)0)
#define isGroupFolder(f) ((f)->group)
struct MUI_NListtree_TreeNode { int unused; };
struct Folder {
  const char *Name;
  void *self, *parent;
  struct MUI_NListtree_TreeNode *Treenode;
  int hiddenFromTree, group;
};
static struct { struct { struct { Object *LT_FOLDERS; } GUI; } *MA; }
  globals, *G=&globals;
static struct MUI_NListtree_TreeNode node;
static struct Folder *current;
static struct MUI_NListtree_TreeNode *active;
static int main_thread=1, in_tree, child, fail_insert, fail_remove, signals;
#define IsMainThread() (main_thread)
#define GetCurrentFolder() (current)
#define xget(obj, attr) ((void)(obj), (void)(attr), (intptr_t)active)
#define set(obj, attr, value) ((void)(obj), (void)(attr), (void)(value), signals++)
static intptr_t DoMethod(Object *obj, int method, ...) {
  (void)obj;
  switch(method) {
    case MUIM_NListtree_Insert:
      if(fail_insert) return 0;
      in_tree=1; return (intptr_t)&node;
    case MUIM_NListtree_GetEntry: return child;
    case MUIM_NListtree_Remove: if(!fail_remove) in_tree=0; return 0;
    case MUIM_NListtree_FindUserData: return in_tree;
    default: assert(0); return 0;
  }
}
''' + source[start:end] + r'''
int main(void) {
  static typeof(*G->MA) main_window;
  int identity;
  struct Folder folder={.Name="Drafts", .self=&identity, .Treenode=&node};
  G->MA=&main_window; in_tree=1;
  assert(!FO_SetFolderTreeVisible(NULL,FALSE));
  main_thread=0; assert(!FO_SetFolderTreeVisible(&folder,FALSE)); main_thread=1;
  folder.parent=&identity; assert(!FO_SetFolderTreeVisible(&folder,FALSE)); folder.parent=NULL;
  current=&folder; assert(!FO_SetFolderTreeVisible(&folder,FALSE)); current=NULL;
  active=&node; assert(!FO_SetFolderTreeVisible(&folder,FALSE)); active=NULL;
  folder.group=1; child=1; assert(!FO_SetFolderTreeVisible(&folder,FALSE)); child=0;
  fail_remove=1; assert(!FO_SetFolderTreeVisible(&folder,FALSE));
  assert(folder.Treenode==&node && !folder.hiddenFromTree && in_tree);
  fail_remove=0; assert(FO_SetFolderTreeVisible(&folder,FALSE));
  assert(!folder.Treenode && folder.hiddenFromTree && !in_tree && folder.self==&identity);
  assert(signals==1 && FO_SetFolderTreeVisible(&folder,FALSE) && signals==1);
  fail_insert=1; assert(!FO_SetFolderTreeVisible(&folder,TRUE));
  assert(!folder.Treenode && folder.hiddenFromTree && !in_tree);
  fail_insert=0; assert(FO_SetFolderTreeVisible(&folder,TRUE));
  assert(folder.Treenode==&node && !folder.hiddenFromTree && in_tree && folder.self==&identity);
  assert(signals==2 && FO_SetFolderTreeVisible(&folder,TRUE) && signals==2);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            cfile = pathlib.Path(tmp) / "check.c"
            executable = pathlib.Path(tmp) / "check"
            cfile.write_text(code)
            subprocess.run(["cc", "-std=gnu99", "-Wall", "-Wextra", "-Werror",
                            str(cfile), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True)


if __name__ == "__main__":
    unittest.main()
