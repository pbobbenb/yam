"""Host checks for authenticated IMAP IDLE Inbox setup."""

import pathlib
import subprocess
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


class IMAPIdleConnectTest(unittest.TestCase):
    def test_private_server_lifetime(self):
        source = (ROOT / "src/tcp/Connection.c").read_text()
        implementation = source[source.index("void DeleteConnection(struct Connection *conn)"):
                                source.index("/// CheckSingleInterface")]
        harness = r'''
#include <assert.h>
#include <stdlib.h>
#include <string.h>
typedef int BOOL;
#define TRUE 1
#define FALSE 0
#define ENTER() ((void)0)
#define LEAVE() ((void)0)
#define DROPINTERFACE(x) ((void)0)
#define DBF_NET 0
#define E(...) ((void)0)
#define isIMAPServer(s) ((s)->imap)
struct MailServerNode { int imap; char password[16], description[16]; };
struct Connection {
  int isConnected, ownedServerSocketTimeout;
  struct MailServerNode *server, *ownedServer;
  void *socketBase, *sendBuffer, *receiveBuffer;
};
static struct { int SocketTimeout; } config = {42}, *C = &config;
static int failClone, deleted, disconnected;
static struct MailServerNode *CloneMailServer(const struct MailServerNode *server) {
  struct MailServerNode *copy;
  if(failClone) return NULL;
  copy = malloc(sizeof(*copy)); assert(copy); *copy = *server; return copy;
}
static void DeleteMailServer(struct MailServerNode *server) { deleted++; free(server); }
static void DisconnectFromHost(struct Connection *conn) {
  assert(conn->server == conn->ownedServer); disconnected++;
}
static void CloseLibrary(void *base) { (void)base; }
'''
        main = r'''
int main(void) {
  struct MailServerNode server = {1, "secret", "original"};
  struct Connection *conn = calloc(1, sizeof(*conn));
  assert(conn);
  conn->isConnected = 1; conn->server = &server;
  failClone = 1;
  assert(!SnapshotIMAPConnectionServer(conn));
  assert(conn->server == &server && conn->ownedServer == NULL);
  failClone = 0;
  assert(SnapshotIMAPConnectionServer(conn));
  assert(conn->server == conn->ownedServer && conn->server != &server);
  assert(conn->server->password[0] == '\0' && conn->ownedServerSocketTimeout == 42);
  assert(!SnapshotIMAPConnectionServer(conn));
  strcpy(server.description, "changed");
  assert(!strcmp(conn->server->description, "original"));
  DeleteConnection(conn);
  assert(disconnected == 1 && deleted == 1);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "lifetime.c"
            executable = pathlib.Path(tmp) / "lifetime"
            path.write_text(harness + implementation + main)
            subprocess.run(
                ["cc", "-std=gnu89", "-Wall", "-Wextra", "-Werror",
                 "-Wdeclaration-after-statement", str(path), "-o", str(executable)],
                check=True,
            )
            subprocess.run([str(executable)], check=True)

    def test_connection_setup_and_cleanup(self):
        source = (ROOT / "src/tcp/imap.c").read_text()
        common = source[source.index("static BOOL AppendQuotedString("):
                        source.index("static BOOL ValidIMAPUploadRecord(")]
        capabilities = source[source.index("struct IMAPCapabilityData\n"):
                              source.index("static BOOL MoveIMAPDraftToTrash(")]
        connect_start = source.index("enum IMAPIdleConnectResult ConnectIMAPIdleInbox(")
        connect = source[connect_start:source.index("static void RestartIMAPIdleTimer", connect_start)]
        connection_source = (ROOT / "src/tcp/Connection.c").read_text()
        snapshot = connection_source[connection_source.index("BOOL SnapshotIMAPConnectionServer("):
                                     connection_source.index("/// CheckSingleInterface")]
        header = (ROOT / "src/tcp/imap.h").read_text()
        result_start = header.index("enum IMAPIdleConnectResult\n")
        result = header[result_start:header.index("};", result_start) + 2]
        harness = r'''
