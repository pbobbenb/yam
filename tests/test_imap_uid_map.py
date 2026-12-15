"""Host checks for IMAP UID-to-message status mappings."""

import pathlib
import subprocess
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


class IMAPUIDMapTest(unittest.TestCase):
    def test_uid_mapping_persistence_and_status_flag_conversion(self):
        source = (ROOT / "src/tcp/imap.c").read_text()
        start = source.index("static struct IMAPUIDMapping *FindIMAPUIDMapping(")
        end = source.index("///\n// create or find the local folder", start)
        implementation = source[start:end]
        harness = r'''
#include <assert.h>
#include <ctype.h>
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef int BOOL;
#define TRUE 1
#define FALSE 0
#define DOSFALSE 0
#define SIZE_PATHFILE 256
#define SFLAG_READ 1
#define SFLAG_NEW 2
#define SFLAG_REPLIED 4
#define SFLAG_MARKED 8
#define IMAP_UID_MAP_FILE ".imap-uid-map"
#define IMAP_UID_MAP_BACKUP ".imap-uid-map.bak"
#define IMAP_UID_MAP_TEMP ".imap-uid-map.tmp"
struct IMAPUIDMapping {
  struct IMAPUIDMapping *next;
  unsigned long uid;
  unsigned int flags;
  char filenameKey[18];
};
struct IMAPSyncState {
  struct IMAPUIDMapping *uidMappings;
  BOOL uidMapAvailable, uidMapDirty, uidMapRebuilding;
};
struct Folder { char Fullpath[SIZE_PATHFILE]; };
struct Mail { unsigned int sflags; };
static size_t strlcpy(char *dst, const char *src, size_t size) {
  size_t len = strlen(src), n = len < size - 1 ? len : size - 1;
  memcpy(dst, src, n); dst[n] = 0; return len;
}
static void AddPath(char *out, const char *dir, const char *name, size_t size) {
  if (dir[0]) snprintf(out, size, "%s/%s", dir, name);
  else snprintf(out, size, "%s", name);
}
static BOOL FileExists(const char *path) {
  FILE *fh = fopen(path, "rb"); if (fh) { fclose(fh); return TRUE; } return FALSE;
}
static int Rename(const char *old, const char *new) { return rename(old, new) == 0; }
static int DeleteFile(const char *path) { return remove(path) == 0; }
static void MA_ChangeMailStatusFromIMAP(struct Mail *mail, int add, int clear) {
  mail->sflags = (mail->sflags | (unsigned int)add) & ~(unsigned int)clear;
}
'''
        main = r'''
int main(void) {
  struct Folder folder = { "" };
  struct IMAPSyncState state = {0}, loaded = {0};
  struct IMAPUIDMapping *mapping;
  struct Mail mail = { SFLAG_NEW | SFLAG_READ | SFLAG_REPLIED | SFLAG_MARKED };
  FILE *fh;
  assert(LoadIMAPUIDMap(&folder, &state) && !state.uidMapAvailable);
  assert(SetIMAPUIDMapping(&state, 42, "12345678901234567", 5));
  assert(!SetIMAPUIDMapping(&state, 0, "12345678901234567", 5));
  assert(!SetIMAPUIDMapping(&state, 43, "short", 0));
  assert(!SetIMAPUIDMapping(&state, 43, "12345678901234567", 8));
  assert(SaveIMAPUIDMap(&folder, &state));
  assert(LoadIMAPUIDMap(&folder, &loaded) && loaded.uidMapAvailable && !loaded.uidMapRebuilding);
  mapping = FindIMAPUIDMapping(&loaded, 42);
  assert(mapping && mapping->flags == 5 && !strcmp(mapping->filenameKey, "12345678901234567"));
  assert(SetIMAPUIDMapping(&loaded, 42, "12345678901234567", 5) && !loaded.uidMapDirty);
  assert(GetIMAPStatusFlags(SFLAG_READ | SFLAG_REPLIED | SFLAG_MARKED) == 7);
  SetYAMStatusFromIMAPFlags(&mail, 1);
  assert((mail.sflags & SFLAG_READ) && !(mail.sflags & SFLAG_NEW) &&
         !(mail.sflags & SFLAG_REPLIED) && !(mail.sflags & SFLAG_MARKED));
  SetYAMStatusFromIMAPFlags(&mail, 0);
  assert(!(mail.sflags & SFLAG_READ));
  FreeIMAPUIDMappings(&loaded);
  state.uidMapRebuilding = TRUE;
  assert(SaveIMAPUIDMap(&folder, &state));
  assert(LoadIMAPUIDMap(&folder, &loaded) && loaded.uidMapAvailable && loaded.uidMapRebuilding);
  assert(FindIMAPUIDMapping(&loaded, 42));
  FreeIMAPUIDMappings(&loaded);
  state.uidMapRebuilding = FALSE;
  assert(SaveIMAPUIDMap(&folder, &state));
  assert(LoadIMAPUIDMap(&folder, &loaded) && loaded.uidMapAvailable && !loaded.uidMapRebuilding);
  FreeIMAPUIDMappings(&loaded);
  fh = fopen(IMAP_UID_MAP_FILE, "w"); assert(fh);
  fputs("YAM-IMAP-UID-MAP 1\nUID=-1,File=12345678901234567,Flags=0\n", fh);
  fclose(fh);
  assert(!LoadIMAPUIDMap(&folder, &loaded) && loaded.uidMappings == NULL &&
         !loaded.uidMapAvailable);
  FreeIMAPUIDMappings(&state);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "test.c"
            executable = pathlib.Path(tmp) / "test"
            path.write_text(harness + implementation + main)
            subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                            str(path), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], cwd=tmp, check=True)


if __name__ == "__main__":
    unittest.main()
