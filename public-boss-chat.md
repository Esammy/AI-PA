# Multi-Tenant Subdomain Architecture - Implementation Plan

**Project:** AI Personal Assistant Platform (AI-PA)  
**Feature:** Subdomain-based Multi-tenancy with Dual Chat Interfaces  
**Date:** November 21, 2025  
**Status:** 📋 Planning Phase

---

## Overview

Implement a subdomain-based multi-tenant architecture where each user gets their own subdomain (e.g., `johndoe.yourplatform.com`) with:
1. **Public Booking Page** - For visitors to book meetings (chat interface)
2. **Boss Chat Page** - For the user to manage their calendar (chat interface)
3. **Public Chat API** - For developers to integrate booking into their apps
4. **Boss Chat API** - For developers to build custom management tools

---

## Architecture Summary

```
User: John Doe (slug: johndoe)
Base URL: https://johndoe.yourplatform.com

├── /                              → Public Booking Page (UI)
├── /boss/                         → Boss Chat Page (UI)
└── /api/
    ├── /chat/public/             → Public Chat API (existing)
    └── /chat/boss/               → Boss Chat API (existing)
```

---

## Phase 1: Subdomain Routing Infrastructure

### Step 1.1: Update Django Settings
**File:** `ai_assistant/settings.py`

**Tasks:**
- [ ] Add wildcard domain to `ALLOWED_HOSTS`
  - Example: `['.yourplatform.com', 'localhost', '127.0.0.1']`
- [ ] Configure `SESSION_COOKIE_DOMAIN` for subdomain sharing
  - Set to `.yourplatform.com` (note the leading dot)
- [ ] Configure `CSRF_COOKIE_DOMAIN` for subdomain sharing
  - Set to `.yourplatform.com`
- [ ] Add middleware configuration for tenant resolution

**Notes:**
- Wildcard domain allows any subdomain to be routed
- Cookie domain settings ensure sessions work across subdomains
- Main site (www.yourplatform.com) vs tenant sites (johndoe.yourplatform.com) need different handling

---

### Step 1.2: Create Subdomain Tenant Middleware
**File:** `tenancy/middleware.py` (update existing or create new class)

**Tasks:**
- [ ] Create `SubdomainTenantMiddleware` class
- [ ] Extract subdomain from `request.get_host()`
- [ ] Handle different scenarios:
  - Main site: `www.yourplatform.com` or `yourplatform.com` → No tenant
  - Tenant site: `johndoe.yourplatform.com` → Load tenant with slug='johndoe'
  - Invalid subdomain: Return 404 with "Booking page not found" message
- [ ] Set `request.tenant` and `request.tenant_id` for valid tenants
- [ ] Handle port numbers in development (e.g., `johndoe.localhost:8000`)
- [ ] Add logging for tenant resolution (success/failure)
- [ ] Handle exceptions gracefully (database errors, etc.)

**Logic Flow:**
1. Extract host from request
2. Remove port if present
3. Check if host is main site → Skip tenant resolution
4. Extract subdomain (everything before `.yourplatform.com`)
5. Query database for tenant with matching slug
6. If found → Attach to request
7. If not found → Return 404
8. Continue to next middleware

**Edge Cases to Handle:**
- Localhost development: `johndoe.localhost:8000`
- Multiple dots in subdomain: `my-company.yourplatform.com`
- Case sensitivity: `JohnDoe.yourplatform.com` vs `johndoe.yourplatform.com`
- Special subdomains: `www`, `api`, `admin`, `app` should not be treated as tenants

---

### Step 1.3: Update Tenant Model
**File:** `tenancy/models.py`

**Tasks:**
- [ ] Ensure `Tenant` model has `slug` field
  - Should be unique, lowercase, alphanumeric + hyphens only
  - Max length: 63 characters (DNS subdomain limit)
- [ ] Add `slug` validation:
  - No spaces
  - No special characters except hyphens
  - Cannot start or end with hyphen
  - Cannot be reserved words (www, api, admin, app, etc.)
- [ ] Add helper method: `get_booking_url()` → Returns full booking URL
- [ ] Add helper method: `get_boss_url()` → Returns full boss chat URL
- [ ] Add helper method: `get_api_base_url()` → Returns API base URL
- [ ] Ensure `slug` is set during tenant creation (from name or custom input)
- [ ] Add database index on `slug` for fast lookups

**Example Methods:**
```python
def get_booking_url(self):
    # Returns: https://johndoe.yourplatform.com/
    
def get_boss_url(self):
    # Returns: https://johndoe.yourplatform.com/boss/
    
def get_api_base_url(self):
    # Returns: https://johndoe.yourplatform.com/api/
```

**Reserved Slugs to Block:**
- www, api, admin, app, dashboard, login, signup, auth, static, media, cdn, mail, email, ftp, ssh, vpn, test, staging, dev, demo

---

### Step 1.4: Update Middleware Order
**File:** `ai_assistant/settings.py`

**Tasks:**
- [ ] Add `SubdomainTenantMiddleware` to `MIDDLEWARE` list
- [ ] Place it AFTER `SessionMiddleware` and `AuthenticationMiddleware`
- [ ] Place it BEFORE any custom middleware that needs tenant context
- [ ] Ensure it runs before view processing

