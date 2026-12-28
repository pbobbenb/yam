"""Check sender/recipient presentation for local and IMAP mail folders."""

import pathlib
import subprocess
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


class IMAPMailListRecipientsTest(unittest.TestCase):
    def test_remote_drafts_use_local_draft_status_and_read_rules(self):
        source = (ROOT / "src/mui/MainMailList.c").read_text()
        header = (ROOT / "src/YAM_folderconfig.h").read_text()
        types = header[header.index("enum FolderType"):header.index("extern const")]
        macros = header[header.index("#define isCustomFolder"):header.index("// LoadedMode")]
        start = source.index("      if(hasStatusError(mail) || isPartialMail(mail))")
        status = source[start:source.index("      // then we add", start)]
        reader = (ROOT / "src/mui/ReadMailGroup.c").read_text()
        start = reader.index("          if(!isOutgoingFolder(mail->Folder)")
        condition = reader[start:reader.index("\n", start)].strip()[3:-1]
        timer = (ROOT / "src/Timer.c").read_text()
        start = timer.index("      if(mail != NULL && !isOutgoingFolder(mail->Folder)")
        delayed = timer[start:timer.index("\n", start)].strip()[3:-1]
        harness = r'''
#include <assert.h>
#include <stddef.h>
#include <string.h>
typedef int BOOL;
#define TRUE 1
#define FALSE 0
'''
        stubs = r'''
struct Folder { enum FolderType Type, imapIconType; char imapMailbox[32]; };
struct Mail { struct Folder *Folder; int error, partial, sent, newMail, read; };
struct Data { char statusBuffer[64]; };
struct { int SpamFilterEnabled; } config = { TRUE }, *C = &config;
#define hasStatusError(mail) ((mail)->error)
#define isPartialMail(mail) ((mail)->partial)
#define hasStatusSent(mail) ((mail)->sent)
#define hasStatusNew(mail) ((mail)->newMail)
#define hasStatusRead(mail) ((mail)->read)
#define SI_STR(value) #value
static size_t test_strlcat(char *dst, const char *src, size_t size) {
  size_t len = strlen(dst), n = strlen(src);
  if(len + n < size) memcpy(dst + len, src, n + 1);
  return len + n;
}
#define strlcat test_strlcat
'''
        main = r'''
static const char *icon(struct Mail *mail) {
  static struct Data value;
  struct Data *data = &value;
  data->statusBuffer[0] = '\0';
''' + status + r'''
  return data->statusBuffer;
}
static int immediate_read(struct Mail *mail) { return ''' + condition + r'''; }
static int delayed_read(struct Mail *mail) { return ''' + delayed + r'''; }
int main(void) {
  struct Folder local = { FT_DRAFTS, FT_CUSTOM, "" };
  struct Folder remote = { FT_CUSTOM, FT_DRAFTS, "Drafts" };
  struct Folder incoming = { FT_CUSTOM, FT_INCOMING, "INBOX" };
  struct Mail mail = { &local, 0, 0, 0, 1, 0 };
  assert(!strcmp(icon(&mail), "SI_HOLD") && !immediate_read(&mail) && !delayed_read(&mail));
  mail.Folder = &remote;
  assert(!strcmp(icon(&mail), "SI_HOLD") && !immediate_read(&mail) && !delayed_read(&mail));
  mail.Folder = &incoming;
  assert(!strcmp(icon(&mail), "SI_NEW") && immediate_read(&mail) && delayed_read(&mail));
  mail.Folder = &remote; mail.error = 1;
  assert(!strcmp(icon(&mail), "SI_ERROR"));
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "test.c"
            executable = pathlib.Path(tmp) / "test"
            path.write_text(harness + types + stubs + macros + main)
            subprocess.run(["cc", "-std=gnu89", "-Wall", "-Wextra", "-Werror",
                            "-Wdeclaration-after-statement", str(path), "-o", str(executable)],
                           check=True)
            subprocess.run([str(executable)], check=True)

    def test_recipient_title_values_and_sorting(self):
        source = (ROOT / "src/mui/MainMailList.c").read_text()
        header = (ROOT / "src/YAM_folderconfig.h").read_text()
        types = header[header.index("enum FolderType"):header.index("extern const")]
        macros = header[header.index("#define isCustomFolder"):header.index("// LoadedMode")]
        helper = source[source.index("static BOOL ShowMailRecipients("):
                        source.index("static BOOL CanRetryIMAPSentUpload(")]
        compare = source[source.index("      if(ShowMailRecipients(entry1->Folder))"):
                         source.index("      // in case the user wants", source.index("      if(ShowMailRecipients(entry1->Folder))"))]
        start = source.index("        if((!ShowMailRecipients(mail->Folder)")
        display = source[start:source.index("        // in case the user wants", start)]
        start = source.index("      if(data->inSearchWindow == FALSE && ShowMailRecipients(folder))")
        title = source[start:source.index("      ndm->strings[2]", start)]
        harness = r'''
