"""Datos que entran en el grafo."""

from __future__ import annotations

from pathlib import PurePosixPath, PureWindowsPath
from typing import Literal

from pydantic import BaseModel, Field, field_validator

Confidence = Literal["EXTRACTED", "INFERRED", "AMBIGUOUS"]


class NodeIn(BaseModel):
    """Nodo del grafo: un simbolo, concepto, decision, documento..."""

    id: str = Field(default="", description="Identificador dentro del proyecto. Si falta, se genera con kind:name")
    name: str = Field(min_length=1)
    kind: str = Field(default="concept", description="function, class, module, concept, decision...")
    qualname: str = ""
    source_type: str = Field(default="knowledge", description="code, document o knowledge")
    file_path: str = Field(default="", description="Ruta relativa a la raiz del proyecto")
    start_line: int = Field(default=0, ge=0)
    end_line: int = Field(default=0, ge=0)
    signature: str = ""
    doc: str = Field(default="", description="Descripcion breve")

    @field_validator("file_path")
    @classmethod
    def _relativa(cls, value: str) -> str:
        if not value:
            return value
        clean = value.replace("\\", "/")
        if PureWindowsPath(value).drive or clean.startswith("/") or ".." in PurePosixPath(clean).parts:
            raise ValueError("file_path debe ser relativa a la raiz del proyecto, sin '..'")
        return clean

    def resolved_id(self) -> str:
        return self.id or f"{self.kind}:{self.qualname or self.name}"


class EdgeIn(BaseModel):
    """Relacion dirigida entre dos nodos del mismo proyecto."""

    source: str
    target: str
    relation: str = Field(min_length=1, description="calls, contains, depends_on, documents...")
    confidence: Confidence = "INFERRED"
    note: str = ""
