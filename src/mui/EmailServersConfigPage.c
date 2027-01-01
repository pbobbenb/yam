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
 Description: Shared mail server settings

***************************************************************************/

#include "EmailServersConfigPage_cl.h"

#include <stdlib.h>

#include <proto/asl.h>
#include <proto/muimaster.h>
#if defined(__amigaos4__)
#include <proto/application.h>
#endif
#include <mui/BetterString_mcc.h>
#include <mui/NBalance_mcc.h>
#include <mui/NList_mcc.h>
#include <mui/NListview_mcc.h>

#include "YAM.h"
#include "YAM_error.h"
#include "YAM_folderconfig.h"

#include "mui/AccountList.h"
#include "mui/ConfigPage.h"
#include "mui/ConfigPageList.h"
#include "mui/ConfigWindow.h"
#include "mui/FolderRequestPopup.h"
#include "mui/YAMApplication.h"

#include "Config.h"
#include "FolderList.h"
#include "MailServers.h"
#include "Requesters.h"
#include "Threads.h"
#include "UIDL.h"
#include "UserIdentity.h"

#include "tcp/ssl.h"
#include "tcp/imap.h"

#include "Debug.h"

struct IMAPSetupPreview
{
  struct IMAPSetupPreview *next;
  struct MailServerNode *server;
  int identityID;
  struct IMAPMailbox *mailboxes;
  char hostname[SIZE_HOST];
  char username[SIZE_USERID];
  char password[SIZE_PASSWORD];
  int port;
  unsigned int securityFlags;
};

/* CLASSDATA
struct Data
{
  Object *RG_SERVER_TABS;
  Object *BT_POP3_APPLY;
  Object *BT_IMAP_APPLY;
  Object *BT_SMTP_APPLY;
  Object *GR_POP3_SETUP;
  Object *GR_IMAP_SETUP;
  Object *GR_IMAP_TEST_HINT;
  Object *GR_SMTP_SETUP;
  struct UserIdentityNode *setupIdentity;
  BOOL setupSMTP;
  struct UserIdentityNode *guidedPOPTest;
  struct UserIdentityNode *guidedIMAPTest;
  struct UserIdentityNode *guidedSMTPTest;
  struct MailServerNode *guidedPOPServer;
  struct MailServerNode *guidedIMAPServer;
  struct MailServerNode *guidedSMTPServer;
  struct IMAPSetupPreview *activeIMAPPreview;
  struct IMAPSetupPreview *imapPreviews;
  struct MailServerNode *pendingSMTPFocus;
  ULONG smtpFocusRetries;
  struct MUI_EventHandlerNode resizeHandler;
  Object *GR_POP3_VIRTROOT;
  Object *LV_POP3;
  Object *TX_POP3_IDENTITIES;
  Object *TX_POP3_PORT;
  Object *TX_POP3_SECURITY;
  char pop3IdentityText[SIZE_DEFAULT];
  char pop3PortText[8];
  Object *BT_PADD;
  Object *BT_PDEL;
  Object *CH_POPENABLED;
  Object *ST_POPDESC;
  Object *ST_POPHOST;
  Object *ST_POPPORT;
  Object *LB_POPPORT;
  Object *BT_POPTEST;
  Object *CY_POPSECURE;
  Object *CY_POPAUTH;
  Object *ST_POPUSERID;
  Object *ST_PASSWD;
  Object *CY_PRESELECTION;
  Object *CH_DOWNLOADONSTARTUP;
  Object *CH_INTERVAL;
  Object *NM_INTERVAL;
  Object *CH_DLLARGE;
  Object *ST_WARNSIZE;
  Object *CH_DELETE;
  Object *CH_APPLYREMOTEFILTERS;
  Object *CH_POP3_NOTIFY_REQ;
  Object *CH_POP3_NOTIFY_SOUND;
  Object *PO_POP3_NOTIFY_SOUND;
  Object *ST_POP3_NOTIFY_SOUND;
  Object *BT_POP3_NOTIFY_SOUND;
  Object *CH_POP3_NOTIFY_CMD;
  Object *PO_POP3_NOTIFY_CMD;
  Object *ST_POP3_NOTIFY_CMD;
  Object *GR_SMTP_VIRTROOT;
  Object *LV_SMTP;
  Object *TX_SMTP_IDENTITIES;
  Object *TX_SMTP_PORT;
  Object *TX_SMTP_SECURITY;
  char smtpIdentityText[SIZE_DEFAULT];
  char smtpPortText[8];
  Object *GR_IMAP_VIRTROOT;
  Object *LV_IMAP;
  Object *TX_IMAP_IDENTITIES;
  Object *TX_IMAP_PORT;
  Object *TX_IMAP_SECURITY;
  char imapIdentityText[SIZE_DEFAULT];
  char imapPortText[8];
  Object *BT_IADD;
  Object *BT_IDEL;
  Object *CH_IMAPENABLED;
  Object *ST_IMAPDESC;
  Object *ST_IMAPHOST;
  Object *ST_IMAPPORT;
  Object *LB_IMAPPORT;
  Object *BT_IMAPTEST;
  Object *CY_IMAPSECURE;
  Object *ST_IMAPUSER;
  Object *ST_IMAPPASS;
  Object *CH_IMAPINTERVAL;
  Object *CH_IMAPIDLE;
  Object *CH_IMAP_NOTIFY_REQ;
  Object *CH_IMAP_NOTIFY_SOUND;
  Object *PO_IMAP_NOTIFY_SOUND;
  Object *ST_IMAP_NOTIFY_SOUND;
  Object *BT_IMAP_NOTIFY_SOUND;
  Object *CH_IMAP_NOTIFY_CMD;
  Object *PO_IMAP_NOTIFY_CMD;
  Object *ST_IMAP_NOTIFY_CMD;
  Object *CH_IMAPSERVERFOLDERS;
  Object *PO_IMAPTRASH;
  Object *PO_IMAPJUNK;
  Object *PO_IMAPARCHIVE;
  Object *NM_IMAPINTERVAL;
  Object *GR_IMAP_SSLCERTWARNINGS;
  Object *BT_SADD;
  Object *BT_SDEL;
  Object *CH_SMTPENABLED;
  Object *ST_SMTPDESC;
  Object *ST_SMTPHOST;
  Object *ST_SMTPPORT;
  Object *LB_SMTPPORT;
  Object *BT_SMTPTEST;
  Object *CY_SMTPSECURE;
  Object *CY_SMTPAUTH;
  Object *ST_SMTPAUTHUSER;
  Object *ST_SMTPAUTHPASS;
  Object *CH_SMTP8BIT;
  Object *PO_POP_INCOMINGFOLDER;
  #if defined(__amigaos4__)
  Object *CH_POP3_NOTIFY_OS41SYSTEM;
  Object *CH_IMAP_NOTIFY_OS41SYSTEM;
  #endif
  Object *GR_POP3_SSLCERTWARNINGS;
  Object *GR_SMTP_SSLCERTWARNINGS;
};
*/

static void ClearIncomingServerAssociations(struct Config *config, const struct MailServerNode *server)
{
  struct UserIdentityNode *uin;

  if(server->id != 0)
  {
    IterateList(&config->userIdentityList, struct UserIdentityNode *, uin)
    {
      if(uin->incomingType == server->type && uin->incomingServerID == server->id)
        uin->incomingServerID = 0;
    }
  }
}

static BOOL IsServerIdentity(const struct MailServerNode *server, const struct UserIdentityNode *identity)
{
  return (server->type == MST_SMTP && identity->smtpServer == server) ||
         ((server->type == MST_POP3 || server->type == MST_IMAP) &&
          server->id != 0 && identity->incomingType == server->type &&
          identity->incomingServerID == server->id);
}

static void RefreshServerInfo(Object *list, Object *identitiesText, Object *portText, Object *securityText,
                              char *identityBuffer, size_t identityBufferSize,
                              char *portBuffer, size_t portBufferSize, const struct Config *config)
{
  struct MailServerNode *server = NULL;
  struct UserIdentityNode *identity;
  const char *security;

  identityBuffer[0] = '\0';
  portBuffer[0] = '\0';
  DoMethod(list, MUIM_NList_GetEntry, MUIV_NList_GetEntry_Active, &server);
  if(server == NULL)
  {
    set(identitiesText, MUIA_Text_Contents, identityBuffer);
    set(portText, MUIA_Text_Contents, portBuffer);
    set(securityText, MUIA_Text_Contents, "");
    return;
  }

  IterateList(&config->userIdentityList, struct UserIdentityNode *, identity)
  {
    if(IsServerIdentity(server, identity))
    {
      if(identity->description[0] == '\0')
        continue;
      if(identityBuffer[0] != '\0')
        strlcat(identityBuffer, ", ", identityBufferSize);
      strlcat(identityBuffer, identity->description, identityBufferSize);
    }
  }
  snprintf(portBuffer, portBufferSize, "%u", (unsigned int)server->port);

  if(hasServerTLS(server))
    security = server->type == MST_SMTP ? tr(MSG_CO_SMTP_SECURITY_TLS) : tr(MSG_CO_POP_SECURITY_TLS);
  else if(hasServerSSL(server))
    security = server->type == MST_SMTP ? tr(MSG_CO_SMTP_SECURITY_SSL) : tr(MSG_CO_POP_SECURITY_SSL);
  else
    security = server->type == MST_SMTP ? tr(MSG_CO_SMTP_SECURITY_NONE) : tr(MSG_CO_POP_SECURITY_NONE);

  set(identitiesText, MUIA_Text_Contents, identityBuffer);
  set(portText, MUIA_Text_Contents, portBuffer);
  set(securityText, MUIA_Text_Contents, security);
}

static void FreeIMAPSetupPreview(struct IMAPSetupPreview *preview)
{
  if(preview != NULL)
  {
    FreeIMAPMailboxes(preview->mailboxes);
    free(preview);
  }
}

static void ClearIMAPSetupPreviews(struct Data *data)
{
  struct IMAPSetupPreview *preview = data->imapPreviews;

  if(data->activeIMAPPreview != NULL &&
     (data->activeIMAPPreview->server == NULL || data->activeIMAPPreview->server->useCount == 0))
  {
    FreeIMAPSetupPreview(data->activeIMAPPreview);
    data->activeIMAPPreview = NULL;
  }
  while(preview != NULL)
  {
    struct IMAPSetupPreview *next = preview->next;
    FreeIMAPSetupPreview(preview);
    preview = next;
  }
  data->imapPreviews = NULL;
}

static BOOL IMAPSetupPreviewMatches(const struct IMAPSetupPreview *preview)
{
  const struct MailServerNode *server = preview->server;

  return server != NULL && server->hostname[0] != '\0' &&
         strcmp(server->hostname, preview->hostname) == 0 &&
         strcmp(server->username, preview->username) == 0 &&
         strcmp(server->password, preview->password) == 0 &&
         server->port == preview->port &&
         (server->flags & (MSF_SEC_TLS | MSF_SEC_SSL)) == preview->securityFlags;
}

static BOOL ConfirmServerRemoval(Object *obj, const struct Config *config, const struct MailServerNode *server)
{
  struct UserIdentityNode *identity;
  ULONG count = 0;

  IterateList(&config->userIdentityList, struct UserIdentityNode *, identity)
  {
    if(IsServerIdentity(server, identity))
      count++;
  }

  if(count == 0)
    return TRUE;

  return MUI_Request(_app(obj), _win(obj), MUIF_NONE, tr(MSG_MA_ConfirmReq), tr(MSG_YesNoReq2),
                     tr(server->type == MST_SMTP ? MSG_CO_REMOVE_SMTP_IN_USE : MSG_CO_REMOVE_INCOMING_IN_USE),
                     (unsigned long)count) != 0;
}

