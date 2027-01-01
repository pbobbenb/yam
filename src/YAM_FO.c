/***************************************************************************

 YAM - Yet Another Mailer
 Copyright (C) 1995-2000 Marcel Beck
 Copyright (C) 2000-2025 YAM Open Source Team

 This program is free software; you can redistribute it and/or modify
 it under the terms of the GNU General Public License as published by
 the Free Software Foundation; either version 2 of the License, or
 (at your option) any later version.

 This program is distributed in the hope that it will be useful,
 but WITHOUT ANY WARRANTY; without even the implied warranty of
 MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
 GNU General Public License for more details.

 You should have received a copy of the GNU General Public License
 along with this program; if not, write to the Free Software
 Foundation, Inc., 59 Temple Place, Suite 330, Boston, MA  02111-1307  USA

 YAM Official Support Site :  http://www.yam.ch
 YAM OpenSource project    :  https://github.com/jens-maus/yam/

***************************************************************************/

#include <ctype.h>
#include <stdlib.h>
#include <string.h>

#include <clib/alib_protos.h>
#include <libraries/asl.h>
#include <libraries/iffparse.h>
#include <mui/NList_mcc.h>
#include <mui/NListtree_mcc.h>
#include <proto/dos.h>
#include <proto/exec.h>
#include <proto/intuition.h>
#include <proto/muimaster.h>
#include <proto/utility.h>
#include <proto/xpkmaster.h>

#include "extrasrc.h"

#include "SDI_hook.h"

#include "YAM.h"
#include "YAM_error.h"
#include "YAM_find.h"
#include "YAM_folderconfig.h"
#include "YAM_global.h"
#include "YAM_main.h"
#include "YAM_mainFolder.h"
#include "YAM_utilities.h"

#include "mui/ClassesExtra.h"
#include "mui/ImageArea.h"
#include "mui/MainFolderListtree.h"

#include "Busy.h"
#include "Config.h"
#include "DynamicString.h"
#include "FileInfo.h"
#include "FolderList.h"
#include "ImageCache.h"
#include "Locale.h"
#include "MailList.h"
#include "MailServers.h"
#include "MUIObjects.h"
#include "Requesters.h"
#include "Signature.h"
#include "Threads.h"
#include "UserIdentity.h"
#include "tcp/imap.h"

#include "Debug.h"

#define LATEST_FOLDER_VERSION 3
#define LOCAL_FOLDER_GROUP_KEY "YAM_LOCAL_FOLDERS_V1"

// According to the folder types we define the corresponding
// default folder names. Please note that order and length IS important here.
// check the "enum FolderType"
const char* const FolderName[FT_NUM] = { NULL,       // FT_CUSTOM
                                         "incoming", // FT_INCOMING
                                         "outgoing", // FT_OUTGOING
                                         "sent",     // FT_SENT
                                         "trash",    // FT_TRASH
                                         NULL,       // FT_GROUP
                                         NULL,       // FT_CUSTOMSENT
                                         NULL,       // FT_CUSTOMMIXED
                                         "spam",     // FT_SPAM
                                         "drafts",   // FT_DRAFTS
                                         "archive",  // FT_ARCHIVE
                                       };

/***************************************************************************
 Module: Folder Configuration
***************************************************************************/

/// GetCurrentFolder
// returns the currently active folder
struct Folder *GetCurrentFolder(void)
{
  struct Folder *folder;

  ENTER();

  // obtain the semaphore is shared mode as we reading the variable only
  ObtainSemaphoreShared(G->globalSemaphore);
  folder = G->currentFolder;
  ReleaseSemaphore(G->globalSemaphore);

  RETURN(folder);
  return folder;
}

///
/// SetCurrentFolder
// set the currently active folder
void SetCurrentFolder(const struct Folder *folder)
{
  ENTER();

  // obtain the semaphore is exclusive mode as we modifying the variable
  ObtainSemaphore(G->globalSemaphore);
  G->currentFolder = (struct Folder *)folder;
  ReleaseSemaphore(G->globalSemaphore);

  LEAVE();
}

///
/// ActivateFolder
// set the passed folder as the active one
void ActivateFolder(struct Folder *fo)
{
  ENTER();

  if(fo != NULL)
  {
    if(fo->hiddenFromTree && FO_SetFolderTreeVisible(fo, TRUE) == FALSE)
    {
      E(DBF_FOLDER, "could not display folder '%s'", fo->Name);
      ER_NewError(tr(MSG_FO_LAYOUT_FAILED));
      return;
    }
    // make sure the tree is opened to display it
    DoMethod(G->MA->GUI.LT_FOLDERS, MUIM_NListtree_Open, MUIV_NListtree_Open_ListNode_Parent, fo->Treenode, MUIF_NONE);

    nnset(G->MA->GUI.LT_FOLDERS, MUIA_NListtree_Active, fo->Treenode);

    // and remember the new current folder
    SetCurrentFolder(fo);
  }

  LEAVE();
}

///
/// UpdateAllFolderSettings
// update all embedded identity and signature pointers of all folders
void UpdateAllFolderSettings(const struct Config *co)
{
  struct FolderNode *fnode;

  ENTER();

  LockFolderListShared(G->folders);

  ForEachFolderNode(G->folders, fnode)
  {
    struct Folder *folder = fnode->folder;

    // replace the old identity and signature pointers with current
    // ones pointing to the new configuration
    if(folder->MLIdentity != NULL)
      folder->MLIdentity = FindUserIdentityByID(&co->userIdentityList, folder->MLIdentity->id);

    if(folder->MLSignature != NULL)
      folder->MLSignature = FindSignatureByID(&co->signatureList, folder->MLSignature->id);
  }

  UnlockFolderList(G->folders);

  LEAVE();
}

///
/// FO_GetFolderRexx
//  Finds a folder by its name, type or position
struct Folder *FO_GetFolderRexx(const char *arg, int *pos)
{
  struct Folder *fo = NULL;

  ENTER();

  LockFolderListShared(G->folders);

  if(IsFolderListEmpty(G->folders) == FALSE)
  {
    struct FolderNode *foundNode = NULL;
    int listIndex = 0;
    const char *p = arg;
    BOOL numeric = TRUE;

    // lets find out if the user wants to have the folder identified by it's position
    while(*p != '\0')
    {
      int c = (int)*p++;

      if(isdigit(c) == FALSE)
      {
        numeric = FALSE;
        break;
      }
    }

    if(numeric == TRUE)
    {
      // a numeric search, find the folder by index
      int wantedIndex = atoi(arg);
      int findIndex = 0;

      if(wantedIndex >= 0 && wantedIndex < (int)G->folders->count)
      {
        struct FolderNode *fnode;

        listIndex = 0;
        ForEachFolderNode(G->folders, fnode)
        {
          // if the current one is a FT_GROUP we go to the next one until we find
          // the correct one
          if(isGroupFolder(fnode->folder) == FALSE)
          {
            if(findIndex == wantedIndex)
            {
              foundNode = fnode;
              break;
            }
            // count real folders only
            findIndex++;
          }
          // count folders and groups
          listIndex++;
        }
      }
    }
    else
    {
      // find the folder by name
      struct FolderNode *fnode;

      listIndex = 0;
      ForEachFolderNode(G->folders, fnode)
      {
        struct Folder *folder = fnode->folder;

        if((!Stricmp(arg, folder->Name) && !isGroupFolder(folder))              ||
           (!stricmp(arg, FolderName[FT_INCOMING]) && isIncomingFolder(folder)) ||
           (!stricmp(arg, FolderName[FT_OUTGOING]) && isOutgoingFolder(folder)) ||
           (!stricmp(arg, FolderName[FT_SENT]) && isSentFolder(folder))         ||
           (!stricmp(arg, FolderName[FT_TRASH]) && isTrashFolder(folder))       ||
           (!stricmp(arg, FolderName[FT_SPAM]) && isSpamFolder(folder))         ||
           (!stricmp(arg, FolderName[FT_DRAFTS]) && isDraftsFolder(folder)))
        {
          foundNode = fnode;
          break;
        }

        listIndex++;
      }
    }

    if(foundNode != NULL)
    {
      fo = foundNode->folder;
      if(pos != NULL)
        *pos = listIndex;
    }
  }

  UnlockFolderList(G->folders);

  RETURN(fo);
  return fo;
}
///
/// FO_GetFolderByAttribute
//  Generalized find-folder function
static struct Folder *FO_GetFolderByAttribute(BOOL (*cmpf)(const struct Folder*, const void*), const void *attr, int *pos)
{
  int i = 0;
  struct Folder *folder = NULL;
  struct FolderNode *fnode;

  ENTER();

  LockFolderListShared(G->folders);

  ForEachFolderNode(G->folders, fnode)
  {
    if(cmpf(fnode->folder, attr) == TRUE)
    {
      folder = fnode->folder;
      break;
    }
    i++;
  }

  UnlockFolderList(G->folders);

  if(pos != NULL)
    *pos = i;

