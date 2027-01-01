"""Host checks for persisted folder-tree entries."""

import pathlib
import subprocess
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


class FolderTreePersistenceTest(unittest.TestCase):
    def test_created_folders_have_unique_ids_before_saving(self):
        source = (ROOT / "src/YAM_FO.c").read_text()
        start = source.index("BOOL FO_CreateFolder(")
        code = source[start:source.index("\n// Hide or restore", start)]
        harness = r'''
#include <assert.h>
#include <stddef.h>
#include <string.h>
typedef int BOOL;
enum { FALSE, TRUE };
enum FolderType { FT_INCOMING, FT_SENT };
enum { MUIM_NListtree_Insert, MUIM_NListtree_Remove,
       MUIV_NListtree_Insert_ListNode_Root, MUIV_NListtree_Insert_PrevNode_Tail,
       MUIV_NListtree_Remove_ListNode_Root, MUIF_NONE };
struct MUI_NListtree_TreeNode { int unused; };
struct FolderNode;
struct Folder {
  int ID;
  const char *Name;
  struct FolderNode *self;
  struct MUI_NListtree_TreeNode *Treenode;
};
struct FolderNode { struct Folder *folder; };
struct Main { struct { void *LT_FOLDERS; } GUI; };
static struct Main mainWindow;
static struct { void *folders; struct Main *MA; } globals, *G = &globals;
static struct Folder folders[2];
static struct FolderNode nodes[2];
static struct MUI_NListtree_TreeNode treeNode;
static int created, added, saved, seed;
#define ENTER() ((void)0)
#define RETURN(v) ((void)(v))
#define LockFolderList(l) ((void)(l))
#define UnlockFolderList(l) ((void)(l))
static struct Folder *FO_NewFolder(enum FolderType type, const char *path, const char *name) {
  struct Folder *folder = &folders[created++];
  (void)type; (void)path; memset(folder, 0, sizeof(*folder)); folder->Name = name;
  return folder;
}
static int GenerateFolderID(const struct Folder *folder) { (void)folder; return seed; }
static int IsUniqueFolderID(void *list, int id) {
  int i; (void)list;
  for(i = 0; i < added; i++) if(folders[i].ID == id) return FALSE;
  return TRUE;
}
static struct FolderNode *AddNewFolderNode(void *list, struct Folder *folder) {
  (void)list; assert(folder->ID != 0 && IsUniqueFolderID(list, folder->ID));
  nodes[added].folder = folder; return &nodes[added++];
}
static void *DoMethod(void *object, int method, ...) {
  (void)object; assert(method == MUIM_NListtree_Insert); return &treeNode;
}
static BOOL FO_SaveConfig(const struct Folder *folder) {
  assert(folder->ID != 0); saved++; return TRUE;
}
'''
        main = r'''
int main(void) {
  G->MA = &mainWindow;
  assert(FO_CreateFolder(FT_INCOMING, "incoming", "Inbox"));
  assert(folders[0].ID == 1 && saved == 1);
  seed = 1;
  assert(FO_CreateFolder(FT_SENT, "sent", "Sent"));
  assert(folders[1].ID == 2 && saved == 2);
  assert(folders[0].ID != folders[1].ID);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "created-folder-ids.c"
            executable = pathlib.Path(tmp) / "created-folder-ids"
            path.write_text(harness + code + main)
            subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                            str(path), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True)

    def test_new_folders_sort_newest_first(self):
        source = (ROOT / "src/FolderList.c").read_text()
        start = source.index("void InitFolder(")
        init = source[start:source.index("\n///", start)]
        source = (ROOT / "src/YAM_MA.c").read_text()
        start = source.index("static ULONG MA_GetSortType(")
        sort = source[start:source.index("\n///", start)]
        source = (ROOT / "src/mui/MainMailList.c").read_text()
        start = source.index("    case 4:", source.index("static int MailCompare("))
        date = source[start:source.index("    case 5:", start)]
        harness = r'''
