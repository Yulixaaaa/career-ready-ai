from fastapi import FastAPI, Depends, HTTPException, Form
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
import os

from src.database.database import get_db
from src.modules import user_management
from src.modules import job_management
from src.modules import interview_logic
from src.modules.ai_model import ai_model
from src.modules import admin_management


# ===============================
# APP
# ===============================
app = FastAPI(
    title="CareerReady AI",
    description="Interview Success Prediction System",
    version="1.0.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"]
)

# ===============================
# STATIC FILES
# ===============================
STATIC_DIR = "src/static"

if os.path.exists(STATIC_DIR):
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/")
def home():
    index_file = os.path.join(STATIC_DIR, "index.html")

    if os.path.exists(index_file):
        return FileResponse(index_file)

    return {"message": "CareerReady AI API running 🚀"}


# ===============================
# DB DEPENDENCY
# ===============================
db_dependency = Depends(get_db)


# ===============================
# ADMIN LOGIN
# ===============================
@app.post("/admin/login")
def admin_login(email: str = Form(...), password: str = Form(...)):

    if email == "admin" and password == "admin123":
        return {
            "admin_id": 1,
            "name": "Admin",
            "role": "admin"
        }

    raise HTTPException(status_code=401, detail="Invalid admin credentials")


@app.get("/admin")
def admin_page():
    return FileResponse("src/static/admin.html")


@app.get("/admin/users")
def admin_users(db: Session = db_dependency):
    return admin_management.get_all_users(db)


@app.delete("/admin/users/{user_id}")
def delete_user(user_id: int, db: Session = db_dependency):
    return admin_management.delete_user(db, user_id)


# ===============================
# USER REGISTER
# ===============================
@app.post("/users/register")
def register_user(
    name: str = Form(...),
    email: str = Form(...),
    password: str = Form(...),
    db: Session = db_dependency
):
    if user_management.get_user_by_email(db, email):
        raise HTTPException(
            status_code=400,
            detail="Email already registered"
        )

    user = user_management.create_user(db, name, email, password)

    return {
        "user_id": user.user_id,
        "name": user.name,
        "email": user.email,
        "message": "registered successfully"
    }


# ===============================
# USER LOGIN (FIXED ✔)
# ===============================
@app.post("/users/login")
def login_user(
    email: str = Form(...),
    password: str = Form(...),
    db: Session = db_dependency
):
    user = user_management.get_user_by_email(db, email)

    if not user or not user_management.verify_password(
        password,
        user.password
    ):
        raise HTTPException(
            status_code=401,
            detail="Invalid credentials"
        )

    # ✅ FORCE ONLINE STATUS UPDATE
    user.is_online = True
    db.commit()
    db.refresh(user)   # 🔥 IMPORTANT FIX

    return {
        "user_id": user.user_id,
        "name": user.name,
        "email": user.email,
        "message": "login successful"
    }


# ===============================
# CREATE JOB
# ===============================
@app.post("/jobs")
def create_job(
    user_id: int = Form(...),
    job_title: str = Form(...),
    db: Session = db_dependency
):
    job = job_management.create_job(db, user_id, job_title)

    return {
        "job_id": job.job_id,
        "job_title": job.job_title,
        "user_id": job.user_id
    }


# ===============================
# GET JOBS
# ===============================
@app.get("/jobs/{user_id}")
def get_jobs(user_id: int, db: Session = db_dependency):
    jobs = job_management.get_jobs_by_user_id(db, user_id)

    return [
        {
            "job_id": j.job_id,
            "job_title": j.job_title,
            "user_id": j.user_id
        }
        for j in jobs
    ]


# ===============================
# START INTERVIEW
# ===============================
@app.post("/interviews")
def start_interview(
    user_id: int = Form(...),
    job_id: int = Form(...),
    db: Session = db_dependency
):
    job = job_management.get_job_by_id(db, job_id)

    if not job or job.user_id != user_id:
        raise HTTPException(status_code=400, detail="Invalid job")

    questions = interview_logic.get_random_questions(
        job_title=job.job_title,
        total=10,
        db=db,
        user_id=user_id
    )

    # 🔥 MUST BE INSIDE FUNCTION (INDENTED)
    interview = interview_logic.create_interview(
        db=db,
        user_id=user_id,
        job_id=job_id,
        questions=questions
    )

    # 🔥 STATUS UPDATE (ALSO INSIDE FUNCTION)
    interview.status = "ongoing"
    db.commit()

    return {
        "interview_id": interview.interview_id,
        "questions": questions,
        "message": "Interview started"
    }


# ===============================
# SUBMIT ANSWERS (FIXED ✔)
# ===============================
@app.post("/interviews/submit")
def submit_answers(
    interview_id: int = Form(...),
    db: Session = db_dependency
):
    interview = interview_logic.get_interview_by_id(db, interview_id)

    if not interview:
        raise HTTPException(
            status_code=404,
            detail="Interview not found"
        )

    answers = {}

    prediction, feedback = interview_logic.submit_and_analyze_answers(
        db=db,
        interview_id=interview_id,
        user_answers=answers,
        ai_model=ai_model
    )

    # 🔥 IMPORTANT FIX: MARK INTERVIEW AS COMPLETED
    interview.status = "completed"
    db.commit()

    # 🔥 SET USER OFFLINE
    user = user_management.get_user_by_id(db, interview.user_id)

    if user:
        user.is_online = False
        db.commit()

    return {
        "prediction": prediction.result if prediction else None,
        "feedback": feedback
    }