/* Overloaded Methods */
/// OVERLOAD(OM_NEW)
OVERLOAD(OM_NEW)
{
  static const char *secureSMTPMethods[4];
  static const char *securePOP3Methods[4];
  static const char *smtpAuthMethods[7];
  static const char *pop3AuthMethods[3];
  static const char *preselectionModes[5];
  static const char *serverTabs[4];
  Object *RG_SERVER_TABS;
  Object *BT_POP3_APPLY;
  Object *BT_IMAP_APPLY;
  Object *GR_POP3_SETUP;
  Object *GR_IMAP_SETUP;
  Object *GR_IMAP_TEST_HINT;
  Object *GR_SMTP_SETUP;
  Object *BT_SMTP_APPLY;
  Object *GR_POP3_VIRTROOT;
  Object *LV_POP3;
  Object *TX_POP3_IDENTITIES;
  Object *TX_POP3_PORT;
  Object *TX_POP3_SECURITY;
  Object *BT_PADD;
  Object *BT_PDEL;
  Object *CH_POPENABLED;
  Object *ST_POPDESC;
  Object *ST_POPHOST;
  Object *ST_POPPORT;
  Object *LB_POPPORT;
  Object *BT_POPTEST;
  Object *CY_POPSECURE;
  Object *CY_POPAUTH;
  Object *ST_POPUSERID;
  Object *ST_PASSWD;
  Object *CY_PRESELECTION;
  Object *CH_DOWNLOADONSTARTUP;
  Object *CH_INTERVAL;
  Object *NM_INTERVAL;
  Object *CH_DLLARGE;
  Object *ST_WARNSIZE;
  Object *CH_DELETE;
  Object *CH_APPLYREMOTEFILTERS;
  Object *CH_POP3_NOTIFY_REQ;
  Object *CH_POP3_NOTIFY_SOUND;
  Object *PO_POP3_NOTIFY_SOUND;
  Object *ST_POP3_NOTIFY_SOUND;
  Object *BT_POP3_NOTIFY_SOUND;
  Object *CH_POP3_NOTIFY_CMD;
  Object *PO_POP3_NOTIFY_CMD;
  Object *ST_POP3_NOTIFY_CMD;
  Object *GR_SMTP_VIRTROOT;
  Object *LV_SMTP;
  Object *TX_SMTP_IDENTITIES;
  Object *TX_SMTP_PORT;
  Object *TX_SMTP_SECURITY;
  Object *GR_IMAP_VIRTROOT;
  Object *LV_IMAP;
  Object *TX_IMAP_IDENTITIES;
  Object *TX_IMAP_PORT;
  Object *TX_IMAP_SECURITY;
  Object *BT_IADD;
  Object *BT_IDEL;
  Object *CH_IMAPENABLED;
  Object *ST_IMAPDESC;
  Object *ST_IMAPHOST;
  Object *ST_IMAPPORT;
  Object *LB_IMAPPORT;
  Object *BT_IMAPTEST;
  Object *CY_IMAPSECURE;
  Object *ST_IMAPUSER;
  Object *ST_IMAPPASS;
  Object *CH_IMAPINTERVAL;
  Object *CH_IMAPIDLE;
  Object *CH_IMAP_NOTIFY_REQ;
  Object *CH_IMAP_NOTIFY_SOUND;
  Object *PO_IMAP_NOTIFY_SOUND;
  Object *ST_IMAP_NOTIFY_SOUND;
  Object *BT_IMAP_NOTIFY_SOUND;
  Object *CH_IMAP_NOTIFY_CMD;
  Object *PO_IMAP_NOTIFY_CMD;
  Object *ST_IMAP_NOTIFY_CMD;
  Object *CH_IMAPSERVERFOLDERS;
  Object *PO_IMAPTRASH;
  Object *PO_IMAPJUNK;
  Object *PO_IMAPARCHIVE;
  Object *NM_IMAPINTERVAL;
  Object *GR_IMAP_SSLCERTWARNINGS;
  Object *BT_SADD;
  Object *BT_SDEL;
  Object *CH_SMTPENABLED;
  Object *ST_SMTPDESC;
  Object *ST_SMTPHOST;
  Object *ST_SMTPPORT;
  Object *LB_SMTPPORT;
  Object *BT_SMTPTEST;
  Object *CY_SMTPSECURE;
  Object *CY_SMTPAUTH;
  Object *ST_SMTPAUTHUSER;
  Object *ST_SMTPAUTHPASS;
  Object *CH_SMTP8BIT;
  Object *PO_POP_INCOMINGFOLDER;
  #if defined(__amigaos4__)
  Object *CH_POP3_NOTIFY_OS41SYSTEM;
  Object *CH_IMAP_NOTIFY_OS41SYSTEM;
  #endif
  Object *GR_POP3_SSLCERTWARNINGS;
  Object *GR_SMTP_SSLCERTWARNINGS;

  ENTER();

  secureSMTPMethods[0] = tr(MSG_CO_SMTP_SECURITY_NONE);
  secureSMTPMethods[1] = tr(MSG_CO_SMTP_SECURITY_TLS);
  secureSMTPMethods[2] = tr(MSG_CO_SMTP_SECURITY_SSL);
  secureSMTPMethods[3] = NULL;

  securePOP3Methods[0] = tr(MSG_CO_POP_SECURITY_NONE);
  securePOP3Methods[1] = tr(MSG_CO_POP_SECURITY_TLS);
  securePOP3Methods[2] = tr(MSG_CO_POP_SECURITY_SSL);
  securePOP3Methods[3] = NULL;

  smtpAuthMethods[0] = tr(MSG_CO_SMTPAUTH_NONE);
  smtpAuthMethods[1] = tr(MSG_CO_SMTPAUTH_AUTO);
  smtpAuthMethods[2] = tr(MSG_CO_SMTPAUTH_DIGEST);
  smtpAuthMethods[3] = tr(MSG_CO_SMTPAUTH_CRAM);
  smtpAuthMethods[4] = tr(MSG_CO_SMTPAUTH_LOGIN);
  smtpAuthMethods[5] = tr(MSG_CO_SMTPAUTH_PLAIN);
  smtpAuthMethods[6] = NULL;

  pop3AuthMethods[0] = tr(MSG_CO_POP_AUTH_PLAIN);
  pop3AuthMethods[1] = tr(MSG_CO_POP_AUTH_APOP);
  pop3AuthMethods[2] = NULL;

  preselectionModes[PSM_NEVER]       = tr(MSG_CO_PSNever);
  preselectionModes[PSM_LARGE]       = tr(MSG_CO_PSLarge);
  preselectionModes[PSM_ALWAYS]      = tr(MSG_CO_PSAlways);
  preselectionModes[PSM_ALWAYSLARGE] = tr(MSG_CO_PSAlwaysFast);
  preselectionModes[4] = NULL;

  serverTabs[0] = tr(MSG_CO_IMAP);
  serverTabs[1] = tr(MSG_CO_POP3_TAB);
  serverTabs[2] = tr(MSG_CO_SMTP_TAB);
  serverTabs[3] = NULL;

  if((obj = DoSuperNew(cl, obj,
    MUIA_HelpNode, "Configuration#TCPIP",
    MUIA_ConfigPage_Page, cp_Servers,
    MUIA_ConfigPage_UseScrollgroup, FALSE,
    MUIA_ConfigPage_AddSpacer, FALSE,
    MUIA_ConfigPage_Contents, RG_SERVER_TABS = RegisterGroup(serverTabs),
        // IMAP account settings
            Child, HGroup,
              GroupSpacing(0),
              Child, VGroup,
                MUIA_HorizWeight, 30,
                Child, HBarT(tr(MSG_CO_POP_SERVERLIST)), End,
                Child, NListviewObject,
                  MUIA_CycleChain, TRUE,
                  MUIA_Weight,     65,
                  MUIA_NListview_NList, LV_IMAP = AccountListObject,
                  End,
                End,

                Child, VGroup, GroupFrameT(tr(MSG_CO_LOOKFEEL_TITLE_INFO)),
                  Child, ColGroup(2),
                    Child, Label2(tr(MSG_CO_SERVER_INFO_ACCOUNT)),
                    Child, TX_IMAP_IDENTITIES = TextObject,
                      MUIA_Text_Contents, "",
                      MUIA_Text_SetMax, FALSE,
                      MUIA_Text_Copy, FALSE,
                    End,
                    Child, Label2(tr(MSG_CO_SERVER_INFO_PORT)),
                    Child, TX_IMAP_PORT = TextObject,
                      MUIA_Text_Contents, "",
                      MUIA_Text_SetMax, FALSE,
                      MUIA_Text_Copy, FALSE,
                    End,
                    Child, Label2(tr(MSG_CO_SERVER_INFO_SECURITY)),
                    Child, TX_IMAP_SECURITY = TextObject,
                      MUIA_Text_Contents, "",
                      MUIA_Text_SetMax, FALSE,
                      MUIA_Text_Copy, FALSE,
                    End,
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

              Child, VGroup,
                MUIA_HorizWeight, 70,
                Child, ScrollgroupObject,
                MUIA_Scrollgroup_FreeHoriz, FALSE,
                MUIA_Scrollgroup_AutoBars, TRUE,
                MUIA_Scrollgroup_Contents, GR_IMAP_VIRTROOT = VGroupV,
                Child, ColGroup(2), GroupFrameT(tr(MSG_CO_POP_SERVERSETTINGS)),
                  Child, HSpace(1),
                  Child, MakeCheckGroup(&CH_IMAPENABLED, tr(MSG_CO_POPActive)),
                  Child, Label2(tr(MSG_CO_POP_DESC)),
                  Child, ST_IMAPDESC = MakeString(SIZE_LARGE, tr(MSG_CO_POP_DESC)),
                  Child, Label2(tr(MSG_CO_POP_SERVER)),
                  Child, ST_IMAPHOST = MakeString(SIZE_HOST, tr(MSG_CO_POP_SERVER)),
                  Child, Label2(tr(MSG_CO_POP_PORT)),
                  Child, HGroup,
                    Child, ST_IMAPPORT = BetterStringObject,
                      StringFrame,
                      MUIA_CycleChain,          TRUE,
                      MUIA_FixWidthTxt,         "00000",
                      MUIA_String_MaxLen,       5+1,
                      MUIA_String_AdvanceOnCR,  TRUE,
                      MUIA_String_Integer,      0,
                      MUIA_String_Accept,       "0123456789",
                    End,
                    Child, Label2(tr(MSG_CO_POP_PORT_STANDARD)),
                    Child, LB_IMAPPORT = LLabel2("143"),
                    Child, HSpace(0),
                  End,
                  Child, Label2(tr(MSG_CO_POP_SECURITY)),
                  Child, CY_IMAPSECURE = MakeCycle(securePOP3Methods, tr(MSG_CO_POP_SECURITY)),
                  Child, Label2(tr(MSG_CO_POPUserID)),
                  Child, ST_IMAPUSER = MakeString(SIZE_USERID, tr(MSG_CO_POPUserID)),
                  Child, Label2(tr(MSG_CO_Password)),
                  Child, ST_IMAPPASS = MakePassString(tr(MSG_CO_Password)),
                  Child, HSpace(1),
                  Child, VGroup,
                    Child, HGroup,
                      Child, HSpace(0),
                      Child, GR_IMAP_TEST_HINT = HGroup,
                        MUIA_ShowMe, FALSE,
                        Child, TextObject,
                          MUIA_Text_PreParse, "\033b\033l",
                          MUIA_Text_Contents, tr(MSG_CO_IMAP_SETUP_TEST_HINT),
                          MUIA_Text_SetMax, TRUE,
                        End,
                      End,
                      Child, BT_IMAPTEST = MakeButton(tr(MSG_CO_POP3_TEST_CONNECTION_SETTINGS)),
                      Child, GR_IMAP_SETUP = HGroup,
                        MUIA_ShowMe, FALSE,
                        Child, BT_IMAP_APPLY = MakeButton(tr(MSG_CO_SETUP_WITHOUT_TEST)),
                      End,
                      Child, HSpace(0),
                    End,
                  End,
                  Child, HSpace(1),
                  Child, HBarT(tr(MSG_CO_IDENTITY_COMPOSE_OPTIONS)), End,
                  Child, HSpace(1),
                  Child, HGroup,
                    Child, CH_IMAPINTERVAL = MakeCheck(tr(MSG_CO_CheckMail)),
                    Child, Label2(tr(MSG_CO_CheckMail)),
                    Child, NM_IMAPINTERVAL = NumericbuttonObject,
                      MUIA_CycleChain,      TRUE,
                      MUIA_Numeric_Min,     DOWNLOAD_INTERVAL_MIN,
                      MUIA_Numeric_Max,     DOWNLOAD_INTERVAL_MAX,
                      MUIA_Numeric_Default, DOWNLOAD_INTERVAL_DEFAULT,
                    End,
                    Child, Label2(tr(MSG_CO_Minutes)),
                    Child, HSpace(0),
                  End,
                  Child, HSpace(1),
                  Child, MakeCheckGroup(&CH_IMAPIDLE, tr(MSG_CO_IMAP_IDLE)),
                  Child, HSpace(1),
                  Child, HBarT(tr(MSG_CO_POP_NOTIFICATION)), End,
                  Child, HSpace(1),
                  Child, HGroup,
                    Child, CH_IMAP_NOTIFY_REQ = MakeCheck(tr(MSG_CO_NotiReq)),
                    Child, LLabel(tr(MSG_CO_NotiReq)),
                    Child, HSpace(0),
                  End,
                  #if defined(__amigaos4__)
                  Child, HSpace(1),
                  Child, HGroup,
                    Child, CH_IMAP_NOTIFY_OS41SYSTEM = MakeCheck(tr(MSG_CO_NOTIOS41SYSTEM)),
                    Child, LLabel(tr(MSG_CO_NOTIOS41SYSTEM)),
                    Child, HSpace(0),
                  End,
                  #endif
                  Child, HSpace(1),
                  Child, HGroup,
                    Child, CH_IMAP_NOTIFY_SOUND = MakeCheck(tr(MSG_CO_NotiSound)),
                    Child, LLabel(tr(MSG_CO_NotiSound)),
                    Child, HGroup,
                      MUIA_Group_Spacing, 0,
                      Child, PO_IMAP_NOTIFY_SOUND = PopaslObject,
                        MUIA_Popasl_Type, ASL_FileRequest,
                        MUIA_Popstring_String, ST_IMAP_NOTIFY_SOUND = MakeString(SIZE_PATHFILE, ""),
                        MUIA_Popstring_Button, PopButton(MUII_PopFile),
                      End,
                      Child, BT_IMAP_NOTIFY_SOUND = PopButton(MUII_TapePlay),
                    End,
                  End,
                  Child, HSpace(1),
                  Child, HGroup,
                    Child, CH_IMAP_NOTIFY_CMD = MakeCheck(tr(MSG_CO_NotiCommand)),
                    Child, LLabel(tr(MSG_CO_NotiCommand)),
                    Child, PO_IMAP_NOTIFY_CMD = PopaslObject,
                      MUIA_Popasl_Type, ASL_FileRequest,
                      MUIA_Popstring_String, ST_IMAP_NOTIFY_CMD = MakeString(SIZE_COMMAND, ""),
                      MUIA_Popstring_Button, PopButton(MUII_PopFile),
                    End,
                  End,
                  Child, HSpace(1),
                  Child, HBarT(tr(MSG_CO_IMAP_SERVER_FOLDERS)), End,
                  Child, HSpace(1),
                  Child, MakeCheckGroup(&CH_IMAPSERVERFOLDERS, tr(MSG_CO_IMAP_USE_SERVER_FOLDERS)),
                  Child, Label2(tr(MSG_MA_TRASH)),
                  Child, PO_IMAPTRASH = FolderRequestPopupObject,
                    MUIA_FolderRequestPopup_ShowAccount, TRUE,
                  End,
                  Child, Label2(tr(MSG_MA_SPAM)),
                  Child, PO_IMAPJUNK = FolderRequestPopupObject,
                    MUIA_FolderRequestPopup_ShowAccount, TRUE,
                  End,
                  Child, Label2(tr(MSG_MA_ARCHIVE)),
                  Child, PO_IMAPARCHIVE = FolderRequestPopupObject,
                    MUIA_FolderRequestPopup_ShowAccount, TRUE,
                  End,
                  Child, HSpace(1),
                  Child, GR_IMAP_SSLCERTWARNINGS = VGroup,
                    Child, HSpace(0),
                  End,
                  Child, HVSpace,
                  Child, HVSpace,
                End,
              End,
            End,
          End,
        End,

        // Receive MailServer List (POP3)
            Child, HGroup,
              GroupSpacing(0),
              Child, VGroup,
                MUIA_HorizWeight, 30,

                Child, HBarT(tr(MSG_CO_POP_SERVERLIST)), End,

                Child, NListviewObject,
                  MUIA_CycleChain, TRUE,
                  MUIA_Weight,     65,
                  MUIA_NListview_NList, LV_POP3 = AccountListObject,
                  End,
                End,

                Child, VGroup, GroupFrameT(tr(MSG_CO_LOOKFEEL_TITLE_INFO)),
                  Child, ColGroup(2),
                    Child, Label2(tr(MSG_CO_SERVER_INFO_ACCOUNT)),
                    Child, TX_POP3_IDENTITIES = TextObject,
                      MUIA_Text_Contents, "",
                      MUIA_Text_SetMax, FALSE,
                      MUIA_Text_Copy, FALSE,
                    End,
                    Child, Label2(tr(MSG_CO_SERVER_INFO_PORT)),
                    Child, TX_POP3_PORT = TextObject,
                      MUIA_Text_Contents, "",
                      MUIA_Text_SetMax, FALSE,
                      MUIA_Text_Copy, FALSE,
                    End,
                    Child, Label2(tr(MSG_CO_SERVER_INFO_SECURITY)),
                    Child, TX_POP3_SECURITY = TextObject,
                      MUIA_Text_Contents, "",
                      MUIA_Text_SetMax, FALSE,
                      MUIA_Text_Copy, FALSE,
                    End,
                  End,
                End,

                Child, ColGroup(2),
                  MUIA_Group_Spacing, 1,
                  MUIA_Group_SameWidth, TRUE,
                  Child, BT_PADD = MakeButton(MUIX_B "+" MUIX_N),
                  Child, BT_PDEL = MakeButton(MUIX_B "-" MUIX_N),
                End,
              End,

              Child, NBalanceObject,
                MUIA_Balance_Quiet, TRUE,
              End,

              Child, VGroup,
                MUIA_HorizWeight, 70,
                Child, ScrollgroupObject,
                MUIA_Scrollgroup_FreeHoriz, FALSE,
                MUIA_Scrollgroup_AutoBars, TRUE,
                MUIA_Scrollgroup_Contents, GR_POP3_VIRTROOT = VGroupV,
                Child, ColGroup(2), GroupFrameT(tr(MSG_CO_POP_SERVERSETTINGS)),

                  Child, HSpace(1),
                  Child, MakeCheckGroup(&CH_POPENABLED, tr(MSG_CO_POPActive)),

                  Child, Label2(tr(MSG_CO_POP_DESC)),
                  Child, ST_POPDESC = MakeString(SIZE_LARGE, tr(MSG_CO_POP_DESC)),

                  Child, Label2(tr(MSG_CO_POP_SERVER)),
                  Child, ST_POPHOST = MakeString(SIZE_HOST, tr(MSG_CO_POP_SERVER)),

                  Child, Label2(tr(MSG_CO_POP_PORT)),
                  Child, HGroup,
                    Child, ST_POPPORT = BetterStringObject,
                      StringFrame,
                      MUIA_CycleChain,          TRUE,
                      MUIA_FixWidthTxt,         "00000",
                      MUIA_String_MaxLen,       5+1,
                      MUIA_String_AdvanceOnCR,  TRUE,
                      MUIA_String_Integer,      110,
                      MUIA_String_Accept,       "0123456789",
                      MUIA_ControlChar,         ShortCut(tr(MSG_CO_POP_PORT)),
                    End,
                    Child, Label2(tr(MSG_CO_POP_PORT_STANDARD)),
                    Child, LB_POPPORT = LLabel2("110"),
                    Child, HSpace(0),
                  End,

                  Child, HSpace(1),
                  Child, HBarT(tr(MSG_CO_POP_SECURITYAUTH)), End,

                  Child, Label2(tr(MSG_CO_POP_SECURITY)),
                  Child, CY_POPSECURE = MakeCycle(securePOP3Methods, tr(MSG_CO_POP_SECURITY)),

                  Child, Label2(tr(MSG_CO_POP_AUTH)),
                  Child, CY_POPAUTH = MakeCycle(pop3AuthMethods, tr(MSG_CO_POP_AUTH)),

                  Child, Label2(tr(MSG_CO_POPUserID)),
                  Child, ST_POPUSERID = MakeString(SIZE_USERID, tr(MSG_CO_POPUserID)),

                  Child, Label2(tr(MSG_CO_Password)),
                  Child, ST_PASSWD = MakePassString(tr(MSG_CO_Password)),
                  Child, HSpace(1),
                  Child, HGroup,
                    Child, HSpace(0),
                    Child, BT_POPTEST = MakeButton(tr(MSG_CO_POP3_TEST_CONNECTION_SETTINGS)),
                    Child, GR_POP3_SETUP = HGroup,
                      MUIA_ShowMe, FALSE,
                      Child, BT_POP3_APPLY = MakeButton(tr(MSG_CO_SETUP_WITHOUT_TEST)),
                    End,
                    Child, HSpace(0),
                  End,

                  Child, HSpace(1),
                  Child, HBarT(tr(MSG_CO_POP_MSGHANDLING)), End,

                  Child, Label2(tr(MSG_CO_PreSelect)),
                  Child, CY_PRESELECTION = MakeCycle(preselectionModes, tr(MSG_CO_PreSelect)),

                  Child, HSpace(1),
                  Child, MakeCheckGroup(&CH_DOWNLOADONSTARTUP, tr(MSG_CO_DOWNLOAD_ON_STARTUP)),

                  Child, HSpace(1),
                  Child, HGroup,
                    Child, CH_INTERVAL = MakeCheck(tr(MSG_CO_CheckMail)),
                    Child, Label2(tr(MSG_CO_CheckMail)),
                    Child, NM_INTERVAL = NumericbuttonObject,
                      MUIA_CycleChain,      TRUE,
                      MUIA_Numeric_Min,     1,
                      MUIA_Numeric_Max,     240,
                      MUIA_Numeric_Default, 5,
                    End,
                    Child, Label2(tr(MSG_CO_Minutes)),
                    Child, HSpace(0),
                  End,

                  Child, HSpace(1),
                  Child, HGroup,
                    Child, MakeCheckGroup(&CH_DLLARGE, tr(MSG_CO_DOWNLOAD_LARGE_MAILS1)),
                    Child, ST_WARNSIZE = MakeInteger(5, tr(MSG_CO_DOWNLOAD_LARGE_MAILS1)),
                    Child, LLabel(tr(MSG_CO_DOWNLOAD_LARGE_MAILS2)),
                    Child, HSpace(0),
                  End,

                  Child, HSpace(1),
                  Child, MakeCheckGroup(&CH_DELETE, tr(MSG_CO_DeleteServerMail)),

                  Child, HSpace(1),
                  Child, MakeCheckGroup(&CH_APPLYREMOTEFILTERS, tr(MSG_CO_APPLY_REMOTE_FILTERS)),

                  Child, HSpace(1),
                  Child, HBarT(tr(MSG_CO_POP_FOLDERS)), End,

                  Child, Label2(tr(MSG_CO_POP_INCOMINGFOLDER)),
                  Child, PO_POP_INCOMINGFOLDER = FolderRequestPopupObject, End,

                  Child, HSpace(1),
                  Child, HBarT(tr(MSG_CO_POP_NOTIFICATION)), End,

                  Child, HSpace(1),
                  Child, HGroup,
                    Child, CH_POP3_NOTIFY_REQ = MakeCheck(tr(MSG_CO_NotiReq)),
                    Child, LLabel(tr(MSG_CO_NotiReq)),
                    Child, HSpace(0),
                  End,

                  #if defined(__amigaos4__)
                  Child, HSpace(1),
                  Child, HGroup,
                    Child, CH_POP3_NOTIFY_OS41SYSTEM = MakeCheck(tr(MSG_CO_NOTIOS41SYSTEM)),
                    Child, LLabel(tr(MSG_CO_NOTIOS41SYSTEM)),
                    Child, HSpace(0),
                  End,
                  #endif // __amigaos4__

                  Child, HSpace(1),
                  Child, HGroup,
                    Child, CH_POP3_NOTIFY_SOUND = MakeCheck(tr(MSG_CO_NotiSound)),
                    Child, LLabel(tr(MSG_CO_NotiSound)),
                    Child, HGroup,
                      MUIA_Group_Spacing, 0,
                      Child, PO_POP3_NOTIFY_SOUND = PopaslObject,
                        MUIA_Popasl_Type, ASL_FileRequest,
                        MUIA_Popstring_String, ST_POP3_NOTIFY_SOUND = MakeString(SIZE_PATHFILE, ""),
                        MUIA_Popstring_Button, PopButton(MUII_PopFile),
                      End,
                      Child, BT_POP3_NOTIFY_SOUND = PopButton(MUII_TapePlay),
                    End,
                  End,

                  Child, HSpace(1),
                  Child, HGroup,
                    Child, CH_POP3_NOTIFY_CMD = MakeCheck(tr(MSG_CO_NotiCommand)),
                    Child, LLabel(tr(MSG_CO_NotiCommand)),
                    Child, PO_POP3_NOTIFY_CMD = PopaslObject,
                      MUIA_Popasl_Type, ASL_FileRequest,
                      MUIA_Popstring_String, ST_POP3_NOTIFY_CMD = MakeString(SIZE_COMMAND, ""),
                      MUIA_Popstring_Button, PopButton(MUII_PopFile),
                    End,
                  End,

                  Child, HSpace(1),
                  Child, GR_POP3_SSLCERTWARNINGS = VGroup,
                    Child, HSpace(0),
                  End,

                  Child, HVSpace,
                  Child, HVSpace,

                End,
              End,
            End,
          End,
        End,

          // Send MailServer List (SMTP)
          Child, HGroup,
                GroupSpacing(0),
                Child, VGroup,
                  MUIA_HorizWeight, 30,

                  Child, HBarT(tr(MSG_CO_SMTP_SERVERLIST)), End,

                  Child, NListviewObject,
                    MUIA_CycleChain, TRUE,
                    MUIA_Weight,     65,
                    MUIA_NListview_NList, LV_SMTP = AccountListObject,
                    End,
                  End,

                  Child, VGroup, GroupFrameT(tr(MSG_CO_LOOKFEEL_TITLE_INFO)),
                    Child, ColGroup(2),
                      Child, Label2(tr(MSG_CO_SERVER_INFO_ACCOUNT)),
                      Child, TX_SMTP_IDENTITIES = TextObject,
                        MUIA_Text_Contents, "",
                        MUIA_Text_SetMax, FALSE,
                        MUIA_Text_Copy, FALSE,
                      End,
                      Child, Label2(tr(MSG_CO_SERVER_INFO_PORT)),
                      Child, TX_SMTP_PORT = TextObject,
                        MUIA_Text_Contents, "",
                        MUIA_Text_SetMax, FALSE,
                        MUIA_Text_Copy, FALSE,
                      End,
                      Child, Label2(tr(MSG_CO_SERVER_INFO_SECURITY)),
                      Child, TX_SMTP_SECURITY = TextObject,
                        MUIA_Text_Contents, "",
                        MUIA_Text_SetMax, FALSE,
                        MUIA_Text_Copy, FALSE,
                      End,
                    End,
                  End,

                  Child, ColGroup(2),
                    MUIA_Group_Spacing, 1,
                    MUIA_Group_SameWidth, TRUE,
                    Child, BT_SADD = MakeButton(MUIX_B "+" MUIX_N),
                    Child, BT_SDEL = MakeButton(MUIX_B "-" MUIX_N),
                  End,
                End,

                Child, NBalanceObject,
                  MUIA_Balance_Quiet, TRUE,
                End,

                Child, VGroup,
                  MUIA_HorizWeight, 70,
                  Child, ScrollgroupObject,
                  MUIA_Scrollgroup_FreeHoriz, FALSE,
                  MUIA_Scrollgroup_AutoBars, TRUE,
                  MUIA_Scrollgroup_Contents, GR_SMTP_VIRTROOT = VGroupV,
                  Child, ColGroup(2), GroupFrameT(tr(MSG_CO_SMTP_SERVERSETTINGS)),

                    Child, HSpace(1),
                    Child, MakeCheckGroup(&CH_SMTPENABLED, tr(MSG_CO_SMTP_ACTIVE)),

                    Child, Label2(tr(MSG_CO_SMTP_DESC)),
                    Child, ST_SMTPDESC = MakeString(SIZE_LARGE, tr(MSG_CO_SMTP_DESC)),

                    Child, Label2(tr(MSG_CO_SMTP_SERVER)),
                    Child, ST_SMTPHOST = MakeString(SIZE_HOST, tr(MSG_CO_SMTP_SERVER)),

                    Child, Label2(tr(MSG_CO_SMTP_PORT)),
                    Child, HGroup,
                      Child, ST_SMTPPORT = BetterStringObject,
                        StringFrame,
                        MUIA_CycleChain,          TRUE,
                        MUIA_FixWidthTxt,         "00000",
                        MUIA_String_MaxLen,       5+1,
                        MUIA_String_AdvanceOnCR,  TRUE,
                        MUIA_String_Integer,      25,
                        MUIA_String_Accept,       "0123456789",
                        MUIA_ControlChar,         ShortCut(tr(MSG_CO_SMTP_PORT)),
                      End,
                      Child, Label2(tr(MSG_CO_SMTP_PORT_STANDARD)),
                      // same look as LLabel2(), but wide enough for "587", because
                      // MUI does not resize the object when the text changes
                      Child, LB_SMTPPORT = TextObject,
                        MUIA_Frame,              MUIV_Frame_String,
                        MUIA_FramePhantomHoriz,  TRUE,
                        MUIA_FixWidthTxt,        "000",
                        MUIA_Text_Contents,      "25",
                      End,
                      Child, HSpace(0),
                    End,

                    Child, HSpace(1),
                    Child, HBarT(tr(MSG_CO_SMTP_SECURITYAUTH)), End,

                    Child, Label2(tr(MSG_CO_SMTP_SECURITY)),
                    Child, CY_SMTPSECURE = MakeCycle(secureSMTPMethods, tr(MSG_CO_SMTP_SECURITY)),

                    Child, Label2(tr(MSG_CO_SMTP_AUTH)),
                    Child, CY_SMTPAUTH = MakeCycle(smtpAuthMethods, tr(MSG_CO_SMTP_AUTH)),

                    Child, Label2(tr(MSG_CO_SMTPUser)),
                    Child, ST_SMTPAUTHUSER = MakeString(SIZE_USERID, tr(MSG_CO_SMTPUser)),

                    Child, Label2(tr(MSG_CO_SMTPPass)),
                    Child, ST_SMTPAUTHPASS = MakePassString(tr(MSG_CO_SMTPPass)),

                    Child, HSpace(1),
                    Child, HGroup,
                      Child, HSpace(0),
                      Child, BT_SMTPTEST = MakeButton(tr(MSG_CO_SMTP_TEST_CONNECTION_SETTINGS)),
                      Child, GR_SMTP_SETUP = HGroup,
                        MUIA_ShowMe, FALSE,
                        Child, BT_SMTP_APPLY = MakeButton(tr(MSG_CO_SETUP_WITHOUT_TEST)),
                      End,
                      Child, HSpace(0),
                    End,

                    Child, HSpace(1),
                    Child, HBarT(tr(MSG_CO_SMTP_OPTIONS)), End,

                    Child, HSpace(1),
                    Child, HGroup,
                      Child, CH_SMTP8BIT = MakeCheck(tr(MSG_CO_Allow8bit)),
                      Child, LLabel1(tr(MSG_CO_Allow8bit)),
                      Child, HSpace(0),
                    End,

                    Child, HSpace(1),
                    Child, GR_SMTP_SSLCERTWARNINGS = VGroup,
                      Child, HSpace(0),
                    End,

                    Child, HVSpace,
                    Child, HVSpace,

                  End,
                  End,
                End,
                End,
          End,

    End,
  TAG_MORE, inittags(msg))) != NULL)
  {
    GETDATA;

    data->RG_SERVER_TABS =            RG_SERVER_TABS;
    data->BT_POP3_APPLY =             BT_POP3_APPLY;
    data->BT_IMAP_APPLY =             BT_IMAP_APPLY;
    data->BT_SMTP_APPLY =             BT_SMTP_APPLY;
    data->GR_POP3_SETUP =             GR_POP3_SETUP;
    data->GR_IMAP_SETUP =             GR_IMAP_SETUP;
    data->GR_IMAP_TEST_HINT =         GR_IMAP_TEST_HINT;
    data->GR_SMTP_SETUP =             GR_SMTP_SETUP;
    data->setupIdentity =           NULL;
    data->setupSMTP =               FALSE;
    data->guidedPOPTest =           NULL;
    data->guidedIMAPTest =          NULL;
    data->guidedSMTPTest =          NULL;
    data->guidedPOPServer =         NULL;
    data->guidedIMAPServer =        NULL;
    data->guidedSMTPServer =        NULL;
    data->activeIMAPPreview =       NULL;
    data->imapPreviews =            NULL;
    data->pendingSMTPFocus =        NULL;
    data->smtpFocusRetries =        0;
    set(BT_POP3_APPLY, MUIA_HorizWeight, 0);
    set(BT_IMAP_APPLY, MUIA_HorizWeight, 0);
    set(BT_SMTP_APPLY, MUIA_HorizWeight, 0);
    data->GR_POP3_VIRTROOT =          GR_POP3_VIRTROOT;
    data->LV_POP3 =                   LV_POP3;
    data->TX_POP3_IDENTITIES =        TX_POP3_IDENTITIES;
    data->TX_POP3_PORT =              TX_POP3_PORT;
    data->TX_POP3_SECURITY =          TX_POP3_SECURITY;
    data->BT_PADD =                   BT_PADD;
    data->BT_PDEL =                   BT_PDEL;
    data->CH_POPENABLED =             CH_POPENABLED;
    data->ST_POPDESC =                ST_POPDESC;
    data->ST_POPHOST =                ST_POPHOST;
    data->ST_POPPORT =                ST_POPPORT;
    data->LB_POPPORT =                LB_POPPORT;
    data->BT_POPTEST =                BT_POPTEST;
    data->CY_POPSECURE =              CY_POPSECURE;
    data->CY_POPAUTH =                CY_POPAUTH;
    data->ST_POPUSERID =              ST_POPUSERID;
    data->ST_PASSWD =                 ST_PASSWD;
    data->CY_PRESELECTION =           CY_PRESELECTION;
    data->CH_DOWNLOADONSTARTUP =      CH_DOWNLOADONSTARTUP;
    data->CH_INTERVAL =               CH_INTERVAL;
    data->NM_INTERVAL =               NM_INTERVAL;
    data->CH_DLLARGE =                CH_DLLARGE;
    data->ST_WARNSIZE =               ST_WARNSIZE;
    data->CH_DELETE =                 CH_DELETE;
    data->CH_APPLYREMOTEFILTERS =     CH_APPLYREMOTEFILTERS;
    data->CH_POP3_NOTIFY_REQ =        CH_POP3_NOTIFY_REQ;
    data->CH_POP3_NOTIFY_SOUND =      CH_POP3_NOTIFY_SOUND;
    data->PO_POP3_NOTIFY_SOUND =      PO_POP3_NOTIFY_SOUND;
    data->ST_POP3_NOTIFY_SOUND =      ST_POP3_NOTIFY_SOUND;
    data->BT_POP3_NOTIFY_SOUND =      BT_POP3_NOTIFY_SOUND;
    data->CH_POP3_NOTIFY_CMD =        CH_POP3_NOTIFY_CMD;
    data->PO_POP3_NOTIFY_CMD =        PO_POP3_NOTIFY_CMD;
    data->ST_POP3_NOTIFY_CMD =        ST_POP3_NOTIFY_CMD;
    data->GR_SMTP_VIRTROOT =          GR_SMTP_VIRTROOT;
    data->LV_SMTP =                   LV_SMTP;
    data->TX_SMTP_IDENTITIES =        TX_SMTP_IDENTITIES;
    data->TX_SMTP_PORT =              TX_SMTP_PORT;
    data->TX_SMTP_SECURITY =          TX_SMTP_SECURITY;
    data->GR_IMAP_VIRTROOT =          GR_IMAP_VIRTROOT;
    data->LV_IMAP =                   LV_IMAP;
    data->TX_IMAP_IDENTITIES =        TX_IMAP_IDENTITIES;
    data->TX_IMAP_PORT =              TX_IMAP_PORT;
    data->TX_IMAP_SECURITY =          TX_IMAP_SECURITY;
    data->BT_IADD =                   BT_IADD;
    data->BT_IDEL =                   BT_IDEL;
    data->CH_IMAPENABLED =            CH_IMAPENABLED;
    data->ST_IMAPDESC =               ST_IMAPDESC;
    data->ST_IMAPHOST =               ST_IMAPHOST;
    data->ST_IMAPPORT =               ST_IMAPPORT;
    data->LB_IMAPPORT =               LB_IMAPPORT;
    data->BT_IMAPTEST =               BT_IMAPTEST;
    data->CY_IMAPSECURE =             CY_IMAPSECURE;
    data->ST_IMAPUSER =               ST_IMAPUSER;
    data->ST_IMAPPASS =               ST_IMAPPASS;
    data->CH_IMAPINTERVAL =           CH_IMAPINTERVAL;
    data->CH_IMAPIDLE =               CH_IMAPIDLE;
    data->CH_IMAP_NOTIFY_REQ = CH_IMAP_NOTIFY_REQ;
    data->CH_IMAP_NOTIFY_SOUND = CH_IMAP_NOTIFY_SOUND;
    data->PO_IMAP_NOTIFY_SOUND = PO_IMAP_NOTIFY_SOUND;
    data->ST_IMAP_NOTIFY_SOUND = ST_IMAP_NOTIFY_SOUND;
    data->BT_IMAP_NOTIFY_SOUND = BT_IMAP_NOTIFY_SOUND;
    data->CH_IMAP_NOTIFY_CMD = CH_IMAP_NOTIFY_CMD;
    data->PO_IMAP_NOTIFY_CMD = PO_IMAP_NOTIFY_CMD;
    data->ST_IMAP_NOTIFY_CMD = ST_IMAP_NOTIFY_CMD;
    data->CH_IMAPSERVERFOLDERS =      CH_IMAPSERVERFOLDERS;
    data->PO_IMAPTRASH =              PO_IMAPTRASH;
    data->PO_IMAPJUNK =               PO_IMAPJUNK;
    data->PO_IMAPARCHIVE =            PO_IMAPARCHIVE;
    data->NM_IMAPINTERVAL =           NM_IMAPINTERVAL;
    data->GR_IMAP_SSLCERTWARNINGS =   GR_IMAP_SSLCERTWARNINGS;
    data->BT_SADD =                   BT_SADD;
    data->BT_SDEL =                   BT_SDEL;
    data->CH_SMTPENABLED =            CH_SMTPENABLED;
    data->ST_SMTPDESC =               ST_SMTPDESC;
    data->ST_SMTPHOST =               ST_SMTPHOST;
    data->ST_SMTPPORT =               ST_SMTPPORT;
    data->LB_SMTPPORT =               LB_SMTPPORT;
    data->BT_SMTPTEST =               BT_SMTPTEST;
    data->CY_SMTPSECURE =             CY_SMTPSECURE;
    data->CY_SMTPAUTH =               CY_SMTPAUTH;
    data->ST_SMTPAUTHUSER =           ST_SMTPAUTHUSER;
    data->ST_SMTPAUTHPASS =           ST_SMTPAUTHPASS;
    data->CH_SMTP8BIT =               CH_SMTP8BIT;
    data->PO_POP_INCOMINGFOLDER =     PO_POP_INCOMINGFOLDER;
    #if defined(__amigaos4__)
    data->CH_POP3_NOTIFY_OS41SYSTEM = CH_POP3_NOTIFY_OS41SYSTEM;
    data->CH_IMAP_NOTIFY_OS41SYSTEM = CH_IMAP_NOTIFY_OS41SYSTEM;
    #endif // __amigaos4__
    data->GR_POP3_SSLCERTWARNINGS =   GR_POP3_SSLCERTWARNINGS;
    data->GR_SMTP_SSLCERTWARNINGS =   GR_SMTP_SSLCERTWARNINGS;

    SetHelp(ST_SMTPDESC,               MSG_HELP_CO_ST_SMTPDESC);
    SetHelp(ST_SMTPHOST,               MSG_HELP_CO_ST_SMTPHOST);
    SetHelp(ST_SMTPPORT,               MSG_HELP_CO_ST_SMTPPORT);
    SetHelp(BT_SMTPTEST,               MSG_HELP_CO_BT_SMTPTEST);
    SetHelp(CH_SMTP8BIT,               MSG_HELP_CO_CH_SMTP8BIT);
    SetHelp(ST_SMTPAUTHUSER,           MSG_HELP_CO_ST_SMTPAUTHUSER);
    SetHelp(ST_SMTPAUTHPASS,           MSG_HELP_CO_ST_SMTPAUTHPASS);
    SetHelp(CY_SMTPAUTH,               MSG_HELP_CO_CY_SMTPAUTHMETHOD);
    SetHelp(LV_POP3,                   MSG_HELP_CO_LV_POP3);
    SetHelp(BT_PADD,                   MSG_HELP_CO_BT_PADD);
    SetHelp(BT_PDEL,                   MSG_HELP_CO_BT_PDEL);
    SetHelp(ST_POPDESC,                MSG_HELP_CO_ST_POPDESC);
    SetHelp(ST_POPHOST,                MSG_HELP_CO_ST_POPHOST);
    SetHelp(ST_POPPORT,                MSG_HELP_CO_ST_POPPORT);
    SetHelp(BT_POPTEST,                MSG_HELP_CO_BT_POPTEST);
    SetHelp(ST_POPUSERID,              MSG_HELP_CO_ST_POPUSERID);
    SetHelp(ST_PASSWD,                 MSG_HELP_CO_ST_PASSWD);
    SetHelp(CH_DELETE,                 MSG_HELP_CO_CH_DELETE);
    SetHelp(CY_POPAUTH,                MSG_HELP_CO_CY_POPAUTH);
    SetHelp(CH_POPENABLED,             MSG_HELP_CO_CH_POPENABLED);
    SetHelp(CH_DOWNLOADONSTARTUP,      MSG_HELP_CO_CH_DOWNLOAD_ON_STARTUP );
    SetHelp(CH_INTERVAL,               MSG_HELP_CO_ST_INTERVAL);
    SetHelp(NM_INTERVAL,               MSG_HELP_CO_ST_INTERVAL);
    SetHelp(CH_IMAPINTERVAL,           MSG_HELP_CO_ST_INTERVAL);
    SetHelp(NM_IMAPINTERVAL,           MSG_HELP_CO_ST_INTERVAL);
    SetHelp(CH_DLLARGE,                MSG_HELP_CO_CH_DLLARGE);
    SetHelp(ST_WARNSIZE,               MSG_HELP_CO_ST_WARNSIZE);
    SetHelp(CH_APPLYREMOTEFILTERS,     MSG_HELP_CO_CH_APPLY_REMOTE_FILTERS );
    SetHelp(CY_SMTPSECURE,             MSG_HELP_CO_CY_SMTPSECURE);
    SetHelp(CY_POPSECURE,              MSG_HELP_CO_CY_POPSECURE);
    SetHelp(CY_PRESELECTION,           MSG_HELP_CO_CY_MSGSELECT);
    SetHelp(CH_POP3_NOTIFY_REQ,        MSG_HELP_CO_CH_NOTIREQ);
    SetHelp(CH_POP3_NOTIFY_SOUND,      MSG_HELP_CO_CH_NOTISOUND);
    SetHelp(CH_POP3_NOTIFY_CMD,        MSG_HELP_CO_CH_NOTICMD);
    SetHelp(ST_POP3_NOTIFY_CMD,        MSG_HELP_CO_ST_NOTICMD);
    SetHelp(ST_POP3_NOTIFY_SOUND,      MSG_HELP_CO_ST_NOTISOUND);
    SetHelp(PO_POP_INCOMINGFOLDER,     MSG_HELP_CO_PO_POP_INCOMINGFOLDER);
    #if defined(__amigaos4__)
    SetHelp(CH_POP3_NOTIFY_OS41SYSTEM, MSG_HELP_CO_CH_NOTIOS41SYSTEM);
    #endif // __amigaos4__

    DoMethod(LV_POP3,                   MUIM_Notify, MUIA_NList_Active,     MUIV_EveryTime, obj, 1, METHOD(POP3ToGUI));
    DoMethod(ST_POPDESC,                MUIM_Notify, MUIA_String_Contents,  MUIV_EveryTime, obj, 1, METHOD(GUIToPOP3));
    DoMethod(ST_POPHOST,                MUIM_Notify, MUIA_String_Contents,  MUIV_EveryTime, obj, 1, METHOD(GUIToPOP3));
    DoMethod(ST_POPPORT,                MUIM_Notify, MUIA_String_Contents,  MUIV_EveryTime, obj, 1, METHOD(GUIToPOP3));
    DoMethod(BT_POPTEST,                MUIM_Notify, MUIA_Pressed,          FALSE,          obj, 1, METHOD(TestPOP3Connection));
    DoMethod(ST_POPUSERID,              MUIM_Notify, MUIA_String_Contents,  MUIV_EveryTime, obj, 1, METHOD(GUIToPOP3));
    DoMethod(ST_PASSWD,                 MUIM_Notify, MUIA_String_Contents,  MUIV_EveryTime, obj, 1, METHOD(GUIToPOP3));
    DoMethod(CH_POPENABLED,             MUIM_Notify, MUIA_Selected,         MUIV_EveryTime, obj, 1, METHOD(GUIToPOP3));
    DoMethod(CY_POPAUTH,                MUIM_Notify, MUIA_Cycle_Active,     MUIV_EveryTime, obj, 1, METHOD(GUIToPOP3));
    DoMethod(CH_DELETE,                 MUIM_Notify, MUIA_Selected,         MUIV_EveryTime, obj, 1, METHOD(GUIToPOP3));
    DoMethod(CH_DOWNLOADONSTARTUP,      MUIM_Notify, MUIA_Selected,         MUIV_EveryTime, obj, 1, METHOD(GUIToPOP3));
    DoMethod(CH_INTERVAL,               MUIM_Notify, MUIA_Selected,         MUIV_EveryTime, obj, 1, METHOD(GUIToPOP3));
    DoMethod(NM_INTERVAL,               MUIM_Notify, MUIA_Numeric_Value,    MUIV_EveryTime, obj, 1, METHOD(GUIToPOP3));
    DoMethod(CH_DLLARGE,                MUIM_Notify, MUIA_Selected,         MUIV_EveryTime, obj, 1, METHOD(GUIToPOP3));
    DoMethod(ST_WARNSIZE,               MUIM_Notify, MUIA_String_Contents,  MUIV_EveryTime, obj, 1, METHOD(GUIToPOP3));
    DoMethod(CH_APPLYREMOTEFILTERS,     MUIM_Notify, MUIA_Selected,         MUIV_EveryTime, obj, 1, METHOD(GUIToPOP3));
    DoMethod(CY_PRESELECTION,           MUIM_Notify, MUIA_Cycle_Active,     MUIV_EveryTime, obj, 1, METHOD(GUIToPOP3));
    DoMethod(BT_PADD,                   MUIM_Notify, MUIA_Pressed,          FALSE,          obj, 2, METHOD(AddIncomingAccount), MST_POP3);
    DoMethod(BT_PDEL,                   MUIM_Notify, MUIA_Pressed,          FALSE,          obj, 1, METHOD(DeletePOP3Entry));
    DoMethod(CY_POPSECURE,              MUIM_Notify, MUIA_Cycle_Active,     MUIV_EveryTime, obj, 1, METHOD(GUIToPOP3));
    DoMethod(CH_POP3_NOTIFY_REQ,        MUIM_Notify, MUIA_Selected,         MUIV_EveryTime, obj, 1, METHOD(GUIToPOP3));
    #if defined(__amigaos4__)
    DoMethod(CH_POP3_NOTIFY_OS41SYSTEM, MUIM_Notify, MUIA_Selected,         MUIV_EveryTime, obj, 1, METHOD(GUIToPOP3));
    #endif // __amigaos4__
    DoMethod(CH_POP3_NOTIFY_CMD,        MUIM_Notify, MUIA_Selected,         MUIV_EveryTime, obj, 1, METHOD(GUIToPOP3));
    DoMethod(ST_POP3_NOTIFY_CMD,        MUIM_Notify, MUIA_String_Contents,  MUIV_EveryTime, obj, 1, METHOD(GUIToPOP3));
    DoMethod(CH_POP3_NOTIFY_SOUND,      MUIM_Notify, MUIA_Selected,         MUIV_EveryTime, obj, 1, METHOD(GUIToPOP3));
    DoMethod(ST_POP3_NOTIFY_SOUND,      MUIM_Notify, MUIA_String_Contents,  MUIV_EveryTime, obj, 1, METHOD(GUIToPOP3));
    DoMethod(PO_POP_INCOMINGFOLDER,     MUIM_Notify, MUIA_FolderRequestPopup_FolderChanged, MUIV_EveryTime, obj, 1, METHOD(GUIToPOP3));

    DoMethod(LV_IMAP,                   MUIM_Notify, MUIA_NList_Active,     MUIV_EveryTime, obj, 1, METHOD(IMAPToGUI));
    DoMethod(ST_IMAPDESC,               MUIM_Notify, MUIA_String_Contents,  MUIV_EveryTime, obj, 1, METHOD(GUIToIMAP));
    DoMethod(ST_IMAPHOST,               MUIM_Notify, MUIA_String_Contents,  MUIV_EveryTime, obj, 1, METHOD(GUIToIMAP));
    DoMethod(ST_IMAPPORT,               MUIM_Notify, MUIA_String_Contents,  MUIV_EveryTime, obj, 1, METHOD(GUIToIMAP));
    DoMethod(ST_IMAPUSER,               MUIM_Notify, MUIA_String_Contents,  MUIV_EveryTime, obj, 1, METHOD(GUIToIMAP));
    DoMethod(ST_IMAPPASS,               MUIM_Notify, MUIA_String_Contents,  MUIV_EveryTime, obj, 1, METHOD(GUIToIMAP));
    DoMethod(CH_IMAPENABLED,            MUIM_Notify, MUIA_Selected,         MUIV_EveryTime, obj, 1, METHOD(GUIToIMAP));
    DoMethod(CH_IMAPINTERVAL,           MUIM_Notify, MUIA_Selected,         MUIV_EveryTime, obj, 1, METHOD(GUIToIMAP));
    DoMethod(CH_IMAPIDLE,               MUIM_Notify, MUIA_Selected,         MUIV_EveryTime, obj, 1, METHOD(GUIToIMAP));
    DoMethod(CH_IMAP_NOTIFY_REQ, MUIM_Notify, MUIA_Selected, MUIV_EveryTime, obj, 1, METHOD(GUIToIMAP));
    DoMethod(CH_IMAP_NOTIFY_SOUND, MUIM_Notify, MUIA_Selected, MUIV_EveryTime, obj, 1, METHOD(GUIToIMAP));
    DoMethod(ST_IMAP_NOTIFY_SOUND, MUIM_Notify, MUIA_String_Contents, MUIV_EveryTime, obj, 1, METHOD(GUIToIMAP));
    DoMethod(CH_IMAP_NOTIFY_CMD, MUIM_Notify, MUIA_Selected, MUIV_EveryTime, obj, 1, METHOD(GUIToIMAP));
    DoMethod(ST_IMAP_NOTIFY_CMD, MUIM_Notify, MUIA_String_Contents, MUIV_EveryTime, obj, 1, METHOD(GUIToIMAP));
    #if defined(__amigaos4__)
    DoMethod(CH_IMAP_NOTIFY_OS41SYSTEM, MUIM_Notify, MUIA_Selected, MUIV_EveryTime, obj, 1, METHOD(GUIToIMAP));
    #endif
    DoMethod(BT_IMAP_NOTIFY_SOUND, MUIM_Notify, MUIA_Pressed, FALSE, obj, 2, METHOD(PlaySound), ST_IMAP_NOTIFY_SOUND);
    DoMethod(PO_IMAPTRASH, MUIM_Notify, MUIA_FolderRequestPopup_FolderChanged, MUIV_EveryTime, obj, 2, METHOD(IMAPFolderChanged), 0);
    DoMethod(PO_IMAPJUNK, MUIM_Notify, MUIA_FolderRequestPopup_FolderChanged, MUIV_EveryTime, obj, 2, METHOD(IMAPFolderChanged), 1);
    DoMethod(PO_IMAPARCHIVE, MUIM_Notify, MUIA_FolderRequestPopup_FolderChanged, MUIV_EveryTime, obj, 2, METHOD(IMAPFolderChanged), 2);
    DoMethod(CH_IMAPSERVERFOLDERS, MUIM_Notify, MUIA_Selected, MUIV_EveryTime, obj, 1, METHOD(IMAPServerFoldersChanged));
    DoMethod(NM_IMAPINTERVAL,           MUIM_Notify, MUIA_Numeric_Value,    MUIV_EveryTime, obj, 1, METHOD(GUIToIMAP));
    DoMethod(CY_IMAPSECURE,             MUIM_Notify, MUIA_Cycle_Active,     MUIV_EveryTime, obj, 1, METHOD(GUIToIMAP));
    DoMethod(BT_IMAPTEST,               MUIM_Notify, MUIA_Pressed,          FALSE,          obj, 1, METHOD(TestIMAPConnection));
    DoMethod(BT_IADD,                   MUIM_Notify, MUIA_Pressed,          FALSE,          obj, 2, METHOD(AddIncomingAccount), MST_IMAP);
    DoMethod(BT_IDEL,                   MUIM_Notify, MUIA_Pressed,          FALSE,          obj, 1, METHOD(DeleteIMAPEntry));

    // connect SMTP related stuff to the corresponding Hooks
    DoMethod(LV_SMTP,               MUIM_Notify, MUIA_NList_Active,     MUIV_EveryTime, obj, 1, METHOD(SMTPToGUI));
    DoMethod(ST_SMTPDESC,           MUIM_Notify, MUIA_String_Contents,  MUIV_EveryTime, obj, 1, METHOD(GUIToSMTP));
    DoMethod(ST_SMTPHOST,           MUIM_Notify, MUIA_String_Contents,  MUIV_EveryTime, obj, 1, METHOD(GUIToSMTP));
    DoMethod(ST_SMTPPORT,           MUIM_Notify, MUIA_String_Contents,  MUIV_EveryTime, obj, 1, METHOD(GUIToSMTP));
    DoMethod(BT_SMTPTEST,           MUIM_Notify, MUIA_Pressed,          FALSE,          obj, 1, METHOD(TestSMTPConnection));
    DoMethod(ST_SMTPAUTHUSER,       MUIM_Notify, MUIA_String_Contents,  MUIV_EveryTime, obj, 1, METHOD(GUIToSMTP));
    DoMethod(ST_SMTPAUTHPASS,       MUIM_Notify, MUIA_String_Contents,  MUIV_EveryTime, obj, 1, METHOD(GUIToSMTP));
    DoMethod(CH_SMTPENABLED,        MUIM_Notify, MUIA_Selected,         MUIV_EveryTime, obj, 1, METHOD(GUIToSMTP));
    DoMethod(CY_SMTPAUTH,           MUIM_Notify, MUIA_Cycle_Active,     MUIV_EveryTime, obj, 1, METHOD(GUIToSMTP));
    DoMethod(CH_SMTP8BIT,           MUIM_Notify, MUIA_Selected,         MUIV_EveryTime, obj, 1, METHOD(GUIToSMTP));
    DoMethod(BT_SADD,               MUIM_Notify, MUIA_Pressed,          FALSE,          obj, 1, METHOD(AddSMTPEntry));
    DoMethod(BT_SDEL,               MUIM_Notify, MUIA_Pressed,          FALSE,          obj, 1, METHOD(DeleteSMTPEntry));
    DoMethod(CY_SMTPSECURE,         MUIM_Notify, MUIA_Cycle_Active,     MUIV_EveryTime, obj, 1, METHOD(GUIToSMTP));

    DoMethod(BT_POP3_APPLY, MUIM_Notify, MUIA_Pressed, FALSE, obj, 3, METHOD(ApplyIncomingSetup), MST_POP3, FALSE);
    DoMethod(BT_IMAP_APPLY, MUIM_Notify, MUIA_Pressed, FALSE, obj, 3, METHOD(ApplyIncomingSetup), MST_IMAP, FALSE);
    DoMethod(BT_SMTP_APPLY, MUIM_Notify, MUIA_Pressed, FALSE, obj, 2, METHOD(ApplySMTPSetup), FALSE);

    set(BT_POP3_NOTIFY_SOUND, MUIA_CycleChain, TRUE);
    DoMethod(BT_POP3_NOTIFY_SOUND, MUIM_Notify, MUIA_Pressed, FALSE, obj, 2, METHOD(PlaySound), ST_POP3_NOTIFY_SOUND);
  }

  RETURN((IPTR)obj);
  return (IPTR)obj;
}

