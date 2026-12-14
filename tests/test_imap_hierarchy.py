"""Exercise IMAP folder hierarchy migration with host-side MUI stubs."""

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


class IMAPHierarchyTest(unittest.TestCase):
    def test_list_retains_server_hierarchy_delimiter(self):
        source = (ROOT / "src/tcp/imap.c").read_text()
        code = section(source, "static char *ParseIMAPString(",
                       "///\n// read UIDVALIDITY")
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
  for (m = list; m; m = next) {
    next = m->next;
    if (!strcmp(m->name, "Arkiv.FAU")) assert(m->delimiter == '.');
    else if (!strcmp(m->name, "Plain.Name")) assert(m->delimiter == 0);
    else if (!strcmp(m->name, "Parent/Child")) assert(m->delimiter == '/');
    else assert(0);
    free(m->name); free(m);
  }
  return 0;
}
'''
        run_c(harness + code + main)

    def test_existing_mailboxes_are_reused_and_nested(self):
        source = (ROOT / "src/mui/YAMApplication.c").read_text()
        code = section(source, "static struct Folder *FindIMAPGroup(",
                       "///\n/// DECLARE(ChangeFolder)")
        harness = r'''
#include <assert.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef long IPTR;
typedef int BOOL;
#define TRUE 1
#define FALSE 0
#define SIZE_NAME 30
#define SIZE_PATHFILE 256
#define FT_GROUP 1
#define FT_CUSTOM 2
#define TNF_LIST 1
#define TNF_OPEN 2
#define MUIF_NONE 0
#define MUIM_NListtree_Insert 1
#define MUIM_NListtree_Move 2
#define MUIM_NListtree_Rename 3
#define MUIV_NListtree_Insert_ListNode_Root NULL
#define MUIV_NListtree_Insert_PrevNode_Tail NULL
#define MUIV_NListtree_Move_OldListNode_Root NULL
#define MUIV_NListtree_Move_NewTreeNode_Tail NULL
#define ENTER()
#define RETURN(x) ((void)0)
#define IsStrEmpty(s) (*(s) == 0)
#define DECLARE(name) static IPTR name(struct Msg *msg)
struct Folder;
struct FolderNode { struct FolderNode *next; struct Folder *folder; };
struct MUI_NListtree_TreeNode { struct FolderNode *user; };
struct Folder {
  int type, marker;
  char Name[SIZE_NAME], Path[SIZE_PATHFILE], imapAccountKey[40];
  struct FolderNode *self, *parent;
  struct MUI_NListtree_TreeNode *Treenode;
};
struct MailServerNode { char description[30], hostname[30]; };
struct Msg { const struct MailServerNode *msn; const char *mailbox; unsigned long delimiter; };
struct Global { struct FolderNode *folders; struct { struct { void *LT_FOLDERS; } GUI; } *MA; };
static struct Global global;
static struct Global *G = &global;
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
static IPTR DoMethod(void *obj, int method, ...) {
  va_list ap; struct MUI_NListtree_TreeNode *tn;
  (void)obj; va_start(ap, method);
  if (method == MUIM_NListtree_Insert) {
    struct FolderNode *n;
    (void)va_arg(ap, const char *);
    n = va_arg(ap, struct FolderNode *);
    tn = calloc(1, sizeof(*tn)); assert(tn); tn->user = n;
    va_end(ap); return (IPTR)tn;
  }
  if (method == MUIM_NListtree_Move) {
    struct MUI_NListtree_TreeNode *parent;
    (void)va_arg(ap, void *);
    tn = va_arg(ap, struct MUI_NListtree_TreeNode *);
    parent = va_arg(ap, struct MUI_NListtree_TreeNode *);
    tn->user->folder->parent = parent->user;
  }
  va_end(ap); return 1;
}
static void BuildIMAPFolderNames(const struct MailServerNode *msn, const char *mailbox,
                                 char *path, size_t ps, char *name, size_t ns) {
  snprintf(path, ps, "key:%s", mailbox);
  snprintf(name, ns, "%s - %s", msn->description, mailbox);
}
static struct Folder *FO_GetFolderByPath(const char *path, int *pos) {
  struct FolderNode *n; (void)pos;
  ForEachFolderNode(G->folders, n)
    if (!isGroupFolder(n->folder) && !strcmp(n->folder->Path, path)) return n->folder;
  return NULL;
}
static BOOL FO_CreateFolder(int type, const char *path, const char *name) {
  struct Folder *f = calloc(1, sizeof(*f)); struct FolderNode *n;
  assert(f); InitFolder(f, type); strlcpy(f->Path, path, sizeof(f->Path));
  strlcpy(f->Name, name, sizeof(f->Name));
  n = AddNewFolderNode(G->folders, f); f->self = n;
  f->Treenode = calloc(1, sizeof(*f->Treenode)); assert(f->Treenode);
  f->Treenode->user = n; return TRUE;
}
static BOOL FO_SaveConfig(struct Folder *f) { (void)f; return TRUE; }
static BOOL FO_SaveTree(void) { return TRUE; }
static BOOL MA_GetIndex(struct Folder *f) { (void)f; return TRUE; }
static void FO_UpdateTreeStatistics(struct Folder *f, BOOL b) { (void)f; (void)b; }
'''
        main = r'''