  RETURN(folder);
  return folder;
}
///
/// FO_GetFolderByType
// comparison function for FO_GetFolderByType
static BOOL FO_GetFolderByType_cmp(const struct Folder *f, const enum FolderType *type)
{
  return (BOOL)(f->Type == *type);
}
//  Finds a folder by its type
struct Folder *FO_GetFolderByType(const enum FolderType type, int *pos)
{
   return FO_GetFolderByAttribute((BOOL (*)(const struct Folder *, const void *))&FO_GetFolderByType_cmp, (const void *)&type, pos);
}
///
/// FO_GetFolderByName
// comparison function for FO_GetFolderByName
static BOOL FO_GetFolderByName_cmp(const struct Folder *f, const char *name)
{
  return (BOOL)(!isGroupFolder(f) && strcmp(f->Name, name) == 0);
}
//  Finds a folder by its name
struct Folder *FO_GetFolderByName(const char *name, int *pos)
{
  return FO_GetFolderByAttribute((BOOL (*)(const struct Folder *, const void *))&FO_GetFolderByName_cmp, (const void *)name, pos);
}
///
/// FO_GetFolderByPath
// comparison function for FO_GetFolderByPath
static BOOL FO_GetFolderByPath_cmp(const struct Folder *f, const char *path)
{
  return (BOOL)(stricmp(f->Path, path) == 0);
}
//  Finds a folder by its path
struct Folder *FO_GetFolderByPath(const char *path, int *pos)
{
  return FO_GetFolderByAttribute((BOOL (*)(const struct Folder *, const void *))&FO_GetFolderByPath_cmp, (const void *)path, pos);
}
///
/// FO_GetFolderGroup
// comparison function for FO_GetFolderGroup
static BOOL FO_GetFolderGroup_cmp(const struct Folder *f, const char *name)
{
  return (BOOL)(isGroupFolder(f) && strcmp(f->Name, name) == 0);
}
//  Finds a folder group
struct Folder *FO_GetFolderGroup(const char *name, int *pos)
{
  return FO_GetFolderByAttribute((BOOL (*)(const struct Folder *, const void *))&FO_GetFolderGroup_cmp, (const void *)name, pos);
}
///
/// FO_GetFolderPosition
//  Gets the position of a folder in the list
//  !! must be called with a locked folder list !!
int FO_GetFolderPosition(struct Folder *findfo, BOOL withGroups)
{
  int pos = -1;
  struct FolderNode *fnode;
  int p = 0;

  ENTER();

  ForEachFolderNode(G->folders, fnode)
  {
    if(fnode->folder == findfo)
    {
      // success
      pos = p;
      break;
    }

    if(withGroups == TRUE || isGroupFolder(fnode->folder) == FALSE)
    {
      // count all folders, or even groups if allowed
      p++;
    }
  }

  RETURN(pos);
  return pos;
}

///
static BOOL LoadIMAPMailboxName(char *dest, size_t size, const char *encoded)
{
  size_t length = strlen(encoded);
  size_t i;

  if((length & 1) != 0 || length / 2 >= size)
    return FALSE;

  for(i = 0; i < length; i += 2)
  {
    unsigned int high, low;
    char a = encoded[i], b = encoded[i + 1];

    if(!isxdigit((unsigned char)a) || !isxdigit((unsigned char)b))
      return FALSE;
    high = isdigit((unsigned char)a) ? a - '0' : toupper((unsigned char)a) - 'A' + 10;
    low = isdigit((unsigned char)b) ? b - '0' : toupper((unsigned char)b) - 'A' + 10;
    if((high << 4 | low) < 0x20 || (high << 4 | low) == 0x7f)
      return FALSE;
  }

  for(i = 0; i < length; i += 2)
  {
    char a = encoded[i], b = encoded[i + 1];
    unsigned int high = isdigit((unsigned char)a) ? a - '0' : toupper((unsigned char)a) - 'A' + 10;
    unsigned int low = isdigit((unsigned char)b) ? b - '0' : toupper((unsigned char)b) - 'A' + 10;
    dest[i / 2] = (char)(high << 4 | low);
  }
  dest[length / 2] = '\0';
  return TRUE;
}

static void SaveIMAPMailboxName(FILE *fh, const char *mailbox)
{
  const unsigned char *p;
  fprintf(fh, "IMAPMailbox    = ");
  for(p = (const unsigned char *)mailbox; *p != '\0'; p++)
    fprintf(fh, "%02X", (unsigned int)*p);
  fputc('\n', fh);
}

/// FO_LoadConfig
//  Loads folder configuration from .fconfig file
BOOL FO_LoadConfig(struct Folder *fo)
{
  BOOL success = FALSE;
  FILE *fh;
  char fname[SIZE_PATHFILE];

  ENTER();

  AddPath(fname, fo->Fullpath, ".fconfig", sizeof(fname));
  D(DBF_FOLDER, "load config file '%s' of folder '%s'", fname, fo->Name);
  if((fh = fopen(fname, "r")) != NULL)
  {
    char *buf = NULL;
    size_t buflen = 0;

    setvbuf(fh, NULL, _IOFBF, SIZE_FILEBUF);

    if(getline(&buf, &buflen, fh) >= 3 && strnicmp(buf, "YFC", 3) == 0)
    {
      BOOL statsproc = FALSE;

      // pick a default value for ML support parameters
      fo->MLSignature = GetSignature(&C->signatureList, 0, TRUE);
      fo->MLSupport   = TRUE;

      while(getline(&buf, &buflen, fh) > 0)
      {
        char *p;
        char *value;

        if((value = strchr(buf, '=')) != NULL)
        {
          for(++value; isspace(*value); value++)
            ;
        }

        if((p = strpbrk(buf, "\r\n")) != NULL)
          *p = '\0';

        for(p = buf; *p != '\0' && isspace(*p) == FALSE; p++)
          ;

        *p = '\0';

        if(*buf != '\0' && value != NULL)
        {
          if(stricmp(buf, "Name") == 0)                strlcpy(fo->Name, value, sizeof(fo->Name));
          else if(stricmp(buf, "ID") == 0)             fo->ID = strtoul(value, NULL, 16);
          else if(stricmp(buf, "MaxAge") == 0)         fo->MaxAge = atoi(value);
          else if(stricmp(buf, "Password") == 0)       strlcpy(fo->Password, Decrypt(value), sizeof(fo->Password));
          else if(stricmp(buf, "Type") == 0)           fo->Type = atoi(value);
          else if(stricmp(buf, "IMAPAccountDir") == 0) strlcpy(fo->imapAccountDir, value, sizeof(fo->imapAccountDir));
          else if(stricmp(buf, "IMAPAccountKey") == 0) strlcpy(fo->imapAccountKey, value, sizeof(fo->imapAccountKey));
          else if(stricmp(buf, "IMAPMailbox") == 0)
          {
            if(LoadIMAPMailboxName(fo->imapMailbox, sizeof(fo->imapMailbox), value) == FALSE)
              W(DBF_FOLDER, "invalid IMAP mailbox identity in '%s'", fname);
          }
          else if(stricmp(buf, "IMAPDelimiter") == 0)  fo->imapDelimiter = (unsigned char)strtoul(value, NULL, 10);
          else if(stricmp(buf, "IMAPIconType") == 0)
          {
            int type = atoi(value);
            if(type == FT_INCOMING || type == FT_DRAFTS || type == FT_SENT ||
               type == FT_TRASH || type == FT_SPAM)
              fo->imapIconType = type;
          }
          else if(stricmp(buf, "XPKType") == 0)        fo->Mode = atoi(value); // valid < v2.4
          else if(stricmp(buf, "Mode") == 0)           fo->Mode = atoi(value);
          else if(stricmp(buf, "Sort1") == 0)          fo->Sort[0] = atoi(value);
          else if(stricmp(buf, "Sort2") == 0)          fo->Sort[1] = atoi(value);
          else if(stricmp(buf, "Stats") == 0)          { fo->Stats = Txt2Bool(value); statsproc = TRUE; }
          else if(stricmp(buf, "JumpToUnread") == 0)   fo->JumpToUnread = Txt2Bool(value);
          else if(stricmp(buf, "JumpToRecent") == 0)   fo->JumpToRecent = Txt2Bool(value);
          else if(stricmp(buf, "ExpireUnread") == 0)   fo->ExpireUnread = Txt2Bool(value);
          else if(stricmp(buf, "MLSupport") == 0)      fo->MLSupport = Txt2Bool(value);
          else if(stricmp(buf, "MLIdentityID") == 0)   fo->MLIdentity = FindUserIdentityByID(&C->userIdentityList, strtoul(value, NULL, 16));
          else if(stricmp(buf, "MLRepToAddr") == 0)    strlcpy(fo->MLReplyToAddress, value, sizeof(fo->MLReplyToAddress));
          else if(stricmp(buf, "MLAddress") == 0)      strlcpy(fo->MLAddress, value, sizeof(fo->MLAddress));
          else if(stricmp(buf, "MLPattern") == 0)      strlcpy(fo->MLPattern, value, sizeof(fo->MLPattern));
          else if(stricmp(buf, "MLSignatureID") == 0)  fo->MLSignature = FindSignatureByID(&C->signatureList, strtoul(value, NULL, 16));
          else if(stricmp(buf, "WriteIntro") == 0)     strlcpy(fo->WriteIntro, value, sizeof(fo->WriteIntro));
          else if(stricmp(buf, "WriteGreetings") == 0) strlcpy(fo->WriteGreetings, value, sizeof(fo->WriteGreetings));
          // obsolete config parameters, convert these to the current stuff and features
          else if(stricmp(buf, "MLFromAddr") == 0)     fo->MLIdentity = FindUserIdentityByAddress(&C->userIdentityList, value);
          else if(stricmp(buf, "MLSignature") == 0)
          {
            int num = atoi(value);

            // zero means no signature, all other values are converted the (n-1)-th signature in the signature list
            if(num <= 0)
              fo->MLSignature = NULL;
            else
              fo->MLSignature = GetSignature(&C->signatureList, num-1, TRUE);
          }
        }
      }

      success = TRUE;

      if(statsproc == FALSE)
        fo->Stats = !isIncomingFolder(fo);

      if(isTrashFolder(fo) || isSpamFolder(fo))
        fo->ExpireUnread = TRUE;

      // check for non custom folder
      // and set some values which shouldn't be changed
      if(isDefaultFolder(fo))
      {
        fo->MLSignature  = NULL;
        fo->MLSupport    = FALSE;
      }

      // mark an old spam folder as custom folder, so it can be deleted
      if(fo->Type == FT_SPAM && C->SpamFilterEnabled == FALSE)
        fo->Type = FT_CUSTOM;
    }
    else
      E(DBF_FOLDER, "couldn't find folder config header");

    fclose(fh);

    free(buf);
  }
  else
    E(DBF_FOLDER, "couldn't open folder config file '%s' of folder '%s' (%s)", fname, fo->Name, strerror(errno));

  RETURN(success);
  return success;
}

