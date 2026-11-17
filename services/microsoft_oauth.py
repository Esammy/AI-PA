"""
Microsoft OAuth2 service for Outlook Calendar and Email via Microsoft Graph API.
"""
from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any, Dict, Optional
from urllib.parse import urlencode

import requests
from django.conf import settings
from django.utils import timezone

from tenancy.models import ServiceConnection

logger = logging.getLogger(__name__)

GRAPH_BASE = "https://graph.microsoft.com/v1.0"
AUTH_ENDPOINT = "https://login.microsoftonline.com/common/oauth2/v2.0/authorize"
TOKEN_ENDPOINT = "https://login.microsoftonline.com/common/oauth2/v2.0/token"


class MicrosoftOAuthService:
    """Service for handling Microsoft OAuth2 flows and Graph API access (Outlook calendar + mail)."""

    SCOPES = [
        "https://graph.microsoft.com/Calendars.ReadWrite",
        "https://graph.microsoft.com/Mail.Read",
        "https://graph.microsoft.com/Mail.Send",
        "https://graph.microsoft.com/User.Read",
        "offline_access",
    ]

    def __init__(self):
        """Initialize Microsoft OAuth service."""
        self.client_id = getattr(settings, "OUTLOOK_CLIENT_ID", "").strip()
        self.client_secret = getattr(settings, "OUTLOOK_CLIENT_SECRET", "").strip()
        self.redirect_uri = getattr(settings, "OUTLOOK_REDIRECT_URI", "").strip()

        if not all([self.client_id, self.client_secret, self.redirect_uri]):
            missing = []
            if not self.client_id:
                missing.append("OUTLOOK_CLIENT_ID")
            if not self.client_secret:
                missing.append("OUTLOOK_CLIENT_SECRET")
            if not self.redirect_uri:
                missing.append("OUTLOOK_REDIRECT_URI")
            raise ValueError(
                f"Microsoft Outlook OAuth not configured. Missing: {', '.join(missing)}. "
                "Set these in your .env and restart the server."
            )

    def get_authorization_url(self, service_type: str, state: str) -> str:
        """Build Microsoft OAuth authorization URL."""
        scope_str = " ".join(self.SCOPES)
        params = {
            "client_id": self.client_id,
            "response_type": "code",
            "redirect_uri": self.redirect_uri,
            "scope": scope_str,
            "state": state,
            "response_mode": "query",
        }
        return f"{AUTH_ENDPOINT}?{urlencode(params)}"

    def exchange_code_for_tokens(self, code: str, service_type: str) -> Dict[str, Any]:
        """Exchange authorization code for access and refresh tokens."""
        data = {
            "client_id": self.client_id,
            "client_secret": self.client_secret,
            "code": code,
            "redirect_uri": self.redirect_uri,
            "grant_type": "authorization_code",
        }
        resp = requests.post(
            TOKEN_ENDPOINT,
            data=data,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            timeout=30,
        )
        if resp.status_code != 200:
            err = resp.text
            try:
                j = resp.json()
                err = j.get("error_description", j.get("error", err))
            except Exception:
                pass
            raise ValueError(f"Token exchange failed: {err}")

        token_json = resp.json()
        access_token = token_json.get("access_token")
        refresh_token = token_json.get("refresh_token")
        expires_in = token_json.get("expires_in", 3600)

        if not access_token:
            raise ValueError("No access_token in token response")

        expires_at = timezone.now() + timedelta(seconds=int(expires_in)) if expires_in else None
        email = self._get_user_email(access_token)

        return {
            "access_token": access_token,
            "refresh_token": refresh_token,
            "expires_at": expires_at,
            "service_account_id": email,
        }

    def _get_user_email(self, access_token: str) -> str:
        """Call Graph GET /me to get user principal name (email)."""
        try:
            r = requests.get(
                f"{GRAPH_BASE}/me",
                headers={"Authorization": f"Bearer {access_token}"},
                params={"$select": "mail,userPrincipalName"},
                timeout=10,
            )
            if r.status_code == 200:
                data = r.json()
                return data.get("mail") or data.get("userPrincipalName") or ""
        except Exception as e:
            logger.warning(f"Failed to get user email from Graph: {e}")
        return ""

    def refresh_access_token(self, service_connection: ServiceConnection) -> bool:
        """Refresh access token using refresh token."""
        if not service_connection.refresh_token:
            logger.error(f"No refresh token for {service_connection}")
            return False

        data = {
            "client_id": self.client_id,
            "client_secret": self.client_secret,
            "refresh_token": service_connection.refresh_token,
            "grant_type": "refresh_token",
        }
        resp = requests.post(
            TOKEN_ENDPOINT,
            data=data,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            timeout=30,
        )
        if resp.status_code != 200:
            logger.error(f"Outlook token refresh failed: {resp.status_code} {resp.text}")
            return False

        token_json = resp.json()
        access_token = token_json.get("access_token")
        refresh_token = token_json.get("refresh_token") or service_connection.refresh_token
        expires_in = token_json.get("expires_in", 3600)

        service_connection.access_token = access_token
        service_connection.refresh_token = refresh_token
        service_connection.expires_at = timezone.now() + timedelta(seconds=int(expires_in))
        service_connection.last_refreshed_at = timezone.now()
        service_connection.save()
        logger.info(f"Refreshed Outlook token for {service_connection}")
        return True

    def get_calendar_service(self, service_connection: ServiceConnection) -> "GraphCalendarClient":
        """Return a client that calls Graph calendar APIs with the connection token."""
        if service_connection.needs_refresh:
            if not self.refresh_access_token(service_connection):
                raise Exception("Failed to refresh Outlook access token")
            service_connection.refresh_from_db()
        return GraphCalendarClient(self, service_connection)

    def get_calendar_id(self, service_connection: ServiceConnection) -> str:
        """Get default calendar ID; store in service_connection.calendar_id if not set."""
        stored = (service_connection.calendar_id or "").strip()
        if stored:
            return stored

        try:
            client = self.get_calendar_service(service_connection)
            r = client._get("/me/calendar")
            if r.status_code == 200:
                data = r.json()
                cal_id = data.get("id", "")
                if cal_id:
                    service_connection.calendar_id = cal_id
                    service_connection.save(update_fields=["calendar_id"])
                    return cal_id
        except Exception as e:
            logger.warning(f"Failed to get Outlook calendar id: {e}")
        return ""


