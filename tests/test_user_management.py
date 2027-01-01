"""Host-side checks for the user management save flow."""

import pathlib
import subprocess
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


class UserManagementTest(unittest.TestCase):
    def test_initial_user_name_is_applied_once_and_persisted(self):
        source = (ROOT / "src/YAM_US.c").read_text()
        start = source.index("static void US_ApplyInitialIdentityNameInternal(")
        helper = source[start:source.index("\n///\n/// US_Login", start)]
        self.assertIn("user->NamePending = isFlagSet(flags, UFLAG_NAME_PENDING);", source)
        self.assertIn("setFlag(flags, UFLAG_NAME_PENDING);", source)
        self.assertIn("user->NamePending = TRUE;", source)
        start = source.index("HOOKPROTONHNONP(US_PutUSEntryFunc")
        edit = source[start:source.index("MakeStaticHook(US_PutUSEntryHook", start)]
        self.assertIn("if(strcmp(user->Name, name) != 0)\n      user->NamePending = FALSE;", edit)
        config = (ROOT / "src/mui/ConfigWindow.c").read_text()
        start = config.index("DECLARE(Close) //")
        close = config[start:]
        self.assertLess(close.index("if(msg->how != MUIV_ConfigWindow_Close_Cancel)"),
                        close.index("US_ApplyInitialIdentityName();"))
        utilities = (ROOT / "src/YAM_UT.c").read_text()
        start = utilities.index("char *TrimStart(")
        trim = utilities[start:utilities.index("\n///\n/// MyStrChr", start)]
        harness = r'''
#include <assert.h>
#include <ctype.h>
#include <string.h>
#include <strings.h>
typedef int BOOL;
#define FALSE 0
#define TRUE 1
#define SIZE_REALNAME 40
#define ENTER() ((void)0)
#define RETURN(x) ((void)(x))
#define DBF_CONFIG 0
#define stricmp strcasecmp
static int warnings;
#define W(...) (warnings++)
struct User { int ID, NamePending; char Name[SIZE_REALNAME]; };
struct UserIdentityNode { char realname[SIZE_REALNAME]; int incomingType; };
struct Globals { struct { int Num, CurrentID; struct User User[3]; } Users; void *US; };
struct Config { int userIdentityList; };
static struct Globals globals, *G = &globals;
static struct Config config, *C = &config;
static struct UserIdentityNode identity;
static int identity_present = 1, saved, save_ok = 1;
static struct User *US_GetCurrentUser(void) {
  int i;
  for(i = 0; i < G->Users.Num; i++)
    if(G->Users.User[i].ID == G->Users.CurrentID) return &G->Users.User[i];
  return NULL;
}
static struct UserIdentityNode *GetUserIdentity(int *list, int num, BOOL active) {
  (void)list; (void)num; (void)active;
  return identity_present ? &identity : NULL;
}
static BOOL US_SaveUsers(void) { saved++; return save_ok; }
static size_t test_strlcpy(char *dst, const char *src, size_t size) {
  size_t len = strlen(src), n = len < size - 1 ? len : size - 1;
  memcpy(dst, src, n); dst[n] = 0; return len;
}
#define strlcpy test_strlcpy
'''
        main = r'''
int main(void) {
  struct User *user = &G->Users.User[0];
  G->Users.Num = 1; G->Users.CurrentID = 10;
  user->ID = 10; user->NamePending = TRUE;
  strcpy(user->Name, "John Doe");
  identity_present = 0; US_ApplyInitialIdentityName();
  identity_present = 1; US_ApplyInitialIdentityName();
  assert(!strcmp(user->Name, "John Doe") && !saved);
  strcpy(identity.realname, "Alice Example");
  identity.incomingType = 1;
  save_ok = 0; US_ApplyInitialIdentityName();
  assert(user->NamePending && !strcmp(user->Name, "John Doe") && saved == 1);
  save_ok = 1; US_ApplyInitialIdentityName();
  assert(!user->NamePending && !strcmp(user->Name, "Alice Example") && saved == 2);
  strcpy(identity.realname, "Different"); US_ApplyInitialIdentityName();
  assert(!strcmp(user->Name, "Alice Example") && saved == 2);
  user->NamePending = TRUE; strcpy(user->Name, "John Doe");
  G->Users.Num = 2; G->Users.User[1].ID = 20;
  strcpy(G->Users.User[1].Name, "different");
  US_ApplyInitialIdentityName();
  assert(warnings == 1 && user->NamePending && saved == 2);
  G->Users.Num = 1; G->US = user;
  identity.incomingType = 2;
  US_ApplyInitialIdentityName();
  assert(user->NamePending && saved == 2);
  US_ApplyInitialIdentityNameInternal(TRUE);
  assert(!user->NamePending && !strcmp(user->Name, "Different") && saved == 3);
  G->Users.CurrentID = 999;
  US_ApplyInitialIdentityName();
  assert(saved == 3);
  G->Users.CurrentID = 10; G->US = NULL;
  user->NamePending = TRUE; strcpy(user->Name, "John Doe");
  strcpy(identity.realname, "  \t  ");
  US_ApplyInitialIdentityName();
  assert(user->NamePending && !strcmp(user->Name, "John Doe") && saved == 3);
  strcpy(identity.realname, " Alice\nExample ");
  US_ApplyInitialIdentityName();
  assert(user->NamePending && saved == 3);
  strcpy(identity.realname, "  \xc3\x85sa Longname Middle Lastname 123  ");
  US_ApplyInitialIdentityName();
  assert(!user->NamePending &&
         !strcmp(user->Name, "\xc3\x85sa Longname Middle Lastname 123") && saved == 4);
  {
    char empty[] = "";
    char extended[] = "\xc3\x85sa";
    assert(!strcmp(Trim(empty), ""));
    assert(!strcmp(Trim(extended), "\xc3\x85sa"));
  }
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "initial-user.c"
            executable = pathlib.Path(tmp) / "initial-user"
            path.write_text(harness + trim + helper + main)
            subprocess.run(
                ["cc", "-std=gnu89", "-Wall", "-Wextra", "-Werror",
                 str(path), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True)

    def test_new_user_button_states(self):
        source = (ROOT / "src/YAM_US.c").read_text()
        start = source.index("static void US_UpdateAddButton(void)")
        end = source.index("\n///", start)
        helper = source[start:end]
        harness = r'''
