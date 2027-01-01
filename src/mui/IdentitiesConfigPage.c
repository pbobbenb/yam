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
 MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.   See the
 GNU General Public License for more details.

 You should have received a copy of the GNU General Public License
 along with this program; if not, write to the Free Software
 Foundation, Inc., 59 Temple Place, Suite 330, Boston, MA  02111-1307  USA

 YAM Official Support Site : http://www.yam.ch
 YAM OpenSource project     : https://github.com/jens-maus/yam/

 Superclass:  MUIC_ConfigPage
 Description: "Identities" configuration page

***************************************************************************/

#include "IdentitiesConfigPage_cl.h"

#include <stdio.h>
#include <string.h>
#include <stdlib.h>

#include <proto/muimaster.h>
#include <mui/BetterString_mcc.h>
#include <mui/NBalance_mcc.h>
#include <mui/NList_mcc.h>
#include <mui/NListview_mcc.h>

#include "YAM.h"

#include "mui/AddressBookWindow.h"
#include "mui/AddressField.h"
#include "mui/ConfigPage.h"
#include "mui/ConfigPageList.h"
#include "mui/ConfigWindow.h"
#include "mui/FolderRequestPopup.h"
#include "mui/IdentityList.h"
#include "mui/MailServerChooser.h"
#include "mui/PGPKeyPopup.h"
#include "mui/SignatureChooser.h"
#include "mui/EmailServersConfigPage.h"

#include "Config.h"
#include "FolderList.h"
#include "MailServers.h"
#include "MUIObjects.h"
#include "Requesters.h"
#include "Signature.h"
#include "UserIdentity.h"
#include "tcp/imap.h"

#include "YAM_error.h"

#include "Debug.h"

/* CLASSDATA
struct Data
{
  Object *RG_IDENTITY_SETTINGS;
  Object *CY_INCOMING_TYPE;
  Object *CY_INCOMING_SERVER;
  Object *TX_INCOMING_SERVER;
  Object *BT_CHANGE_INCOMING;
  Object *BT_SETUP_INCOMING;
  int unlockedIncomingIdentityID;
  Object *LV_IDENTITY;
  Object *BT_IADD;
  Object *BT_IDEL;
  Object *CH_IDENTITY_ENABLED;
  Object *ST_IDENTITY_DESCRIPTION;
  Object *ST_IDENTITY_REALNAME;
  Object *ST_IDENTITY_EMAIL;
  Object *ST_IDENTITY_ORGANIZATION;
  Object *CY_IDENTITY_MAILSERVER;
  Object *CY_IDENTITY_SIGNATURE;
  Object *ST_IDENTITY_CC;
  Object *ST_IDENTITY_BCC;
  Object *ST_IDENTITY_REPLYTO;
  Object *ST_IDENTITY_EXTRAHEADER;
  Object *ST_IDENTITY_PHOTOURL;
  Object *CH_IDENTITY_SAVESENTMAIL;
  Object *GR_POP_SENT_FOLDERS;
  Object *GR_IMAP_SENT_FOLDERS;
  Object *PO_IDENTITY_POP_SENTFOLDER;
  Object *CH_IDENTITY_UPLOADSENTMAIL;
  Object *CH_IDENTITY_UPLOADDRAFTMAIL;
  Object *PO_IDENTITY_DRAFTFOLDER;
  Object *PO_IDENTITY_ALTSENTFOLDER;
  Object *CH_IDENTITY_QUOTEMAILS;
  Object *CY_IDENTITY_QUOTEPOS;
  Object *CY_IDENTITY_SIGPOS;
  Object *CH_IDENTITY_SIGREPLY;
  Object *CH_IDENTITY_SIGFORWARD;
  Object *CH_IDENTITY_ADDINFO;
  Object *CH_IDENTITY_REQUESTMDN;
  Object *CH_IDENTITY_USEPGP;
  Object *PO_IDENTITY_PGPID;
  Object *ST_IDENTITY_PGPURL;
  Object *CH_IDENTITY_PGPSIGN_UNENC;
  Object *CH_IDENTITY_PGPSIGN_ENC;
  Object *CH_IDENTITY_PGPENC_ALL;
  Object *CH_IDENTITY_PGPENC_SELF;
};
*/

static int FindAutomaticIMAPFolder(const struct MailServerNode *server, int iconType)
{
  struct FolderNode *node;
  char key[SIZE_PATHFILE], name[SIZE_NAME];
  int folderID = 0;
  unsigned int matches = 0;

  if(server == NULL)
  {
    W(DBF_GUI, "cannot select IMAP folder of type %ld automatically: no incoming server", (long)iconType);
    return 0;
  }

  BuildIMAPFolderNames(server, "", key, sizeof(key), name, sizeof(name));
  D(DBF_GUI, "looking for IMAP folder of type %ld for server %08lx, account key '%s'",
    (long)iconType, (unsigned long)server->id, key);
  LockFolderListShared(G->folders);
  ForEachFolderNode(G->folders, node)
  {
    const struct Folder *folder = node->folder;
    if(!isGroupFolder(folder) && folder->ID != 0 && (int)folder->imapIconType == iconType &&
       folder->imapMailbox[0] != '\0' && strcmp(folder->imapAccountKey, key) == 0)
    {
      matches++;
      folderID = folder->ID;
    }
  }
  if(matches != 1)
  {
    W(DBF_GUI, "cannot select IMAP folder of type %ld automatically: %lu matching folders for server %08lx, account key '%s'",
      (long)iconType, (unsigned long)matches, (unsigned long)server->id, key);
    // repeat the candidates at warning level, as debug output is often filtered
    ForEachFolderNode(G->folders, node)
    {
      const struct Folder *folder = node->folder;
      if(!isGroupFolder(folder) && folder->imapMailbox[0] != '\0')
      {
        W(DBF_GUI, "  candidate %08lx '%s': mailbox '%s', account key '%s', type %ld",
          (unsigned long)folder->ID, folder->Name, folder->imapMailbox,
          folder->imapAccountKey, (long)folder->imapIconType);
      }
    }
    folderID = 0;
  }
  UnlockFolderList(G->folders);
  return folderID;
}

