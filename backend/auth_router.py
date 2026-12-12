import os
import re
import secrets
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, status, Request
from fastapi.responses import RedirectResponse
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.orm import Session
from pydantic import BaseModel
from jose import jwt, JWTError
import bcrypt
from datetime import datetime, timedelta, timezone
from authlib.integrations.starlette_client import OAuth
import httpx

from database import get_db
import models

router = APIRouter(
    prefix="/api/auth",
    tags=["auth"]
)

# Cryptographic Context Configurations (loaded from env or ephemeral process key, never hardcoded)
SECRET_KEY = os.environ.get("AXON_JWT_SECRET") or os.environ.setdefault("AXON_JWT_SECRET", secrets.token_urlsafe(48))
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_HOURS = 24
_bearer_scheme = HTTPBearer(auto_error=False)
_STRICT_EMAIL_RE = re.compile(r"^[a-z0-9](?:[a-z0-9._%+-]{0,62}[a-z0-9])?@[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)*\.[a-z]{2,24}$")


def require_authenticated_user_id(
    request: Request,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer_scheme),
    db: Session = Depends(get_db),
) -> int:
    """
    Strictly validate Bearer JWT signature, expiration, formatting, and active SQLite user record.
    Raises HTTP 401 on missing, malformed, whitespace-padded, expired, or unknown-user tokens.
    """
    raw_auth = request.headers.get("authorization", "")
    if not credentials or not credentials.credentials or not raw_auth.startswith("Bearer ") or raw_auth != f"Bearer {credentials.credentials.strip()}" or any(c.isspace() for c in credentials.credentials):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication credentials required.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        payload = jwt.decode(credentials.credentials, SECRET_KEY, algorithms=[ALGORITHM])
        uid = payload.get("user_id")
        if not uid or not isinstance(uid, int) or isinstance(uid, bool) or uid <= 0:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid authentication token payload.",
                headers={"WWW-Authenticate": "Bearer"},
            )
    except JWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user = db.query(models.User).filter(models.User.id == uid).first()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authenticated user record not found.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user.id

class UserAuthSchema(BaseModel):
    email: str
    password: str

def verify_password(plain_password: str, hashed_password: str) -> bool:
    try:
        return bcrypt.checkpw(plain_password.encode("utf-8"), hashed_password.encode("utf-8"))
    except Exception:
        return False

def get_password_hash(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")

def create_access_token(data: dict):
    to_encode = data.copy()
    expire = datetime.now(timezone.utc) + timedelta(hours=ACCESS_TOKEN_EXPIRE_HOURS)
    to_encode.update({"exp": expire})
    encoded_jwt = jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)
    return encoded_jwt

@router.post("/register")
def register_user(credentials: UserAuthSchema, db: Session = Depends(get_db)):
    """
    POST /api/auth/register
    Creates a new user record in SQLite after hashing credentials securely.
    """
    # 1. Reject control chars / oversized payloads and strictly validate RFC-like email formatting
    raw_email = credentials.email or ""
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in raw_email):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Please enter a valid email address."
        )
    email_clean = raw_email.strip().lower()
    if len(email_clean) > 254 or ".." in email_clean or not _STRICT_EMAIL_RE.match(email_clean):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Please enter a valid email address."
        )
    if not credentials.password or len(credentials.password) < 6:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Password must be at least 6 characters long."
        )
    
    # 2. Check if user already exists
    existing_user = db.query(models.User).filter(models.User.email == email_clean).first()
    if existing_user:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email address is already registered."
        )
        
    # 3. Create hashed password and user instance
    hashed_password = get_password_hash(credentials.password)
    new_user = models.User(
        email=email_clean,
        hashed_password=hashed_password
    )
    
    try:
        db.add(new_user)
        db.commit()
        db.refresh(new_user)
        access_token = create_access_token({
            "sub": new_user.email,
            "user_id": new_user.id,
            "is_onboarded": new_user.is_onboarded
        })
        return {
            "status": "success",
            "message": "User registered successfully.",
            "access_token": access_token,
            "token_type": "bearer",
            "email": new_user.email,
            "is_onboarded": new_user.is_onboarded
        }
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Registration failed: {str(e)}"
        )


@router.get("/verify")
def verify_session(
    user_id: int = Depends(require_authenticated_user_id),
    db: Session = Depends(get_db),
):
    """Verify Bearer JWT token and return minimal non-sensitive account info."""
    user = db.query(models.User).filter(models.User.id == user_id).first()
    return {
        "authenticated": True,
        "user_id": user.id,
        "email": user.email,
        "is_onboarded": user.is_onboarded,
    }

