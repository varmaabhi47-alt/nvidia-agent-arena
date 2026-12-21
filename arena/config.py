import os
from dataclasses import dataclass
from .agents import ROLES

@dataclass
class Config:
    api_key: str
    base_url: str
    models: dict[str, str]

def load_config() -> Config:
    from dotenv import load_dotenv
    load_dotenv()
    model_roles = {role: os.getenv("AGENT_MODEL_" + role.upper(), "").strip() for role in ROLES}
    model_roles["judge"] = os.getenv("AGENT_MODEL_JUDGE", "").strip()
    return Config(
        api_key=os.getenv("NVIDIA_API_KEY", "").strip(),
        base_url=os.getenv("NVIDIA_BASE_URL", "https://integrate.api.nvidia.com/v1").rstrip("/"),
        models=model_roles,
    )