/* Overloaded Methods */
/// OVERLOAD(OM_NEW)
OVERLOAD(OM_NEW)
{
  static const char *incomingTypes[3];
  static const char *rtitles[5];
  static const char *quotePosition[3];
  static const char *signaturePosition[3];
  Object *RG_IDENTITY_SETTINGS;
  Object *LV_IDENTITY;
  Object *BT_IADD;
  Object *BT_IDEL;
  Object *CH_IDENTITY_ENABLED;
  Object *ST_IDENTITY_DESCRIPTION;
  Object *ST_IDENTITY_REALNAME;
  Object *ST_IDENTITY_EMAIL;
  Object *ST_IDENTITY_ORGANIZATION;
  Object *CY_IDENTITY_MAILSERVER;
  Object *CY_IDENTITY_SIGNATURE;
  Object *ST_IDENTITY_CC;
  Object *ST_IDENTITY_BCC;
  Object *ST_IDENTITY_REPLYTO;
  Object *ST_IDENTITY_EXTRAHEADER;
  Object *ST_IDENTITY_PHOTOURL;
  Object *CH_IDENTITY_SAVESENTMAIL;
  Object *GR_POP_SENT_FOLDERS;
  Object *GR_IMAP_SENT_FOLDERS;
  Object *PO_IDENTITY_POP_SENTFOLDER;
  Object *CH_IDENTITY_UPLOADSENTMAIL;
  Object *CH_IDENTITY_UPLOADDRAFTMAIL;
  Object *PO_IDENTITY_DRAFTFOLDER;
  Object *PO_IDENTITY_ALTSENTFOLDER;
  Object *CH_IDENTITY_QUOTEMAILS;
  Object *CY_IDENTITY_QUOTEPOS;
  Object *CY_IDENTITY_SIGPOS;
  Object *CH_IDENTITY_SIGREPLY;
  Object *CH_IDENTITY_SIGFORWARD;
  Object *CH_IDENTITY_ADDINFO;
  Object *CH_IDENTITY_REQUESTMDN;
  Object *CH_IDENTITY_USEPGP;
  Object *PO_IDENTITY_PGPID;
  Object *ST_IDENTITY_PGPURL;
  Object *CH_IDENTITY_PGPSIGN_UNENC;
  Object *CH_IDENTITY_PGPSIGN_ENC;
  Object *CH_IDENTITY_PGPENC_ALL;
  Object *CH_IDENTITY_PGPENC_SELF;
  Object *CY_INCOMING_TYPE;
  Object *CY_INCOMING_SERVER;
  Object *TX_INCOMING_SERVER;
  Object *BT_CHANGE_INCOMING;
  Object *BT_SETUP_INCOMING;

  ENTER();

  incomingTypes[0] = tr(MSG_CO_IMAP);
  incomingTypes[1] = tr(MSG_CO_POP3_TAB);
  incomingTypes[2] = NULL;

  rtitles[0] = tr(MSG_CO_IDENTITY_REGISTER_SETTINGS);
  rtitles[1] = tr(MSG_CO_IDENTITY_REGISTER_COMPOSE);
  rtitles[2] = tr(MSG_CO_IDENTITY_REGISTER_PGPSEC);
  rtitles[3] = NULL;

  quotePosition[0] = tr(MSG_CO_IDENTITY_BELOWQUOTE);
  quotePosition[1] = tr(MSG_CO_IDENTITY_ABOVEQUOTE);
  quotePosition[2] = NULL;

  signaturePosition[0] = tr(MSG_CO_IDENTITY_BELOWQUOTE);
  signaturePosition[1] = tr(MSG_CO_IDENTITY_ABOVEQUOTE);
  signaturePosition[2] = NULL;

  if((obj = DoSuperNew(cl, obj,
    MUIA_HelpNode, "Configuration#Identities",
    MUIA_ConfigPage_Page, cp_Identities,
    MUIA_ConfigPage_UseScrollgroup, FALSE,
    MUIA_ConfigPage_AddSpacer, FALSE,
    MUIA_ConfigPage_Contents, HGroup,
    MUIA_CycleChain, TRUE,
      GroupSpacing(0),
      Child, VGroup,
        MUIA_HorizWeight, 30,

        Child, HBarT(tr(MSG_CO_IDENTITY_LIST)), End,

        Child, NListviewObject,
          MUIA_CycleChain, TRUE,
          MUIA_NListview_NList, LV_IDENTITY = IdentityListObject,
          End,
        End,

        Child, ColGroup(2),
          MUIA_Group_Spacing, 1,
          MUIA_Group_SameWidth, TRUE,
          Child, BT_IADD = MakeButton(MUIX_B "+" MUIX_N),
          Child, BT_IDEL = MakeButton(MUIX_B "-" MUIX_N),
        End,
      End,

      Child, NBalanceObject,
        MUIA_Balance_Quiet, TRUE,
      End,

      Child, RG_IDENTITY_SETTINGS = RegisterGroup(rtitles),
        MUIA_CycleChain, TRUE,
        MUIA_HorizWeight, 70,

        // General Settings
        Child, ScrollgroupObject,
          MUIA_Scrollgroup_FreeHoriz, FALSE,
          MUIA_Scrollgroup_AutoBars,  TRUE,
          MUIA_Scrollgroup_Contents,  VGroupV,

            Child, ColGroup(2), GroupFrameT(tr(MSG_CO_IDENTITY_SETTINGS)),

              Child, HSpace(1),
              Child, MakeCheckGroup(&CH_IDENTITY_ENABLED, tr(MSG_CO_IdentityActive)),

              Child, Label2(tr(MSG_CO_IDENTITY_DESCRIPTION)),
              Child, ST_IDENTITY_DESCRIPTION = MakeString(SIZE_DEFAULT, tr(MSG_CO_IDENTITY_DESCRIPTION)),

              Child, Label2(tr(MSG_CO_RealName)),
              Child, ST_IDENTITY_REALNAME = MakeString(SIZE_REALNAME, tr(MSG_CO_RealName)),

              Child, Label2(tr(MSG_CO_EmailAddress)),
              Child, MakeAddressField(&ST_IDENTITY_EMAIL, tr(MSG_CO_EmailAddress), MSG_HELP_CO_ST_IDENTITY_EMAIL, ABM_CONFIG, -1, AFF_NOFULLNAME|AFF_NOCACHE|AFF_NOVALID|AFF_RESOLVEINACTIVE),

              Child, Label2(tr(MSG_CO_Organization)),
              Child, ST_IDENTITY_ORGANIZATION = MakeString(SIZE_DEFAULT, tr(MSG_CO_Organization)),

              Child, Label2(tr(MSG_CO_ACCOUNT_TYPE)),
              Child, CY_INCOMING_TYPE = MakeCycle(incomingTypes, tr(MSG_CO_ACCOUNT_TYPE)),

              Child, TX_INCOMING_SERVER = Label2(tr(MSG_CO_SERVER_POP3)),
              Child, CY_INCOMING_SERVER = MailServerChooserObject,
                MUIA_MailServerChooser_MailServerList, &CE->pop3ServerList,
              End,

              Child, Label2(tr(MSG_CO_SERVER_SMTP)),
              Child, CY_IDENTITY_MAILSERVER = MailServerChooserObject,
                MUIA_MailServerChooser_MailServerList, &CE->smtpServerList,
                MUIA_ControlChar, ShortCut(tr(MSG_CO_IDENTITY_MAILSERVER)),
              End,

              Child, Label2(tr(MSG_CO_IDENTITY_SIGNATURE)),
              Child, CY_IDENTITY_SIGNATURE = SignatureChooserObject,
                MUIA_SignatureChooser_SignatureList, &CE->signatureList,
                MUIA_SignatureChooser_CreateEntry, TRUE,
                MUIA_ControlChar, ShortCut(tr(MSG_CO_IDENTITY_SIGNATURE)),
              End,

              Child, HSpace(1),
              Child, HBarT(tr(MSG_CO_IDENTITY_COMPOSE_OPTIONS)), End,

              Child, HSpace(1),
              Child, BT_SETUP_INCOMING = MakeButton(tr(MSG_CO_CONTINUE_SERVER_SETUP)),

              Child, HSpace(1),
              Child, HGroup,
                MUIA_Group_Spacing, 0,
                Child, HSpace(0),
                Child, BT_CHANGE_INCOMING = MakeButton(tr(MSG_CO_CHANGE_INCOMING)),
                Child, HSpace(0),
              End,

              Child, HVSpace,
              Child, HVSpace,

            End,
          End,
        End,

        // Compose Mail Settings
        Child, ScrollgroupObject,
          MUIA_Scrollgroup_FreeHoriz, FALSE,
          MUIA_Scrollgroup_AutoBars,  TRUE,
          MUIA_Scrollgroup_Contents,  VGroupV,

            Child, ColGroup(2), GroupFrameT(tr(MSG_CO_IDENTITY_COMPOSE)),

              Child, Label2(tr(MSG_CO_IDENTITY_CC)),
              Child, MakeAddressField(&ST_IDENTITY_CC, tr(MSG_CO_IDENTITY_CC), MSG_HELP_CO_ST_IDENTITY_CC, ABM_CONFIG, -1, AFF_ALLOW_MULTI),

              Child, Label2(tr(MSG_CO_IDENTITY_BCC)),
              Child, MakeAddressField(&ST_IDENTITY_BCC, tr(MSG_CO_IDENTITY_BCC), MSG_HELP_CO_ST_IDENTITY_BCC, ABM_CONFIG, -1, AFF_ALLOW_MULTI),

              Child, Label2(tr(MSG_CO_IDENTITY_REPLYTO)),
              Child, MakeAddressField(&ST_IDENTITY_REPLYTO, tr(MSG_CO_IDENTITY_REPLYTO), MSG_HELP_CO_ST_IDENTITY_REPLYTO, ABM_CONFIG, -1, AFF_ALLOW_MULTI),

              Child, Label2(tr(MSG_CO_ExtraHeaders)),
              Child, ST_IDENTITY_EXTRAHEADER = MakeString(SIZE_LARGE, tr(MSG_CO_ExtraHeaders)),

              Child, Label2(tr(MSG_CO_IDENTITY_PHOTOURL)),
              Child, ST_IDENTITY_PHOTOURL = MakeString(SIZE_URL, tr(MSG_CO_IDENTITY_PHOTOURL)),

              Child, HSpace(1),
              Child, HBarT(tr(MSG_CO_IDENTITY_COMPOSE_OPTIONS)), End,

              Child, HSpace(1),
              Child, VGroup,
                Child, VGroup,
                  NoFrame,
                  Child, GR_POP_SENT_FOLDERS = VGroup,
                    Child, HGroup,
                      Child, CH_IDENTITY_SAVESENTMAIL = MakeCheck(tr(MSG_CO_IDENTITY_SAVESENTMAIL)),
                      Child, LLabel1(tr(MSG_CO_IDENTITY_SAVESENTMAIL)),
                      Child, HSpace(0),
                    End,
                    Child, ColGroup(2),
                      Child, Label2(tr(MSG_CO_SMTP_SENTFOLDER)),
                      Child, PO_IDENTITY_POP_SENTFOLDER = FolderRequestPopupObject,
                        MUIA_FolderRequestPopup_ShowAccount, TRUE,
                      End,
                    End,
                  End,
                  Child, GR_IMAP_SENT_FOLDERS = VGroup,
                    MUIA_ShowMe, FALSE,
                    Child, HGroup,
                      Child, CH_IDENTITY_UPLOADDRAFTMAIL = MakeCheck(tr(
                          IMAP_DRAFT_UPLOADS_ENABLED ? MSG_CO_IDENTITY_UPLOADDRAFTMAIL :
                                                      MSG_CO_IDENTITY_UPLOADDRAFT_PAUSED)),
                      Child, LLabel1(tr(
                          IMAP_DRAFT_UPLOADS_ENABLED ? MSG_CO_IDENTITY_UPLOADDRAFTMAIL :
                                                      MSG_CO_IDENTITY_UPLOADDRAFT_PAUSED)),
                      Child, HSpace(0),
                    End,
                    Child, ColGroup(2),
                      // a PageGroup is as wide as its widest page, so the hidden
                      // second label keeps both folder popups aligned
                      Child, PageGroup,
                        MUIA_HorizWeight, 0,
                        Child, Label2(tr(MSG_MA_DRAFTS)),
                        Child, Label2(tr(MSG_CO_SMTP_SENTFOLDER)),
                      End,
                      Child, PO_IDENTITY_DRAFTFOLDER = FolderRequestPopupObject,
                        MUIA_FolderRequestPopup_ShowAccount, TRUE,
                      End,
                    End,
                    Child, HGroup,
                      Child, CH_IDENTITY_UPLOADSENTMAIL = MakeCheck(tr(MSG_CO_IDENTITY_UPLOADSENTMAIL)),
                      Child, LLabel1(tr(MSG_CO_IDENTITY_UPLOADSENTMAIL)),
                      Child, HSpace(0),
                    End,
                    Child, ColGroup(2),
                      Child, PageGroup,
                        MUIA_HorizWeight, 0,
                        Child, Label2(tr(MSG_CO_SMTP_SENTFOLDER)),
                        Child, Label2(tr(MSG_MA_DRAFTS)),
                      End,
                      Child, PO_IDENTITY_ALTSENTFOLDER = FolderRequestPopupObject,
                        MUIA_FolderRequestPopup_ShowAccount, TRUE,
                      End,
                    End,
                  End,
                End,

                Child, ColGroup(2),
                  Child, CH_IDENTITY_QUOTEMAILS = MakeCheck(tr(MSG_CO_IDENTITY_COMPOSE_QUOTE)),
                  Child, LLabel1(tr(MSG_CO_IDENTITY_COMPOSE_QUOTE)),

                  Child, HSpace(0),
                  Child, ColGroup(2),
                    Child, LLabel1(tr(MSG_CO_IDENTITY_COMPOSE_ANSWER)),
                    Child, CY_IDENTITY_QUOTEPOS = MakeCycle(quotePosition, tr(MSG_CO_IDENTITY_COMPOSE_ANSWER)),
                    Child, LLabel1(tr(MSG_CO_IDENTITY_COMPOSE_SIGNATURE)),
                    Child, CY_IDENTITY_SIGPOS = MakeCycle(signaturePosition, tr(MSG_CO_IDENTITY_COMPOSE_SIGNATURE)),
                  End,

                End,
              End,

              Child, HSpace(1),
              Child, HGroup,
                Child, CH_IDENTITY_SIGREPLY = MakeCheck(tr(MSG_CO_IDENTITY_USESIG_REPLY)),
                Child, LLabel1(tr(MSG_CO_IDENTITY_USESIG_REPLY)),
                Child, HSpace(0),
              End,

              Child, HSpace(1),
              Child, HGroup,
                Child, CH_IDENTITY_SIGFORWARD = MakeCheck(tr(MSG_CO_IDENTITY_USESIG_FORWARD)),
                Child, LLabel1(tr(MSG_CO_IDENTITY_USESIG_FORWARD)),
                Child, HSpace(0),
              End,

              Child, HSpace(1),
              Child, HGroup,
                Child, CH_IDENTITY_ADDINFO = MakeCheck(tr(MSG_CO_IDENTITY_ADDINFO)),
                Child, LLabel1(tr(MSG_CO_IDENTITY_ADDINFO)),
                Child, HSpace(0),
              End,

              Child, HSpace(1),
              Child, HGroup,
                Child, CH_IDENTITY_REQUESTMDN = MakeCheck(tr(MSG_CO_IDENTITY_REQUESTMDN)),
                Child, LLabel1(tr(MSG_CO_IDENTITY_REQUESTMDN)),
                Child, HSpace(0),
              End,

              Child, HVSpace,
              Child, HVSpace,

            End,
          End,
        End,

        // PGP security settings
        Child, ScrollgroupObject,
          MUIA_Scrollgroup_FreeHoriz, FALSE,
          MUIA_Scrollgroup_AutoBars,  TRUE,
          MUIA_Scrollgroup_Contents,  VGroupV,

            Child, ColGroup(2), GroupFrameT(tr(MSG_CO_IDENTITY_PGPSETTINGS)),

              Child, HSpace(1),
              Child, HGroup,
                Child, CH_IDENTITY_USEPGP = MakeCheck(tr(MSG_CO_IDENTITY_USEPGP)),
                Child, LLabel1(tr(MSG_CO_IDENTITY_USEPGP)),
                Child, HSpace(0),
              End,

              Child, Label2(tr(MSG_CO_IDENTITY_PGPKEY_ID)),
              Child, PO_IDENTITY_PGPID = PGPKeyPopupObject,
                MUIA_PGPKeyPopup_Secret, TRUE,
                MUIA_PGPKeyPopup_Label, tr(MSG_CO_IDENTITY_PGPKEY_ID),
              End,

              Child, Label2(tr(MSG_CO_IDENTITY_PGPKEY_URL)),
              Child, ST_IDENTITY_PGPURL = MakeString(SIZE_URL, tr(MSG_CO_IDENTITY_PGPKEY_URL)),

              Child, HSpace(1),
              Child, HBarT(tr(MSG_CO_IDENTITY_PGP_OPTIONS)), End,

              Child, HSpace(1),
              Child, HGroup,
                Child, CH_IDENTITY_PGPSIGN_UNENC = MakeCheck(tr(MSG_CO_IDENTITY_PGP_SIGN_UNENC)),
                Child, LLabel1(tr(MSG_CO_IDENTITY_PGP_SIGN_UNENC)),
                Child, HSpace(0),
              End,

              Child, HSpace(1),
              Child, HGroup,
                Child, CH_IDENTITY_PGPSIGN_ENC = MakeCheck(tr(MSG_CO_IDENTITY_PGP_SIGN_ENC)),
                Child, LLabel1(tr(MSG_CO_IDENTITY_PGP_SIGN_ENC)),
                Child, HSpace(0),
              End,

              Child, HSpace(1),
              Child, HGroup,
                Child, CH_IDENTITY_PGPENC_ALL = MakeCheck(tr(MSG_CO_IDENTITY_PGP_ENCRYPTALL)),
                Child, LLabel1(tr(MSG_CO_IDENTITY_PGP_ENCRYPTALL)),
                Child, HSpace(0),
              End,

              Child, HSpace(1),
              Child, HGroup,
                Child, CH_IDENTITY_PGPENC_SELF = MakeCheck(tr(MSG_CO_IDENTITY_PGP_ADDOWN)),
                Child, LLabel1(tr(MSG_CO_IDENTITY_PGP_ADDOWN)),
                Child, HSpace(0),
              End,

              Child, HVSpace,
              Child, HVSpace,

            End,
          End,
        End,
      End,

    End,
  TAG_MORE, inittags(msg))) != NULL)
  {
    GETDATA;

    data->RG_IDENTITY_SETTINGS =      RG_IDENTITY_SETTINGS;
    data->CY_INCOMING_TYPE =           CY_INCOMING_TYPE;
    data->CY_INCOMING_SERVER =         CY_INCOMING_SERVER;
    data->TX_INCOMING_SERVER =         TX_INCOMING_SERVER;
    data->BT_CHANGE_INCOMING =         BT_CHANGE_INCOMING;
    data->BT_SETUP_INCOMING =          BT_SETUP_INCOMING;
    data->unlockedIncomingIdentityID = 0;
    data->LV_IDENTITY =                LV_IDENTITY;
    data->BT_IADD =                    BT_IADD;
    data->BT_IDEL =                    BT_IDEL;
    data->CH_IDENTITY_ENABLED =        CH_IDENTITY_ENABLED;
    data->ST_IDENTITY_DESCRIPTION =    ST_IDENTITY_DESCRIPTION;
    data->ST_IDENTITY_REALNAME =       ST_IDENTITY_REALNAME;
    data->ST_IDENTITY_EMAIL =          ST_IDENTITY_EMAIL;
    data->ST_IDENTITY_ORGANIZATION =   ST_IDENTITY_ORGANIZATION;
    data->CY_IDENTITY_MAILSERVER =     CY_IDENTITY_MAILSERVER;
    data->CY_IDENTITY_SIGNATURE =      CY_IDENTITY_SIGNATURE;
    data->ST_IDENTITY_CC =             ST_IDENTITY_CC;
    data->ST_IDENTITY_BCC =            ST_IDENTITY_BCC;
    data->ST_IDENTITY_REPLYTO =        ST_IDENTITY_REPLYTO;
    data->ST_IDENTITY_EXTRAHEADER =    ST_IDENTITY_EXTRAHEADER;
    data->ST_IDENTITY_PHOTOURL =       ST_IDENTITY_PHOTOURL;
    data->CH_IDENTITY_SAVESENTMAIL =   CH_IDENTITY_SAVESENTMAIL;
    data->GR_POP_SENT_FOLDERS =        GR_POP_SENT_FOLDERS;
    data->GR_IMAP_SENT_FOLDERS =       GR_IMAP_SENT_FOLDERS;
    data->PO_IDENTITY_POP_SENTFOLDER = PO_IDENTITY_POP_SENTFOLDER;
    data->CH_IDENTITY_UPLOADSENTMAIL = CH_IDENTITY_UPLOADSENTMAIL;
    data->CH_IDENTITY_UPLOADDRAFTMAIL = CH_IDENTITY_UPLOADDRAFTMAIL;
    data->PO_IDENTITY_DRAFTFOLDER =    PO_IDENTITY_DRAFTFOLDER;
    data->PO_IDENTITY_ALTSENTFOLDER =  PO_IDENTITY_ALTSENTFOLDER;
    data->CH_IDENTITY_QUOTEMAILS =     CH_IDENTITY_QUOTEMAILS;
    data->CY_IDENTITY_QUOTEPOS =       CY_IDENTITY_QUOTEPOS;
    data->CY_IDENTITY_SIGPOS =         CY_IDENTITY_SIGPOS;
    data->CH_IDENTITY_SIGREPLY =       CH_IDENTITY_SIGREPLY;
    data->CH_IDENTITY_SIGFORWARD =     CH_IDENTITY_SIGFORWARD;
    data->CH_IDENTITY_ADDINFO =        CH_IDENTITY_ADDINFO;
    data->CH_IDENTITY_REQUESTMDN =     CH_IDENTITY_REQUESTMDN;
    data->CH_IDENTITY_USEPGP =         CH_IDENTITY_USEPGP;
    data->PO_IDENTITY_PGPID =          PO_IDENTITY_PGPID;
    data->ST_IDENTITY_PGPURL =         ST_IDENTITY_PGPURL;
    data->CH_IDENTITY_PGPSIGN_UNENC =  CH_IDENTITY_PGPSIGN_UNENC;
    data->CH_IDENTITY_PGPSIGN_ENC =    CH_IDENTITY_PGPSIGN_ENC;
    data->CH_IDENTITY_PGPENC_ALL =     CH_IDENTITY_PGPENC_ALL;
    data->CH_IDENTITY_PGPENC_SELF =    CH_IDENTITY_PGPENC_SELF;

    // set help text to objects
    SetHelp(CH_IDENTITY_ENABLED,           MSG_HELP_CO_CH_IDENTITY_ENABLED);
    SetHelp(ST_IDENTITY_DESCRIPTION,       MSG_HELP_CO_ST_IDENTITY_DESCRIPTION);
    SetHelp(ST_IDENTITY_REALNAME,          MSG_HELP_CO_ST_IDENTITY_REALNAME);
    SetHelp(ST_IDENTITY_EMAIL,             MSG_HELP_CO_ST_IDENTITY_EMAIL);
    SetHelp(ST_IDENTITY_ORGANIZATION,      MSG_HELP_CO_ST_IDENTITY_ORGANIZATION);
    SetHelp(CY_IDENTITY_MAILSERVER,        MSG_HELP_CO_CY_IDENTITY_MAILSERVER);
    SetHelp(CY_IDENTITY_SIGNATURE,         MSG_HELP_CO_CY_IDENTITY_SIGNATURE);
    SetHelp(ST_IDENTITY_CC,                MSG_HELP_CO_ST_IDENTITY_CC);
    SetHelp(ST_IDENTITY_BCC,               MSG_HELP_CO_ST_IDENTITY_BCC);
    SetHelp(ST_IDENTITY_REPLYTO,           MSG_HELP_CO_ST_IDENTITY_REPLYTO);
    SetHelp(ST_IDENTITY_EXTRAHEADER,       MSG_HELP_CO_ST_IDENTITY_EXTRAHEADER);
    SetHelp(ST_IDENTITY_PHOTOURL,          MSG_HELP_CO_ST_IDENTITY_PHOTOURL);
    SetHelp(CH_IDENTITY_SAVESENTMAIL,      MSG_HELP_CO_CH_IDENTITY_SAVESENTMAIL);
    SetHelp(PO_IDENTITY_POP_SENTFOLDER,    MSG_HELP_CO_PO_SMTP_SENTFOLDER);
    SetHelp(CH_IDENTITY_UPLOADSENTMAIL,    MSG_HELP_CO_CH_IDENTITY_UPLOADSENTMAIL);
    SetHelp(CH_IDENTITY_UPLOADDRAFTMAIL,   MSG_HELP_CO_CH_IDENTITY_UPLOADDRAFTMAIL);
    SetHelp(PO_IDENTITY_ALTSENTFOLDER,     MSG_HELP_CO_TX_IDENTITY_ALTSENTFOLDER);
    SetHelp(CH_IDENTITY_QUOTEMAILS,        MSG_HELP_CO_CH_IDENTITY_QUOTEMAILS);
    SetHelp(CY_IDENTITY_QUOTEPOS,          MSG_HELP_CO_CH_IDENTITY_QUOTEPOS);
    SetHelp(CY_IDENTITY_SIGPOS,            MSG_HELP_CO_CH_IDENTITY_SIGPOS);
    SetHelp(CH_IDENTITY_SIGREPLY,          MSG_HELP_CO_CH_IDENTITY_SIGREPLY);
    SetHelp(CH_IDENTITY_SIGFORWARD,        MSG_HELP_CO_CH_IDENTITY_SIGFORWARD);
    SetHelp(CH_IDENTITY_ADDINFO,           MSG_HELP_CO_CH_IDENTITY_ADDINFO);
    SetHelp(CH_IDENTITY_REQUESTMDN,        MSG_HELP_CO_CH_IDENTITY_REQUESTMDN);
    SetHelp(CH_IDENTITY_USEPGP,            MSG_HELP_CO_CH_IDENTITY_USEPGP);
    SetHelp(PO_IDENTITY_PGPID,             MSG_HELP_CO_ST_IDENTITY_PGPID);
    SetHelp(ST_IDENTITY_PGPURL,            MSG_HELP_CO_ST_IDENTITY_PGPURL);
    SetHelp(CH_IDENTITY_PGPSIGN_UNENC,     MSG_HELP_CO_CH_IDENTITY_PGPSIGN_UNENC);
    SetHelp(CH_IDENTITY_PGPSIGN_ENC,       MSG_HELP_CO_CH_IDENTITY_PGPSIGN_ENC);
    SetHelp(CH_IDENTITY_PGPENC_ALL,        MSG_HELP_CO_CH_IDENTITY_PGPENC_ALL);
    SetHelp(CH_IDENTITY_PGPENC_SELF,       MSG_HELP_CO_CH_IDENTITY_PGPENC_SELF);

    // connect a notify if the user selects a different identity in the list
    DoMethod(LV_IDENTITY, MUIM_Notify, MUIA_NList_Active, MUIV_EveryTime, obj, 1, METHOD(IdentityToGUI));

    // connect notifies to update the UserIdentityNode according to the latest
    // settings in this config page
    DoMethod(CH_IDENTITY_ENABLED,           MUIM_Notify, MUIA_Selected,                             MUIV_EveryTime, obj, 1, METHOD(GUIToIdentity));
    DoMethod(ST_IDENTITY_DESCRIPTION,       MUIM_Notify, MUIA_String_Contents,                      MUIV_EveryTime, obj, 1, METHOD(GUIToIdentity));
    DoMethod(ST_IDENTITY_REALNAME,          MUIM_Notify, MUIA_String_Contents,                      MUIV_EveryTime, obj, 1, METHOD(GUIToIdentity));
    DoMethod(ST_IDENTITY_EMAIL,             MUIM_Notify, MUIA_String_Contents,                      MUIV_EveryTime, obj, 1, METHOD(GUIToIdentity));
    DoMethod(ST_IDENTITY_ORGANIZATION,      MUIM_Notify, MUIA_String_Contents,                      MUIV_EveryTime, obj, 1, METHOD(GUIToIdentity));
    DoMethod(CY_INCOMING_TYPE,             MUIM_Notify, MUIA_Cycle_Active, MUIV_EveryTime, obj, 1, METHOD(IncomingTypeChanged));
    DoMethod(CY_INCOMING_SERVER,           MUIM_Notify, MUIA_Cycle_Active, MUIV_EveryTime, obj, 1, METHOD(IncomingServerChanged));
    DoMethod(BT_CHANGE_INCOMING,           MUIM_Notify, MUIA_Pressed, FALSE, obj, 1, METHOD(UnlockIncoming));
    DoMethod(CY_IDENTITY_MAILSERVER,       MUIM_Notify, MUIA_Cycle_Active, MUIV_EveryTime, obj, 1, METHOD(SMTPServerChanged));
    DoMethod(CY_IDENTITY_SIGNATURE,         MUIM_Notify, MUIA_Cycle_Active,                         MUIV_EveryTime, obj, 1, METHOD(SignatureChanged));
    DoMethod(ST_IDENTITY_CC,                MUIM_Notify, MUIA_String_Contents,                      MUIV_EveryTime, obj, 1, METHOD(GUIToIdentity));
    DoMethod(ST_IDENTITY_BCC,               MUIM_Notify, MUIA_String_Contents,                      MUIV_EveryTime, obj, 1, METHOD(GUIToIdentity));
    DoMethod(ST_IDENTITY_REPLYTO,           MUIM_Notify, MUIA_String_Contents,                      MUIV_EveryTime, obj, 1, METHOD(GUIToIdentity));
    DoMethod(ST_IDENTITY_EXTRAHEADER,       MUIM_Notify, MUIA_String_Contents,                      MUIV_EveryTime, obj, 1, METHOD(GUIToIdentity));
    DoMethod(ST_IDENTITY_PHOTOURL,          MUIM_Notify, MUIA_String_Contents,                      MUIV_EveryTime, obj, 1, METHOD(GUIToIdentity));
    DoMethod(CH_IDENTITY_SAVESENTMAIL,      MUIM_Notify, MUIA_Selected,                             MUIV_EveryTime, obj, 1, METHOD(GUIToIdentity));
    DoMethod(CH_IDENTITY_UPLOADSENTMAIL,    MUIM_Notify, MUIA_Selected,                             MUIV_EveryTime, obj, 1, METHOD(GUIToIdentity));
    DoMethod(CH_IDENTITY_UPLOADDRAFTMAIL,   MUIM_Notify, MUIA_Selected,                             MUIV_EveryTime, obj, 1, METHOD(GUIToIdentity));
    DoMethod(PO_IDENTITY_DRAFTFOLDER,       MUIM_Notify, MUIA_FolderRequestPopup_FolderChanged,     MUIV_EveryTime, obj, 1, METHOD(DraftFolderChanged));
    DoMethod(PO_IDENTITY_POP_SENTFOLDER,    MUIM_Notify, MUIA_FolderRequestPopup_FolderChanged,     MUIV_EveryTime, obj, 1, METHOD(POP3SentFolderChanged));
    DoMethod(PO_IDENTITY_ALTSENTFOLDER,     MUIM_Notify, MUIA_FolderRequestPopup_FolderChanged,     MUIV_EveryTime, obj, 1, METHOD(GUIToIdentity));
    DoMethod(CH_IDENTITY_QUOTEMAILS,        MUIM_Notify, MUIA_Selected,                             MUIV_EveryTime, obj, 1, METHOD(GUIToIdentity));
    DoMethod(CY_IDENTITY_QUOTEPOS,          MUIM_Notify, MUIA_Cycle_Active,                         MUIV_EveryTime, obj, 1, METHOD(GUIToIdentity));
    DoMethod(CY_IDENTITY_SIGPOS,            MUIM_Notify, MUIA_Cycle_Active,                         MUIV_EveryTime, obj, 1, METHOD(GUIToIdentity));
    DoMethod(CH_IDENTITY_SIGREPLY,          MUIM_Notify, MUIA_Selected,                             MUIV_EveryTime, obj, 1, METHOD(GUIToIdentity));
    DoMethod(CH_IDENTITY_SIGFORWARD,        MUIM_Notify, MUIA_Selected,                             MUIV_EveryTime, obj, 1, METHOD(GUIToIdentity));
    DoMethod(CH_IDENTITY_ADDINFO,           MUIM_Notify, MUIA_Selected,                             MUIV_EveryTime, obj, 1, METHOD(GUIToIdentity));
    DoMethod(CH_IDENTITY_REQUESTMDN,        MUIM_Notify, MUIA_Selected,                             MUIV_EveryTime, obj, 1, METHOD(GUIToIdentity));
    DoMethod(CH_IDENTITY_USEPGP,            MUIM_Notify, MUIA_Selected,                             MUIV_EveryTime, obj, 1, METHOD(GUIToIdentity));
    DoMethod(PO_IDENTITY_PGPID,             MUIM_Notify, MUIA_PGPKeyPopup_PGPKeyChanged,            MUIV_EveryTime, obj, 1, METHOD(GUIToIdentity));
    DoMethod(ST_IDENTITY_PGPURL,            MUIM_Notify, MUIA_String_Contents,                      MUIV_EveryTime, obj, 1, METHOD(GUIToIdentity));
    DoMethod(CH_IDENTITY_PGPSIGN_UNENC,     MUIM_Notify, MUIA_Selected,                             MUIV_EveryTime, obj, 1, METHOD(GUIToIdentity));
    DoMethod(CH_IDENTITY_PGPSIGN_ENC,       MUIM_Notify, MUIA_Selected,                             MUIV_EveryTime, obj, 1, METHOD(GUIToIdentity));
    DoMethod(CH_IDENTITY_PGPENC_ALL,        MUIM_Notify, MUIA_Selected,                             MUIV_EveryTime, obj, 1, METHOD(GUIToIdentity));
    DoMethod(CH_IDENTITY_PGPENC_SELF,       MUIM_Notify, MUIA_Selected,                             MUIV_EveryTime, obj, 1, METHOD(GUIToIdentity));

    DoMethod(BT_IADD,         MUIM_Notify, MUIA_Pressed, FALSE, obj, 1, METHOD(AddIdentityEntry));
    DoMethod(BT_IDEL,         MUIM_Notify, MUIA_Pressed, FALSE, obj, 1, METHOD(DeleteIdentityEntry));
    DoMethod(BT_SETUP_INCOMING, MUIM_Notify, MUIA_Pressed, FALSE, obj, 1, METHOD(ContinueIncomingSetup));
  }

  RETURN((IPTR)obj);
  return (IPTR)obj;
}