///
/// OVERLOAD(MUIM_Setup)
OVERLOAD(MUIM_Setup)
{
  GETDATA;
  IPTR result = DoSuperMethodA(cl, obj, msg);

  if(result != 0)
  {
    data->resizeHandler.ehn_Class = cl;
    data->resizeHandler.ehn_Object = obj;
    data->resizeHandler.ehn_Events = IDCMP_NEWSIZE | IDCMP_INTUITICKS | IDCMP_RAWKEY | IDCMP_MOUSEBUTTONS;
    data->resizeHandler.ehn_Flags = MUI_EHF_GUIMODE;
    data->resizeHandler.ehn_Priority = -1;
    DoMethod(_win(obj), MUIM_Window_AddEventHandler, &data->resizeHandler);
    D(DBF_GUI, "SMTP setup focus: resize handler installed");
  }
  return result;
}

///
/// OVERLOAD(MUIM_Cleanup)
OVERLOAD(MUIM_Cleanup)
{
  GETDATA;

  data->pendingSMTPFocus = NULL;
  D(DBF_GUI, "SMTP setup focus: cleanup clears pending focus");
  DoMethod(_win(obj), MUIM_Window_RemEventHandler, &data->resizeHandler);
  return DoSuperMethodA(cl, obj, msg);
}

