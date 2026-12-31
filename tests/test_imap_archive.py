"""Host checks for server-side IMAP archiving."""

import pathlib
import subprocess
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


class IMAPArchiveTest(unittest.TestCase):
    def test_server_archive_batches_and_rejects_unsafe_moves(self):
        source = (ROOT / "src/YAM_MA.c").read_text()
        start = source.index("BOOL MA_ArchiveIMAPMails(")
        code = source[start:source.index("/// ArchiveMail", start)]
        harness = r'''
#include <assert.h>
#include <stdlib.h>
typedef int BOOL;
#define TRUE 1
#define FALSE 0
#define FT_ARCHIVE 1
#define MSG_CO_IMAP_SYNC_FAILURE 2
#define MSG_CO_IMAP_ARCHIVE_FOLDER_MISSING 3
#define tr(x) (x)
#define isServerActive(s) ((s)->active)
#define FirstMailNode(l) ((l)->head)
#define ForEachMailNode(l,n) for((n) = (l)->head; (n); (n) = (n)->next)
#define setStatusToRead(m) ((m)->read = TRUE)
struct Folder { const char *Name; int imap; };
struct Mail { struct Folder *Folder; int read; };
struct MailNode { struct MailNode *next; struct Mail *mail; };
struct MailList { struct MailNode *head; int count; };
struct MailServerNode { int imapUseServerFolders, active; const char *hostname; };
static struct Folder inbox = {"Inbox", 1}, archive = {"Archive", 1}, local = {"Local", 0};
static struct MailServerNode server = {0, 1, "server"};
static struct Folder *destination = &archive;
static int errors, last_error, queued, queue_count, busy, fail_list, fail_node, fail_queue;
static struct MailServerNode *FindIMAPMailServer(struct Folder *folder) {
  return folder && folder->imap ? &server : NULL;
}
static struct Folder *ResolveIMAPSpecialFolder(struct MailServerNode *s, int role) {
  assert(s == &server && role == FT_ARCHIVE); return destination;
}
static void ER_NewError(int message, const char *name) {
  assert(name); errors++; last_error = message;
}
static int MA_ReportIMAPMailBusy(struct Mail *m) {
  (void)m; if(busy) errors++; return busy;
}
static int MA_QueueIMAPBatch(struct MailList *list, struct Folder *folder) {
  assert(folder == &archive && list->head->mail->read);
  if(fail_queue) { errors++; return FALSE; }
  queued++; queue_count = list->count; return TRUE;
}
static struct MailList *CreateMailList(void) {
  return fail_list ? NULL : calloc(1, sizeof(struct MailList));
}
static struct MailNode *AddNewMailNode(struct MailList *list, struct Mail *mail) {
  struct MailNode *node;
  if(fail_node) return NULL;
  node = calloc(1, sizeof(*node)); assert(node);
  node->mail = mail; node->next = list->head; list->head = node; list->count++;
  return node;
}
static void DeleteMailList(struct MailList *list) {
  while(list->head) {
    struct MailNode *node = list->head;
    list->head = node->next; free(node);
  }
  free(list);
}
'''
        main = r'''
int main(void) {
  struct Mail a = {&inbox, 0}, b = {&inbox, 0};
  struct MailList *list = CreateMailList();
  AddNewMailNode(list, &a); AddNewMailNode(list, &b);
  assert(!MA_ArchiveIMAPMails(list) && !MA_ArchiveIMAPMail(&a));
  assert(!queued && !a.read && !b.read);
  server.imapUseServerFolders = TRUE;
  assert(MA_ArchiveIMAPMails(list) && queued == 1 && queue_count == 2);
  assert(a.read && b.read && a.Folder == &inbox && b.Folder == &inbox);
  a.read = b.read = 0; destination = NULL;
  assert(MA_ArchiveIMAPMails(list) && errors == 1 && !a.read && !b.read);
  assert(last_error == MSG_CO_IMAP_ARCHIVE_FOLDER_MISSING);
  destination = &archive; server.active = FALSE;
  assert(MA_ArchiveIMAPMails(list) && errors == 2 && !a.read);
  assert(last_error == MSG_CO_IMAP_SYNC_FAILURE);
  server.active = TRUE; a.Folder = &local;
  assert(MA_ArchiveIMAPMails(list) && errors == 3 && !a.read && !b.read);
  a.Folder = &inbox; busy = TRUE;
  assert(MA_ArchiveIMAPMails(list) && errors == 4 && !a.read && !b.read);
  busy = FALSE; fail_queue = TRUE;
  assert(MA_ArchiveIMAPMail(&a) && errors == 5 && a.read && queued == 1);
  fail_queue = FALSE; a.Folder = &archive; a.read = 0;
  assert(MA_ArchiveIMAPMail(&a) && a.read && queued == 1);
  a.Folder = &inbox; a.read = 0; fail_list = TRUE;
  assert(MA_ArchiveIMAPMail(&a) && errors == 6 && !a.read);
  fail_list = FALSE; fail_node = TRUE;
  assert(MA_ArchiveIMAPMail(&a) && errors == 7 && !a.read);
  fail_node = FALSE; a.Folder = &local;
  assert(!MA_ArchiveIMAPMail(&a));
  DeleteMailList(list);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "archive.c"
            executable = pathlib.Path(tmp) / "archive"
            path.write_text(harness + code + main)
            subprocess.run(["cc", "-std=gnu89", "-Wall", "-Wextra", "-Werror",
                            "-Wdeclaration-after-statement", str(path), "-o", str(executable)],
                           check=True)
            subprocess.run([str(executable)], check=True)

    def test_main_and_read_window_route_before_local_archive(self):
        main = (ROOT / "src/YAM_MA.c").read_text()
        read = (ROOT / "src/mui/ReadWindow.c").read_text()
        archive = main[main.index("void MA_ArchiveMail("):main.index("/// MA_ChangeSubject")]
        window = read[read.index("DECLARE(ArchiveMailRequest)"):
                      read.index("DECLARE(DeleteMailRequest)")]
        self.assertLess(archive.index("MA_ArchiveIMAPMail(mail)"), archive.index("FO_CreateFolder"))
        self.assertLess(archive.index("MA_ArchiveIMAPMails(mlist)"), archive.index("MA_ArchiveMail(mnode->mail)"))
        self.assertLess(window.index("MA_ArchiveIMAPMail(mail)"), window.index("rmData->mail = NULL"))


if __name__ == "__main__":
    unittest.main()
