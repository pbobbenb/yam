"""Exercise IMAP folder hierarchy migration with host-side MUI stubs."""

import pathlib
import subprocess
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]
KINDS = (ROOT / "src/tcp/imap.h").read_text().split("enum IMAPMailboxKind", 1)[1].split(";", 1)[0]
KINDS = "enum IMAPMailboxKind" + KINDS + ";\n"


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


class IMAPHierarchyTest(unittest.TestCase):
    def test_account_folder_tree_flattens_and_regroups_without_losing_hierarchy(self):
        source = (ROOT / "src/mui/YAMApplication.c").read_text()
        code = section(source, "static BOOL IsFolderBelowIMAPAccount(",
                       "// Decode IMAP modified UTF-7")
        harness = r'''
#include <assert.h>
#include <stdio.h>
#include <stdarg.h>
#include <stddef.h>
#include <stdlib.h>
#include <string.h>
typedef int BOOL;
typedef long IPTR;
typedef unsigned long ULONG;
typedef struct Tree Object;
#define TRUE 1
#define FALSE 0
#define MUIF_NONE 0
#define TNF_LIST 1
#define TNF_OPEN 2
#define MUIM_NListtree_GetEntry 1
#define MUIM_NListtree_Move 2
#define MUIV_NListtree_GetEntry_ListNode_Root NULL
#define MUIV_NListtree_GetEntry_Position_Head 0
#define MUIV_NListtree_GetEntry_Flag_SameLevel 1
#define MUIV_NListtree_Move_OldListNode_Root NULL
#define MUIV_NListtree_Move_NewListNode_Root NULL
#define MUIV_NListtree_Move_NewTreeNode_Tail (-1)
#define MUIA_NListtree_Active 1
#define MUIA_MainFolderListtree_TreeChanged 2
#define SIZE_PATHFILE 128
#define SIZE_NAME 64
#define isGroupFolder(folder) ((folder)->group)
#define ForEachFolderNode(list, node) for((node)=(list); (node)!=NULL; (node)=(node)->next)
#define IterateList(list, type, node) for((node)=(list)->first; (node)!=NULL; (node)=(node)->next)
#define isServerActive(server) ((server)!=NULL)
#define LockFolderListShared(list) ((void)0)
#define UnlockFolderList(list) ((void)0)
#define set(...) ((void)0)
#define E(...) ((void)0)
static size_t strlcpy(char *dest, const char *src, size_t size) {
  size_t len = strlen(src);
  if (size) { size_t n = len < size - 1 ? len : size - 1; memcpy(dest, src, n); dest[n] = 0; }
  return len;
}
struct Folder;
struct FolderNode { struct FolderNode *next; struct Folder *folder; };
#define TreeNode MUI_NListtree_TreeNode
struct MUI_NListtree_TreeNode {
  struct FolderNode *tn_User;
  struct TreeNode *parent, *child, *next;
};
struct Tree { struct TreeNode *root; };
struct Folder {
  int group, hiddenFromTree;
  char imapAccountDir[32], imapAccountKey[32], imapMailbox[32];
  struct FolderNode *parent, *self;
  struct TreeNode *Treenode;
};
struct MailServerNode { char hostname[32]; struct MailServerNode *next; };
struct ServerList { struct MailServerNode *first; };
struct MainWindow { struct { Object *LT_FOLDERS; } GUI; };
struct Global { struct FolderNode *folders; struct MainWindow *MA; int AccountFolderLayout; };
struct Config { struct ServerList imapServerList; };
static struct Config config, edited, *C=&config, *CE;
static struct Tree tree;
static struct MainWindow main_window;
static struct Global global={NULL,&main_window,0}, *G=&global;
static struct Folder *current;
static struct TreeNode *active;
static BOOL saveTree=TRUE, saveConfig=TRUE;
static int saveCalls;
static void BuildIMAPFolderNames(const struct MailServerNode *server, const char *mailbox,
                                 char *path, size_t pathSize, char *name, size_t nameSize) {
  snprintf(path, pathSize, "key:%s%s%s", server->hostname, *mailbox ? ":" : "", mailbox);
  snprintf(name, nameSize, "%s", mailbox);
}
static struct Folder *FindIMAPGroup(const char *key) {
  struct FolderNode *node;
  ForEachFolderNode(G->folders, node)
    if(isGroupFolder(node->folder) && !strcmp(node->folder->imapAccountKey,key))
      return node->folder;
  return NULL;
}
static struct FolderNode *AddFolder(struct Folder *folder) {
  struct FolderNode *node=calloc(1,sizeof(*node)), **tail=&G->folders;
  assert(node); node->folder=folder; folder->self=node;
  while(*tail) tail=&(*tail)->next;
  *tail=node; return node;
}
static struct TreeNode *AddNode(struct TreeNode *parent, struct Folder *folder) {
  struct TreeNode *node=calloc(1,sizeof(*node)), **tail;
  assert(node); node->tn_User=folder->self; node->parent=parent;
  folder->Treenode=node; folder->parent=parent ? parent->tn_User : NULL;
  tail=parent ? &parent->child : &tree.root;
  while(*tail) tail=&(*tail)->next;
  *tail=node; return node;
}
static IPTR DoMethod(void *obj, int method, ...) {
  va_list ap; struct TreeNode *list, *node;
  (void)obj; va_start(ap,method);
  if(method==MUIM_NListtree_GetEntry) {
    list=va_arg(ap,struct TreeNode *);
    if(list==NULL) list=(struct TreeNode *)&tree;
    {
      int position=va_arg(ap,int);
      node=list==(struct TreeNode *)&tree ? tree.root : list->child;
      while(node && position-- > 0) node=node->next;
    }
    va_end(ap); return (IPTR)node;
  }
  if(method==MUIM_NListtree_Move) {
    struct TreeNode *oldParent=va_arg(ap,struct TreeNode *);
    node=va_arg(ap,struct TreeNode *);
    struct TreeNode *newParent=va_arg(ap,struct TreeNode *);
    struct TreeNode **link=oldParent ? &oldParent->child : &tree.root;
    while(*link && *link!=node) link=&(*link)->next;
    assert(*link==node); *link=node->next;
    node->parent=newParent; node->next=NULL;
    link=newParent ? &newParent->child : &tree.root;
    while(*link) link=&(*link)->next;
    *link=node;
    node->tn_User->folder->parent=newParent ? newParent->tn_User : NULL;
    va_end(ap); return TRUE;
  }
  va_end(ap); return 0;
}
static IPTR xget(Object *obj, int attr) { (void)obj; assert(attr==MUIA_NListtree_Active); return (IPTR)active; }
static struct Folder *GetCurrentFolder(void) { return current; }
static void MA_ClearFolderSelection(void) { current=NULL; active=NULL; }
static BOOL FO_SaveConfig(struct Folder *folder) { (void)folder; return saveConfig; }
static BOOL FO_SaveTree(void) { saveCalls++; return saveTree; }
static BOOL FO_SetFolderTreeVisible(struct Folder *folder, BOOL visible) {
  if(visible) {
    if(!folder->hiddenFromTree) return folder->Treenode!=NULL;
    if(folder->Treenode) return FALSE;
    AddNode(NULL,folder); folder->hiddenFromTree=FALSE;
  } else {
    struct TreeNode **link=&tree.root;
    if(folder->hiddenFromTree) return folder->Treenode==NULL;
    if(folder->Treenode->child) return FALSE;
    while(*link && *link!=folder->Treenode) link=&(*link)->next;
    assert(*link==folder->Treenode); *link=folder->Treenode->next;
    folder->Treenode=NULL; folder->hiddenFromTree=TRUE;
  }
  return TRUE;
}
'''
        main = r'''
int main(void) {
  struct Folder account={.group=1}, inbox={0}, hierarchy={.group=1},
    child={0}, foreign={0}, local={0}, secondAccount={.group=1};
  struct MailServerNode server1={"host1",NULL}, server2={"host2",NULL},
                        pending1={"pending1",NULL}, pending2={"pending2",NULL};
  struct TreeNode *accountNode, *hierarchyNode, *childNode;
  strcpy(account.imapAccountDir,"imap-one");
  strcpy(account.imapAccountKey,"key:host1");
  strcpy(inbox.imapAccountDir,"imap-one");
  strcpy(inbox.imapAccountKey,"key:host1");
  strcpy(inbox.imapMailbox,"INBOX");
  strcpy(child.imapAccountDir,"imap-one");
  strcpy(child.imapAccountKey,"key:host1");
  strcpy(child.imapMailbox,"Archive/Child");
  strcpy(foreign.imapAccountDir,"imap-two");
  AddFolder(&account); accountNode=AddNode(NULL,&account);
  AddFolder(&inbox); AddNode(accountNode,&inbox);
  AddFolder(&hierarchy); hierarchyNode=AddNode(accountNode,&hierarchy);
  AddFolder(&child); childNode=AddNode(hierarchyNode,&child);
  AddFolder(&foreign); AddNode(NULL,&foreign);
  AddFolder(&local); AddNode(NULL,&local);
  assert(MoveIMAPAccountFolders(&account,FALSE));
  assert(account.hiddenFromTree && account.Treenode==NULL);
  assert(inbox.parent==NULL && inbox.Treenode!=NULL);
  assert(hierarchy.parent==NULL && hierarchy.Treenode==hierarchyNode);
  assert(child.parent==hierarchy.self && child.Treenode==childNode);
  assert(foreign.parent==NULL && local.parent==NULL);
  assert(!strcmp(hierarchy.imapAccountDir,"imap-one"));
  assert(MoveIMAPAccountFolders(&account,TRUE));
  assert(!account.hiddenFromTree && account.Treenode!=NULL);
  assert(inbox.parent==account.self && hierarchy.parent==account.self);
  assert(child.parent==hierarchy.self && foreign.parent==NULL && local.parent==NULL);
  assert(MoveIMAPAccountFolders(&account,TRUE));
  assert(inbox.parent==account.self && hierarchy.parent==account.self);
  assert(saveCalls>=2);
  assert(MoveIMAPAccountFolders(&account,TRUE));
  saveConfig=FALSE;
  inbox.imapAccountDir[0]='\0';
  inbox.parent=account.self;
  inbox.Treenode->parent=account.Treenode;
  assert(!MoveIMAPAccountFolders(&account,FALSE));
  assert(inbox.imapAccountDir[0]=='\0');
  saveConfig=TRUE;
  assert(MoveIMAPAccountFolders(&account,TRUE));
  G->AccountFolderLayout=TRUE;
  CE=&edited; CE->imapServerList.first=&pending1;
  assert(UseFlatIMAPAccountTree(&pending1));
  C->imapServerList.first=&server1;
  assert(UseFlatIMAPAccountTree(&server1));
  pending1.next=&pending2;
  assert(!UseFlatIMAPAccountTree(&pending1));
  assert(UseFlatIMAPAccountTree(&server1));
  pending1.next=NULL;
  assert(UpdateIMAPAccountFolderTree(TRUE));
  assert(account.hiddenFromTree && inbox.parent==NULL && hierarchy.parent==NULL);
  strcpy(secondAccount.imapAccountDir,"imap-two");
  strcpy(secondAccount.imapAccountKey,"key:host2");
  AddFolder(&secondAccount); AddNode(NULL,&secondAccount);
  server1.next=&server2;
  assert(!UseFlatIMAPAccountTree(&server1));
  assert(UseFlatIMAPAccountTree(&pending1));
  assert(UpdateIMAPAccountFolderTree(FALSE));
  assert(!account.hiddenFromTree && inbox.parent==account.self && hierarchy.parent==account.self);
  assert(foreign.parent==secondAccount.self);
  return 0;
}
'''
        run_c(harness + code + main)

    def test_modified_utf7_mailbox_decoding(self):
        source = (ROOT / "src/mui/YAMApplication.c").read_text()
        code = section(source, "static BOOL DecodeIMAPMailboxUTF8(",
                       "static void DecodeIMAPDisplayName(")
        harness = r'''
#include <assert.h>
#include <stddef.h>
#include <string.h>
typedef int BOOL;
#define TRUE 1
#define FALSE 0
'''
        main = r'''
int main(void) {
  char out[128];
  assert(DecodeIMAPMailboxUTF8("Skr&AOQ-ppost", out, sizeof(out)));
  assert(!strcmp(out, "Skr\xc3\xa4ppost"));
  assert(DecodeIMAPMailboxUTF8("A &- B", out, sizeof(out)));
  assert(!strcmp(out, "A & B"));
  assert(DecodeIMAPMailboxUTF8("&2D3eAA-", out, sizeof(out)));
  assert(!strcmp(out, "\xf0\x9f\x98\x80"));
  assert(!DecodeIMAPMailboxUTF8("&AOQ", out, sizeof(out)));
  assert(!DecodeIMAPMailboxUTF8("&AOR-", out, sizeof(out)));
  assert(!DecodeIMAPMailboxUTF8("&2AA-", out, sizeof(out)));
  assert(!DecodeIMAPMailboxUTF8("&AAA-", out, sizeof(out)));
  assert(!DecodeIMAPMailboxUTF8("Skr&AOQ-ppost", out, 4));
  return 0;
}
'''
        run_c(harness + code + main)

    def test_list_retains_server_hierarchy_delimiter(self):
        source = (ROOT / "src/tcp/imap.c").read_text()
        code = section(source, "static char *ParseIMAPString(",
                       "static BOOL PruneConfirmedIMAPDraftHistory(")
        harness = r'''
#include <assert.h>
#include <ctype.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
typedef int BOOL;
#define TRUE 1
#define FALSE 0
#define stricmp strcasecmp
#define strnicmp strncasecmp
struct IMAPMailbox { struct IMAPMailbox *next; char *name; char delimiter; int sortOrder; };
'''
        main = r'''
int main(void) {
  struct IMAPMailbox *list = NULL, *m, *next;
  assert(CollectMailbox("* LIST () \".\" \"Arkiv.FAU\"", &list));
  assert(CollectMailbox("* LIST () NIL \"Plain.Name\"", &list));
  assert(CollectMailbox("* LIST () \"/\" \"Parent/Child\"", &list));
  assert(CollectMailbox("* LIST (\\Noselect) \".\" \"Arkiv\"", &list));
  assert(CollectMailbox("* LIST (\\Sent) \"/\" \"INBOX/Skickade\"", &list));
  assert(CollectMailbox("* LIST (\\Trash) \"/\" \"Bin\"", &list));
  assert(CollectMailbox("* LIST (\\Archive) \"/\" \"Sent\"", &list));
  assert(CollectMailbox("* LIST () \"/\" \"INBOX\"", &list));
  assert(CollectMailbox("* LIST () \"/\" \"Drafts\"", &list));
  assert(CollectMailbox("* LIST () \"/\" \"Archive/Sent\"", &list));
  for (m = list; m; m = next) {
    next = m->next;
    if (!strcmp(m->name, "Arkiv.FAU")) assert(m->delimiter == '.');
    else if (!strcmp(m->name, "Plain.Name")) assert(m->delimiter == 0);
    else if (!strcmp(m->name, "Parent/Child")) assert(m->delimiter == '/');
    else if (!strcmp(m->name, "INBOX/Skickade")) assert(m->sortOrder == IMAP_MAILBOX_SENT);
    else if (!strcmp(m->name, "Bin")) assert(m->sortOrder == IMAP_MAILBOX_TRASH);
    else if (!strcmp(m->name, "Sent")) assert(m->sortOrder == IMAP_MAILBOX_ARCHIVE);
    else if (!strcmp(m->name, "INBOX")) assert(m->sortOrder == IMAP_MAILBOX_INBOX);
    else if (!strcmp(m->name, "Drafts")) assert(m->sortOrder == IMAP_MAILBOX_DRAFTS);
    else if (!strcmp(m->name, "Archive/Sent")) assert(m->sortOrder == IMAP_MAILBOX_ARCHIVE);
    else assert(0);
    free(m->name); free(m);
  }
  return 0;
}
'''
        run_c(harness + KINDS + code + main)

    def test_disk_names_are_readable_and_safe(self):
        source = (ROOT / "src/tcp/imap.c").read_text()
        code = section(source, "// make a string safe for use as one directory name",
                       "///\n// restore the previous checkpoint")
        harness = r'''
#include <assert.h>
#include <stdio.h>
#include <string.h>
typedef int BOOL;
#define TRUE 1
#define FALSE 0
#define SIZE_FILE 108
#define IsStrEmpty(s) (*(s) == 0)
struct MailServerNode { char description[30], hostname[30]; };
'''
        main = r'''
int main(void) {
  struct MailServerNode msn = { "Bobben-ami", "imap.example.org" };
  char dir[SIZE_FILE], path[256], other[256];
  BuildIMAPAccountDirName(&msn, dir, sizeof(dir));
  assert(!strcmp(dir, "Bobben-ami"));
  BuildIMAPMailboxPath(dir, "INBOX", '.', path, sizeof(path));
  assert(!strcmp(path, "Bobben-ami/INBOX"));
  BuildIMAPMailboxPath(dir, "Arkiv/FAU", '/', path, sizeof(path));
  assert(!strcmp(path, "Bobben-ami/Arkiv.FAU"));
  BuildIMAPMailboxPath(dir, "a:b", '.', path, sizeof(path));
  BuildIMAPMailboxPath(dir, "a_b", '.', other, sizeof(other));
  assert(strcmp(path, other) != 0 && !strchr(strchr(path, '/') + 1, ':'));
  BuildIMAPMailboxPath(dir, "..", '.', path, sizeof(path));
  assert(strncmp(strchr(path, '/') + 1, "..", 2) != 0);
  memset(other, 'x', 200); other[200] = 0;
  BuildIMAPMailboxPath(dir, other, '.', path, sizeof(path));
  assert(strlen(strchr(path, '/') + 1) < SIZE_FILE);
  BuildIMAPNewMailboxPath(dir, other, '.', path, sizeof(path));
  assert(strlen(strchr(path, '/') + 1) == 25);
  other[199] = 'y';
  BuildIMAPNewMailboxPath(dir, other, '.', other, sizeof(other));
  assert(strcmp(path, other));
  strcpy(msn.description, "abcdefghijklmnopqrstuvwxyz123");
  BuildIMAPAccountDirName(&msn, dir, sizeof(dir));
  assert(strlen(dir) == 25);
  return 0;
}
'''
        run_c(harness + code + main)

    def test_existing_mailboxes_are_reused_and_nested(self):
        source = (ROOT / "src/mui/YAMApplication.c").read_text()
        code = (section(source, "static struct Folder *FindIMAPGroup(",
                        "static BOOL IsFolderBelowIMAPAccount(") +
                section(source, "static BOOL UseFlatIMAPAccountTree(",
                        "// Decode IMAP modified UTF-7") +
                section(source, "static BOOL DecodeIMAPMailboxUTF8(",
                        "///\n/// OVERLOAD(MUIM_ThreadFinished)"))
        imap = (ROOT / "src/tcp/imap.c").read_text()
        path_code = section(imap, "// make a string safe for use as one directory name",
                            "///\n// restore the previous checkpoint")
        harness = r'''
#include <assert.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
typedef long IPTR;
typedef unsigned long ULONG;
typedef int BOOL;
#define TRUE 1
#define FALSE 0
#define SIZE_NAME 30
#define SIZE_PATHFILE 256
#define SIZE_FILE 108
#define FT_NUM 3
#define FIT_NONEXIST 1
#define FI_TYPE 0
#define DOSFALSE 0
#define stricmp strcasecmp
enum FolderType { FT_CUSTOM, FT_GROUP, FT_INCOMING, FT_OUTGOING, FT_SENT, FT_TRASH, FT_SPAM, FT_DRAFTS };
#define TNF_LIST 1
#define TNF_OPEN 2
#define MUIF_NONE 0
#define MUIM_NListtree_Insert 1
#define MUIM_NListtree_Move 2
#define MUIM_NListtree_Rename 3
#define MUIM_MainFolderListtree_RefreshIMAPFolder 4
#define MUIV_NListtree_Insert_ListNode_Root NULL
#define MUIV_NListtree_Insert_PrevNode_Tail NULL
#define MUIV_NListtree_Move_OldListNode_Root NULL
#define MUIV_NListtree_Move_NewListNode_Root NULL
#define MUIV_NListtree_Move_NewTreeNode_Tail NULL
#define MUIA_NListtree_Quiet 1
#define MSG_FO_LAYOUT_FAILED 5
#define ENTER()
#define RETURN(x) ((void)0)
#define IsStrEmpty(s) (*(s) == 0)
#define DECLARE(name) static IPTR name(struct Msg *msg)
#define MSG_MA_Incoming 0
#define MSG_MA_DRAFTS 1
#define MSG_MA_Sent 2
#define MSG_MA_TRASH 3
#define MSG_MA_SPAM 4
static const char *translations[] = { "Inkorg", "Utkast", "Skickat", "Papperskorg", "Skrapost", "Layout failed" };
#define tr(id) translations[id]
struct Folder;
struct FolderNode { struct FolderNode *next; struct Folder *folder; };
struct MUI_NListtree_TreeNode { struct FolderNode *tn_User; };
struct Folder {
  int ID, type, marker, imageUpdates, imapEditing, hiddenFromTree;
  enum FolderType imapIconType;
  char Name[SIZE_NAME], Path[SIZE_PATHFILE], Fullpath[SIZE_PATHFILE], imapAccountKey[40], imapAccountDir[SIZE_FILE];
  char imapMailbox[SIZE_PATHFILE];
  unsigned char imapDelimiter;
  struct FolderNode *self, *parent;
  struct MUI_NListtree_TreeNode *Treenode;
};
struct MailServerNode { char description[30], hostname[30]; struct MailServerNode *next; };
struct ServerList { struct MailServerNode *first; };
#define IterateList(list, type, node) for((node)=(list)->first; (node)!=NULL; (node)=(node)->next)
#define isServerActive(server) ((server)!=NULL)
enum FType { FT_X };
static const char *const FolderName[FT_NUM] = { "incoming", "sent", NULL };
static char renamed_from[SIZE_PATHFILE], renamed_to[SIZE_PATHFILE];
struct Msg { const struct MailServerNode *msn; const char *mailbox; unsigned long delimiter, kind; };
struct MainWindow { struct { void *LT_FOLDERS; } GUI; };
struct Global { struct FolderNode *folders; struct MainWindow *MA; void *localCodeset; int AccountFolderLayout; };
static struct MainWindow main_window;
static struct Global global={NULL,&main_window,NULL,0};
static struct Global *G = &global;
struct Config { int MapForeignChars; struct ServerList imapServerList; };
static struct Config config, *C = &config, *CE;
#define CSA_Source 1
#define CSA_DestCodeset 2
#define CSA_MapForeignChars 3
#define TAG_DONE 0
#define DBF_GUI 0
#define W(...) ((void)0)
static char *CodesetsUTF8ToStr(int tag, const char *src, ...) {
  char *out = malloc(strlen(src) + 1), *p = out;
  assert(tag == CSA_Source && out);
  while (*src) {
    if ((unsigned char)src[0] == 0xc3 && (unsigned char)src[1] == 0xa4) {
      *p++ = (char)0xe4; src += 2;
    } else *p++ = *src++;
  }
  *p = 0;
  return out;
}
static void CodesetsFreeA(void *p, void *tags) { (void)tags; free(p); }
#define ForEachFolderNode(list, node) for ((node) = (list); (node); (node) = (node)->next)
#define LockFolderListShared(x) ((void)0)
#define LockFolderList(x) ((void)0)
#define UnlockFolderList(x) ((void)0)
#define isGroupFolder(f) ((f)->type == FT_GROUP)
static size_t strlcpy(char *dest, const char *src, size_t size) {
  size_t len = strlen(src);
  if (size) { size_t n = len < size - 1 ? len : size - 1; memcpy(dest, src, n); dest[n] = 0; }
  return len;
}
static void InitFolder(struct Folder *f, int type) { f->type = type; }
static struct FolderNode *AddNewFolderNode(struct FolderNode *unused, struct Folder *f) {
  struct FolderNode *n = calloc(1, sizeof(*n)), **p = &G->folders;
  (void)unused; assert(n); n->folder = f;
  while (*p) p = &(*p)->next;
  *p = n; return n;
}
static void RemoveFolderNode(struct FolderNode *list, struct FolderNode *n) { (void)list; (void)n; abort(); }
static void DeleteFolderNode(struct FolderNode *n) { free(n); }
static void FreeFolder(struct Folder *f) { free(f); }
static int quiet, layout_error;
static void set(void *obj, int attr, int value) { (void)obj; assert(attr == MUIA_NListtree_Quiet); quiet = value; }
static void ER_NewError(const char *error) { assert(!strcmp(error, "Layout failed")); layout_error++; }
static BOOL MoveIMAPAccountFolders(struct Folder *account, BOOL grouped) {
  struct FolderNode *n;
  assert(!grouped && quiet);
  ForEachFolderNode(G->folders, n)
    if(n->folder->parent == account->self) n->folder->parent = NULL;
  account->hiddenFromTree = TRUE;
  account->Treenode = NULL;
  return TRUE;
}
static unsigned int generated_id = 100;
static int GenerateFolderID(const struct Folder *f) { (void)f; return (int)generated_id; }
static BOOL IsUniqueFolderID(struct FolderNode *list, int id) {
  struct FolderNode *n;
  ForEachFolderNode(list, n) if (n->folder->ID == id) return FALSE;
  return TRUE;
}
static IPTR DoMethod(void *obj, int method, ...) {
  va_list ap; struct MUI_NListtree_TreeNode *tn;
  (void)obj; va_start(ap, method);
  if (method == MUIM_NListtree_Insert) {
    struct FolderNode *n;
    (void)va_arg(ap, const char *);
    n = va_arg(ap, struct FolderNode *);
    tn = calloc(1, sizeof(*tn)); assert(tn);     tn->tn_User = n;
    va_end(ap); return (IPTR)tn;
  }
  if (method == MUIM_NListtree_Move) {
    struct MUI_NListtree_TreeNode *parent;
    (void)va_arg(ap, void *);
    tn = va_arg(ap, struct MUI_NListtree_TreeNode *);
    parent = va_arg(ap, struct MUI_NListtree_TreeNode *);
    tn->tn_User->folder->parent = parent ? parent->tn_User : NULL;
  }
  va_end(ap); return 1;
}
static void BuildIMAPFolderNames(const struct MailServerNode *msn, const char *mailbox,
                                 char *path, size_t ps, char *name, size_t ns) {
  snprintf(path, ps, "key:%s", mailbox);
  snprintf(name, ns, "%s - %s", msn->description, mailbox);
}
static char *BuildFolderPath(char *full, const char *path, size_t n) { snprintf(full, n, "Folders/%s", path); return full; }
static BOOL CreateDirectory(const char *d) { (void)d; return TRUE; }
static const char *occupiedPath;
static int busyUntilLast;
static BOOL ObtainFileInfo(const char *n, int w, void *v) {
  (void)w;
  *(int *)v = (occupiedPath && !strcasecmp(n, occupiedPath)) ||
             (busyUntilLast && !strstr(n, "-9999")) ? 0 : FIT_NONEXIST;
  return TRUE;
}
static int Rename(const char *a, const char *b) { strcpy(renamed_from, a); strcpy(renamed_to, b); return 1; }
static struct Folder *FO_GetFolderByPath(const char *path, int *pos) {
  struct FolderNode *n; (void)pos;
  ForEachFolderNode(G->folders, n)
    if (!isGroupFolder(n->folder) && !strcasecmp(n->folder->Path, path)) return n->folder;
  return NULL;
}
static BOOL FO_CreateFolder(int type, const char *path, const char *name) {
  struct Folder *f = calloc(1, sizeof(*f)); struct FolderNode *n;
  assert(f); InitFolder(f, type); strlcpy(f->Path, path, sizeof(f->Path));
  strlcpy(f->Name, name, sizeof(f->Name));
  BuildFolderPath(f->Fullpath, path, sizeof(f->Fullpath));
  n = AddNewFolderNode(G->folders, f); f->self = n;
  f->Treenode = calloc(1, sizeof(*f->Treenode)); assert(f->Treenode);
  f->Treenode->tn_User = n; return TRUE;
}
static int fail_save;
static enum FolderType saved_icon_type;
static BOOL FO_SaveConfig(struct Folder *f) {
  if (fail_save) return FALSE;
  saved_icon_type = f->imapIconType; return TRUE;
}
static BOOL FO_SaveTree(void) { return TRUE; }
static BOOL MA_GetIndex(struct Folder *f) { (void)f; return TRUE; }
static struct Folder *GetCurrentFolder(void) { return NULL; }
static void FO_SetFolderImage(struct Folder *f) { f->imageUpdates++; }
static void FO_UpdateTreeStatistics(struct Folder *f, BOOL b) { (void)f; (void)b; }
'''
        main = r'''
int main(void) {
  struct MailServerNode server = { "Account", "host", NULL };
  struct Msg msg = { &server, "Arkiv", '.', IMAP_MAILBOX_OTHER };
  struct Folder *account, *arkiv, *fau, *group, *nested, *custom, *inbox;
  static struct { struct { void *LT_FOLDERS; } GUI; } main_window;
  G->MA = (struct MainWindow *)&main_window;
  C->imapServerList.first=&server;
  arkiv = (struct Folder *)EnsureIMAPFolder(&msg); assert(arkiv);
  assert(arkiv->ID == 100);
  arkiv->marker = 123;
  account = FindIMAPGroup("key:"); assert(account && arkiv->parent == account->self);
  msg.mailbox = "Arkiv.FAU";
  fau = (struct Folder *)EnsureIMAPFolder(&msg); assert(fau);
  assert(fau->ID == 101);
  group = FindIMAPGroup("key:Arkiv");
  assert(group && group->parent == account->self && !strcmp(group->Name, "Arkiv"));
  assert(arkiv->parent == group->self && arkiv->marker == 123);
  assert(fau->parent == group->self && !strcmp(fau->Name, "FAU"));
  msg.mailbox = "Arkiv.FAU.2020";
  assert(EnsureIMAPFolder(&msg));
  nested = FindIMAPGroup("key:Arkiv.FAU");
  assert(nested && nested->parent == group->self && fau->parent == nested->self);
  assert(!strcmp(FO_GetFolderByPath("Account/Arkiv.FAU.2020", NULL)->Name, "2020"));
  assert(!strcmp(arkiv->Path, "Account/Arkiv") && !strcmp(account->imapAccountDir, "Account"));
  msg.mailbox = "Arkiv";
  assert((struct Folder *)EnsureIMAPFolder(&msg) == arkiv && arkiv->parent == group->self);
  assert(arkiv->ID == 100);
  msg.mailbox = "INBOX"; msg.delimiter = 0; msg.kind = IMAP_MAILBOX_INBOX;
  inbox = (struct Folder *)EnsureIMAPFolder(&msg);
  assert(inbox && inbox->parent == account->self && !strcmp(inbox->Name, "Inkorg"));
  assert(!strcmp(inbox->Path, "Account/INBOX"));
  assert(inbox->type == FT_CUSTOM && inbox->imapIconType == FT_INCOMING);
  assert(!strcmp(inbox->imapAccountDir, "Account"));
  assert(!strcmp(inbox->imapAccountKey, "key:") && !strcmp(inbox->imapMailbox, "INBOX"));
  assert(inbox->imapDelimiter == 0);
  assert(!strcmp(arkiv->imapMailbox, "Arkiv") && arkiv->imapDelimiter == '.');
  assert(saved_icon_type == FT_INCOMING && inbox->imageUpdates == 1);
  custom = EnsureIMAPGroup("custom", "Custom", account);
  inbox->parent = custom->self;
  assert((struct Folder *)EnsureIMAPFolder(&msg) == inbox && inbox->parent == custom->self);
  /* Migrate an existing flat mailbox without replacing it. */
  assert(FO_CreateFolder(FT_CUSTOM, "key:Arkiv.Old", "Arkiv.Old"));
  assert(!strcmp(FO_GetFolderByPath("key:Arkiv.Old", NULL)->Fullpath, "Folders/key:Arkiv.Old"));
  msg.mailbox = "Arkiv.Old"; msg.delimiter = '.'; msg.kind = IMAP_MAILBOX_OTHER;
  fau = FO_GetFolderByPath("key:Arkiv.Old", NULL); fau->parent = account->self; fau->marker = 456;
  assert((struct Folder *)EnsureIMAPFolder(&msg) == fau);
  assert(fau->parent == group->self && fau->marker == 456 && !strcmp(fau->Name, "Old"));
  assert(!strcmp(fau->Path, "Account/Arkiv.Old") && !strcmp(fau->Fullpath, "Folders/Account/Arkiv.Old"));
  assert(!strcmp(renamed_from, "Folders/key:Arkiv.Old") && !strcmp(renamed_to, fau->Fullpath));
  /* A child may precede its selectable parent in the server's sorted LIST. */
  msg.mailbox = "Other.Child"; assert(EnsureIMAPFolder(&msg));
  msg.mailbox = "Other"; fau = (struct Folder *)EnsureIMAPFolder(&msg);
  assert(fau && fau->parent == FindIMAPGroup("key:Other")->self);
  /* Existing standard folders are localized without replacing their data. */
  assert(FO_CreateFolder(FT_CUSTOM, "Account/Drafts", "Drafts"));
  fau = FO_GetFolderByPath("Account/Drafts", NULL); fau->marker = 987;
  msg.mailbox = "Drafts"; msg.kind = IMAP_MAILBOX_DRAFTS;
  assert((struct Folder *)EnsureIMAPFolder(&msg) == fau);
  assert(!strcmp(fau->Name, "Utkast") && fau->marker == 987);
  assert(fau->type == FT_CUSTOM && fau->imapIconType == FT_DRAFTS && saved_icon_type == FT_DRAFTS);
  fau->imapIconType = FT_CUSTOM;
  assert((struct Folder *)EnsureIMAPFolder(&msg) == fau);
  assert(fau->imapIconType == FT_DRAFTS && saved_icon_type == FT_DRAFTS && fau->marker == 987);
  strlcpy(fau->Name, "My drafts", sizeof(fau->Name));
  assert((struct Folder *)EnsureIMAPFolder(&msg) == fau);
  assert(!strcmp(fau->Name, "My drafts"));
  /* Groups are translated regardless of whether the child or parent arrives first. */
  msg.mailbox = "Sent.Child"; msg.kind = IMAP_MAILBOX_OTHER;
  assert(EnsureIMAPFolder(&msg));
  msg.mailbox = "Sent"; msg.kind = IMAP_MAILBOX_SENT;
  fau = (struct Folder *)EnsureIMAPFolder(&msg);
  assert(fau && fau->imapIconType == FT_SENT);
  assert(!strcmp(FindIMAPGroup("key:Sent")->Name, "Skickat"));
  msg.mailbox = "Trash"; msg.kind = IMAP_MAILBOX_TRASH;
  fau = (struct Folder *)EnsureIMAPFolder(&msg);
  assert(fau && fau->imapIconType == FT_TRASH);
  msg.mailbox = "Trash.Child"; msg.kind = IMAP_MAILBOX_OTHER;
  assert(EnsureIMAPFolder(&msg));
  assert(!strcmp(FindIMAPGroup("key:Trash")->Name, "Papperskorg"));
  msg.mailbox = "Trash"; msg.kind = IMAP_MAILBOX_TRASH;
  assert(EnsureIMAPFolder(&msg));
  assert(!strcmp(FindIMAPGroup("key:Trash")->Name, "Papperskorg"));
  strlcpy(FindIMAPGroup("key:Trash")->Name, "My trash group", SIZE_NAME);
  assert(EnsureIMAPFolder(&msg));
  assert(!strcmp(FindIMAPGroup("key:Trash")->Name, "My trash group"));
  msg.mailbox = "Bulk"; msg.kind = IMAP_MAILBOX_JUNK;
  fau = (struct Folder *)EnsureIMAPFolder(&msg);
  assert(fau && !strcmp(fau->Name, "Skrapost") && !strcmp(fau->Path, "Account/Bulk")
         && fau->imapIconType == FT_SPAM);
  /* A failed config save does not leave a non-persistent role in memory. */
  msg.kind = IMAP_MAILBOX_OTHER; fail_save = 1;
  assert(!EnsureIMAPFolder(&msg) && fau->imapIconType == FT_SPAM);
  fail_save = 0;
  assert((struct Folder *)EnsureIMAPFolder(&msg) == fau);
  assert(fau->imapIconType == FT_CUSTOM && saved_icon_type == FT_CUSTOM);
  fau->imapAccountDir[0] = 0; fail_save = 1;
  assert(!EnsureIMAPFolder(&msg) && fau->imapAccountDir[0] == 0);
  fail_save = 0;
  assert(EnsureIMAPFolder(&msg) && !strcmp(fau->imapAccountDir, "Account"));
  msg.delimiter = '/'; fail_save = 1;
  assert(!EnsureIMAPFolder(&msg) && fau->imapDelimiter == '.');
  fail_save = 0;
  assert(EnsureIMAPFolder(&msg) && fau->imapDelimiter == '/');
  msg.delimiter = '.';
  strcpy(fau->imapMailbox, "Another");
  nested = (struct Folder *)EnsureIMAPFolder(&msg);
  assert(nested && nested != fau && !strcmp(fau->imapMailbox, "Another"));
  assert(!strcmp(nested->Path, "Account/Bulk-2"));
  msg.mailbox = "Regular"; msg.kind = IMAP_MAILBOX_OTHER;
  fau = (struct Folder *)EnsureIMAPFolder(&msg);
  assert(fau && !strcmp(fau->Name, "Regular"));
  strlcpy(fau->Path, "Moved/Regular", sizeof(fau->Path));
  assert((struct Folder *)EnsureIMAPFolder(&msg) == fau);
  assert(!strcmp(fau->Path, "Moved/Regular"));
  fau->imapEditing = TRUE;
  assert(!EnsureIMAPFolder(&msg));
  fau->imapEditing = FALSE;
  /* Existing encoded names are corrected without changing their server identity. */
  msg.mailbox = "Gammal&AOQ-";
  assert(FO_CreateFolder(FT_CUSTOM, "Account/Gammal&AOQ-", "Gammal&AOQ-"));
  fau = FO_GetFolderByPath("Account/Gammal&AOQ-", NULL); fau->marker = 321;
  assert((struct Folder *)EnsureIMAPFolder(&msg) == fau);
  assert(!strcmp(fau->Name, "Gammal\xe4") && fau->marker == 321);
  assert(!strcmp(fau->imapMailbox, "Gammal&AOQ-"));
  assert(!strcmp(fau->Path, "Account/Gammal&AOQ-"));
  group = EnsureIMAPGroup("key:Gammal&AOQ-", "Gammal&AOQ-", account);
  assert(group);
  msg.mailbox = "Gammal&AOQ-.Child";
  assert(EnsureIMAPFolder(&msg));
  assert(!strcmp(group->Name, "Gammal\xe4"));
  strlcpy(fau->Name, "Custom name", sizeof(fau->Name));
  msg.mailbox = "Gammal&AOQ-";
  assert((struct Folder *)EnsureIMAPFolder(&msg) == fau);
  assert(!strcmp(fau->Name, "Custom name"));
  /* New names use decoded local characters, without changing the protocol name. */
  msg.mailbox = "Skr&AOQ-ppost";
  fau = (struct Folder *)EnsureIMAPFolder(&msg); assert(fau);
  assert(!strcmp(fau->Path, "Account/Skr\xe4ppost") && !strcmp(fau->imapMailbox, "Skr&AOQ-ppost"));
  assert((struct Folder *)EnsureIMAPFolder(&msg) == fau);
  /* Case-insensitive collisions and unregistered directories are never reused. */
  msg.mailbox = "skr&AOQ-ppost";
  occupiedPath = "Folders/Account/skr\xe4ppost-2";
  nested = (struct Folder *)EnsureIMAPFolder(&msg); assert(nested && nested != fau);
  assert(!strcmp(nested->Path, "Account/skr\xe4ppost-3"));
  assert(!strcmp(nested->imapMailbox, "skr&AOQ-ppost"));
  assert((struct Folder *)EnsureIMAPFolder(&msg) == nested);
  occupiedPath = NULL;
  /* The longest collision suffix still fits classic 30-byte filesystems. */
  msg.mailbox = "Long mailbox name that needs truncation";
  busyUntilLast = 1;
  fau = (struct Folder *)EnsureIMAPFolder(&msg); assert(fau);
  assert(strlen(strchr(fau->Path, '/') + 1) == 30);
  assert(!strcmp(fau->Path + strlen(fau->Path) - 5, "-9999"));
  busyUntilLast = 0;
  assert((struct Folder *)EnsureIMAPFolder(&msg) == fau);
  /* Legacy hashed folders migrate to a component that fits as well. */
  msg.mailbox = "Another long legacy mailbox name";
  assert(FO_CreateFolder(FT_CUSTOM, "key:Another long legacy mailbox name", msg.mailbox));
  fau = FO_GetFolderByPath("key:Another long legacy mailbox name", NULL); fau->marker = 112;
  assert((struct Folder *)EnsureIMAPFolder(&msg) == fau);
  assert(fau->marker == 112 && strlen(strchr(fau->Path, '/') + 1) <= 30);
  assert(!strcmp(fau->imapMailbox, msg.mailbox));
  generated_id = 0;
  msg.mailbox = "Zero ID";
  fau = (struct Folder *)EnsureIMAPFolder(&msg);
  assert(fau && fau->ID == 1);
  /* Mailbox ownership metadata must not reserve its account directory twice. */
  account->imapAccountDir[0] = 0;
  assert(EnsureIMAPAccountDir(&server, account));
  assert(!strcmp(account->imapAccountDir, "Account"));
  {
    struct MailServerNode longserver = { "abcdefghijklmnopqrstuvwxyz123", "host", NULL };
    struct Folder *one = EnsureIMAPGroup("long-one", "One", NULL);
    struct Folder *two = EnsureIMAPGroup("long-two", "Two", NULL);
    assert(one && two);
    strcpy(one->imapAccountKey, "key:");
    strcpy(two->imapAccountKey, "key:");
    assert(EnsureIMAPAccountDir(&longserver, one));
    assert(EnsureIMAPAccountDir(&longserver, two));
    assert(strlen(one->imapAccountDir) == 25 && strlen(two->imapAccountDir) <= 30);
    assert(strcmp(one->imapAccountDir, two->imapAccountDir));
    assert(!strcmp(two->imapAccountDir + strlen(two->imapAccountDir) - 2, "-2"));
  }
  /* A single account is built at the root, without exposing its account group. */
  G->folders = NULL;
  G->AccountFolderLayout = TRUE;
  msg.mailbox = "INBOX"; msg.delimiter = '.'; msg.kind = IMAP_MAILBOX_INBOX;
  inbox = (struct Folder *)EnsureIMAPFolder(&msg);
  account = FindIMAPGroup("key:");
  assert(inbox && !inbox->parent && account && account->hiddenFromTree && !quiet);
  msg.mailbox = "INBOX.Child"; msg.kind = IMAP_MAILBOX_OTHER;
  fau = (struct Folder *)EnsureIMAPFolder(&msg);
  group = FindIMAPGroup("key:INBOX");
  assert(fau && group && !group->parent && fau->parent == group->self);
  assert(inbox->parent == group->self && account->hiddenFromTree && !quiet);
  assert(EnsureIMAPFolder(&msg) && !quiet);
  msg.mailbox = ""; assert(!EnsureIMAPFolder(&msg) && !quiet);
  assert(!layout_error);
  return 0;
}
'''
        run_c(harness + KINDS + path_code + code + main)

    def test_mailbox_identity_encoding_round_trip(self):
        source = (ROOT / "src/YAM_FO.c").read_text(encoding="latin-1")
        code = section(source, "static BOOL LoadIMAPMailboxName(",
                       "/// FO_LoadConfig")
        harness = r'''
#include <assert.h>
#include <ctype.h>
#include <stdio.h>
#include <string.h>
typedef int BOOL;
#define TRUE 1
#define FALSE 0
'''
        main = r'''
int main(void) {
  char line[256], decoded[64] = "unchanged";
  FILE *f = tmpfile();
  assert(f);
  SaveIMAPMailboxName(f, " leading space / \xc3\xa5 ");
  rewind(f);
  assert(fgets(line, sizeof(line), f));
  line[strcspn(line, "\n")] = 0;
  assert(LoadIMAPMailboxName(decoded, sizeof(decoded), line + strlen("IMAPMailbox    = ")));
  assert(!strcmp(decoded, " leading space / \xc3\xa5 "));
  strcpy(decoded, "unchanged");
  assert(!LoadIMAPMailboxName(decoded, sizeof(decoded), "0"));
  assert(!LoadIMAPMailboxName(decoded, sizeof(decoded), "20ZZ"));
  assert(!LoadIMAPMailboxName(decoded, sizeof(decoded), "000A"));
  assert(!LoadIMAPMailboxName(decoded, 1, "20"));
  assert(!strcmp(decoded, "unchanged"));
  fclose(f);
  return 0;
}
'''
        run_c(harness + code + main)

    def test_folder_icons_follow_unread_and_respect_custom_images(self):
        source = (ROOT / "src/YAM_FO.c").read_text(encoding="latin-1")
        code = section(source, "void FO_SetFolderImage(", "///\n/// FO_UpdateTreeStatistics")
        harness = r'''
#include <assert.h>
#include <stddef.h>
#define ENTER()
#define LEAVE()
enum FolderType { FT_CUSTOM, FT_INCOMING, FT_OUTGOING, FT_SENT, FT_TRASH, FT_SPAM, FT_DRAFTS, FT_ARCHIVE };
enum { FI_INCOMING, FI_INCOMING_NEW, FI_OUTGOING, FI_OUTGOING_NEW, FI_SENT,
       FI_TRASH, FI_TRASH_NEW, FI_SPAM, FI_SPAM_NEW, FI_DRAFTS, FI_DRAFTS_NEW, FI_ARCHIVE };
struct Folder { enum FolderType Type, imapIconType; int Unread, ImageIndex; void *imageObject; };
#define isIncomingFolder(f) ((f)->Type == FT_INCOMING)
#define isOutgoingFolder(f) ((f)->Type == FT_OUTGOING)
#define isTrashFolder(f) ((f)->Type == FT_TRASH)
#define isSentFolder(f) ((f)->Type == FT_SENT)
#define isSpamFolder(f) ((f)->Type == FT_SPAM && spamEnabled)
#define isDraftsFolder(f) ((f)->Type == FT_DRAFTS)
#define isArchiveFolder(f) ((f)->Type == FT_ARCHIVE)
static int spamEnabled;
'''
        main = r'''
int main(void) {
  const enum FolderType types[] = { FT_INCOMING, FT_DRAFTS, FT_SENT, FT_TRASH, FT_SPAM };
  const int normal[] = { FI_INCOMING, FI_DRAFTS, FI_SENT, FI_TRASH, FI_SPAM };
  const int unread[] = { FI_INCOMING_NEW, FI_DRAFTS_NEW, FI_SENT, FI_TRASH_NEW, FI_SPAM_NEW };
  struct Folder f = { FT_CUSTOM, FT_CUSTOM, 0, -1, 0 };
  unsigned int i;
  for (i = 0; i < sizeof(types) / sizeof(types[0]); i++) {
    f.imapIconType = types[i]; f.Unread = 0; FO_SetFolderImage(&f);
    assert(f.ImageIndex == normal[i] && f.Type == FT_CUSTOM);
    f.Unread = 1; FO_SetFolderImage(&f); assert(f.ImageIndex == unread[i]);
  }
  f.imageObject = &f; f.ImageIndex = 99; FO_SetFolderImage(&f);
  assert(f.ImageIndex == 99);
  f.imageObject = 0; f.imapIconType = FT_CUSTOM; FO_SetFolderImage(&f);
  assert(f.ImageIndex == -1);
  f.Type = FT_INCOMING; f.Unread = 1; FO_SetFolderImage(&f);
  assert(f.ImageIndex == FI_INCOMING_NEW);
  f.Type = FT_SPAM; f.Unread = 0; FO_SetFolderImage(&f);
  assert(f.ImageIndex == -1);
  spamEnabled = 1; FO_SetFolderImage(&f); assert(f.ImageIndex == FI_SPAM);
  return 0;
}
'''
        run_c(harness + code + main)

    def test_icon_role_config_round_trip(self):
        source = (ROOT / "src/YAM_FO.c").read_text(encoding="latin-1")
        folder_header = (ROOT / "src/YAM_folderconfig.h").read_text(encoding="latin-1")
        types = section(folder_header, "enum FolderType\n{", ";\n\nextern") + ";\n"
        load = section(source, 'else if(stricmp(buf, "IMAPIconType")',
                       '          else if(stricmp(buf, "XPKType")').replace("else if", "if", 1)
        save = section(source, "    if(fo->imapIconType != FT_CUSTOM)",
                       "    if(fo->imapMailbox[0]")
        harness = r'''
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#define stricmp strcasecmp
'''
        helpers = r'''
struct Folder { enum FolderType imapIconType; };
static void save_role(FILE *fh, const struct Folder *fo) {
''' + save + r'''
}
static void load_role(struct Folder *fo, const char *buf, const char *value) {
''' + load + r'''
}
'''
        main = r'''
int main(void) {
  const enum FolderType types[] = { FT_INCOMING, FT_DRAFTS, FT_SENT, FT_TRASH, FT_SPAM };
  struct Folder original = { FT_CUSTOM }, loaded = { FT_CUSTOM };
  char line[128], key[128], value[128];
  unsigned int i;
  FILE *fh = tmpfile(); assert(fh);
  save_role(fh, &original); assert(ftell(fh) == 0);
  for (i = 0; i < sizeof(types) / sizeof(types[0]); i++) {
    original.imapIconType = types[i]; save_role(fh, &original);
  }
  rewind(fh);
  for (i = 0; i < sizeof(types) / sizeof(types[0]); i++) {
    assert(fgets(line, sizeof(line), fh));
    assert(sscanf(line, "%127s = %127s", key, value) == 2);
    load_role(&loaded, key, value); assert(loaded.imapIconType == types[i]);
  }
  loaded.imapIconType = FT_CUSTOM;
  load_role(&loaded, "IMAPIconType", "999");
  assert(loaded.imapIconType == FT_CUSTOM);
  fclose(fh);
  return 0;
}
'''
        run_c(harness + types + helpers + main)


if __name__ == "__main__":
    unittest.main()