///
/// OVERLOAD(MUIM_HandleEvent)
OVERLOAD(MUIM_HandleEvent)
{
  GETDATA;
  struct MUIP_HandleEvent *event = (struct MUIP_HandleEvent *)msg;

  if(event->imsg != NULL && data->pendingSMTPFocus != NULL)
  {
    if(event->imsg->Class == IDCMP_RAWKEY || event->imsg->Class == IDCMP_MOUSEBUTTONS)
    {
      D(DBF_GUI, "SMTP setup focus: user input cancels retry");
      data->pendingSMTPFocus = NULL;
    }
    else if(event->imsg->Class == IDCMP_INTUITICKS || event->imsg->Class == IDCMP_NEWSIZE)
    {
      if(data->smtpFocusRetries < 20)
      {
        data->smtpFocusRetries++;
        DoMethod(_app(obj), MUIM_Application_PushMethod, obj, 2, METHOD(FocusSetupSMTP), data->pendingSMTPFocus);
      }
      else
      {
        D(DBF_GUI, "SMTP setup focus: retries exhausted");
        data->pendingSMTPFocus = NULL;
      }
    }
  }
  return 0;
}

///
/// OVERLOAD(MUIM_ConfigPage_ConfigToGUI)
OVERLOAD(MUIM_ConfigPage_ConfigToGUI)
{
  GETDATA;
  int numPOP = 0;
  int numIMAP = 0;
  int numSMTP = 0;
  struct MailServerNode *msn;

  ENTER();

  data->setupIdentity = NULL;
  data->setupSMTP = FALSE;
  data->pendingSMTPFocus = NULL;
  data->guidedPOPTest = NULL;
  data->guidedIMAPTest = NULL;
  data->guidedSMTPTest = NULL;
  data->guidedPOPServer = NULL;
  data->guidedIMAPServer = NULL;
  data->guidedSMTPServer = NULL;
  set(data->GR_SMTP_SETUP, MUIA_ShowMe, FALSE);

  // clear the lists first
  set(data->LV_POP3, MUIA_NList_Quiet, TRUE);
  DoMethod(data->LV_POP3, MUIM_NList_Clear);
  set(data->LV_IMAP, MUIA_NList_Quiet, TRUE);
  DoMethod(data->LV_IMAP, MUIM_NList_Clear);
  set(data->LV_SMTP, MUIA_NList_Quiet, TRUE);
  DoMethod(data->LV_SMTP, MUIM_NList_Clear);

  // we iterate through our mail server list and make sure to populate
  // out NList object correctly.
  IterateList(&CE->pop3ServerList, struct MailServerNode *, msn)
  {
    DoMethod(data->LV_POP3, MUIM_NList_InsertSingle, msn, MUIV_NList_Insert_Bottom);
    numPOP++;
  }
  IterateList(&CE->smtpServerList, struct MailServerNode *, msn)
  {
    DoMethod(data->LV_SMTP, MUIM_NList_InsertSingle, msn, MUIV_NList_Insert_Bottom);
    numSMTP++;
  }
  IterateList(&CE->imapServerList, struct MailServerNode *, msn)
  {
    DoMethod(data->LV_IMAP, MUIM_NList_InsertSingle, msn, MUIV_NList_Insert_Bottom);
    numIMAP++;
  }

  // make sure the first entry is selected per default
  xset(data->LV_POP3, MUIA_NList_Quiet, FALSE,
                      MUIA_NList_Active, MUIV_NList_Active_Top);
  xset(data->LV_IMAP, MUIA_NList_Quiet, FALSE,
                      MUIA_NList_Active, MUIV_NList_Active_Top);
  xset(data->LV_SMTP, MUIA_NList_Quiet, FALSE,
                      MUIA_NList_Active, MUIV_NList_Active_Top);
  DoMethod(obj, METHOD(POP3ToGUI));
  DoMethod(obj, METHOD(IMAPToGUI));
  DoMethod(obj, METHOD(SMTPToGUI));
  DoMethod(obj, METHOD(RefreshIncomingSetup));

  // set the enabled stated of the del button according to the number of available accounts
  set(data->BT_PDEL, MUIA_Disabled, numPOP == 0);
  set(data->BT_IDEL, MUIA_Disabled, numIMAP == 0);
  set(data->BT_SDEL, MUIA_Disabled, numSMTP == 0);

  RETURN(0);
  return 0;
}

///
/// OVERLOAD(MUIM_ConfigPage_ConfigUpdate)
OVERLOAD(MUIM_ConfigPage_ConfigUpdate)
{
  if(((struct MUIP_ConfigPage_ConfigUpdate *)msg)->sourcePage == cp_Identities)
  {
    GETDATA;

    RefreshServerInfo(data->LV_POP3, data->TX_POP3_IDENTITIES, data->TX_POP3_PORT, data->TX_POP3_SECURITY,
                      data->pop3IdentityText, sizeof(data->pop3IdentityText), data->pop3PortText, sizeof(data->pop3PortText), CE);
    RefreshServerInfo(data->LV_SMTP, data->TX_SMTP_IDENTITIES, data->TX_SMTP_PORT, data->TX_SMTP_SECURITY,
                      data->smtpIdentityText, sizeof(data->smtpIdentityText), data->smtpPortText, sizeof(data->smtpPortText), CE);
    RefreshServerInfo(data->LV_IMAP, data->TX_IMAP_IDENTITIES, data->TX_IMAP_PORT, data->TX_IMAP_SECURITY,
                      data->imapIdentityText, sizeof(data->imapIdentityText), data->imapPortText, sizeof(data->imapPortText), CE);
  }
  return 0;
}

///
/// DECLARE(AddIncomingAccount)
DECLARE(AddIncomingAccount) // ULONG type
{
  if(msg->type != MST_IMAP && msg->type != MST_POP3)
    return 0;

  if(MUI_Request(_app(obj), _win(obj), MUIF_NONE, tr(MSG_MA_ConfirmReq),
                 tr(MSG_YesNoReq2), tr(MSG_CO_NEW_SERVER_IDENTITY)) != 0)
    DoMethod(_win(obj), MUIM_ConfigWindow_AddIncomingIdentity, msg->type);
  else
    DoMethod(obj, msg->type == MST_IMAP ? METHOD(AddIMAPEntry) : METHOD(AddPOP3Entry));

  return 0;
}

///
/// DECLARE(CreateServer)
DECLARE(CreateServer) // ULONG type, struct MailServerNode **server
{
  GETDATA;
  Object *list;
  ULONG count;

  *msg->server = NULL;
  if(msg->type == MST_POP3)
  {
    list = data->LV_POP3;
    set(data->RG_SERVER_TABS, MUIA_Group_ActivePage, 1);
  }
  else if(msg->type == MST_IMAP)
  {
    list = data->LV_IMAP;
    set(data->RG_SERVER_TABS, MUIA_Group_ActivePage, 0);
  }
  else if(msg->type == MST_SMTP)
  {
    list = data->LV_SMTP;
    set(data->RG_SERVER_TABS, MUIA_Group_ActivePage, 2);
  }
  else
    return 0;

  count = xget(list, MUIA_NList_Entries);
  if(msg->type == MST_POP3)
    DoMethod(obj, METHOD(AddPOP3Entry));
  else if(msg->type == MST_IMAP)
    DoMethod(obj, METHOD(AddIMAPEntry));
  else
    DoMethod(obj, METHOD(AddSMTPEntry));

  if(xget(list, MUIA_NList_Entries) > count)
    DoMethod(list, MUIM_NList_GetEntry, MUIV_NList_GetEntry_Active, msg->server);
  else
    ER_NewError(tr(MSG_CO_SERVER_CREATE_FAILED));

  return 0;
}

///
/// DECLARE(RefreshIncomingSetup)
DECLARE(RefreshIncomingSetup)
{
  GETDATA;
  struct MailServerNode *pop = NULL, *imap = NULL;

  DoMethod(data->LV_POP3, MUIM_NList_GetEntry, MUIV_NList_GetEntry_Active, &pop);
  DoMethod(data->LV_IMAP, MUIM_NList_GetEntry, MUIV_NList_GetEntry_Active, &imap);
  set(data->GR_POP3_SETUP, MUIA_ShowMe, data->setupIdentity != NULL && !data->setupSMTP);
  set(data->GR_IMAP_SETUP, MUIA_ShowMe, data->setupIdentity != NULL && !data->setupSMTP);
  set(data->GR_IMAP_TEST_HINT, MUIA_ShowMe, data->setupIdentity != NULL && !data->setupSMTP &&
                                             imap != NULL && IsServerIdentity(imap, data->setupIdentity));
  set(data->BT_POP3_APPLY, MUIA_Disabled, data->setupIdentity == NULL || data->setupSMTP ||
                                        pop == NULL || pop->useCount > 0 || !IsServerIdentity(pop, data->setupIdentity));
  set(data->BT_IMAP_APPLY, MUIA_Disabled, data->setupIdentity == NULL || data->setupSMTP ||
                                        imap == NULL || imap->useCount > 0 || !IsServerIdentity(imap, data->setupIdentity));
  return 0;
}

///
/// DECLARE(BeginIdentitySetup)
DECLARE(BeginIdentitySetup) // struct UserIdentityNode *identity
{
  GETDATA;

  if(msg->identity != NULL && msg->identity->id == 0)
  {
    int id;

    do
      id = rand();
    while(id == 0 || FindUserIdentityByID(&CE->userIdentityList, id) != NULL);
    msg->identity->id = id;
  }
  data->setupIdentity = msg->identity;
  DoMethod(obj, METHOD(RefreshIncomingSetup));
  return 0;
}

///
/// DECLARE(FinishIdentitySetup)
DECLARE(FinishIdentitySetup)
{
  GETDATA;
  struct UserIdentityNode *identity = data->setupIdentity;

  data->setupIdentity = NULL;
  data->setupSMTP = FALSE;
  data->pendingSMTPFocus = NULL;
  set(data->GR_SMTP_SETUP, MUIA_ShowMe, FALSE);
  DoMethod(obj, METHOD(RefreshIncomingSetup));
  DoMethod(_win(obj), MUIM_ConfigWindow_ReturnToIdentity, identity);
  return 0;
}

static BOOL IsConfiguredSMTPServer(const struct MailServerNode *server)
{
  return server != NULL && server->hostname[0] != '\0' &&
         (!hasServerAuth(server) || (server->username[0] != '\0' && server->password[0] != '\0'));
}

enum { SMTP_SETUP_SKIP = 2 };

static LONG RequestSetupSMTP(Object *window, struct UserIdentityNode *identity, struct MailServerNode **selected)
{
  struct MailServerNode *server;
  ULONG count = 0, index = 0, choice = 0;
  const char **entries;
  LONG result;
  char buttons[SIZE_DEFAULT];

  *selected = NULL;
  IterateList(&CE->smtpServerList, struct MailServerNode *, server)
  {
    if(IsConfiguredSMTPServer(server))
      count++;
  }

  if(count == 0)
  {
    result = MUI_Request(_app(window), window, MUIF_NONE, NULL, tr(MSG_YesNoReq2), tr(MSG_CO_SETUP_SMTP_ASK));
    return result == 0 ? SMTP_SETUP_SKIP : result;
  }

  entries = calloc(count + 2, sizeof(*entries));
  if(entries == NULL)
  {
    E(DBF_GUI, "could not allocate SMTP setup choices");
    return -1;
  }

  IterateList(&CE->smtpServerList, struct MailServerNode *, server)
  {
    if(IsConfiguredSMTPServer(server))
    {
      if(server == identity->smtpServer)
        choice = index;
      entries[index++] = server->description[0] != '\0' && strcmp(server->description, "@") != 0 ?
                         server->description : server->hostname;
    }
  }
  entries[count] = tr(MSG_CO_CREATE_SERVER);
  snprintf(buttons, sizeof(buttons), "%s|%s", tr(MSG_OkayReq), tr(MSG_Cancel));
  result = CycleRequest(window, buttons, tr(MSG_CO_SETUP_SMTP_SELECT), entries, &choice);
  free(entries);

  if(result > 0 && choice < count)
  {
    index = 0;
    IterateList(&CE->smtpServerList, struct MailServerNode *, server)
    {
      if(IsConfiguredSMTPServer(server) && index++ == choice)
      {
        *selected = server;
        break;
      }
    }
  }
  return result;
}

///
/// DECLARE(ApplyIncomingSetup)
DECLARE(ApplyIncomingSetup) // ULONG type, ULONG tested
{
  GETDATA;
  struct MailServerNode *incoming = NULL, *smtp = NULL;
  BOOL imap = msg->type == MST_IMAP;
  LONG pos = MUIV_NList_Active_Off;
  LONG choice;

  D(DBF_GUI, "SMTP setup handoff: incoming type=%ld tested=%ld guided=%ld smtpStage=%ld",
    (long)msg->type, (long)msg->tested, (long)(data->setupIdentity != NULL), (long)data->setupSMTP);
  DoMethod(imap ? data->LV_IMAP : data->LV_POP3, MUIM_NList_GetEntry, MUIV_NList_GetEntry_Active, &incoming);
  if(data->setupIdentity == NULL || data->setupSMTP || incoming == NULL ||
     !IsServerIdentity(incoming, data->setupIdentity))
    return 0;

  if(incoming->useCount > 0)
  {
    ER_NewError(tr(MSG_CO_CONFIG_IS_LOCKED));
    return 0;
  }

  DoMethod(obj, imap ? METHOD(GUIToIMAP) : METHOD(GUIToPOP3));
  if(!msg->tested && (incoming->hostname[0] == '\0' || incoming->username[0] == '\0' || incoming->password[0] == '\0'))
  {
    ER_NewError(tr(MSG_CO_SETUP_INCOMING_REQUIRED));
    return 0;
  }

  choice = RequestSetupSMTP(_win(obj), data->setupIdentity, &smtp);
  D(DBF_GUI, "SMTP setup handoff: requester result=%ld selectedExisting=%ld",
    (long)choice, (long)(smtp != NULL));
  if(choice == SMTP_SETUP_SKIP)
    return DoMethod(obj, METHOD(FinishIdentitySetup));
  if(choice <= 0)
    return 0;
  if(smtp != NULL)
  {
    data->setupIdentity->smtpServer = smtp;
    return DoMethod(obj, METHOD(FinishIdentitySetup));
  }

  smtp = data->setupIdentity->smtpServer;
  D(DBF_GUI, "SMTP setup handoff: assignedServer=%ld reuseEmpty=%ld",
    (long)(smtp != NULL), (long)(smtp != NULL && smtp->hostname[0] == '\0'));
  if(smtp == NULL || smtp->hostname[0] != '\0')
  {
    DoMethod(obj, METHOD(CreateServer), MST_SMTP, &smtp);
    if(smtp == NULL)
      return 0;
  }

  data->setupSMTP = TRUE;
  DoMethod(obj, METHOD(RefreshIncomingSetup));
  set(data->GR_SMTP_SETUP, MUIA_ShowMe, TRUE);
  set(data->RG_SERVER_TABS, MUIA_Group_ActivePage, 2);
  DoMethod(data->LV_SMTP, MUIM_NList_GetPos, smtp, &pos);
  if(pos >= 0)
    set(data->LV_SMTP, MUIA_NList_Active, pos);
  D(DBF_GUI, "SMTP setup handoff: list position=%ld active=%ld descriptionDisabled=%ld page=%ld tab=%ld",
    (long)pos, (long)xget(data->LV_SMTP, MUIA_NList_Active),
    (long)xget(data->ST_SMTPDESC, MUIA_Disabled),
    (long)xget(_win(obj), MUIA_ConfigWindow_VisiblePage),
    (long)xget(data->RG_SERVER_TABS, MUIA_Group_ActivePage));
  // The new tab may not yet be ready for focus, even without a window resize.
  data->pendingSMTPFocus = smtp;
  data->smtpFocusRetries = 0;
  DoMethod(_app(obj), MUIM_Application_PushMethod, obj, 2, METHOD(FocusSetupSMTP), smtp);
  return 0;
}

///
/// DECLARE(FocusSetupSMTP)
DECLARE(FocusSetupSMTP) // struct MailServerNode *server
{
  GETDATA;
  struct MailServerNode *selected = NULL;

  if(data->pendingSMTPFocus != msg->server)
  {
    D(DBF_GUI, "SMTP setup focus: ignoring stale queued request");
    return 0;
  }

  DoMethod(data->LV_SMTP, MUIM_NList_GetEntry, MUIV_NList_GetEntry_Active, &selected);
  D(DBF_GUI, "SMTP setup focus: guided=%ld smtpStage=%ld selectionMatches=%ld page=%ld tab=%ld disabled=%ld",
    (long)(data->setupIdentity != NULL), (long)data->setupSMTP,
    (long)(selected != NULL && selected == msg->server),
    (long)xget(_win(obj), MUIA_ConfigWindow_VisiblePage),
    (long)xget(data->RG_SERVER_TABS, MUIA_Group_ActivePage),
    (long)xget(data->ST_SMTPDESC, MUIA_Disabled));
  if(data->setupIdentity == NULL || !data->setupSMTP || selected == NULL || selected != msg->server ||
     xget(_win(obj), MUIA_ConfigWindow_VisiblePage) != cp_Servers ||
     xget(data->RG_SERVER_TABS, MUIA_Group_ActivePage) != 2)
  {
    D(DBF_GUI, "SMTP setup focus: context changed, cancelling focus");
    data->pendingSMTPFocus = NULL;
  }
  else if(xget(data->ST_SMTPDESC, MUIA_Disabled) == FALSE)
  {
    DoMethod(_win(obj), MUIM_Window_ToFront);
    set(_win(obj), MUIA_Window_Activate, TRUE);
    set(_win(obj), MUIA_Window_ActiveObject, data->ST_SMTPDESC);
    D(DBF_GUI, "SMTP setup focus: windowActive=%ld activation accepted=%ld",
      (long)xget(_win(obj), MUIA_Window_Activate),
      (long)((Object *)xget(_win(obj), MUIA_Window_ActiveObject) == data->ST_SMTPDESC));
    if((Object *)xget(_win(obj), MUIA_Window_ActiveObject) == data->ST_SMTPDESC)
      data->pendingSMTPFocus = NULL;
  }
  return 0;
}