**Correct Order:**
1. SecurityMiddleware
2. SessionMiddleware
3. CommonMiddleware
4. CsrfViewMiddleware
5. AuthenticationMiddleware
6. MessageMiddleware
7. **SubdomainTenantMiddleware** ← Add here
8. TenantMiddleware (existing - may need to update/merge)
9. Other custom middleware

---

## Phase 2: URL Routing for Tenant Sites

### Step 2.1: Create Tenant URL Configuration
**File:** `tenancy/urls.py` (create new or update existing)

**Tasks:**
- [ ] Create URL patterns for tenant subdomains
- [ ] Define routes:
  - `/` → Public booking page view
  - `/boss/` → Boss chat page view
  - `/api/chat/public/` → Public chat API (already exists)
  - `/api/chat/boss/` → Boss chat API (already exists)
- [ ] Ensure these routes are ONLY active on tenant subdomains
- [ ] Add namespace for tenant URLs (e.g., `tenant:booking-page`)

**URL Pattern Structure:**
```
tenant_urlpatterns = [
    # Public booking page
    path('', PublicBookingPageView, name='booking-page'),
    
    # Boss chat page
    path('boss/', BossChatPageView, name='boss-chat-page'),
    
    # API endpoints (existing views)
    path('api/chat/public/', PublicChatView, name='api-public-chat'),
    path('api/chat/boss/', BossChatView, name='api-boss-chat'),
]
```

---

### Step 2.2: Update Main URL Configuration
**File:** `ai_assistant/urls.py`

**Tasks:**
- [ ] Add conditional routing based on tenant presence
- [ ] If `request.tenant` exists → Use tenant URL patterns
- [ ] If no tenant → Use main site URL patterns
- [ ] Ensure existing routes (admin, auth, etc.) still work on main site
- [ ] Add fallback for invalid routes

**Routing Logic:**
- Main site (`www.yourplatform.com`):
  - `/admin/` → Django admin
  - `/api/v1/auth/` → Authentication endpoints
  - `/` → Marketing/landing page
  
- Tenant site (`johndoe.yourplatform.com`):
  - `/` → Public booking page
  - `/boss/` → Boss chat page
  - `/api/chat/public/` → Public chat API
  - `/api/chat/boss/` → Boss chat API

---

### Step 2.3: Create Conditional URL Resolver
**File:** `tenancy/urls.py` or `ai_assistant/urls.py`

**Tasks:**
- [ ] Create function to return appropriate URL patterns based on request
- [ ] Check `request.tenant` to determine which patterns to use
- [ ] Handle both main site and tenant site routing
- [ ] Ensure smooth fallback for edge cases

**Approach Options:**
- **Option A:** Middleware-based URL switching
- **Option B:** Custom URL resolver
- **Option C:** Include tenant URLs conditionally in main urls.py

**Recommended:** Option A (Middleware-based) for cleaner separation

---

## Phase 3: Public Booking Page (UI)

### Step 3.1: Create Public Booking Page View
**File:** `tenancy/views.py` or `agents/views.py`

**Tasks:**
- [ ] Create `PublicBookingPageView` class (TemplateView)
- [ ] Verify `request.tenant` exists (should be set by middleware)
- [ ] Pass tenant information to template context:
  - `tenant_name` - Display name
  - `tenant_slug` - For API calls
  - `api_endpoint` - `/api/chat/public/`
  - `booking_page_title` - "Book with {tenant_name}"
