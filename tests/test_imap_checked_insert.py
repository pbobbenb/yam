"""Verify IMAP mail insertion reports allocation failures without bad counters."""

import pathlib
import subprocess
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


class IMAPCheckedInsertTest(unittest.TestCase):
    def test_insert_updates_stats_only_after_node_allocation(self):
        source = (ROOT / "src/YAM_UT.c").read_text()
        start = source.index("BOOL AddMailToFolderChecked(")
        end = source.index("\n///\n/// AddMailToFolderSimple", start)
        harness = r'''
#include <assert.h>
#include <stddef.h>
typedef int BOOL;
typedef long LONG;
#define TRUE 1
#define FALSE 0
#define ENTER() ((void)0)
#define LEAVE() ((void)0)
#define RETURN(x) ((void)(x))
#define hasStatusNew(mail) ((mail)->newFlag)
#define hasStatusRead(mail) ((mail)->readFlag)
#define hasStatusSent(mail) ((mail)->sentFlag)
struct MailList { int unused; };
struct Folder {
  struct MailList *messages;
  int Total, New, Unread, Sent, Flags;
  LONG Size;
};
struct Mail {
  struct Folder *Folder;
  LONG Size;
  int newFlag, readFlag, sentFlag;
};
static int allocation_succeeds = 1, index_succeeds = 1, allocations, expirations;
static BOOL MA_GetIndex(struct Folder *folder) { (void)folder; return index_succeeds; }
static void LockMailList(struct MailList *list) { (void)list; }
static void UnlockMailList(const struct MailList *list) { (void)list; }
static void *AddNewMailNode(struct MailList *list, struct Mail *mail) {
  (void)list; (void)mail; allocations++;
  return allocation_succeeds ? (void *)1 : NULL;
}
static void MA_ExpireIndex(struct Folder *folder) { (void)folder; expirations++; }
'''
        main = r'''
int main(void) {
  struct MailList list = {0};
  struct Folder folder = {0};
  struct Mail mail = {0};
  folder.messages = &list;
  mail.Size = 50; mail.newFlag = mail.sentFlag = 1; mail.readFlag = 0;
  allocation_succeeds = 0;
  assert(!AddMailToFolderChecked(&mail, &folder));
  assert(mail.Folder == &folder && folder.Total == 0 && folder.Size == 0);
  assert(folder.New == 0 && folder.Unread == 0 && folder.Sent == 0 && expirations == 0);
  allocation_succeeds = 1;
  assert(AddMailToFolderChecked(&mail, &folder));
  assert(folder.Total == 1 && folder.Size == 50 && folder.New == 1);
  assert(folder.Unread == 1 && folder.Sent == 1 && expirations == 1);
  index_succeeds = 0;
  assert(!AddMailToFolderChecked(&mail, &folder));
  assert(allocations == 2 && folder.Total == 1 && expirations == 1);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "test.c"
            executable = pathlib.Path(tmp) / "test"
            path.write_text(harness + source[start:end] + main)
            subprocess.run(
                ["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                 str(path), "-o", str(executable)],
                check=True,
            )
            subprocess.run([str(executable)], check=True)


if __name__ == "__main__":
    unittest.main()
