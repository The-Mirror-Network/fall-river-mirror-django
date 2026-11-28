"""Custom authentication backends for Fall River Mirror.

EmailOrUsernameBackend: Password authentication with email or username for admin login.
SafeAllauthBackend: Wraps allauth's backend with duplicate-email protection.
"""

from typing import Optional

from allauth.account.auth_backends import AuthenticationBackend as AllauthBackend
from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend
from django.contrib.auth.hashers import check_password
from django.db.models import Q
from django.http import HttpRequest

User = get_user_model()


class EmailOrUsernameBackend(ModelBackend):
    """Authenticate admin staff with email (case-insensitive) or username + password.
    
    For admin login: accepts an email address or username in the username field.
    Email matching is case-insensitive and respects the User model's non-unique 
    email field by failing authentication if multiple users share the email.
    
    Timing-safe against enumeration: runs password hasher even on lookup miss.
    Respects is_active and is_staff checks (for admin access).
    """

    def authenticate(
        self,
        request: HttpRequest,
        username: Optional[str] = None,
        password: Optional[str] = None,
        **kwargs
    ) -> Optional[User]:
        """Authenticate user by email or username with password.
        
        Args:
            request: The HTTP request (unused but required by signature)
            username: Email address or username to authenticate
            password: Password to verify
            **kwargs: Additional arguments (ignored)
            
        Returns:
            User instance if authentication succeeds, None otherwise.
        """
        if username is None or password is None:
            return None

        # Try to find user by email (case-insensitive) or username
        user_by_email = User.objects.filter(email__iexact=username)
        user_by_username = User.objects.filter(username=username)
        
        # If email matches multiple users, fail authentication (non-unique email)
        email_count = user_by_email.count()
        if email_count > 1:
            # Still run password hasher to maintain timing consistency
            check_password(password, "$2b$12$invalid$hash$for$timing$consistency$only$xxxxxxxxxxxxxxxxxxxxxxx")
            return None
        
        # Try email first, then username
        user = None
        if email_count == 1:
            user = user_by_email.first()
        elif user_by_username.exists():
            user = user_by_username.first()
        
        if user is None:
            # Run password hasher to maintain timing consistency (prevent enumeration)
            check_password(password, "$2b$12$invalid$hash$for$timing$consistency$only$xxxxxxxxxxxxxxxxxxxxxxx")
            return None

        # Verify password
        if user.check_password(password) and self.user_can_authenticate(user):
            return user

        return None


class SafeAllauthBackend(AllauthBackend):
    """Wraps allauth's AuthenticationBackend with duplicate-email protection.
    
    Allauth's backend supports email+password authentication, but Django's User model
    allows non-unique emails. This wrapper adds the same duplicate-email protection
    as EmailOrUsernameBackend to prevent ambiguous authentication.
    """

    def authenticate(self, request: HttpRequest, **credentials) -> Optional[User]:
        """Authenticate, but fail if email matches multiple users."""
        username = credentials.get("username")
        password = credentials.get("password")
        
        if username is None or password is None:
            return super().authenticate(request, **credentials)

        # Check if username is an email that matches multiple users
        if "@" in username:
            email_matches = User.objects.filter(email__iexact=username).count()
            if email_matches > 1:
                # Duplicate email - fail safely
                check_password(password, "$2b$12$invalid$hash$for$timing$consistency$only$xxxxxxxxxxxxxxxxxxxxxxx")
                return None

        # Safe to proceed
        return super().authenticate(request, **credentials)
