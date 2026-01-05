"""
Tools package - Provides tool interfaces with built-in access control.

Tools wrap existing agent functionality and provide a cleaner interface
with permission-based access control (public vs boss).
"""

# Lazy imports to avoid circular import issues during Django setup
# Import these directly from their modules when needed:
#   from tools.calendar_tool import CalendarTool
#   from tools.email_tool import EmailTool
#   etc.

from .base_tool import BaseTool

__all__ = [
    'BaseTool',
    # Note: Other tools should be imported directly from their modules
    # to avoid circular import issues during Django app initialization
]


