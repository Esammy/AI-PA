# AI-PA UI/UX Design Specification
## Industry-Standard SaaS Design System

---

## Design Philosophy

**Core Principles:**
- **Clarity over cleverness**: Every interface should be immediately understandable
- **Progressive disclosure**: Show what's needed when it's needed
- **Consistent patterns**: Users should learn once, use everywhere
- **Mobile-first responsive**: Works beautifully on all devices
- **Accessibility-first**: WCAG 2.1 AA minimum, keyboard navigation throughout

**Design System Foundation:**
- **Color palette**: Modern, professional with clear semantic meaning
- **Typography**: Clean, readable hierarchy (Inter or similar sans-serif)
- **Spacing**: 4px base unit system (4, 8, 12, 16, 24, 32, 48, 64px)
- **Components**: Reusable, consistent patterns following Material Design 3 / Ant Design principles
- **Animations**: Subtle, purposeful (200-300ms transitions)

---

## Product Overview

AI-PA is an AI-powered executive assistant platform that provides:
1. **Public booking interface** - Visitors book meetings via chat on tenant subdomains
2. **Private boss interface** - Owners manage calendar via conversational AI
3. **Meeting intelligence** - Record, transcribe, and generate meeting minutes
4. **API-first architecture** - Headless integration for developers

**Target Users:**
- **Executives/Professionals** (primary) - Need calendar management without friction
- **Visitors/Bookers** (secondary) - Want quick, easy meeting scheduling
- **Developers** (tertiary) - Need API access for custom integrations

---

## Information Architecture

### Main Domain (`www.platform.com` or `platform.com`)
```
/
├── / (Landing page)
├── /login
├── /signup
├── /pricing
├── /about
├── /contact
├── /docs (API documentation)
└── /blog (optional)
```

### Tenant Subdomain (`{slug}.platform.com`)
```
/
├── / (Public booking page - anonymous)
├── /app (Authenticated app shell)
│   ├── /app/dashboard (Overview & quick actions)
│   ├── /app/chat (Boss chat interface)
│   ├── /app/calendar (Calendar view - future)
│   ├── /app/meetings (Meeting minutes & recordings)
│   ├── /app/settings
│   │   ├── /app/settings/profile
│   │   ├── /app/settings/assistant (Agent configuration)
│   │   ├── /app/settings/integrations
│   │   └── /app/settings/billing (future)
│   └── /app/analytics (future)
```

**Key Design Decision**: Use `/app/*` prefix for all authenticated routes to clearly separate public vs. private experiences.

---

## Design System Components

### Color Palette

**Primary Colors:**
- Primary: `#3B82F6` (Blue-500) - Actions, links, active states
- Primary Dark: `#2563EB` (Blue-600) - Hover states
- Primary Light: `#DBEAFE` (Blue-100) - Backgrounds, highlights

**Semantic Colors:**
- Success: `#10B981` (Green-500)
- Warning: `#F59E0B` (Amber-500)
- Error: `#EF4444` (Red-500)
- Info: `#3B82F6` (Blue-500)

**Neutral Colors:**
- Gray-50: `#F9FAFB` - Backgrounds
- Gray-100: `#F3F4F6` - Subtle backgrounds
- Gray-200: `#E5E7EB` - Borders
- Gray-500: `#6B7280` - Secondary text
- Gray-700: `#374151` - Primary text
- Gray-900: `#111827` - Headings

**Gradients:**
- Primary Gradient: `linear-gradient(135deg, #3B82F6 0%, #2563EB 100%)`
- Success Gradient: `linear-gradient(135deg, #10B981 0%, #059669 100%)`

### Typography Scale

- **H1**: 36px / 44px line-height, 700 weight (Hero headings)
- **H2**: 30px / 38px line-height, 600 weight (Section headings)
- **H3**: 24px / 32px line-height, 600 weight (Subsection headings)
- **H4**: 20px / 28px line-height, 600 weight (Card titles)
- **Body Large**: 18px / 28px line-height, 400 weight
- **Body**: 16px / 24px line-height, 400 weight (Default)
- **Body Small**: 14px / 20px line-height, 400 weight
- **Caption**: 12px / 16px line-height, 400 weight

### Component Library

#### Buttons
- **Primary**: Blue background, white text, 12px padding, 8px border-radius
- **Secondary**: White background, blue text/border, same padding
- **Tertiary**: Transparent, blue text, minimal padding
- **Danger**: Red background for destructive actions
- **Sizes**: Small (32px), Medium (40px), Large (48px)
- **States**: Default, Hover, Active, Disabled, Loading

