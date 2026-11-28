"""Custom Django admin site with email/username login form."""

from django import forms
from django.contrib import admin
from django.contrib.admin.forms import AdminAuthenticationForm


class EmailOrUsernameAdminAuthenticationForm(AdminAuthenticationForm):
    """Admin login form that accepts email or username."""
    
    username = forms.CharField(
        label="Username or email",
        widget=forms.TextInput(attrs={"autofocus": True}),
    )


class EmailOrUsernameAdminSite(admin.AdminSite):
    """Custom admin site using EmailOrUsernameAdminAuthenticationForm."""
    
    login_form = EmailOrUsernameAdminAuthenticationForm
    login_template = "admin/login.html"
