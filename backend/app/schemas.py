"""Модели входных и выходных данных (проверяются Pydantic автоматически)."""
from typing import Annotated

from pydantic import AfterValidator, BaseModel, Field, StringConstraints

EMAIL_PATTERN = r"^[^\s@]+@[^\s@]+\.[^\s@]{2,}$"


def validate_new_password(value: str) -> str:
    if value != value.strip():
        raise ValueError("Уберите пробелы в начале и конце пароля")
    if not any(ch.isalpha() for ch in value) or not any(ch.isdecimal() for ch in value):
        raise ValueError("Пароль должен содержать буквы и цифры")
    if len(value.encode("utf-8")) > 72:  # ограничение bcrypt
        raise ValueError("Пароль слишком длинный")
    return value


NewPassword = Annotated[str, Field(min_length=8, max_length=64), AfterValidator(validate_new_password)]
BuildTitle = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=60)]


class RegisterIn(BaseModel):
    full_name: str = Field(min_length=5, max_length=150)
    email: str = Field(pattern=EMAIL_PATTERN, max_length=100)
    password: NewPassword


class RegisterOut(BaseModel):
    email: str
    message: str


class LoginIn(BaseModel):
    email: str = Field(max_length=100)
    password: str = Field(max_length=64)


class PasswordChangeIn(BaseModel):
    current_password: str = Field(max_length=64)
    new_password: NewPassword


class UserOut(BaseModel):
    id: int
    name: str
    full_name: str | None = None
    email: str
    created_at: str


class CategoryOut(BaseModel):
    slug: str
    name: str


class ComponentOut(BaseModel):
    id: int
    category: str
    category_name: str
    name: str
    brand: str
    price: int
    description: str
    specs: dict[str, str]
    socket: str | None
    ram_type: str | None
    form_factor: str | None
    power: int | None
    gpu_length: int | None


class ComponentPage(BaseModel):
    items: list[ComponentOut]
    total: int


class BuildParts(BaseModel):
    component_ids: list[int] = Field(min_length=1, max_length=8)


class BuildIn(BuildParts):
    title: BuildTitle


class BuildRename(BaseModel):
    title: BuildTitle


class BuildCheck(BaseModel):
    total_price: int
    power: int
    errors: list[str]
    warnings: list[str]


class BuildItemOut(BaseModel):
    id: int
    category_name: str
    name: str
    price: int


class BuildOut(BaseModel):
    id: int
    title: str
    total_price: int
    created_at: str
    items: list[BuildItemOut]


class FeedbackIn(BaseModel):
    name: str = Field(min_length=2, max_length=50)
    email: str = Field(pattern=EMAIL_PATTERN, max_length=100)
    phone: str | None = Field(default=None, pattern=r"^(\+7\d{10})?$")
    topic: str = Field(pattern=r"^(compat|build|other)$")
    message: str = Field(min_length=10, max_length=2000)
