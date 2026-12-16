"""Verify that the sent-upload preference remains opt-in and persists."""

import pathlib
import subprocess
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


class IMAPSentIdentityTest(unittest.TestCase):
    def test_upload_opt_in_is_exposed_and_used_only_for_saved_sent_mail(self):
        config_page = (ROOT / "src/mui/IdentitiesConfigPage.c").read_text()
        smtp = (ROOT / "src/tcp/smtp.c").read_text()
        self.assertIn("CH_IDENTITY_UPLOADSENTMAIL = MakeCheck", config_page)
        self.assertIn("nnset(data->CH_IDENTITY_UPLOADSENTMAIL,MUIA_Selected,                    uin->uploadSentMail)", config_page)
        self.assertIn("uin->uploadSentMail = GetMUICheck(data->CH_IDENTITY_UPLOADSENTMAIL)", config_page)
        self.assertIn("uin == NULL || uin->saveSentMail == FALSE,\n    data->CH_IDENTITY_ALTSENTFOLDER,\n    data->CH_IDENTITY_UPLOADSENTMAIL", config_page)

        upload = smtp[smtp.index("static void UploadSentMailToIMAP("):
                      smtp.index("enum SMTPCommand", smtp.index("static void UploadSentMailToIMAP("))]
        self.assertIn("tc->uin->uploadSentMail == FALSE", upload)
        self.assertIn("mail->Folder != tc->sentFolder", upload)
        self.assertIn("tc->sentFolder->imapMailbox[0] == '\\0'", upload)
        sent_case = smtp[smtp.index("// 1 means we filter", smtp.index("BOOL SendMails(")):
                         smtp.index("// 2 means we filter", smtp.index("BOOL SendMails("))]
        self.assertIn("setFlag(tn->tflags, TRF_IMAP_SENT_UPLOAD)", sent_case)
        self.assertNotIn("UploadSentMailToIMAP(", sent_case)

    def test_sent_upload_waits_until_smtp_disconnect_and_only_uploads_successes(self):
        source = (ROOT / "src/tcp/smtp.c").read_text()
        start = source.index("static void UploadQueuedSentMailsToIMAP(")
        code = source[start:source.index("/// SendSMTPCommand", start)]
        sending = source[source.index("BOOL SendMails("):]
        self.assertLess(sending.index("DisconnectFromHost(tc->conn);"),
                        sending.index("UploadQueuedSentMailsToIMAP(tc, transferList);"))
        self.assertLess(sending.index("UploadQueuedSentMailsToIMAP(tc, transferList);"),
                        sending.index("DeleteMailTransferList(transferList);"))
        sent = sending[sending.index("case 1:"):sending.index("// 2 means we filter")]
        self.assertIn("setFlag(tn->tflags, TRF_IMAP_SENT_UPLOAD)", sent)
        self.assertEqual(sending.count("setFlag(tn->tflags, TRF_IMAP_SENT_UPLOAD)"), 1)
        harness = r'''
#include <assert.h>
typedef int BOOL;
#define FALSE 0
#define TRUE 1
#define TRF_IMAP_SENT_UPLOAD (1 << 6)
#define isFlagSet(flags, flag) (((flags) & (flag)) != 0)
#define ForEachMailTransferNode(list, node) \
  for ((node) = (list)->head; (node) != 0; (node) = (node)->next)
struct Mail { int id; };
struct MailTransferNode { struct MailTransferNode *next; struct Mail *mail; int tflags; };
struct MailTransferList { struct MailTransferNode *head; };
struct Identity { BOOL uploadSentMail; };
struct TransferContext { struct Identity *uin; };
static int smtp_connected, uploaded, ids[3];
static void UploadSentMailToIMAP(struct TransferContext *tc, struct Mail *mail) {
  (void)tc;
  assert(!smtp_connected);
  ids[uploaded++] = mail->id;
}
'''
        main = r'''
int main(void) {
  struct Identity identity = { TRUE };
  struct TransferContext context = { &identity };
  struct Mail mails[] = { {1}, {2}, {3} };
  struct MailTransferNode third = { 0, &mails[2], TRF_IMAP_SENT_UPLOAD };
  struct MailTransferNode second = { &third, &mails[1], 0 };
  struct MailTransferNode first = { &second, &mails[0], TRF_IMAP_SENT_UPLOAD };
  struct MailTransferList list = { &first };
  UploadQueuedSentMailsToIMAP(&context, &list);
  assert(uploaded == 2 && ids[0] == 1 && ids[1] == 3);
  identity.uploadSentMail = FALSE;
  UploadQueuedSentMailsToIMAP(&context, &list);
  assert(uploaded == 2);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "test.c"
            executable = pathlib.Path(tmp) / "test"
            path.write_text(harness + code + main)
            subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                            str(path), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True)

    def test_preference_round_trip_and_default(self):
        config = (ROOT / "src/Config.c").read_text()
        identity = (ROOT / "src/UserIdentity.c").read_text()
        load_start = config.index('else if(stricmp(q, "UploadSentMail")')
        load = config[load_start:config.index("\n", load_start)].replace("else if", "if", 1)
        save_start = config.index('      fprintf(fh, "ID%02d.UploadSentMail')
        save = config[save_start:config.index("\n", save_start)]
        create = identity[identity.index("struct UserIdentityNode *CreateNewUserIdentity("):
                          identity.index("///\n/// DeleteUserIdentity")]
        self.assertIn("memset(uin, 0, sizeof(*uin))", create)
        self.assertNotIn("uin->uploadSentMail = TRUE", create)
        self.assertIn("uin1->uploadSentMail != uin2->uploadSentMail", identity)
        harness = r'''
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include <strings.h>
#define stricmp strcasecmp
struct UserIdentityNode { int uploadSentMail; };
static int Txt2Bool(const char *text) { return !strcmp(text, "Y"); }
static const char *Bool2Txt(int flag) { return flag ? "Y" : "N"; }
static void save_setting(FILE *fh, struct UserIdentityNode *uin) {
  int i = 1;
'''
        middle = r'''
}
static void load_setting(struct UserIdentityNode *uin, const char *q, const char *value) {
'''
        main = r'''
}
int main(void) {
  struct UserIdentityNode original = {1}, restored = {0};
  char line[128], key[64], value[16];
  FILE *fh = tmpfile(); assert(fh);
  save_setting(fh, &original); rewind(fh);
  assert(fgets(line, sizeof(line), fh));
  assert(sscanf(line, "%63s = %15s", key, value) == 2);
  assert(!strcmp(key, "ID01.UploadSentMail"));
  load_setting(&restored, key + 5, value);
  assert(restored.uploadSentMail);
  load_setting(&restored, "UploadSentMail", "N");
  assert(!restored.uploadSentMail);
  fclose(fh);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "test.c"
            executable = pathlib.Path(tmp) / "test"
            path.write_text(harness + save + middle + load + main)
            subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                            str(path), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True)


if __name__ == "__main__":
    unittest.main()