#include <assert.h>
#include <stddef.h>
typedef int BOOL;
#define TRUE 1
#define FALSE 0
#define MAXUSERS 3
#define MUIM_NList_GetEntry 1
#define MUIV_NList_GetEntry_Active 0
#define MUIA_ShowMe 2
#define MUIA_Disabled 3
#define MUIA_NList_Entries 4
typedef struct Object { int visible, disabled, count; } Object;
struct User { BOOL IsNew; char Name[16], MailDir[16]; };
struct US_GUIData { Object *LV_USERS, *BT_ADD, *BT_SAVE; };
struct Window { struct US_GUIData GUI; };
struct Globals { struct Window *US; } globals, *G = &globals;
static struct User *selected;
static void DoMethod(Object *list, int method, int index, struct User **user) {
  (void)list; (void)method; (void)index; *user = selected;
}
static void set(Object *obj, int attr, int value) {
  if(attr == MUIA_ShowMe) obj->visible = value;
  else if(attr == MUIA_Disabled) obj->disabled = value;
}
static int xget(Object *obj, int attr) { (void)attr; return obj->count; }
'''
        main = r'''
int main(void) {
  Object list = {0, 0, 1}, add = {0}, save = {0};
  struct Window window = {{&list, &add, &save}};
  struct User existing = {0, "existing", "mail"};
  struct User user = {1, "", ""};
  G->US = &window;
  selected = &existing; US_UpdateAddButton();
  assert(add.visible && !add.disabled && !save.visible);
  selected = &user; US_UpdateAddButton();
  assert(add.visible && add.disabled && !save.visible);
  user.Name[0] = 'u'; US_UpdateAddButton();
  assert(add.visible && add.disabled && !save.visible);
  user.MailDir[0] = 'm'; list.count = MAXUSERS; US_UpdateAddButton();
  assert(!add.visible && save.visible);
  user.Name[0] = 0; US_UpdateAddButton();
  assert(add.visible && add.disabled && !save.visible);
  selected = &existing; US_UpdateAddButton();
  assert(add.visible && add.disabled && !save.visible);
  selected = NULL; list.count = 1; US_UpdateAddButton();
  assert(add.visible && !add.disabled && !save.visible);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "user-button.c"
            executable = pathlib.Path(tmp) / "user-button"
            path.write_text(harness + helper + main)
            subprocess.run(
                ["cc", "-std=gnu89", "-Wall", "-Wextra", "-Werror",
                 str(path), "-o", str(executable)],
                check=True,
            )
            subprocess.run([str(executable)], check=True)

    def test_save_uses_existing_validation_and_closes_only_on_success(self):
        source = (ROOT / "src/YAM_US.c").read_text()
        self.assertIn("MakeButton(tr(MSG_CO_Save))", source)
        self.assertRegex(source, r"GUI\.BT_SAVE,\s*MUIM_Notify.*&US_CloseHook")
        self.assertIn("if(US_SaveUserList())\n  {\n    DisposeModulePush(&G->US);", source)
        self.assertIn("result = US_SaveUsers();", source)
        self.assertIn("G->Users.User[i].IsNew = FALSE;", source)
        self.assertIn("user.ID = GetUniqueID();", source)
        for hook in ("US_GetUSEntryFunc", "US_PutUSEntryFunc"):
            start = source.index("HOOKPROTONHNONP(" + hook)
            end = source.index("MakeStaticHook(", start)
            self.assertIn("US_UpdateAddButton();", source[start:end])

    def test_user_database_write_errors_are_reported(self):
        source = (ROOT / "src/YAM_US.c").read_text()
        start = source.index("static BOOL US_SaveUsers(void)")
        end = source.index("\n///", start)
        helper = source[start:end]
        harness = r'''
#include <assert.h>
#include <stddef.h>
typedef int BOOL;
typedef int FILE;
#define TRUE 1
#define FALSE 0
#define UFLAG_LIMITED_USER 4
#define UFLAG_NAME_PENDING 8
#define UFLAG_USE_GLOBAL_ADDRESSBOOK 2
#define UFLAG_USE_GLOBAL_DICTIONARY 1
#define LF_VERBOSE 0
#define MSG_LOG_SavingUsers 0
#define MSG_ER_CantCreateFile 1
#define ENTER() ((void)0)
#define RETURN(x) ((void)(x))
#define tr(x) (x)
#define setFlag(flags, bit) ((flags) |= (bit))
struct User { int Limited, UseAddr, UseDict, NamePending; char Name[16], MailDir[16], Password[16]; };
struct Globals { struct { int Num; struct User User[2]; } Users; } globals, *G = &globals;
static int open_fail, write_fail, close_fail, errors, logs;
static FILE stream;
static FILE *fopen(const char *name, const char *mode) {
  (void)name; (void)mode; return open_fail ? NULL : &stream;
}
static int fputs(const char *s, FILE *file) { (void)s; (void)file; return 0; }
static int fprintf(FILE *file, const char *fmt, ...) { (void)file; (void)fmt; return 0; }
static int ferror(FILE *file) { (void)file; return write_fail; }
static int fclose(FILE *file) { (void)file; return close_fail; }
static const char *Encrypt(const char *s) { return s; }
static void AppendToLogfile(int level, int code, int msg) {
  (void)level; (void)code; (void)msg; logs++;
}
static void ER_NewError(int msg, const char *name) { (void)msg; (void)name; errors++; }
'''
        main = r'''
int main(void) {
  G->Users.Num = 1;
  G->Users.User[0].Name[0] = 'u';
  assert(US_SaveUsers() && logs == 1 && errors == 0);
  open_fail = 1; assert(!US_SaveUsers() && errors == 1); open_fail = 0;
  write_fail = 1; assert(!US_SaveUsers() && errors == 2); write_fail = 0;
  close_fail = 1; assert(!US_SaveUsers() && errors == 3);
  assert(logs == 1);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "save-users.c"
            executable = pathlib.Path(tmp) / "save-users"
            path.write_text(harness + helper + main)
            subprocess.run(
                ["cc", "-std=gnu89", "-Wall", "-Wextra", "-Werror",
                 "-fno-builtin", str(path), "-o", str(executable)],
                check=True,
            )
            subprocess.run([str(executable)], check=True)


if __name__ == "__main__":
    unittest.main()
