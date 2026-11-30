from pydantic import BaseModel, ConfigDict, EmailStr, StringConstraints, field_validator, model_validator
from typing import Annotated, List, Literal, Optional
from datetime import datetime
import re

NonEmptyStr = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
ID_REGEX = re.compile(r"^[A-Za-z0-9_-]{2,32}$")

class UserBase(BaseModel):
    full_name: NonEmptyStr
    email: EmailStr

class UserRegister(UserBase):
    password: str

    @field_validator('password')
    @classmethod
    def validate_password_not_empty(cls, v: str) -> str:
        if not v.strip():
            raise ValueError('Password must not be empty or whitespace only')
        if len(v) > 100:
            raise ValueError('Password must be at most 100 characters')
        return v

class UserLogin(BaseModel):
    identifier: Optional[str] = None
    email: Optional[str] = None
    password: str

    @field_validator('password')
    @classmethod
    def validate_password_not_empty(cls, v: str) -> str:
        if not v.strip():
            raise ValueError('Password must not be empty or whitespace only')
        if len(v) > 100:
            raise ValueError('Password must be at most 100 characters')
        return v

    @model_validator(mode='after')
    def validate_identifier_or_email(self) -> 'UserLogin':
        raw = self.identifier if self.identifier is not None else self.email
        if raw is None or not raw.strip():
            raise ValueError('Email, ID, or mobile number is required')
        cleaned = raw.strip()
        if len(cleaned) > 254:
            raise ValueError('Login identifier must be at most 254 characters')
        self.identifier = cleaned
        if self.email is not None:
            self.email = self.email.strip()
        return self

class UserResponse(UserBase):
    id: int
    role: str
    is_active: bool
    employee_id: str | None = None
    student_id: str | None = None
    department: str | None = None
    whatsapp_number: str | None = None
    account_status: str = "active"
    must_change_password: bool = False
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True

class UserUpdate(BaseModel):
    full_name: NonEmptyStr | None = None
    whatsapp_number: Optional[str] = None

    @field_validator('whatsapp_number')
    @classmethod
    def validate_whatsapp_number(cls, v: Optional[str]) -> Optional[str]:
        return _normalize_whatsapp_number(v)

class PasswordChange(BaseModel):
    current_password: Optional[str] = None
    new_password: str

    @field_validator('new_password')
    @classmethod
    def validate_password_not_empty(cls, v: str) -> str:
        if not v.strip():
            raise ValueError('Password must not be empty or whitespace only')
        if len(v) > 100:
            raise ValueError('Password must be at most 100 characters')
        return v


def _normalize_whatsapp_number(v: Optional[str]) -> Optional[str]:
    if v is None:
        return None
    cleaned = v.strip()
    if not cleaned:
        return None
    if len(cleaned) > 32:
        raise ValueError('WhatsApp number must be at most 32 characters')
    return cleaned


def _validate_admin_password(v: str) -> str:
    if not v or not v.strip():
        raise ValueError('Password must not be empty or whitespace only')
    if len(v) < 8:
        raise ValueError('Password must be at least 8 characters')
    if len(v) > 100:
        raise ValueError('Password must be at most 100 characters')
    return v


class AdminStaffCreate(BaseModel):
    full_name: NonEmptyStr
    email: EmailStr
    employee_id: str
    department: NonEmptyStr
    password: str
    account_status: Literal["active", "pending_activation"] = "active"

    @field_validator('email')
    @classmethod
    def normalize_email(cls, v: EmailStr) -> str:
        return str(v).strip().lower()

    @field_validator('employee_id')
    @classmethod
    def validate_employee_id(cls, v: str) -> str:
        cleaned = v.strip()
        if not ID_REGEX.fullmatch(cleaned):
            raise ValueError('Employee ID must be 2-32 characters (letters, numbers, _, -)')
        return cleaned

    @field_validator('password')
    @classmethod
    def validate_password(cls, v: str) -> str:
        return _validate_admin_password(v)


