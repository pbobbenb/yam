"""Check account-qualified folder labels without changing folder identities."""

import pathlib
import subprocess
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


class FolderRequestAccountLabelsTest(unittest.TestCase):
    def test_setup_preview_shows_selected_account_without_changing_folder(self):
        source = (ROOT / "src/mui/IdentitiesConfigPage.c").read_text()
        start = source.index("static void SetIMAPFolderPreview(")
        helper = source[start:source.index("/// DECLARE(IdentityToGUI)", start)]
        harness = r'''
#include <assert.h>
#include <stdio.h>
#include <string.h>
#define SIZE_PATHFILE 256
#define MUIA_FolderRequestPopup_PreviewName 1
#define IsStrEmpty(s) ((s)[0] == '\0')
typedef struct { char label[SIZE_PATHFILE]; int folderID; } Object;
struct MailServerNode { const char *description, *hostname; };
static void set(Object *o, int attr, const char *label) {
  assert(attr == MUIA_FolderRequestPopup_PreviewName);
  snprintf(o->label, sizeof(o->label), "%s", label);
}
'''
        main = r'''
int main(void) {
  struct MailServerNode first = {"Personal", "imap.example"}, second = {"", "work.example"};
  Object drafts = {"old", 7}, sent = {"old", 8};
  SetIMAPFolderPreview(&drafts, &first, "Drafts");
  SetIMAPFolderPreview(&sent, &second, "Sent");
  assert(!strcmp(drafts.label, "Personal / Drafts") && drafts.folderID == 7);
  assert(!strcmp(sent.label, "work.example / Sent") && sent.folderID == 8);
  SetIMAPFolderPreview(&drafts, &second, NULL);
  SetIMAPFolderPreview(&sent, NULL, "Sent");
  assert(!strcmp(drafts.label, "Personal / Drafts") && !strcmp(sent.label, "work.example / Sent"));
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "preview.c"
            executable = pathlib.Path(tmp) / "preview"
            path.write_text(harness + helper + main)
            subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                            str(path), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True)

    def test_account_labels_are_display_only_and_opt_in(self):
        source = (ROOT / "src/mui/FolderRequestPopup.c").read_text()
        start = source.index("static void BuildFolderDisplayString(")
        helper = source[start:source.index("/* Hooks */", start)]
        harness = r'''
#include <assert.h>
#include <stdio.h>
#include <string.h>
typedef int BOOL;
#define SIZE_PATHFILE 128
#define SIZE_NAME 64
#define MSG_FO_LOCAL_FOLDERS 1
#define tr(x) "Lokala mappar"
#define IsStrEmpty(s) ((s)[0] == '\0')
struct MailServerNode {
  struct MailServerNode *next;
  int id;
  const char *description, *hostname;
};
struct Folder { int ID; char Name[64], imapMailbox[64], imapAccountKey[64]; };
struct Data { char folderPath[256]; BOOL showAccount; };
static struct { struct MailServerNode *imapServerList; } config, *C = &config;
#define IterateList(list, type, node) for(node = *(list); node; node = node->next)
static void BuildIMAPFolderNames(const struct MailServerNode *server, const char *mailbox,
                                 char *key, size_t size, char *name, size_t nameSize) {
  (void)mailbox; (void)name; (void)nameSize;
  snprintf(key, size, "account-%d", server->id);
}
static void BuildFolderPathString(struct Data *data, const struct Folder *folder) {
  snprintf(data->folderPath, sizeof(data->folderPath), "Existing group / %s", folder->Name);
}
'''
        main = r'''
int main(void) {
  struct MailServerNode second = {NULL, 2, "Work", "work.example"},
                        first = {&second, 1, "Bobben", "imap.example"};
  struct Folder folder = {7, "Skickat", "Sent", "account-1"}, original = folder;
  struct Data data = {{0}, 1};
  C->imapServerList = &first;
  BuildFolderDisplayString(&data, &folder);
  assert(!strcmp(data.folderPath, "Bobben / Skickat"));
  assert(!memcmp(&folder, &original, sizeof(folder)));
  strcpy(folder.imapAccountKey, "account-2");
  BuildFolderDisplayString(&data, &folder);
  assert(!strcmp(data.folderPath, "Work / Skickat"));
  second.description = "";
  BuildFolderDisplayString(&data, &folder);
  assert(!strcmp(data.folderPath, "work.example / Skickat"));
  first.next = NULL;
  strcpy(folder.imapAccountKey, "account-1");
  strcpy(folder.Name, "Utkast"); strcpy(folder.imapMailbox, "Drafts");
  BuildFolderDisplayString(&data, &folder);
  assert(!strcmp(data.folderPath, "Bobben / Utkast"));
  folder.imapMailbox[0] = '\0';
  BuildFolderDisplayString(&data, &folder);
  assert(!strcmp(data.folderPath, "Lokala mappar / Utkast"));
  data.showAccount = 0;
  BuildFolderDisplayString(&data, &folder);
  assert(!strcmp(data.folderPath, "Existing group / Utkast"));
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "labels.c"
            executable = pathlib.Path(tmp) / "labels"
            path.write_text(harness + helper + main)
            subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                            str(path), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True)

        self.assertIn('data->folder->Name : ""', source)
        self.assertIn("BuildFolderDisplayString(data, folder);", source)
        self.assertIn("BuildFolderDisplayString(data, data->folder);", source)
        ui = (ROOT / "src/mui/IdentitiesConfigPage.c").read_text()
        for widget in ("PO_IDENTITY_POP_SENTFOLDER", "PO_IDENTITY_DRAFTFOLDER",
                       "PO_IDENTITY_ALTSENTFOLDER"):
            start = ui.index(widget + " = FolderRequestPopupObject")
            self.assertIn("MUIA_FolderRequestPopup_ShowAccount, TRUE",
                          ui[start:ui.index("End,", start)])


if __name__ == "__main__":
    unittest.main()
