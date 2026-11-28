# Orchestrix — Backend Workflow Automation Engine

Orchestrix is a backend workflow automation engine built with **Python, FastAPI, PostgreSQL, and SQLAlchemy 2.0**.

It allows authenticated users to create workflows as directed graphs, connect nodes, validate and publish workflow versions, and execute published workflows through a database-backed background worker.

Workflow executions and individual node results are persisted in PostgreSQL for execution tracking and history.

## Features

- JWT-based authentication and authorization
- User and workspace management
- Workflow, node, and edge management
- Directed graph validation
- Conditional branching
- Workflow publishing with immutable version snapshots
- Asynchronous workflow execution
- PostgreSQL-backed execution queue
- Separate worker process for job execution
- Job claiming using PostgreSQL row locking (`SKIP LOCKED`)
- Expired job recovery and maximum job-attempt handling
- Per-node execution tracking
- Node retry handling with exponential backoff and jitter
- Webhook and LLM adapters
- Execution and node execution history
- SQLAlchemy asynchronous ORM
- Alembic database migrations
- Automated tests with pytest

## Tech Stack

| Component | Technology |
|---|---|
| Language | Python 3.10 |
| API Framework | FastAPI |
| ASGI Server | Uvicorn |
| Database | PostgreSQL |
| ORM | SQLAlchemy 2.0 |
| Validation | Pydantic v2 |
| Migrations | Alembic |
| Authentication | JWT |
| Async Processing | AsyncIO |
| Testing | pytest, pytest-asyncio |
| HTTP Client | HTTPX |

## Architecture

Orchestrix follows a layered backend architecture.

```text
                 Client
                   |
                   v
              FastAPI API
                   |
                   v
              Service Layer
                   |
                   v
             Repository Layer
                   |
                   v
               PostgreSQL
```

### Workflow execution architecture

```text
       Client submits execution
                   |
                   v
             FastAPI API
                   |
                   v
        Create PENDING execution
                   |
                   v
              PostgreSQL
             Job Queue
                   |
                   v
            Background Worker
                   |
                   v
          Claim pending execution
                   |
                   v
         Workflow Execution Engine
                   |
                   v
             Node Executor
                   |
                   v
             Adapter Factory
                   |
                   v
          Node Adapter Execution
                   |
                   v
          Persist execution result
```

The API and worker run as separate processes. PostgreSQL acts as the durable job queue.

## Workflow Model

A workflow is represented as a directed graph consisting of nodes and edges.

- Nodes represent individual units of work.
- Edges define connections and execution order.
- Condition nodes support branching.
- Graph validation checks workflow structure before publishing.

Example:

```text
             Start
               |
               v
             Task A
               |
               v
            Condition
             /     \
          True     False
           |         |
           v         v
         Task B    Task C
```

## Immutable Workflow Versioning

Publishing a workflow creates a versioned snapshot of its graph.

Each execution references a published workflow version rather than relying on the current editable workflow graph.

This provides:

- Version-specific execution
- Consistent workflow definitions during execution
- Historical workflow snapshots
- Protection against subsequent edits changing an existing execution's graph

Node execution records also retain node snapshot information so execution history does not depend entirely on live workflow nodes.

## Execution Lifecycle

Workflow executions follow this lifecycle:

```text
PENDING
   |
   v
RUNNING
   |
   +------> SUCCESS
   |
   +------> FAILED
```

When a client submits an execution:

1. The API creates a `PENDING` execution record.
2. The API returns HTTP `202 Accepted`.
3. The worker claims a pending execution.
4. The workflow engine executes the published snapshot.
5. Execution and node results are persisted in PostgreSQL.

## Worker and Job Recovery

The worker continuously polls PostgreSQL for pending executions.

Job claiming uses row-level locking with `FOR UPDATE SKIP LOCKED`, helping prevent multiple workers from claiming the same pending job.

The worker also checks for expired execution leases:

- Jobs with remaining attempts are returned to `PENDING`.
- Jobs that have exhausted their maximum attempts are marked `FAILED`.

This provides basic recovery when a worker stops before completing a claimed job.

## Retry Handling

Node execution supports retry handling through a dedicated retry manager.

Default configuration:

- Maximum attempts: 5
- Base delay: 0.5 seconds
- Exponential backoff
- Maximum delay: 30 seconds
- Jitter: ±25%

Job recovery attempts and node retry attempts are separate mechanisms.

## Authentication and Authorization

Protected endpoints use JWT authentication.

Workspace-owned resources are checked against the authenticated user before access is granted.

Authentication endpoints:

- `POST /auth/register`
- `POST /auth/login`

## API Endpoints

The API exposes the following route groups.

