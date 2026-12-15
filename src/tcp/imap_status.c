/***************************************************************************

 YAM - Yet Another Mailer
 Copyright (C) 2000-2025 YAM Open Source Team

 This program is free software; you can redistribute it and/or modify
 it under the terms of the GNU General Public License as published by
 the Free Software Foundation; either version 2 of the License, or
 (at your option) any later version.

***************************************************************************/

#include "imap_status.h"

#include <ctype.h>
#include <errno.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define IMAP_STATUS_MAX_UID 4294967295UL
#define IMAP_STATUS_LINE_SIZE (SIZE_PATHFILE * 2 + 32)

static int ValidFilename(const char *filename)
{
  size_t i;
  size_t length = strlen(filename);

  if(length < 17 || length >= sizeof(((struct IMAPStatusEntry *)0)->filename) ||
     filename[12] != '.' || filename[16] != ',')
    return 0;
  for(i = 0; i < length; i++)
  {
    unsigned char c = (unsigned char)filename[i];
    if(c < 33 || c > 126 || c == '/' || c == ':' || c == '\\')
      return 0;
    if(i >= 13 && i <= 15 && !isdigit(c))
      return 0;
  }
  return 1;
}

static int CompareNames(const char *a, const char *b)
{
  while(*a != '\0' && *b != '\0')
  {
    int diff = tolower((unsigned char)*a++) - tolower((unsigned char)*b++);
    if(diff != 0)
      return diff;
  }
  return (unsigned char)*a - (unsigned char)*b;
}

static int CompareFilenames(const void *a, const void *b)
{
  const char *left = *(const char *const *)a;
  const char *right = *(const char *const *)b;
  return CompareNames(left, right);
}

static int CompareFilenameEntries(const void *a, const void *b)
{
  const struct IMAPStatusEntry *left = *(const struct IMAPStatusEntry *const *)a;
  const struct IMAPStatusEntry *right = *(const struct IMAPStatusEntry *const *)b;
  return CompareNames(left->filename, right->filename);
}

static int ValidStatus(const struct IMAPStatus *status)
{
  const char **names;
  size_t i;
  int valid = 1;

  if(status == NULL || status->uidValidity == 0 ||
     memchr(status->hostname, '\0', sizeof(status->hostname)) == NULL ||
     memchr(status->username, '\0', sizeof(status->username)) == NULL ||
     memchr(status->mailbox, '\0', sizeof(status->mailbox)) == NULL ||
     status->hostname[0] == '\0' || status->mailbox[0] == '\0' ||
     (status->count != 0 && status->entries == NULL))
    return 0;
#if ULONG_MAX > 4294967295UL
  if(status->uidValidity > IMAP_STATUS_MAX_UID)
    return 0;
#endif
  if(status->count == 0)
    return 1;
  if(status->count > (size_t)-1 / sizeof(*names) ||
     (names = malloc(status->count * sizeof(*names))) == NULL)
    return 0;
  for(i = 0; i < status->count; i++)
  {
    const struct IMAPStatusEntry *entry = &status->entries[i];
    if(entry->uid == 0 ||
#if ULONG_MAX > 4294967295UL
       entry->uid > IMAP_STATUS_MAX_UID ||
#endif
       (entry->syncedRead != 0 && entry->syncedRead != 1) ||
       entry->permanent > 7 ||
       memchr(entry->filename, '\0', sizeof(entry->filename)) == NULL ||
       !ValidFilename(entry->filename) ||
       (i > 0 && entry->uid <= status->entries[i - 1].uid))
    {
      valid = 0;
      break;
    }
    names[i] = entry->filename;
  }
  if(valid)
  {
    qsort(names, status->count, sizeof(*names), CompareFilenames);
    for(i = 1; i < status->count; i++)
      if(CompareNames(names[i - 1], names[i]) == 0)
      {
        valid = 0;
        break;
      }
  }
  free(names);
  return valid;
}

struct IMAPStatusEntry *IMAPStatusFindFilename(const struct IMAPStatus *status,
                                               const char *filename)
{
  size_t i;
  if(status == NULL || filename == NULL)
    return NULL;
  if(status->filenameIndex != NULL)
  {
    size_t low = 0, high = status->count;
    while(low < high)
    {
      size_t mid = low + (high - low) / 2;
      int comparison = CompareNames(status->filenameIndex[mid]->filename, filename);
      if(comparison < 0)
        low = mid + 1;
      else
        high = mid;
    }
    return low < status->count &&
           CompareNames(status->filenameIndex[low]->filename, filename) == 0 ?
           status->filenameIndex[low] : NULL;
  }
  for(i = 0; i < status->count; i++)
    if(CompareNames(status->entries[i].filename, filename) == 0)
      return &status->entries[i];
  return NULL;
}

