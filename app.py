import os
from datetime import date
from functools import wraps

from flask import (
    Flask, render_template, request,
    redirect, url_for, flash, session
)
from werkzeug.security import (
    generate_password_hash, check_password_hash
)

from helpers import get_db, close_db, init_db

from account_features import account_bp




app = Flask(__name__, instance_relative_config=True)

app.register_blueprint(account_bp)

app.config["DATABASE"] = os.path.join(
    app.instance_path, "skilltrack.db"
)
secret_key = os.environ.get("SECRET_KEY")

if not secret_key:
    if os.environ.get("APP_ENV") == "production":
        raise RuntimeError("SECRET_KEY must be set in production.")

    secret_key = os.urandom(32)

app.secret_key = secret_key

app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

app.teardown_appcontext(close_db)

with app.app_context():
    init_db()


# Require login for private pages
def login_required(route):
    @wraps(route)
    def wrapped(*args, **kwargs):
        if not session.get("user_id"):
            flash("Please log in to continue.")
            return redirect(url_for("login"))

        return route(*args, **kwargs)

    return wrapped


# Authentication


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        confirmation = request.form.get("confirmation", "")

        if not username or not password or not confirmation:
            flash("All fields are required.")
            return redirect(url_for("register"))

        if password != confirmation:
            flash("Passwords do not match.")
            return redirect(url_for("register"))

        if len(username) > 80:
            flash("Username must be 80 characters or fewer.")
            return redirect(url_for("register"))

        if len(password) < 8:
            flash("Password must be at least 8 characters.")
            return redirect(url_for("register"))

        db = get_db()

        existing = db.execute(
            "SELECT id FROM users WHERE username = ?",
            (username,)
        ).fetchone()

        if existing:
            flash("That username is already taken.")
            return redirect(url_for("register"))

        db.execute(
            """
            INSERT INTO users (username, password_hash)
            VALUES (?, ?)
            """,
            (username, generate_password_hash(password))
        )
        db.commit()

        flash("Account created successfully. Please log in.")
        return redirect(url_for("login"))

    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")

        db = get_db()
        user = db.execute(
            "SELECT * FROM users WHERE username = ?",
            (username,)
        ).fetchone()

        if user is None or not check_password_hash(
            user["password_hash"], password
        ):
            flash("Invalid username or password.")
            return redirect(url_for("login"))

        session.clear()
        session["user_id"] = user["id"]
        session["username"] = user["username"]

        flash("Welcome to SkillTrack!")
        return redirect(url_for("index"))

    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    flash("You have been logged out.")
    return redirect(url_for("login"))


# User profile
@app.route("/profile")
@login_required
def profile():
    return render_template(
        "profile.html",
        username=session.get("username", "User")
    )


# Subscription information


@app.route("/subscription")
@login_required
def subscription():
    return render_template("subscription.html")


# Account settings


@app.route("/settings")
@login_required
def settings():
    return render_template(
        "settings.html",
        username=session.get("username", "User")
    )


# Dashboard


@app.route("/")
@login_required
def index():
    db = get_db()
    user_id = session["user_id"]

    skills = db.execute(
        """
        SELECT *
        FROM skills
        WHERE user_id = ?
        ORDER BY id DESC
        """,
        (user_id,)
    ).fetchall()

    goals = db.execute(
        """
        SELECT g.*, s.name AS skill_name
        FROM goals AS g
        JOIN skills AS s ON s.id = g.skill_id
        WHERE s.user_id = ?
        ORDER BY g.id DESC
        """,
        (user_id,)
    ).fetchall()

    sessions = db.execute(
        """
        SELECT p.*, s.name AS skill_name
        FROM practice_sessions AS p
        JOIN skills AS s ON s.id = p.skill_id
        WHERE s.user_id = ?
        ORDER BY p.date DESC, p.id DESC
        """,
        (user_id,)
    ).fetchall()

    completed_goals = sum(
        1 for goal in goals
        if goal["status"] == "Completed"
    )

    total_minutes = sum(
        practice["duration_minutes"]
        for practice in sessions
    )

    return render_template(
        "index.html",
        skills=skills,
        goals=goals,
        sessions=sessions,
        completed_goals=completed_goals,
        total_minutes=total_minutes
    )


# Skills


@app.route("/skills")
@login_required
def skills():
    db = get_db()

    user_skills = db.execute(
        """
        SELECT *
        FROM skills
        WHERE user_id = ?
        ORDER BY id DESC
        """,
        (session["user_id"],)
    ).fetchall()

    return render_template("skills.html", skills=user_skills)


@app.route("/skills/add", methods=["GET", "POST"])
@login_required
def add_skill():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        category = request.form.get("category", "").strip()
        level = request.form.get("level", "Beginner")

        valid_levels = {"Beginner", "Intermediate", "Advanced"}

        if not name:
            flash("Skill name is required.")
            return redirect(url_for("add_skill"))

        if len(name) > 100 or len(category) > 100:
            flash("Skill name and category must be 100 characters or fewer.")
            return redirect(url_for("add_skill"))

        if level not in valid_levels:
            flash("Please choose a valid skill level.")
            return redirect(url_for("add_skill"))

        db = get_db()
        db.execute(
            """
            INSERT INTO skills (user_id, name, category, level)
            VALUES (?, ?, ?, ?)
            """,
            (session["user_id"], name, category or None, level)
        )
        db.commit()

        flash("Skill added successfully.")
        return redirect(url_for("skills"))

    return render_template("add_skill.html")