#include <assert.h>
#include <stddef.h>
#include <string.h>
typedef int BOOL;
typedef char *STRPTR;
#define TRUE 1
#define FALSE 0
'''
        stubs = r'''
struct Folder { enum FolderType Type, imapIconType; char imapMailbox[32]; };
struct Person { const char *name; };
struct Mail { struct Folder *Folder; struct Person From, To; int sent; };
struct { int SpamFilterEnabled; } config = { TRUE }, *C = &config;
struct Data { BOOL inSearchWindow; };
struct Display { char *strings[10]; };
enum { MSG_To, MSG_From, MSG_FROMTO, MSG_DATE_SENT, MSG_DATE_RECEIVED, MSG_DATE_SNTRCVD };
static char *labels[] = { "To", "From", "From/To", "Sent", "Received", "Sent/Received" };
#define tr(id) labels[id]
#define hasStatusSent(mail) ((mail)->sent)
#define hasStatusError(mail) FALSE
'''
        wrappers = r'''
static const char *person(struct Mail *mail, BOOL search, BOOL *prefix) {
  struct Data value = { search }, *data = &value;
  BOOL toPrefix = FALSE;
  struct Person *pe;
''' + display + r'''
  *prefix = toPrefix;
  return pe->name;
}
static int compare(struct Mail *entry1, struct Mail *entry2) {
  struct Person *pe1, *pe2;
''' + compare + r'''
  return strcmp(pe1->name, pe2->name);
}
static void check_title(struct Folder *folder, BOOL search, const char *address, const char *date) {
  struct Data value = { search }, *data = &value;
  struct Display output = {{0}}, *ndm = &output;
''' + title + r'''
  assert(strcmp(ndm->strings[1], address) == 0);
  assert(strcmp(ndm->strings[7], date) == 0);
}
'''
        main = r'''
int main(void) {
  struct Folder folder = { FT_CUSTOM, FT_SENT, "Sent" };
  struct Mail first = { &folder, { "z sender" }, { "a recipient" }, 0 };
  struct Mail second = { &folder, { "a sender" }, { "z recipient" }, 0 };
  BOOL prefix;

  assert(!ShowMailRecipients(NULL));
  assert(ShowMailRecipients(&folder));
  check_title(&folder, FALSE, "To", "Received");
  assert(!strcmp(person(&first, FALSE, &prefix), "a recipient") && !prefix);
  assert(compare(&first, &second) < 0);
  check_title(&folder, TRUE, "From/To", "Sent/Received");
  assert(!strcmp(person(&first, TRUE, &prefix), "a recipient") && prefix);

  folder.imapIconType = FT_DRAFTS;
  check_title(&folder, FALSE, "To", "Received");
  assert(!strcmp(person(&first, FALSE, &prefix), "a recipient") && !prefix);
  assert(compare(&first, &second) < 0);
  folder.imapIconType = FT_INCOMING;
  check_title(&folder, FALSE, "From", "Received");
  assert(!strcmp(person(&first, FALSE, &prefix), "z sender") && !prefix);
  assert(compare(&first, &second) > 0);
  folder.imapMailbox[0] = 0; folder.imapIconType = FT_SENT;
  assert(!ShowMailRecipients(&folder));

  folder.Type = FT_SENT;
  check_title(&folder, FALSE, "To", "Sent");
  assert(!strcmp(person(&first, FALSE, &prefix), "a recipient") && !prefix);
  folder.Type = FT_DRAFTS;
  check_title(&folder, FALSE, "To", "Sent");
  folder.Type = FT_CUSTOMMIXED;
  check_title(&folder, FALSE, "From/To", "Sent/Received");
  first.sent = TRUE;
  assert(!strcmp(person(&first, FALSE, &prefix), "a recipient") && prefix);
  folder.Type = FT_CUSTOM; folder.imapIconType = FT_TRASH; strcpy(folder.imapMailbox, "Trash");
  check_title(&folder, FALSE, "From", "Received");
  assert(!strcmp(person(&first, FALSE, &prefix), "z sender") && !prefix);
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "test.c"
            executable = pathlib.Path(tmp) / "test"
            path.write_text(harness + types + stubs + macros + helper + wrappers + main)
            subprocess.run(["cc", "-std=gnu89", "-Wall", "-Wextra", "-Werror",
                            "-Wdeclaration-after-statement", str(path), "-o", str(executable)],
                           check=True)
            subprocess.run([str(executable)], check=True)


if __name__ == "__main__":
    unittest.main()
