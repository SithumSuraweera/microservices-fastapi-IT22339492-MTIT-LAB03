from pydantic import BaseModel
from typing import Optional

class Course(BaseModel):
    id: int
    name: str
    description: str
    duration: str

class CourseCreate(BaseModel):
    name: str
    description: str
    duration: str

class CourseUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    duration: Optional[str] = None