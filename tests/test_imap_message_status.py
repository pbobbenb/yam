"""Exercise IMAP status and folder statistics on initial and later syncs."""

import pathlib
import subprocess
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


class IMAPMessageStatusTest(unittest.TestCase):
    def test_fetch_applies_server_status_before_insertion(self):
        source = (ROOT / "src/tcp/imap.c").read_text()
        start = source.index("static BOOL FetchIMAPMessage(")
        end = source.index("\n///\n// select one remote mailbox", start)
        harness = r'''
#include <assert.h>
#include <stdio.h>
#include <string.h>
typedef int BOOL;
#define TRUE 1
#define FALSE 0
#define SFLAG_READ 1
#define SFLAG_NEW 2
#define FOFL_MODIFY 4
#define MUIM_NList_InsertSingle 1
#define MUIV_NList_Insert_Sorted 0
#define MUIM_YAMApplication_DisplayStatistics 2
#define setFlag(flags, flag) ((flags) |= (flag))
struct Connection { int unused; };
struct Folder { int Flags, Total, Unread, New; };
struct Mail { unsigned int sflags; int transDate; };
struct ExtendedMail { struct Mail Mail; char *messageID; };
struct IMAPFetchData {
  struct Connection *connection;
  struct Folder *folder;
  char mailPath[128];
  FILE *fh;
  unsigned int statusFlags;
  unsigned long requestedUID;
  BOOL markAsNew, foundLiteral, foundTarget, inFetch, writeSuccess;
};
static struct { struct { struct { void *PG_MAILLIST; } GUI; } *MA; void *App; } global, *G = &global;
static struct ExtendedMail examined;
static struct Mail cloned;
static unsigned int server_flags;
static int StoreIMAPFetchLiteral(const char *line, void *data) { (void)line; (void)data; return TRUE; }
static int SendLineToHost(struct Connection *conn, const char *line) { (void)conn; (void)line; return 1; }
static BOOL ReadIMAPResponse(struct Connection *conn, const char *tag,
                             int (*handler)(const char *, void *), void *data) {
  struct IMAPFetchData *fetch = data; (void)conn; (void)tag; (void)handler;
  fetch->statusFlags = server_flags; fetch->foundLiteral = TRUE;
  strcpy(fetch->mailPath, "message"); return TRUE;
}
static char *FilePart(char *path) { return path; }
static struct ExtendedMail *MA_ExamineMail(struct Folder *folder, char *path, BOOL b) {
  (void)folder; (void)path; (void)b; memset(&examined, 0, sizeof(examined)); return &examined;
}
static struct Mail *FindMailByMsgID(struct Folder *folder, const char *id) { (void)folder; (void)id; return NULL; }
static int DeleteFile(const char *path) { (void)path; return 1; }
static struct Mail *CloneMail(struct Mail *mail) { cloned = *mail; return &cloned; }
static void AddMailToFolder(struct Mail *mail, struct Folder *folder) {
  folder->Total++; if (!(mail->sflags & SFLAG_READ)) folder->Unread++;
  if (mail->sflags & SFLAG_NEW) folder->New++;
}
static void GetSysTimeUTC(int *time) { *time = 1; }
static void MA_UpdateMailFile(struct Mail *mail) { (void)mail; }
static struct Folder *GetCurrentFolder(void) { return NULL; }
static void PushMethodOnStack(void *obj, int n, ...) { (void)obj; (void)n; }
static void MA_FreeEMailStruct(struct ExtendedMail *mail) { (void)mail; }
'''
        main = r'''
int main(void) {
  struct Folder folder = {0};
  struct Connection conn = {0};
  int command = 1;
  server_flags = SFLAG_READ;
  assert(FetchIMAPMessage(&conn, &command, &folder, 1, FALSE));
  assert(folder.Total == 1 && folder.Unread == 0 && folder.New == 0);
  server_flags = 0;
  assert(FetchIMAPMessage(&conn, &command, &folder, 2, FALSE));
  assert(folder.Total == 2 && folder.Unread == 1 && folder.New == 0);
  server_flags = SFLAG_READ;
  assert(FetchIMAPMessage(&conn, &command, &folder, 3, TRUE));
  assert(folder.Total == 3 && folder.Unread == 1 && folder.New == 0);
  server_flags = 0;
  assert(FetchIMAPMessage(&conn, &command, &folder, 4, TRUE));
  assert(folder.Total == 4 && folder.Unread == 2 && folder.New == 1);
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


if __name__ == "__main__":
    unittest.main()
