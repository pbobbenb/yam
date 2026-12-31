"""Host checks for account-local IMAP spam and ham moves."""

import pathlib
import subprocess
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


class IMAPJunkTest(unittest.TestCase):
    def test_classification_batches_moves_and_preserves_ham_preferences(self):
        source = (ROOT / "src/YAM_MA.c").read_text()
        code = source[source.index("BOOL MA_ResolveIMAPSpamFolder("):
                      source.index("/// MA_ClassifyMessage\n")]
        harness = r'''
#include <assert.h>
#include <stdlib.h>
#include <stdio.h>
typedef int BOOL;
typedef unsigned long ULONG;
#define TRUE 1
#define FALSE 0
#define FT_SPAM 1
#define FT_INCOMING 2
#define APPLY_USER 1
#define SIZE_SMALL 32
#define BUSY_PROGRESS_ABORT 1
#define SPAM 1
#define HAM 2
#define READ 4
#define MSG_CO_IMAP_SYNC_FAILURE 10
#define MSG_CO_IMAP_JUNK_FOLDER_MISSING 11
#define MSG_BusyMoving 12
#define hasStatusSpam(m) (((m)->sflags & SPAM) != 0)
#define hasStatusHam(m) (((m)->sflags & HAM) != 0)
#define setStatusToUserSpam(m) ((m)->sflags = SPAM | READ)
#define setStatusToHam(m) ((m)->sflags = ((m)->sflags & ~SPAM) | HAM)
#define AppendToLogfile(...) ((void)0)
#define tr(x) (x)
#define FirstMailNode(l) ((l)->head)
#define NextMailNode(n) ((n)->next)
#define ForEachMailNode(l, n) for((n) = (l)->head; (n); (n) = (n)->next)
#define isServerActive(s) ((s)->active)
enum BayesClassification { BC_SPAM, BC_HAM };
struct Folder { const char *Name; BOOL imap; };
struct Mail { struct Folder *Folder; int sflags; };
struct MailNode { struct MailNode *next; struct Mail *mail; };
struct MailList { struct MailNode *head; int count; };
struct MailServerNode { BOOL imapUseServerFolders, active; const char *hostname; };
struct MinList { int unused; };
struct BusyNode { int unused; };
static struct BusyNode busyNode;
static BOOL abort_progress;
static struct BusyNode *BusyBegin(int mode) { (void)mode; return &busyNode; }
static void BusyText(struct BusyNode *b, int text, const char *args) {
  (void)b; (void)text; (void)args;
}
static BOOL BusyProgress(struct BusyNode *b, unsigned long n, unsigned long total) {
  (void)b; assert(n <= total); return !abort_progress;
}
static void BusyEnd(struct BusyNode *b) { assert(b == &busyNode); }
static struct { BOOL MoveHamToIncoming, FilterHam; } config, *C = &config;
static struct Folder inbox = {"Inbox", TRUE}, junk = {"Junk", TRUE},
                     local = {"Local", FALSE};
static struct MailServerNode server = { FALSE, TRUE, "mail.example.test" };
static struct MinList filters;
static int trained, queued, errors, busy, missing, fail_list, fail_filter, fail_queue;
static int filter_calls, filter_moves;
static int last_error;
static const char *last_error_name;
static int queued_count;
static struct Folder *queued_destination;
static struct MailServerNode *FindIMAPMailServer(const struct Folder *f) {
  return f && f->imap ? &server : NULL;
}
static struct Folder *ResolveIMAPSpecialFolder(const struct MailServerNode *s, int type) {
  assert(s == &server);
  if(missing) return NULL;
  return type == FT_SPAM ? &junk : &inbox;
}
static void ER_NewError(int message, const char *name) {
  last_error = message; last_error_name = name; errors++;
}
static BOOL MA_ReportIMAPMailBusy(const struct Mail *mail) {
  (void)mail;
  if(busy) errors++;
  return busy;
}
static void BayesFilterSetClassification(const struct Mail *m, enum BayesClassification b) {
  assert((b == BC_SPAM && !hasStatusSpam(m)) || (b == BC_HAM && !hasStatusHam(m)));
  trained++;
}
static struct MinList *CloneFilterList(int mode) {
  assert(mode == APPLY_USER);
  return fail_filter ? NULL : &filters;
}
static void DeleteFilterList(struct MinList *list) { assert(list == &filters); }
static BOOL FI_FilterSingleMail(struct MinList *l, struct Mail *m, void *a, void *b) {
  (void)a; (void)b; assert(l == &filters && hasStatusHam(m)); filter_calls++;
  if(filter_moves) { m->Folder = &local; return FALSE; }
  return TRUE;
}
static struct MailList *CreateMailList(void) {
  return fail_list ? NULL : calloc(1, sizeof(struct MailList));
}
static void AddMailNode(struct MailList *list, struct MailNode *node) {
  struct MailNode **tail = &list->head;
  while(*tail) tail = &(*tail)->next;
  *tail = node; node->next = NULL; list->count++;
}
static struct MailNode *AddNewMailNode(struct MailList *list, struct Mail *mail) {
  struct MailNode *node = calloc(1, sizeof(*node));
  assert(node); node->mail = mail; AddMailNode(list, node); return node;
}
static void RemoveMailNode(struct MailList *list, struct MailNode *node) {
  struct MailNode **link = &list->head;
  while(*link != node) { assert(*link); link = &(*link)->next; }
  *link = node->next; list->count--;
}
static void DeleteMailList(struct MailList *list) {
  while(list->head) {
    struct MailNode *node = list->head;
    list->head = node->next; free(node);
  }
  free(list);
}
static BOOL MA_QueueIMAPBatch(struct MailList *list, struct Folder *destination) {
  struct MailNode *node;
  struct Folder *source = list->head->mail->Folder;
  assert(destination != source && list->count > 0);
  ForEachMailNode(list, node) assert(node->mail->Folder == source);
  if(fail_queue) { errors++; return FALSE; }
  queued++; queued_count = list->count; queued_destination = destination; return TRUE;
}
'''
        main = r'''
int main(void) {
  struct Mail a = { &inbox, 0 }, b = { &inbox, 0 };
  struct MailList *list = CreateMailList();
  struct Folder *target = &local;
  AddNewMailNode(list, &a); AddNewMailNode(list, &b);
  assert(!MA_ClassifyIMAPMails(list, BC_SPAM));
  assert(!MA_ClassifyIMAPMail(&a, BC_SPAM) && !trained && !queued);
  assert(!MA_ResolveIMAPSpamFolder(&a, FALSE, &target) && target == &local);
  server.imapUseServerFolders = TRUE;
  assert(MA_ClassifyIMAPMails(list, BC_SPAM));
  assert(trained == 2 && queued == 1 && queued_count == 2 && queued_destination == &junk);
  assert(a.Folder == &inbox && b.Folder == &inbox);
  assert(MA_ClassifyIMAPMails(list, BC_HAM));
  assert(trained == 4 && queued == 1 && hasStatusHam(&a));
  C->MoveHamToIncoming = TRUE;
  a.Folder = b.Folder = &junk; a.sflags = b.sflags = SPAM;
  assert(MA_ClassifyIMAPMails(list, BC_HAM));
  assert(trained == 6 && queued == 2 && queued_count == 2 && queued_destination == &inbox);
  C->FilterHam = TRUE; a.sflags = SPAM;
  assert(MA_ClassifyIMAPMail(&a, BC_HAM));
  assert(filter_calls == 1 && queued == 3 && queued_count == 1);
  a.sflags = SPAM; filter_moves = TRUE; missing = TRUE;
  assert(MA_ClassifyIMAPMail(&a, BC_HAM));
  assert(filter_calls == 2 && a.Folder == &local && queued == 3 && !errors);
  missing = FALSE; filter_moves = FALSE;
  a.Folder = &junk; a.sflags = SPAM; fail_filter = TRUE;
  assert(MA_ClassifyIMAPMail(&a, BC_HAM) && errors == 1 && queued == 3);
  fail_filter = FALSE;
  a.Folder = &inbox; a.sflags = 0; busy = TRUE;
  assert(MA_ClassifyIMAPMail(&a, BC_SPAM) && errors == 2 && !a.sflags);
  busy = FALSE; missing = TRUE;
  assert(MA_ClassifyIMAPMail(&a, BC_SPAM) && errors == 3 && !a.sflags);
  assert(last_error == MSG_CO_IMAP_JUNK_FOLDER_MISSING && last_error_name == server.hostname);
  target = NULL;
  assert(MA_ResolveIMAPSpamFolder(&a, TRUE, &target) && !target && errors == 4);
  assert(last_error == MSG_CO_IMAP_SYNC_FAILURE && last_error_name == inbox.Name);
  missing = FALSE; server.active = FALSE;
  assert(MA_ClassifyIMAPMail(&a, BC_SPAM) && errors == 5 && !a.sflags);
  assert(last_error == MSG_CO_IMAP_SYNC_FAILURE);
  server.active = TRUE; fail_queue = TRUE;
  assert(MA_ClassifyIMAPMail(&a, BC_SPAM) && errors == 6 && queued == 3);
  assert(a.Folder == &inbox && hasStatusSpam(&a));
  fail_queue = FALSE; a.Folder = &junk; a.sflags = 0;
  assert(MA_ClassifyIMAPMail(&a, BC_SPAM) && queued == 3);
  fail_list = TRUE; a.sflags = 0;
  assert(MA_ClassifyIMAPMail(&a, BC_SPAM) && errors == 7 && !a.sflags);
  fail_list = FALSE; C->FilterHam = FALSE;
  a.Folder = &inbox;
  assert(MA_ClassifyIMAPMail(&a, BC_HAM) && queued == 3 && hasStatusHam(&a));
  a.Folder = b.Folder = &inbox; a.sflags = b.sflags = 0;
  abort_progress = TRUE;
  assert(MA_ClassifyIMAPMails(list, BC_SPAM));
  assert(queued == 4 && queued_count == 1 && hasStatusSpam(&a) && !b.sflags);
  DeleteMailList(list);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "test.c"
            executable = pathlib.Path(tmp) / "test"
            path.write_text(harness + code + main)
            subprocess.run(["cc", "-std=gnu89", "-Wall", "-Wextra", "-Werror",
                            "-Wdeclaration-after-statement", str(path), "-o", str(executable)],
                           check=True)
            subprocess.run([str(executable)], check=True)

    def test_main_read_and_filter_actions_use_server_handling(self):
        main = (ROOT / "src/YAM_MA.c").read_text()
        read = (ROOT / "src/mui/ReadWindow.c").read_text()
        filtering = (ROOT / "src/YAM_FI.c").read_text()
        classify = main[main.index("void MA_ClassifyMessage("):
                        main.index("/// MA_ClassifyMessageFunc")]
        self.assertIn("MA_ClassifyIMAPMails(mlist, bclass)", classify)
        self.assertIn("MA_ClassifyIMAPMail(mail, class)", read)
        self.assertIn("MA_MoveIMAPSpamMails(imapSpam, FALSE)", filtering)


if __name__ == "__main__":
    unittest.main()
