# Intelligent AI Personal Assistant - Implementation Strategy

## Executive Summary

This document outlines a strategic, phased approach to transform the current AI-PA from a basic calendar booking tool into an intelligent, proactive personal assistant that anticipates needs, learns preferences, and seamlessly manages professional life.

**Current State**: ~25% of intelligent PA vision implemented
**Target State**: Fully autonomous, context-aware, proactive assistant
**Timeline**: 6-8 months (3 major phases)
**Approach**: Incremental value delivery with continuous user feedback

---

## Strategic Principles

### 1. **Intelligence Over Features**
- Focus on making existing features smarter before adding new ones
- Every feature should learn and improve over time
- Prioritize context awareness and personalization

### 2. **Proactive Over Reactive**
- Shift from "user asks → PA responds" to "PA anticipates → user confirms"
- Surface insights before they're needed
- Reduce cognitive load on users

### 3. **Seamless Over Siloed**
- Integrate deeply rather than broadly
- Data should flow between features automatically
- One source of truth for all user context

### 4. **Conversational Over Transactional**
- Natural language for everything
- Multi-turn conversations with memory
- Personality that adapts to user style

---

## Phase 1: Foundation Intelligence (Weeks 1-8)
**Goal**: Make the PA learn and remember user preferences, establish intelligent defaults

### 1.1 User Preference System (Week 1-2)

#### Implementation
```python
# Enhance UserPreference model
class UserPreference(TenantAwareModel):
    # Work Schedule Preferences
    work_start_time = models.TimeField(default="09:00")
    work_end_time = models.TimeField(default="17:00")
    work_days = models.JSONField(default=list)  # ["monday", "tuesday", ...]
    
    # Meeting Preferences
    min_meeting_duration = models.IntegerField(default=30)
    max_meeting_duration = models.IntegerField(default=120)
    buffer_time_minutes = models.IntegerField(default=15)  # Between meetings
    max_meetings_per_day = models.IntegerField(null=True)
    
    # Focus Time Preferences
    focus_time_blocks = models.JSONField(default=list)  # [{"day": "friday", "start": "14:00", "end": "17:00"}]
    deep_work_duration = models.IntegerField(default=120)  # Preferred focus block length
    
    # Communication Preferences
    reminder_lead_time = models.IntegerField(default=30)  # Minutes before meeting
    daily_summary_time = models.TimeField(null=True)  # When to send daily summary
    weekly_planning_day = models.CharField(max_length=20, default="sunday")
    
    # Energy & Productivity Patterns (learned over time)
    energy_pattern = models.JSONField(default=dict)  # {"morning": "high", "afternoon": "medium", ...}
    preferred_meeting_times = models.JSONField(default=dict)  # Heatmap of accepted meetings
    
    # Personal Preferences
    no_meeting_days = models.JSONField(default=list)  # ["friday"]
    lunch_time_start = models.TimeField(default="12:00")
    lunch_time_end = models.TimeField(default="13:00")
    
    # AI Behavior Preferences
    proactivity_level = models.CharField(max_length=20, default="medium")  # low/medium/high
    communication_style = models.CharField(max_length=20, default="professional")  # casual/professional/formal
```

#### Integration Points
- **Calendar Agent**: Check preferences before suggesting times
- **Public Agent**: Respect work hours when booking external meetings
- **Boss Agent**: Use preferences to suggest optimal times

#### API Endpoints
```python
# New endpoints in services/views.py
POST   /api/preferences/                    # Set/update preferences
GET    /api/preferences/                    # Get current preferences
POST   /api/preferences/learn-from-history/ # Analyze past behavior to set defaults
GET    /api/preferences/suggestions/        # AI-suggested preference changes
```

#### Success Metrics
- ✅ Users can set preferences via API
- ✅ Calendar agent respects all preference constraints
- ✅ 90%+ of suggested times fall within preferred hours
- ✅ Zero bookings during "no-meeting" times

---

### 1.2 Intelligent Conflict Detection & Warnings (Week 2-3)

#### Implementation
```python
# Enhance CalendarAgent with conflict intelligence
class ConflictAnalyzer:
    def analyze_booking_impact(self, proposed_time, duration, user_prefs):
        """Analyze potential issues with proposed booking"""
        conflicts = []
        warnings = []
        
        # Check back-to-back meetings
        adjacent_events = self._get_adjacent_events(proposed_time)
        if adjacent_events['before'] and self._no_buffer(adjacent_events['before'], proposed_time):
            warnings.append({
                "type": "no_buffer_before",
                "message": f"No break before this meeting. Previous meeting ends at {adjacent_events['before'].end_time}",
                "severity": "medium"
            })
        
        # Check daily meeting load
        daily_meetings = self._count_meetings_on_day(proposed_time.date())
        if daily_meetings >= user_prefs.max_meetings_per_day:
            warnings.append({
                "type": "meeting_overload",
                "message": f"This would be your {daily_meetings + 1}th meeting today. Consider rescheduling.",
                "severity": "high"
            })
        
        # Check lunch time conflict
        if self._overlaps_lunch(proposed_time, duration, user_prefs):
            conflicts.append({
                "type": "lunch_conflict",
                "message": "This meeting overlaps with your lunch time",
                "severity": "high"
            })
        
        # Check focus time conflict
        if self._overlaps_focus_time(proposed_time, user_prefs):
            conflicts.append({
                "type": "focus_time_conflict",
                "message": "This overlaps with your scheduled focus time",
                "severity": "high"
            })
        
        # Check energy level
        energy_score = self._get_energy_score(proposed_time, user_prefs)
        if energy_score < 0.3:  # Low energy time
            warnings.append({
                "type": "low_energy_time",
                "message": f"Based on your patterns, {proposed_time.strftime('%I:%M %p')} is typically a low-energy time for you",
                "severity": "low",
                "suggestion": "Consider morning slots instead"
            })
        
        return {
            "conflicts": conflicts,
            "warnings": warnings,
            "recommended": len(conflicts) == 0 and len(warnings) <= 1
        }
```

#### Agent Integration
```python
# In PublicChatAgent.execute()
if structured_data.get("ready_for_booking"):
    # Before booking, analyze conflicts
    conflict_analysis = ConflictAnalyzer().analyze_booking_impact(
        proposed_time=preferred_times[0],
        duration=duration_minutes,
        user_prefs=self.tenant.preferences
    )
    
    if conflict_analysis["conflicts"]:
        # Block booking, suggest alternatives
        response = self._generate_conflict_response(conflict_analysis)
        return response
    
    if conflict_analysis["warnings"]:
        # Proceed but inform user
        booking_result = self.tools["calendar"].book_event(...)
        response += f"\n\n⚠️ Note: {conflict_analysis['warnings'][0]['message']}"
```

#### Success Metrics
- ✅ Zero lunch time bookings without explicit override
- ✅ 80%+ of bookings have 15-min buffer
- ✅ Users warned about meeting overload
- ✅ Focus time blocks protected

---

### 1.3 Meeting Context & Memory (Week 3-5)

#### Implementation
```python
# Enhance CalendarEvent model
class CalendarEvent(TenantAwareModel):
    # ... existing fields ...
    
    # Meeting Context
    attendees = models.JSONField(default=list)  # [{"name": "...", "email": "...", "contact_id": "..."}]
    meeting_series_id = models.UUIDField(null=True)  # Link recurring meetings
    previous_meeting_id = models.ForeignKey('self', null=True, on_delete=models.SET_NULL)
    
    # Meeting Intelligence
    ai_generated_agenda = models.TextField(blank=True)
    meeting_prep_notes = models.TextField(blank=True)
    related_documents = models.JSONField(default=list)  # [{"name": "...", "url": "..."}]
    
    # Post-Meeting Data
    meeting_notes = models.TextField(blank=True)
    action_items = models.JSONField(default=list)  # [{"task": "...", "assignee": "...", "due": "...", "status": "..."}]
    key_decisions = models.JSONField(default=list)
    next_meeting_suggested = models.DateTimeField(null=True)

# New model for meeting series tracking
class MeetingSeries(TenantAwareModel):
    series_id = models.UUIDField(primary_key=True, default=uuid.uuid4)
    title = models.CharField(max_length=500)
    participants = models.JSONField(default=list)
    frequency = models.CharField(max_length=50)  # weekly, biweekly, monthly
    context_summary = models.TextField(blank=True)  # AI-generated summary of what this series is about
    created_at = models.DateTimeField(auto_now_add=True)

# Enhance Contact model
class Contact(TenantAwareModel):
    # ... existing fields ...
    
    # Relationship Intelligence
    first_met_date = models.DateField(null=True)
    last_met_date = models.DateField(null=True)
    total_meetings = models.IntegerField(default=0)
    meeting_frequency = models.CharField(max_length=50, blank=True)  # "weekly", "monthly", etc.
    relationship_strength = models.CharField(max_length=20, default="new")  # new/occasional/regular/key
    
    # Context
    topics_discussed = models.JSONField(default=list)  # ["budget", "product launch", ...]
    last_discussion_summary = models.TextField(blank=True)
    important_dates = models.JSONField(default=dict)  # {"birthday": "...", "work_anniversary": "..."}
```

