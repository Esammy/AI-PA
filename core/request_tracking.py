"""
Request ID tracking middleware for distributed tracing.

Adds a unique request ID to each request and propagates it through
the entire request lifecycle for easier debugging and monitoring.
"""
import uuid
import logging
from django.utils.deprecation import MiddlewareMixin

logger = logging.getLogger(__name__)


class RequestIDMiddleware(MiddlewareMixin):
    """
    Middleware that adds a unique request ID to each request.
    
    The request ID is:
    1. Generated for each request (or extracted from X-Request-ID header)
    2. Added to request object as request.id
    3. Added to response headers as X-Request-ID
    4. Added to all log messages via logging context
    
    This enables:
    - Tracing a request through coordinators → agents → tools
    - Correlating logs across services
    - Debugging production issues
    """
    
    def process_request(self, request):
        """Add request ID to request."""
        # Try to get request ID from header (for distributed tracing)
        request_id = request.META.get('HTTP_X_REQUEST_ID')
        
        # Generate new ID if not provided
        if not request_id:
            request_id = str(uuid.uuid4())
        
        # Store on request object
        request.id = request_id
        
        # Add to logging context (thread-local)
        # This makes the request ID available to all log messages
        import threading
        if not hasattr(threading.current_thread(), 'request_id'):
            threading.current_thread().request_id = request_id
        
        return None
    
    def process_response(self, request, response):
        """Add request ID to response headers."""
        request_id = getattr(request, 'id', None)
        if request_id:
            response['X-Request-ID'] = request_id
        
        # Clean up thread-local
        import threading
        if hasattr(threading.current_thread(), 'request_id'):
            delattr(threading.current_thread(), 'request_id')
        
        return response
    
    def process_exception(self, request, exception):
        """Log exception with request ID."""
        request_id = getattr(request, 'id', 'unknown')
        logger.error(
            f"[{request_id}] Exception during request: {exception}",
            exc_info=True,
            extra={'request_id': request_id}
        )
        return None


class RequestIDLogFilter(logging.Filter):
    """
    Logging filter that adds request ID to log records.
    
    Usage in settings.py:
        'filters': {
            'request_id': {
                '()': 'core.request_tracking.RequestIDLogFilter',
            },
        },
    """
    
    def filter(self, record):
        """Add request_id to log record."""
        import threading
        request_id = getattr(threading.current_thread(), 'request_id', None)
        record.request_id = request_id or 'no-request'
        return True
