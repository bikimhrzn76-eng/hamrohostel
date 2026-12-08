from django.conf import settings
from rest_framework import serializers, status
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.serializers import TokenRefreshSerializer
from rest_framework_simplejwt.tokens import RefreshToken

from .models import User
from .serializers import LoginSerializer, RegisterSerializer, UserSerializer, normalize_phone

COOKIE = settings.REFRESH_COOKIE_NAME
COOKIE_PATH = settings.REFRESH_COOKIE_PATH


def set_refresh_cookie(response, token: str, remember: bool = False):
    response.set_cookie(
        COOKIE, token,
        max_age=int(settings.SIMPLE_JWT["REFRESH_TOKEN_LIFETIME"].total_seconds()) if remember else None,
        httponly=True, secure=not settings.DEBUG, samesite="Strict", path=COOKIE_PATH,
    )


def clear_refresh_cookie(response):
    response.delete_cookie(COOKIE, path=COOKIE_PATH, samesite="Strict")


def session_response(user, status_code=status.HTTP_200_OK, remember=False):
    refresh = RefreshToken.for_user(user)
    refresh["remember"] = remember
    response = Response({"access": str(refresh.access_token), "user": UserSerializer(user).data}, status=status_code)
    set_refresh_cookie(response, str(refresh), remember)
    return response


class PublicAuthView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "auth"


class RegisterView(PublicAuthView):
    def post(self, request):
        serializer = RegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return session_response(serializer.save(), status.HTTP_201_CREATED)


class LoginView(PublicAuthView):
    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        identifier = serializer.validated_data["identifier"].strip()
        password = serializer.validated_data["password"]

        lookup = None
        try:
            lookup = {"email__iexact": identifier} if "@" in identifier else {"phone": normalize_phone(identifier)}
        except serializers.ValidationError:
            pass

        user = User.objects.filter(**lookup).first() if lookup else None
        if not user or not user.is_active or not user.check_password(password):
            raise AuthenticationFailed("Phone, email or password is incorrect.")
        return session_response(user, remember=serializer.validated_data["remember"])


class RefreshView(PublicAuthView):
    def post(self, request):
        token = request.COOKIES.get(COOKIE)
        serializer = TokenRefreshSerializer(data={"refresh": token or ""})
        try:
            serializer.is_valid(raise_exception=True)
        except (TokenError, serializers.ValidationError):
            response = Response({"detail": "Your session has expired. Log in again."}, status=status.HTTP_401_UNAUTHORIZED)
            clear_refresh_cookie(response)
            return response
        data = serializer.validated_data
        response = Response({"access": data["access"]})
        set_refresh_cookie(response, data["refresh"], bool(RefreshToken(data["refresh"]).get("remember")))  # rotated, one-time-use refresh token
        return response


class LogoutView(PublicAuthView):
    def post(self, request):
        token = request.COOKIES.get(COOKIE)
        if token:
            try:
                RefreshToken(token).blacklist()
            except TokenError:
                pass
        response = Response(status=status.HTTP_204_NO_CONTENT)
        clear_refresh_cookie(response)
        return response


class MeView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(UserSerializer(request.user).data)
