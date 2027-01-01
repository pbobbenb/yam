"""Verify that the sent-upload preference remains opt-in and persists."""

import pathlib
import subprocess
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


class IMAPSentIdentityTest(unittest.TestCase):
    def test_sent_destination_respects_disabled_imap_upload(self):
        source = (ROOT / "src/tcp/smtp.c").read_text()
        start = source.index("static struct Folder *FindSentFolderForTransfer(")
        code = source[start:source.index("///\n/// SendMails", start)]
        self.assertIn("tc->sentFolder = FindSentFolderForTransfer(tc->uin, tc->msn);",
                      source[source.index("BOOL SendMails("):])
        harness = r'''
#include <assert.h>
#include <stddef.h>
#define FALSE 0
#define TRUE 1
#define MST_IMAP 1
#define MST_POP3 2
#define FT_SENT 3
struct Folder { char imapMailbox[16]; };
struct UserIdentityNode { int sentFolderID, incomingType, uploadSentMail; };
struct MailServerNode { int mailStoreFolderID; };
struct Global { void *folders; };
static struct Global global;
static struct Global *G = &global;
static struct Folder local = { "" }, custom = { "" }, remote = { "Sent" };
static struct Folder *defaultFolder = &local;
static struct Folder *FindFolderByID(void *folders, int id) {
  (void)folders;
  return id == 1 ? &remote : id == 2 ? &custom : NULL;
}
static struct Folder *FO_GetFolderByType(int type, int *pos) {
  assert(type == FT_SENT && pos == NULL);
  return defaultFolder;
}
'''
        main = r'''
int main(void) {
  struct UserIdentityNode identity = { 1, MST_IMAP, FALSE };
  struct MailServerNode server = { 0 };
  assert(FindSentFolderForTransfer(&identity, &server) == &local);
  identity.uploadSentMail = TRUE;
  assert(FindSentFolderForTransfer(&identity, &server) == &remote);
  identity.uploadSentMail = FALSE;
  identity.sentFolderID = 2;
  assert(FindSentFolderForTransfer(&identity, &server) == &custom);
  identity.sentFolderID = 0;
  server.mailStoreFolderID = 1;
  assert(FindSentFolderForTransfer(&identity, &server) == &local);
  identity.incomingType = MST_POP3;
  assert(FindSentFolderForTransfer(&identity, &server) == &remote);
  identity.incomingType = MST_IMAP;
  defaultFolder = &remote;
  assert(FindSentFolderForTransfer(&identity, &server) == NULL);
  defaultFolder = NULL;
  assert(FindSentFolderForTransfer(&identity, &server) == NULL);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "sent-folder.c"
            executable = pathlib.Path(tmp) / "sent-folder"
            path.write_text(harness + code + main)
            subprocess.run(["cc", "-std=gnu89", "-Wall", "-Wextra", "-Werror",
                            "-Wdeclaration-after-statement",
                            str(path), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True)

    def test_confirmed_send_cleans_up_only_after_smtp_disconnect(self):
        write = (ROOT / "src/mui/WriteWindow.c").read_text()
        compose = (ROOT / "src/YAM_WR.c").read_text()
        draft_block_start = compose.index("  if(comp->DraftMail != NULL)",
                                          compose.index("BOOL WriteOutMessage("))
        compose_draft = compose[draft_block_start:
                                compose.index("  // put the From:", draft_block_start)]
        smtp = (ROOT / "src/tcp/smtp.c").read_text()
        transfer = (ROOT / "src/MailTransferList.h").read_text()
        main_folder = (ROOT / "src/YAM_mainFolder.h").read_text()
        parser = (ROOT / "src/YAM_MAf.c").read_text(encoding="latin1")
        self.assertIn("char                     DraftAccount[SIZE_PATHFILE];", main_folder)
        self.assertIn("char                     DraftMailbox[SIZE_PATHFILE];", main_folder)
        self.assertIn("char                     DraftFile[SIZE_MFILE];", main_folder)
        self.assertIn("x-yam-draft-account", parser)
        self.assertIn("x-yam-draft-mailbox", parser)
        self.assertIn("x-yam-draft-file", parser)
        self.assertIn("comp.DraftMail = wmData->draftMail;", write)
        self.assertIn("comp.DraftSnapshot == NULL && newMailList != NULL", write)
        self.assertIn("X-YAM-Draft-Account", compose)
        self.assertIn("X-YAM-Draft-Mailbox", compose)
        self.assertIn("X-YAM-Draft-File", compose)
        self.assertIn("draftFile[17] = '\\0';", compose)
        self.assertNotIn("BuildIMAPFolderNames", compose_draft)
        self.assertIn("TRF_IMAP_DRAFT_CLEANUP", transfer)
        self.assertIn("CaptureIMAPDraftCleanupInfo(tn, mail, tc->outFolder);", smtp)
        self.assertIn("CleanupSentIMAPDraft(server, tn->draftMailbox, tn->draftFile, tn->draftSnapshot)", smtp)
        self.assertLess(smtp.index("DisconnectFromHost(tc->conn);"),
                        smtp.index("CleanupQueuedIMAPDraftsAfterSend(transferList);"))
        self.assertLess(smtp.index("UploadQueuedSentMailsToIMAP(tc, transferList);"),
                        smtp.index("CleanupQueuedIMAPDraftsAfterSend(transferList);"))
        self.assertNotIn("DeleteLocalDraftAfterSend(", smtp)
        self.assertNotIn("RemoveIMAPDraftAfterSend(", smtp)

    def test_sent_draft_without_server_copy_is_deleted(self):
        source = (ROOT / "src/mui/WriteWindow.c").read_text()
        start = source.index("static void DeleteSentLocalDraft(")
        code = source[start:source.index("// the identity's chosen Drafts folder", start)]
        harness = r'''
#include <assert.h>
#include <stddef.h>
typedef int BOOL;
#define TRUE 1
#define FALSE 0
#define FT_DRAFTS 1
#define DELF_AT_ONCE 1
enum LocalDraftDiscardResult {
  LOCAL_DRAFT_DISCARD_ERROR, LOCAL_DRAFT_DISCARD_READY, LOCAL_DRAFT_DISCARD_REMOTE
};
struct Folder { int unused; };
struct Mail { int unused; };
struct IMAPDraftDiscardTarget { int unused; };
static struct Folder drafts;
static int exists, moving, deleted;
static enum LocalDraftDiscardResult prepared;
static struct Folder *FO_GetFolderByType(int type, void *unused) {
  (void)unused; assert(type == FT_DRAFTS); return &drafts;
}
static BOOL MailExists(struct Mail *mail, struct Folder *folder) {
  (void)mail; (void)folder; return exists;
}
static BOOL IsIMAPMailMoveInProgress(struct Mail *mail) { (void)mail; return moving; }
static enum LocalDraftDiscardResult PrepareLocalDraftDiscard(
    struct Mail *mail, struct IMAPDraftDiscardTarget *target) {
  (void)mail; (void)target; return prepared;
}
static void MA_DeleteSingle(struct Mail *mail, int flags) {
  (void)mail; (void)flags; deleted++;
}
'''
        main = r'''