int main(void) {
  struct MailServerNode server = { "Account", "host" };
  struct Msg msg = { &server, "Arkiv", '.' };
  struct Folder *account, *arkiv, *fau, *group, *nested, *custom, *inbox;
  static struct { struct { void *LT_FOLDERS; } GUI; } main_window;
  G->MA = (void *)&main_window;
  arkiv = (struct Folder *)EnsureIMAPFolder(&msg); assert(arkiv);
  arkiv->marker = 123;
  account = FindIMAPGroup("key:"); assert(account && arkiv->parent == account->self);
  msg.mailbox = "Arkiv.FAU";
  fau = (struct Folder *)EnsureIMAPFolder(&msg); assert(fau);
  group = FindIMAPGroup("key:Arkiv");
  assert(group && group->parent == account->self && !strcmp(group->Name, "Arkiv"));
  assert(arkiv->parent == group->self && arkiv->marker == 123);
  assert(fau->parent == group->self && !strcmp(fau->Name, "FAU"));
  msg.mailbox = "Arkiv.FAU.2020";
  assert(EnsureIMAPFolder(&msg));
  nested = FindIMAPGroup("key:Arkiv.FAU");
  assert(nested && nested->parent == group->self && fau->parent == nested->self);
  assert(!strcmp(FO_GetFolderByPath("key:Arkiv.FAU.2020", NULL)->Name, "2020"));
  msg.mailbox = "Arkiv";
  assert((struct Folder *)EnsureIMAPFolder(&msg) == arkiv && arkiv->parent == group->self);
  msg.mailbox = "INBOX"; msg.delimiter = 0;
  inbox = (struct Folder *)EnsureIMAPFolder(&msg);
  assert(inbox && inbox->parent == account->self && !strcmp(inbox->Name, "INBOX"));
  custom = EnsureIMAPGroup("custom", "Custom", account);
  inbox->parent = custom->self;
  assert((struct Folder *)EnsureIMAPFolder(&msg) == inbox && inbox->parent == custom->self);
  /* Migrate an existing flat mailbox without replacing it. */
  assert(FO_CreateFolder(FT_CUSTOM, "key:Arkiv.Old", "Arkiv.Old"));
  msg.mailbox = "Arkiv.Old"; msg.delimiter = '.';
  fau = FO_GetFolderByPath("key:Arkiv.Old", NULL); fau->parent = account->self; fau->marker = 456;
  assert((struct Folder *)EnsureIMAPFolder(&msg) == fau);
  assert(fau->parent == group->self && fau->marker == 456 && !strcmp(fau->Name, "Old"));
  /* A child may precede its selectable parent in the server's sorted LIST. */
  msg.mailbox = "Other.Child"; assert(EnsureIMAPFolder(&msg));
  msg.mailbox = "Other"; fau = (struct Folder *)EnsureIMAPFolder(&msg);
  assert(fau && fau->parent == FindIMAPGroup("key:Other")->self);
  return 0;
}
'''
        run_c(harness + code + main)


if __name__ == "__main__":
    unittest.main()
