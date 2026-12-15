"""Host-side tests for the IMAP read-status snapshot foundation."""

import pathlib
import subprocess
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


class IMAPStatusStoreTest(unittest.TestCase):
    def test_roundtrip_recovery_validation_and_conflict_rules(self):
        harness = r'''
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "imap_status.h"

#define HEADER "YAM-IMAP-STATUS 1\nHOST 6d61696c\nUSER 75736572\nMAILBOX 494e424f58\n"

static void writefile(const char *path, const char *content) {
  FILE *fh = fopen(path, "w"); assert(fh);
  assert(fputs(content, fh) >= 0); assert(fclose(fh) == 0);
}
int main(int argc, char **argv) {
  char path[512], backup[520];
  struct IMAPStatusEntry entries[] = {
    {1, 4, 1, 3, "123456789012.001,R"},
    {5, 0, 0, 0, "123456789012.002,"}
  };
  struct IMAPStatus status = {0}, loaded = {0};
  int baseline, local, remote;
  assert(argc == 2);
  status.uidValidity = 123; status.entries = entries; status.count = 2;
  strcpy(status.hostname, "mail");
  strcpy(status.username, "user");
  strcpy(status.mailbox, "INBOX");
  snprintf(path, sizeof(path), "%s/status", argv[1]);
  snprintf(backup, sizeof(backup), "%s.bak", path);
  assert(IMAPStatusLoad(path, &loaded) == IMAP_STATUS_MISSING);
  assert(IMAPStatusSave(path, &status));
  assert(IMAPStatusLoad(path, &loaded) == IMAP_STATUS_OK);
  assert(loaded.uidValidity == 123 && loaded.count == 2);
  assert(IMAPStatusMatchesMailbox(&loaded, "mail", "user", "INBOX", 123));
  assert(!IMAPStatusMatchesMailbox(&loaded, "other", "user", "INBOX", 123));
  assert(!IMAPStatusMatchesMailbox(&loaded, "mail", "other", "INBOX", 123));
  assert(!IMAPStatusMatchesMailbox(&loaded, "mail", "user", "OTHER", 123));
  assert(!IMAPStatusMatchesMailbox(&loaded, "mail", "user", "INBOX", 124));
  assert(loaded.entries[1].uid == 5 && loaded.entries[0].localFlags == 4);
  assert(loaded.entries[0].permanent == 3);
  assert(IMAPStatusFindUID(&loaded, 5) == &loaded.entries[1]);
  assert(IMAPStatusFindUID(&loaded, 2) == NULL);
  assert(IMAPStatusFindFilename(&loaded, "123456789012.001,r") == &loaded.entries[0]);
  assert(IMAPStatusFindFilename(&loaded, "123456789012.003,") == NULL);
  assert(!strcmp(loaded.entries[0].filename, entries[0].filename));
  {
    struct IMAPStatusEntry added = {3, 8, 0, 0, "123456789012.003,N"};
    struct IMAPStatus reloaded = {0};
    assert(!IMAPStatusAddEntry(&loaded, &loaded.entries[0]));
    strcpy(added.filename, "123456789012.001,r");
    assert(!IMAPStatusAddEntry(&loaded, &added));
    strcpy(added.filename, "123456789012.003,N");
    added.uid = 5;
    assert(!IMAPStatusAddEntry(&loaded, &added));
    added.uid = 0;
    assert(!IMAPStatusAddEntry(&loaded, &added));
    added.uid = 3;
    strcpy(added.filename, "invalid");
    assert(!IMAPStatusAddEntry(&loaded, &added));
    strcpy(added.filename, "123456789012.003,N");
    assert(IMAPStatusAddEntry(&loaded, &added));
    assert(loaded.count == 3 && loaded.entries[1].uid == 3 && loaded.entries[2].uid == 5);
    assert(IMAPStatusFindUID(&loaded, 3) == &loaded.entries[1]);
    assert(IMAPStatusFindFilename(&loaded, "123456789012.003,n") == &loaded.entries[1]);
    assert(IMAPStatusFindFilename(&loaded, "123456789012.002,") == &loaded.entries[2]);
    assert(IMAPStatusSave(path, &loaded));
    assert(IMAPStatusLoad(path, &reloaded) == IMAP_STATUS_OK);
    assert(reloaded.count == 3 && IMAPStatusFindUID(&reloaded, 3) != NULL);
    IMAPStatusFree(&reloaded);
  }
  IMAPStatusFree(&loaded);
  assert(IMAPStatusSave(path, &status));
  entries[0].localFlags = 9;
  assert(IMAPStatusSave(path, &status));
  assert(remove(path) == 0);
  assert(IMAPStatusLoad(path, &loaded) == IMAP_STATUS_OK);
  assert(loaded.entries[0].localFlags == 4);
  IMAPStatusFree(&loaded);
  assert(IMAPStatusSave(path, &status));
  assert(IMAPStatusLoad(path, &loaded) == IMAP_STATUS_OK);
  assert(loaded.entries[0].localFlags == 9);
  IMAPStatusFree(&loaded);

  entries[1].uid = 1;
  assert(!IMAPStatusSave(path, &status));
  entries[1].uid = 5;
  strcpy(entries[1].filename, "123456789012.001,r");
  assert(!IMAPStatusSave(path, &status));
  strcpy(entries[1].filename, "123456789012.002,");
  entries[0].permanent = 8;
  assert(!IMAPStatusSave(path, &status));
  entries[0].permanent = 3;
  strcpy(status.mailbox, "OTHER");
  assert(!IMAPStatusSave(path, &status));
  strcpy(status.mailbox, "INBOX");
  status.uidValidity = 456;
  assert(!IMAPStatusSave(path, &status));
  status.uidValidity = 0;
  assert(!IMAPStatusSave(path, &status));
  status.uidValidity = 123;
  assert(IMAPStatusLoad(path, &loaded) == IMAP_STATUS_OK);
  IMAPStatusFree(&loaded);

  writefile(path, HEADER "UIDVALIDITY 123\nCOUNT 2\n1 0 0 0 123456789012.001,\n");
  assert(IMAPStatusLoad(path, &loaded) == IMAP_STATUS_ERROR);
  assert(loaded.entries == NULL && loaded.count == 0);
  assert(!IMAPStatusSave(path, &status));
  assert(IMAPStatusLoad(path, &loaded) == IMAP_STATUS_ERROR);
  assert(remove(path) == 0);
  assert(IMAPStatusLoad(path, &loaded) == IMAP_STATUS_OK);
  assert(loaded.entries[0].localFlags == 4);
  IMAPStatusFree(&loaded);
  writefile(path, HEADER "UIDVALIDITY 123\nCOUNT 1\n4294967296 0 0 0 123456789012.001,\n");
  assert(IMAPStatusLoad(path, &loaded) == IMAP_STATUS_ERROR);
  writefile(path, HEADER "UIDVALIDITY 123\nCOUNT 1\n1 0 0 0 123456789012.001,\ntrailing\n");
  assert(IMAPStatusLoad(path, &loaded) == IMAP_STATUS_ERROR);
  writefile(path, HEADER "UIDVALIDITY 123\nCOUNT 1\n1 0 0 0 123456789012.001,");
  assert(IMAPStatusLoad(path, &loaded) == IMAP_STATUS_ERROR);
  writefile(path, "YAM-IMAP-STATUS 1\nHOST 6d00\nUSER 75736572\nMAILBOX 494e424f58\n"
                  "UIDVALIDITY 123\nCOUNT 0\n");
  assert(IMAPStatusLoad(path, &loaded) == IMAP_STATUS_ERROR);

  for (baseline = 0; baseline <= 1; baseline++)
    for (local = 0; local <= 1; local++)
      for (remote = 0; remote <= 1; remote++) {
        enum IMAPReadAction expected = local == remote ? IMAP_READ_UNCHANGED :
          local != baseline ? IMAP_READ_UPLOAD_LOCAL : IMAP_READ_APPLY_SERVER;
        assert(IMAPStatusReconcileRead(baseline, local, remote) == expected);
      }
  {
    struct IMAPStatusEntry many[40] = {{0}};
    struct IMAPStatus large = {0};
    int i;
    large.uidValidity = 123; large.entries = many; large.count = 40;
    strcpy(large.hostname, "mail");
    strcpy(large.username, "user");
    strcpy(large.mailbox, "INBOX with spaces");
    snprintf(path, sizeof(path), "%s/large", argv[1]);
    for (i = 0; i < 40; i++) {
      many[i].uid = (unsigned long)i + 1;
      snprintf(many[i].filename, sizeof(many[i].filename),
               "123456789012.%03d,", 40 - i);
    }
    assert(IMAPStatusSave(path, &large));
    assert(IMAPStatusLoad(path, &loaded) == IMAP_STATUS_OK);
    assert(loaded.count == 40 && loaded.entries[39].uid == 40);
    assert(IMAPStatusFindFilename(&loaded, "123456789012.001,")->uid == 40);
    assert(IMAPStatusFindFilename(&loaded, "123456789012.040,")->uid == 1);
    assert(IMAPStatusMatchesMailbox(&loaded, "mail", "user", "INBOX with spaces", 123));
    IMAPStatusFree(&loaded);
  }
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            source = root / "test.c"
            executable = root / "test"
            source.write_text(harness)
            subprocess.run([
                "cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                "-I", str(ROOT / "src/tcp"), "-I", str(ROOT / "src"), str(source),
                str(ROOT / "src/tcp/imap_status.c"), "-o", str(executable),
            ], check=True)
            subprocess.run([str(executable), tmp], check=True)

    def test_failed_uid_mapping_allocation_preserves_snapshot(self):
        harness = r'''
