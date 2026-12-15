/***************************************************************************

 YAM - Yet Another Mailer
 Copyright (C) 2000-2025 YAM Open Source Team

 This program is free software; you can redistribute it and/or modify
 it under the terms of the GNU General Public License as published by
 the Free Software Foundation; either version 2 of the License, or
 (at your option) any later version.

***************************************************************************/

#include <ctype.h>
#include <errno.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include <mui/NList_mcc.h>
#include <proto/dos.h>
#include <proto/exec.h>

#include "extrasrc.h"
#include "YAM.h"
#include "YAM_error.h"
#include "YAM_mainFolder.h"
#include "YAM_folderconfig.h"
#include "YAM_stringsizes.h"
#include "YAM_utilities.h"

#include "mui/YAMApplication.h"

#include "FileInfo.h"
#include "Locale.h"
#include "MailList.h"
#include "MailServers.h"
#include "MethodStack.h"
#include "Threads.h"
#include "tcp/Connection.h"
#include "tcp/imap.h"
#include "tcp/imap_status.h"
#include "tcp/ssl.h"

#include "Debug.h"

#define IMAP_RESPONSE_LINE_SIZE 8192
#define IMAP_UID_BATCH_SIZE 100

struct IMAPMailbox
{
  struct IMAPMailbox *next;
  char *name;
  char delimiter;
  int sortOrder;
};

struct IMAPSyncState
{
  unsigned long uidValidity;
  unsigned long lastUID;
  int version;
  char mailbox[SIZE_PATHFILE];
  char hostname[SIZE_HOST];
  char username[SIZE_USERID];
};

struct IMAPSelection
{
  unsigned long uidValidity;
  unsigned long uidNext;
};

struct IMAPSearchResult
{
  unsigned long uids[IMAP_UID_BATCH_SIZE];
  size_t count;
};

typedef BOOL (*IMAPResponseHandler)(const char *line, void *data);

/// AppendQuotedString
// append a safely quoted IMAP string to a command
static BOOL AppendQuotedString(char **buffer, size_t *remaining, const char *value, const BOOL appendSpace)
{
  const unsigned char *p;
  size_t endLength = appendSpace ? 3 : 2;

  if(*remaining < 2)
    return FALSE;

  *(*buffer)++ = '"';
  (*remaining)--;

  for(p = (const unsigned char *)value; *p != '\0'; p++)
  {
    if(*p < 0x20 || *p == 0x7f)
      return FALSE;

    if(*p == '"' || *p == '\\')
    {
      if(*remaining < 3)
        return FALSE;
      *(*buffer)++ = '\\';
      (*remaining)--;
    }
    else if(*remaining < 2)
      return FALSE;

    *(*buffer)++ = (char)*p;
    (*remaining)--;
  }

  if(*remaining < endLength)
    return FALSE;

  *(*buffer)++ = '"';
  (*remaining)--;
  if(appendSpace == TRUE)
  {
    *(*buffer)++ = ' ';
    (*remaining)--;
  }
  **buffer = '\0';

  return TRUE;
}

///
// read through an IMAP response, optionally processing untagged lines
static BOOL ReadIMAPResponse(struct Connection *conn, const char *tag, IMAPResponseHandler handler, void *data)
{
  char line[IMAP_RESPONSE_LINE_SIZE];
  size_t tagLength = strlen(tag);
  BOOL success = FALSE;
  int read;

  while((read = ReceiveLineFromHost(conn, line, sizeof(line))) > 0)
  {
    size_t lineLength = strlen(line);

    if(lineLength == 0 || line[lineLength - 1] != '\n')
      return FALSE;

    if(lineLength > tagLength && strncmp(line, tag, tagLength) == 0 && line[tagLength] == ' ')
    {
      const char *status = line + tagLength + 1;
      size_t statusLength = strlen(status);

      success = statusLength >= 2 && strnicmp(status, "OK", 2) == 0 &&
                (status[2] == ' ' || status[2] == '\r' || status[2] == '\n' || status[2] == '\0');
      break;
    }

    // The failed handler may have left an IMAP literal unread; close the connection.
    if(handler != NULL && handler(line, data) == FALSE)
      return FALSE;
  }

  return success;
}

///
// read through untagged responses until the tagged command result arrives
static BOOL ReadTaggedResponse(struct Connection *conn, const char *tag)
{
  return ReadIMAPResponse(conn, tag, NULL, NULL);
}

///
// send a tagged IMAP command and read its response
static BOOL SendIMAPCommand(struct Connection *conn, int *commandNumber, const char *command,
                            const BOOL sensitive, IMAPResponseHandler handler, void *data)
{
  char line[SIZE_PATHFILE + 32];
  char tag[16];
  int length;
  int result;

  snprintf(tag, sizeof(tag), "A%03d", *commandNumber);
  (*commandNumber)++;

  length = snprintf(line, sizeof(line), "%s %s\r\n", tag, command);
  if(length < 0 || (size_t)length >= sizeof(line))
    return FALSE;

  result = sensitive == TRUE ? SendSensitiveLineToHost(conn, line) : SendLineToHost(conn, line);
  return result > 0 && ReadIMAPResponse(conn, tag, handler, data);
}

///
// establish an IMAP session and authenticate if the server did not PREAUTH
static struct Connection *ConnectToIMAPServer(struct MailServerNode *msn, int *commandNumber)
{
  struct Connection *conn = NULL;
  char line[SIZE_LINE];
  char command[SIZE_LINE];
  char tag[16];
  char *cursor;
  size_t remaining;
  size_t lineLength;
  int length;

  if(msn == NULL || isIMAPServer(msn) == FALSE || IsStrEmpty(msn->hostname))
    return NULL;

  if((conn = CreateConnection(TRUE)) == NULL)
    return NULL;

  if(ConnectToHost(conn, msn) != CONNECTERR_SUCCESS)
    goto failure;

  if(hasServerSSL(msn) == TRUE && MakeSecureConnection(conn) == FALSE)
    goto failure;

  if(ReceiveLineFromHost(conn, line, sizeof(line)) <= 0)
    goto failure;

  lineLength = strlen(line);
  if((lineLength < 5 || strnicmp(line, "* OK ", 5) != 0) &&
     (lineLength < 10 || strnicmp(line, "* PREAUTH ", 10) != 0))
    goto failure;

  if(hasServerTLS(msn) == TRUE)
  {
    if(SendIMAPCommand(conn, commandNumber, "STARTTLS", FALSE, NULL, NULL) == FALSE ||
       MakeSecureConnection(conn) == FALSE)
      goto failure;
  }

  if(lineLength < 10 || strnicmp(line, "* PREAUTH ", 10) != 0)
  {
    if(IsStrEmpty(msn->username) || IsStrEmpty(msn->password))
      goto failure;

    length = snprintf(command, sizeof(command), "A%03d LOGIN ", *commandNumber);
    if(length < 0 || (size_t)length >= sizeof(command))
      goto failure;

    cursor = command + length;
    remaining = sizeof(command) - (size_t)length;
    if(AppendQuotedString(&cursor, &remaining, msn->username, TRUE) == FALSE ||
       AppendQuotedString(&cursor, &remaining, msn->password, FALSE) == FALSE ||
       remaining < 3)
      goto failure;

    *cursor++ = '\r';
    *cursor++ = '\n';
    *cursor = '\0';

    snprintf(tag, sizeof(tag), "A%03d", *commandNumber);
    (*commandNumber)++;
    if(SendSensitiveLineToHost(conn, command) <= 0 || ReadTaggedResponse(conn, tag) == FALSE)
      goto failure;
  }