#include <assert.h>
#include <ctype.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
typedef int BOOL;
#define TRUE 1
#define FALSE 0
#define SIZE_LINE 512
#define SIZE_PATHFILE 512
#define IMAP_RESPONSE_LINE_SIZE 8192
#define CONNECTERR_SUCCESS 0
#define DBF_NET 0
#define W(...) ((void)0)
#define E(...) ((void)0)
#define strnicmp strncasecmp
#define isIMAPServer(s) ((s)->imap)
#define hasServerSSL(s) ((s)->ssl)
#define hasServerTLS(s) ((s)->tls)
#define IsStrEmpty(s) ((s)[0] == '\0')
struct MailServerNode { int imap, ssl, tls; char hostname[32], username[32], password[32]; int certFailures; };
struct Connection {
  int isConnected, ownedServerSocketTimeout;
  struct MailServerNode *server, *ownedServer;
};
static struct { int SocketTimeout; } config = {30}, *C = &config;
typedef BOOL (*IMAPResponseHandler)(const char *, void *);
static struct Connection session;
static const char *replies[20], *expected[20];
static int replyIndex, sendIndex, deleted, connectFails, tlsCalls, cloneFails, cloneFreed;
static struct Connection *CreateConnection(BOOL socket) {
  assert(socket); memset(&session, 0, sizeof(session)); return &session;
}
static int ConnectToHost(struct Connection *conn, const struct MailServerNode *server) {
  assert(conn == &session && server);
  if(connectFails) return -1;
  conn->isConnected = 1; conn->server = (struct MailServerNode *)server;
  return CONNECTERR_SUCCESS;
}
static BOOL MakeSecureConnection(struct Connection *conn) {
  assert(conn == &session); tlsCalls++; conn->server->certFailures = 13; return TRUE;
}
static struct MailServerNode *CloneMailServer(const struct MailServerNode *server) {
  struct MailServerNode *copy;
  if(cloneFails) return NULL;
  copy = malloc(sizeof(*copy)); assert(copy); *copy = *server; return copy;
}
static void DeleteConnection(struct Connection *conn) {
  assert(conn == &session); deleted++;
  if(conn->ownedServer != NULL) { free(conn->ownedServer); conn->ownedServer = NULL; cloneFreed++; }
}
static int ReceiveLineFromHost(struct Connection *conn, char *line, int capacity) {
  const char *reply;
  assert(conn == &session);
  reply = replies[replyIndex++];
  if(reply == NULL) return -1;
  assert(strlen(reply) < (size_t)capacity);
  strcpy(line, reply);
  return (int)strlen(reply);
}
static int SendLineToHost(struct Connection *conn, const char *line) {
  assert(conn == &session && expected[sendIndex] != NULL);
  assert(!strcmp(expected[sendIndex++], line));
  return (int)strlen(line);
}
static int SendSensitiveLineToHost(struct Connection *conn, const char *line) {
  return SendLineToHost(conn, line);
}
static void reset(void) {
  memset(replies, 0, sizeof(replies)); memset(expected, 0, sizeof(expected));
  replyIndex = sendIndex = deleted = connectFails = tlsCalls = cloneFails = cloneFreed = 0;
}
'''
        main = r'''
