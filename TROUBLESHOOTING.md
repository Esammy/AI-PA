# Troubleshooting Supabase Connection Issues

## Error: `getaddrinfo failed` or `Unable to connect to authentication service`

This error means Django cannot connect to your Supabase project. Here's how to fix it:

### Step 1: Verify Your .env File

1. Make sure you have a `.env` file in the `ai_assistant` directory
2. Check that it contains:
   ```bash
   SUPABASE_URL=https://your-project-id.supabase.co
   SUPABASE_KEY=your-anon-key
   SUPABASE_SERVICE_ROLE_KEY=your-service-role-key
   ```

### Step 2: Run the Diagnostic Script

```bash
cd ai_assistant
python check_supabase_config.py
```

This will show you:
- ✓ If your configuration is correct
- ✗ If any variables are missing
- ✓ If the connection test succeeds

### Step 3: Common Issues and Solutions

#### Issue: SUPABASE_URL is not set
**Solution**: Add `SUPABASE_URL=https://your-project-id.supabase.co` to your `.env` file

#### Issue: SUPABASE_KEY is not set
**Solution**: Add `SUPABASE_KEY=your-anon-key` to your `.env` file

#### Issue: Configuration looks correct but still fails
**Solutions**:
1. **Restart your Django server** - The client is cached and needs to be recreated
   ```bash
   # Stop the server (Ctrl+C) and restart:
   python manage.py runserver
   ```

2. **Clear the cached client** (if you have Django shell access):
   ```python
   from core.supabase import clear_supabase_clients
   clear_supabase_clients()
   ```

3. **Check your internet connection** - The error can occur if you're offline

4. **Verify your Supabase project is active**:
   - Go to https://app.supabase.com
   - Check if your project is paused or deleted
   - Make sure the project is active

5. **Check for DNS issues**:
   - Try accessing `https://your-project-id.supabase.co` in your browser
   - If it doesn't load, there might be a network/DNS issue

### Step 4: Get Your Supabase Credentials

If you don't have your Supabase credentials:

1. Go to https://app.supabase.com
2. Select your project (or create a new one)
3. Go to **Settings** → **API**
4. Copy:
   - **Project URL** → Use as `SUPABASE_URL`
   - **anon public** key → Use as `SUPABASE_KEY`
   - **service_role** key → Use as `SUPABASE_SERVICE_ROLE_KEY`

### Step 5: Verify the Fix

After updating your `.env` file and restarting the server:

1. Try logging in again
2. If it still fails, run the diagnostic script again:
   ```bash
   python check_supabase_config.py
   ```

### Still Having Issues?

If the diagnostic script shows everything is correct but you still get connection errors:

1. **Check Windows Firewall** - It might be blocking the connection
2. **Check your network** - Try from a different network
3. **Check Supabase status** - Visit https://status.supabase.com
4. **Try a different Supabase project** - Create a test project to verify

### Quick Test

To quickly test if your configuration works:

```bash
cd ai_assistant
python manage.py shell
```

Then in the shell:
```python
from core.supabase import get_supabase_client
client = get_supabase_client()
print("✓ Connection successful!")
```

If this works but the web app doesn't, the issue is likely with the cached client - restart your Django server.