///
/// OVERLOAD(MUIM_ConfigPage_ConfigToGUI)
OVERLOAD(MUIM_ConfigPage_ConfigToGUI)
{
  GETDATA;
  int numIdentities = 0;
  struct UserIdentityNode *uin;

  ENTER();

  data->unlockedIncomingIdentityID = 0;

  // clear the lists first
  set(data->LV_IDENTITY, MUIA_NList_Quiet, TRUE);
  DoMethod(data->LV_IDENTITY, MUIM_NList_Clear);

  // we iterate through our user identity list and make sure to populate
  // out NList object correctly.
  IterateList(&CE->userIdentityList, struct UserIdentityNode *, uin)
  {
    // if the description is empty we use the mail address instead
    if(uin->description[0] == '\0')
      strlcpy(uin->description, uin->address, sizeof(uin->description));

    DoMethod(data->LV_IDENTITY, MUIM_NList_InsertSingle, uin, MUIV_NList_Insert_Bottom);
    numIdentities++;
  }

  // make sure the first entry is selected per default
  xset(data->LV_IDENTITY,
    MUIA_NList_Quiet, FALSE,
    MUIA_NList_Active, MUIV_NList_Active_Top);
  DoMethod(obj, METHOD(IdentityToGUI));

  // set the enabled stated of the del button according to the number of available identities
  set(data->BT_IDEL, MUIA_Disabled, numIdentities < 2);

  RETURN(0);
  return 0;
}