#### Meeting Prep Intelligence
```python
class MeetingPrepService:
    def generate_prep_notes(self, event: CalendarEvent):
        """Generate intelligent meeting prep notes"""
        prep_context = []
        
        # 1. Find previous meetings with same attendees
        previous_meetings = self._find_related_meetings(event.attendees, days_back=90)
        if previous_meetings:
            last_meeting = previous_meetings[0]
            prep_context.append(f"Last met: {last_meeting.start_time.strftime('%B %d')}")
            if last_meeting.action_items:
                pending_items = [item for item in last_meeting.action_items if item['status'] != 'completed']
                if pending_items:
                    prep_context.append(f"Pending action items: {len(pending_items)}")
        
        # 2. Analyze meeting purpose and generate agenda
        if event.purpose:
            agenda = self._generate_agenda_with_llm(event.purpose, previous_meetings)
            event.ai_generated_agenda = agenda
        
        # 3. Get contact context
        for attendee in event.attendees:
            contact = Contact.objects.filter(email=attendee['email']).first()
            if contact and contact.last_discussion_summary:
                prep_context.append(f"With {contact.name}: {contact.last_discussion_summary[:100]}")
        
        # 4. Generate comprehensive prep notes
        prep_notes = self._compile_prep_notes_with_llm(
            event=event,
            context=prep_context,
            previous_meetings=previous_meetings
        )
        
        event.meeting_prep_notes = prep_notes
        event.save()
        
        return prep_notes
    
    def _generate_agenda_with_llm(self, purpose: str, previous_meetings: list):
        """Use LLM to generate structured agenda"""
        context = ""
        if previous_meetings:
            context = f"Previous meetings covered: {', '.join([m.purpose for m in previous_meetings[:3]])}"
        
        prompt = f"""Generate a structured meeting agenda for:
Purpose: {purpose}
{context}

Create a professional agenda with:
1. Opening (5 min)
2. Main discussion points (with time allocations)
3. Action items review (if applicable)
4. Next steps (5 min)

Format as a clear, actionable agenda."""
        
        response = LLMProviderFactory.generate_with_tracking(
            prompt=prompt,
            tenant=self.tenant,
            system_prompt="You are an executive assistant creating meeting agendas.",
            temperature=0.7
        )
        
        return response.content
```

#### Agent Integration
```python
# In BossChatAgent - proactive prep suggestions
def _check_upcoming_meetings(self):
    """Check for meetings in next 24 hours and prepare"""
    upcoming = CalendarEvent.objects.filter(
        tenant=self.tenant,
        start_time__gte=timezone.now(),
        start_time__lte=timezone.now() + timedelta(hours=24),
        meeting_prep_notes=""  # Not yet prepared
    )
    
    for event in upcoming:
        prep_service = MeetingPrepService(self.tenant)
        prep_notes = prep_service.generate_prep_notes(event)
        
        # Optionally send proactive message
        if self.tenant.preferences.proactivity_level == "high":
            self._send_prep_notification(event, prep_notes)
```

#### Success Metrics
- ✅ All meetings have AI-generated agendas
- ✅ Prep notes reference previous meetings
- ✅ Contact relationship strength tracked
- ✅ Action items from past meetings surfaced

---

### 1.4 AI-Generated Agendas & Smart Descriptions (Week 5-6)

#### Implementation
```python
# Enhance EmailAgent to include rich agendas
class EmailAgent(BaseAgent):
    def _create_html_email(self, meeting_details: Dict[str, Any]) -> str:
        """Enhanced email with AI-generated agenda"""
        
        # Get or generate agenda
        event = CalendarEvent.objects.get(id=meeting_details['event_id'])
        if not event.ai_generated_agenda:
            prep_service = MeetingPrepService(self.tenant)
            prep_service.generate_prep_notes(event)
        
        html_template = f"""
        <div style="font-family: Arial, sans-serif; max-width: 600px; margin: 0 auto;">
            <h2>Meeting Confirmed: {meeting_details['title']}</h2>
            
            <div style="background: #f5f5f5; padding: 15px; border-radius: 8px; margin: 20px 0;">
                <p><strong>📅 When:</strong> {meeting_details['formatted_start_time']}</p>
                <p><strong>⏱️ Duration:</strong> 30 minutes</p>
                <p><strong>🎥 Join:</strong> <a href="{meeting_details['meet_link']}">Google Meet</a></p>
            </div>
            
            {self._format_agenda_html(event.ai_generated_agenda) if event.ai_generated_agenda else ''}
            
            {self._format_prep_notes_html(event.meeting_prep_notes) if event.meeting_prep_notes else ''}
            
            <div style="margin-top: 30px; padding-top: 20px; border-top: 1px solid #ddd;">
                <p style="font-size: 12px; color: #666;">
                    Powered by AI Personal Assistant
                </p>
            </div>
        </div>
        """
        
        return html_template
    
    def _format_agenda_html(self, agenda: str) -> str:
        """Format agenda as HTML"""
        return f"""
        <div style="margin: 20px 0;">
            <h3 style="color: #2c3e50;">📋 Agenda</h3>
            <div style="background: white; padding: 15px; border-left: 4px solid #3498db;">
                {agenda.replace('\n', '<br>')}
            </div>
        </div>
        """
    
    def _format_prep_notes_html(self, prep_notes: str) -> str:
        """Format prep notes as HTML"""
        return f"""
        <div style="margin: 20px 0;">
            <h3 style="color: #2c3e50;">📝 Meeting Prep</h3>
            <div style="background: #fff9e6; padding: 15px; border-left: 4px solid #f39c12;">
                {prep_notes.replace('\n', '<br>')}
            </div>
        </div>
        """
```

#### Success Metrics
- ✅ 100% of meetings have AI-generated agendas
- ✅ Agendas include time allocations
- ✅ Prep notes reference past context
- ✅ Email open rate increases by 30%+

---

### 1.5 Preference Learning from Behavior (Week 6-8)