#include <assert.h>
#include <string.h>
typedef unsigned long ULONG;
#define ENTER() ((void)0)
#define LEAVE() ((void)0)
#define TRUE 1
#define FALSE 0
#define MUIV_NList_SortTypeAdd_2Values (1UL << 31)
enum FolderType { FT_CUSTOM, FT_INCOMING, FT_DRAFTS, FT_GROUP };
struct MailList { int unused; };
struct Folder {
  struct MailList *messages;
  enum FolderType Type;
  int Sort[2], LastActive, JumpToUnread, JumpToRecent;
};
struct Mail { int Date; };
static int CompareDates(const int *first, const int *second) {
  return *second - *first;
}
static int compare(struct Mail *entry1, struct Mail *entry2, int column) {
  switch(column) {
''' + date + r'''
    default: assert(0); return 0;
  }
}
'''
        main = r'''
int main(void) {
  struct MailList messages;
  struct Folder folder = {0};
  struct Mail older = {10}, newer = {20};
  ULONG sort;
  int type;
  folder.messages = &messages;
  for(type = FT_CUSTOM; type <= FT_DRAFTS; type++) {
    InitFolder(&folder, type);
    assert(folder.messages == &messages);
    sort = MA_GetSortType(folder.Sort[0]);
    assert((sort & ~MUIV_NList_SortTypeAdd_2Values) == 4);
    assert(sort & MUIV_NList_SortTypeAdd_2Values);
    assert((sort & MUIV_NList_SortTypeAdd_2Values ?
            compare(&older, &newer, 4) : compare(&newer, &older, 4)) < 0);
    assert((sort & MUIV_NList_SortTypeAdd_2Values ?
            compare(&newer, &older, 4) : compare(&older, &newer, 4)) > 0);
    assert(compare(&newer, &newer, 4) == 0);
  }
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "new-folder-sort.c"
            executable = pathlib.Path(tmp) / "new-folder-sort"
            path.write_text(harness + init + sort + main)
            subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                            str(path), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True)

    def test_folder_request_tree_omits_hidden_entries(self):
        source = (ROOT / "src/mui/FolderRequestListtree.c").read_text()
        start = source.index("\nDECLARE(RefreshTree)\n")
        code = source[start:source.index("\n///", start)]
        harness = r'''
#include <assert.h>
#include <stdarg.h>
#include <stddef.h>
#include <string.h>
typedef unsigned long ULONG;
typedef void Object;
#define FALSE 0
#define TRUE 1
#define MUIF_NONE 0
#define TNF_LIST 1
#define TNF_OPEN 2
#define MUIV_NListtree_Insert_Flag_Active 4
#define MUIA_NListtree_Quiet 1
#define MUIM_NListtree_Clear 2
#define MUIM_NListtree_FindUserData 3
#define MUIM_NListtree_Insert 4
#define MUIV_NListtree_FindUserData_ListNode_Root NULL
#define MUIV_NListtree_Insert_ListNode_Root NULL
#define MUIV_NListtree_Insert_PrevNode_Tail NULL
#define setFlag(flags, bit) ((flags) |= (bit))
#define ENTER() ((void)0)
#define RETURN(x) ((void)0)
#define DECLARE(name) static int refresh(Object *obj, struct Data *data)
#define GETDATA ((void)0)
#define isGroupFolder(folder) ((folder)->group)
struct FolderNode;
struct Folder {
  char *Name;
  int hiddenFromTree, group;
  struct FolderNode *parent;
};
struct FolderNode { struct FolderNode *next; struct Folder *folder; };
struct MUI_NListtree_TreeNode {
  struct FolderNode *user;
  struct MUI_NListtree_TreeNode *parent;
  ULONG flags;
};
struct Data { struct Folder *excludeFolder, *prevFolder; };
struct Global { struct FolderNode *folders; };
static struct Global global, *G = &global;
static struct MUI_NListtree_TreeNode nodes[10];
static int count;
#define LockFolderListShared(list) ((void)(list))
#define UnlockFolderList(list) ((void)(list))
#define ForEachFolderNode(list, node) for((node) = (list); (node); (node) = (node)->next)
#define set(obj, attr, value) ((void)(obj), (void)(attr), (void)(value))
static void *DoMethod(Object *obj, int method, ...) {
  va_list ap;
  void *result = NULL;
  int i;
  (void)obj;
  va_start(ap, method);
  if(method == MUIM_NListtree_Clear)
    count = 0;
  else if(method == MUIM_NListtree_FindUserData) {
    struct FolderNode *find;
    (void)va_arg(ap, void *);
    find = va_arg(ap, struct FolderNode *);
    (void)va_arg(ap, int);
    for(i = 0; i < count; i++)
      if(nodes[i].user == find) result = &nodes[i];
  } else if(method == MUIM_NListtree_Insert) {
    struct MUI_NListtree_TreeNode *node = &nodes[count++];
    (void)va_arg(ap, char *);
    node->user = va_arg(ap, struct FolderNode *);
    node->parent = va_arg(ap, struct MUI_NListtree_TreeNode *);
    (void)va_arg(ap, void *);
    node->flags = va_arg(ap, ULONG);
    result = node;
  }
  va_end(ap);
  return result;
}
'''
        main = r'''
int main(void) {
  struct Folder group = {"Account", FALSE, TRUE, NULL};
  struct Folder inbox = {"Inbox", FALSE, FALSE, NULL};
  struct Folder local = {"Hidden local", TRUE, FALSE, NULL};
  struct Folder oldgroup = {"Hidden account", TRUE, TRUE, NULL};
  struct Folder excluded = {"Excluded", FALSE, FALSE, NULL};
  struct FolderNode n5 = {NULL, &excluded}, n4 = {&n5, &oldgroup};
  struct FolderNode n3 = {&n4, &local}, n2 = {&n3, &inbox}, n1 = {&n2, &group};
  struct Data data = {&excluded, &inbox};
  inbox.parent = &n1;
  G->folders = &n1;
  refresh(NULL, &data);
  assert(count == 2 && nodes[0].user == &n1 && nodes[1].user == &n2);
  assert(nodes[1].parent == &nodes[0]);
  assert(nodes[1].flags & MUIV_NListtree_Insert_Flag_Active);
  local.hiddenFromTree = FALSE;
  refresh(NULL, &data);
  assert(count == 3 && nodes[2].user == &n3 && nodes[2].parent == NULL);
  oldgroup.hiddenFromTree = FALSE;
  refresh(NULL, &data);
  assert(count == 4 && nodes[3].user == &n4);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "request-tree.c"
            executable = pathlib.Path(tmp) / "request-tree"
            path.write_text(harness + code + main)
            subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                            str(path), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True)

    def test_search_folder_tree_allows_manual_scrolling(self):
        source = (ROOT / "src/mui/SearchMailWindow.c").read_text()
        start = source.index("LT_FOLDERS = FolderRequestListtreeObject")
        tree = source[start:source.index("\n            End,", start)]
        self.assertIn("MUIA_NList_AutoVisible, FALSE", tree)
        self.assertIn("MUIA_NListtree_AutoVisible, MUIV_NListtree_AutoVisible_Off", tree)
        opening = source[source.index("\nDECLARE(Open)"):
                         source.index("\nDECLARE(Close)")]
        self.assertIn("if(folderSelected)\n      DoMethod(data->LT_FOLDERS, MUIM_NList_Jump, "
                      "MUIV_NList_Jump_Active_Center);", opening)

    def test_folder_tree_user_data_lookup_uses_pointer_identity(self):
        source = (ROOT / "src/mui/FolderListtree.c").read_text()
        self.assertIn("MUIA_NListtree_FindUserDataHook,  MUIV_NListtree_FindUserDataHook_PointerCompare", source)

    def test_config_changes_only_restore_local_folders_when_spam_is_disabled(self):
        source = (ROOT / "src/mui/ConfigWindow.c").read_text()
        start = source.index("static BOOL PrepareLocalFoldersForConfigChange(")
        code = source[start:source.index("/// NewPrefsFile", start)]
        harness = r'''