@router.post("/login")
def login_user(credentials: UserAuthSchema, db: Session = Depends(get_db)):
    """
    POST /api/auth/login
    Authenticates user, creates secure signed JWT session token, and returns user meta details.
    """
    email_clean = credentials.email.strip().lower()
    
    # 1. Retrieve user
    user = db.query(models.User).filter(models.User.email == email_clean).first()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password."
        )
        
    # 2. Verify password hash
    if not verify_password(credentials.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password."
        )
        
    # 3. Generate token payload
    token_payload = {
        "sub": user.email,
        "user_id": user.id,
        "is_onboarded": user.is_onboarded
    }
    
    access_token = create_access_token(token_payload)
    
    return {
        "access_token": access_token,
        "token_type": "bearer",
        "email": user.email,
        "created_at": user.created_at.isoformat(),
        "is_onboarded": user.is_onboarded
    }

# Google OAuth Client Configurations
oauth = OAuth()
oauth.register(
    name="google",
    client_id=os.environ.get("GOOGLE_CLIENT_ID", ""),
    client_secret=os.environ.get("GOOGLE_CLIENT_SECRET", ""),
    server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
    client_kwargs={
        "scope": "openid email profile"
    }
)

@router.get("/google/login")
async def google_login(request: Request):
    """
    GET /api/auth/google/login
    Generates Google OAuth login URL; refuses unconfigured mock OAuth flows.
    """
    client_id = os.environ.get("GOOGLE_CLIENT_ID") or ""
    client_secret = os.environ.get("GOOGLE_CLIENT_SECRET") or ""
    is_mock = not client_id or not client_secret or "mock" in client_id.lower() or "mock" in client_secret.lower()
    
    if is_mock:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Google OAuth is not configured on this server."
        )
        
    redirect_uri = request.url_for("google_callback")
    return await oauth.google.authorize_redirect(request, redirect_uri)

@router.get("/google/callback", name="google_callback")
async def google_callback(request: Request, code: Optional[str] = None, db: Session = Depends(get_db)):
    """
    GET /api/auth/google/callback
    Resolves the verified Google OAuth email, provisions user records in SQLite if missing,
    generates secure AXON signed JWT, and redirects user back to dashboard.
    """
    client_id = os.environ.get("GOOGLE_CLIENT_ID") or ""
    client_secret = os.environ.get("GOOGLE_CLIENT_SECRET") or ""
    is_mock = not client_id or not client_secret or "mock" in client_id.lower() or "mock" in client_secret.lower()
    
    if is_mock:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Google OAuth is disabled without valid server client credentials."
        )

    try:
        token = await oauth.google.authorize_access_token(request)
        user_info = token.get("userinfo")
        if not user_info:
            async with httpx.AsyncClient() as client:
                resp = await client.get(
                    "https://www.googleapis.com/oauth2/v3/userinfo",
                    headers={"Authorization": f"Bearer {token['access_token']}"}
                )
                user_info = resp.json()
        email = user_info.get("email")
        if not email:
            raise HTTPException(status_code=400, detail="Verified Google email not found.")
    except Exception as e:
        print(f"Error exchanging Google OAuth code: {e}")
        raise HTTPException(status_code=400, detail=f"Google authentication failed: {str(e)}")
            
    email_clean = email.strip().lower()
    
    # Retrieve or provision user record
    user = db.query(models.User).filter(models.User.email == email_clean).first()
    if not user:
        # Social logins provisioned with safe high-entropy random hashed passwords
        random_pass = secrets.token_hex(24)
        hashed_pass = get_password_hash(random_pass)
        user = models.User(
            email=email_clean,
            hashed_password=hashed_pass
        )
        try:
            db.add(user)
            db.commit()
            db.refresh(user)
            print(f"Successfully provisioned social login profile for: {email_clean}")
        except Exception as e:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Profile provisioning failed: {str(e)}"
            )
            
    # Generate signed AXON JWT
    token_payload = {
        "sub": user.email,
        "user_id": user.id,
        "is_onboarded": user.is_onboarded
    }
    access_token = create_access_token(token_payload)
    
    # Redirect back to Next.js dashboard frame at the root route
    frontend_url = f"http://localhost:3000?token={access_token}"
    return RedirectResponse(url=frontend_url)
