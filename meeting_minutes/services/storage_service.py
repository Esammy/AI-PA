"""
File Storage Service - Abstraction layer for audio file storage.

Supports local filesystem (default) and S3 (future).
"""
from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Optional

from django.conf import settings

logger = logging.getLogger(__name__)


class StorageBackend(ABC):
    """Abstract storage backend for audio files."""
    
    @abstractmethod
    def upload_file(self, file_data: bytes, file_path: str) -> str:
        """
        Upload file and return full path/URL.
        
        Args:
            file_data: File content as bytes
            file_path: Relative path for the file (e.g., "recordings/123/audio.webm")
        
        Returns:
            Full path or URL to the uploaded file
        """
        pass
    
    @abstractmethod
    def download_file(self, file_path: str) -> bytes:
        """
        Download file data.
        
        Args:
            file_path: Path to the file
        
        Returns:
            File content as bytes
        """
        pass
    
    @abstractmethod
    def delete_file(self, file_path: str) -> bool:
        """
        Delete file.
        
        Args:
            file_path: Path to the file
        
        Returns:
            True if successful, False otherwise
        """
        pass
    
    @abstractmethod
    def file_exists(self, file_path: str) -> bool:
        """
        Check if file exists.
        
        Args:
            file_path: Path to the file
        
        Returns:
            True if file exists, False otherwise
        """
        pass


class LocalStorageBackend(StorageBackend):
    """Local filesystem storage backend."""
    
    def __init__(self, base_path: Optional[str] = None):
        """
        Initialize local storage backend.
        
        Args:
            base_path: Base directory path (defaults to settings or 'media/recordings/')
        """
        if base_path is None:
            config = getattr(settings, 'MEETING_MINUTES_CONFIG', {})
            base_path = config.get('local_storage_path', 'media/recordings/')
        
        self.base_path = Path(base_path)
        self.base_path.mkdir(parents=True, exist_ok=True)
        logger.info(f"Initialized LocalStorageBackend with base_path: {self.base_path}")
    
    def upload_file(self, file_data: bytes, file_path: str) -> str:
        """Upload file to local filesystem."""
        # Normalize path to prevent directory traversal
        safe_path = Path(file_path).parts[-1] if '/' in file_path or '\\' in file_path else file_path
        
        # Create tenant/year/month directory structure
        full_path = self.base_path / safe_path
        full_path.parent.mkdir(parents=True, exist_ok=True)
        
        # Write file
        full_path.write_bytes(file_data)
        logger.info(f"Uploaded file to: {full_path}")
        
        # Return relative path for storage in database
        return str(safe_path)
    
    def download_file(self, file_path: str) -> bytes:
        """Download file from local filesystem."""
        # Construct full path
        full_path = self.base_path / file_path
        
        if not full_path.exists():
            raise FileNotFoundError(f"File not found: {full_path}")
        
        return full_path.read_bytes()
    
    def delete_file(self, file_path: str) -> bool:
        """Delete file from local filesystem."""
        try:
            full_path = self.base_path / file_path
            if full_path.exists():
                full_path.unlink()
                logger.info(f"Deleted file: {full_path}")
                return True
            else:
                logger.warning(f"File does not exist: {full_path}")
                return False
        except Exception as e:
            logger.error(f"Error deleting file {file_path}: {e}", exc_info=True)
            return False
    
    def file_exists(self, file_path: str) -> bool:
        """Check if file exists in local filesystem."""
        full_path = self.base_path / file_path
        return full_path.exists()


class S3StorageBackend(StorageBackend):
    """
    AWS S3 storage backend (placeholder for future implementation).
    
    TODO: Implement S3 storage when needed.
    """
    
    def __init__(self, bucket_name: str, region: str = "us-east-1"):
        """
        Initialize S3 storage backend.
        
        Args:
            bucket_name: S3 bucket name
            region: AWS region
        """
        self.bucket_name = bucket_name
        self.region = region
        # TODO: Initialize boto3 client
        logger.warning("S3StorageBackend is not yet implemented")
    
    def upload_file(self, file_data: bytes, file_path: str) -> str:
        """Upload file to S3."""
        # TODO: Implement S3 upload
        raise NotImplementedError("S3 storage not yet implemented")
    
    def download_file(self, file_path: str) -> bytes:
        """Download file from S3."""
        # TODO: Implement S3 download
        raise NotImplementedError("S3 storage not yet implemented")
    
    def delete_file(self, file_path: str) -> bool:
        """Delete file from S3."""
        # TODO: Implement S3 deletion
        raise NotImplementedError("S3 storage not yet implemented")
    
    def file_exists(self, file_path: str) -> bool:
        """Check if file exists in S3."""
        # TODO: Implement S3 existence check
        raise NotImplementedError("S3 storage not yet implemented")


class StorageService:
    """Storage service factory."""
    
    @staticmethod
    def get_backend(backend_type: Optional[str] = None) -> StorageBackend:
        """
        Get storage backend instance.
        
        Args:
            backend_type: Backend type ('local' or 's3'). If None, uses settings.
        
        Returns:
            StorageBackend instance
        """
        if backend_type is None:
            config = getattr(settings, 'MEETING_MINUTES_CONFIG', {})
            backend_type = config.get('storage_backend', 'local')
        
        if backend_type == "local":
            return LocalStorageBackend()
        elif backend_type == "s3":
            config = getattr(settings, 'MEETING_MINUTES_CONFIG', {})
            bucket_name = config.get('s3_bucket', '')
            region = config.get('s3_region', 'us-east-1')
            return S3StorageBackend(bucket_name=bucket_name, region=region)
        else:
            raise ValueError(f"Unknown storage backend: {backend_type}")

