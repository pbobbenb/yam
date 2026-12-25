"""Host-side checks for the IMAP settings lifetime guard."""

import pathlib
import subprocess
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]
SOURCE = (ROOT / "src/mui/ConfigWindow.c").read_text()


def function_body(marker):
    start = SOURCE.index(marker)
    end = SOURCE.index("\n}", start) + 2
    return SOURCE[start:end]


class IMAPSettingsLifetimeTest(unittest.TestCase):
    def test_active_account_blocks_settings_replacement(self):
        helper = function_body("static BOOL IMAPSettingsInUse(void)")
        harness = r'''
#include <assert.h>
#include <stdio.h>
#define BOOL int
#define TRUE 1
#define FALSE 0
#define MSG_CO_IMAP_SETTINGS_IN_USE 1
#define tr(x) (x)
struct MailServerNode { struct MailServerNode *next; int useCount; };
struct Config { struct MailServerNode *imapServerList; };
static struct Config *CE;
static int errors;
#define IterateList(list, type, node) for ((node) = *(list); (node); (node) = (node)->next)
static void ER_NewError(int message) { assert(message == 1); errors++; }
'''
        main = r'''
int main(void) {
  struct MailServerNode second = { NULL, 0 };
  struct MailServerNode first = { &second, 0 };
  struct Config config = { &first };
  assert(!IMAPSettingsInUse());
  CE = &config;
  assert(!IMAPSettingsInUse() && errors == 0);
  second.useCount = 1;
  assert(IMAPSettingsInUse() && errors == 1);
  second.useCount = 0;
  assert(!IMAPSettingsInUse() && errors == 1);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "check.c"
            executable = pathlib.Path(tmp) / "check"
            path.write_text(harness + helper + main)
            subprocess.run(
                ["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                 str(path), "-o", str(executable)], check=True,
            )
            subprocess.run([str(executable)], check=True)

    def test_config_operations_check_guard_before_replacing_settings(self):
        operations = {
            "OpenConfig": "LoadConfig(CE",
            "SaveConfigAs": "ValidateConfig(CE",
            "ResetToDefault": "SetDefaultConfig(CE",
            "LastSaved": "LoadConfig(CE",
            "Restore": "ClearConfig(CE",
            "Close": "FreeConfig(CE",
        }
        for method, mutation in operations.items():
            with self.subTest(method=method):
                body = function_body("\nDECLARE(" + method + ")")
                self.assertLess(body.index("IMAPSettingsInUse()"), body.index(mutation))
                self.assertLess(body.index("OtherServerSettingsInUse()"), body.index(mutation))

    def test_active_pop_and_smtp_tests_block_settings_replacement(self):
        helper = function_body("static BOOL OtherServerSettingsInUse(void)")
        harness = r'''
#include <assert.h>
#include <stddef.h>
#define BOOL int
#define TRUE 1
#define FALSE 0
#define MSG_CO_CONFIG_IS_LOCKED 1
#define tr(x) (x)
struct MailServerNode { struct MailServerNode *next; int useCount; };
struct Config { struct MailServerNode *pop3ServerList, *smtpServerList; };
static struct Config *CE;
static int errors;
#define IterateList(list, type, node) for ((node) = *(list); (node); (node) = (node)->next)
static void ER_NewError(int message) { assert(message == 1); errors++; }
'''
        main = r'''
int main(void) {
  struct MailServerNode pop = {NULL, 0}, smtp = {NULL, 0};
  struct Config config = {&pop, &smtp};
  assert(!OtherServerSettingsInUse());
  CE = &config;
  assert(!OtherServerSettingsInUse());
  pop.useCount = 1;
  assert(OtherServerSettingsInUse() && errors == 1);
  pop.useCount = 0; smtp.useCount = 1;
  assert(OtherServerSettingsInUse() && errors == 2);
  smtp.useCount = 0;
  assert(!OtherServerSettingsInUse());
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "check-servers.c"
            executable = pathlib.Path(tmp) / "check-servers"
            path.write_text(harness + helper + main)
            subprocess.run(
                ["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                 str(path), "-o", str(executable)], check=True,
            )
            subprocess.run([str(executable)], check=True)


if __name__ == "__main__":
    unittest.main()
