"""Host checks for serialized, main-thread IMAP message delivery."""

import pathlib
import subprocess
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


class IMAPMessageStatusTest(unittest.TestCase):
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
struct IMAPSyncRequest { const char *tempPath; unsigned int statusFlags; BOOL markAsNew, delivered; };
static const char message[] = "Subject: x\r\n\r\nFull body\r\n";
static int fail_read, no_literal, deliveries, cleanup;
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
  snprintf(line, sizeof(line), "* 1 FETCH (FLAGS (\\Seen \\Flagged) BODY[] {%lu}",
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
  conn.offset = 0; fail_read = 1;
  assert(!FetchIMAPMessage(&conn, &command, &req, 6, TRUE));
  assert(deliveries == 1 && cleanup == 2);
  fail_read = 0; no_literal = 1;
  assert(FetchIMAPMessage(&conn, &command, &req, 7, TRUE));
  assert(deliveries == 1 && cleanup == 2);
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
#define SIZE_NAME 128
#define SIZE_HOST 128
#define SIZE_USERID 128
#define SFLAG_READ 1
#define IMAP_SYNC_BUSY 2
#define SFLAG_NEW 2
#define SFLAG_REPLIED 4
#define SFLAG_MARKED 8
#define FOFL_MODIFY 4
#define DOSFALSE 0
#define ERROR_OBJECT_NOT_FOUND 205
#define ACCESS_READ 0
#define MUIM_YAMApplication_EnsureIMAPFolder 1
#define MUIM_NList_InsertSingle 2
#define MUIM_ReadMailGroup_Clear 3
#define MUIF_NONE 0
#define MUIV_NList_Insert_Sorted 0
#define setFlag(flags, flag) ((flags) |= (flag))
#define W(...) ((void)0)
struct Folder { int ID, Flags, Total, Unread, New;
  int imapIconType;
  unsigned long imapSyncGeneration;
  BOOL imapEditing;
  void *messages;
  char Fullpath[SIZE_PATHFILE], imapAccountKey[40], imapMailbox[SIZE_PATHFILE]; };
struct MailServerNode { int unused; };
struct IMAPUIDMapping { struct IMAPUIDMapping *next; unsigned long uid; unsigned int flags; char filenameKey[18]; BOOL serverPresent; };
struct Mail { unsigned int sflags; int transDate; struct Folder *Folder; char MailFile[64]; };
struct MailNode { struct Mail *mail; };
struct IMAPDeleteItem { unsigned long uid; char mailFile[30]; };
struct IMAPDeleteBatch { size_t count; char trashMailbox[SIZE_PATHFILE]; struct IMAPDeleteItem items[1]; };
#define FT_TRASH 1
#define MVCPF_CLOSE_WINDOWS 2
#define MVCPF_CHECK_CONNECTIONS 4
#define ForEachMailNode(list, node) for((node) = NULL; (node) != NULL; )
struct ExtendedMail { struct Mail Mail; char *messageID; };
static struct Folder folder = { .ID = 12, .imapAccountKey = "account", .imapMailbox = "INBOX" };
static struct Folder replacement = { .ID = 12, .imapAccountKey = "account", .imapMailbox = "INBOX" };
static struct Folder *current = &folder;
static struct { struct { struct { void *PG_MAILLIST, *MN_EMBEDDEDREADPANE; } GUI; } *MA; void *App, *folders; } global, *G = &global;
static struct { BOOL EmbeddedReadPane; } config, *C = &config;
static int fail_copy, fail_update, fail_new, fail_add, fail_delete, fail_index, delete_count, saves;
static int track_added;
static int delete_error;
static int removed_mails, selection_updates;
static int fail_file_info;
static struct ExtendedMail examined;
static struct Mail cloned;
static struct Mail *currentMail;
static struct MailNode currentMailNode;
static void MA_MoveCopy(struct Mail *mail, struct Folder *folder, const char *originator, unsigned long flags) {
  (void)mail; (void)folder; (void)originator; (void)flags;
}
static void *DoMethod(void *obj, int method, ...) { (void)obj; (void)method; return current; }
static struct Folder *FindFolderByID(void *unused, int id) { (void)unused; return current && current->ID == id ? current : NULL; }
static void BuildIMAPFolderNames(const struct MailServerNode *msn, const char *mailbox,
                                 char *key, size_t keysize, char *name, size_t namesize) {
  (void)msn; (void)mailbox; (void)name; (void)namesize;
  snprintf(key, keysize, "account");
}
'''
        stubs = r'''
static BOOL LoadIMAPSyncState(const struct MailServerNode *s, const char *m,
                              const struct Folder *f, struct IMAPSyncState *state) {
  (void)s; (void)m; (void)f; memset(state, 0, sizeof(*state)); return TRUE;
}
static BOOL LoadIMAPUIDMap(const struct Folder *f, struct IMAPSyncState *state) {
  (void)f; state->uidMapAvailable = FALSE; return TRUE;
}
static BOOL SaveIMAPSyncState(const struct IMAPSyncState *s, const struct Folder *f) {
  (void)s; (void)f; saves++; return TRUE;
}
static BOOL SaveIMAPUIDMap(const struct Folder *f, struct IMAPSyncState *state) {
  (void)f; state->uidMapDirty = FALSE; return TRUE;
}
static void FreeIMAPUIDMappings(struct IMAPSyncState *state) { state->uidMappings = NULL; }
static BOOL SetIMAPUIDMapping(struct IMAPSyncState *state, unsigned long uid,
                              const char *key, unsigned int flags) {
  struct IMAPUIDMapping *mapping;
  for (mapping = state->uidMappings; mapping; mapping = mapping->next) {
    if (mapping->uid == uid) {
      snprintf(mapping->filenameKey, sizeof(mapping->filenameKey), "%s", key);
      mapping->flags = flags;
      state->uidMapDirty = TRUE;
      break;
    }
  }
  return TRUE;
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
  strcpy(examined.Mail.MailFile, path); return &examined;
}
static struct Mail *FindMailByMsgID(struct Folder *f, const char *id) { (void)f; (void)id; return NULL; }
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
static void AddPath(char *out, const char *dir, const char *name, size_t size) {
  (void)dir; snprintf(out, size, "%s", name);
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
  req.operation = IMAP_SYNC_BEGIN;
  assert(ProcessIMAPSyncRequest(&req) && req.folderID == 12);
  assert(IsIMAPFolderSyncing(&folder));
  concurrent.operation = IMAP_SYNC_BEGIN;
  assert(ProcessIMAPSyncRequest(&concurrent) == IMAP_SYNC_BUSY);
  req.operation = IMAP_SYNC_DELIVER; req.tempPath = "temp";
  req.statusFlags = SFLAG_READ; assert(ProcessIMAPSyncRequest(&req));
  assert(folder.Total == 1 && folder.Unread == 0 && folder.New == 0);
  req.statusFlags = 0; assert(ProcessIMAPSyncRequest(&req));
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
    struct Mail mail = { .Folder = &folder };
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
    assert(ProcessIMAPSyncRequest(&req) && req.foundMail && req.localFlags == 2);
    mail.sflags = SFLAG_READ;
    req.serverFlags = 2;
    assert(ProcessIMAPSyncRequest(&req) && req.foundMail && req.localFlags == 1);
    currentMail = NULL;
    assert(ProcessIMAPSyncRequest(&req) && !req.foundMail);

    req.operation = IMAP_SYNC_REMOVE_LOCAL;
    currentMail = &mail; fail_index = 1;
    assert(!ProcessIMAPSyncRequest(&req) && currentMail == &mail && removed_mails == 0);
    fail_index = 0; fail_delete = 1;
    assert(!ProcessIMAPSyncRequest(&req) && currentMail == &mail && removed_mails == 0);
    fail_delete = 0;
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
  current = &folder; concurrent.operation = IMAP_SYNC_BEGIN; folder.imapEditing = TRUE;
  assert(ProcessIMAPSyncRequest(&concurrent) == IMAP_SYNC_BUSY);
  folder.imapEditing = FALSE; assert(ProcessIMAPSyncRequest(&concurrent));
  concurrent.operation = IMAP_SYNC_END; assert(ProcessIMAPSyncRequest(&concurrent));
  assert(!IsIMAPFolderSyncing(&folder));
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "test.c"
            executable = pathlib.Path(tmp) / "test"
            path.write_text(harness + state + definitions + stubs + implementation + main)
            subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                            str(path), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], cwd=tmp, check=True)


if __name__ == "__main__":
    unittest.main()