///
/// FO_SaveConfig
//  Saves folder configuration to .fconfig file
BOOL FO_SaveConfig(const struct Folder *fo)
{
  char fname[SIZE_PATHFILE];
  FILE *fh;
  BOOL result = FALSE;

  ENTER();

  AddPath(fname, fo->Fullpath, ".fconfig", sizeof(fname));
  D(DBF_FOLDER, "save config file '%s' of folder '%s'", fname, fo->Name);
  if((fh = fopen(fname, "w")) != NULL)
  {
    struct DateStamp ds;

    setvbuf(fh, NULL, _IOFBF, SIZE_FILEBUF);

    fprintf(fh, "YFC4 - YAM Folder Configuration\n");
    fprintf(fh, "Name           = %s\n", fo->Name);
    fprintf(fh, "MaxAge         = %d\n", fo->MaxAge);
    fprintf(fh, "Password       = %s\n", Encrypt(fo->Password));
    fprintf(fh, "Type           = %d\n", fo->Type);
    if(fo->imapAccountDir[0] != '\0')
      fprintf(fh, "IMAPAccountDir = %s\n", fo->imapAccountDir);
    if(fo->imapIconType != FT_CUSTOM)
      fprintf(fh, "IMAPIconType   = %d\n", fo->imapIconType);
    if(fo->imapMailbox[0] != '\0')
    {
      fprintf(fh, "IMAPAccountKey = %s\n", fo->imapAccountKey);
      SaveIMAPMailboxName(fh, fo->imapMailbox);
      fprintf(fh, "IMAPDelimiter  = %u\n", (unsigned int)fo->imapDelimiter);
    }
    fprintf(fh, "Mode           = %d\n", fo->Mode);
    fprintf(fh, "Sort1          = %d\n", fo->Sort[0]);
    fprintf(fh, "Sort2          = %d\n", fo->Sort[1]);
    fprintf(fh, "Stats          = %s\n", Bool2Txt(fo->Stats));
    fprintf(fh, "JumpToUnread   = %s\n", Bool2Txt(fo->JumpToUnread));
    fprintf(fh, "JumpToRecent   = %s\n", Bool2Txt(fo->JumpToRecent));
    fprintf(fh, "ExpireUnread   = %s\n", Bool2Txt(fo->ExpireUnread));
    fprintf(fh, "MLSupport      = %s\n", Bool2Txt(fo->MLSupport));
    fprintf(fh, "MLIdentityID   = %08x\n", fo->MLIdentity != NULL ? fo->MLIdentity->id : 0);
    fprintf(fh, "MLRepToAddr    = %s\n", fo->MLReplyToAddress);
    fprintf(fh, "MLPattern      = %s\n", fo->MLPattern);
    fprintf(fh, "MLAddress      = %s\n", fo->MLAddress);
    fprintf(fh, "MLSignatureID  = %08x\n", fo->MLSignature != NULL ? fo->MLSignature->id : 0);
    fprintf(fh, "WriteIntro     = %s\n", fo->WriteIntro);
    fprintf(fh, "WriteGreetings = %s\n", fo->WriteGreetings);
    if(fclose(fh) == 0)
    {
      AddPath(fname, fo->Fullpath, ".index", sizeof(fname));

      if(!isModified(fo))
        SetFileDate(fname, DateStamp(&ds));

      result = TRUE;
    }
    else
    {
      E(DBF_FOLDER, "couldn't write folder config file '%s' (%s)", fname, strerror(errno));
      ER_NewError(tr(MSG_ER_CantCreateFile), fname);
    }
  }
  else
  {
    E(DBF_FOLDER, "couldn't open folder config file '%s' of folder '%s' (%s)", fname, fo->Name, strerror(errno));
    ER_NewError(tr(MSG_ER_CantCreateFile), fname);
  }

  RETURN(result);
  return result;
}

///
/// FO_LoadFolderImage
//  Loads the images for the folder that should be displayed in the NListtree
BOOL FO_LoadFolderImage(struct Folder *folder)
{
  BOOL success = FALSE;

  ENTER();

  // first we make sure that valid data is underway.
  if(folder != NULL)
  {
    if(folder->ImageIndex >= FI_MAX)
    {
      char fname[SIZE_PATHFILE];
      Object *lv = G->MA->GUI.LT_FOLDERS;

      AddPath(fname, folder->Fullpath, ".fimage", sizeof(fname));
      if(FileExists(fname) == TRUE)
      {
        // Now we say that this image could be used by this Listtree
        if((folder->imageObject = MakeImageObject(fname, fname)) != NULL)
        {
          DoMethod(lv, MUIM_NList_UseImage, folder->imageObject, folder->ImageIndex, MUIF_NONE);

          D(DBF_FOLDER, "successfully loaded folder image '%s'", fname);
          success = TRUE;
        }
        else
          E(DBF_FOLDER, "error while trying to create imageareaobejct for '%s'", fname);
      }
      else
      {
        D(DBF_FOLDER, "no folder image '%s' found", fname);
        folder->imageObject = NULL;
      }
    }
    else
    {
      W(DBF_FOLDER, "imageIndex of folder < FICON_ID_MAX (%ld < %ld)", folder->ImageIndex, FI_MAX);
      folder->imageObject = NULL;
    }
  }
  else
    E(DBF_FOLDER, "folder == NULL");

  RETURN(success);
  return success;
}

///
/// FO_UnloadFolderImage
// unloads an image used by a folder
void FO_UnloadFolderImage(struct Folder *folder)
{
  ENTER();

  if(folder != NULL)
  {
    // remove the image of this folder from the objectlist at the application
    if(folder->imageObject != NULL)
    {
      // Here we cannot remove the BC_FImage from the BC_GROUP because the
      // destructor of the Folder Listtree will call this function and then
      // this BC_GROUP doesn't exists anymore. -> Enforcer hit !
      // so if the user is going to remove this folder by hand we will remove
      // the BC_FImage of it in the FO_DeleteFolderFunc() before the destructor
      // is going to call this function.

      // remove the bodychunk object from the nlist
      DoMethod(G->MA->GUI.LT_FOLDERS, MUIM_NList_UseImage, NULL, folder->ImageIndex, MUIF_NONE);

      MUI_DisposeObject(folder->imageObject);
      // let's set it to NULL so that the destructor doesn't do the work again.
      folder->imageObject = NULL;
    }
  }

  LEAVE();
}

///
/// FO_NewFolder
//  Initializes a new folder and creates its directory
struct Folder *FO_NewFolder(enum FolderType type, const char *path, const char *name)
{
  struct Folder *folder;

  ENTER();

  if((folder = AllocFolder()) != NULL)
  {
    InitFolder(folder, type);

    // set the standard icon images, or none for a custom folder
    switch(type)
    {
      case FT_INCOMING: folder->ImageIndex = FI_INCOMING; break;
      case FT_OUTGOING: folder->ImageIndex = FI_OUTGOING; break;
      case FT_TRASH:    folder->ImageIndex = FI_TRASH;    break;
      case FT_SENT:     folder->ImageIndex = FI_SENT;     break;
      case FT_SPAM:     folder->ImageIndex = FI_SPAM;     break;
      case FT_DRAFTS:   folder->ImageIndex = FI_DRAFTS;   break;
      case FT_ARCHIVE:  folder->ImageIndex = FI_ARCHIVE;  break;
      default:          folder->ImageIndex = -1;          break;
    }

    strlcpy(folder->Path, path, sizeof(folder->Path));
    strlcpy(folder->Name, name, sizeof(folder->Name));

    // set up the full path to the folder
    BuildFolderPath(folder->Fullpath, path, sizeof(folder->Fullpath));
    if(CreateDirectory(folder->Fullpath) == FALSE)
    {
      FreeFolder(folder);
      folder = NULL;
    }
  }

  RETURN(folder);
  return folder;
}

///
/// FO_FreeFolder
//  frees all resources previously allocated on creation time of the folder
BOOL FO_FreeFolder(struct Folder *folder)
{
  BOOL result = FALSE;

  ENTER();

  if(folder != NULL)
  {
    D(DBF_FOLDER, "freeing folder '%s'", folder->Name);

    // unload the folder's image
    FO_UnloadFolderImage(folder);

    if(!isGroupFolder(folder))
      ClearMailList(folder->messages);

    D(DBF_FOLDER, "freed folder '%s'", folder->Name);

    // now it's time to deallocate the folder itself
    FreeFolder(folder);
    result = TRUE;
  }

  RETURN(result);
  return result;
}

///
/// FO_CreateFolder
//  Adds a new entry to the folder list
BOOL FO_CreateFolder(enum FolderType type, const char * const path, const char *name)
{
  struct Folder *folder;
  BOOL result = FALSE;

  ENTER();

  if((folder = FO_NewFolder(type, path, name)) != NULL)
  {
    struct FolderNode *fnode;
    unsigned int id = (unsigned int)GenerateFolderID(folder);

    while(id == 0 || IsUniqueFolderID(G->folders, (int)id) == FALSE)
      id++;
    folder->ID = (int)id;

    LockFolderList(G->folders);
    fnode = AddNewFolderNode(G->folders, folder);
    UnlockFolderList(G->folders);

    if(fnode != NULL)
    {
      struct MUI_NListtree_TreeNode *tn;

      // remember the backlink to our own folder node
      fnode->folder->self = fnode;

      if((tn = (struct MUI_NListtree_TreeNode *)DoMethod(G->MA->GUI.LT_FOLDERS, MUIM_NListtree_Insert, folder->Name, fnode, MUIV_NListtree_Insert_ListNode_Root, MUIV_NListtree_Insert_PrevNode_Tail, MUIF_NONE)) != NULL)
      {
        if(FO_SaveConfig(folder) == TRUE)
        {
          folder->Treenode = tn;

          // only if we reach here everything was fine and we can return TRUE
          result = TRUE;
        }
        else
        {
          // If we reach here the SaveConfig() returned FALSE and we need to remove the folder again
          // from the listtree. But we MUST pass the treenode and NOT the folder, because the folder
          // pointer is no valid treenode but just the user data!!
          DoMethod(G->MA->GUI.LT_FOLDERS, MUIM_NListtree_Remove, MUIV_NListtree_Remove_ListNode_Root, tn, MUIF_NONE);
        }
      }
    }
  }

  RETURN(result);
  return result;
}

