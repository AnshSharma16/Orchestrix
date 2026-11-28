from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.models.node_execution import NodeExecutionStatus


class NodeExecutionResponse(BaseModel):
    id: UUID
    execution_id: UUID
    node_id: UUID | None
    node_snapshot_id: UUID
    node_name: str | None
    node_type: str | None
    node_config: dict | None
    status: NodeExecutionStatus
    input_data: dict | None
    output_data: dict | None
    error_message: str | None

    model_config = ConfigDict(from_attributes=True)
