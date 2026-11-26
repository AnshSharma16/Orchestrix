
from uuid import UUID

from app.models.workflow_edge import WorkflowEdge
from app.models.workflow_node import WorkflowNode


class GraphValidationError(ValueError):
    pass


class GraphValidator:
    def validate(
        self,
        workflow_id: UUID,
        nodes: list[WorkflowNode],
        edges: list[WorkflowEdge],
    ) -> None:
        if not nodes:
            raise GraphValidationError("Workflow must contain at least one node")

        node_ids = {node.id for node in nodes}

        for node in nodes:
            if node.workflow_id != workflow_id:
                raise GraphValidationError(
                    f"Node {node.id} does not belong to this workflow"
                )

        in_degree = {node_id: 0 for node_id in node_ids}
        adjacency = {node_id: [] for node_id in node_ids}

        for edge in edges:
            if edge.workflow_id != workflow_id:
                raise GraphValidationError(
                    f"Edge {edge.id} does not belong to this workflow"
                )

            if edge.source_node_id not in node_ids:
                raise GraphValidationError(
                    f"Source node {edge.source_node_id} not found"
                )

            if edge.target_node_id not in node_ids:
                raise GraphValidationError(
                    f"Target node {edge.target_node_id} not found"
                )

            if edge.source_node_id == edge.target_node_id:
                raise GraphValidationError(
                    f"Self-loop detected on node {edge.source_node_id}"
                )

            adjacency[edge.source_node_id].append(edge.target_node_id)
            in_degree[edge.target_node_id] += 1

        start_nodes = [
            node_id for node_id, degree in in_degree.items()
            if degree == 0
        ]

        if len(start_nodes) != 1:
            raise GraphValidationError(
                "Workflow must have exactly one starting node"
            )

        # Kahn's algorithm: reject directed cycles.
        queue = list(start_nodes)
        visited = 0

        while queue:
            current = queue.pop()
            visited += 1

            for target in adjacency[current]:
                in_degree[target] -= 1
                if in_degree[target] == 0:
                    queue.append(target)

        if visited != len(nodes):
            raise GraphValidationError("Workflow contains a cycle")
