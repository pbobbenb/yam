#ifndef IMAP_H
#define IMAP_H

/***************************************************************************

 YAM - Yet Another Mailer
 Copyright (C) 2000-2025 YAM Open Source Team

 This program is free software; you can redistribute it and/or modify
 it under the terms of the GNU General Public License as published by
 the Free Software Foundation; either version 2 of the License, or
 (at your option) any later version.

***************************************************************************/

struct MailServerNode;

#define IMAP_STATE_FILE ".imap-sync"
#define IMAP_STATE_BACKUP ".imap-sync.bak"
#define IMAP_STATE_TEMP ".imap-sync.tmp"

BOOL TestIMAPConnection(struct MailServerNode *msn);
BOOL SyncIMAPMailboxes(struct MailServerNode *msn);

#endif /* IMAP_H */