  return conn;

failure:
  DeleteConnection(conn);
  return NULL;
}

///
// parse an IMAP quoted string or atom from the cursor
static char *ParseIMAPString(const char **cursor)
{
  const char *p = *cursor;
  char *value;
  size_t length = 0;
  size_t capacity;
  BOOL quoted = FALSE;

  while(*p == ' ' || *p == '\t')
    p++;

  if(*p == '"')
  {
    quoted = TRUE;
    p++;
  }
  else if(*p == '{')
  {
    return NULL;
  }

  capacity = strlen(p) + 1;
  if((value = malloc(capacity)) == NULL)
    return NULL;

  while(*p != '\0' && *p != '\r' && *p != '\n')
  {
    if(quoted == TRUE && *p == '"')
    {
      p++;
      break;
    }
    if(quoted == FALSE && (*p == ' ' || *p == '\t'))
      break;

    if(quoted == TRUE && *p == '\\')
    {
      p++;
      if(*p == '\0' || *p == '\r' || *p == '\n')
      {
        free(value);
        return NULL;
      }
    }

    if((unsigned char)*p < 0x20 || (unsigned char)*p == 0x7f)
    {
      free(value);
      return NULL;
    }

    value[length++] = *p++;
  }
  value[length] = '\0';
  *cursor = p;

  return value;
}

///
// Match complete LIST attributes, not substrings of other attributes.
static BOOL HasIMAPMailboxFlag(const char *flags, const char *wanted)
{
  size_t wantedLength = strlen(wanted);
  const char *p = flags;

  while(*p != '\0')
  {
    const char *start;
    size_t length;

    while(*p != '\0' && (*p == '(' || *p == ')' || isspace((unsigned char)*p)))
      p++;
    start = p;
    while(*p != '\0' && *p != '(' && *p != ')' && !isspace((unsigned char)*p))
      p++;
    length = (size_t)(p - start);
    if(length == wantedLength && strnicmp(start, wanted, length) == 0)
      return TRUE;
  }

  return FALSE;
}

///
// Prefer server special-use attributes; fall back to common mailbox names.
static int IMAPMailboxSortOrder(const char *name, const char *delimiter, const char *flags)
{
  const char *leaf = name;
  const char *p;
  char separator = delimiter[0] != '\0' && delimiter[1] == '\0' ? delimiter[0] : '\0';
  BOOL archiveParent = FALSE;

  if(separator != '\0')
  {
    for(p = name; *p != '\0'; p++)
    {
      if(*p == separator)
      {
        size_t length = (size_t)(p - leaf);
        if((length == 7 && strnicmp(leaf, "Archive", length) == 0) ||
           (length == 8 && strnicmp(leaf, "Archives", length) == 0))
          archiveParent = TRUE;
        leaf = p + 1;
      }
    }
  }

  if(stricmp(name, "INBOX") == 0)
    return IMAP_MAILBOX_INBOX;
  if(HasIMAPMailboxFlag(flags, "\\Drafts"))
    return IMAP_MAILBOX_DRAFTS;
  if(HasIMAPMailboxFlag(flags, "\\Sent"))
    return IMAP_MAILBOX_SENT;
  if(HasIMAPMailboxFlag(flags, "\\Trash"))
    return IMAP_MAILBOX_TRASH;
  if(HasIMAPMailboxFlag(flags, "\\Junk"))
    return IMAP_MAILBOX_JUNK;
  if(HasIMAPMailboxFlag(flags, "\\Archive"))
    return IMAP_MAILBOX_ARCHIVE;

  if(archiveParent == TRUE || stricmp(leaf, "Archive") == 0 || stricmp(leaf, "Archives") == 0)
    return IMAP_MAILBOX_ARCHIVE;
  if(stricmp(leaf, "Drafts") == 0 || stricmp(leaf, "Draft") == 0)
    return IMAP_MAILBOX_DRAFTS;
  if(stricmp(leaf, "Sent") == 0 || stricmp(leaf, "Sent Mail") == 0 ||
     stricmp(leaf, "Sent Items") == 0 || stricmp(leaf, "Sent Messages") == 0)
    return IMAP_MAILBOX_SENT;
  if(stricmp(leaf, "Trash") == 0 || stricmp(leaf, "Deleted") == 0 ||
     stricmp(leaf, "Deleted Items") == 0 || stricmp(leaf, "Deleted Messages") == 0)
    return IMAP_MAILBOX_TRASH;
  if(stricmp(leaf, "Junk") == 0 || stricmp(leaf, "Spam") == 0 ||
     stricmp(leaf, "Junk Mail") == 0 || stricmp(leaf, "Junk E-mail") == 0 ||
     stricmp(leaf, "Junk Email") == 0)
    return IMAP_MAILBOX_JUNK;

  return IMAP_MAILBOX_OTHER;
}

///
// collect mailboxes from LIST responses
static BOOL CollectMailbox(const char *line, void *data)
{
  struct IMAPMailbox **mailboxes = data;
  const char *cursor;
  const char *flagEnd;
  char *flags;
  char *delimiter;
  char *name;
  struct IMAPMailbox *entry;
  struct IMAPMailbox **position;

  if(strnicmp(line, "* LIST ", 7) != 0)
    return TRUE;

  cursor = line + 7;
  while(*cursor == ' ' || *cursor == '\t')
    cursor++;
  if(*cursor == '(')
  {
    flagEnd = strchr(cursor, ')');
    if(flagEnd == NULL)
      return FALSE;
    {
      size_t flagsLength = (size_t)(flagEnd - cursor + 1);
      if((flags = malloc(flagsLength + 1)) != NULL)
      {
        memcpy(flags, cursor, flagsLength);
        flags[flagsLength] = '\0';
      }
    }
    cursor = flagEnd + 1;
  }
  else
    flags = ParseIMAPString(&cursor);

  delimiter = ParseIMAPString(&cursor);
  name = ParseIMAPString(&cursor);
  if(flags == NULL || delimiter == NULL || name == NULL)
  {
    free(flags);
    free(delimiter);
    free(name);
    return FALSE;
  }

  if(HasIMAPMailboxFlag(flags, "\\Noselect") == TRUE || name[0] == '\0')
  {
    free(flags);
    free(delimiter);
    free(name);
    return TRUE;
  }

  for(entry = *mailboxes; entry != NULL; entry = entry->next)
  {
    if(strcmp(entry->name, name) == 0)
    {
      free(flags);
      free(delimiter);
      free(name);
      return TRUE;
    }
  }

  if((entry = calloc(1, sizeof(*entry))) == NULL)
  {
    free(flags);
    free(delimiter);
    free(name);
    return FALSE;
  }
  entry->name = name;
  entry->delimiter = delimiter[0] != '\0' && delimiter[1] == '\0' ? delimiter[0] : '\0';
  entry->sortOrder = IMAPMailboxSortOrder(name, delimiter, flags);

  for(position = mailboxes; *position != NULL; position = &(*position)->next)
  {
    int comparison = stricmp((*position)->name, name);
    if((*position)->sortOrder > entry->sortOrder ||
       ((*position)->sortOrder == entry->sortOrder &&
        (comparison > 0 || (comparison == 0 && strcmp((*position)->name, name) > 0))))
      break;
  }
  entry->next = *position;
  *position = entry;

  free(flags);
  free(delimiter);
  return TRUE;
}