#### Implementation
```python
class PreferenceLearningService:
    """Learn user preferences from historical behavior"""
    
    def analyze_and_update_preferences(self, tenant: Tenant):
        """Analyze past 90 days of meetings to learn patterns"""
        
        # Get historical meetings
        meetings = CalendarEvent.objects.filter(
            tenant=tenant,
            start_time__gte=timezone.now() - timedelta(days=90),
            start_time__lte=timezone.now()
        ).order_by('start_time')
        
        if meetings.count() < 10:
            return {"status": "insufficient_data"}
        
        preferences = tenant.preferences or UserPreference.objects.create(tenant=tenant)
        insights = {}
        
        # 1. Learn work hours
        work_hours = self._analyze_work_hours(meetings)
        if work_hours:
            preferences.work_start_time = work_hours['start']
            preferences.work_end_time = work_hours['end']
            insights['work_hours'] = f"Detected work hours: {work_hours['start']} - {work_hours['end']}"
        
        # 2. Learn preferred meeting times (energy pattern)
        time_preferences = self._analyze_meeting_time_preferences(meetings)
        preferences.preferred_meeting_times = time_preferences
        preferences.energy_pattern = self._infer_energy_pattern(time_preferences)
        insights['preferred_times'] = "Learned your preferred meeting times"
        
        # 3. Learn buffer time patterns
        buffer_analysis = self._analyze_buffer_times(meetings)
        if buffer_analysis['avg_buffer'] > 0:
            preferences.buffer_time_minutes = buffer_analysis['avg_buffer']
            insights['buffer'] = f"You typically leave {buffer_analysis['avg_buffer']} min between meetings"
        
        # 4. Detect no-meeting patterns
        no_meeting_days = self._detect_no_meeting_days(meetings)
        if no_meeting_days:
            preferences.no_meeting_days = no_meeting_days
            insights['no_meeting_days'] = f"Detected no-meeting days: {', '.join(no_meeting_days)}"
        
        # 5. Learn meeting duration preferences
        duration_analysis = self._analyze_meeting_durations(meetings)
        preferences.min_meeting_duration = duration_analysis['min']
        preferences.max_meeting_duration = duration_analysis['max']
        
        preferences.save()
        
        return {
            "status": "success",
            "insights": insights,
            "meetings_analyzed": meetings.count()
        }
    
    def _analyze_work_hours(self, meetings):
        """Determine typical work hours from meeting patterns"""
        meeting_hours = [m.start_time.hour for m in meetings]
        
        if not meeting_hours:
            return None
        
        # Find earliest and latest meeting times
        earliest = min(meeting_hours)
        latest = max(meeting_hours)
        
        # Round to reasonable work hours
        work_start = max(7, earliest - 1)  # At least 7am
        work_end = min(19, latest + 2)  # At most 7pm
        
        return {
            "start": f"{work_start:02d}:00",
            "end": f"{work_end:02d}:00"
        }
    
    def _analyze_meeting_time_preferences(self, meetings):
        """Build heatmap of meeting acceptance by hour"""
        hour_counts = {hour: 0 for hour in range(24)}
        
        for meeting in meetings:
            hour_counts[meeting.start_time.hour] += 1
        
        # Normalize to 0-1 scale
        max_count = max(hour_counts.values()) if hour_counts.values() else 1
        return {hour: count / max_count for hour, count in hour_counts.items()}
    
    def _infer_energy_pattern(self, time_preferences):
        """Infer energy levels from meeting preferences"""
        morning_score = sum(time_preferences.get(h, 0) for h in range(8, 12)) / 4
        afternoon_score = sum(time_preferences.get(h, 0) for h in range(12, 17)) / 5
        evening_score = sum(time_preferences.get(h, 0) for h in range(17, 20)) / 3
        
        return {
            "morning": "high" if morning_score > 0.6 else "medium" if morning_score > 0.3 else "low",
            "afternoon": "high" if afternoon_score > 0.6 else "medium" if afternoon_score > 0.3 else "low",
            "evening": "high" if evening_score > 0.6 else "medium" if evening_score > 0.3 else "low"
        }
    
    def _analyze_buffer_times(self, meetings):
        """Calculate average buffer time between meetings"""
        buffers = []
        
        for i in range(len(meetings) - 1):
            current_end = meetings[i].end_time
            next_start = meetings[i + 1].start_time
            
            if current_end.date() == next_start.date():  # Same day
                buffer_minutes = (next_start - current_end).total_seconds() / 60
                if 0 < buffer_minutes < 120:  # Reasonable buffer
                    buffers.append(buffer_minutes)
        
        if not buffers:
            return {"avg_buffer": 15}  # Default
        
        avg_buffer = sum(buffers) / len(buffers)
        return {
            "avg_buffer": int(round(avg_buffer / 5) * 5),  # Round to nearest 5
            "samples": len(buffers)
        }
    
    def _detect_no_meeting_days(self, meetings):
        """Detect days with consistently no meetings"""
        day_counts = {day: 0 for day in ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]}
        total_weeks = (meetings.last().start_time - meetings.first().start_time).days / 7
        
        for meeting in meetings:
            day_name = meeting.start_time.strftime("%A").lower()
            day_counts[day_name] += 1
        
        # If a day has < 20% of expected meetings, consider it a no-meeting day
        no_meeting_days = []
        for day, count in day_counts.items():
            expected_meetings = total_weeks * 0.8  # Expect at least 80% of weeks
            if count < expected_meetings * 0.2:
                no_meeting_days.append(day)
        
        return no_meeting_days
    
    def _analyze_meeting_durations(self, meetings):
        """Analyze typical meeting durations"""
        durations = [(m.end_time - m.start_time).total_seconds() / 60 for m in meetings]
        
        if not durations:
            return {"min": 30, "max": 60}
        
        # Most common durations
        from collections import Counter
        duration_counts = Counter([int(d) for d in durations])
        common_durations = [d for d, _ in duration_counts.most_common(3)]
        
        return {
            "min": min(common_durations),
            "max": max(common_durations)
        }
```

#### API Integration
```python
# Add to services/views.py
@api_view(['POST'])
def learn_preferences_from_history(request):
    """Analyze user's meeting history and update preferences"""
    tenant = request.tenant
    
    learning_service = PreferenceLearningService()
    result = learning_service.analyze_and_update_preferences(tenant)
    
    return Response(result)
```

#### Success Metrics
- ✅ Preferences auto-populated from history
- ✅ 85%+ accuracy in detecting work hours
- ✅ Energy patterns correctly identified
- ✅ Users accept 90%+ of suggested preferences

---

## Phase 2: Proactive Intelligence (Weeks 9-16)
**Goal**: Make the PA anticipate needs and act autonomously

### 2.1 Smart Follow-ups & Reminders (Week 9-10)

#### Implementation
```python
# New model for scheduled notifications
class ScheduledNotification(TenantAwareModel):
    notification_type = models.CharField(max_length=50)  # meeting_reminder, daily_summary, etc.
    related_event = models.ForeignKey(CalendarEvent, null=True, on_delete=models.CASCADE)
    scheduled_time = models.DateTimeField()
    sent = models.BooleanField(default=False)
    content = models.TextField()
    channel = models.CharField(max_length=20, default="email")  # email, whatsapp, slack
    
    class Meta:
        indexes = [
            models.Index(fields=['scheduled_time', 'sent']),
        ]

# Notification service with Celery tasks
class NotificationService:
    def schedule_meeting_reminders(self, event: CalendarEvent):
        """Schedule reminders for a meeting"""
        prefs = event.tenant.preferences
        
        # 30-min reminder (or user's preference)
        reminder_time = event.start_time - timedelta(minutes=prefs.reminder_lead_time)
        
        # Generate context-aware reminder content
        reminder_content = self._generate_reminder_content(event)
        
        ScheduledNotification.objects.create(
            tenant=event.tenant,
            notification_type="meeting_reminder",
            related_event=event,
            scheduled_time=reminder_time,
            content=reminder_content,
            channel="email"
        )
    
    def _generate_reminder_content(self, event: CalendarEvent):
        """Generate smart reminder with context"""
        content_parts = [
            f"Your meeting '{event.title}' starts in {event.tenant.preferences.reminder_lead_time} minutes.",
            f"📅 Time: {event.start_time.strftime('%I:%M %p')}",
            f"🎥 Join: {event.metadata.get('meet_link', 'N/A')}"
        ]
        
        # Add context from previous meetings
        if event.previous_meeting_id:
            prev_meeting = CalendarEvent.objects.get(id=event.previous_meeting_id)
            if prev_meeting.action_items:
                pending = [item for item in prev_meeting.action_items if item['status'] != 'completed']
                if pending:
                    content_parts.append(f"\n📝 Pending from last time: {pending[0]['task']}")
        
        # Add prep notes if available
        if event.meeting_prep_notes:
            content_parts.append(f"\n💡 Quick prep: {event.meeting_prep_notes[:200]}...")
        
        return "\n".join(content_parts)

# Celery task to send notifications
@shared_task
def send_scheduled_notifications():
    """Run every minute to check for due notifications"""
    now = timezone.now()
    due_notifications = ScheduledNotification.objects.filter(
        scheduled_time__lte=now,
        sent=False
    )
    
    for notification in due_notifications:
        try:
            if notification.channel == "email":
                send_mail(
                    subject=f"Reminder: {notification.related_event.title}",
                    message=notification.content,
                    from_email=settings.DEFAULT_FROM_EMAIL,
                    recipient_list=[notification.tenant.email],
                )
            # Add other channels (WhatsApp, Slack) here
            
            notification.sent = True
            notification.save()
        except Exception as e:
            logger.error(f"Failed to send notification {notification.id}: {e}")
```

