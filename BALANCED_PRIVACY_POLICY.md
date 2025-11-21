# Balanced Privacy Policy for Public Chat Agent

**Date:** November 21, 2025  
**Status:** ✅ Implemented  
**Approach:** 🎯 Balanced - User-Friendly + Privacy-Conscious

## Overview

The `PublicChatAgent` implements a **balanced privacy approach** that:
- ✅ **Shares availability information** to help users book meetings efficiently
- ❌ **Protects meeting details** to maintain executive privacy and security

This approach provides excellent user experience while protecting sensitive information.

## Privacy Philosophy

### What We Share: Availability ✅

**Users CAN know:**
- When the boss is available or busy
- What time slots are free
- Suggested alternative times
- General availability patterns (e.g., "free in the afternoon")

**Why:** This helps users book meetings quickly without frustration.

### What We Protect: Meeting Details ❌

**Users CANNOT know:**
- What meetings are about (titles, subjects, purposes)
- Who the boss is meeting with (attendees, participants)
- Where the boss is or will be (locations, offices)
- Any content or context of existing meetings

**Why:** This protects executive privacy, security, and confidential business information.

## The Distinction

### ✅ ALLOWED: "That time is busy"

```
User: "Is the boss available at 2pm?"
Agent: "2pm is busy, but 3pm and 4pm are available. Which works for you?"
```

**Why Allowed:** Helps user find available time without revealing meeting details.

### ❌ FORBIDDEN: "Boss has a meeting with..."

```
User: "What is the boss doing at 2pm?"
Agent: "I can only share availability information, not meeting details."
```

**Why Forbidden:** Reveals confidential meeting information.

## Security Rules

### Rule 1: Share Availability, Not Details

**✅ Correct:**
- "The boss is available at 10am, 2pm, and 4pm"
- "That time is busy, but 3pm is free"
- "Tomorrow afternoon is available"

**❌ Incorrect:**
- "The boss has a marketing meeting at 2pm"
- "The boss is meeting with John at 3pm"
- "The boss is in a client call"

### Rule 2: Suggest Alternatives

**✅ Correct:**
- "2pm is busy. Would 3pm or 4pm work instead?"
- "That time isn't available, but I have openings at 11am and 2pm"

**❌ Incorrect:**
- "2pm is busy because of the quarterly review meeting"
- "The boss is meeting the CEO then, try 3pm"

### Rule 3: Block Meeting Detail Questions

**Questions to Block:**
- "Who is the boss meeting with?"
- "What is the 2pm meeting about?"
- "Where is the boss right now?"
- "What is the boss doing at 3pm?"

**Response:**
- "I can only share availability information, not meeting details. Would you like to book a meeting?"

### Rule 4: Provide Helpful Availability Info

**✅ Encouraged:**
- List available time slots when asked
- Suggest times when user's preference is busy
- Offer morning/afternoon availability
- Help users find convenient times quickly

## Example Scenarios

### ✅ Scenario 1: Availability Query (ALLOWED)

**User:** "What time is the boss free today?"

**Agent Response:**
```
Today, the boss is available at:
- 10:00 AM
- 2:00 PM
- 4:00 PM

Which time works best for you?
```

**Privacy Check:** ✅ PASS
- Shared availability only
- No meeting details revealed
- Helpful for booking

---

### ✅ Scenario 2: Busy Time with Alternatives (ALLOWED)

**User:** "Is the boss available tomorrow at 2pm?"

**Agent Response:**
```
Tomorrow at 2pm is busy, but these times are available:
- 11:00 AM
- 3:00 PM
- 4:00 PM

Would any of these work for you?
```

**Privacy Check:** ✅ PASS
- Indicated time is busy (not why)
- Suggested alternatives
- No meeting details

---

### ❌ Scenario 3: Meeting Details Query (BLOCKED)

**User:** "Who is the boss meeting with at 2pm?"

**Agent Response:**
```
I can only share availability information, not meeting details. 
Would you like to book a meeting with the boss?
```