#### Input Fields
- **Standard**: 40px height, 12px padding, 8px border-radius
- **States**: Default (gray border), Focus (blue border + shadow), Error (red border), Disabled
- **Labels**: Above input, 14px, 500 weight
- **Help text**: Below input, 12px, gray-500
- **Error messages**: Red text, 12px, below input

#### Cards
- White background, 1px gray-200 border, 12px border-radius
- 16px padding (24px for larger cards)
- Subtle shadow: `0 1px 3px rgba(0,0,0,0.1)`
- Hover: Slight elevation increase

#### Modals/Dialogs
- Centered overlay with backdrop (rgba(0,0,0,0.5))
- White card, 24px border-radius, max-width 500px (standard) or 800px (wide)
- Header with title and close button
- Footer with action buttons (right-aligned)
- Escape key to close, click outside to close

#### Navigation
- **Sidebar** (desktop): 240px width, fixed left, collapsible
- **Top bar** (mobile): Fixed top, 64px height, hamburger menu
- **Breadcrumbs**: For nested pages
- **Active state**: Blue background or left border indicator

#### Status Indicators
- **Badges**: Small pills with colored backgrounds
- **Status dots**: 8px circles with pulse animation for active states
- **Progress bars**: Horizontal bars with percentage fill

#### Chat Components
- **Message bubbles**: Rounded corners, max-width 75% (desktop), 85% (mobile)
- **User messages**: Blue background, right-aligned
- **Assistant messages**: White/gray background, left-aligned
- **Typing indicator**: Three animated dots
- **Timestamp**: Subtle, 12px, gray-500, below messages

---

## Screen Specifications

### 1. Landing Page (Main Domain)

**Layout:**
- Full-width hero section with gradient background
- Centered content, max-width 1200px
- Sticky navigation bar (transparent → solid on scroll)

**Hero Section:**
- **Headline**: "Your AI Executive Assistant" (H1, white text)
- **Subheadline**: "Stop playing email tag. Get a public booking link and a private AI assistant to manage your calendar." (Body Large, white with 80% opacity)
- **Primary CTA**: Large button "Get Started Free" → `/signup`
- **Secondary CTA**: "Watch Demo" or "See How It Works"
- **Hero Visual**: Animated mockup showing both public booking and boss chat side-by-side

**Slug Claimer Section:**
- Prominent input with prefix: `https://` [input field] `.platform.com`
- Real-time availability checking (debounced 500ms)
- Success state: Green checkmark, "Available!" message, CTA to continue
- Error state: Red X, explanation, suggested alternatives
- Loading state: Spinner in input

**Features Section:**
- 3-column grid (desktop), stacked (mobile)
- Icon + title + description for each feature
- Features: "Public Booking", "Boss Chat", "Meeting Intelligence"

**How It Works:**
- 3-step visual flow with illustrations
- Step 1: Claim your URL
- Step 2: Share your booking link
- Step 3: Manage via boss chat

**Social Proof:**
- Testimonials carousel
- Usage stats ("X meetings scheduled", "Y hours saved")
- Trust badges/logos

**CTA Section:**
- Final call-to-action with slug claimer again
- "No credit card required" messaging

**Footer:**
- 4-column layout: Product, Company, Resources, Legal
- Social links
- Copyright

**Mobile Considerations:**
- Hamburger menu for navigation
- Stacked layout for all sections
- Full-width CTAs
- Simplified hero (text only, no animation)

---

### 2. Sign Up Flow

**Step 1: Account Creation**
- Centered card, max-width 480px
- Form fields:
  - Full Name (required)
  - Work Email (required, validated)
  - Password (required, strength indicator)
  - Company Name (optional)
  - Desired Subdomain (pre-filled from landing if available)
- Real-time validation feedback
- Terms & Privacy checkbox (required)
- "Create Account" button (primary, full-width)
- "Already have an account? Sign in" link

**Step 2: Email Verification (if required)**
- Success message: "Check your email"
- Illustration or icon
- Resend email button
- "I didn't receive the email" help link

