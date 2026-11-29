import secrets
from flask import Blueprint, abort, flash, redirect, render_template, request, session, url_for
from app.db import get_db, transaction
from app.domain.availability import WEEKDAYS
from app.services.factory import build_schedule_service


availability_bp = Blueprint("availability", __name__, url_prefix="/availability")

# AI-generated code (Claude Opus 5.5). Prompt and response: Prompts/prompt1.txt
# Uses the shared factory so saving availability also applies the risk
# detector and today's logged work.
def _availability_service():
    connection = get_db()
    schedule_service = build_schedule_service(
        connection, lambda: transaction(connection, session["user_id"])
    )
    availability_service = schedule_service.availability_service
    availability_service.schedules = schedule_service
    return availability_service
@availability_bp.before_request    
def require_login_and_check_form():
    if "user_id" not in session:
        return redirect(url_for("auth.login"))
    if request.method == "POST":
        expected = session.get("csrf_token", "")
        provided = request.form.get("csrf_token", "")
        if not expected or not secrets.compare_digest(expected.encode(), provided.encode()):
            abort(400)
    elif "csrf_token" not in session:
        session["csrf_token"] = secrets.token_hex(32)

@availability_bp.route("", methods=["GET", "POST"])
def edit_availability():
    service = _availability_service()

    if request.method == "POST":
        try:
            service.save_week(session["user_id"], request.form)
        except ValueError as error:
            return render_template(
                "availability.html", weekdays=WEEKDAYS, data=request.form, errors=error.args[0],
                # AI-generated code (Claude Opus 5.5). Prompt and response: Prompts/prompt2.txt
                time_today=service.schedules.get_time_today(session["user_id"]),
            ), 400
        flash("Availability saved.")
        return redirect(url_for("availability.edit_availability"))
    
    week = service.get_week(session["user_id"])
    data = {}
    for weekday, minutes in enumerate(week):
        data[f"minutes_{weekday}"] = minutes
    return render_template(
        "availability.html", weekdays=WEEKDAYS, data=data, errors={},
        # AI-generated code (Claude Opus 5.5). Prompt and response: Prompts/prompt2.txt
        time_today=service.schedules.get_time_today(session["user_id"]),
    )