@app.route("/skills/<int:skill_id>")
@login_required
def skill_detail(skill_id):
    db = get_db()
    user_id = session["user_id"]

    skill = db.execute(
        """
        SELECT *
        FROM skills
        WHERE id = ? AND user_id = ?
        """,
        (skill_id, user_id)
    ).fetchone()

    if skill is None:
        flash("Skill not found.")
        return redirect(url_for("skills"))

    goals = db.execute(
        """
        SELECT *
        FROM goals
        WHERE skill_id = ?
        ORDER BY id DESC
        """,
        (skill_id,)
    ).fetchall()

    practice_sessions = db.execute(
        """
        SELECT *
        FROM practice_sessions
        WHERE skill_id = ?
        ORDER BY date DESC, id DESC
        """,
        (skill_id,)
    ).fetchall()

    return render_template(
        "skill_detail.html",
        skill=skill,
        goals=goals,
        sessions=practice_sessions
    )


# Learning Goals


@app.route("/goals")
@login_required
def goals():
    db = get_db()
    user_id = session["user_id"]

    user_skills = db.execute(
        """
        SELECT id, name
        FROM skills
        WHERE user_id = ?
        ORDER BY name
        """,
        (user_id,)
    ).fetchall()

    user_goals = db.execute(
        """
        SELECT g.*, s.name AS skill_name
        FROM goals AS g
        JOIN skills AS s ON s.id = g.skill_id
        WHERE s.user_id = ?
        ORDER BY g.id DESC
        """,
        (user_id,)
    ).fetchall()

    return render_template(
        "goals.html",
        skills=user_skills,
        goals=user_goals
    )


@app.route("/goals/add", methods=["POST"])
@login_required
def add_goal():
    title = request.form.get("title", "").strip()
    deadline = request.form.get("deadline", "").strip()
    skill_id = request.form.get("skill_id", type=int)

    if not title or len(title) > 200 or not skill_id:
        flash("Please provide a valid skill and goal title.")
        return redirect(url_for("goals"))

    if deadline:
        try:
            date.fromisoformat(deadline)
        except ValueError:
            flash("Please enter a valid deadline.")
            return redirect(url_for("goals"))

    db = get_db()

    skill = db.execute(
        """
        SELECT id
        FROM skills
        WHERE id = ? AND user_id = ?
        """,
        (skill_id, session["user_id"])
    ).fetchone()

    if skill is None:
        flash("Please select one of your own skills.")
        return redirect(url_for("goals"))

    db.execute(
        """
        INSERT INTO goals (skill_id, title, deadline, status)
        VALUES (?, ?, ?, 'Pending')
        """,
        (skill_id, title, deadline or None)
    )
    db.commit()

    flash("Learning goal added successfully.")
    return redirect(url_for("goals"))


# Practice Sessions


@app.route("/sessions/add", methods=["GET", "POST"])
@login_required
def add_session():
    db = get_db()
    user_id = session["user_id"]

    if request.method == "POST":
        skill_id = request.form.get("skill_id", type=int)
        practice_date = request.form.get("date", "").strip()
        duration_text = request.form.get(
            "duration_minutes", ""
        ).strip()
        notes = request.form.get("notes", "").strip()

        try:
            duration = int(duration_text)
        except (ValueError, TypeError):
            duration = 0

        try:
            date.fromisoformat(practice_date)
            valid_date = True
        except ValueError:
            valid_date = False

        if not skill_id:
            flash("Please select a skill.")
            return redirect(url_for("add_session"))

        if not valid_date:
            flash("Please enter a valid practice date.")
            return redirect(url_for("add_session"))

        if not 1 <= duration <= 1440:
            flash("Duration must be between 1 and 1440 minutes.")
            return redirect(url_for("add_session"))

        skill = db.execute(
            """
            SELECT id
            FROM skills
            WHERE id = ? AND user_id = ?
            """,
            (skill_id, user_id)
        ).fetchone()

        if skill is None:
            flash("Please select one of your own skills.")
            return redirect(url_for("add_session"))

        db.execute(
            """
            INSERT INTO practice_sessions
                (skill_id, date, duration_minutes, notes)
            VALUES (?, ?, ?, ?)
            """,
            (skill_id, practice_date, duration, notes or None)
        )
        db.commit()

        flash("Practice session saved successfully.")
        return redirect(
            url_for("skill_detail", skill_id=skill_id)
        )

    user_skills = db.execute(
        """
        SELECT id, name
        FROM skills
        WHERE user_id = ?
        ORDER BY name
        """,
        (user_id,)
    ).fetchall()

    selected_skill_id = request.args.get("skill_id", type=int)

    if selected_skill_id is not None:
        selected_skill = db.execute(
            """
            SELECT id
            FROM skills
            WHERE id = ? AND user_id = ?
            """,
            (selected_skill_id, user_id)
        ).fetchone()

        if selected_skill is None:
            selected_skill_id = None

    return render_template(
        "add_session.html",
        skills=user_skills,
        today=date.today().isoformat(),
        selected_skill_id=selected_skill_id
    )


@app.route("/history")
@login_required
def history():
    db = get_db()
    user_id = session["user_id"]

    user_sessions = db.execute(
        """
        SELECT p.*, s.name AS skill_name
        FROM practice_sessions AS p
        JOIN skills AS s ON s.id = p.skill_id
        WHERE s.user_id = ?
        ORDER BY p.date DESC, p.id DESC
        """,
        (user_id,)
    ).fetchall()

    total_minutes = sum(
        item["duration_minutes"] for item in user_sessions
    )

    return render_template(
        "history.html",
        sessions=user_sessions,
        total_minutes=total_minutes
    )


if __name__ == "__main__":
    app.run(
        debug=os.environ.get("FLASK_DEBUG", "0") == "1",
        port=5001
    )