// Hide or restore a root folder without removing it from the folder list.
BOOL FO_SetFolderTreeVisible(struct Folder *folder, BOOL visible)
{
  Object *tree;
  struct MUI_NListtree_TreeNode *node;

  if(IsMainThread() == FALSE || folder == NULL || folder->self == NULL || folder->parent != NULL)
    return FALSE;
  tree = G->MA->GUI.LT_FOLDERS;

  if(visible)
  {
    if(folder->hiddenFromTree == FALSE)
      return folder->Treenode != NULL;
    if(folder->Treenode != NULL)
      return FALSE;
    node = (struct MUI_NListtree_TreeNode *)DoMethod(tree, MUIM_NListtree_Insert,
      folder->Name, folder->self, MUIV_NListtree_Insert_ListNode_Root,
      MUIV_NListtree_Insert_PrevNode_Tail, isGroupFolder(folder) ? TNF_LIST | TNF_OPEN : MUIF_NONE);
    if(node == NULL)
    {
      W(DBF_FOLDER, "could not restore folder '%s' in the tree", folder->Name);
      return FALSE;
    }
    folder->Treenode = node;
    folder->hiddenFromTree = FALSE;
  }
  else
  {
    if(folder->hiddenFromTree == TRUE)
      return folder->Treenode == NULL;
    node = folder->Treenode;
    if(node == NULL || GetCurrentFolder() == folder ||
       (struct MUI_NListtree_TreeNode *)xget(tree, MUIA_NListtree_Active) == node)
      return FALSE;
    if(isGroupFolder(folder) &&
       DoMethod(tree, MUIM_NListtree_GetEntry, node, MUIV_NListtree_GetEntry_Position_Head,
                MUIF_NONE) != 0)
      return FALSE;
    DoMethod(tree, MUIM_NListtree_Remove, MUIV_NListtree_Remove_ListNode_Root, node, MUIF_NONE);
    if(DoMethod(tree, MUIM_NListtree_FindUserData, MUIV_NListtree_FindUserData_ListNode_Root,
                folder->self, MUIF_NONE) != 0)
    {
      W(DBF_FOLDER, "could not hide folder '%s' from the tree", folder->Name);
      return FALSE;
    }
    folder->Treenode = NULL;
    folder->hiddenFromTree = TRUE;
  }

  set(tree, MUIA_MainFolderListtree_TreeChanged, TRUE);
  return TRUE;
}

static const enum FolderType localStandardTypes[] =
{
  FT_INCOMING, FT_DRAFTS, FT_OUTGOING, FT_SENT, FT_TRASH, FT_SPAM
};

static struct Folder *FO_GetLocalFolderGroup(void)
{
  struct FolderNode *node;
  struct Folder *group = NULL;

  LockFolderListShared(G->folders);
  ForEachFolderNode(G->folders, node)
  {
    if(isGroupFolder(node->folder) &&
       strcmp(node->folder->imapAccountKey, LOCAL_FOLDER_GROUP_KEY) == 0)
    {
      group = node->folder;
      break;
    }
  }
  UnlockFolderList(G->folders);
  return group;
}

static struct Folder *FO_CreateLocalFolderGroup(void)
{
  struct Folder *group = calloc(1, sizeof(*group));
  struct FolderNode *node;

  if(group == NULL)
    return NULL;

  InitFolder(group, FT_GROUP);
  strlcpy(group->Name, tr(MSG_FO_LOCAL_FOLDERS), sizeof(group->Name));
  strlcpy(group->imapAccountKey, LOCAL_FOLDER_GROUP_KEY, sizeof(group->imapAccountKey));

  LockFolderList(G->folders);
  node = AddNewFolderNode(G->folders, group);
  UnlockFolderList(G->folders);
  if(node == NULL)
  {
    FreeFolder(group);
    return NULL;
  }

  group->self = node;
  group->Treenode = (struct MUI_NListtree_TreeNode *)DoMethod(G->MA->GUI.LT_FOLDERS,
    MUIM_NListtree_Insert, group->Name, node, MUIV_NListtree_Insert_ListNode_Root,
    MUIV_NListtree_Insert_PrevNode_Tail, TNF_LIST | TNF_OPEN);
  if(group->Treenode == NULL)
  {
    LockFolderList(G->folders);
    RemoveFolderNode(G->folders, node);
    UnlockFolderList(G->folders);
    DeleteFolderNode(node);
    FreeFolder(group);
    return NULL;
  }

  return group;
}

static BOOL FO_MoveLocalFolder(struct Folder *folder, struct Folder *group, BOOL grouped)
{
  Object *tree = G->MA->GUI.LT_FOLDERS;

  if(grouped)
  {
    if(group->hiddenFromTree && FO_SetFolderTreeVisible(group, TRUE) == FALSE)
      return FALSE;
    if(folder->parent == group->self)
      return TRUE;
    if(folder->parent != NULL)
      return FALSE;
    if(folder->hiddenFromTree && FO_SetFolderTreeVisible(folder, TRUE) == FALSE)
      return FALSE;
    DoMethod(tree, MUIM_NListtree_Move, MUIV_NListtree_Move_OldListNode_Root,
      folder->Treenode, group->Treenode, MUIV_NListtree_Move_NewTreeNode_Tail, MUIF_NONE);
    return folder->parent == group->self;
  }

  if(folder->parent == group->self)
  {
    DoMethod(tree, MUIM_NListtree_Move, group->Treenode, folder->Treenode,
      MUIV_NListtree_Move_NewListNode_Root, MUIV_NListtree_Move_NewTreeNode_Tail, MUIF_NONE);
    if(folder->parent != NULL)
      return FALSE;
  }
  else if(folder->parent != NULL)
    return FALSE;

  return folder->hiddenFromTree == FALSE || FO_SetFolderTreeVisible(folder, TRUE);
}

BOOL FO_ShowHiddenLocalFolders(void)
{
  struct Folder *group;
  unsigned int i;
  BOOL changed = FALSE;

  if(IsMainThread() == FALSE)
    return FALSE;
  group = FO_GetLocalFolderGroup();
  for(i = 0; i < sizeof(localStandardTypes) / sizeof(localStandardTypes[0]); i++)
  {
    struct Folder *folder = FO_GetFolderByType(localStandardTypes[i], NULL);
    if(folder != NULL && folder->parent == NULL && folder->hiddenFromTree)
    {
      if(FO_SetFolderTreeVisible(folder, TRUE) == FALSE)
      {
        E(DBF_FOLDER, "restore local folder failed: %s", folder->Name);
        return FALSE;
      }
      changed = TRUE;
    }
    if(folder != NULL && group != NULL && folder->parent == group->self)
    {
      if(FO_MoveLocalFolder(folder, group, FALSE) == FALSE)
      {
        E(DBF_FOLDER, "ungroup local folder failed: %s", folder->Name);
        return FALSE;
      }
      changed = TRUE;
    }
  }
  if(group != NULL && group->parent == NULL && group->hiddenFromTree == FALSE &&
     DoMethod(G->MA->GUI.LT_FOLDERS, MUIM_NListtree_GetEntry, group->Treenode,
       MUIV_NListtree_GetEntry_Position_Head, MUIF_NONE) == 0)
  {
    if(GetCurrentFolder() == group ||
       (struct MUI_NListtree_TreeNode *)xget(G->MA->GUI.LT_FOLDERS, MUIA_NListtree_Active) == group->Treenode)
      MA_ClearFolderSelection();
    if(FO_SetFolderTreeVisible(group, FALSE) == FALSE)
    {
      E(DBF_FOLDER, "hide local folder group failed");
      return FALSE;
    }
    changed = TRUE;
  }
  return changed == FALSE || FO_SaveTree();
}

static BOOL FO_UpdateLocalFolderLayout(void)
{
  struct MailServerNode *server;
  struct Folder *folders[sizeof(localStandardTypes) / sizeof(localStandardTypes[0])];
  struct Folder *group;
  unsigned int i;
  BOOL hasMail = FALSE;
  BOOL changed = FALSE;

  if(G->AccountFolderLayout == FALSE)
    return FO_ShowHiddenLocalFolders();
  if(IsMainThread() == FALSE)
    return FALSE;

  IterateList(&C->pop3ServerList, struct MailServerNode *, server)
    return FO_ShowHiddenLocalFolders();

  group = FO_GetLocalFolderGroup();
  for(i = 0; i < sizeof(localStandardTypes) / sizeof(localStandardTypes[0]); i++)
  {
    struct Folder *folder = FO_GetFolderByType(localStandardTypes[i], NULL);
    folders[i] = folder;
    if(folder == NULL || (folder->parent != NULL &&
       (group == NULL || folder->parent != group->self)))
      continue;
    if(MA_GetIndex(folder) != FALSE && folder->Total > 0)
      hasMail = TRUE;
  }

  group = FO_GetLocalFolderGroup();
  if(hasMail && group == NULL && (group = FO_CreateLocalFolderGroup()) == NULL)
    return FALSE;

  for(i = 0; i < sizeof(localStandardTypes) / sizeof(localStandardTypes[0]); i++)
  {
    struct Folder *folder = folders[i];
    BOOL indexed;
    BOOL show;

    if(folder == NULL || (folder->parent != NULL &&
       (group == NULL || folder->parent != group->self)))
      continue;

    indexed = MA_GetIndex(folder);
    show = isProtectedFolder(folder) || indexed == FALSE || folder->Total > 0;
    if(show && hasMail)
    {
      BOOL needsMove = folder->parent != group->self || group->hiddenFromTree ||
                       folder->hiddenFromTree;
      if(FO_MoveLocalFolder(folder, group, TRUE) == FALSE)
        goto failure;
      changed = changed || needsMove;
    }
    else
    {
      if(group != NULL && folder->parent == group->self)
      {
        if(FO_MoveLocalFolder(folder, group, FALSE) == FALSE)
          goto failure;
        changed = TRUE;
      }
      if(show)
      {
        if(folder->hiddenFromTree)
        {
          if(FO_SetFolderTreeVisible(folder, TRUE) == FALSE)
            goto failure;
          changed = TRUE;
        }
      }
      else if(folder->hiddenFromTree == FALSE)
      {
        if(folder == GetCurrentFolder() ||
           (struct MUI_NListtree_TreeNode *)xget(G->MA->GUI.LT_FOLDERS, MUIA_NListtree_Active) == folder->Treenode)
          MA_ClearFolderSelection();
        if(FO_SetFolderTreeVisible(folder, FALSE) == FALSE)
        {
          E(DBF_FOLDER, "could not hide empty local folders");
          goto failure;
        }
        changed = TRUE;
      }
    }
  }

  if(group != NULL && group->parent == NULL && group->hiddenFromTree == FALSE &&
     DoMethod(G->MA->GUI.LT_FOLDERS, MUIM_NListtree_GetEntry, group->Treenode,
       MUIV_NListtree_GetEntry_Position_Head, MUIF_NONE) == 0)
  {
    if(GetCurrentFolder() == group ||
       (struct MUI_NListtree_TreeNode *)xget(G->MA->GUI.LT_FOLDERS, MUIA_NListtree_Active) == group->Treenode)
      MA_ClearFolderSelection();
    if(FO_SetFolderTreeVisible(group, FALSE) == FALSE)
      goto failure;
    changed = TRUE;
  }

  return changed == FALSE || FO_SaveTree();

failure:
  if(FO_ShowHiddenLocalFolders() == FALSE)
    E(DBF_FOLDER, "could not restore local folders after a tree update failure");
  return FALSE;
}