///
// Parse a complete 32-bit IMAP number followed by the expected delimiter.
static BOOL ParseIMAPNumber(const char *text, char delimiter, unsigned long *number)
{
  unsigned long value;
  char *end;

  if(!isdigit((unsigned char)*text))
    return FALSE;
  errno = 0;
  value = strtoul(text, &end, 10);
  if(errno == ERANGE || *end != delimiter)
    return FALSE;
#if ULONG_MAX > 4294967295UL
  if(value > 4294967295UL)
    return FALSE;
#endif
  *number = value;
  return TRUE;
}

///
// read UIDVALIDITY and UIDNEXT from SELECT responses
static BOOL ReadSelectionInfo(const char *line, void *data)
{
  struct IMAPSelection *selection = data;
  const char *p = line;

  while((p = strchr(p, '[')) != NULL)
  {
    p++;
    if(strnicmp(p, "UIDVALIDITY ", 12) == 0)
    {
      unsigned long value;
      if(!ParseIMAPNumber(p + 12, ']', &value) || value == 0 ||
         (selection->uidValidity != 0 && selection->uidValidity != value))
        return FALSE;
      selection->uidValidity = value;
    }
    else if(strnicmp(p, "UIDNEXT ", 8) == 0)
    {
      unsigned long value;
      if(!ParseIMAPNumber(p + 8, ']', &value) || value == 0 ||
         (selection->uidNext != 0 && selection->uidNext != value))
        return FALSE;
      selection->uidNext = value;
    }
  }

  return TRUE;
}

///
// parse UIDs returned by a bounded UID SEARCH
static BOOL CollectSearchResults(const char *line, void *data)
{
  struct IMAPSearchResult *search = data;
  const char *cursor;

  if(strnicmp(line, "* SEARCH", 8) != 0)
    return TRUE;

  cursor = line + 8;
  while(*cursor != '\0' && *cursor != '\r' && *cursor != '\n')
  {
    char *end;
    unsigned long uid;

    while(*cursor == ' ' || *cursor == '\t')
      cursor++;
    if(*cursor == '\0' || *cursor == '\r' || *cursor == '\n')
      break;

    if(!isdigit((unsigned char)*cursor))
      return FALSE;
    errno = 0;
    uid = strtoul(cursor, &end, 10);
    if(errno == ERANGE || uid == 0 ||
       (*end != ' ' && *end != '\t' && *end != '\r' && *end != '\n' && *end != '\0') ||
       search->count >= IMAP_UID_BATCH_SIZE ||
       (search->count != 0 && uid <= search->uids[search->count - 1]))
      return FALSE;
#if ULONG_MAX > 4294967295UL
    if(uid > 4294967295UL)
      return FALSE;
#endif

    search->uids[search->count++] = uid;
    cursor = end;
  }

  return TRUE;
}

///
// generate a stable local folder path for an account/mailbox pair
void BuildIMAPFolderNames(const struct MailServerNode *msn, const char *mailbox,
                          char *path, size_t pathSize, char *name, size_t nameSize)
{
  unsigned long hash1 = 2166136261UL;
  unsigned long hash2 = 5381UL;
  const unsigned char *p;

  for(p = (const unsigned char *)msn->hostname; *p != '\0'; p++)
  {
    hash1 = ((hash1 ^ *p) * 16777619UL) & 0xffffffffUL;
    hash2 = ((hash2 << 5) + hash2) ^ *p;
    hash2 &= 0xffffffffUL;
  }
  hash1 = ((hash1 ^ 0xff) * 16777619UL) & 0xffffffffUL;
  hash2 = ((hash2 << 5) + hash2) ^ 0xff;
  hash2 &= 0xffffffffUL;

  for(p = (const unsigned char *)msn->username; *p != '\0'; p++)
  {
    hash1 = ((hash1 ^ *p) * 16777619UL) & 0xffffffffUL;
    hash2 = ((hash2 << 5) + hash2) ^ *p;
    hash2 &= 0xffffffffUL;
  }
  hash1 = ((hash1 ^ 0xff) * 16777619UL) & 0xffffffffUL;
  hash2 = ((hash2 << 5) + hash2) ^ 0xff;
  hash2 &= 0xffffffffUL;

  for(p = (const unsigned char *)mailbox; *p != '\0'; p++)
  {
    hash1 = ((hash1 ^ *p) * 16777619UL) & 0xffffffffUL;
    hash2 = ((hash2 << 5) + hash2) ^ *p;
    hash2 &= 0xffffffffUL;
  }

  snprintf(path, pathSize, "IMAP%08lx-%08lx-%08lx", (unsigned long)msn->id, hash1, hash2);
  snprintf(name, nameSize, "%s - %s", msn->description, mailbox);
}

///
// make a string safe for use as one directory name
static void SanitizeIMAPPathComponent(const char *src, const char delimiter, size_t maxLength,
                                      char *dst, const size_t dstSize)
{
  unsigned long hash = 5381UL;
  size_t length = 0;
  BOOL lossy = FALSE;
  const unsigned char *p;

  if(maxLength + 10 > dstSize)
    maxLength = dstSize - 10;

  for(p = (const unsigned char *)src; *p != '\0'; p++)
  {
    unsigned char c = *p;

    hash = (((hash << 5) + hash) ^ c) & 0xffffffffUL;

    if(delimiter != '\0' && c == (unsigned char)delimiter)
      c = '.';
    else if(c < 0x20 || c == 0x7f || strchr("/:\\\"*?<>|#%", c) != NULL)
    {
      c = '_';
      lossy = TRUE;
    }

    if(length < maxLength)
      dst[length++] = (char)c;
    else
      lossy = TRUE;
  }

  while(length > 0 && dst[length - 1] == ' ')
  {
    length--;
    lossy = TRUE;
  }
  if(length == 0)
  {
    dst[length++] = '_';
    lossy = TRUE;
  }
  if(dst[0] == '.')
  {
    dst[0] = '_';
    lossy = TRUE;
  }
  dst[length] = '\0';

  // altered names get a hash so that different mailboxes can't share a directory
  if(lossy == TRUE)
    snprintf(dst + length, dstSize - length, "-%08lx", hash);
}

///
// directory name for an IMAP account below the Folders directory
void BuildIMAPAccountDirName(const struct MailServerNode *msn, char *dir, size_t dirSize)
{
  SanitizeIMAPPathComponent(IsStrEmpty(msn->description) ? msn->hostname : msn->description,
                            '\0', 40, dir, dirSize);
}