///
/// OVERLOAD(MUIM_ConfigPage_GUIToConfig)
OVERLOAD(MUIM_ConfigPage_GUIToConfig)
{
  GETDATA;

  ENTER();

  // bring NList elements and Exec list elements into sync
  SortNListToExecList(data->LV_IDENTITY, &CE->userIdentityList);

  RETURN(0);
  return 0;
}

///
/// OVERLOAD(MUIM_ConfigPage_ConfigUpdate)
OVERLOAD(MUIM_ConfigPage_ConfigUpdate)
{
  GETDATA;
  enum ConfigPage sourcePage = ((struct MUIP_ConfigPage_ConfigUpdate *)msg)->sourcePage;

  ENTER();

  switch(sourcePage)
  {
    case cp_Identities:
    {
      DoMethod(data->CY_IDENTITY_MAILSERVER, MUIM_MailServerChooser_UpdateMailServers);
      DoMethod(obj, METHOD(IdentityToGUI));
    }
    break;

    case cp_Signature:
    {
      DoMethod(data->CY_IDENTITY_SIGNATURE, MUIM_SignatureChooser_UpdateSignatures);
    }
    break;

    default:
    {
      // ignore all other pages for the moment
    }
    break;
  }

  RETURN(0);
  return 0;
}

static int GetDisplayedIncomingType(const struct UserIdentityNode *identity)
{
  if(identity->incomingType == MST_UNKNOWN &&
     identity->incomingServerID == 0 &&
     identity->address[0] == '\0')
    return MST_IMAP;

  return identity->incomingType;
}

