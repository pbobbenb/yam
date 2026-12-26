"""Tests for the saved, not-yet-active identity draft folder choice."""

import pathlib
import subprocess
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


class IdentityDraftFolderTest(unittest.TestCase):
    def test_selection_rejects_wrong_account_and_preserves_identity(self):
        source = (ROOT / "src/mui/IdentitiesConfigPage.c").read_text()
        start = source.index("\nDECLARE(DraftFolderChanged)\n") + 1
        end = source.index("\n///", start)
        helper = source[start:end]
        harness = r'''
#include <assert.h>
#include <string.h>
typedef struct Object { int id; } Object;
struct UserIdentityNode { int incomingType, incomingServerID, draftFolderID; };
struct MailServerNode { int id; };
struct Folder { int group; char imapMailbox[32], imapAccountKey[32]; };
struct Config { int imapServerList; } config, *CE = &config;
struct Globals { int folders; } globals, *G = &globals;
struct Data { Object *LV_IDENTITY, *PO_IDENTITY_DRAFTFOLDER; } state, *data = &state;
static struct UserIdentityNode *identity;
static struct MailServerNode server = {7};
static struct Folder good = {0, "Drafts", "account"}, wrong = {0, "Drafts", "other"};
static struct Folder group = {1, "Drafts", "account"}, local = {0, "", "account"};
static int errors;
#define MST_IMAP 1
#define SIZE_PATHFILE 128
#define SIZE_NAME 64
#define MUIM_NList_GetEntry 1
#define MUIV_NList_GetEntry_Active 0
#define MUIA_FolderRequestPopup_FolderID 2
#define MSG_CO_IMAP_FOLDER_WRONG_ACCOUNT 3
#define GETDATA ((void)0)
#define DECLARE(name) static int name(void)
#define tr(x) (x)
#define isGroupFolder(f) ((f)->group)
static void DoMethod(Object *obj, int method, int index, struct UserIdentityNode **out) {
  (void)obj; (void)method; (void)index; *out = identity;
}
static struct MailServerNode *FindIncomingServer(int *list, int id) {
  (void)list; return id == server.id ? &server : 0;
}
static int xget(Object *obj, int attr) { (void)attr; return obj->id; }
static void nnset(Object *obj, int attr, int value) { (void)attr; obj->id = value; }
static struct Folder *FindFolderByID(int list, int id) {
  (void)list;
  return id == 1 ? &good : id == 2 ? &wrong : id == 3 ? &group : id == 4 ? &local : 0;
}
static void BuildIMAPFolderNames(struct MailServerNode *s, const char *mailbox,
                                 char *key, int ks, char *name, int ns) {
  (void)s; (void)mailbox; (void)ks; (void)ns; strcpy(key, "account"); name[0] = 0;
}
static void ER_NewError(int msg) { (void)msg; errors++; }
'''
        main = r'''
int main(void) {
  Object list = {0}, popup = {1};
  struct UserIdentityNode one = {MST_IMAP, 7, 0}, two = {MST_IMAP, 7, 0};
  state.LV_IDENTITY = &list; state.PO_IDENTITY_DRAFTFOLDER = &popup;
  identity = &one; DraftFolderChanged(); assert(one.draftFolderID == 1);
  popup.id = 2; DraftFolderChanged(); assert(one.draftFolderID == 1 && popup.id == 1 && errors == 1);
  popup.id = 3; DraftFolderChanged(); assert(popup.id == 1 && errors == 2);
  popup.id = 4; DraftFolderChanged(); assert(popup.id == 1 && errors == 3);
  popup.id = 8; DraftFolderChanged(); assert(popup.id == 1 && errors == 4);
  identity = &two; popup.id = 1; DraftFolderChanged(); assert(two.draftFolderID == 1);
  two.incomingServerID = 8; popup.id = 2; DraftFolderChanged(); assert(popup.id == 1 && errors == 5);
  two.incomingType = 0; popup.id = 2; DraftFolderChanged(); assert(two.draftFolderID == 1);
  identity = 0; DraftFolderChanged(); assert(errors == 5);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "draft-folder.c"
            executable = pathlib.Path(tmp) / "draft-folder"
            path.write_text(harness + helper + main)
            subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                            str(path), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True)

    def test_ui_and_persistence(self):
        ui = (ROOT / "src/mui/IdentitiesConfigPage.c").read_text()
        config = (ROOT / "src/Config.c").read_text()
        identity = (ROOT / "src/UserIdentity.c").read_text()
        start = ui.index("Child, CH_IDENTITY_UPLOADDRAFTMAIL = MakeCheck")
        end = ui.index("Child, CH_IDENTITY_UPLOADSENTMAIL = MakeCheck", start)
        self.assertIn("PO_IDENTITY_DRAFTFOLDER = FolderRequestPopupObject", ui[start:end])
        self.assertIn("MSG_CO_IDENTITY_DRAFT_FOLDER_PENDING", ui[start:end])
        self.assertIn("MUIA_FolderRequestPopup_FolderID, uin->draftFolderID", ui)
        self.assertIn("METHOD(DraftFolderChanged)", ui)
        self.assertIn('stricmp(q, "DraftFolderID") == 0', config)
        self.assertRegex(config, r'ID%02d\.DraftFolderID\s+= %08x\\n", i, uin->draftFolderID')
        self.assertIn("uin1->draftFolderID != uin2->draftFolderID", identity)
        for name in ("YAM.pot", "swedish.po"):
            catalog = (ROOT / "locale" / name).read_text()
            self.assertRegex(catalog, r'msgctxt "MSG_CO_IDENTITY_DRAFT_FOLDER_PENDING '
                                      r'\(2651//\)"\s+msgid "Draft folder selection is saved but not used yet."')

    def test_preference_round_trip_and_missing_default(self):
        config = (ROOT / "src/Config.c").read_text()
        parser = next(line for line in config.splitlines() if 'stricmp(q, "DraftFolderID")' in line)
        writer = next(line for line in config.splitlines() if 'ID%02d.DraftFolderID' in line)
        program = r'''
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#define stricmp strcasecmp
struct UserIdentityNode { unsigned int draftFolderID; };
static void parse(struct UserIdentityNode *uin, const char *q, const char *value) {
  if(0) {}
''' + parser + r'''
}
static void save(struct UserIdentityNode *uin, FILE *fh) {
  int i = 0;
''' + writer + r'''
}
int main(void) {
  struct UserIdentityNode original = {0x1234abcd}, loaded = {0};
  char line[128], *value;
  FILE *fh = tmpfile(); assert(fh);
  assert(loaded.draftFolderID == 0);
  save(&original, fh); rewind(fh);
  assert(fgets(line, sizeof(line), fh));
  value = strchr(line, '='); assert(value); value++;
  parse(&loaded, "DraftFolderID", value);
  assert(loaded.draftFolderID == original.draftFolderID);
  fclose(fh);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "draft-preference.c"
            executable = pathlib.Path(tmp) / "draft-preference"
            path.write_text(program)
            subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                            str(path), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True)


if __name__ == "__main__":
    unittest.main()
