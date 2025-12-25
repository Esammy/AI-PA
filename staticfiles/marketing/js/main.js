document.addEventListener('DOMContentLoaded', () => {
    initHeroAnimation();
    initSlugChecker();
});

// --- 1. Hero Chat Animation Logic ---

const publicChat = document.getElementById('chat-public');
const bossChat = document.getElementById('chat-boss');
const publicPhone = document.querySelector('.public-side');
const bossPhone = document.querySelector('.boss-side');
const pulseArrow = document.querySelector('.connection-pulse');

// Helper: Creates the typing dots indicator
function showTyping(chatContainer) {
    const indicator = document.createElement('div');
    indicator.className = 'typing-indicator';
    indicator.innerHTML = '<div class="typing-dot"></div><div class="typing-dot"></div><div class="typing-dot"></div>';
    chatContainer.appendChild(indicator);
    chatContainer.scrollTop = chatContainer.scrollHeight;
    return indicator;
}

// Helper: Adds a message bubble to the chat
async function addMessage(chatContainer, text, type, delay = 1000) {
    const typingIndicator = showTyping(chatContainer);
    // Simulate typing delay
    await new Promise(resolve => setTimeout(resolve, delay));
    typingIndicator.remove();

    const bubble = document.createElement('div');
    bubble.className = `message-bubble ${type === 'sent' ? 'message-sent' : 'message-received'}`;
    bubble.textContent = text;
    chatContainer.appendChild(bubble);
    chatContainer.scrollTop = chatContainer.scrollHeight;
}

// The Main Animation Sequence
async function runChatSequence() {
    // Reset
    publicChat.innerHTML = '';
    bossChat.innerHTML = '';
    pulseArrow.classList.remove('pulse-active');

    // Step 1: Public Side Interaction
    bossPhone.classList.remove('active-focus');
    publicPhone.classList.add('active-focus');
    await new Promise(r => setTimeout(r, 1000)); // Initial pause

    await addMessage(publicChat, "Hi, is John free for a quick sync next Tuesday at 2pm?", 'sent', 1500);
    await addMessage(publicChat, "Checking his calendar... Yes, that slot is open. Shall I book it?", 'received', 2000);
    await addMessage(publicChat, "Yes, please lock it in.", 'sent', 1000);
    await addMessage(publicChat, "Done! Meeting confirmed for Tuesday @ 2pm. I've sent you an invite.", 'received', 1500);

    // Step 2: The Transfer (Pulse Animation)
    await new Promise(r => setTimeout(r, 500));
    pulseArrow.classList.add('pulse-active');
    await new Promise(r => setTimeout(r, 1500)); // Let pulse run
    pulseArrow.classList.remove('pulse-active');


    // Step 3: Boss Side Interaction
    publicPhone.classList.remove('active-focus');
    bossPhone.classList.add('active-focus');

    await addMessage(bossChat, "📅 New booking: 'Sync' next Tuesday @ 2 PM with Sarah Client.", 'received', 800);
    await addMessage(bossChat, "Got it. Am I free for an hour before that to prep?", 'sent', 1800);
    await addMessage(bossChat, "Yes. You have a 90-minute open block right before that meeting. Want me to block 1 hour for prep?", 'received', 2200);

    // Loop the animation after a pause
    setTimeout(runChatSequence, 5000);
}

function initHeroAnimation() {
    // Start the animation sequence
    // Use IntersectionObserver to only start when visible if desired, but for hero, just start.
    runChatSequence();
}


// --- 2. Slug Claimer Logic ---