BOOL FO_HideUnconfiguredLocalFolders(void)
{
  static BOOL updating = FALSE;
  BOOL result;

  if(IsMainThread() == FALSE)
    return FALSE;
  // Loading an index can update statistics and re-enter this layout operation.
  if(updating)
    return TRUE;

  updating = TRUE;
  result = FO_UpdateLocalFolderLayout();
  updating = FALSE;
  return result;
}

///
/// StripMailDir
// strip the user's mail directory from a path if it is contained
static const char *StripMailDir(const char *path)
{
  ENTER();

  if(G->MA_MailDir[0] != '\0' && strnicmp(path, G->MA_MailDir, strlen(G->MA_MailDir)) == 0)
  {
    // strip the user's mail directory from the folder path
    path = &path[strlen(G->MA_MailDir)];
    if(*path == '/')
      path++;
  }

  RETURN(path);
  return path;
}

///
/// BuildFolderPath
// build a full path to a folder
char *BuildFolderPath(char *fullpath, const char *path, size_t fullpathSize)
{
  ENTER();

  CreateFilename("Folders", fullpath, fullpathSize);
  AddPart(fullpath, path, fullpathSize);

  RETURN(fullpath);
  return fullpath;
}

///
/// GenerateFolderID
// generate a unique ID for a folder
int GenerateFolderID(const struct Folder *folder)
{
  int id;
  char dateBuf[SIZE_LARGE];
  char *crcBuf = NULL;

  ENTER();

  // construct a string from the current date and the folder's full path
  DateStamp2String(dateBuf, sizeof(dateBuf), NULL, DSS_DATETIME, TZC_NONE);
  dstrcpy(&crcBuf, dateBuf);
  dstrcat(&crcBuf, " ");
  dstrcat(&crcBuf, folder->Fullpath);

  id = CRC32(crcBuf, dstrlen(crcBuf), 0);
  dstrfree(crcBuf);

  RETURN(id);
  return id;
}

// A backup is retained until the next successful replacement.
static int FO_TreeFileExists(const char *path)
{
  BPTR lock = Lock(path, ACCESS_READ);

  if(lock != 0)
  {
    UnLock(lock);
    return 1;
  }
  return IoErr() == ERROR_OBJECT_NOT_FOUND ? 0 : -1;
}

static BOOL FO_RestoreTree(const char *path, const char *backup)
{
  int exists = FO_TreeFileExists(path);
  int backupExists = FO_TreeFileExists(backup);

  if(exists < 0 || backupExists < 0)
    return FALSE;
  if(exists == 0 && backupExists == 1)
    return Rename(backup, path) != DOSFALSE;
  return TRUE;
}

///
/// FO_LoadTree
//  Loads folder list from a file
enum LoadTreeResult FO_LoadTree(void)
{
  char dotFoldersPath[SIZE_PATHFILE];
  char backupPath[SIZE_PATHFILE];
  char foldersPath[SIZE_PATHFILE];
  enum LoadTreeResult result = LTR_Failure;
  int nested = 0;
  int i = 0;
  int j = FI_MAX;
  FILE *fh;
  APTR lv = G->MA->GUI.LT_FOLDERS;
  struct MUI_NListtree_TreeNode *tn_root = MUIV_NListtree_Insert_ListNode_Root;
  struct FolderNode *fnode_root = NULL; // NULL == root
  BOOL saveTree = FALSE;
  BOOL accountLayout = FALSE;

  ENTER();

  G->AccountFolderLayout = FALSE;
  if(AddPath(dotFoldersPath, G->MA_MailDir, ".folders", sizeof(dotFoldersPath)) == NULL ||
     AddPath(backupPath, G->MA_MailDir, ".folders.bak", sizeof(backupPath)) == NULL)
  {
    ER_NewError(tr(MSG_ER_CantCreateFile), G->MA_MailDir);
    return LTR_QuitYAM;
  }
  D(DBF_FOLDER, "load folder tree from file '%s'", dotFoldersPath);

