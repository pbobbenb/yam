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

 Superclass:  MUIC_Cycle
 Description: Cycle object to choose a mail server

***************************************************************************/

#include <stdlib.h>
#include <string.h>

#include "MailServerChooser_cl.h"

#include "YAM_utilities.h"

#include "Locale.h"
#include "MUIObjects.h"
#include "MailServers.h"

#include "Debug.h"

/* CLASSDATA
struct Data
{
  struct MinList *serverList;       // list of servers
  struct MailServerNode *curServer; // ptr to currently active mail server
  char **serverArray;               // titles for the different servers that can be selected
  ULONG createIndex;
};
*/

/* Overloaded Methods */
/// OVERLOAD(OM_NEW)
OVERLOAD(OM_NEW)
{
  #if defined(__AROS__)
  // Zune must be provided a valid MUIA_Cycle_Entries pointer
  static const char *dummy[] = { "", NULL };
  #endif

  ENTER();

  if((obj = DoSuperNew(cl, obj,

    MUIA_CycleChain,    TRUE,
    MUIA_Font,          MUIV_Font_Button,
    #if defined(__AROS__)
    MUIA_Cycle_Entries, dummy,
    #endif

    TAG_MORE, inittags(msg))) != NULL)
  {
    GETDATA;

    // we must know the list on which we operate as there is a difference
    // between the global config and the config being edited
    data->serverList = (struct MinList *)GetTagData(ATTR(MailServerList), (IPTR)NULL, inittags(msg));
    data->curServer = (struct MailServerNode *)GetTagData(ATTR(MailServer), (IPTR)NULL, inittags(msg));

    // set up the full description of all active mail servers
    DoMethod(obj, METHOD(UpdateMailServers));

    // notify ourselves about changed active items
    DoMethod(obj, MUIM_Notify, MUIA_Cycle_Active, MUIV_EveryTime, obj, 3, MUIM_Set, ATTR(MailServerIndex), MUIV_TriggerValue);
  }

  RETURN((IPTR)obj);
  return (IPTR)obj;
}

///
/// OVERLOAD(OM_DISPOSE)
OVERLOAD(OM_DISPOSE)
{
  GETDATA;
  ULONG result;

  ENTER();

  // free the string array
  FreeStrArray(data->serverArray);

  // signal the super class to dispose as well
  result = DoSuperMethodA(cl, obj, msg);

  RETURN(result);
  return result;
}

///
/// OVERLOAD(OM_SET)
OVERLOAD(OM_SET)
{
  GETDATA;
  struct TagItem *tags = inittags(msg), *tag;

  while((tag = NextTagItem((APTR)&tags)) != NULL)
  {
    switch(tag->ti_Tag)
    {
      case ATTR(MailServerList):
      {
        data->serverList = (struct MinList *)tag->ti_Data;
        data->curServer = NULL;
        DoMethod(obj, METHOD(UpdateMailServers));
      }
      break;

      case ATTR(MailServer):
      {
        struct MailServerNode *newServer = (struct MailServerNode *)tag->ti_Data;

        if(data->serverList != NULL)
        {
          int j = 0;

          // find the new server and set it as active entry
          if(newServer != NULL)
          {
            int i = 1;
            struct MailServerNode *msn;

            IterateList(data->serverList, struct MailServerNode *, msn)
            {
              if(msn == newServer)
              {
                j = i;
                break;
              }
              i++;
            }
          }

          data->curServer = j != 0 ? newServer : NULL;

          // set the new active item without triggering notifications
          nnset(obj, MUIA_Cycle_Active, j);
        }
      }
      break;

      case ATTR(MailServerIndex):
      {
        if(data->serverList != NULL)
        {
          if(tag->ti_Data < data->createIndex)
          {
            struct MailServerNode *newServer = tag->ti_Data == 0 ? NULL :
              GetMailServer(data->serverList, tag->ti_Data - 1);
            set(obj, ATTR(MailServer), newServer);
          }
        }
      }
      break;
    }
  }

  return DoSuperMethodA(cl, obj, msg);
}

///
///
/// OVERLOAD(OM_GET)
OVERLOAD(OM_GET)
{
  GETDATA;
  IPTR *store = ((struct opGet *)msg)->opg_Storage;

  switch(((struct opGet *)msg)->opg_AttrID)
  {
    case ATTR(MailServer): *store = (IPTR)data->curServer; return TRUE;
    case ATTR(CreateIndex): *store = data->createIndex; return TRUE;
  }

  return DoSuperMethodA(cl, obj, msg);
}

///

/* Private Functions */

/* Public Methods */
/// DECLARE(UpdateMailServers)
// updates the str array containing all servers
DECLARE(UpdateMailServers)
{
  GETDATA;

  ENTER();

  if(data->serverList != NULL)
  {
    struct MailServerNode *msn;
    int numServers = 0;
    int i = 1;
    int selected = 0;
    char **entries;

    // first we find out how many entries the server list has
    IterateList(data->serverList, struct MailServerNode *, msn)
    {
      numServers++;
    }

    if((entries = calloc(numServers + 3, sizeof(char *))) != NULL)
    {
      entries[0] = strdup(tr(MSG_CO_SERVER_UNASSIGNED));
      IterateList(data->serverList, struct MailServerNode *, msn)
      {
        entries[i] = strdup(msn->description[0] == '\0' || strcmp(msn->description, "@") == 0 ? tr(MSG_NewEntry) : msn->description);
        if(msn == data->curServer)
          selected = i;
        i++;
      }
      entries[i] = strdup(tr(MSG_CO_CREATE_SERVER));
      if(entries[0] != NULL && entries[i] != NULL)
      {
        int j;
        for(j = 1; j < i && entries[j] != NULL; j++)
          ;
        if(j == i)
        {
          char **oldEntries = data->serverArray;
          data->serverArray = entries;
          data->createIndex = i;
          if(selected == 0)
            data->curServer = NULL;
          nnset(obj, MUIA_Cycle_Entries, data->serverArray);
          nnset(obj, MUIA_Cycle_Active, selected);
          FreeStrArray(oldEntries);
          entries = NULL;
        }
      }
      if(entries != NULL)
      {
        int j;
        for(j = 0; j <= i; j++)
          free(entries[j]);
        free(entries);
        E(DBF_GUI, "could not allocate mail server chooser entries");
      }
    }
    else
      E(DBF_GUI, "could not allocate mail server chooser");
  }

  RETURN(0);
  return 0;
}

///
