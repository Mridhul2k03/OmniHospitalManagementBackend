"""
Dual-Mode Authentication (HttpOnly Cookies + Bearer Token) with CSRF & token revocation enforcement.
Supports secure HttpOnly cookies (access_token, refresh_token) for browser frontends,
with seamless fallback to Authorization: Bearer <token>.
"""
from rest_framework.authentication import CSRFCheck
from rest_framework.exceptions import AuthenticationFailed, PermissionDenied
from rest_framework_simplejwt.authentication import JWTAuthentication


def enforce_csrf_for_cookie_request(request) -> None:
    """Enforce Django CSRF validation for cookie-authenticated unsafe HTTP requests."""
    raw_request = getattr(request, '_request', request)
    check = CSRFCheck(lambda req: None)
    check.process_request(raw_request)
    reason = check.process_view(raw_request, None, (), {})
    if reason:
        raise PermissionDenied(f'CSRF Failed: {reason}')


class CookieOrBearerJWTAuthentication(JWTAuthentication):
    """
    Checks HTTP Authorization header first; if absent, inspects HttpOnly cookie 'access_token'.
    - Cookie-authenticated unsafe methods (POST/PUT/PATCH/DELETE) enforce CSRF validation.
    - Verifies user is active and token's `token_version` matches the user's current version.
    """

    def authenticate(self, request):
        header = self.get_header(request)
        via_cookie = False
        if header is not None:
            raw_token = self.get_raw_token(header)
        else:
            raw_token = request.COOKIES.get("access_token")
            via_cookie = raw_token is not None

        if raw_token is None:
            return None

        validated_token = self.get_validated_token(raw_token)
        user = self.get_user(validated_token)

        if not getattr(user, 'is_active', True):
            raise AuthenticationFailed("User account is inactive.", code="user_inactive")

        tok_version = validated_token.get('token_version')
        if tok_version is not None and int(tok_version) != int(getattr(user, 'token_version', 1)):
            raise AuthenticationFailed("Token has been revoked.", code="token_revoked")

        method = getattr(request, 'method', 'GET')
        if via_cookie and method not in ('GET', 'HEAD', 'OPTIONS', 'TRACE'):
            enforce_csrf_for_cookie_request(request)

        return user, validated_token