///
// relative folder path "<account>/<mailbox>" of an IMAP mailbox
void BuildIMAPMailboxPath(const char *accountDir, const char *mailbox, const char delimiter,
                          char *path, size_t pathSize)
{
  char leaf[SIZE_FILE];

  SanitizeIMAPPathComponent(mailbox, delimiter, 60, leaf, sizeof(leaf));
  snprintf(path, pathSize, "%s/%s", accountDir, leaf);
}

///
// restore the previous checkpoint if a replacement was interrupted
static BOOL RestoreIMAPSyncState(const struct Folder *folder)
{
  char filename[SIZE_PATHFILE];
  char backup[SIZE_PATHFILE];

  AddPath(filename, folder->Fullpath, IMAP_STATE_FILE, sizeof(filename));
  AddPath(backup, folder->Fullpath, IMAP_STATE_BACKUP, sizeof(backup));

  if(FileExists(filename) == FALSE && FileExists(backup) == TRUE)
    return Rename(backup, filename) != DOSFALSE;

  return TRUE;
}

///
// load the saved UID checkpoint for a mailbox
static BOOL LoadIMAPSyncState(const struct MailServerNode *msn, const char *mailbox,
                              const struct Folder *folder, struct IMAPSyncState *state)
{
  char filename[SIZE_PATHFILE];
  char line[SIZE_PATHFILE + 32];
  FILE *fh;
  BOOL success = TRUE;
  unsigned int fields = 0;

  memset(state, 0, sizeof(*state));
  strlcpy(state->mailbox, mailbox, sizeof(state->mailbox));
  strlcpy(state->hostname, msn->hostname, sizeof(state->hostname));
  strlcpy(state->username, msn->username, sizeof(state->username));

  if(RestoreIMAPSyncState(folder) == FALSE)
    return FALSE;

  AddPath(filename, folder->Fullpath, IMAP_STATE_FILE, sizeof(filename));
  if((fh = fopen(filename, "r")) == NULL)
    return errno == ENOENT;

  if(fgets(line, sizeof(line), fh) == NULL)
  {
    fclose(fh);
    return FALSE;
  }
  line[strcspn(line, "\r\n")] = '\0';
  if(strcmp(line, "YAM-IMAP-SYNC 1") == 0)
    state->version = 1;
  else if(strcmp(line, "YAM-IMAP-SYNC 2") == 0)
    state->version = 2;
  else
  {
    fclose(fh);
    return FALSE;
  }

  while(fgets(line, sizeof(line), fh) != NULL)
  {
    size_t lineLength = strlen(line);
    char *value;
    unsigned int field = 0;

    if(lineLength == 0 || line[lineLength - 1] != '\n')
    {
      success = FALSE;
      break;
    }
    line[--lineLength] = '\0';
    if(lineLength > 0 && line[lineLength - 1] == '\r')
      line[--lineLength] = '\0';
    value = strchr(line, '=');
    if(value == NULL || strchr(line, '\r') != NULL)
    {
      success = FALSE;
      break;
    }
    *value++ = '\0';
    if(strcmp(line, "Mailbox") == 0)
    {
      field = 1;
      if(strlcpy(state->mailbox, value, sizeof(state->mailbox)) >= sizeof(state->mailbox))
        success = FALSE;
    }
    else if(strcmp(line, "Server") == 0)
    {
      field = 2;
      if(strlcpy(state->hostname, value, sizeof(state->hostname)) >= sizeof(state->hostname))
        success = FALSE;
    }
    else if(strcmp(line, "User") == 0)
    {
      field = 4;
      if(strlcpy(state->username, value, sizeof(state->username)) >= sizeof(state->username))
        success = FALSE;
    }
    else if(strcmp(line, "UIDVALIDITY") == 0)
    {
      field = 8;
      if(!ParseIMAPNumber(value, '\0', &state->uidValidity) || state->uidValidity == 0)
        success = FALSE;
    }
    else if(strcmp(line, "LastUID") == 0)
    {
      field = 16;
      if(!ParseIMAPNumber(value, '\0', &state->lastUID))
        success = FALSE;
    }
    if((fields & field) != 0 || success == FALSE)
    {
      success = FALSE;
      break;
    }
    fields |= field;
  }

  if(ferror(fh) != 0 || fields != 31)
    success = FALSE;
  if(fclose(fh) != 0)
    success = FALSE;
  if(success == FALSE)
    return FALSE;

  return strcmp(state->mailbox, mailbox) == 0 &&
         strcmp(state->hostname, msn->hostname) == 0 &&
         strcmp(state->username, msn->username) == 0;
}

BOOL IMAPStatusMatchesCheckpoint(const struct Folder *folder, const struct IMAPStatus *status)
{
  struct MailServerNode msn;
  struct IMAPSyncState state;

  // The caller holds G->globalSemaphore while comparing both files.
  memset(&msn, 0, sizeof(msn));
  if(strlcpy(msn.hostname, status->hostname, sizeof(msn.hostname)) >= sizeof(msn.hostname) ||
     strlcpy(msn.username, status->username, sizeof(msn.username)) >= sizeof(msn.username))
    return FALSE;
  return LoadIMAPSyncState(&msn, status->mailbox, folder, &state) &&
         state.version == 2 && state.uidValidity == status->uidValidity;
}

int IMAPStatusRequired(const struct Folder *folder)
{
  char filename[SIZE_PATHFILE];
  char line[32];
  FILE *fh;
  int result = -1;

  // The caller holds G->globalSemaphore.
  if(RestoreIMAPSyncState(folder) == FALSE)
    return -1;
  AddPath(filename, folder->Fullpath, IMAP_STATE_FILE, sizeof(filename));
  fh = fopen(filename, "r");
  if(fh == NULL)
    return errno == ENOENT ? 0 : -1;
  if(fgets(line, sizeof(line), fh) != NULL)
  {
    line[strcspn(line, "\r\n")] = '\0';
    if(strcmp(line, "YAM-IMAP-SYNC 1") == 0)
      result = 0;
    else if(strcmp(line, "YAM-IMAP-SYNC 2") == 0)
      result = 1;
  }
  if(fclose(fh) != 0)
    result = -1;
  return result;
}