///
/// DECLARE(ApplySMTPSetup)
DECLARE(ApplySMTPSetup) // ULONG tested
{
  GETDATA;
  struct MailServerNode *server = NULL;
  struct MinList *incomingServers;

  if(data->setupIdentity == NULL || !data->setupSMTP)
    return 0;

  incomingServers = data->setupIdentity->incomingType == MST_IMAP ? &CE->imapServerList : &CE->pop3ServerList;
  if(data->setupIdentity->incomingServerID == 0 ||
     FindMailServer(incomingServers, data->setupIdentity->incomingServerID) == NULL)
  {
    ER_NewError(tr(MSG_CO_SETUP_INCOMING_REMOVED));
    return DoMethod(obj, METHOD(FinishIdentitySetup));
  }

  DoMethod(data->LV_SMTP, MUIM_NList_GetEntry, MUIV_NList_GetEntry_Active, &server);
  if(server != NULL && server->useCount > 0)
  {
    ER_NewError(tr(MSG_CO_CONFIG_IS_LOCKED));
    return 0;
  }
  DoMethod(obj, METHOD(GUIToSMTP));
  if(server == NULL || (!msg->tested && !IsConfiguredSMTPServer(server)))
  {
    ER_NewError(tr(MSG_CO_SETUP_SMTP_REQUIRED));
    return 0;
  }

  data->setupIdentity->smtpServer = server;
  return DoMethod(obj, METHOD(FinishIdentitySetup));
}

///
/// OVERLOAD(MUIM_ConfigPage_GUIToConfig)
OVERLOAD(MUIM_ConfigPage_GUIToConfig)
{
  GETDATA;

  ENTER();

  // bring NList elements and Exec list elements into sync
  SortNListToExecList(data->LV_POP3, &CE->pop3ServerList);
  SortNListToExecList(data->LV_IMAP, &CE->imapServerList);
  SortNListToExecList(data->LV_SMTP, &CE->smtpServerList);

  RETURN(0);
  return 0;
}

static BOOL StartIMAPSetupMailboxList(Object *obj, struct Data *data, struct MailServerNode *server)
{
  struct IMAPSetupPreview *preview;

  if(data->activeIMAPPreview != NULL || data->guidedIMAPTest == NULL ||
     data->guidedIMAPServer != server || !IsServerIdentity(server, data->setupIdentity))
    return FALSE;

  if((preview = calloc(1, sizeof(*preview))) == NULL)
  {
    E(DBF_GUI, "could not allocate IMAP setup preview");
    return FALSE;
  }

  preview->server = server;
  preview->identityID = data->setupIdentity->id;
  strlcpy(preview->hostname, server->hostname, sizeof(preview->hostname));
  strlcpy(preview->username, server->username, sizeof(preview->username));
  strlcpy(preview->password, server->password, sizeof(preview->password));
  preview->port = server->port;
  preview->securityFlags = server->flags & (MSF_SEC_TLS | MSF_SEC_SSL);
  data->activeIMAPPreview = preview;

  LockMailServer(server);
  server->useCount++;
  UnlockMailServer(server);

  if(DoAction(obj, TA_ListIMAPMailboxes,
      TT_ListIMAPMailboxes_MailServer, server,
      TT_ListIMAPMailboxes_Result, &preview->mailboxes,
      TAG_DONE) == FALSE)
  {
    LockMailServer(server);
    server->useCount--;
    UnlockMailServer(server);
    data->activeIMAPPreview = NULL;
    FreeIMAPSetupPreview(preview);
    return FALSE;
  }
  DoMethod(obj, METHOD(IMAPToGUI));
  return TRUE;
}

///
/// OVERLOAD(MUIM_ThreadFinished)
OVERLOAD(MUIM_ThreadFinished)
{
  GETDATA;
  struct MUIP_ThreadFinished *tf = (struct MUIP_ThreadFinished *)msg;

  ENTER();

  switch(tf->action)
  {
    case TA_ReceiveMails:
    {
      // get the server node from the taglist we supplied to the thread call
      struct MailServerNode *msn = (struct MailServerNode *)GetTagData(TT_ReceiveMails_MailServer, (IPTR)NULL, tf->actionTags);

      MUI_Request(_app(obj), _win(obj), MUIF_NONE, tr(MSG_CO_POP3_CONNECTION_TITLE), tr(MSG_OkayReq), (tf->result == TRUE) ? tr(MSG_CO_POP3_CONNECTION_SUCCESS) : tr(MSG_CO_POP3_CONNECTION_FAILURE), msn->hostname);

      LockMailServer(msn);
      msn->useCount--;
      UnlockMailServer(msn);
      DoMethod(obj, METHOD(POP3ToGUI));
      D(DBF_GUI, "SMTP setup completion: POP3 result=%ld matchingServer=%ld matchingIdentity=%ld smtpStage=%ld page=%ld tab=%ld",
        (long)tf->result, (long)(data->guidedPOPServer == msn),
        (long)(data->guidedPOPTest != NULL && data->guidedPOPTest == data->setupIdentity),
        (long)data->setupSMTP, (long)xget(_win(obj), MUIA_ConfigWindow_VisiblePage),
        (long)xget(data->RG_SERVER_TABS, MUIA_Group_ActivePage));
      if(tf->result == TRUE && data->guidedPOPServer == msn && data->guidedPOPTest != NULL &&
         data->guidedPOPTest == data->setupIdentity && !data->setupSMTP &&
         xget(_win(obj), MUIA_ConfigWindow_VisiblePage) == cp_Servers &&
         xget(data->RG_SERVER_TABS, MUIA_Group_ActivePage) == 1)
      {
        struct MailServerNode *selected = NULL;
        DoMethod(data->LV_POP3, MUIM_NList_GetEntry, MUIV_NList_GetEntry_Active, &selected);
        if(selected == msn && IsServerIdentity(msn, data->setupIdentity))
          DoMethod(obj, METHOD(ApplyIncomingSetup), MST_POP3, TRUE);
      }
      if(data->guidedPOPServer == msn)
      {
        data->guidedPOPTest = NULL;
        data->guidedPOPServer = NULL;
      }
    }
    break;

    case TA_TestIMAPConnection:
    {
      struct MailServerNode *msn = (struct MailServerNode *)GetTagData(TT_TestIMAPConnection_MailServer, (IPTR)NULL, tf->actionTags);
      BOOL guided;

      MUI_Request(_app(obj), _win(obj), MUIF_NONE, tr(MSG_CO_IMAP_CONNECTION_TITLE), tr(MSG_OkayReq),
                  (tf->result == TRUE) ? tr(MSG_CO_IMAP_CONNECTION_SUCCESS) : tr(MSG_CO_IMAP_CONNECTION_FAILURE), msn->hostname);

      guided = tf->result == TRUE && data->guidedIMAPServer == msn && data->guidedIMAPTest != NULL &&
               data->guidedIMAPTest == data->setupIdentity && !data->setupSMTP &&
               xget(_win(obj), MUIA_ConfigWindow_VisiblePage) == cp_Servers &&
               xget(data->RG_SERVER_TABS, MUIA_Group_ActivePage) == 0;
      LockMailServer(msn);
      msn->useCount--;
      UnlockMailServer(msn);
      DoMethod(obj, METHOD(IMAPToGUI));
      D(DBF_GUI, "SMTP setup completion: IMAP result=%ld matchingServer=%ld matchingIdentity=%ld smtpStage=%ld page=%ld tab=%ld",
        (long)tf->result, (long)(data->guidedIMAPServer == msn),
        (long)(data->guidedIMAPTest != NULL && data->guidedIMAPTest == data->setupIdentity),
        (long)data->setupSMTP, (long)xget(_win(obj), MUIA_ConfigWindow_VisiblePage),
        (long)xget(data->RG_SERVER_TABS, MUIA_Group_ActivePage));
      if(guided == TRUE)
      {
        struct MailServerNode *selected = NULL;
        DoMethod(data->LV_IMAP, MUIM_NList_GetEntry, MUIV_NList_GetEntry_Active, &selected);
        if(selected == msn && IsServerIdentity(msn, data->setupIdentity) &&
           StartIMAPSetupMailboxList(obj, data, msn) == TRUE)
          break;

        if(selected == msn && IsServerIdentity(msn, data->setupIdentity))
        {
          ER_NewError(tr(MSG_CO_IMAP_SYNC_FAILURE), msn->hostname);
          DoMethod(obj, METHOD(ApplyIncomingSetup), MST_IMAP, TRUE);
        }
      }
      if(data->guidedIMAPServer == msn)
      {
        data->guidedIMAPTest = NULL;
        data->guidedIMAPServer = NULL;
      }
    }
    break;

    case TA_ListIMAPMailboxes:
    {
      struct MailServerNode *msn = (struct MailServerNode *)GetTagData(TT_ListIMAPMailboxes_MailServer, (IPTR)NULL, tf->actionTags);
      struct IMAPSetupPreview *preview = data->activeIMAPPreview;
      struct UserIdentityNode *identity = preview != NULL ?
        FindUserIdentityByID(&CE->userIdentityList, preview->identityID) : NULL;
      BOOL guided = preview != NULL && preview->server == msn &&
                    identity != NULL && identity == data->setupIdentity &&
                    data->guidedIMAPServer == msn && data->guidedIMAPTest == identity &&
                    !data->setupSMTP &&
                    xget(_win(obj), MUIA_ConfigWindow_VisiblePage) == cp_Servers &&
                    xget(data->RG_SERVER_TABS, MUIA_Group_ActivePage) == 0;

      LockMailServer(msn);
      msn->useCount--;
      UnlockMailServer(msn);
      DoMethod(obj, METHOD(IMAPToGUI));

      if(guided == TRUE && tf->result == TRUE)
      {
        BOOL uploadDrafts;
        BOOL uploadSent;
        BOOL useServerFolders;
        LONG mask;

        mask = CheckboxRequest(_win(obj), NULL, 4, tr(MSG_CO_IMAP_SETUP_OPTIONS),
                                                    tr(MSG_CO_IDENTITY_UPLOADDRAFTMAIL),
                                                    tr(MSG_CO_IDENTITY_UPLOADSENTMAIL),
                                                    tr(MSG_CO_IMAP_USE_SERVER_FOLDERS),
                                                    tr(MSG_CO_IMAP_IDLE));
        // a canceled requester enables none of the options
        if(mask < 0)
          mask = 0;

        uploadDrafts = isFlagSet(mask, 1 << 0);
        uploadSent = isFlagSet(mask, 1 << 1);
        useServerFolders = isFlagSet(mask, 1 << 2);
        identity->uploadDraftMail = uploadDrafts;
        identity->uploadSentMail = uploadSent;
        preview->server->imapUseServerFolders = useServerFolders;
        if(isFlagSet(mask, 1 << 3))
          setFlag(msn->flags, MSF_IMAP_IDLE);
        else
          clearFlag(msn->flags, MSF_IMAP_IDLE);
        if(uploadDrafts || uploadSent || useServerFolders)
        {
          preview->next = data->imapPreviews;
          data->imapPreviews = preview;
          data->activeIMAPPreview = NULL;
        }
        else
        {
          data->activeIMAPPreview = NULL;
          FreeIMAPSetupPreview(preview);
        }

        DoMethod(obj, METHOD(IMAPToGUI));
        DoMethod(obj, METHOD(ApplyIncomingSetup), MST_IMAP, TRUE);
      }
      else
      {
        if(guided == TRUE)
          ER_NewError(tr(MSG_CO_IMAP_SYNC_FAILURE), msn->hostname);
        if(preview != NULL && preview->server == msn)
        {
          data->activeIMAPPreview = NULL;
          FreeIMAPSetupPreview(preview);
        }
        if(guided == TRUE)
          DoMethod(obj, METHOD(ApplyIncomingSetup), MST_IMAP, TRUE);
      }

      if(data->guidedIMAPServer == msn)
      {
        data->guidedIMAPTest = NULL;
        data->guidedIMAPServer = NULL;
      }
    }
    break;

    case TA_SyncIMAPMailboxes:
    {
      struct MailServerNode *msn = (struct MailServerNode *)GetTagData(TT_SyncIMAPMailboxes_MailServer, (IPTR)NULL, tf->actionTags);

      MUI_Request(_app(obj), _win(obj), MUIF_NONE, tr(MSG_CO_IMAP_SYNC_TITLE), tr(MSG_OkayReq),
                  (tf->result == TRUE) ? tr(MSG_CO_IMAP_SYNC_SUCCESS) : tr(MSG_CO_IMAP_SYNC_FAILURE), msn->hostname);

      LockMailServer(msn);
      msn->useCount--;
      UnlockMailServer(msn);
      DoMethod(obj, METHOD(IMAPToGUI));
    }
    break;

    case TA_SendMails:
    {
      // get the server node from the taglist we supplied to the thread call
      struct UserIdentityNode *uin = (struct UserIdentityNode *)GetTagData(TT_SendMails_UserIdentity, (IPTR)NULL, tf->actionTags);
      struct MailServerNode *msn = uin->smtpServer;

      MUI_Request(_app(obj), _win(obj), MUIF_NONE, tr(MSG_CO_SMTP_CONNECTION_TITLE), tr(MSG_OkayReq), (tf->result == TRUE) ? tr(MSG_CO_SMTP_CONNECTION_SUCCESS) : tr(MSG_CO_SMTP_CONNECTION_FAILURE), msn->hostname);

      LockMailServer(msn);
      msn->useCount--;
      UnlockMailServer(msn);
      // delete the temporary fake identity again
      DeleteUserIdentity(uin);
      DoMethod(obj, METHOD(SMTPToGUI));
      if(tf->result == TRUE && data->guidedSMTPServer == msn && data->guidedSMTPTest != NULL &&
         data->guidedSMTPTest == data->setupIdentity && data->setupSMTP &&
         xget(_win(obj), MUIA_ConfigWindow_VisiblePage) == cp_Servers &&
         xget(data->RG_SERVER_TABS, MUIA_Group_ActivePage) == 2)
      {
        struct MailServerNode *selected = NULL;
        DoMethod(data->LV_SMTP, MUIM_NList_GetEntry, MUIV_NList_GetEntry_Active, &selected);
        if(selected == msn)
          DoMethod(obj, METHOD(ApplySMTPSetup), TRUE);
      }
      if(data->guidedSMTPServer == msn)
      {
        data->guidedSMTPTest = NULL;
        data->guidedSMTPServer = NULL;
      }
    }
    break;
  }

  RETURN(0);
  return 0;
}

///
/// DECLARE(POP3ToGUI)
// fills form with data from selected list entry
DECLARE(POP3ToGUI)
{
  GETDATA;
  struct MailServerNode *msn = NULL;

  ENTER();

  // get the currently selected POP3 server
  DoMethod(data->LV_POP3, MUIM_NList_GetEntry, MUIV_NList_GetEntry_Active, &msn);

  // make sure to disable GUI elements
  if(msn == NULL || msn->useCount > 0)
    set(data->BT_PDEL, MUIA_Disabled, TRUE);
  else
    set(data->BT_PDEL, MUIA_Disabled, FALSE);

  set(data->CH_POPENABLED, MUIA_Disabled, msn == NULL || msn->useCount > 0);
  set(data->ST_POPDESC, MUIA_Disabled, msn == NULL || msn->useCount > 0);
  set(data->ST_POPHOST, MUIA_Disabled, msn == NULL || msn->useCount > 0);
  set(data->ST_POPPORT, MUIA_Disabled, msn == NULL || msn->useCount > 0);
  set(data->ST_POPUSERID, MUIA_Disabled, msn == NULL || msn->useCount > 0);
  set(data->ST_PASSWD, MUIA_Disabled, msn == NULL || msn->useCount > 0);
  set(data->BT_POPTEST, MUIA_Disabled, msn == NULL || msn->useCount > 0);
  set(data->CY_POPAUTH, MUIA_Disabled, msn == NULL || msn->useCount > 0);
  set(data->CY_PRESELECTION, MUIA_Disabled, msn == NULL || msn->useCount > 0);
  set(data->CH_DOWNLOADONSTARTUP, MUIA_Disabled, msn == NULL || msn->useCount > 0);
  set(data->CH_INTERVAL, MUIA_Disabled, msn == NULL || msn->useCount > 0);
  set(data->CH_DLLARGE, MUIA_Disabled, msn == NULL || msn->useCount > 0);
  set(data->CH_DELETE, MUIA_Disabled, msn == NULL || msn->useCount > 0);
  set(data->CH_APPLYREMOTEFILTERS, MUIA_Disabled, msn == NULL || msn->useCount > 0);
  set(data->PO_POP_INCOMINGFOLDER, MUIA_Disabled, msn == NULL || msn->useCount > 0);
  set(data->CH_POP3_NOTIFY_REQ, MUIA_Disabled, msn == NULL || msn->useCount > 0);
  set(data->CH_POP3_NOTIFY_SOUND, MUIA_Disabled, msn == NULL || msn->useCount > 0);
  set(data->CH_POP3_NOTIFY_CMD, MUIA_Disabled, msn == NULL || msn->useCount > 0);
  set(data->CY_POPSECURE, MUIA_Disabled, msn == NULL || msn->useCount > 0 || G->sslCtx == NULL);
  set(data->NM_INTERVAL, MUIA_Disabled, msn == NULL || msn->useCount > 0 || hasServerDownloadPeriodically(msn) == FALSE);
  set(data->ST_WARNSIZE, MUIA_Disabled, msn == NULL || msn->useCount > 0 || hasServerDownloadLargeMails(msn) == FALSE);
  set(data->PO_POP3_NOTIFY_SOUND, MUIA_Disabled, msn == NULL || msn->useCount > 0 || msn->notifyBySound == FALSE);
  set(data->BT_POP3_NOTIFY_SOUND, MUIA_Disabled, msn == NULL || msn->useCount > 0 || msn->notifyBySound == FALSE);
  set(data->PO_POP3_NOTIFY_CMD, MUIA_Disabled, msn == NULL || msn->useCount > 0 || msn->notifyByCommand == FALSE);
  #if defined(__amigaos4__)
  set(data->CH_POP3_NOTIFY_OS41SYSTEM, MUIA_Disabled, msn == NULL || msn->useCount > 0 || G->applicationID == 0 || LIB_VERSION_IS_AT_LEAST(ApplicationBase, 53, 2) == FALSE);
  #endif

  if(msn != NULL)
  {
    // all notifies here are nnset() notifies so that we don't trigger any additional
    // notify or otherwise we would run into problems.
    nnset(data->CH_POPENABLED,             MUIA_Selected,        isServerActive(msn));
    nnset(data->ST_POPDESC,                MUIA_String_Contents, msn->description);
    nnset(data->ST_POPHOST,                MUIA_String_Contents, msn->hostname);
    nnset(data->ST_POPPORT,                MUIA_String_Integer,  msn->port);
    nnset(data->ST_POPUSERID,              MUIA_String_Contents, msn->username);
    nnset(data->ST_PASSWD,                 MUIA_String_Contents, msn->password);
    nnset(data->CH_DOWNLOADONSTARTUP,      MUIA_Selected,        hasServerDownloadOnStartup(msn));
    nnset(data->CH_INTERVAL,               MUIA_Selected,        hasServerDownloadPeriodically(msn));
    nnset(data->NM_INTERVAL,               MUIA_Numeric_Value,   msn->downloadInterval);
    nnset(data->CH_DLLARGE,                MUIA_Selected,        hasServerDownloadLargeMails(msn));
    nnset(data->ST_WARNSIZE,               MUIA_String_Integer,  msn->largeMailSizeLimit);
    nnset(data->CH_APPLYREMOTEFILTERS,     MUIA_Selected,        hasServerApplyRemoteFilters(msn));
    nnset(data->CH_DELETE,                 MUIA_Selected,        hasServerPurge(msn));
    nnset(data->CY_PRESELECTION,           MUIA_Cycle_Active,    msn->preselection);
    nnset(data->CH_POP3_NOTIFY_REQ,        MUIA_Selected,        msn->notifyByRequester);
    #if defined(__amigaos4__)
    nnset(data->CH_POP3_NOTIFY_OS41SYSTEM, MUIA_Selected,        msn->notifyByOS41System);
    #endif // __amigaos4__
    nnset(data->CH_POP3_NOTIFY_SOUND,      MUIA_Selected,        msn->notifyBySound);
    nnset(data->CH_POP3_NOTIFY_CMD,        MUIA_Selected,        msn->notifyByCommand);
    nnset(data->ST_POP3_NOTIFY_SOUND,      MUIA_String_Contents, msn->notifySound);
    nnset(data->ST_POP3_NOTIFY_CMD,        MUIA_String_Contents, msn->notifyCommand);
    nnset(data->PO_POP_INCOMINGFOLDER,     MUIA_FolderRequestPopup_FolderID, msn->mailStoreFolderID);

    if(hasServerAPOP(msn))
      nnset(data->CY_POPAUTH, MUIA_Cycle_Active, 1);
    else
      nnset(data->CY_POPAUTH, MUIA_Cycle_Active, 0);

    if(hasServerTLS(msn))
      nnset(data->CY_POPSECURE, MUIA_Cycle_Active, 1);
    else if(hasServerSSL(msn))
      nnset(data->CY_POPSECURE, MUIA_Cycle_Active, 2);
    else
      nnset(data->CY_POPSECURE, MUIA_Cycle_Active, 0);

    if(hasServerSSL(msn) == TRUE)
      nnset(data->LB_POPPORT, MUIA_Text_Contents, "995");
    else
      nnset(data->LB_POPPORT, MUIA_Text_Contents, "110");
  }
  else
  {
    nnset(data->CH_POPENABLED, MUIA_Selected, FALSE);
    nnset(data->ST_POPDESC, MUIA_String_Contents, "");
    nnset(data->ST_POPHOST, MUIA_String_Contents, "");
    nnset(data->ST_POPPORT, MUIA_String_Integer, 110);
    nnset(data->LB_POPPORT, MUIA_Text_Contents, "110");
    nnset(data->ST_POPUSERID, MUIA_String_Contents, "");
    nnset(data->ST_PASSWD, MUIA_String_Contents, "");
    nnset(data->CY_POPSECURE, MUIA_Cycle_Active, 0);
    nnset(data->CY_POPAUTH, MUIA_Cycle_Active, 0);
    nnset(data->CY_PRESELECTION, MUIA_Cycle_Active, 0);
    nnset(data->CH_DOWNLOADONSTARTUP, MUIA_Selected, FALSE);
    nnset(data->CH_INTERVAL, MUIA_Selected, FALSE);
    nnset(data->NM_INTERVAL, MUIA_Numeric_Value, DOWNLOAD_INTERVAL_DEFAULT);
    nnset(data->CH_DLLARGE, MUIA_Selected, FALSE);
    nnset(data->ST_WARNSIZE, MUIA_String_Integer, 0);
    nnset(data->CH_APPLYREMOTEFILTERS, MUIA_Selected, FALSE);
    nnset(data->CH_DELETE, MUIA_Selected, FALSE);
    nnset(data->CH_POP3_NOTIFY_REQ, MUIA_Selected, FALSE);
    #if defined(__amigaos4__)
    nnset(data->CH_POP3_NOTIFY_OS41SYSTEM, MUIA_Selected, FALSE);
    #endif
    nnset(data->CH_POP3_NOTIFY_SOUND, MUIA_Selected, FALSE);
    nnset(data->CH_POP3_NOTIFY_CMD, MUIA_Selected, FALSE);
    nnset(data->ST_POP3_NOTIFY_SOUND, MUIA_String_Contents, "");
    nnset(data->ST_POP3_NOTIFY_CMD, MUIA_String_Contents, "");
    nnset(data->PO_POP_INCOMINGFOLDER, MUIA_FolderRequestPopup_FolderID, 0);
  }
  DoMethod(obj, METHOD(ShowSSLCertWarnings), data->GR_POP3_VIRTROOT, data->GR_POP3_SSLCERTWARNINGS, msn);
  RefreshServerInfo(data->LV_POP3, data->TX_POP3_IDENTITIES, data->TX_POP3_PORT, data->TX_POP3_SECURITY,
                    data->pop3IdentityText, sizeof(data->pop3IdentityText), data->pop3PortText, sizeof(data->pop3PortText), CE);
  DoMethod(obj, METHOD(RefreshIncomingSetup));

  RETURN(0);
  return 0;
}

