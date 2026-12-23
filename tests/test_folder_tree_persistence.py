"""Host checks for persisted folder-tree entries."""

import pathlib
import subprocess
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


class FolderTreePersistenceTest(unittest.TestCase):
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
        end = source.index("/// StripMailDir", start)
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