///
// persist the UID checkpoint after each successfully handled message
static BOOL SaveIMAPSyncState(const struct IMAPSyncState *state, const struct Folder *folder)
{
  char filename[SIZE_PATHFILE];
  char temporary[SIZE_PATHFILE];
  char backup[SIZE_PATHFILE];
  FILE *fh;
  BOOL success;

  if(state->uidValidity == 0 || (state->version != 1 && state->version != 2) ||
     strpbrk(state->mailbox, "\r\n") != NULL ||
     strpbrk(state->hostname, "\r\n") != NULL ||
     strpbrk(state->username, "\r\n") != NULL)
    return FALSE;
#if ULONG_MAX > 4294967295UL
  if(state->uidValidity > 4294967295UL || state->lastUID > 4294967295UL)
    return FALSE;
#endif
  if(RestoreIMAPSyncState(folder) == FALSE)
    return FALSE;

  AddPath(filename, folder->Fullpath, IMAP_STATE_FILE, sizeof(filename));
  AddPath(backup, folder->Fullpath, IMAP_STATE_BACKUP, sizeof(backup));
  if(snprintf(temporary, sizeof(temporary), "%s.tmp", filename) >= (int)sizeof(temporary))
    return FALSE;

  if((fh = fopen(temporary, "w")) == NULL)
    return FALSE;

  fprintf(fh, "YAM-IMAP-SYNC %d\n", state->version);
  fprintf(fh, "Mailbox=%s\n", state->mailbox);
  fprintf(fh, "Server=%s\n", state->hostname);
  fprintf(fh, "User=%s\n", state->username);
  fprintf(fh, "UIDVALIDITY=%lu\n", state->uidValidity);
  fprintf(fh, "LastUID=%lu\n", state->lastUID);
  success = ferror(fh) == 0;
  if(fclose(fh) != 0)
    success = FALSE;

  if(success == TRUE)
  {
    if(FileExists(filename) == TRUE)
    {
      if((FileExists(backup) == TRUE && DeleteFile(backup) == DOSFALSE) ||
         Rename(filename, backup) == DOSFALSE)
        success = FALSE;
    }

    if(success == TRUE && Rename(temporary, filename) != DOSFALSE)
      return TRUE;

    // Keep the old checkpoint available if installing the new one failed.
    RestoreIMAPSyncState(folder);
  }

  remove(temporary);
  return FALSE;
}

static BOOL LoadIMAPSyncStateLocked(const struct MailServerNode *msn, const char *mailbox,
                                    const struct Folder *folder, struct IMAPSyncState *state)
{
  BOOL success;
  ObtainSemaphore(G->globalSemaphore);
  success = LoadIMAPSyncState(msn, mailbox, folder, state);
  ReleaseSemaphore(G->globalSemaphore);
  return success;
}

static BOOL SaveIMAPSyncStateLocked(const struct IMAPSyncState *state, const struct Folder *folder)
{
  BOOL success;
  ObtainSemaphore(G->globalSemaphore);
  success = SaveIMAPSyncState(state, folder);
  ReleaseSemaphore(G->globalSemaphore);
  return success;
}

static BOOL IMAPFolderHasNoMessages(const struct Folder *folder)
{
  APTR context;
  BOOL empty = TRUE;
  LONG error;

  if(folder->Total != 0)
    return FALSE;
  context = ObtainDirContextTags(EX_StringName, (IPTR)folder->Fullpath,
                                  EX_DataFields, EXF_TYPE|EXF_NAME, TAG_DONE);
  if(context == NULL)
    return FALSE;
  {
    struct ExamineData *ed;
    while((ed = ExamineDir(context)) != NULL)
    {
      const char *name = (const char *)ed->Name;
      if(EXD_IS_FILE(ed) &&
         (isValidMailFile(name) ||
          strnicmp(name, IMAP_DOWNLOAD_PREFIX, strlen(IMAP_DOWNLOAD_PREFIX)) == 0))
      {
        empty = FALSE;
        break;
      }
    }
  }
  error = IoErr();
  if(empty && error != 0 && error != ERROR_NO_MORE_ENTRIES)
    empty = FALSE;
  ReleaseDirContext(context);
  return empty;
}

static int IMAPPrepareTracking(struct IMAPTrackingRequest *request)
{
  struct IMAPSyncState state;
  struct IMAPStatus status = { 0 };
  enum IMAPStatusResult loaded;
  char path[SIZE_PATHFILE];
  BOOL freshRequired = FALSE;
  int result = IMAP_TRACK_ERROR;

  if(IsMainThread() == FALSE || !MA_GetIndex(request->folder))
    return IMAP_TRACK_ERROR;
  AddPath(path, request->folder->Fullpath, IMAP_STATUS_FILE, sizeof(path));
  ObtainSemaphore(G->globalSemaphore);
  if(!LoadIMAPSyncState(request->server, request->mailbox, request->folder, &state))
    goto out;
  loaded = IMAPStatusLoad(path, &status);
  if(loaded == IMAP_STATUS_ERROR)
    goto out;

  if(state.version == 1)
  {
    freshRequired = TRUE;
    goto out;
  }
  if(state.version == 0)
  {
    if(!IMAPFolderHasNoMessages(request->folder))
    {
      freshRequired = TRUE;
      goto out;
    }
    if(loaded == IMAP_STATUS_MISSING)
    {
      status.uidValidity = request->uidValidity;
      if(strlcpy(status.hostname, request->server->hostname, sizeof(status.hostname)) >= sizeof(status.hostname) ||
         strlcpy(status.username, request->server->username, sizeof(status.username)) >= sizeof(status.username) ||
         strlcpy(status.mailbox, request->mailbox, sizeof(status.mailbox)) >= sizeof(status.mailbox) ||
         !IMAPStatusSave(path, &status))
        goto out;
    }
    else if(!IMAPStatusMatchesMailbox(&status, request->server->hostname,
                                      request->server->username, request->mailbox,
                                      request->uidValidity) ||
            status.count != 0)
    {
      freshRequired = TRUE;
      goto out;
    }
    state.version = 2;
    state.uidValidity = request->uidValidity;
    state.lastUID = 0;
    if(!SaveIMAPSyncState(&state, request->folder))
      goto out;
  }
  else if(state.version != 2 || state.uidValidity != request->uidValidity ||
          loaded != IMAP_STATUS_OK ||
          !IMAPStatusMatchesMailbox(&status, request->server->hostname,
                                    request->server->username, request->mailbox,
                                    request->uidValidity))
  {
    goto out;
  }
  result = IMAP_TRACK_READY;

out:
  IMAPStatusFree(&status);
  ReleaseSemaphore(G->globalSemaphore);
  if(result == IMAP_TRACK_ERROR)
    ER_NewError(tr(freshRequired ? MSG_CO_IMAP_TRACKING_UNAVAILABLE : MSG_CO_IMAP_STATUS_ERROR),
                request->mailbox);
  return result;
}

static BOOL IMAPMailIsLoaded(const struct Folder *folder, const char *filename)
{
  BOOL found;
  LockMailList(folder->messages);
  found = FindMailByFilename(folder->messages, filename) != NULL;
  UnlockMailList(folder->messages);
  return found;
}

