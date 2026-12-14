/***************************************************************************

 YAM - Yet Another Mailer
 Copyright (C) 2000-2025 YAM Open Source Team

 This program is free software; you can redistribute it and/or modify
 it under the terms of the GNU General Public License as published by
 the Free Software Foundation; either version 2 of the License, or
 (at your option) any later version.

***************************************************************************/

#include <ctype.h>
#include <stdio.h>
#include <string.h>

#include "YAM.h"
#include "YAM_stringsizes.h"
#include "YAM_utilities.h"

#include "MailServers.h"
#include "tcp/Connection.h"
#include "tcp/imap.h"
#include "tcp/ssl.h"

#include "Debug.h"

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
// read through untagged responses until the tagged command result arrives
static BOOL ReadTaggedResponse(struct Connection *conn, const char *tag)
{
  char line[SIZE_LINE];
  size_t tagLength = strlen(tag);
  size_t lineLength;
  size_t statusLength;
  const char *status;
  BOOL success = FALSE;
  int read;

  while((read = ReceiveLineFromHost(conn, line, sizeof(line))) > 0)
  {
    lineLength = strlen(line);
    if(lineLength > tagLength && strncmp(line, tag, tagLength) == 0 && line[tagLength] == ' ')
    {
      status = line + tagLength + 1;
      statusLength = strlen(status);
      success = statusLength >= 2 && strnicmp(status, "OK", 2) == 0 &&
                (status[2] == ' ' || status[2] == '\r' || status[2] == '\n' || status[2] == '\0');
      break;
    }
  }

  return success;
}

///
// test an IMAP account by establishing a session and authenticating
BOOL TestIMAPConnection(struct MailServerNode *msn)
{
  struct Connection *conn;
  BOOL success = FALSE;
  BOOL preauthenticated = FALSE;
  char line[SIZE_LINE];
  char command[SIZE_LINE];
  char tag[8];
  char *cursor;
  size_t remaining;
  size_t lineLength;
  int commandNumber = 1;
  int length;

  ENTER();

  if(msn == NULL || isIMAPServer(msn) == FALSE || IsStrEmpty(msn->hostname))
    goto out;

  if((conn = CreateConnection(TRUE)) != NULL)
  {
    if(ConnectToHost(conn, msn) == CONNECTERR_SUCCESS)
    {
      if(hasServerSSL(msn) == TRUE)
      {
        if(MakeSecureConnection(conn) == FALSE)
          goto cleanup;
      }

      if(ReceiveLineFromHost(conn, line, sizeof(line)) <= 0)
        goto cleanup;

      lineLength = strlen(line);
      if((lineLength < 5 || strnicmp(line, "* OK ", 5) != 0) &&
         (lineLength < 10 || strnicmp(line, "* PREAUTH ", 10) != 0))
        goto cleanup;

      preauthenticated = lineLength >= 10 && strnicmp(line, "* PREAUTH ", 10) == 0;

      if(hasServerTLS(msn) == TRUE)
      {
        snprintf(command, sizeof(command), "A%03d STARTTLS\r\n", commandNumber);
        snprintf(tag, sizeof(tag), "A%03d", commandNumber);
        if(SendLineToHost(conn, command) <= 0 || ReadTaggedResponse(conn, tag) == FALSE)
          goto cleanup;

        if(MakeSecureConnection(conn) == FALSE)
          goto cleanup;

        commandNumber++;
      }

      if(preauthenticated == TRUE)
      {
        success = TRUE;
      }
      else
      {
        if(IsStrEmpty(msn->username) || IsStrEmpty(msn->password))
          goto cleanup;

        length = snprintf(command, sizeof(command), "A%03d LOGIN ", commandNumber);
        if(length < 0 || (size_t)length >= sizeof(command))
          goto cleanup;

        cursor = command + length;
        remaining = sizeof(command) - (size_t)length;
        if(AppendQuotedString(&cursor, &remaining, msn->username, TRUE) == FALSE ||
           AppendQuotedString(&cursor, &remaining, msn->password, FALSE) == FALSE ||
           remaining < 3)
          goto cleanup;

        *cursor++ = '\r';
        *cursor++ = '\n';
        *cursor = '\0';

        snprintf(tag, sizeof(tag), "A%03d", commandNumber);
        if(SendSensitiveLineToHost(conn, command) > 0 && ReadTaggedResponse(conn, tag) == TRUE)
        {
          success = TRUE;
          commandNumber++;
        }
      }

      if(success == TRUE)
      {
        snprintf(command, sizeof(command), "A%03d LOGOUT\r\n", commandNumber);
        SendLineToHost(conn, command);
      }
    }

cleanup:
    DeleteConnection(conn);
  }

out:
  D(DBF_NET, "IMAP connection test for '%s' %s", msn != NULL ? msn->hostname : "(null)", success ? "succeeded" : "failed");
  RETURN(success);
  return success;
}
