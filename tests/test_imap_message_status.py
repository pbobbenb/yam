"""Host checks for serialized, main-thread IMAP message delivery."""

import pathlib
import subprocess
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


class IMAPMessageStatusTest(unittest.TestCase):
    def test_batch_draft_delete_is_separated_from_normal_imap_delete(self):
        source = (ROOT / "src/YAM_MA.c").read_text()
        start = source.index("        if(folder != NULL && folder->imapMailbox[0] != '\\0')")
        end = source.index("        D(DBF_MAIL, \"going to delete", start)
        route = source[start:end]
        self.assertIn("isDraftsFolder(folder)", route)
        self.assertIn("MA_DiscardIMAPDraftList(mlist)", route)
        self.assertLess(route.index("MA_DiscardIMAPDraftList"),
                        route.index("MA_QueueIMAPDelete"))

    def test_local_draft_list_delete_uses_discard_workflow(self):
        source = (ROOT / "src/YAM_MA.c").read_text()
        helper = source[source.index("static void MA_DiscardIMAPDraftList("):
                        source.index("void MA_DeleteMessage(", source.index("static void MA_DiscardIMAPDraftList("))]
        self.assertIn("PrepareLocalDraftDiscard(mail, &target)", helper)
        self.assertIn("LOCAL_DRAFT_DISCARD_READY", helper)
        self.assertIn("LOCAL_DRAFT_DISCARD_REMOTE", helper)
        self.assertIn("TA_DiscardIMAPDraft", helper)

        application = (ROOT / "src/mui/YAMApplication.c").read_text()
        callback_start = application.index("OVERLOAD(MUIM_ThreadFinished)")
        callback = application[callback_start:
                               application.index("DECLARE(ProcessIMAPSyncRequest)",
                                                 callback_start)]
        self.assertIn("tf->action == TA_DiscardIMAPDraft", callback)
        self.assertIn("MA_DeleteSingle(node->mail, DELF_AT_ONCE)", callback)
        self.assertIn("MSG_WR_IMAP_DRAFT_DISCARD_FAILED", callback)

    def test_discard_checks_all_account_journals_before_cancelling(self):
        source = (ROOT / "src/tcp/imap.c").read_text()
        start = source.index("enum LocalDraftDiscardResult PrepareLocalDraftDiscard(\n")
        end = source.index("static BOOL SaveUncertainIMAPDraftMove(", start)
        servers = (ROOT / "src/MailServers.c").read_text()
        resolver = servers[servers.index("struct Folder *ResolveIMAPSpecialFolder("):
                           servers.index("/// CreateNewMailServer")]
        harness = r'''
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include <strings.h>
typedef int BOOL;
#define TRUE 1
#define FALSE 0
#define SIZE_PATHFILE 128
#define SIZE_NAME 128
#define FT_DRAFTS 1
#define FT_TRASH 2
#define MST_IMAP 3
#define FT_SPAM 3
#define FT_INCOMING 4
#define FT_ARCHIVE 5
#define stricmp strcasecmp
#define W(...) ((void)0)
#define isGroupFolder(folder) ((folder)->group)
#define ForEachFolderNode(list, node) for((node) = (list); (node); (node) = (node)->next)
#define IterateList(list, type, node) for((node) = *(list); (node); (node) = (node)->next)
enum IMAPUploadPhase { IMAP_UPLOAD_PENDING, IMAP_UPLOAD_UNCERTAIN, IMAP_UPLOAD_CONFIRMED,
                       IMAP_UPLOAD_CANCELLED, IMAP_UPLOAD_MOVE_UNCERTAIN };
enum IMAPDraftCancellationResult { IMAP_DRAFT_CANCEL_ERROR, IMAP_DRAFT_CANCEL_NOT_FOUND,
                                   IMAP_DRAFT_CANCEL_NO_KNOWN_REMOTE, IMAP_DRAFT_CANCEL_REMOTE_REMAINS };
enum IMAPDraftDiscardStatus { IMAP_DRAFT_DISCARD_BLOCKED, IMAP_DRAFT_DISCARD_NOT_FOUND,
                              IMAP_DRAFT_DISCARD_NO_REMOTE, IMAP_DRAFT_DISCARD_CANDIDATE };
enum LocalDraftDiscardResult { LOCAL_DRAFT_DISCARD_ERROR,
                              LOCAL_DRAFT_DISCARD_READY,
                              LOCAL_DRAFT_DISCARD_REMOTE };
struct IMAPDraftDiscardTarget {
  int folderID, trashFolderID;
  char mailbox[128], trashMailbox[128], accountKey[128];
};
struct IMAPUploadRecord {
  struct IMAPUploadRecord *next; char draftKey[18];
  enum IMAPUploadPhase phase; unsigned long previousUid, uid;
};
struct IMAPUploadQueue { struct IMAPUploadRecord *records; };
struct Folder {
  char imapAccountKey[20], imapMailbox[20];
  char imapDelimiter;
  int ID, imapIconType, group, imapEditing, syncing, failLoad, failCancel, failPresence;
  struct IMAPUploadRecord *records;
};
struct FolderNode { struct FolderNode *next; struct Folder *folder; };
struct MailServerNode {
  struct MailServerNode *next; const char *key;
  int type, imapUseServerFolders, imapTrashFolderID, imapJunkFolderID, imapArchiveFolderID;
};
struct Mail { char MailFile[64]; };
static struct { struct FolderNode *folders; } globals, *G = &globals;
static struct { struct MailServerNode *imapServerList; } config, *C = &config;
static int locked, cancellations;
static void LockFolderListShared(struct FolderNode *list) { (void)list; locked++; }
static void UnlockFolderList(struct FolderNode *list) { (void)list; assert(locked); locked--; }
static struct Folder *FindFolderByID(struct FolderNode *list, int id) {
  for(; list; list = list->next)
    if(list->folder->ID == id) return list->folder;
  return NULL;
}
static size_t strlcpy(char *dst, const char *src, size_t size) {
  size_t len = strlen(src), n = len < size - 1 ? len : size - 1;
  memcpy(dst, src, n); dst[n] = 0; return len;
}
static void BuildIMAPFolderNames(const struct MailServerNode *server, const char *mailbox,
                                char *key, size_t size, char *name, size_t nameSize) {
  (void)mailbox; (void)name; (void)nameSize; strlcpy(key, server->key, size);
}
static BOOL IsIMAPFolderSyncing(struct Folder *folder) { return folder->syncing; }
static BOOL isServerActive(struct MailServerNode *server) { (void)server; return TRUE; }
static BOOL HasIMAPDraftUploadData(struct Folder *folder, BOOL *present) {
  if(folder->failPresence) return FALSE;
  *present = folder->records != NULL; return TRUE;
}
static BOOL LoadIMAPDraftUploadQueue(struct Folder *folder, struct MailServerNode *server,
                                     const char *mailbox, struct IMAPUploadQueue *queue) {
  assert(locked && !strcmp(folder->imapAccountKey, server->key) &&
         !strcmp(folder->imapMailbox, mailbox));
  if(folder->failLoad) return FALSE;
  queue->records = folder->records; return TRUE;
}
static void FreeIMAPUploadQueue(struct IMAPUploadQueue *queue) { (void)queue; }
static enum IMAPDraftCancellationResult CancelPendingIMAPDraftUploads(
    struct Folder *folder, struct MailServerNode *server, const char *mailbox, const char *key) {
  struct IMAPUploadRecord *record;
  BOOL found = FALSE, remote = FALSE;
  assert(locked && !strcmp(folder->imapAccountKey, server->key) &&
         !strcmp(folder->imapMailbox, mailbox));
  cancellations++;
  if(folder->failCancel) return IMAP_DRAFT_CANCEL_ERROR;
  for(record = folder->records; record; record = record->next)
    if(!strcmp(record->draftKey, key)) {
      found = TRUE;
      if(record->phase == IMAP_UPLOAD_CONFIRMED) remote = TRUE;
      else if(record->phase == IMAP_UPLOAD_PENDING) record->phase = IMAP_UPLOAD_CANCELLED;
    }
  return remote ? IMAP_DRAFT_CANCEL_REMOTE_REMAINS :
         found ? IMAP_DRAFT_CANCEL_NO_KNOWN_REMOTE : IMAP_DRAFT_CANCEL_NOT_FOUND;
}
static enum IMAPDraftDiscardStatus InspectIMAPDraftDiscard(
    struct IMAPUploadQueue *queue, const char *key,
    const struct IMAPUploadRecord **candidate, const struct IMAPUploadRecord **latest) {
  struct IMAPUploadRecord *record;
  *candidate = *latest = NULL;
  for(record = queue->records; record; record = record->next)
    if(!strcmp(record->draftKey, key)) {
      *latest = record;
      if(record->phase == IMAP_UPLOAD_CONFIRMED) *candidate = record;
      else if(record->phase != IMAP_UPLOAD_CANCELLED) return IMAP_DRAFT_DISCARD_BLOCKED;
    }
  return *candidate ? IMAP_DRAFT_DISCARD_CANDIDATE :
         *latest ? IMAP_DRAFT_DISCARD_NO_REMOTE : IMAP_DRAFT_DISCARD_NOT_FOUND;
}
'''
        main = r'''
int main(void) {
  struct IMAPUploadRecord first = { .draftKey = "abcdefghijkl.001,", .phase = IMAP_UPLOAD_PENDING };
  struct IMAPUploadRecord second = { .draftKey = "abcdefghijkl.001,", .phase = IMAP_UPLOAD_PENDING };
  struct Folder a = { .ID = 1, .imapIconType = FT_DRAFTS, .imapAccountKey = "a", .imapMailbox = "Drafts", .records = &first };
  struct Folder b = { .ID = 2, .imapIconType = FT_DRAFTS, .imapAccountKey = "b", .imapMailbox = "Drafts", .records = &second };
  struct Folder trash = { .ID = 3, .imapIconType = FT_TRASH, .imapAccountKey = "b", .imapMailbox = "Trash" };
  struct Folder trashA = { .ID = 4, .imapIconType = FT_TRASH, .imapAccountKey = "a", .imapMailbox = "Trash" };
  struct Folder duplicateTrash = { .ID = 5, .imapIconType = FT_TRASH, .imapAccountKey = "b", .imapMailbox = "OtherTrash" };
  struct FolderNode duplicateNode = { NULL, &duplicateTrash };
  struct FolderNode ta = { NULL, &trashA }, tn = { &ta, &trash }, bn = { &tn, &b }, an = { &bn, &a };
  struct MailServerNode bs = { .key = "b", .type = MST_IMAP },
                        as = { .next = &bs, .key = "a", .type = MST_IMAP };
  struct Mail mail = { "abcdefghijkl.001,DR" };
  struct IMAPDraftDiscardTarget target;
  G->folders = &an; C->imapServerList = &as;
  second.phase = IMAP_UPLOAD_UNCERTAIN;
  assert(PrepareLocalDraftDiscard(&mail, &target) == LOCAL_DRAFT_DISCARD_ERROR && !cancellations);
  assert(first.phase == IMAP_UPLOAD_PENDING);
  second.phase = IMAP_UPLOAD_MOVE_UNCERTAIN;
  assert(PrepareLocalDraftDiscard(&mail, &target) == LOCAL_DRAFT_DISCARD_ERROR && !cancellations);
  second.phase = IMAP_UPLOAD_PENDING; second.previousUid = 12;
  assert(PrepareLocalDraftDiscard(&mail, &target) == LOCAL_DRAFT_DISCARD_ERROR && !cancellations);
  second.previousUid = 0; b.syncing = 1;
  assert(PrepareLocalDraftDiscard(&mail, &target) == LOCAL_DRAFT_DISCARD_ERROR && !cancellations);
  b.records = NULL;
  assert(PrepareLocalDraftDiscard(&mail, &target) == LOCAL_DRAFT_DISCARD_READY && cancellations == 1);
  first.phase = IMAP_UPLOAD_PENDING; cancellations = 0; b.records = &second;
  b.syncing = 0; b.failLoad = 1;
  assert(PrepareLocalDraftDiscard(&mail, &target) == LOCAL_DRAFT_DISCARD_ERROR && !cancellations);
  b.failLoad = 0; b.failPresence = 1;
  assert(PrepareLocalDraftDiscard(&mail, &target) == LOCAL_DRAFT_DISCARD_ERROR && !cancellations);
  b.failPresence = 0;
  C->imapServerList = &bs;
  assert(PrepareLocalDraftDiscard(&mail, &target) == LOCAL_DRAFT_DISCARD_ERROR && !cancellations);
  C->imapServerList = &as;
  second.phase = IMAP_UPLOAD_CONFIRMED; second.uid = 42;
  ta.next = &duplicateNode;
  assert(PrepareLocalDraftDiscard(&mail, &target) == LOCAL_DRAFT_DISCARD_ERROR);
  assert(first.phase == IMAP_UPLOAD_PENDING);
  ta.next = NULL;
  bs.imapUseServerFolders = TRUE; bs.imapTrashFolderID = duplicateTrash.ID;
  ta.next = &duplicateNode;
  duplicateTrash.imapIconType = 0;
  assert(PrepareLocalDraftDiscard(&mail, &target) == LOCAL_DRAFT_DISCARD_REMOTE);
  assert(target.trashFolderID == duplicateTrash.ID);
  first.phase = IMAP_UPLOAD_PENDING;
  bs.imapTrashFolderID = trashA.ID;
  assert(PrepareLocalDraftDiscard(&mail, &target) == LOCAL_DRAFT_DISCARD_ERROR);
  assert(first.phase == IMAP_UPLOAD_PENDING);
  bs.imapUseServerFolders = FALSE; ta.next = NULL;
  assert(PrepareLocalDraftDiscard(&mail, &target) == LOCAL_DRAFT_DISCARD_REMOTE);
  assert(target.folderID == 2 && target.trashFolderID == 3 &&
         !strcmp(target.mailbox, "Drafts") && !strcmp(target.accountKey, "b"));
  assert(first.phase == IMAP_UPLOAD_CANCELLED);
  first.phase = IMAP_UPLOAD_CONFIRMED; first.uid = 41;
  assert(PrepareLocalDraftDiscard(&mail, &target) == LOCAL_DRAFT_DISCARD_REMOTE);
  assert(target.folderID == 1 && target.trashFolderID == 4);
  first.phase = IMAP_UPLOAD_CANCELLED; first.uid = 0;
  assert(PrepareLocalDraftDiscard(&mail, &target) == LOCAL_DRAFT_DISCARD_REMOTE);
  assert(target.folderID == 2 && target.trashFolderID == 3);
  second.phase = IMAP_UPLOAD_CANCELLED; second.uid = 0; cancellations = 0;
  assert(PrepareLocalDraftDiscard(&mail, &target) == LOCAL_DRAFT_DISCARD_READY && !locked && cancellations == 2);
  assert(first.phase == IMAP_UPLOAD_CANCELLED && second.phase == IMAP_UPLOAD_CANCELLED);
  b.failCancel = 1;
  assert(PrepareLocalDraftDiscard(&mail, &target) == LOCAL_DRAFT_DISCARD_ERROR && !locked);
  strcpy(mail.MailFile, "short");
  assert(PrepareLocalDraftDiscard(&mail, &target) == LOCAL_DRAFT_DISCARD_ERROR && !locked);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "test.c"
            executable = pathlib.Path(tmp) / "test"
            path.write_text(harness + resolver + source[start:end] + main)
            subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                            "-Wdeclaration-after-statement", str(path), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True)

    def test_editing_a_message_is_blocked_during_sent_upload(self):
        source = (ROOT / "src/mui/WriteWindow.c").read_text()
        start = source.index("if(wmData->mode == NMM_EDIT && wmData->refMail != NULL &&")
        end = source.index("// first we check all input values", start)
        guard = source[start:end]
        self.assertIn("IsIMAPMailUploadInProgress(wmData->refMail)", guard)
        self.assertIn("goto out;", guard)
        self.assertLess(start, source.index('fopen(newMailFile, "w")'))

    def test_editing_a_draft_is_blocked_during_its_upload(self):
        source = (ROOT / "src/mui/WriteWindow.c").read_text()
        start = source.index("if(wmData->draftMail != NULL &&")
        end = source.index("// first we check all input values", start)
        guard = source[start:end]
        self.assertIn("IsIMAPMailUploadInProgress(wmData->draftMail)", guard)
        self.assertIn("goto out;", guard)

    def test_discard_keeps_window_open_when_draft_is_busy(self):
        source = (ROOT / "src/mui/WriteWindow.c").read_text()
        start = source.index("\nDECLARE(CancelAction)\n") + 1
        end = source.index("\n///\n/// DECLARE(MailFileModified)", start)
        code = source[start:end]
        callback_start = source.index("\nOVERLOAD(MUIM_ThreadFinished)\n") + 1
        callback_end = source.index("\n///\n/// DECLARE(CancelAction)", callback_start)
        callback = source[callback_start:callback_end]
        harness = r'''