function initSlugChecker() {
    const slugInput = document.getElementById('slug-input');
    const checkBtn = document.getElementById('check-slug-btn');
    const feedback = document.getElementById('slug-feedback');
    const suggestions = document.getElementById('slug-suggestions');
    if (!slugInput || !checkBtn || !feedback) {
        return;
    }

    const config = window.LANDING_CONFIG || {};
    const slugCheckEndpoint = config.slugCheckEndpoint || '';
    const signupUrl = config.signupUrl || '/signup/';
    const platformDomain = config.platformDomain || window.location.host;

    let debounceTimer;
    const latestResult = {
        slug: '',
        available: false,
    };

    slugInput.addEventListener('input', () => {
        clearTimeout(debounceTimer);
        latestResult.available = false;
        latestResult.slug = slugInput.value.trim();
        setFeedback('', '');
        renderSuggestions([]);

        if (!slugInput.value.trim()) {
            setFeedback('Please enter a subdomain.', 'error');
            return;
        }

        debounceTimer = setTimeout(() => performSlugCheck(slugInput.value.trim()), 400);
    });

    checkBtn.addEventListener('click', async () => {
        if (latestResult.available && latestResult.slug) {
            const target = new URL(signupUrl, window.location.origin);
            target.searchParams.set('slug', latestResult.slug);
            window.location.href = target.toString();
            return;
        }

        await performSlugCheck(slugInput.value.trim() || latestResult.slug);
    });

    suggestions?.addEventListener('click', (event) => {
        const chip = event.target.closest('.suggestion-chip');
        if (!chip) {
            return;
        }
        slugInput.value = chip.dataset.slug || '';
        slugInput.dispatchEvent(new Event('input'));
    });

    async function performSlugCheck(rawSlug) {
        const slug = (rawSlug || '').toLowerCase().replace(/[^a-z0-9-]+/g, '-');
        if (!slug) {
            setFeedback('Please enter a subdomain.', 'error');
            latestResult.available = false;
            return;
        }

        if (!slugCheckEndpoint) {
            latestResult.slug = slug;
            latestResult.available = true;
            setFeedback(`Looks good! ${slug}.${platformDomain} is available.`, 'success');
            return;
        }

        setFeedback('Checking availability...', '');
        renderSuggestions([]);
        checkBtn.disabled = true;

        try {
            const response = await fetch(`${slugCheckEndpoint}?slug=${encodeURIComponent(slug)}`, {
                headers: { Accept: 'application/json' },
            });
            const data = await response.json();

            latestResult.slug = data.slug || slug;
            latestResult.available = Boolean(data.available);

            if (response.status === 429) {
                latestResult.available = false;
                setFeedback('Too many attempts. Please wait a moment and try again.', 'error');
                return;
            }

            if (latestResult.available) {
                setFeedback(`✓ ${latestResult.slug}.${platformDomain} is available!`, 'success');
            } else {
                const message = data.message || 'That subdomain is not available.';
                setFeedback(`✕ ${message}`, 'error');
                renderSuggestions(data.suggestions || []);
            }
        } catch (error) {
            console.error('Slug check failed:', error);
            latestResult.available = false;
            setFeedback('Unable to check availability. Please try again.', 'error');
        } finally {
            checkBtn.disabled = false;
        }
    }

    function setFeedback(message, state) {
        feedback.textContent = message;
        feedback.className = 'feedback-text';
        if (state === 'success') {
            feedback.classList.add('feedback-success');
            checkBtn.textContent = 'Claim URL & Sign Up';
        } else if (state === 'error') {
            feedback.classList.add('feedback-error');
            checkBtn.textContent = 'Check Availability';
        } else {
            checkBtn.textContent = 'Check Availability';
        }
    }

    function renderSuggestions(items) {
        if (!suggestions) {
            return;
        }
        if (!items.length) {
            suggestions.innerHTML = '';
            suggestions.style.display = 'none';
            return;
        }
        suggestions.style.display = 'flex';
        suggestions.innerHTML = items
            .map((item) => `<button type="button" class="suggestion-chip" data-slug="${item}">${item}.${platformDomain}</button>`)
            .join('');
    }

    // Prefill slug from URL query if present
    const params = new URLSearchParams(window.location.search);
    const presetSlug = params.get('slug');
    if (presetSlug) {
        slugInput.value = presetSlug;
        performSlugCheck(presetSlug);
    }
}