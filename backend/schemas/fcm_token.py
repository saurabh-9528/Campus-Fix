from typing import Optional

from pydantic import BaseModel, ConfigDict, field_validator


def _validate_fcm_token(value: str) -> str:
    if not isinstance(value, str):
        raise ValueError("Token must be a string.")
    cleaned = value.strip()
    if not cleaned:
        raise ValueError("Token must not be empty.")
    if any(ch.isspace() for ch in cleaned):
        raise ValueError("Token must not contain internal whitespace.")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in cleaned):
        raise ValueError("Token must not contain control characters.")
    if len(cleaned) < 20:
        raise ValueError("Token must be at least 20 characters long.")
    if len(cleaned) > 512:
        raise ValueError("Token must not exceed 512 characters.")
    return cleaned


class FCMTokenRegisterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: str
    device_info: Optional[str] = None

    @field_validator("token")
    @classmethod
    def validate_token(cls, value: str) -> str:
        return _validate_fcm_token(value)

    @field_validator("device_info")
    @classmethod
    def validate_device_info(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("Device info must be a string.")
        cleaned = value.strip()
        if not cleaned:
            return None
        if any(ord(ch) < 32 or ord(ch) == 127 for ch in cleaned):
            raise ValueError("Device info must not contain control characters.")
        if len(cleaned) > 255:
            raise ValueError("Device info must not exceed 255 characters.")
        return cleaned


class FCMTokenUnregisterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: str

    @field_validator("token")
    @classmethod
    def validate_token(cls, value: str) -> str:
        return _validate_fcm_token(value)


class FCMTokenStatusResponse(BaseModel):
    success: bool
    is_active: bool
    message: str