#include <assert.h>
#include <stddef.h>
#include <string.h>
typedef int BOOL;
#define TRUE 1
#define FALSE 0
#define NMM_NEW 0
#define NMM_EDIT 1
#define NMM_REDIRECT 2
#define MUIF_NONE 0
#define MUIA_TextEditor_HasChanged 0
#define MSG_WR_DISCARDCHANGES_GADGET 1
#define MSG_WR_DiscardChanges 2
#define MSG_CO_IMAP_UPLOAD_STATUS_BUSY 3
#define MSG_CO_IMAP_MOVE_STATUS_BUSY 4
#define MSG_WR_IMAP_DRAFT_DISCARD_FAILED 10
#define MUIA_Window_Sleep 11
#define TA_DiscardIMAPDraft 12
#define MUIM_Application_PushMethod 5
#define MUIM_YAMApplication_CleanupWriteMailData 6
#define WRITE_DRAFT 7
#define DELF_AT_ONCE 8
#define METHOD(x) 9
#define tr(x) (x)
#define _app(x) (x)
#define GETDATA
#define ENTER() ((void)0)
#define RETURN(x) ((void)0)
#define D(...) ((void)0)
#define isDraftsFolder(folder) ((folder) != NULL && (folder)->type == 1)
#define DECLARE(name) static long name(void *obj, struct Data *data)
#define OVERLOAD(name) static long ThreadFinished(void *cl, void *obj, struct MUIP_ThreadFinished *msg, struct Data *data)
enum LocalDraftDiscardResult { LOCAL_DRAFT_DISCARD_ERROR, LOCAL_DRAFT_DISCARD_READY, LOCAL_DRAFT_DISCARD_REMOTE };
struct IMAPDraftDiscardTarget { int unused; };
struct MUIP_ThreadFinished { int action, result; };
struct Folder { const char *Name; int ID, type; };
struct Mail { struct Folder *Folder; char MailFile[64]; };
struct WriteMailData { int quietMode, mode; struct Mail *draftMail; };
struct Data { struct WriteMailData *wmData; int mailModified, autoSaved; void *TE_EDIT;
  struct Mail *discardMail; void *discardThread; int discardFolderID; char discardFile[64]; int disposing; };
static int choice, uploading, moving, deleted, closed, error, enabled, cancel_result, sleeping, references, queue_fails;
#define IMAP_DRAFT_UPLOADS_ENABLED enabled
static int xget(void *obj, int attr) { (void)obj; (void)attr; return 0; }
static int MUI_Request(void *app, void *obj, int flags, void *title, int buttons, int text) {
  (void)app; (void)obj; (void)flags; (void)title; (void)buttons; (void)text; return choice;
}
static BOOL IsIMAPMailUploadInProgress(struct Mail *mail) { (void)mail; return uploading; }
static BOOL IsIMAPMailMoveInProgress(struct Mail *mail) { (void)mail; return moving; }
static enum LocalDraftDiscardResult PrepareLocalDraftDiscard(const struct Mail *mail, struct IMAPDraftDiscardTarget *target) {
  (void)mail; (void)target; return cancel_result;
}
static void *QueueIMAPDraftDiscard(void *window, const struct Mail *mail, const struct IMAPDraftDiscardTarget *target) {
  (void)mail; (void)target; return queue_fails ? NULL : window;
}
static void ReferenceMail(struct Mail *mail) { assert(mail); references++; }
static void DereferenceMail(struct Mail *mail) { assert(mail); references--; }
static BOOL MailExists(struct Mail *mail, void *folder) { (void)folder; return mail != NULL; }
static void set(void *obj, int attr, int value) { (void)obj; assert(attr == MUIA_Window_Sleep); sleeping = value; }
static size_t strlcpy(char *dest, const char *src, size_t size) {
  size_t len = strlen(src), n = len < size - 1 ? len : size - 1;
  memcpy(dest, src, n); dest[n] = 0; return len;
}
static int DoSuperMethodA(void *cl, void *obj, void *msg) { (void)cl; (void)obj; (void)msg; return 0; }
static void ER_NewError(int message, ...) { error = message; }
static void MA_DeleteSingle(struct Mail *mail, int flags) {
  assert(mail && flags == DELF_AT_ONCE); deleted++;
}
static int DoMethod(void *obj, int method, ...) {
  (void)obj; if(method == MUIM_Application_PushMethod) closed++; return 0;
}
'''
        main = r'''