struct IMAPStatusEntry *IMAPStatusFindUID(const struct IMAPStatus *status,
                                          unsigned long uid)
{
  size_t low = 0, high;
  if(status == NULL || uid == 0)
    return NULL;
  high = status->count;
  while(low < high)
  {
    size_t mid = low + (high - low) / 2;
    if(status->entries[mid].uid < uid)
      low = mid + 1;
    else
      high = mid;
  }
  return low < status->count && status->entries[low].uid == uid ? &status->entries[low] : NULL;
}

int IMAPStatusAddEntry(struct IMAPStatus *status, const struct IMAPStatusEntry *entry)
{
  struct IMAPStatusEntry copy, *entries;
  size_t low, high;

  if(entry == NULL || !ValidStatus(status))
    return 0;
  copy = *entry;
  if(copy.uid == 0 ||
#if ULONG_MAX > 4294967295UL
     copy.uid > IMAP_STATUS_MAX_UID ||
#endif
     (copy.syncedRead != 0 && copy.syncedRead != 1) || copy.permanent > 7 ||
     memchr(copy.filename, '\0', sizeof(copy.filename)) == NULL ||
     !ValidFilename(copy.filename) ||
     IMAPStatusFindFilename(status, copy.filename) != NULL ||
     status->count >= (size_t)-1 / sizeof(*entries))
    return 0;

  low = 0;
  high = status->count;
  while(low < high)
  {
    size_t mid = low + (high - low) / 2;
    if(status->entries[mid].uid < copy.uid)
      low = mid + 1;
    else
      high = mid;
  }
  if(low < status->count && status->entries[low].uid == copy.uid)
    return 0;
  entries = realloc(status->entries, (status->count + 1) * sizeof(*entries));
  if(entries == NULL)
    return 0;
  free(status->filenameIndex);
  status->filenameIndex = NULL;
  status->entries = entries;
  memmove(&entries[low + 1], &entries[low], (status->count - low) * sizeof(*entries));
  entries[low] = copy;
  status->count++;
  return 1;
}

int IMAPStatusSame(const struct IMAPStatus *left, const struct IMAPStatus *right)
{
  size_t i;
  if(left->uidValidity != right->uidValidity || left->count != right->count ||
     strcmp(left->hostname, right->hostname) != 0 ||
     strcmp(left->username, right->username) != 0 ||
     strcmp(left->mailbox, right->mailbox) != 0)
    return 0;
  for(i = 0; i < left->count; i++)
  {
    const struct IMAPStatusEntry *a = &left->entries[i], *b = &right->entries[i];
    if(a->uid != b->uid || a->localFlags != b->localFlags ||
       a->syncedRead != b->syncedRead || a->permanent != b->permanent ||
       strcmp(a->filename, b->filename) != 0)
      return 0;
  }
  return 1;
}

static int ParseNumber(const char **cursor, unsigned long max, unsigned long *value)
{
  char *end;
  if(!isdigit((unsigned char)**cursor))
    return 0;
  errno = 0;
  *value = strtoul(*cursor, &end, 10);
  if(errno == ERANGE || *value > max || (*end != ' ' && *end != '\n'))
    return 0;
  *cursor = end;
  return 1;
}

static int HexDigit(int c)
{
  if(c >= '0' && c <= '9')
    return c - '0';
  if(c >= 'a' && c <= 'f')
    return c - 'a' + 10;
  return -1;
}

static int ReadEncodedLine(FILE *fh, const char *label, char *value, size_t size)
{
  char line[IMAP_STATUS_LINE_SIZE];
  size_t labelLength = strlen(label), length, i;

  if(fgets(line, sizeof(line), fh) == NULL ||
     strncmp(line, label, labelLength) != 0)
    return 0;
  length = strlen(line + labelLength);
  if(length == 0 || line[labelLength + length - 1] != '\n' ||
     (length - 1) % 2 != 0 || (length - 1) / 2 >= size)
    return 0;
  for(i = 0; i < (length - 1) / 2; i++)
  {
    int high = HexDigit((unsigned char)line[labelLength + i * 2]);
    int low = HexDigit((unsigned char)line[labelLength + i * 2 + 1]);
    if(high < 0 || low < 0 || (high == 0 && low == 0))
      return 0;
    value[i] = (char)((high << 4) | low);
  }
  value[i] = '\0';
  return 1;
}

static void WriteEncodedLine(FILE *fh, const char *label, const char *value)
{
  static const char hex[] = "0123456789abcdef";
  const unsigned char *p;

  fputs(label, fh);
  for(p = (const unsigned char *)value; *p != '\0'; p++)
  {
    fputc(hex[*p >> 4], fh);
    fputc(hex[*p & 15], fh);
  }
  fputc('\n', fh);
}