| Method | Endpoint | Purpose |
|---|---|---|
| POST | `/auth/register` | Register a user |
| POST | `/auth/login` | Authenticate and obtain JWT |
| GET | `/health` | Health check |
| POST | `/workspaces` | Create workspace |
| GET | `/workspaces` | List user workspaces |
| GET | `/workspaces/{workspace_id}` | Retrieve workspace |
| POST | `/workspaces/{workspace_id}/workflows` | Create workflow |
| GET | `/workspaces/{workspace_id}/workflows` | List workflows |
| POST | `/workspaces/{workspace_id}/workflows/{workflow_id}/publish` | Publish workflow |
| POST | `/workflows/{workflow_id}/nodes` | Create node |
| GET | `/workflows/{workflow_id}/nodes` | List nodes |
| POST | `/workflows/{workflow_id}/edges` | Create edge |
| GET | `/workflows/{workflow_id}/edges` | List edges |
| POST | `/workflows/{workflow_id}/executions` | Submit execution |
| GET | `/workflows/{workflow_id}/executions` | List executions |
| GET | `/workflows/{workflow_id}/executions/{execution_id}` | Retrieve execution |
| GET | `/workflows/{workflow_id}/executions/{execution_id}/nodes` | List node executions |

Interactive API documentation is available through Swagger UI.

## Project Structure

```text
Orchestrix/
|
├── backend/
│   ├── app/
│   │   ├── adapters/
│   │   ├── api/
│   │   │   └── routes/
│   │   ├── core/
│   │   ├── database/
│   │   ├── dependencies/
│   │   ├── models/
│   │   ├── repositories/
│   │   ├── schemas/
│   │   ├── services/
│   │   ├── main.py
│   │   └── worker.py
│   │
│   ├── alembic/
│   │   └── versions/
│   ├── tests/
│   ├── .env.example
│   ├── alembic.ini
│   ├── requirements.txt
│   └── Dockerfile
│
├── ai-workflow-platform/
├── .gitignore
└── README.md
```

## Local Setup

### Prerequisites

- Python 3.10
- PostgreSQL
- Git

### 1. Clone the repository

```powershell
git clone https://github.com/AnshSharma16/Orchestrix.git
cd Orchestrix
```

### 2. Create a virtual environment

```powershell
cd backend

python -m venv .venv
.venv\Scripts\Activate.ps1
```

### 3. Install dependencies

```powershell
python -m pip install -r requirements.txt
```

### 4. Configure environment variables

Create your local `.env` file:

```powershell
Copy-Item .env.example .env
```

Configure the database connection and secret key in `backend/.env`.

Example:

```env
APP_ENV=development
DEBUG=false

DATABASE_URL=postgresql+asyncpg://postgres:password@localhost:5432/orchestrix
DATABASE_SYNC_URL=postgresql+psycopg://postgres:password@localhost:5432/orchestrix

SECRET_KEY=replace_with_a_long_random_secret
ALGORITHM=HS256
ACCESS_TOKEN_EXPIRE_MINUTES=30
```

For tests, configure `TEST_DATABASE_URL` to point to a separate disposable PostgreSQL test database. Never point the test configuration at your development database.

### 5. Apply database migrations

```powershell
alembic upgrade head
```

### 6. Start the API

```powershell
uvicorn app.main:app --reload
```

API base URL:

```text
http://127.0.0.1:8000
```

Swagger documentation:

```text
http://127.0.0.1:8000/docs
```

### 7. Start the worker

Open a second PowerShell terminal, activate the same virtual environment, and navigate to the backend directory.

```powershell
.venv\Scripts\Activate.ps1
python -m app.worker
```

Keep the worker process running while submitting workflow executions.

## Running Tests

Run the test suite from the backend directory:

```powershell
python -m pytest -q
```

Run lint checks:

```powershell
ruff check app tests
```

Check formatting:

```powershell
ruff format --check app tests
```

## Design Principles

### Separation of Concerns

HTTP routing, business logic, persistence, execution, and integrations are separated into dedicated layers.

### Repository Pattern

Database operations are isolated in repository classes.

### Service Layer

Workflow management, validation, authorization, and execution logic are handled by service classes.

### Adapter Pattern

Node integrations are isolated behind adapter classes and selected through an adapter factory.

### Persistent Execution State

Workflow execution state and node execution results are stored in PostgreSQL.

### Immutable Execution Snapshots

Published workflow versions provide a stable graph definition for each execution.

## Current Scope

Orchestrix focuses on backend workflow management and execution.

The current project does not aim to implement a full distributed workflow orchestration platform. Features such as Kubernetes deployment, Kafka, Celery, and complex distributed scheduling are outside the current scope.

## Project Status

Implemented components include:

- Authentication and authorization
- Workspace and workflow management
- Workflow graph validation
- Immutable workflow versioning
- Node and edge management
- Conditional branching
- PostgreSQL-backed job queue
- Separate execution worker
- Expired job recovery
- Node retry handling
- Execution history
- Database migrations
- Automated tests

## License

This project is intended as a portfolio and engineering project.