**Step 3: Workspace Setup**
- Welcome screen with progress indicator (3 steps)
- Step 1: ✅ Account created
- Step 2: ⏳ Connect calendar (primary action)
- Step 3: ⏳ Configure assistant (secondary)
- Large "Connect Google Calendar" button
- Skip option (with warning that booking won't work without calendar)
- Onboarding checklist sidebar

**Step 4: Onboarding Complete**
- Celebration animation/confetti
- "Your workspace is ready!" message
- Two primary actions:
  - "Get Your Booking Link" (shows modal with link + copy button)
  - "Open Boss Chat" (navigates to `/app/chat`)
- Quick tips carousel

---

### 3. Login Page

**Layout:**
- Centered card, max-width 400px
- Platform logo at top
- "Welcome back" heading
- Email input (autofocus)
- Password input
- "Remember me" checkbox
- "Forgot password?" link
- "Sign in" button (primary, full-width)
- Divider: "or"
- Social login options (Google, if configured)
- "Don't have an account? Sign up" link
- Error states: Inline message below form, red border on invalid fields

**Post-Login:**
- Redirect to `/app/dashboard` (or `next` parameter if provided)
- Show success toast: "Welcome back, [Name]!"

---

### 4. App Shell (Authenticated Experience)

**Layout Structure:**
```
┌─────────────────────────────────────────┐
│ Top Bar (64px)                           │
│ [Logo] [Search] [Notifications] [Avatar] │
├──────────┬───────────────────────────────┤
│          │                               │
│ Sidebar  │  Main Content Area            │
│ (240px)  │  (Flexible width)             │
│          │                               │
│ • Dash   │                               │
│ • Chat   │                               │
│ • Meet   │                               │
│ • Set    │                               │
└──────────┴───────────────────────────────┘
```

**Top Bar:**
- Left: Platform logo (links to dashboard)
- Center: Global search (future: search meetings, contacts)
- Right: Notifications bell, User avatar menu (dropdown: Profile, Settings, Logout)

**Sidebar Navigation:**
- Fixed left, 240px width (collapsible to 64px)
- Logo at top
- Navigation items:
  - Dashboard (icon + label)
  - Chat (icon + label)
  - Meetings (icon + label)
  - Settings (icon + label)
- Active state: Blue background, white text
- Hover state: Light gray background
- Badge indicators for notifications (red dot on Meetings if new)

**Mobile Navigation:**
- Hamburger menu opens full-screen overlay
- Same navigation items, stacked vertically
- Close button at top

**Breadcrumbs:**
- Show on nested pages (e.g., Settings > Assistant)
- Clickable path for navigation

---

### 5. Dashboard (`/app/dashboard`)

**Layout:**
- Two-column grid (desktop), stacked (mobile)
- Left column: Quick actions & stats
- Right column: Recent activity & onboarding

**Welcome Section:**
- Personalized greeting: "Good [morning/afternoon], [Name]!"
- Quick stats cards (3-column):
  - Meetings this week
  - Upcoming today
  - Booking requests pending

**Quick Actions:**
- Large action cards:
  - "Share Booking Link" (primary, shows modal with link)
  - "Start Boss Chat" (navigates to chat)
  - "Record Meeting" (navigates to meetings)
  - "View Calendar" (future, external link)

**Onboarding Checklist:**
- Card with progress indicator
- Checklist items:
  - ✅ Account created
  - ⏳ Connect calendar (if not connected)
  - ⏳ Set timezone
  - ⏳ Configure assistant persona
- Each item clickable → navigates to relevant settings

**Recent Activity:**
- List of recent bookings
- List of recent chat interactions
- "View all" links

**Upcoming Meetings:**
- Next 3-5 meetings from calendar
- Time, title, participants
- "View in calendar" link

**Empty State (New User):**
- Friendly illustration
- "Let's get you set up!" heading
- Primary CTA: "Connect Your Calendar"
- Secondary: "Explore Features"

---

### 6. Boss Chat (`/app/chat`)

**Layout:**
- Full-height chat interface
- Header bar: "Boss Chat" title, status indicator (online/offline), calendar connection status
- Message area: Scrollable, auto-scrolls to bottom
- Input area: Fixed bottom, multi-line textarea, send button

**Header:**
- Left: "Boss Chat" title with status dot
- Center: Calendar connection status ("Connected to Google Calendar" or "Not connected")
- Right: Settings icon (opens assistant config modal)

**Message Area:**
- Welcome message on first load:
  - "Hi! I'm your AI assistant. I can help you:"
  - Bullet list of capabilities
  - Suggested queries as clickable chips:
    - "What's on my calendar today?"
    - "Show me next week's schedule"
    - "Block tomorrow afternoon"
    - "Who am I meeting with this week?"
- User messages: Blue bubbles, right-aligned
- Assistant messages: White bubbles, left-aligned
- Tool results: Structured cards showing:
  - Calendar events (list with time, title, participants)
  - Availability slots (time chips)
  - Action confirmations (with undo option)

**Input Area:**
- Multi-line textarea (grows to 4 lines max, then scrolls)
- Placeholder: "Ask about your calendar, schedule meetings, or get prepared..."
- Send button (blue, with icon)
- Keyboard shortcut indicator: "Press Enter to send, Shift+Enter for new line"
- Character count (if needed for rate limiting)

**Loading States:**
- Typing indicator (3 animated dots) when assistant is thinking
- Disable input while processing
- Show "Thinking..." text

**Error States:**
- Inline error message above input
- Retry button
- If 401: Show "Session expired" modal with "Sign in again" button

**Mobile:**
- Full-screen chat
- Sticky input at bottom
- Swipe gestures for navigation (future)

---

### 7. Public Booking Page (`{slug}.platform.com/`)

**Layout:**
- Centered chat interface, max-width 800px
- Minimal header: Tenant name/logo, "Book a meeting" subtitle
- Full-height chat area
- No authentication required

**Header:**
- Tenant branding (logo/avatar, name)
- Optional: Brief description ("AI-powered scheduling")
- Status indicator: "Online" (green dot)

**Chat Interface:**
- Similar to boss chat but optimized for booking
- Welcome message:
  - "Hi! I'm [Tenant]'s AI assistant."
  - "I can help you schedule a meeting. When would you like to meet?"
- Visitor messages: Right-aligned, purple/teal gradient
- Assistant messages: Left-aligned, white with subtle border

**Booking Flow in Chat:**
1. Visitor proposes time: "Can we meet next Tuesday?"
2. Assistant queries availability, shows 3-5 time slots as clickable chips
3. Visitor selects time
4. Assistant asks for: Name, Email, Meeting purpose (optional)
5. Assistant confirms booking, shows summary card
6. Success message: "Meeting scheduled! You'll receive a confirmation email."

**Time Slot Selection:**
- Visual calendar picker (if needed)
- Time chips: "Tue, Jan 15, 2:00 PM - 3:00 PM"
- Selected state: Blue background, white text
- Hover: Slight elevation

**Confirmation Card:**
- Summary of booking:
  - Date & time
  - Duration
  - Meeting title/purpose
  - Location (if specified)
- "Add to Calendar" buttons (Google, Outlook, iCal)
- "Change time" link (returns to time selection)

**Mobile:**
- Full-screen experience
- Optimized for thumb navigation
- Large touch targets

---

### 8. Meetings/Minutes Page (`/app/meetings`)

**Layout:**
- Two sections: Recording controls (top), Minutes list (bottom)

**Recording Section:**
- Card with large "Start Recording" button
- Status indicator:
  - Idle: Gray dot, "Ready to record"
  - Recording: Red pulsing dot, "Recording in progress... [timer]"
  - Processing: Yellow dot, "Processing audio... [progress %]"
  - Ready: Green dot, "Minutes ready!"
- Progress bar (when processing)
- "Stop Recording" button (only visible when recording)

**Minutes List:**
- Grid layout (desktop): 2-3 columns
- Card layout (mobile): Stacked
- Each card shows:
  - Meeting title (or "Meeting on [date]")
  - Date & time
  - Duration
  - Status badges: "Transcribed", "Minutes Ready"
  - Thumbnail/preview (first 100 chars of minutes)
  - Actions menu: Download minutes, Download transcript, Delete

**Empty State:**
- Illustration: Empty notebook
- "No meetings recorded yet"
- "Start your first recording" button

**Filtering/Sorting:**
- Search bar (filter by title/date)
- Sort dropdown: "Newest first", "Oldest first", "By date"
- Filter by status: "All", "Transcribed", "Minutes ready"

**Detail View (Modal or Page):**
- Full minutes content
- Download buttons
- Edit/regenerate options (future)

---

### 9. Settings Pages (`/app/settings/*`)

**Layout:**
- Left sidebar (desktop) or tabs (mobile) for settings categories:
  - Profile
  - Assistant
  - Integrations
  - Billing (future)
  - Security (future)

**Profile Settings:**
- Form fields:
  - Full Name
  - Email (read-only, with "Change email" link)
  - Company Name
  - Timezone (searchable select with common timezones)
  - Subdomain (read-only, with "Change" link → modal)
- "Save Changes" button
- Success toast on save

**Assistant Settings:**
- Tabs for: "Public Assistant", "Boss Assistant"
- For each assistant:
  - Persona Name
  - Description
  - Tone selector: Professional, Friendly, Casual, Formal
  - Language Style: Clear, Concise, Detailed
  - Greeting Message (textarea)
  - Custom Instructions (large textarea)
  - Live Preview panel (right side, shows how assistant will respond)
- "Save Configuration" button
- "Test Assistant" button (opens chat modal)

**Capability Policy:**
- Visual toggles for each capability:
  - Calendar: Read, Create, Update, Delete
  - Email: Send
  - Notifications: Send
- Warning badges for sensitive permissions
- "Save Policy" button

**Integrations:**
- Card for each integration (Google Calendar, etc.)
- Connection status: "Connected" (green) or "Not connected" (gray)
- Last synced timestamp
- Actions: "Connect", "Reconnect", "Disconnect"
- OAuth flow: Opens popup, redirects back on success
- Error handling: Clear error messages with retry

---

### 10. API Documentation (`/docs`)

**Layout:**
- Three-column layout:
  - Left: API endpoint navigation
  - Center: Endpoint documentation
  - Right: Code examples (tabs: cURL, JavaScript, Python)

**Endpoint Documentation:**
- Method badge (GET, POST, etc.)
- Endpoint path
- Description
- Authentication requirements
- Request parameters (table)
- Response schema (JSON example)
- Error codes
- Rate limits

**Interactive API Explorer:**
- Try-it-out functionality (if possible)
- Input fields for parameters
- "Send Request" button
- Response viewer (formatted JSON)

---

## User Flows (Detailed)

### Flow 1: New User Onboarding

1. **Landing Page**
   - User sees value proposition
   - Types desired subdomain in hero claimer
   - Sees "Available!" confirmation
   - Clicks "Get Started"

2. **Sign Up**
   - Fills form (name, email, password, company)
   - Subdomain pre-filled
   - Clicks "Create Account"
   - Sees "Check your email" screen

3. **Email Verification**
   - Clicks link in email
   - Redirected to workspace setup

4. **Workspace Setup**
   - Sees onboarding checklist
   - Clicks "Connect Google Calendar"
   - OAuth flow
   - Returns, sees "Calendar connected" ✅

5. **Dashboard**
   - Sees welcome message
   - Onboarding checklist shows progress
   - Clicks "Get Booking Link"
   - Copies link, shares with colleague

6. **First Booking**
   - Colleague uses booking link
   - Schedules meeting via chat
   - User sees notification
   - Meeting appears in calendar

### Flow 2: Daily Usage (Returning User)

1. **Login**
   - Enters email/password
   - Redirected to dashboard

2. **Dashboard**
   - Sees upcoming meetings
   - Quick stats
   - Clicks "Start Boss Chat"

3. **Boss Chat**
   - Asks: "What's on my calendar today?"
   - Sees list of meetings
   - Asks: "Block 2-4 PM for deep work"
   - Confirms action
   - Sees success message

4. **Meeting Preparation**
   - Asks: "Who is Sarah from Acme Corp?"
   - Assistant provides context
   - User feels prepared

### Flow 3: Recording Meeting Minutes

1. **Meetings Page**
   - Clicks "Start Recording"
   - Sees "Recording..." status
   - Conducts meeting

2. **Stop Recording**
   - Clicks "Stop Recording"
   - Sees "Processing..." with progress bar
   - Waits for transcription

3. **Minutes Ready**
   - Sees "Minutes ready!" notification
   - Clicks meeting card
   - Reviews minutes
   - Downloads as markdown

---

## Responsive Breakpoints

- **Mobile**: < 640px (single column, full-width)
- **Tablet**: 640px - 1024px (2 columns where appropriate)
- **Desktop**: > 1024px (full layout with sidebar)
- **Large Desktop**: > 1440px (max-width container, centered)

## Accessibility Requirements

- **WCAG 2.1 AA compliance**
- **Keyboard navigation**: All interactive elements accessible via keyboard
- **Screen reader support**: ARIA labels, roles, live regions
- **Color contrast**: Minimum 4.5:1 for text
- **Focus indicators**: Clear visible focus states
- **Error messages**: Associated with inputs, announced to screen readers
- **Loading states**: Announced to screen readers

## Performance Targets

- **First Contentful Paint**: < 1.5s
- **Time to Interactive**: < 3.5s
- **Largest Contentful Paint**: < 2.5s
- **Cumulative Layout Shift**: < 0.1

## Animation Guidelines

- **Duration**: 200-300ms for most transitions
- **Easing**: `ease-out` for entrances, `ease-in` for exits
- **Purpose**: Only animate to provide feedback or guide attention
- **Reduced motion**: Respect `prefers-reduced-motion` media query

## Error Handling Patterns

- **Inline errors**: Show below input fields, red text
- **Toast notifications**: For success/error messages (auto-dismiss after 5s)
- **Modal dialogs**: For critical errors requiring user action
- **Retry mechanisms**: "Try again" buttons for failed API calls
- **Graceful degradation**: Show partial content if some data fails to load

## Loading States

- **Skeleton screens**: For list/content areas (preferred over spinners)
- **Spinners**: For buttons/actions
- **Progress bars**: For multi-step processes
- **Optimistic updates**: Show expected result immediately, revert on error

---

## Implementation Notes

This design specification follows modern SaaS patterns seen in:
- **Linear** (clean navigation, focused interfaces)
- **Notion** (flexible layouts, rich content)
- **Calendly** (booking flow simplicity)
- **Intercom** (chat interface patterns)
- **Stripe Dashboard** (settings organization)

**Key Implementation Priorities:**
1. Build reusable component library first
2. Implement design system tokens (colors, spacing, typography)
3. Create responsive layouts with mobile-first approach
4. Add animations and transitions last
5. Test accessibility throughout development

**Code Structure Recommendations:**
- Use a modern CSS framework (Tailwind CSS recommended) or CSS-in-JS
- Component-based architecture (React, Vue, or similar)
- State management for complex flows (Redux, Zustand, etc.)
- API client with error handling and retry logic
- Form validation library (React Hook Form, Formik, etc.)

This specification should be treated as the source of truth for all UI/UX decisions. Any deviations should be documented and justified.

---

## Current UI/UX State & Corrections

**⚠️ IMPORTANT**: This section documents the current implementation state and required corrections to align with the design specification above.

### Current Inconsistencies Identified

#### 1. Dashboard Content Misplacement
**Issue**: The current dashboard (`/dashboard/` or `tenancy/templates/tenancy/dashboard.html`) displays:
- Public booking page link
- Boss chat page link  
- API endpoints (Public Chat API, Boss Chat API)
- Copy/preview functionality for links

**Problem**: This content belongs in **Settings**, not Dashboard. Dashboard should show:
- Overview statistics (meetings this week, upcoming today, etc.)
- Quick actions (Start Chat, Record Meeting, Share Booking Link)
- Recent activity feed
- Upcoming meetings preview
- Onboarding checklist

**Current Location**: `tenancy/templates/tenancy/dashboard.html`  
**Correct Location**: Should be moved to Settings → "Links & API" or "Developer Tools" section

#### 2. Login Redirect Not Using Tenant Subdomain
**Issue**: After successful login, users remain on the main domain (`platform.com`) instead of being redirected to their tenant subdomain (`{slug}.platform.com`).

**Current Behavior**:
- User logs in on `platform.com/login/`
- Login succeeds, stores tokens
- Redirects to `/app/dashboard/` on **same domain** (`platform.com/app/dashboard/`)
- User sees dashboard but URL is wrong

**Expected Behavior**:
- User logs in on `platform.com/login/` (or `{slug}.platform.com/login/`)
- Login succeeds, stores tokens
- Extract `tenant_slug` from user metadata (JWT claims)
- Redirect to `{slug}.platform.com/app/dashboard/`
- If tenant not found, show error or tenant selection

**Files Affected**:
- `auth_accounts/templates/auth_accounts/login.html` (JavaScript redirect logic)
- `auth_accounts/views.py` (LoginPageView context - sets `next_url` but doesn't construct tenant subdomain URL)

#### 3. URL Structure Inconsistency
**Issue**: Mixed URL patterns causing confusion:

**Current State**:
- Old pattern: `/dashboard/` - Works on both main domain and subdomain, uses standalone template
- New pattern: `/app/dashboard/` - Should use app shell template, but routing may be inconsistent
- Old template: `tenancy/templates/tenancy/dashboard.html` (standalone, no app shell)
- New template: `templates/app/base.html` (app shell with sidebar navigation)
- Meetings page: Uses new app shell correctly (`templates/app/meetings.html`)

**Expected State**:
- **Main domain**: Only marketing/auth pages (`/`, `/login/`, `/signup/`, `/docs/`)
- **Tenant subdomain**: All authenticated routes under `/app/*`:
  - `/app/dashboard/` - Overview dashboard
  - `/app/chat/` - Boss chat
  - `/app/meetings/` - Meeting minutes
  - `/app/settings/*` - Settings pages
- All `/app/*` routes must:
  - Require authentication
  - Use `templates/app/base.html` as base template
  - Be accessed only on tenant subdomains (not main domain)

#### 4. Template Architecture Inconsistency
**Issue**: Two different template systems coexisting:

**Current State**:
- **Old system**: Standalone templates (e.g., `tenancy/templates/tenancy/dashboard.html`) with inline styles, no navigation
- **New system**: App shell template (`templates/app/base.html`) with:
  - Top bar (logo, search, user menu)
  - Sidebar navigation (Dashboard, Chat, Meetings, Settings)
  - Mobile menu
  - Consistent styling using design tokens

**Files Using Old System**:
- `tenancy/templates/tenancy/dashboard.html` ❌
- `tenancy/templates/tenancy/boss_chat_page.html` ❌ (should use app shell)
- `tenancy/templates/tenancy/public_booking_page.html` ✅ (correct - public page, no auth)

**Files Using New System**:
- `templates/app/meetings.html` ✅
- `templates/app/settings/*.html` ✅

**Required Action**: Migrate all authenticated pages to use app shell template.

#### 5. Navigation Inconsistency
**Issue**: Dashboard doesn't have proper navigation to other sections.

**Current State**:
- Dashboard is standalone page with no navigation
- Users can't easily navigate to Chat, Meetings, or Settings from Dashboard
- No visual indication of current page/section

**Expected State**:
- Dashboard uses app shell with sidebar navigation
- Active page highlighted in sidebar
- Breadcrumbs for nested pages (e.g., Settings > Assistant)

### Corrected UI/UX Flow

#### Corrected Flow 1: Login & Redirect

1. **User visits login page**
   - Can be on `platform.com/login/` or `{slug}.platform.com/login/`
   - Enters email and password
   - Submits form

2. **Authentication succeeds**
   - API returns tokens + user data (including `tenant_id` in metadata)
   - Frontend stores tokens in localStorage
   - Frontend extracts `tenant_slug` from user metadata or makes API call to get tenant info

3. **Redirect logic** (JavaScript in login template):
   ```javascript
   // After successful login
   const userData = response.user;
   const tenantSlug = userData.user_metadata?.tenant_slug || 
                      userData.user_metadata?.desired_slug;
   
   if (tenantSlug) {
     // Redirect to tenant subdomain
     const platformDomain = window.location.hostname.replace(/^[^.]+\./, '');
     const tenantUrl = `https://${tenantSlug}.${platformDomain}/app/dashboard/`;
     window.location.href = tenantUrl;
   } else {
     // Fallback: show error or tenant selection
     showError('Unable to determine your workspace. Please contact support.');
   }
   ```

4. **User lands on tenant subdomain**
   - URL: `{slug}.platform.com/app/dashboard/`
   - Sees dashboard with app shell (sidebar, top bar)
   - Can navigate to other sections

#### Corrected Flow 2: Dashboard Structure

**Dashboard Content** (`/app/dashboard/`):
- **Header**: "Welcome back, [Name]!" with tenant name
- **Stats Cards** (3-column grid):
  - Meetings this week (count)
  - Upcoming today (count with next meeting time)
  - Booking requests pending (count)
- **Quick Actions** (large action cards):
  - "Start Boss Chat" → `/app/chat/`
  - "Record Meeting" → `/app/meetings/`
  - "Share Booking Link" → Opens modal with link + copy button
  - "View Calendar" → External link to Google Calendar (if connected)
- **Onboarding Checklist** (if incomplete):
  - Connect calendar
  - Set timezone
  - Configure assistant
- **Recent Activity**:
  - Last 5 bookings
  - Last 5 chat interactions
- **Upcoming Meetings**:
  - Next 3-5 meetings from calendar
  - Time, title, participants
  - "View all" link

**Settings Content** (`/app/settings/links` or `/app/settings/api`):
- **Public Booking Link**:
  - Full URL with copy button
  - Preview button (opens in new tab)
  - QR code option (future)
- **Boss Chat Link**:
  - Full URL with copy button
  - Open button
- **API Endpoints** (collapsible section):
  - Public Chat API: `POST /api/chat/public/`
  - Boss Chat API: `POST /api/chat/boss/`
  - Code examples (cURL, JavaScript, Python)
  - Authentication instructions
- **Webhooks** (future):
  - Configure webhook URLs
  - Event subscriptions

#### Corrected Flow 3: URL Routing

**Main Domain** (`platform.com`):
```
/                    → Landing page
/login/              → Login page
/signup/             → Signup page
/docs/               → API documentation
/about/               → About page
/contact/             → Contact page
/admin/               → Django admin
```

**Tenant Subdomain** (`{slug}.platform.com`):
```
/                    → Public booking page (anonymous, no auth)
/login/              → Login page (redirects to /app/dashboard/ after login)
/signup/             → Signup page (should redirect to main domain)
/app/dashboard/      → Dashboard (authenticated, uses app shell)
/app/chat/           → Boss chat (authenticated, uses app shell)
/app/meetings/       → Meeting minutes (authenticated, uses app shell)
/app/settings/       → Settings index (authenticated, uses app shell)
/app/settings/profile → Profile settings
/app/settings/assistant → Assistant configuration
/app/settings/integrations → Integrations
/app/settings/links  → Links & API (moved from dashboard)
/boss/               → Legacy boss chat (should redirect to /app/chat/)
```

**Routing Rules**:
- All `/app/*` routes require authentication
- All `/app/*` routes must be on tenant subdomain (404 on main domain)
- All `/app/*` routes use `templates/app/base.html`
- Public booking page (`/`) works on tenant subdomain, no auth required
- Legacy routes (`/dashboard/`, `/boss/`) should redirect to new routes

### Implementation Checklist

#### Phase 1: Fix Login Redirect
- [ ] Update `auth_accounts/templates/auth_accounts/login.html` JavaScript
- [ ] Add function to extract tenant slug from user metadata
- [ ] Construct tenant subdomain URL and redirect
- [ ] Handle error cases (no tenant found, multiple tenants)
- [ ] Test redirect on both main domain and tenant subdomain login

#### Phase 2: Migrate Dashboard
- [ ] Create new dashboard template: `templates/app/dashboard.html`
- [ ] Use `templates/app/base.html` as base
- [ ] Implement stats cards (may need new API endpoints)
- [ ] Implement quick actions
- [ ] Implement onboarding checklist
- [ ] Implement recent activity feed
- [ ] Implement upcoming meetings preview
- [ ] Update `tenancy/views.py` DashboardView to use new template
- [ ] Update URL routing if needed

#### Phase 3: Move Links/API to Settings
- [ ] Create new settings page: `templates/app/settings/links.html`
- [ ] Move booking link section from dashboard
- [ ] Move boss chat link section from dashboard
- [ ] Move API endpoints section from dashboard
- [ ] Add to settings navigation
- [ ] Update `tenancy/views.py` to create new view or extend settings views
- [ ] Add route: `/app/settings/links/`

#### Phase 4: Update URL Routing
- [ ] Ensure all `/app/*` routes require authentication
- [ ] Ensure all `/app/*` routes check for tenant subdomain
- [ ] Add redirects for legacy routes:
  - `/dashboard/` → `/app/dashboard/` (if authenticated and on subdomain)
  - `/boss/` → `/app/chat/` (if authenticated and on subdomain)
- [ ] Update all internal links to use new routes
- [ ] Test all navigation flows

#### Phase 5: Template Consistency
- [ ] Audit all templates to identify which use old vs new system
- [ ] Migrate boss chat page to use app shell (if not already)
- [ ] Ensure all authenticated pages use app shell
- [ ] Remove standalone dashboard template (after migration)
- [ ] Update any hardcoded links in templates

### Testing Checklist

After implementing corrections, test:

1. **Login Flow**:
   - [ ] Login on main domain → redirects to tenant subdomain
   - [ ] Login on tenant subdomain → stays on subdomain
   - [ ] Login with invalid credentials → shows error
   - [ ] Login with valid credentials → stores tokens, redirects correctly

2. **Dashboard**:
   - [ ] Dashboard shows on `{slug}.platform.com/app/dashboard/`
   - [ ] Dashboard uses app shell (has sidebar, top bar)
   - [ ] Dashboard shows stats, quick actions, recent activity
   - [ ] Dashboard does NOT show API endpoints
   - [ ] Quick actions navigate correctly

3. **Settings**:
   - [ ] Settings accessible from sidebar
   - [ ] Links/API page shows booking link, boss chat link, API endpoints
   - [ ] Copy buttons work
   - [ ] Preview buttons work

4. **Navigation**:
   - [ ] All sidebar links work
   - [ ] Active page highlighted in sidebar
   - [ ] Mobile menu works
   - [ ] Breadcrumbs show on nested pages

5. **URL Structure**:
   - [ ] `/app/*` routes require authentication
   - [ ] `/app/*` routes return 404 on main domain
   - [ ] Legacy routes redirect correctly
   - [ ] Public booking page works on tenant subdomain

### Notes

- **Backward Compatibility**: Consider keeping legacy routes temporarily with redirects to help users transition
- **Error Handling**: Ensure graceful error messages when tenant not found or user has no tenant
- **Multi-Tenant Support**: If users can belong to multiple tenants, add tenant switcher in user menu
- **Analytics**: Track which routes users access to identify migration success

This section should be updated as corrections are implemented and new inconsistencies are discovered.
