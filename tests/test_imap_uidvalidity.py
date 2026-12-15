"""Verify that a changed IMAP UID namespace is never silently reused."""

import pathlib
import subprocess
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


class IMAPUIDValidityTest(unittest.TestCase):
    def test_checkpoint_versions_are_saved_and_recovered_safely(self):
        source = (ROOT / "src/tcp/imap.c").read_text()
        parse_start = source.index("static BOOL ParseIMAPNumber(")
        parse_end = source.index("\n///", parse_start)
        state_start = source.index("static BOOL RestoreIMAPSyncState(")
        state_end = source.index("\nstatic BOOL LoadIMAPSyncStateLocked(", state_start)
        harness = r'''
#include <assert.h>
#include <ctype.h>
#include <errno.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
typedef int BOOL;
#define TRUE 1
#define FALSE 0
#define DOSFALSE 0
#define SIZE_PATHFILE 619
#define SIZE_HOST 80
#define SIZE_USERID 60
#define IMAP_STATE_FILE ".imap-sync"
#define IMAP_STATE_BACKUP ".imap-sync.bak"
struct IMAPSyncState {
  unsigned long uidValidity, lastUID;
  int version;
  char mailbox[SIZE_PATHFILE], hostname[SIZE_HOST], username[SIZE_USERID];
};
struct IMAPStatus {
  unsigned long uidValidity;
  char mailbox[SIZE_PATHFILE], hostname[SIZE_HOST], username[SIZE_USERID];
};
struct MailServerNode { char hostname[SIZE_HOST], username[SIZE_USERID]; };
struct Folder { char Fullpath[SIZE_PATHFILE]; };
static int fail_install;
static size_t strlcpy(char *to, const char *from, size_t size) {
  size_t len = strlen(from);
  if (size) {
    size_t n = len < size - 1 ? len : size - 1;
    memcpy(to, from, n); to[n] = '\0';
  }
  return len;
}
static void AddPath(char *to, const char *dir, const char *file, size_t size) {
  int n = snprintf(to, size, "%s/%s", dir, file);
  assert(n >= 0 && (size_t)n < size);
}
static BOOL FileExists(const char *path) { return access(path, F_OK) == 0; }
static BOOL DeleteFile(const char *path) { return unlink(path) == 0; }
static BOOL Rename(const char *from, const char *to) {
  size_t len = strlen(from);
  if (fail_install && len >= 4 && !strcmp(from + len - 4, ".tmp"))
    return FALSE;
  return rename(from, to) == 0;
}
'''
        main = r'''
int main(int argc, char **argv) {
  struct MailServerNode server = {"mail", "user"};
  struct Folder folder;
  struct IMAPSyncState state = {0}, loaded;
  assert(argc == 2);
  assert(strlcpy(folder.Fullpath, argv[1], sizeof(folder.Fullpath)) < sizeof(folder.Fullpath));
  strcpy(state.hostname, "mail"); strcpy(state.username, "user");
  strcpy(state.mailbox, "INBOX"); state.uidValidity = 123;
  assert(!SaveIMAPSyncState(&state, &folder));
  state.version = 1;
  assert(SaveIMAPSyncState(&state, &folder));
  assert(LoadIMAPSyncState(&server, "INBOX", &folder, &loaded));
  assert(loaded.version == 1 && loaded.uidValidity == 123 && loaded.lastUID == 0);
  state.version = 2; state.lastUID = 42;
  fail_install = 1;
  assert(!SaveIMAPSyncState(&state, &folder));
  fail_install = 0;
  assert(LoadIMAPSyncState(&server, "INBOX", &folder, &loaded));
  assert(loaded.version == 1 && loaded.lastUID == 0);
  assert(SaveIMAPSyncState(&state, &folder));
  assert(LoadIMAPSyncState(&server, "INBOX", &folder, &loaded));
  assert(loaded.version == 2 && loaded.lastUID == 42);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "test.c"
            executable = pathlib.Path(tmp) / "test"
            path.write_text(harness + source[parse_start:parse_end] +
                            source[state_start:state_end] + main)
            subprocess.run(
                ["cc", "-std=c99", "-Wall", "-Wextra", "-Werror", str(path),
                 "-o", str(executable)],
                check=True,
            )
            subprocess.run([str(executable), tmp], check=True)

    def test_uid_search_rejects_malformed_or_unordered_results(self):
        source = (ROOT / "src/tcp/imap.c").read_text()
        start = source.index("static BOOL CollectSearchResults(")
        end = source.index("\n///\n// generate a stable local folder", start)
        harness = r'''