  CreateFilename("Folders", foldersPath, sizeof(foldersPath));
  if(CreateDirectory(foldersPath) == TRUE)
  {
    if(FO_RestoreTree(dotFoldersPath, backupPath) == FALSE)
    {
      E(DBF_FOLDER, "could not recover folder tree '%s'", dotFoldersPath);
      ER_NewError(tr(MSG_ER_CantCreateFile), dotFoldersPath);
      return LTR_QuitYAM;
    }
    if((fh = fopen(dotFoldersPath, "r")) != NULL)
    {
      char *buffer = NULL;
      size_t size = 0;
      ULONG version = 0;

      setvbuf(fh, NULL, _IOFBF, SIZE_FILEBUF);

      if(GetLine(&buffer, &size, fh) >= 3 && strncmp(buffer, "YFO", 3) == 0)
      {
        version = atoi(&buffer[3]);

        D(DBF_FOLDER, "found V%ld folder tree file", version);

        // save old folder tree definitions in any case
        if(version < LATEST_FOLDER_VERSION)
          saveTree = TRUE;

        if(version == 1)
        {
          LONG res;

          // ask the user if moving the folders is desired
          res = MUI_Request(G->App, NULL, MUIF_NONE,
                            tr(MSG_FOLDER_MOVE_WARNING_TITLE),
                            tr(MSG_FOLDER_MOVE_WARNING_GADS),
                            tr(MSG_FOLDER_MOVE_WARNING),
                            G->MA_MailDir);
          if(res == 0)
          {
            result = LTR_QuitYAM;
            goto failure;
          }
        }

        set(lv, MUIA_NListtree_Quiet, TRUE);
        while(GetLine(&buffer, &size, fh) >= 0)
        {
          if(strncmp(buffer, "@FOLDER", 7) == 0)
          {
            struct Folder *fo;

            if((fo = calloc(1, sizeof(*fo))) != NULL)
            {
              InitFolder(fo, FT_CUSTOM);
              strlcpy(fo->Name, Trim(&buffer[8]), sizeof(fo->Name));

              GetLine(&buffer, &size, fh);
              if(version == 1)
              {
                // V1 tree files might contain full folder path names in other locations than <MAILDIR>/Folders
                strlcpy(fo->Path, StripMailDir(Trim(buffer)), sizeof(fo->Path));
              }
              else
              {
                // V2+ tree files contain the directory name only
                strlcpy(fo->Path, Trim(buffer), sizeof(fo->Path));
              }

              if(version >= 3)
              {
                // V3 introduced unique folder IDs
                GetLine(&buffer, &size, fh);
                fo->ID = strtoul(Trim(buffer), NULL, 16);
              }

              if((fo->messages = CreateMailList()) != NULL)
              {
                // set up the full path to the folder
                // IMAP folders live in per-account subdirectories, so keep relative paths intact
                if(version >= 2 && strchr(fo->Path, ':') == NULL && fo->Path[0] != '/')
                  BuildFolderPath(fo->Fullpath, fo->Path, sizeof(fo->Fullpath));
                else
                  BuildFolderPath(fo->Fullpath, FilePart(fo->Path), sizeof(fo->Fullpath));

                if(version == 1)
                {
                  char v1path[SIZE_PATHFILE];

                  if(strchr(fo->Path, ':') != NULL)
                  {
                    // the path is an absolute path already
                    strlcpy(v1path, fo->Path, sizeof(v1path));
                  }
                  else
                  {
                    // concatenate the default mail dir and the folder's relative path to an absolute path
                    AddPath(v1path, G->MA_MailDir, fo->Path, sizeof(v1path));
                  }

                  D(DBF_FOLDER, "old V1 path '%s'", v1path);
                  D(DBF_FOLDER, "new V2+ path '%s'", fo->Fullpath);

                  // first check if the new path differs from the old one
                  if(strcasecmp(v1path, fo->Fullpath) != 0)
                  {
                    // then check if the new folder directory already exists
                    if(FileExists(fo->Fullpath) == TRUE)
                    {
                      char path[SIZE_PATH];
                      ULONG count;
                      int len;

                      // create a new folder directory name by appending a unique number
                      D(DBF_FOLDER, "directory '%s' already exists, creating new unique path", fo->Fullpath);
                      len = strlcpy(path, fo->Fullpath, sizeof(path));
                      count = 0;
                      do
                      {
                        count++;
                        len += snprintf(fo->Fullpath + len, sizeof(fo->Fullpath) - len, "_%d", (int)count);
                      }
                      while(FileExists(fo->Fullpath) == TRUE);
                    }

                    D(DBF_FOLDER, "move folder contents from '%s' to '%s'", v1path, fo->Fullpath);
                    MoveDirectory(v1path, fo->Fullpath);
                  }

                  // use the unique directory name only as path from now on
                  strlcpy(fo->Path, FilePart(fo->Fullpath), sizeof(fo->Path));
                }

                if(CreateDirectory(fo->Fullpath) == TRUE)
                {
                  struct FolderNode *fnode;
                  struct MUI_NListtree_TreeNode *tn;

                  // if there doesn't exist any .fconfig configuration in the folder
                  // we do have to generate it and we do that by analyzing its name,
                  // comparing it to the default folder names we know.
                  if(FO_LoadConfig(fo) == FALSE)
                  {
                    char *folderpath = fo->Path;

                    // check if this is a so-called "standard" folder (INCOMING/OUTGOING etc.)
                    if(stricmp(folderpath, FolderName[FT_INCOMING]) == 0)
                      fo->Type = FT_INCOMING;
                    else if(stricmp(folderpath, FolderName[FT_OUTGOING]) == 0)
                      fo->Type = FT_OUTGOING;
                    else if(stricmp(folderpath, FolderName[FT_SENT]) == 0)
                      fo->Type = FT_SENT;
                    else if(stricmp(folderpath, FolderName[FT_TRASH]) == 0)
                      fo->Type = FT_TRASH;
                    else if(C->SpamFilterEnabled == TRUE && stricmp(folderpath, FolderName[FT_SPAM]) == 0)
                      fo->Type = FT_SPAM;
                    else if(stricmp(folderpath, FolderName[FT_DRAFTS]) == 0)
                      fo->Type = FT_DRAFTS;

                    // Save the config now because it could be changed in the meantime
                    if(FO_SaveConfig(fo) == FALSE)
                    {
                      FreeFolder(fo);
                      goto failure;
                    }
                  }

                  fo->SortIndex = i++;
                  fo->ImageIndex = j;

                  // now we load the folder images if they exists
                  if(FO_LoadFolderImage(fo) == TRUE)
                  {
                    j++;
                  }
                  else
                  {
                    // the new/unread statistics are still at zero, so this will result
                    // in the "no new mails" images
                    FO_SetFolderImage(fo);
                  }

                  LockFolderList(G->folders);
                  fnode = AddNewFolderNode(G->folders, fo);
                  UnlockFolderList(G->folders);

                  // now we add this folder to the folder listtree
                  if(fnode == NULL ||
                     (tn = (struct MUI_NListtree_TreeNode *)DoMethod(lv, MUIM_NListtree_Insert, fo->Name, fnode, tn_root, MUIV_NListtree_Insert_PrevNode_Tail, MUIF_NONE)) == NULL)
                  {
                    FreeFolder(fo);
                    goto failure;
                  }

                  // ensure a unique folder ID
                  if(fo->ID == 0)
                  {
                    fo->ID = GenerateFolderID(fo);
                    D(DBF_FOLDER, "generated new ID %08lx for folder '%s'", fo->ID, fo->Name);
                    // remember to save the newly generated ID in the .folders file
                    saveTree = TRUE;
                  }

                  // remember the backlink to our own folder node
                  fnode->folder->self = fnode;

                  // remember the treenode and folder root
                  fo->Treenode = tn;
                  fo->parent = fnode_root;
                }
              }
              else
              {
                FreeFolder(fo);
                goto failure;
              }

              // skip all lines until we find the folder end marker
              do
              {
                if(strcmp(buffer, "@ENDFOLDER") == 0)
                  break;
              }
              while(GetLine(&buffer, &size, fh) >= 0);
            }
          }
          else if(strncmp(buffer, "@SEPARATOR", 10) == 0)
          {
            struct Folder *fo;

            if((fo = calloc(1, sizeof(*fo))) != NULL)
            {
              long tnflags = TNF_LIST;
              struct FolderNode *fnode;
              struct MUI_NListtree_TreeNode *tn;

              // SEPARATOR support is obsolete since the folder hierachical order
              // that's why we handle SEPARATORs as GROUPs now for backward compatibility
              InitFolder(fo, FT_GROUP);
              strlcpy(fo->Name, Trim(&buffer[11]), sizeof(fo->Name));
              do
              {
                if(strcmp(buffer, "@ENDSEPARATOR") == 0)
                  break;
              }
              while(GetLine(&buffer, &size, fh) >= 0);
              fo->SortIndex = i++;

              LockFolderList(G->folders);
              fnode = AddNewFolderNode(G->folders, fo);
              UnlockFolderList(G->folders);

              if(fnode == NULL ||
                 (tn = (struct MUI_NListtree_TreeNode *)DoMethod(lv, MUIM_NListtree_Insert, fo->Name, fnode, MUIV_NListtree_Insert_ListNode_Root, MUIV_NListtree_Insert_PrevNode_Tail, tnflags)) == NULL)
              {
                FreeFolder(fo);
                goto failure;
              }

              // remember the backlink to our own folder node
              fnode->folder->self = fnode;

              // remember the treenode and folder root
              fo->Treenode = tn;
              fo->parent = NULL;
            }
          }
          else if(strncmp(buffer, "@GROUP", 6) == 0)
          {
            struct Folder *fo;

            if((fo = calloc(1, sizeof(*fo))) != NULL)
            {
              long tnflags = TNF_LIST;
              struct FolderNode *fnode;

              InitFolder(fo, FT_GROUP);
              strlcpy(fo->Name, Trim(&buffer[7]), sizeof(fo->Name));

              // now we check if the node should be open or not
              if(GetLine(&buffer, &size, fh) >= 0)
              {
                // if it is greater zero then the node should be displayed open
                if(atoi(buffer) > 0)
                  setFlag(tnflags, TNF_OPEN);
              }

              LockFolderList(G->folders);
              fnode = AddNewFolderNode(G->folders, fo);
              UnlockFolderList(G->folders);

              // now we are going to add this treenode to the list
              if(fnode == NULL ||
                 (tn_root = (struct MUI_NListtree_TreeNode *)DoMethod(lv, MUIM_NListtree_Insert, fo->Name, fnode, tn_root, MUIV_NListtree_Insert_PrevNode_Tail, tnflags)) == NULL)
              {
                FreeFolder(fo);
                goto failure;
              }

              // remember the backlink to our own folder node
              fnode->folder->self = fnode;

              // remember the treenode and folder parent
              fo->Treenode = tn_root;
              fo->parent = fnode_root;

              // set the new parent folder to this one
              fnode_root = fnode;

              nested++;
            }
          }
          else if(strcmp(buffer, "@ACCOUNTLAYOUT 1") == 0 && nested == 0)
          {
            accountLayout = TRUE;
          }
          else if(strncmp(buffer, "@IMAPACCOUNT ", 13) == 0 && fnode_root != NULL)
          {
            strlcpy(fnode_root->folder->imapAccountKey, Trim(&buffer[13]),
                    sizeof(fnode_root->folder->imapAccountKey));
            if(strcmp(fnode_root->folder->imapAccountKey, LOCAL_FOLDER_GROUP_KEY) == 0 &&
               stricmp(fnode_root->folder->Name, "Local folders") == 0 &&
               strcmp(fnode_root->folder->Name, tr(MSG_FO_LOCAL_FOLDERS)) != 0)
            {
              strlcpy(fnode_root->folder->Name, tr(MSG_FO_LOCAL_FOLDERS),
                      sizeof(fnode_root->folder->Name));
              DoMethod(lv, MUIM_NListtree_Rename, fnode_root->folder->Treenode,
                       fnode_root->folder->Name, MUIF_NONE);
              saveTree = TRUE;
            }
          }
          else if(strncmp(buffer, "@IMAPDIR ", 9) == 0 && fnode_root != NULL)
          {
            strlcpy(fnode_root->folder->imapAccountDir, Trim(&buffer[9]),
                    sizeof(fnode_root->folder->imapAccountDir));
          }
          else if(strcmp(buffer,"@ENDGROUP") == 0)
          {
            nested--;

            // now we check if the nested is zero and if yes then we set tn_root = MUIV_NListtree_Insert_ListNode_Root
            // otherwise we go back to the root of the root
            if(nested == 0)
            {
              tn_root = MUIV_NListtree_Insert_ListNode_Root;
              fnode_root = NULL;
            }
            else
            {
              tn_root = (struct MUI_NListtree_TreeNode *)DoMethod(lv, MUIM_NListtree_GetEntry, tn_root, MUIV_NListtree_GetEntry_Position_Parent, MUIF_NONE);
              if(tn_root != NULL)
                fnode_root = (struct FolderNode *)tn_root->tn_User;
              else
                fnode_root = NULL;
            }
          }
        }

        xset(lv, MUIA_NListtree_Active, MUIV_NListtree_Active_FirstVisible,
                 MUIA_NListtree_Quiet,  FALSE);

        result = LTR_Success;
      }
      else
      {
        E(DBF_FOLDER, "invalid head line '%s'", buffer);
      }

failure:
      fclose(fh);

      free(buffer);

      // in case of an error we didn't leave the loop above in a normal fashion and hence have to
      // revert the listtree's quiet state
      if(result == LTR_Failure)
        set(lv, MUIA_NListtree_Quiet,  FALSE);

      // save the new tree file in case the loaded version required updates
      if(result == LTR_Success && saveTree == TRUE)
      {
        D(DBF_FOLDER, "save V%ld folder tree file", LATEST_FOLDER_VERSION);
        G->AccountFolderLayout = accountLayout;
        FO_SaveTree();
      }
    }
    else
      E(DBF_FOLDER, "failed to open folder tree file '%s'", dotFoldersPath);

    // if the nest count is still greater zero we have a misconfiguration
    if(result == LTR_Success && nested > 0)
    {
      E(DBF_FOLDER, "malformed folder tree file '%s', nest counter %ld", dotFoldersPath, nested);
      result = LTR_Failure;
    }
  }
  else
  {
    E(DBF_FOLDER, "failed to create '%s' directory", foldersPath);
    result = LTR_Failure;
  }