#include <assert.h>
typedef int BOOL;
#define TRUE 1
#define FALSE 0
#define cp_Spam 0
struct Config { int SpamFilterEnabled; };
static struct Config current, edited, *C=&current, *CE=&edited;
static struct { int AccountFolderLayout; } global, *G=&global;
static int calls, success = TRUE;
static BOOL FO_ShowHiddenLocalFolders(void) { calls++; return success; }
'''
        main = r'''
int main(void) {
  BOOL visited[] = { TRUE };
  G->AccountFolderLayout = TRUE;
  assert(PrepareLocalFoldersForConfigChange(visited) && calls == 0);
  C->SpamFilterEnabled = TRUE; CE->SpamFilterEnabled = TRUE;
  assert(PrepareLocalFoldersForConfigChange(visited) && calls == 0);
  CE->SpamFilterEnabled = FALSE; visited[0] = FALSE;
  assert(PrepareLocalFoldersForConfigChange(visited) && calls == 0);
  visited[0] = TRUE;
  assert(PrepareLocalFoldersForConfigChange(visited) && calls == 1);
  success = FALSE;
  assert(!PrepareLocalFoldersForConfigChange(visited) && calls == 2);
  G->AccountFolderLayout = FALSE;
  assert(PrepareLocalFoldersForConfigChange(visited) && calls == 2);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "test.c"
            executable = pathlib.Path(tmp) / "test"
            path.write_text(harness + code + main)
            subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                            str(path), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True)

    def test_unconfigured_empty_layout_and_restoration(self):
        source = (ROOT / "src/YAM_FO.c").read_text(encoding="latin-1")
        start = source.index("static const enum FolderType localStandardTypes[]")
        end = source.index("/// StripMailDir", start)
        code = r'''
#include <assert.h>
#include <stdarg.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef int BOOL;
typedef long IPTR;
typedef void Object;
#define TRUE 1
#define FALSE 0
#define E(...) ((void)0)
enum FolderType { FT_INCOMING, FT_DRAFTS, FT_OUTGOING, FT_SENT, FT_TRASH, FT_SPAM, FT_NUM, FT_GROUP };
struct Folder;
struct FolderNode { struct FolderNode *next; struct Folder *folder; };
struct MUI_NListtree_TreeNode {
  struct FolderNode *tn_User;
  unsigned int children;
};
struct Folder {
  enum FolderType Type;
  int hiddenFromTree, Total, protected, indexOK;
  char Name[64], imapAccountKey[64];
  struct FolderNode *parent, *self;
  struct MUI_NListtree_TreeNode *Treenode;
};
struct MailServerNode { struct MailServerNode *next; };
struct List { struct MailServerNode *first; };
struct MainWindow { struct { Object *LT_FOLDERS; } GUI; };
static struct MainWindow main_window;
static struct { int AccountFolderLayout; struct FolderNode *folders; struct MainWindow *MA; } globals={0,NULL,&main_window}, *G=&globals;
static struct { struct List pop3ServerList, imapServerList; } config, *C=&config;
static struct Folder folders[FT_NUM], *current;
static int main_thread=1, fail_hide=-1, fail_restore=-1, clears, absent=-1;
static int save_calls;
static int reenter_indexes, reentry_calls;
static struct MUI_NListtree_TreeNode *active;
#define LOCAL_FOLDER_GROUP_KEY "YAM_LOCAL_FOLDERS_V1"
#define SIZE_NAME 64
#define MUIF_NONE 0
#define TNF_LIST 1
#define TNF_OPEN 2
#define MUIM_NListtree_Insert 1
#define MUIM_NListtree_Move 2
#define MUIM_NListtree_GetEntry 3
#define MUIA_NListtree_Active 4
#define MUIV_NListtree_Insert_ListNode_Root NULL
#define MUIV_NListtree_Insert_PrevNode_Tail NULL
#define MUIV_NListtree_Move_OldListNode_Root NULL
#define MUIV_NListtree_Move_NewListNode_Root NULL
#define MUIV_NListtree_Move_NewTreeNode_Tail (-1)
#define MUIV_NListtree_GetEntry_Position_Head 0
#define ForEachFolderNode(list, node) for((node)=(list); (node)!=NULL; (node)=(node)->next)
#define IterateList(list, type, server) \
  for((server)=(list)->first; (server)!=NULL; (server)=(server)->next)
#define isProtectedFolder(folder) ((folder)->protected)
#define isGroupFolder(folder) ((folder)->Type == FT_GROUP)
#define LockFolderList(list) ((void)0)
#define UnlockFolderList(list) ((void)0)
#define LockFolderListShared(list) ((void)0)
#define UnlockFolderList(list) ((void)0)
#define tr(id) "Local folders"
static size_t strlcpy(char *dest, const char *src, size_t size) {
  size_t len=strlen(src);
  if(size) { size_t n=len<size-1 ? len : size-1; memcpy(dest,src,n); dest[n]=0; }
  return len;
}
static int IsMainThread(void) { return main_thread; }
static struct FolderNode *AddNewFolderNode(struct FolderNode *list, struct Folder *folder) {
  struct FolderNode *node=calloc(1,sizeof(*node)), **tail=&G->folders;
  (void)list; assert(node); node->folder=folder;
  while(*tail) tail=&(*tail)->next;
  *tail=node; return node;
}
static void RemoveFolderNode(struct FolderNode *list, struct FolderNode *node) {
  struct FolderNode **link=&G->folders; (void)list;
  while(*link && *link!=node) link=&(*link)->next;
  assert(*link==node); *link=node->next;
}
static void DeleteFolderNode(struct FolderNode *node) { free(node); }
static void InitFolder(struct Folder *folder, enum FolderType type) { folder->Type=type; }
static void FreeFolder(struct Folder *folder) { free(folder); }
static IPTR DoMethod(Object *obj, int method, ...) {
  va_list ap; struct MUI_NListtree_TreeNode *node;
  (void)obj; va_start(ap,method);
  if(method==MUIM_NListtree_Insert) {
    struct FolderNode *user;
    (void)va_arg(ap,const char *);
    user=va_arg(ap,struct FolderNode *);
    node=calloc(1,sizeof(*node)); assert(node); node->tn_User=user;
    va_end(ap); return (IPTR)node;
  }
  if(method==MUIM_NListtree_Move) {
    struct MUI_NListtree_TreeNode *oldParent=va_arg(ap,struct MUI_NListtree_TreeNode *);
    node=va_arg(ap,struct MUI_NListtree_TreeNode *);
    struct MUI_NListtree_TreeNode *newParent=va_arg(ap,struct MUI_NListtree_TreeNode *);
    if(oldParent) { assert(oldParent->children>0); oldParent->children--; }
    if(newParent) newParent->children++;
    node->tn_User->folder->parent=newParent ? newParent->tn_User : NULL;
    va_end(ap); return TRUE;
  }
  if(method==MUIM_NListtree_GetEntry) {
    node=va_arg(ap,struct MUI_NListtree_TreeNode *);
    (void)va_arg(ap,int); (void)va_arg(ap,int);
    va_end(ap); return node->children ? 1 : 0;
  }
  va_end(ap); return 0;
}
static IPTR xget(Object *obj, int attr) { (void)obj; assert(attr==MUIA_NListtree_Active); return (IPTR)active; }
static struct Folder *FO_GetFolderByType(enum FolderType type, int *pos) {
  assert(pos == NULL);
  return (int)type == absent ? NULL : &folders[type];
}
BOOL FO_HideUnconfiguredLocalFolders(void);
static int MA_GetIndex(struct Folder *folder) {
  if(reenter_indexes > 0) {
    reenter_indexes--;
    reentry_calls++;
    assert(FO_HideUnconfiguredLocalFolders());
  }
  return folder->indexOK;
}
static struct Folder *GetCurrentFolder(void) { return current; }
static void MA_ClearFolderSelection(void) { current=NULL; clears++; }
static BOOL FO_SaveTree(void) { save_calls++; return TRUE; }
static int FO_SetFolderTreeVisible(struct Folder *folder, int visible) {
  int id=-1, i;
  for(i=0;i<FT_NUM;i++) if(folder==&folders[i]) id=i;
  if(id>=0 && ((!visible && id==fail_hide) || (visible && id==fail_restore)))
    return FALSE;
  if(visible && folder->Treenode==NULL) {
    folder->Treenode=calloc(1,sizeof(*folder->Treenode));
    assert(folder->Treenode); folder->Treenode->tn_User=folder->self;
  }
  if(!visible && folder->Type==FT_GROUP && folder->Treenode->children)
    return FALSE;
  folder->hiddenFromTree=!visible;
  if(!visible) folder->Treenode=NULL;
  return TRUE;
}
''' + source[start:end] + r'''
static void reset(void) {
  int i;
  struct FolderNode *node;
  while(G->folders) { node=G->folders; G->folders=node->next; free(node); }
  memset(folders,0,sizeof(folders));
  memset(&main_window,0,sizeof(main_window));
  G->MA=&main_window; G->folders=NULL;
  for(i=0;i<FT_NUM;i++) {
    folders[i].Type=(enum FolderType)i;
    folders[i].indexOK=1;
    folders[i].self=AddNewFolderNode(G->folders,&folders[i]);
    folders[i].Treenode=calloc(1,sizeof(*folders[i].Treenode));
    assert(folders[i].Treenode); folders[i].Treenode->tn_User=folders[i].self;
  }
  G->AccountFolderLayout=1;
  C->pop3ServerList.first=C->imapServerList.first=NULL;
  current=&folders[FT_INCOMING];
  main_thread=1; fail_hide=fail_restore=absent=-1; clears=0; save_calls=0; active=NULL;
  reenter_indexes=reentry_calls=0;
}
static void all_visible(void) {
  int i; for(i=0;i<FT_NUM;i++) assert(!folders[i].hiddenFromTree);
}
int main(void) {
  struct MailServerNode account={NULL};
  struct FolderNode *node;
  int i, saved;
  reset(); G->AccountFolderLayout=0;
  assert(FO_HideUnconfiguredLocalFolders()); all_visible(); assert(!clears);
  reset(); C->pop3ServerList.first=&account;
  assert(FO_HideUnconfiguredLocalFolders()); all_visible();
  reset(); C->imapServerList.first=&account;
  assert(FO_HideUnconfiguredLocalFolders());
  for(i=0;i<FT_NUM;i++) assert(folders[i].hiddenFromTree);
  assert(clears==1 && !current);
  reset(); folders[FT_SENT].Total=1;
  assert(FO_HideUnconfiguredLocalFolders());
  for(i=0;i<FT_NUM;i++) assert(folders[i].hiddenFromTree == (i!=FT_SENT));
  for(node=G->folders;node;node=node->next)
    if(node->folder->Type==FT_GROUP && !strcmp(node->folder->imapAccountKey,LOCAL_FOLDER_GROUP_KEY))
      break;
  assert(node && folders[FT_SENT].parent==node && node->folder->Treenode->children==1);
  folders[FT_DRAFTS].Total=1;
  assert(FO_HideUnconfiguredLocalFolders());
  assert(folders[FT_DRAFTS].parent==node && node->folder->Treenode->children==2);
  saved=save_calls;
  assert(FO_HideUnconfiguredLocalFolders());
  assert(save_calls==saved);
  folders[FT_SENT].Total=folders[FT_DRAFTS].Total=0;
  assert(FO_HideUnconfiguredLocalFolders());
  assert(node->folder->hiddenFromTree && node->folder->Treenode==NULL);
  for(i=0;i<FT_NUM;i++) assert(folders[i].hiddenFromTree);
  assert(FO_ShowHiddenLocalFolders()); all_visible();
  reset(); folders[FT_DRAFTS].indexOK=0;
  assert(FO_HideUnconfiguredLocalFolders());
  assert(!folders[FT_DRAFTS].hiddenFromTree && folders[FT_INCOMING].hiddenFromTree);
  reset(); folders[FT_OUTGOING].protected=1;
  assert(FO_HideUnconfiguredLocalFolders());
  assert(!folders[FT_OUTGOING].hiddenFromTree && folders[FT_INCOMING].hiddenFromTree);
  reset(); folders[FT_INCOMING].protected=1; folders[FT_INCOMING].Total=1;
  assert(FO_HideUnconfiguredLocalFolders());
  for(node=G->folders;node;node=node->next)
    if(node->folder->Type==FT_GROUP && !strcmp(node->folder->imapAccountKey,LOCAL_FOLDER_GROUP_KEY))
      break;
  assert(node && folders[FT_INCOMING].parent==node);
  reset(); absent=FT_DRAFTS;
  assert(FO_HideUnconfiguredLocalFolders());
  assert(folders[FT_INCOMING].hiddenFromTree);
  reset(); folders[FT_TRASH].parent=folders[FT_TRASH].self;
  assert(FO_HideUnconfiguredLocalFolders());
  assert(!folders[FT_TRASH].hiddenFromTree && folders[FT_INCOMING].hiddenFromTree);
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
  reset(); folders[FT_SENT].Total=1; reenter_indexes=20;
  assert(FO_HideUnconfiguredLocalFolders());
  assert(reentry_calls==12 && save_calls==1 && !folders[FT_SENT].hiddenFromTree);
  reset(); folders[FT_DRAFTS].indexOK=0; reenter_indexes=20;
  assert(FO_HideUnconfiguredLocalFolders());
  assert(reentry_calls==12 && !folders[FT_DRAFTS].hiddenFromTree);
  reenter_indexes=0; fail_hide=FT_DRAFTS; folders[FT_DRAFTS].indexOK=1;
  assert(!FO_HideUnconfiguredLocalFolders());
  fail_hide=-1; assert(FO_HideUnconfiguredLocalFolders());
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

    def test_saved_english_local_group_name_is_translated(self):
        source = (ROOT / "src/YAM_FO.c").read_text(encoding="latin-1")
        start = source.index('if(strcmp(fnode_root->folder->imapAccountKey, LOCAL_FOLDER_GROUP_KEY)')
        end = source.index('else if(strncmp(buffer, "@IMAPDIR "', start)
        body = source[start:end].rsplit("}", 1)[0]
        code = r'''