#include <assert.h>
#include <stdlib.h>
#include <string.h>

static int fail_realloc;
static void *checked_realloc(void *ptr, size_t size) {
  return fail_realloc ? NULL : realloc(ptr, size);
}
#define realloc checked_realloc
#include "imap_status.c"
#undef realloc

int main(int argc, char **argv) {
  char path[512];
  struct IMAPStatusEntry existing = {1, 0, 0, 0, "123456789012.001,N"};
  struct IMAPStatusEntry added = {2, 0, 0, 0, "123456789012.002,N"};
  struct IMAPStatus status = {0}, loaded = {0};
  struct IMAPStatusEntry **index;
  assert(argc == 2);
  status.uidValidity = 123; status.entries = &existing; status.count = 1;
  strcpy(status.hostname, "mail"); strcpy(status.username, "user");
  strcpy(status.mailbox, "INBOX");
  snprintf(path, sizeof(path), "%s/status", argv[1]);
  assert(IMAPStatusSave(path, &status));
  assert(IMAPStatusLoad(path, &loaded) == IMAP_STATUS_OK);
  index = loaded.filenameIndex;
  fail_realloc = 1;
  assert(!IMAPStatusAddEntry(&loaded, &added));
  fail_realloc = 0;
  assert(loaded.count == 1 && loaded.filenameIndex == index);
  assert(IMAPStatusFindFilename(&loaded, "123456789012.001,n") == &loaded.entries[0]);
  assert(IMAPStatusFindUID(&loaded, 2) == NULL);
  assert(IMAPStatusAddEntry(&loaded, &added));
  IMAPStatusFree(&loaded);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "test.c"
            executable = pathlib.Path(tmp) / "test"
            path.write_text(harness)
            subprocess.run(
                ["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                 "-I", str(ROOT / "src"), "-I", str(ROOT / "src/tcp"),
                 str(path), "-o", str(executable)],
                check=True,
            )
            subprocess.run([str(executable), tmp], check=True)

    def test_interrupted_replacements_preserve_a_valid_snapshot(self):
        harness = r'''
#include <assert.h>
#include <errno.h>
#include <stdio.h>
#include <string.h>

static int fail_open, fail_write, fail_close, fail_backup, fail_install, fail_restore;
static FILE *temporary_file;

static FILE *checked_fopen(const char *path, const char *mode) {
  size_t len = strlen(path);
  if (len >= 4 && !strcmp(path + len - 4, ".tmp") && !strcmp(mode, "w")) {
    if (fail_open) { errno = EACCES; return NULL; }
    if (fail_write) {
      temporary_file = fopen("/dev/full", mode);
      return temporary_file;
    }
    temporary_file = fopen(path, mode);
    return temporary_file;
  }
  return fopen(path, mode);
}
static int checked_fclose(FILE *file) {
  int is_temporary = file == temporary_file;
  int result = fclose(file);
  if (is_temporary) {
    temporary_file = NULL;
    if (fail_close) { errno = EIO; return EOF; }
  }
  return result;
}
static int checked_rename(const char *from, const char *to) {
  size_t len = strlen(from);
  if ((fail_backup && len >= 6 && !strcmp(from + len - 6, "status")) ||
      (fail_install && len >= 4 && !strcmp(from + len - 4, ".tmp")) ||
      (fail_restore && len >= 4 && !strcmp(from + len - 4, ".bak"))) {
    errno = EIO;
    return -1;
  }
  return rename(from, to);
}

#define fopen checked_fopen
#define fclose checked_fclose
#define rename checked_rename
#include "imap_status.c"
#undef fopen
#undef fclose
#undef rename

static void check_value(const char *path, unsigned int flags) {
  struct IMAPStatus loaded = {0};
  assert(IMAPStatusLoad(path, &loaded) == IMAP_STATUS_OK);
  assert(loaded.count == 1 && loaded.entries[0].localFlags == flags);
  IMAPStatusFree(&loaded);
}
int main(int argc, char **argv) {
  char path[512];
  struct IMAPStatusEntry entry = {1, 4, 1, 0, "123456789012.001,R"};
  struct IMAPStatus status = {0};
  assert(argc == 2);
  status.uidValidity = 123; status.entries = &entry; status.count = 1;
  strcpy(status.hostname, "mail");
  strcpy(status.username, "user");
  strcpy(status.mailbox, "INBOX");
  snprintf(path, sizeof(path), "%s/status", argv[1]);
  assert(IMAPStatusSave(path, &status));
  entry.localFlags = 9;
  fail_open = 1; assert(!IMAPStatusSave(path, &status)); fail_open = 0;
  check_value(path, 4);
  fail_write = 1; assert(!IMAPStatusSave(path, &status)); fail_write = 0;
  check_value(path, 4);
  fail_close = 1; assert(!IMAPStatusSave(path, &status)); fail_close = 0;
  check_value(path, 4);
  fail_backup = 1; assert(!IMAPStatusSave(path, &status)); fail_backup = 0;
  check_value(path, 4);
  fail_install = 1; assert(!IMAPStatusSave(path, &status)); fail_install = 0;
  check_value(path, 4);
  fail_install = fail_restore = 1;
  assert(!IMAPStatusSave(path, &status));
  fail_install = fail_restore = 0;
  check_value(path, 4);
  assert(IMAPStatusSave(path, &status));
  check_value(path, 9);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            source = root / "test.c"
            executable = root / "test"
            source.write_text(harness)
            subprocess.run([
                "cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                "-I", str(ROOT / "src/tcp"), "-I", str(ROOT / "src"),
                str(source), "-o", str(executable),
            ], check=True)
            subprocess.run([str(executable), tmp], check=True)


if __name__ == "__main__":
    unittest.main()
