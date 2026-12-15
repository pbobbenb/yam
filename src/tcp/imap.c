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
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include <mui/NList_mcc.h>
#include <proto/dos.h>

#include "YAM.h"
#include "YAM_mainFolder.h"
#include "YAM_folderconfig.h"
#include "YAM_stringsizes.h"
#include "YAM_utilities.h"

#include "mui/YAMApplication.h"

#include "FileInfo.h"
#include "MailList.h"
#include "MailServers.h"
#include "MethodStack.h"
#include "tcp/Connection.h"
#include "tcp/imap.h"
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
  BOOL handlerSuccess = TRUE;
  int read;

  while((read = ReceiveLineFromHost(conn, line, sizeof(line))) > 0)
  {
    size_t lineLength = strlen(line);

    if(lineLength > tagLength && strncmp(line, tag, tagLength) == 0 && line[tagLength] == ' ')
    {
      const char *status = line + tagLength + 1;
      size_t statusLength = strlen(status);

      success = statusLength >= 2 && strnicmp(status, "OK", 2) == 0 &&
                (status[2] == ' ' || status[2] == '\r' || status[2] == '\n' || status[2] == '\0');
      break;
    }

    if(handler != NULL && handler(line, data) == FALSE)
      handlerSuccess = FALSE;
  }

  return success && handlerSuccess;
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
// read UIDVALIDITY and UIDNEXT from SELECT responses
static BOOL ReadSelectionInfo(const char *line, void *data)
{
  struct IMAPSelection *selection = data;
  const char *p = line;

  while((p = strchr(p, '[')) != NULL)
  {
    p++;
    if(strnicmp(p, "UIDVALIDITY ", 12) == 0)
      selection->uidValidity = strtoul(p + 12, NULL, 10);
    else if(strnicmp(p, "UIDNEXT ", 8) == 0)
      selection->uidNext = strtoul(p + 8, NULL, 10);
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

    uid = strtoul(cursor, &end, 10);
    if(end == cursor || uid == 0 || search->count >= IMAP_UID_BATCH_SIZE)
      return FALSE;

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
  char line[SIZE_PATHFILE];
  FILE *fh;
  BOOL success;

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
  if(strcmp(line, "YAM-IMAP-SYNC 1") != 0)
  {
    fclose(fh);
    return FALSE;
  }

  while(fgets(line, sizeof(line), fh) != NULL)
  {
    char *value = strchr(line, '=');
    if(value == NULL)
      continue;

    *value++ = '\0';
    value[strcspn(value, "\r\n")] = '\0';
    if(strcmp(line, "Mailbox") == 0)
      strlcpy(state->mailbox, value, sizeof(state->mailbox));
    else if(strcmp(line, "Server") == 0)
      strlcpy(state->hostname, value, sizeof(state->hostname));
    else if(strcmp(line, "User") == 0)
      strlcpy(state->username, value, sizeof(state->username));
    else if(strcmp(line, "UIDVALIDITY") == 0)
      state->uidValidity = strtoul(value, NULL, 10);
    else if(strcmp(line, "LastUID") == 0)
      state->lastUID = strtoul(value, NULL, 10);
  }

  success = ferror(fh) == 0;
  if(fclose(fh) != 0)
    success = FALSE;
  if(success == FALSE)
    return FALSE;

  return strcmp(state->mailbox, mailbox) == 0 &&
         strcmp(state->hostname, msn->hostname) == 0 &&
         strcmp(state->username, msn->username) == 0;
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

  if(RestoreIMAPSyncState(folder) == FALSE)
    return FALSE;

  AddPath(filename, folder->Fullpath, IMAP_STATE_FILE, sizeof(filename));
  AddPath(backup, folder->Fullpath, IMAP_STATE_BACKUP, sizeof(backup));
  if(snprintf(temporary, sizeof(temporary), "%s.tmp", filename) >= (int)sizeof(temporary))
    return FALSE;

  if((fh = fopen(temporary, "w")) == NULL)
    return FALSE;

  fprintf(fh, "YAM-IMAP-SYNC 1\n");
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
  BOOL markAsNew;
  BOOL foundLiteral;
  BOOL writeSuccess;
};

///
// capture message flags from an untagged FETCH response
static void ReadIMAPMessageFlags(const char *line, struct IMAPFetchData *fetch)
{
  const char *cursor;
  const char *end;

  if((cursor = strcasestr(line, "FLAGS (")) == NULL ||
     (end = strchr(cursor + 7, ')')) == NULL)
    return;

  cursor += 7;
  while(cursor < end)
  {
    const char *flag;
    size_t flagLength;

    while(cursor < end && isspace((unsigned char)*cursor))
      cursor++;
    flag = cursor;
    while(cursor < end && !isspace((unsigned char)*cursor))
      cursor++;
    flagLength = (size_t)(cursor - flag);

    if(flagLength == 5 && strnicmp(flag, "\\Seen", flagLength) == 0)
      setFlag(fetch->statusFlags, SFLAG_READ);
    else if(flagLength == 9 && strnicmp(flag, "\\Answered", flagLength) == 0)
      setFlag(fetch->statusFlags, SFLAG_REPLIED);
    else if(flagLength == 8 && strnicmp(flag, "\\Flagged", flagLength) == 0)
      setFlag(fetch->statusFlags, SFLAG_MARKED);
  }
}

///
// stream an IMAP message literal into its destination file
static BOOL ReceiveIMAPLiteral(struct IMAPFetchData *fetch, const unsigned long literalSize)
{
  char buffer[4096];
  unsigned long remaining = literalSize;

  if(MA_NewMailFile(fetch->folder, fetch->mailPath, sizeof(fetch->mailPath)) == TRUE)
    fetch->fh = fopen(fetch->mailPath, "wb");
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

  fetch->foundLiteral = TRUE;
  return TRUE;
}

///
// store the message literal found in a FETCH response
static BOOL StoreIMAPFetchLiteral(const char *line, void *data)
{
  struct IMAPFetchData *fetch = data;
  const char *open;
  char *end;
  unsigned long literalSize;

  ReadIMAPMessageFlags(line, fetch);
  if(strstr(line, "FETCH") == NULL || fetch->foundLiteral == TRUE)
    return TRUE;

  open = strrchr(line, '{');
  if(open == NULL)
    return TRUE;

  literalSize = strtoul(open + 1, &end, 10);
  if(end == open + 1 || (*end != '}' && !(*end == '+' && end[1] == '}')))
    return FALSE;

  return ReceiveIMAPLiteral(fetch, literalSize);
}

///
// download and add one message to its local mailbox folder
static BOOL FetchIMAPMessage(struct Connection *conn, int *commandNumber, struct Folder *folder,
                             const unsigned long uid, const BOOL markAsNew)
{
  char tag[16];
  char line[128];
  struct IMAPFetchData fetch;
  struct ExtendedMail *email = NULL;
  BOOL responseSuccess;
  BOOL result = FALSE;
  int length;

  memset(&fetch, 0, sizeof(fetch));
  fetch.connection = conn;
  fetch.folder = folder;
  fetch.markAsNew = markAsNew;
  fetch.writeSuccess = TRUE;

  snprintf(tag, sizeof(tag), "A%03d", *commandNumber);
  (*commandNumber)++;
  length = snprintf(line, sizeof(line), "%s UID FETCH %lu (FLAGS BODY.PEEK[])\r\n", tag, uid);
  if(length < 0 || (size_t)length >= sizeof(line) || SendLineToHost(conn, line) <= 0)
    return FALSE;

  responseSuccess = ReadIMAPResponse(conn, tag, StoreIMAPFetchLiteral, &fetch);
  if(fetch.fh != NULL && fclose(fetch.fh) != 0)
    fetch.writeSuccess = FALSE;

  if(responseSuccess == FALSE || fetch.writeSuccess == FALSE)
    goto cleanup;

  // The message may have been expunged after SEARCH returned its UID.
  if(fetch.foundLiteral == FALSE)
  {
    result = TRUE;
    goto cleanup;
  }

  if((email = MA_ExamineMail(folder, FilePart(fetch.mailPath), FALSE)) == NULL)
    goto cleanup;

  if(email->messageID != NULL && email->messageID[0] != '\0' &&
     FindMailByMsgID(folder, email->messageID) != NULL)
  {
    DeleteFile(fetch.mailPath);
    result = TRUE;
    goto cleanup;
  }

  {
    struct Mail *mail;

    if((mail = CloneMail(&email->Mail)) == NULL)
      goto cleanup;

    GetSysTimeUTC(&mail->transDate);
    mail->sflags = fetch.statusFlags;
    if(fetch.markAsNew == TRUE && (fetch.statusFlags & SFLAG_READ) == 0)
      setFlag(mail->sflags, SFLAG_NEW);
    AddMailToFolder(mail, folder);
    MA_UpdateMailFile(mail);

    if(folder == GetCurrentFolder())
      PushMethodOnStack(G->MA->GUI.PG_MAILLIST, 3, MUIM_NList_InsertSingle, mail, MUIV_NList_Insert_Sorted);
    PushMethodOnStack(G->App, 3, MUIM_YAMApplication_DisplayStatistics, folder, TRUE);
    result = TRUE;
  }

cleanup:
  if(email != NULL)
    MA_FreeEMailStruct(email);
  if(result == FALSE)
  {
    if(fetch.mailPath[0] != '\0')
      DeleteFile(fetch.mailPath);
    setFlag(folder->Flags, FOFL_MODIFY);
  }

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

  if(LoadIMAPSyncState(msn, mailbox, folder, &state) == FALSE)
    return FALSE;

  // Only flag arrivals as new after an initial sync with this UIDVALIDITY.
  markAsNew = state.uidValidity == selection.uidValidity && state.uidValidity != 0;
  if(state.uidValidity != selection.uidValidity)
  {
    state.uidValidity = selection.uidValidity;
    state.lastUID = 0;
    if(SaveIMAPSyncState(&state, folder) == FALSE)
      return FALSE;
  }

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
         FetchIMAPMessage(conn, commandNumber, folder, search.uids[i], markAsNew) == FALSE)
        return FALSE;

      state.lastUID = search.uids[i];
      if(SaveIMAPSyncState(&state, folder) == FALSE)
        return FALSE;
    }

    state.lastUID = highUID;
    if(SaveIMAPSyncState(&state, folder) == FALSE)
      return FALSE;

    lowUID = highUID + 1;
  }

  return TRUE;
}

///
// discover or synchronize all selectable mailboxes for one IMAP account
static BOOL ProcessIMAPMailboxes(struct MailServerNode *msn, BOOL download)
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
      if((download == TRUE &&
          SynchronizeIMAPMailbox(conn, msn, mailbox->name, mailbox->delimiter, mailbox->sortOrder, &commandNumber) == FALSE) ||
         (download == FALSE &&
          EnsureIMAPLocalFolder(msn, mailbox->name, mailbox->delimiter, mailbox->sortOrder) == NULL))
      {
        success = FALSE;
        break;
      }
    }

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

  D(DBF_NET, "IMAP mailbox %s for '%s' %s", download ? "synchronization" : "discovery",
    msn != NULL ? msn->hostname : "(null)", success == TRUE ? "succeeded" : "failed");
  RETURN(success);
  return success;
}

///
BOOL DiscoverIMAPMailboxes(struct MailServerNode *msn)
{
  return ProcessIMAPMailboxes(msn, FALSE);
}

BOOL SyncIMAPMailboxes(struct MailServerNode *msn)
{
  return ProcessIMAPMailboxes(msn, TRUE);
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
