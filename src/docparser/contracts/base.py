from pydantic import BaseModel, ConfigDict


class Model(BaseModel):
    """Base for every contract: unknown keys are errors."""

    model_config = ConfigDict(extra="forbid")