static int IMAPCommitTracking(struct IMAPTrackingRequest *request)
{
  struct IMAPStatus status = { 0 };
  struct IMAPStatusEntry *entry;
  struct ExtendedMail *email = NULL;
  struct Mail *mail = NULL;
  char temporaryName[32];
  char temporaryPath[SIZE_PATHFILE];
  char finalName[SIZE_MFILE];
  char finalPath[SIZE_PATHFILE];
  unsigned int flags = request->flags;
  int nameLength;
  int result = IMAP_TRACK_ERROR;

  if(IsMainThread() == FALSE || request->uid == 0 || !MA_GetIndex(request->folder))
    return IMAP_TRACK_ERROR;

  if(request->markAsNew && (flags & SFLAG_READ) == 0)
    setFlag(flags, SFLAG_NEW);
  nameLength = snprintf(temporaryName, sizeof(temporaryName), "%s%lu",
                        IMAP_DOWNLOAD_PREFIX, request->uid);
  if(nameLength < 0 || (size_t)nameLength >= sizeof(temporaryName))
    return IMAP_TRACK_ERROR;
  AddPath(temporaryPath, request->folder->Fullpath, temporaryName, sizeof(temporaryPath));

  if(IMAPStatusLoadFolder(request->folder, &status) != IMAP_STATUS_OK)
    goto out;
  if(request->server == NULL || request->mailbox == NULL ||
     !IMAPStatusMatchesMailbox(&status, request->server->hostname,
                               request->server->username, request->mailbox,
                               request->uidValidity))
    goto out;
  entry = IMAPStatusFindUID(&status, request->uid);
  if(entry != NULL)
  {
    if(strlcpy(finalName, entry->filename, sizeof(finalName)) >= sizeof(finalName))
      goto out;
  }
  else
  {
    if(MA_NewMailFile(request->folder, finalPath, sizeof(finalPath)) == FALSE ||
       strlcpy(finalName, FilePart(finalPath), sizeof(finalName)) >= sizeof(finalName) ||
       !IMAPStatusReserveMail(request->folder, request->uid, flags, finalName,
                              finalName, sizeof(finalName)))
      goto out;
    IMAPStatusFree(&status);
    if(IMAPStatusLoadFolder(request->folder, &status) != IMAP_STATUS_OK)
      goto out;
    entry = IMAPStatusFindUID(&status, request->uid);
    if(entry == NULL)
      goto out;
    strlcpy(finalName, entry->filename, sizeof(finalName));
  }
  AddPath(finalPath, request->folder->Fullpath, finalName, sizeof(finalPath));

  if(FileExists(finalPath) == FALSE)
  {
    if(FileExists(temporaryPath) == FALSE || Rename(temporaryPath, finalPath) == DOSFALSE)
      goto out;
  }

  if(IMAPMailIsLoaded(request->folder, finalName))
  {
    if(FileExists(temporaryPath) == TRUE)
      DeleteFile(temporaryPath);
    result = IMAP_TRACK_READY;
    goto out;
  }

  if((email = MA_ExamineMail(request->folder, finalName, FALSE)) == NULL ||
     (mail = CloneMail(&email->Mail)) == NULL)
    goto out;
  GetSysTimeUTC(&mail->transDate);
  mail->sflags = entry->localFlags;
  setPERValue(mail, entry->permanent);
  if(!AddMailToFolderChecked(mail, request->folder))
  {
    FreeMail(mail);
    mail = NULL;
    goto out;
  }

  if(request->folder == GetCurrentFolder())
    PushMethodOnStack(G->MA->GUI.PG_MAILLIST, 3, MUIM_NList_InsertSingle,
                      mail, MUIV_NList_Insert_Sorted);
  PushMethodOnStack(G->App, 3, MUIM_YAMApplication_DisplayStatistics,
                    request->folder, TRUE);
  if(FileExists(temporaryPath) == TRUE)
    DeleteFile(temporaryPath);
  result = IMAP_TRACK_READY;

out:
  if(email != NULL)
    MA_FreeEMailStruct(email);
  IMAPStatusFree(&status);
  if(result != IMAP_TRACK_READY)
    ER_NewError(tr(MSG_CO_IMAP_STATUS_ERROR), request->folder->Name);
  return result;
}

int IMAPProcessTracking(struct IMAPTrackingRequest *request)
{
  if(request == NULL || IsMainThread() == FALSE)
    return IMAP_TRACK_ERROR;
  if(request->action == IMAP_TRACK_PREPARE)
    return IMAPPrepareTracking(request);
  if(request->action == IMAP_TRACK_COMMIT)
    return IMAPCommitTracking(request);
  return IMAP_TRACK_ERROR;
}

static BOOL PrepareIMAPLocalTracking(struct Folder *folder, const struct MailServerNode *msn,
                                     const char *mailbox, unsigned long uidValidity)
{
  struct IMAPTrackingRequest request;
  memset(&request, 0, sizeof(request));
  request.action = IMAP_TRACK_PREPARE;
  request.folder = folder;
  request.server = msn;
  request.mailbox = mailbox;
  request.uidValidity = uidValidity;
  return PushMethodOnStackWait(G->App, 2, MUIM_YAMApplication_ProcessIMAPTracking,
                               &request) == IMAP_TRACK_READY;
}

///
// create or find the local folder for one IMAP mailbox
static struct Folder *EnsureIMAPLocalFolder(const struct MailServerNode *msn, const char *mailbox,
                                            char delimiter, int kind)
{
  return (struct Folder *)PushMethodOnStackWait(G->App, 5,
      MUIM_YAMApplication_EnsureIMAPFolder, msn, mailbox, delimiter, kind);
}

struct IMAPFetchData
{
  struct Connection *connection;
  struct Folder *folder;
  char mailPath[SIZE_PATHFILE];
  FILE *fh;
  unsigned int statusFlags;
  unsigned int responseFlags;
  unsigned long requestedUID;
  unsigned long responseUID;
  int responseDepth;
  BOOL markAsNew;
  BOOL foundLiteral;
  BOOL foundTarget;
  BOOL inFetch;
  BOOL responseHasFlags;
  BOOL responseHasLiteral;
  BOOL writeSuccess;
};

///
// Parse a complete FLAGS list without merging unrelated FETCH responses.
static BOOL ReadIMAPMessageFlags(const char **line, unsigned int *flags)
{
  const char *cursor = *line + 5;

  while(*cursor == ' ')
    cursor++;
  if(*cursor++ != '(')
    return FALSE;
  *flags = 0;
  while(*cursor != '\0' && *cursor != ')')
  {
    const char *flag;
    size_t flagLength;

    while(*cursor == ' ')
      cursor++;
    flag = cursor;
    while(*cursor != '\0' && *cursor != ')' && *cursor != ' ')
      cursor++;
    flagLength = (size_t)(cursor - flag);

    if(flagLength == 5 && strnicmp(flag, "\\Seen", flagLength) == 0)
      setFlag(*flags, SFLAG_READ);
    else if(flagLength == 9 && strnicmp(flag, "\\Answered", flagLength) == 0)
      setFlag(*flags, SFLAG_REPLIED);
    else if(flagLength == 8 && strnicmp(flag, "\\Flagged", flagLength) == 0)
      setFlag(*flags, SFLAG_MARKED);
  }
  if(*cursor != ')')
    return FALSE;
  *line = cursor + 1;
  return TRUE;
}

static BOOL IMAPHasTrailingLiteral(const char *line)
{
  size_t end = strcspn(line, "\r\n");
  size_t digits;

  if(end == 0 || line[--end] != '}')
    return FALSE;
  if(end > 0 && line[end - 1] == '+')
    end--;
  digits = end;
  while(end > 0 && isdigit((unsigned char)line[end - 1]))
    end--;
  return digits != end && end > 0 && line[end - 1] == '{';
}

