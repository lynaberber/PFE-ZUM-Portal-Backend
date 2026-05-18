from django.conf import settings
from storages.backends.s3boto3 import S3Boto3Storage


class MediaStorage(S3Boto3Storage):
    """Custom storage for media files"""
    
    def __init__(self, *args, **kwargs):
        # Dynamically get settings at runtime, not import time
        self.bucket_name = getattr(settings, 'AWS_STORAGE_BUCKET_NAME', 'zumportal-mediastore-bucket')
        self.region_name = getattr(settings, 'AWS_S3_REGION_NAME', 'eu-central-1')
        self.custom_domain = None  # Don't use custom domain for signed URLs
        self.object_parameters = getattr(settings, 'AWS_S3_OBJECT_PARAMETERS', {})
        self.querystring_auth = getattr(settings, 'AWS_QUERYSTRING_AUTH', True)
        self.querystring_expire = getattr(settings, 'AWS_QUERYSTRING_EXPIRE', 3600)
        self.default_acl = None  # Disable ACLs as bucket doesn't support them
        self.file_overwrite = getattr(settings, 'AWS_S3_FILE_OVERWRITE', False)
        super().__init__(*args, **kwargs)
    
    location = 'media'


class StaticStorage(S3Boto3Storage):
    """Custom storage for static files"""
    
    def __init__(self, *args, **kwargs):
        # Dynamically get settings at runtime, not import time
        self.bucket_name = getattr(settings, 'AWS_STORAGE_BUCKET_NAME', 'zumportal-mediastore-bucket')
        self.region_name = getattr(settings, 'AWS_S3_REGION_NAME', 'eu-central-1')
        self.custom_domain = None  # Don't use custom domain for signed URLs
        self.object_parameters = getattr(settings, 'AWS_S3_OBJECT_PARAMETERS', {})
        self.querystring_auth = getattr(settings, 'AWS_QUERYSTRING_AUTH', True)
        self.querystring_expire = getattr(settings, 'AWS_QUERYSTRING_EXPIRE', 3600)
        self.default_acl = None  # Disable ACLs as bucket doesn't support them
        super().__init__(*args, **kwargs)
    
    location = 'static' 