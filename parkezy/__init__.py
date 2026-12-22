"""ParkEzy web app: camera-based parking management."""
from flask import Flask

from .config import INSTANCE_DIR, Config
from .extensions import bcrypt, db, login_manager
from .models import upgrade_schema


def create_app(config_object=Config) -> Flask:
    app = Flask(__name__, instance_path=str(INSTANCE_DIR))
    app.config.from_object(config_object)
    INSTANCE_DIR.mkdir(parents=True, exist_ok=True)

    db.init_app(app)
    bcrypt.init_app(app)
    login_manager.init_app(app)

    from . import admin, auth, cli, driver

    app.register_blueprint(auth.bp)
    app.register_blueprint(admin.bp)
    app.register_blueprint(driver.bp)
    cli.register(app)

    from .ui import format_duration
    app.add_template_filter(format_duration, "duration")

    @app.context_processor
    def inject_params():
        # Templates read the app title from `params`, as in the original app.
        return {"params": {"app_title": app.config["APP_TITLE"]},
                "show_demo_logins": app.config["SHOW_DEMO_LOGINS"]}

    with app.app_context():
        db.create_all()
        upgrade_schema()

    return app
