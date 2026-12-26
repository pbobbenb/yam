"""Host checks for foreground and background connection accounting."""

import pathlib
import subprocess
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


class IMAPIdleAccountingTest(unittest.TestCase):
    def test_idle_checkbox_uses_localization_catalog(self):
        source = (ROOT / "src/mui/EmailServersConfigPage.c").read_text()
        catalog = (ROOT / "locale/YAM.pot").read_text()

        self.assertIn('MakeCheckGroup(&CH_IMAPIDLE, tr(MSG_CO_IMAP_IDLE))', source)
        self.assertNotIn('MakeCheckGroup(&CH_IMAPIDLE, "Use IMAP IDLE")', source)
        self.assertIn('msgctxt "MSG_CO_IMAP_IDLE (2603//)"', catalog)
        self.assertIn('msgid "Use IMAP IDLE"', catalog)

    def test_idle_connections_do_not_hide_foreground_activity(self):
        source = (ROOT / "src/tcp/Connection.c").read_text()
        start = source.index("static void ConnectionOpened(")
        implementation = source[start:source.index("/// ConnectToHost", start)]
        harness = r'''
#include <assert.h>
#include <stddef.h>
typedef int BOOL;
#define TRUE 1
#define FALSE 0
#define MUIM_YAMApplication_UpdateAppIcon 1
struct Connection { BOOL isConnected, isBackground; };
static struct {
  int activeConnections, backgroundConnections;
  void *connectionSemaphore, *App;
} global, *G = &global;
static int locked, updates;
static void ObtainSemaphore(void *sem) { (void)sem; assert(!locked); locked = 1; }
static void ReleaseSemaphore(void *sem) { (void)sem; assert(locked); locked = 0; }
static void PushMethodOnStack(void *app, int count, int method) {
  (void)app; assert(locked && count == 1 && method == MUIM_YAMApplication_UpdateAppIcon); updates++;
}
'''
        main = r'''
int main(void) {
  struct Connection idle1 = {0}, idle2 = {0}, first = {0}, second = {0};
  assert(!SetConnectionBackground(NULL) && !SetConnectionBackground(&idle1));
  ConnectionOpened(&idle1);
  assert(G->activeConnections == 1 && G->backgroundConnections == 0 && updates == 1);
  assert(SetConnectionBackground(&idle1) && SetConnectionBackground(&idle1));
  assert(G->activeConnections == 1 && G->backgroundConnections == 1 && updates == 2);
  ConnectionOpened(&idle2);
  assert(G->activeConnections == 2 && updates == 3);
  assert(SetConnectionBackground(&idle2));
  assert(G->backgroundConnections == 2 && updates == 4);
  ConnectionOpened(&first); ConnectionOpened(&second);
  assert(G->activeConnections == 4 && G->backgroundConnections == 2 && updates == 5);
  ConnectionClosed(&first);
  assert(G->activeConnections == 3 && G->backgroundConnections == 2 && updates == 5);
  ConnectionClosed(&idle1);
  assert(G->activeConnections == 2 && G->backgroundConnections == 1 && updates == 5);
  ConnectionClosed(&second);
  assert(G->activeConnections == 1 && G->backgroundConnections == 1 && updates == 6);
  ConnectionClosed(&idle2); ConnectionClosed(&idle2);
  assert(G->activeConnections == 0 && G->backgroundConnections == 0 && updates == 6);
  ConnectionOpened(&first); ConnectionClosed(&first);
  assert(G->activeConnections == 0 && G->backgroundConnections == 0 && updates == 8);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "accounting.c"
            executable = pathlib.Path(tmp) / "accounting"
            path.write_text(harness + implementation + main)
            subprocess.run(
                ["cc", "-std=gnu89", "-Wall", "-Wextra", "-Werror",
                 "-Wdeclaration-after-statement", str(path), "-o", str(executable)],
                check=True,
            )
            subprocess.run([str(executable)], check=True)


if __name__ == "__main__":
    unittest.main()