int main(void) {
  struct Folder folder = { "Drafts", 1, 1 };
  struct Mail mail = { &folder, "abcdefghijkl.001," };
  struct WriteMailData wm = { FALSE, NMM_NEW, &mail };
  struct Data data = { .wmData = &wm, .mailModified = TRUE };
  struct MUIP_ThreadFinished finished = { TA_DiscardIMAPDraft, TRUE };
  choice = 2; uploading = TRUE;
  CancelAction(&data, &data);
  assert(error == MSG_CO_IMAP_UPLOAD_STATUS_BUSY && !deleted && !closed);
  uploading = FALSE; moving = TRUE; error = 0;
  CancelAction(&data, &data);
  assert(error == MSG_CO_IMAP_MOVE_STATUS_BUSY && !deleted && !closed);
  moving = FALSE; error = 0; enabled = TRUE;
  CancelAction(&data, &data);
  assert(error == MSG_WR_IMAP_DRAFT_DISCARD_FAILED && !deleted && !closed);
  cancel_result = LOCAL_DRAFT_DISCARD_REMOTE; error = 0; queue_fails = TRUE;
  CancelAction(&data, &data);
  assert(error == MSG_WR_IMAP_DRAFT_DISCARD_FAILED && !references && !sleeping && !closed);
  queue_fails = FALSE; error = 0;
  CancelAction(&data, &data);
  assert(data.discardThread && references == 1 && sleeping && !deleted && !closed);
  CancelAction(&data, &data);
  assert(references == 1 && !deleted && !closed);
  strcpy(mail.MailFile, "mnopqrstuvwx.002,");
  ThreadFinished(NULL, &data, &finished, &data);
  assert(!references && !sleeping && error == MSG_WR_IMAP_DRAFT_DISCARD_FAILED && !deleted);
  strcpy(mail.MailFile, "abcdefghijkl.001,"); error = 0;
  CancelAction(&data, &data);
  finished.result = FALSE;
  ThreadFinished(NULL, &data, &finished, &data);
  assert(!references && !sleeping && error == MSG_WR_IMAP_DRAFT_DISCARD_FAILED);
  error = 0; finished.result = TRUE;
  CancelAction(&data, &data);
  folder.ID = 9;
  ThreadFinished(NULL, &data, &finished, &data);
  assert(!references && !sleeping && error == MSG_WR_IMAP_DRAFT_DISCARD_FAILED && !deleted);
  folder.ID = 1; error = 0;
  CancelAction(&data, &data);
  data.disposing = TRUE;
  ThreadFinished(NULL, &data, &finished, &data);
  assert(data.discardMail == &mail && references == 1 && !deleted && !closed);
  data.disposing = FALSE;
  DereferenceMail(data.discardMail);
  data.discardMail = NULL; sleeping = 0;
  CancelAction(&data, &data);
  ThreadFinished(NULL, &data, &finished, &data);
  assert(data.discardThread && references == 1 && sleeping && !deleted && !closed);
  cancel_result = LOCAL_DRAFT_DISCARD_READY;
  ThreadFinished(NULL, &data, &finished, &data);
  assert(!references && deleted == 1 && closed == 1);
  cancel_result = LOCAL_DRAFT_DISCARD_READY;
  CancelAction(&data, &data);
  assert(!error && deleted == 2 && closed == 2);
  enabled = FALSE;
  CancelAction(&data, &data);
  assert(!error && deleted == 3 && closed == 3);
  wm.mode = NMM_EDIT; uploading = TRUE;
  CancelAction(&data, &data);
  assert(!error && deleted == 3 && closed == 4);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "test.c"
            executable = pathlib.Path(tmp) / "test"
            path.write_text(harness + callback + code + main)
            subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                            str(path), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True)

    def test_move_delete_and_imap_batch_respect_message_reservation(self):
        source = (ROOT / "src/YAM_MA.c").read_text()
        delete = source.index("void MA_DeleteSingle(")
        move = source.index("static void MA_MoveCopySingle(", delete)
        batch = source.index("static BOOL MA_QueueIMAPBatch(")
        delete_guard = source[source.index("    if(MA_ReportIMAPMailBusy(mail))", delete):
                              source.index("    if(C->RemoveAtOnce", delete)]
        move_guard = source[source.index("  if(MA_ReportIMAPMailBusy(mail))", move):
                            source.index("  strlcpy(mfile", move)]
        batch_guard = source[source.index("  ForEachMailNode(mlist, mailNode)", batch):
                             source.index("  mailNode = FirstMailNode(mlist);", batch)]
        harness = r'''
#include <assert.h>
#include <stddef.h>
typedef int BOOL;
#define FALSE 0
#define TRUE 1
#define LEAVE() ((void)0)
#define ForEachMailNode(list, node) \
  for ((node) = (list)->head; (node) != NULL; (node) = (node)->next)
struct Mail { int busy; };
struct MailNode { struct Mail *mail; struct MailNode *next; };
struct MailList { struct MailNode *head; };
static int actions;
static BOOL MA_ReportIMAPMailBusy(const struct Mail *mail) { return mail->busy; }
static void delete_mail(struct Mail *mail) {
'''
        wrappers = r'''
  actions++;
}
static void move_mail(struct Mail *mail) {
'''
        queue = r'''
  actions++;
}
static BOOL queue_batch(struct MailList *mlist) {
  struct MailNode *mailNode;
'''
        main = r'''
  actions++;
  return TRUE;
}
int main(void) {
  struct Mail first = {0}, busy = {1};
  struct MailNode node2 = {&busy, NULL}, node1 = {&first, &node2};
  struct MailList list = {&node1};
  delete_mail(&busy); move_mail(&busy);
  assert(actions == 0 && !queue_batch(&list));
  assert(actions == 0);
  busy.busy = 0;
  delete_mail(&busy); move_mail(&busy);
  assert(queue_batch(&list) && actions == 3);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "test.c"
            executable = pathlib.Path(tmp) / "test"
            path.write_text(harness + delete_guard + wrappers + move_guard + queue + batch_guard + main)
            subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                            str(path), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True)

    def test_move_blocks_local_status_changes_but_allows_imap_reconciliation(self):
        source = (ROOT / "src/YAM_MA.c").read_text()
        start = source.index("static BOOL MA_ReportIMAPMailBusy(")
        end = source.index("///\n/// MA_UpdateMailFile", start)
        harness = r'''
#include <assert.h>
typedef int BOOL;
#define TRUE 1
#define FALSE 0
#define ENTER() ((void)0)
#define LEAVE() ((void)0)
#define D(...) ((void)0)
#define SFLAG_READ 1
#define SFLAG_NEW 2
#define SFLAG_SENT 4
#define hasStatusRead(m) ((m)->sflags & SFLAG_READ)
#define hasStatusNew(m) ((m)->sflags & SFLAG_NEW)
#define hasStatusSent(m) ((m)->sflags & SFLAG_SENT)
#define MSG_CO_IMAP_MOVE_STATUS_BUSY 1
#define MSG_CO_IMAP_UPLOAD_STATUS_BUSY 2
#define MUIM_MainMailListGroup_RedrawMail 1
#define MUIM_YAMApplication_SetStatusTo 2
#define tr(x) (x)
struct Folder { const char *Name; int New, Unread, Sent; };
struct Mail { struct Folder *Folder; unsigned int sflags; };
static struct MAData { struct { void *PG_MAILLIST; } GUI; } ma;
static struct { struct MAData *MA; void *App; } global = { &ma, 0 }, *G = &global;
static int moving, uploading, errors, updates, last_error;
static BOOL IsMainThread(void) { return TRUE; }
static BOOL IsIMAPMailMoveInProgress(const struct Mail *mail) { (void)mail; return moving; }
static BOOL IsIMAPMailUploadInProgress(const struct Mail *mail) { (void)mail; return uploading; }
static void ER_NewError(int message, const char *name) { (void)name; last_error = message; errors++; }
static void MA_UpdateMailFile(struct Mail *mail) { (void)mail; updates++; }
static void MA_ExpireIndex(struct Folder *folder) { (void)folder; }
static void UpdateReadMailDataStatus(struct Mail *mail) { (void)mail; }
static void DoMethod(void *obj, int method, struct Mail *mail) { (void)obj; (void)method; (void)mail; }
static void PushMethodOnStack(void *app, int n, int method, struct Mail *mail, int add, int clear) {
  (void)app; (void)n; (void)method; (void)mail; (void)add; (void)clear;
}
'''
        main = r'''