static struct MailServerNode *FindIncomingServer(const struct MinList *servers, int id)
{
  struct MailServerNode *server;

  if(id != 0)
  {
    IterateList(servers, struct MailServerNode *, server)
    {
      if(server->id == id)
        return server;
    }
    W(DBF_GUI, "incoming mail server with id %08lx not found", (unsigned long)id);
  }
  return NULL;
}

static BOOL IncomingAssignmentLocked(const struct UserIdentityNode *identity,
                                     const struct Config *config, int unlockedIdentityID)
{
  struct UserIdentityNode *saved;

  if(identity == NULL || identity->id == 0 || identity->incomingServerID == 0 ||
     identity->id == unlockedIdentityID)
    return FALSE;

  saved = FindUserIdentityByID(&config->userIdentityList, identity->id);
  return saved != NULL && saved->incomingServerID != 0;
}

///
static void SetIMAPFolderPreview(Object *popup, const struct MailServerNode *server, const char *mailbox)
{
  if(server != NULL && mailbox != NULL)
  {
    char label[SIZE_PATHFILE];
    snprintf(label, sizeof(label), "%s / %s",
             IsStrEmpty(server->description) ? server->hostname : server->description, mailbox);
    set(popup, MUIA_FolderRequestPopup_PreviewName, label);
  }
}