- [ ] Handle case where tenant is None (shouldn't happen, but safety)
- [ ] Add meta tags for SEO (tenant name, description)
- [ ] Add Open Graph tags for social sharing

**Context Data:**
```python
{
    'tenant': tenant_object,
    'tenant_name': 'John Doe',
    'tenant_slug': 'johndoe',
    'api_endpoint': '/api/chat/public/',
    'page_title': 'Book a meeting with John Doe',
    'page_description': 'Schedule a meeting with John Doe using AI assistant',
}
```

---

### Step 3.2: Create Public Booking Page Template
**File:** `tenancy/templates/tenancy/public_booking_page.html`

**Tasks:**
- [ ] Create HTML template for booking page
- [ ] Add chat interface container
- [ ] Include JavaScript for chat functionality
- [ ] Style with CSS (basic styling for MVP)
- [ ] Make responsive (mobile-friendly)
- [ ] Add loading states
- [ ] Add error handling UI
- [ ] Include "Powered by YourPlatform" branding (optional for free tier)

**Template Structure:**
```html
<!DOCTYPE html>
<html>
<head>
    <title>Book with {{ tenant_name }}</title>
    <!-- Meta tags, CSS -->
</head>
<body>
    <div class="booking-container">
        <header>
            <h1>Book a meeting with {{ tenant_name }}</h1>
        </header>
        
        <div id="chat-interface">
            <!-- Chat messages will appear here -->
        </div>
        
        <div class="chat-input">
            <input type="text" placeholder="Type your message..." />
            <button>Send</button>
        </div>
        
        <footer>
            Powered by YourPlatform
        </footer>
    </div>
    
    <script>
        // Chat functionality
        const API_ENDPOINT = '{{ api_endpoint }}';
        // Initialize chat, handle messages, etc.
    </script>
</body>
</html>
```

---

### Step 3.3: Create Chat JavaScript Client
**File:** `static/js/booking-chat.js` or inline in template

**Tasks:**
- [ ] Create JavaScript class for chat functionality
- [ ] Handle message sending to API endpoint
- [ ] Handle message receiving and display
- [ ] Manage conversation state (conversation_id)
- [ ] Store conversation_id in localStorage or sessionStorage
- [ ] Handle loading states (show spinner while waiting)
- [ ] Handle errors (network errors, API errors)
- [ ] Auto-scroll to latest message
- [ ] Format messages (user vs assistant)
- [ ] Handle special formatting (markdown, line breaks)
- [ ] Add timestamp to messages (optional)

**Key Functions:**
```javascript
class BookingChat {
    constructor(apiEndpoint) { }
    sendMessage(message) { }
    displayMessage(role, content) { }
    handleResponse(response) { }
    handleError(error) { }
    scrollToBottom() { }
}
```

**API Integration:**
```javascript
// POST to /api/chat/public/
// Request: { message: "...", conversation_id: "..." }
// Response: { response: "...", conversation_id: "...", needs_more_info: true }
```

---

## Phase 4: Boss Chat Page (UI)

### Step 4.1: Create Boss Chat Page View
**File:** `tenancy/views.py` or `agents/views.py`

**Tasks:**
- [ ] Create `BossChatPageView` class (TemplateView)
- [ ] **Add authentication check** - Only tenant owner can access
- [ ] Verify `request.tenant` exists
- [ ] Verify `request.user` is authenticated
- [ ] Verify `request.user` owns the tenant (check TenantUser relationship)
- [ ] If not authenticated → Redirect to login
- [ ] If not owner → Return 403 Forbidden
- [ ] Pass tenant and user information to template context
- [ ] Include API endpoint: `/api/chat/boss/`
- [ ] Include authentication token for API calls

**Authentication Flow:**
1. Check if user is authenticated
2. Check if user belongs to this tenant
3. Check if user has appropriate role (owner/admin)
4. If all pass → Show boss chat page
5. If any fail → Redirect or show error

**Context Data:**
```python
{
    'tenant': tenant_object,
    'user': user_object,
    'tenant_name': 'John Doe',
    'api_endpoint': '/api/chat/boss/',
    'auth_token': user.get_jwt_token(),  # For API authentication
    'page_title': 'Manage Your Calendar',
}
```

---

### Step 4.2: Create Boss Chat Page Template
**File:** `tenancy/templates/tenancy/boss_chat_page.html`

**Tasks:**
- [ ] Create HTML template for boss chat page
- [ ] Similar structure to public booking page but different styling
- [ ] Add chat interface container
- [ ] Include JavaScript for chat functionality
- [ ] Add navigation/header with user info
- [ ] Add logout button
- [ ] Add link to dashboard
- [ ] Show user's name and tenant info
- [ ] Make responsive (mobile-friendly)
- [ ] Add loading states
- [ ] Add error handling UI

**Template Structure:**
```html
<!DOCTYPE html>
<html>
<head>
    <title>Manage Calendar - {{ tenant_name }}</title>
    <!-- Meta tags, CSS -->
</head>
<body>
    <div class="boss-chat-container">
        <header>
            <h1>Your AI Calendar Assistant</h1>
            <div class="user-info">
                {{ user.email }}
                <a href="/dashboard/">Dashboard</a>
                <a href="/logout/">Logout</a>
            </div>
        </header>
        
        <div id="chat-interface">
            <!-- Chat messages will appear here -->
        </div>
        
        <div class="chat-input">
            <input type="text" placeholder="Ask about your calendar..." />
            <button>Send</button>
        </div>
    </div>
    
    <script>
        // Chat functionality with authentication
        const API_ENDPOINT = '{{ api_endpoint }}';
        const AUTH_TOKEN = '{{ auth_token }}';
        // Initialize chat, handle messages, etc.
    </script>
</body>
</html>
```

---

### Step 4.3: Create Boss Chat JavaScript Client
**File:** `static/js/boss-chat.js` or inline in template

**Tasks:**
- [ ] Create JavaScript class for boss chat functionality
- [ ] Similar to booking chat but with authentication
- [ ] Include authentication token in API requests
- [ ] Handle message sending to `/api/chat/boss/`
- [ ] Handle message receiving and display
- [ ] Manage conversation state
- [ ] Handle loading states
- [ ] Handle errors (including 401 Unauthorized)
- [ ] Display tool results (calendar data, meeting lists)
- [ ] Format structured data (meeting lists, availability)
- [ ] Handle special responses (tables, lists)

**Key Differences from Public Chat:**
- Requires authentication (JWT token or session)
- Shows more detailed information (meeting counts, lists)
- Different styling/branding
- May show tool execution results

**API Integration:**
```javascript
// POST to /api/chat/boss/
// Headers: { Authorization: 'Bearer <token>' }
// Request: { message: "How many meetings today?" }
// Response: { 
//   response: "You have 3 meetings today...",
//   tool_results: { calendar_list_today: [...] }
// }
```

---

## Phase 5: Authentication for Boss Chat

### Step 5.1: Update Boss Chat API View
**File:** `agents/views.py`

**Tasks:**
- [ ] Ensure `BossChatView` has authentication requirement
- [ ] Add permission check: User must own the tenant
- [ ] Extract tenant from subdomain (already done by middleware)
- [ ] Verify `request.user` is authenticated
- [ ] Verify `request.user` belongs to `request.tenant`
- [ ] Return 401 if not authenticated
- [ ] Return 403 if not authorized (wrong tenant)
- [ ] Handle JWT token authentication (if using tokens)
- [ ] Handle session authentication (if using Django sessions)

**Authentication Options:**
- **Option A:** Django session authentication (simpler for web)
- **Option B:** JWT token authentication (better for API)
- **Option C:** Both (recommended for flexibility)

---

### Step 5.2: Create Authentication Decorator/Mixin
**File:** `tenancy/decorators.py` or `tenancy/mixins.py`

**Tasks:**
- [ ] Create `TenantOwnerRequiredMixin` for class-based views
- [ ] Check if user is authenticated
- [ ] Check if user owns the current tenant
- [ ] Return appropriate error if checks fail
- [ ] Reusable for multiple views

**Mixin Logic:**
```python
class TenantOwnerRequiredMixin:
    def dispatch(self, request, *args, **kwargs):
        # Check authentication
        # Check tenant ownership
        # Return error or continue
```

---

### Step 5.3: Update Login/Logout Flow
**File:** `auth_accounts/views.py` and templates

**Tasks:**
- [ ] Ensure login redirects work with subdomains
- [ ] After login on main site → Redirect to user's subdomain
- [ ] After login on tenant site → Stay on tenant site
- [ ] Logout should work from any subdomain
- [ ] Session cookies should work across subdomains (already configured in Step 1.1)
- [ ] Handle "next" parameter for redirect after login

**Login Flow:**
1. User visits `johndoe.yourplatform.com/boss/`
2. Not authenticated → Redirect to login
3. Login page: `johndoe.yourplatform.com/login/` or `www.yourplatform.com/login/`
4. After successful login → Redirect back to `/boss/`

---

## Phase 6: User Dashboard Updates

### Step 6.1: Update Dashboard to Show Links
**File:** `tenancy/views.py` (dashboard view)

**Tasks:**
- [ ] Add booking page URL to dashboard context
- [ ] Add boss chat URL to dashboard context
- [ ] Add API endpoints to dashboard context
- [ ] Show copyable links with "Copy" buttons
- [ ] Add preview buttons (open in new tab)
- [ ] Show QR code for booking page (optional)
- [ ] Add social sharing buttons (optional)

**Dashboard Context:**
```python
{
    'booking_url': tenant.get_booking_url(),
    'boss_chat_url': tenant.get_boss_url(),
    'public_api_endpoint': f'{tenant.get_api_base_url()}/chat/public/',
    'boss_api_endpoint': f'{tenant.get_api_base_url()}/chat/boss/',
}
```

---

### Step 6.2: Create Dashboard Template Section
**File:** `tenancy/templates/tenancy/dashboard.html` (update)

**Tasks:**
- [ ] Add section for "Your Links"
- [ ] Display booking page URL with copy button
- [ ] Display boss chat URL with copy button
- [ ] Display API endpoints with copy buttons
- [ ] Add "Preview" buttons to open in new tab
- [ ] Add instructions for sharing
- [ ] Add embed code snippet (optional for Phase 2)

**Template Section:**
```html
<div class="links-section">
    <h2>Your Links</h2>
    
    <div class="link-card">
        <label>Public Booking Page</label>
        <input type="text" value="{{ booking_url }}" readonly />
        <button onclick="copyToClipboard('{{ booking_url }}')">Copy</button>
        <a href="{{ booking_url }}" target="_blank">Preview</a>
    </div>
    
    <div class="link-card">
        <label>Boss Chat Page</label>
        <input type="text" value="{{ boss_chat_url }}" readonly />
        <button onclick="copyToClipboard('{{ boss_chat_url }}')">Copy</button>
        <a href="{{ boss_chat_url }}" target="_blank">Open</a>
    </div>
    
    <div class="api-section">
        <h3>API Endpoints (for developers)</h3>
        <!-- API endpoint details -->
    </div>
</div>
```

---

## Phase 7: Tenant Creation Flow

### Step 7.1: Update Signup Process
**File:** `auth_accounts/views.py`

**Tasks:**
- [ ] During signup, generate unique slug for tenant
- [ ] Slug generation options:
  - From user's name (e.g., "John Doe" → "johndoe")
  - From email (e.g., "john@example.com" → "john")
  - User chooses custom slug
  - Auto-generated random slug
- [ ] Check slug availability (must be unique)
- [ ] Validate slug format (alphanumeric + hyphens only)
- [ ] Ensure slug is not reserved word
- [ ] Save slug to Tenant model
- [ ] Show user their booking URL after signup

**Slug Generation Logic:**
1. Try: lowercase name with spaces replaced by hyphens
2. If taken: Append number (johndoe2, johndoe3, etc.)
3. If still taken: Use UUID-based slug
4. Validate and save

---

### Step 7.2: Add Slug Selection to Signup Form
**File:** `auth_accounts/serializers.py` and frontend

**Tasks:**
- [ ] Add optional `desired_slug` field to signup form
- [ ] Validate slug in real-time (AJAX check)
- [ ] Show availability indicator (green checkmark or red X)
- [ ] Suggest alternatives if slug is taken
- [ ] Auto-fill slug based on name (with option to customize)
- [ ] Show preview of booking URL as user types

**Form Fields:**
```
Name: [John Doe]
Email: [john@example.com]
Password: [********]
Desired Username: [johndoe] ✓ Available
                  Your booking page: https://johndoe.yourplatform.com
```

---

### Step 7.3: Create Slug Availability Check Endpoint
**File:** `tenancy/views.py`

**Tasks:**
- [ ] Create API endpoint: `/api/check-slug/`
- [ ] Accept slug as query parameter
- [ ] Check if slug exists in database
- [ ] Check if slug is reserved
- [ ] Return JSON: `{ available: true/false, suggestions: [...] }`
- [ ] If not available, suggest alternatives
- [ ] Rate limit to prevent abuse

**API Response:**
```json
// Available
{ "available": true, "slug": "johndoe" }

// Not available with suggestions
{ 
  "available": false, 
  "slug": "johndoe",
  "suggestions": ["johndoe2", "johndoe3", "john-doe"]
}
```

---

## Phase 8: DNS and SSL Configuration

### Step 8.1: DNS Setup (Infrastructure)
**Tasks:**
- [ ] Configure wildcard DNS record
- [ ] Add A record: `*.yourplatform.com` → Your server IP
- [ ] Add CNAME record (if using CDN/proxy)
- [ ] Verify DNS propagation
- [ ] Test with sample subdomain

**DNS Records:**
```
Type    Name                    Value
A       *.yourplatform.com     123.456.789.0
A       yourplatform.com       123.456.789.0
CNAME   www                    yourplatform.com
```

**Note:** This is infrastructure setup, not code. May need to coordinate with DevOps or hosting provider.

---

### Step 8.2: SSL Certificate Setup
**Tasks:**
- [ ] Obtain wildcard SSL certificate
- [ ] Options:
  - Let's Encrypt (free, automated)
  - Cloudflare (free, easy)
  - Commercial certificate
- [ ] Install certificate on server
- [ ] Configure web server (Nginx/Apache) to use certificate
- [ ] Enable HTTPS redirect
- [ ] Test SSL on sample subdomain

**Let's Encrypt Command (example):**
```bash
certbot certonly --dns-cloudflare \
  -d yourplatform.com \
  -d *.yourplatform.com
```

**Note:** This is infrastructure setup. May require server access and configuration.

---

### Step 8.3: Web Server Configuration
**Tasks:**
- [ ] Configure Nginx/Apache for wildcard subdomain routing
- [ ] All subdomains should route to Django application
- [ ] Django will handle tenant resolution
- [ ] Configure SSL termination
- [ ] Configure static file serving
- [ ] Configure media file serving

**Nginx Configuration (example):**
```nginx
server {
    listen 443 ssl;
    server_name *.yourplatform.com yourplatform.com;
    
    ssl_certificate /path/to/cert.pem;
    ssl_certificate_key /path/to/key.pem;
    
    location / {
        proxy_pass http://localhost:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    }
}
```

**Note:** This is infrastructure setup.

---

## Phase 9: Testing and Validation

### Step 9.1: Unit Tests
**File:** `tenancy/tests.py`

**Tasks:**
- [ ] Test subdomain extraction logic
- [ ] Test tenant resolution (valid subdomain)
- [ ] Test tenant resolution (invalid subdomain)
- [ ] Test main site routing (no tenant)
- [ ] Test slug validation
- [ ] Test slug uniqueness
- [ ] Test reserved slug blocking
- [ ] Test URL generation methods

**Test Cases:**
- Valid subdomain: `johndoe.yourplatform.com` → Load tenant
- Invalid subdomain: `nonexistent.yourplatform.com` → 404
- Main site: `www.yourplatform.com` → No tenant
- Reserved slug: `admin.yourplatform.com` → 404
- Slug with port: `johndoe.localhost:8000` → Load tenant
- Case insensitive: `JohnDoe.yourplatform.com` → Load tenant (normalize to lowercase)

---

### Step 9.2: Integration Tests
**File:** `tenancy/tests.py` or `tests/test_integration.py`

**Tasks:**
- [ ] Test complete booking flow on subdomain
- [ ] Test complete boss chat flow on subdomain
- [ ] Test API endpoints on subdomain
- [ ] Test authentication on boss chat page
- [ ] Test unauthorized access to boss chat
- [ ] Test cross-tenant isolation (user A can't access user B's boss chat)
- [ ] Test session handling across subdomains
- [ ] Test CSRF tokens across subdomains

**Integration Test Scenarios:**
1. **Public Booking Flow:**
   - Visit `johndoe.yourplatform.com`
   - See booking page
   - Send chat message to `/api/chat/public/`
   - Receive response
   - Complete booking

2. **Boss Chat Flow:**
   - Visit `johndoe.yourplatform.com/boss/`
   - Redirect to login if not authenticated
   - Login as John
   - Access boss chat page
   - Send message to `/api/chat/boss/`
   - Receive calendar data

3. **Security Test:**
   - Login as John
   - Try to access `janesmith.yourplatform.com/boss/`
   - Should be denied (403 Forbidden)

---

### Step 9.3: Manual Testing Checklist
**Tasks:**
- [ ] Test on localhost with subdomain (use `/etc/hosts` or `localhost.run`)
- [ ] Test main site routes still work
- [ ] Test tenant site routes work
- [ ] Test public booking page loads
- [ ] Test boss chat page requires authentication
- [ ] Test API endpoints work on subdomain
- [ ] Test slug generation during signup
- [ ] Test dashboard shows correct URLs
- [ ] Test copy buttons work
- [ ] Test preview buttons work
- [ ] Test with multiple tenants
- [ ] Test edge cases (special characters, long names, etc.)

**Manual Test Checklist:**
```
□ Main site (www.yourplatform.com):
  □ Landing page loads
  □ Admin panel accessible
  □ Auth endpoints work
  □ Signup flow works

□ Tenant site (johndoe.yourplatform.com):
  □ Public booking page loads
  □ Chat interface works
  □ Messages send/receive correctly
  □ Boss chat page requires login
  □ Boss chat works after login
  □ API endpoints respond correctly

□ Cross-tenant:
  □ John can't access Jane's boss chat
  □ Each tenant has isolated data
  □ Sessions work correctly

□ Edge cases:
  □ Invalid subdomain returns 404
  □ Reserved slugs are blocked
  □ Long slugs are handled
  □ Special characters are rejected
```

---

### Step 9.4: Load Testing (Optional)
**Tasks:**
- [ ] Test multiple concurrent requests to different subdomains
- [ ] Test database query performance for tenant lookup
- [ ] Test middleware performance overhead
- [ ] Identify bottlenecks
- [ ] Optimize slow queries
- [ ] Add database indexes if needed

**Load Test Scenarios:**
- 100 concurrent requests to different tenant subdomains
- 1000 tenant lookups per second
- Measure response time for tenant resolution
- Measure database query time

---

## Phase 10: Documentation

### Step 10.1: API Documentation
**File:** `docs/API.md` or create API docs page

**Tasks:**
- [ ] Document Public Chat API
  - Endpoint URL format
  - Request/response examples
  - Authentication (none required)
  - Rate limits
  - Error codes
- [ ] Document Boss Chat API
  - Endpoint URL format
  - Request/response examples
  - Authentication (JWT/session required)
  - Rate limits
  - Error codes
- [ ] Add code examples in multiple languages:
  - JavaScript/Node.js
  - Python
  - cURL
  - PHP (optional)
- [ ] Add integration guides
- [ ] Add troubleshooting section

**API Documentation Structure:**
```markdown
# Public Chat API

## Endpoint
POST https://{your-slug}.yourplatform.com/api/chat/public/

## Authentication
None required (public endpoint)

## Request
{
  "message": "I want to book tomorrow at 2pm",
  "conversation_id": "optional-uuid"
}

## Response
{
  "success": true,
  "response": "Great! Tomorrow at 2pm is available...",
  "conversation_id": "abc-123",
  "needs_more_info": true
}

## Examples
[JavaScript, Python, cURL examples]
```

---

### Step 10.2: User Documentation
**File:** `docs/USER_GUIDE.md` or help center

**Tasks:**
- [ ] Write guide for getting started
- [ ] Explain how to get booking link
- [ ] Explain how to share booking link
- [ ] Explain how to use boss chat
- [ ] Add screenshots/videos (optional)
- [ ] Add FAQ section
- [ ] Add troubleshooting guide

**User Guide Topics:**
1. Getting Started
2. Your Booking Link
3. Sharing Your Link
4. Using Boss Chat
5. Managing Your Calendar
6. API Integration (for developers)
7. FAQs
8. Troubleshooting

---

### Step 10.3: Developer Documentation
**File:** `docs/DEVELOPER_GUIDE.md`

**Tasks:**
- [ ] Document subdomain architecture
- [ ] Explain tenant resolution flow
- [ ] Document middleware chain
- [ ] Explain URL routing logic
- [ ] Document authentication flow
- [ ] Add architecture diagrams
- [ ] Add sequence diagrams
- [ ] Document database schema
- [ ] Add code comments in key files

**Developer Guide Topics:**
1. Architecture Overview
2. Subdomain Routing
3. Tenant Resolution
4. Authentication & Authorization
5. URL Routing
6. Database Schema
7. Middleware Chain
8. Adding New Features
9. Testing
10. Deployment

---

## Phase 11: Deployment Preparation

### Step 11.1: Environment Configuration
**File:** `.env.example` and deployment docs

**Tasks:**
- [ ] Document required environment variables
- [ ] Add `PLATFORM_DOMAIN` setting (e.g., "yourplatform.com")
- [ ] Add `MAIN_SITE_DOMAIN` setting (e.g., "www.yourplatform.com")
- [ ] Document DNS requirements
- [ ] Document SSL requirements
- [ ] Add deployment checklist

**Environment Variables:**
```env
# Platform Configuration
PLATFORM_DOMAIN=yourplatform.com
MAIN_SITE_DOMAIN=www.yourplatform.com
ALLOWED_HOSTS=.yourplatform.com,localhost,127.0.0.1

# Session Configuration
SESSION_COOKIE_DOMAIN=.yourplatform.com
CSRF_COOKIE_DOMAIN=.yourplatform.com

# SSL Configuration (production)
SECURE_SSL_REDIRECT=True
SESSION_COOKIE_SECURE=True
CSRF_COOKIE_SECURE=True
```

---

### Step 11.2: Database Migration Plan
**File:** Migration files and deployment docs

**Tasks:**
- [ ] Create migration for slug field (if not exists)
- [ ] Create migration for indexes
- [ ] Plan data migration for existing tenants (if any)
- [ ] Generate slugs for existing tenants
- [ ] Test migrations on staging
- [ ] Document rollback procedure

**Migration Checklist:**
```
□ Create slug field migration
□ Add unique constraint
□ Add database index
□ Generate slugs for existing tenants
□ Validate all slugs are unique
□ Test rollback
□ Backup database before migration
```

---

### Step 11.3: Deployment Checklist
**File:** `docs/DEPLOYMENT.md`

**Tasks:**
- [ ] Document deployment steps
- [ ] Document DNS setup
- [ ] Document SSL setup
- [ ] Document web server configuration
- [ ] Document environment variables
- [ ] Document database migrations
- [ ] Document static file collection
- [ ] Document cache clearing
- [ ] Add rollback instructions

**Deployment Steps:**
1. Backup database
2. Update code (git pull)
3. Install dependencies
4. Run migrations
5. Collect static files
6. Restart application server
7. Clear cache
8. Verify deployment
9. Monitor logs

---

## Phase 12: Monitoring and Maintenance

### Step 12.1: Logging Setup
**File:** `ai_assistant/settings.py` (logging configuration)

**Tasks:**
- [ ] Add logging for tenant resolution
- [ ] Log successful tenant lookups
- [ ] Log failed tenant lookups (404s)
- [ ] Log authentication failures on boss chat
- [ ] Log API requests per tenant
- [ ] Add structured logging (JSON format)
- [ ] Configure log rotation
- [ ] Set up centralized logging (optional)

**Log Events to Track:**
- Tenant resolution success/failure
- Boss chat authentication attempts
- API usage per tenant
- Errors and exceptions
- Performance metrics

---

### Step 12.2: Monitoring Setup
**File:** Monitoring configuration (Sentry, DataDog, etc.)

**Tasks:**
- [ ] Set up error tracking (Sentry)
- [ ] Set up performance monitoring
- [ ] Track tenant resolution time
- [ ] Track API response times
- [ ] Set up alerts for errors
- [ ] Set up alerts for slow queries
- [ ] Monitor subdomain 404s (invalid tenants)
- [ ] Create monitoring dashboard

**Metrics to Monitor:**
- Tenant resolution time (should be < 50ms)
- API response time per tenant
- Error rate per tenant
- 404 rate (invalid subdomains)
- Database query performance
- Cache hit rate

---

### Step 12.3: Analytics Setup
**File:** Analytics configuration

**Tasks:**
- [ ] Track booking page visits per tenant
- [ ] Track booking completion rate per tenant
- [ ] Track boss chat usage per tenant
- [ ] Track API usage per tenant
- [ ] Create analytics dashboard
- [ ] Add tenant-level analytics to dashboard
- [ ] Track popular booking times
- [ ] Track user engagement metrics

**Analytics Events:**
- Booking page view
- Chat message sent
- Booking completed
- Boss chat session started
- API request made

---

## Phase 13: Future Enhancements (Post-MVP)

### Step 13.1: Custom Domain Support (Premium Feature)
**Tasks:**
- [ ] Add `custom_domain` field to Tenant model
- [ ] Create DNS verification flow
- [ ] Create SSL certificate provisioning (Let's Encrypt API)
- [ ] Update middleware to handle custom domains
- [ ] Add custom domain setup wizard in dashboard
- [ ] Document custom domain setup for users
- [ ] Add pricing tier for custom domains

**Custom Domain Flow:**
1. User adds custom domain in dashboard
2. System shows DNS records to add
3. User adds CNAME record
4. System verifies DNS
5. System provisions SSL certificate
6. Custom domain activated

---

### Step 13.2: White-Label Option (Enterprise Feature)
**Tasks:**
- [ ] Remove "Powered by YourPlatform" branding
- [ ] Allow custom logo upload
- [ ] Allow custom colors/theme
- [ ] Allow custom email templates
- [ ] Add white-label pricing tier
- [ ] Document white-label setup

---

### Step 13.3: Embeddable Widget/SDK
**Tasks:**
- [ ] Create JavaScript SDK for easy embedding
- [ ] Create React component
- [ ] Create Vue component
- [ ] Add widget customization options
- [ ] Publish to npm
- [ ] Document integration
- [ ] Add code generator in dashboard

**Widget Example:**
```javascript
<script src="https://yourplatform.com/widget.js"></script>
<script>
  BookingWidget.init({
    slug: 'johndoe',
    container: '#booking-widget'
  });
</script>
```

---

### Step 13.4: Webhooks
**Tasks:**
- [ ] Add webhook configuration to tenant settings
- [ ] Support webhook events:
  - `booking.created`
  - `booking.cancelled`
  - `meeting.started`
  - `meeting.completed`
- [ ] Add webhook delivery retry logic
- [ ] Add webhook logs
- [ ] Document webhook integration

---

### Step 13.5: Advanced Features
**Tasks:**
- [ ] Multi-calendar support
- [ ] Team scheduling (multiple people)
- [ ] Round-robin scheduling
- [ ] Buffer time between meetings
- [ ] Custom availability rules
- [ ] Time zone detection
- [ ] Meeting reminders
- [ ] Follow-up emails
- [ ] Integration marketplace (Zoom, Slack, etc.)

---

## Implementation Timeline

### Week 1: Core Infrastructure
- **Days 1-2:** Phase 1 (Subdomain Routing)
- **Days 3-4:** Phase 2 (URL Routing)
- **Day 5:** Phase 5 (Authentication)

### Week 2: User Interfaces (Placeholder)
- **Days 1-2:** Phase 3 (Public Booking Page - Basic)
- **Days 3-4:** Phase 4 (Boss Chat Page - Basic)
- **Day 5:** Phase 6 (Dashboard Updates)

### Week 3: Polish & Testing
- **Days 1-2:** Phase 7 (Tenant Creation Flow)
- **Days 3-4:** Phase 9 (Testing)
- **Day 5:** Phase 10 (Documentation)

### Week 4: Deployment
- **Days 1-2:** Phase 8 (DNS & SSL)
- **Days 3-4:** Phase 11 (Deployment)
- **Day 5:** Phase 12 (Monitoring)

**Total: 4 weeks for MVP**

---

## Success Criteria

### MVP Complete When:
- [ ] Users can sign up and get a unique subdomain
- [ ] Public booking page loads on user's subdomain
- [ ] Visitors can book meetings via chat interface
- [ ] Boss chat page requires authentication
- [ ] Users can query their calendar via boss chat
- [ ] API endpoints work on subdomains
- [ ] Dashboard shows booking links
- [ ] All tests pass
- [ ] Documentation is complete
- [ ] Deployed to production

### Quality Metrics:
- Tenant resolution time < 50ms
- Page load time < 2 seconds
- API response time < 500ms
- 99.9% uptime
- Zero cross-tenant data leaks
- All security tests pass

---

## Risk Mitigation

### Potential Risks:

1. **DNS Propagation Delays**
   - Mitigation: Use Cloudflare for instant DNS updates
   - Fallback: Document expected propagation time

2. **SSL Certificate Issues**
   - Mitigation: Use Let's Encrypt with auto-renewal
   - Fallback: Have backup certificate provider

3. **Performance Issues with Many Tenants**
   - Mitigation: Add database indexes, caching
   - Fallback: Implement rate limiting

4. **Cross-Tenant Data Leaks**
   - Mitigation: Comprehensive testing, code review
   - Fallback: Database-level row security

5. **Subdomain Squatting**
   - Mitigation: Reserved slug list, validation
   - Fallback: Admin tools to reclaim slugs

---

## Rollback Plan

### If Issues Arise:

1. **Immediate Rollback:**
   - Revert to previous code version
   - Restore database backup
   - Update DNS if needed

2. **Partial Rollback:**
   - Disable subdomain routing
   - Fall back to main site only
   - Keep existing functionality

3. **Data Recovery:**
   - Database backups every 6 hours
   - Point-in-time recovery available
   - Transaction logs retained

---

## Post-Launch Monitoring

### Week 1 After Launch:
- [ ] Monitor error rates hourly
- [ ] Check tenant resolution success rate
- [ ] Verify no cross-tenant issues
- [ ] Monitor performance metrics
- [ ] Collect user feedback
- [ ] Fix critical bugs immediately

### Month 1 After Launch:
- [ ] Analyze usage patterns
- [ ] Identify popular features
- [ ] Collect feature requests
- [ ] Plan next iteration
- [ ] Optimize performance
- [ ] Update documentation

---

## Conclusion

This implementation plan provides a comprehensive roadmap for building a subdomain-based multi-tenant architecture with dual chat interfaces (public booking + boss management). The plan is structured in phases for systematic implementation, with clear tasks, success criteria, and risk mitigation strategies.

**Key Deliverables:**
1. Subdomain routing infrastructure
2. Public booking page with chat interface
3. Boss chat page with authentication
4. API endpoints on subdomains
5. User dashboard with links
6. Complete documentation
7. Testing and deployment

**Next Steps:**
1. Review and approve this plan
2. Set up development environment
3. Begin Phase 1 implementation
4. Iterate based on feedback

---

**Status:** 📋 Planning Complete - Ready for Implementation  
**Estimated Effort:** 4 weeks (MVP)  
**Team Size:** 1-2 developers  
**Priority:** High


📋 13 Phases Documented:
Phase 1: Subdomain Routing Infrastructure
Phase 2: URL Routing for Tenant Sites
Phase 3: Public Booking Page (UI)
Phase 4: Boss Chat Page (UI)
Phase 5: Authentication for Boss Chat
Phase 6: User Dashboard Updates
Phase 7: Tenant Creation Flow
Phase 8: DNS and SSL Configuration
Phase 9: Testing and Validation
Phase 10: Documentation
Phase 11: Deployment Preparation
Phase 12: Monitoring and Maintenance
Phase 13: Future Enhancements (Post-MVP)