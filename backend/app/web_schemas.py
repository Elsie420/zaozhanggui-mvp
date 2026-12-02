from typing import Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, StrictInt

class Payload(BaseModel):
    model_config=ConfigDict(extra="forbid",str_max_length=4000)

class Login(Payload):
    login_name:str=Field(min_length=1,max_length=120)
    password:str=Field(min_length=1,max_length=1024)

class Registration(Payload):
    alias:str=Field(min_length=1,max_length=120)
    account_id:str=Field(min_length=1,max_length=128)

class Demo(Payload):
    scenario:Literal["normal","empty-store"]="normal"
    expected_mode_version:StrictInt=Field(ge=1)

class Mode(Payload):
    target_mode:Literal["MOCK","LIVE"]
    expected_mode_version:StrictInt=Field(ge=1)
    connection_check_id:UUID|None=None

class Sync(Payload):
    business_date:str|None=Field(default=None,pattern=r"^\d{4}-\d{2}-\d{2}$")

class Ingredient(Payload):
    name:str=Field(min_length=1,max_length=100)
    quantity:StrictInt=Field(ge=1,le=10000)
    unit_ingredient_cost_fen:StrictInt=Field(ge=0,le=100000000)

class PackageInputPayload(Payload):
    package_name:str=Field(min_length=1,max_length=60)
    contents:list[Ingredient]=Field(min_length=1,max_length=50)
    packaging_cost_fen:StrictInt=Field(ge=0,le=100000000)
    reference_price_fen:StrictInt=Field(gt=0,le=100000000)
    target_margin_bps:StrictInt=Field(ge=0,lt=10000)
    single_sku_confirmed:bool

class EditDraft(Payload):
    expected_version:StrictInt=Field(ge=1)
    title:str=Field(min_length=1,max_length=60)
    description:str=Field(max_length=4000)
    price_fen:StrictInt=Field(gt=0,le=100000000)

class ConfirmDraft(Payload):
    expected_version:StrictInt=Field(ge=1)
    content_hash:str=Field(pattern=r"^[0-9a-f]{64}$")

class ExportDraft(Payload):
    expected_version:StrictInt=Field(ge=1)