  G->AccountFolderLayout = result == LTR_Success && accountLayout;
  RETURN(result);
  return result;
}

static BOOL FO_LayoutFileMissing(const char *path)
{
  BPTR lock = Lock(path, ACCESS_READ);

  if(lock != 0)
  {
    UnLock(lock);
    return FALSE;
  }
  if(IoErr() == ERROR_OBJECT_NOT_FOUND)
    return TRUE;
  W(DBF_FOLDER, "could not check folder layout file '%s'", path);
  return FALSE;
}

BOOL FO_IsNewAccountConfig(int configResult, const char *configFile)
{
  return configResult == -1 && configFile != NULL && FO_LayoutFileMissing(configFile);
}

void FO_SelectNewAccountLayout(BOOL newConfig, enum LoadTreeResult treeResult)
{
  char path[SIZE_PATHFILE];

  if(newConfig && treeResult == LTR_Failure &&
     AddPath(path, G->MA_MailDir, ".folders", sizeof(path)) != NULL &&
     FO_LayoutFileMissing(path))
    G->AccountFolderLayout = TRUE;
}

///
/// FO_SaveFolder
// Save the persistent identity of a mail folder.
static BOOL FO_SaveFolder(FILE *fh, const struct Folder *folder)
{
  return fprintf(fh, "@FOLDER %s\n"
                     "%s\n"
                     "%08x\n"
                     "@ENDFOLDER\n",
                 folder->Name, folder->Path, folder->ID) >= 0;
}

static BOOL FO_SaveGroup(FILE *fh, const struct Folder *folder, BOOL open)
{
  if(fprintf(fh, "@GROUP %s\n%d\n", folder->Name, open) < 0)
    return FALSE;
  if(folder->imapAccountKey[0] != '\0' &&
     fprintf(fh, "@IMAPACCOUNT %s\n", folder->imapAccountKey) < 0)
    return FALSE;
  if(folder->imapAccountDir[0] != '\0' &&
     fprintf(fh, "@IMAPDIR %s\n", folder->imapAccountDir) < 0)
    return FALSE;
  return TRUE;
}

static BOOL FO_SaveHiddenFolders(FILE *fh)
{
  struct FolderNode *node;
  BOOL success = TRUE;

  LockFolderListShared(G->folders);
  ForEachFolderNode(G->folders, node)
  {
    const struct Folder *folder = node->folder;
    if(folder->hiddenFromTree &&
       strcmp(folder->imapAccountKey, LOCAL_FOLDER_GROUP_KEY) != 0)
    {
      if(folder->Treenode != NULL || folder->parent != NULL)
      {
        W(DBF_FOLDER, "cannot save hidden folder '%s' with a tree node or parent", folder->Name);
        success = FALSE;
        break;
      }
      if(isGroupFolder(folder))
      {
        if(FO_SaveGroup(fh, folder, TRUE) == FALSE || fputs("@ENDGROUP\n", fh) == EOF)
          success = FALSE;
      }
      else if(FO_SaveFolder(fh, folder) == FALSE)
        success = FALSE;
      if(success == FALSE)
        break;
    }
  }
  UnlockFolderList(G->folders);
  return success;
}

///
/// FO_SaveSubTree
//  Saves a sub folder list to a file
static BOOL FO_SaveSubTree(FILE *fh, struct MUI_NListtree_TreeNode *subtree)
{
  BOOL success = TRUE;
  BOOL noendgroup = FALSE;
  struct Folder *fo;
  struct MUI_NListtree_TreeNode *tn, *tn_root, *tn_parent;
  APTR lv = G->MA->GUI.LT_FOLDERS;
  int i;

  ENTER();

  // The root-Treenode is the subtree at the start
  tn_root = subtree;

  for(i = 0;; i++)
  {
    if(tn_root == MUIV_NListtree_GetEntry_ListNode_Root)
    {
      tn = tn_root = (struct MUI_NListtree_TreeNode *)DoMethod(lv, MUIM_NListtree_GetEntry, MUIV_NListtree_GetEntry_ListNode_Root, 0, MUIF_NONE);
      tn_parent = subtree = (struct MUI_NListtree_TreeNode *)DoMethod(lv, MUIM_NListtree_GetEntry, tn, MUIV_NListtree_GetEntry_Position_Parent, MUIF_NONE);
      noendgroup = TRUE;
    }
    else
    {
      // get the next treenode
      if(i == 0)
        tn = (struct MUI_NListtree_TreeNode *)DoMethod(lv, MUIM_NListtree_GetEntry, tn_root, i, MUIF_NONE);
      else
        tn = (struct MUI_NListtree_TreeNode *)DoMethod(lv, MUIM_NListtree_GetEntry, tn_root, MUIV_NListtree_GetEntry_Position_Next, MUIF_NONE);

      // get the parent node of the treenode
      tn_parent = (struct MUI_NListtree_TreeNode *)DoMethod(lv, MUIM_NListtree_GetEntry, tn, MUIV_NListtree_GetEntry_Position_Parent, MUIF_NONE);
    }

    // if tn is null or the parent of the next is not the same like the caller of this function
    // we are going to print ENDGROUP and return
    if(tn == NULL || tn_parent != subtree)
    {
      // if we reach here it's just the end of a GROUP
      if(noendgroup == FALSE && fputs("@ENDGROUP\n", fh) == EOF)
        success = FALSE;

      break;
    }
    else
    {
      fo = ((struct FolderNode *)tn->tn_User)->folder;
      if(fo == NULL)
      {
        success = FALSE;
        break;
      }

      fo->SortIndex = i;

      if(isGroupFolder(fo))
      {
        if(FO_SaveGroup(fh, fo, isFlagSet(tn->tn_Flags, TNF_OPEN)) == FALSE)
          success = FALSE;

        // Now we recursively save this subtree first
        if(FO_SaveSubTree(fh, tn) == FALSE)
          success = FALSE;
      }
      else
      {
        if(FO_SaveFolder(fh, fo) == FALSE)
          success = FALSE;
      }

      tn_root = tn;
    }
  }

  RETURN(success);
  return success;
}

///
/// FO_SaveTree
//  Saves folder list to a file
BOOL FO_SaveTree(void)
{
  char dotFoldersPath[SIZE_PATHFILE];
  char backupPath[SIZE_PATHFILE];
  char temporaryPath[SIZE_PATHFILE];
  BOOL success = FALSE;
  FILE *fh;
  int exists, backupExists;

  ENTER();

  if(AddPath(dotFoldersPath, G->MA_MailDir, ".folders", sizeof(dotFoldersPath)) == NULL ||
     AddPath(backupPath, G->MA_MailDir, ".folders.bak", sizeof(backupPath)) == NULL ||
     AddPath(temporaryPath, G->MA_MailDir, ".folders.tmp", sizeof(temporaryPath)) == NULL)
  {
    ER_NewError(tr(MSG_ER_CantCreateFile), G->MA_MailDir);
    return FALSE;
  }

  if(FO_RestoreTree(dotFoldersPath, backupPath) == TRUE &&
     (fh = fopen(temporaryPath, "w")) != NULL)
  {
    setvbuf(fh, NULL, _IOFBF, SIZE_FILEBUF);

    fprintf(fh, "YFO%d - YAM Folders\n", LATEST_FOLDER_VERSION);
    if(G->AccountFolderLayout)
      fputs("@ACCOUNTLAYOUT 1\n", fh);

    success = FO_SaveSubTree(fh, MUIV_NListtree_GetEntry_ListNode_Root);
    if(FO_SaveHiddenFolders(fh) == FALSE || ferror(fh) != 0)
      success = FALSE;
    if(fclose(fh) != 0)
      success = FALSE;

    if(success)
    {
      exists = FO_TreeFileExists(dotFoldersPath);
      backupExists = FO_TreeFileExists(backupPath);
      if(exists < 0 || backupExists < 0)
        success = FALSE;
      else if(exists == 1 &&
              ((backupExists == 1 && DeleteFile(backupPath) == DOSFALSE) ||
               Rename(dotFoldersPath, backupPath) == DOSFALSE))
        success = FALSE;
      else if(Rename(temporaryPath, dotFoldersPath) == DOSFALSE)
      {
        success = FALSE;
        if(FO_RestoreTree(dotFoldersPath, backupPath) == FALSE)
          E(DBF_FOLDER, "could not restore folder tree backup '%s'", backupPath);
      }
    }
    if(success == FALSE)
      remove(temporaryPath);
  }

  if(success == FALSE)
  {
    E(DBF_FOLDER, "could not write folder tree '%s'", dotFoldersPath);
    ER_NewError(tr(MSG_ER_CantCreateFile), dotFoldersPath);
  }

  RETURN(success);
  return success;
}

///
/// FO_SetFolderImage
// set a folder's image depending on its type and the number of new/unread mails
void FO_SetFolderImage(struct Folder *folder)
{
  ENTER();

  // if this folder hasn't got any own folder image in the folder
  // directory and it is one of our standard folders we have to
  // check which image we put in front of it
  if(folder->imageObject == NULL)
  {
    if(isIncomingFolder(folder) || folder->imapIconType == FT_INCOMING)
      folder->ImageIndex = (folder->Unread != 0) ? FI_INCOMING_NEW : FI_INCOMING;
    else if(isOutgoingFolder(folder))
      folder->ImageIndex = (folder->Unread != 0) ? FI_OUTGOING_NEW : FI_OUTGOING;
    else if(isTrashFolder(folder) || folder->imapIconType == FT_TRASH)
      folder->ImageIndex = (folder->Unread != 0) ? FI_TRASH_NEW : FI_TRASH;
    else if(isSentFolder(folder) || folder->imapIconType == FT_SENT)
      folder->ImageIndex = FI_SENT;
    else if(isSpamFolder(folder) || folder->imapIconType == FT_SPAM)
      folder->ImageIndex = (folder->Unread != 0) ? FI_SPAM_NEW : FI_SPAM;
    else if(isDraftsFolder(folder) || folder->imapIconType == FT_DRAFTS)
      folder->ImageIndex = (folder->Unread != 0) ? FI_DRAFTS_NEW : FI_DRAFTS;
    else if(isArchiveFolder(folder))
      folder->ImageIndex = FI_ARCHIVE;
    else
      folder->ImageIndex = -1;
  }

  LEAVE();
}

