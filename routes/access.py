from functools import wraps

from flask import abort, redirect, url_for
from flask_login import current_user


def roles_required(*roles):
    def decorate(view):
        @wraps(view)
        def guarded(*args, **kwargs):
            if not current_user.is_authenticated:
                login_routes = {
                    "officer": "auth.officer_login",
                    "administrator": "auth.admin_login",
                    "resident": "auth.community_login",
                }
                login_endpoint = next(
                    (login_routes[role] for role in roles if role in login_routes),
                    "auth.community_login",
                )
                return redirect(url_for(login_endpoint))
            if not current_user.is_active or current_user.role not in roles:
                abort(403)
            if current_user.must_change_password:
                return redirect(url_for("auth.change_password"))
            return view(*args, **kwargs)

        return guarded

    return decorate
