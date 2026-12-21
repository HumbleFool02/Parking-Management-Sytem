from datetime import datetime
from functools import wraps

from flask import Blueprint, abort, flash, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required, login_user, logout_user

from .extensions import bcrypt, db, login_manager
from .models import ROLE_DRIVER, SessionLog, User

bp = Blueprint("auth", __name__)


@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))


def manager_required(view):
    @wraps(view)
    @login_required
    def wrapped(*args, **kwargs):
        if not current_user.is_manager:
            abort(403)
        return view(*args, **kwargs)

    return wrapped


def home_for(user) -> str:
    return url_for("admin.dashboard") if user.is_manager else url_for("driver.dashboard")


@bp.route("/")
def index():
    if current_user.is_authenticated:
        return redirect(home_for(current_user))
    return redirect(url_for("auth.login"))


@bp.route("/login", methods=["GET", "POST"])
def login():
    error_message = None
    if request.method == "POST":
        username = (request.form.get("username") or "").strip()
        password = request.form.get("password") or ""
        user = User.query.filter_by(username=username).first()

        if user and bcrypt.check_password_hash(user.password, password):
            login_user(user)
            record = SessionLog(user_id=user.user_id)
            db.session.add(record)
            db.session.commit()
            session["session_id"] = record.id
            session["user_id"] = user.user_id
            return redirect(home_for(user))

        error_message = "Login failed. Check your username and password."

    return render_template("auth/login.html", error_message=error_message,
                           username=request.form.get("username", ""))


@bp.route("/logout")
@login_required
def logout():
    record = db.session.get(SessionLog, session.get("session_id") or "")
    if record:
        record.logout = datetime.now()
        db.session.commit()
    logout_user()
    session.clear()
    flash("You have been logged out.", "success")
    return redirect(url_for("auth.login"))


@bp.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = (request.form.get("name") or "").strip()
        username = (request.form.get("username") or "").strip()
        password = request.form.get("password") or ""

        errors = {}
        if not name:
            errors["name"] = "Enter your name."
        if not username:
            errors["username"] = "Choose a username."
        elif User.query.filter_by(username=username).first():
            errors["username"] = "That username is taken."
        if len(password) < 6:
            errors["password"] = "Use at least 6 characters."
        if not errors:
            db.session.add(
                User(
                    name=name,
                    username=username,
                    privilege=ROLE_DRIVER,
                    password=bcrypt.generate_password_hash(password).decode(),
                )
            )
            db.session.commit()
            flash("Registration successful! Please log in.", "success")
            return redirect(url_for("auth.login"))

        return render_template("auth/register.html", errors=errors, form=request.form), 422

    return render_template("auth/register.html", errors={}, form={})
