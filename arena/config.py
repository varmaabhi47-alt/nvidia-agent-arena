import os
from dataclasses import dataclass

@dataclass
class Config:
    api_key: str
    base_url: str
    models: dict[str, str]

def load_config() -> Config:
    from dotenv import load_dotenv
    load_dotenv()
    return Config(
        api_key=os.getenv("NVIDIA_API_KEY", "").strip(),
        base_url=os.getenv("NVIDIA_BASE_URL", "https://integrate.api.nvidia.com/v1").rstrip("/"),
        models={
            "researcher": os.getenv("AGENT_MODEL_RESEARCHER", "").strip(),
            "solver": os.getenv("AGENT_MODEL_SOLVER", "").strip(),
            "skeptic": os.getenv("AGENT_MODEL_SKEPTIC", "").strip(),
            "verifier": os.getenv("AGENT_MODEL_VERIFIER", "").strip(),
            "judge": os.getenv("AGENT_MODEL_JUDGE", "").strip(),
        },
    )