///
/// DECLARE(GUIToPOP3)
// fills form data into selected list entry
DECLARE(GUIToPOP3)
{
  GETDATA;
  int p;

  ENTER();

  p = xget(data->LV_POP3, MUIA_NList_Active);
  if(p != MUIV_NList_Active_Off)
  {
    struct MailServerNode *msn = NULL;

    DoMethod(data->LV_POP3, MUIM_NList_GetEntry, p, &msn);
    if(msn != NULL)
    {
      unsigned int oldSSLFlags;

      GetMUIString(msn->description,  data->ST_POPDESC,   sizeof(msn->description));
      GetMUIString(msn->hostname,     data->ST_POPHOST,   sizeof(msn->hostname));
      GetMUIString(msn->username,     data->ST_POPUSERID, sizeof(msn->username));
      GetMUIString(msn->password,     data->ST_PASSWD,    sizeof(msn->password));
      msn->preselection = GetMUICycle(data->CY_PRESELECTION);

      if(GetMUICheck(data->CH_POPENABLED) == TRUE)
        setFlag(msn->flags, MSF_ACTIVE);
      else
        clearFlag(msn->flags, MSF_ACTIVE);

      switch(GetMUICycle(data->CY_POPAUTH))
      {
        case 1:
          setFlag(msn->flags, MSF_APOP);
        break;

        default:
          clearFlag(msn->flags, MSF_APOP);
        break;
      }

      if(GetMUICheck(data->CH_DOWNLOADONSTARTUP) == TRUE)
        setFlag(msn->flags, MSF_DOWNLOAD_ON_STARTUP);
      else
        clearFlag(msn->flags, MSF_DOWNLOAD_ON_STARTUP);

      if(GetMUICheck(data->CH_INTERVAL) == TRUE)
        setFlag(msn->flags, MSF_DOWNLOAD_PERIODICALLY);
      else
        clearFlag(msn->flags, MSF_DOWNLOAD_PERIODICALLY);

      set(data->NM_INTERVAL, MUIA_Disabled, hasServerDownloadPeriodically(msn) == FALSE);

      msn->downloadInterval = GetMUINumer(data->NM_INTERVAL);

      if(GetMUICheck(data->CH_DLLARGE) == TRUE)
        setFlag(msn->flags, MSF_DOWNLOAD_LARGE_MAILS);
      else
        clearFlag(msn->flags, MSF_DOWNLOAD_LARGE_MAILS);

      set(data->ST_WARNSIZE, MUIA_Disabled, hasServerDownloadLargeMails(msn) == FALSE);

      msn->largeMailSizeLimit = GetMUIInteger(data->ST_WARNSIZE);

      if(GetMUICheck(data->CH_APPLYREMOTEFILTERS) == TRUE)
        setFlag(msn->flags, MSF_APPLY_REMOTE_FILTERS);
      else
        clearFlag(msn->flags, MSF_APPLY_REMOTE_FILTERS);

      if(GetMUICheck(data->CH_DELETE) == TRUE)
        setFlag(msn->flags, MSF_PURGEMESSAGES);
      else
        clearFlag(msn->flags, MSF_PURGEMESSAGES);

      // if the user hasn't yet entered an own account name or the default
      // account name is still present we go and set an automatic generated one
      if((IsStrEmpty(msn->description) || strcmp(msn->description, tr(MSG_NewEntry)) == 0) &&
         (msn->username[0] != '\0' || msn->hostname[0] != '\0'))
        snprintf(msn->description, sizeof(msn->description), "%s@%s", msn->username, msn->hostname);

      msn->port = GetMUIInteger(data->ST_POPPORT);

      // remember the current flags of the server
      oldSSLFlags = msn->flags;

      switch(GetMUICycle(data->CY_POPSECURE))
      {
        // TLSv1 secure connection (STARTTLS)
        case 1:
        {
          setFlag(msn->flags, MSF_SEC_TLS);
          clearFlag(msn->flags, MSF_SEC_SSL);
        }
        break;

        // SSLv3 secure connection (SSL/TLS)
        case 2:
        {
          clearFlag(msn->flags, MSF_SEC_TLS);
          setFlag(msn->flags, MSF_SEC_SSL);
        }
        break;

        // no secure connection
        default:
        {
          clearFlag(msn->flags, MSF_SEC_TLS);
          clearFlag(msn->flags, MSF_SEC_SSL);
        }
        break;
      }

      // check if the user changed something on the SSL/TLS options and
      // update the port accordingly
      if(oldSSLFlags != msn->flags)
      {
        if(hasServerSSL(msn) == TRUE)
        {
          nnset(data->LB_POPPORT, MUIA_Text_Contents, "995");
          // adapt the port only if was the standard port for the previous security type before
          if(msn->port == 110)
          {
            nnset(data->ST_POPPORT, MUIA_String_Integer, 995);
            msn->port = 995;
          }
        }
        else
        {
          nnset(data->LB_POPPORT, MUIA_Text_Contents, "110");
          // adapt the port only if was the standard port for the previous security type before
          if(msn->port == 995)
          {
            nnset(data->ST_POPPORT, MUIA_String_Integer, 110);
            msn->port = 110;
          }
        }
      }

      msn->notifyByRequester = GetMUICheck(data->CH_POP3_NOTIFY_REQ);
      #if defined(__amigaos4__)
      msn->notifyByOS41System = GetMUICheck(data->CH_POP3_NOTIFY_OS41SYSTEM);
      #endif // __amigaos4__
      msn->notifyBySound = GetMUICheck(data->CH_POP3_NOTIFY_SOUND);
      msn->notifyByCommand = GetMUICheck(data->CH_POP3_NOTIFY_CMD);
      GetMUIString(msn->notifySound, data->ST_POP3_NOTIFY_SOUND, sizeof(msn->notifySound));
      GetMUIString(msn->notifyCommand, data->ST_POP3_NOTIFY_CMD, sizeof(msn->notifyCommand));

      msn->mailStoreFolderID = xget(data->PO_POP_INCOMINGFOLDER, MUIA_FolderRequestPopup_FolderID);
      strlcpy(msn->mailStoreFolderName, (char *)xget(data->PO_POP_INCOMINGFOLDER, MUIA_FolderRequestPopup_FolderName), sizeof(msn->mailStoreFolderName));

      #if defined(__amigaos4__)
      set(data->CH_POP3_NOTIFY_OS41SYSTEM, MUIA_Disabled, G->applicationID == 0 || LIB_VERSION_IS_AT_LEAST(ApplicationBase, 53, 2) == FALSE);
      #endif // __amigaos4__

      set(data->PO_POP3_NOTIFY_SOUND, MUIA_Disabled, msn == NULL || msn->notifyBySound == FALSE);
      set(data->BT_POP3_NOTIFY_SOUND, MUIA_Disabled, msn == NULL || msn->notifyBySound == FALSE);
      set(data->PO_POP3_NOTIFY_CMD, MUIA_Disabled, msn == NULL || msn->notifyByCommand == FALSE);

      set(obj, MUIA_ConfigPage_ConfigUpdate, cp_Identities);
      DoMethod(data->LV_POP3, MUIM_NList_Redraw, p);
      RefreshServerInfo(data->LV_POP3, data->TX_POP3_IDENTITIES, data->TX_POP3_PORT, data->TX_POP3_SECURITY,
                        data->pop3IdentityText, sizeof(data->pop3IdentityText), data->pop3PortText, sizeof(data->pop3PortText), CE);
    }
  }

  RETURN(0);
  return 0;
}

///
/// DECLARE(TestPOP3Connection)
DECLARE(TestPOP3Connection)
{
  GETDATA;
  int p;

  ENTER();

  p = xget(data->LV_POP3, MUIA_NList_Active);
  if(p != MUIV_NList_Active_Off)
  {
    struct MailServerNode *msn = NULL;

    DoMethod(data->LV_POP3, MUIM_NList_GetEntry, p, &msn);
    if(msn != NULL && msn->useCount == 0)
    {
      // make sure we have an up-to-date server structure
      DoMethod(obj, METHOD(GUIToPOP3));

      // mark the server as "in use" and try to establish a connection
      LockMailServer(msn);
      msn->useCount += 2;

      DoMethod(obj, METHOD(POP3ToGUI));
      data->guidedPOPTest = data->setupIdentity != NULL && !data->setupSMTP &&
                            IsServerIdentity(msn, data->setupIdentity) ? data->setupIdentity : NULL;
      data->guidedPOPServer = data->guidedPOPTest != NULL ? msn : NULL;

      if(DoAction(obj, TA_ReceiveMails,
        TT_ReceiveMails_MailServer, msn,
        TT_ReceiveMails_Flags, RECEIVEF_USER|RECEIVEF_TEST_CONNECTION,
        TAG_DONE) == FALSE)
      {
        // setting up the thread failed, revert all changes
        msn->useCount -= 2;
        data->guidedPOPTest = NULL;
        data->guidedPOPServer = NULL;
        DoMethod(obj, METHOD(POP3ToGUI));
      }

      // when the thread eventually terminates it will call the MUIM_ThreadFinished method

      UnlockMailServer(msn);
    }
  }

  RETURN(0);
  return 0;
}

///
/// DECLARE(AddPOP3Entry)
// adds a new entry to the POP3 account list
DECLARE(AddPOP3Entry)
{
  GETDATA;
  struct MailServerNode *msn;

  ENTER();

  if((msn = CreateNewMailServer(MST_POP3, CE, IsMinListEmpty(&CE->pop3ServerList))) != NULL)
  {
    DoMethod(data->LV_POP3, MUIM_NList_InsertSingle, msn, MUIV_NList_Insert_Bottom);

    // add the server to the list
    AddTail((struct List *)&CE->pop3ServerList, (struct Node *)msn);

    // set the new entry active and focus its description.
    set(data->LV_POP3, MUIA_NList_Active, MUIV_List_Active_Bottom);
    set(_win(obj), MUIA_Window_ActiveObject, data->ST_POPDESC);
  }

  RETURN(0);
  return 0;
}

///
/// DECLARE(DeletePOP3Entry)
// deletes an entry from the POP3 account list
DECLARE(DeletePOP3Entry)
{
  GETDATA;
  struct MailServerNode *msn = NULL;

  ENTER();

  DoMethod(data->LV_POP3, MUIM_NList_GetEntry, MUIV_NList_GetEntry_Active, &msn);

  if(msn != NULL && msn->useCount == 0)
  {
    if(!ConfirmServerRemoval(obj, CE, msn))
      return 0;

    ClearIncomingServerAssociations(CE, msn);
    DoMethod(data->LV_POP3, MUIM_NList_Remove, MUIV_NList_Remove_Active);

    // remove it from the internal mail server list as well.
    Remove((struct Node *)msn);

    // delete a possibly existing UIDL database file
    DeleteUIDLfile(msn);

    FreeSysObject(ASOT_NODE, msn);
    set(obj, MUIA_ConfigPage_ConfigUpdate, cp_Identities);
  }
  else if(msn != NULL)
    ER_NewError(tr(MSG_CO_CONFIG_IS_LOCKED));

  RETURN(0);
  return 0;
}

///
static const char *GetIMAPServerFolderPreview(struct Data *data, const struct MailServerNode *server,
                                              int folderID, enum IMAPMailboxKind kind)
{
  struct IMAPSetupPreview *preview;

  if(server == NULL || !server->imapUseServerFolders || folderID != 0)
    return NULL;
  for(preview = data->imapPreviews; preview != NULL; preview = preview->next)
  {
    if(preview->server == server && IMAPSetupPreviewMatches(preview))
    {
      const struct IMAPMailbox *mailbox = FindUniqueIMAPMailbox(preview->mailboxes, kind);
      return mailbox != NULL ? mailbox->name : NULL;
    }
  }
  return NULL;
}

///
/// DECLARE(IMAPToGUI)
DECLARE(IMAPToGUI)
{
  GETDATA;
  struct MailServerNode *msn = NULL;

  ENTER();

  DoMethod(data->LV_IMAP, MUIM_NList_GetEntry, MUIV_NList_GetEntry_Active, &msn);

  nnset(data->CH_IMAP_NOTIFY_REQ, MUIA_Selected, msn != NULL && msn->notifyByRequester);
  nnset(data->CH_IMAP_NOTIFY_SOUND, MUIA_Selected, msn != NULL && msn->notifyBySound);
  nnset(data->CH_IMAP_NOTIFY_CMD, MUIA_Selected, msn != NULL && msn->notifyByCommand);
  nnset(data->ST_IMAP_NOTIFY_SOUND, MUIA_String_Contents, msn != NULL ? msn->notifySound : "");
  nnset(data->ST_IMAP_NOTIFY_CMD, MUIA_String_Contents, msn != NULL ? msn->notifyCommand : "");
  set(data->CH_IMAP_NOTIFY_REQ, MUIA_Disabled, msn == NULL || msn->useCount > 0);
  set(data->CH_IMAP_NOTIFY_SOUND, MUIA_Disabled, msn == NULL || msn->useCount > 0);
  set(data->CH_IMAP_NOTIFY_CMD, MUIA_Disabled, msn == NULL || msn->useCount > 0);
  set(data->PO_IMAP_NOTIFY_SOUND, MUIA_Disabled, msn == NULL || msn->useCount > 0 || !msn->notifyBySound);
  set(data->BT_IMAP_NOTIFY_SOUND, MUIA_Disabled, msn == NULL || msn->useCount > 0 || !msn->notifyBySound);
  set(data->PO_IMAP_NOTIFY_CMD, MUIA_Disabled, msn == NULL || msn->useCount > 0 || !msn->notifyByCommand);
  #if defined(__amigaos4__)
  nnset(data->CH_IMAP_NOTIFY_OS41SYSTEM, MUIA_Selected, msn != NULL && msn->notifyByOS41System);
  set(data->CH_IMAP_NOTIFY_OS41SYSTEM, MUIA_Disabled, msn == NULL || msn->useCount > 0 ||
      G->applicationID == 0 || LIB_VERSION_IS_AT_LEAST(ApplicationBase, 53, 7) == FALSE);
  #endif

  if(msn != NULL)
  {
    const char *previews[3];
    Object *popups[3];
    int ids[3];
    int i;

    nnset(data->CH_IMAPENABLED, MUIA_Selected, isServerActive(msn));
    nnset(data->ST_IMAPDESC, MUIA_String_Contents, msn->description);
    nnset(data->ST_IMAPHOST, MUIA_String_Contents, msn->hostname);
    nnset(data->ST_IMAPPORT, MUIA_String_Integer, msn->port);
    nnset(data->ST_IMAPUSER, MUIA_String_Contents, msn->username);
    nnset(data->ST_IMAPPASS, MUIA_String_Contents, msn->password);
    nnset(data->CH_IMAPINTERVAL, MUIA_Selected, hasServerDownloadPeriodically(msn));
    nnset(data->CH_IMAPIDLE, MUIA_Selected, hasServerIMAPIdle(msn));
    nnset(data->CH_IMAPSERVERFOLDERS, MUIA_Selected, msn->imapUseServerFolders);
    nnset(data->PO_IMAPTRASH, MUIA_FolderRequestPopup_FolderID, msn->imapTrashFolderID);
    nnset(data->PO_IMAPJUNK, MUIA_FolderRequestPopup_FolderID, msn->imapJunkFolderID);
    nnset(data->PO_IMAPARCHIVE, MUIA_FolderRequestPopup_FolderID, msn->imapArchiveFolderID);
    previews[0] = GetIMAPServerFolderPreview(data, msn, msn->imapTrashFolderID, IMAP_MAILBOX_TRASH);
    previews[1] = GetIMAPServerFolderPreview(data, msn, msn->imapJunkFolderID, IMAP_MAILBOX_JUNK);
    previews[2] = GetIMAPServerFolderPreview(data, msn, msn->imapArchiveFolderID, IMAP_MAILBOX_ARCHIVE);
    popups[0] = data->PO_IMAPTRASH; popups[1] = data->PO_IMAPJUNK; popups[2] = data->PO_IMAPARCHIVE;
    ids[0] = msn->imapTrashFolderID; ids[1] = msn->imapJunkFolderID; ids[2] = msn->imapArchiveFolderID;
    for(i = 0; i < 3; i++)
    {
      if(previews[i] != NULL)
      {
        char label[SIZE_PATHFILE];
        snprintf(label, sizeof(label), "%s / %s",
                 IsStrEmpty(msn->description) ? msn->hostname : msn->description, previews[i]);
        set(popups[i], MUIA_FolderRequestPopup_PreviewName, label);
      }
      else if(msn->imapUseServerFolders && !IsIMAPAccountFolder(msn, ids[i]))
        set(popups[i], MUIA_FolderRequestPopup_PreviewName, tr(MSG_CO_IMAP_FOLDER_NOT_SELECTED));
    }
    nnset(data->NM_IMAPINTERVAL, MUIA_Numeric_Value, msn->downloadInterval);
    nnset(data->LB_IMAPPORT, MUIA_Text_Contents, hasServerSSL(msn) ? "993" : "143");
    xset(data->CY_IMAPSECURE, MUIA_NoNotify, TRUE,
                              MUIA_Cycle_Active, MSF2IMAPSecMethod(msn),
                              MUIA_Disabled, G->sslCtx == NULL || msn->useCount > 0);

    set(data->CH_IMAPENABLED, MUIA_Disabled, msn->useCount > 0);
    set(data->ST_IMAPDESC, MUIA_Disabled, msn->useCount > 0);
    set(data->ST_IMAPHOST, MUIA_Disabled, msn->useCount > 0);
    set(data->ST_IMAPPORT, MUIA_Disabled, msn->useCount > 0);
    set(data->ST_IMAPUSER, MUIA_Disabled, msn->useCount > 0);
    set(data->ST_IMAPPASS, MUIA_Disabled, msn->useCount > 0);
    set(data->CH_IMAPINTERVAL, MUIA_Disabled, msn->useCount > 0);
    set(data->CH_IMAPIDLE, MUIA_Disabled, msn->useCount > 0);
    set(data->NM_IMAPINTERVAL, MUIA_Disabled, msn->useCount > 0 || hasServerDownloadPeriodically(msn) == FALSE);
    set(data->BT_IMAPTEST, MUIA_Disabled, msn->useCount > 0);
    set(data->BT_IDEL, MUIA_Disabled, msn->useCount > 0);
  }
  else
  {
    nnset(data->CH_IMAPENABLED, MUIA_Selected, FALSE);
    nnset(data->ST_IMAPDESC, MUIA_String_Contents, "");
    nnset(data->ST_IMAPHOST, MUIA_String_Contents, "");
    nnset(data->ST_IMAPPORT, MUIA_String_Integer, 143);
    nnset(data->ST_IMAPUSER, MUIA_String_Contents, "");
    nnset(data->ST_IMAPPASS, MUIA_String_Contents, "");
    nnset(data->CH_IMAPINTERVAL, MUIA_Selected, FALSE);
    nnset(data->CH_IMAPIDLE, MUIA_Selected, FALSE);
    nnset(data->CH_IMAPSERVERFOLDERS, MUIA_Selected, FALSE);
    nnset(data->PO_IMAPTRASH, MUIA_FolderRequestPopup_FolderID, 0);
    nnset(data->PO_IMAPJUNK, MUIA_FolderRequestPopup_FolderID, 0);
    nnset(data->PO_IMAPARCHIVE, MUIA_FolderRequestPopup_FolderID, 0);
    nnset(data->NM_IMAPINTERVAL, MUIA_Numeric_Value, DOWNLOAD_INTERVAL_DEFAULT);
    nnset(data->LB_IMAPPORT, MUIA_Text_Contents, "143");
    xset(data->CY_IMAPSECURE, MUIA_NoNotify, TRUE,
                              MUIA_Cycle_Active, 0,
                              MUIA_Disabled, TRUE);
    set(data->CH_IMAPENABLED, MUIA_Disabled, TRUE);
    set(data->ST_IMAPDESC, MUIA_Disabled, TRUE);
    set(data->ST_IMAPHOST, MUIA_Disabled, TRUE);
    set(data->ST_IMAPPORT, MUIA_Disabled, TRUE);
    set(data->ST_IMAPUSER, MUIA_Disabled, TRUE);
    set(data->ST_IMAPPASS, MUIA_Disabled, TRUE);
    set(data->CH_IMAPINTERVAL, MUIA_Disabled, TRUE);
    set(data->CH_IMAPIDLE, MUIA_Disabled, TRUE);
    set(data->NM_IMAPINTERVAL, MUIA_Disabled, TRUE);
    set(data->BT_IMAPTEST, MUIA_Disabled, TRUE);
    set(data->BT_IDEL, MUIA_Disabled, TRUE);
  }
  set(data->CH_IMAPSERVERFOLDERS, MUIA_Disabled, msn == NULL || msn->useCount > 0);
  set(data->PO_IMAPTRASH, MUIA_Disabled, msn == NULL || msn->useCount > 0 || !msn->imapUseServerFolders);
  set(data->PO_IMAPJUNK, MUIA_Disabled, msn == NULL || msn->useCount > 0 || !msn->imapUseServerFolders);
  set(data->PO_IMAPARCHIVE, MUIA_Disabled, msn == NULL || msn->useCount > 0 || !msn->imapUseServerFolders);
  DoMethod(obj, METHOD(ShowSSLCertWarnings), data->GR_IMAP_VIRTROOT, data->GR_IMAP_SSLCERTWARNINGS, msn);
  RefreshServerInfo(data->LV_IMAP, data->TX_IMAP_IDENTITIES, data->TX_IMAP_PORT, data->TX_IMAP_SECURITY,
                    data->imapIdentityText, sizeof(data->imapIdentityText), data->imapPortText, sizeof(data->imapPortText), CE);
  DoMethod(obj, METHOD(RefreshIncomingSetup));

  RETURN(0);
  return 0;
}

