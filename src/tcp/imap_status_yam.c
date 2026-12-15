/***************************************************************************

 YAM - Yet Another Mailer
 Copyright (C) 2000-2025 YAM Open Source Team

 This program is free software; you can redistribute it and/or modify
 it under the terms of the GNU General Public License as published by
 the Free Software Foundation; either version 2 of the License, or
 (at your option) any later version.

***************************************************************************/

#include <proto/dos.h>
#include <proto/exec.h>

#include "YAM.h"
#include "YAM_error.h"
#include "YAM_folderconfig.h"
#include "YAM_main.h"
#include "YAM_mainFolder.h"
#include "YAM_utilities.h"
#include "Locale.h"
#include "Threads.h"
#include "tcp/imap.h"
#include "tcp/imap_status.h"

static void ReportStatusError(const struct Folder *folder)
{
  ER_NewError(tr(MSG_CO_IMAP_STATUS_ERROR), folder->Name);
}

enum IMAPStatusResult IMAPStatusLoadFolder(const struct Folder *folder, struct IMAPStatus *status)
{
  char path[SIZE_PATHFILE];
  enum IMAPStatusResult result;

  AddPath(path, folder->Fullpath, IMAP_STATUS_FILE, sizeof(path));
  ObtainSemaphore(G->globalSemaphore);
  result = IMAPStatusLoad(path, status);
  if(result == IMAP_STATUS_MISSING && IMAPStatusRequired(folder) != 0)
    result = IMAP_STATUS_ERROR;
  if(result == IMAP_STATUS_OK && !IMAPStatusMatchesCheckpoint(folder, status))
  {
    IMAPStatusFree(status);
    result = IMAP_STATUS_ERROR;
  }
  ReleaseSemaphore(G->globalSemaphore);
  // Tracked index loads must not race main-thread status changes.
  if(result == IMAP_STATUS_OK && IsMainThread() == FALSE)
  {
    IMAPStatusFree(status);
    result = IMAP_STATUS_ERROR;
  }
  if(result == IMAP_STATUS_ERROR)
    ReportStatusError(folder);
  return result;
}

enum IMAPLocalStatusResult IMAPStatusStoreMail(const struct Mail *mail,
                                               unsigned int flags, unsigned int permanent)
{
  struct IMAPStatus status = { 0 };
  struct IMAPStatusEntry *entry;
  struct Folder *folder = mail->Folder;
  char path[SIZE_PATHFILE];
  enum IMAPStatusResult loaded;
  enum IMAPLocalStatusResult result = IMAP_LOCAL_ERROR;

  AddPath(path, folder->Fullpath, IMAP_STATUS_FILE, sizeof(path));
  ObtainSemaphore(G->globalSemaphore);
  loaded = IMAPStatusLoad(path, &status);
  if(loaded == IMAP_STATUS_MISSING)
    result = IMAPStatusRequired(folder) == 0 ? IMAP_LOCAL_UNTRACKED : IMAP_LOCAL_ERROR;
  else if(loaded == IMAP_STATUS_OK && IMAPStatusMatchesCheckpoint(folder, &status))
  {
    entry = IMAPStatusFindFilename(&status, mail->MailFile);
    if(entry == NULL)
      result = IMAP_LOCAL_ERROR;
    else if(entry->localFlags != mail->sflags)
      result = IMAP_LOCAL_ERROR;
    else if(entry->localFlags == flags && entry->permanent == permanent)
      result = IMAP_LOCAL_TRACKED;
    else if(IsMainThread() == FALSE || folder->LoadedMode == LM_REBUILD)
      result = IMAP_LOCAL_ERROR;
    else
    {
      char indexPath[SIZE_PATHFILE];

      AddPath(indexPath, folder->Fullpath, ".index", sizeof(indexPath));
      if(DeleteFile(indexPath) != DOSFALSE || IoErr() == ERROR_OBJECT_NOT_FOUND)
      {
        setFlag(folder->Flags, FOFL_MODIFY);
        entry->localFlags = flags;
        entry->permanent = permanent;
        if(IMAPStatusSave(path, &status))
          result = IMAP_LOCAL_TRACKED;
      }
    }
  }
  IMAPStatusFree(&status);
  ReleaseSemaphore(G->globalSemaphore);
  if(result == IMAP_LOCAL_ERROR)
    ReportStatusError(folder);
  return result;
}

