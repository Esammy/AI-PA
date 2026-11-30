"""
Google OAuth2 service for Calendar and Email integration.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone as dt_timezone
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

    # ✅ Phase 1: Combined OAuth Scopes (Calendar + Gmail)
    # Request all scopes in one OAuth flow for better UX
    ALL_SCOPES = [
        # Calendar scopes
        'https://www.googleapis.com/auth/calendar',
        'https://www.googleapis.com/auth/calendar.events',
        
        # Gmail scopes
        'https://www.googleapis.com/auth/gmail.send',
        'https://www.googleapis.com/auth/gmail.readonly',
        
        # User info scopes (needed for both services)
        'https://www.googleapis.com/auth/userinfo.email',
        'https://www.googleapis.com/auth/userinfo.profile',
    ]
    
    # Keep old scopes for backward compatibility (reference only)
    # These are now aliases to ALL_SCOPES
    CALENDAR_SCOPES = ALL_SCOPES
    EMAIL_SCOPES = ALL_SCOPES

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
        
        ✅ Phase 1: Now requests ALL scopes (Calendar + Gmail) regardless of service_type.
        This allows users to authorize once and get both services.
        
        Args:
            service_type: 'google_calendar' or 'google_email' (for routing/logging only)
            state: Optional state parameter for OAuth flow
        
        Returns:
            Authorization URL
        """
        # Always use ALL_SCOPES to get both Calendar and Gmail access
        scopes = self.ALL_SCOPES
        
        logger.info(
            f"Generating OAuth URL for {service_type} with combined scopes "
            f"(Calendar + Gmail): {len(scopes)} scopes"
        )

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
        
        ✅ Phase 1: Now handles combined scopes (Calendar + Gmail).
        Always requests ALL_SCOPES regardless of service_type.
        
        Args:
            code: Authorization code from OAuth callback
            service_type: 'google_calendar' or 'google_email' (for logging only)
        
        Returns:
            Dictionary with tokens and user info
        """
        # Always use ALL_SCOPES to get both Calendar and Gmail access
        scopes = self.ALL_SCOPES
        
        logger.info(
            f"Exchanging OAuth code for {service_type} with combined scopes "
            f"(Calendar + Gmail): {len(scopes)} scopes"
        )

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
        # Google may grant additional scopes (like 'openid', 'email', 'profile') which is acceptable
        # The oauthlib library is too strict about scope validation, so we'll use direct HTTP request
        # to bypass the strict validation while still getting valid credentials
        import requests
        from google.oauth2.credentials import Credentials
        
        # Make direct token exchange request to avoid strict scope validation
        token_response = requests.post(
            'https://oauth2.googleapis.com/token',
            data={
                'code': code,
                'client_id': self.client_id,
                'client_secret': self.client_secret,
                'redirect_uri': self.redirect_uri,
                'grant_type': 'authorization_code',
            },
            headers={
                'Content-Type': 'application/x-www-form-urlencoded',
            }
        )
        
        if token_response.status_code != 200:
            error_text = token_response.text
            try:
                error_json = token_response.json()
                error_text = error_json.get('error_description', error_json.get('error', error_text))
            except:
                pass
            raise ValueError(f"Token exchange failed: {error_text}")
        
        token_json = token_response.json()
        
        # Get granted scopes from response (Google may have added additional scopes)
        granted_scopes = token_json.get('scope', '').split() if token_json.get('scope') else scopes
        
        # Create credentials object
        credentials = Credentials(
            token=token_json.get('access_token'),
            refresh_token=token_json.get('refresh_token'),
            token_uri='https://oauth2.googleapis.com/token',
            client_id=self.client_id,
            client_secret=self.client_secret,
            scopes=granted_scopes,
        )
        
        # Log if additional scopes were granted
        if set(granted_scopes) != set(scopes):
            additional = set(granted_scopes) - set(scopes)
            logger.info(f"Google granted additional scopes (acceptable): {additional}")
        
        if not credentials or not credentials.token:
            raise ValueError("Failed to obtain valid OAuth credentials")

        # Get user info
        user_info = self._get_user_info(credentials)
        email = user_info.get('email', '')
        
        # If email not found, try to get it from calendar API as fallback
        if not email:
            try:
                logger.warning("Email not found in user_info, trying Calendar API")
                calendar_service = build('calendar', 'v3', credentials=credentials)
                calendar_list = calendar_service.calendarList().list().execute()
                # Try to get email from calendar metadata
                for calendar in calendar_list.get('items', []):
                    if calendar.get('primary'):
                        # Primary calendar might have organizer info
                        break
                # Alternative: try to get from calendar settings
                settings = calendar_service.settings().list().execute()
                logger.info(f"Calendar settings retrieved, but email still not found")
            except Exception as e:
                logger.error(f"Failed to get email from Calendar API fallback: {e}")

        # Credentials built from the raw token response carry no expiry, so
        # derive it from expires_in. Without this expires_at was always None
        # and every API call forced a token refresh first.
        expires_at = None
        if token_json.get('expires_in'):
            try:
                expires_at = timezone.now() + timedelta(seconds=int(token_json['expires_in']))
            except (TypeError, ValueError):
                expires_at = None
        if expires_at is None and credentials.expiry:
            if timezone.is_naive(credentials.expiry):
                # Make timezone-aware (assume UTC since Google OAuth returns UTC)
                expires_at = timezone.make_aware(credentials.expiry, dt_timezone.utc)
            else:
                expires_at = credentials.expiry
        
        return {
            'access_token': credentials.token,
            'refresh_token': credentials.refresh_token,
            'expires_at': expires_at,
            'token_uri': credentials.token_uri,
            'client_id': credentials.client_id,
            'client_secret': credentials.client_secret,
            'scopes': credentials.scopes,
            'service_account_id': email,
            'user_info': user_info,
        }

    def _get_user_info(self, credentials: Credentials) -> Dict[str, Any]:
        """Get user information from Google."""
        try:
            service = build('oauth2', 'v2', credentials=credentials)
            user_info = service.userinfo().get().execute()
            logger.info(f"Successfully retrieved user info: {user_info.get('email', 'N/A')}")
            return user_info
        except Exception as e:
            logger.error(f"Failed to get user info: {e}", exc_info=True)
            # Try to get email from token if available
            # The token might contain email in its claims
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
            # Convert naive datetime to timezone-aware (credentials.expiry is naive UTC)
            if credentials.expiry:
                if timezone.is_naive(credentials.expiry):
                    # Make timezone-aware (assume UTC since Google OAuth returns UTC)
                    service_connection.expires_at = timezone.make_aware(
                        credentials.expiry, 
                        dt_timezone.utc
                    )
                else:
                    service_connection.expires_at = credentials.expiry
            else:
                service_connection.expires_at = None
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
            scopes=self.ALL_SCOPES,  # Use combined scopes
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
        # Validate stored calendar_id - it should not be an email address
        stored_calendar_id = service_connection.calendar_id
        if stored_calendar_id:
            # Check if it's an email address (contains @)
            if '@' in stored_calendar_id:
                logger.warning(
                    f"Invalid calendar_id stored (email address): {stored_calendar_id}. "
                    f"Will fetch actual calendar ID."
                )
                # Clear the invalid calendar_id so we fetch a new one
                stored_calendar_id = None
            else:
                # Valid calendar_id (not an email), return it
                return stored_calendar_id

        # No valid calendar_id stored, fetch it from Google Calendar API
        try:
            service = self.get_calendar_service(service_connection)
            calendar_list = service.calendarList().list().execute()
            
            # Find primary calendar
            for calendar in calendar_list.get('items', []):
                if calendar.get('primary'):
                    calendar_id = calendar['id']
                    # Validate it's not an email address
                    if '@' not in calendar_id:
                        # Save the valid calendar_id
                        service_connection.calendar_id = calendar_id
                        service_connection.save(update_fields=['calendar_id'])
                        logger.info(f"Fetched and saved calendar_id: {calendar_id}")
                        return calendar_id
                    else:
                        logger.warning(
                            f"Google Calendar API returned email as calendar_id: {calendar_id}. "
                            f"Using 'primary' instead."
                        )
                        break
            
            # Fallback to 'primary' (this is the standard way to reference primary calendar)
            logger.info("Using 'primary' as calendar_id")
            service_connection.calendar_id = 'primary'
            service_connection.save(update_fields=['calendar_id'])
            return 'primary'
        except Exception as e:
            logger.error(f"Failed to get calendar ID: {e}", exc_info=True)
            # Fallback to 'primary' on error
            return 'primary'

    def get_gmail_service(self, service_connection: ServiceConnection):
        """
        ✅ Phase 1: Get Gmail API service client.
        
        Args:
            service_connection: ServiceConnection instance (google_email type)
        
        Returns:
            Gmail API service
        
        Raises:
            Exception: If token refresh fails or service unavailable
        """
        # Check and refresh token if needed
        if service_connection.needs_refresh:
            if not self.refresh_access_token(service_connection):
                raise Exception("Failed to refresh access token for Gmail service")

        # Reload from DB to get updated token
        service_connection.refresh_from_db()

        credentials = Credentials(
            token=service_connection.access_token,
            refresh_token=service_connection.refresh_token,
            token_uri='https://oauth2.googleapis.com/token',
            client_id=self.client_id,
            client_secret=self.client_secret,
            scopes=self.ALL_SCOPES,  # Use combined scopes
        )

        try:
            gmail_service = build('gmail', 'v1', credentials=credentials)
            logger.info(f"✅ Gmail service initialized for {service_connection.service_account_id}")
            return gmail_service
        except Exception as e:
            logger.error(f"Failed to build Gmail service: {e}", exc_info=True)
            raise Exception(f"Failed to initialize Gmail API service: {str(e)}") from e

