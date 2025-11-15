# Calendar OAuth2 Implementation Plan

## Overview
Implement flexible OAuth2 integration for Google Calendar that allows users to grant access optionally during signup/login or anytime after. Agents will intelligently check for access and inform users when access is needed.

## Architecture Design

### 1. Database Model: `ServiceConnection`

```python
ServiceConnection:
- tenant (FK to Tenant)
- service_type (google_calendar, google_email, outlook_calendar, etc.)
- provider (google, microsoft, etc.)
- access_token (encrypted)
- refresh_token (encrypted)
- expires_at
- service_account_id (e.g., Google account email)
- calendar_id (for calendar services - primary calendar)
- is_active
- last_refreshed_at
- connected_at
- metadata (JSON - store additional service-specific data)
```

**Key Points:**
- One record per service per tenant
- Tokens encrypted at rest
- Tracks connection status and expiry
- Supports multiple services (calendar, email, etc.)

### 2. OAuth Flow Endpoints

**Calendar Connection:**
- `GET /api/v1/services/calendar/google/connect/` - Start OAuth flow
- `GET /api/v1/services/calendar/google/callback/` - Handle OAuth callback
- `GET /api/v1/services/status/` - Get status of all service connections
- `POST /api/v1/services/calendar/disconnect/` - Revoke access

**Future (Email):**
- `GET /api/v1/services/email/google/connect/`
- `GET /api/v1/services/email/google/callback/`

### 3. Service Status Tracking

**Response Format:**
```json
{
  "calendar": {
    "google": {
      "connected": true,
      "account_email": "user@gmail.com",
      "connected_at": "2025-01-15T10:00:00Z",
      "calendar_id": "primary"
    }
  },
  "email": {
    "google": {
      "connected": false
    }
  }
}
```

### 4. Agent Access Checking

**Calendar Agent Flow:**
1. Check for active `ServiceConnection` with `service_type='google_calendar'`
2. If not connected:
   - Return error with helpful message
   - Include link/instruction to connect
3. If connected:
   - Check token expiry
   - Refresh if needed
   - Proceed with calendar operations

**Error Response Format:**
```json
{
  "success": false,
  "error": "calendar_not_connected",
  "message": "Your Google Calendar is not connected. Please connect your calendar to enable meeting scheduling.",
  "action_required": {
    "service": "google_calendar",
    "connect_url": "/api/v1/services/calendar/google/connect/"
  }
}
```

### 5. Frontend Integration Points

**During Signup/Login (Optional):**
- Show checkboxes: "Connect Google Calendar", "Connect Gmail", etc.
- If checked, redirect to OAuth after successful auth
- If not checked, user can connect later

**After Login:**
- Settings page with service connection status
- "Connect" buttons for unconnected services
- "Disconnect" buttons for connected services

## Implementation Steps

### Phase 1: Database & Models
1. Create `ServiceConnection` model
2. Add encryption for tokens (use `django-cryptography` or `encrypted_fields`)
3. Create migrations

### Phase 2: OAuth Flow
1. Google OAuth2 setup:
   - Create Google Cloud Project
   - Configure OAuth consent screen
   - Get Client ID and Client Secret
2. Implement OAuth endpoints:
   - Connect endpoint (generates auth URL)
   - Callback endpoint (exchanges code for tokens)
   - Status endpoint
   - Disconnect endpoint

### Phase 3: Token Management
1. Token storage (encrypted)
2. Token refresh mechanism:
   - Background task or on-demand refresh
   - Handle refresh failures gracefully
3. Token expiry checking

### Phase 4: Calendar Agent Integration
1. Add `_check_calendar_access()` method
2. Update `execute()` to check access first
3. Return helpful error messages when not connected
4. Use Google Calendar API when connected
5. Real-time availability checking
6. Create actual calendar events

### Phase 5: Service Status API
1. Endpoint to check all service connections
2. Used by frontend to show connection status
3. Used by agents to check access

## Security Considerations

1. **Token Encryption:**
   - Use Django's `cryptography` library
   - Encrypt tokens before storing
   - Decrypt only when needed

2. **Token Refresh:**
   - Automatic refresh before expiry
   - Handle refresh failures (token revoked, etc.)
   - Notify user if refresh fails

3. **Scope Management:**
   - Request only necessary scopes
   - Document why each scope is needed
   - Prepare for OAuth verification

4. **Error Handling:**
   - Don't expose token details in errors
   - Provide user-friendly messages
   - Log errors for debugging

## User Experience Flow

### Scenario 1: User connects during signup
1. User signs up
2. Checks "Connect Google Calendar" checkbox
3. After Supabase auth, redirects to Google OAuth
4. User grants permission
5. Returns to app with calendar connected

### Scenario 2: User connects after login
1. User is logged in
2. Goes to Settings page
3. Clicks "Connect Google Calendar"
4. Redirects to Google OAuth
5. Returns with calendar connected

### Scenario 3: Agent needs access but not connected
1. User asks: "Book a meeting for tomorrow"
2. Calendar Agent checks access
3. Returns: "I need access to your Google Calendar to book meetings. Would you like to connect it now?"
4. Frontend shows connect button
5. User connects, then retries booking

## API Endpoints Summary

```
GET  /api/v1/services/status/                    - Get all service connections
GET  /api/v1/services/calendar/google/connect/    - Start Google Calendar OAuth
GET  /api/v1/services/calendar/google/callback/   - Handle OAuth callback
POST /api/v1/services/calendar/disconnect/       - Disconnect calendar
```

## Dependencies

- `google-auth` - Google OAuth2 and API client
- `google-api-python-client` - Google Calendar API
- `django-cryptography` or `encrypted-fields` - Token encryption

## Next Steps After Calendar

1. Email OAuth (similar pattern)
2. Outlook Calendar support
3. Multiple calendar support (work + personal)
4. Calendar sync status monitoring

