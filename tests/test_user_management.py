"""Host-side checks for the user management save flow."""

import pathlib
import subprocess
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


class UserManagementTest(unittest.TestCase):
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
        self.assertIn("if(US_SaveUserList())\n    DisposeModulePush(&G->US);", source)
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
#define UFLAG_USE_GLOBAL_ADDRESSBOOK 2
#define UFLAG_USE_GLOBAL_DICTIONARY 1
#define LF_VERBOSE 0
#define MSG_LOG_SavingUsers 0
#define MSG_ER_CantCreateFile 1
#define ENTER() ((void)0)
#define RETURN(x) ((void)(x))
#define tr(x) (x)
#define setFlag(flags, bit) ((flags) |= (bit))
struct User { int Limited, UseAddr, UseDict; char Name[16], MailDir[16], Password[16]; };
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