///
// stream an IMAP message literal into its destination file
static BOOL ReceiveIMAPLiteral(struct IMAPFetchData *fetch, const unsigned long literalSize)
{
  char buffer[4096];
  char temporaryName[32];
  unsigned long remaining = literalSize;
  int nameLength;

  nameLength = snprintf(temporaryName, sizeof(temporaryName), "%s%lu",
                        IMAP_DOWNLOAD_PREFIX, fetch->requestedUID);
  if(nameLength >= 0 && (size_t)nameLength < sizeof(temporaryName))
  {
    AddPath(fetch->mailPath, fetch->folder->Fullpath, temporaryName, sizeof(fetch->mailPath));
    fetch->fh = fopen(fetch->mailPath, "wb");
  }
  if(fetch->fh == NULL)
    fetch->writeSuccess = FALSE;
  else
    setvbuf(fetch->fh, NULL, _IOFBF, SIZE_FILEBUF);

  while(remaining > 0)
  {
    int amount = (int)MIN(remaining, sizeof(buffer));
    int received = ReceiveBytesFromHost(fetch->connection, buffer, amount);

    if(received <= 0)
      return FALSE;

    if(fetch->fh != NULL && fwrite(buffer, 1, (size_t)received, fetch->fh) != (size_t)received)
      fetch->writeSuccess = FALSE;

    remaining -= (unsigned long)received;
  }

  return TRUE;
}

///
// store the message literal found in a FETCH response
static BOOL StoreIMAPFetchLiteral(const char *line, void *data)
{
  struct IMAPFetchData *fetch = data;
  const char *cursor = line;

  if(fetch->inFetch == FALSE)
  {
    char *end;
    unsigned long sequence;
    if(cursor[0] != '*' || cursor[1] != ' ' || !isdigit((unsigned char)cursor[2]))
      return !IMAPHasTrailingLiteral(line);
    errno = 0;
    sequence = strtoul(cursor + 2, &end, 10);
    if(strnicmp(end, " FETCH (", 8) != 0)
      return !IMAPHasTrailingLiteral(line);
    if(errno == ERANGE || sequence == 0)
      return FALSE;
#if ULONG_MAX > 4294967295UL
    if(sequence > 4294967295UL)
      return FALSE;
#endif
    cursor = end + 8;
    fetch->inFetch = TRUE;
    fetch->responseDepth = 1;
    fetch->responseUID = 0;
    fetch->responseFlags = 0;
    fetch->responseHasFlags = FALSE;
    fetch->responseHasLiteral = FALSE;
  }

  while(*cursor != '\0' && *cursor != '\r' && *cursor != '\n')
  {
    if(*cursor == '"' || *cursor == '[')
    {
      char close = *cursor++ == '"' ? '"' : ']';
      BOOL quoted = FALSE;
      while(*cursor != '\0' && *cursor != '\r' && *cursor != '\n')
      {
        if(*cursor == '\\' && (close == '"' || quoted == TRUE) && cursor[1] != '\0')
          cursor += 2;
        else if(close == ']' && *cursor == '"')
        {
          quoted = !quoted;
          cursor++;
        }
        else if(*cursor == close && quoted == FALSE)
          break;
        else
          cursor++;
      }
      if(*cursor++ != close)
        return FALSE;
    }
    else if(*cursor == '(')
    {
      fetch->responseDepth++;
      cursor++;
    }
    else if(*cursor == ')')
    {
      cursor++;
      if(--fetch->responseDepth == 0)
      {
        fetch->inFetch = FALSE;
        if(fetch->responseUID == fetch->requestedUID)
          fetch->foundTarget = TRUE;
        if(fetch->responseHasLiteral == TRUE)
        {
          if(fetch->responseUID != fetch->requestedUID || fetch->responseHasFlags == FALSE ||
             fetch->foundLiteral == TRUE)
            return FALSE;
          fetch->statusFlags = fetch->responseFlags;
          fetch->foundLiteral = TRUE;
        }
        while(*cursor == ' ' || *cursor == '\r' || *cursor == '\n')
          cursor++;
        return *cursor == '\0';
      }
    }
    else if(fetch->responseDepth == 1 &&
            (cursor == line || cursor[-1] == ' ' || cursor[-1] == '(') &&
            strnicmp(cursor, "UID ", 4) == 0)
    {
      char *end;
      unsigned long uid;
      if(!isdigit((unsigned char)cursor[4]) || fetch->responseUID != 0)
        return FALSE;
      errno = 0;
      uid = strtoul(cursor + 4, &end, 10);
      if(errno == ERANGE || uid == 0 || (*end != ' ' && *end != ')'))
        return FALSE;
#if ULONG_MAX > 4294967295UL
      if(uid > 4294967295UL)
        return FALSE;
#endif
      fetch->responseUID = uid;
      cursor = end;
    }
    else if(fetch->responseDepth == 1 &&
            (cursor == line || cursor[-1] == ' ' || cursor[-1] == '(') &&
            strnicmp(cursor, "FLAGS ", 6) == 0)
    {
      if(fetch->responseHasFlags == TRUE ||
         ReadIMAPMessageFlags(&cursor, &fetch->responseFlags) == FALSE)
        return FALSE;
      fetch->responseHasFlags = TRUE;
    }
    else if(fetch->responseDepth == 1 &&
            (cursor == line || cursor[-1] == ' ' || cursor[-1] == '(') &&
            strnicmp(cursor, "BODY[] ", 7) == 0)
    {
      char *end;
      unsigned long literalSize;

      cursor += 7;
      while(*cursor == ' ')
        cursor++;
      if(*cursor != '{' || !isdigit((unsigned char)cursor[1]) ||
         fetch->responseHasLiteral == TRUE || fetch->foundLiteral == TRUE ||
         (fetch->responseUID != 0 && fetch->responseUID != fetch->requestedUID))
        return FALSE;
      errno = 0;
      literalSize = strtoul(cursor + 1, &end, 10);
      if(errno == ERANGE || (*end != '}' && !(*end == '+' && end[1] == '}')))
        return FALSE;
      cursor = end + (*end == '+' ? 2 : 1);
      while(*cursor == '\r' || *cursor == '\n')
        cursor++;
      if(*cursor != '\0')
        return FALSE;
      fetch->responseHasLiteral = TRUE;
      return ReceiveIMAPLiteral(fetch, literalSize);
    }
    else if(*cursor == '{')
      return FALSE;
    else
      cursor++;
  }
  return FALSE;
}