///
/// DECLARE(IMAPFolderChanged)
DECLARE(IMAPFolderChanged) // ULONG role
{
  GETDATA;
  struct MailServerNode *msn = NULL;
  struct Folder *folder;
  Object *popup;
  int *folderID;
  int selected;
  char key[SIZE_PATHFILE], name[SIZE_NAME];

  DoMethod(data->LV_IMAP, MUIM_NList_GetEntry, MUIV_NList_GetEntry_Active, &msn);
  if(msn == NULL || msn->useCount > 0 || !msn->imapUseServerFolders)
    return 0;

  switch(msg->role)
  {
    case 0: popup = data->PO_IMAPTRASH; folderID = &msn->imapTrashFolderID; break;
    case 1: popup = data->PO_IMAPJUNK; folderID = &msn->imapJunkFolderID; break;
    case 2: popup = data->PO_IMAPARCHIVE; folderID = &msn->imapArchiveFolderID; break;
    default: return 0;
  }

  selected = xget(popup, MUIA_FolderRequestPopup_FolderID);
  folder = selected != 0 ? FindFolderByID(G->folders, selected) : NULL;
  BuildIMAPFolderNames(msn, "", key, sizeof(key), name, sizeof(name));
  if(folder == NULL || isGroupFolder(folder) || folder->imapMailbox[0] == '\0' ||
     strcmp(folder->imapAccountKey, key) != 0)
  {
    ER_NewError(tr(MSG_CO_IMAP_FOLDER_WRONG_ACCOUNT));
    nnset(popup, MUIA_FolderRequestPopup_FolderID, *folderID);
    DoMethod(obj, METHOD(IMAPToGUI));
    return 0;
  }
  *folderID = selected;
  return 0;
}

///
static int FindAutomaticIMAPSpecialFolder(const struct MailServerNode *msn, int role)
{
  struct FolderNode *node;
  char key[SIZE_PATHFILE], name[SIZE_NAME];
  int found = 0;

  BuildIMAPFolderNames(msn, "", key, sizeof(key), name, sizeof(name));
  LockFolderListShared(G->folders);
  ForEachFolderNode(G->folders, node)
  {
    const struct Folder *folder = node->folder;
    const char *leaf = folder->imapMailbox;
    const char *separator;
    BOOL matches;

    if(isGroupFolder(folder) || folder->ID == 0 || leaf[0] == '\0' ||
       strcmp(folder->imapAccountKey, key) != 0)
      continue;
    separator = folder->imapDelimiter ? strrchr(leaf, folder->imapDelimiter) : NULL;
    if(separator != NULL)
      leaf = separator + 1;
    matches = role == 0 ? folder->imapIconType == FT_TRASH :
              role == 1 ? folder->imapIconType == FT_SPAM :
              (stricmp(leaf, "Archive") == 0 || stricmp(leaf, "Archives") == 0);
    if(matches)
    {
      if(found != 0)
      {
        found = 0;
        break;
      }
      found = folder->ID;
    }
  }
  UnlockFolderList(G->folders);
  return found;
}

///
/// DECLARE(IMAPServerFoldersChanged)
DECLARE(IMAPServerFoldersChanged)
{
  GETDATA;
  struct MailServerNode *msn = NULL;
  BOOL enabled;
  BOOL missing = FALSE;
  int *ids[3];
  Object *popups[3];
  const enum IMAPMailboxKind kinds[3] = { IMAP_MAILBOX_TRASH, IMAP_MAILBOX_JUNK, IMAP_MAILBOX_ARCHIVE };
  int i;

  DoMethod(data->LV_IMAP, MUIM_NList_GetEntry, MUIV_NList_GetEntry_Active, &msn);
  if(msn == NULL || msn->useCount > 0)
    return 0;
  enabled = GetMUICheck(data->CH_IMAPSERVERFOLDERS);
  msn->imapUseServerFolders = enabled;
  ids[0] = &msn->imapTrashFolderID; ids[1] = &msn->imapJunkFolderID; ids[2] = &msn->imapArchiveFolderID;
  popups[0] = data->PO_IMAPTRASH; popups[1] = data->PO_IMAPJUNK; popups[2] = data->PO_IMAPARCHIVE;
  for(i = 0; i < 3; i++)
  {
    if(enabled && *ids[i] == 0)
    {
      if(GetIMAPServerFolderPreview(data, msn, *ids[i], kinds[i]) == NULL)
        *ids[i] = FindAutomaticIMAPSpecialFolder(msn, i);
      nnset(popups[i], MUIA_FolderRequestPopup_FolderID, *ids[i]);
      if(*ids[i] == 0 && GetIMAPServerFolderPreview(data, msn, *ids[i], kinds[i]) == NULL)
        missing = TRUE;
    }
    set(popups[i], MUIA_Disabled, !enabled);
  }
  DoMethod(obj, METHOD(IMAPToGUI));
  if(missing)
    MUI_Request(_app(obj), _win(obj), MUIF_NONE, NULL, tr(MSG_OkayReq),
                tr(MSG_CO_IMAP_FOLDER_AUTOFILL_MISSING));
  return 0;
}

///
/// DECLARE(GUIToIMAP)
DECLARE(GUIToIMAP)
{
  GETDATA;
  int p;

  ENTER();

  p = xget(data->LV_IMAP, MUIA_NList_Active);
  if(p != MUIV_NList_Active_Off)
  {
    struct MailServerNode *msn = NULL;

    DoMethod(data->LV_IMAP, MUIM_NList_GetEntry, p, &msn);
    if(msn != NULL && msn->useCount == 0)
    {
      unsigned int oldSSLFlags = msn->flags & (MSF_SEC_TLS | MSF_SEC_SSL);

      GetMUIString(msn->description, data->ST_IMAPDESC, sizeof(msn->description));
      GetMUIString(msn->hostname, data->ST_IMAPHOST, sizeof(msn->hostname));
      GetMUIString(msn->username, data->ST_IMAPUSER, sizeof(msn->username));
      GetMUIString(msn->password, data->ST_IMAPPASS, sizeof(msn->password));
      msn->notifyByRequester = GetMUICheck(data->CH_IMAP_NOTIFY_REQ);
      msn->notifyBySound = GetMUICheck(data->CH_IMAP_NOTIFY_SOUND);
      msn->notifyByCommand = GetMUICheck(data->CH_IMAP_NOTIFY_CMD);
      #if defined(__amigaos4__)
      msn->notifyByOS41System = GetMUICheck(data->CH_IMAP_NOTIFY_OS41SYSTEM);
      #endif
      GetMUIString(msn->notifySound, data->ST_IMAP_NOTIFY_SOUND, sizeof(msn->notifySound));
      GetMUIString(msn->notifyCommand, data->ST_IMAP_NOTIFY_CMD, sizeof(msn->notifyCommand));
      set(data->PO_IMAP_NOTIFY_SOUND, MUIA_Disabled, !msn->notifyBySound);
      set(data->BT_IMAP_NOTIFY_SOUND, MUIA_Disabled, !msn->notifyBySound);
      set(data->PO_IMAP_NOTIFY_CMD, MUIA_Disabled, !msn->notifyByCommand);

      if(GetMUICheck(data->CH_IMAPENABLED) == TRUE)
        setFlag(msn->flags, MSF_ACTIVE);
      else
        clearFlag(msn->flags, MSF_ACTIVE);

      if(GetMUICheck(data->CH_IMAPINTERVAL) == TRUE)
        setFlag(msn->flags, MSF_DOWNLOAD_PERIODICALLY);
      else
        clearFlag(msn->flags, MSF_DOWNLOAD_PERIODICALLY);

      if(GetMUICheck(data->CH_IMAPIDLE) == TRUE)
        setFlag(msn->flags, MSF_IMAP_IDLE);
      else
        clearFlag(msn->flags, MSF_IMAP_IDLE);

      set(data->NM_IMAPINTERVAL, MUIA_Disabled, hasServerDownloadPeriodically(msn) == FALSE);
      msn->downloadInterval = GetMUINumer(data->NM_IMAPINTERVAL);

      msn->port = GetMUIInteger(data->ST_IMAPPORT);

      switch(GetMUICycle(data->CY_IMAPSECURE))
      {
        case 1:
          setFlag(msn->flags, MSF_SEC_TLS);
          clearFlag(msn->flags, MSF_SEC_SSL);
        break;

        case 2:
          clearFlag(msn->flags, MSF_SEC_TLS);
          setFlag(msn->flags, MSF_SEC_SSL);
        break;

        default:
          clearFlag(msn->flags, MSF_SEC_TLS);
          clearFlag(msn->flags, MSF_SEC_SSL);
        break;
      }

      if(oldSSLFlags != (msn->flags & (MSF_SEC_TLS | MSF_SEC_SSL)))
      {
        if(hasServerSSL(msn) == TRUE)
        {
          nnset(data->LB_IMAPPORT, MUIA_Text_Contents, "993");
          if(msn->port == 143)
          {
            nnset(data->ST_IMAPPORT, MUIA_String_Integer, 993);
            msn->port = 993;
          }
        }
        else
        {
          nnset(data->LB_IMAPPORT, MUIA_Text_Contents, "143");
          if(msn->port == 993)
          {
            nnset(data->ST_IMAPPORT, MUIA_String_Integer, 143);
            msn->port = 143;
          }
        }
      }

      if((IsStrEmpty(msn->description) || strcmp(msn->description, tr(MSG_NewEntry)) == 0) &&
         (msn->username[0] != '\0' || msn->hostname[0] != '\0'))
        snprintf(msn->description, sizeof(msn->description), "%s@%s", msn->username, msn->hostname);

      set(data->CY_IMAPSECURE, MUIA_Disabled, G->sslCtx == NULL || msn->useCount > 0);
      set(obj, MUIA_ConfigPage_ConfigUpdate, cp_Identities);
      DoMethod(data->LV_IMAP, MUIM_NList_Redraw, p);
      RefreshServerInfo(data->LV_IMAP, data->TX_IMAP_IDENTITIES, data->TX_IMAP_PORT, data->TX_IMAP_SECURITY,
                        data->imapIdentityText, sizeof(data->imapIdentityText), data->imapPortText, sizeof(data->imapPortText), CE);
    }
  }

  RETURN(0);
  return 0;
}

///
/// DECLARE(TestIMAPConnection)
DECLARE(TestIMAPConnection)
{
  GETDATA;
  struct MailServerNode *msn = NULL;

  ENTER();

  DoMethod(data->LV_IMAP, MUIM_NList_GetEntry, MUIV_NList_GetEntry_Active, &msn);
  if(msn != NULL && msn->useCount == 0)
  {
    DoMethod(obj, METHOD(GUIToIMAP));

    LockMailServer(msn);
    msn->useCount++;
    data->guidedIMAPTest = data->setupIdentity != NULL && !data->setupSMTP &&
                           IsServerIdentity(msn, data->setupIdentity) ? data->setupIdentity : NULL;
    data->guidedIMAPServer = data->guidedIMAPTest != NULL ? msn : NULL;
    DoMethod(obj, METHOD(IMAPToGUI));

    if(DoAction(obj, TA_TestIMAPConnection,
      TT_TestIMAPConnection_MailServer, msn,
      TAG_DONE) == FALSE)
    {
      msn->useCount--;
      data->guidedIMAPTest = NULL;
      data->guidedIMAPServer = NULL;
      DoMethod(obj, METHOD(IMAPToGUI));
    }

    UnlockMailServer(msn);
  }

  RETURN(0);
  return 0;
}

///
/// EnsureIMAPServerID
// IMAP folders are stored under a path derived from the server ID, hence the
// ID must exist and stay stable before the first synchronization.
static void EnsureIMAPServerID(struct MailServerNode *msn)
{
  ENTER();

  if(msn->id == 0)
  {
    int id;

    do
    {
      id = rand();
    }
    while(id == 0 || IsUniqueMailServerID(&CE->imapServerList, id) == FALSE);

    msn->id = id;
  }

  LEAVE();
}

static BOOL IsIMAPSetupFolder(const struct MailServerNode *server, int folderID)
{
  return IsIMAPAccountFolder(server, folderID);
}

///
/// DECLARE(GetIMAPPreviewMailbox)
DECLARE(GetIMAPPreviewMailbox) // struct UserIdentityNode *identity, ULONG kind
{
  GETDATA;
  struct IMAPSetupPreview *preview;

  for(preview = data->imapPreviews; preview != NULL; preview = preview->next)
  {
    struct MailServerNode *server;
    const struct IMAPMailbox *special;

    if(msg->identity == NULL || preview->identityID != msg->identity->id)
      continue;
    // The server may have been removed while the settings window was open.
    server = FindMailServer(&CE->imapServerList, msg->identity->incomingServerID);
    if(server == NULL || server != preview->server || !IsServerIdentity(server, msg->identity) ||
       !IMAPSetupPreviewMatches(preview))
      continue;
    if(msg->kind == IMAP_MAILBOX_DRAFTS &&
       (!msg->identity->uploadDraftMail || IsIMAPSetupFolder(server, msg->identity->draftFolderID)))
      return 0;
    if(msg->kind == IMAP_MAILBOX_SENT &&
       (!msg->identity->uploadSentMail || IsIMAPSetupFolder(server, msg->identity->sentFolderID)))
      return 0;
    special = FindUniqueIMAPMailbox(preview->mailboxes, msg->kind);
    return (IPTR)(special != NULL ? special->name : NULL);
  }
  return 0;
}

///
/// DECLARE(CommitIMAPPreviews)
DECLARE(CommitIMAPPreviews)
{
  GETDATA;
  struct IMAPSetupPreview *preview;

  for(preview = data->imapPreviews; preview != NULL; preview = preview->next)
  {
    struct MailServerNode *server = NULL;
    struct MailServerNode *candidate;
    struct IMAPMailbox *mailbox;
    const struct IMAPMailbox *drafts = FindUniqueIMAPMailbox(preview->mailboxes, IMAP_MAILBOX_DRAFTS);
    const struct IMAPMailbox *sent = FindUniqueIMAPMailbox(preview->mailboxes, IMAP_MAILBOX_SENT);
    const struct IMAPMailbox *trash = FindUniqueIMAPMailbox(preview->mailboxes, IMAP_MAILBOX_TRASH);
    const struct IMAPMailbox *junk = FindUniqueIMAPMailbox(preview->mailboxes, IMAP_MAILBOX_JUNK);
    const struct IMAPMailbox *archive = FindUniqueIMAPMailbox(preview->mailboxes, IMAP_MAILBOX_ARCHIVE);
    struct Folder *draftFolder = NULL, *sentFolder = NULL;
    struct Folder *trashFolder = NULL, *junkFolder = NULL, *archiveFolder = NULL;
    struct UserIdentityNode *identity = FindUserIdentityByID(&CE->userIdentityList, preview->identityID);

    IterateList(&CE->imapServerList, struct MailServerNode *, candidate)
    {
      if(candidate == preview->server)
      {
        server = candidate;
        break;
      }
    }

    if(server == NULL)
      continue;
    if(!IMAPSetupPreviewMatches(preview))
    {
      ER_NewError(tr(MSG_CO_IMAP_SYNC_FAILURE), server->hostname);
      continue;
    }

    EnsureIMAPServerID(server);
    for(mailbox = preview->mailboxes; mailbox != NULL; mailbox = mailbox->next)
    {
      struct Folder *folder = (struct Folder *)DoMethod(G->App, MUIM_YAMApplication_EnsureIMAPFolder,
                                      server, mailbox->name, (IPTR)mailbox->delimiter, (IPTR)mailbox->sortOrder);
      if(folder == NULL)
      {
        ER_NewError(tr(MSG_CO_IMAP_SYNC_FAILURE), server->hostname);
        return FALSE;
      }
      if(mailbox == drafts) draftFolder = folder;
      if(mailbox == sent) sentFolder = folder;
      if(mailbox == trash) trashFolder = folder;
      if(mailbox == junk) junkFolder = folder;
      if(mailbox == archive) archiveFolder = folder;
    }

    if(server->imapUseServerFolders == TRUE)
    {
      if(server->imapTrashFolderID == 0 && trashFolder != NULL) server->imapTrashFolderID = trashFolder->ID;
      if(server->imapJunkFolderID == 0 && junkFolder != NULL) server->imapJunkFolderID = junkFolder->ID;
      if(server->imapArchiveFolderID == 0 && archiveFolder != NULL) server->imapArchiveFolderID = archiveFolder->ID;
    }

    if(identity != NULL && identity->incomingType == MST_IMAP &&
       identity->incomingServerID == server->id)
    {
      if(identity->uploadDraftMail == TRUE && draftFolder != NULL &&
         !IsIMAPSetupFolder(server, identity->draftFolderID))
        identity->draftFolderID = draftFolder->ID;
      if(identity->uploadSentMail == TRUE && sentFolder != NULL &&
         !IsIMAPSetupFolder(server, identity->sentFolderID))
      {
        identity->sentFolderID = sentFolder->ID;
        strlcpy(identity->sentFolderName, sentFolder->Name, sizeof(identity->sentFolderName));
      }
    }
  }

  ClearIMAPSetupPreviews(data);
  return TRUE;
}

///
/// DECLARE(DiscardIMAPPreviews)
DECLARE(DiscardIMAPPreviews)
{
  GETDATA;

  ClearIMAPSetupPreviews(data);
  return 0;
}

///
/// DECLARE(SyncIMAPMailboxes)
DECLARE(SyncIMAPMailboxes)
{
  GETDATA;
  struct MailServerNode *msn = NULL;

  ENTER();

  DoMethod(data->LV_IMAP, MUIM_NList_GetEntry, MUIV_NList_GetEntry_Active, &msn);
  if(msn != NULL && msn->useCount == 0)
  {
    DoMethod(obj, METHOD(GUIToIMAP));
    EnsureIMAPServerID(msn);

    LockMailServer(msn);
    msn->useCount++;
    DoMethod(obj, METHOD(IMAPToGUI));

    if(DoAction(obj, TA_SyncIMAPMailboxes,
      TT_SyncIMAPMailboxes_MailServer, msn,
      TAG_DONE) == FALSE)
    {
      msn->useCount--;
      DoMethod(obj, METHOD(IMAPToGUI));
    }

    UnlockMailServer(msn);
  }

  RETURN(0);
  return 0;
}

///
/// DECLARE(AddIMAPEntry)
DECLARE(AddIMAPEntry)
{
  GETDATA;
  struct MailServerNode *msn;

  ENTER();

  if((msn = CreateNewMailServer(MST_IMAP, CE, IsMinListEmpty(&CE->imapServerList))) != NULL)
  {
    EnsureIMAPServerID(msn);
    DoMethod(data->LV_IMAP, MUIM_NList_InsertSingle, msn, MUIV_NList_Insert_Bottom);
    AddTail((struct List *)&CE->imapServerList, (struct Node *)msn);
    set(data->LV_IMAP, MUIA_NList_Active, MUIV_List_Active_Bottom);
    set(_win(obj), MUIA_Window_ActiveObject, data->ST_IMAPDESC);
  }

  RETURN(0);
  return 0;
}

///
/// DECLARE(DeleteIMAPEntry)
DECLARE(DeleteIMAPEntry)
{
  GETDATA;
  struct MailServerNode *msn = NULL;

  ENTER();

  DoMethod(data->LV_IMAP, MUIM_NList_GetEntry, MUIV_NList_GetEntry_Active, &msn);
  if(msn != NULL && msn->useCount == 0)
  {
    if(!ConfirmServerRemoval(obj, CE, msn))
      return 0;

    ClearIncomingServerAssociations(CE, msn);
    DoMethod(data->LV_IMAP, MUIM_NList_Remove, MUIV_NList_Remove_Active);
    Remove((struct Node *)msn);
    DeleteMailServer(msn);
    set(obj, MUIA_ConfigPage_ConfigUpdate, cp_Identities);
  }

  RETURN(0);
  return 0;
}