int main(void) {
  struct Mail mail;
  exists = TRUE; prepared = LOCAL_DRAFT_DISCARD_READY;
  DeleteSentLocalDraft(&mail);
  assert(deleted == 1);
  prepared = LOCAL_DRAFT_DISCARD_REMOTE; DeleteSentLocalDraft(&mail);
  prepared = LOCAL_DRAFT_DISCARD_ERROR; DeleteSentLocalDraft(&mail);
  prepared = LOCAL_DRAFT_DISCARD_READY;
  moving = TRUE; DeleteSentLocalDraft(&mail);
  moving = FALSE; exists = FALSE; DeleteSentLocalDraft(&mail);
  assert(deleted == 1);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "sent-draft.c"
            executable = pathlib.Path(tmp) / "sent-draft"
            path.write_text(harness + code + main)
            subprocess.run(["cc", "-std=gnu89", "-Wall", "-Wextra", "-Werror",
                            "-Wdeclaration-after-statement",
                            str(path), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True)

    def test_retained_drafts_warn_once_only_when_cleanup_failed(self):
        source = (ROOT / "src/tcp/smtp.c").read_text()
        start = source.index("static void WarnRetainedDraftsAfterSend(")
        code = source[start:source.index("/// SendSMTPCommand", start)]
        harness = r'''
#include <assert.h>
#define TRF_IMAP_DRAFT_CLEANUP 1
#define MSG_WR_DRAFT_CLEANUP_PAUSED 1
#define W(...) ((void)0)
#define tr(x) (x)
#define isFlagSet(flags, flag) ((flags) & (flag))
struct MailTransferNode {
  struct MailTransferNode *next;
  unsigned int tflags;
  char draftFile[18];
};
struct MailTransferList { struct MailTransferNode *first; };
#define ForEachMailTransferNode(list, node) \
  for ((node) = (list)->first; (node) != 0; (node) = (node)->next)
static int warnings;
static void ER_NewError(int message) {
  assert(message == MSG_WR_DRAFT_CLEANUP_PAUSED);
  warnings++;
}
'''
        main = r'''
int main(void) {
  struct MailTransferNode third = {0, 0, "draft"};
  struct MailTransferNode second = {&third, TRF_IMAP_DRAFT_CLEANUP, ""};
  struct MailTransferNode first = {&second, 0, "draft"};
  struct MailTransferList list = {&first};
  WarnRetainedDraftsAfterSend(&list);
  assert(warnings == 0);
  first.tflags = TRF_IMAP_DRAFT_CLEANUP;
  third.tflags = TRF_IMAP_DRAFT_CLEANUP;
  WarnRetainedDraftsAfterSend(&list);
  assert(warnings == 1);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "retained-drafts.c"
            executable = pathlib.Path(tmp) / "retained-drafts"
            path.write_text(harness + code + main)
            subprocess.run(["cc", "-std=gnu89", "-Wall", "-Wextra", "-Werror",
                            "-Wdeclaration-after-statement",
                            str(path), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True)

    def test_server_draft_double_click_opens_it_for_editing(self):
        source = (ROOT / "src/mui/MainMailList.c").read_text()
        start = source.index("  if(msg->entryNum >= 0)", source.index("DECLARE(DoubleClicked)"))
        code = source[start:source.index("  RETURN(0);", start)]
        writer = (ROOT / "src/YAM_WR.c").read_text()
        start = writer.index("      if(isDraftsFolder(folder) == TRUE)",
                             writer.index("struct WriteMailData *NewEditMailWindow("))
        mode = writer[start:writer.index("      if((wmData = CreateWriteWindow", start)]
        start = writer.index("      // set either the draft or the reference mail pointer accordingly",
                             writer.index("struct WriteMailData *NewEditMailWindow("))
        assignment = writer[start:writer.index("      msglen = dstrlen(cmsg);", start)]
        harness = r'''
#include <assert.h>
#include <stdarg.h>
#include <stddef.h>
typedef int BOOL;
#define TRUE 1
#define FALSE 0
#define FT_CUSTOM 0
#define FT_DRAFTS 1
#define FT_INCOMING 2
#define MUIM_NList_GetEntry 1
#define MUIM_CallHook 2
#define MSG_CO_IMAP_DRAFT_EDIT_UNAVAILABLE 6
#define obj NULL
#define _app(x) NULL
#define tr(x) (x)
enum NewMailMode { NMM_REDIRECT, NMM_EDIT, NMM_EDITASNEW };
struct Folder { int Type, imapIconType; char imapMailbox[32], imapAccountKey[32]; };
struct Mail { struct Folder *Folder; };
struct WriteMailData { struct Mail *draftMail, *serverDraftMail, *refMail; };
struct ExtendedMail { BOOL Redirect; };
struct Message { int entryNum; };
#define isDraftsFolder(folder) ((folder) != NULL && (folder)->Type == FT_DRAFTS)
#define isCustomFolder(folder) ((folder) != NULL && (folder)->Type == FT_CUSTOM)
static int MA_NewMessageHook, MA_ReadMessageHook;
static struct Folder *current;
static struct Mail *entry;
static int edits, reads, warnings, last_entry;
static struct Folder *GetCurrentFolder(void) { return current; }
static void DoMethod(void *target, int method, ...) {
  va_list ap; const int *hook;
  (void)target; va_start(ap, method);
  if (method == MUIM_NList_GetEntry) {
    struct Mail **out;
    last_entry = va_arg(ap, int);
    out = va_arg(ap, struct Mail **);
    *out = entry;
  } else {
    assert(method == MUIM_CallHook);
    hook = va_arg(ap, const int *);
    if (hook == &MA_NewMessageHook) {
      assert(va_arg(ap, int) == NMM_EDIT && va_arg(ap, int) == 0);
      edits++;
    } else {
      assert(hook == &MA_ReadMessageHook);
      reads++;
    }
  }
  va_end(ap);
}
static void NewEditMailWindow(struct Mail *mail, int flags) {
  assert(mail == entry && flags == 0);
  edits++;
}
static void ER_NewError(int message) {
  assert(message == MSG_CO_IMAP_DRAFT_EDIT_UNAVAILABLE);
  warnings++;
}
static int mode_for(struct Folder *folder, struct ExtendedMail *email) {
  enum NewMailMode newMailMode;
'''
        main = r'''
  return newMailMode;
}
static void assign_draft_ref(struct WriteMailData *wmData, struct Mail *mail,
                             struct Mail *serverDraft) {
'''
        main += assignment + r'''
}
static void double_clicked(int index) {
  struct Message message = { index }, *msg = &message;
'''
        main += code + r'''
}
int main(void) {
  struct Folder local = { FT_DRAFTS, FT_DRAFTS, "", "" };
  struct Folder remote = { FT_CUSTOM, FT_DRAFTS, "Drafts", "account" };
  struct Folder normal = { FT_INCOMING, FT_INCOMING, "", "" };
  struct Folder custom = { FT_CUSTOM, FT_DRAFTS, "", "" };
  struct Mail mail = { &remote };
  struct WriteMailData wm = { NULL, NULL, NULL };
  struct ExtendedMail email = { FALSE };
  assign_draft_ref(&wm, &mail, &mail);
  assert(wm.draftMail == NULL && wm.refMail == &mail && wm.serverDraftMail == &mail);
  wm.refMail = NULL; mail.Folder = &local;
  assign_draft_ref(&wm, &mail, NULL);
  assert(wm.draftMail == &mail && wm.refMail == NULL && wm.serverDraftMail == NULL);
  mail.Folder = &remote;
  assert(mode_for(&remote, &email) == NMM_EDITASNEW);
  assert(mode_for(&local, &email) == NMM_EDIT);
  email.Redirect = TRUE;
  assert(mode_for(&local, &email) == NMM_REDIRECT);

  current = &local; double_clicked(0);
  assert(edits == 1);
  current = &normal; double_clicked(0);
  current = &custom; double_clicked(0);
  current = NULL; double_clicked(0);
  assert(reads == 3);
  current = &remote; entry = &mail; double_clicked(12);
  assert(edits == 2 && warnings == 0 && last_entry == 12);
  entry = NULL; double_clicked(12);
  assert(warnings == 1 && edits == 2);
  double_clicked(-1);
  assert(warnings == 1 && edits == 2);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "draft-double-click.c"
            executable = pathlib.Path(tmp) / "draft-double-click"
            path.write_text(harness + mode + main)
            subprocess.run(["cc", "-std=gnu89", "-Wall", "-Wextra", "-Werror",
                            "-Wdeclaration-after-statement",
                            str(path), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True)

    def test_draft_worker_reports_upload_failures(self):
        source = (ROOT / "src/Threads.c").read_text()
        helper = source[source.index("static BOOL ShouldWarnIMAPDraftUpload("):
                        source.index("struct IMAPIdleWorkerContext\n")]
        case = source[source.index("    case TA_UploadIMAPDraft:"):
                      source.index("    case TA_RetryIMAPSentUpload:")]
        harness = r'''
#include <assert.h>
#include <stdint.h>
#include <string.h>
typedef int BOOL;
typedef intptr_t IPTR;
#define TRUE 1
#define FALSE 0
#define SIZE_PATHFILE 128
#define SIZE_NAME 128
#define TA_UploadIMAPDraft 1
#define TT_UploadIMAPDraft_FolderID 2
#define TT_UploadIMAPDraft_Mailbox 3
#define TT_UploadIMAPDraft_SnapshotKey 4
#define TT_UploadIMAPDraft_AccountKey 5
#define TA_DiscardIMAPDraft 6
#define TT_DiscardIMAPDraft_FolderID 7
#define TT_DiscardIMAPDraft_TrashFolderID 8
#define TT_DiscardIMAPDraft_Mailbox 9
#define TT_DiscardIMAPDraft_TrashMailbox 10
#define TT_DiscardIMAPDraft_DraftKey 11
#define TT_DiscardIMAPDraft_AccountKey 12
#define MSG_CO_IMAP_DRAFT_UPLOAD_WARNING 1
#define W(...) ((void)0)
#define tr(x) (x)
#define ObtainSemaphoreShared(x) ((void)0)
#define ReleaseSemaphore(x) ((void)0)
enum IMAPAppendStatus {
  IMAP_APPEND_NOT_ATTEMPTED, IMAP_APPEND_REJECTED, IMAP_APPEND_UNKNOWN, IMAP_APPEND_CONFIRMED
};
enum IMAPUploadExecutionStatus {
  IMAP_UPLOAD_EXECUTION_ERROR, IMAP_UPLOAD_ALREADY_RECORDED, IMAP_UPLOAD_CONNECTION_ERROR,
  IMAP_UPLOAD_EXECUTION_FINISHED, IMAP_UPLOAD_FINAL_STATE_ERROR, IMAP_UPLOAD_FOLDER_BUSY,
  IMAP_UPLOAD_PREPARATION_ERROR, IMAP_UPLOAD_EXECUTION_CANCELLED
};
struct IMAPAppendResult { enum IMAPAppendStatus status; };
struct MailServerNode { int active; };
struct ThreadMessage { int actionTags; };
static struct MailServerNode server = { TRUE };
static enum IMAPUploadExecutionStatus execution_value;
static enum IMAPAppendStatus append_value;
static int cleaned, warnings, invalid, mismatch;
#define IterateList(list, type, var) for ((var) = &server; (var) != NULL; (var) = NULL)
#define isServerActive(msn) ((msn)->active)
static IPTR GetTagData(int tag, IPTR fallback, int tags) {
  (void)fallback; (void)tags;
  switch (tag) {
    case TT_UploadIMAPDraft_FolderID: return 1;
    case TT_UploadIMAPDraft_Mailbox: return invalid ? 0 : (IPTR)"Drafts";
    case TT_UploadIMAPDraft_SnapshotKey: return (IPTR)"snapshot";
    case TT_UploadIMAPDraft_AccountKey: return (IPTR)"account";
    case TT_DiscardIMAPDraft_FolderID: return 1;
    case TT_DiscardIMAPDraft_TrashFolderID: return 2;
    case TT_DiscardIMAPDraft_Mailbox: return (IPTR)"Drafts";
    case TT_DiscardIMAPDraft_TrashMailbox: return (IPTR)"Trash";
    case TT_DiscardIMAPDraft_DraftKey: return (IPTR)"abcdefghijkl.001,";
    case TT_DiscardIMAPDraft_AccountKey: return (IPTR)"account";
  }
  return 0;
}
static void BuildIMAPFolderNames(struct MailServerNode *msn, const char *mailbox,
                                 char *key, int keysize, char *name, int namesize) {
  (void)msn; (void)mailbox; (void)keysize; (void)name; (void)namesize;
  strcpy(key, mismatch ? "other" : "account");
}
static enum IMAPUploadExecutionStatus UploadIMAPDraftMail(
    struct MailServerNode *msn, const char *mailbox, int folderID, const char *snapshot,
    struct IMAPAppendResult *result, BOOL *cleanup) {
  assert(msn && mailbox && folderID && snapshot);
  result->status = append_value; *cleanup = cleaned;
  return execution_value;
}
static BOOL DiscardIMAPDraftMail(struct MailServerNode *msn, const char *mailbox,
                                 const char *trashMailbox, int folderID, int trashFolderID,
                                 const char *draftKey) {
  (void)mailbox; (void)trashMailbox; (void)folderID; (void)trashFolderID; (void)draftKey;
  return msn != NULL;
}
static void ER_NewError(int message) {
  assert(message == MSG_CO_IMAP_DRAFT_UPLOAD_WARNING);
  warnings++;
}
'''
        main = r'''
static int run(void) {
  struct ThreadMessage message = { 0 }, *msg = &message;
  int result = -1;
  switch (TA_UploadIMAPDraft) {
'''
        main += case + r'''
  }
  return result;
}
int main(void) {
  cleaned = TRUE; execution_value = IMAP_UPLOAD_EXECUTION_FINISHED;
  append_value = IMAP_APPEND_CONFIRMED;
  assert(run() && warnings == 0);
  execution_value = IMAP_UPLOAD_FINAL_STATE_ERROR;
  assert(!run() && warnings == 1);
  warnings = 0; execution_value = IMAP_UPLOAD_EXECUTION_FINISHED;
  append_value = IMAP_APPEND_NOT_ATTEMPTED;
  assert(!run() && warnings == 0);
  append_value = IMAP_APPEND_UNKNOWN;
  assert(!run() && warnings == 1);
  append_value = IMAP_APPEND_REJECTED;
  assert(!run() && warnings == 2);
  execution_value = IMAP_UPLOAD_EXECUTION_ERROR; append_value = IMAP_APPEND_NOT_ATTEMPTED;
  assert(!run() && warnings == 3);
  execution_value = IMAP_UPLOAD_CONNECTION_ERROR;
  assert(!run() && warnings == 4);
  execution_value = IMAP_UPLOAD_FOLDER_BUSY;
  assert(!run() && warnings == 4);
  execution_value = IMAP_UPLOAD_ALREADY_RECORDED;
  assert(!run() && warnings == 4);
  execution_value = IMAP_UPLOAD_EXECUTION_CANCELLED;
  assert(!run() && warnings == 4);
  cleaned = FALSE;
  assert(!run() && warnings == 5);
  cleaned = TRUE; mismatch = TRUE;
  assert(!run() && warnings == 6);
  mismatch = FALSE; invalid = TRUE;
  assert(!run() && warnings == 7);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "draft-worker-result.c"
            executable = pathlib.Path(tmp) / "draft-worker-result"
            path.write_text(harness + helper + main)
            subprocess.run(["cc", "-std=gnu89", "-Wall", "-Wextra", "-Werror",
                            "-Wdeclaration-after-statement",
                            str(path), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True)

    def test_draft_worker_start_failure_is_reported_without_window_callback(self):
        source = (ROOT / "src/mui/WriteWindow.c").read_text()
        start = source.index("  if(DoAction(NULL, TA_UploadIMAPDraft,")
        end = source.index("\n}", start)
        code = source[start:end]
        harness = r'''
#include <assert.h>
#include <stddef.h>
#define FALSE 0
#define TRUE 1
#define TA_UploadIMAPDraft 1
#define TT_UploadIMAPDraft_FolderID 2
#define TT_UploadIMAPDraft_Mailbox 3
#define TT_UploadIMAPDraft_SnapshotKey 4
#define TT_UploadIMAPDraft_AccountKey 5
#define TAG_DONE 0
#define W(...) ((void)0)
struct Folder { int ID; char *imapMailbox, *imapAccountKey; };
static int started;
static void *DoAction(void *target, int action, ...) {
  assert(target == NULL && action == TA_UploadIMAPDraft);
  return started ? &started : NULL;
}
static int start_upload(struct Folder *draftFolder, const char *snapshotKey) {
  (void)draftFolder; (void)snapshotKey;
'''
        main = r'''
}
int main(void) {
  struct Folder folder = {1, "Drafts", "account"};
  assert(!start_upload(&folder, "snapshot"));
  started = 1;
  assert(start_upload(&folder, "snapshot"));
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "draft-worker.c"
            executable = pathlib.Path(tmp) / "draft-worker"
            path.write_text(harness + code + main)
            subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                            str(path), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True)

    def test_draft_key_excludes_mail_status_suffix(self):
        source = (ROOT / "src/mui/WriteWindow.c").read_text()
        start = source.index("  strlcpy(draftKey, FilePart((char *)draftFile), sizeof(draftKey));")
        end = source.index("  if((unpackedPath = StartUnpack", start)
        code = source[start:end]
        harness = r'''
#include <assert.h>
#include <stddef.h>
#include <string.h>
#define FALSE 0
#define W(...) ((void)0)
static size_t strlcpy(char *dst, const char *src, size_t size) {
  size_t len = strlen(src), n = len < size - 1 ? len : size - 1;
  memcpy(dst, src, n); dst[n] = 0; return len;
}
static char *FilePart(char *path) {
  char *slash = strrchr(path, '/');
  return slash ? slash + 1 : path;
}
static int extract(const char *draftFile, char *result) {
  char draftKey[18];
'''
        main = r'''
  memcpy(result, draftKey, sizeof(draftKey));
  return 1;
}
int main(void) {
  char result[18];
  assert(extract("Drafts/abcdefghijkl.001,N", result));
  assert(!strcmp(result, "abcdefghijkl.001,"));
  assert(extract("Drafts/abcdefghijkl.001,RS", result));
  assert(!strcmp(result, "abcdefghijkl.001,"));
  assert(extract("Drafts/abcdefghijkl.001,", result));
  assert(!strcmp(result, "abcdefghijkl.001,"));
  assert(!extract("Drafts/short.001,N", result));
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "draft-key.c"
            executable = pathlib.Path(tmp) / "draft-key"
            path.write_text(harness + code + main)
            subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                            str(path), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True)

    def test_draft_upload_requires_unique_account_mailbox(self):
        source = (ROOT / "src/mui/WriteWindow.c").read_text()
        start = source.index("static struct Folder *FindIMAPDraftsFolder(")
        end = source.index("static BOOL QueueLocalDraftSnapshot(", start)
        harness = r'''
#include <assert.h>
#include <string.h>
typedef int BOOL;
#define FALSE 0
#define FT_CUSTOM 0
#define FT_DRAFTS 1
#define isGroupFolder(folder) ((folder)->group)
#define ForEachFolderNode(list, node) for((node) = (list); (node); (node) = (node)->next)
struct Folder { const char *imapMailbox, *imapAccountKey; int imapIconType, group, id; };
struct FolderNode { struct FolderNode *next; struct Folder *folder; };
struct UserIdentityNode { int draftFolderID; };
static struct { struct FolderNode *folders; } globals, *G = &globals;
static int locked;
static void LockFolderListShared(struct FolderNode *list) { (void)list; assert(!locked); locked = 1; }
static void UnlockFolderList(struct FolderNode *list) { (void)list; assert(locked); locked = 0; }
static struct Folder *FindFolderByID(struct FolderNode *list, int id) {
  for(; list; list = list->next) if(list->folder->id == id) return list->folder;
  return 0;
}
static int FO_SaveConfig(struct Folder *folder) { (void)folder; return 1; }
'''
        main = r'''
static int select_drafts(const char *accountKey) {
  struct UserIdentityNode identity = { 0 };
  struct Folder *folder = FindIMAPDraftsFolder(&identity, accountKey);
  return folder ? folder->id : 0;
}
int main(void) {
  struct Folder a = { "Drafts", "a", FT_DRAFTS, 0, 1 };
  struct Folder b = { "Drafts", "b", FT_DRAFTS, 0, 2 };
  struct Folder duplicate = { "Other", "a", FT_DRAFTS, 0, 3 };
  struct FolderNode dn = { NULL, &duplicate }, bn = { &dn, &b }, an = { &bn, &a };
  G->folders = &an;
  duplicate.group = 1;
  assert(select_drafts("a") == 1 && !locked);
  assert(select_drafts("b") == 2 && !locked);
  assert(select_drafts("missing") == 0 && !locked);
  duplicate.group = 0;
  assert(select_drafts("a") == 0 && !locked);
  duplicate.imapMailbox = "";
  assert(select_drafts("a") == 1 && !locked);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "draft-folder.c"
            executable = pathlib.Path(tmp) / "draft-folder"
            path.write_text(harness + source[start:end] + main)
            subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                            str(path), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True)

    def test_draft_upload_is_attempted_only_for_opted_in_imap_identity(self):
        source = (ROOT / "src/mui/WriteWindow.c").read_text()
        start = source.index("          if(mode == WRITE_DRAFT && IMAP_DRAFT_UPLOADS_ENABLED == TRUE &&")
        guard = source[start:source.index(";", source.index("ER_NewError", start)) + 1]
        catalog = (ROOT / "locale/YAM.pot").read_text()
        self.assertIn('msgctxt "MSG_CO_IMAP_DRAFT_UPLOAD_START_FAILED (2629//)"\n'
                      'msgid "The draft was saved locally, but\\nYAM could not start its IMAP upload."',
                      catalog)
        harness = r'''
#include <assert.h>
#include <stddef.h>
#define FALSE 0
#define TRUE 1
#define WRITE_DRAFT 1
#define MST_IMAP 2
#define MSG_CO_IMAP_DRAFT_UPLOAD_START_FAILED 7
#define tr(message) (message)
#define ER_NewError(message) (reported = (message))
struct Identity { int incomingType, uploadDraftMail; };
struct WriteData { struct Identity *identity; };
static int calls, queued;
static int QueueLocalDraftSnapshot(struct Identity *identity,
                                   void *folder, const char *file) {
  (void)identity; (void)folder; (void)file;
  calls++; return queued;
}
static int should_report(int mode, int enabled, struct WriteData *wmData) {
  void *outfolder = 0;
  const char *newMailFile = "draft";
  int reported = 0;
#define IMAP_DRAFT_UPLOADS_ENABLED enabled
'''
        main = r'''
  return reported;
}
int main(void) {
  struct Identity identity = { MST_IMAP, FALSE };
  struct WriteData data = { &identity };
  assert(!should_report(WRITE_DRAFT, TRUE, &data) && calls == 0);
  identity.uploadDraftMail = TRUE;
  identity.incomingType = 1;
  assert(!should_report(WRITE_DRAFT, TRUE, &data) && calls == 0);
  data.identity = 0;
  assert(!should_report(WRITE_DRAFT, TRUE, &data) && calls == 0);
  data.identity = &identity;
  identity.incomingType = MST_IMAP;
  assert(!should_report(WRITE_DRAFT, FALSE, &data) && calls == 0);
  assert(should_report(WRITE_DRAFT, TRUE, &data) == MSG_CO_IMAP_DRAFT_UPLOAD_START_FAILED && calls == 1);
  queued = TRUE;
  assert(!should_report(WRITE_DRAFT, TRUE, &data) && calls == 2);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "draft-guard.c"
            executable = pathlib.Path(tmp) / "draft-guard"
            path.write_text(harness + guard + main)
            subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                            str(path), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True)

    def test_draft_server_upload_is_persisted_and_enabled(self):
        identity = (ROOT / "src/UserIdentity.h").read_text()
        config = (ROOT / "src/Config.c").read_text()
        ui = (ROOT / "src/mui/IdentitiesConfigPage.c").read_text()
        write = (ROOT / "src/mui/WriteWindow.c").read_text()
        threads = (ROOT / "src/Threads.c").read_text()
        thread_header = (ROOT / "src/Threads.h").read_text()
        folder = (ROOT / "src/YAM_folderconfig.h").read_text()
        imap = (ROOT / "src/tcp/imap.h").read_text()

        self.assertIn("#define IMAP_DRAFT_UPLOADS_ENABLED TRUE", imap)
        self.assertNotIn("#define IMAP_DRAFT_UPLOADS_ENABLED", (ROOT / "src/tcp/imap.c").read_text())
        self.assertIn("BOOL uploadDraftMail;", identity)
        self.assertIn('stricmp(q, "UploadDraftMail")', config)
        self.assertIn('ID%02d.UploadDraftMail', config)
        self.assertIn("CH_IDENTITY_UPLOADDRAFTMAIL", ui)
        self.assertIn("uin->uploadDraftMail = GetMUICheck", ui)
        self.assertIn("uin == NULL || GetDisplayedIncomingType(uin) != MST_IMAP || IMAP_DRAFT_UPLOADS_ENABLED == FALSE", ui)
        self.assertIn("MSG_CO_IDENTITY_UPLOADDRAFT_PAUSED", ui)
        self.assertIn("IMAP_DRAFT_UPLOADS_ENABLED ? MSG_CO_IDENTITY_UPLOADDRAFTMAIL :", ui)
        pop_page = ui[ui.index("Child, GR_POP_SENT_FOLDERS = VGroup"):
                      ui.index("Child, CH_IDENTITY_UPLOADDRAFTMAIL = MakeCheck")]
        self.assertIn("CH_IDENTITY_SAVESENTMAIL = MakeCheck", pop_page)
        self.assertIn("PO_IDENTITY_POP_SENTFOLDER = FolderRequestPopupObject", pop_page)
        self.assertIn("MSG_CO_IMAP_DRAFT_UPLOAD_PAUSED", write)
        self.assertIn("static BOOL QueueLocalDraftSnapshot(", write)
        self.assertIn("IMAP_DRAFT_UPLOADS_ENABLED == TRUE &&", write)
        self.assertIn("StartUnpack(draftFile, unpacked, sourceFolder)", write)
        self.assertIn("QueueIMAPDraftSnapshot(draftFolder, server", write)
        self.assertIn("DoAction(NULL, TA_UploadIMAPDraft", write)
        self.assertIn("IMAP_DRAFT_UPLOADS_ENABLED == FALSE || identity == NULL", write)
        self.assertIn("DeleteSentLocalDraft(wmData->draftMail);", write)
        self.assertIn("IsIMAPMailUploadInProgress(data->wmData->draftMail)", write)
        self.assertIn("IsIMAPMailMoveInProgress(data->wmData->draftMail)", write)
        self.assertIn("ER_NewError(tr(MSG_WR_IMAP_DRAFT_DISCARD_FAILED))", write)
        self.assertIn("PrepareLocalDraftDiscard(data->wmData->draftMail, &target)", write)
        self.assertIn("QueueIMAPDraftDiscard(", write)
        self.assertIn("TA_DiscardIMAPDraft", threads)
        self.assertIn("DiscardIMAPDraftMail(msn,", threads)
        self.assertNotIn("MoveConfirmedIMAPDraftCopiesToTrash(", write)
        self.assertNotIn("MoveServerDraftToTrash(", write)
        self.assertIn("case TA_UploadIMAPDraft:", threads)
        self.assertIn("UploadIMAPDraftMail(msn,", threads)
        self.assertIn("TT_UploadIMAPDraft_SnapshotKey", thread_header)
        self.assertIn("#define isDraftsFolder(folder)      ((folder) != NULL && (folder)->Type == FT_DRAFTS)", folder)

    def test_imap_defaults_to_keep_sent_mail(self):
        source = (ROOT / "src/mui/WriteWindow.c").read_text()
        start = source.index("    set(data->CH_DELSENT, MUIA_Selected, msg->uin->incomingType")
        assignment = source[start:source.index("\n", start)]
        harness = r'''
#include <assert.h>
enum { MST_POP3, MST_IMAP };
#define FALSE 0
#define MUIA_Selected 0
struct UserIdentityNode { int incomingType, saveSentMail; };
struct Message { struct UserIdentityNode *uin; };
struct Data { int *CH_DELSENT; };
#define set(widget, attr, value) (*(widget) = (value))
static void update(struct Data *data, struct Message *msg) {
'''
        main = r'''
}
int main(void) {
  int del = -1;
  struct Data data = { &del };
  struct UserIdentityNode uin = { MST_POP3, 0 };
  struct Message msg = { &uin };
  update(&data, &msg); assert(del == 1);
  uin.saveSentMail = 1; update(&data, &msg); assert(del == 0);
  uin.incomingType = MST_IMAP; uin.saveSentMail = 0;
  update(&data, &msg); assert(del == 0);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "keep-sent.c"
            executable = pathlib.Path(tmp) / "keep-sent"
            path.write_text(harness + assignment + main)
            subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                            str(path), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True)

    def test_pop_folder_choice_changes_only_selected_identity(self):
        source = (ROOT / "src/mui/IdentitiesConfigPage.c").read_text()
        start = source.index("\nDECLARE(POP3SentFolderChanged)\n") + 1
        code = source[start:source.index("\n///", start)]
        harness = r'''
#include <assert.h>
#include <stdarg.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>
typedef struct Object { int id; const char *name; } Object;
struct UserIdentityNode { int sentFolderID; char sentFolderName[32]; };
struct Data { Object *LV_IDENTITY, *PO_IDENTITY_POP_SENTFOLDER; };
static struct Data *current;
static struct UserIdentityNode *selected;
#define GETDATA struct Data *data = current
#define DECLARE(name) static int name(void)
#define MUIV_NList_GetEntry_Active 0
#define MUIM_NList_GetEntry 1
#define MUIA_FolderRequestPopup_FolderID 2
#define MUIA_FolderRequestPopup_FolderName 3
static void DoMethod(Object *list, int method, ...) {
  va_list args;
  (void)list; (void)method;
  va_start(args, method);
  (void)va_arg(args, int);
  *va_arg(args, struct UserIdentityNode **) = selected;
  va_end(args);
}
static intptr_t xget(Object *popup, int attr) {
  return attr == MUIA_FolderRequestPopup_FolderID ? popup->id : (intptr_t)popup->name;
}
static void strlcpy(char *dest, const char *src, size_t size) {
  if(size) { strncpy(dest, src, size - 1); dest[size - 1] = '\0'; }
}
'''
        main = r'''
int main(void) {
  Object list = {0, ""}, popup = {12, "Sent"};
  struct Data data = {&list, &popup};
  struct UserIdentityNode first = {0, ""}, second = {7, "Other"};
  current = &data; selected = &first;
  POP3SentFolderChanged();
  assert(first.sentFolderID == 12 && !strcmp(first.sentFolderName, "Sent"));
  assert(second.sentFolderID == 7 && !strcmp(second.sentFolderName, "Other"));
  selected = &second; popup.id = 19; popup.name = "Archive";
  POP3SentFolderChanged();
  assert(first.sentFolderID == 12 && second.sentFolderID == 19);
  selected = NULL;
  POP3SentFolderChanged();
  assert(first.sentFolderID == 12 && second.sentFolderID == 19);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "pop-sent.c"
            executable = pathlib.Path(tmp) / "pop-sent"
            path.write_text(harness + code + main)
            subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                            str(path), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True)

    def test_sent_folder_auto_selection_preserves_manual_choices(self):
        source = (ROOT / "src/mui/IdentitiesConfigPage.c").read_text()
        start = source.index("static int FindAutomaticIMAPFolder(")
        helper = source[start:source.index("/* Overloaded Methods */", start)]
        start = source.index("      if(uin->incomingType == MST_IMAP && uin->uploadSentMail == FALSE")
        auto_select = source[start:source.index("\n      if(uin->incomingType == MST_IMAP)", start)]
        start = source.index("      if(uin->incomingType == MST_IMAP && uin->uploadDraftMail == FALSE")
        draft_select = source[start:source.index("      if(uin->incomingType == MST_IMAP && uin->uploadSentMail == FALSE", start)]
        harness = r'''
#include <assert.h>
#include <stdio.h>
#include <string.h>
typedef int BOOL;
#define TRUE 1
#define FALSE 0
#define SIZE_PATHFILE 128
#define SIZE_NAME 128
#define FT_SENT 1
#define FT_DRAFTS 2
#define MSG_CO_IMAP_DRAFTS_SELECT_FOLDER 3
#define MST_POP3 1
#define MST_IMAP 2
#define MUIA_FolderRequestPopup_FolderID 1
#define MUIF_NONE 0
#define MSG_OkayReq 1
#define MSG_CO_IMAP_SENT_SELECT_FOLDER 2
#define tr(message) (message)
#define _app(obj) (obj)
#define _win(obj) (obj)
#define D(...) ((void)0)
#define W(...) ((void)0)
struct MailServerNode { struct MailServerNode *next; int active, id; };
struct Folder { int ID, group, imapIconType; char imapAccountKey[64], imapMailbox[64], Name[32]; };
struct FolderNode { struct FolderNode *next; struct Folder *folder; };
struct Config { struct MailServerNode *imapServerList; };
struct Widget { int value; };
struct Data { struct Widget *CH_IDENTITY_UPLOADSENTMAIL, *PO_IDENTITY_ALTSENTFOLDER,
                            *CH_IDENTITY_UPLOADDRAFTMAIL, *PO_IDENTITY_DRAFTFOLDER; };
struct UserIdentityNode { int uploadSentMail, incomingType, uploadDraftMail, incomingServerID, draftFolderID; char description[32]; };
static struct MailServerNode *FindIncomingServer(struct MailServerNode **list, int id) {
  struct MailServerNode *node;
  for(node = *list; node; node = node->next)
    if(node->id == id) return node;
  return NULL;
}
static struct Config config, *CE = &config;
static struct { struct FolderNode *folders; } global, *G = &global;
#define IterateList(list, type, node) for ((node) = *(list); (node); (node) = (node)->next)
#define ForEachFolderNode(list, node) for ((node) = (list); (node); (node) = (node)->next)
#define isServerActive(server) ((server)->active)
#define isGroupFolder(folder) ((folder)->group)
#define LockFolderListShared(list) ((void)0)
#define UnlockFolderList(list) ((void)0)
#define GetMUICheck(widget) ((widget)->value)
#define xget(widget, attr) ((void)(attr), (widget)->value)
#define nnset(widget, attr, val) ((void)(attr), (widget)->value = (val))
static int warnings;
static void MUI_Request(void *app, void *win, int flags, void *title, int buttons, int message) {
  (void)app; (void)win; (void)flags; (void)title; (void)buttons;
  assert(message == MSG_CO_IMAP_SENT_SELECT_FOLDER || message == MSG_CO_IMAP_DRAFTS_SELECT_FOLDER);
  warnings++;
}
static void BuildIMAPFolderNames(const struct MailServerNode *server, const char *mailbox,
                                 char *key, size_t keySize, char *name, size_t nameSize) {
  (void)mailbox; (void)name; (void)nameSize;
  snprintf(key, keySize, "account-%d", server->id);
}
static struct Folder *FindFolderByID(struct FolderNode *list, int id) {
  static struct Folder manual = {42, 0, FT_SENT, "account-1", "Manual", ""};
  struct FolderNode *node;
  if(id == 42) return &manual;
  for(node = list; node; node = node->next)
    if(node->folder->ID == id) return node->folder;
  return NULL;
}
'''
        main = r'''
static void toggle(struct Data *data, struct UserIdentityNode *uin) {
  void *obj = NULL;
'''
        main += auto_select + r'''
}
static void toggle_drafts(struct Data *data, struct UserIdentityNode *uin) {
  void *obj = NULL;
'''
        main += draft_select + r'''
}
int main(void) {
  struct MailServerNode second = { NULL, 0, 2 }, first = { &second, 1, 1 };
  struct Folder sent = { 7, 0, FT_SENT, "account-1", "Sent Items", "" };
  struct Folder other = { 8, 0, FT_SENT, "account-2", "Sent", "" };
  struct FolderNode otherNode = { NULL, &other }, sentNode = { &otherNode, &sent };
  struct Widget upload = { 1 }, popup = { 0 };
  struct Data data = { &upload, &popup, &upload, &popup };
  struct UserIdentityNode identity = { 0, MST_IMAP, 0, 1, 0, "" };
  CE->imapServerList = &first;
  G->folders = &sentNode;
  toggle(&data, &identity);
  assert(popup.value == 7);
  popup.value = 42;
  toggle(&data, &identity);
  assert(popup.value == 42);
  identity.uploadSentMail = 1;
  toggle(&data, &identity);
  assert(popup.value == 42);
  identity.uploadSentMail = 0; upload.value = 0;
  toggle(&data, &identity);
  assert(popup.value == 42);
  upload.value = 1; popup.value = 0; second.active = 1;
  toggle(&data, &identity);
  assert(popup.value == 7 && warnings == 0);
  popup.value = 0; identity.incomingServerID = 2;
  toggle(&data, &identity);
  assert(popup.value == 8 && warnings == 0);
  popup.value = 0; identity.incomingServerID = 99;
  toggle(&data, &identity);
  assert(popup.value == 0 && warnings == 1);
  identity.incomingServerID = 1;
  second.active = 0; strcpy(other.imapAccountKey, "account-1");
  toggle(&data, &identity);
  assert(popup.value == 0 && warnings == 2);
  strcpy(other.imapAccountKey, "account-2"); sent.imapMailbox[0] = '\0';
  toggle(&data, &identity);
  assert(popup.value == 0 && warnings == 3);
  strcpy(sent.imapMailbox, "Sent Items");
  toggle(&data, &identity);
  assert(popup.value == 7);
  popup.value = 99;
  toggle(&data, &identity);
  assert(popup.value == 7);
  popup.value = 0; identity.incomingType = MST_POP3;
  toggle(&data, &identity);
  assert(popup.value == 0 && warnings == 3);

  /* Drafts: detected on the identity's own server, never over a manual choice. */
  other.imapIconType = FT_DRAFTS; identity.incomingType = MST_IMAP;
  identity.incomingServerID = 2; upload.value = 1;
  toggle_drafts(&data, &identity);
  assert(popup.value == 8 && identity.draftFolderID == 8);
  popup.value = 42;
  toggle_drafts(&data, &identity);
  assert(popup.value == 42 && identity.draftFolderID == 42);
  popup.value = 0; identity.draftFolderID = 0; identity.incomingServerID = 1;
  toggle_drafts(&data, &identity);
  assert(popup.value == 0 && identity.draftFolderID == 0 && warnings == 4);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "test.c"
            executable = pathlib.Path(tmp) / "test"
            path.write_text(harness + helper + main)
            subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                            str(path), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True)

    def test_upload_opt_in_is_exposed_and_used_only_for_saved_sent_mail(self):
        config_page = (ROOT / "src/mui/IdentitiesConfigPage.c").read_text()
        smtp = (ROOT / "src/tcp/smtp.c").read_text()
        self.assertIn("CH_IDENTITY_UPLOADSENTMAIL = MakeCheck", config_page)
        self.assertIn("nnset(data->CH_IDENTITY_UPLOADSENTMAIL,MUIA_Selected,                    uin->uploadSentMail)", config_page)
        self.assertIn("uin->uploadSentMail = GetMUICheck(data->CH_IDENTITY_UPLOADSENTMAIL)", config_page)
        self.assertIn("uin == NULL,\n    data->CH_IDENTITY_UPLOADSENTMAIL,\n    data->PO_IDENTITY_ALTSENTFOLDER", config_page)
        self.assertNotIn("CH_IDENTITY_ALTSENTFOLDER", config_page)
        self.assertIn("uin->sentFolderID = xget(data->PO_IDENTITY_ALTSENTFOLDER, MUIA_FolderRequestPopup_FolderID)", config_page)
        section = config_page[config_page.index("Child, CH_IDENTITY_UPLOADSENTMAIL = MakeCheck"):
                              config_page.index("Child, CH_IDENTITY_QUOTEMAILS = MakeCheck")]
        self.assertIn("Child, PO_IDENTITY_ALTSENTFOLDER = FolderRequestPopupObject", section)
        self.assertIn("Child, Label2(tr(MSG_CO_SMTP_SENTFOLDER))", section)
        self.assertNotIn("MakeCheck(tr(MSG_CO_IDENTITY_ALTSENTFOLDER))", section)
        self.assertIn("int incomingType = GetDisplayedIncomingType(uin);", config_page)
        self.assertIn("set(data->GR_POP_SENT_FOLDERS, MUIA_ShowMe, incomingType != MST_IMAP)", config_page)
        self.assertIn("set(data->GR_IMAP_SENT_FOLDERS, MUIA_ShowMe, incomingType == MST_IMAP)", config_page)
        self.assertIn("struct Folder *sentFolder = FO_GetFolderByType(FT_SENT, NULL)", config_page)
        self.assertIn("popSentFolderID = sentFolder->ID", config_page)
        self.assertIn("uin->sentFolderID = xget(data->PO_IDENTITY_POP_SENTFOLDER, MUIA_FolderRequestPopup_FolderID)", config_page)
        self.assertNotIn("PO_SMTP_SENTFOLDER", (ROOT / "src/mui/EmailServersConfigPage.c").read_text())
        pop_section = config_page[config_page.index("Child, GR_POP_SENT_FOLDERS = VGroup"):
                                  config_page.index("Child, CH_IDENTITY_QUOTEMAILS = MakeCheck")]
        self.assertNotIn("HBarT(tr(MSG_CO_SMTP_FOLDERS))", pop_section)
        swedish = (ROOT / "locale/swedish.po").read_text()
        self.assertIn("Spara en kopia, som standard sparas den i mappen 'Skickat'", swedish)
        self.assertIn("Spara en kopia på servern, YAM väljer automatiskt vilken mapp.", swedish)
        write_window = (ROOT / "src/mui/WriteWindow.c").read_text()
        self.assertIn("msg->uin->incomingType != MST_IMAP && msg->uin->saveSentMail == FALSE", write_window)

        upload = smtp[smtp.index("static void UploadSentMailToIMAP("):
                      smtp.index("enum SMTPCommand", smtp.index("static void UploadSentMailToIMAP("))]
        self.assertIn("tc->uin->uploadSentMail == FALSE", upload)
        self.assertIn("mail->Folder != tc->sentFolder", upload)
        self.assertIn("tc->sentFolder->imapMailbox[0] == '\\0'", upload)
        sent_case = smtp[smtp.index("// 1 means we filter", smtp.index("BOOL SendMails(")):
                         smtp.index("// 2 means we filter", smtp.index("BOOL SendMails("))]
        self.assertIn("setFlag(tn->tflags, TRF_IMAP_SENT_UPLOAD)", sent_case)
        self.assertNotIn("UploadSentMailToIMAP(", sent_case)

    def test_sent_upload_waits_until_smtp_disconnect_and_only_uploads_successes(self):
        source = (ROOT / "src/tcp/smtp.c").read_text()
        start = source.index("static void UploadQueuedSentMailsToIMAP(")
        end = source.index("static void CleanupQueuedIMAPDraftsAfterSend(", start)
        code = source[start:end]
        sending = source[source.index("BOOL SendMails("):]
        self.assertLess(sending.index("DisconnectFromHost(tc->conn);"),
                        sending.index("UploadQueuedSentMailsToIMAP(tc, transferList);"))
        self.assertLess(sending.index("UploadQueuedSentMailsToIMAP(tc, transferList);"),
                        sending.index("DeleteMailTransferList(transferList);"))
        sent = sending[sending.index("case 1:"):sending.index("// 2 means we filter")]
        self.assertIn("setFlag(tn->tflags, TRF_IMAP_SENT_UPLOAD)", sent)
        self.assertEqual(sending.count("setFlag(tn->tflags, TRF_IMAP_SENT_UPLOAD)"), 1)
        harness = r'''
#include <assert.h>
typedef int BOOL;
#define FALSE 0
#define TRUE 1
#define TRF_IMAP_SENT_UPLOAD (1 << 6)
#define isFlagSet(flags, flag) (((flags) & (flag)) != 0)
#define ForEachMailTransferNode(list, node) \
  for ((node) = (list)->head; (node) != 0; (node) = (node)->next)
struct Mail { int id; };
struct MailTransferNode { struct MailTransferNode *next; struct Mail *mail; int tflags; };
struct MailTransferList { struct MailTransferNode *head; };
struct Identity { BOOL uploadSentMail; };
struct TransferContext { struct Identity *uin; };
static int smtp_connected, uploaded, ids[3];
static void UploadSentMailToIMAP(struct TransferContext *tc, struct Mail *mail) {
  (void)tc;
  assert(!smtp_connected);
  ids[uploaded++] = mail->id;
}
'''
        main = r'''
int main(void) {
  struct Identity identity = { TRUE };
  struct TransferContext context = { &identity };
  struct Mail mails[] = { {1}, {2}, {3} };
  struct MailTransferNode third = { 0, &mails[2], TRF_IMAP_SENT_UPLOAD };
  struct MailTransferNode second = { &third, &mails[1], 0 };
  struct MailTransferNode first = { &second, &mails[0], TRF_IMAP_SENT_UPLOAD };
  struct MailTransferList list = { &first };
  UploadQueuedSentMailsToIMAP(&context, &list);
  assert(uploaded == 2 && ids[0] == 1 && ids[1] == 3);
  identity.uploadSentMail = FALSE;
  UploadQueuedSentMailsToIMAP(&context, &list);
  assert(uploaded == 2);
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

    def test_cleanup_clears_flag_only_after_success(self):
        source = (ROOT / "src/tcp/smtp.c").read_text()
        start = source.index("static void CleanupQueuedIMAPDraftsAfterSend(")
        code = source[start:source.index("static void CaptureIMAPDraftCleanupInfo(", start)]
        harness = r'''
#include <assert.h>
#include <string.h>
typedef int BOOL;
#define TRUE 1
#define FALSE 0
#define TRF_IMAP_DRAFT_CLEANUP 1
#define isFlagSet(flags, flag) (((flags) & (flag)) != 0)
#define clearFlag(flags, flag) ((flags) &= ~(flag))
#define ForEachMailTransferNode(list, node) \
  for ((node) = (list)->head; (node) != 0; (node) = (node)->next)
#define W(...) ((void)0)
struct MailServerNode { int unused; };
struct MailTransferNode {
  struct MailTransferNode *next;
  unsigned int tflags;
  char draftAccountKey[16], draftMailbox[16], draftFile[18], draftSnapshot[18];
  char serverDraftAccountKey[16], serverDraftMailbox[16], serverDraftFile[18];
};
struct MailTransferList { struct MailTransferNode *head; };
static struct MailServerNode server;
#define MUIM_YAMApplication_RemoveSentServerDraft 1
#define MSG_WR_DRAFT_CLEANUP_PAUSED 2
#define tr(x) (x)
static struct { void *App; } global, *G = &global;
static int remove_result = TRUE, removals, warnings;
static int PushMethodOnStackWait(void *app, int count, int method, const char *account,
                                 const char *mailbox, const char *file) {
  (void)app; (void)count; (void)method;
  assert(!strcmp(account, "account") && !strcmp(mailbox, "Drafts") && !strcmp(file, "server"));
  removals++;
  return remove_result;
}
static void ER_NewError(int message) { assert(message == MSG_WR_DRAFT_CLEANUP_PAUSED); warnings++; }
static int cleanup_result = TRUE, cleanup_calls;
static struct MailServerNode *FindIMAPServerForAccountKey(const char *key) {
  return !strcmp(key, "account") ? &server : 0;
}
static BOOL CleanupSentIMAPDraft(struct MailServerNode *matched, const char *mailbox,
                                 const char *draft, const char *snapshot) {
  assert(matched == &server && !strcmp(mailbox, "Drafts"));
  assert(!strcmp(draft, "abcdefghijkl.001,") &&
         !strcmp(snapshot, "mnopqrstuvwx.002,"));
  cleanup_calls++;
  return cleanup_result;
}
'''
        main = r'''
int main(void) {
  struct MailTransferNode node = {0, TRF_IMAP_DRAFT_CLEANUP,
    "account", "Drafts", "abcdefghijkl.001,", "mnopqrstuvwx.002,", "", "", ""};
  struct MailTransferList list = {&node};
  CleanupQueuedIMAPDraftsAfterSend(&list);
  assert(cleanup_calls == 1 && node.tflags == 0);
  node.tflags = TRF_IMAP_DRAFT_CLEANUP;
  cleanup_result = FALSE;
  CleanupQueuedIMAPDraftsAfterSend(&list);
  assert(cleanup_calls == 2 && node.tflags == TRF_IMAP_DRAFT_CLEANUP);
  node.draftSnapshot[0] = '\0';
  CleanupQueuedIMAPDraftsAfterSend(&list);
  assert(cleanup_calls == 2 && node.tflags == TRF_IMAP_DRAFT_CLEANUP);
  assert(removals == 0 && warnings == 0);
  node.tflags = 0;
  strcpy(node.serverDraftAccountKey, "account");
  strcpy(node.serverDraftMailbox, "Drafts");
  strcpy(node.serverDraftFile, "server");
  CleanupQueuedIMAPDraftsAfterSend(&list);
  assert(removals == 1 && warnings == 0);
  remove_result = FALSE;
  CleanupQueuedIMAPDraftsAfterSend(&list);
  assert(removals == 2 && warnings == 1);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "cleanup.c"
            executable = pathlib.Path(tmp) / "cleanup"
            path.write_text(harness + code + main)
            subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                            str(path), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True)

    def test_preference_round_trip_and_default(self):
        config = (ROOT / "src/Config.c").read_text()
        identity = (ROOT / "src/UserIdentity.c").read_text()
        load_start = config.index('else if(stricmp(q, "UploadSentMail")')
        load = config[load_start:config.index("\n", load_start)].replace("else if", "if", 1)
        save_start = config.index('      fprintf(fh, "ID%02d.UploadSentMail')
        save = config[save_start:config.index("\n", save_start)]
        create = identity[identity.index("struct UserIdentityNode *CreateNewUserIdentity("):
                          identity.index("///\n/// DeleteUserIdentity")]
        self.assertIn("memset(uin, 0, sizeof(*uin))", create)
        self.assertNotIn("uin->uploadSentMail = TRUE", create)
        self.assertIn("uin1->uploadSentMail != uin2->uploadSentMail", identity)
        harness = r'''
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include <strings.h>
#define stricmp strcasecmp
struct UserIdentityNode { int uploadSentMail; };
static int Txt2Bool(const char *text) { return !strcmp(text, "Y"); }
static const char *Bool2Txt(int flag) { return flag ? "Y" : "N"; }
static void save_setting(FILE *fh, struct UserIdentityNode *uin) {
  int i = 1;
'''
        middle = r'''
}
static void load_setting(struct UserIdentityNode *uin, const char *q, const char *value) {
'''
        main = r'''
}
int main(void) {
  struct UserIdentityNode original = {1}, restored = {0};
  char line[128], key[64], value[16];
  FILE *fh = tmpfile(); assert(fh);
  save_setting(fh, &original); rewind(fh);
  assert(fgets(line, sizeof(line), fh));
  assert(sscanf(line, "%63s = %15s", key, value) == 2);
  assert(!strcmp(key, "ID01.UploadSentMail"));
  load_setting(&restored, key + 5, value);
  assert(restored.uploadSentMail);
  load_setting(&restored, "UploadSentMail", "N");
  assert(!restored.uploadSentMail);
  fclose(fh);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "test.c"
            executable = pathlib.Path(tmp) / "test"
            path.write_text(harness + save + middle + load + main)
            subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                            str(path), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True)


if __name__ == "__main__":
    unittest.main()