#include <assert.h>
#include <string.h>
#include <strings.h>
typedef struct { char Name[80]; const char *imapAccountKey; int Treenode; } Folder;
static Folder folder = {"Local Folders", "local", 1};
static struct { Folder *folder; } node = {&folder}, *fnode_root = &node;
static int saveTree, renamed, lv;
#define LOCAL_FOLDER_GROUP_KEY "local"
#define stricmp strcasecmp
#define MSG_FO_LOCAL_FOLDERS 1
#define tr(x) "Lokala mappar"
#define MUIM_NListtree_Rename 1
#define MUIF_NONE 0
#define TRUE 1
#define strlcpy(dst, src, size) strcpy(dst, src)
#define DoMethod(...) (++renamed)
static void restore(void) {
BODY
}
int main(void) {
  (void)lv;
  restore();
  assert(!strcmp(folder.Name, "Lokala mappar") && renamed == 1 && saveTree);
  strcpy(folder.Name, "My folders"); saveTree = renamed = 0;
  restore();
  assert(!strcmp(folder.Name, "My folders") && !renamed && !saveTree);
  strcpy(folder.Name, "Local folders"); folder.imapAccountKey = "other";
  restore();
  assert(!strcmp(folder.Name, "Local folders") && !renamed && !saveTree);
}
'''.replace("BODY", body)
        with tempfile.TemporaryDirectory() as tmp:
            cfile = pathlib.Path(tmp) / "check.c"
            executable = pathlib.Path(tmp) / "check"
            cfile.write_text(code)
            subprocess.run(["cc", "-Wall", "-Wextra", "-Werror", str(cfile),
                            "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True)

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
#define LOCAL_FOLDER_GROUP_KEY "YAM_LOCAL_FOLDERS_V1"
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
  struct Folder localGroup = {.Name="Local folders", .imapAccountKey=LOCAL_FOLDER_GROUP_KEY,
                              .group=1, .hiddenFromTree=1};
  struct Folder visible = {.Name="Inbox", .Path="account/INBOX", .ID=43};
  struct FolderNode d={NULL,&visible}, c={&d,&localGroup}, b={&c,&account}, a={&b,&local};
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