///
/// FO_UpdateTreeStatistics
// recalculate the number of new/unread/etc mails in a folder and update the parent treenodes
void FO_UpdateTreeStatistics(const struct Folder *folder, const BOOL redraw)
{
  struct MUI_NListtree_TreeNode *tn;
  struct MUI_NListtree_TreeNode *tn_parent;

  ENTER();

  if(folder->hiddenFromTree == TRUE)
  {
    LEAVE();
    return;
  }

  tn = folder->Treenode;

  if(redraw == TRUE)
  {
    // let's redraw the folderentry in the listtree
    DoMethod(G->MA->GUI.LT_FOLDERS, MUIM_NListtree_Redraw, tn, MUIF_NONE);
  }

  // Now we have to recalculate all parent and grandparents treenodes to
  // set their status accordingly.
  while((tn_parent = (struct MUI_NListtree_TreeNode *)DoMethod(G->MA->GUI.LT_FOLDERS, MUIM_NListtree_GetEntry, tn, MUIV_NListtree_GetEntry_Position_Parent, MUIF_NONE)))
  {
    if(tn_parent->tn_User != NULL)
    {
      struct Folder *fo_parent = ((struct FolderNode *)tn_parent->tn_User)->folder;
      int i;

      // clear the parent mailvariables first
      fo_parent->Unread = 0;
      fo_parent->New = 0;
      fo_parent->Total = 0;
      fo_parent->Sent = 0;
      fo_parent->Size = 0;

      // Now we scan every child of the parent and count the mails
      for(i=0;;i++)
      {
        struct MUI_NListtree_TreeNode *tn_child;
        struct Folder *fo_child;

        tn_child = (struct MUI_NListtree_TreeNode *)DoMethod(G->MA->GUI.LT_FOLDERS, MUIM_NListtree_GetEntry, tn_parent, i, MUIV_NListtree_GetEntry_Flag_SameLevel);
        if(tn_child == NULL)
          break;

        fo_child = ((struct FolderNode *)tn_child->tn_User)->folder;

        fo_parent->Unread    += fo_child->Unread;
        fo_parent->New       += fo_child->New;
        fo_parent->Total     += fo_child->Total;
        fo_parent->Sent      += fo_child->Sent;
        fo_parent->Size      += fo_child->Size;
      }

      if(redraw == TRUE)
        DoMethod(G->MA->GUI.LT_FOLDERS, MUIM_NListtree_Redraw, tn_parent, MUIF_NONE);

      // for the next step we set tn to the current parent so that we get the
      // grandparents ;)
      tn = tn_parent;
    }
    else
      break;
  }

  LEAVE();
}

///
static const char *const imapSyncFileNames[] = {
  IMAP_STATE_FILE, IMAP_STATE_BACKUP, IMAP_STATE_TEMP,
  IMAP_UID_MAP_FILE, IMAP_UID_MAP_BACKUP, IMAP_UID_MAP_TEMP,
  IMAP_UPLOAD_FILE, IMAP_UPLOAD_BACKUP, IMAP_UPLOAD_TEMP,
  IMAP_DRAFT_UPLOAD_FILE, IMAP_DRAFT_UPLOAD_BACKUP, IMAP_DRAFT_UPLOAD_TEMP
};

static BOOL CanMoveIMAPSyncFiles(const struct Folder *fo, const struct Folder *oldfo)
{
  char marker[SIZE_PATHFILE];
  size_t i;

  // Do not move the journal without its snapshots during a cross-volume move.
  if(AddPath(marker, oldfo->Fullpath, IMAP_DRAFT_SNAPSHOT_MARKER, sizeof(marker)) == NULL ||
     FileExists(marker) == TRUE ||
     AddPath(marker, oldfo->Fullpath, IMAP_DRAFT_SNAPSHOT_INTENT, sizeof(marker)) == NULL ||
     FileExists(marker) == TRUE)
  {
    W(DBF_FOLDER, "cannot move folder with IMAP draft snapshots");
    return FALSE;
  }

  for(i = 0; i < sizeof(imapSyncFileNames) / sizeof(imapSyncFileNames[0]); i++)
  {
    char source[SIZE_PATHFILE], destination[SIZE_PATHFILE];
    AddPath(source, oldfo->Fullpath, imapSyncFileNames[i], sizeof(source));
    AddPath(destination, fo->Fullpath, imapSyncFileNames[i], sizeof(destination));
    if(FileExists(source) == TRUE && FileExists(destination) == TRUE)
    {
      W(DBF_FOLDER, "IMAP checkpoint destination '%s' already exists", destination);
      return FALSE;
    }
  }
  return TRUE;
}

static BOOL MoveIMAPSyncFiles(const struct Folder *fo, const struct Folder *oldfo)
{
  size_t i;

  if(CanMoveIMAPSyncFiles(fo, oldfo) == FALSE)
    return FALSE;

  for(i = 0; i < sizeof(imapSyncFileNames) / sizeof(imapSyncFileNames[0]); i++)
  {
    char source[SIZE_PATHFILE], destination[SIZE_PATHFILE];
    AddPath(source, oldfo->Fullpath, imapSyncFileNames[i], sizeof(source));
    AddPath(destination, fo->Fullpath, imapSyncFileNames[i], sizeof(destination));
    if(FileExists(source) == FALSE)
      continue;

    if(RenameFile(source, destination) == FALSE)
    {
      FILE *fh = fopen(destination, "wb");
      BOOL copied;

      if(fh == NULL)
        return FALSE;
      copied = CopyFile(NULL, fh, source, NULL);
      if(fclose(fh) != 0)
        copied = FALSE;
      if(copied == FALSE)
      {
        if(DeleteFile(destination) == DOSFALSE)
          W(DBF_FOLDER, "failed to remove incomplete IMAP checkpoint '%s'", destination);
        return FALSE;
      }
      if(DeleteFile(source) == DOSFALSE)
      {
        W(DBF_FOLDER, "failed to remove old IMAP checkpoint '%s'", source);
        return FALSE;
      }
    }
  }
  return TRUE;
}

/// FO_MoveFolderDir
//  Moves a folder to a new directory
BOOL FO_MoveFolderDir(struct Folder *fo, struct Folder *oldfo)
{
  BOOL success = TRUE;
  char totalStr[SIZE_SMALL];
  struct BusyNode *busy;
  struct MailNode *mnode;
  ULONG i;

  ENTER();

  if(CanMoveIMAPSyncFiles(fo, oldfo) == FALSE)
  {
    RETURN(FALSE);
    return FALSE;
  }

  busy = BusyBegin(BUSY_PROGRESS_ABORT);
  snprintf(totalStr, sizeof(totalStr), "%d", fo->Total);
  BusyText(busy, tr(MSG_BusyMoving), totalStr);

  LockMailListShared(fo->messages);

  i = 0;
  ForEachMailNode(fo->messages, mnode)
  {
    struct Mail *mail = mnode->mail;
    char srcbuf[SIZE_PATHFILE];
    char dstbuf[SIZE_PATHFILE];

    if(BusyProgress(busy, ++i, fo->Total) == FALSE)
    {
      success = FALSE;
      break;
    }

    GetMailFile(dstbuf, sizeof(dstbuf), fo, mail);
    GetMailFile(srcbuf, sizeof(srcbuf), oldfo, mail);

    D(DBF_FOLDER, "move mail file '%s' to '%s'", srcbuf, dstbuf);
    if(MoveFile(srcbuf, dstbuf) == TRUE)
    {
      success = RepackMailFile(mail, fo->Mode, fo->Password);
    }
    else
    {
      W(DBF_FOLDER, "failed to move file '%s' to '%s'", srcbuf, dstbuf);
      success = FALSE;
    }
  }

  UnlockMailList(fo->messages);

  if(success == TRUE)
  {
    char srcbuf[SIZE_PATHFILE];
    char dstbuf[SIZE_PATHFILE];

    // now we try to move an existing .index file
    AddPath(srcbuf, oldfo->Fullpath, ".index", sizeof(srcbuf));
    AddPath(dstbuf, fo->Fullpath, ".index", sizeof(dstbuf));
    if(FileExists(srcbuf) == TRUE && MoveFile(srcbuf, dstbuf) == FALSE)
    {
      W(DBF_FOLDER, "failed to move file '%s' to '%s'", srcbuf, dstbuf);
      success = FALSE;
    }
    else
    {
      // now we try to move the .fimage file aswell
      AddPath(srcbuf, oldfo->Fullpath, ".fimage", sizeof(srcbuf));
      AddPath(dstbuf, fo->Fullpath, ".fimage", sizeof(dstbuf));
      if(FileExists(srcbuf) == TRUE && MoveFile(srcbuf, dstbuf) == FALSE)
      {
        W(DBF_FOLDER, "failed to copy file '%s' to '%s'", srcbuf, dstbuf);
        success = FALSE;
      }
      else
      {
        if(MoveIMAPSyncFiles(fo, oldfo) == FALSE)
          success = FALSE;
        else
        {
          // The source may be a volume and not deletable.
          DeleteMailDir(oldfo->Fullpath, FALSE);
        }
      }
    }
  }

  BusyEnd(busy);

  RETURN(success);
  return success;
}

///