int main(void) {
  struct Folder folder = { "INBOX", 0, 1, 0 };
  struct Mail mail = { &folder, 0 };
  moving = 1;
  MA_ChangeMailStatus(&mail, SFLAG_READ, 0);
  assert(mail.sflags == 0 && folder.Unread == 1 && errors == 1 && updates == 0);
  assert(last_error == MSG_CO_IMAP_MOVE_STATUS_BUSY);
  MA_ChangeMailStatusFromIMAP(&mail, SFLAG_READ, 0);
  assert(mail.sflags == SFLAG_READ && folder.Unread == 0 && errors == 1 && updates == 1);
  moving = 0; uploading = 1;
  MA_ChangeMailStatus(&mail, 0, SFLAG_READ);
  assert(mail.sflags == SFLAG_READ && folder.Unread == 0 && errors == 2 && updates == 1);
  assert(last_error == MSG_CO_IMAP_UPLOAD_STATUS_BUSY);
  uploading = 0;
  MA_ChangeMailStatus(&mail, 0, SFLAG_READ);
  assert(mail.sflags == 0 && folder.Unread == 1 && errors == 2 && updates == 2);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "test.c"
            executable = pathlib.Path(tmp) / "test"
            path.write_text(harness + source[start:end] + main)
            subprocess.run(["cc", "-std=gnu89", "-Wall", "-Wextra", "-Werror",
                            "-Wdeclaration-after-statement", str(path), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True)

    def test_insertion_failure_does_not_update_statistics(self):
        source = (ROOT / "src/YAM_UT.c").read_text()
        start = source.index("BOOL AddMailToFolder(")
        end = source.index("///\n/// RemoveMailFromFolder", start)
        harness = r'''
#include <assert.h>
#include <stddef.h>
typedef int BOOL;
#define TRUE 1
#define FALSE 0
#define ENTER() ((void)0)
#define RETURN(x) ((void)0)
#define E(...) ((void)0)
#define LockMailList(x) ((void)(x))
#define UnlockMailList(x) ((void)(x))
#define hasStatusNew(m) ((m)->new)
#define hasStatusRead(m) ((m)->read)
#define hasStatusSent(m) ((m)->sent)
struct Folder { const char *Name; void *messages; int Total, Size, New, Unread, Sent; };
struct Mail { struct Folder *Folder; int Size, new, read, sent; };
static int fail_index, fail_alloc, expired;
static BOOL MA_GetIndex(struct Folder *f) { (void)f; return !fail_index; }
static void *AddNewMailNode(void *list, struct Mail *mail) { (void)list; return fail_alloc ? NULL : mail; }
static void MA_ExpireIndex(struct Folder *f) { (void)f; expired++; }
BOOL AddMailToFolderSimple(struct Mail *, struct Folder *);
'''
        main = r'''
int main(void) {
  struct Folder folder = { .Name = "INBOX" };
  struct Mail mail = { .Size = 5, .new = 1 };
  fail_alloc = 1;
  assert(!AddMailToFolder(&mail, &folder));
  assert(folder.Total == 0 && folder.Size == 0 && folder.New == 0 && folder.Unread == 0 && expired == 0);
  fail_alloc = 0; fail_index = 1;
  assert(!AddMailToFolder(&mail, &folder) && folder.Total == 0 && expired == 0);
  fail_index = 0;
  assert(AddMailToFolder(&mail, &folder));
  assert(folder.Total == 1 && folder.Size == 5 && folder.New == 1 && folder.Unread == 1 && expired == 1);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "test.c"
            executable = pathlib.Path(tmp) / "test"
            path.write_text(harness + source[start:end] + main)
            subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                            str(path), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True)

    def test_fetch_streams_complete_message_before_delivery(self):
        source = (ROOT / "src/tcp/imap.c").read_text()
        code = source[source.index("struct IMAPFetchData\n"):
                      source.index("static BOOL CollectIMAPStatusFlags(")]
        harness = r'''
#define _GNU_SOURCE
#include <assert.h>
#include <ctype.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
typedef int BOOL;
#define TRUE 1
#define FALSE 0
#define SFLAG_READ 1
#define SFLAG_REPLIED 2
#define SFLAG_MARKED 4
#define MIN(a, b) ((a) < (b) ? (a) : (b))
#define setFlag(flags, flag) ((flags) |= (flag))
#define strnicmp strncasecmp
#define IMAP_SYNC_DELIVER 1
struct Connection { int offset; };
struct TempFile { FILE *FP; char Filename[128]; };
struct IMAPSyncRequest { const char *tempPath; unsigned int statusFlags; BOOL markAsNew, delivered, newlyImported; };
static const char message[] = "Subject: x\r\n\r\nFull body\r\n";
static int fail_read, no_literal, deliveries, cleanup, lowercase_fetch;
static struct TempFile *OpenTempFile(const char *mode) {
  struct TempFile *temp = calloc(1, sizeof(*temp)); assert(temp);
  strcpy(temp->Filename, "imap-message.tmp");
  temp->FP = fopen(temp->Filename, mode); assert(temp->FP); return temp;
}
static void CloseTempFile(struct TempFile *temp) {
  assert(temp->FP == NULL); assert(remove(temp->Filename) == 0); free(temp); cleanup++;
}
static int ReceiveBytesFromHost(struct Connection *conn, char *buffer, int amount) {
  size_t remaining = strlen(message) - (size_t)conn->offset;
  if (fail_read && conn->offset > 0) return 0;
  if (amount > 3) amount = 3;
  if ((size_t)amount > remaining) amount = (int)remaining;
  memcpy(buffer, message + conn->offset, (size_t)amount); conn->offset += amount; return amount;
}
static int SendLineToHost(struct Connection *c, const char *line) {
  (void)c; assert(strstr(line, "UID FETCH") && strstr(line, "BODY.PEEK[]")); return 1;
}
static BOOL ReadIMAPResponse(struct Connection *c, const char *tag,
                             BOOL (*handler)(const char *, void *), void *data) {
  char line[128]; (void)c; (void)tag;
  if (no_literal) return TRUE;
  snprintf(line, sizeof(line), lowercase_fetch ?
           "* 1 fetch (FLAGS (\\Seen \\Flagged) BODY[] {%lu}" :
           "* 1 FETCH (FLAGS (\\Seen \\Flagged) BODY[] {%lu}",
           (unsigned long)strlen(message));
  return handler(line, data);
}
static BOOL SendIMAPSyncRequest(struct IMAPSyncRequest *req, int op) {
  char buffer[128]; FILE *fh; size_t n;
  assert(op == IMAP_SYNC_DELIVER && req->statusFlags == (SFLAG_READ | SFLAG_MARKED));
  assert(req->markAsNew);
  fh = fopen(req->tempPath, "rb"); assert(fh);
  n = fread(buffer, 1, sizeof(buffer), fh); fclose(fh);
  assert(n == strlen(message) && !memcmp(buffer, message, n));
  deliveries++; return TRUE;
}
'''
        main = r'''
int main(void) {
  struct Connection conn = {0};
  struct IMAPSyncRequest req = {0};
  int command = 1;
  assert(FetchIMAPMessage(&conn, &command, &req, 5, TRUE));
  assert(deliveries == 1 && cleanup == 1 && req.tempPath == NULL);
  conn.offset = 0; lowercase_fetch = 1;
  assert(FetchIMAPMessage(&conn, &command, &req, 5, TRUE));
  assert(deliveries == 2 && cleanup == 2 && req.tempPath == NULL);
  conn.offset = 0; fail_read = 1;
  assert(!FetchIMAPMessage(&conn, &command, &req, 6, TRUE));
  assert(deliveries == 2 && cleanup == 3);
  fail_read = 0; no_literal = 1;
  assert(FetchIMAPMessage(&conn, &command, &req, 7, TRUE));
  assert(deliveries == 2 && cleanup == 3);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "test.c"
            executable = pathlib.Path(tmp) / "test"
            path.write_text(harness + code + main)
            subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                            str(path), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], cwd=tmp, check=True)

    def test_delivery_and_folder_lifetime(self):
        source = (ROOT / "src/tcp/imap.c").read_text()
        state = source[source.index("struct IMAPSyncState\n"):
                       source.index("struct IMAPSelection\n")]
        definitions = source[source.index("enum IMAPSyncOperation\n"):
                             source.index("typedef BOOL (*IMAPResponseHandler)")]
        implementation = source[source.index("static BOOL IMAPLocalFileExists("):
                                source.index("static IPTR SendIMAPSyncRequest(")]
        match_start = source.index("static BOOL IMAPFilesMatch(FILE *first, FILE *second)\n{")
        files_match = source[match_start:source.index("static BOOL RemoveVanishedIMAPMessages(", match_start)]
        files_match = files_match.replace("IMAPFilesMatch(", "RealIMAPFilesMatch(", 1)
        cleanup = source[source.index("BOOL FindIMAPDraftSnapshotReference("):
                         source.index("// All operations in this function")]
        implementation = implementation.replace(
            cleanup, "static int final_cleanup_calls;\n"
                     "static BOOL CleanAbsentIMAPFinalDraftSnapshot(struct IMAPSyncRequest *request)\n"
                     "{ (void)request; final_cleanup_calls++; return TRUE; }\n\n")
        harness = r'''
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef int BOOL;
typedef long IPTR;
typedef FILE *BPTR;
#define TRUE 1
#define FALSE 0
#define SIZE_PATHFILE 256
#define SIZE_MFILE 64
#define SIZE_NAME 128
#define SIZE_HOST 128
#define SIZE_USERID 128
#define SFLAG_READ 1
#define IMAP_SYNC_BUSY 2
#define IMAP_SYNC_DRAFT_CANCELLED 3
#define IMAP_SYNC_DRAFT_DISCARD_NO_REMOTE 4
#define SFLAG_NEW 2
#define SFLAG_REPLIED 4
#define SFLAG_MARKED 8
#define SFLAG_AUTOSPAM 16
#define SFLAG_USERSPAM 32
#define SFLAG_HAM 64
#define hasStatusSpam(mail) (((mail)->sflags & (SFLAG_AUTOSPAM | SFLAG_USERSPAM)) != 0)
#define hasStatusHam(mail) (((mail)->sflags & SFLAG_HAM) != 0)
#define FOFL_MODIFY 4
#define DOSFALSE 0
#define IMAP_DRAFT_SNAPSHOT_PREFIX ".imd-"
#define ERROR_OBJECT_NOT_FOUND 205
#define ACCESS_READ 0
#define MSG_MA_ConfirmReq "confirm"
#define MSG_YesNoReq2 "yes-no"
#define MSG_CO_IMAP_SENT_UPLOAD_RETRY_CONFIRM "retry-confirm"
#define MUIM_YAMApplication_EnsureIMAPFolder 1
#define MUIM_NList_InsertSingle 2
#define MUIM_ReadMailGroup_Clear 3
#define MUIF_NONE 0
#define MUIV_NList_Insert_Sorted 0
#define setFlag(flags, flag) ((flags) |= (flag))
#define tr(message) (message)
#define W(...) ((void)0)
struct Folder { int ID, Flags, Total, Unread, New, Type;
  int imapIconType; unsigned char imapDelimiter;
  unsigned long imapSyncGeneration;
  BOOL imapEditing;
  void *messages;
  char Fullpath[SIZE_PATHFILE], imapAccountKey[40], imapMailbox[SIZE_PATHFILE]; };
struct MailServerNode { struct Folder *trashFolder; };
struct IMAPUIDMapping { struct IMAPUIDMapping *next; unsigned long uid; unsigned int flags; char filenameKey[18]; BOOL serverPresent; };
struct IMAPUploadRecord {
  struct IMAPUploadRecord *next;
  char filenameKey[18], draftKey[18];
  int phase;
  unsigned long uidValidity, uid;
  unsigned long revision, previousRevision;
};
struct IMAPUploadQueue { int kind; struct IMAPUploadRecord *records; };
static BOOL IsUniqueConfirmedSentIMAPDraftSnapshot(
    const struct IMAPUploadQueue *queue, const char *draftKey,
    const char *snapshotKey, const struct IMAPUploadRecord *record) {
  (void)queue; (void)draftKey; (void)snapshotKey; return record != NULL;
}
struct Mail { unsigned int sflags; int transDate; struct Folder *Folder; char MailFile[64]; };
struct TempFile { FILE *FP; int unused; };
enum IMAPUploadPhase { IMAP_UPLOAD_PENDING, IMAP_UPLOAD_UNCERTAIN, IMAP_UPLOAD_CONFIRMED, IMAP_UPLOAD_CANCELLED };
enum IMAPDraftDiscardStatus {
  IMAP_DRAFT_DISCARD_BLOCKED, IMAP_DRAFT_DISCARD_NOT_FOUND,
  IMAP_DRAFT_DISCARD_NO_REMOTE, IMAP_DRAFT_DISCARD_CANDIDATE
};
struct MailNode { struct Mail *mail; };
struct FolderNode { struct FolderNode *next; struct Folder *folder; };
#define ForEachFolderNode(list, node) \
  for ((node) = (list); (node) != NULL; (node) = (node)->next)
#define LockFolderListShared(list) ((void)(list))
#define UnlockFolderList(list) ((void)(list))
struct IMAPDeleteItem { unsigned long uid; char mailFile[30]; };
struct IMAPDeleteBatch {
  struct IMAPDeleteBatch *nextActive;
  int sourceFolderID;
  BOOL manualMove;
  size_t count;
  char accountKey[40], sourceMailbox[SIZE_PATHFILE], trashMailbox[SIZE_PATHFILE];
  struct IMAPDeleteItem items[1];
};
#define FT_TRASH 1
#define FT_DRAFTS 2
#define isGroupFolder(folder) FALSE
#define isDraftsFolder(folder) ((folder) != NULL && (folder)->Type == FT_DRAFTS)
#define MVCPF_CLOSE_WINDOWS 2
#define MVCPF_CHECK_CONNECTIONS 4
#define ForEachMailNode(list, node) \
  for((node) = currentMail ? (currentMailNode.mail = currentMail, &currentMailNode) : NULL; \
      (node) != NULL; (node) = NULL)
struct ExtendedMail { struct Mail Mail; char *messageID; };
static struct Folder folder = { .ID = 12, .imapAccountKey = "account", .imapMailbox = "INBOX" };
static struct Folder replacement = { .ID = 12, .imapAccountKey = "account", .imapMailbox = "INBOX" };
static struct Folder destination = { .ID = 13, .imapAccountKey = "account", .imapMailbox = "Archive" };
static struct Folder *current = &folder;
static BOOL junkFolder;
static BOOL IsIMAPJunkFolder(const struct MailServerNode *server, const struct Folder *f) {
  (void)server; return junkFolder && f == &folder;
}
static void MA_ChangeMailStatusFromIMAP(struct Mail *mail, int add, int clear) {
  mail->sflags = (mail->sflags | add) & ~clear;
}
static struct { struct { void *PG_MAILLIST, *MN_EMBEDDEDREADPANE, *WI; } GUI; } mainApp;
static struct { struct { struct { void *PG_MAILLIST, *MN_EMBEDDEDREADPANE, *WI; } GUI; } *MA; void *App, *folders; } global, *G = &global;
static struct { BOOL EmbeddedReadPane; } config, *C = &config;
static int fail_copy, fail_update, fail_new, fail_add, fail_delete, fail_index, delete_count, saves;
static int track_added;
static int delete_error;
static int removed_mails, selection_updates;
static int fail_file_info;
static int use_move_mapping;
static struct IMAPUIDMapping moveMapping;
static struct ExtendedMail examined;
static struct Mail cloned;
static struct Mail *currentMail;
static struct Folder *localDraftFolder;
static struct Mail *messageIDMatch;
static struct IMAPUploadRecord uploadRecord;
static struct IMAPUploadRecord draftUploadRecord;
static enum IMAPDraftDiscardStatus discardInspection;
static int draftMoveMarks, draftMoveFinishes;
static struct IMAPUIDMapping uploadMapping;
static struct TempFile sentFile;
static struct TempFile localDraftFile;
static struct TempFile draftTempFiles[8];
static int draftTempCount;
static BOOL draftFilesMatch = TRUE;
static const char *snapshotContents = "";
static const char *olderSnapshotContents = "";
static char lastSnapshotKey[18];
static struct Mail *renamed_sent;
static int has_upload_record, has_draft_upload_record, fail_upload_load, fail_prepare_sent, closed_sent;
static int uid_map_saves;
static int mui_request_result, mui_request_count;
static struct MailNode currentMailNode;
static int MUI_Request(void *app, void *window, int flags, const char *title,
                       const char *gadgets, const char *message, ...) {
  (void)app; (void)window; (void)flags;
  assert(strcmp(title, MSG_MA_ConfirmReq) == 0 && strcmp(gadgets, MSG_YesNoReq2) == 0);
  assert(strcmp(message, MSG_CO_IMAP_SENT_UPLOAD_RETRY_CONFIRM) == 0);
  mui_request_count++;
  return mui_request_result;
}
static void MA_MoveCopy(struct Mail *mail, struct Folder *folder, const char *originator, unsigned long flags) {
  (void)originator; (void)flags;
  mail->Folder = folder;
}
static void *DoMethod(void *obj, int method, ...) { (void)obj; (void)method; return current; }
static struct Folder *FindFolderByID(void *unused, int id) {
  (void)unused;
  if(current && current->ID == id) return current;
  return destination.ID == id ? &destination : NULL;
}
static struct Folder *ResolveIMAPTrashFolder(const struct MailServerNode *server) {
  if(server->trashFolder != NULL) return server->trashFolder;
  return destination.imapIconType == FT_TRASH ? &destination : NULL;
}
static struct Folder *FO_GetFolderByType(int type, void *unused) {
  (void)unused; assert(type == FT_DRAFTS); return localDraftFolder;
}
static void BuildIMAPFolderNames(const struct MailServerNode *msn, const char *mailbox,
                                 char *key, size_t keysize, char *name, size_t namesize) {
  (void)msn; (void)mailbox; (void)name; (void)namesize;
  snprintf(key, keysize, "account");
}
'''
        stubs = r'''
static BOOL LoadIMAPSyncState(const struct MailServerNode *s, const char *m,
                              const struct Folder *f, struct IMAPSyncState *state) {
  (void)s; (void)m; (void)f; memset(state, 0, sizeof(*state));
  if(use_move_mapping) state->uidValidity = 7;
  return TRUE;
}
static BOOL LoadIMAPUIDMap(const struct Folder *f, struct IMAPSyncState *state) {
  (void)f; state->uidMapAvailable = use_move_mapping;
  if(use_move_mapping) state->uidMappings = &moveMapping;
  return TRUE;
}
static BOOL LoadIMAPUploadQueue(const struct Folder *f, const struct MailServerNode *s,
                                const char *mailbox, struct IMAPUploadQueue *queue) {
  (void)f; (void)s; (void)mailbox;
  if (fail_upload_load) return FALSE;
  queue->kind = 0;
  queue->records = has_upload_record ? &uploadRecord : NULL;
  return TRUE;
}
static void FreeIMAPUploadQueue(struct IMAPUploadQueue *queue) { (void)queue; }
static BOOL LoadIMAPDraftUploadQueue(const struct Folder *f, const struct MailServerNode *s,
                                     const char *mailbox, struct IMAPUploadQueue *queue) {
  if(has_draft_upload_record) {
    queue->kind = 1; queue->records = &draftUploadRecord; return TRUE;
  }
  return LoadIMAPUploadQueue(f, s, mailbox, queue);
}
static int cancelled_cleanup_calls;
static BOOL CleanAllCancelledIMAPDraftSnapshots(const struct Folder *folder,
                                                const struct IMAPUploadQueue *queue) {
  (void)folder; (void)queue; cancelled_cleanup_calls++; return TRUE;
}
static BOOL PruneCancelledIMAPDraftRecords(const struct Folder *folder,
                                           const struct MailServerNode *server,
                                           struct IMAPUploadQueue *queue) {
  (void)folder; (void)server; (void)queue; return TRUE;
}
static BOOL SaveIMAPUploadQueue(const struct Folder *folder,
                                const struct MailServerNode *server,
                                const struct IMAPUploadQueue *queue) {
  (void)folder; (void)server; (void)queue; return TRUE;
}
static enum IMAPDraftDiscardStatus InspectIMAPDraftDiscard(
    const struct IMAPUploadQueue *queue, const char *key,
    const struct IMAPUploadRecord **candidate, const struct IMAPUploadRecord **latest) {
  const struct IMAPUploadRecord *item;
  *candidate = *latest = NULL;
  for(item = queue->records; item != NULL; item = item->next)
    if(strcmp(item->draftKey, key) == 0) {
      if(*latest == NULL || item->revision > (*latest)->revision) *latest = item;
      if(item->phase == IMAP_UPLOAD_CONFIRMED) *candidate = item;
    }
  return discardInspection;
}
static BOOL SaveUncertainIMAPDraftMove(const struct Folder *f, const struct MailServerNode *s,
                                       struct IMAPUploadQueue *q, struct IMAPUploadRecord *record,
                                       const struct IMAPSyncRequest *request) {
  (void)f; (void)s; (void)q;
  (void)request;
  assert(record == &uploadRecord);
  draftMoveMarks++;
  return TRUE;
}
static BOOL FinishIMAPDraftMove(const struct Folder *f, const struct MailServerNode *s,
                                struct IMAPUploadQueue *q, struct IMAPUploadRecord *record,
                                struct IMAPSyncRequest *request) {
  (void)f; (void)s; (void)q;
  (void)request;
  assert(record == &uploadRecord);
  draftMoveFinishes++;
  return TRUE;
}
static BOOL GetIMAPDraftSnapshotPath(const struct Folder *f, const struct MailServerNode *s,
                                     const struct IMAPUploadQueue *q, const char *key,
                                     char *path, size_t size) {
  FILE *snapshot;
  (void)f; (void)s; (void)q;
  if(!f || !key || !path) return FALSE;
  if(size < sizeof("snapshot.eml")) return FALSE;
  snprintf(path, size, "snapshot.eml");
  snprintf(lastSnapshotKey, sizeof(lastSnapshotKey), "%s", key);
  snapshot = fopen(path, "wb");
  if(snapshot == NULL) return FALSE;
  fputs(!strcmp(key, "snapshot-key-1234") ? olderSnapshotContents : snapshotContents, snapshot);
  fclose(snapshot);
  return TRUE;
}
static char *StartUnpack(const char *file, char *out, const struct Folder *folder) {
  (void)folder;
  snprintf(out, SIZE_PATHFILE, "%s", file);
  return out;
}
static void FinishUnpack(const char *file) { (void)file; }
static struct TempFile *OpenTempFile(const char *mode) {
  struct TempFile *file;
  (void)mode;
  if(draftTempCount >= (int)(sizeof(draftTempFiles) / sizeof(draftTempFiles[0])))
    return NULL;
  file = &draftTempFiles[draftTempCount++];
  memset(file, 0, sizeof(*file));
  file->FP = tmpfile();
  return file->FP ? file : NULL;
}
static BOOL ValidIMAPUploadRecord(const char *key, enum IMAPUploadPhase phase,
                                  unsigned long validity, unsigned long uid) {
  (void)phase; (void)validity; (void)uid;
  return strlen(key) == 17 && key[12] == '.' && key[16] == ',';
}
static struct TempFile *PrepareIMAPSentMailFile(const struct Mail *mail) {
  assert(mail && mail->Folder == &folder);
  assert(IsIMAPMailUploadInProgress(mail));
  if (renamed_sent) strcpy(renamed_sent->MailFile, "mnopqrstuvwx.002,SU");
  if(strcmp(mail->MailFile, "draft-file-key-12") == 0) {
    localDraftFile.FP = tmpfile();
    return localDraftFile.FP ? &localDraftFile : NULL;
  }
  return fail_prepare_sent ? NULL : &sentFile;
}
static BOOL PrepareIMAPSentMessage(FILE *source, FILE *destination) {
  (void)source; (void)destination; return TRUE;
}
static void CloseTempFile(struct TempFile *file) {
  if (file) {
    if(file->FP != NULL) { fclose(file->FP); file->FP = NULL; }
    if(file == &sentFile)
      closed_sent++;
  }
}
static BOOL IMAPFilesMatch(FILE *first, FILE *second) {
  return draftFilesMatch && RealIMAPFilesMatch(first, second);
}
static BOOL SaveIMAPSyncState(const struct IMAPSyncState *s, const struct Folder *f) {
  (void)s; (void)f; saves++; return TRUE;
}
static BOOL SaveIMAPUIDMap(const struct Folder *f, struct IMAPSyncState *state) {
  (void)f; state->uidMapDirty = FALSE; state->uidMapAvailable = TRUE;
  uid_map_saves++; return TRUE;
}
static void FreeIMAPUIDMappings(struct IMAPSyncState *state) { state->uidMappings = NULL; }
static BOOL SetIMAPUIDMapping(struct IMAPSyncState *state, unsigned long uid,
                              const char *key, unsigned int flags) {
  struct IMAPUIDMapping *mapping;
  BOOL found = FALSE;
  for (mapping = state->uidMappings; mapping; mapping = mapping->next) {
    if (mapping->uid == uid) {
      found = TRUE;
      break;
    }
  }
  if (!found) {
    mapping = &uploadMapping;
    memset(mapping, 0, sizeof(*mapping));
    mapping->uid = uid;
    mapping->next = state->uidMappings;
    state->uidMappings = mapping;
  }
  snprintf(mapping->filenameKey, sizeof(mapping->filenameKey), "%s", key);
  mapping->flags = flags;
  state->uidMapDirty = TRUE;
  return TRUE;
}
static struct IMAPUIDMapping *FindIMAPUIDMapping(const struct IMAPSyncState *state,
                                                 unsigned long uid) {
  struct IMAPUIDMapping *mapping;
  for (mapping = state->uidMappings; mapping; mapping = mapping->next)
    if (mapping->uid == uid) return mapping;
  return NULL;
}
static struct IMAPUIDMapping *FindIMAPFilenameMapping(const struct IMAPSyncState *state,
                                                       const char *key) {
  struct IMAPUIDMapping *mapping;
  for (mapping = state->uidMappings; mapping; mapping = mapping->next)
    if (!strncmp(mapping->filenameKey, key, 17)) return mapping;
  return NULL;
}
static BOOL IMAPSentMailIsPresent(const struct Mail *mail, const struct Folder *f) {
  return mail && mail->Folder == f && mail == currentMail;
}
static unsigned int GetIMAPStatusFlags(unsigned int flags) {
  return ((flags & SFLAG_READ) ? 1 : 0) |
         ((flags & SFLAG_REPLIED) ? 2 : 0) |
         ((flags & SFLAG_MARKED) ? 4 : 0);
}
static void SetYAMStatusFromIMAPFlags(struct Mail *mail, unsigned int flags) {
  mail->sflags &= ~(SFLAG_READ | SFLAG_REPLIED | SFLAG_MARKED);
  if (flags & 1) {
    mail->sflags |= SFLAG_READ;
    mail->sflags &= ~SFLAG_NEW;
  }
  if (flags & 2) mail->sflags |= SFLAG_REPLIED;
  if (flags & 4) mail->sflags |= SFLAG_MARKED;
}
static void LockMailListShared(void *list) { (void)list; }
static void UnlockMailList(void *list) { (void)list; }
static struct MailNode *FindMailByFilename(void *list, const char *filename) {
  (void)list;
  if (currentMail != NULL && !strncmp(currentMail->MailFile, filename, 17)) {
    currentMailNode.mail = currentMail;
    return &currentMailNode;
  }
  return NULL;
}
static BOOL MA_GetIndex(struct Folder *f) { (void)f; return !fail_index; }
static void GetMailFile(char *out, size_t size, const struct Folder *f, const struct Mail *m) {
  (void)f; snprintf(out, size, "%s", m->MailFile);
}
static BPTR Lock(const char *path, int mode) {
  BPTR fh; (void)mode;
  if (fail_file_info) { delete_error = 123; return NULL; }
  fh = fopen(path, "rb");
  if (!fh) delete_error = ERROR_OBJECT_NOT_FOUND;
  return fh;
}
static void UnLock(BPTR lock) { fclose(lock); }
static int IoErr(void) { return delete_error; }
static int Rename(const char *from, const char *to) { return rename(from, to) == 0; }
static void ReferenceMail(struct Mail *m) { (void)m; }
static void DereferenceMail(struct Mail *m) { (void)m; }
static BOOL SetWriteMailDataMailRef(const struct Mail *m, const struct Mail *newref) {
  (void)m; (void)newref; return TRUE;
}
static void RemoveMailFromFolder(struct Mail *m, BOOL closeWindows, BOOL checkConnections) {
  assert(m == currentMail && closeWindows && checkConnections);
  currentMail = NULL; removed_mails++;
}
static void MA_ChangeSelected(BOOL force) { assert(!force); selection_updates++; }
static BOOL MA_NewMailFile(struct Folder *f, char *path, size_t size) {
  (void)f; snprintf(path, size, "message"); return !fail_new;
}
static BOOL CopyFile(const char *dest, void *out, const char *src, void *in) {
  (void)dest; (void)out; (void)src; (void)in; return !fail_copy;
}
static char *FilePart(char *path) { return path; }
static struct ExtendedMail *MA_ExamineMail(struct Folder *f, char *path, BOOL deep) {
  (void)f; (void)deep; memset(&examined, 0, sizeof(examined));
  strcpy(examined.Mail.MailFile, path);
  if (messageIDMatch) examined.messageID = "same-message-id";
  return &examined;
}
static struct Mail *FindMailByMsgID(struct Folder *f, const char *id) {
  (void)f; (void)id; return messageIDMatch;
}
static size_t strlcpy(char *dst, const char *src, size_t size) {
  size_t len = strlen(src), n = len < size - 1 ? len : size - 1;
  memcpy(dst, src, n); dst[n] = 0; return len;
}
static struct Mail *CloneMail(struct Mail *m) { cloned = *m; return &cloned; }
static void FreeMail(struct Mail *m) { (void)m; }
static void GetSysTimeUTC(int *time) { *time = 1; }
static BOOL MA_UpdateMailFile(struct Mail *m) {
  assert(m->Folder == &folder);
  if (fail_update) return FALSE;
  assert(rename(m->MailFile, "message.renamed") == 0);
  strcpy(m->MailFile, "message.renamed");
  return TRUE;
}
static char *AddPath(char *out, const char *dir, const char *name, size_t size) {
  int length;
  (void)dir;
  length = snprintf(out, size, "%s", name);
  return length >= 0 && (size_t)length < size ? out : NULL;
}
static BOOL AddMailToFolder(struct Mail *m, struct Folder *f) {
  if (fail_add) return FALSE;
  if (track_added) currentMail = m;
  f->Total++; if (!(m->sflags & SFLAG_READ)) f->Unread++;
  if (m->sflags & SFLAG_NEW) f->New++;
  return TRUE;
}
static struct Folder *GetCurrentFolder(void) { return NULL; }
static void DisplayStatistics(struct Folder *f, BOOL b) { (void)f; (void)b; }
static void MA_FreeEMailStruct(struct ExtendedMail *m) { (void)m; }
static int DeleteFile(const char *path) {
  delete_count++; if (fail_delete) { delete_error = fail_delete; return 0; }
  remove(path); return 1;
}
'''
        main = r'''
int main(void) {
  struct MailServerNode server = {0};
  struct IMAPSyncRequest req = { .server = &server, .mailbox = "INBOX" };
  struct IMAPSyncRequest concurrent = { .server = &server, .mailbox = "INBOX" };
  {
    struct Folder first = { .ID = 40, .imapIconType = FT_DRAFTS, .imapDelimiter = '/',
      .imapAccountKey = "account", .imapMailbox = "Drafts" };
    struct Folder duplicate = { .ID = 41, .imapIconType = FT_DRAFTS,
      .imapAccountKey = "account", .imapMailbox = "Drafts" };
    struct FolderNode secondNode = { NULL, &duplicate }, firstNode = { NULL, &first };
    struct IMAPSyncRequest cleanup = { .server = &server, .mailbox = "Drafts",
      .sentDraftCleanup = TRUE, .operation = IMAP_SYNC_BEGIN };

    G->folders = &firstNode;
    firstNode.next = &secondNode;
    assert(!ProcessIMAPSyncRequest(&cleanup));
    firstNode.next = NULL;
    first.imapIconType = 0;
    assert(!ProcessIMAPSyncRequest(&cleanup));
    first.imapIconType = FT_DRAFTS;
    assert(ProcessIMAPSyncRequest(&cleanup));
    assert(cleanup.folderID == 40 && cleanup.lockedFolder == &first &&
           first.imapIconType == FT_DRAFTS && first.imapDelimiter == '/');
    cleanup.operation = IMAP_SYNC_END;
    assert(ProcessIMAPSyncRequest(&cleanup));
    G->folders = NULL;
  }
  req.operation = IMAP_SYNC_BEGIN;
  assert(ProcessIMAPSyncRequest(&req) && req.folderID == 12);
  assert(IsIMAPFolderSyncing(&folder));
  concurrent.operation = IMAP_SYNC_BEGIN;
  assert(ProcessIMAPSyncRequest(&concurrent) == IMAP_SYNC_BUSY);
  req.operation = IMAP_SYNC_CLEAN_LOCAL_DRAFT_SNAPSHOT;
  assert(ProcessIMAPSyncRequest(&req) && final_cleanup_calls == 1);
  req.lockedFolder = &destination;
  assert(!ProcessIMAPSyncRequest(&req) && final_cleanup_calls == 1);
  req.lockedFolder = &folder;
  req.operation = IMAP_SYNC_CLEAN_CANCELLED_DRAFT_SNAPSHOTS;
  assert(ProcessIMAPSyncRequest(&req) && cancelled_cleanup_calls == 1);
  req.lockedFolder = &destination;
  assert(!ProcessIMAPSyncRequest(&req) && cancelled_cleanup_calls == 1);
  req.lockedFolder = &folder;
  {
    struct Mail draft = { .sflags = SFLAG_READ | SFLAG_MARKED, .Folder = &folder };
    struct Folder localDrafts = { .ID = 30, .Type = FT_DRAFTS };
    struct Folder otherFolder = { .ID = 31 };
    struct Mail localDraft = { .Folder = &localDrafts };
    struct Mail unrelated = { .Folder = &localDrafts };
    struct Mail otherMail = { .Folder = &otherFolder };
    struct IMAPUploadRecord newer = { 0 };
    FILE *source;
    strcpy(draft.MailFile, "draft-file-key-12");
    strcpy(localDraft.MailFile, draft.MailFile);
    strcpy(unrelated.MailFile, "different-key-123");
    strcpy(otherMail.MailFile, draft.MailFile);
    strcpy(uploadRecord.filenameKey, "snapshot-key-1234");
    strcpy(uploadRecord.draftKey, draft.MailFile);
    uploadRecord.revision = 1;
    newer.revision = 2;
    strcpy(newer.filenameKey, "newest-key-123456");
    strcpy(newer.draftKey, draft.MailFile);
    uploadRecord.next = &newer;
    uploadRecord.phase = IMAP_UPLOAD_PENDING;
    has_upload_record = 1;
    req.operation = IMAP_SYNC_PREPARE_DRAFT;
    folder.imapDelimiter = '/';
    strcpy(req.draftSnapshotKey, uploadRecord.filenameKey);
    localDraftFolder = &localDrafts;
    uploadRecord.phase = IMAP_UPLOAD_CANCELLED;
    assert(ProcessIMAPSyncRequest(&req) == IMAP_SYNC_DRAFT_CANCELLED && !req.sentFile);
    assert(!IsIMAPMailUploadInProgress(&localDraft));
    uploadRecord.phase = IMAP_UPLOAD_PENDING;
    assert(!ProcessIMAPSyncRequest(&req) && !req.sentFile);
    currentMail = &localDraft;
    assert(!ProcessIMAPSyncRequest(&req) && !req.sentFile);
    source = fopen(localDraft.MailFile, "wb"); assert(source);
    assert(fputs("local draft", source) >= 0); fclose(source);
    olderSnapshotContents = "local draft";
    snapshotContents = "newer draft";
    assert(!ProcessIMAPSyncRequest(&req) && !req.sentFile);
    assert(!strcmp(lastSnapshotKey, newer.filenameKey));
    snapshotContents = "local draft";
    draftFilesMatch = FALSE;
    assert(!ProcessIMAPSyncRequest(&req) && !req.sentFile);
    draftFilesMatch = TRUE;
    assert(ProcessIMAPSyncRequest(&req) && req.sentFile == &draftTempFiles[0]);
    assert(req.delimiter == '/');
    assert(!strcmp(req.filenameKey, uploadRecord.filenameKey));
    assert(IsIMAPMailUploadInProgress(&draft));
    assert(IsIMAPMailUploadInProgress(&localDraft));
    assert(!IsIMAPMailUploadInProgress(&unrelated));
    assert(!IsIMAPMailUploadInProgress(&otherMail));
    uploadRecord.phase = IMAP_UPLOAD_CONFIRMED;
    uploadRecord.uidValidity = 7; uploadRecord.uid = 42;
    req.selectedUidValidity = 7; req.uidValidity = 7; req.uid = 42;
    req.state.uidValidity = 7; req.state.uidMapAvailable = TRUE;
    currentMail = &draft;
    req.operation = IMAP_SYNC_UPLOAD_DRAFT_MAP;
    draftFilesMatch = FALSE;
    assert(ProcessIMAPSyncRequest(&req) && uid_map_saves == 0);
    draftFilesMatch = TRUE;
    assert(ProcessIMAPSyncRequest(&req));
    assert(uploadMapping.uid == 42 && uploadMapping.flags == 5 &&
           !strcmp(uploadMapping.filenameKey, draft.MailFile) && uid_map_saves == 1);
    currentMail = NULL;
    req.operation = IMAP_SYNC_END;
    assert(ProcessIMAPSyncRequest(&req));
    assert(!IsIMAPMailUploadInProgress(&draft));
    assert(!IsIMAPMailUploadInProgress(&localDraft));
    assert(remove(localDraft.MailFile) == 0);
    uploadRecord.next = NULL;
    snapshotContents = olderSnapshotContents = "";
    localDraftFolder = NULL;
    has_upload_record = 0;
    saves = uid_map_saves = 0;
    req.operation = IMAP_SYNC_BEGIN;
    assert(ProcessIMAPSyncRequest(&req));
  }
  {
    struct Folder localDrafts = { .ID = 30, .Type = FT_DRAFTS };
    struct Mail localDraft = { .Folder = &localDrafts };
    struct IMAPUploadRecord newer = { 0 };
    FILE *source;

    strcpy(localDraft.MailFile, "draft-file-key-12");
    strcpy(uploadRecord.draftKey, localDraft.MailFile);
    strcpy(uploadRecord.filenameKey, "snapshot-key-1234");
    uploadRecord.phase = IMAP_UPLOAD_CONFIRMED;
    uploadRecord.revision = 1;
    uploadRecord.uidValidity = 7; uploadRecord.uid = 42;
    newer.phase = IMAP_UPLOAD_CANCELLED; newer.revision = 2;
    strcpy(newer.draftKey, localDraft.MailFile);
    strcpy(newer.filenameKey, "newest-key-123456");
    uploadRecord.next = &newer;
    has_upload_record = 1;
    localDraftFolder = &localDrafts;
    currentMail = &localDraft;
    folder.imapIconType = FT_DRAFTS;
    strcpy(req.draftDiscardKey, localDraft.MailFile);
    req.operation = IMAP_SYNC_PREPARE_DRAFT_DISCARD;
    source = fopen(localDraft.MailFile, "wb"); assert(source);
    assert(fputs("local draft", source) >= 0); fclose(source);
    olderSnapshotContents = "older draft"; snapshotContents = "local draft";
    discardInspection = IMAP_DRAFT_DISCARD_BLOCKED;
    req.uid = 99; req.uidValidity = 99;
    assert(!ProcessIMAPSyncRequest(&req) && !req.comparisonFile);
    assert(!req.uid && !req.uidValidity && !IsIMAPMailUploadInProgress(&localDraft));
    discardInspection = IMAP_DRAFT_DISCARD_NO_REMOTE;
    assert(ProcessIMAPSyncRequest(&req) == IMAP_SYNC_DRAFT_DISCARD_NO_REMOTE);
    assert(!req.comparisonFile && !req.uid && IsIMAPMailUploadInProgress(&localDraft));
    req.operation = IMAP_SYNC_END;
    assert(ProcessIMAPSyncRequest(&req));
    req.operation = IMAP_SYNC_BEGIN;
    assert(ProcessIMAPSyncRequest(&req));
    req.operation = IMAP_SYNC_PREPARE_DRAFT_DISCARD;
    discardInspection = IMAP_DRAFT_DISCARD_CANDIDATE;
    assert(ProcessIMAPSyncRequest(&req) == TRUE);
    assert(req.uid == 42 && req.uidValidity == 7 && req.comparisonFile != NULL);
    assert(!strcmp(req.draftSnapshotKey, uploadRecord.filenameKey));
    assert(IsIMAPMailUploadInProgress(&localDraft));
    req.operation = IMAP_SYNC_LOCK_DISCARD_TRASH;
    req.trashFolderID = destination.ID;
    req.discardTrashMailbox = "Trash";
    server.trashFolder = &destination;
    destination.imapIconType = 0;
    strcpy(destination.imapMailbox, "Trash");
    strcpy(destination.imapAccountKey, "other");
    assert(!ProcessIMAPSyncRequest(&req) && !req.trashLock);
    strcpy(destination.imapAccountKey, "account");
    destination.imapEditing = TRUE;
    assert(!ProcessIMAPSyncRequest(&req) && !req.trashLock);
    destination.imapEditing = FALSE;
    req.discardTrashMailbox = "Other";
    assert(!ProcessIMAPSyncRequest(&req) && !req.trashLock);
    req.discardTrashMailbox = "Trash";
    {
      struct IMAPSyncLock busy = {0};
      destination.imapSyncGeneration = 33;
      busy.folderID = destination.ID;
      busy.generation = destination.imapSyncGeneration;
      busy.next = imapSyncLocks;
      imapSyncLocks = &busy;
      assert(ProcessIMAPSyncRequest(&req) == IMAP_SYNC_BUSY && !req.trashLock);
      imapSyncLocks = busy.next;
    }
    assert(ProcessIMAPSyncRequest(&req) && req.trashLock);
    assert(IsIMAPFolderSyncing(&destination));
    assert(!ProcessIMAPSyncRequest(&req));
    req.operation = IMAP_SYNC_MARK_DRAFT_MOVE;
    req.selectedUidValidity = 8;
    assert(!ProcessIMAPSyncRequest(&req) && !draftMoveMarks);
    req.selectedUidValidity = 7; req.uid = 43;
    assert(!ProcessIMAPSyncRequest(&req) && !draftMoveMarks);
    req.uid = 42; destination.imapSyncGeneration++;
    assert(!ProcessIMAPSyncRequest(&req) && !draftMoveMarks);
    destination.imapSyncGeneration--;
    assert(ProcessIMAPSyncRequest(&req) && draftMoveMarks == 1);
    req.operation = IMAP_SYNC_FINISH_DRAFT_MOVE;
    req.uid = 99;
    assert(!ProcessIMAPSyncRequest(&req) && !draftMoveFinishes);
    req.uid = 42;
    assert(ProcessIMAPSyncRequest(&req) && draftMoveFinishes == 1);
    req.operation = IMAP_SYNC_END;
    assert(ProcessIMAPSyncRequest(&req));
    assert(!IsIMAPMailUploadInProgress(&localDraft));
    assert(!IsIMAPFolderSyncing(&destination));
    server.trashFolder = NULL;
    req.sentDraftCleanup = TRUE;
    req.operation = IMAP_SYNC_BEGIN;
    assert(ProcessIMAPSyncRequest(&req));
    req.operation = IMAP_SYNC_PREPARE_DRAFT_DISCARD;
    assert(!ProcessIMAPSyncRequest(&req) && !req.comparisonFile);
    server.trashFolder = &destination;
    strcpy(destination.imapMailbox, "CustomTrash");
    assert(ProcessIMAPSyncRequest(&req));
    assert(req.trashFolderID == destination.ID &&
           !strcmp(req.discardTrashMailbox, "CustomTrash"));
    req.operation = IMAP_SYNC_LOCK_DISCARD_TRASH;
    assert(ProcessIMAPSyncRequest(&req) && req.trashLock);
    req.operation = IMAP_SYNC_END;
    assert(ProcessIMAPSyncRequest(&req));
    server.trashFolder = NULL; req.sentDraftCleanup = FALSE;
    assert(remove(localDraft.MailFile) == 0);
    currentMail = NULL; localDraftFolder = NULL; has_upload_record = 0;
    uploadRecord.next = NULL; folder.imapIconType = 0;
    destination.imapIconType = 0; strcpy(destination.imapMailbox, "Archive");
    snapshotContents = olderSnapshotContents = "";
    req.operation = IMAP_SYNC_BEGIN;
    assert(ProcessIMAPSyncRequest(&req));
  }
  {
    struct Mail sent = { .Folder = &folder, .sflags = SFLAG_READ };
    struct Folder localDrafts = { .ID = 30, .Type = FT_DRAFTS };
    struct Mail localDraft = { .Folder = &localDrafts };
    req.operation = IMAP_SYNC_PREPARE_SENT; req.sentMail = &sent;
    strcpy(sent.MailFile, "bad");
    assert(!ProcessIMAPSyncRequest(&req) && !req.sentFile);
    strcpy(sent.MailFile, "abcdefghijkl.001,SU");
    sent.Folder = &destination;
    assert(!ProcessIMAPSyncRequest(&req) && !req.sentFile);
    sent.Folder = &folder; fail_prepare_sent = 1;
    assert(!ProcessIMAPSyncRequest(&req) && !req.sentFile && !IsIMAPMailUploadInProgress(&sent));
    fail_prepare_sent = 0; renamed_sent = &sent;
    assert(!ProcessIMAPSyncRequest(&req) && !req.sentFile && closed_sent == 1);
    renamed_sent = NULL; strcpy(sent.MailFile, "abcdefghijkl.001,SU");
    assert(ProcessIMAPSyncRequest(&req) && req.sentFile == &sentFile);
    assert(!strcmp(req.filenameKey, "abcdefghijkl.001,"));
    assert(IsIMAPMailUploadInProgress(&sent));
    strcpy(localDraft.MailFile, sent.MailFile);
    assert(!IsIMAPMailUploadInProgress(&localDraft));
    strcpy(sent.MailFile, "abcdefghijkl.001,XX");
    assert(IsIMAPMailUploadInProgress(&sent));
    strcpy(sent.MailFile, "mnopqrstuvwx.002,SU");
    assert(!IsIMAPMailUploadInProgress(&sent));
    strcpy(sent.MailFile, "abcdefghijkl.001,SU");
    sent.Folder = &destination;
    assert(!IsIMAPMailUploadInProgress(&sent));
    sent.Folder = &folder;
    {
      struct IMAPUIDMapping oldMapping = { .uid = 8 };
      oldMapping.next = NULL;
      strcpy(oldMapping.filenameKey, "old-file-key-1234");
      req.state.uidValidity = 6;
      req.state.lastUID = 90;
      req.state.uidMappings = &oldMapping;
      req.selectedUidValidity = 7;
      req.operation = IMAP_SYNC_UPLOAD_SELECTED;
      assert(ProcessIMAPSyncRequest(&req));
      assert(req.state.uidValidity == 7 && req.state.lastUID == 0);
      assert(req.state.uidMapRebuilding && req.state.uidMappings == NULL);
      assert(uid_map_saves == 1 && saves == 1);

      req.state.lastUID = 90;
      req.state.uidMapAvailable = FALSE;
      req.state.uidMapRebuilding = FALSE;
      assert(ProcessIMAPSyncRequest(&req));
      assert(req.state.uidMapRebuilding && req.state.lastUID == 90);
      assert(uid_map_saves == 2);

      currentMail = &sent;
      sent.sflags = SFLAG_READ;
      req.operation = IMAP_SYNC_UPLOAD_MAP;
      req.uidValidity = 7;
      req.uid = 42;
      assert(ProcessIMAPSyncRequest(&req));
      assert(uploadMapping.uid == 42 && uploadMapping.flags == 1);
      assert(!strcmp(uploadMapping.filenameKey, req.filenameKey));
      assert(uid_map_saves == 3);

      req.uidValidity = 8;
      assert(!ProcessIMAPSyncRequest(&req));
      req.uidValidity = 7;
      strcpy(uploadMapping.filenameKey, "different-file-key");
      assert(!ProcessIMAPSyncRequest(&req));
      global.MA = (void *)&mainApp;
      req.operation = IMAP_SYNC_UPLOAD_CONFIRM_RETRY;
      mui_request_result = 0;
      assert(!ProcessIMAPSyncRequest(&req));
      mui_request_result = 1;
      assert(ProcessIMAPSyncRequest(&req));
      assert(mui_request_count == 2);
      currentMail = NULL;
      saves = uid_map_saves = 0;
    }
    folder.imapSyncGeneration++;
    assert(!IsIMAPMailUploadInProgress(&sent));
    folder.imapSyncGeneration--;
    assert(!ProcessIMAPSyncRequest(&req));
    req.sentMail = NULL;
  }
  req.operation = IMAP_SYNC_DELIVER; req.tempPath = "temp";
  req.statusFlags = SFLAG_READ; assert(ProcessIMAPSyncRequest(&req));
  assert(req.newlyImported && folder.Total == 1 && folder.Unread == 0 && folder.New == 0);
  junkFolder = TRUE;
  req.statusFlags = 0; assert(ProcessIMAPSyncRequest(&req));
  assert(hasStatusSpam(&cloned));
  junkFolder = FALSE;
  assert(folder.Total == 2 && folder.Unread == 1 && folder.New == 0);
  req.markAsNew = TRUE; req.statusFlags = SFLAG_READ; assert(ProcessIMAPSyncRequest(&req));
  assert(folder.Total == 3 && folder.Unread == 1 && folder.New == 0);
  req.statusFlags = 0; assert(ProcessIMAPSyncRequest(&req));
  assert(folder.Total == 4 && folder.Unread == 2 && folder.New == 1);
  fail_copy = 1; assert(!ProcessIMAPSyncRequest(&req));
  assert(folder.Total == 4 && delete_count == 1 && (folder.Flags & FOFL_MODIFY));
  fail_copy = 0; fail_update = 1; assert(!ProcessIMAPSyncRequest(&req));
  assert(folder.Total == 4 && delete_count == 2);
  fail_update = 0; fail_new = 1; assert(!ProcessIMAPSyncRequest(&req));
  assert(delete_count == 2);
  fail_new = 0; fail_add = 1; assert(!ProcessIMAPSyncRequest(&req));
  assert(delete_count == 3 && folder.Total == 4);
  assert(fopen("message.renamed", "rb") == NULL);
  {
    struct Mail sent = { .Folder = &folder };
    struct IMAPUIDMapping mapped = { .uid = 11 };
    int phase;
    strcpy(sent.MailFile, "12345678901234567.eml");
    strcpy(uploadRecord.filenameKey, "12345678901234567");
    req.state.uidMapRebuilding = FALSE; req.state.uidMappings = NULL;
    messageIDMatch = &sent; fail_add = 0; req.uid = 42; req.newlyImported = FALSE;
    assert(ProcessIMAPSyncRequest(&req) && folder.Total == 4);
    assert(!req.newlyImported);
    req.state.uidMappings = NULL;
    has_upload_record = 1;
    strcpy(uploadRecord.filenameKey, "76543210987654321");
    assert(ProcessIMAPSyncRequest(&req) && folder.Total == 4);
    strcpy(uploadRecord.filenameKey, "12345678901234567");
    for (phase = 0; phase < 3; phase++) {
      uploadRecord.phase = phase;
      assert(ProcessIMAPSyncRequest(&req) && folder.Total == 5 + phase);
      assert(remove("message.renamed") == 0);
    }
    fail_upload_load = 1;
    assert(!ProcessIMAPSyncRequest(&req) && folder.Total == 7);
    fail_upload_load = has_upload_record = 0;
    req.state.uidMappings = NULL; req.state.uidMapRebuilding = TRUE;
    assert(ProcessIMAPSyncRequest(&req) && folder.Total == 8);
    assert(remove("message.renamed") == 0);
    req.state.uidMapRebuilding = FALSE;
    strcpy(mapped.filenameKey, "12345678901234567");
    req.state.uidMappings = &mapped;
    assert(ProcessIMAPSyncRequest(&req) && folder.Total == 9);
    assert(remove("message.renamed") == 0);
    req.state.uidMappings = NULL;
    messageIDMatch = NULL;
  }
  {
    struct Mail mail = { .Folder = &folder };
    int deletes = delete_count;
    strcpy(mail.MailFile, "12345678901234567.eml");
    currentMail = &mail;
    req.operation = IMAP_SYNC_RECONCILE;
    strcpy(req.filenameKey, "12345678901234567");
    req.baselineFlags = 0; req.serverFlags = 2;
    assert(ProcessIMAPSyncRequest(&req) && !req.foundMail);
    {
      FILE *fh = fopen(mail.MailFile, "wb");
      assert(fh); fclose(fh);
    }
    fail_file_info = 1;
    assert(!ProcessIMAPSyncRequest(&req));
    fail_file_info = 0;
    junkFolder = TRUE;
    assert(ProcessIMAPSyncRequest(&req) && req.foundMail && req.localFlags == 2);
    assert(hasStatusSpam(&mail));
    mail.sflags = SFLAG_HAM;
    assert(ProcessIMAPSyncRequest(&req) && hasStatusHam(&mail) && !hasStatusSpam(&mail));
    junkFolder = FALSE;
    mail.sflags = SFLAG_READ;
    req.serverFlags = 2;
    assert(ProcessIMAPSyncRequest(&req) && req.foundMail && req.localFlags == 1);
    currentMail = NULL;
    assert(ProcessIMAPSyncRequest(&req) && !req.foundMail);

    req.operation = IMAP_SYNC_REMOVE_LOCAL;
    currentMail = &mail; fail_index = 1;
    assert(!ProcessIMAPSyncRequest(&req) && currentMail == &mail && removed_mails == 0);
    fail_index = 0;
    strcpy(draftUploadRecord.draftKey, "12345678901234567");
    draftUploadRecord.phase = IMAP_UPLOAD_PENDING;
    has_draft_upload_record = 1;
    assert(ProcessIMAPSyncRequest(&req) && currentMail == &mail &&
           removed_mails == 0 && delete_count == deletes);
    has_draft_upload_record = 0;
    strcpy(uploadRecord.filenameKey, "12345678901234567");
    uploadRecord.phase = IMAP_UPLOAD_UNCERTAIN;
    has_upload_record = 1;
    assert(ProcessIMAPSyncRequest(&req) && currentMail == &mail &&
           removed_mails == 0 && delete_count == deletes);
    uploadRecord.phase = IMAP_UPLOAD_CONFIRMED;
    fail_delete = 1;
    assert(!ProcessIMAPSyncRequest(&req) && currentMail == &mail && removed_mails == 0);
    fail_delete = 0; has_upload_record = 0;
    assert(ProcessIMAPSyncRequest(&req) && currentMail == NULL && removed_mails == 1);
    assert(ProcessIMAPSyncRequest(&req) && removed_mails == 1 && selection_updates == 0);
    currentMail = &mail; fail_delete = ERROR_OBJECT_NOT_FOUND;
    assert(ProcessIMAPSyncRequest(&req) && currentMail == NULL && removed_mails == 2);
    fail_delete = 0;
  }
  {
    struct Mail mail = { .Folder = &folder, .sflags = SFLAG_READ };
    strcpy(mail.MailFile, "12345678901234567.eml");
    currentMail = &mail;
    strcpy(req.filenameKey, "12345678901234567");
    req.operation = IMAP_SYNC_DELIVER; req.restoreMissing = TRUE;
    fail_copy = 1;
    assert(!ProcessIMAPSyncRequest(&req) && currentMail == &mail);
    assert(fopen(mail.MailFile, "rb") == NULL);
    fail_copy = 0;
    assert(ProcessIMAPSyncRequest(&req));
    assert(currentMail == &mail && mail.sflags == SFLAG_READ);
    {
      FILE *fh = fopen(mail.MailFile, "rb");
      assert(fh); fclose(fh);
    }
    assert(remove(mail.MailFile) == 0);
    req.restoreMissing = FALSE; currentMail = NULL;
  }
  {
    struct Mail draft = { .Folder = &folder };
    strcpy(draft.MailFile, "draft-file-key-12");
    strcpy(draftUploadRecord.draftKey, draft.MailFile);
    draftUploadRecord.phase = IMAP_UPLOAD_CONFIRMED;
    has_draft_upload_record = 1;
    messageIDMatch = &draft;
    req.operation = IMAP_SYNC_DELIVER;
    req.restoreMissing = FALSE;
    req.uid = 77;
    req.statusFlags = 0;
    req.state.uidMapRebuilding = FALSE;
    req.state.uidMappings = NULL;
    track_added = 1;
    assert(ProcessIMAPSyncRequest(&req));
    assert(currentMail == &cloned && !strcmp(cloned.MailFile, "message.renamed"));
    assert(uploadMapping.uid == 77 &&
           !strcmp(uploadMapping.filenameKey, cloned.MailFile));
    assert(remove(cloned.MailFile) == 0);
    currentMail = NULL;
    messageIDMatch = NULL;
    has_draft_upload_record = 0;
    track_added = 0;
    req.state.uidMappings = NULL;
  }
  {
    struct IMAPUIDMapping first = { .uid = 2, .flags = 1 };
    struct IMAPUIDMapping alias = { .uid = 3, .flags = 2 };
    strcpy(first.filenameKey, "12345678901234567");
    strcpy(alias.filenameKey, first.filenameKey);
    first.next = &alias; req.state.uidMappings = &first;
    req.uid = 2; req.baselineFlags = 1; req.statusFlags = SFLAG_READ;
    strcpy(req.filenameKey, first.filenameKey);
    req.operation = IMAP_SYNC_DELIVER; req.restoreMissing = TRUE; track_added = 1; fail_add = 0;
    assert(ProcessIMAPSyncRequest(&req));
    assert(currentMail == &cloned && !strcmp(first.filenameKey, "message.renamed"));
    assert(!strcmp(alias.filenameKey, first.filenameKey) && alias.flags == 2);
    assert(first.flags == 1 && req.state.uidMapDirty);
    assert(remove("message.renamed") == 0);
    currentMail = NULL; track_added = 0; req.state.uidMappings = NULL;
  }
  req.operation = IMAP_SYNC_SAVE; assert(ProcessIMAPSyncRequest(&req) && saves == 1);
  current = NULL; assert(!ProcessIMAPSyncRequest(&req));
  current = &replacement; assert(!ProcessIMAPSyncRequest(&req));
  assert(ProcessIMAPSyncRequest(&concurrent));
  concurrent.operation = IMAP_SYNC_END; assert(ProcessIMAPSyncRequest(&concurrent));
  current = &folder; folder.imapSyncGeneration++;
  assert(!ProcessIMAPSyncRequest(&req));
  req.operation = IMAP_SYNC_END; assert(ProcessIMAPSyncRequest(&req));
  assert(closed_sent == 2 && !req.sentFile);
  {
    struct Mail sent = { .Folder = &folder };
    strcpy(sent.MailFile, "abcdefghijkl.001,SU");
    assert(!IsIMAPMailUploadInProgress(&sent));
  }
  current = &folder; concurrent.operation = IMAP_SYNC_BEGIN; folder.imapEditing = TRUE;
  assert(ProcessIMAPSyncRequest(&concurrent) == IMAP_SYNC_BUSY);
  folder.imapEditing = FALSE; assert(ProcessIMAPSyncRequest(&concurrent));
  concurrent.operation = IMAP_SYNC_END; assert(ProcessIMAPSyncRequest(&concurrent));
  assert(!IsIMAPFolderSyncing(&folder));
  {
    struct IMAPDeleteBatch batch = { .manualMove = TRUE, .count = 1 };
    struct IMAPSyncRequest move = { .server = &server, .mailbox = "INBOX",
      .folderID = 12, .trashFolderID = 13, .deleteBatch = &batch,
      .operation = IMAP_SYNC_DELETE_BEGIN };
    struct IMAPDeleteBatch secondBatch = { .manualMove = TRUE, .count = 1 };
    struct IMAPSyncRequest secondMove = { .server = &server, .mailbox = "INBOX",
      .folderID = 12, .trashFolderID = 13, .deleteBatch = &secondBatch,
      .operation = IMAP_SYNC_DELETE_BEGIN };
    struct Mail mail = { .Folder = &folder };
    struct IMAPUIDMapping alias = { .uid = 43 };
    strcpy(batch.trashMailbox, "Archive");
    strcpy(batch.sourceMailbox, "INBOX"); strcpy(batch.accountKey, "account");
    batch.sourceFolderID = 12;
    strcpy(batch.items[0].mailFile, "12345678901234567.old");
    strcpy(secondBatch.trashMailbox, "Archive");
    strcpy(secondBatch.items[0].mailFile, "12345678901234567.old");
    strcpy(mail.MailFile, "12345678901234567.new");
    currentMail = &mail;
    use_move_mapping = 1;
    memset(&moveMapping, 0, sizeof(moveMapping));
    moveMapping.uid = 42;
    strcpy(moveMapping.filenameKey, "12345678901234567");
    assert(ProcessIMAPSyncRequest(&move) == TRUE);
    assert(batch.items[0].uid == 42 && IsIMAPFolderSyncing(&folder));
    assert(IsIMAPFolderSyncing(&destination));
    assert(IsIMAPMailMoveInProgress(&mail));
    move.operation = IMAP_SYNC_END;
    assert(ProcessIMAPSyncRequest(&move) == TRUE);
    assert(!IsIMAPFolderSyncing(&destination));
    assert(IsIMAPMailMoveInProgress(&mail));
    assert(ProcessIMAPSyncRequest(&secondMove) == IMAP_SYNC_BUSY);
    move.operation = IMAP_SYNC_MOVE_END;
    assert(ProcessIMAPSyncRequest(&move) == TRUE);
    assert(!IsIMAPMailMoveInProgress(&mail));
    move.operation = IMAP_SYNC_DELETE_BEGIN;
    batch.manualMove = FALSE;
    assert(!ProcessIMAPSyncRequest(&move));
    server.trashFolder = &destination;
    strcpy(batch.items[0].mailFile, mail.MailFile);
    assert(ProcessIMAPSyncRequest(&move));
    move.operation = IMAP_SYNC_DELETE_COMPLETE;
    assert(ProcessIMAPSyncRequest(&move));
    move.operation = IMAP_SYNC_END;
    assert(ProcessIMAPSyncRequest(&move));
    server.trashFolder = NULL;
    batch.manualMove = TRUE;
    mail.Folder = &folder;
    move.operation = IMAP_SYNC_DELETE_BEGIN;
    strcpy(alias.filenameKey, moveMapping.filenameKey);
    moveMapping.next = &alias;
    assert(!ProcessIMAPSyncRequest(&move));
    moveMapping.next = NULL;
    use_move_mapping = 0;
    currentMail = NULL;
  }
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "test.c"
            executable = pathlib.Path(tmp) / "test"
            path.write_text(harness + state + definitions + files_match + stubs + implementation + main)
            subprocess.run(["cc", "-std=gnu89", "-Wall", "-Wextra", "-Werror",
                            "-D_POSIX_C_SOURCE=200809L", "-Wdeclaration-after-statement",
                            str(path), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], cwd=tmp, check=True)


if __name__ == "__main__":
    unittest.main()