///
/// DECLARE(IdentityToGUI)
// fills form with data from selected list entry
DECLARE(IdentityToGUI)
{
  GETDATA;
  struct UserIdentityNode *uin = NULL;
  BOOL incomingLocked;

  ENTER();

  // get the currently selected user identity
  DoMethod(data->LV_IDENTITY, MUIM_NList_GetEntry, MUIV_NList_GetEntry_Active, &uin);

  // make sure to disable GUI elements
  if(uin == NULL || xget(data->LV_IDENTITY, MUIA_NList_Entries) < 2)
    set(data->BT_IDEL, MUIA_Disabled, TRUE);
  else
    set(data->BT_IDEL, MUIA_Disabled, FALSE);

  if(uin != NULL)
  {
    int incomingType = GetDisplayedIncomingType(uin);
    struct MinList *incomingList = incomingType == MST_IMAP ? &CE->imapServerList : &CE->pop3ServerList;
    struct MailServerNode *incoming = FindIncomingServer(incomingList, uin->incomingServerID);
    const char *draftPreview = NULL, *sentPreview = NULL;

    if(incomingType == MST_IMAP && incoming != NULL)
    {
      if(muiRenderInfo(obj) != NULL)
      {
        draftPreview = (const char *)DoMethod(_win(obj), MUIM_ConfigWindow_GetIMAPPreviewMailbox, uin, IMAP_MAILBOX_DRAFTS);
        sentPreview = (const char *)DoMethod(_win(obj), MUIM_ConfigWindow_GetIMAPPreviewMailbox, uin, IMAP_MAILBOX_SENT);
      }
      // Recover choices left empty by an earlier setup once folders exist.
      if(uin->uploadDraftMail && uin->draftFolderID == 0 && draftPreview == NULL)
        uin->draftFolderID = FindAutomaticIMAPFolder(incoming, FT_DRAFTS);
      if(uin->uploadSentMail && uin->sentFolderID == 0 && sentPreview == NULL)
        uin->sentFolderID = FindAutomaticIMAPFolder(incoming, FT_SENT);
    }

    // all notifies here are nnset() notifies so that we don't trigger any additional
    // notify or otherwise we would run into problems.

    nnset(data->CH_IDENTITY_ENABLED,       MUIA_Selected,                    uin->active);
    nnset(data->ST_IDENTITY_DESCRIPTION,   MUIA_String_Contents,             uin->description);
    nnset(data->ST_IDENTITY_REALNAME,      MUIA_String_Contents,             uin->realname);
    nnset(data->ST_IDENTITY_EMAIL,         MUIA_String_Contents,             uin->address);
    nnset(data->ST_IDENTITY_ORGANIZATION,  MUIA_String_Contents,             uin->organization);
    nnset(data->CY_INCOMING_TYPE,          MUIA_Cycle_Active,                incomingType == MST_IMAP ? 0 : 1);
    set(data->TX_INCOMING_SERVER, MUIA_Text_Contents, tr(incomingType == MST_IMAP ? MSG_CO_SERVER_IMAP : MSG_CO_SERVER_POP3));
    set(data->CY_INCOMING_SERVER, MUIA_MailServerChooser_MailServerList, incomingList);
    nnset(data->CY_INCOMING_SERVER, MUIA_MailServerChooser_MailServer, incoming);
    nnset(data->ST_IDENTITY_CC,            MUIA_String_Contents,             uin->mailCC);
    nnset(data->ST_IDENTITY_BCC,           MUIA_String_Contents,             uin->mailBCC);
    nnset(data->ST_IDENTITY_REPLYTO,       MUIA_String_Contents,             uin->mailReplyTo);
    nnset(data->ST_IDENTITY_EXTRAHEADER,   MUIA_String_Contents,             uin->extraHeaders);
    nnset(data->ST_IDENTITY_PHOTOURL,      MUIA_String_Contents,             uin->photoURL);
    nnset(data->CH_IDENTITY_SAVESENTMAIL,  MUIA_Selected,                    uin->saveSentMail);
    nnset(data->CH_IDENTITY_UPLOADSENTMAIL,MUIA_Selected,                    uin->uploadSentMail);
    nnset(data->CH_IDENTITY_UPLOADDRAFTMAIL,MUIA_Selected,                   uin->uploadDraftMail);
    nnset(data->PO_IDENTITY_DRAFTFOLDER,   MUIA_FolderRequestPopup_FolderID, uin->draftFolderID);
    nnset(data->PO_IDENTITY_ALTSENTFOLDER, MUIA_FolderRequestPopup_FolderID, uin->sentFolderID);
    SetIMAPFolderPreview(data->PO_IDENTITY_DRAFTFOLDER, incoming, draftPreview);
    SetIMAPFolderPreview(data->PO_IDENTITY_ALTSENTFOLDER, incoming, sentPreview);
    if(incomingType == MST_IMAP && incoming != NULL)
    {
      if(uin->uploadDraftMail && draftPreview == NULL && !IsIMAPAccountFolder(incoming, uin->draftFolderID))
        set(data->PO_IDENTITY_DRAFTFOLDER, MUIA_FolderRequestPopup_PreviewName, tr(MSG_CO_IMAP_FOLDER_NOT_SELECTED));
      if(uin->uploadSentMail && sentPreview == NULL && !IsIMAPAccountFolder(incoming, uin->sentFolderID))
        set(data->PO_IDENTITY_ALTSENTFOLDER, MUIA_FolderRequestPopup_PreviewName, tr(MSG_CO_IMAP_FOLDER_NOT_SELECTED));
    }
    {
      int popSentFolderID = uin->sentFolderID;

      if(popSentFolderID == 0 && uin->smtpServer != NULL)
        popSentFolderID = uin->smtpServer->mailStoreFolderID;
      if(popSentFolderID == 0)
      {
        struct Folder *sentFolder = FO_GetFolderByType(FT_SENT, NULL);
        if(sentFolder != NULL)
          popSentFolderID = sentFolder->ID;
      }

      nnset(data->PO_IDENTITY_POP_SENTFOLDER, MUIA_FolderRequestPopup_FolderID, popSentFolderID);
    }
    set(data->GR_POP_SENT_FOLDERS, MUIA_ShowMe, incomingType != MST_IMAP);
    set(data->GR_IMAP_SENT_FOLDERS, MUIA_ShowMe, incomingType == MST_IMAP);
    nnset(data->CH_IDENTITY_QUOTEMAILS,    MUIA_Selected,                    uin->quoteMails);
    nnset(data->CY_IDENTITY_QUOTEPOS,      MUIA_Cycle_Active,                uin->quotePosition);
    nnset(data->CY_IDENTITY_SIGPOS,        MUIA_Cycle_Active,                uin->signaturePosition);
    nnset(data->CH_IDENTITY_SIGREPLY,      MUIA_Selected,                    uin->sigReply);
    nnset(data->CH_IDENTITY_SIGFORWARD,    MUIA_Selected,                    uin->sigForwarding);
    nnset(data->CH_IDENTITY_ADDINFO,       MUIA_Selected,                    uin->addPersonalInfo);
    nnset(data->CH_IDENTITY_REQUESTMDN,    MUIA_Selected,                    uin->requestMDN);
    nnset(data->CH_IDENTITY_USEPGP,        MUIA_Selected,                    uin->usePGP);
    nnset(data->PO_IDENTITY_PGPID,         MUIA_PGPKeyPopup_PGPKey,          uin->pgpKeyID);
    nnset(data->ST_IDENTITY_PGPURL,        MUIA_String_Contents,             uin->pgpKeyURL);
    nnset(data->CH_IDENTITY_PGPSIGN_UNENC, MUIA_Selected,                    uin->pgpSignUnencrypted);
    nnset(data->CH_IDENTITY_PGPSIGN_ENC,   MUIA_Selected,                    uin->pgpSignEncrypted);
    nnset(data->CH_IDENTITY_PGPENC_ALL,    MUIA_Selected,                    uin->pgpEncryptAll);
    nnset(data->CH_IDENTITY_PGPENC_SELF,   MUIA_Selected,                    uin->pgpSelfEncrypt);

    // show the selected SMTP server, or the unassigned entry
    nnset(data->CY_IDENTITY_MAILSERVER, MUIA_MailServerChooser_MailServer, uin->smtpServer);

    // we have to set the correct signature in the GUI so we browse through
    // the signature list and match the ids
    if(uin->signature != NULL)
    {
      struct SignatureNode *sn;

      // we match the ids because the pointers may be different
      if((sn = FindSignatureByID(&CE->signatureList, uin->signature->id)) != NULL)
        nnset(data->CY_IDENTITY_SIGNATURE, MUIA_SignatureChooser_Signature, sn);
    }
    else
      nnset(data->CY_IDENTITY_SIGNATURE, MUIA_SignatureChooser_Signature, NULL);
  }

  incomingLocked = IncomingAssignmentLocked(uin, C, data->unlockedIncomingIdentityID);
  set(data->CY_IDENTITY_QUOTEPOS, MUIA_Disabled, uin == NULL || uin->quoteMails == FALSE);
  set(data->CY_INCOMING_TYPE, MUIA_Disabled, uin == NULL || incomingLocked);
  set(data->CY_INCOMING_SERVER, MUIA_Disabled, uin == NULL || incomingLocked);
  set(data->BT_CHANGE_INCOMING, MUIA_Disabled, !incomingLocked);
  set(data->CY_IDENTITY_MAILSERVER, MUIA_Disabled, uin == NULL);
  set(data->CY_IDENTITY_SIGPOS, MUIA_Disabled, uin == NULL || uin->quotePosition == QPOS_BELOW || uin->quoteMails == FALSE);

  DoMethod(obj, MUIM_MultiSet, MUIA_Disabled, uin == NULL || uin->usePGP == FALSE,
    data->PO_IDENTITY_PGPID,
    data->ST_IDENTITY_PGPURL,
    data->CH_IDENTITY_PGPSIGN_UNENC,
    data->CH_IDENTITY_PGPSIGN_ENC,
    data->CH_IDENTITY_PGPENC_ALL,
    data->CH_IDENTITY_PGPENC_SELF,
    NULL);

  DoMethod(obj, MUIM_MultiSet, MUIA_Disabled, uin == NULL,
    data->CH_IDENTITY_UPLOADSENTMAIL,
    data->PO_IDENTITY_ALTSENTFOLDER,
    NULL);
  set(data->CH_IDENTITY_UPLOADDRAFTMAIL, MUIA_Disabled,
      uin == NULL || GetDisplayedIncomingType(uin) != MST_IMAP || IMAP_DRAFT_UPLOADS_ENABLED == FALSE);
  set(data->PO_IDENTITY_DRAFTFOLDER, MUIA_Disabled,
      uin == NULL || GetDisplayedIncomingType(uin) != MST_IMAP);
  set(data->PO_IDENTITY_POP_SENTFOLDER, MUIA_Disabled, uin == NULL || uin->saveSentMail == FALSE);
  set(data->BT_SETUP_INCOMING, MUIA_Disabled, uin == NULL || uin->incomingServerID != 0);

  RETURN(0);
  return 0;
}

///
/// DECLARE(UnlockIncoming)
DECLARE(UnlockIncoming)
{
  GETDATA;
  struct UserIdentityNode *uin = NULL;

  DoMethod(data->LV_IDENTITY, MUIM_NList_GetEntry, MUIV_NList_GetEntry_Active, &uin);
  if(IncomingAssignmentLocked(uin, C, data->unlockedIncomingIdentityID) &&
     MUI_Request(_app(obj), _win(obj), MUIF_NONE, tr(MSG_MA_ConfirmReq),
                 tr(MSG_YesNoReq2), tr(MSG_CO_CHANGE_INCOMING_WARNING)) != 0)
  {
    data->unlockedIncomingIdentityID = uin->id;
    DoMethod(obj, METHOD(IdentityToGUI));
  }
  return 0;
}

static void EnsureIncomingServerID(struct MailServerNode *server, const struct MinList *servers)
{
  if(server != NULL && server->id == 0)
  {
    int id;

    do
      id = rand();
    while(id == 0 || !IsUniqueMailServerID(servers, id));
    server->id = id;
  }
}

///
/// DECLARE(IncomingTypeChanged)
DECLARE(IncomingTypeChanged)
{
  GETDATA;
  struct UserIdentityNode *uin = NULL;
  int type = GetMUICycle(data->CY_INCOMING_TYPE) == 0 ? MST_IMAP : MST_POP3;

  DoMethod(data->LV_IDENTITY, MUIM_NList_GetEntry, MUIV_NList_GetEntry_Active, &uin);
  if(uin != NULL)
  {
    if(uin->incomingType != type)
    {
      uin->incomingType = type;
      uin->incomingServerID = 0;
      set(obj, MUIA_ConfigPage_ConfigUpdate, cp_Servers);
    }
    DoMethod(obj, METHOD(IdentityToGUI));
  }
  return 0;
}

///
/// DECLARE(IncomingServerChanged)
DECLARE(IncomingServerChanged)
{
  GETDATA;
  Object *serverPage = NULL;
  struct UserIdentityNode *uin = NULL;
  struct MailServerNode *server = NULL;
  int type = GetMUICycle(data->CY_INCOMING_TYPE) == 0 ? MST_IMAP : MST_POP3;
  struct MinList *servers = type == MST_IMAP ? &CE->imapServerList : &CE->pop3ServerList;
  ULONG selected = xget(data->CY_INCOMING_SERVER, MUIA_Cycle_Active);

  DoMethod(data->LV_IDENTITY, MUIM_NList_GetEntry, MUIV_NList_GetEntry_Active, &uin);
  if(uin == NULL)
    return 0;

  if(selected == xget(data->CY_INCOMING_SERVER, MUIA_MailServerChooser_CreateIndex))
  {
    DoMethod(_win(obj), MUIM_ConfigWindow_ChangePage, cp_Servers);
    serverPage = (Object *)xget(_win(obj), MUIA_ConfigWindow_ServerPage);
    DoMethod(serverPage, MUIM_EmailServersConfigPage_CreateServer, type, &server);
    if(server == NULL)
    {
      DoMethod(obj, METHOD(IdentityToGUI));
      return 0;
    }
  }
  else if(selected > 0)
    server = GetMailServer(servers, selected - 1);

  EnsureIncomingServerID(server, servers);
  uin->incomingType = type;
  uin->incomingServerID = server != NULL ? server->id : 0;
  if(serverPage != NULL)
    DoMethod(serverPage, MUIM_EmailServersConfigPage_BeginIdentitySetup, uin);
  set(obj, MUIA_ConfigPage_ConfigUpdate, cp_Servers);
  DoMethod(obj, METHOD(IdentityToGUI));
  return 0;
}

