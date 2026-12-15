#ifndef IMAP_STATUS_H
#define IMAP_STATUS_H

#include <stddef.h>
#include "YAM_stringsizes.h"

struct Folder;
struct Mail;

/* Message identity is meaningful only within one mailbox and UIDVALIDITY. */
struct IMAPStatusEntry
{
  unsigned long uid;
  unsigned int localFlags;
  int syncedRead;
  unsigned int permanent;
  char filename[SIZE_MFILE];
};

struct IMAPStatus
{
  unsigned long uidValidity;
  struct IMAPStatusEntry *entries;
  size_t count;
  char hostname[SIZE_HOST];
  char username[SIZE_USERID];
  char mailbox[SIZE_PATHFILE];
  struct IMAPStatusEntry **filenameIndex; /* invalidate before moving entries or changing filenames */
};

enum IMAPStatusResult
{
  IMAP_STATUS_ERROR = -1,
  IMAP_STATUS_MISSING = 0,
  IMAP_STATUS_OK = 1
};

enum IMAPReadAction
{
  IMAP_READ_UNCHANGED,
  IMAP_READ_APPLY_SERVER,
  IMAP_READ_UPLOAD_LOCAL
};

enum IMAPLocalStatusResult
{
  IMAP_LOCAL_ERROR = -1,
  IMAP_LOCAL_UNTRACKED = 0,
  IMAP_LOCAL_TRACKED = 1
};

/* Serialize each mailbox's load/modify/save sequence; loading allocates entries. */
void IMAPStatusFree(struct IMAPStatus *status);
enum IMAPStatusResult IMAPStatusLoad(const char *filename, struct IMAPStatus *status);
int IMAPStatusSave(const char *filename, const struct IMAPStatus *status);
int IMAPStatusMatchesMailbox(const struct IMAPStatus *status, const char *hostname,
                             const char *username, const char *mailbox,
                             unsigned long uidValidity);
struct IMAPStatusEntry *IMAPStatusFindFilename(const struct IMAPStatus *status,
                                               const char *filename);
struct IMAPStatusEntry *IMAPStatusFindUID(const struct IMAPStatus *status,
                                          unsigned long uid);
/* status must own its entries, as returned by IMAPStatusLoad. */
int IMAPStatusAddEntry(struct IMAPStatus *status, const struct IMAPStatusEntry *entry);
int IMAPStatusSame(const struct IMAPStatus *left, const struct IMAPStatus *right);
enum IMAPReadAction IMAPStatusReconcileRead(int baseline, int local, int remote);

enum IMAPStatusResult IMAPStatusLoadFolder(const struct Folder *folder, struct IMAPStatus *status);
enum IMAPLocalStatusResult IMAPStatusStoreMail(const struct Mail *mail,
                                               unsigned int flags, unsigned int permanent);
void IMAPStatusApplyMail(const struct IMAPStatus *status, struct Mail *mail);
int IMAPStatusSnapshotCurrent(const struct Folder *folder, const struct IMAPStatus *status);
int IMAPStatusReserveMail(const struct Folder *folder, unsigned long uid,
                          unsigned int flags, const char *filename,
                          char *reservedFilename, size_t reservedFilenameSize);

#endif