int main(void) {
  struct MailServerNode server = {1, 0, 0, "mail.example", "user", "pass", 0};
  struct Connection *conn = NULL;
  int number = 0;

  reset();
  replies[0] = "* OK hello\r\n"; replies[1] = "A001 OK logged in\r\n";
  replies[2] = "* CAPABILITY IMAP4rev1 IDLE MOVE\r\n"; replies[3] = "A002 OK capabilities\r\n";
  replies[4] = "* 5 EXISTS\r\n"; replies[5] = "A003 OK selected\r\n";
  expected[0] = "A001 LOGIN \"user\" \"pass\"\r\n"; expected[1] = "A002 CAPABILITY\r\n";
  expected[2] = "A003 SELECT INBOX\r\n";
  assert(ConnectIMAPIdleInbox(&server, &conn, &number) == IMAP_IDLE_CONNECT_READY);
  assert(conn == &session && number == 4 && deleted == 0 && sendIndex == 3);
  assert(conn->server == conn->ownedServer && conn->server != &server);
  assert(!strcmp(conn->server->hostname, server.hostname) && conn->server->password[0] == 0);
  assert(conn->ownedServerSocketTimeout == 30);
  strcpy(server.hostname, "changed.example"); C->SocketTimeout = 60;
  assert(!strcmp(conn->server->hostname, "mail.example") && conn->ownedServerSocketTimeout == 30);
  DeleteConnection(conn); assert(cloneFreed == 1);
  strcpy(server.hostname, "mail.example"); C->SocketTimeout = 30;

  reset();
  replies[0] = "* PREAUTH ready\r\n"; replies[1] = "* CAPABILITY IMAP4rev1 XIDLE\r\n";
  replies[2] = "A001 OK capabilities\r\n"; expected[0] = "A001 CAPABILITY\r\n";
  assert(ConnectIMAPIdleInbox(&server, &conn, &number) == IMAP_IDLE_CONNECT_UNSUPPORTED);
  assert(conn == NULL && deleted == 1 && cloneFreed == 1 && sendIndex == 1);

  reset();
  replies[0] = "* PREAUTH ready\r\n"; replies[1] = "A001 NO unavailable\r\n";
  expected[0] = "A001 CAPABILITY\r\n";
  assert(ConnectIMAPIdleInbox(&server, &conn, &number) == IMAP_IDLE_CONNECT_ERROR);
  assert(conn == NULL && deleted == 1);

  reset();
  replies[0] = "* PREAUTH ready\r\n"; replies[1] = "* CAPABILITY IDLE\r\n";
  replies[2] = "A001 OK capabilities\r\n"; replies[3] = "A002 NO no inbox\r\n";
  expected[0] = "A001 CAPABILITY\r\n"; expected[1] = "A002 SELECT INBOX\r\n";
  assert(ConnectIMAPIdleInbox(&server, &conn, &number) == IMAP_IDLE_CONNECT_ERROR);
  assert(conn == NULL && deleted == 1 && sendIndex == 2);

  reset();
  server.tls = 1;
  replies[0] = "* OK ready\r\n"; replies[1] = "A001 OK begin TLS\r\n";
  replies[2] = "A002 OK logged in\r\n"; replies[3] = "* CAPABILITY IDLE\r\n";
  replies[4] = "A003 OK capabilities\r\n"; replies[5] = "A004 OK selected\r\n";
  expected[0] = "A001 STARTTLS\r\n"; expected[1] = "A002 LOGIN \"user\" \"pass\"\r\n";
  expected[2] = "A003 CAPABILITY\r\n"; expected[3] = "A004 SELECT INBOX\r\n";
  assert(ConnectIMAPIdleInbox(&server, &conn, &number) == IMAP_IDLE_CONNECT_READY);
  assert(conn == &session && number == 5 && tlsCalls == 1 && server.certFailures == 13);
  assert(conn->server->certFailures == 13);
  DeleteConnection(conn); assert(cloneFreed == 1);
  server.tls = 0;

  reset();
  server.ssl = 1;
  strcpy(server.username, "u\"ser"); strcpy(server.password, "p\\ass");
  replies[0] = "* OK ready\r\n"; replies[1] = "A001 OK logged in\r\n";
  replies[2] = "* CAPABILITY IDLE\r\n"; replies[3] = "A002 OK capabilities\r\n";
  replies[4] = "A003 OK selected\r\n";
  expected[0] = "A001 LOGIN \"u\\\"ser\" \"p\\\\ass\"\r\n";
  expected[1] = "A002 CAPABILITY\r\n"; expected[2] = "A003 SELECT INBOX\r\n";
  assert(ConnectIMAPIdleInbox(&server, &conn, &number) == IMAP_IDLE_CONNECT_READY);
  assert(conn == &session && tlsCalls == 1);
  DeleteConnection(conn); assert(cloneFreed == 1);
  server.ssl = 0;
  strcpy(server.username, "user"); strcpy(server.password, "pass");

  reset();
  replies[0] = "* OK ready\r\n"; replies[1] = "A001 NO bad password\r\n";
  expected[0] = "A001 LOGIN \"user\" \"pass\"\r\n";
  assert(ConnectIMAPIdleInbox(&server, &conn, &number) == IMAP_IDLE_CONNECT_ERROR);
  assert(conn == NULL && deleted == 1 && sendIndex == 1);

  reset();
  replies[0] = "* PREAUTH ready\r\n";
  expected[0] = "A001 CAPABILITY\r\n";
  assert(ConnectIMAPIdleInbox(&server, &conn, &number) == IMAP_IDLE_CONNECT_ERROR);
  assert(conn == NULL && deleted == 1);

  reset();
  cloneFails = 1;
  replies[0] = "* PREAUTH ready\r\n";
  assert(ConnectIMAPIdleInbox(&server, &conn, &number) == IMAP_IDLE_CONNECT_ERROR);
  assert(conn == NULL && deleted == 1 && cloneFreed == 0 && sendIndex == 0);

  reset();
  connectFails = 1; conn = &session;
  assert(ConnectIMAPIdleInbox(&server, &conn, &number) == IMAP_IDLE_CONNECT_ERROR);
  assert(conn == NULL && deleted == 1);
  conn = &session;
  assert(ConnectIMAPIdleInbox(NULL, &conn, &number) == IMAP_IDLE_CONNECT_ERROR);
  assert(conn == NULL);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "connect.c"
            executable = pathlib.Path(tmp) / "connect"
            path.write_text(harness + result + snapshot + common + capabilities + connect + main)
            subprocess.run(
                ["cc", "-std=gnu89", "-Wall", "-Wextra", "-Werror",
                 "-Wdeclaration-after-statement", str(path), "-o", str(executable)],
                check=True,
            )
            subprocess.run([str(executable)], check=True)


if __name__ == "__main__":
    unittest.main()