#### Daily Summary Feature
```python
class DailySummaryService:
    def generate_daily_summary(self, tenant: Tenant):
        """Generate morning summary of the day ahead"""
        today = timezone.now().date()
        tomorrow = today + timedelta(days=1)
        
        # Get today's meetings
        today_meetings = CalendarEvent.objects.filter(
            tenant=tenant,
            start_time__date=today,
            start_time__gte=timezone.now()
        ).order_by('start_time')
        
        # Get tomorrow's first meeting
        tomorrow_first = CalendarEvent.objects.filter(
            tenant=tenant,
            start_time__date=tomorrow
        ).order_by('start_time').first()
        
        # Generate summary with LLM
        summary_prompt = f"""Generate a friendly, concise daily summary for {tenant.name}.

Today's meetings ({today_meetings.count()}):
{self._format_meetings_for_prompt(today_meetings)}

Tomorrow's first meeting: {tomorrow_first.title if tomorrow_first else 'None scheduled'}

Create a warm, motivating summary that:
1. Highlights key meetings today
2. Mentions any prep needed
3. Notes any potential conflicts or busy periods
4. Ends with an encouraging note

Keep it under 150 words."""
        
        response = LLMProviderFactory.generate_with_tracking(
            prompt=summary_prompt,
            tenant=tenant,
            system_prompt="You are a helpful executive assistant creating daily summaries.",
            temperature=0.8
        )
        
        return response.content
    
    def _format_meetings_for_prompt(self, meetings):
        """Format meetings for LLM prompt"""
        return "\n".join([
            f"- {m.start_time.strftime('%I:%M %p')}: {m.title} ({m.purpose[:50]}...)"
            for m in meetings
        ])

# Schedule daily summaries
@shared_task
def send_daily_summaries():
    """Send daily summaries to users who have opted in"""
    tenants = Tenant.objects.filter(
        preferences__daily_summary_time__isnull=False
    )
    
    for tenant in tenants:
        summary_time = tenant.preferences.daily_summary_time
        now = timezone.now().time()
        
        # Check if it's time to send (within 5-minute window)
        if abs((datetime.combine(date.today(), now) - datetime.combine(date.today(), summary_time)).seconds) < 300:
            summary_service = DailySummaryService()
            summary = summary_service.generate_daily_summary(tenant)
            
            # Send email
            send_mail(
                subject=f"Your day ahead - {timezone.now().strftime('%A, %B %d')}",
                message=summary,
                from_email=settings.DEFAULT_FROM_EMAIL,
                recipient_list=[tenant.email],
            )
```

#### Success Metrics
- ✅ 95%+ of reminders sent on time
- ✅ Daily summaries sent to opted-in users
- ✅ Reminders include relevant context
- ✅ User engagement with reminders >60%

---

### 2.2 Automatic Focus Time Blocking (Week 11-12)

#### Implementation
```python
class FocusTimeService:
    def analyze_and_block_focus_time(self, tenant: Tenant):
        """Automatically find and block focus time"""
        prefs = tenant.preferences
        
        # Find recurring free blocks
        free_blocks = self._find_recurring_free_blocks(tenant, min_duration=prefs.deep_work_duration)
        
        # Score blocks by quality
        scored_blocks = self._score_focus_blocks(free_blocks, prefs)
        
        # Select best blocks
        best_blocks = sorted(scored_blocks, key=lambda x: x['score'], reverse=True)[:3]
        
        # Create focus time events
        created_events = []
        for block in best_blocks:
            event = self._create_focus_time_event(tenant, block)
            created_events.append(event)
        
        return {
            "created": len(created_events),
            "blocks": [
                {
                    "day": e.start_time.strftime("%A"),
                    "time": e.start_time.strftime("%I:%M %p"),
                    "duration": (e.end_time - e.start_time).seconds // 60
                }
                for e in created_events
            ]
        }
    
    def _find_recurring_free_blocks(self, tenant: Tenant, min_duration: int):
        """Find time blocks that are consistently free"""
        # Analyze last 4 weeks
        start_date = timezone.now() - timedelta(weeks=4)
        end_date = timezone.now()
        
        # Get all meetings in this period
        meetings = CalendarEvent.objects.filter(
            tenant=tenant,
            start_time__gte=start_date,
            start_time__lte=end_date
        )
        
        # Build occupancy map for each day/hour
        occupancy = self._build_occupancy_map(meetings)
        
        # Find blocks that are free 75%+ of the time
        free_blocks = []
        for day in range(5):  # Monday-Friday
            for hour in range(9, 18):  # 9am-6pm
                if occupancy[day][hour] < 0.25:  # Free 75%+ of time
                    free_blocks.append({
                        "day": day,
                        "hour": hour,
                        "occupancy": occupancy[day][hour]
                    })
        
        # Merge adjacent hours into blocks
        merged_blocks = self._merge_adjacent_blocks(free_blocks, min_duration // 60)
        
        return merged_blocks
    
    def _score_focus_blocks(self, blocks, prefs):
        """Score blocks by quality for focus work"""
        scored = []
        
        for block in blocks:
            score = 100  # Start with perfect score
            
            # Prefer morning if high morning energy
            if prefs.energy_pattern.get('morning') == 'high' and block['hour'] < 12:
                score += 20
            
            # Prefer afternoon if high afternoon energy
            if prefs.energy_pattern.get('afternoon') == 'high' and 12 <= block['hour'] < 17:
                score += 20
            
            # Prefer longer blocks
            score += block['duration'] * 2
            
            # Prefer blocks with low historical occupancy
            score += (1 - block['occupancy']) * 30
            
            # Prefer specific days if configured
            if prefs.no_meeting_days and block['day_name'].lower() in prefs.no_meeting_days:
                score += 40
            
            block['score'] = score
            scored.append(block)
        
        return scored
    
    def _create_focus_time_event(self, tenant: Tenant, block: dict):
        """Create a recurring focus time event"""
        # Calculate next occurrence
        today = timezone.now().date()
        days_ahead = (block['day'] - today.weekday()) % 7
        next_occurrence = today + timedelta(days=days_ahead)
        
        start_time = timezone.make_aware(
            datetime.combine(next_occurrence, time(hour=block['hour']))
        )
        end_time = start_time + timedelta(hours=block['duration'])
        
        event = CalendarEvent.objects.create(
            tenant=tenant,
            title="🎯 Focus Time",
            purpose="Deep work block - automatically scheduled",
            start_time=start_time,
            end_time=end_time,
            metadata={
                "type": "focus_time",
                "auto_created": True,
                "recurring": True
            }
        )
        
        # Also create in Google Calendar
        calendar_agent = CalendarAgent(tenant)
        calendar_agent._create_google_calendar_event_direct(
            title=event.title,
            description=event.purpose,
            start_time=start_time,
            end_time=end_time
        )
        
        return event
```

#### API Integration
```python
# Add endpoint
@api_view(['POST'])
def auto_block_focus_time(request):
    """Analyze calendar and automatically block focus time"""
    tenant = request.tenant
    
    focus_service = FocusTimeService()
    result = focus_service.analyze_and_block_focus_time(tenant)
    
    return Response(result)
```

#### Success Metrics
- ✅ Focus time blocks created for 80%+ of users
- ✅ Blocks align with user energy patterns
- ✅ 90%+ of blocks remain unbooked
- ✅ Users report increased productivity

---

### 2.3 Optimal Time Suggestions (Week 13-14)

