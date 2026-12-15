#ifndef IMAP_H
#define IMAP_H

#include <stddef.h>

/***************************************************************************

 YAM - Yet Another Mailer
 Copyright (C) 2000-2025 YAM Open Source Team

 This program is free software; you can redistribute it and/or modify
 it under the terms of the GNU General Public License as published by
 the Free Software Foundation; either version 2 of the License, or
 (at your option) any later version.

***************************************************************************/

struct MailServerNode;
struct Folder;
struct IMAPStatus;

enum IMAPTrackingAction
{
  IMAP_TRACK_PREPARE,
  IMAP_TRACK_COMMIT
};

enum IMAPTrackingResult
{
  IMAP_TRACK_ERROR,
  IMAP_TRACK_READY
};

struct IMAPTrackingRequest
{
  enum IMAPTrackingAction action;
  struct Folder *folder;
  const struct MailServerNode *server;
  const char *mailbox;
  unsigned long uidValidity;
  unsigned long uid;
  unsigned int flags;
  BOOL markAsNew;
};

enum IMAPMailboxKind
{
  IMAP_MAILBOX_INBOX,
  IMAP_MAILBOX_DRAFTS,
  IMAP_MAILBOX_SENT,
  IMAP_MAILBOX_TRASH,
  IMAP_MAILBOX_JUNK,
  IMAP_MAILBOX_OTHER,
  IMAP_MAILBOX_ARCHIVE
};

#define IMAP_STATE_FILE ".imap-sync"
#define IMAP_STATE_BACKUP ".imap-sync.bak"
#define IMAP_STATE_TEMP ".imap-sync.tmp"
#define IMAP_STATUS_FILE ".imap-status"
#define IMAP_STATUS_BACKUP ".imap-status.bak"
#define IMAP_STATUS_TEMP ".imap-status.tmp"
#define IMAP_DOWNLOAD_PREFIX ".imap-download-"

void BuildIMAPFolderNames(const struct MailServerNode *msn, const char *mailbox,
                          char *path, size_t pathSize, char *name, size_t nameSize);
void BuildIMAPAccountDirName(const struct MailServerNode *msn, char *dir, size_t dirSize);
void BuildIMAPMailboxPath(const char *accountDir, const char *mailbox, char delimiter,
                          char *path, size_t pathSize);
BOOL TestIMAPConnection(struct MailServerNode *msn);
BOOL SyncIMAPMailboxes(struct MailServerNode *msn);
BOOL IMAPStatusMatchesCheckpoint(const struct Folder *folder, const struct IMAPStatus *status);
int IMAPStatusRequired(const struct Folder *folder);
int IMAPStatusFilenameReserved(const struct Folder *folder, const char *filename);
int IMAPProcessTracking(struct IMAPTrackingRequest *request);

#endif /* IMAP_H */
