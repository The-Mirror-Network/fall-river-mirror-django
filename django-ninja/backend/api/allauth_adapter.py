"""Allauth adapter for Fall River Mirror email login."""

from allauth.account.adapter import DefaultAccountAdapter
from django.contrib.auth import get_user_model

User = get_user_model()


class AccountAdapter(DefaultAccountAdapter):
    """
    Custom adapter for allauth.
    
    - Never link accounts into staff/superuser accounts (security).
    - For verified emails, link to existing User if one email match exists.
    """

    def pre_authenticate(self, request, **credentials):
        """
        Called before allauth authenticates a user by email/code.
        
        If the email is verified (code was correct) and matches exactly one
        existing User, link that User to allauth. Never link into staff accounts.
        """
        email = credentials.get("email", "").strip().lower()
        if not email:
            return None
        
        # Find users with this email (case-insensitive)
        users = list(User.objects.filter(email__iexact=email))
        
        if len(users) != 1:
            # Zero or multiple users: let allauth create a new account
            return None
        
        user = users[0]
        
        # Never link into staff/superuser accounts
        if user.is_staff or user.is_superuser:
            return None
        
        # Allauth will associate this user with the EmailAddress
        return user

    def save_user(self, request, user, form, commit=True):
        """
        Called when allauth creates a new User.
        
        Set unusable password (readers have no passwords).
        """
        user = super().save_user(request, user, form, commit=False)
        user.set_unusable_password()
        if commit:
            user.save()
        return user