#include <assert.h>
#include <ctype.h>
#include <errno.h>
#include <limits.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
typedef int BOOL;
#define TRUE 1
#define FALSE 0
#define IMAP_UID_BATCH_SIZE 100
#define strnicmp strncasecmp
struct IMAPSearchResult { unsigned long uids[IMAP_UID_BATCH_SIZE]; size_t count; };
'''
        main = r'''
int main(void) {
  struct IMAPSearchResult search = {{0}, 0};
  assert(CollectSearchResults("* SEARCH 1 4 4294967295\r\n", &search));
  assert(search.count == 3 && search.uids[2] == 4294967295UL);
  memset(&search, 0, sizeof(search));
  assert(!CollectSearchResults("* SEARCH 4 1\r\n", &search));
  memset(&search, 0, sizeof(search));
  assert(!CollectSearchResults("* SEARCH 4 4\r\n", &search));
  memset(&search, 0, sizeof(search));
  assert(!CollectSearchResults("* SEARCH -1\r\n", &search));
  memset(&search, 0, sizeof(search));
  assert(!CollectSearchResults("* SEARCH 123x\r\n", &search));
  memset(&search, 0, sizeof(search));
  assert(!CollectSearchResults("* SEARCH 4294967296\r\n", &search));
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "test.c"
            executable = pathlib.Path(tmp) / "test"
            path.write_text(harness + source[start:end] + main)
            subprocess.run(
                ["cc", "-std=c99", "-Wall", "-Wextra", "-Werror", str(path),
                 "-o", str(executable)],
                check=True,
            )
            subprocess.run([str(executable)], check=True)

    def test_select_and_checkpoint_require_valid_identity(self):
        source = (ROOT / "src/tcp/imap.c").read_text()
        parse_start = source.index("static BOOL ParseIMAPNumber(")
        parse_end = source.index("\n///\n// parse UIDs", parse_start)
        load_start = source.index("static BOOL LoadIMAPSyncState(")
        load_end = source.index("\n///\n// persist the UID checkpoint", load_start)
        harness = r'''
#include <assert.h>
#include <ctype.h>
#include <errno.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
typedef int BOOL;
#define TRUE 1
#define FALSE 0
#define SIZE_PATHFILE 619
#define SIZE_HOST 80
#define SIZE_USERID 60
#define IMAP_STATE_FILE ".imap-sync"
#define strnicmp strncasecmp
struct IMAPSelection { unsigned long uidValidity, uidNext; };
struct IMAPSyncState {
  unsigned long uidValidity, lastUID;
  int version;
  char mailbox[SIZE_PATHFILE], hostname[SIZE_HOST], username[SIZE_USERID];
};
struct IMAPStatus {
  unsigned long uidValidity;
  char mailbox[SIZE_PATHFILE], hostname[SIZE_HOST], username[SIZE_USERID];
};
struct MailServerNode { char hostname[SIZE_HOST], username[SIZE_USERID]; };
struct Folder { char Fullpath[SIZE_PATHFILE]; };
static size_t strlcpy(char *to, const char *from, size_t size) {
  size_t len = strlen(from);
  if (size) {
    size_t n = len < size - 1 ? len : size - 1;
    memcpy(to, from, n); to[n] = '\0';
  }
  return len;
}
static void AddPath(char *to, const char *dir, const char *file, size_t size) {
  int n = snprintf(to, size, "%s/%s", dir, file);
  assert(n >= 0 && (size_t)n < size);
}
static BOOL RestoreIMAPSyncState(const struct Folder *folder) {
  (void)folder; return TRUE;
}
'''
        main = r'''
#define HEADER "YAM-IMAP-SYNC 2\nMailbox=INBOX\nServer=mail\nUser=user\n"
static void writefile(const char *path, const char *text) {
  FILE *fh = fopen(path, "w"); assert(fh);
  assert(fputs(text, fh) >= 0); assert(fclose(fh) == 0);
}
int main(int argc, char **argv) {
  struct IMAPSelection selection = {0, 0};
  struct IMAPSyncState state;
  struct IMAPStatus status = {0};
  struct MailServerNode msn = {"mail", "user"};
  struct Folder folder;
  char path[SIZE_PATHFILE + 32];
  assert(argc == 2);
  assert(strlcpy(folder.Fullpath, argv[1], sizeof(folder.Fullpath)) < sizeof(folder.Fullpath));
  AddPath(path, folder.Fullpath, IMAP_STATE_FILE, sizeof(path));
  assert(LoadIMAPSyncState(&msn, "INBOX", &folder, &state));
  assert(state.uidValidity == 0 && state.lastUID == 0);
  assert(IMAPStatusRequired(&folder) == 0);
  writefile(path, HEADER "UIDVALIDITY=4294967295\nLastUID=0\n");
  assert(LoadIMAPSyncState(&msn, "INBOX", &folder, &state));
  assert(state.uidValidity == 4294967295UL);
  assert(state.version == 2 && IMAPStatusRequired(&folder) == 1);
  status.uidValidity = 4294967295UL;
  strcpy(status.hostname, "mail"); strcpy(status.username, "user"); strcpy(status.mailbox, "INBOX");
  assert(IMAPStatusMatchesCheckpoint(&folder, &status));
  status.uidValidity = 123;
  assert(!IMAPStatusMatchesCheckpoint(&folder, &status));
  status.uidValidity = 4294967295UL;
  strcpy(status.mailbox, "OTHER");
  assert(!IMAPStatusMatchesCheckpoint(&folder, &status));
  strcpy(status.mailbox, "INBOX");
  writefile(path, HEADER "LastUID=0\n");
  assert(!LoadIMAPSyncState(&msn, "INBOX", &folder, &state));
  writefile(path, HEADER "UIDVALIDITY=0\nLastUID=0\n");
  assert(!LoadIMAPSyncState(&msn, "INBOX", &folder, &state));
  writefile(path, HEADER "UIDVALIDITY=123x\nLastUID=0\n");
  assert(!LoadIMAPSyncState(&msn, "INBOX", &folder, &state));
  writefile(path, HEADER "UIDVALIDITY=4294967296\nLastUID=0\n");
  assert(!LoadIMAPSyncState(&msn, "INBOX", &folder, &state));
  writefile(path, HEADER "UIDVALIDITY=123\nLastUID=4294967296\n");
  assert(!LoadIMAPSyncState(&msn, "INBOX", &folder, &state));
  writefile(path, HEADER "UIDVALIDITY=123\nLastUID=0");
  assert(!LoadIMAPSyncState(&msn, "INBOX", &folder, &state));
  writefile(path, HEADER "UIDVALIDITY=123\nUIDVALIDITY=123\nLastUID=0\n");
  assert(!LoadIMAPSyncState(&msn, "INBOX", &folder, &state));
  writefile(path, HEADER "UIDVALIDITY=123\rBAD\nLastUID=0\n");
  assert(!LoadIMAPSyncState(&msn, "INBOX", &folder, &state));
  writefile(path, "YAM-IMAP-SYNC 1\nMailbox=INBOX\nServer=wrong\nUser=user\n"
                  "UIDVALIDITY=123\nLastUID=0\n");
  assert(!LoadIMAPSyncState(&msn, "INBOX", &folder, &state));
  assert(ReadSelectionInfo("* OK [UIDVALIDITY 4294967295] selected", &selection));
  assert(ReadSelectionInfo("* OK [UIDNEXT 1] next", &selection));
  assert(selection.uidValidity == 4294967295UL && selection.uidNext == 1);
  assert(!ReadSelectionInfo("* OK [UIDVALIDITY 42] conflicting", &selection));
  assert(!ReadSelectionInfo("* OK [UIDNEXT 4294967296] overflow", &selection));
  assert(!ReadSelectionInfo("* OK [UIDNEXT 1junk] invalid", &selection));
  assert(!ReadSelectionInfo("* OK [UIDNEXT 0] invalid", &selection));
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "test.c"
            executable = pathlib.Path(tmp) / "test"
            path.write_text(
                harness + source[parse_start:parse_end] +
                source[load_start:load_end] + main
            )
            subprocess.run(
                ["cc", "-std=c99", "-Wall", "-Wextra", "-Werror", str(path),
                 "-o", str(executable)],
                check=True,
            )
            subprocess.run([str(executable), tmp], check=True)

    def test_uidvalidity_change_preserves_checkpoint(self):
        source = (ROOT / "src/tcp/imap.c").read_text()
        start = source.index("static BOOL SynchronizeIMAPMailbox(")
        end = source.index("\n///\n// synchronize all selectable", start)
        harness = r'''
#include <assert.h>
#include <stddef.h>
#include <stdio.h>
#include <string.h>
typedef int BOOL;
#define TRUE 1
#define FALSE 0
#define SIZE_PATHFILE 128
#define IMAP_UID_BATCH_SIZE 100
#define DBF_NET 0
#define E(...) ((void)0)
#define MSG_CO_IMAP_UIDVALIDITY_CHANGED 1
#define MSG_CO_IMAP_TRACKING_UNAVAILABLE 2
#define tr(id) ((id) == 1 ? "%s" : "")
struct Connection { int unused; };
struct MailServerNode { int unused; };
struct Folder { int unused; };
struct IMAPSelection { unsigned long uidValidity, uidNext; };
struct IMAPSyncState {
  unsigned long uidValidity, lastUID;
  int version;
  char mailbox[SIZE_PATHFILE];
};
struct IMAPSearchResult { unsigned long uids[IMAP_UID_BATCH_SIZE]; size_t count; };
static struct Folder folder;
static struct IMAPSyncState disk;
static unsigned long server_validity;
static int save_count, search_count, error_count;
static void ER_NewError(const char *message, const char *mailbox) {
  assert(message && !strcmp(mailbox, "INBOX")); error_count++;
}
static struct Folder *EnsureIMAPLocalFolder(const struct MailServerNode *msn,
    const char *mailbox, char delimiter, int kind) {
  (void)msn; (void)mailbox; (void)delimiter; (void)kind; return &folder;
}
static BOOL AppendQuotedString(char **p, size_t *remaining, const char *value, BOOL space) {
  (void)p; (void)remaining; (void)value; (void)space; return TRUE;
}
static BOOL ReadSelectionInfo(const char *line, void *data) {
  (void)line; (void)data; return TRUE;
}
static BOOL CollectSearchResults(const char *line, void *data) {
  (void)line; (void)data; return TRUE;
}
static BOOL SendIMAPCommand(struct Connection *conn, int *number, const char *command,
    BOOL sensitive, BOOL (*handler)(const char *, void *), void *data) {
  (void)conn; (void)number; (void)sensitive;
  if (handler == ReadSelectionInfo) {
    struct IMAPSelection *selection = data;
    selection->uidValidity = server_validity;
    selection->uidNext = 1;
  } else {
    assert(handler == CollectSearchResults);
    assert(strstr(command, "UID SEARCH") != NULL);
    search_count++;
  }
  return TRUE;
}
static BOOL LoadIMAPSyncStateLocked(const struct MailServerNode *msn, const char *mailbox,
    const struct Folder *f, struct IMAPSyncState *state) {
  (void)msn; (void)mailbox; (void)f; *state = disk; return TRUE;
}
static BOOL SaveIMAPSyncStateLocked(const struct IMAPSyncState *state, const struct Folder *f) {
  (void)f; assert(state->version == 2); disk = *state; save_count++; return TRUE;
}
static BOOL PrepareIMAPLocalTracking(struct Folder *f, const struct MailServerNode *msn,
    const char *mailbox, unsigned long validity) {
  (void)f; (void)msn; assert(!strcmp(mailbox, "INBOX"));
  if (disk.version == 0) {
    disk.version = 2; disk.uidValidity = validity; disk.lastUID = 0;
    save_count++;
    return TRUE;
  }
  if (disk.version == 1) {
    error_count++;
    return FALSE;
  }
  return disk.version == 2 && disk.uidValidity == validity;
}
static BOOL FetchIMAPMessage(struct Connection *conn, int *number, struct Folder *f,
    const struct MailServerNode *msn, const char *mailbox, unsigned long validity,
    unsigned long uid, BOOL mark) {
  (void)conn; (void)number; (void)f; (void)msn; (void)mailbox;
  (void)validity; (void)uid; (void)mark; assert(0); return FALSE;
}
'''
        main = r'''
int main(void) {
  struct Connection conn = {0};
  struct MailServerNode msn = {0};
  int number = 1;
  server_validity = 123;
  assert(SynchronizeIMAPMailbox(&conn, &msn, "INBOX", '/', 0, &number));
  assert(disk.uidValidity == 123 && disk.lastUID == 0 && disk.version == 2 && save_count == 1);
  assert(SynchronizeIMAPMailbox(&conn, &msn, "INBOX", '/', 0, &number));
  assert(save_count == 1);
  disk.version = 1;
  assert(!SynchronizeIMAPMailbox(&conn, &msn, "INBOX", '/', 0, &number));
  assert(disk.version == 1 && save_count == 1 && error_count == 1);
  disk.version = 2;
  disk.lastUID = 42;
  server_validity = 456;
  assert(!SynchronizeIMAPMailbox(&conn, &msn, "INBOX", '/', 0, &number));
  assert(disk.uidValidity == 123 && disk.lastUID == 42 && save_count == 1);
  assert(error_count == 2);
  assert(search_count == 0);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "test.c"
            executable = pathlib.Path(tmp) / "test"
            path.write_text(harness + source[start:end] + main)
            subprocess.run(
                ["cc", "-std=c99", "-Wall", "-Wextra", "-Werror", str(path),
                 "-o", str(executable)],
                check=True,
            )
            subprocess.run([str(executable)], check=True)


if __name__ == "__main__":
    unittest.main()
