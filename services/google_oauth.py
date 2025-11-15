"""
Google OAuth2 service for Calendar and Email integration.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any, Dict, Optional
from urllib.parse import urlencode

from django.conf import settings
from django.utils import timezone
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import Flow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from tenancy.models import ServiceConnection

logger = logging.getLogger(__name__)


class GoogleOAuthService:
    """Service for handling Google OAuth2 flows and API access."""

    # OAuth2 Scopes
    CALENDAR_SCOPES = [
        'https://www.googleapis.com/auth/calendar',
        'https://www.googleapis.com/auth/calendar.events',
    ]
    
    EMAIL_SCOPES = [
        'https://www.googleapis.com/auth/gmail.send',
        'https://www.googleapis.com/auth/gmail.readonly',
    ]

    def __init__(self):
        """Initialize Google OAuth service."""
        self.client_id = getattr(settings, 'GOOGLE_OAUTH_CLIENT_ID', '').strip()
        self.client_secret = getattr(settings, 'GOOGLE_OAUTH_CLIENT_SECRET', '').strip()
        self.redirect_uri = getattr(settings, 'GOOGLE_OAUTH_REDIRECT_URI', '').strip()
        
        # Debug logging - show first/last few chars for verification
        client_id_preview = f"{self.client_id[:15]}...{self.client_id[-10:]}" if len(self.client_id) > 25 else self.client_id
        logger.info(f"Google OAuth Config - Client ID: {client_id_preview} (length: {len(self.client_id)}), Secret: {'SET' if self.client_secret else 'NOT SET'}, Redirect: {self.redirect_uri}")
        
        if not all([self.client_id, self.client_secret, self.redirect_uri]):
            missing = []
            if not self.client_id:
                missing.append('GOOGLE_OAUTH_CLIENT_ID')
            if not self.client_secret:
                missing.append('GOOGLE_OAUTH_CLIENT_SECRET')
            if not self.redirect_uri:
                missing.append('GOOGLE_OAUTH_REDIRECT_URI')
            
            logger.warning(f"Google OAuth credentials not configured. Missing: {', '.join(missing)}")
            raise ValueError(f"Google OAuth credentials not configured. Missing: {', '.join(missing)}. Please set these in your .env file and restart the server.")

    def get_authorization_url(self, service_type: str, state: str = None) -> str:
        """
        Generate Google OAuth authorization URL.
        
        Args:
            service_type: 'google_calendar' or 'google_email'
            state: Optional state parameter for OAuth flow
        
        Returns:
            Authorization URL
        """
        if service_type == ServiceConnection.SERVICE_GOOGLE_CALENDAR:
            scopes = self.CALENDAR_SCOPES
        elif service_type == ServiceConnection.SERVICE_GOOGLE_EMAIL:
            scopes = self.EMAIL_SCOPES
        else:
            raise ValueError(f"Unsupported service type: {service_type}")

        flow = Flow.from_client_config(
            {
                'web': {
                    'client_id': self.client_id,
                    'client_secret': self.client_secret,
                    'auth_uri': 'https://accounts.google.com/o/oauth2/auth',
                    'token_uri': 'https://oauth2.googleapis.com/token',
                    'redirect_uris': [self.redirect_uri],
                }
            },
            scopes=scopes,
        )
        flow.redirect_uri = self.redirect_uri

        authorization_url, _ = flow.authorization_url(
            access_type='offline',
            include_granted_scopes='true',
            prompt='consent',  # Force consent to get refresh token
            state=state,
        )

        return authorization_url

    def exchange_code_for_tokens(self, code: str, service_type: str) -> Dict[str, Any]:
        """
        Exchange authorization code for access and refresh tokens.
        
        Args:
            code: Authorization code from OAuth callback
            service_type: 'google_calendar' or 'google_email'
        
        Returns:
            Dictionary with tokens and user info
        """
        if service_type == ServiceConnection.SERVICE_GOOGLE_CALENDAR:
            scopes = self.CALENDAR_SCOPES
        elif service_type == ServiceConnection.SERVICE_GOOGLE_EMAIL:
            scopes = self.EMAIL_SCOPES
        else:
            raise ValueError(f"Unsupported service type: {service_type}")

        flow = Flow.from_client_config(
            {
                'web': {
                    'client_id': self.client_id,
                    'client_secret': self.client_secret,
                    'auth_uri': 'https://accounts.google.com/o/oauth2/auth',
                    'token_uri': 'https://oauth2.googleapis.com/token',
                    'redirect_uris': [self.redirect_uri],
                }
            },
            scopes=scopes,
        )
        flow.redirect_uri = self.redirect_uri

        # Exchange code for tokens
        flow.fetch_token(code=code)

        credentials = flow.credentials

        # Get user info
        user_info = self._get_user_info(credentials)

        return {
            'access_token': credentials.token,
            'refresh_token': credentials.refresh_token,
            'expires_at': credentials.expiry if credentials.expiry else None,
            'token_uri': credentials.token_uri,
            'client_id': credentials.client_id,
            'client_secret': credentials.client_secret,
            'scopes': credentials.scopes,
            'service_account_id': user_info.get('email', ''),
            'user_info': user_info,
        }

    def _get_user_info(self, credentials: Credentials) -> Dict[str, Any]:
        """Get user information from Google."""
        try:
            service = build('oauth2', 'v2', credentials=credentials)
            user_info = service.userinfo().get().execute()
            return user_info
        except Exception as e:
            logger.error(f"Failed to get user info: {e}")
            return {}

    def refresh_access_token(self, service_connection: ServiceConnection) -> bool:
        """
        Refresh access token using refresh token.
        
        Args:
            service_connection: ServiceConnection instance
        
        Returns:
            True if refresh successful, False otherwise
        """
        if not service_connection.refresh_token:
            logger.error(f"No refresh token for {service_connection}")
            return False

        try:
            # Note: In production, decrypt tokens before use
            credentials = Credentials(
                token=service_connection.access_token,
                refresh_token=service_connection.refresh_token,
                token_uri='https://oauth2.googleapis.com/token',
                client_id=self.client_id,
                client_secret=self.client_secret,
            )

            # Refresh the token
            credentials.refresh(Request())

            # Update service connection
            service_connection.access_token = credentials.token
            if credentials.refresh_token:
                service_connection.refresh_token = credentials.refresh_token
            service_connection.expires_at = credentials.expiry
            service_connection.last_refreshed_at = timezone.now()
            service_connection.save()

            logger.info(f"Successfully refreshed token for {service_connection}")
            return True

        except Exception as e:
            logger.error(f"Failed to refresh token for {service_connection}: {e}")
            return False

    def get_calendar_service(self, service_connection: ServiceConnection):
        """
        Get Google Calendar API service client.
        
        Args:
            service_connection: ServiceConnection instance
        
        Returns:
            Google Calendar API service
        """
        # Check and refresh token if needed
        if service_connection.needs_refresh:
            if not self.refresh_access_token(service_connection):
                raise Exception("Failed to refresh access token")

        # Reload from DB to get updated token
        service_connection.refresh_from_db()

        credentials = Credentials(
            token=service_connection.access_token,
            refresh_token=service_connection.refresh_token,
            token_uri='https://oauth2.googleapis.com/token',
            client_id=self.client_id,
            client_secret=self.client_secret,
            scopes=self.CALENDAR_SCOPES,
        )

        return build('calendar', 'v3', credentials=credentials)

    def get_calendar_id(self, service_connection: ServiceConnection) -> str:
        """
        Get primary calendar ID for the user.
        
        Args:
            service_connection: ServiceConnection instance
        
        Returns:
            Calendar ID (usually 'primary')
        """
        if service_connection.calendar_id:
            return service_connection.calendar_id

        try:
            service = self.get_calendar_service(service_connection)
            calendar_list = service.calendarList().list().execute()
            
            # Find primary calendar
            for calendar in calendar_list.get('items', []):
                if calendar.get('primary'):
                    calendar_id = calendar['id']
                    service_connection.calendar_id = calendar_id
                    service_connection.save(update_fields=['calendar_id'])
                    return calendar_id
            
            # Fallback to 'primary'
            return 'primary'
        except Exception as e:
            logger.error(f"Failed to get calendar ID: {e}")
            return 'primary'

