"""Verify that outgoing mail records only a checked IMAP draft revision."""

import pathlib
import subprocess
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


def run_c(code):
    with tempfile.TemporaryDirectory() as tmp:
        path = pathlib.Path(tmp) / "test.c"
        executable = pathlib.Path(tmp) / "test"
        path.write_text(code)
        subprocess.run(["cc", "-std=gnu89", "-Wall", "-Wextra", "-Werror",
                        "-Wdeclaration-after-statement", str(path), "-o", str(executable)],
                       check=True)
        subprocess.run([str(executable)], check=True)


class IMAPSendDraftReferenceTest(unittest.TestCase):
    def test_reference_requires_unique_drafts_folder_for_identity(self):
        source = (ROOT / "src/mui/WriteWindow.c").read_text()
        start = source.index("static struct Folder *FindIMAPDraftsFolder(")
        code = source[start:source.index("static BOOL QueueLocalDraftSnapshot(", start)]
        start = source.index("struct SendDraftReference\n")
        code += source[start:source.index("/// DECLARE(ComposeMail)", start)]
        harness = r'''
#include <assert.h>
#include <string.h>
typedef int BOOL;
#define TRUE 1
#define FALSE 0
#define SIZE_PATHFILE 128
#define SIZE_NAME 128
#define MST_IMAP 1
#define FT_DRAFTS 2
#define FT_CUSTOM 0
struct Mail { int unused; };
struct Folder { int imapIconType; char imapMailbox[32], imapAccountKey[32]; int ID; };
struct FolderNode { struct FolderNode *next; struct Folder *folder; };
struct MailServerNode { int active; };
struct UserIdentityNode { int incomingType, uploadDraftMail, incomingServerID, draftFolderID; };
static struct MailServerNode server = {1};
static struct FolderNode *head;
static int save_ok = 1;
static int FO_SaveConfig(struct Folder *folder) { (void)folder; return save_ok; }
static struct { int imapServerList; } config, *C = &config;
static struct { int folders; } global, *G = &global;
static int snapshot_ok = 1;
#define LockFolderListShared(x) ((void)(x))
#define UnlockFolderList(x) ((void)(x))
#define ForEachFolderNode(list, node) for ((node) = head; (node); (node) = (node)->next)
#define isGroupFolder(folder) FALSE
#define isServerActive(server) ((server)->active)
#define strlcpy test_strlcpy
static size_t strlcpy(char *out, const char *in, size_t size) {
  size_t len = strlen(in), n = len < size - 1 ? len : size - 1;
  memcpy(out, in, n); out[n] = 0; return len;
}
static struct MailServerNode *FindMailServer(int *list, int id) {
  (void)list; return id == 7 ? &server : NULL;
}
static void BuildIMAPFolderNames(struct MailServerNode *node, const char *mailbox,
                                char *account, size_t size, char *name, size_t nameSize) {
  (void)node; (void)mailbox; (void)name; (void)nameSize;
  strlcpy(account, "account", size);
}
static struct Folder *FindFolderByID(int list, int id) {
  struct FolderNode *node;
  (void)list;
  for (node = head; node; node = node->next)
    if (node->folder->ID == id) return node->folder;
  return NULL;
}
static const struct Folder *referenced;
static int FindIMAPDraftSnapshotReference(const struct Folder *folder,
    const struct MailServerNode *node, const struct Mail *draft, char key[18]) {
  assert(folder && node == &server && draft);
  referenced = folder;
  if (!snapshot_ok) return FALSE;
  strlcpy(key, "abcdefghijkl.001,", 18); return TRUE;
}
'''
        main = r'''
int main(void) {
  struct Folder drafts = { FT_DRAFTS, "Drafts", "account", 1 };
  struct Folder duplicate = { FT_DRAFTS, "Other", "account", 2 };
  struct FolderNode second = { NULL, &duplicate }, first = { NULL, &drafts };
  struct UserIdentityNode identity = { MST_IMAP, TRUE, 7, 0 };
  struct SendDraftReference reference;
  struct Mail mail = {0};
  head = &first;
  assert(CaptureSendDraftReference(&identity, &mail, &reference));
  assert(!strcmp(reference.account, "account") && !strcmp(reference.mailbox, "Drafts"));
  assert(!strcmp(reference.snapshot, "abcdefghijkl.001,"));
  first.next = &second;
  assert(!CaptureSendDraftReference(&identity, &mail, &reference));
  /* The chosen folder resolves ambiguity and may lack a detected role. */
  duplicate.ID = 5; duplicate.imapIconType = FT_CUSTOM; identity.draftFolderID = 5;
  save_ok = FALSE;
  assert(!CaptureSendDraftReference(&identity, &mail, &reference));
  assert(duplicate.imapIconType == FT_CUSTOM);
  save_ok = TRUE;
  assert(CaptureSendDraftReference(&identity, &mail, &reference));
  assert(referenced == &duplicate && duplicate.imapIconType == FT_DRAFTS);
  duplicate.imapIconType = 9; /* another standard role is never taken over */
  assert(!CaptureSendDraftReference(&identity, &mail, &reference));
  assert(duplicate.imapIconType == 9);
  strcpy(duplicate.imapAccountKey, "other"); /* stale choice: use detection */
  assert(CaptureSendDraftReference(&identity, &mail, &reference));
  assert(referenced == &drafts);
  identity.draftFolderID = 0;
  first.next = NULL; snapshot_ok = FALSE;
  assert(!CaptureSendDraftReference(&identity, &mail, &reference));
  snapshot_ok = TRUE; identity.incomingServerID = 0;
  assert(!CaptureSendDraftReference(&identity, &mail, &reference));
  identity.incomingServerID = 7; server.active = FALSE;
  assert(!CaptureSendDraftReference(&identity, &mail, &reference));
  return 0;
}
'''
        run_c(harness + code + main)

    def test_reference_requires_current_unique_confirmed_snapshot(self):
        source = (ROOT / "src/tcp/imap.c").read_text()
        start = source.index("BOOL FindIMAPDraftSnapshotReference(")
        code = source[start:source.index("// Return the unchanged local draft", start)]
        harness = r'''
#include <assert.h>
#include <stddef.h>
#include <string.h>
typedef int BOOL;
#define TRUE 1
#define FALSE 0
#define FT_DRAFTS 1
#define IMAP_UPLOAD_CONFIRMED 2
#define IMAP_UPLOAD_PENDING 0
#define IMAP_DRAFT_DISCARD_CANDIDATE 1
#define IMAP_DRAFT_DISCARD_BLOCKED 2
struct Folder { int Type, imapIconType, imapEditing; char imapMailbox[32]; };
struct MailServerNode { int unused; };
struct Mail { struct Folder *Folder; char MailFile[32]; };
struct IMAPUploadRecord { int phase; char filenameKey[18]; };
struct IMAPUploadQueue { int unused; };
static struct IMAPUploadRecord record = { IMAP_UPLOAD_CONFIRMED, "abcdefghijkl.001," };
static int main_thread = TRUE, busy, exists_calls, disappear, load_ok = TRUE;
static int inspection = IMAP_DRAFT_DISCARD_CANDIDATE, content_matches = TRUE, freed;
#define isDraftsFolder(folder) ((folder) && (folder)->Type == FT_DRAFTS)
static int IsMainThread(void) { return main_thread; }
static int IsIMAPFolderSyncing(const struct Folder *folder) { (void)folder; return busy; }
static int MailExists(const struct Mail *mail, const struct Folder *folder) {
  (void)mail; (void)folder; exists_calls++;
  return !disappear || exists_calls == 1;
}
static int LoadIMAPDraftUploadQueue(const struct Folder *folder, const struct MailServerNode *server,
                                    const char *mailbox, struct IMAPUploadQueue *queue) {
  (void)folder; (void)server; (void)mailbox; (void)queue; return load_ok;
}
#define strlcpy test_strlcpy
static size_t strlcpy(char *out, const char *in, size_t size) {
  size_t len = strlen(in), n = len < size - 1 ? len : size - 1;
  memcpy(out, in, n); out[n] = 0; return len;
}
static int InspectIMAPDraftDiscard(const struct IMAPUploadQueue *queue, const char *draftKey,
    const struct IMAPUploadRecord **candidate, const struct IMAPUploadRecord **latest) {
  (void)queue; assert(!strcmp(draftKey, "mnopqrstuvwx.002,"));
  *candidate = *latest = &record; return inspection;
}
static int IMAPLocalDraftMatchesSnapshot(const struct Folder *folder, const struct MailServerNode *server,
    const struct IMAPUploadQueue *queue, const struct IMAPUploadRecord *latest) {
  (void)folder; (void)server; (void)queue; assert(latest == &record); return content_matches;
}
static void FreeIMAPUploadQueue(struct IMAPUploadQueue *queue) { (void)queue; freed++; }
'''
        main = r'''
int main(void) {
  struct Folder remote = { 0, FT_DRAFTS, 0, "Drafts" }, local = { FT_DRAFTS, 0, 0, "" };
  struct MailServerNode server = { 0 };
  struct Mail mail = { &local, "mnopqrstuvwx.002,N" };
  char key[18];
  assert(FindIMAPDraftSnapshotReference(&remote, &server, &mail, key));
  assert(!strcmp(key, record.filenameKey) && freed == 1);
  busy = 1; assert(!FindIMAPDraftSnapshotReference(&remote, &server, &mail, key) && !key[0]); busy = 0;
  main_thread = 0; assert(!FindIMAPDraftSnapshotReference(&remote, &server, &mail, key)); main_thread = 1;
  load_ok = 0; assert(!FindIMAPDraftSnapshotReference(&remote, &server, &mail, key)); load_ok = 1;
  inspection = IMAP_DRAFT_DISCARD_BLOCKED;
  assert(!FindIMAPDraftSnapshotReference(&remote, &server, &mail, key));
  inspection = IMAP_DRAFT_DISCARD_CANDIDATE;
  record.phase = IMAP_UPLOAD_PENDING;
  assert(!FindIMAPDraftSnapshotReference(&remote, &server, &mail, key));
  record.phase = IMAP_UPLOAD_CONFIRMED; content_matches = 0;
  assert(!FindIMAPDraftSnapshotReference(&remote, &server, &mail, key)); content_matches = 1;
  exists_calls = 0; disappear = 1;
  assert(!FindIMAPDraftSnapshotReference(&remote, &server, &mail, key));
  assert(!key[0] && freed == 5);
  return 0;
}
'''
        run_c(harness + code + main)

    def test_reference_is_written_only_with_complete_identity(self):
        source = (ROOT / "src/YAM_WR.c").read_text()
        start = source.index("      memcpy(&tcomp, comp, sizeof(tcomp))")
        nested = source[start:source.index("      if(WriteOutMessage(&tcomp)", start)]
        for field in ("DraftSnapshot", "DraftAccount", "DraftMailbox"):
            self.assertIn(f"tcomp.{field} = NULL;", nested)
        start = source.index("  if(comp->DraftMail != NULL)", source.index("BOOL WriteOutMessage("))
        code = source[start:source.index("  // put the From:", start)]
        harness = r'''
#include <assert.h>
#include <stddef.h>
#include <string.h>
typedef int BOOL;
struct Folder { char imapMailbox[32], imapAccountKey[32]; };
struct Mail { char MailFile[32]; struct Folder *Folder; };
struct Compose {
  struct Mail *DraftMail, *ServerDraftMail;
  const char *DraftSnapshot, *DraftAccount, *DraftMailbox;
  int codeset;
};
static int file_count, account_count, mailbox_count, snapshot_count, server_count;
static const char *snapshot_value;
#define strlcpy test_strlcpy
static size_t strlcpy(char *out, const char *in, size_t size) {
  size_t len = strlen(in), n = len < size - 1 ? len : size - 1;
  memcpy(out, in, n); out[n] = 0; return len;
}
static void EmitHeader(int fh, const char *name, const char *value, int codeset) {
  (void)fh; (void)codeset;
  if (!strcmp(name, "X-YAM-Draft-File")) file_count++;
  else if (!strcmp(name, "X-YAM-Draft-Account")) account_count++;
  else if (!strcmp(name, "X-YAM-Draft-Mailbox")) mailbox_count++;
  else if (!strcmp(name, "X-YAM-Draft-Snapshot")) { snapshot_count++; snapshot_value = value; }
  else if (!strncmp(name, "X-YAM-Server-Draft-", 19)) server_count++;
  else assert(0);
}
static void write_headers(struct Compose *comp) {
  int fh = 0;
'''
        main = r'''
}
int main(void) {
  struct Folder local = { "", "" };
  struct Mail draft = { "mnopqrstuvwx.002,N", &local };
  struct Compose comp = { &draft, NULL, "abcdefghijkl.001,", "account", "Drafts", 0 };
  write_headers(&comp);
  assert(file_count == 1 && account_count == 1 && mailbox_count == 1 && snapshot_count == 1);
  assert(!strcmp(snapshot_value, "abcdefghijkl.001,"));
  snapshot_count = account_count = mailbox_count = 0;
  comp.DraftMailbox = NULL;
  write_headers(&comp);
  assert(!snapshot_count && !account_count && !mailbox_count && !server_count);
  {
    struct Folder remote = { "Drafts", "account" };
    struct Mail server_draft = { "abcdefghijkl.003,N", &remote };
    comp.DraftMail = NULL;
    comp.ServerDraftMail = &server_draft;
    write_headers(&comp);
    assert(server_count == 3);
  }
  return 0;
}
'''
        run_c(harness + code + main)

    def test_reference_is_read_and_copied_after_sending(self):
        source = (ROOT / "src/YAM_MAf.c").read_text(encoding="latin1")
        start = source.index('      else if(stricmp(field, "x-yam-draft-snapshot")')
        parser = source[start:source.index("      else if(deep == TRUE)", start)]
        parser = parser.replace("else if", "if", 1)
        smtp = (ROOT / "src/tcp/smtp.c").read_text()
        start = smtp.index("static void CaptureIMAPDraftCleanupInfo(")
        capture = smtp[start:smtp.index("static void WarnRetainedDraftsAfterSend(", start)]
        harness = r'''
#include <assert.h>
#include <stddef.h>
#include <string.h>
#include <strings.h>
typedef int BOOL;
#define TRUE 1
#define W(...) ((void)0)
#define stricmp strcasecmp
#define strlcpy test_strlcpy
struct ExtendedMail {
  char DraftAccount[32], DraftMailbox[32], DraftFile[32], DraftSnapshot[18];
  char ServerDraftAccount[32], ServerDraftMailbox[32], ServerDraftFile[32];
};
struct MailTransferNode {
  char draftAccountKey[32], draftMailbox[32], draftFile[32], draftSnapshot[18];
  char serverDraftAccountKey[32], serverDraftMailbox[32], serverDraftFile[32];
};
struct Mail { char MailFile[32]; };
struct Folder { int unused; };
static struct ExtendedMail saved;
static size_t strlcpy(char *out, const char *in, size_t size) {
  size_t len = strlen(in), n = len < size - 1 ? len : size - 1;
  memcpy(out, in, n); out[n] = 0; return len;
}
static struct ExtendedMail *MA_ExamineMail(struct Folder *folder, const char *file, int deep) {
  (void)folder; (void)file; (void)deep; return &saved;
}
static void MA_FreeEMailStruct(struct ExtendedMail *email) { assert(email == &saved); }
'''
        main = r'''
static void parse(struct ExtendedMail *email, const char *field, const char *value) {
''' + parser + r'''
}
int main(void) {
  struct MailTransferNode transfer = {{0}, {0}, {0}, {0}, {0}, {0}, {0}};
  struct Mail mail = { "outgoing" };
  struct Folder folder = {0};
  parse(&saved, "x-yam-draft-snapshot", "abcdefghijkl.001,");
  assert(!strcmp(saved.DraftSnapshot, "abcdefghijkl.001,"));
  strcpy(saved.DraftAccount, "account"); strcpy(saved.DraftMailbox, "Drafts");
  strcpy(saved.DraftFile, "mnopqrstuvwx.002,");
  CaptureIMAPDraftCleanupInfo(&transfer, &mail, &folder);
  assert(!strcmp(transfer.draftAccountKey, "account") && !strcmp(transfer.draftMailbox, "Drafts"));
  assert(!strcmp(transfer.draftFile, "mnopqrstuvwx.002,"));
  assert(!strcmp(transfer.draftSnapshot, "abcdefghijkl.001,"));
  parse(&saved, "x-yam-draft-snapshot", "abcdefghijkl.001,invalid");
  assert(!saved.DraftSnapshot[0]);
  parse(&saved, "x-yam-draft-snapshot", "short");
  assert(!saved.DraftSnapshot[0]);
  return 0;
}
'''
        run_c(harness + capture + main)


if __name__ == "__main__":
    unittest.main()