///
/// DECLARE(SMTPServerChanged)
DECLARE(SMTPServerChanged)
{
  GETDATA;
  struct UserIdentityNode *uin = NULL;
  struct MailServerNode *server = NULL;
  ULONG selected = xget(data->CY_IDENTITY_MAILSERVER, MUIA_Cycle_Active);

  DoMethod(data->LV_IDENTITY, MUIM_NList_GetEntry, MUIV_NList_GetEntry_Active, &uin);
  if(uin == NULL)
    return 0;

  if(selected == xget(data->CY_IDENTITY_MAILSERVER, MUIA_MailServerChooser_CreateIndex))
  {
    Object *serverPage;

    DoMethod(_win(obj), MUIM_ConfigWindow_ChangePage, cp_Servers);
    serverPage = (Object *)xget(_win(obj), MUIA_ConfigWindow_ServerPage);
    DoMethod(serverPage, MUIM_EmailServersConfigPage_CreateServer, MST_SMTP, &server);
    if(server == NULL)
    {
      DoMethod(obj, METHOD(IdentityToGUI));
      return 0;
    }
  }
  else if(selected > 0)
    server = GetMailServer(&CE->smtpServerList, selected - 1);

  uin->smtpServer = server;
  set(obj, MUIA_ConfigPage_ConfigUpdate, cp_Servers);
  DoMethod(data->CY_IDENTITY_MAILSERVER, MUIM_MailServerChooser_UpdateMailServers);
  DoMethod(obj, METHOD(IdentityToGUI));
  return 0;
}

///
/// DECLARE(SignatureChanged)
// handles the signature selection and opens the signature editor for new entries
DECLARE(SignatureChanged)
{
  GETDATA;
  struct UserIdentityNode *uin = NULL;
  struct SignatureNode *signature;
  ULONG selected = xget(data->CY_IDENTITY_SIGNATURE, MUIA_Cycle_Active);

  DoMethod(data->LV_IDENTITY, MUIM_NList_GetEntry, MUIV_NList_GetEntry_Active, &uin);

  if(selected != xget(data->CY_IDENTITY_SIGNATURE, MUIA_SignatureChooser_CreateIndex))
  {
    DoMethod(obj, METHOD(GUIToIdentity));
    return 0;
  }

  if(uin == NULL)
  {
    DoMethod(data->CY_IDENTITY_SIGNATURE, MUIM_SignatureChooser_UpdateSignatures);
    return 0;
  }

  DoMethod(obj, METHOD(GUIToIdentity));
  if(G->ConfigWinObject == NULL)
  {
    ER_NewError(tr(MSG_CO_SIGNATURE_CREATE_FAILED));
    DoMethod(data->CY_IDENTITY_SIGNATURE, MUIM_SignatureChooser_UpdateSignatures);
    return 0;
  }

  signature = (struct SignatureNode *)DoMethod(G->ConfigWinObject, MUIM_ConfigWindow_CreateSignature);

  if(signature == NULL)
  {
    ER_NewError(tr(MSG_CO_SIGNATURE_CREATE_FAILED));
    DoMethod(data->CY_IDENTITY_SIGNATURE, MUIM_SignatureChooser_UpdateSignatures);
    return 0;
  }

  uin->signature = signature;
  DoMethod(data->CY_IDENTITY_SIGNATURE, MUIM_SignatureChooser_UpdateSignatures);
  nnset(data->CY_IDENTITY_SIGNATURE, MUIA_SignatureChooser_Signature, signature);

  return 0;
}

///
/// DECLARE(DraftFolderChanged)
DECLARE(DraftFolderChanged)
{
  GETDATA;
  struct UserIdentityNode *uin = NULL;
  struct MailServerNode *server;
  struct Folder *folder;
  int selected;
  char key[SIZE_PATHFILE], name[SIZE_NAME];

  DoMethod(data->LV_IDENTITY, MUIM_NList_GetEntry, MUIV_NList_GetEntry_Active, &uin);
  if(uin == NULL || uin->incomingType != MST_IMAP)
    return 0;

  server = FindIncomingServer(&CE->imapServerList, uin->incomingServerID);
  selected = xget(data->PO_IDENTITY_DRAFTFOLDER, MUIA_FolderRequestPopup_FolderID);
  folder = selected != 0 ? FindFolderByID(G->folders, selected) : NULL;
  if(server != NULL)
    BuildIMAPFolderNames(server, "", key, sizeof(key), name, sizeof(name));
  if(server == NULL || folder == NULL || isGroupFolder(folder) ||
     folder->imapMailbox[0] == '\0' || strcmp(folder->imapAccountKey, key) != 0)
  {
    ER_NewError(tr(MSG_CO_IMAP_FOLDER_WRONG_ACCOUNT));
    nnset(data->PO_IDENTITY_DRAFTFOLDER, MUIA_FolderRequestPopup_FolderID, uin->draftFolderID);
    DoMethod(obj, METHOD(IdentityToGUI));
  }
  else
    uin->draftFolderID = selected;

  return 0;
}

///
/// DECLARE(POP3SentFolderChanged)
DECLARE(POP3SentFolderChanged)
{
  GETDATA;
  struct UserIdentityNode *uin = NULL;

  DoMethod(data->LV_IDENTITY, MUIM_NList_GetEntry, MUIV_NList_GetEntry_Active, &uin);
  if(uin != NULL)
  {
    uin->sentFolderID = xget(data->PO_IDENTITY_POP_SENTFOLDER, MUIA_FolderRequestPopup_FolderID);
    strlcpy(uin->sentFolderName, (char *)xget(data->PO_IDENTITY_POP_SENTFOLDER, MUIA_FolderRequestPopup_FolderName), sizeof(uin->sentFolderName));
  }
  return 0;
}