#### Implementation
```python
class OptimalTimeService:
    def suggest_optimal_times(self, tenant: Tenant, duration_minutes: int, days_ahead: int = 7):
        """Suggest best meeting times based on multiple factors"""
        
        # Get available slots
        available_slots = self._get_available_slots(tenant, duration_minutes, days_ahead)
        
        # Score each slot
        scored_slots = []
        for slot in available_slots:
            score = self._calculate_slot_score(slot, tenant)
            scored_slots.append({
                "time": slot,
                "score": score,
                "formatted": slot.strftime("%A, %B %d at %I:%M %p"),
                "reasons": self._get_score_reasons(slot, tenant, score)
            })
        
        # Return top 5 suggestions
        top_suggestions = sorted(scored_slots, key=lambda x: x['score'], reverse=True)[:5]
        
        return top_suggestions
    
    def _calculate_slot_score(self, slot: datetime, tenant: Tenant):
        """Calculate quality score for a time slot"""
        prefs = tenant.preferences
        score = 50  # Base score
        
        hour = slot.hour
        day_name = slot.strftime("%A").lower()
        
        # 1. Energy level alignment (0-30 points)
        time_of_day = "morning" if hour < 12 else "afternoon" if hour < 17 else "evening"
        energy_level = prefs.energy_pattern.get(time_of_day, "medium")
        energy_scores = {"high": 30, "medium": 20, "low": 5}
        score += energy_scores.get(energy_level, 15)
        
        # 2. Historical preference (0-25 points)
        hour_preference = prefs.preferred_meeting_times.get(str(hour), 0.5)
        score += hour_preference * 25
        
        # 3. Buffer time availability (0-20 points)
        has_buffer_before = self._check_buffer_before(slot, tenant, prefs.buffer_time_minutes)
        has_buffer_after = self._check_buffer_after(slot, tenant, duration_minutes, prefs.buffer_time_minutes)
        if has_buffer_before and has_buffer_after:
            score += 20
        elif has_buffer_before or has_buffer_after:
            score += 10
        
        # 4. Daily meeting load (0-15 points)
        meetings_that_day = self._count_meetings_on_day(slot.date(), tenant)
        if meetings_that_day == 0:
            score += 15  # First meeting of the day
        elif meetings_that_day <= 2:
            score += 10
        elif meetings_that_day <= 4:
            score += 5
        else:
            score -= 10  # Penalize overloaded days
        
        # 5. Lunch time avoidance (0-10 points)
        lunch_start = prefs.lunch_time_start
        lunch_end = prefs.lunch_time_end
        slot_time = slot.time()
        if not (lunch_start <= slot_time <= lunch_end):
            score += 10
        
        # 6. No-meeting day bonus (0-20 points)
        if day_name in prefs.no_meeting_days:
            score -= 30  # Strong penalty for no-meeting days
        
        # 7. Focus time protection (0-15 points)
        conflicts_with_focus = self._conflicts_with_focus_time(slot, tenant)
        if not conflicts_with_focus:
            score += 15
        else:
            score -= 20
        
        return max(0, min(100, score))  # Clamp between 0-100
    
    def _get_score_reasons(self, slot: datetime, tenant: Tenant, score: int):
        """Generate human-readable reasons for the score"""
        reasons = []
        prefs = tenant.preferences
        hour = slot.hour
        
        # Energy alignment
        time_of_day = "morning" if hour < 12 else "afternoon" if hour < 17 else "evening"
        energy = prefs.energy_pattern.get(time_of_day, "medium")
        if energy == "high":
            reasons.append(f"✨ Your {time_of_day} energy is typically high")
        
        # Buffer time
        has_buffer = self._check_buffer_before(slot, tenant, prefs.buffer_time_minutes) and \
                     self._check_buffer_after(slot, tenant, 30, prefs.buffer_time_minutes)
        if has_buffer:
            reasons.append(f"⏱️ Good buffer time before and after")
        
        # Meeting load
        meetings_count = self._count_meetings_on_day(slot.date(), tenant)
        if meetings_count <= 2:
            reasons.append(f"📅 Light meeting day ({meetings_count} other meetings)")
        elif meetings_count >= 5:
            reasons.append(f"⚠️ Busy day ({meetings_count} other meetings)")
        
        # Historical preference
        hour_pref = prefs.preferred_meeting_times.get(str(hour), 0.5)
        if hour_pref > 0.7:
            reasons.append(f"👍 You often accept meetings at this time")
        
        return reasons
```

#### Agent Integration
```python
# In PublicChatAgent - suggest optimal times when user asks for availability
def _handle_availability_query(self, user_message: str):
    """Handle 'when are you available' queries"""
    
    optimal_service = OptimalTimeService()
    suggestions = optimal_service.suggest_optimal_times(
        tenant=self.tenant,
        duration_minutes=30,
        days_ahead=7
    )
    
    # Format response with reasons
    response = "Here are the best times for a meeting:\n\n"
    for i, suggestion in enumerate(suggestions, 1):
        response += f"{i}. {suggestion['formatted']} (Score: {suggestion['score']}/100)\n"
        for reason in suggestion['reasons'][:2]:  # Top 2 reasons
            response += f"   {reason}\n"
        response += "\n"
    
    response += "Which time works best for you?"
    
    return response
```

#### Success Metrics
- ✅ Suggested times have 90%+ acceptance rate
- ✅ Scores correlate with user satisfaction
- ✅ Users prefer AI suggestions over manual search
- ✅ Reduced back-and-forth in scheduling

---

### 2.4 Wellness & Break Reminders (Week 15-16)

#### Implementation
```python
class WellnessService:
    def monitor_and_suggest_breaks(self, tenant: Tenant):
        """Monitor schedule and suggest breaks/wellness actions"""
        today = timezone.now().date()
        
        # Get today's meetings
        today_meetings = CalendarEvent.objects.filter(
            tenant=tenant,
            start_time__date=today
        ).order_by('start_time')
        
        wellness_actions = []
        
        # 1. Check for long meeting days
        total_meeting_time = sum([
            (m.end_time - m.start_time).total_seconds() / 3600
            for m in today_meetings
        ])
        
        if total_meeting_time > 4:
            wellness_actions.append({
                "type": "long_day_warning",
                "severity": "high",
                "message": f"You have {total_meeting_time:.1f} hours of meetings today. Remember to take breaks!",
                "action": "Consider blocking 15-min breaks between meetings"
            })
        
        # 2. Check for lunch time
        lunch_blocked = any([
            m.start_time.time() <= tenant.preferences.lunch_time_start <= m.end_time.time()
            for m in today_meetings
        ])
        
        if lunch_blocked:
            wellness_actions.append({
                "type": "lunch_conflict",
                "severity": "medium",
                "message": "You have a meeting during lunch time",
                "action": "Consider rescheduling or ordering food in advance"
            })
        
        # 3. Check for back-to-back meetings
        back_to_back_count = 0
        for i in range(len(today_meetings) - 1):
            if today_meetings[i].end_time >= today_meetings[i + 1].start_time:
                back_to_back_count += 1
        
        if back_to_back_count >= 3:
            wellness_actions.append({
                "type": "back_to_back_overload",
                "severity": "high",
                "message": f"You have {back_to_back_count} back-to-back meetings today",
                "action": "Try to add 5-10 min buffers to stretch and reset"
            })
        
        # 4. Hydration reminder for long stretches
        longest_stretch = self._find_longest_meeting_stretch(today_meetings)
        if longest_stretch > 2:  # More than 2 hours continuous
            wellness_actions.append({
                "type": "hydration_reminder",
                "severity": "low",
                "message": f"You have a {longest_stretch:.1f}-hour meeting stretch",
                "action": "Keep water nearby and take sips during meetings"
            })
        
        return wellness_actions
    
    def send_wellness_notifications(self, tenant: Tenant, actions: list):
        """Send wellness notifications to user"""
        if not actions:
            return
        
        # Group by severity
        high_priority = [a for a in actions if a['severity'] == 'high']
        
        if high_priority:
            # Send immediate notification
            message = "🌟 Wellness Check-In\n\n"
            for action in high_priority:
                message += f"⚠️ {action['message']}\n"
                message += f"💡 Suggestion: {action['action']}\n\n"
            
            send_mail(
                subject="Wellness Check: Your Schedule Today",
                message=message,
                from_email=settings.DEFAULT_FROM_EMAIL,
                recipient_list=[tenant.email],
            )

# Scheduled task
@shared_task
def daily_wellness_check():
    """Run wellness check for all users each morning"""
    tenants = Tenant.objects.filter(is_active=True)
    
    for tenant in tenants:
        wellness_service = WellnessService()
        actions = wellness_service.monitor_and_suggest_breaks(tenant)
        
        if actions:
            wellness_service.send_wellness_notifications(tenant, actions)
```

#### Success Metrics
- ✅ Wellness alerts sent for 100% of long meeting days
- ✅ Users report better work-life balance
- ✅ Reduced meeting fatigue
- ✅ Lunch time conflicts reduced by 80%

---

# PHASE 3 DOWNWARD NOT YET IMPLEMENTED
## Phase 3: Advanced Intelligence & Integrations (Weeks 17-24)
**Goal**: Deep integrations, voice interface, and autonomous action

### 3.1 Multi-Turn Conversation Memory (Week 17-18)

