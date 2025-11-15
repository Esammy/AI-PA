# Testing Google OAuth with Postman

## Overview

You can test the OAuth callback endpoint directly in Postman by manually extracting the authorization code from the browser redirect.

## Step-by-Step Guide

### Step 1: Get Authorization URL

**Request:**
```
GET http://localhost:8000/api/v1/services/calendar/google/connect/
Headers:
  Authorization: Bearer <your-jwt-token>
```

**Response:**
```json
{
  "authorization_url": "https://accounts.google.com/o/oauth2/auth?...",
  "state": "..."
}
```

### Step 2: Complete OAuth in Browser

1. Copy the `authorization_url` from the response
2. Open it in your browser
3. Sign in with Google
4. After Google redirects you, **don't close the browser yet!**
5. Look at the browser address bar - you'll see a URL like:
   ```
   http://localhost:8000/api/v1/services/calendar/google/callback/?state=tenant_id%3Dfa48a85c-c171-486a-ac30-11450abe2c81%26redirect_url%3D&code=4/0Ab32j908euXhflISZ3WQ3eo-ouj41ZgCNBDMNA5nMGDrudrl3Hb6fIP7W-TK3Q1rmddk_Q&scope=email%20profile%20...
   ```

### Step 3: Extract Parameters

From the callback URL, extract:
- **`code`**: The authorization code (starts with `4/0Ab32j9...`)
- **`state`**: The state parameter (contains tenant_id and redirect_url)

**Example:**
- `code`: `4/0Ab32j908euXhflISZ3WQ3eo-ouj41ZgCNBDMNA5nMGDrudrl3Hb6fIP7W-TK3Q1rmddk_Q`
- `state`: `tenant_id=fa48a85c-c171-486a-ac30-11450abe2c81&redirect_url=`

### Step 4: Test Callback in Postman

**Request:**
```
GET http://localhost:8000/api/v1/services/calendar/google/callback/
Query Params:
  code: 4/0Ab32j908euXhflISZ3WQ3eo-ouj41ZgCNBDMNA5nMGDrudrl3Hb6fIP7W-TK3Q1rmddk_Q
  state: tenant_id=fa48a85c-c171-486a-ac30-11450abe2c81&redirect_url=
```

**Note:** The callback endpoint does NOT require authentication (no Authorization header needed).

**Expected Response (Success):**
```json
{
  "success": true,
  "message": "Google Calendar connected successfully",
  "service_connection_id": "44f0f5a1-6f27-4c6e-ad0f-11c68913f527",
  "account_email": "your-email@gmail.com"
}
```

**Expected Response (Error):**
```json
{
  "error": "Failed to connect Google Calendar: ..."
}
```

## Important Notes

1. **Authorization codes are single-use**: Each code can only be used once. If you get an error, you need to get a fresh authorization URL and code.

2. **Code expiration**: Authorization codes expire quickly (usually within 10 minutes). Use them promptly.

3. **No authentication required**: The callback endpoint doesn't need the `Authorization` header because Google redirects there directly.

4. **State parameter**: The state contains the tenant_id, which is used to identify which tenant is connecting the service.

## Troubleshooting

### "Authorization code is required"
- Make sure you're passing the `code` query parameter
- Check that the code wasn't already used

### "Tenant not found"
- Check that the `state` parameter contains a valid `tenant_id`
- Make sure the tenant exists in your database

### "OAuth scope mismatch"
- This happens when the authorization URL was generated with different scopes than the token exchange
- Get a fresh authorization URL after restarting the server

### "Failed to get user info"
- The Google OAuth2 API might not be enabled
- Check that you've enabled the OAuth2 API in Google Cloud Console

## Alternative: Full Flow Testing

If you want to test the complete flow without manual extraction:

1. Use the browser to complete the OAuth flow
2. The callback will automatically be called by Google
3. Check your Django server logs to see the result
4. Or check the service status endpoint:
   ```
   GET /api/v1/services/status/
   Authorization: Bearer <your-token>
   ```

## Testing Service Status

After a successful connection, verify it:

**Request:**
```
GET http://localhost:8000/api/v1/services/status/
Headers:
  Authorization: Bearer <your-jwt-token>
```

**Response:**
```json
{
  "calendar": {
    "google": {
      "connected": true,
      "provider": "google",
      "account_email": "your-email@gmail.com",
      "connected_at": "2025-11-15T13:00:00Z",
      "is_expired": false,
      "needs_refresh": false
    }
  },
  "email": {
    "google": {
      "connected": false
    }
  }
}
```