void IMAPStatusApplyMail(const struct IMAPStatus *status, struct Mail *mail)
{
  struct IMAPStatusEntry *entry = IMAPStatusFindFilename(status, mail->MailFile);
  if(entry != NULL)
  {
    mail->sflags = entry->localFlags;
    setPERValue(mail, entry->permanent);
  }
}

int IMAPStatusSnapshotCurrent(const struct Folder *folder, const struct IMAPStatus *status)
{
  struct IMAPStatus current = { 0 };
  enum IMAPStatusResult result = IMAPStatusLoadFolder(folder, &current);
  int same = result != IMAP_STATUS_ERROR && IMAPStatusSame(status, &current);

  IMAPStatusFree(&current);
  if(!same && result != IMAP_STATUS_ERROR)
    ReportStatusError(folder);
  return same;
}

int IMAPStatusFilenameReserved(const struct Folder *folder, const char *filename)
{
  struct IMAPStatus status = { 0 };
  char path[SIZE_PATHFILE];
  enum IMAPStatusResult loaded;
  int result = -1;

  AddPath(path, folder->Fullpath, IMAP_STATUS_FILE, sizeof(path));
  ObtainSemaphore(G->globalSemaphore);
  loaded = IMAPStatusLoad(path, &status);
  if(loaded == IMAP_STATUS_MISSING && IMAPStatusRequired(folder) == 0)
    result = 0;
  else if(loaded == IMAP_STATUS_OK && IMAPStatusMatchesCheckpoint(folder, &status))
    result = IMAPStatusFindFilename(&status, filename) != NULL;
  IMAPStatusFree(&status);
  ReleaseSemaphore(G->globalSemaphore);
  if(result < 0)
    ReportStatusError(folder);
  return result;
}

int IMAPStatusReserveMail(const struct Folder *folder, unsigned long uid,
                          unsigned int flags, const char *filename,
                          char *reservedFilename, size_t reservedFilenameSize)
{
  struct IMAPStatus status = { 0 };
  struct IMAPStatusEntry entry;
  struct IMAPStatusEntry *existing;
  char path[SIZE_PATHFILE];
  char indexPath[SIZE_PATHFILE];
  char filenameCopy[SIZE_MFILE];
  enum IMAPStatusResult loaded;
  int result = 0;

  if(IsMainThread() == FALSE || uid == 0 || filename == NULL ||
     reservedFilename == NULL || reservedFilenameSize == 0 ||
     strlcpy(filenameCopy, filename, sizeof(filenameCopy)) >= sizeof(filenameCopy))
    return 0;
  AddPath(path, folder->Fullpath, IMAP_STATUS_FILE, sizeof(path));
  ObtainSemaphore(G->globalSemaphore);
  loaded = IMAPStatusLoad(path, &status);
  if(loaded == IMAP_STATUS_OK && IMAPStatusMatchesCheckpoint(folder, &status))
  {
    existing = IMAPStatusFindUID(&status, uid);
    if(existing != NULL)
    {
      result = strlcpy(reservedFilename, existing->filename, reservedFilenameSize) < reservedFilenameSize;
    }
    else if(strlcpy(entry.filename, filenameCopy, sizeof(entry.filename)) < sizeof(entry.filename) &&
            strlcpy(reservedFilename, filenameCopy, reservedFilenameSize) < reservedFilenameSize)
    {
      entry.uid = uid;
      entry.localFlags = flags;
      entry.syncedRead = (flags & SFLAG_READ) != 0;
      entry.permanent = 0;
      if(IMAPStatusAddEntry(&status, &entry))
      {
        AddPath(indexPath, folder->Fullpath, ".index", sizeof(indexPath));
        if((DeleteFile(indexPath) != DOSFALSE || IoErr() == ERROR_OBJECT_NOT_FOUND) &&
           IMAPStatusSave(path, &status))
        {
          setFlag(((struct Folder *)folder)->Flags, FOFL_MODIFY);
          result = 1;
        }
      }
    }
  }
  IMAPStatusFree(&status);
  ReleaseSemaphore(G->globalSemaphore);
  if(result == 0)
    ReportStatusError(folder);
  return result;
}