int IMAPStatusMatchesMailbox(const struct IMAPStatus *status, const char *hostname,
                             const char *username, const char *mailbox,
                             unsigned long uidValidity)
{
  return hostname != NULL && username != NULL && mailbox != NULL &&
         ValidStatus(status) && status->uidValidity == uidValidity &&
         strcmp(status->hostname, hostname) == 0 &&
         strcmp(status->username, username) == 0 &&
         strcmp(status->mailbox, mailbox) == 0;
}

void IMAPStatusFree(struct IMAPStatus *status)
{
  if(status != NULL)
  {
    free(status->filenameIndex);
    free(status->entries);
    memset(status, 0, sizeof(*status));
  }
}

/* Caller supplies an empty status. A failed parse never exposes partial data. */
enum IMAPStatusResult IMAPStatusLoad(const char *filename, struct IMAPStatus *status)
{
  struct IMAPStatus result = { 0 };
  char line[IMAP_STATUS_LINE_SIZE];
  char *backup;
  size_t pathLength;
  unsigned long count;
  const char *cursor;
  FILE *fh;
  size_t capacity = 0;
  int ok = 0;

  if(filename == NULL || status == NULL || status->entries != NULL ||
     status->filenameIndex != NULL || status->count != 0)
    return IMAP_STATUS_ERROR;
  fh = fopen(filename, "r");
  if(fh == NULL)
  {
    if(errno != ENOENT)
      return IMAP_STATUS_ERROR;
    pathLength = strlen(filename);
    if(pathLength > (size_t)-1 - 5 || (backup = malloc(pathLength + 5)) == NULL)
      return IMAP_STATUS_ERROR;
    sprintf(backup, "%s.bak", filename);
    fh = fopen(backup, "r");
    free(backup);
    if(fh == NULL)
      return errno == ENOENT ? IMAP_STATUS_MISSING : IMAP_STATUS_ERROR;
  }

  if(fgets(line, sizeof(line), fh) == NULL || strcmp(line, "YAM-IMAP-STATUS 1\n") != 0 ||
     !ReadEncodedLine(fh, "HOST ", result.hostname, sizeof(result.hostname)) ||
     !ReadEncodedLine(fh, "USER ", result.username, sizeof(result.username)) ||
     !ReadEncodedLine(fh, "MAILBOX ", result.mailbox, sizeof(result.mailbox)) ||
     fgets(line, sizeof(line), fh) == NULL || strncmp(line, "UIDVALIDITY ", 12) != 0)
    goto out;
  cursor = line + 12;
  if(!ParseNumber(&cursor, IMAP_STATUS_MAX_UID, &result.uidValidity) ||
     strcmp(cursor, "\n") != 0 ||
     fgets(line, sizeof(line), fh) == NULL || strncmp(line, "COUNT ", 6) != 0)
    goto out;
  cursor = line + 6;
  if(!ParseNumber(&cursor, ULONG_MAX, &count) || strcmp(cursor, "\n") != 0)
    goto out;

  while(fgets(line, sizeof(line), fh) != NULL)
  {
    struct IMAPStatusEntry entry;
    struct IMAPStatusEntry *entries;
    unsigned long flags, read, permanent;
    size_t filenameLength;

    memset(&entry, 0, sizeof(entry));
    cursor = line;
    if(!ParseNumber(&cursor, IMAP_STATUS_MAX_UID, &entry.uid) || *cursor++ != ' ' ||
       !ParseNumber(&cursor, UINT_MAX, &flags) || *cursor++ != ' ' ||
       !ParseNumber(&cursor, 1, &read) || *cursor++ != ' ' ||
       !ParseNumber(&cursor, 7, &permanent) || *cursor++ != ' ')
      goto out;
    filenameLength = strcspn(cursor, "\n");
    if(filenameLength == 0 || filenameLength >= sizeof(entry.filename) ||
       strcmp(cursor + filenameLength, "\n") != 0 || result.count >= count ||
       result.count >= (size_t)-1 / sizeof(*entries))
      goto out;
    memcpy(entry.filename, cursor, filenameLength);
    entry.localFlags = (unsigned int)flags;
    entry.syncedRead = (int)read;
    entry.permanent = (unsigned int)permanent;
    if(result.count == capacity)
    {
      size_t next = capacity == 0 ? 16 : capacity;
      if(capacity != 0)
      {
        if(capacity > (size_t)-1 / 2)
          goto out;
        next *= 2;
      }
      if(next > (size_t)-1 / sizeof(*entries) ||
         (entries = realloc(result.entries, next * sizeof(*entries))) == NULL)
        goto out;
      result.entries = entries;
      capacity = next;
    }
    result.entries[result.count++] = entry;
  }