///
// download and add one message to its local mailbox folder
static BOOL FetchIMAPMessage(struct Connection *conn, int *commandNumber, struct Folder *folder,
                             const struct MailServerNode *msn, const char *mailbox,
                             const unsigned long uidValidity, const unsigned long uid,
                             const BOOL markAsNew)
{
  char tag[16];
  char line[128];
  struct IMAPFetchData fetch;
  struct IMAPTrackingRequest request;
  BOOL responseSuccess;
  BOOL result = FALSE;
  int length;

  memset(&fetch, 0, sizeof(fetch));
  fetch.connection = conn;
  fetch.folder = folder;
  fetch.requestedUID = uid;
  fetch.markAsNew = markAsNew;
  fetch.writeSuccess = TRUE;

  snprintf(tag, sizeof(tag), "A%03d", *commandNumber);
  (*commandNumber)++;
  length = snprintf(line, sizeof(line), "%s UID FETCH %lu (UID FLAGS BODY.PEEK[])\r\n", tag, uid);
  if(length < 0 || (size_t)length >= sizeof(line) || SendLineToHost(conn, line) <= 0)
    return FALSE;

  responseSuccess = ReadIMAPResponse(conn, tag, StoreIMAPFetchLiteral, &fetch);
  if(fetch.fh != NULL && fclose(fetch.fh) != 0)
    fetch.writeSuccess = FALSE;

  if(responseSuccess == FALSE || fetch.writeSuccess == FALSE || fetch.inFetch == TRUE)
    goto cleanup;

  // The message may have been expunged after SEARCH returned its UID.
  if(fetch.foundLiteral == FALSE)
  {
    result = fetch.foundTarget == FALSE;
    goto cleanup;
  }

  memset(&request, 0, sizeof(request));
  request.action = IMAP_TRACK_COMMIT;
  request.folder = folder;
  request.server = msn;
  request.mailbox = mailbox;
  request.uidValidity = uidValidity;
  request.uid = uid;
  request.flags = fetch.statusFlags;
  request.markAsNew = markAsNew;
  result = PushMethodOnStackWait(G->App, 2, MUIM_YAMApplication_ProcessIMAPTracking,
                                 &request) == IMAP_TRACK_READY;

cleanup:
  if(result == FALSE)
    setFlag(folder->Flags, FOFL_MODIFY);
  return result;
}

///
// select one remote mailbox and download messages with new UIDs
static BOOL SynchronizeIMAPMailbox(struct Connection *conn, struct MailServerNode *msn,
                                   const char *mailbox, char delimiter, int kind, int *commandNumber)
{
  char command[SIZE_PATHFILE + 32];
  char *cursor;
  size_t remaining;
  struct IMAPSelection selection = { 0, 0 };
  struct IMAPSyncState state;
  struct Folder *folder;
  unsigned long lowUID;
  BOOL markAsNew;
  int length;

  if(strlen(mailbox) >= sizeof(state.mailbox) ||
     (folder = EnsureIMAPLocalFolder(msn, mailbox, delimiter, kind)) == NULL)
    return FALSE;

  length = snprintf(command, sizeof(command), "SELECT ");
  if(length < 0 || (size_t)length >= sizeof(command))
    return FALSE;
  cursor = command + length;
  remaining = sizeof(command) - (size_t)length;
  if(AppendQuotedString(&cursor, &remaining, mailbox, FALSE) == FALSE)
    return FALSE;

  if(SendIMAPCommand(conn, commandNumber, command, FALSE, ReadSelectionInfo, &selection) == FALSE ||
     selection.uidValidity == 0 || selection.uidNext == 0)
    return FALSE;

  if(LoadIMAPSyncStateLocked(msn, mailbox, folder, &state) == FALSE)
    return FALSE;

  if(state.uidValidity != 0 && state.uidValidity != selection.uidValidity)
  {
    E(DBF_NET, "IMAP UIDVALIDITY changed for mailbox '%s'; existing local messages were preserved", mailbox);
    ER_NewError(tr(MSG_CO_IMAP_UIDVALIDITY_CHANGED), mailbox);
    return FALSE;
  }

  // Only flag arrivals as new after an initial sync with this UIDVALIDITY.
  markAsNew = state.uidValidity == selection.uidValidity && state.uidValidity != 0;
  if(PrepareIMAPLocalTracking(folder, msn, mailbox, selection.uidValidity) == FALSE ||
     LoadIMAPSyncStateLocked(msn, mailbox, folder, &state) == FALSE ||
     state.version != 2 || state.uidValidity != selection.uidValidity)
    return FALSE;

  if(state.lastUID >= selection.uidNext - 1)
    return TRUE;

  lowUID = state.lastUID + 1;
  while(lowUID < selection.uidNext)
  {
    struct IMAPSearchResult search;
    unsigned long lastUID = selection.uidNext - 1;
    unsigned long highUID = lastUID - lowUID < IMAP_UID_BATCH_SIZE - 1 ? lastUID : lowUID + IMAP_UID_BATCH_SIZE - 1;
    size_t i;

    memset(&search, 0, sizeof(search));
    length = snprintf(command, sizeof(command), "UID SEARCH UID %lu:%lu", lowUID, highUID);
    if(length < 0 || (size_t)length >= sizeof(command) ||
       SendIMAPCommand(conn, commandNumber, command, FALSE, CollectSearchResults, &search) == FALSE)
      return FALSE;

    for(i = 0; i < search.count; i++)
    {
      if(search.uids[i] < lowUID || search.uids[i] > highUID ||
         FetchIMAPMessage(conn, commandNumber, folder, msn, mailbox,
                          selection.uidValidity, search.uids[i], markAsNew) == FALSE)
        return FALSE;

      state.lastUID = search.uids[i];
      if(SaveIMAPSyncStateLocked(&state, folder) == FALSE)
        return FALSE;
    }

    state.lastUID = highUID;
    if(SaveIMAPSyncStateLocked(&state, folder) == FALSE)
      return FALSE;

    lowUID = highUID + 1;
  }

  return TRUE;
}

///
// synchronize all selectable mailboxes for one IMAP account
BOOL SyncIMAPMailboxes(struct MailServerNode *msn)
{
  struct Connection *conn = NULL;
  struct IMAPMailbox *mailboxes = NULL;
  struct IMAPMailbox *mailbox;
  BOOL success = FALSE;
  int commandNumber = 1;

  ENTER();

  if((conn = ConnectToIMAPServer(msn, &commandNumber)) != NULL &&
     SendIMAPCommand(conn, &commandNumber, "LIST \"\" \"*\"", FALSE, CollectMailbox, &mailboxes) == TRUE)
  {
    success = TRUE;
    for(mailbox = mailboxes; mailbox != NULL; mailbox = mailbox->next)
    {
      if(SynchronizeIMAPMailbox(conn, msn, mailbox->name, mailbox->delimiter, mailbox->sortOrder, &commandNumber) == FALSE)
      {
        success = FALSE;
        break;
      }
    }

    if(success == TRUE)
      SendIMAPCommand(conn, &commandNumber, "LOGOUT", FALSE, NULL, NULL);
  }

  while(mailboxes != NULL)
  {
    struct IMAPMailbox *next = mailboxes->next;
    free(mailboxes->name);
    free(mailboxes);
    mailboxes = next;
  }

  if(conn != NULL)
    DeleteConnection(conn);

  D(DBF_NET, "IMAP mailbox synchronization for '%s' %s",
    msn != NULL ? msn->hostname : "(null)", success == TRUE ? "succeeded" : "failed");
  RETURN(success);
  return success;
}

///
// test an IMAP account by establishing a session and authenticating
BOOL TestIMAPConnection(struct MailServerNode *msn)
{
  struct Connection *conn = NULL;
  BOOL success = FALSE;
  int commandNumber = 1;

  ENTER();

  if((conn = ConnectToIMAPServer(msn, &commandNumber)) != NULL)
  {
    success = TRUE;
    SendIMAPCommand(conn, &commandNumber, "LOGOUT", FALSE, NULL, NULL);
    DeleteConnection(conn);
  }

  D(DBF_NET, "IMAP connection test for '%s' %s", msn != NULL ? msn->hostname : "(null)", success ? "succeeded" : "failed");
  RETURN(success);
  return success;
}
