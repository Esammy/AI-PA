# Google OAuth Setup Guide

## Error: Missing required parameter: client_id

This error occurs because Google OAuth credentials are not configured. Follow these steps to set it up:

## Step 1: Create Google Cloud Project

1. Go to [Google Cloud Console](https://console.cloud.google.com/)
2. Create a new project or select an existing one
3. **Enable the Google Calendar API** (REQUIRED):
   - Go to "APIs & Services" > "Library"
   - Search for "Google Calendar API"
   - Click "Enable"
   - **Wait a few minutes** for the API to be fully enabled
4. **Enable the Google OAuth2 API** (REQUIRED for userinfo):
   - Go to "APIs & Services" > "Library"
   - Search for "Google OAuth2 API" or "People API"
   - Click "Enable"

## Step 2: Create OAuth 2.0 Credentials

1. Go to "APIs & Services" > "Credentials"
2. Click "Create Credentials" > "OAuth client ID"
3. If prompted, configure the OAuth consent screen first:
   - Choose "External" (unless you have Google Workspace)
   - Fill in app name, user support email, developer contact
   - Add scopes:
     - `https://www.googleapis.com/auth/calendar`
     - `https://www.googleapis.com/auth/calendar.events`
   - Add test users (your email) if in testing mode
4. Create OAuth client:
   - Application type: "Web application"
   - Name: "AI Personal Assistant"
   - Authorized redirect URIs:
     - `http://localhost:8000/api/v1/services/calendar/google/callback/` (for local dev)
     - `https://yourdomain.com/api/v1/services/calendar/google/callback/` (for production)
5. Copy the **Client ID** and **Client Secret**

## Step 3: Add to Environment Variables

Add these to your `.env` file:

```env
GOOGLE_OAUTH_CLIENT_ID=your_client_id_here.apps.googleusercontent.com
GOOGLE_OAUTH_CLIENT_SECRET=your_client_secret_here
GOOGLE_OAUTH_REDIRECT_URI=http://localhost:8000/api/v1/services/calendar/google/callback/
```

## Step 4: Restart Django Server

After adding the environment variables, restart your Django development server.

## Testing

1. Make sure you're authenticated (send `Authorization: Bearer <token>` header)
2. Check service status: `GET /api/v1/services/status/`
3. Connect calendar: `GET /api/v1/services/calendar/google/connect/`
4. You'll get an `authorization_url` - open it in a browser to authorize
5. After authorization, you'll be redirected back to the callback URL

## Troubleshooting

### "Error 403: access_denied - App has not completed Google verification process"
**This is the most common issue during development!**

Your app is in "Testing" mode, which means only approved test users can sign in. To fix:

1. Go to [Google Cloud Console](https://console.cloud.google.com/)
2. Navigate to: **APIs & Services** > **OAuth consent screen**
3. Scroll down to **Test users** section
4. Click **+ ADD USERS**
5. Add your email address (the one you're using to sign in): `egwusamuel2015@gmail.com`
6. Click **ADD**
7. **Wait a few minutes** for the changes to propagate
8. Try the OAuth flow again

**Note:** You can add up to 100 test users. For production, you'll need to submit your app for verification.

### "Authentication credentials were not provided"
- Make sure you're sending the `Authorization: Bearer <your-jwt-token>` header
- Get your token from the signin endpoint: `POST /api/v1/auth/signin/`

### "Missing required parameter: client_id"
- Check that `GOOGLE_OAUTH_CLIENT_ID` is set in your `.env` file
- Make sure you restarted the Django server after adding it
- Verify the variable name matches exactly (case-sensitive)

### "redirect_uri_mismatch"
- Make sure the redirect URI in your `.env` matches exactly what you configured in Google Cloud Console
- Check for trailing slashes and http vs https

