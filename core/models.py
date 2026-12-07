from pydantic import BaseModel, Field
from typing import List, Literal, Optional

class SourceFile(BaseModel):
    path: str
    name: str
    source_code: str
    extension: str

class SourceDir(BaseModel):
    path: str
    name: str
    source_dirs: Optional[List['SourceDir']] = Field(default_factory=list)
    source_files: Optional[List[SourceFile]] = Field(default_factory=list)

class LLMConfig(BaseModel):
    provider: str
    api_key: str = ""
    api_key_env: Optional[str] = None
    base_url: Optional[str] = None
    endpoint: Optional[str] = None
    api_version: Optional[str] = None
    max_tokens: int = Field(default=4000, gt=0)
    model: str
    timeout: float = Field(default=60, gt=0)
    max_retries: int = Field(default=2, ge=0)
    token_parameter: Literal["max_tokens", "max_completion_tokens"] = "max_tokens"
    # 输入切块按字符计算，独立于模型的输出 token 上限。
    input_chunk_chars: int = Field(default=4000, gt=0)

class ProjectConfig(BaseModel):
    config_file_ext: List[str] = []
    exclude_dir: List[str] = []
    exclude_max_file_size: float
    source_file_ext: List[str] = []

class Config(BaseModel):
    llm: LLMConfig
    project: ProjectConfig

class CodeUnit(BaseModel):
    source_code: str
    start_code_line: int
    end_code_line: int
    name: str
    path: str
    source_name: str
    target_name: str
    source_desc: str
