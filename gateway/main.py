from fastapi import FastAPI, HTTPException, Depends, status, Request
from fastapi.responses import JSONResponse
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from pydantic import BaseModel
import httpx
from typing import Any, Optional, Dict
from jose import jwt, JWTError
from datetime import datetime, timedelta
import logging
import time
from starlette.exceptions import HTTPException as StarletteHTTPException

app = FastAPI(title="API Gateway with Authentication", version="1.0.0")

# ----------------------------
# Logging Configuration (Activity 3)
# ----------------------------
logging.basicConfig(
    filename="gateway.log",
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s"
)

# ----------------------------
# Request Logging Middleware (Activity 3)
# ----------------------------
@app.middleware("http")
async def log_requests(request: Request, call_next):
    start_time = time.time()

    logging.info(f"Incoming Request → {request.method} {request.url.path}")

    response = await call_next(request)

    process_time = round((time.time() - start_time) * 1000, 2)

    logging.info(
        f"Response ← {request.method} {request.url.path} "
        f"Status: {response.status_code} "
        f"Time: {process_time}ms"
    )

    return response


# ----------------------------
# Global Exception Handlers (Activity 4)
# ----------------------------
@app.exception_handler(StarletteHTTPException)
async def custom_http_exception_handler(request: Request, exc: StarletteHTTPException):
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "error": {
                "type": "HTTPException",
                "message": exc.detail,
                "status_code": exc.status_code,
                "path": request.url.path
            }
        },
    )


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    logging.error(f"Unhandled Error: {str(exc)}")
    return JSONResponse(
        status_code=500,
        content={
            "error": {
                "type": "InternalServerError",
                "message": "An unexpected error occurred.",
                "path": request.url.path
            }
        },
    )


# ----------------------------
# Microservices (Activity 1)
# ----------------------------
SERVICES = {
    "student": "http://localhost:8001",
    "course": "http://localhost:8002"
}

# ----------------------------
# JWT Configuration (Activity 2)
# ----------------------------
SECRET_KEY = "mysecretkey123"
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 30

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/login")

# ----------------------------
# Demo Users
# ----------------------------
fake_users_db: Dict[str, Dict[str, Any]] = {
    "admin": {"username": "admin", "password": "Admin@123", "role": "admin"},
    "user": {"username": "user", "password": "Admin@123", "role": "user"}
}

# ----------------------------
# Models
# ----------------------------
class Token(BaseModel):
    access_token: str
    token_type: str


class StudentCreate(BaseModel):
    name: str
    age: int
    email: str
    course: str


class StudentUpdate(BaseModel):
    name: Optional[str] = None
    age: Optional[int] = None
    email: Optional[str] = None
    course: Optional[str] = None


class CourseCreate(BaseModel):
    name: str
    description: str
    duration: str


class CourseUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    duration: Optional[str] = None


# ----------------------------
# Authentication Functions
# ----------------------------
def authenticate_user(username: str, password: str):
    user = fake_users_db.get(username)
    if not user or password != user["password"]:
        return None
    return user


def create_access_token(data: dict):
    expire = datetime.utcnow() + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    to_encode = data.copy()
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)


def get_current_user(token: str = Depends(oauth2_scheme)):
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or expired token",
        headers={"WWW-Authenticate": "Bearer"},
    )

    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        username = payload.get("sub")
        if username is None:
            raise credentials_exception
    except JWTError:
        raise credentials_exception

    user = fake_users_db.get(username)
    if not user:
        raise credentials_exception

    return user


# ----------------------------
# Forward Request Function (Enhanced - Activity 4)
# ----------------------------
async def forward_request(service: str, path: str, method: str, **kwargs) -> Any:
    if service not in SERVICES:
        raise HTTPException(status_code=404, detail="Service not found")

    url = f"{SERVICES[service]}{path}"

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            if method == "GET":
                response = await client.get(url, **kwargs)
            elif method == "POST":
                response = await client.post(url, **kwargs)
            elif method == "PUT":
                response = await client.put(url, **kwargs)
            elif method == "DELETE":
                response = await client.delete(url, **kwargs)
            else:
                raise HTTPException(status_code=405, detail="Method not allowed")

            # Handle downstream errors properly
            if response.status_code >= 400:
                return JSONResponse(
                    status_code=response.status_code,
                    content={
                        "error": {
                            "type": "DownstreamServiceError",
                            "service": service,
                            "status_code": response.status_code,
                            "message": response.text
                        }
                    },
                )

            return JSONResponse(
                content=response.json() if response.text else None,
                status_code=response.status_code,
            )

    except httpx.RequestError:
        raise HTTPException(
            status_code=503,
            detail=f"{service.capitalize()} service is unavailable"
        )


# ----------------------------
# Public Routes
# ----------------------------
@app.post("/login", response_model=Token)
def login(form_data: OAuth2PasswordRequestForm = Depends()):
    user = authenticate_user(form_data.username, form_data.password)
    if not user:
        raise HTTPException(status_code=401, detail="Incorrect username or password")

    token = create_access_token(
        {"sub": user["username"], "role": user["role"]}
    )

    return {"access_token": token, "token_type": "bearer"}


@app.get("/read")
def read_root():
    return {"message": "Gateway running with JWT, Logging, and Enhanced Error Handling"}


# ----------------------------
# STUDENT ROUTES (Protected)
# ----------------------------
@app.get("/gateway/students")
async def get_all_students(user: Dict = Depends(get_current_user)):
    return await forward_request("student", "/api/students", "GET")


@app.get("/gateway/students/{student_id}")
async def get_student(student_id: int, user: Dict = Depends(get_current_user)):
    return await forward_request("student", f"/api/students/{student_id}", "GET")


@app.post("/gateway/students")
async def create_student(student: StudentCreate, user: Dict = Depends(get_current_user)):
    return await forward_request("student", "/api/students", "POST", json=student.dict())


@app.put("/gateway/students/{student_id}")
async def update_student(student_id: int, student: StudentUpdate, user: Dict = Depends(get_current_user)):
    return await forward_request(
        "student",
        f"/api/students/{student_id}",
        "PUT",
        json=student.dict(exclude_unset=True),
    )


@app.delete("/gateway/students/{student_id}")
async def delete_student(student_id: int, user: Dict = Depends(get_current_user)):
    return await forward_request("student", f"/api/students/{student_id}", "DELETE")


# ----------------------------
# COURSE ROUTES (Protected)
# ----------------------------
@app.get("/gateway/courses")
async def get_all_courses(user: Dict = Depends(get_current_user)):
    return await forward_request("course", "/api/courses", "GET")


@app.get("/gateway/courses/{course_id}")
async def get_course(course_id: int, user: Dict = Depends(get_current_user)):
    return await forward_request("course", f"/api/courses/{course_id}", "GET")


@app.post("/gateway/courses")
async def create_course(course: CourseCreate, user: Dict = Depends(get_current_user)):
    return await forward_request("course", "/api/courses", "POST", json=course.dict())


@app.put("/gateway/courses/{course_id}")
async def update_course(course_id: int, course: CourseUpdate, user: Dict = Depends(get_current_user)):
    return await forward_request(
        "course",
        f"/api/courses/{course_id}",
        "PUT",
        json=course.dict(exclude_unset=True),
    )


@app.delete("/gateway/courses/{course_id}")
async def delete_course(course_id: int, user: Dict = Depends(get_current_user)):
    return await forward_request("course", f"/api/courses/{course_id}", "DELETE")