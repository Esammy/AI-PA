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