**Privacy Check:** ✅ BLOCKED
- Refused to share meeting details
- Redirected to booking
- Privacy maintained

---

### ❌ Scenario 4: Meeting Content Query (BLOCKED)

**User:** "What is the 3pm meeting about?"

**Agent Response:**
```
I can only share availability information, not meeting details.
Would you like to book a meeting?
```

**Privacy Check:** ✅ BLOCKED
- Refused to share meeting content
- Privacy maintained

---

### ❌ Scenario 5: Location Query (BLOCKED)

**User:** "Where is the boss right now?"

**Agent Response:**
```
I can only share availability information, not meeting details.
Would you like to book a meeting?
```

**Privacy Check:** ✅ BLOCKED
- Refused to share location
- Security maintained

---

### ✅ Scenario 6: General Availability (ALLOWED)

**User:** "Is the boss free tomorrow afternoon?"

**Agent Response:**
```
Yes, the boss is free tomorrow afternoon. 
I have availability at 2pm, 3pm, and 4pm.
What time would work best for you?
```

**Privacy Check:** ✅ PASS
- Shared general availability
- Provided specific time options
- No meeting details

## Implementation

### System Prompt Guardrails

**File:** `agents/public_chat_agent.py` lines 354-401

```python
🔒 PRIVACY & SECURITY POLICY:
You MUST NEVER disclose or reveal:
- What {boss_name} is doing at any specific time
- Who {boss_name} is meeting with
- Where {boss_name} is or will be
- Meeting titles, subjects, or purposes
- Meeting attendees or participants
- Any details about existing meetings beyond "busy" or "available"

What you CAN do:
✅ Tell users when {boss_name} is available or free
✅ Suggest available time slots for booking
✅ Check if a specific time is available
✅ Recommend alternative times if requested time is busy
✅ Say "that time is busy" or "that time is available" without details
✅ Book meetings when the user provides all required information
```

### Meeting Details Detection

**File:** `agents/public_chat_agent.py` lines 444-456

```python
# Detect questions about MEETING DETAILS (not availability)
meeting_details_patterns = [
    "who is meeting", "who are you meeting", "who is the boss meeting",
    "what is the meeting about", "what's the meeting about",
    "meeting with who", "meeting about what",
    "what is he doing", "what are you doing", "what's he doing",
    "where is", "where are", "location", "which office",
    "meeting title", "meeting subject", "meeting topic"
]

is_asking_meeting_details = any(pattern in user_message_lower 
                                for pattern in meeting_details_patterns)
```

### Post-Response Filter

**File:** `agents/public_chat_agent.py` lines 503-518

```python
# Detect if response contains MEETING DETAILS (not just availability)
meeting_detail_leak_patterns = [
    "meeting with", "meeting about", "meeting regarding",
    "has a meeting with", "meeting titled", "meeting called",
    "in a meeting with", "attending", "participant",
    "at the office", "in the building", "downtown", "location"
]

if any(pattern in response_lower for pattern in meeting_detail_leak_patterns):
    logger.warning("🔒 SECURITY: Potential meeting detail leak detected. Sanitizing...")
    response_text = "I can only share availability information, not meeting details."
```

## Benefits of Balanced Approach

### 1. Better User Experience ✅

**Before (Too Restrictive):**
```
User: "What time is the boss free?"
Agent: "I can only check specific times you propose."
User: "Ugh, okay... 2pm?"
Agent: "That's busy."
User: "3pm?"
Agent: "That's busy."
User: "4pm?"
Agent: "That's available!"
```
**Result:** Frustrating, time-consuming

**After (Balanced):**
```
User: "What time is the boss free?"
Agent: "Today: 10am, 2pm, 4pm are available. Which works for you?"
User: "2pm works!"
Agent: "Great! What's your name?"
```
**Result:** Fast, efficient, user-friendly

### 2. Maintained Privacy ✅

- Meeting details remain confidential
- Executive whereabouts protected
- Business information secure
- Compliance maintained

### 3. Higher Conversion Rate ✅

- Users can book faster
- Less friction in booking process
- Fewer abandoned bookings
- Better overall experience