class AdminStudentCreate(BaseModel):
    full_name: NonEmptyStr
    email: EmailStr
    password: str
    student_id: Optional[str] = None
    department: Optional[str] = None

    @field_validator('email')
    @classmethod
    def normalize_email(cls, v: EmailStr) -> str:
        return str(v).strip().lower()

    @field_validator('student_id')
    @classmethod
    def validate_student_id(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        cleaned = v.strip()
        if not cleaned:
            return None
        if not ID_REGEX.fullmatch(cleaned):
            raise ValueError('Student ID must be 2-32 characters (letters, numbers, _, -)')
        return cleaned

    @field_validator('department')
    @classmethod
    def validate_department(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        cleaned = v.strip()
        if not cleaned:
            return None
        if len(cleaned) > 100:
            raise ValueError('Department must be at most 100 characters')
        return cleaned

    @field_validator('password')
    @classmethod
    def validate_password(cls, v: str) -> str:
        return _validate_admin_password(v)


class AdminStaffBulkCreate(BaseModel):
    items: List[AdminStaffCreate]

    @field_validator('items')
    @classmethod
    def validate_items_non_empty(cls, v: List[AdminStaffCreate]) -> List[AdminStaffCreate]:
        if not v:
            raise ValueError('At least one staff record is required')
        if len(v) > 200:
            raise ValueError('Maximum 200 records per bulk upload')
        return v


class AdminStudentBulkCreate(BaseModel):
    items: List[AdminStudentCreate]

    @field_validator('items')
    @classmethod
    def validate_items_non_empty(cls, v: List[AdminStudentCreate]) -> List[AdminStudentCreate]:
        if not v:
            raise ValueError('At least one student record is required')
        if len(v) > 200:
            raise ValueError('Maximum 200 records per bulk upload')
        return v


class AdminBulkCreateResponse(BaseModel):
    created_count: int
    users: List[UserResponse]


class UserStatusUpdate(BaseModel):
    is_active: bool


class AdminStaffResponse(UserResponse):
    active_tasks: int = 0


class AdminStudentResponse(UserResponse):
    total_complaints: int = 0
    invalid_complaint_count: int = 0


def _sanitize_reset_reason(v: Optional[str]) -> Optional[str]:
    if v is None:
        return None
    cleaned = "".join(" " if (ord(ch) < 32 or ord(ch) == 127) else ch for ch in v).strip()
    if not cleaned:
        return None
    if len(cleaned) > 255:
        raise ValueError("Reason must be at most 255 characters")
    return cleaned


class AdminPasswordResetRequest(BaseModel):
    mode: Literal["manual", "generate"]
    new_password: Optional[str] = None
    must_change_password: bool = True
    reason: Optional[str] = None

    @field_validator("reason")
    @classmethod
    def validate_reason(cls, v: Optional[str]) -> Optional[str]:
        return _sanitize_reset_reason(v)

    @model_validator(mode="after")
    def validate_mode_and_password(self) -> "AdminPasswordResetRequest":
        if self.mode == "manual":
            if self.new_password is None:
                raise ValueError("new_password is required when mode is 'manual'")
            _validate_admin_password(self.new_password)
        elif self.mode == "generate":
            if self.new_password is not None:
                raise ValueError("new_password must not be provided when mode is 'generate'")
        return self


class AdminPasswordResetResponse(BaseModel):
    user_id: int
    email: EmailStr
    role: str
    mode: Literal["manual", "generate"]
    must_change_password: bool
    temporary_password: Optional[str] = None
    reset_at: datetime


class PasswordResetAuditResponse(BaseModel):
    id: int
    target_user_id: int
    admin_user_id: Optional[int] = None
    admin_name: Optional[str] = None
    admin_email: Optional[str] = None
    mode: Literal["manual", "generate"]
    must_change_password: bool
    reason: Optional[str] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
