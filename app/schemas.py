from datetime import datetime
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

VALID_UNITS = {"g", "kg", "ml", "l"}


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    campus: str
    qq: str | None
    default_branch: str | None
    is_admin: bool
    created_at: datetime


class LoginIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=1, max_length=200)


class RegisterIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    campus: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=8, max_length=200)
    invitation_code: str = Field(min_length=4, max_length=32)

    @field_validator("name", "campus", "invitation_code")
    @classmethod
    def strip_text(cls, value: str) -> str:
        return value.strip()


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class ProfileUpdate(BaseModel):
    qq: str | None = None
    default_branch: str | None = None

    @field_validator("qq")
    @classmethod
    def validate_qq(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        value = value.strip()
        if not value.isdigit() or not 5 <= len(value) <= 12:
            raise ValueError("QQ 号应为 5 至 12 位数字")
        return value

    @field_validator("default_branch")
    @classmethod
    def strip_branch(cls, value: str | None) -> str | None:
        return value.strip() if value and value.strip() else None


class PluginBindIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        return value.strip()


class PluginDefaultBranchIn(BaseModel):
    branch: str | None = Field(default=None, max_length=120)

    @field_validator("branch")
    @classmethod
    def strip_branch(cls, value: str | None) -> str | None:
        return value.strip() if value and value.strip() else None


class PluginIdentityOut(BaseModel):
    qq: str
    user: UserOut | None


class BranchIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        return value.strip()


class BranchOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    name: str
    created_at: datetime
    reagent_count: int = 0


class DuplicateMode(str, Enum):
    reject = "reject"
    create_copy = "create_copy"
    overwrite = "overwrite"


class ReagentCreate(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    branch: str = Field(min_length=1, max_length=120)
    remaining: float = Field(ge=0, allow_inf_nan=False)
    unit: str
    purity: str | None = Field(default=None, max_length=120)
    manufacturer: str | None = Field(default=None, max_length=200)
    duplicate_mode: DuplicateMode = DuplicateMode.reject

    @field_validator("name", "branch")
    @classmethod
    def strip_required(cls, value: str) -> str:
        return value.strip()

    @field_validator("unit")
    @classmethod
    def validate_unit(cls, value: str) -> str:
        value = value.lower().strip()
        if value not in VALID_UNITS:
            raise ValueError("单位仅支持 g、kg、ml、l")
        return value

    @field_validator("purity", "manufacturer")
    @classmethod
    def normalize_optional(cls, value: str | None) -> str | None:
        return value.strip() if value and value.strip() else None


class ReagentUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    remaining: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    unit: str | None = None
    purity: str | None = Field(default=None, max_length=120)
    manufacturer: str | None = Field(default=None, max_length=200)

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str | None) -> str | None:
        return value.strip() if value is not None else None

    @field_validator("unit")
    @classmethod
    def validate_unit(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.lower().strip()
        if value not in VALID_UNITS:
            raise ValueError("单位仅支持 g、kg、ml、l")
        return value

    @field_validator("purity", "manufacturer")
    @classmethod
    def normalize_clearable(cls, value: str | None) -> str | None:
        if value in ("", "-", "无"):
            return None
        return value.strip() if value else None


class ReagentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    branch: str
    remaining: float
    unit: str
    purity: str | None
    manufacturer: str | None
    created_at: datetime
    updated_at: datetime


class ReagentPage(BaseModel):
    items: list[ReagentOut]
    total: int
    page: int
    size: int
    pages: int


class ReagentBatchCreate(BaseModel):
    items: list[ReagentCreate] = Field(min_length=1, max_length=500)


class ReagentBatchOut(BaseModel):
    created: int
    overwritten: int
    items: list[ReagentOut]


class QuantityIn(BaseModel):
    quantity: float = Field(gt=0, allow_inf_nan=False)
    unit: str

    @field_validator("unit")
    @classmethod
    def validate_unit(cls, value: str) -> str:
        value = value.lower().strip()
        if value not in VALID_UNITS:
            raise ValueError("单位仅支持 g、kg、ml、l")
        return value


class TakeIn(BaseModel):
    quantity: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    unit: str | None = None
    take_all: bool = False

    @field_validator("unit")
    @classmethod
    def validate_unit(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.lower().strip()
        if value not in VALID_UNITS:
            raise ValueError("单位仅支持 g、kg、ml、l")
        return value

    @model_validator(mode="after")
    def validate_quantity(self) -> "TakeIn":
        if not self.take_all and (self.quantity is None or self.unit is None):
            raise ValueError("非全部领用时必须提供数量和单位")
        return self


class MoveIn(BaseModel):
    destination_branch: str = Field(min_length=1, max_length=120)
    quantity: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    unit: str | None = None
    move_all: bool = False

    @field_validator("destination_branch")
    @classmethod
    def strip_branch(cls, value: str) -> str:
        return value.strip()

    @field_validator("unit")
    @classmethod
    def validate_unit(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.lower().strip()
        if value not in VALID_UNITS:
            raise ValueError("单位仅支持 g、kg、ml、l")
        return value

    @model_validator(mode="after")
    def validate_quantity(self) -> "MoveIn":
        if not self.move_all and (self.quantity is None or self.unit is None):
            raise ValueError("非全部调拨时必须提供数量和单位")
        return self


class InvitationCreate(BaseModel):
    max_uses: int = Field(default=1, ge=1, le=100)
    expires_in_days: int | None = Field(default=30, ge=1, le=365)


class InvitationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    max_uses: int
    use_count: int
    is_active: bool
    expires_at: datetime | None
    created_at: datetime


class OperationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    action: str
    summary: str
    reagent_id: str | None
    created_at: datetime
    user_name: str | None = None


class OverviewOut(BaseModel):
    reagent_count: int
    branch_count: int
    exhausted_count: int
    user_count: int | None
    recent_operations: list[OperationOut]


class MessageOut(BaseModel):
    message: str
