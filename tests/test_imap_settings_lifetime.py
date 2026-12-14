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


if __name__ == "__main__":
    unittest.main()