#### Implementation
```python
# Enhance Conversation model
class Conversation(TenantAwareModel):
    # ... existing fields ...
    
    # Conversation state
    conversation_state = models.JSONField(default=dict)  # Track multi-turn context
    pending_action = models.JSONField(null=True)  # Action waiting for confirmation
    last_topic = models.CharField(max_length=200, blank=True)
    
    # Conversation intelligence
    sentiment = models.CharField(max_length=20, default="neutral")  # positive/neutral/negative
    urgency_level = models.CharField(max_length=20, default="normal")  # low/normal/high/urgent
    
    def update_state(self, key: str, value: Any):
        """Update conversation state"""
        self.conversation_state[key] = value
        self.save()
    
    def get_state(self, key: str, default=None):
        """Get conversation state value"""
        return self.conversation_state.get(key, default)

# Enhanced agent with conversation memory
class BossChatAgent(BaseAgent):
    def _handle_multi_turn_conversation(self, user_message: str, conversation: Conversation):
        """Handle complex multi-turn conversations"""
        
        # Check if there's a pending action
        if conversation.pending_action:
            return self._handle_pending_action(user_message, conversation)
        
        # Detect complex requests
        if self._is_complex_request(user_message):
            return self._initiate_multi_turn_flow(user_message, conversation)
        
        # Normal single-turn handling
        return self._handle_message_with_tools(user_message, ...)
    
    def _is_complex_request(self, message: str) -> bool:
        """Detect if request requires multiple turns"""
        complex_patterns = [
            "move.*and check",
            "reschedule.*if.*available",
            "find time.*with.*and.*",
            "cancel.*and.*notify",
        ]
        
        import re
        return any(re.search(pattern, message.lower()) for pattern in complex_patterns)
    
    def _initiate_multi_turn_flow(self, message: str, conversation: Conversation):
        """Start a multi-turn conversation flow"""
        
        # Parse the complex request
        parsed_request = self._parse_complex_request(message)
        
        # Store pending action
        conversation.pending_action = {
            "type": parsed_request["type"],
            "steps": parsed_request["steps"],
            "current_step": 0,
            "collected_data": {}
        }
        conversation.save()
        
        # Ask for first piece of information
        first_step = parsed_request["steps"][0]
        response = self._generate_step_question(first_step)
        
        return {
            "response": response,
            "needs_more_info": True,
            "pending_action": conversation.pending_action
        }
    
    def _handle_pending_action(self, user_message: str, conversation: Conversation):
        """Continue a multi-turn conversation"""
        action = conversation.pending_action
        current_step = action["steps"][action["current_step"]]
        
        # Process user's response for current step
        extracted_data = self._extract_data_for_step(user_message, current_step)
        action["collected_data"][current_step["key"]] = extracted_data
        
        # Move to next step
        action["current_step"] += 1
        
        # Check if we have all information
        if action["current_step"] >= len(action["steps"]):
            # Execute the action
            result = self._execute_complex_action(action)
            
            # Clear pending action
            conversation.pending_action = None
            conversation.save()
            
            return {
                "response": result["message"],
                "needs_more_info": False,
                "action_completed": True
            }
        
        # Ask next question
        next_step = action["steps"][action["current_step"]]
        conversation.save()
        
        return {
            "response": self._generate_step_question(next_step),
            "needs_more_info": True,
            "pending_action": action
        }
    
    def _parse_complex_request(self, message: str):
        """Parse complex request into steps"""
        # Use LLM to break down the request
        prompt = f"""Break down this complex request into steps:
"{message}"

Identify:
1. The main action (reschedule, cancel, find time, etc.)
2. Any conditions or dependencies
3. Information needed from user
4. Steps to execute

Return as JSON with steps array."""
        
        response = LLMProviderFactory.generate_with_tracking(
            prompt=prompt,
            tenant=self.tenant,
            system_prompt="You are a task breakdown assistant.",
            temperature=0.3
        )
        
        # Parse and return structured steps
        import json
        return json.loads(response.content)
```

#### Success Metrics
- ✅ Complex requests handled in 2-3 turns
- ✅ 90%+ success rate for multi-step actions
- ✅ Users feel understood in complex scenarios
- ✅ Reduced frustration with scheduling

---

### 3.2 Slack Integration (Week 19-20)

#### Implementation
```python
# New service connection for Slack
class SlackOAuthService:
    SLACK_SCOPES = [
        'chat:write',
        'users:read',
        'channels:read',
        'im:write',
        'commands'
    ]
    
    def get_authorization_url(self, tenant: Tenant, state: str):
        """Generate Slack OAuth URL"""
        params = {
            'client_id': settings.SLACK_CLIENT_ID,
            'scope': ','.join(self.SLACK_SCOPES),
            'state': state,
            'redirect_uri': settings.SLACK_REDIRECT_URI
        }
        
        return f"https://slack.com/oauth/v2/authorize?{urlencode(params)}"
    
    def exchange_code_for_tokens(self, code: str):
        """Exchange authorization code for access token"""
        response = requests.post(
            'https://slack.com/api/oauth.v2.access',
            data={
                'client_id': settings.SLACK_CLIENT_ID,
                'client_secret': settings.SLACK_CLIENT_SECRET,
                'code': code,
                'redirect_uri': settings.SLACK_REDIRECT_URI
            }
        )
        
        return response.json()

# Slack notification service
class SlackNotificationService:
    def __init__(self, tenant: Tenant):
        self.tenant = tenant
        self.slack_connection = ServiceConnection.objects.filter(
            tenant=tenant,
            service_type=ServiceConnection.SERVICE_SLACK,
            is_active=True
        ).first()
    
    def send_meeting_reminder(self, event: CalendarEvent):
        """Send meeting reminder via Slack"""
        if not self.slack_connection:
            return {"success": False, "error": "Slack not connected"}
        
        access_token = self.slack_connection.access_token
        
        # Build rich message block
        blocks = [
            {
                "type": "header",
                "text": {
                    "type": "plain_text",
                    "text": f"📅 Meeting in {self.tenant.preferences.reminder_lead_time} minutes"
                }
            },
            {
                "type": "section",
                "fields": [
                    {
                        "type": "mrkdwn",
                        "text": f"*Meeting:*\n{event.title}"
                    },
                    {
                        "type": "mrkdwn",
                        "text": f"*Time:*\n{event.start_time.strftime('%I:%M %p')}"
                    }
                ]
            },
            {
                "type": "actions",
                "elements": [
                    {
                        "type": "button",
                        "text": {
                            "type": "plain_text",
                            "text": "Join Meeting"
                        },
                        "url": event.metadata.get('meet_link'),
                        "style": "primary"
                    }
                ]
            }
        ]
        
        # Add prep notes if available
        if event.meeting_prep_notes:
            blocks.insert(2, {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": f"*Quick Prep:*\n{event.meeting_prep_notes[:200]}..."
                }
            })
        
        # Send to Slack
        response = requests.post(
            'https://slack.com/api/chat.postMessage',
            headers={'Authorization': f'Bearer {access_token}'},
            json={
                'channel': self.slack_connection.metadata.get('user_id'),
                'blocks': blocks
            }
        )
        
        return response.json()
    
    def send_daily_summary(self, summary_text: str):
        """Send daily summary via Slack"""
        if not self.slack_connection:
            return {"success": False, "error": "Slack not connected"}
        
        access_token = self.slack_connection.access_token
        
        response = requests.post(
            'https://slack.com/api/chat.postMessage',
            headers={'Authorization': f'Bearer {access_token}'},
            json={
                'channel': self.slack_connection.metadata.get('user_id'),
                'text': f"🌅 *Your Day Ahead*\n\n{summary_text}"
            }
        )
        
        return response.json()

# Slack slash command handler
@api_view(['POST'])
def slack_command_handler(request):
    """Handle /schedule, /meetings, /availability Slack commands"""
    command = request.data.get('command')
    text = request.data.get('text')
    user_id = request.data.get('user_id')
    
    # Find tenant by Slack user ID
    slack_connection = ServiceConnection.objects.filter(
        service_type=ServiceConnection.SERVICE_SLACK,
        metadata__user_id=user_id
    ).first()
    
    if not slack_connection:
        return Response({
            "text": "Please connect your AI-PA account first."
        })
    
    tenant = slack_connection.tenant
    
    # Route to appropriate agent
    if command == '/schedule':
        agent = PublicChatAgent(tenant)
        result = agent.execute({"message": f"Book a meeting: {text}"})
        return Response({"text": result['response']})
    
    elif command == '/meetings':
        agent = BossChatAgent(tenant)
        result = agent.execute({"message": "What's on my calendar today?"})
        return Response({"text": result['response']})
    
    elif command == '/availability':
        agent = BossChatAgent(tenant)
        result = agent.execute({"message": f"Am I available {text}?"})
        return Response({"text": result['response']})
    
    return Response({"text": "Unknown command"})
```

#### Success Metrics
- ✅ Slack integration active for 60%+ of users
- ✅ Reminders delivered via Slack with 95%+ success rate
- ✅ Slash commands used regularly
- ✅ Users prefer Slack over email for quick updates

---

### 3.3 Voice Interface (Week 21-22)