  if(ferror(fh) == 0 && result.count == count && ValidStatus(&result))
  {
    if(result.count == 0)
      ok = 1;
    else if(result.count <= (size_t)-1 / sizeof(*result.filenameIndex) &&
            (result.filenameIndex = malloc(result.count * sizeof(*result.filenameIndex))) != NULL)
    {
      size_t i;
      for(i = 0; i < result.count; i++)
        result.filenameIndex[i] = &result.entries[i];
      qsort(result.filenameIndex, result.count, sizeof(*result.filenameIndex), CompareFilenameEntries);
      ok = 1;
    }
  }

out:
  if(fclose(fh) != 0)
    ok = 0;
  if(!ok)
  {
    IMAPStatusFree(&result);
    return IMAP_STATUS_ERROR;
  }
  *status = result;
  return IMAP_STATUS_OK;
}

/* Preserve the old snapshot until the replacement has been fully written. */
int IMAPStatusSave(const char *filename, const struct IMAPStatus *status)
{
  struct IMAPStatus previous = { 0 };
  enum IMAPStatusResult loadResult;
  char *temporary, *backup;
  size_t length, i;
  FILE *fh;
  int hadOriginal, temporaryCreated = 0, ok = 0;

  if(filename == NULL || !ValidStatus(status) ||
     (size_t)(unsigned long)status->count != status->count)
    return 0;
  loadResult = IMAPStatusLoad(filename, &previous);
  if(loadResult == IMAP_STATUS_OK &&
     !IMAPStatusMatchesMailbox(&previous, status->hostname, status->username,
                               status->mailbox, status->uidValidity))
  {
    IMAPStatusFree(&previous);
    return 0;
  }
  IMAPStatusFree(&previous);
  if(loadResult == IMAP_STATUS_ERROR)
    return 0;
  length = strlen(filename);
  if(length > (size_t)-1 - 5)
    return 0;
  temporary = malloc(length + 5);
  backup = malloc(length + 5);
  if(temporary == NULL || backup == NULL)
    goto out;
  sprintf(temporary, "%s.tmp", filename);
  sprintf(backup, "%s.bak", filename);

  /* Recover an interrupted replacement before touching either snapshot. */
  fh = fopen(filename, "r");
  if(fh == NULL && errno != ENOENT)
    goto out;
  hadOriginal = fh != NULL;
  if(fh != NULL && fclose(fh) != 0)
    goto out;
  if(!hadOriginal)
  {
    fh = fopen(backup, "r");
    if(fh != NULL)
    {
      if(fclose(fh) != 0 || rename(backup, filename) != 0)
        goto out;
      hadOriginal = 1;
    }
    else if(errno != ENOENT)
      goto out;
  }

  fh = fopen(temporary, "w");
  if(fh == NULL)
    goto out;
  temporaryCreated = 1;
  fputs("YAM-IMAP-STATUS 1\n", fh);
  WriteEncodedLine(fh, "HOST ", status->hostname);
  WriteEncodedLine(fh, "USER ", status->username);
  WriteEncodedLine(fh, "MAILBOX ", status->mailbox);
  fprintf(fh, "UIDVALIDITY %lu\nCOUNT %lu\n",
          status->uidValidity, (unsigned long)status->count);
  for(i = 0; i < status->count; i++)
    fprintf(fh, "%lu %u %d %u %s\n", status->entries[i].uid, status->entries[i].localFlags,
            status->entries[i].syncedRead, status->entries[i].permanent, status->entries[i].filename);
  ok = ferror(fh) == 0;
  if(fclose(fh) != 0)
    ok = 0;
  if(!ok)
    goto out;

  ok = 0;
  if(hadOriginal)
  {
    if(remove(backup) != 0 && errno != ENOENT)
      goto out;
    if(rename(filename, backup) != 0)
      goto out;
  }
  if(rename(temporary, filename) == 0)
    ok = 1;
  else if(hadOriginal)
    rename(backup, filename);

out:
  if(temporaryCreated && !ok)
    remove(temporary);
  free(temporary);
  free(backup);
  return ok;
}

/* A local change since the baseline wins; otherwise take a remote change. */
enum IMAPReadAction IMAPStatusReconcileRead(int baseline, int local, int remote)
{
  if(!!local != !!baseline)
    return !!local == !!remote ? IMAP_READ_UNCHANGED : IMAP_READ_UPLOAD_LOCAL;
  return !!local == !!remote ? IMAP_READ_UNCHANGED : IMAP_READ_APPLY_SERVER;
}