class GraphCalendarClient:
    """Thin client for Microsoft Graph calendar endpoints. Refreshes token on 401."""

    def __init__(self, oauth_service: MicrosoftOAuthService, connection: ServiceConnection):
        self._oauth = oauth_service
        self._connection = connection

    def _headers(self) -> Dict[str, str]:
        return {"Authorization": f"Bearer {self._connection.access_token}"}

    def _get(self, path: str, params: Optional[Dict] = None) -> requests.Response:
        url = f"{GRAPH_BASE}{path}" if path.startswith("/") else f"{GRAPH_BASE}/{path}"
        r = requests.get(url, headers=self._headers(), params=params or {}, timeout=30)
        if r.status_code == 401 and self._oauth.refresh_access_token(self._connection):
            self._connection.refresh_from_db()
            r = requests.get(url, headers=self._headers(), params=params or {}, timeout=30)
        return r

    def _post(self, path: str, json: Dict) -> requests.Response:
        url = f"{GRAPH_BASE}{path}" if path.startswith("/") else f"{GRAPH_BASE}/{path}"
        r = requests.post(
            url,
            headers={**self._headers(), "Content-Type": "application/json"},
            json=json,
            timeout=30,
        )
        if r.status_code == 401 and self._oauth.refresh_access_token(self._connection):
            self._connection.refresh_from_db()
            r = requests.post(
                url,
                headers={**self._headers(), "Content-Type": "application/json"},
                json=json,
                timeout=30,
            )
        return r

    def _delete(self, path: str) -> requests.Response:
        url = f"{GRAPH_BASE}{path}" if path.startswith("/") else f"{GRAPH_BASE}/{path}"
        r = requests.delete(url, headers=self._headers(), timeout=30)
        if r.status_code == 401 and self._oauth.refresh_access_token(self._connection):
            self._connection.refresh_from_db()
            r = requests.delete(url, headers=self._headers(), timeout=30)
        return r

    def list_events(self, start, end, calendar_id: Optional[str] = None) -> list:
        """List events in time range using calendarView."""
        start_str = start.strftime("%Y-%m-%dT%H:%M:%SZ")
        end_str = end.strftime("%Y-%m-%dT%H:%M:%SZ")
        if calendar_id:
            path = f"/me/calendars/{calendar_id}/calendarView"
        else:
            path = "/me/calendar/calendarView"
        params = {
            "startDateTime": start_str,
            "endDateTime": end_str,
            "$select": "id,subject,bodyPreview,start,end,location,attendees,organizer",
            "$orderby": "start/dateTime",
        }
        r = self._get(path, params=params)
        if r.status_code != 200:
            logger.warning(f"Graph list_events failed: {r.status_code} {r.text}")
            return []
        return r.json().get("value", [])

    def create_event(
        self,
        subject: str,
        start,
        end,
        body: str = "",
        location: str = "",
        attendees: Optional[list] = None,
        calendar_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Create a calendar event. Returns created event dict with id."""
        payload = {
            "subject": subject,
            "start": {"dateTime": start.strftime("%Y-%m-%dT%H:%M:%S"), "timeZone": "UTC"},
            "end": {"dateTime": end.strftime("%Y-%m-%dT%H:%M:%S"), "timeZone": "UTC"},
        }
        if body:
            payload["body"] = {"contentType": "text", "content": body}
        if location:
            payload["location"] = {"displayName": location}
        if attendees:
            payload["attendees"] = [{"emailAddress": {"address": a, "name": a}} for a in attendees]

        path = f"/me/calendars/{calendar_id}/events" if calendar_id else "/me/calendar/events"
        r = self._post(path, payload)
        if r.status_code not in (200, 201):
            raise ValueError(f"Graph create event failed: {r.status_code} {r.text}")
        return r.json()

    def delete_event(self, event_id: str, calendar_id: Optional[str] = None) -> bool:
        """Delete an event by id."""
        path = (
            f"/me/calendars/{calendar_id}/events/{event_id}"
            if calendar_id
            else f"/me/calendar/events/{event_id}"
        )
        r = self._delete(path)
        return r.status_code in (204, 200)
