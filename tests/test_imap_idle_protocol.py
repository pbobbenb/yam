"""Host tests for the IMAP IDLE response state machine."""

import pathlib
import subprocess
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


class IMAPIdleProtocolTest(unittest.TestCase):
    def test_idle_response_ordering_and_capabilities(self):
        header = (ROOT / "src/tcp/imap.h").read_text()
        types = header[header.index("enum IMAPIdlePhase"):header.index("// Feed complete CRLF")]
        source = (ROOT / "src/tcp/imap.c").read_text()
        protocol = source[source.index("BOOL InitIMAPIdle("):source.index("BOOL StartIMAPIdleExchange(")]
        capability = source[source.index("struct IMAPCapabilityData\n"):
                             source.index("static BOOL MoveIMAPDraftToTrash(")]
        harness = r'''
#include <assert.h>
#include <ctype.h>
#include <string.h>
#include <strings.h>
typedef int BOOL;
#define TRUE 1
#define FALSE 0
#define strnicmp strncasecmp
'''
        main = r'''
int main(void)
{
  struct IMAPIdleState state;
  struct IMAPCapabilityData caps = { 0 };

  assert(CollectIMAPCapabilities("* CAPABILITY IMAP4rev1 XIDLE IDLE=1 MOVE\r\n", &caps));
  assert(caps.moveSupported && !caps.idleSupported);
  assert(CollectIMAPCapabilities("* capability IMAP4rev1 idle UIDPLUS\r\n", &caps));
  assert(caps.idleSupported);

  assert(!InitIMAPIdle(&state, ""));
  assert(!InitIMAPIdle(&state, "A 1"));
  assert(!InitIMAPIdle(&state, "1234567890123456"));
  assert(InitIMAPIdle(&state, "A002"));
  assert(state.phase == IMAP_IDLE_WAIT_CONTINUATION && !state.syncNeeded);
  assert(!IMAPIdleDoneSent(&state));
  assert(HandleIMAPIdleResponse(&state, "* 4 EXISTS\r\n") == IMAP_IDLE_WAIT_CONTINUATION);
  assert(state.syncNeeded);
  assert(HandleIMAPIdleResponse(&state, "+ idling\r\n") == IMAP_IDLE_SEND_DONE);
  assert(HandleIMAPIdleResponse(&state, "* 1 EXPUNGE\r\n") == IMAP_IDLE_SEND_DONE);
  assert(IMAPIdleDoneSent(&state));
  assert(!IMAPIdleDoneSent(&state));
  assert(HandleIMAPIdleResponse(&state, "* 2 FETCH (FLAGS (\\Seen))\r\n") == IMAP_IDLE_WAIT_COMPLETION);
  assert(HandleIMAPIdleResponse(&state, "A002 OK idle terminated\r\n") == IMAP_IDLE_COMPLETE);
  assert(state.syncNeeded);

  assert(InitIMAPIdle(&state, "A003"));
  assert(StopIMAPIdle(&state) == IMAP_IDLE_WAIT_CONTINUATION);
  assert(HandleIMAPIdleResponse(&state, "* OK still here\r\n") == IMAP_IDLE_WAIT_CONTINUATION);
  assert(HandleIMAPIdleResponse(&state, "+\r\n") == IMAP_IDLE_SEND_DONE);
  assert(!state.syncNeeded && IMAPIdleDoneSent(&state));
  assert(HandleIMAPIdleResponse(&state, "* 1 FETCH (FLAGS (\\Seen))\r\n") == IMAP_IDLE_WAIT_COMPLETION);
  assert(state.syncNeeded);
  assert(HandleIMAPIdleResponse(&state, "A003 OK done\r\n") == IMAP_IDLE_COMPLETE);

  assert(InitIMAPIdle(&state, "A004"));
  assert(HandleIMAPIdleResponse(&state, "+ ready\r\n") == IMAP_IDLE_ACTIVE);
  assert(HandleIMAPIdleResponse(&state, "* 7 RECENT\r\n") == IMAP_IDLE_ACTIVE);
  assert(HandleIMAPIdleResponse(&state, "* 7 EXISTSX\r\n") == IMAP_IDLE_ACTIVE);
  assert(!state.syncNeeded);
  assert(HandleIMAPIdleResponse(&state, "* 8 EXISTS\r\n") == IMAP_IDLE_SEND_DONE);
  assert(IMAPIdleDoneSent(&state));
  assert(HandleIMAPIdleResponse(&state, "A004 NO failed\r\n") == IMAP_IDLE_REJECTED);
  assert(state.syncNeeded);

  assert(InitIMAPIdle(&state, "A005"));
  assert(HandleIMAPIdleResponse(&state, "A005 BAD unsupported\r\n") == IMAP_IDLE_REJECTED);
  assert(InitIMAPIdle(&state, "A005"));
  assert(HandleIMAPIdleResponse(&state, "A005 OK unexpected\r\n") == IMAP_IDLE_FAILED);
  assert(InitIMAPIdle(&state, "A005"));
  assert(HandleIMAPIdleResponse(&state, "+ ready\r\n") == IMAP_IDLE_ACTIVE);
  assert(HandleIMAPIdleResponse(&state, "* BYE closing\r\n") == IMAP_IDLE_FAILED);
  assert(InitIMAPIdle(&state, "A005"));
  assert(HandleIMAPIdleResponse(&state, "* 7 EXISTS\r") == IMAP_IDLE_FAILED);
  assert(InitIMAPIdle(&state, "A005"));
  assert(HandleIMAPIdleResponse(&state, "* 7 EXISTS\r\nA005 OK done\r\n") == IMAP_IDLE_FAILED);
  assert(InitIMAPIdle(&state, "A005"));
  assert(HandleIMAPIdleResponse(&state, "A006 OK wrong tag\r\n") == IMAP_IDLE_FAILED);
  assert(InitIMAPIdle(&state, "A005"));
  assert(HandleIMAPIdleResponse(&state, "+ ready\r\n") == IMAP_IDLE_ACTIVE);
  assert(StopIMAPIdle(&state) == IMAP_IDLE_SEND_DONE);
  assert(StopIMAPIdle(&state) == IMAP_IDLE_SEND_DONE);
  assert(HandleIMAPIdleResponse(&state, "A005 OK early\r\n") == IMAP_IDLE_FAILED);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "idle.c"
            executable = pathlib.Path(tmp) / "idle"
            path.write_text(harness + types + protocol + capability + main)
            subprocess.run(
                ["cc", "-std=gnu89", "-Wall", "-Wextra", "-Werror",
                 "-Wdeclaration-after-statement", str(path), "-o", str(executable)],
                check=True,
            )
            subprocess.run([str(executable)], check=True)


if __name__ == "__main__":
    unittest.main()