#### Implementation
```python
# Voice processing service
class VoiceProcessingService:
    def __init__(self):
        from google.cloud import speech_v1
        self.speech_client = speech_v1.SpeechClient()
    
    def transcribe_audio(self, audio_content: bytes, language_code: str = "en-US"):
        """Transcribe audio to text using Google Speech-to-Text"""
        
        audio = speech_v1.RecognitionAudio(content=audio_content)
        config = speech_v1.RecognitionConfig(
            encoding=speech_v1.RecognitionConfig.AudioEncoding.LINEAR16,
            sample_rate_hertz=16000,
            language_code=language_code,
            enable_automatic_punctuation=True,
            model="command_and_search"  # Optimized for voice commands
        )
        
        response = self.speech_client.recognize(config=config, audio=audio)
        
        if not response.results:
            return None
        
        # Get best transcription
        transcript = response.results[0].alternatives[0].transcript
        confidence = response.results[0].alternatives[0].confidence
        
        return {
            "text": transcript,
            "confidence": confidence
        }
    
    def text_to_speech(self, text: str, language_code: str = "en-US"):
        """Convert text to speech using Google Text-to-Speech"""
        from google.cloud import texttospeech_v1
        
        tts_client = texttospeech_v1.TextToSpeechClient()
        
        synthesis_input = texttospeech_v1.SynthesisInput(text=text)
        
        voice = texttospeech_v1.VoiceSelectionParams(
            language_code=language_code,
            name="en-US-Neural2-F",  # Female voice
            ssml_gender=texttospeech_v1.SsmlVoiceGender.FEMALE
        )
        
        audio_config = texttospeech_v1.AudioConfig(
            audio_encoding=texttospeech_v1.AudioEncoding.MP3,
            speaking_rate=1.0,
            pitch=0.0
        )
        
        response = tts_client.synthesize_speech(
            input=synthesis_input,
            voice=voice,
            audio_config=audio_config
        )
        
        return response.audio_content

# Voice API endpoint
@api_view(['POST'])
def voice_command(request):
    """Handle voice commands"""
    tenant = request.tenant
    audio_file = request.FILES.get('audio')
    
    if not audio_file:
        return Response({"error": "No audio file provided"}, status=400)
    
    # Transcribe audio
    voice_service = VoiceProcessingService()
    transcription = voice_service.transcribe_audio(audio_file.read())
    
    if not transcription or transcription['confidence'] < 0.7:
        return Response({
            "error": "Could not understand audio. Please try again.",
            "confidence": transcription['confidence'] if transcription else 0
        }, status=400)
    
    # Process command through appropriate agent
    user_message = transcription['text']
    
    # Determine if boss or public query
    if request.user.is_authenticated and request.user.tenant == tenant:
        agent = BossChatAgent(tenant)
    else:
        agent = PublicChatAgent(tenant)
    
    result = agent.execute({"message": user_message})
    
    # Convert response to speech
    audio_response = voice_service.text_to_speech(result['response'])
    
    return Response({
        "transcription": user_message,
        "confidence": transcription['confidence'],
        "response_text": result['response'],
        "response_audio": base64.b64encode(audio_response).decode('utf-8'),
        "conversation_id": result.get('conversation_id')
    })
```

#### Mobile/Web Integration
```javascript
// Example client-side implementation
class VoiceAssistant {
    constructor(apiUrl, authToken) {
        this.apiUrl = apiUrl;
        this.authToken = authToken;
        this.mediaRecorder = null;
        this.audioChunks = [];
    }
    
    async startRecording() {
        const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
        this.mediaRecorder = new MediaRecorder(stream);
        
        this.mediaRecorder.ondataavailable = (event) => {
            this.audioChunks.push(event.data);
        };
        
        this.mediaRecorder.onstop = async () => {
            const audioBlob = new Blob(this.audioChunks, { type: 'audio/wav' });
            await this.sendAudioToServer(audioBlob);
            this.audioChunks = [];
        };
        
        this.mediaRecorder.start();
    }
    
    stopRecording() {
        if (this.mediaRecorder && this.mediaRecorder.state === 'recording') {
            this.mediaRecorder.stop();
        }
    }
    
    async sendAudioToServer(audioBlob) {
        const formData = new FormData();
        formData.append('audio', audioBlob, 'voice_command.wav');
        
        const response = await fetch(`${this.apiUrl}/api/voice/command/`, {
            method: 'POST',
            headers: {
                'Authorization': `Bearer ${this.authToken}`
            },
            body: formData
        });
        
        const result = await response.json();
        
        // Play audio response
        if (result.response_audio) {
            this.playAudioResponse(result.response_audio);
        }
        
        return result;
    }
    
    playAudioResponse(base64Audio) {
        const audio = new Audio(`data:audio/mp3;base64,${base64Audio}`);
        audio.play();
    }
}

// Usage
const assistant = new VoiceAssistant('https://api.yourapp.com', 'user_token');

// Hold to speak
document.getElementById('voiceButton').addEventListener('mousedown', () => {
    assistant.startRecording();
});

document.getElementById('voiceButton').addEventListener('mouseup', () => {
    assistant.stopRecording();
});
```

#### Success Metrics
- ✅ 95%+ transcription accuracy
- ✅ Voice commands processed in <3s
- ✅ Users adopt voice for hands-free scenarios
- ✅ Voice interface available on mobile and web

---

### 3.4 Action Item Tracking (Week 23-24)

#### Implementation
```python
# New model for action items
class ActionItem(TenantAwareModel):
    task = models.TextField()
    related_meeting = models.ForeignKey(CalendarEvent, on_delete=models.CASCADE)
    assignee = models.CharField(max_length=200)  # Name or email
    due_date = models.DateField(null=True)
    status = models.CharField(max_length=20, default="pending")  # pending/in_progress/completed/cancelled
    priority = models.CharField(max_length=20, default="medium")  # low/medium/high
    
    # Tracking
    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True)
    reminded_count = models.IntegerField(default=0)
    
    class Meta:
        indexes = [
            models.Index(fields=['status', 'due_date']),
            models.Index(fields=['assignee', 'status']),
        ]

# Action item extraction service
class ActionItemService:
    def extract_action_items_from_notes(self, meeting_notes: str, event: CalendarEvent):
        """Use LLM to extract action items from meeting notes"""
        
        prompt = f"""Extract action items from these meeting notes:

Meeting: {event.title}
Date: {event.start_time.strftime('%B %d, %Y')}

Notes:
{meeting_notes}

Extract all action items with:
1. The task description
2. Who is responsible (if mentioned)
3. Due date (if mentioned)
4. Priority level (high/medium/low)

Return as JSON array:
[
  {{
    "task": "...",
    "assignee": "...",
    "due_date": "YYYY-MM-DD or null",
    "priority": "high/medium/low"
  }}
]
"""
        
        response = LLMProviderFactory.generate_with_tracking(
            prompt=prompt,
            tenant=event.tenant,
            system_prompt="You are an expert at extracting action items from meeting notes.",
            temperature=0.3
        )
        
        # Parse JSON response
        import json
        import re
        json_match = re.search(r'\[.*\]', response.content, re.DOTALL)
        
        if not json_match:
            return []
        
        action_items_data = json.loads(json_match.group())
        
        # Create ActionItem objects
        action_items = []
        for item_data in action_items_data:
            action_item = ActionItem.objects.create(
                tenant=event.tenant,
                task=item_data['task'],
                related_meeting=event,
                assignee=item_data.get('assignee', 'Unassigned'),
                due_date=item_data.get('due_date'),
                priority=item_data.get('priority', 'medium'),
                status='pending'
            )
            action_items.append(action_item)
        
        # Update event with action items
        event.action_items = [
            {
                "id": str(item.id),
                "task": item.task,
                "assignee": item.assignee,
                "due_date": str(item.due_date) if item.due_date else None,
                "status": item.status
            }
            for item in action_items
        ]
        event.save()
        
        return action_items
    
    def check_overdue_items(self, tenant: Tenant):
        """Find overdue action items"""
        today = timezone.now().date()
        
        overdue_items = ActionItem.objects.filter(
            tenant=tenant,
            status__in=['pending', 'in_progress'],
            due_date__lt=today
        )
        
        return overdue_items
    
    def send_action_item_reminders(self, tenant: Tenant):
        """Send reminders for pending action items"""
        
        # Get items due in next 3 days
        upcoming_due = ActionItem.objects.filter(
            tenant=tenant,
            status='pending',
            due_date__lte=timezone.now().date() + timedelta(days=3),
            due_date__gte=timezone.now().date()
        )
        
        if not upcoming_due.exists():
            return
        
        # Group by due date
        from collections import defaultdict
        items_by_date = defaultdict(list)
        
        for item in upcoming_due:
            items_by_date[item.due_date].append(item)
        
        # Generate reminder email
        email_content = "📋 Action Item Reminders\n\n"
        
        for due_date, items in sorted(items_by_date.items()):
            days_until = (due_date - timezone.now().date()).days
            if days_until == 0:
                date_label = "Due Today"
            elif days_until == 1:
                date_label = "Due Tomorrow"
            else:
                date_label = f"Due in {days_until} days"
            
            email_content += f"\n{date_label} ({due_date.strftime('%B %d')}):\n"
            for item in items:
                email_content += f"  • {item.task}\n"
                email_content += f"    From: {item.related_meeting.title}\n"
        
        # Send email
        send_mail(
            subject="Action Item Reminders",
            message=email_content,
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[tenant.email],
        )
        
        # Update reminded count
        for item in upcoming_due:
            item.reminded_count += 1
            item.save()

# API endpoints
@api_view(['POST'])
def extract_action_items(request):
    """Extract action items from meeting notes"""
    tenant = request.tenant
    event_id = request.data.get('event_id')
    meeting_notes = request.data.get('notes')
    
    event = CalendarEvent.objects.get(id=event_id, tenant=tenant)
    
    action_service = ActionItemService()
    action_items = action_service.extract_action_items_from_notes(meeting_notes, event)
    
    return Response({
        "success": True,
        "action_items": [
            {
                "id": str(item.id),
                "task": item.task,
                "assignee": item.assignee,
                "due_date": str(item.due_date) if item.due_date else None,
                "priority": item.priority
            }
            for item in action_items
        ]
    })

@api_view(['GET'])
def list_action_items(request):
    """List all action items with filtering"""
    tenant = request.tenant
    status = request.query_params.get('status', 'pending')
    
    items = ActionItem.objects.filter(
        tenant=tenant,
        status=status
    ).order_by('due_date')
    
    return Response({
        "action_items": [
            {
                "id": str(item.id),
                "task": item.task,
                "assignee": item.assignee,
                "due_date": str(item.due_date) if item.due_date else None,
                "priority": item.priority,
                "status": item.status,
                "related_meeting": item.related_meeting.title,
                "meeting_date": item.related_meeting.start_time.isoformat()
            }
            for item in items
        ]
    })

@api_view(['PATCH'])
def update_action_item(request, item_id):
    """Update action item status"""
    tenant = request.tenant
    item = ActionItem.objects.get(id=item_id, tenant=tenant)
    
    new_status = request.data.get('status')
    if new_status:
        item.status = new_status
        if new_status == 'completed':
            item.completed_at = timezone.now()
        item.save()
    
    return Response({"success": True})

# Scheduled task
@shared_task
def send_action_item_reminders_task():
    """Send action item reminders to all users"""
    tenants = Tenant.objects.filter(is_active=True)
    
    for tenant in tenants:
        action_service = ActionItemService()
        action_service.send_action_item_reminders(tenant)
```

