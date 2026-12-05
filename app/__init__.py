import os
from datetime import date, timedelta

from dotenv import load_dotenv
from flask import Flask, jsonify, render_template, request, session

from app.routes.auth import auth_bp
from app.routes.tasks import tasks_bp
from app.routes.availability import availability_bp
from app.db import close_db
from app.db import get_db, transaction
from app.services.factory import build_schedule_service, local_today


def create_app(test_config=None):
    load_dotenv()
    app = Flask(__name__)
    app.config.from_mapping(
        SECRET_KEY=os.environ.get("SECRET_KEY"),
        SUPABASE_URL=os.environ.get("SUPABASE_URL"),
        SUPABASE_KEY=os.environ.get("SUPABASE_KEY"),
        DATABASE_URL=os.environ.get("DATABASE_URL"),
        APP_TIMEZONE=os.environ.get("APP_TIMEZONE", "America/New_York"),
    )
    if test_config:
        app.config.update(test_config)

    if "SUPABASE_CLIENT" not in app.config:
        if not app.config["SUPABASE_URL"] or not app.config["SUPABASE_KEY"]:
            raise RuntimeError("SUPABASE_URL and SUPABASE_KEY must be configured")
        from supabase import create_client

        app.config["SUPABASE_CLIENT"] = create_client(
            app.config["SUPABASE_URL"], app.config["SUPABASE_KEY"]
        )

    app.register_blueprint(auth_bp)
    app.register_blueprint(tasks_bp)
    app.register_blueprint(availability_bp)
    app.teardown_appcontext(close_db)

    @app.route("/")
    def index():
        user_id = session.get("user_id")
        if not user_id:
            return render_template("index.html", user_id=None)

        # AI-generated code (Claude Opus 5.5). Prompt and response: Prompts/prompt1.txt
        # The shared factory adds the risk detector, so alerts now appear, and
        # "today" uses APP_TIMEZONE like the rest of the app.
        connection = get_db()
        schedule_service = build_schedule_service(connection)
        availability_service = schedule_service.availability_service
        today = local_today()
        view = request.args.get("view", "daily")
        if view not in {"daily", "weekly"}:
            view = "daily"
        try:
            selected_date = date.fromisoformat(
                request.args.get("date", today.isoformat())
            )
        except ValueError:
            selected_date = today
        week_start = selected_date - timedelta(days=selected_date.weekday())
        navigation_step = timedelta(days=7 if view == "weekly" else 1)
        # AI-generated code (ChatGPT).
        # Rebuild from today, even when browsing a different date.
        with transaction(connection, user_id):
            schedule_service.regenerate(user_id, today=today)
            return render_template(
                "schedule.html",
                today=today,
                selected_date=selected_date,
                week_start=week_start,
                week_end=week_start + timedelta(days=6),
                previous_date=selected_date - navigation_step,
                next_date=selected_date + navigation_step,
                view=view,
                plan=schedule_service.get_daily_plan(user_id, selected_date),
                weekly_plan=schedule_service.get_weekly_plan(user_id, week_start),
                alerts=schedule_service.get_alerts(user_id, today),
                availability_needed=not availability_service.has_availability(user_id),
                # AI-generated code (Claude Opus 5.5). Prompt and response: Prompts/prompt2.txt
                time_today=schedule_service.get_time_today(user_id, today),
            )

    # AI-generated code (ChatGPT).
    @app.route("/help")
    def help_page():
        return render_template("help.html")

    @app.route("/health")
    def health_check():
        return jsonify({"status": "healthy"}), 200
    return app