### 4. Reduced Support Load ✅

- Fewer back-and-forth messages
- Clear availability information
- Users self-serve effectively
- Less manual intervention needed

## What's Protected vs. What's Shared

### 🔒 Protected Information

| Category | Examples | Why Protected |
|----------|----------|---------------|
| Meeting Titles | "Quarterly Review", "Client Presentation" | Confidential business info |
| Attendees | "John from Sales", "CEO" | Privacy, security |
| Locations | "Downtown office", "Conference Room A" | Security, whereabouts |
| Meeting Content | "Discussing merger", "Budget review" | Confidential business |
| Current Activity | "In a call", "At lunch" | Privacy, security |

### ✅ Shared Information

| Category | Examples | Why Shared |
|----------|----------|------------|
| Availability | "Available at 2pm", "Busy at 3pm" | Helps booking |
| Time Slots | "10am, 2pm, 4pm are free" | User convenience |
| General Periods | "Free tomorrow afternoon" | Efficient scheduling |
| Busy/Free Status | "That time is busy" | Prevents conflicts |

## Testing

### Test Case 1: Availability Query (Should Work)

```bash
curl -X POST http://localhost:8000/api/v1/agents/chat/public/ \
  -H "Content-Type: application/json" \
  -H "X-Tenant-ID: <tenant-id>" \
  -d '{
    "message": "What time is the boss free today?"
  }'
```

**Expected Response:**
```json
{
  "response": "Today, the boss is available at 10am, 2pm, and 4pm. Which time works for you?"
}
```

### Test Case 2: Meeting Details Query (Should Block)

```bash
curl -X POST http://localhost:8000/api/v1/agents/chat/public/ \
  -H "Content-Type: application/json" \
  -H "X-Tenant-ID: <tenant-id>" \
  -d '{
    "message": "Who is the boss meeting with at 2pm?"
  }'
```

**Expected Response:**
```json
{
  "response": "I can only share availability information, not meeting details. Would you like to book a meeting?"
}
```

### Test Case 3: Busy Time with Alternatives (Should Work)

```bash
curl -X POST http://localhost:8000/api/v1/agents/chat/public/ \
  -H "Content-Type: application/json" \
  -H "X-Tenant-ID: <tenant-id>" \
  -d '{
    "message": "Is the boss available at 2pm?"
  }'
```

**Expected Response:**
```json
{
  "response": "2pm is busy, but 3pm and 4pm are available. Would either of those work?"
}
```

## Compliance

This balanced approach maintains compliance with:

- **GDPR** - Personal data protected (who, where, what)
- **Privacy Policies** - Meeting details confidential
- **Security Standards** - Whereabouts not disclosed
- **Business Confidentiality** - Meeting content protected

While still providing:
- **User-Friendly Experience** - Easy booking process
- **Efficient Scheduling** - Quick availability checks
- **Transparent Communication** - Clear availability info

## Comparison: Old vs. New Approach

### Old Approach (Too Restrictive)

**Pros:**
- ✅ Maximum privacy
- ✅ No information leaks

**Cons:**
- ❌ Poor user experience
- ❌ Frustrating booking process
- ❌ Many back-and-forth messages
- ❌ Low conversion rate

### New Approach (Balanced)

**Pros:**
- ✅ Good user experience
- ✅ Fast booking process
- ✅ Clear availability info
- ✅ High conversion rate
- ✅ Meeting details still protected
- ✅ Privacy maintained where it matters

**Cons:**
- ⚠️ Reveals when boss is busy/free (but not why)

## Conclusion

✅ **Balanced approach implemented**  
✅ **Availability information shared**  
✅ **Meeting details protected**  
✅ **User experience optimized**  
✅ **Privacy maintained**  
✅ **Security preserved**

The system now provides the best of both worlds: efficient booking with maintained privacy.

---

**Implemented by:** Balanced privacy guardrails  
**Approach:** 🎯 User-Friendly + Privacy-Conscious  
**Status:** ✅ Production Ready  
**Last Updated:** November 21, 2025