#### Success Metrics
- ✅ 90%+ accuracy in action item extraction
- ✅ Users track 80%+ of action items
- ✅ Completion rate increases by 40%
- ✅ Reduced forgotten follow-ups

---

## Implementation Timeline

### Month 1-2: Foundation Intelligence
- **Week 1-2**: User Preference System
- **Week 3**: Conflict Detection & Warnings
- **Week 4-5**: Meeting Context & Memory
- **Week 6**: AI-Generated Agendas
- **Week 7-8**: Preference Learning

**Deliverable**: Smart PA that learns and remembers

### Month 3-4: Proactive Intelligence
- **Week 9-10**: Smart Follow-ups & Reminders
- **Week 11-12**: Automatic Focus Time Blocking
- **Week 13-14**: Optimal Time Suggestions
- **Week 15-16**: Wellness & Break Reminders

**Deliverable**: Proactive PA that anticipates needs

### Month 5-6: Advanced Intelligence
- **Week 17-18**: Multi-Turn Conversations
- **Week 19-20**: Slack Integration
- **Week 21-22**: Voice Interface
- **Week 23-24**: Action Item Tracking

**Deliverable**: Fully autonomous, multi-channel PA

---

## Technical Requirements

### Infrastructure
```yaml
# New dependencies
dependencies:
  - celery>=5.3.0  # Background tasks
  - redis>=4.5.0  # Task queue
  - google-cloud-speech>=2.20.0  # Voice recognition
  - google-cloud-texttospeech>=2.14.0  # Voice synthesis
  - slack-sdk>=3.21.0  # Slack integration
  - pytz>=2023.3  # Timezone handling

# Celery configuration
celery:
  broker: redis://localhost:6379/0
  result_backend: redis://localhost:6379/0
  beat_schedule:
    send-daily-summaries:
      task: agents.tasks.send_daily_summaries
      schedule: crontab(hour=7, minute=0)
    send-reminders:
      task: agents.tasks.send_scheduled_notifications
      schedule: crontab(minute='*/1')  # Every minute
    wellness-check:
      task: agents.tasks.daily_wellness_check
      schedule: crontab(hour=8, minute=0)
    action-item-reminders:
      task: agents.tasks.send_action_item_reminders_task
      schedule: crontab(hour=9, minute=0)
```

### Database Migrations
```python
# Key new models to add
- UserPreference (enhanced)
- MeetingSeries
- ScheduledNotification
- ActionItem
- Enhanced CalendarEvent fields
- Enhanced Contact fields
- Enhanced Conversation fields
```

### API Endpoints Summary
```
# Preferences
POST   /api/preferences/
GET    /api/preferences/
POST   /api/preferences/learn-from-history/

# Focus Time
POST   /api/focus-time/auto-block/

# Action Items
POST   /api/action-items/extract/
GET    /api/action-items/
PATCH  /api/action-items/{id}/

# Voice
POST   /api/voice/command/

# Slack
GET    /api/integrations/slack/authorize/
GET    /api/integrations/slack/callback/
POST   /api/slack/command/

# Optimal Times
GET    /api/availability/optimal-times/
```

---

## Success Metrics & KPIs

### Phase 1 Metrics
- User preference adoption: 80%+
- Conflict detection accuracy: 95%+
- Meeting prep note quality: 8/10 user rating
- Agenda generation usage: 90%+

### Phase 2 Metrics
- Reminder delivery success: 95%+
- Focus time block utilization: 85%+
- Optimal time acceptance rate: 90%+
- Wellness alert engagement: 60%+

### Phase 3 Metrics
- Multi-turn conversation success: 90%+
- Slack integration adoption: 60%+
- Voice command accuracy: 95%+
- Action item completion rate: 70%+

### Overall Success
- User satisfaction: 9/10
- Time saved per user: 5+ hours/week
- Meeting efficiency: 30% improvement
- User retention: 85%+ after 3 months

---

## Risk Mitigation

### Technical Risks
1. **LLM Costs**: Implement caching, optimize prompts, use smaller models for simple tasks
2. **API Rate Limits**: Implement exponential backoff, queue management
3. **Data Privacy**: End-to-end encryption, GDPR compliance, user data controls
4. **Performance**: Async operations, caching, database optimization

### User Adoption Risks
1. **Complexity**: Gradual feature rollout, in-app tutorials
2. **Trust**: Transparent AI decisions, user control, easy opt-out
3. **Integration Friction**: One-click OAuth, clear value proposition
4. **Change Resistance**: Start with opt-in features, demonstrate value early

---

## Conclusion

This implementation strategy transforms your AI-PA from a basic booking tool into a truly intelligent assistant that:

1. **Learns** user preferences and patterns
2. **Anticipates** needs before being asked
3. **Protects** user wellbeing and productivity
4. **Integrates** seamlessly across platforms
5. **Communicates** naturally via text and voice
6. **Tracks** commitments and ensures follow-through

**Key Differentiators:**
- ✅ Proactive intelligence (not just reactive)
- ✅ Context-aware decision making
- ✅ Multi-modal interaction (text, voice, Slack)
- ✅ Wellness-focused scheduling
- ✅ Continuous learning from behavior

**Next Steps:**
1. Review and approve this strategy
2. Set up development environment (Celery, Redis)
3. Begin Phase 1, Week 1: User Preference System
4. Establish feedback loops with early users
5. Iterate based on real-world usage

This is an ambitious but achievable roadmap that will position your AI-PA as a best-in-class intelligent assistant for professionals.