///
/// DECLARE(GUIToIdentity)
// fills form data into selected list entry
DECLARE(GUIToIdentity)
{
  GETDATA;
  int p;

  ENTER();

  p = xget(data->LV_IDENTITY, MUIA_NList_Active);
  if(p != MUIV_NList_Active_Off)
  {
    struct UserIdentityNode *uin = NULL;

    DoMethod(data->LV_IDENTITY, MUIM_NList_GetEntry, p, &uin);
    if(uin != NULL)
    {
      BOOL uploadChanged = uin->incomingType == MST_IMAP &&
        (uin->uploadDraftMail != GetMUICheck(data->CH_IDENTITY_UPLOADDRAFTMAIL) ||
         uin->uploadSentMail != GetMUICheck(data->CH_IDENTITY_UPLOADSENTMAIL));
      int previousSentFolderID = uin->sentFolderID;

      uin->active = GetMUICheck(data->CH_IDENTITY_ENABLED);
      GetMUIString(uin->description,  data->ST_IDENTITY_DESCRIPTION, sizeof(uin->description));
      GetMUIString(uin->realname,     data->ST_IDENTITY_REALNAME,    sizeof(uin->realname));
      GetMUIString(uin->address,      data->ST_IDENTITY_EMAIL,       sizeof(uin->address));
      GetMUIString(uin->organization, data->ST_IDENTITY_ORGANIZATION,sizeof(uin->organization));
      uin->smtpServer = (struct MailServerNode *)xget(data->CY_IDENTITY_MAILSERVER, MUIA_MailServerChooser_MailServer);
      uin->signature = (struct SignatureNode *)xget(data->CY_IDENTITY_SIGNATURE, MUIA_SignatureChooser_Signature);
      GetMUIString(uin->mailCC,       data->ST_IDENTITY_CC,          sizeof(uin->mailCC));
      GetMUIString(uin->mailBCC,      data->ST_IDENTITY_BCC,         sizeof(uin->mailBCC));
      GetMUIString(uin->mailReplyTo,  data->ST_IDENTITY_REPLYTO,     sizeof(uin->mailReplyTo));
      GetMUIString(uin->extraHeaders, data->ST_IDENTITY_EXTRAHEADER, sizeof(uin->extraHeaders));
      GetMUIString(uin->photoURL,     data->ST_IDENTITY_PHOTOURL,    sizeof(uin->photoURL));

      if(uin->incomingType == MST_IMAP && uin->uploadDraftMail == FALSE && GetMUICheck(data->CH_IDENTITY_UPLOADDRAFTMAIL) == TRUE)
      {
        int selectedID = xget(data->PO_IDENTITY_DRAFTFOLDER, MUIA_FolderRequestPopup_FolderID);
        struct Folder *selectedFolder = selectedID != 0 ? FindFolderByID(G->folders, selectedID) : NULL;

        if(selectedFolder == NULL || selectedFolder->imapMailbox[0] == '\0')
        {
          int folderID;

          D(DBF_GUI, "selecting IMAP Drafts folder for identity '%s', incoming server %08lx",
            uin->description, (unsigned long)uin->incomingServerID);
          folderID = FindAutomaticIMAPFolder(FindIncomingServer(&CE->imapServerList, uin->incomingServerID), FT_DRAFTS);
          if(folderID != 0)
          {
            nnset(data->PO_IDENTITY_DRAFTFOLDER, MUIA_FolderRequestPopup_FolderID, folderID);
            uin->draftFolderID = folderID;
          }
          else
            MUI_Request(_app(obj), _win(obj), MUIF_NONE, NULL, tr(MSG_OkayReq),
                        tr(MSG_CO_IMAP_DRAFTS_SELECT_FOLDER));
        }
        else
          uin->draftFolderID = selectedID;
      }

      if(uin->incomingType == MST_IMAP && uin->uploadSentMail == FALSE && GetMUICheck(data->CH_IDENTITY_UPLOADSENTMAIL) == TRUE)
      {
        int selectedID = xget(data->PO_IDENTITY_ALTSENTFOLDER, MUIA_FolderRequestPopup_FolderID);
        struct Folder *selectedFolder = selectedID != 0 ? FindFolderByID(G->folders, selectedID) : NULL;

        if(selectedFolder == NULL || selectedFolder->imapMailbox[0] == '\0')
        {
          int folderID = FindAutomaticIMAPFolder(FindIncomingServer(&CE->imapServerList, uin->incomingServerID), FT_SENT);
          if(folderID != 0)
            nnset(data->PO_IDENTITY_ALTSENTFOLDER, MUIA_FolderRequestPopup_FolderID, folderID);
          else
            MUI_Request(_app(obj), _win(obj), MUIF_NONE, NULL, tr(MSG_OkayReq),
                        tr(MSG_CO_IMAP_SENT_SELECT_FOLDER));
        }
      }

      if(uin->incomingType == MST_IMAP)
      {
        uin->sentFolderID = xget(data->PO_IDENTITY_ALTSENTFOLDER, MUIA_FolderRequestPopup_FolderID);
        strlcpy(uin->sentFolderName, (char *)xget(data->PO_IDENTITY_ALTSENTFOLDER, MUIA_FolderRequestPopup_FolderName), sizeof(uin->sentFolderName));
      }
      else
      {
        uin->sentFolderID = xget(data->PO_IDENTITY_POP_SENTFOLDER, MUIA_FolderRequestPopup_FolderID);
        strlcpy(uin->sentFolderName, (char *)xget(data->PO_IDENTITY_POP_SENTFOLDER, MUIA_FolderRequestPopup_FolderName), sizeof(uin->sentFolderName));
      }

      if(uin->incomingType == MST_IMAP)
        uin->uploadSentMail = GetMUICheck(data->CH_IDENTITY_UPLOADSENTMAIL);
      if(uin->incomingType == MST_IMAP)
        uin->uploadDraftMail = GetMUICheck(data->CH_IDENTITY_UPLOADDRAFTMAIL);
      else
        uin->saveSentMail = GetMUICheck(data->CH_IDENTITY_SAVESENTMAIL);
      uin->quoteMails = GetMUICheck(data->CH_IDENTITY_QUOTEMAILS);
      uin->quotePosition = GetMUICycle(data->CY_IDENTITY_QUOTEPOS);
      uin->signaturePosition = GetMUICycle(data->CY_IDENTITY_SIGPOS);
      uin->sigReply = GetMUICheck(data->CH_IDENTITY_SIGREPLY);
      uin->sigForwarding = GetMUICheck(data->CH_IDENTITY_SIGFORWARD);
      uin->addPersonalInfo = GetMUICheck(data->CH_IDENTITY_ADDINFO);
      uin->requestMDN = GetMUICheck(data->CH_IDENTITY_REQUESTMDN);

      uin->usePGP = GetMUICheck(data->CH_IDENTITY_USEPGP);
      strlcpy(uin->pgpKeyID, (char *)xget(data->PO_IDENTITY_PGPID, MUIA_PGPKeyPopup_PGPKey), sizeof(uin->pgpKeyID));
      GetMUIString(uin->pgpKeyURL, data->ST_IDENTITY_PGPURL, sizeof(uin->pgpKeyURL));
      uin->pgpSignUnencrypted = GetMUICheck(data->CH_IDENTITY_PGPSIGN_UNENC);
      uin->pgpSignEncrypted = GetMUICheck(data->CH_IDENTITY_PGPSIGN_ENC);
      uin->pgpEncryptAll = GetMUICheck(data->CH_IDENTITY_PGPENC_ALL);
      uin->pgpSelfEncrypt = GetMUICheck(data->CH_IDENTITY_PGPENC_SELF);

      set(data->CY_IDENTITY_QUOTEPOS, MUIA_Disabled, uin->quoteMails == FALSE);
      set(data->CY_IDENTITY_SIGPOS, MUIA_Disabled, uin->quotePosition == QPOS_BELOW || uin->quoteMails == FALSE);

      DoMethod(_win(obj), MUIM_MultiSet, MUIA_Disabled, uin->usePGP == FALSE,
        data->PO_IDENTITY_PGPID,
        data->ST_IDENTITY_PGPURL,
        data->CH_IDENTITY_PGPSIGN_UNENC,
        data->CH_IDENTITY_PGPSIGN_ENC,
        data->CH_IDENTITY_PGPENC_ALL,
        data->CH_IDENTITY_PGPENC_SELF,
        NULL);

      set(data->PO_IDENTITY_POP_SENTFOLDER, MUIA_Disabled, uin->saveSentMail == FALSE);

      // if the user hasn't yet entered an own account name or the default
      // account name is still present we go and set an automatic generated one
      if(uin->description[0] == '\0' || strcmp(uin->description, tr(MSG_NewEntry)) == 0)
        strlcpy(uin->description, uin->address, sizeof(uin->description));

      // redraw the list
      DoMethod(data->LV_IDENTITY, MUIM_NList_Redraw, p);
      set(obj, MUIA_ConfigPage_ConfigUpdate, cp_Servers);
      if(uploadChanged || (uin->incomingType == MST_IMAP && previousSentFolderID != uin->sentFolderID))
        DoMethod(obj, METHOD(IdentityToGUI));
    }
  }

  RETURN(0);
  return 0;
}

///
/// DECLARE(FocusDescription)
DECLARE(FocusDescription)
{
  GETDATA;
  struct UserIdentityNode *uin = NULL;

  DoMethod(data->LV_IDENTITY, MUIM_NList_GetEntry, MUIV_NList_GetEntry_Active, &uin);
  if(uin != NULL && uin->incomingType == MST_UNKNOWN && uin->incomingServerID == 0)
  {
    uin->incomingType = MST_IMAP;
    DoMethod(obj, METHOD(IdentityToGUI));
  }
  set(data->RG_IDENTITY_SETTINGS, MUIA_Group_ActivePage, 0);
  set(_win(obj), MUIA_Window_ActiveObject, data->ST_IDENTITY_DESCRIPTION);
  return 0;
}

///
/// DECLARE(SelectIdentity)
DECLARE(SelectIdentity) // struct UserIdentityNode *identity
{
  GETDATA;
  LONG pos = MUIV_NList_Active_Off;

  DoMethod(data->LV_IDENTITY, MUIM_NList_GetPos, msg->identity, &pos);
  if(pos >= 0)
    set(data->LV_IDENTITY, MUIA_NList_Active, pos);
  return 0;
}

///
/// DECLARE(AddIdentityEntry)
// adds a new entry to the user identity list
DECLARE(AddIdentityEntry)
{
  GETDATA;
  struct UserIdentityNode *uin;

  ENTER();

  if((uin = CreateNewUserIdentity(CE)) != NULL)
  {
    uin->incomingType = MST_IMAP;
    DoMethod(data->LV_IDENTITY, MUIM_NList_InsertSingle, uin, MUIV_NList_Insert_Bottom);

    // add the server to the list
    AddTail((struct List *)&CE->userIdentityList, (struct Node *)uin);
    set(obj, MUIA_ConfigPage_ConfigUpdate, cp_Servers);

    // Select the new entry and focus its description.
    set(data->LV_IDENTITY, MUIA_NList_Active, MUIV_List_Active_Bottom);
    DoMethod(obj, METHOD(IdentityToGUI));
    DoMethod(obj, METHOD(FocusDescription));
  }

  RETURN(0);
  return 0;
}

///
/// DECLARE(AddIncomingIdentity)
DECLARE(AddIncomingIdentity) // ULONG type
{
  GETDATA;
  struct UserIdentityNode *uin = NULL;
  ULONG count = xget(data->LV_IDENTITY, MUIA_NList_Entries);

  if(msg->type != MST_IMAP && msg->type != MST_POP3)
    return 0;

  DoMethod(obj, METHOD(AddIdentityEntry));
  if(xget(data->LV_IDENTITY, MUIA_NList_Entries) <= count)
  {
    ER_NewError(tr(MSG_CO_IDENTITY_CREATE_FAILED));
    return 0;
  }

  DoMethod(data->LV_IDENTITY, MUIM_NList_GetEntry, MUIV_NList_GetEntry_Active, &uin);
  if(uin != NULL)
  {
    uin->incomingType = msg->type;
    DoMethod(obj, METHOD(IdentityToGUI));
    DoMethod(obj, METHOD(FocusDescription));
  }
  return 0;
}

///
/// DECLARE(ContinueIncomingSetup)
DECLARE(ContinueIncomingSetup)
{
  GETDATA;
  struct UserIdentityNode *uin = NULL;

  DoMethod(data->LV_IDENTITY, MUIM_NList_GetEntry, MUIV_NList_GetEntry_Active, &uin);
  if(uin == NULL || uin->incomingServerID != 0)
    return 0;

  DoMethod(obj, METHOD(GUIToIdentity));
  if(IsStrEmpty(uin->address))
  {
    ER_NewError(tr(MSG_CO_SETUP_IDENTITY_REQUIRED));
    set(_win(obj), MUIA_Window_ActiveObject, data->ST_IDENTITY_EMAIL);
    return 0;
  }

  nnset(data->CY_INCOMING_SERVER, MUIA_Cycle_Active,
        xget(data->CY_INCOMING_SERVER, MUIA_MailServerChooser_CreateIndex));
  DoMethod(obj, METHOD(IncomingServerChanged));
  return 0;
}

///
/// DECLARE(DeleteIdentityEntry)
// deletes an entry from the user identity list
DECLARE(DeleteIdentityEntry)
{
  GETDATA;
  struct UserIdentityNode *uin = NULL;

  ENTER();

  DoMethod(data->LV_IDENTITY, MUIM_NList_GetEntry, MUIV_NList_GetEntry_Active, &uin);

  if(uin != NULL &&
     xget(data->LV_IDENTITY, MUIA_NList_Entries) > 1)
  {
    if(uin->incomingType == MST_IMAP)
    {
      struct MailServerNode *server = FindIncomingServer(&CE->imapServerList, uin->incomingServerID);

      if(server != NULL && server->useCount > 0)
      {
        ER_NewError(tr(MSG_CO_IMAP_SETTINGS_IN_USE));
        RETURN(0);
        return 0;
      }
    }

    DoMethod(data->LV_IDENTITY, MUIM_NList_Remove, MUIV_NList_Remove_Active);

    // remove it from the internal user identity list as well.
    Remove((struct Node *)uin);

    FreeSysObject(ASOT_NODE, uin);
    set(obj, MUIA_ConfigPage_ConfigUpdate, cp_Servers);
  }

  RETURN(0);
  return 0;
}

///
