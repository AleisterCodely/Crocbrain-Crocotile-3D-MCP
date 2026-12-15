"""Public input vocabulary shared by the CLI, MCP, and operation catalog."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

Coord = Annotated[float, Field(ge=-10000, le=10000)]
Vec = Annotated[list[Coord], Field(min_length=3, max_length=3)]
Pixel = Annotated[int, Field(ge=0, le=4096)]
Cell = Annotated[list[Pixel], Field(min_length=2, max_length=2)]
Rect = Annotated[list[Pixel], Field(min_length=4, max_length=4)]
Color = Annotated[str, Field(pattern="^#[0-9a-fA-F]{6}([0-9a-fA-F]{2})?$")]
Index = Annotated[int, Field(ge=0, le=10000000)]
Label = Annotated[str, Field(pattern="^[a-zA-Z0-9][a-zA-Z0-9 _.-]{0,63}$")]
Time = Annotated[float, Field(ge=0, le=3600)]
OpList = Annotated[list[dict], Field(max_length=300)]
Side = Literal["front", "back", "left", "right", "top", "bottom"]


class Inputs(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class Brush(Inputs):
    atlas: Index = 0
    cell: Cell = [0, 0]
    rect: Rect | None = Field(
        default=None, description="Pixel x,y,width,height from top left, overriding cell."
    )
    turns: Literal[0, 1, 2, 3] = 0
    flip_x: bool = False
    flip_y: bool = False
    tint: Color = "#ffffff"
    animation: Label | None = None


class Selection(Inputs):
    prefab: Label | None = None
    atlas: Index | None = None
    indices: Annotated[list[Index], Field(min_length=1, max_length=2048)] | None = None
    low: Vec | None = None
    high: Vec | None = None
    facing: Side | None = None
    cell: Cell | None = None


class Pose(Inputs):
    position: Vec = [0, 0, 0]
    rotation: Vec = [0, 0, 0]
    scale: Vec = [1, 1, 1]


class Key(Inputs):
    time: Time
    value: Vec
    ease: Literal["linear", "discrete", "easeInOutCubic"] = "linear"


class Frame(Inputs):
    cell: Cell
    duration: Annotated[float, Field(gt=0, le=3600)] = 0.15
