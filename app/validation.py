from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class FormModel(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    @field_validator("*", mode="before")
    @classmethod
    def blank_to_none(cls, value):
        return None if isinstance(value, str) and not value.strip() else value


class HeroInput(FormModel):
    name: str = Field(min_length=1, max_length=80)
    level: int | None = Field(default=None, ge=1)
    rarity: str | None = Field(default=None, max_length=50)
    stars: int | None = Field(default=None, ge=0)
    active: bool = False
    notes: str | None = None


class RuneInput(FormModel):
    name: str = Field(min_length=1, max_length=120)
    category: Literal["Enhancement", "Ability", "Blessing", "Etched"]
    rarity: str = Field(min_length=1, max_length=50)
    enhancement_level: int = Field(default=0, ge=0)
    quantity: int = Field(default=1, ge=1)
    equipped: bool = False
    equipped_slot: str | None = Field(default=None, max_length=80)
    effect_text: str | None = None
    notes: str | None = None
    verified: bool = False

    @model_validator(mode="after")
    def clear_unused_slot(self):
        if not self.equipped:
            self.equipped_slot = None
        return self


class EquipmentInput(FormModel):
    name: str = Field(min_length=1, max_length=120)
    slot: str = Field(min_length=1, max_length=80)
    set_name: str | None = Field(default=None, max_length=100)
    rarity: str = Field(min_length=1, max_length=50)
    enhancement_level: int = Field(default=0, ge=0)
    item_level: int | None = Field(default=None, ge=0)
    equipped: bool = False
    notes: str | None = None
    verified: bool = False


class BuildInput(FormModel):
    name: str = Field(min_length=1, max_length=100)
    purpose: str = Field(min_length=1, max_length=100)
    hero_id: int = Field(gt=0)
    notes: str | None = None
