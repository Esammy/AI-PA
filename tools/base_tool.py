"""
Base Tool - Base class for all tools with access control.
"""
from __future__ import annotations

import logging
from typing import Any, Dict, List

logger = logging.getLogger(__name__)


class BaseTool:
    """
    Base class for all tools.
    
    Provides access control based on access level (public vs boss).
    All tools must inherit from this class and implement permission checks.
    """
    
    # Access levels
    ACCESS_PUBLIC = "public"
    ACCESS_BOSS = "boss"
    
    def __init__(self, tenant, access_level: str = ACCESS_PUBLIC):
        """
        Initialize tool with tenant and access level.
        
        Args:
            tenant: Tenant instance
            access_level: "public" or "boss" - determines allowed operations
        """
        self.tenant = tenant
        self.access_level = access_level
        
        # Validate access level
        if access_level not in [self.ACCESS_PUBLIC, self.ACCESS_BOSS]:
            raise ValueError(
                f"Invalid access level: {access_level}. "
                f"Must be '{self.ACCESS_PUBLIC}' or '{self.ACCESS_BOSS}'"
            )
        
        logger.info(f"Initialized {self.__class__.__name__} with access level: {access_level}")
    
    def get_permissions(self) -> Dict[str, List[str]]:
        """
        Get allowed operations per access level.
        
        Must be implemented by subclasses.
        
        Returns:
            Dict mapping access level to list of allowed operations
            Example: {
                "public": ["read", "create"],
                "boss": ["read", "create", "update", "delete"]
            }
        """
        raise NotImplementedError("Subclasses must implement get_permissions()")
    
    def _check_permission(self, operation: str) -> None:
        """
        Check if current access level allows the operation.
        
        Args:
            operation: Operation name (e.g., "check_availability", "delete_event")
        
        Raises:
            PermissionError: If operation is not allowed for current access level
        """
        permissions = self.get_permissions()
        allowed_operations = permissions.get(self.access_level, [])
        
        if operation not in allowed_operations:
            error_msg = (
                f"Operation '{operation}' is not allowed for access level '{self.access_level}'. "
                f"Allowed operations: {', '.join(allowed_operations)}"
            )
            logger.warning(error_msg)
            raise PermissionError(error_msg)
        
        logger.debug(f"Permission granted: {operation} for access level: {self.access_level}")
    
    def get_tool_schema(self) -> Dict[str, Any]:
        """
        Get tool schema for LLM function calling.
        
        Returns tool schema in OpenAI function calling format.
        Subclasses should override to provide specific schema.
        
        Returns:
            Dict with tool name, description, and parameters
        """
        return {
            "name": self.__class__.__name__.lower().replace("tool", ""),
            "description": self.__doc__ or "No description available",
            "parameters": {
                "type": "object",
                "properties": {},
                "required": [],
            },
        }
    
    def get_available_operations(self) -> List[str]:
        """
        Get list of operations available for current access level.
        
        Returns:
            List of operation names
        """
        permissions = self.get_permissions()
        return permissions.get(self.access_level, [])
    
    def __repr__(self) -> str:
        return f"{self.__class__.__name__}(access_level={self.access_level})"


