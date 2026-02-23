# Admin Authentication Quick Start

## 1. Generate Secure Tokens

```bash
# Generate admin token
python3 -c "import secrets; print(f'ROUTER_ADMIN_TOKEN={secrets.token_urlsafe(32)}')"

# Generate cookie secret
python3 -c "import secrets; print(f'ROUTER_COOKIE_SECRET={secrets.token_urlsafe(32)}')"
```

## 2. Configure Environment

Add to `.env`:

```bash
ROUTER_ADMIN_TOKEN=<generated-token>
ROUTER_COOKIE_SECRET=<generated-secret>
```

## 3. Basic Usage

### Login Route

```python
from fastapi import APIRouter, Response, HTTPException, Header
from app.admin import verify_admin_token, create_session_cookie, get_cookie_settings

router = APIRouter()

@router.post("/admin/login")
async def login(authorization: str = Header(None)):
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401)

    token = authorization.replace("Bearer ", "")

    if await verify_admin_token(token):
        cookie_value = await create_session_cookie()
        response = Response(content='{"status": "logged_in"}')
        response.set_cookie(value=cookie_value, **get_cookie_settings())
        return response

    raise HTTPException(status_code=401, detail="Invalid token")
```

### Protected Route

```python
from fastapi import Request, HTTPException, Depends
from app.admin import verify_session_cookie, SESSION_COOKIE_NAME

async def require_auth(request: Request):
    cookie = request.cookies.get(SESSION_COOKIE_NAME)
    if not await verify_session_cookie(cookie):
        raise HTTPException(status_code=401, detail="Not authenticated")

@router.get("/admin/dashboard")
async def dashboard(auth: bool = Depends(require_auth)):
    return {"message": "Welcome to admin dashboard"}
```

## 4. Test with curl

```bash
# Login
curl -X POST http://localhost:8080/admin/login \
  -H "Authorization: Bearer YOUR_ADMIN_TOKEN" \
  -c cookies.txt

# Access protected route
curl http://localhost:8080/admin/dashboard \
  -b cookies.txt
```

## 5. Security Checklist

- [ ] Generated strong random tokens (32+ bytes)
- [ ] Set both environment variables
- [ ] Using HTTPS in production
- [ ] HTTPOnly and Secure flags enabled (automatic)
- [ ] Never commit tokens to git
- [ ] Different tokens for dev/staging/prod

## Done!

See `README.md` for full documentation.
