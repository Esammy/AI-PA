# Google OAuth Setup Guide

## Error: Missing required parameter: client_id

This error occurs because Google OAuth credentials are not configured. Follow these steps to set it up:

## Step 1: Create Google Cloud Project

1. Go to [Google Cloud Console](https://console.cloud.google.com/)
2. Create a new project or select an existing one
3. Enable the Google Calendar API:
   - Go to "APIs & Services" > "Library"
   - Search for "Google Calendar API"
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