///
/// DECLARE(SMTPToGUI)
// fills form with data from selected list entry
DECLARE(SMTPToGUI)
{
  GETDATA;
  struct MailServerNode *msn = NULL;

  ENTER();

  // get the currently selected SMTP server
  DoMethod(data->LV_SMTP, MUIM_NList_GetEntry, MUIV_NList_GetEntry_Active, &msn);

  // make sure to disable GUI elements
  if(msn == NULL || msn->useCount > 0)
    set(data->BT_SDEL, MUIA_Disabled, TRUE);
  else
    set(data->BT_SDEL, MUIA_Disabled, FALSE);

  set(data->CH_SMTPENABLED, MUIA_Disabled, msn == NULL || msn->useCount > 0);
  set(data->ST_SMTPDESC, MUIA_Disabled, msn == NULL || msn->useCount > 0);
  set(data->ST_SMTPHOST, MUIA_Disabled, msn == NULL || msn->useCount > 0);
  set(data->ST_SMTPPORT, MUIA_Disabled, msn == NULL || msn->useCount > 0);
  set(data->BT_SMTPTEST, MUIA_Disabled, msn == NULL || msn->useCount > 0);
  set(data->CY_SMTPAUTH, MUIA_Disabled, msn == NULL || msn->useCount > 0);
  set(data->CH_SMTP8BIT, MUIA_Disabled, msn == NULL || msn->useCount > 0);
  set(data->BT_SMTP_APPLY, MUIA_Disabled, msn == NULL || msn->useCount > 0);
  set(data->CY_SMTPSECURE, MUIA_Disabled, msn == NULL || msn->useCount > 0 || G->sslCtx == NULL);
  set(data->ST_SMTPAUTHUSER, MUIA_Disabled, msn == NULL || msn->useCount > 0 || hasServerAuth(msn) == FALSE);
  set(data->ST_SMTPAUTHPASS, MUIA_Disabled, msn == NULL || msn->useCount > 0 || hasServerAuth(msn) == FALSE);

  if(msn != NULL)
  {
    // all notifies here are nnset() notifies so that we don't trigger any additional
    // notify or otherwise we would run into problems.

    nnset(data->CH_SMTPENABLED,     MUIA_Selected,                    isServerActive(msn));
    nnset(data->ST_SMTPDESC,        MUIA_String_Contents,             msn->description);
    nnset(data->ST_SMTPHOST,        MUIA_String_Contents,             msn->hostname);
    nnset(data->ST_SMTPPORT,        MUIA_String_Integer,              msn->port);
    nnset(data->ST_SMTPAUTHUSER,    MUIA_String_Contents,             msn->username);
    nnset(data->ST_SMTPAUTHPASS,    MUIA_String_Contents,             msn->password);
    nnset(data->CH_SMTP8BIT,        MUIA_Selected,                    hasServer8bit(msn));

    nnset(data->CY_SMTPSECURE, MUIA_Cycle_Active, MSF2SMTPSecMethod(msn));

    nnset(data->CY_SMTPAUTH, MUIA_Cycle_Active, hasServerAuth(msn) ? MSF2SMTPAuthMethod(msn)+1 : 0);

    if(hasServerSSL(msn) == TRUE)
      nnset(data->LB_SMTPPORT, MUIA_Text_Contents, "465");
    else if(hasServerTLS(msn) == TRUE)
      nnset(data->LB_SMTPPORT, MUIA_Text_Contents, "587");
    else
      nnset(data->LB_SMTPPORT, MUIA_Text_Contents, "25");
  }
  else
  {
    nnset(data->CH_SMTPENABLED, MUIA_Selected, FALSE);
    nnset(data->ST_SMTPDESC, MUIA_String_Contents, "");
    nnset(data->ST_SMTPHOST, MUIA_String_Contents, "");
    nnset(data->ST_SMTPPORT, MUIA_String_Integer, 25);
    nnset(data->LB_SMTPPORT, MUIA_Text_Contents, "25");
    nnset(data->ST_SMTPAUTHUSER, MUIA_String_Contents, "");
    nnset(data->ST_SMTPAUTHPASS, MUIA_String_Contents, "");
    nnset(data->CH_SMTP8BIT, MUIA_Selected, FALSE);
    nnset(data->CY_SMTPSECURE, MUIA_Cycle_Active, 0);
    nnset(data->CY_SMTPAUTH, MUIA_Cycle_Active, 0);
  }
  DoMethod(obj, METHOD(ShowSSLCertWarnings), data->GR_SMTP_VIRTROOT, data->GR_SMTP_SSLCERTWARNINGS, msn);
  RefreshServerInfo(data->LV_SMTP, data->TX_SMTP_IDENTITIES, data->TX_SMTP_PORT, data->TX_SMTP_SECURITY,
                    data->smtpIdentityText, sizeof(data->smtpIdentityText), data->smtpPortText, sizeof(data->smtpPortText), CE);

  RETURN(0);
  return 0;
}

///
/// DECLARE(GUIToSMTP)
// fills form data into selected list entry
DECLARE(GUIToSMTP)
{
  GETDATA;
  int p;

  ENTER();

  p = xget(data->LV_SMTP, MUIA_NList_Active);
  if(p != MUIV_NList_Active_Off)
  {
    struct MailServerNode *msn = NULL;

    DoMethod(data->LV_SMTP, MUIM_NList_GetEntry, p, &msn);
    if(msn != NULL)
    {
      unsigned int oldSSLFlags;

      GetMUIString(msn->description,  data->ST_SMTPDESC,     sizeof(msn->description));
      GetMUIString(msn->hostname,     data->ST_SMTPHOST,     sizeof(msn->hostname));
      GetMUIString(msn->username,     data->ST_SMTPAUTHUSER, sizeof(msn->username));
      GetMUIString(msn->password,     data->ST_SMTPAUTHPASS, sizeof(msn->password));

      if(GetMUICheck(data->CH_SMTPENABLED) == TRUE)
        setFlag(msn->flags, MSF_ACTIVE);
      else
        clearFlag(msn->flags, MSF_ACTIVE);

      // if the user hasn't yet entered an own account name or the default
      // account name is still present we go and set an automatic generated one
      if((IsStrEmpty(msn->description) || strcmp(msn->description, tr(MSG_NewEntry)) == 0) &&
         (msn->username[0] != '\0' || msn->hostname[0] != '\0'))
        snprintf(msn->description, sizeof(msn->description), "%s@%s", msn->username, msn->hostname);

      if(GetMUICheck(data->CH_SMTP8BIT) == TRUE)
        setFlag(msn->flags, MSF_ALLOW_8BIT);
      else
        clearFlag(msn->flags, MSF_ALLOW_8BIT);

      // get the port number
      msn->port = GetMUIInteger(data->ST_SMTPPORT);

      // remember the current flags of the server
      oldSSLFlags = msn->flags;

      switch(GetMUICycle(data->CY_SMTPSECURE))
      {
        // TLSv1 secure connection (STARTTLS)
        case 1:
        {
          setFlag(msn->flags, MSF_SEC_TLS);
          clearFlag(msn->flags, MSF_SEC_SSL);
        }
        break;

        // SSLv3 secure connection (SSL/TLS)
        case 2:
        {
          clearFlag(msn->flags, MSF_SEC_TLS);
          setFlag(msn->flags, MSF_SEC_SSL);
        }
        break;

        // no secure connection
        default:
        {
          clearFlag(msn->flags, MSF_SEC_TLS);
          clearFlag(msn->flags, MSF_SEC_SSL);
        }
        break;
      }

      // check if the user changed something on the SSL/TLS options and
      // update the port accordingly
      if(oldSSLFlags != msn->flags)
      {
        if(hasServerSSL(msn) == TRUE)
        {
          nnset(data->LB_SMTPPORT, MUIA_Text_Contents, "465");
          // adapt the port only if was the standard port for the previous security type before
          if((isFlagSet(oldSSLFlags, MSF_SEC_TLS) && msn->port == 587) ||
             (isFlagClear(oldSSLFlags, MSF_SEC_TLS) && isFlagClear(oldSSLFlags, MSF_SEC_SSL) && msn->port == 25))
          {
            nnset(data->ST_SMTPPORT, MUIA_String_Integer, 465);
            msn->port = 465;
          }
        }
        else if(hasServerTLS(msn) == TRUE)
        {
          nnset(data->LB_SMTPPORT, MUIA_Text_Contents, "587");
          // adapt the port only if was the standard port for the previous security type before
          if((isFlagSet(oldSSLFlags, MSF_SEC_SSL) && msn->port == 465) ||
             (isFlagClear(oldSSLFlags, MSF_SEC_TLS) && isFlagClear(oldSSLFlags, MSF_SEC_SSL) && msn->port == 25))
          {
            nnset(data->ST_SMTPPORT, MUIA_String_Integer, 587);
            msn->port = 587;
          }
        }
        else
        {
          nnset(data->LB_SMTPPORT, MUIA_Text_Contents, "25");
          // adapt the port only if was the standard port for the previous security type before
          if((isFlagSet(oldSSLFlags, MSF_SEC_SSL) && msn->port == 465) ||
             (isFlagSet(oldSSLFlags, MSF_SEC_TLS) && msn->port == 587))
          {
            nnset(data->ST_SMTPPORT, MUIA_String_Integer, 25);
            msn->port = 25;
          }
        }
      }

      switch(GetMUICycle(data->CY_SMTPAUTH))
      {
        // No Authentication
        case 0:
        {
          clearFlag(msn->flags, MSF_AUTH);
          clearFlag(msn->flags, MSF_AUTH_AUTO);
          clearFlag(msn->flags, MSF_AUTH_DIGEST);
          clearFlag(msn->flags, MSF_AUTH_CRAM);
          clearFlag(msn->flags, MSF_AUTH_LOGIN);
          clearFlag(msn->flags, MSF_AUTH_PLAIN);
        }
        break;

        // Auto
        case 1:
        {
          setFlag(msn->flags, MSF_AUTH);
          setFlag(msn->flags, MSF_AUTH_AUTO);
          clearFlag(msn->flags, MSF_AUTH_DIGEST);
          clearFlag(msn->flags, MSF_AUTH_CRAM);
          clearFlag(msn->flags, MSF_AUTH_LOGIN);
          clearFlag(msn->flags, MSF_AUTH_PLAIN);
        }
        break;

        // DIGEST-MD5
        case 2:
        {
          setFlag(msn->flags, MSF_AUTH);
          clearFlag(msn->flags, MSF_AUTH_AUTO);
          setFlag(msn->flags, MSF_AUTH_DIGEST);
          clearFlag(msn->flags, MSF_AUTH_CRAM);
          clearFlag(msn->flags, MSF_AUTH_LOGIN);
          clearFlag(msn->flags, MSF_AUTH_PLAIN);
        }
        break;

        // CRAM-MD5
        case 3:
        {
          setFlag(msn->flags, MSF_AUTH);
          clearFlag(msn->flags, MSF_AUTH_AUTO);
          clearFlag(msn->flags, MSF_AUTH_DIGEST);
          setFlag(msn->flags, MSF_AUTH_CRAM);
          clearFlag(msn->flags, MSF_AUTH_LOGIN);
          clearFlag(msn->flags, MSF_AUTH_PLAIN);
        }
        break;

        // LOGIN
        case 4:
        {
          setFlag(msn->flags, MSF_AUTH);
          clearFlag(msn->flags, MSF_AUTH_AUTO);
          clearFlag(msn->flags, MSF_AUTH_DIGEST);
          clearFlag(msn->flags, MSF_AUTH_CRAM);
          setFlag(msn->flags, MSF_AUTH_LOGIN);
          clearFlag(msn->flags, MSF_AUTH_PLAIN);
        }
        break;

        // PLAIN
        case 5:
        {
          setFlag(msn->flags, MSF_AUTH);
          clearFlag(msn->flags, MSF_AUTH_AUTO);
          clearFlag(msn->flags, MSF_AUTH_DIGEST);
          clearFlag(msn->flags, MSF_AUTH_CRAM);
          clearFlag(msn->flags, MSF_AUTH_LOGIN);
          setFlag(msn->flags, MSF_AUTH_PLAIN);
        }
        break;
      }

      if(GetMUICycle(data->CY_SMTPAUTH) > 0)
      {
        set(data->ST_SMTPAUTHUSER, MUIA_Disabled, FALSE);
        set(data->ST_SMTPAUTHPASS, MUIA_Disabled, FALSE);
      }
      else
      {
        set(data->ST_SMTPAUTHUSER, MUIA_Disabled, TRUE);
        set(data->ST_SMTPAUTHPASS, MUIA_Disabled, TRUE);
      }

      // we also have to update the SMTP Server Array
      // in case the user changes to the Identities
      // config page
      set(obj, MUIA_ConfigPage_ConfigUpdate, cp_Identities);

      // redraw the list
      DoMethod(data->LV_SMTP, MUIM_NList_Redraw, p);
      RefreshServerInfo(data->LV_SMTP, data->TX_SMTP_IDENTITIES, data->TX_SMTP_PORT, data->TX_SMTP_SECURITY,
                        data->smtpIdentityText, sizeof(data->smtpIdentityText), data->smtpPortText, sizeof(data->smtpPortText), CE);
    }
  }

  RETURN(0);
  return 0;
}

///
/// DECLARE(TestSMTPConnection)
DECLARE(TestSMTPConnection)
{
  GETDATA;
  int p;

  ENTER();

  p = xget(data->LV_SMTP, MUIA_NList_Active);
  if(p != MUIV_NList_Active_Off)
  {
    struct MailServerNode *msn = NULL;

    DoMethod(data->LV_SMTP, MUIM_NList_GetEntry, p, &msn);
    if(msn != NULL && msn->useCount == 0)
    {
      struct UserIdentityNode *uin;

      // make sure we have an up-to-date server structure
      DoMethod(obj, METHOD(GUIToSMTP));

      // we need a fake user identity to place the SMTP server into
      if((uin = CreateNewUserIdentity(CE)) != NULL)
      {
        uin->smtpServer = msn;

        // mark the server as "in use" and try to establish a connection
        LockMailServer(msn);
        msn->useCount += 2;

        DoMethod(obj, METHOD(SMTPToGUI));
        data->guidedSMTPTest = data->setupIdentity != NULL && data->setupSMTP ? data->setupIdentity : NULL;
        data->guidedSMTPServer = data->guidedSMTPTest != NULL ? msn : NULL;

        if(DoAction(obj, TA_SendMails,
          TT_SendMails_UserIdentity, uin,
          TT_SendMails_Mode, SENDMAIL_ALL_USER,
          TT_SendMails_Flags, SENDF_TEST_CONNECTION,
          TAG_DONE) == FALSE)
        {
          // setting up the thread failed, revert all changes
          DeleteUserIdentity(uin);
          msn->useCount -= 2;
          data->guidedSMTPTest = NULL;
          data->guidedSMTPServer = NULL;
          DoMethod(obj, METHOD(SMTPToGUI));
        }

        // when the thread eventually terminates it will call the MUIM_ThreadFinished method

        UnlockMailServer(msn);
      }
    }
  }

  RETURN(0);
  return 0;
}

///
/// DECLARE(AddSMTPEntry)
// adds a new entry to the SMTP account list
DECLARE(AddSMTPEntry)
{
  GETDATA;
  struct MailServerNode *msn;

  ENTER();

  if((msn = CreateNewMailServer(MST_SMTP, CE, IsMinListEmpty(&CE->smtpServerList))) != NULL)
  {
    if(IsMinListEmpty(&CE->smtpServerList) == TRUE && data->setupIdentity == NULL)
    {
      struct UserIdentityNode *uin;

      // the first SMTP server becomes the default of all identities without one
      IterateList(&CE->userIdentityList, struct UserIdentityNode *, uin)
      {
        if(uin->smtpServer == NULL)
          uin->smtpServer = msn;
      }
    }

    DoMethod(data->LV_SMTP, MUIM_NList_InsertSingle, msn, MUIV_NList_Insert_Bottom);

    // add the server to the list
    AddTail((struct List *)&CE->smtpServerList, (struct Node *)msn);

    // set the new entry active and focus its description.
    set(data->LV_SMTP, MUIA_NList_Active, MUIV_List_Active_Bottom);
    set(obj, MUIA_ConfigPage_ConfigUpdate, cp_Identities);
    set(_win(obj), MUIA_Window_ActiveObject, data->ST_SMTPDESC);
  }

  RETURN(0);
  return 0;
}

///
/// DECLARE(DeleteSMTPEntry)
// deletes an entry from the SMTP account list
DECLARE(DeleteSMTPEntry)
{
  GETDATA;
  struct MailServerNode *msn = NULL;

  ENTER();

  DoMethod(data->LV_SMTP, MUIM_NList_GetEntry, MUIV_NList_GetEntry_Active, &msn);

  if(msn != NULL && msn->useCount == 0)
  {
    struct UserIdentityNode *uin;
    struct MailServerNode *replacement;

    if(!ConfirmServerRemoval(obj, CE, msn))
      return 0;

    DoMethod(data->LV_SMTP, MUIM_NList_Remove, MUIV_NList_Remove_Active);

    // remove it from the internal mail server list as well.
    Remove((struct Node *)msn);
    replacement = GetMailServer(&CE->smtpServerList, 0);
    IterateList(&CE->userIdentityList, struct UserIdentityNode *, uin)
    {
      if(uin->smtpServer == msn)
        uin->smtpServer = replacement;
    }

    FreeSysObject(ASOT_NODE, msn);
    set(obj, MUIA_ConfigPage_ConfigUpdate, cp_Identities);
  }
  else if(msn != NULL)
    ER_NewError(tr(MSG_CO_CONFIG_IS_LOCKED));

  RETURN(0);
  return 0;
}

///
/// DECLARE(PlaySound)
// plays sound file referred by the string gadget
DECLARE(PlaySound) // Object *strObj
{
  char *file;

  ENTER();

  file = (char *)xget(msg->strObj, MUIA_String_Contents);
  if(IsStrEmpty(file) == FALSE)
    PlaySound(file);

  RETURN(0);
  return 0;
}

///
/// DECLARE(ShowSSLCertWarnings)
DECLARE(ShowSSLCertWarnings) // Object *vroot, Object *group, struct MailServerNode *msn
{
  ENTER();

  // workaround for a bug in MUI 3.8
  // the surrounding virtual group must be put into change state as well, otherwise the
  // contents will not be refreshed correctly
  if(DoMethod(msg->vroot, MUIM_Group_InitChange))
  {
    if(DoMethod(msg->group, MUIM_Group_InitChange))
    {
      int failures = msg->msn != NULL ? msg->msn->certFailures : SSL_CERT_ERR_NONE;
      struct List *childList = (struct List *)xget(msg->group, MUIA_Group_ChildList);
      Object *cstate = (Object *)childList->lh_Head;
      Object *child;

      // remove all children first in any case
      while((child = NextObject(&cstate)) != NULL)
      {
        DoMethod(msg->group, OM_REMMEMBER, child);
        MUI_DisposeObject(child);
      }

      if(failures != SSL_CERT_ERR_NONE)
      {
        Object *clear;

        DoMethod(msg->group, OM_ADDMEMBER, HBarT(tr(MSG_CO_ACCEPTED_SERVER_CERT_WARNINGS)), End);

        if(isFlagSet(failures, SSL_CERT_ERR_UNTRUSTED))
          DoMethod(msg->group, OM_ADDMEMBER, TextObject, MUIA_Text_Copy, FALSE, MUIA_Text_Contents, tr(MSG_SSL_CERT_WARNING_UNTRUSTED), End);

        if(isFlagSet(failures, SSL_CERT_ERR_IDMISMATCH))
          DoMethod(msg->group, OM_ADDMEMBER, TextObject, MUIA_Text_Copy, FALSE, MUIA_Text_Contents, tr(MSG_SSL_CERT_WARNING_IDMISMATCH), End);

        if(isFlagSet(failures, SSL_CERT_ERR_NOTYETVALID))
          DoMethod(msg->group, OM_ADDMEMBER, TextObject, MUIA_Text_Copy, FALSE, MUIA_Text_Contents, tr(MSG_SSL_CERT_WARNING_NOTYETVALID), End);

        if(isFlagSet(failures, SSL_CERT_ERR_EXPIRED))
          DoMethod(msg->group, OM_ADDMEMBER, TextObject, MUIA_Text_Copy, FALSE, MUIA_Text_Contents, tr(MSG_SSL_CERT_WARNING_EXPIRED), End);

        if(isFlagSet(failures, SSL_CERT_ERR_SIGINVALID))
          DoMethod(msg->group, OM_ADDMEMBER, TextObject, MUIA_Text_Copy, FALSE, MUIA_Text_Contents, tr(MSG_SSL_CERT_WARNING_SIGINVALID), End);

        if(isFlagSet(failures, SSL_CERT_ERR_OTHER))
          DoMethod(msg->group, OM_ADDMEMBER, TextObject, MUIA_Text_Copy, FALSE, MUIA_Text_Contents, tr(MSG_SSL_CERT_WARNING_OTHER), End);

        clear = MakeButton(tr(MSG_CO_CLEAR_SERVER_CERT_WARNINGS));
        DoMethod(clear, MUIM_Notify, MUIA_Pressed, FALSE, obj, 4, METHOD(ClearSSLCertWarnings), msg->vroot, msg->group, msg->msn);

        DoMethod(msg->group, OM_ADDMEMBER, HGroup,
          Child, HSpace(0),
          Child, clear,
          End);
      }
      else
      {
        // just (re)add a spacer if no warnings were ignored
        DoMethod(msg->group, OM_ADDMEMBER, HSpace(0));
      }

      DoMethod(msg->group, MUIM_Group_ExitChange);
    }
    DoMethod(msg->vroot, MUIM_Group_ExitChange);
  }

  RETURN(0);
  return 0;
}

///
/// DECLARE(ClearSSLCertWarnings)
DECLARE(ClearSSLCertWarnings) // Object *vroot, Object *group, struct MailServerNode *msn
{
  ENTER();

  // reset all errors and remove the previous list of errors
  msg->msn->certFailures = SSL_CERT_ERR_NONE;
  // we must push the method instead of calling it directly, because this method
  // is called from within an OM_SET method (MUIA_Pressed=FALSE) and the update
  // will dispose the button object. This must crash, because the OM_SET method
  // will continue after the MUI_DisposeObject() call.
  DoMethod(_app(obj), MUIM_Application_PushMethod, obj, 4, METHOD(ShowSSLCertWarnings), msg->vroot, msg->group, msg->msn);

  RETURN(0);
  return 0;
}

///
