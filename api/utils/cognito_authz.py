"""Group-based authorization for services sitting behind an API Gateway
Cognito JWT authorizer. The gateway has already verified the token's
signature/issuer/expiry before the request reaches Lambda — these
dependencies only read the already-verified claims out of the raw event
and enforce group membership / resource ownership. Nothing here verifies
a signature; that's the gateway's job.

Requires a Cognito User Pool with two groups: "admin" and "customer".
A customer's Cognito username must equal their business `customer_id`
(the same assumption the interim LocalAuthBackend in auth-service already
makes) — that's how "this token belongs to this customer_id" is decided.

Coexists with utils/security.py (the interim custom-JWT module) rather
than replacing it — auth-service still issues/reads its own JWTs today.
"""

from dataclasses import dataclass
from typing import FrozenSet

from fastapi import Depends, HTTPException, Request


@dataclass(frozen=True)
class CurrentUser:
    customer_id: str
    groups: FrozenSet[str]
    email: str
    name: str

    @property
    def is_admin(self) -> bool:
        return "admin" in self.groups


def _authorizer_claims(request: Request) -> dict:
    # Mangum stashes the raw Lambda event at request.scope["aws.event"].
    # HTTP API (payload format 2.0) nests claims under authorizer.jwt.claims;
    # REST API's COGNITO_USER_POOLS authorizer puts them directly under
    # authorizer.claims. Support both so this doesn't depend on which one
    # the gateway ends up using.
    event = request.scope.get("aws.event") or {}
    authorizer = event.get("requestContext", {}).get("authorizer") or {}
    return authorizer.get("jwt", {}).get("claims") or authorizer.get("claims") or {}


def _parse_groups(claims: dict) -> FrozenSet[str]:
    raw = claims.get("cognito:groups")
    if not raw:
        return frozenset()
    if isinstance(raw, list):
        return frozenset(raw)
    # REST API's authorizer stringifies list claims, e.g. "[admin, customer]"
    # or a bare "admin" for a single group — strip brackets/whitespace and split.
    return frozenset(g.strip() for g in raw.strip("[]").split(",") if g.strip())


def get_current_user(request: Request) -> CurrentUser:
    claims = _authorizer_claims(request)
    if not claims:
        # Defense in depth: the API Gateway authorizer should already have
        # rejected an unauthenticated request before it ever reached this
        # Lambda. This only fires on misconfiguration — a route missing the
        # authorizer, a direct Lambda invocation, or local testing without
        # the gateway in front.
        raise HTTPException(status_code=401, detail="Missing or invalid authorization.")

    username = claims.get("cognito:username") or claims.get("username")
    if not username:
        raise HTTPException(status_code=401, detail="Token missing a username claim.")

    return CurrentUser(
        customer_id=username,
        groups=_parse_groups(claims),
        email=claims.get("email", ""),
        name=claims.get("name", ""),
    )


def require_admin(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
    if not user.is_admin:
        raise HTTPException(status_code=403, detail="Admin access required.")
    return user


def require_self_or_admin(customer_id: str, user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
    """Use as a route's dependency when `customer_id` is already a path
    parameter on that route — FastAPI fills it here the same way it fills
    the route function's own parameters."""
    if not user.is_admin and user.customer_id != customer_id:
        raise HTTPException(status_code=403, detail="You can only access your own resources.")
    return user


def assert_self_or_admin(user: CurrentUser, owner_customer_id: str) -> None:
    """Use inline once the owning customer_id is only known after a DB
    lookup (e.g. an order's customer_id) and so can't be expressed as a
    path-based Depends — call this as soon as the owner is known."""
    if not user.is_admin and user.customer_id != owner_customer_id:
        raise HTTPException(status_code=403, detail="You can only access your own resources.")
